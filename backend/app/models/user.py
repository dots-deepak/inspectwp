"""User — the ownership root.

users.md §1: "This entity is the root of ownership throughout the
application." Every project, website, scan, finding, and report resolves to
exactly one user by walking upward through this chain.

LAZY LOADING — all relationships use `lazy="raise"`. Under the async engine
an implicit lazy load raises `MissingGreenlet` at runtime anyway; `raise`
converts that into an immediate, readable error naming the attribute. It also
makes N+1 queries impossible to write by accident: a repository must state
`selectinload(User.projects)`, which is a deliberate act.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import UserRole, UserStatus, pg_enum
from app.models.mixins import SoftDeleteMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.profile import Profile
    from app.models.project import Project
    from app.models.refresh_token import RefreshToken


class User(Base, UUIDMixin, TimestampMixin, SoftDeleteMixin):
    """An authenticated account — users.md.

    Responsible for authentication, identity, ownership, and account status
    (§2). Explicitly NOT responsible for scan data, reports, findings, or the
    knowledge base — those hang off websites, not users.

    Soft delete IS permitted here (DATABASE_SCHEMA.md §12). §18's cascade
    strategy archives the user and RETAINS historical scans rather than
    destroying them.
    """

    __tablename__ = "users"

    # ── Identity ──────────────────────────────────────────────────────
    # §5: email must be unique. §6: lowercase and RFC compliant — the
    # citext-style normalisation is an application concern; the database
    # enforces only uniqueness of the stored value.
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)

    # 320 = 64 local part + @ + 255 domain, the RFC 5321 maximum. Chosen over
    # an arbitrary 255 so a legitimate address is never silently truncated.

    display_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    # §4 Identity lists Avatar. A URL rather than binary: the database is not
    # a file store (reports.md §13 applies the same reasoning to artifacts).
    avatar_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    # ── Authentication ────────────────────────────────────────────────
    # §9: "Passwords are never stored. Only password hashes." The column is
    # sized for a full Argon2id PHC string, which encodes the algorithm,
    # version, and cost parameters alongside the digest — that is what lets
    # docs/08_SECURITY/PASSWORD_POLICY.md §5.1 upgrade a hash transparently on
    # next login by comparing stored parameters against current configuration.
    #
    # NOTE: no authentication LOGIC is implemented in Step 3. This is storage.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # §4 Authentication. Separate from `status` because a user may be
    # unverified yet active, or verified yet suspended — one enum cannot
    # express two independent axes.
    is_email_verified: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # §4: Last Login, Login Count. Retained for the account-recognition
    # signal in docs/08_SECURITY/AUTHENTICATION.md §10.3 — a user who can see
    # their own login history notices a login they did not make, which is the
    # earliest available detection for an individual account compromise.
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # ── Account ───────────────────────────────────────────────────────
    # §7 lifecycle: Registered -> Email Verification -> Active -> Suspended
    # -> Archived.
    status: Mapped[UserStatus] = mapped_column(
        pg_enum(UserStatus, "user_status"),
        nullable=False,
        default=UserStatus.PENDING_VERIFICATION,
        server_default=UserStatus.PENDING_VERIFICATION.value,
    )

    # ── Authorization (Step 5) ────────────────────────────────────────
    # docs/04_API/AUTHENTICATION.md §12. Added in Step 5 because the role model
    # only becomes meaningful once there is an authenticated principal to
    # attach it to.
    #
    # DEFAULTS TO THE LEAST PRIVILEGE. A new account is `free_user`; there is
    # no code path that creates an administrator, which must be granted
    # deliberately by an operator. A default of anything higher would mean a
    # bug in registration silently mints privileged accounts.
    #
    # The role is COPIED INTO the access token as a claim (§4.1) so that role
    # checks cost nothing, and the token's 15-minute lifetime is what bounds
    # how long a demotion takes to take effect. §4.2 draws the line: a role is
    # cacheable in a short-lived token, a resource list is not.
    role: Mapped[UserRole] = mapped_column(
        pg_enum(UserRole, "user_role"),
        nullable=False,
        default=UserRole.FREE_USER,
        server_default=UserRole.FREE_USER.value,
    )

    # ── Relationships ─────────────────────────────────────────────────
    # 1 : 1 — relationships.md §4. `uselist=False` makes this a scalar.
    # cascade delete-orphan because profiles.md §5 states "Deleting a user
    # removes the associated profile": a profile cannot exist without a user,
    # so it is genuinely owned rather than merely referenced.
    profile: Mapped[Profile | None] = relationship(
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="raise",
    )

    # 1 : N — relationships.md §5. NO delete cascade: DATABASE_SCHEMA.md §18
    # requires deleting a user to archive rather than destroy, so projects
    # (and the scan history beneath them) survive. `passive_deletes` keeps
    # SQLAlchemy from silently nulling the FK on flush.
    projects: Mapped[list[Project]] = relationship(
        back_populates="owner",
        lazy="raise",
        passive_deletes=True,
    )

    # 1 : N — Step 5. Refresh tokens ARE cascade-deleted, unlike projects.
    # The reasoning differs because the data differs: a refresh token is a live
    # credential with no historical value, while a project is the root of scan
    # history that DATABASE_SCHEMA.md §18 requires to survive its owner.
    # Retaining a deleted user's credentials would be a liability, not a record.
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        back_populates="user",
        lazy="raise",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        # users.md §10: unique on email, standard on status and created date.
        # The unique constraint above already creates an index on `email`, so
        # a second one would be redundant.
        Index("idx_users_status", "status"),
        Index("idx_users_created_at", "created_at"),
        # Supports the dormant-account sweep in
        # docs/08_SECURITY/PRIVACY.md §8.4 without scanning the table.
        Index("idx_users_last_login_at", "last_login_at"),
        # Partial index over non-deleted rows — SoftDeleteMixin §. Declared
        # here rather than on the mixin because a mixin `__table_args__` is
        # silently overridden by this tuple.
        SoftDeleteMixin.active_rows_index("users"),
    )

    def __repr__(self) -> str:
        # Email is deliberately ABSENT. A repr reaches logs and tracebacks,
        # and an email address is personal data
        # (docs/08_SECURITY/PRIVACY.md §4.1). The id is sufficient to
        # correlate, and docs/10_DEPLOYMENT/LOGGING.md §6.2 keeps identifying
        # values out of log fields.
        return f"<User id={self.id} status={self.status}>"
