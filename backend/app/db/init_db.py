"""Database initialization and startup verification — Step 4 Part 2.

WHY THIS MODULE EXISTS
----------------------
An application that starts against the WRONG SCHEMA is more dangerous than one
that fails to start.

If a migration did not run, the code expects a column the table does not have.
Some requests work, some raise `UndefinedColumn`, and inserts silently omit
fields added by the missing migration. Nothing announces itself; the symptom is
data that is quietly incomplete, discovered days later when a report is wrong.

docs/10_DEPLOYMENT/RELEASE_PROCESS.md sequences migration before rollout
precisely so this cannot happen. This module is the runtime enforcement of that
sequence — it FAILS FAST and LOUDLY rather than serving traffic on a schema the
code was not written for.

WHAT RESPONSIBILITY IT HAS
--------------------------
Four checks, in dependency order, each a precondition for the next:

  1. Connectivity   — can we reach PostgreSQL at all?
  2. Version        — is the server new enough for the features we use?
  3. Migrations     — is the schema at the revision this code expects?
  4. Schema         — do the physical tables match the models?

It also owns `create_database_if_missing()` for local development, which is
deliberately restricted; see its docstring.

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
Infrastructure, invoked from the application lifespan and from CLI scripts. It
imports models only to read `Base.metadata` — never to query them — so it has
no dependency on repositories, services, or the API.

BEST PRACTICES USED
------------------
  * Fail fast on an unusable schema; never degrade into partial function.
  * `CREATE DATABASE` is permitted in development and refused in production.
  * `Base.metadata.create_all()` is NEVER called outside tests — see §Why below.
  * Every check reports what it found, not merely that it failed.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

# Import for the side effect of registering every model on `Base.metadata`.
# A model that is never imported is invisible to both the schema check below
# and to Alembic's autogenerate.
from app import models  # noqa: F401
from app.config.settings import Settings, get_settings
from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import get_engine
from app.exceptions.database import (
    DatabaseConnectionError,
    MigrationError,
    SchemaVerificationError,
)

logger = get_logger(__name__)

#: PostgreSQL 16+ — docs/03_DATABASE/DATABASE_SCHEMA.md §2.
#:
#: Checked at startup because the features the schema depends on are silently
#: absent rather than loudly missing on an older server. `gen_random_uuid()`
#: is built in from 13, and PUBLIC lost its default CREATE grant on the public
#: schema in 15 — a difference that turns into a permission error during
#: migration rather than at connect time.
MINIMUM_POSTGRES_VERSION = (16, 0)


async def check_connection(engine: AsyncEngine | None = None) -> dict[str, Any]:
    """Verify connectivity and report server facts.

    Returns the server version and current database/user, because a
    connectivity check that only says "ok" cannot answer the question that
    actually follows a failure: *which* database did it connect to? Pointing at
    the wrong one is at least as common as being unable to connect at all.
    """
    engine = engine or get_engine()
    try:
        async with engine.connect() as conn:
            version_num = (await conn.execute(text("SHOW server_version_num"))).scalar_one()
            version_str = (await conn.execute(text("SHOW server_version"))).scalar_one()
            database, user = (
                await conn.execute(text("SELECT current_database(), current_user"))
            ).one()
    except (DBAPIError, SQLAlchemyError) as exc:
        # The exception CLASS only. A psycopg OperationalError routinely embeds
        # the DSN, password included
        # (docs/08_SECURITY/SECRETS_MANAGEMENT.md §7.4).
        logger.error("database.connection_failed", error_class=type(exc).__name__)
        raise DatabaseConnectionError() from exc

    # server_version_num is `major * 10000 + minor`, e.g. 160004 -> (16, 4).
    numeric = int(version_num)
    major, minor = divmod(numeric, 10000)
    return {
        "server_version": str(version_str),
        "version_tuple": (major, minor // 100),
        "database": str(database),
        "user": str(user),
    }


async def check_server_version(engine: AsyncEngine | None = None) -> tuple[int, int]:
    """Verify the server meets the documented minimum.

    A WARNING RATHER THAN A HARD FAILURE, deliberately. Refusing to start on
    PostgreSQL 15 would take an entire environment down over a difference that
    may not affect anything the application actually does, and the operator can
    see the warning. A hard failure is reserved for the schema checks below,
    where continuing genuinely risks corrupting data.
    """
    info = await check_connection(engine)
    found: tuple[int, int] = info["version_tuple"]
    if found < MINIMUM_POSTGRES_VERSION:
        logger.warning(
            "database.version_below_minimum",
            found=info["server_version"],
            minimum=".".join(str(part) for part in MINIMUM_POSTGRES_VERSION),
            reference="docs/03_DATABASE/DATABASE_SCHEMA.md §2",
        )
    return found


# ── Migration state ───────────────────────────────────────────────────


def _alembic_config() -> Any:
    """Build an Alembic config pointing at this project's migrations.

    Located relative to THIS FILE rather than the working directory. Alembic is
    invoked from the repository root, from `backend/`, from a container
    entrypoint, and from pytest — a relative path is correct in at most one of
    those, and wrong in a way that reports "no migrations found" rather than
    "wrong directory".
    """
    from alembic.config import Config

    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    return config


def _expected_head() -> str | None:
    """The head revision the CODE expects, read from migration files."""
    from alembic.script import ScriptDirectory

    try:
        return ScriptDirectory.from_config(_alembic_config()).get_current_head()
    except Exception as exc:
        logger.error("database.alembic_scripts_unreadable", error_class=type(exc).__name__)
        return None


def _applied_revision(connection: Connection) -> str | None:
    """The revision the DATABASE reports, read from `alembic_version`."""
    from alembic.runtime.migration import MigrationContext

    return MigrationContext.configure(connection).get_current_revision()


async def check_migrations(
    engine: AsyncEngine | None = None, *, strict: bool = True
) -> dict[str, Any]:
    """Compare the applied revision against the expected head.

    THREE OUTCOMES, and they mean different things:

      * equal            the schema is current
      * database behind  a migration did not run -> the deployment is broken
      * database ahead   the code is older than the schema, i.e. a rollback
                         happened without a matching schema downgrade

    Both mismatches raise when `strict`. The second is worth calling out
    separately: it is the normal state DURING a rollback, and it is exactly
    when someone is under pressure and least able to diagnose a subtle failure.
    Saying "database is ahead of this code" beats a column-not-found error.

    `strict=False` is for the health endpoint, which must REPORT the mismatch
    rather than raise on it — a probe that throws produces a 500 with no
    diagnostic content, which is the least useful possible response.
    """
    engine = engine or get_engine()
    expected = _expected_head()

    try:
        async with engine.connect() as conn:
            applied = await conn.run_sync(_applied_revision)
    except (DBAPIError, SQLAlchemyError) as exc:
        raise DatabaseConnectionError() from exc

    state = "current"
    if applied is None:
        state = "no_migrations_applied"
    elif expected is None:
        state = "unknown_expected_head"
    elif applied != expected:
        state = "mismatch"

    result = {
        "applied": applied,
        "expected": expected,
        "state": state,
        "is_current": state == "current",
    }

    if state != "current":
        logger.error("database.migration_state_invalid", **result)
        if strict:
            raise MigrationError(
                f"Database revision {applied!r} does not match expected head {expected!r}.",
                details=result,
            )
    return result


# ── Physical schema ───────────────────────────────────────────────────


def _inspect_tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


async def verify_schema(
    engine: AsyncEngine | None = None, *, strict: bool = True
) -> dict[str, Any]:
    """Verify every model's table physically exists.

    WHY THIS EXISTS ALONGSIDE THE MIGRATION CHECK. `alembic_version` records
    which migration was RUN, not what the schema currently CONTAINS. The two
    diverge when someone edits the schema by hand — which
    DATABASE_SCHEMA.md §25 prohibits outright ("Direct manual schema changes in
    production are prohibited") — or when a migration failed partway and left
    the version row updated.

    Deliberately checks TABLE PRESENCE ONLY, not columns. A full column-level
    comparison is what `alembic check` does, and running it on every boot would
    add real startup latency to catch a case the CI parity test already covers
    (docs/09_TESTING/INTEGRATION_TESTING.md §5.5). This is the cheap check that
    catches the catastrophic case.
    """
    engine = engine or get_engine()
    expected = {table.name for table in Base.metadata.sorted_tables}

    try:
        async with engine.connect() as conn:
            present = await conn.run_sync(_inspect_tables)
    except (DBAPIError, SQLAlchemyError) as exc:
        raise DatabaseConnectionError() from exc

    missing = sorted(expected - present)
    # Extra tables are NOT an error: `alembic_version` is always extra, and a
    # future schema may legitimately hold tables no model maps.
    result = {
        "expected_tables": len(expected),
        "present_tables": len(expected) - len(missing),
        "missing": missing,
        "is_valid": not missing,
    }

    if missing:
        logger.error("database.schema_incomplete", **result)
        if strict:
            raise SchemaVerificationError(
                f"{len(missing)} expected table(s) are missing from the database.",
                details=result,
            )
    return result


# ── Database creation (development only) ──────────────────────────────


async def create_database_if_missing(settings: Settings | None = None) -> bool:
    """Create the target database if it does not exist. Returns True if created.

    REFUSED IN STAGING AND PRODUCTION, and the refusal is the point.

    In those environments the database is provisioned by infrastructure with
    deliberate settings — encoding, collation, locale, ownership, tablespace,
    extensions. A database created implicitly by an application booting would
    have whatever defaults the server happened to carry, and the difference
    surfaces much later as a collation-dependent sort ordering that differs
    between environments.

    It also masks a far more serious condition. In production, "the database
    does not exist" means someone is pointed at the wrong host or the volume
    did not mount — creating an empty database there converts a loud, obvious
    failure into a silently empty application.

    Connects to the maintenance database `postgres`, because `CREATE DATABASE`
    cannot run from inside the database being created, and requires AUTOCOMMIT
    because PostgreSQL forbids it inside a transaction block.
    """
    settings = settings or get_settings()

    if settings.ENVIRONMENT in ("staging", "production"):
        logger.info("database.create_skipped", environment=settings.ENVIRONMENT)
        return False

    from sqlalchemy.ext.asyncio import create_async_engine

    url = settings.DATABASE_URL
    target = str(url.path or "").lstrip("/")
    if not target:
        raise MigrationError("DATABASE_URL does not name a database.")

    maintenance_url = str(url).replace(f"/{target}", "/postgres", 1)
    engine = create_async_engine(maintenance_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target}
                )
            ).first()
            if exists:
                return False
            # The identifier cannot be parameterized — PostgreSQL does not
            # accept a bind parameter for an object name. It comes from
            # DATABASE_URL, which is operator-supplied configuration rather
            # than user input, and it is quoted to prevent it being read as
            # multiple identifiers.
            await conn.execute(text(f'CREATE DATABASE "{target}"'))
            logger.info("database.created", database=target)
            return True
    except (DBAPIError, SQLAlchemyError) as exc:
        logger.error("database.create_failed", error_class=type(exc).__name__)
        raise DatabaseConnectionError() from exc
    finally:
        await engine.dispose()


async def run_migrations() -> str | None:
    """Upgrade the database to head, returning the resulting revision.

    RUNS ALEMBIC IN A THREAD. Alembic's runtime is synchronous and creates its
    own event loop internally via `env.py`; calling it directly from a running
    loop raises "this event loop is already running". `asyncio.to_thread` gives
    it a thread where it can own a loop of its own.

    INTENDED FOR DEVELOPMENT AND CI. Production migrations run as a SEPARATE,
    ORDERED STEP before the application rolls out
    (docs/10_DEPLOYMENT/RELEASE_PROCESS.md), not from inside a booting app —
    otherwise N replicas starting simultaneously all attempt the same migration
    and race for the same locks.
    """

    def _upgrade() -> None:
        from alembic import command

        command.upgrade(_alembic_config(), "head")

    await asyncio.to_thread(_upgrade)
    return _expected_head()


# ── Startup orchestration ─────────────────────────────────────────────


async def init_db(*, create_missing: bool = False, migrate: bool = False) -> dict[str, Any]:
    """Full initialization, in dependency order.

    Both flags default to FALSE so that importing and calling this in
    production performs CHECKS ONLY. Creating a database or mutating a schema
    is something an operator opts into explicitly; it is never a side effect of
    a service starting up.

    NOTE ON `Base.metadata.create_all()` — IT IS DELIBERATELY NOT USED HERE,
    at all. It would produce a schema with no `alembic_version` row, so every
    later migration would attempt to create tables that already exist. It also
    skips the CHECK constraints and partial indexes the migration emits, giving
    a schema that looks right and enforces less. Alembic is the only path that
    creates tables outside the test suite (DATABASE_SCHEMA.md §25).
    """
    settings = get_settings()

    if create_missing:
        await create_database_if_missing(settings)

    connection = await check_connection()
    await check_server_version()

    if migrate:
        await run_migrations()

    migrations = await check_migrations(strict=True)
    schema = await verify_schema(strict=True)

    logger.info(
        "database.initialized",
        server_version=connection["server_version"],
        database=connection["database"],
        revision=migrations["applied"],
        tables=schema["present_tables"],
    )
    return {"connection": connection, "migrations": migrations, "schema": schema}


async def startup_check() -> dict[str, Any]:
    """Non-fatal readiness summary for probes and diagnostics.

    Never raises. The health endpoint's job is to REPORT the problem, and an
    endpoint that raises produces a 500 whose body contains nothing an operator
    can act on — the opposite of what a diagnostic is for.
    """
    report: dict[str, Any] = {"connected": False, "migrations": None, "schema": None}
    try:
        report["connection"] = await check_connection()
        report["connected"] = True
    except Exception as exc:
        report["error"] = type(exc).__name__
        return report

    try:
        report["migrations"] = await check_migrations(strict=False)
    except Exception as exc:
        report["migrations"] = {"state": "unknown", "error": type(exc).__name__}

    try:
        report["schema"] = await verify_schema(strict=False)
    except Exception as exc:
        report["schema"] = {"is_valid": False, "error": type(exc).__name__}

    return report


__all__ = [
    "MINIMUM_POSTGRES_VERSION",
    "check_connection",
    "check_migrations",
    "check_server_version",
    "create_database_if_missing",
    "init_db",
    "run_migrations",
    "startup_check",
    "verify_schema",
]
