"""ScanComparisonService — serving a comparison of two scans.

PURPOSE
    Answer the comparison endpoints: resolve ownership, run the engine, resolve titles, and
    shape the payload.

RESPONSIBILITIES
    Ownership and the one read-side lookup the payload needs. Every classification belongs
    to the verification package.

WHY NOT `VerificationService`
    That name is taken, by Step 8's website-ownership verification — a different thing
    entirely, and one a reader would confuse this with. `scan_sessions.md` §5's
    `verification_scan` and `websites.md` §8's ownership verification share a word and
    nothing else; keeping the module names apart is what stops the next contributor
    importing the wrong one.

ARCHITECTURE DECISIONS

    ONE IMPLEMENTATION, THREE ENDPOINTS.
    `scans.md` §11.1 is explicit about why: "the comparison logic must match what
    Verification Reports contain (`reports.md` §9). One implementation guarantees the
    dashboard and the report agree." So the documented `/comparison` route and both of the
    Step 24 brief's paths call the same method, and Step 24's report will too.

    TITLES ARE RESOLVED IN ONE QUERY FOR THE WHOLE COMPARISON.
    A finding carries no title (`findings.md` §3.4 resolves it at read time), and a
    comparison mentions at most a few dozen rules. One `IN` lookup rather than one per
    entry — the same N+1 the findings service's context batching exists to avoid.

    THE TITLE COMES FROM THE NEWEST PUBLISHED ARTICLE, a deliberate exception to version
    pinning. §3.4: "Titles are stable across article versions... A title change large
    enough to matter is itself a major version." A comparison lists one rule that may be
    pinned to two different article versions across the two scans, and showing the same
    rule under two different names in one payload would read as two different issues.

SECURITY CONSIDERATIONS
    * Ownership is resolved by the engine through `ScanSessionRepository.get_owned`, so an
      unowned scan is answered 404 rather than 403 — `AUTHORIZATION.md` §8.2.
    * BOTH scans are checked, not only the one in the path. Comparing an owned scan against
      another tenant's would otherwise leak their findings through the `resolved` and
      `introduced` groups.

PERFORMANCE
    Per request: two indexed scan lookups, two findings queries, one bounded history query,
    one bounded timeline query, one title lookup. The response is cacheable for five
    minutes because both scans are immutable — a cached comparison can never be
    stale-but-wrong.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.scanners.verification.comparator import ComparisonResult
from app.scanners.verification.engine import VerificationEngine
from app.scanners.verification.serializer import comparison_payload

logger = get_logger(__name__)


class ScanComparisonService:
    """Scan comparison business logic."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.engine = VerificationEngine(session)
        self.articles = KnowledgeBaseRepository(session)

    async def compare(
        self,
        *,
        current_scan_id: UUID,
        owner_id: UUID,
        baseline_scan_id: UUID | None = None,
        include_timeline: bool = True,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Compare a scan against a baseline and return §11.3's payload.

        `baseline_scan_id` defaults to the previous completed scan of the same website, per
        §11.2's parameter table.
        """
        result = await self.engine.compare(
            current_scan_id=current_scan_id,
            owner_id=owner_id,
            baseline_scan_id=baseline_scan_id,
            include_timeline=include_timeline,
        )
        return comparison_payload(
            result,
            titles=await self._titles_for(result),
            computed_at=now or datetime.now(UTC),
            include_timeline=include_timeline,
        )

    async def _titles_for(self, result: ComparisonResult) -> dict[str, str]:
        """`rule_id -> article title` for every rule the comparison mentions. ONE query.

        Collected from all six groups, because a rule can appear in only one of them and a
        missing title would render an entry labelled with a bare rule id beside entries
        that have names.
        """
        rule_ids: set[str] = set()
        for finding in (
            *result.diff.resolved,
            *result.diff.introduced,
            *result.diff.reappeared,
            *result.diff.unavailable,
            *result.diff.excluded,
        ):
            rule_ids.add(str(getattr(finding, "rule_id", "")))
        for item in result.diff.persisting:
            rule_ids.add(item.pair.rule_id)
        rule_ids.discard("")

        if not rule_ids:
            return {}

        articles = await self.articles.get_all(
            filters={"rule_id": sorted(rule_ids)}, sort="-version"
        )
        titles: dict[str, str] = {}
        for article in articles:
            # Newest version first, so the first entry per rule wins — see ARCHITECTURE
            # DECISIONS for why the title is not version-pinned.
            titles.setdefault(article.rule_id, article.title)
        return titles


__all__ = ["ScanComparisonService"]
