"""Profile — personalization, kept out of the authentication path.

profiles.md §1: separating profile information from `users` "keeps
authentication lightweight while allowing user preferences to evolve
independently". Every login reads `users`; almost nothing reads `profiles`.

§10 is emphatic about what must NEVER be stored here: passwords, password
hashes, JWT tokens, API keys, OAuth tokens, session information. None of
those columns exist, which is the enforcement.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import ForeignKey, Index, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ReportFormat, Theme, pg_enum
from app.models.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User


class Profile(Base, UUIDMixin, TimestampMixin):
    """User preferences and personalization — profiles.md.

    NO SoftDeleteMixin. DATABASE_SCHEMA.md §12 does not list `profiles` among
    the soft-deletable tables, and profiles.md §5 says deleting a user removes
    the profile outright — so it is hard-deleted via the parent's cascade.
    """

    __tablename__ = "profiles"

    # 1 : 1 — relationships.md §4, §16. UNIQUE is what makes it 1:1 rather
    # than 1:N; without it the schema would permit a second profile row and
    # "every user has exactly one profile" (§3) would be application-only.
    #
    # ondelete CASCADE matches §5: "Deleting a user removes the associated
    # profile." This is the one place a cascade delete is correct, because a
    # profile carries no historical security value.
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    # ── Identity (§4) ─────────────────────────────────────────────────
    # §6: HTML not allowed. Enforced by output encoding
    # (docs/08_SECURITY/OUTPUT_ENCODING.md §7), not by the column — the
    # database stores what was observed and each consumer escapes for its own
    # context.
    first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    # `../04_API/profile.md` §128: reports carry a "prepared by" attribution, and
    # Phase 2 white-label reporting needs both. Collected once here rather than
    # asked for at every report generation.
    job_title: Mapped[str | None] = mapped_column(String(100), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # ── Localization (§4) ─────────────────────────────────────────────
    # §6: must be a valid IANA time zone, e.g. `Asia/Kolkata`. Stored as text
    # because the IANA database changes independently of our schema — an enum
    # would need a migration whenever a zone is added or renamed.
    timezone: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UTC", server_default="UTC"
    )
    language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="en", server_default="en"
    )
    date_format: Mapped[str] = mapped_column(
        String(32), nullable=False, default="YYYY-MM-DD", server_default="YYYY-MM-DD"
    )
    time_format: Mapped[str] = mapped_column(
        String(8), nullable=False, default="24h", server_default="24h"
    )
    # `../04_API/profile.md` §138 — enum `monday` | `sunday`, default `monday`.
    # Specified by the API document and absent from this table's own document,
    # which is why it arrived in a later migration than its neighbours. It is
    # stored rather than derived because §269 promises the field is always
    # present, and a preference the API accepts and then discards is worse than
    # one it refuses outright.
    first_day_of_week: Mapped[str] = mapped_column(
        String(8), nullable=False, default="monday", server_default="monday"
    )

    # ── Appearance (§4) ───────────────────────────────────────────────
    # §11 default: System.
    theme: Mapped[Theme] = mapped_column(
        pg_enum(Theme, "theme"),
        nullable=False,
        default=Theme.SYSTEM,
        server_default=Theme.SYSTEM.value,
    )
    accent_color: Mapped[str | None] = mapped_column(String(7), nullable=True)
    # 7 = `#RRGGBB`. Narrow on purpose: a hex colour interpolated into a
    # <style> block is a CSS injection point, and constraining the column
    # complements the strict pattern validation in
    # docs/08_SECURITY/XSS.md §6.2.

    table_density: Mapped[str] = mapped_column(
        String(16), nullable=False, default="comfortable", server_default="comfortable"
    )
    sidebar_collapsed: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )

    # ── Dashboard preferences (§4) ────────────────────────────────────
    # Nullable UUIDs WITHOUT a ForeignKey. A preference pointing at a deleted
    # project must not block that project's deletion, and an enforced FK would
    # either prevent it or null the value as a side effect. The application
    # treats a dangling preference as "no preference".
    default_project_id: Mapped[UUID | None] = mapped_column(nullable=True)
    default_website_id: Mapped[UUID | None] = mapped_column(nullable=True)
    default_dashboard: Mapped[str] = mapped_column(
        String(32), nullable=False, default="overview", server_default="overview"
    )
    default_report_format: Mapped[ReportFormat] = mapped_column(
        pg_enum(ReportFormat, "report_format"),
        nullable=False,
        default=ReportFormat.HTML,
        server_default=ReportFormat.HTML.value,
    )
    # `../04_API/profile.md` §153, §155. Stored as text for the reason given in
    # the migration: every small preference vocabulary in this table is text, so
    # adding a fourth scan view is a one-line change rather than a migration.
    preferred_scan_view: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="grouped_by_severity",
        server_default="grouped_by_severity",
    )
    default_report_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="technical", server_default="technical"
    )

    # ── Notification preferences (§4) ─────────────────────────────────
    # Separate boolean columns rather than a JSONB blob. DATABASE_SCHEMA.md
    # §15 restricts JSONB to semi-structured data and warns against storing
    # relational data inside JSON; these are a fixed, queryable set — "email
    # every user with weekly summaries enabled" is an indexable query on
    # columns and a full scan on JSON.
    email_notifications: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    scan_completion_alerts: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    security_alert_notifications: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    weekly_summary: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    monthly_summary: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    # `../04_API/profile.md` §167–168, §172. A failed scan and a Critical finding
    # default ON — they are the reason the product was bought. `product_updates`
    # defaults OFF because §180 requires marketing email to be opt-in.
    scan_failure: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    critical_findings: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default=text("true")
    )
    product_updates: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )

    # ── Accessibility (§4) ────────────────────────────────────────────
    # Persisted per-user rather than left to the browser, so the preference
    # follows the account across devices — docs/05_FRONTEND/ACCESSIBILITY.md.
    high_contrast_mode: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    reduced_motion: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    # `../04_API/profile.md` §201: "0.875–1.5, in steps of 0.125". THREE OF THOSE
    # SIX STEPS ARE NOT WHOLE PERCENTAGES, which is why this is Numeric and not the
    # Integer percent it started as — 0.875 stored as an integer percent rounds to
    # 88 and reads back as 0.88, a value the contract does not permit. Numeric
    # holds the wire value verbatim, so no conversion exists to get wrong.
    font_scale: Mapped[Decimal] = mapped_column(
        Numeric(precision=4, scale=3),
        nullable=False,
        default=Decimal("1.000"),
        server_default=text("1.000"),
    )

    # ── Relationships ─────────────────────────────────────────────────
    user: Mapped[User] = relationship(back_populates="profile", lazy="raise")

    __table_args__ = (
        # §12: user_id (unique — already indexed by the unique constraint),
        # language, timezone. The latter two support locale-batched jobs such
        # as "send the weekly summary at 08:00 local time".
        Index("idx_profiles_language", "language"),
        Index("idx_profiles_timezone", "timezone"),
    )

    def __repr__(self) -> str:
        return f"<Profile id={self.id} user_id={self.user_id}>"
