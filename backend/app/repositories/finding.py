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

from uuid import UUID

from sqlalchemy import case, func, select

from app.models.enums import FindingStatus, Severity
from app.models.finding_instance import FindingInstance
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


class FindingRepository(BaseRepository[FindingInstance]):
    model = FindingInstance
    #: PAGINATION.md §8.1 — "Highest risk first, then most recent".
    default_sort = "severity,-detected_at"
    #: `idx_finding_instances_severity`, `_detected_at`, `_status`,
    #: `_confidence`, and the composites `_scan_severity`, `_scan_status`.
    sortable_fields = frozenset(
        {"severity", "detected_at", "status", "confidence", "cvss_score", "id"}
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


__all__ = ["SEVERITY_RANK", "FindingRepository"]
