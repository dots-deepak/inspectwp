"""Knowledge Base mapper — resolving a rule id to its catalog row and article.

PURPOSE
    Turn `HDR-001` into the two foreign keys a `FindingInstance` cannot be written
    without, plus the article VERSION that gets pinned onto it.

RESPONSIBILITIES
    Lookup and caching. It publishes nothing, authors nothing, and never chooses
    which article a rule should have — `security_checks` and `knowledge_base` own
    that, and this reads them.

ARCHITECTURE DECISIONS

    THE VERSION IS PINNED AT DETECTION AND NEVER RESOLVED AGAIN.
    `knowledge_base.md` §5: "Historical findings must continue referencing the
    version used when they were detected. Knowledge Base updates must never modify
    historical reports." So this mapper reads the CURRENTLY PUBLISHED article once,
    per scan, and the version string it finds is copied onto every finding that
    scan produces.

    A finding detected in March therefore still resolves March's guidance in
    September, which is the entire mechanism behind `findings.md` §7.4 and
    `ADR-009`. Resolving guidance through "the published article" at render time
    instead is not a shortcut but a different product: it silently rewrites what
    every historical report said.

    ONLY A PUBLISHED ARTICLE IS ACCEPTABLE, AND A MISSING ONE IS AN ERROR.
    `knowledge_base.md` §8 limits reports and dashboards to published entries. The
    tempting fallback — pin the draft, publish it later — cannot be undone: the pin
    is immutable, so a draft pinned today is a draft cited forever. Refusing is the
    only reversible option, and the seed can be fixed and the scan re-run.

    BOTH THE UUID AND THE STRING ARE RETURNED.
    `finding_instances` stores `knowledge_base_id` as an FK and
    `knowledge_base_version` as text, and `rule_id` as text beside
    `security_check_id`. `DATABASE_SCHEMA.md` §17 wants both halves: the FK is
    integrity, the strings make a raw export or a support query legible without a
    join.

PERFORMANCE
    ONE PAIR OF QUERIES PER RULE PER SCAN, MEMOISED.
    A scan produces up to twenty findings across up to fifty-six rules; without a
    cache the same `HDR-001` lookup would run once per finding. `security_checks.md`
    §20 asks that "Knowledge Base lookups should avoid unnecessary database
    queries", and both lookups are index-backed —
    `security_checks.rule_id` is unique, and `idx_knowledge_base_published` is a
    partial index whose predicate is `status = 'published'`, so the article lookup
    never scans the deprecated versions that accumulate over time.

    THE CACHE IS PER MAPPER INSTANCE, WHICH IS PER SCAN. A process-wide catalog
    cache would be defensible — the catalog barely changes — but it would also mean
    publishing a new article had no effect until every worker restarted, and a
    scan's whole purpose is to reflect current state.

FUTURE INTEGRATION
    Step 22's Knowledge Base API resolves the SAME row through
    `KnowledgeBaseRepository.get_version(rule_id, version)`, which is the pin this
    mapper writes. The two must agree, and they do because neither has its own idea
    of which article a finding cites.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import Confidence, RuleCategory, Severity
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.security_check import SecurityCheckRepository
from app.scanners.findings.exceptions import (
    KnowledgeBaseArticleMissingError,
    RuleNotInCatalogError,
)

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RuleMapping:
    """Everything a finding needs from the catalog and the Knowledge Base.

    FROZEN, because it is cached and handed to a builder. A mutable mapping shared
    across twenty findings is one accidental assignment away from stamping one
    rule's severity onto another's finding.
    """

    rule_id: str
    security_check_id: UUID
    #: The catalog row's version — `finding_instances.rule_version`.
    rule_version: str
    #: `security_checks.severity`: the DEFAULT, and the operator-editable override.
    #: See `builder.normalise_severity` for the precedence.
    catalog_severity: Severity
    catalog_confidence: Confidence
    catalog_cvss: float | None
    category: RuleCategory

    knowledge_base_row_id: UUID
    #: The human-facing article id — `KB-HDR-001`.
    knowledge_base_id: str
    #: The pinned version. See ARCHITECTURE DECISIONS.
    knowledge_base_version: str
    #: Denormalised onto the API payload but NOT onto the row — `findings.md` §3.4.
    title: str

    owasp_categories: tuple[str, ...] = ()
    cwe_ids: tuple[str, ...] = ()


class KnowledgeBaseMapper:
    """Resolves rule ids for the duration of one scan."""

    def __init__(self, session: AsyncSession) -> None:
        self._checks = SecurityCheckRepository(session)
        self._articles = KnowledgeBaseRepository(session)
        self._cache: dict[str, RuleMapping] = {}

    async def resolve(self, rule_id: str) -> RuleMapping:
        """The mapping for one rule.

        Raises `RuleNotInCatalogError` or `KnowledgeBaseArticleMissingError`. Both
        are platform data defects — see `exceptions.py` — and the engine catches
        them per candidate so one missing seed row cannot cost a scan its other
        findings.
        """
        cached = self._cache.get(rule_id)
        if cached is not None:
            return cached

        check = await self._checks.get_by_rule_id(rule_id)
        if check is None:
            raise RuleNotInCatalogError(rule_id)

        article = await self._articles.get_published_for_rule(rule_id)
        if article is None:
            raise KnowledgeBaseArticleMissingError(rule_id)

        mapping = RuleMapping(
            rule_id=rule_id,
            security_check_id=check.id,
            rule_version=check.version,
            catalog_severity=Severity(check.severity),
            catalog_confidence=Confidence(check.default_confidence),
            catalog_cvss=_as_float(check.cvss_base_score),
            category=RuleCategory(check.category),
            knowledge_base_row_id=article.id,
            knowledge_base_id=article.kb_id,
            knowledge_base_version=article.version,
            title=article.title,
            owasp_categories=tuple(check.owasp_categories or ()),
            cwe_ids=tuple(check.cwe_ids or ()),
        )
        self._cache[rule_id] = mapping
        return mapping

    @property
    def resolved_count(self) -> int:
        """Distinct rules resolved. Reported in the engine's summary.

        Useful in support: a scan that produced twelve findings from five rules
        made five pairs of queries, not twelve.
        """
        return len(self._cache)


def _as_float(value: float | Decimal | None) -> float | None:
    """`Numeric(3, 1)` reads back as `Decimal`, and the column is annotated `float`.

    The mismatch is a known model-level carry-forward from Step 13. Converting here
    keeps it from spreading: a `Decimal` compared against a rule's float CVSS is
    the same defect the seed reconciler hit, where `Decimal("3.1") != 3.1` reported
    eleven unchanged rows as changed on every run.
    """
    return None if value is None else float(value)


__all__ = ["KnowledgeBaseMapper", "RuleMapping"]
