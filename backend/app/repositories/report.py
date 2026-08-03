"""ReportRepository — data access for `reports`.

WHY IT EXISTS
    A report row is METADATA about a generated artifact, not the artifact
    itself: the file lives in object storage and the row holds its key,
    checksum, size, and status. Keeping that distinction visible is the reason
    this repository is separate from anything that renders.

RESPONSIBILITY
    Row access for `reports`. It does NOT render HTML or PDF, upload to
    storage, compute scores, or call AI.

CLEAN ARCHITECTURE
    Data layer. docs/07_REPORTS is explicit that reports NEVER modify scan
    sessions, findings, security scores, evidence, or the knowledge base —
    they are a presentation of data that already exists. This repository has no
    method that writes to any other table, which is what makes that structural
    rather than a convention.

BEST PRACTICES
    Reports are immutable once completed (DATABASE_SCHEMA.md §16). Regeneration
    creates a NEW row rather than overwriting one, so a report a customer
    already downloaded still describes what they downloaded.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select

from app.models.enums import ReportFormat, ReportStatus, ReportType
from app.models.report import Report
from app.repositories.base import BaseRepository
from app.repositories.pagination import Page


class ReportRepository(BaseRepository[Report]):
    model = Report
    #: PAGINATION.md §8.1 — "Newest reports first".
    default_sort = "-generated_at"
    #: `idx_reports_generated_at`, `_status`, `_report_type`, `_scan_type`.
    sortable_fields = frozenset({"generated_at", "report_type", "report_format", "status", "id"})

    async def list_for_website(
        self,
        website_id: UUID,
        *,
        report_type: ReportType | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
    ) -> Page[Report]:
        """Paginated reports for a website.

        Uses the denormalized `website_id` rather than joining through
        `scan_sessions`, backed by `idx_reports_website_generated`.
        """
        filters: dict[str, object] = {"website_id": website_id}
        if report_type is not None:
            filters["report_type"] = report_type
        return await self.paginate(filters=filters, sort=sort, cursor=cursor, limit=limit)

    async def list_for_scan(self, scan_session_id: UUID) -> list[Report]:
        """Every report generated from one scan.

        Bounded by construction: a scan yields at most one report per
        (type, format) combination, so this is a handful of rows and needs no
        pagination.
        """
        return await self.get_all(filters={"scan_session_id": scan_session_id})

    async def find_existing(
        self,
        scan_session_id: UUID,
        report_type: ReportType,
        report_format: ReportFormat,
    ) -> Report | None:
        """An already-completed report for this exact combination.

        SUPPORTS REUSE RATHER THAN REGENERATION. Scans are immutable, so a
        report generated from a given scan can never become stale — the inputs
        cannot change. Re-rendering it would burn CPU and, once Step 16 lands,
        an AI call, to produce a byte-identical document.

        Restricted to COMPLETED reports: a failed or still-generating row has
        no downloadable artifact behind it, so returning one would hand the
        caller a storage key that resolves to nothing.
        """
        rows = await self.get_all(
            filters={
                "scan_session_id": scan_session_id,
                "report_type": report_type,
                "report_format": report_format,
                "status": ReportStatus.COMPLETED,
            },
            sort="-generated_at",
            limit=1,
        )
        return rows[0] if rows else None

    async def mark_completed(
        self,
        report: Report,
        *,
        storage_key: str,
        checksum: str,
        file_size_bytes: int,
        duration_ms: int | None = None,
    ) -> Report:
        """Record a successful generation.

        `checksum` is stored because docs/07_REPORTS requires a report to be
        verifiable: a customer or auditor must be able to confirm the file they
        hold is the file we produced. It is also how a corrupted or truncated
        upload is detected at download time rather than by the recipient.

        THE FINAL WRITE. After this the row is immutable per §16, and
        regeneration creates a new row.
        """
        report.status = ReportStatus.COMPLETED
        report.storage_key = storage_key
        report.checksum = checksum
        report.file_size_bytes = file_size_bytes
        report.generated_at = datetime.now(UTC)
        if duration_ms is not None:
            report.generation_duration_ms = duration_ms
        await self.session.flush()
        return report

    async def mark_failed(self, report: Report, reason: str) -> Report:
        """Record a generation failure.

        The row is KEPT rather than deleted. A failed report is evidence that
        someone asked for something we could not produce, and deleting it makes
        a recurring failure invisible — the user retries, it fails again, and
        no record accumulates.

        `reason` is truncated: it originates from a rendering exception, and an
        unbounded exception message in a database column is both a storage
        concern and a place where internal paths leak into an API response.
        """
        report.status = ReportStatus.FAILED
        report.failure_reason = reason[:500]
        await self.session.flush()
        return report

    async def increment_download_count(self, report: Report) -> Report:
        """Bump the download counter.

        SERVER-SIDE INCREMENT, not `count = count + 1` in Python. Two
        concurrent downloads that both read 5 and both write 6 lose a count;
        `download_count + 1` evaluated by PostgreSQL under the row lock cannot.

        This is the canonical `safe_commit()` caller: a failed counter update
        must never fail the download itself, because the user's file is
        already being served and the statistic is not worth a 500.
        """
        report.download_count = Report.download_count + 1  # type: ignore[assignment]
        await self.session.flush()
        return report

    async def count_by_status(self, website_id: UUID) -> dict[str, int]:
        """Report counts grouped by status, for operational dashboards."""
        statement = (
            select(Report.status, func.count(Report.id))
            .where(Report.website_id == website_id)
            .group_by(Report.status)
        )
        result = await self.session.execute(statement)
        counts = {str(status): 0 for status in ReportStatus}
        for status, total in result.all():
            counts[str(status)] = int(total)
        return counts


__all__ = ["ReportRepository"]
