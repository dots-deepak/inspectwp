"""SQLAlchemy declarative base and metadata conventions.

No models are defined here or anywhere yet — Step 2 creates no tables.
This module exists so that Alembic has a `target_metadata` to compare
against and so models added later inherit consistent constraint naming.

The naming convention is the load-bearing part. Without it PostgreSQL
generates constraint names, Alembic autogenerate cannot reliably identify
them, and a `downgrade()` that must drop a constraint has no stable name to
reference. docs/10_DEPLOYMENT/DATABASE.md §5.4 requires a working downgrade
for every rollback-eligible release, so this is a prerequisite rather than a
style preference.
"""

from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

#: Deterministic constraint names so Alembic autogenerate and downgrade work.
#: `idx` index, `uq` unique, `ck` check, `fk` foreign key, `pk` primary key.
#: Prefixes follow DATABASE_SCHEMA.md §8 — `idx_users_email`, `uq_users_email`,
#: `ck_security_score`, `pk_users`.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "idx_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for every ORM model.

    Models live in `app/models/`, one module per table, and the schema is
    authoritative in docs/03_DATABASE/. Primary keys are UUIDs per ADR-005 —
    sequential integers disclose volume and adjacency, and a UUID has no
    neighbours to enumerate.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# NOTE: TimestampMixin previously lived here. It now lives in
# `app/models/mixins.py` alongside UUIDMixin and SoftDeleteMixin, so that all
# reusable column mixins are defined in one place. Two definitions of the same
# mixin is how half the tables end up with a subtly different `updated_at`.

__all__ = ["NAMING_CONVENTION", "Base"]
