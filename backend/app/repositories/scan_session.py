"""ScanSessionRepository — data access for `scan_sessions`.

WHY IT EXISTS
    Scan sessions are IMMUTABLE historical records (ADR-010,
    DATABASE_SCHEMA.md §16), and immutability has to be enforced somewhere
    concrete. This repository is that place for reads and writes: it offers no
    method that edits a completed scan.

RESPONSIBILITY
    Row access for `scan_sessions`. It does NOT execute scans, compute security
    scores, decide scan types, or enqueue Celery tasks.

CLEAN ARCHITECTURE
    Data layer. The scan PIPELINE (Step 11) orchestrates; this stores what the
    pipeline produced.

BEST PRACTICES
    Status transitions are expressed as narrow, named methods rather than a
    general `update(status=...)`, so the set of legal writes is enumerable by
    reading this file.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.models.enums import ScanStatus, ScanType
from app.models.scan_session import ScanSession
from app.repositories.base import BaseRepository
from app.repositories.pagination import Page

#: Scans that have reached a terminal state. Nothing here may be modified —
#: DATABASE_SCHEMA.md §16: "Historical data must never be overwritten. New
#: scans always create new records."
TERMINAL_STATUSES = frozenset(
    {ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.CANCELLED, ScanStatus.TIMED_OUT}
)

#: Scans occupying capacity. Used for the concurrency ceiling in
#: docs/08_SECURITY/RATE_LIMITING.md §7.2.
ACTIVE_STATUSES = frozenset({ScanStatus.PENDING, ScanStatus.QUEUED, ScanStatus.RUNNING})


class ScanSessionRepository(BaseRepository[ScanSession]):
    model = ScanSession
    #: PAGINATION.md §8.1 — "Scan history reads newest-first".
    default_sort = "-started_at"
    #: `idx_scan_sessions_started_at`, `_completed_at`, `_status`, `_scan_type`,
    #: `_security_score`.
    sortable_fields = frozenset(
        {
            "created_at",
            "started_at",
            "completed_at",
            "status",
            "scan_type",
            "security_score",
            "scan_number",
            "id",
        }
    )

    def _owned_select(self, owner_id: UUID):
        """A SELECT joined up the ownership chain to one owner.

        `scan_sessions -> websites -> projects.owner_id`, matching
        AUTHENTICATION.md §13.1's resolution path. The join is what isolates
        tenants; a `project_id` equality check alone would not, since
        `project_id` is denormalized and a caller could supply any value.

        Excludes scans whose website or project was soft-deleted — a scan under
        a deleted website must not surface in a collection.
        """
        from app.models.project import Project
        from app.models.website import Website

        return (
            self._base_select()
            .join(Website, ScanSession.website_id == Website.id)
            .join(Project, Website.project_id == Project.id)
            .where(
                Project.owner_id == owner_id,
                Project.deleted_at.is_(None),
                Website.deleted_at.is_(None),
            )
        )

    async def get_owned(self, scan_id: UUID, owner_id: UUID) -> ScanSession | None:
        """Fetch a scan only if the caller owns it, through the chain.

        Returning None for both "not yours" and "does not exist" is what makes
        §7's 404-only error table implementable.
        """
        statement = self._owned_select(owner_id).where(ScanSession.id == scan_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def list_for_owner(
        self,
        owner_id: UUID,
        *,
        filters: dict[str, Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[ScanSession]:
        """Paginated scans across every website the caller owns."""
        statement = self._owned_select(owner_id)
        statement = self._apply_filters(statement, filters)
        return await self._paginate_statement(
            statement,
            filters={"owner_id": owner_id, **(filters or {})},
            sort=sort,
            cursor=cursor,
            limit=limit,
            include_total=include_total,
        )

    async def find_active_for_website(self, website_id: UUID) -> ScanSession | None:
        """The website's in-flight scan, if any — scans.md §5.4 gate 5.

        Backed by the partial index `idx_scan_sessions_active`, whose predicate
        is exactly this status set. The index stays tiny because the gate it
        serves keeps the set tiny — at most one active scan per website.

        ADVISORY, NOT ATOMIC. Two concurrent creates can both see no active
        scan. Closing that fully needs a row lock on the website, which
        RATE_LIMITING.md §13 specifies for the quota gates; the consequence
        here is bounded — two scans of one site, which the per-domain ceiling
        then limits anyway — so the lock is deferred with the quota work rather
        than added piecemeal.
        """
        rows = await self.get_all(
            filters={"website_id": website_id, "status": list(ACTIVE_STATUSES)},
            limit=1,
        )
        return rows[0] if rows else None

    async def list_for_website(
        self,
        website_id: UUID,
        *,
        status: ScanStatus | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[ScanSession]:
        """Paginated scan history for one website.

        THE CANONICAL CASE FOR KEYSET PAGINATION. Scan sessions are append-only
        and arrive while a user is paging; with OFFSET, a scan completing
        mid-traversal shifts the window and the user silently re-reads rows
        they have already seen. The cursor names a position, so new scans
        cannot disturb an iteration in progress (PAGINATION.md §2).
        """
        filters: dict[str, object] = {"website_id": website_id}
        if status is not None:
            filters["status"] = status
        return await self.paginate(
            filters=filters, sort=sort, cursor=cursor, limit=limit, include_total=include_total
        )

    async def get_latest_for_website(self, website_id: UUID) -> ScanSession | None:
        """The most recent COMPLETED scan.

        Completed only. A running scan has no security score and partial
        counts, so surfacing it on a dashboard would show a score that changes
        under the user and then changes again — reporting.md's ordering rules
        exist to prevent exactly that.
        """
        statement = (
            self._base_select()
            .where(
                ScanSession.website_id == website_id,
                ScanSession.status == ScanStatus.COMPLETED,
            )
            .order_by(ScanSession.started_at.desc(), ScanSession.id.desc())
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def next_scan_number(self, website_id: UUID) -> int:
        """The next per-website sequence number.

        `scan_number` is human-facing ("Scan #26") and is per website rather
        than global, so a customer's numbering does not jump when other
        tenants scan.

        NOT SAFE UNDER CONCURRENCY ON ITS OWN. Two simultaneous scans of one
        website can both read the same maximum. The unique constraint on
        `(website_id, scan_number)` is what actually prevents duplicates — the
        loser gets a `ResourceConflictError` and retries.

        This is intentional. A `SELECT ... FOR UPDATE` would serialize scan
        creation per website, and the per-domain concurrency cap already limits
        that to 2 (RATE_LIMITING.md §7.2), so the contention is negligible and
        the lock would cost more than it saves.
        """
        statement = select(func.coalesce(func.max(ScanSession.scan_number), 0)).where(
            ScanSession.website_id == website_id
        )
        result = await self.session.execute(statement)
        return int(result.scalar_one()) + 1

    async def count_active_for_website(self, website_id: UUID) -> int:
        """Scans currently occupying capacity for a website."""
        statement = select(func.count(ScanSession.id)).where(
            ScanSession.website_id == website_id,
            ScanSession.status.in_(tuple(ACTIVE_STATUSES)),
        )
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def count_active_for_domain(self, normalized_domain: str) -> int:
        """Active scans against a DOMAIN, across every tenant.

        Feeds the per-domain concurrency ceiling in RATE_LIMITING.md §7.2.

        JOINS TO `websites` RATHER THAN FILTERING BY `website_id` because the
        ceiling protects the scanned SERVER, and one server is one domain
        regardless of how many customers registered it. Counting per website
        would let N tenants each run the permitted 2 concurrent scans, putting
        2N simultaneous scans on a third party who agreed to none of it.
        """
        from app.models.website import Website

        statement = (
            select(func.count(ScanSession.id))
            .join(Website, ScanSession.website_id == Website.id)
            .where(
                Website.normalized_domain == normalized_domain.strip().lower(),
                ScanSession.status.in_(tuple(ACTIVE_STATUSES)),
            )
        )
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def count_since_for_domain(self, normalized_domain: str, since: datetime) -> int:
        """Scans started against a domain since a point in time.

        The hourly half of the per-domain ceiling — 10 per hour (§7.2).
        Counts every scan regardless of outcome: a failed scan still generated
        the traffic the limit exists to bound.
        """
        from app.models.website import Website

        statement = (
            select(func.count(ScanSession.id))
            .join(Website, ScanSession.website_id == Website.id)
            .where(
                Website.normalized_domain == normalized_domain.strip().lower(),
                ScanSession.started_at >= since,
            )
        )
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def mark_running(self, scan: ScanSession) -> ScanSession:
        """Move a queued scan to RUNNING and stamp `started_at`.

        A NARROW METHOD RATHER THAN `update(status=...)`, deliberately. Every
        legal state change is one named method, so the complete set of mutations
        a scan can undergo is visible by reading this file — and adding a new
        one is a code review rather than a call-site decision.
        """
        scan.status = ScanStatus.RUNNING
        scan.started_at = datetime.now(UTC)
        await self.session.flush()
        return scan

    async def previous_completed(
        self, *, website_id: UUID, before: datetime | None
    ) -> ScanSession | None:
        """The completed scan immediately before `before` for one website.

        §11.2's default comparison baseline: "the previous completed scan of the same
        website".

        ORDERED BY COMPLETION TIME, NOT SCAN NUMBER. The two almost always agree, but two
        scans queued together can complete out of order, and "the scan before this one"
        means the one whose results the customer saw last. `scan_number` breaks the tie so
        the ordering is total and a comparison is reproducible.

        VERIFICATION SCANS ARE INCLUDED, unlike `score_history`. §11.5 permits comparing
        one — "only verified rules are compared" — and excluding them would mean a customer
        who verified a fix and then compared could not see the verification they just ran.
        The narrowing is done by the diff, which reports rules that did not run rather than
        counting them as fixed.
        """
        statement = (
            self._base_select()
            .where(
                ScanSession.website_id == website_id,
                ScanSession.status == ScanStatus.COMPLETED,
            )
            .order_by(ScanSession.completed_at.desc(), ScanSession.scan_number.desc())
            .limit(1)
        )
        if before is not None:
            statement = statement.where(ScanSession.completed_at < before)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def score_history(
        self, website_id: UUID, *, limit: int = 180
    ) -> list[ScanSession]:
        """Completed FULL scans that produced a score, OLDEST FIRST.

        THE INPUT TO EVERY TREND. Three filters, and each one prevents a specific
        wrong trend line:

          * `status = completed` — a failed scan observed part of the site.
          * `scan_type = full_scan` — a VERIFICATION scan runs one rule
            (`RULE_ENGINE.md` §18), so its score describes one rule rather than the
            site. Plotting it would show a website that verified a single header fix
            as having collapsed, then "recovered" on the next full scan.
          * `security_score IS NOT NULL` — a null score means "not measured", and
            `scan_sessions.py` is explicit that conflating it with zero "tells a
            customer their site scored zero when it was never measured".

        The filters live HERE rather than in the caller so no future consumer of a
        trend can forget one. Ordered ascending because history reads forwards, and
        `ScoreHistory` sorts defensively anyway.

        `limit` bounds a history that grows without end. Applied to the NEWEST rows
        and then reversed, so a website scanned daily for two years yields its most
        recent window rather than its first.
        """
        statement = (
            self._base_select()
            .where(
                ScanSession.website_id == website_id,
                ScanSession.status == ScanStatus.COMPLETED,
                ScanSession.scan_type == ScanType.FULL_SCAN,
                ScanSession.security_score.isnot(None),
            )
            .order_by(ScanSession.completed_at.desc(), ScanSession.scan_number.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return list(reversed(result.scalars().all()))

    async def mark_completed(self, scan: ScanSession, **results: object) -> ScanSession:
        """Record a terminal result.

        THIS IS THE LAST WRITE A SCAN EVER RECEIVES. After it, the row is
        immutable per ADR-010, and the enforcement is architectural rather than
        procedural: no API endpoint exists that can reach a completed scan,
        so no role, plan, or future permission grant can modify one
        (docs/08_SECURITY/AUTHORIZATION.md §7.3).

        `duration_ms` is derived here rather than by the caller so that every
        scan measures the same interval the same way.
        """
        scan.completed_at = datetime.now(UTC)
        if scan.started_at is not None:
            delta = scan.completed_at - scan.started_at
            scan.duration_ms = int(delta.total_seconds() * 1000)
        for key, value in results.items():
            setattr(scan, key, value)
        await self.session.flush()
        return scan


__all__ = ["ACTIVE_STATUSES", "TERMINAL_STATUSES", "ScanSessionRepository"]
