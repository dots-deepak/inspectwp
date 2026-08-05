"""ScoreService — serving a stored score.

PURPOSE
    Answer the three score endpoints from data that was computed at scan time.

RESPONSIBILITIES
    Ownership, the lookups a payload needs, and trend derivation. It computes no
    score — `ScoreEngine` did that when the scan completed.

ARCHITECTURE DECISIONS

    READING NEVER RECOMPUTES.
    Every score served here was computed once, by the algorithm version the scan
    cites, and stored. `finding_instances.md` §11: "Historical reports must always
    display the stored snapshot rather than recalculating risk using newer rules."

    A scan from before Step 22 has null score columns and no stored breakdown. It
    returns nulls and an empty category list rather than being scored retroactively —
    a retroactive score would be produced by an algorithm that did not exist when the
    findings were captured, and would silently disagree with any report generated at
    the time.

    THE TREND IS DERIVED, THE SCORE IS NOT.
    A trend is a comparison BETWEEN stored scores, so deriving it at read time is
    correct and cheap: it introduces no new measurement, only arithmetic over
    measurements that already exist. `RISK_PRIORITIZATION.md` §8.1 defines every
    figure as a difference between recorded values.

    RECOMMENDATIONS ARE FILTERED BY CURRENT STATUS, NOT REORDERED.
    The stored ranking is frozen so a regenerated report matches (§5.8), and §7.4
    excludes findings the customer has since disputed. Filtering satisfies both;
    re-ranking would satisfy neither.

SECURITY CONSIDERATIONS
    * Ownership is resolved through the existing repository methods, so an unowned
      scan, website or project returns 404 rather than 403 — `AUTHORIZATION.md` §8.2.
    * No filter or parameter can widen scope: each endpoint takes one owned id.

PERFORMANCE
    A scan score is one indexed row plus, at most, two small lookups for
    recommendation titles and statuses. A website score adds one bounded history
    query. A project score is one query over the denormalized `websites` columns —
    `projects.md` §9.4: "No aggregate scans full scan history."
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.exceptions.base import NotFoundError
from app.models.enums import ScanStatus, ScanType, WebsiteStatus
from app.models.scan_session import ScanSession
from app.models.website import Website
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.project import ProjectRepository
from app.repositories.scan_session import ScanSessionRepository
from app.repositories.website import WebsiteRepository
from app.scanners.scoring.history import HISTORY_LIMIT, ScoreHistory, ScorePoint
from app.scanners.scoring.serializer import portfolio_payload, score_payload
from app.scanners.scoring.trend import ScoreTrend

logger = get_logger(__name__)


class ScoreService:
    """Score read business logic."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.scans = ScanSessionRepository(session)
        self.websites = WebsiteRepository(session)
        self.projects = ProjectRepository(session)
        self.articles = KnowledgeBaseRepository(session)

    # ── Scan ──────────────────────────────────────────────────────────

    async def scan_score(
        self, scan_id: UUID, owner_id: UUID, *, now: datetime | None = None
    ) -> dict[str, Any]:
        """One scan's stored score, with the trend as of that scan."""
        scan = await self.scans.get_owned(scan_id, owner_id)
        if scan is None:
            raise NotFoundError()
        return await self._payload_for(scan, now=now)

    # ── Website ───────────────────────────────────────────────────────

    async def website_score(
        self, website_id: UUID, owner_id: UUID, *, now: datetime | None = None
    ) -> dict[str, Any]:
        """The website's CURRENT score — its latest completed full scan.

        A website with no completed full scan returns a payload of nulls rather than
        404. `websites.md` §11.4 shows exactly that for a never-scanned website: the
        resource exists and has no measurement, which is different from not existing.
        """
        website = await self.websites.get_owned(website_id, owner_id)
        if website is None:
            raise NotFoundError()

        history = await self._history_for(website.id)
        latest = history.latest
        if latest is None:
            return score_payload(
                scan_id=None,
                website_id=website.id,
                security_score=None,
                grade=None,
                risk_level=None,
                algorithm_version=None,
                stored=None,
                findings={},
                trend=ScoreTrend(),
                computed_at=now or datetime.now(UTC),
            )

        scan = await self.scans.get_by_id(latest.scan_id)
        if scan is None:  # pragma: no cover - the history came from this table
            raise NotFoundError()
        return await self._payload_for(scan, history=history, now=now)

    # ── Project ───────────────────────────────────────────────────────

    async def project_score(
        self, project_id: UUID, owner_id: UUID, *, now: datetime | None = None
    ) -> dict[str, Any]:
        """The project's aggregate score — `projects.md` §9.3.

        READS THE DENORMALIZED WEBSITE COLUMNS, per §9.4: "Every value derives from
        the latest completed Scan Session of each website in the project, using the
        denormalized overview columns... No aggregate scans full scan history."

        `ScanService._refresh_website_overview` is what keeps those columns current;
        without it this endpoint would report an empty portfolio for websites that
        have been scanned.

        ARCHIVED WEBSITES ARE EXCLUDED. `websites.md` §10.1 makes archival mean the
        site is no longer part of the active portfolio, and including it would let a
        decommissioned site drag a project's average down permanently.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        statement = select(
            Website.id, Website.latest_security_score, Website.latest_grade
        ).where(
            Website.project_id == project.id,
            Website.deleted_at.is_(None),
            Website.status != WebsiteStatus.ARCHIVED,
        )
        rows = (await self.session.execute(statement)).all()

        scores = [int(row[1]) for row in rows if row[1] is not None]
        grades = [str(row[2]) for row in rows if row[2] is not None]

        return portfolio_payload(
            scope="project",
            scope_id=project.id,
            scores=scores,
            grades=grades,
            findings=await self._project_findings(project.id),
            websites_total=len(rows),
            websites_never_scanned=sum(1 for row in rows if row[1] is None),
            trend=None,
            computed_at=now or datetime.now(UTC),
        )

    async def _project_findings(self, project_id: UUID) -> dict[str, int]:
        """Severity counts across the latest completed full scan of each website.

        Summed from the scan sessions' own breakdown columns, which the Findings
        Engine populates from the persisted rows — so these numbers and
        `GET /findings?severity=critical` count the same things.

        `DISTINCT ON (website_id)` picks one scan per website in a single query,
        rather than one query per website.
        """
        latest = (
            select(ScanSession.id)
            .distinct(ScanSession.website_id)
            .join(Website, Website.id == ScanSession.website_id)
            .where(
                ScanSession.project_id == project_id,
                ScanSession.status == ScanStatus.COMPLETED,
                ScanSession.scan_type == ScanType.FULL_SCAN,
                Website.deleted_at.is_(None),
                Website.status != WebsiteStatus.ARCHIVED,
            )
            .order_by(ScanSession.website_id, ScanSession.completed_at.desc())
            .subquery()
        )
        statement = select(
            func.coalesce(func.sum(ScanSession.critical_count), 0),
            func.coalesce(func.sum(ScanSession.high_count), 0),
            func.coalesce(func.sum(ScanSession.medium_count), 0),
            func.coalesce(func.sum(ScanSession.low_count), 0),
            func.coalesce(func.sum(ScanSession.info_count), 0),
            func.coalesce(func.sum(ScanSession.findings_count), 0),
        ).where(ScanSession.id.in_(select(latest.c.id)))
        row = (await self.session.execute(statement)).one()
        return {
            "critical": int(row[0]),
            "high": int(row[1]),
            "medium": int(row[2]),
            "low": int(row[3]),
            "info": int(row[4]),
            "total": int(row[5]),
        }

    # ── Shared ────────────────────────────────────────────────────────

    async def _payload_for(
        self,
        scan: ScanSession,
        *,
        history: ScoreHistory | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Assemble a score payload for one scan."""
        stored = _stored_score(scan)
        series = history if history is not None else await self._history_for(scan.website_id)
        trend = ScoreTrend.from_history(series, now=now or datetime.now(UTC))

        recommendations = stored.get("recommendations") if stored else None
        titles = await self._titles_for(recommendations)
        statuses = await self._statuses_for(recommendations)

        return score_payload(
            scan_id=scan.id,
            website_id=scan.website_id,
            security_score=scan.security_score,
            grade=scan.grade,
            risk_level=scan.risk_level,
            algorithm_version=scan.score_algorithm_version,
            stored=stored,
            findings={
                "total": scan.findings_count or 0,
                "critical": scan.critical_count or 0,
                "high": scan.high_count or 0,
                "medium": scan.medium_count or 0,
                "low": scan.low_count or 0,
                "info": scan.info_count or 0,
            },
            trend=trend,
            titles=titles,
            statuses=statuses,
            scan_number=scan.scan_number,
            completed_at=scan.completed_at,
            computed_at=now or datetime.now(UTC),
        )

    async def _history_for(self, website_id: UUID) -> ScoreHistory:
        """The website's score series. One bounded, indexed query."""
        rows = await self.scans.score_history(website_id, limit=HISTORY_LIMIT)
        return ScoreHistory.from_points(
            [
                ScorePoint(
                    scan_id=row.id,
                    scan_number=row.scan_number,
                    score=int(row.security_score),
                    grade=row.grade,
                    completed_at=row.completed_at,
                    algorithm_version=row.score_algorithm_version,
                )
                for row in rows
                # Guarded although `score_history` already filters: a null here would
                # become `int(None)` and fail the whole request for one bad row.
                if row.security_score is not None and row.completed_at is not None
            ]
        )

    async def _titles_for(self, recommendations: Any) -> dict[str, str]:
        """`rule_id -> article title` for the recommended rules. One query.

        Resolved at read time rather than stored, because a title is article prose and
        `ADR-008` keeps that off a detection record. At most five rules, so one
        `IN` lookup.
        """
        if not isinstance(recommendations, list) or not recommendations:
            return {}
        rule_ids = sorted(
            {
                str(row.get("rule_id"))
                for row in recommendations
                if isinstance(row, dict) and row.get("rule_id")
            }
        )
        if not rule_ids:
            return {}
        articles = await self.articles.get_all(
            filters={"rule_id": rule_ids}, sort="-version"
        )
        titles: dict[str, str] = {}
        for article in articles:
            # Newest version first, so the first entry per rule wins.
            titles.setdefault(article.rule_id, article.title)
        return titles

    async def _statuses_for(self, recommendations: Any) -> dict[str, str]:
        """`finding_id -> current status`, so §7.4's exclusion can be applied.

        The stored ranking was frozen at scan time and cannot know that a finding has
        since been disputed or fixed. This is the one piece of CURRENT state a score
        payload reads, and it filters rather than reorders.
        """
        if not isinstance(recommendations, list) or not recommendations:
            return {}
        ids = [
            row.get("finding_id")
            for row in recommendations
            if isinstance(row, dict) and row.get("finding_id")
        ]
        if not ids:
            return {}

        from app.models.finding_instance import FindingInstance

        statement = select(FindingInstance.id, FindingInstance.status).where(
            FindingInstance.id.in_([UUID(str(value)) for value in ids])
        )
        rows = (await self.session.execute(statement)).all()
        return {str(row[0]): str(getattr(row[1], "value", row[1])) for row in rows}


def _stored_score(scan: ScanSession) -> dict[str, Any] | None:
    """`rule_execution_summary["score"]`, or None for a scan scored before Step 22."""
    summary = scan.rule_execution_summary
    if not isinstance(summary, dict):
        return None
    stored = summary.get("score")
    return stored if isinstance(stored, dict) else None


__all__ = ["ScoreService"]
