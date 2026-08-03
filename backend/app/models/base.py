"""Declarative base for models — RE-EXPORTED, not redefined.

WHY THIS FILE DOES NOT DEFINE `Base`
------------------------------------
Step 2 created the declarative base in `app/db/base.py`, and
`backend/alembic/env.py` imports `Base.metadata` from there as its
`target_metadata`.

Declaring a second `DeclarativeBase` here would create a SECOND `MetaData`
registry. Models inheriting from it would be invisible to Alembic, so
`alembic revision --autogenerate` would emit an empty migration while the
models look perfectly correct — a silent failure that surfaces as a missing
table at deploy time.

So this module re-exports the single base. The import path requested for
Step 3 works, and there remains exactly one metadata registry:

    from app.models.base import Base        # this module
    from app.db.base import Base            # the definition
    # -> the same object

The mixins requested alongside it live in `app/models/mixins.py`.
"""

from __future__ import annotations

from app.db.base import NAMING_CONVENTION, Base
from app.models.mixins import (
    ActiveFlagMixin,
    AuditedMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDMixin,
)

__all__ = [
    "NAMING_CONVENTION",
    "ActiveFlagMixin",
    "AuditedMixin",
    "Base",
    "SoftDeleteMixin",
    "TimestampMixin",
    "UUIDMixin",
]
