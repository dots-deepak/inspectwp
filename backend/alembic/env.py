"""Alembic environment — async-aware, configuration-driven.

NO MIGRATIONS EXIST YET. Step 2 creates no tables; this module makes
`alembic revision --autogenerate` work the moment the first model lands.

Two decisions worth stating:

1. The URL comes from `app.config.settings`, never from alembic.ini. All
   configuration comes from the environment
   (docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §11), and a URL in the ini
   would be a committed credential.

2. `target_metadata` is `Base.metadata`, so autogenerate compares the models
   against the live schema. docs/09_TESTING/INTEGRATION_TESTING.md §5.5
   asserts model/migration parity: a developer who changes a model without
   generating a migration produces code that works locally — because
   SQLAlchemy created the table — and fails on deploy.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.config.settings import get_settings
from app.core.platform import configure_event_loop_policy

# Must run before `asyncio.run()` below creates a loop. On Windows the default
# ProactorEventLoop is rejected outright by psycopg's async driver, so every
# migration would fail with an InterfaceError rather than a database error.
configure_event_loop_policy()

# Import Base and every model module so autogenerate sees them.
#
# E402 is suppressed rather than fixed: these imports MUST come after
# `configure_event_loop_policy()` above. Importing them first is not merely
# stylistic — `app.models` pulls in the async engine machinery, and any event
# loop created before the policy switch is a ProactorEventLoop that psycopg
# refuses outright. F401 covers `models`, which is imported purely so that
# every model class registers itself on `Base.metadata`; autogenerate compares
# against that registry, and a model that is never imported is silently
# invisible to it — producing a migration that drops nothing and creates
# nothing while appearing to succeed.
from app import models  # noqa: E402, F401
from app.db.base import Base  # noqa: E402

config = context.config

# fileConfig() is deliberately NOT called. Alembic's default would reconfigure
# the root logger and replace the structured pipeline set up in
# app/core/logging.py, so migration output would be the one unstructured
# stream in the system (docs/10_DEPLOYMENT/LOGGING.md §4.1).

settings = get_settings()
config.set_main_option("sqlalchemy.url", str(settings.DATABASE_URL))

target_metadata = Base.metadata


def _include_object(obj: object, name: str | None, type_: str, *_: object) -> bool:
    """Exclude objects Alembic must not manage.

    `alembic_version` is Alembic's own bookkeeping table; autogenerate would
    otherwise propose dropping it.
    """
    return not (type_ == "table" and name == "alembic_version")


def _configure(connection: Connection | None = None, *, offline: bool) -> None:
    """Shared configuration for both modes, so they cannot drift apart."""
    common = {
        "target_metadata": target_metadata,
        "include_object": _include_object,
        # Detect column TYPE changes, not just additions and removals.
        # Off by default, and a silent type narrowing is exactly the kind of
        # destructive change docs/10_DEPLOYMENT/DATABASE.md §5.4 requires to
        # be caught before it reaches a rollback-eligible release.
        "compare_type": True,
        "compare_server_default": True,
        # Render the naming convention into migrations so a constraint has a
        # stable name for `downgrade()` to reference — app/db/base.py.
        "render_as_batch": False,
    }
    if offline:
        context.configure(
            url=config.get_main_option("sqlalchemy.url"),
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            **common,
        )
    else:
        context.configure(connection=connection, **common)


def run_migrations_offline() -> None:
    """Emit SQL to stdout without a database connection.

    Used to review exactly what a migration will do before running it against
    production — the review that catches a lock-taking statement on a large
    table (DATABASE.md §5.6).
    """
    _configure(offline=True)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    _configure(connection, offline=False)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations against a live database using an async engine."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        # NullPool: a migration process is short-lived and single-use, so a
        # pool would hold connections open for nothing — and would keep the
        # one-shot migrate container from exiting cleanly.
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(_run)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
