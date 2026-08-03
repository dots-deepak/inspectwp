"""ScanSession — one immutable execution of the scanner.

scan_sessions.md §1: "A Scan Session is an immutable record that captures the
complete security assessment performed at a specific point in time."
§18: "Historical scans must never be overwritten."

The VERSION PINNING columns are what make that claim real. A scan records the
scanner, rule set, knowledge base, and scoring algorithm versions that
produced it, so a report regenerated months later resolves the same rules and
the same guidance — docs/09_TESTING/REGRESSION_TESTING.md §4.4. Without them,
raising a severity in July would silently rewrite a March assessment and make
every trend chart meaningless.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    RiskLevel,
    ScanStatus,
    ScanType,
    TriggerSource,
    pg_enum,
)
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.finding_instance import FindingInstance
    from app.models.report import Report
    from app.models.website import Website


class ScanSession(Base, UUIDMixin, TimestampMixin):
    """One scanner execution — scan_sessions.md.

    NO SoftDeleteMixin. DATABASE_SCHEMA.md §12 forbids it, and §16 lists scan
    sessions among the records that are "immutable after creation". The
    absence of the column is the enforcement: there is nothing for a service
    to set.
    """

    __tablename__ = "scan_sessions"

    # relationships.md §16: scan_sessions.website_id.
    # RESTRICT because §15 states deleting a website must never remove scan
    # sessions — the website is archived instead.
    website_id: Mapped[UUID] = mapped_column(
        ForeignKey("websites.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ADDED IN STEP 9 — docs/04_API/scans.md §3.1: "Owning project,
    # denormalized for filtering."
    #
    # DENORMALIZED DELIBERATELY, and the same reasoning as
    # `finding_instances.website_id`: `GET /scans?project_id=...` is a
    # documented filter, and serving it through a join to `websites` would put
    # a join on the hot path of the largest append-only table in the schema.
    #
    # A WEBSITE MOVING BETWEEN PROJECTS DOES NOT REWRITE ITS SCANS. §9.3 of
    # websites.md says scan history "moves with the website — they belong to
    # the website, not the project", so this column records which project the
    # scan was RUN UNDER. That is the historically accurate answer, and it is
    # what an immutable record should hold (ADR-010).
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Identity (§4) ─────────────────────────────────────────────────
    # §4 lists Scan Number: a per-website sequence so a user can say "scan
    # #25" rather than quoting a UUID. Unique per website, not globally.
    scan_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # ── Scan information (§4, §5) ─────────────────────────────────────
    scan_type: Mapped[ScanType] = mapped_column(
        pg_enum(ScanType, "scan_type"),
        nullable=False,
        default=ScanType.FULL_SCAN,
        server_default=ScanType.FULL_SCAN.value,
    )
    status: Mapped[ScanStatus] = mapped_column(
        pg_enum(ScanStatus, "scan_status"),
        nullable=False,
        default=ScanStatus.PENDING,
        server_default=ScanStatus.PENDING.value,
    )

    # ── Version pinning (§4 References, §8) ───────────────────────────
    # §8: "The scoring algorithm is versioned to ensure historical
    # consistency." The same reasoning applies to each of these.
    #
    # docs/09_TESTING/REGRESSION_TESTING.md §4.3 requires an increment
    # whenever the corresponding behaviour changes, and §4.5 asserts it
    # automatically — a baseline change without a version bump fails the build.
    scanner_version: Mapped[str] = mapped_column(String(20), nullable=False)
    rule_set_version: Mapped[str] = mapped_column(String(20), nullable=False)
    knowledge_base_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    score_algorithm_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # ── Timing (§4) ───────────────────────────────────────────────────
    # ADDED IN STEP 9 — docs/04_API/scans.md §3.1.
    #
    # DISTINCT FROM `created_at`, and the gap between them is the queue wait.
    # A scan is created when the request is accepted and queued when the broker
    # takes it; those are the same instant on a healthy system and diverge
    # exactly when the queue is backing up. Collapsing them would remove the
    # only signal that distinguishes "slow scanner" from "slow queue".
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # §15: "Duration must be non-negative." Stored rather than computed so a
    # dashboard can sort and aggregate on it without a per-row subtraction.
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ── Security results (§4, §8) ─────────────────────────────────────
    # NULLABLE, AND THAT MATTERS. A failed or partial scan scores NULL, never
    # 0 — docs/09_TESTING/UNIT_TESTING.md §6.3. `0` means "we checked and it
    # is terrible"; `NULL` means "we did not finish". Rendering the second as
    # the first tells a customer their site scored zero when it was never
    # assessed, which is the exaggeration
    # docs/00_OVERVIEW/00_PROJECT_VISION.md §4 rules out.
    security_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    grade: Mapped[str | None] = mapped_column(String(2), nullable=True)
    risk_level: Mapped[RiskLevel | None] = mapped_column(
        pg_enum(RiskLevel, "risk_level"), nullable=True
    )

    # ── Statistics (§4, §11) ──────────────────────────────────────────
    # Denormalized counts. Unlike the derived values forbidden on `projects`
    # and `websites`, these are legitimate: the scan is IMMUTABLE, so the
    # counts can never drift from the findings they summarise. A dashboard
    # reads them without aggregating thousands of finding rows.
    rules_total: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    rules_executed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    rules_passed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    rules_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    rules_skipped: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    findings_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    critical_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    high_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    medium_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    low_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    info_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # ── Execution (§4, §10) ───────────────────────────────────────────
    trigger_source: Mapped[TriggerSource] = mapped_column(
        pg_enum(TriggerSource, "trigger_source"),
        nullable=False,
        default=TriggerSource.MANUAL,
        server_default=TriggerSource.MANUAL.value,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # §7: "Failed scans retain execution logs." A machine-readable reason,
    # e.g. `target_now_private` — docs/08_SECURITY/INPUT_VALIDATION.md §6.6,
    # which docs/10_DEPLOYMENT/MONITORING.md §8.3 alerts on for ANY occurrence
    # because it is indistinguishable from a DNS rebinding attempt.
    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_detail: Mapped[str | None] = mapped_column(Text, nullable=True)

    # §11: rule execution summary for diagnostics. Semi-structured and
    # per-rule, which is DATABASE_SCHEMA.md §15's stated use for JSONB.
    rule_execution_summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # ── Scan artifact (§12) ───────────────────────────────────────────
    # §12: "Each completed scan generates exactly one Scan Artifact ... the
    # canonical snapshot of the scan."
    #
    # Only a REFERENCE is stored. The artifact holds raw HTTP responses, SSL
    # details, and DNS records, which is large binary-ish content — and
    # reports.md §13 establishes the pattern: "Generated reports should be
    # stored outside the database. Database stores only metadata."
    scan_artifact_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    scan_artifact_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # §7: verification scans reference the completed scan they compare against.
    # Self-referential FK, nullable because a FULL_SCAN has no predecessor.
    previous_scan_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="RESTRICT"),
        nullable=True,
    )

    # ── Relationships ─────────────────────────────────────────────────
    website: Mapped[Website] = relationship(back_populates="scan_sessions", lazy="raise")

    # 1 : N — relationships.md §8. NO cascade: §15 states completed scans are
    # immutable and must never cascade delete findings or reports.
    findings: Mapped[list[FindingInstance]] = relationship(
        back_populates="scan_session",
        lazy="raise",
        passive_deletes=True,
    )

    # 1 : N — relationships.md §9. "A completed scan may generate multiple
    # report formats."
    reports: Mapped[list[Report]] = relationship(
        back_populates="scan_session",
        lazy="raise",
        passive_deletes=True,
    )

    # Self-referential, for verification scans.
    previous_scan: Mapped[ScanSession | None] = relationship(
        remote_side="ScanSession.id",
        lazy="raise",
    )

    __table_args__ = (
        # A scan number is unique WITHIN a website: every website starts at #1.
        UniqueConstraint(
            "website_id", "scan_number", name="uq_scan_sessions_website_id_scan_number"
        ),
        # DATABASE_SCHEMA.md §8 names this constraint `ck_security_score`.
        # §13 requires the database to enforce it rather than the application.
        CheckConstraint(
            "security_score IS NULL OR (security_score >= 0 AND security_score <= 100)",
            name="security_score",
        ),
        # §15: "Duration must be non-negative."
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="duration_ms",
        ),
        # §15: "Completed timestamp must be greater than start timestamp."
        CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name="completed_after_started",
        ),
        # §17 recommends website_id, scan_status, scan_type, started_at,
        # completed_at, security_score.
        Index("idx_scan_sessions_website_id", "website_id"),
        # Step 9 — `GET /scans?project_id=...` is a documented filter
        # (FILTERING_AND_SORTING.md §5.3), and §3.1 of that document requires
        # every filterable field to be indexed.
        Index("idx_scan_sessions_project_id", "project_id"),
        Index("idx_scan_sessions_status", "status"),
        # THE CONCURRENCY GATE'S QUERY: "is a scan already active for this
        # website?" (scans.md §5.4 gate 5). A partial index over ACTIVE scans
        # only — the set is tiny by construction, because the same gate keeps
        # it that way, and it stays tiny however large the scan history grows.
        Index(
            "idx_scan_sessions_active",
            "website_id",
            postgresql_where=text("status IN ('pending', 'queued', 'running')"),
        ),
        Index("idx_scan_sessions_scan_type", "scan_type"),
        Index("idx_scan_sessions_started_at", "started_at"),
        Index("idx_scan_sessions_completed_at", "completed_at"),
        Index("idx_scan_sessions_security_score", "security_score"),
        # §17's documented composites. The first is THE dashboard query —
        # this website's scans, newest first — and the descending order lets
        # one index satisfy both the filter and the sort without a sort step.
        Index("idx_scan_sessions_website_started", "website_id", text("started_at DESC")),
        Index("idx_scan_sessions_website_status", "website_id", "status"),
    )

    def __repr__(self) -> str:
        return (
            f"<ScanSession id={self.id} website_id={self.website_id} "
            f"#{self.scan_number} status={self.status}>"
        )
