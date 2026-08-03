"""Environment-specific engine configuration — Step 4 Part 8.

WHY THIS MODULE EXISTS
----------------------
`Settings` already carries `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`
and `DB_POOL_RECYCLE` from the environment, and Step 2 wired them into the
engine. That is correct for production and actively wrong everywhere else.

The reason is that a connection pool is not a preference — it is a claim on a
SHARED, FIXED resource. docs/10_DEPLOYMENT/DATABASE.md §6.2 budgets 78 of
PostgreSQL's 100 connections across every API replica and every Celery worker.
Whether that budget is respected depends on how many processes exist, and that
differs completely per environment:

  * production  many replicas, many workers  -> pooling is essential
  * ci          many pytest-xdist workers, each a process, all at once
                -> a pool of 10 per worker exhausts the server instantly
  * local       one process, one developer   -> pooling is irrelevant

Reading the same four numbers in all four cases produces a configuration that
is right in one of them.

WHAT RESPONSIBILITY IT HAS
--------------------------
Translating `Settings` into engine keyword arguments, and refusing to produce a
configuration that is unsafe for the environment it is running in. It performs
no IO and creates no engine — it returns a dict.

HOW IT FITS CLEAN ARCHITECTURE
------------------------------
It sits between configuration and infrastructure. `session.py` builds the
engine and knows nothing about environments; `Settings` holds values and knows
nothing about pools. This module holds the one piece of knowledge that belongs
to neither: what a given environment can afford.

Keeping it separate means the rules are testable without opening a connection —
`build_engine_options()` is a pure function.

BEST PRACTICES USED
-------------------
  * Environment-specific behaviour is DERIVED, never a second set of variables.
  * `NullPool` in CI, because concurrent test processes multiply any pool size.
  * `pool_pre_ping` everywhere — the reconnect strategy, explained below.
  * Statement timeouts are set server-side per connection, so a runaway query
    cannot hold a connection open indefinitely.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.pool import NullPool

from app.config.settings import Settings

#: Hard ceiling on a single statement, applied server-side via
#: `options=-c statement_timeout=...`.
#:
#: WHY SERVER-SIDE RATHER THAN A PYTHON TIMEOUT. `asyncio.wait_for` around a
#: query cancels the Python coroutine but leaves PostgreSQL executing the
#: statement and holding its locks. Only the server can actually stop the work.
#:
#: Generous because InspectWP's slow queries are dashboard aggregations over
#: scan history (DATABASE_SCHEMA.md §21 budgets <300 ms), so 30 s is a
#: runaway-query backstop rather than a performance target.
STATEMENT_TIMEOUT_MS = 30_000

#: Lock acquisition is bounded far more tightly than statement execution. A
#: statement waiting on a lock is making no progress at all, and Part 9's
#: deadlock retry can only help if the waiter gives up first.
LOCK_TIMEOUT_MS = 5_000

#: Kills sessions left idle INSIDE a transaction. This is the one that protects
#: the connection budget: an idle-in-transaction session holds its locks and
#: pins its connection indefinitely, and a single one can block a migration.
IDLE_IN_TRANSACTION_TIMEOUT_MS = 60_000


#: Runtime parameters applied to every connection, in libpq `-c key=value`
#: form.
#:
#: PSYCOPG, NOT ASYNCPG. The two drivers spell this completely differently:
#: asyncpg takes `connect_args={"server_settings": {...}}`, while psycopg —
#: the driver DATABASE_SCHEMA.md §2 specifies — takes libpq parameters and
#: rejects anything else outright:
#:
#:     psycopg.ProgrammingError: invalid connection option "server_settings"
#:
#: That error appears at CONNECT time, so the wrong spelling does not degrade
#: gracefully; nothing can reach the database at all.
_RUNTIME_PARAMETERS: dict[str, str] = {
    "statement_timeout": str(STATEMENT_TIMEOUT_MS),
    "lock_timeout": str(LOCK_TIMEOUT_MS),
    "idle_in_transaction_session_timeout": str(IDLE_IN_TRANSACTION_TIMEOUT_MS),
    # UTC everywhere. DATABASE_SCHEMA.md §10 requires UTC timestamps, and a
    # connection inheriting the server's local zone would silently shift every
    # `now()` default.
    "TimeZone": "UTC",
}


def _connect_args(settings: Settings) -> dict[str, str]:
    """psycopg connection arguments.

    `application_name` is a first-class libpq parameter and is set because it
    is what makes `pg_stat_activity` legible during an incident — without it
    every row reads `psycopg`, and there is no way to tell an API replica from
    a Celery worker when deciding what is safe to terminate
    (docs/10_DEPLOYMENT/DATABASE.md §8).

    The remaining settings go through `options`, which libpq passes to the
    backend as command-line switches.
    """
    options = " ".join(f"-c {key}={value}" for key, value in _RUNTIME_PARAMETERS.items())
    return {
        "application_name": f"{settings.APP_NAME.lower()}-{settings.ENVIRONMENT}",
        "options": options,
    }


def build_engine_options(settings: Settings) -> dict[str, Any]:
    """Return `create_async_engine` keyword arguments for this environment.

    RECONNECT STRATEGY (Part 8) — three cooperating mechanisms, because no one
    of them covers the others' gaps:

      1. `pool_pre_ping` issues a trivial `SELECT 1` before handing over a
         pooled connection and transparently replaces it if dead. This is what
         removes the burst of errors that otherwise follows every database
         restart, failover, or idle-timeout disconnect
         (docs/10_DEPLOYMENT/DATABASE.md §6.4). It costs a sub-millisecond
         round trip on the internal network.

      2. `pool_recycle` discards connections older than its interval, kept
         BELOW any server-side or proxy idle timeout so a connection is retired
         by us before it is closed under us.

      3. `ConcurrentUpdateError` retries in `app/db/utils.py` handle the
         transient failures that survive the first two.

    Pre-ping is deliberately NOT disabled in production. It is the cheapest of
    the three and the only one that acts before the caller sees an error.
    """
    common: dict[str, Any] = {
        "echo": settings.DB_ECHO,
        "pool_pre_ping": True,
        "connect_args": _connect_args(settings),
    }

    if settings.ENVIRONMENT == "ci":
        # NO POOLING IN CI.
        #
        # docs/09_TESTING/CI_PIPELINE.md runs pytest across parallel workers,
        # each a separate PROCESS with its own engine and therefore its own
        # pool. `DB_POOL_SIZE=10` with 8 workers claims 80 connections before a
        # single test runs, which exhausts the server and produces failures
        # that look like flaky tests rather than a configuration error.
        #
        # NullPool opens a connection per checkout and closes it on return.
        # That is slower per query and completely predictable in aggregate,
        # which is the correct trade for a test run.
        return {**common, "poolclass": NullPool}

    if settings.ENVIRONMENT == "local":
        # One developer, one process. A large pool holds idle connections open
        # against a database frequently shared with other local work.
        #
        # `pool_recycle` is short because a laptop suspends: on resume, every
        # pooled connection is dead, and recycling gets rid of them faster than
        # waiting for pre-ping to discover it one at a time.
        return {
            **common,
            "pool_size": min(settings.DB_POOL_SIZE, 5),
            "max_overflow": min(settings.DB_MAX_OVERFLOW, 5),
            "pool_timeout": settings.DB_POOL_TIMEOUT,
            "pool_recycle": 300,
        }

    # staging and production use the documented values verbatim. These are the
    # environments DATABASE.md §6.1 was written for, and the numbers are part
    # of the §6.2 connection budget rather than a per-service preference.
    return {
        **common,
        "pool_size": settings.DB_POOL_SIZE,
        "max_overflow": settings.DB_MAX_OVERFLOW,
        "pool_timeout": settings.DB_POOL_TIMEOUT,
        "pool_recycle": settings.DB_POOL_RECYCLE,
    }


def describe_pool(settings: Settings) -> dict[str, Any]:
    """Human-readable pool summary for startup logs and diagnostics.

    Deliberately reports the EFFECTIVE values rather than the configured ones.
    A developer who set `DB_POOL_SIZE=20` locally and sees it clamped to 5
    learns something; one who sees their own input echoed back learns nothing
    and will conclude the setting had no effect at all.
    """
    options = build_engine_options(settings)
    pooled = "poolclass" not in options
    return {
        "environment": settings.ENVIRONMENT,
        "pooling": "enabled" if pooled else "disabled (NullPool)",
        "pool_size": options.get("pool_size"),
        "max_overflow": options.get("max_overflow"),
        "pool_timeout": options.get("pool_timeout"),
        "pool_recycle": options.get("pool_recycle"),
        "pre_ping": options["pool_pre_ping"],
        "statement_timeout_ms": STATEMENT_TIMEOUT_MS,
    }


__all__ = [
    "IDLE_IN_TRANSACTION_TIMEOUT_MS",
    "LOCK_TIMEOUT_MS",
    "STATEMENT_TIMEOUT_MS",
    "build_engine_options",
    "describe_pool",
]
