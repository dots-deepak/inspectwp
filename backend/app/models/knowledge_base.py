"""KnowledgeBase — versioned security documentation.

knowledge_base.md §18: "The Knowledge Base is documentation, not detection
logic." ADR-008 and ADR-009 separate the two so guidance can be corrected
without touching a scanner rule, and so a rule can be improved without
rewriting its documentation.

VERSIONING IS THE POINT. §5: "Historical findings must continue referencing
the version used when they were detected. Knowledge Base updates must never
modify historical reports." A finding stores both `knowledge_base_id` and
`knowledge_base_version`, so a report regenerated in September still cites the
guidance the customer was given in March
(docs/09_TESTING/REGRESSION_TESTING.md §8.2).

That is why a new version is a NEW ROW rather than an UPDATE.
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
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import KnowledgeBaseStatus, pg_enum
from app.models.mixins import AuditedMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.finding_instance import FindingInstance
    from app.models.security_check import SecurityCheck


class KnowledgeBase(Base, UUIDMixin, TimestampMixin, AuditedMixin):
    """A versioned security article — knowledge_base.md.

    NO SoftDeleteMixin — DATABASE_SCHEMA.md §12 forbids it. §12's publishing
    workflow uses `status` (Deprecated, Archived) instead, and §12 closes with
    "Published entries remain available for historical findings".
    """

    __tablename__ = "knowledge_base"

    # relationships.md §16: knowledge_base.security_check_id.
    # RESTRICT because a rule is never physically deleted (§15), so this
    # should fail loudly if anything ever tries.
    security_check_id: Mapped[UUID] = mapped_column(
        ForeignKey("security_checks.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Identity (§4) ─────────────────────────────────────────────────
    # The human-facing article identifier: `KB-HDR-001`.
    # docs/02_SCANNER/SCANNER_CATALOG.md §12 maps `HDR-001 -> KB-HDR-001`.
    #
    # NOT unique on its own: one article has many versions, and §13's unique
    # index is on `(rule_id, version)`.
    kb_id: Mapped[str] = mapped_column(String(32), nullable=False)

    # Denormalized from the parent rule so §13's documented unique index
    # `(rule_id, version)` can exist without a join. Kept in sync at write
    # time; the FK above is the authoritative link.
    rule_id: Mapped[str] = mapped_column(String(32), nullable=False)

    # §7: semantic version. Minor versions improve wording or references;
    # major versions change documentation or remediation substantively.
    version: Mapped[str] = mapped_column(String(20), nullable=False)

    slug: Mapped[str] = mapped_column(String(200), nullable=False)

    # ── Overview (§4, §6) ─────────────────────────────────────────────
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    short_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)

    # ── Technical information (§4, §6) ────────────────────────────────
    technical_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    detection_logic_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    common_causes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Business impact (§4, §6) ──────────────────────────────────────
    business_risk: Mapped[str | None] = mapped_column(Text, nullable=True)
    security_risk: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    compliance_impact: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Remediation (§4, §6) ──────────────────────────────────────────
    # §11 lists Remediation as required. This is the field that answers "what
    # do I actually do", and docs/03_DATABASE/finding_instances.md §1 is
    # explicit that a finding does NOT contain it — findings carry evidence,
    # articles carry guidance.
    remediation: Mapped[str] = mapped_column(Text, nullable=False)
    best_practices: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_steps: Mapped[str | None] = mapped_column(Text, nullable=True)

    # docs/02_SCANNER/SECURITY_KNOWLEDGE_BASE.md §5 requires hosting-specific
    # fixes across 11 environments (Apache, nginx, cPanel, WP Engine, …).
    # JSONB is correct here per DATABASE_SCHEMA.md §15: the shape is
    # semi-structured and environment-keyed, and the set of environments
    # changes without a schema migration.
    hosting_specific_fixes: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # §7 and §8 of SECURITY_KNOWLEDGE_BASE.md: estimated fix time and
    # difficulty, used to order remediation work in reports.
    estimated_fix_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fix_difficulty: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # ── References and compliance (§4, §10) ───────────────────────────
    owasp_references: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, default=list, server_default=text("'{}'")
    )
    cwe_references: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=list, server_default=text("'{}'")
    )
    cvss_score: Mapped[float | None] = mapped_column(Numeric(3, 1), nullable=True)

    # §10: PCI DSS, ISO 27001, NIST. Structured per framework, and the set of
    # frameworks grows — JSONB avoids a migration per framework.
    compliance_mappings: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # §6 References: authoritative sources only.
    # docs/02_SCANNER/SECURITY_KNOWLEDGE_BASE.md §10 restricts these to
    # authoritative origins — an authoring control, complemented by the scheme
    # validation in docs/08_SECURITY/OUTPUT_ENCODING.md §7.4 at render time.
    external_references: Mapped[list[str]] = mapped_column(
        ARRAY(String(2048)), nullable=False, default=list, server_default=text("'{}'")
    )

    # NOTE: no CVE column. Phase 1 holds no CVE data, which is exactly why
    # docs/06_AI/HALLUCINATION_PREVENTION.md §6.3 treats ANY CVE identifier in
    # generated output as fabricated. Adding the column would undermine that
    # check by making a CVE look expected.

    # ── Metadata (§4, §8) ─────────────────────────────────────────────
    status: Mapped[KnowledgeBaseStatus] = mapped_column(
        pg_enum(KnowledgeBaseStatus, "knowledge_base_status"),
        nullable=False,
        default=KnowledgeBaseStatus.DRAFT,
        server_default=KnowledgeBaseStatus.DRAFT.value,
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    author: Mapped[str | None] = mapped_column(String(150), nullable=True)

    # ── Publishing metadata (`../04_API/knowledge_base.md` §10.3, §10.4) ──
    #
    # WHY `change_summary` EARNS A COLUMN. §559: a reader on a superseded version needs
    # to know "whether the newer version is a wording improvement or a substantive
    # change to the remediation — the difference between ignoring it and acting on it".
    # Until these existed, `GET /knowledge-base/{kb_id}/versions` published `null`.
    change_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # §717 — required at publish, and required to DIFFER from the publisher: "Security
    # guidance is exactly the kind of content where a second reader catches an error
    # that would otherwise reach every customer, and requiring a distinct reviewer
    # enforces that rather than trusting it." A rule checked and not recorded is a
    # comment, not a control.
    reviewed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # §10.4. Nullable because this column IS the answer to "has this been deprecated" —
    # a default would erase the distinction it exists to carry.
    deprecated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Relationships ─────────────────────────────────────────────────
    security_check: Mapped[SecurityCheck] = relationship(
        back_populates="knowledge_base_entries", lazy="raise"
    )

    # 1 : N — knowledge_base.md §3. "A Knowledge Base entry may be referenced
    # by many Finding Instances."
    findings: Mapped[list[FindingInstance]] = relationship(
        back_populates="knowledge_base",
        lazy="raise",
        passive_deletes=True,
    )

    __table_args__ = (
        # §13's documented unique indexes. `(rule_id, version)` is what makes
        # versioning coherent: one row per rule per version, and publishing
        # 1.1.0 leaves 1.0.0 intact for the findings that cite it.
        UniqueConstraint("rule_id", "version", name="uq_knowledge_base_rule_id_version"),
        UniqueConstraint("kb_id", "version", name="uq_knowledge_base_kb_id_version"),
        UniqueConstraint("slug", "version", name="uq_knowledge_base_slug_version"),
        CheckConstraint(
            "cvss_score IS NULL OR (cvss_score >= 0 AND cvss_score <= 10)",
            name="cvss_score",
        ),
        # §13 recommends knowledge_base_id, rule_id, slug, version, status.
        Index("idx_knowledge_base_security_check_id", "security_check_id"),
        Index("idx_knowledge_base_kb_id", "kb_id"),
        Index("idx_knowledge_base_rule_id", "rule_id"),
        Index("idx_knowledge_base_slug", "slug"),
        Index("idx_knowledge_base_status", "status"),
        # §8: "Only Published entries are available to reports and
        # dashboards." A partial index means the hot lookup — the current
        # article for a rule — never scans deprecated or archived versions.
        Index(
            "idx_knowledge_base_published",
            "security_check_id",
            postgresql_where=text("status = 'published'"),
        ),
    )

    def __repr__(self) -> str:
        return f"<KnowledgeBase kb_id={self.kb_id!r} v{self.version} status={self.status}>"
