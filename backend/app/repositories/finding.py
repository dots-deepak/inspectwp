"""FindingRepository — data access for `finding_instances`.

WHY IT EXISTS
    Findings are the highest-volume table in the system: every scan of every
    website produces rows, and they are never deleted (DATABASE_SCHEMA.md §12,
    §16). A findings history is the first table to become large, so its query
    shapes have to be deliberate rather than incidental.

    It also carries the most sensitive column in the schema — `evidence` —
    which holds fragments of the scanned site's responses.

RESPONSIBILITY
    Row access for `finding_instances`. It does NOT detect anything, assign
    severity, compute scores, generate remediation, or call AI. Detection is
    the scanner's (Steps 8-12); remediation lives in the knowledge base.

CLEAN ARCHITECTURE
    Data layer. It is the boundary the AI layer reads THROUGH and never writes
    back through — docs/06_AI/AI_ARCHITECTURE.md is explicit that AI must never
    create, modify, or delete findings. There is no AI-facing write path here,
    which is what makes that guarantee structural.

BEST PRACTICES
    The default sort follows RISK order rather than alphabetical, because the
    enum's declaration order is the order a user should act in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, case, func, or_, select

from app.models.enums import (
    Confidence,
    FindingStatus,
    RuleCategory,
    ScanStatus,
    ScanType,
    Severity,
)
from app.models.finding_instance import FindingInstance
from app.models.project import Project
from app.models.scan_session import ScanSession
from app.models.security_check import SecurityCheck
from app.models.website import Website
from app.repositories.base import BaseRepository
from app.repositories.pagination import Page

#: Risk order for sorting — critical first, info last.
#:
#: PAGINATION.md §8.1: "Severity sorting follows the enum's risk order —
#: `critical`, `high`, `medium`, `low`, `info` — not alphabetical order."
#: Alphabetically, `critical` sorts after `info`, which would put the most
#: urgent findings at the bottom of the first page.
SEVERITY_RANK: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
    Severity.INFO: 4,
}

#: The four unresolved lifecycle states — docs/04_API/FILTERING_AND_SORTING.md §5.4.2.
#:
#: Imported from `lifecycle.py` would be circular: the scanner's lifecycle module
#: imports the model, and this is the data layer beneath both. The two definitions
#: are pinned to each other by `test_open_statuses_agree_across_layers`, so a fifth
#: open state cannot be added to one and forgotten in the other.
OPEN_STATUS_VALUES: tuple[FindingStatus, ...] = (
    FindingStatus.DETECTED,
    FindingStatus.ACKNOWLEDGED,
    FindingStatus.IN_PROGRESS,
    FindingStatus.VERIFICATION,
)

CLOSED_STATUS_VALUES: tuple[FindingStatus, ...] = (
    FindingStatus.RESOLVED,
    FindingStatus.CLOSED,
    FindingStatus.FALSE_POSITIVE,
)


@dataclass(slots=True)
class FindingQuery:
    """Every predicate `GET /findings` may apply — FILTERING_AND_SORTING.md §5.4.

    A DATACLASS RATHER THAN TWENTY KEYWORD ARGUMENTS. The API layer validates and
    coerces, this layer builds SQL, and a named container is what keeps the two from
    drifting: adding a filter is one field here and one parameter there, and a
    mismatch is a type error rather than a silently ignored predicate.

    `to_hash_input()` is what binds a cursor to the query. §7.2: without it "a client
    could pass a cursor from an unfiltered findings query into a `severity=critical`
    query. The resulting page would be positionally valid and semantically
    meaningless."
    """

    #: ALWAYS SET, and applied before every other predicate — §3.5, §9.
    owner_id: UUID | None = None

    scan_session_id: UUID | None = None
    website_id: UUID | None = None
    project_id: UUID | None = None
    rule_ids: tuple[str, ...] = ()
    statuses: tuple[FindingStatus, ...] = ()
    severities: tuple[Severity, ...] = ()
    confidences: tuple[Confidence, ...] = ()
    categories: tuple[RuleCategory, ...] = ()
    owasp_categories: tuple[str, ...] = ()
    cwe_ids: tuple[str, ...] = ()

    #: "At least this serious" and "at most this serious" — §5.4.1.
    severity_gte: Severity | None = None
    severity_lte: Severity | None = None
    confidence_gte: Confidence | None = None

    cvss_gte: float | None = None
    cvss_lte: float | None = None
    detected_from: datetime | None = None
    detected_to: datetime | None = None

    #: §5.4.2's convenience filter. None means "no opinion".
    is_open: bool | None = None

    #: §8.2 — case-insensitive PREFIX over `rule_id`.
    search: str | None = None

    #: §5.6 — website- and project-scoped queries default to the latest completed
    #: scan. `True` widens to the whole history.
    include_history: bool = False

    #: Filled by the repository once resolved, so the cursor hash covers the actual
    #: scan scope rather than the request that implied it.
    _scoped_scan_ids: tuple[UUID, ...] = field(default=(), repr=False)

    def to_hash_input(self) -> dict[str, Any]:
        """Everything that narrows the result set, normalised for hashing.

        Sorted collections, so `severity=high,critical` and `severity=critical,high`
        produce one hash and are interchangeable within a traversal — §9's documented
        normalisation.
        """
        return {
            "owner_id": str(self.owner_id) if self.owner_id else None,
            "scan_session_id": str(self.scan_session_id) if self.scan_session_id else None,
            "website_id": str(self.website_id) if self.website_id else None,
            "project_id": str(self.project_id) if self.project_id else None,
            "rule_ids": sorted(self.rule_ids),
            "statuses": sorted(str(value) for value in self.statuses),
            "severities": sorted(str(value) for value in self.severities),
            "confidences": sorted(str(value) for value in self.confidences),
            "categories": sorted(str(value) for value in self.categories),
            "owasp_categories": sorted(self.owasp_categories),
            "cwe_ids": sorted(self.cwe_ids),
            "severity_gte": str(self.severity_gte) if self.severity_gte else None,
            "severity_lte": str(self.severity_lte) if self.severity_lte else None,
            "confidence_gte": str(self.confidence_gte) if self.confidence_gte else None,
            "cvss_gte": self.cvss_gte,
            "cvss_lte": self.cvss_lte,
            "detected_from": self.detected_from.isoformat() if self.detected_from else None,
            "detected_to": self.detected_to.isoformat() if self.detected_to else None,
            "is_open": self.is_open,
            "search": (self.search or "").lower() or None,
            "include_history": self.include_history,
            "scoped_scan_ids": sorted(str(value) for value in self._scoped_scan_ids),
        }


class FindingRepository(BaseRepository[FindingInstance]):
    model = FindingInstance
    #: PAGINATION.md §8.1 — "Highest risk first, then most recent".
    default_sort = "severity,-detected_at"
    #: `idx_finding_instances_severity`, `_detected_at`, `_status`,
    #: `_confidence`, `_rule_id`, and the composites `_scan_severity`,
    #: `_scan_status`. Matches FILTERING_AND_SORTING.md §7.3 exactly.
    sortable_fields = frozenset(
        {"severity", "detected_at", "status", "confidence", "cvss_score", "rule_id", "id"}
    )

    def _severity_order(self):
        """SQL CASE mapping severity to its risk rank.

        WHY NOT ORDER BY THE ENUM COLUMN DIRECTLY. PostgreSQL orders a native
        ENUM by its DECLARATION order, which happens to be correct here — but
        relying on that couples result ordering to the physical order labels
        were added to the type. Inserting a new severity in the middle would
        require `ALTER TYPE ... ADD VALUE ... BEFORE`, and getting that wrong
        silently reorders every findings page in the product.

        An explicit CASE states the intent in the query, where it is visible.
        """
        return case(
            {member.value: rank for member, rank in SEVERITY_RANK.items()},
            value=FindingInstance.severity,
            else_=99,
        )

    async def list_for_scan(
        self,
        scan_session_id: UUID,
        *,
        severity: Severity | None = None,
        status: FindingStatus | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[FindingInstance]:
        """Paginated findings for one scan.

        `max_limit` is left at the default 100 here. PAGINATION.md §5.1 lowers
        it to 25 only when `expand=knowledge_base` is requested, because each
        expansion inlines a full article — that ceiling belongs to the API
        layer that knows whether expansion was asked for, not to this method.
        """
        filters: dict[str, object] = {"scan_session_id": scan_session_id}
        if severity is not None:
            filters["severity"] = severity
        if status is not None:
            filters["status"] = status
        return await self.paginate(
            filters=filters, sort=sort, cursor=cursor, limit=limit, include_total=include_total
        )

    async def list_for_website(
        self,
        website_id: UUID,
        *,
        status: FindingStatus | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
    ) -> Page[FindingInstance]:
        """Paginated findings across a website's entire scan history.

        Uses the denormalized `website_id` column rather than joining through
        `scan_sessions`. The column exists precisely so this query — the one
        behind the website findings view — stays a single indexed lookup
        (`idx_finding_instances_website_id`) instead of a join over the
        largest table in the schema.
        """
        filters: dict[str, object] = {"website_id": website_id}
        if status is not None:
            filters["status"] = status
        return await self.paginate(filters=filters, sort=sort, cursor=cursor, limit=limit)

    async def severity_breakdown(self, scan_session_id: UUID) -> dict[str, int]:
        """Count findings per severity for one scan.

        ONE GROUPED QUERY, not five counts. The dashboard needs all five
        numbers together, and DATABASE_SCHEMA.md §21 budgets it under 300 ms.

        Absent severities are filled with zero. A caller rendering a chart must
        not have to distinguish "no critical findings" from "the key is
        missing", and returning a sparse dict guarantees that someone
        eventually will.
        """
        statement = (
            select(FindingInstance.severity, func.count(FindingInstance.id))
            .where(FindingInstance.scan_session_id == scan_session_id)
            .group_by(FindingInstance.severity)
        )
        result = await self.session.execute(statement)
        counts = {str(severity): 0 for severity in Severity}
        for severity, total in result.all():
            counts[str(severity)] = int(total)
        return counts

    async def count_open_for_website(self, website_id: UUID) -> int:
        """Findings not yet resolved or closed.

        "Open" is defined by EXCLUSION — everything that is not terminal —
        rather than by listing the open states. Adding a new intermediate
        status (say, `deferred`) then counts as open automatically, which is
        the safe default: a new state silently disappearing from the open
        count would understate a customer's outstanding risk.
        """
        statement = select(func.count(FindingInstance.id)).where(
            FindingInstance.website_id == website_id,
            FindingInstance.status.notin_((FindingStatus.RESOLVED, FindingStatus.CLOSED)),
        )
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def find_recurring(
        self, website_id: UUID, rule_id: str, *, limit: int = 50
    ) -> list[FindingInstance]:
        """Every occurrence of one rule on one website, newest first.

        Supports the recurrence view: whether an issue was fixed and came back.
        Matches on `rule_id` — the stable string — rather than
        `security_check_id`, because the string is what survives rule
        reorganization and is what historical findings were stamped with
        (docs/09_TESTING/REGRESSION_TESTING.md §5.4 forbids renaming it).
        """
        statement = (
            self._base_select()
            .where(
                FindingInstance.website_id == website_id,
                FindingInstance.rule_id == rule_id,
            )
            .order_by(FindingInstance.detected_at.desc(), FindingInstance.id.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    # ── The Findings Engine's reconciliation queries ──────────────────

    async def open_for_website(
        self,
        website_id: UUID,
        *,
        rule_ids: list[str] | None = None,
        exclude_scan_session_id: UUID | None = None,
    ) -> list[FindingInstance]:
        """Every UNRESOLVED finding for a website, optionally limited to some rules.

        THE INPUT TO RESOLUTION. `FindingsEngine._resolve_absent` compares each row's
        fingerprint against the fingerprints this scan produced, and resolves what is
        no longer there.

        `rule_ids` is not optional in practice and the engine always supplies it: only
        rules that actually observed the target may resolve anything, or a
        verification scan for one rule would resolve every finding on the site.

        `exclude_scan_session_id` removes the rows the caller just inserted. Excluded
        at the query rather than filtered afterwards — they are the current scan's own
        findings by definition, and loading them to skip them is work with a chance of
        a mistake in it.

        NO PAGINATION, DELIBERATELY. Open findings are bounded by the rule count times
        the number of distinct locations a rule can report, and every one of them has
        to be considered or a resolution is missed. A page would silently leave the
        rest open forever.
        """
        statement = self._base_select().where(
            FindingInstance.website_id == website_id,
            FindingInstance.status.in_(OPEN_STATUS_VALUES),
        )
        if rule_ids is not None:
            statement = statement.where(FindingInstance.rule_id.in_(rule_ids))
        if exclude_scan_session_id is not None:
            statement = statement.where(
                FindingInstance.scan_session_id != exclude_scan_session_id
            )
        statement = statement.order_by(
            FindingInstance.detected_at.asc(), FindingInstance.id.asc()
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def list_for_scan_all(self, scan_session_id: UUID) -> list[FindingInstance]:
        """EVERY finding a scan produced, unpaginated, in the default risk order.

        NOT PAGINATED, DELIBERATELY, and it is the one collection query here that is not.
        A comparison must consider every finding on both sides: a page would silently
        classify the findings beyond it as absent, which reports them as FIXED. That is the
        one error direction this product must never make.

        Bounded in practice by the rule count — a scan produces at most one finding per
        rule per location, and the probe budgets bound the locations. It is also read by a
        worker or a cached endpoint rather than an interactive list.

        Ordered by severity then detection time, matching `default_sort`, so a comparison
        reads highest-risk first without re-sorting and a regenerated report matches
        (`reports.md` §10.4).
        """
        statement = (
            self._base_select()
            .where(FindingInstance.scan_session_id == scan_session_id)
            .order_by(
                FindingInstance.severity.asc(),
                FindingInstance.detected_at.desc(),
                FindingInstance.id.desc(),
            )
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def prior_for_rules(
        self,
        website_id: UUID,
        *,
        rule_ids: list[str],
        exclude_scan_session_id: UUID | None = None,
        limit: int = 200,
    ) -> list[FindingInstance]:
        """Recent earlier findings for a set of rules, NEWEST FIRST.

        Used to detect a reappearance: whether the occurrence immediately before this
        one had been resolved or closed. Newest-first ordering is load-bearing — the
        caller reads the head of each fingerprint's group and nothing else.

        BOUNDED, unlike `open_for_website`, and for the opposite reason: this answers
        "what happened last time", which needs only the most recent rows. Loading a
        website's whole history into a worker on every scan would grow without limit
        for no additional information.
        """
        statement = (
            self._base_select()
            .where(
                FindingInstance.website_id == website_id,
                FindingInstance.rule_id.in_(rule_ids),
            )
            .order_by(FindingInstance.detected_at.desc(), FindingInstance.id.desc())
            .limit(limit)
        )
        if exclude_scan_session_id is not None:
            statement = statement.where(
                FindingInstance.scan_session_id != exclude_scan_session_id
            )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def series_for_rule(
        self, website_id: UUID, rule_id: str, *, limit: int = 100
    ) -> list[FindingInstance]:
        """Every occurrence of one rule on one website, OLDEST FIRST.

        The input to `FindingHistory.from_series`. Ascending because history is read
        forwards — first seen, then each change — and a caller handed a descending
        list would derive a reversed timeline without anything failing.

        `find_recurring` returns the same rows newest-first for the recurrence view.
        Both exist because the two consumers genuinely want opposite orders, and a
        single method with a flag is how one of them eventually gets it wrong.
        """
        statement = (
            self._base_select()
            .where(
                FindingInstance.website_id == website_id,
                FindingInstance.rule_id == rule_id,
            )
            .order_by(FindingInstance.detected_at.asc(), FindingInstance.id.asc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    # ── The API's query surface ───────────────────────────────────────

    async def get_owned(self, finding_id: UUID, owner_id: UUID) -> FindingInstance | None:
        """One finding, only if the caller owns it.

        OWNERSHIP IS IN THE WHERE CLAUSE, not checked after loading
        (`AUTHORIZATION.md` §5.4). A row belonging to another tenant is never
        materialised, so the caller sees `None` and raises `NotFoundError` — which
        §11.1 requires: "Another user's finding returns 404, not 403."

        The chain is `finding_instances -> websites -> projects.owner_id`, which
        `findings.md` §11.1 calls "the deepest chain in the platform". It walks
        `website_id` rather than `scan_session_id` because the denormalised column
        exists precisely to remove `scan_sessions` from this join.
        """
        statement = (
            self._base_select()
            .join(Website, Website.id == FindingInstance.website_id)
            .join(Project, Project.id == Website.project_id)
            .where(
                FindingInstance.id == finding_id,
                Project.owner_id == owner_id,
                Project.deleted_at.is_(None),
            )
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def search(
        self,
        query: FindingQuery,
        *,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        max_limit: int | None = None,
        include_total: bool = False,
    ) -> Page[FindingInstance]:
        """`GET /findings` — filtering, sorting, search and keyset pagination.

        PREDICATES ARE APPLIED IN FILTERING_AND_SORTING.md §9's FIXED ORDER:
        ownership, then filters, then search, then sort, then the cursor. §9:
        "Ownership precedes everything. No filter combination can widen visibility."
        """
        statement = self._base_select()
        statement, query = await self._apply_scope(statement, query)
        statement = self._apply_criteria(statement, query)
        statement = self._apply_search(statement, query)

        return await self._paginate_statement(
            statement,
            filters=query.to_hash_input(),
            sort=sort,
            cursor=cursor,
            limit=limit,
            max_limit=max_limit,
            include_total=include_total,
        )

    async def _apply_scope(
        self, statement: Select[Any], query: FindingQuery
    ) -> tuple[Select[Any], FindingQuery]:
        """Ownership, then §5.6's default scan scope.

        THE DEFAULT SCOPE IS THE LATEST COMPLETED SCAN, and §5.6 explains why in the
        strongest terms available: "A website scanned 26 times has produced hundreds
        of Finding Instances, most of them historical records of resolved issues.
        Returning all of them by default would present long-fixed problems as
        current — the single most misleading thing this API could do."

        IT APPLIES TO AN UNFILTERED `GET /findings` TOO, and that was found by a live
        run rather than by a test. §5.6's table names the website- and project-scoped
        collections, and an earlier version of this method scoped only those — so a
        bare `/findings` returned every finding from every scan the owner had ever run,
        with three-scans-old resolved findings sitting beside current ones.

        The table is not the rule; the sentence quoted above is, and it does not depend
        on which parameter narrowed the query. §5.2's own example response for
        `GET /findings` shows both findings sharing one `scan_session_id`.

        A scan-scoped query needs no such default: "a scan is one immutable point in
        time."
        """
        if query.owner_id is not None:
            statement = statement.join(
                Website, Website.id == FindingInstance.website_id
            ).join(Project, Project.id == Website.project_id)
            statement = statement.where(
                Project.owner_id == query.owner_id,
                Project.deleted_at.is_(None),
            )

        needs_scope = (
            not query.include_history
            and query.scan_session_id is None
            and (
                query.website_id is not None
                or query.project_id is not None
                or query.owner_id is not None
            )
        )
        if needs_scope:
            scan_ids = await self._latest_completed_scan_ids(query)
            query._scoped_scan_ids = tuple(scan_ids)
            if not scan_ids:
                # NO COMPLETED SCAN YET. An impossible predicate is correct and is
                # not the same as no predicate: omitting it would return every
                # historical finding, which is the failure §5.6 names.
                statement = statement.where(FindingInstance.scan_session_id.is_(None))
            else:
                statement = statement.where(FindingInstance.scan_session_id.in_(scan_ids))

        return statement, query

    async def _latest_completed_scan_ids(self, query: FindingQuery) -> list[UUID]:
        """The most recent COMPLETED scan of each website in scope.

        `DISTINCT ON (website_id)` — PostgreSQL's one-row-per-group form. One indexed
        query for a whole project, rather than one query per website: a project with
        forty websites would otherwise make forty round trips to draw one page.

        COMPLETED ONLY. A failed or timed-out scan observed part of the site, so
        presenting its findings as the current state would report a partial picture as
        a complete one.

        FULL SCANS ONLY, FOR THE SAME REASON — and this one was found by a live run.
        A verification scan runs ONE rule (`RULE_ENGINE.md` §18), so it is a partial
        observation by design rather than by accident. An earlier version of this method
        took the latest completed scan of any type, and after a verification scan of
        `HDR-001` the "current state" of a website with fourteen findings became ZERO
        findings: the newest completed scan had produced none, because it had only ever
        looked for one thing.

        A verification scan's result reaches the user through the LIFECYCLE of the
        findings it confirms — resolved, or still present — which is what
        `FindingsEngine._resolve_absent` writes. It is not a new snapshot of the site
        and must not be read as one.

        WITH NO WEBSITE OR PROJECT NAMED IT SCOPES BY OWNER, through
        `scan_sessions.project_id` — the column Step 9 denormalised for exactly this
        kind of query — joined to `projects.owner_id`. That is what makes an unfiltered
        `GET /findings` return one scan per website rather than all of them.
        """
        statement = (
            select(ScanSession.id)
            .distinct(ScanSession.website_id)
            .where(
                ScanSession.status == ScanStatus.COMPLETED,
                ScanSession.scan_type == ScanType.FULL_SCAN,
            )
            .order_by(ScanSession.website_id, ScanSession.completed_at.desc())
        )
        if query.website_id is not None:
            statement = statement.where(ScanSession.website_id == query.website_id)
        if query.project_id is not None:
            statement = statement.where(ScanSession.project_id == query.project_id)
        if query.website_id is None and query.project_id is None and query.owner_id:
            statement = statement.join(
                Project, Project.id == ScanSession.project_id
            ).where(
                Project.owner_id == query.owner_id,
                Project.deleted_at.is_(None),
            )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    def _apply_criteria(self, statement: Select[Any], query: FindingQuery) -> Select[Any]:
        """§5.4's filters.

        THE ORDERED SEVERITY COMPARISON INVERTS THE OPERATOR, AND THIS IS THE ONE
        THING TO READ CAREFULLY IN THIS FILE.

        `Severity` is a native PostgreSQL ENUM declared `critical, high, medium, low,
        info`, and PostgreSQL orders an ENUM by DECLARATION order. So `critical` is
        the SMALLEST value and `info` the largest — risk decreases as the ordinal
        increases.

        `severity[gte]=high` means "at least as serious as high", which is critical
        and high, which in ordinal terms is `severity <= 'high'`. §5.4.1 chose this
        representation precisely so the comparison stays index-backed rather than
        needing a CASE expression the planner cannot use.

        Writing `>=` here would return medium, low and info — the exact inverse — and
        every test that only checked "some rows came back" would pass.
        """
        if query.scan_session_id is not None:
            statement = statement.where(
                FindingInstance.scan_session_id == query.scan_session_id
            )
        if query.website_id is not None:
            statement = statement.where(FindingInstance.website_id == query.website_id)
        if query.project_id is not None and query.owner_id is None:
            # With an owner the `websites` join already exists; without one (an
            # internal caller) it is added here so `project_id` still filters.
            statement = statement.join(
                Website, Website.id == FindingInstance.website_id
            ).where(Website.project_id == query.project_id)
        elif query.project_id is not None:
            statement = statement.where(Website.project_id == query.project_id)

        if query.rule_ids:
            statement = statement.where(FindingInstance.rule_id.in_(query.rule_ids))
        if query.statuses:
            statement = statement.where(FindingInstance.status.in_(query.statuses))
        if query.severities:
            statement = statement.where(FindingInstance.severity.in_(query.severities))
        if query.confidences:
            statement = statement.where(FindingInstance.confidence.in_(query.confidences))

        # See the docstring: risk order runs OPPOSITE to ordinal order.
        if query.severity_gte is not None:
            statement = statement.where(FindingInstance.severity <= query.severity_gte)
        if query.severity_lte is not None:
            statement = statement.where(FindingInstance.severity >= query.severity_lte)
        if query.confidence_gte is not None:
            statement = statement.where(FindingInstance.confidence <= query.confidence_gte)

        if query.cvss_gte is not None:
            statement = statement.where(FindingInstance.cvss_score >= query.cvss_gte)
        if query.cvss_lte is not None:
            statement = statement.where(FindingInstance.cvss_score <= query.cvss_lte)
        if query.detected_from is not None:
            statement = statement.where(FindingInstance.detected_at >= query.detected_from)
        if query.detected_to is not None:
            statement = statement.where(FindingInstance.detected_at < query.detected_to)

        if query.is_open is True:
            statement = statement.where(FindingInstance.status.in_(OPEN_STATUS_VALUES))
        elif query.is_open is False:
            statement = statement.where(FindingInstance.status.in_(CLOSED_STATUS_VALUES))

        if query.categories or query.owasp_categories or query.cwe_ids:
            # §5.4 routes these three through `security_checks` rather than
            # denormalising them onto the finding, "keeping compliance mappings in the
            # rule catalog rather than duplicated onto findings — consistent with
            # ADR-008" (§10.3). ONE join, never a subquery per row (§11).
            statement = statement.join(
                SecurityCheck, SecurityCheck.id == FindingInstance.security_check_id
            )
            if query.categories:
                statement = statement.where(SecurityCheck.category.in_(query.categories))
            if query.owasp_categories:
                statement = statement.where(
                    SecurityCheck.owasp_categories.overlap(list(query.owasp_categories))
                )
            if query.cwe_ids:
                statement = statement.where(
                    SecurityCheck.cwe_ids.overlap(list(query.cwe_ids))
                )

        return statement

    def _apply_search(self, statement: Select[Any], query: FindingQuery) -> Select[Any]:
        """§8.2's `q` — case-insensitive PREFIX over `rule_id` and `knowledge_base_id`.

        A PREFIX, NOT A SUBSTRING, and §8.2 says so for this resource alone. Both
        searchable fields are structured identifiers where a prefix is the whole
        query: `HDR` means "the header rules", and a substring match on `01` matching
        `HDR-001`, `SSL-010` and `DNS-012` is noise, not a result.

        `KB-HDR-001` IS MATCHED BY STRIPPING THE PREFIX. §8.2 lists
        `knowledge_base_id` as searchable, and `SCANNER_CATALOG.md` §12 makes it
        `KB-` plus the rule id — so searching `KB-HDR` is searching `HDR` with three
        extra characters, and no second column is needed.

        `%`, `_` AND `\\` ARE ESCAPED (§8.3): "Wildcards are not supported; `%` and
        `_` are escaped and treated literally." An unescaped `%` would turn a search
        box into a full scan of the largest table in the schema.
        """
        term = (query.search or "").strip()
        if not term:
            return statement

        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        candidates = [escaped]
        if escaped.upper().startswith("KB-"):
            candidates.append(escaped[3:])

        return statement.where(
            or_(
                *(
                    FindingInstance.rule_id.ilike(f"{candidate}%", escape="\\")
                    for candidate in candidates
                    if candidate
                )
            )
        )

    async def bulk_create(self, rows: list[dict[str, object]]) -> list[FindingInstance]:
        """Persist a whole scan's findings in one flush.

        The scan pipeline produces all findings together, and
        DATABASE_SCHEMA.md §19 requires finding creation to be transactional.
        One flush inside the caller's transaction means the complete set is
        durable or none of it is — a scan can never be recorded with a partial
        finding list, which would understate the customer's risk while looking
        entirely successful.
        """
        return await self.create_many(rows)


__all__ = [
    "CLOSED_STATUS_VALUES",
    "OPEN_STATUS_VALUES",
    "SEVERITY_RANK",
    "FindingQuery",
    "FindingRepository",
]
