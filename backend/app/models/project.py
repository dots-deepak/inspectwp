"""Project — the organizational container between a user and their websites.

projects.md §1: "a logical container for one or more websites owned by a
user". It is the ownership boundary — docs/08_SECURITY/AUTHORIZATION.md §5.1
resolves every tenant-scoped resource by walking up to `projects.owner_id`.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import ProjectStatus, pg_enum
from app.models.mixins import SoftDeleteMixin, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.website import Website


class Project(Base, UUIDMixin, TimestampMixin, SoftDeleteMixin):
    """A named grouping of websites — projects.md.

    Soft delete IS permitted (DATABASE_SCHEMA.md §12), and §10 defines the
    lifecycle Active -> Archived -> Soft Deleted. §5: "Deleting a project must
    not immediately delete historical scan data."

    NO STATISTICS COLUMNS. §4 lists website count, total scans, open findings,
    last scan date, and average score as "Calculated values only", and §17
    requires them to be computed or refreshed by background jobs rather than
    stored. A denormalised counter here would drift from the truth, and
    reporting a stale finding count is precisely the kind of inaccuracy
    docs/00_OVERVIEW/00_PROJECT_VISION.md §4 forbids.
    """

    __tablename__ = "projects"

    # DOCUMENTATION CONFLICT, resolved in favour of `owner_id`.
    #
    #   relationships.md §16 (FK overview table) : `projects | user_id`
    #   projects.md §11 (index strategy)         : `owner_id`, and the
    #                                              composite `(owner_id, slug)`
    #
    # `owner_id` wins because projects.md is the entity-specific document and
    # names it three times, including in two index definitions that could not
    # be created against a column called `user_id`. The FK column and the
    # documented indexes have to agree, and only one of the two names permits
    # that.
    #
    # Flagged for reconciliation: relationships.md §16 should be amended to
    # read `owner_id`.
    #
    # RESTRICT, not CASCADE: DATABASE_SCHEMA.md §18 requires archiving a user
    # rather than destroying their history. A hard delete of a user with live
    # projects should fail loudly rather than silently removing scan history.
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Identity (§4) ─────────────────────────────────────────────────
    # §6: required, trimmed, unique per user.
    #
    # WIDENED FROM 200 TO 255 IN STEP 6. projects.md §6 leaves the maximum
    # "defined by application", and docs/04_API/projects.md §6.1 then defines
    # it: "1-255 characters". At 200 a documented-valid 220-character name
    # would be accepted by validation and rejected by the database — a
    # contract violation that surfaces as a 500.
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    # §6: auto-generated, URL-safe, unique per user. Stored rather than
    # derived so a rename does not silently change a URL a user bookmarked.
    slug: Mapped[str] = mapped_column(String(200), nullable=False)

    # §6: optional, plain text or sanitized markdown, HTML not permitted.
    # `Text` rather than `String(n)` — a description has no natural bound, and
    # PostgreSQL stores both identically.
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Status (§4) ───────────────────────────────────────────────────
    # §5: "Archived projects cannot accept new websites until restored."
    status: Mapped[ProjectStatus] = mapped_column(
        pg_enum(ProjectStatus, "project_status"),
        nullable=False,
        default=ProjectStatus.ACTIVE,
        server_default=ProjectStatus.ACTIVE.value,
    )

    # ADDED IN STEP 6. docs/04_API/projects.md §3.1 lists `archived_at` in the
    # resource representation, and §12.1 requires archiving to stamp it.
    #
    # SEPARATE FROM `status`, not redundant with it. `status` answers "is this
    # archived"; `archived_at` answers "since when" — and §12.2's selective
    # restore needs the second question answered. Restoring a project restores
    # only the websites archived BY that archival, which is decidable only by
    # comparing timestamps. A boolean cannot express it.
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    # ── Relationships ─────────────────────────────────────────────────
    owner: Mapped[User] = relationship(back_populates="projects", lazy="raise")

    # 1 : N — relationships.md §6. No delete cascade: §15 says deleting a
    # project should ARCHIVE its websites, and the scan history beneath them
    # must survive regardless.
    websites: Mapped[list[Website]] = relationship(
        back_populates="project",
        lazy="raise",
        passive_deletes=True,
    )

    __table_args__ = (
        # §5: "Project names must be unique per user. Different users may use
        # the same project name." Scoping the constraint to the owner is what
        # expresses that — a global unique on `name` would let one user's
        # choice of "Client A" block everyone else's.
        # PARTIAL UNIQUE INDEXES, NOT TABLE CONSTRAINTS — changed in Step 6.
        #
        # A plain UNIQUE constraint spans every row, including soft-deleted
        # ones. That contradicts docs/04_API/projects.md §12.3, which states a
        # deleted project "is gone from the user's perspective" and returns 404
        # "on every subsequent request, including by its former owner".
        #
        # With a table-wide constraint, a user who deletes "Client A" and
        # recreates it receives `project_name_taken` naming a project they
        # cannot see, cannot open, and cannot delete again. The name is held
        # hostage by an invisible row.
        #
        # A partial index scoped to live rows enforces the documented rule —
        # §5's "Project names must be unique per user" — over exactly the rows
        # the user can actually observe.
        #
        # PostgreSQL enforces these identically to a constraint; the only loss
        # is that they cannot be referenced by a foreign key, which nothing
        # does.
        Index(
            "uq_projects_owner_id_slug",
            "owner_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_projects_owner_id_name",
            "owner_id",
            "name",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # §11 recommends owner_id, slug, status, created_at.
        Index("idx_projects_owner_id", "owner_id"),
        Index("idx_projects_status", "status"),
        Index("idx_projects_created_at", "created_at"),
        # Composite for the dashboard's default query: this owner's active
        # projects, newest first. Ordering the columns
        # (equality, equality, range) lets one index satisfy the whole
        # predicate plus the sort.
        Index("idx_projects_owner_status_created", "owner_id", "status", "created_at"),
        # Partial index over non-deleted rows. Declared here rather than on
        # the mixin because a mixin `__table_args__` is silently overridden.
        SoftDeleteMixin.active_rows_index("projects"),
    )

    def __repr__(self) -> str:
        return f"<Project id={self.id} slug={self.slug!r} status={self.status}>"
