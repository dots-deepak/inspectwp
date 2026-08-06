"""SecurityCheck — the static definition of a scanner rule.

security_checks.md §1: this is "the master catalog of scanner capabilities",
distinct from `finding_instances`, which are the RESULTS of running them.

§8: "Rules may be disabled without being deleted. Historical findings continue
to reference deprecated rules." relationships.md §15 puts it more strongly:
rules "should never be physically deleted". So there is no soft-delete column
here — `status` carries DEPRECATED and DISABLED, and the row stays forever
because findings from 2026 must still resolve the rule that produced them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Index,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    Confidence,
    RuleCategory,
    RuleStatus,
    Severity,
    pg_enum,
)
from app.models.mixins import ActiveFlagMixin, AuditedMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.finding_instance import FindingInstance
    from app.models.knowledge_base import KnowledgeBase


class SecurityCheck(Base, UUIDMixin, TimestampMixin, AuditedMixin, ActiveFlagMixin):
    """A scanner rule definition — security_checks.md.

    NO SoftDeleteMixin — DATABASE_SCHEMA.md §12 forbids it for
    `security_checks`.
    """

    __tablename__ = "security_checks"

    # ── Identity (§4) ─────────────────────────────────────────────────
    # The human-facing rule identifier: `HDR-001`, `SSL-003`.
    # docs/02_SCANNER/SCANNER_CATALOG.md §12 maps it to the knowledge base as
    # `HDR-001 -> KB-HDR-001`.
    #
    # §17: "Rule IDs and slugs must be globally unique."
    #
    # PERMANENT. docs/09_TESTING/REGRESSION_TESTING.md §5.4 forbids renaming a
    # check identifier: historical findings store it, so a rename orphans
    # every finding ever produced. That makes it a data-integrity constraint,
    # not a naming preference.
    rule_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)

    # §9: semantic version, e.g. `1.0.0`. Findings snapshot the version that
    # detected them so an improved rule does not rewrite history.
    version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="1.0.0", server_default="1.0.0"
    )

    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Classification (§4, §5) ───────────────────────────────────────
    # §5: "Each rule belongs to exactly one primary category."
    category: Mapped[RuleCategory] = mapped_column(
        pg_enum(RuleCategory, "rule_category"), nullable=False
    )

    # §6: the DEFAULT severity. "Individual findings store their own severity
    # snapshot" — this value seeds a finding and is never read back to
    # recompute one.
    severity: Mapped[Severity] = mapped_column(pg_enum(Severity, "severity"), nullable=False)

    # §4: Confidence Strategy — the confidence a detection normally warrants.
    default_confidence: Mapped[Confidence] = mapped_column(
        pg_enum(Confidence, "confidence"),
        nullable=False,
        default=Confidence.HIGH,
        server_default=Confidence.HIGH.value,
    )

    # ── Standards (§4, §11, §12, §13) ─────────────────────────────────
    # §11 and §12: "one or more" OWASP categories and CWE identifiers — hence
    # arrays rather than scalars.
    #
    # ARRAY rather than a join table: these are opaque labels that are
    # filtered and displayed, never joined to a mappings entity.
    # DATABASE_SCHEMA.md §15's warning against relational data in JSON does
    # not apply — an ARRAY of text is a first-class, indexable PostgreSQL type.
    owasp_categories: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=list, server_default=text("'{}'")
    )
    cwe_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, default=list, server_default=text("'{}'")
    )

    # §13: "Every rule stores a default CVSS Base Score."
    # Numeric(3, 1) exactly fits 0.0–10.0. NOT a float: 9.8 is not
    # representable in binary floating point, and a severity threshold
    # comparison that is off by 1e-16 is a real defect.
    cvss_base_score: Mapped[float | None] = mapped_column(Numeric(3, 1), nullable=True)
    # `../04_API/knowledge_base.md` §129 publishes the vector alongside the score.
    # Stored rather than derived: nothing in the code can reconstruct the metric
    # choices a human made when assigning it.
    cvss_vector: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # §132 — the CWE's official title. `cwe_ids` holds the identifiers; this holds
    # the name of the primary one, because a client showing "CWE-693" without
    # "Protection Mechanism Failure" has shown the user nothing.
    cwe_name: Mapped[str | None] = mapped_column(String(300), nullable=True)

    # ── Scanner (§4) ──────────────────────────────────────────────────
    # §8: "Every rule belongs to one scanner module."
    scanner_module: Mapped[str] = mapped_column(String(64), nullable=False)

    # §7: only PRODUCTION rules execute during normal scans.
    status: Mapped[RuleStatus] = mapped_column(
        pg_enum(RuleStatus, "rule_status"),
        nullable=False,
        default=RuleStatus.DRAFT,
        server_default=RuleStatus.DRAFT.value,
    )

    # ── References (§4) ───────────────────────────────────────────────
    documentation_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    internal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Rule-set lifecycle (`../04_API/knowledge_base.md` §137–138) ────
    # Which rule-set release introduced and retired the check.
    #
    # `introduced_in_version` IS NULLABLE THOUGH §5.1 MARKS IT REQUIRED. The 65
    # rules already in the catalog were introduced by releases nobody recorded,
    # and a fabricated version is not correctable later — nothing would
    # distinguish it from a real one. Null says "unknown", which is true.
    introduced_in_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    deprecated_in_version: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # NOTE: there is deliberately NO `knowledge_base_id` column here.
    # security_checks.md §4 lists one under References, but relationships.md
    # §16 — the authoritative foreign-key table — places `security_check_id`
    # on `knowledge_base` instead. Declaring both would create a CIRCULAR
    # foreign key, which cannot be satisfied by a single INSERT and needs a
    # deferred constraint to resolve. The active article is reachable through
    # the `knowledge_base_entries` relationship below.

    # ── Relationships ─────────────────────────────────────────────────
    # 1 : N — relationships.md §10. "A security rule may detect findings
    # across thousands of websites. The rule is reusable. The findings are
    # unique."
    findings: Mapped[list[FindingInstance]] = relationship(
        back_populates="security_check",
        lazy="raise",
        passive_deletes=True,
    )

    # relationships.md §11 calls this 1 : 1, and knowledge_base.md §7 versions
    # articles independently — so PHYSICALLY it is 1 : N with at most one
    # PUBLISHED row at a time (knowledge_base.md §5: "Each Security Check
    # should have one active Knowledge Base entry").
    #
    # Modelling it as a collection is what preserves §5's other requirement:
    # "Historical findings must continue referencing the version used when
    # they were detected." A strict 1:1 would force an UPDATE on publish and
    # destroy the prior version.
    knowledge_base_entries: Mapped[list[KnowledgeBase]] = relationship(
        back_populates="security_check",
        lazy="raise",
        passive_deletes=True,
        order_by="desc(KnowledgeBase.version)",
    )

    __table_args__ = (
        # §13: CVSS base scores run 0.0–10.0. DATABASE_SCHEMA.md §13 requires
        # the DATABASE to enforce business rules rather than trusting the
        # application, so this is a CHECK rather than a Pydantic validator.
        CheckConstraint(
            "cvss_base_score IS NULL OR (cvss_base_score >= 0 AND cvss_base_score <= 10)",
            name="cvss_base_score",
        ),
        # §18 recommends rule_id, slug, category, severity, status, enabled.
        # rule_id and slug are already indexed by their unique constraints.
        Index("idx_security_checks_category", "category"),
        Index("idx_security_checks_severity", "severity"),
        Index("idx_security_checks_status", "status"),
        Index("idx_security_checks_is_enabled", "is_enabled"),
        # The scanner's startup query: every rule it should actually run.
        # §20 notes rules are loaded once at initialization, so this runs
        # rarely and must be exact rather than fast — a partial index keeps it
        # small regardless of how many deprecated rules accumulate.
        Index(
            "idx_security_checks_executable",
            "scanner_module",
            "category",
            postgresql_where=text("status = 'production' AND is_enabled = true"),
        ),
    )

    def __repr__(self) -> str:
        return f"<SecurityCheck rule_id={self.rule_id!r} v{self.version} status={self.status}>"
