"""FindingInstance — one immutable piece of security evidence.

finding_instances.md §1: "an immutable record of what the scanner observed at
a particular point in time." §20: "Business logic, AI, and future Knowledge
Base updates must never alter the original detection evidence."

WHAT THIS ENTITY DOES NOT CONTAIN, and why it matters:
§1 — "A finding does not contain the security explanation itself. That
information is provided by the Knowledge Base." There is no `description` and
no `recommendation` column. ADR-008/ADR-009 separate documentation from
detection so guidance can be corrected without rewriting history, and a
finding resolves its guidance through the PINNED knowledge base version.

The one mutable part is the lifecycle. §5: "Findings are immutable after scan
completion except for lifecycle status fields."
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
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    Confidence,
    FindingStatus,
    RiskLevel,
    Severity,
    pg_enum,
)
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.knowledge_base import KnowledgeBase
    from app.models.scan_session import ScanSession
    from app.models.security_check import SecurityCheck
    from app.models.website import Website


class FindingInstance(Base, UUIDMixin, TimestampMixin):
    """A detected security issue — finding_instances.md.

    NO SoftDeleteMixin — DATABASE_SCHEMA.md §12 forbids it. A finding is
    evidence; it is closed or marked a false positive through `status`, never
    removed.
    """

    __tablename__ = "finding_instances"

    # ── Foreign keys (relationships.md §16) ───────────────────────────
    # All three RESTRICT: §15 forbids cascading deletes from scan sessions,
    # and rules and articles are never physically deleted.
    scan_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    security_check_id: Mapped[UUID] = mapped_column(
        ForeignKey("security_checks.id", ondelete="RESTRICT"),
        nullable=False,
    )
    knowledge_base_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_base.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # DENORMALIZED from scan_session.website_id. §4 lists Website ID under
    # Identity and §15 requires an index on `website_id` plus the composite
    # `(website_id, rule_id)`.
    #
    # This is a QUERY optimization, not an ownership shortcut: "every finding
    # for this website across all scans" would otherwise join through
    # scan_sessions on every dashboard request. It is safe to denormalize
    # precisely because a finding is immutable — it can never drift.
    #
    # Note this does NOT contradict docs/08_SECURITY/AUTHORIZATION.md §5.2,
    # which forbids denormalizing OWNERSHIP (`owner_id`). Ownership is still
    # derived by walking website -> project -> owner.
    website_id: Mapped[UUID] = mapped_column(
        ForeignKey("websites.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Detection (§4) ────────────────────────────────────────────────
    # The human-facing rule identifier snapshot, e.g. `HDR-001`. Stored
    # alongside `security_check_id` so a report can be rendered without
    # joining, and so the value survives even if the catalog row is later
    # deprecated.
    rule_id: Mapped[str] = mapped_column(String(32), nullable=False)

    # §9 of security_checks.md: "Historical findings retain the rule version
    # used during the scan." An improved rule does not retroactively change
    # what this detection was produced by.
    rule_version: Mapped[str] = mapped_column(String(20), nullable=False)

    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    # ── Severity snapshot (§4, §6, §11) ───────────────────────────────
    # §4: "Severity is copied into the finding to preserve historical
    # accuracy." §6: "Future rule updates must not change historical
    # severity." §11: "Historical reports must always display the stored
    # snapshot rather than recalculating risk using newer rules."
    #
    # This is the single most important design decision in the entity. Reading
    # severity from `security_checks` at render time would mean raising a
    # rule's severity silently rewrites every historical report that cites it.
    severity: Mapped[Severity] = mapped_column(pg_enum(Severity, "severity"), nullable=False)
    risk_level: Mapped[RiskLevel | None] = mapped_column(
        pg_enum(RiskLevel, "risk_level"), nullable=True
    )
    cvss_score: Mapped[float | None] = mapped_column(Numeric(3, 1), nullable=True)

    # ── Confidence (§4, §7) ───────────────────────────────────────────
    # How certain the scanner is. Separate from severity: a Critical finding
    # at LOW confidence is a heuristic detection of a serious issue, and
    # collapsing the two would overstate what the platform knows.
    confidence: Mapped[Confidence] = mapped_column(
        pg_enum(Confidence, "confidence"), nullable=False
    )

    # ── Knowledge base version pin (§4) ───────────────────────────────
    # §4: "This guarantees that historical reports remain accurate even if the
    # Knowledge Base changes later."
    #
    # BOTH the id and the version string are stored. The FK points at the
    # exact row; the string makes the pin legible in an export or a raw query
    # without a join, and survives if the row is ever archived.
    knowledge_base_version: Mapped[str] = mapped_column(String(20), nullable=False)

    # ── Evidence (§4, §10) ────────────────────────────────────────────
    # §10: evidence should be reproducible, timestamped, machine-readable
    # where possible. Shape varies entirely by rule — headers, a cookie's
    # attributes, a TLS version, a DNS record — which is DATABASE_SCHEMA.md
    # §15's stated use for JSONB.
    #
    # Stored RAW, as observed. docs/08_SECURITY/OUTPUT_ENCODING.md §4.2:
    # escaping at capture would be wrong, because the stored value must be the
    # OBSERVED value or the evidence misrepresents the finding. Each consumer
    # encodes for its own context instead.
    #
    # Secret-shaped VALUES are redacted at capture while key names survive
    # (docs/04_API/findings.md §6.5) — `DB_PASSWORD=[redacted]` proves what
    # was exposed without InspectWP retaining a third party's credential.
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # A short human-readable summary of what was observed. NOT an explanation
    # of why it matters — that is the knowledge base's job (§1).
    evidence_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Where it was observed, e.g. the response URL — §4 Evidence.
    affected_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    # ── Resolution status (§4, §8) ────────────────────────────────────
    # THE ONLY MUTABLE FIELDS ON THIS ENTITY. §8: "Lifecycle changes do not
    # alter the original evidence."
    status: Mapped[FindingStatus] = mapped_column(
        pg_enum(FindingStatus, "finding_status"),
        nullable=False,
        default=FindingStatus.DETECTED,
        server_default=FindingStatus.DETECTED.value,
    )

    # ── Verification (§4, §9) ─────────────────────────────────────────
    # §9: a verification scan may find an issue Still Exists, Resolved, or
    # Reappeared. "Historical findings remain unchanged" — verification
    # creates a NEW scan session and updates only these lifecycle fields.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Not a ForeignKey to users: the attribution must survive the user being
    # archived, per DATABASE_SCHEMA.md §18. Same reasoning as AuditedMixin.
    verified_by_id: Mapped[UUID | None] = mapped_column(nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Set when a verification scan proves the issue is gone. Distinct from
    # `verified_at`, which records a human review.
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # NOTE: there is deliberately NO `description`, `recommendation`, or
    # `remediation` column. §1: "A finding does not contain the security
    # explanation itself." docs/09_TESTING/FRONTEND_TESTING.md §10.3 asserts
    # the finding object LACKS these fields, to catch a future contributor
    # adding one as a convenience and silently breaking versioned guidance.
    #
    # There is also no `ai_explanation` column. §12: AI output "is
    # supplemental" and "must never modify Evidence, Severity, Rule ID, or
    # Knowledge Base Reference" — storing it on the finding would blur that
    # boundary.

    # ── Relationships ─────────────────────────────────────────────────
    scan_session: Mapped[ScanSession] = relationship(back_populates="findings", lazy="raise")
    security_check: Mapped[SecurityCheck] = relationship(back_populates="findings", lazy="raise")
    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="findings", lazy="raise")
    website: Mapped[Website] = relationship(lazy="raise")

    __table_args__ = (
        CheckConstraint(
            "cvss_score IS NULL OR (cvss_score >= 0 AND cvss_score <= 10)",
            name="cvss_score",
        ),
        # §15 recommends scan_session_id, website_id, rule_id, severity,
        # status, confidence, detected_at.
        Index("idx_finding_instances_scan_session_id", "scan_session_id"),
        Index("idx_finding_instances_website_id", "website_id"),
        Index("idx_finding_instances_security_check_id", "security_check_id"),
        Index("idx_finding_instances_knowledge_base_id", "knowledge_base_id"),
        Index("idx_finding_instances_rule_id", "rule_id"),
        Index("idx_finding_instances_severity", "severity"),
        Index("idx_finding_instances_status", "status"),
        Index("idx_finding_instances_confidence", "confidence"),
        Index("idx_finding_instances_detected_at", "detected_at"),
        # §15's documented composites, which "optimize reporting and scan
        # comparison queries".
        Index("idx_finding_instances_scan_severity", "scan_session_id", "severity"),
        Index("idx_finding_instances_scan_status", "scan_session_id", "status"),
        Index("idx_finding_instances_website_rule", "website_id", "rule_id"),
        # Added for keyset pagination. ADR-016 uses cursor pagination
        # exclusively because findings are append-only: offset pagination
        # skips or duplicates rows when new findings arrive mid-iteration.
        # A keyset cursor needs the sort key plus a UNIQUE tiebreaker, or the
        # cursor is ambiguous across rows sharing a severity — hence the
        # trailing `id` (docs/04_API/PAGINATION.md, FILTERING_AND_SORTING.md §6).
        Index(
            "idx_finding_instances_scan_severity_id",
            "scan_session_id",
            "severity",
            "id",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<FindingInstance id={self.id} rule_id={self.rule_id!r} "
            f"severity={self.severity} status={self.status}>"
        )
