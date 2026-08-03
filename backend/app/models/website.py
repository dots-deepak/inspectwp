"""Website — the primary security asset.

websites.md §1: "Every security scan, finding, report, and security score
originates from a website."

Verification is the load-bearing concept here. §5: "Only verified websites may
be scanned in production." That gate is what stops InspectWP being pointed at
a third party's server by someone who does not own it — the ethical constraint
in docs/00_OVERVIEW/00_PROJECT_VISION.md §13, enforced as a column rather than
a convention.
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
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import (
    ScanType,
    VerificationMethod,
    VerificationStatus,
    WebsiteStatus,
    pg_enum,
)
from app.models.mixins import SoftDeleteMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.scan_session import ScanSession


class Website(Base, UUIDMixin, TimestampMixin, SoftDeleteMixin):
    """A monitored website — websites.md.

    Soft delete IS permitted (DATABASE_SCHEMA.md §12), with §11's lifecycle
    Active -> Archived -> Soft Deleted. §5: "Historical scans remain available
    even if a website is archived."

    SECURITY-OVERVIEW COLUMNS ARE DENORMALIZED HERE — REVERSED IN STEP 7.

    Step 3 omitted them, reasoning that §18's "cached or maintained using
    background workers" pointed at Redis, where a TTL bounds staleness. That
    reasoning made a documented capability impossible.

    docs/04_API/FILTERING_AND_SORTING.md §5.2 makes `latest_security_score`
    and `latest_scan_date` FILTERABLE, naming their index source as
    "denormalized column"; docs/04_API/websites.md §9.1 makes them SORTABLE and
    calls ascending score "a worst-first list, which is the most useful default
    for an agency triaging a portfolio". Neither a filter nor an ORDER BY can
    be served from a Redis cache.

    websites.md §3.3 settles it directly: "They are denormalized columns
    updated once per scan completion, so returning them costs nothing beyond
    the row read... That is what makes the dashboard budget achievable."

    They are written ONLY by scan completion (Step 11), never by a user. Every
    one is nullable or zero-defaulted so a never-scanned website reports
    "no score" rather than "score of zero" — §11.4 is emphatic that conflating
    the two "would show a newly onboarded site as the least secure asset in
    the portfolio".
    """

    __tablename__ = "websites"

    # relationships.md §16: websites.project_id.
    # RESTRICT because §15 requires deleting a project to ARCHIVE its
    # websites, not remove them.
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Identity (§4) ─────────────────────────────────────────────────
    name: Mapped[str] = mapped_column(String(200), nullable=False)

    # §6: required, valid HTTP/HTTPS, publicly accessible, NORMALIZED BEFORE
    # STORAGE. 2048 is the practical URL ceiling and matches the validation
    # bound in docs/08_SECURITY/INPUT_VALIDATION.md §6.3.
    primary_url: Mapped[str] = mapped_column(String(2048), nullable=False)

    # What the user sees. May differ from `primary_url` after normalization —
    # storing both means the UI can show what was typed while the scanner uses
    # the canonical form.
    display_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    # §6: "Automatically extracted from the normalized URL." This is the
    # column the uniqueness rule and most lookups use, NOT primary_url —
    # `https://example.com` and `https://example.com/` are the same asset.
    normalized_domain: Mapped[str] = mapped_column(String(253), nullable=False)
    # 253 = maximum DNS name length.

    # §6: auto-generated, URL-safe, unique WITHIN THE PROJECT.
    slug: Mapped[str] = mapped_column(String(200), nullable=False)

    # ── Verification (§4, §7) ─────────────────────────────────────────
    verification_status: Mapped[VerificationStatus] = mapped_column(
        pg_enum(VerificationStatus, "verification_status"),
        nullable=False,
        default=VerificationStatus.PENDING,
        server_default=VerificationStatus.PENDING.value,
    )
    verification_method: Mapped[VerificationMethod | None] = mapped_column(
        pg_enum(VerificationMethod, "verification_method"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The token the site owner must publish. Stored so a verification attempt
    # can be re-checked without re-issuing, and so §7's file and meta-tag
    # methods share one value.
    verification_token: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # ── Token lifecycle (Step 8) — docs/04_API/websites.md §8.3, §8.6 ──
    # §8.6: token lifetime 7 days, "Long enough for a developer handover,
    # short enough to expire abandoned attempts".
    verification_token_issued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    verification_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # §8.6: maximum 20 attempts PER TOKEN. "Prevents using the check endpoint
    # as a request-generation tool."
    #
    # PER TOKEN, NOT PER WEBSITE — reset when a new token is issued, so a user
    # who genuinely cannot place a tag is not locked out permanently. The cap
    # exists to bound outbound requests, not to punish.
    verification_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # §8.3's `last_check_at` and `last_check_result`. The result is one of
    # §8.5's reason codes, stored so the state endpoint can report what
    # happened without re-running the check.
    last_verification_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_verification_result: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # ── Detected information (§4) ─────────────────────────────────────
    # Populated by the scanner, never by the user. Nullable because nothing is
    # known until the first scan runs.
    platform: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cms: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cms_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    hosting_provider: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # PostgreSQL INET rather than a string: it validates the value at the
    # storage layer and supports containment operators, which matters for the
    # private-range checks in docs/08_SECURITY/INPUT_VALIDATION.md §6.4.
    last_known_ip: Mapped[str | None] = mapped_column(INET, nullable=True)

    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # ── Scan configuration (§4) ───────────────────────────────────────
    auto_scan_enabled: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    default_scan_type: Mapped[ScanType] = mapped_column(
        pg_enum(ScanType, "scan_type"),
        nullable=False,
        default=ScanType.FULL_SCAN,
        server_default=ScanType.FULL_SCAN.value,
    )

    # NOTE: there is deliberately NO scan-intensity or rate column. Per-domain
    # scan limits are constants in code and cannot be raised by configuration
    # — docs/08_SECURITY/RATE_LIMITING.md §7.2. A column here would eventually
    # be raised for a large customer, and the commitment would stop being true.

    # ── Status (§4) ───────────────────────────────────────────────────
    status: Mapped[WebsiteStatus] = mapped_column(
        pg_enum(WebsiteStatus, "website_status"),
        nullable=False,
        default=WebsiteStatus.PENDING_VERIFICATION,
        server_default=WebsiteStatus.PENDING_VERIFICATION.value,
    )

    # ADDED IN STEP 7 — docs/04_API/websites.md §3.1, §10.1.
    # Separate from `status` for the same reason `projects.archived_at` is:
    # `status` answers "is it archived", `archived_at` answers "since when",
    # and only the second supports a selective restore.
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # ── Current security overview (§3.1, §3.3) ────────────────────────
    # DENORMALIZED, WRITTEN ONLY BY SCAN COMPLETION. See the class docstring
    # for why these are columns rather than a cache.
    #
    # NULL vs 0 IS LOAD-BEARING (§11.4): "A score of 0 means 'scanned and
    # catastrophic'. A score of null means 'not yet scanned'." So scores and
    # scan references are nullable, while COUNTS default to zero — a website
    # with no findings genuinely has zero findings.
    latest_security_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latest_grade: Mapped[str | None] = mapped_column(String(2), nullable=True)

    # Deliberately NOT a ForeignKey to `scan_sessions.id`.
    #
    # A real FK would create a circular dependency: a scan references its
    # website, and the website would reference its latest scan. Alembic cannot
    # order the two CREATE TABLEs, and an INSERT of either would violate the
    # other's constraint without a deferred check.
    #
    # It is a pointer into an append-only, never-deleted table (ADR-010), so
    # the referential guarantee an FK would add is already provided by the
    # immutability rule.
    latest_scan_id: Mapped[UUID | None] = mapped_column(nullable=True)
    latest_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # §3.1's per-severity breakdown, over OPEN findings on the latest scan.
    open_finding_count: Mapped[int] = mapped_column(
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

    # LIFETIME count, unlike the severity counts above — §3.1.
    total_scan_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # §3.1. A boolean rather than the version string, which `cms_version`
    # already holds: the FINDING is "a version is exposed", and that is what a
    # dashboard shows.
    cms_version_detected: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )

    # ── Relationships ─────────────────────────────────────────────────
    project: Mapped[Project] = relationship(back_populates="websites", lazy="raise")

    # 1 : N — relationships.md §7. NO cascade: §15 is explicit that deleting a
    # website must never remove scan sessions, findings, or reports.
    scan_sessions: Mapped[list[ScanSession]] = relationship(
        back_populates="website",
        lazy="raise",
        passive_deletes=True,
        order_by="desc(ScanSession.started_at)",
    )

    __table_args__ = (
        # §12: unique composite (project_id, normalized_domain). This encodes
        # §5's "The same URL cannot exist twice for the same user" while
        # permitting "Different users may monitor the same public website" —
        # two agencies auditing one client's site is legitimate, and a global
        # unique on the domain would forbid it.
        # PARTIAL UNIQUE INDEXES — changed in Step 7, for the reason given on
        # `projects`. A table-wide constraint spans soft-deleted rows, which
        # contradicts §10.3: a deleted website "returns 404 on every subsequent
        # request". A user who deletes a website and re-registers the same
        # domain would otherwise get `website_url_taken` naming a record they
        # cannot see, open, or delete again.
        Index(
            "uq_websites_project_id_normalized_domain",
            "project_id",
            "normalized_domain",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_websites_project_id_slug",
            "project_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # Mirrors `ck_scan_sessions_security_score`. DATABASE_SCHEMA.md §13
        # requires the DATABASE to enforce business rules rather than trusting
        # the application — a denormalized copy needs the same guard as the
        # value it is copied from, or the copy can drift out of range.
        CheckConstraint(
            "latest_security_score IS NULL "
            "OR (latest_security_score >= 0 AND latest_security_score <= 100)",
            name="latest_security_score",
        ),
        # docs/04_API/FILTERING_AND_SORTING.md §5.2 makes these filterable and
        # §9.1 makes them sortable — "worst-first" is the documented triage
        # view. An unindexed sort over a portfolio is a full table sort, which
        # §3.1 of that document forbids exposing.
        Index("idx_websites_latest_security_score", "latest_security_score"),
        Index("idx_websites_latest_scan_at", "latest_scan_at"),
        # §12 recommends project_id, normalized_domain, verification_status,
        # status, created_at.
        Index("idx_websites_project_id", "project_id"),
        Index("idx_websites_normalized_domain", "normalized_domain"),
        Index("idx_websites_verification_status", "verification_status"),
        Index("idx_websites_status", "status"),
        Index("idx_websites_created_at", "created_at"),
        # Supports the per-domain accounting in
        # docs/08_SECURITY/RATE_LIMITING.md §7 — "how many websites across the
        # platform share this registrable domain" must be answerable without a
        # sequential scan, since the ceiling is enforced platform-wide rather
        # than per tenant.
        Index("idx_websites_domain_status", "normalized_domain", "status"),
        # Partial index over non-deleted rows. Declared here rather than on
        # the mixin because a mixin `__table_args__` is silently overridden.
        SoftDeleteMixin.active_rows_index("websites"),
    )

    def __repr__(self) -> str:
        return f"<Website id={self.id} domain={self.normalized_domain!r} status={self.status}>"
