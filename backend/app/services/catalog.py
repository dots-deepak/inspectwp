"""CatalogService — the published Security Check catalog.

PURPOSE
    `docs/04_API/knowledge_base.md` §6: browse the rule catalog, retrieve one
    rule, summarise the categories.

RESPONSIBILITIES
    Assemble each response from three sources — the `security_checks` row, the
    registered rule class, and the related Knowledge Base article — and count the
    category summaries. It performs no scanning and evaluates no rule.

CLEAN ARCHITECTURE
    Service layer. `SecurityCheckRepository` owns row access; the rule registry is
    read-only here.

ARCHITECTURE DECISIONS

    THREE SOURCES, AND THE ROW IS NOT THE AUTHORITY ON ALL OF THEM.
    A published field comes from whichever source cannot go stale:

      the row       reference data a human assigned — CVSS vector, CWE name,
                    the rule-set version that introduced the check
      the class     behaviour — `confidence_strategy`, `supports_verification`,
                    `evidence_type`. §5.4: a stored `supports_verification` that
                    disagrees with the rule is a Verify button that 404s
      the article   `knowledge_base_id`, because `relationships.md` §16 puts the
                    foreign key on the ARTICLE, so the rule row does not hold it

    A RULE ROW WITH NO REGISTERED CLASS STILL SERVES.
    The catalog table and the rule registry are populated independently — a rule
    can be catalogued and then removed from a pack, or the registry can be
    unloaded in a process that only serves HTTP. When the class is absent the three
    behavioural fields fall back to `BaseRule`'s own defaults rather than raising,
    because a public documentation endpoint that 500s when a pack is missing is a
    worse failure than one that reports the documented default.

    `enabled` IS DERIVED, AND FROM BOTH CONDITIONS.
    §127 defines it as "whether the rule executes in normal scans", which requires
    `status == PRODUCTION` AND `is_enabled` — the exact predicate of
    `list_executable()` and of the partial index behind it. Deriving rather than
    adding a third column keeps one answer to one question; deriving from `status`
    alone would have reported a disabled production rule as enabled, which on a
    public capability page is a claim the scanner does not honour.

SECURITY CONSIDERATIONS
    * Public and unauthenticated, per §58. Safe because nothing here has an
      ownership dimension: no finding, no website, no score (§62).
    * `internal_notes` is never read by this module. §192: it "may contain
      detection tuning detail or false-positive analysis that would help someone
      evade a check."
    * The catalog reveals which checks exist, which is intentional published
      capability documentation — but never the detection thresholds inside them.
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.exceptions.base import NotFoundError
from app.models.enums import RuleCategory, RuleStatus
from app.models.security_check import SecurityCheck
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.security_check import SecurityCheckRepository
from app.scanners.rule_engine import registry
from app.scanners.rule_engine.base_rule import BaseRule
from app.schemas.catalog import (
    CategorySummary,
    SecurityCheckResponse,
    SeverityBreakdown,
)

logger = get_logger(__name__)


#: §6.5's `display_name` and `description`, from `../02_SCANNER/SCANNER_CATALOG.md`
#: §3 as §313 requires. Held here rather than in a column because they are
#: presentation copy for a closed set of seven — a migration to fix a typo in a
#: category description would be an odd thing to deploy.
CATEGORY_INFO: dict[RuleCategory, tuple[str, str, str]] = {
    RuleCategory.HTTP_SECURITY_HEADERS: (
        "HTTP Security Headers",
        "Analyzes missing or weak HTTP security headers.",
        "security_headers",
    ),
    RuleCategory.SSL_TLS: (
        "SSL / TLS",
        "Certificate validity and HTTPS configuration.",
        "ssl_tls",
    ),
    RuleCategory.COOKIES: (
        "Cookies",
        "Cookie flags and scope on responses the site already returns.",
        "cookies",
    ),
    RuleCategory.WORDPRESS: (
        "WordPress",
        "WordPress-specific exposure visible without authentication.",
        "wordpress",
    ),
    RuleCategory.INFORMATION_DISCLOSURE: (
        "Information Disclosure",
        "Files, headers and responses that reveal more than they should.",
        "information_disclosure",
    ),
    RuleCategory.DNS: (
        "DNS Security",
        "Publicly published DNS records and the protections they declare.",
        "dns",
    ),
    RuleCategory.SERVER_CONFIGURATION: (
        "Server Configuration",
        "Server behaviour observable from ordinary HTTP requests.",
        "server_configuration",
    ),
    RuleCategory.FILES_AND_DIRECTORIES: (
        "Files and Directories",
        "Files and listings reachable without authentication.",
        "information_disclosure",
    ),
    RuleCategory.SECURITY_BEST_PRACTICES: (
        "Security Best Practices",
        "Hardening measures a well-configured site is expected to have.",
        "security_best_practices",
    ),
}

# EVERY MEMBER OF `RuleCategory` MUST HAVE AN ENTRY, checked at import rather than
# at request time. Two were missing when this was first written, and the symptom
# was a public endpoint that silently reported seven categories out of nine —
# indistinguishable, to any client, from a product that only checks seven things.
# A KeyError here fails the process at startup, which is the loud failure.
_MISSING = {category for category in RuleCategory if category not in CATEGORY_INFO}
if _MISSING:  # pragma: no cover - guard, not behaviour
    raise RuntimeError(
        f"CATEGORY_INFO is missing {sorted(str(c) for c in _MISSING)}. "
        "knowledge_base.md §6.5 publishes every category; an omitted one reads as "
        "'this product does not check that' to a client that cannot know the list."
    )


class CatalogService:
    """`/security-checks` — list, retrieve, summarise."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.checks = SecurityCheckRepository(session)
        self.articles = KnowledgeBaseRepository(session)

    # ── Retrieval ──────────────────────────────────────────────────────

    async def get(self, rule_id: str) -> SecurityCheckResponse:
        """One rule, addressed by `rule_id` — §5.3.

        CASE-NORMALISED, because `HDR-001` is how the identifier is written
        everywhere — `SCANNER_CATALOG.md` §7, rule manifests, findings, support
        conversations — and a lowercase URL is a typo rather than a different
        resource.
        """
        row = await self.checks.get_by_rule_id(rule_id.upper())
        if row is None:
            raise NotFoundError(message=f"No security check with rule_id {rule_id!r}.")
        return await self._serialize(row)

    async def list_all(self) -> list[SecurityCheckResponse]:
        """The whole catalog, unpaginated.

        THE CLOSED-SET ARGUMENT, SAME AS THE CATEGORIES ENDPOINT. The catalog is
        a few hundred rules at the outside and grows by release rather than by
        user action, so there is no cursor for a client to loop on. It is also the
        one response where truncation would actively mislead: a page-two-shaped
        catalog reads as "these are all the checks InspectWP performs".
        """
        rows = await self.checks.get_all(sort="rule_id")
        return [await self._serialize(row) for row in rows]

    # ── Categories ─────────────────────────────────────────────────────

    async def categories(self) -> list[CategorySummary]:
        """§6.5 — counted from the catalog, never written down.

        A CATEGORY WITH NO RULES IS STILL LISTED. `CATEGORY_INFO` drives the
        output, not the rows, so `ssl_tls` appears with `rule_count: 0` while its
        rule pack is unbuilt. That is the honest answer and it is the one the
        Score Engine already gives: an unassessed category is reported as
        unassessed rather than omitted, because a missing category reads as
        "covered" to anyone who does not know the list by heart.
        """
        rows = await self.checks.get_all(sort="rule_id")
        by_category: dict[str, list[SecurityCheck]] = {}
        for row in rows:
            by_category.setdefault(str(row.category), []).append(row)

        summaries: list[CategorySummary] = []
        for category, (display, description, module) in CATEGORY_INFO.items():
            members = by_category.get(str(category), [])
            counts = Counter(str(member.severity) for member in members)
            summaries.append(
                CategorySummary(
                    category=str(category),
                    display_name=display,
                    description=description,
                    scanner_module=module,
                    rule_count=len(members),
                    enabled_rule_count=sum(1 for m in members if self._enabled(m)),
                    severity_breakdown=SeverityBreakdown(
                        critical=counts.get("critical", 0),
                        high=counts.get("high", 0),
                        medium=counts.get("medium", 0),
                        low=counts.get("low", 0),
                        info=counts.get("info", 0),
                    ),
                )
            )
        return summaries

    # ── Assembly ───────────────────────────────────────────────────────

    @staticmethod
    def _enabled(row: SecurityCheck) -> bool:
        """§127 — "whether the rule executes in normal scans".

        BOTH CONDITIONS, because that is what execution actually requires.
        `SecurityCheckRepository.list_executable()` filters on
        `status == PRODUCTION AND is_enabled`, and the partial index
        `idx_security_checks_executable` has exactly that predicate. Reporting
        `enabled: true` for a production rule whose `is_enabled` is false would
        tell a client the scanner runs a check it does not run — and this endpoint
        exists so a prospective customer can see what the product checks.
        """
        return row.status == RuleStatus.PRODUCTION and row.is_enabled

    @staticmethod
    def _first(values: list[str] | None) -> str | None:
        """§130, §131 publish ONE mapping where the column holds a list.

        The first element, which is the primary mapping by the ordering the rule
        author declared. Joining them into a comma-separated string was the
        alternative and is worse: a client cannot link `A05:2021, A02:2021` to an
        OWASP page, and the field is typed `string` in §5.1 precisely so it can.
        """
        return values[0] if values else None

    async def _serialize(self, row: SecurityCheck) -> SecurityCheckResponse:
        """Assemble §5.1's 22 fields from the row, the class and the article."""
        rule: BaseRule | None = registry.get(row.rule_id)
        if rule is None:
            # See the module docstring: the documented defaults, not a 500. A
            # catalogued rule whose pack is not loaded in this process is a
            # deployment shape, not a data error.
            logger.debug("catalog.rule_class_absent", rule_id=row.rule_id)

        article = await self.articles.get_published_for_rule(row.rule_id)

        return SecurityCheckResponse(
            rule_id=row.rule_id,
            slug=row.slug,
            rule_name=row.name,
            rule_version=row.version,
            category=str(row.category),
            scanner_module=row.scanner_module,
            severity=str(row.severity),
            # Behaviour — from the class where there is one, else BaseRule's default.
            confidence_strategy=(
                rule.confidence_strategy if rule is not None else BaseRule.confidence_strategy
            ),
            status=str(row.status),
            enabled=self._enabled(row),
            cvss_base_score=float(row.cvss_base_score) if row.cvss_base_score is not None else None,
            cvss_vector=row.cvss_vector,
            owasp_category=self._first(row.owasp_categories),
            cwe_id=self._first(row.cwe_ids),
            cwe_name=row.cwe_name,
            # The foreign key lives on the ARTICLE (`relationships.md` §16), so the
            # identifier is read from there rather than stored on the rule.
            knowledge_base_id=article.kb_id if article is not None else None,
            supports_verification=(
                rule.supports_verification if rule is not None else BaseRule.supports_verification
            ),
            evidence_type=rule.evidence_type if rule is not None else BaseRule.evidence_type,
            documentation_url=row.documentation_url,
            introduced_in_version=row.introduced_in_version,
            deprecated_in_version=row.deprecated_in_version,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


__all__ = ["CATEGORY_INFO", "CatalogService"]
