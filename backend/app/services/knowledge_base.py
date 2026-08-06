"""KnowledgeBaseService — published security guidance.

PURPOSE
    `docs/04_API/knowledge_base.md` §7–§8: list articles, retrieve the current
    version, list versions, retrieve a specific version.

RESPONSIBILITIES
    Enforce the published-only rule, assemble §7.3's nested objects from the stored
    columns, and derive the version fields. It authors nothing and publishes
    nothing.

CLEAN ARCHITECTURE
    Service layer. `KnowledgeBaseRepository` owns row access.

ARCHITECTURE DECISIONS

    PUBLISHED-ONLY IS ENFORCED HERE, NOT IN THE ROUTE.
    §66: non-administrator callers "see published articles only, regardless of any
    `status` filter they supply." Putting the filter in the service means every
    entry point inherits it — a future `GET /findings/{id}/guidance` that reuses
    this service cannot forget it, which is exactly how draft guidance reaches a
    customer. §68: "Draft security guidance is unreviewed. Publishing it early
    would put unverified remediation advice in front of users."

    AN UNPUBLISHED ARTICLE IS A 404 WITH ITS OWN CODE, NOT A FILTERED-OUT ROW.
    A lookup by identifier distinguishes "no such article" from "exists, not
    published" internally, so the logs can tell the difference, while both return
    404 to the client. §596: publishing state is internal editorial workflow.

    AN AUTHORED NUMBERED LIST IS PARSED; PROSE IS PUBLISHED WHOLE.
    `_numbered` splits `remediation` and `verification_steps` on a leading `N.`
    only. 19 of the 58 seeded articles write their remediation as an explicit
    numbered list, so honouring the marker publishes the author's own structure;
    the other 39 are prose and are returned intact with `steps` empty. Splitting on
    blank lines was the obvious alternative and is destructive — a step's indented
    code block is separated from its instruction by a blank line, so that split
    detaches every command from the sentence explaining it.

    `is_current_version` IS COMPUTED FROM THE PUBLISHED SET, NOT FROM A FLAG.
    The newest published version of a rule's article is the current one. A boolean
    column would need updating on every publish and would be wrong the first time
    that transaction failed halfway.

SECURITY CONSIDERATIONS
    * Public and unauthenticated (§58). Safe because the resource has no ownership
      dimension: §60, this is "general security guidance, not customer data".
    * `author` is never read. §355.
    * `internal_notes` does not exist on this entity, and the rule's is not joined.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.exceptions.knowledge_base import (
    KnowledgeBaseNotFoundError,
    KnowledgeBaseNotPublishedError,
    KnowledgeBaseVersionNotFoundError,
)
from app.models.enums import KnowledgeBaseStatus
from app.models.knowledge_base import KnowledgeBase
from app.models.security_check import SecurityCheck
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.security_check import SecurityCheckRepository
from app.schemas.knowledge_base import (
    ArticleSummary,
    HostingGuide,
    KnowledgeBaseArticle,
    Reference,
    Remediation,
    Verification,
    VersionCollection,
    VersionSummary,
)

logger = get_logger(__name__)


#: §7.4's permitted sources, keyed by the host that identifies them.
#:
#: DERIVED FROM THE HOST, WHICH IS NOT AN INFERENCE — the host of an authoritative
#: URL IS its source. `owasp.org` is OWASP. Anything unrecognised is "Vendor",
#: which §7.4's last permitted category ("vendor documentation") covers, rather
#: than being dropped: a reference the reader can click is worth more than silence.
_SOURCE_BY_HOST: tuple[tuple[str, str], ...] = (
    ("owasp.org", "OWASP"),
    ("cwe.mitre.org", "MITRE"),
    ("cve.mitre.org", "MITRE"),
    ("mitre.org", "MITRE"),
    ("rfc-editor.org", "IETF"),
    ("datatracker.ietf.org", "IETF"),
    ("ietf.org", "IETF"),
    ("developer.mozilla.org", "MDN"),
    ("w3.org", "W3C"),
    ("wordpress.org", "WordPress.org"),
    ("nist.gov", "NIST"),
    ("pcisecuritystandards.org", "PCI SSC"),
)


class KnowledgeBaseService:
    """`/knowledge-base` — list, retrieve, version."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.articles = KnowledgeBaseRepository(session)
        self.checks = SecurityCheckRepository(session)

    # ── Retrieval ──────────────────────────────────────────────────────

    async def list_articles(self) -> list[ArticleSummary]:
        """§8 — published articles, metadata only.

        UNPAGINATED, on the same closed-set argument as the rule catalog: one
        article per rule, growing by release rather than by user action. Summaries
        rather than full articles because a remediation object with eleven hosting
        guides is not something fifty rows should each carry.
        """
        rows = await self._published_rows()
        summaries: list[ArticleSummary] = []
        for row in rows:
            check = await self.checks.get_by_rule_id(row.rule_id)
            current = await self._current_version(row.rule_id)
            summaries.append(
                ArticleSummary(
                    knowledge_base_id=row.kb_id,
                    rule_id=row.rule_id,
                    version=row.version,
                    slug=row.slug,
                    status=str(row.status),
                    title=row.title,
                    short_description=row.short_description,
                    severity=str(check.severity) if check is not None else "info",
                    category=str(check.category) if check is not None else "unknown",
                    owasp_category=self._first(row.owasp_references),
                    cwe_id=self._first(row.cwe_references),
                    is_current_version=row.version == current,
                    published_at=row.published_at,
                    updated_at=row.updated_at,
                )
            )
        return summaries

    async def get_current(self, kb_id: str) -> KnowledgeBaseArticle:
        """§8.1 — the current published version.

        THE TWO 404s ARE DISTINGUISHED INTERNALLY AND IDENTICAL TO THE CLIENT.
        An unknown identifier and an unpublished article both return 404, with
        different codes so the logs can tell them apart — but neither response
        confirms that an unpublished article exists (§596).
        """
        row = await self.articles.get_by_kb_id(kb_id.upper())
        if row is None:
            raise KnowledgeBaseNotFoundError()
        if row.status != KnowledgeBaseStatus.PUBLISHED:
            logger.info("knowledge_base.unpublished_requested", kb_id=kb_id, status=str(row.status))
            raise KnowledgeBaseNotPublishedError()
        return await self._serialize(row)

    async def get_version(self, kb_id: str, version: str) -> KnowledgeBaseArticle:
        """§8.2 — one specific version, immutable.

        A DEPRECATED VERSION IS STILL SERVED. §74: historical findings keep
        referencing the version used when they were detected, so refusing to serve
        a superseded version would break every report that cites one. Only DRAFT
        and REVIEW are withheld — those were never published at all.
        """
        row = await self.articles.get_by_kb_id(kb_id.upper(), version=version)
        if row is None:
            # The article may exist at another version. Distinguishing the two
            # tells the client whether to fix the id or list the versions.
            if await self.articles.get_by_kb_id(kb_id.upper()) is None:
                raise KnowledgeBaseNotFoundError()
            raise KnowledgeBaseVersionNotFoundError()
        if row.status in (KnowledgeBaseStatus.DRAFT, KnowledgeBaseStatus.REVIEW):
            raise KnowledgeBaseNotPublishedError()
        return await self._serialize(row)

    async def list_versions(self, kb_id: str) -> VersionCollection:
        """§8.3 — every version of one article."""
        anchor = await self.articles.get_by_kb_id(kb_id.upper())
        if anchor is None:
            raise KnowledgeBaseNotFoundError()

        rows = await self.articles.list_versions(anchor.rule_id)
        visible = [
            row
            for row in rows
            if row.status not in (KnowledgeBaseStatus.DRAFT, KnowledgeBaseStatus.REVIEW)
        ]
        if not visible:
            raise KnowledgeBaseNotPublishedError()

        current = await self._current_version(anchor.rule_id)
        return VersionCollection(
            knowledge_base_id=anchor.kb_id,
            rule_id=anchor.rule_id,
            current_version=current,
            data=[
                VersionSummary(
                    version=row.version,
                    status=str(row.status),
                    # Recorded at publish time by `POST /admin/knowledge-base/
                    # {kb_id}/publish` (§10.3). Still `null` for the 58 seeded
                    # articles, which were inserted before the columns existed —
                    # honest, because nobody wrote a change summary for them and
                    # inventing one would put fabricated provenance on published
                    # security guidance.
                    change_type=row.change_type,
                    change_summary=row.change_summary,
                    published_at=row.published_at,
                    is_current_version=row.version == current,
                )
                for row in visible
            ],
        )

    # ── Helpers ────────────────────────────────────────────────────────

    async def _published_rows(self) -> list[KnowledgeBase]:
        """Published only — §66, enforced in one place.

        See the module docstring: in the service rather than the route, so no
        future caller can omit it.
        """
        return await self.articles.get_all(
            filters={"status": KnowledgeBaseStatus.PUBLISHED}, sort="kb_id"
        )

    async def _current_version(self, rule_id: str) -> str | None:
        """The newest PUBLISHED version of a rule's article.

        Computed rather than flagged. A `is_current` column would need updating on
        every publish and would be wrong the first time that transaction failed
        partway through — leaving either two current versions or none.
        """
        published = await self.articles.get_published_for_rule(rule_id)
        return published.version if published is not None else None

    @staticmethod
    def _first(values: list[str] | None) -> str | None:
        """§7.1 types `owasp_category` and `cwe_id` as single strings."""
        return values[0] if values else None

    @staticmethod
    def _lines(text: str | None) -> list[str]:
        """Split authored text into non-empty lines.

        USED ONLY FOR `common_causes`, which §7.1 types as an array and the column
        stores as short prose. Not used for anything containing a code block — see
        `_numbered` for why line-splitting is destructive there.
        """
        if not text:
            return []
        return [line.strip() for line in text.splitlines() if line.strip()]

    @staticmethod
    def _numbered(text: str | None) -> tuple[str, list[str]]:
        """Return `(summary, steps)`, splitting ONLY on an explicit numbered list.

        WHY THIS IS PARSING AND NOT GUESSING. 19 of the 58 seeded articles author
        their remediation as `1. … 2. … 3. …`; the other 39 are prose. A leading
        `N.` at the start of a line is a structure the author deliberately wrote,
        so honouring it publishes their list. Where there is no such marker the
        text is returned whole and `steps` is empty — a remediation cut at a
        guessed boundary can be followed halfway and believed complete.

        SPLITTING ON BLANK LINES WOULD HAVE BEEN WRONG, and this is the concrete
        reason: a step often contains an indented code block separated from its
        prose by a blank line —

            3. Verify the chain before you consider it done:

                   dig +dnssec example.com

        — so a blank-line split detaches the command from the instruction that
        explains it. Anchoring on `N.` keeps each step whole, code included.

        TWO MARKERS ARE REQUIRED, not one. A single `1.` is as likely to be a
        sentence beginning with a version number or a figure reference as the start
        of a list, and a one-item list is not a list.
        """
        if not text:
            return "", []

        marker = re.compile(r"^[ \t]*(\d+)\.[ \t]+", re.MULTILINE)
        matches = list(marker.finditer(text))
        if len(matches) < 2:
            return text.strip(), []

        lead = text[: matches[0].start()].strip()
        steps: list[str] = []
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            # From after the `N. ` marker to the start of the next one. `rstrip`
            # only — leading indentation inside a step is part of its code block.
            step = text[match.end() : end].rstrip()
            if step:
                steps.append(step)

        # The lead paragraph when the author wrote one, else the first step as the
        # summary line. `summary` is required by §7.3 and must say something.
        return (lead or steps[0]), steps

    @classmethod
    def _references(cls, urls: list[str] | None) -> list[Reference]:
        """§7.4 — every reference carries a `source`.

        The host determines it. `title` falls back to the URL because none is
        stored, and a clickable reference beats an invented title.
        """
        references: list[Reference] = []
        for url in urls or []:
            host = (urlparse(url).hostname or "").lower()
            source = next(
                (name for suffix, name in _SOURCE_BY_HOST if host.endswith(suffix)),
                # §7.4's final permitted category. Not dropped — a reference the
                # reader can open is worth more than a shorter list.
                "Vendor",
            )
            references.append(Reference(title=url, url=url, source=source))
        return references

    @staticmethod
    def _hosting_guides(stored: dict[str, object] | None) -> list[HostingGuide]:
        """§7.3's guides, from the `hosting_specific_fixes` JSONB.

        Accepts both shapes the column could hold — a mapping of environment to
        instructions, and a list of objects — because nothing has written to it yet
        and the first author should not be blocked by a parser that assumed one.
        Anything unrecognised yields an empty list rather than raising: a malformed
        guide must not take down the article that carries it.
        """
        if not stored:
            return []
        guides: list[HostingGuide] = []
        if isinstance(stored, dict):
            for environment, value in stored.items():
                if isinstance(value, str):
                    guides.append(HostingGuide(environment=environment, instructions=value))
                elif isinstance(value, dict):
                    instructions = value.get("instructions")
                    if isinstance(instructions, str):
                        example = value.get("example")
                        guides.append(
                            HostingGuide(
                                environment=environment,
                                instructions=instructions,
                                example=example if isinstance(example, str) else None,
                            )
                        )
        return guides

    async def _serialize(self, row: KnowledgeBase) -> KnowledgeBaseArticle:
        """Assemble §7.1's fields."""
        check: SecurityCheck | None = await self.checks.get_by_rule_id(row.rule_id)
        current = await self._current_version(row.rule_id)

        remediation_summary, remediation_steps = self._numbered(row.remediation)
        remediation = Remediation(
            summary=remediation_summary,
            estimated_fix_time=(
                f"{row.estimated_fix_minutes} Minutes"
                if row.estimated_fix_minutes is not None
                else None
            ),
            difficulty=row.fix_difficulty,
            # §7.3 lists `required_skills`; no column holds it. Empty rather than
            # guessed from the difficulty — "Easy" does not tell you whether the
            # reader needs a hosting panel or a terminal.
            required_skills=[],
            steps=remediation_steps,
            best_practice=row.best_practices,
            hosting_guides=self._hosting_guides(row.hosting_specific_fixes),
            common_mistakes=[],
        )

        verification_summary, verification_steps = self._numbered(row.verification_steps)

        return KnowledgeBaseArticle(
            knowledge_base_id=row.kb_id,
            rule_id=row.rule_id,
            version=row.version,
            slug=row.slug,
            status=str(row.status),
            title=row.title,
            short_description=row.short_description,
            summary=row.summary,
            technical_explanation=row.technical_explanation,
            detection_logic_summary=row.detection_logic_summary,
            common_causes=self._lines(row.common_causes),
            # §7.1's `business_impact` / `technical_impact`; the columns predate
            # those names. `../03_DATABASE/knowledge_base.md` named them for the
            # kind of risk, the API for the kind of consequence.
            business_impact=row.business_risk,
            technical_impact=row.security_risk,
            user_impact=row.user_impact,
            compliance_impact=row.compliance_impact,
            # From the rule — see the schema module. An article claiming a severity
            # the rule does not would contradict every finding that cites it.
            severity=str(check.severity) if check is not None else "info",
            cvss_score=float(row.cvss_score) if row.cvss_score is not None else None,
            cvss_vector=check.cvss_vector if check is not None else None,
            owasp_category=self._first(row.owasp_references),
            cwe_id=self._first(row.cwe_references),
            compliance_mappings=sorted(row.compliance_mappings or {}),
            remediation=remediation,
            verification=Verification(
                summary=verification_summary or "Re-run a scan to confirm the fix.",
                steps=verification_steps,
            ),
            references=self._references(row.external_references),
            # §7.1 marks both nullable. No column holds either, and deriving
            # "related" from a shared category would publish a guess as a curated
            # link — a reader following it to an unrelated check loses trust in
            # every other link on the page.
            related_checks=[],
            tags=[],
            is_current_version=row.version == current,
            current_version=current or row.version,
            published_at=row.published_at,
            # No column. `POST /admin/knowledge-base/{kb_id}/deprecate` is where it
            # would be recorded, and that endpoint is not built.
            deprecated_at=None,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


__all__ = ["KnowledgeBaseService"]
