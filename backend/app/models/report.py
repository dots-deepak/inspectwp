"""Report — metadata for a generated artifact.

reports.md §21: "Reports are immutable representations of completed scan
sessions ... Every report should be reproducible from its originating Scan
Session and associated Finding Instances."

METADATA ONLY. §13: "Generated reports should be stored outside the database.
Database stores only metadata — File Path, Storage Provider, File Size,
Checksum." A multi-megabyte PDF in a row would bloat every backup, break
streaming downloads, and put an artifact containing third-party evidence
inside the database's own backup rotation.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    ReportFormat,
    ReportStatus,
    ReportType,
    RiskLevel,
    pg_enum,
)
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.scan_session import ScanSession
    from app.models.website import Website


class Report(Base, UUIDMixin, TimestampMixin):
    """A generated security report — reports.md.

    NO SoftDeleteMixin — DATABASE_SCHEMA.md §12 forbids it. §14 permits
    deleting report METADATA, and adds "Deleting a report must not delete the
    originating scan"; `ARCHIVED` in `status` covers the retire case.
    """

    __tablename__ = "reports"

    # relationships.md §16: reports.scan_session_id.
    # RESTRICT: §15 forbids a scan session cascading into its reports.
    scan_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # §4 Identity lists Website ID. Denormalized from the scan session for the
    # same reason as on findings — §16's composite index
    # `(website_id, generated_at DESC)` powers "this website's reports, newest
    # first" without a join. Safe because both rows are immutable.
    website_id: Mapped[UUID] = mapped_column(
        ForeignKey("websites.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Report information (§4, §5, §6) ───────────────────────────────
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    report_type: Mapped[ReportType] = mapped_column(
        pg_enum(ReportType, "report_type"), nullable=False
    )
    report_format: Mapped[ReportFormat] = mapped_column(
        pg_enum(ReportFormat, "report_format"), nullable=False
    )

    # §11: "A report version identifies the report generation engine."
    # Historical reports preserve layout, data, AI summary, and knowledge base
    # version — docs/09_TESTING/REGRESSION_TESTING.md §7.1 pins report
    # STRUCTURE as a baseline, so a change here is a deliberate version bump.
    report_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="1.0", server_default="1.0"
    )
    generator_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Output (§4, §13) ──────────────────────────────────────────────
    # An OPAQUE storage key, not a user-meaningful path.
    # docs/07_REPORTS/STORAGE.md §4.3 makes keys disclose nothing, and §9.3
    # denies the storage credential `List` — so the key cannot be guessed and
    # the bucket cannot be enumerated.
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    storage_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # BigInteger: a PDF with embedded evidence can exceed a 32-bit int on a
    # large scan, and an overflow here would be a silent corruption.
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # SHA-256 hex, 64 characters. docs/04_API/reports.md §9.4 records a
    # checksum so a substituted or corrupted artifact is detectable —
    # integrity at the content level, distinct from the at-rest encryption in
    # docs/08_SECURITY/ENCRYPTION.md §5.2.
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # ── Summary snapshot (§4) ─────────────────────────────────────────
    # Copied at generation time. §1: a report "preserves the state of the
    # findings at the time it was created" — so a report opened next year
    # shows the score it was generated with, not today's recomputation.
    #
    # NULLABLE for the same reason as on scan sessions: a null score means
    # "not computed", never zero.
    security_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_level: Mapped[RiskLevel | None] = mapped_column(
        pg_enum(RiskLevel, "risk_level"), nullable=True
    )
    total_findings: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # §10: AI may generate an executive summary, and "AI content is
    # supplementary. AI must never alter Findings, Evidence, Severity, or
    # Security Score." Storing it HERE rather than on findings keeps that
    # boundary structural — docs/06_AI/AI_ARCHITECTURE.md §13 additionally
    # excludes finding and severity fields from every AI output schema.
    executive_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Generation (§4, §8) ───────────────────────────────────────────
    status: Mapped[ReportStatus] = mapped_column(
        pg_enum(ReportStatus, "report_status"),
        nullable=False,
        default=ReportStatus.GENERATING,
        server_default=ReportStatus.GENERATING.value,
    )
    generation_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Not a ForeignKey — attribution survives the user being archived
    # (DATABASE_SCHEMA.md §18).
    generated_by_id: Mapped[UUID | None] = mapped_column(nullable=True)

    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # §17 audit events include Report Downloaded. A counter here supports the
    # share-link leak signal in docs/08_SECURITY/AUDIT_LOGGING.md §10.4
    # without querying the audit stream for a dashboard.
    download_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # ── Relationships ─────────────────────────────────────────────────
    scan_session: Mapped[ScanSession] = relationship(back_populates="reports", lazy="raise")
    website: Mapped[Website] = relationship(lazy="raise")

    __table_args__ = (
        # §7: "Multiple reports may exist for the same scan using different
        # formats." So the natural key is the triple, not the pair — one
        # technical HTML and one technical PDF per scan are both legitimate,
        # and a second technical HTML is a duplicate.
        UniqueConstraint(
            "scan_session_id",
            "report_type",
            "report_format",
            name="uq_reports_scan_session_id_report_type_report_format",
        ),
        CheckConstraint(
            "security_score IS NULL OR (security_score >= 0 AND security_score <= 100)",
            name="security_score",
        ),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0",
            name="file_size_bytes",
        ),
        # §16 recommends scan_session_id, website_id, report_type, status,
        # generated_at.
        Index("idx_reports_scan_session_id", "scan_session_id"),
        Index("idx_reports_website_id", "website_id"),
        Index("idx_reports_report_type", "report_type"),
        Index("idx_reports_status", "status"),
        Index("idx_reports_generated_at", "generated_at"),
        # §16's documented composites.
        Index("idx_reports_scan_type", "scan_session_id", "report_type"),
        Index("idx_reports_website_generated", "website_id", text("generated_at DESC")),
    )

    def __repr__(self) -> str:
        return (
            f"<Report id={self.id} type={self.report_type} "
            f"format={self.report_format} status={self.status}>"
        )
