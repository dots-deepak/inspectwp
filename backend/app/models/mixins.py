"""Reusable column mixins.

Three mixins, applied per DATABASE_SCHEMA.md §9, §10, and §12.

IMPORTANT — SoftDeleteMixin is NOT applied to every model. §12 permits soft
delete on `users`, `projects`, and `websites` ONLY, and forbids it on
`scan_sessions`, `finding_instances`, `reports`, `security_checks`, and
`knowledge_base`: "Historical security information must remain immutable."

Giving an immutable table a `deleted_at` column would make it *look*
soft-deletable and invite a service to set it, which is exactly the erosion
ADR-010 exists to prevent. The absence of the column is the control.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column


class UUIDMixin:
    """UUID version 4 primary key — DATABASE_SCHEMA.md §9, ADR-005.

    Not a sequential integer. §9 lists prevention of enumeration attacks
    among the reasons: `/scans/1041` implies `/scans/1040` exists and leaks
    how many scans the platform has run, while a UUIDv4 has no neighbours and
    no ordinal meaning.

    A UUID is NOT an access control — it makes guessing infeasible, and the
    ownership check is what denies access
    (docs/08_SECURITY/AUTHORIZATION.md §8.1).

    Generated on BOTH sides: `default` gives the ORM an id before flush so
    relationships can be wired in memory, and `server_default` means a row
    inserted by a migration or an administrative script still gets a valid
    key. `gen_random_uuid()` is built into PostgreSQL 13+, so no extension is
    required.
    """

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
        sort_order=-100,  # keep `id` first in CREATE TABLE
    )


class TimestampMixin:
    """`created_at` / `updated_at` — DATABASE_SCHEMA.md §10.

    §10's rules: UTC, timezone aware, BACKEND GENERATED, never client
    supplied. Server-side defaults rather than Python defaults enforce the
    third rule at the storage layer — a row written by a migration or a
    maintenance script carries a correct timestamp too, and no caller can
    supply its own.

    `timezone=True` maps to `TIMESTAMPTZ`. Without it PostgreSQL stores a
    naive local timestamp, and docs/04_API/API_GUIDELINES.md §3 requires
    RFC 3339 UTC on the wire — a conversion that cannot be done correctly
    from a value whose zone was never recorded.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        sort_order=100,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        # Fires on UPDATE. Note this is SQLAlchemy-side: a raw SQL UPDATE
        # bypasses it, which is acceptable because raw UPDATEs are restricted
        # to migrations (docs/08_SECURITY/SQL_INJECTION.md §8.1).
        onupdate=func.now(),
        sort_order=101,
    )


class SoftDeleteMixin:
    """Soft deletion — DATABASE_SCHEMA.md §12, applied to 3 tables only.

    Permitted: users, projects, websites.
    Forbidden: scan_sessions, finding_instances, reports, security_checks,
    knowledge_base.

    relationships.md §15 explains the intent: deleting a website "should never
    remove Scan Sessions, Findings, Reports — the website becomes archived".
    Ownership records can disappear; the security history they produced
    cannot.

    `is_deleted` is a generated-in-Python convenience only. The AUTHORITATIVE
    field is `deleted_at`: a nullable timestamp answers both "is it deleted"
    and "when", where a boolean answers only the first and then needs a
    second column to answer the second.
    """

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        sort_order=102,
    )

    #: DATABASE_SCHEMA.md §11 reserves `deleted_by` for future enterprise
    #: editions. Declared now because adding a nullable column later is
    #: additive and safe, while backfilling attribution is impossible.
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True,
        default=None,
        sort_order=103,
    )

    # NOTE: the partial "live rows" index is declared explicitly in each of
    # the three consuming models rather than here.
    #
    # A `__table_args__` on this mixin is SILENTLY OVERRIDDEN by the
    # `__table_args__` the model itself declares — Python attribute
    # resolution finds the subclass's tuple first, and SQLAlchemy never warns.
    # The index simply does not exist, which is invisible until a query plan
    # is inspected in production. `active_rows_index()` below builds it so the
    # definition is still written once.

    @staticmethod
    def active_rows_index(table_name: str) -> Index:
        """Partial index over live rows only.

        Almost every query filters `deleted_at IS NULL`. A partial index is
        smaller than a full one and stays small as deleted rows accumulate,
        because deleted rows are simply not in it.
        """
        return Index(
            f"idx_{table_name}_active",
            "deleted_at",
            postgresql_where=text("deleted_at IS NULL"),
        )

    @property
    def is_deleted(self) -> bool:
        """True when the row has been soft deleted."""
        return self.deleted_at is not None


class AuditedMixin:
    """`created_by` / `updated_by` — DATABASE_SCHEMA.md §11, "where appropriate".

    Applied to administrator-authored content (`security_checks`,
    `knowledge_base`) rather than to user-owned rows, where ownership is
    already carried by a foreign key.

    Deliberately NOT a ForeignKey to `users.id`: §18's cascade strategy
    retains historical records after a user is archived, and an enforced FK
    would either block that deletion or null the attribution. The value is an
    attribution record, not a live reference — the same reasoning
    docs/08_SECURITY/AUDIT_LOGGING.md §9.3 applies to pseudonymised audit
    events.
    """

    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True, default=None, sort_order=104
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True, default=None, sort_order=105
    )


class ActiveFlagMixin:
    """Simple enabled/disabled flag for catalog rows."""

    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )


__all__ = [
    "ActiveFlagMixin",
    "AuditedMixin",
    "SoftDeleteMixin",
    "TimestampMixin",
    "UUIDMixin",
]
