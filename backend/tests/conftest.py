"""Shared pytest fixtures — Step 4 Part 10.

WHY THIS FILE EXISTS
    docs/09_TESTING/TEST_DATA.md §10.3 specifies transaction-rollback isolation
    rather than truncation between tests: roughly 1 ms per test against ~50 ms,
    which across a full suite is the difference between a 12-minute and a
    15-minute pull-request check.

    That strategy needs one piece of cooperation from the application, and
    `app/db/session.py` was written to provide it: the session is
    dependency-injected rather than module-global, so a test can bind it to a
    transaction that is rolled back afterwards.

HOW THE ISOLATION WORKS
    Each test gets a session bound to an OUTER transaction that is never
    committed. Anything the test writes — including anything a repository
    commits internally — happens inside it, and rolling back the outer
    transaction at teardown discards all of it.

    A nested SAVEPOINT is used so that a `commit()` inside the code under test
    releases the savepoint rather than committing the outer transaction. Without
    it, the first repository commit would make writes durable and leak into the
    next test.

DATABASE REQUIREMENT
    These tests need a real PostgreSQL. They are integration tests by
    construction: they exercise native ENUM types, partial indexes, row-value
    comparisons, and SQLSTATE-based error translation, none of which SQLite
    reproduces. Testing them against a different engine would verify behaviour
    that does not exist in production.

    Tests are SKIPPED, not failed, when no database is reachable, so a
    contributor without one can still run the rest of the suite.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio

from app.core.platform import configure_event_loop_policy

# Before any loop is created — psycopg rejects Windows' ProactorEventLoop.
configure_event_loop_policy()

from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Registers every model on Base.metadata.
from app import models  # noqa: E402, F401
from app.config.settings import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402


def pytest_configure(config: Any) -> None:
    config.addinivalue_line("markers", "requires_db: needs a reachable PostgreSQL")


@pytest.fixture(scope="session")
def event_loop():
    """Session-scoped loop.

    The engine is session-scoped, and an asyncpg/psycopg connection is bound to
    the loop that created it. A per-test loop would leave the pool holding
    connections attached to loops that no longer exist.
    """
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def engine():
    """Session-scoped engine, skipping the suite if no database is reachable."""
    from sqlalchemy import text

    settings = get_settings()
    eng = create_async_engine(str(settings.DATABASE_URL), poolclass=None)

    try:
        async with eng.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        await eng.dispose()
        pytest.skip(f"PostgreSQL is not reachable: {type(exc).__name__}")

    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(scope="session")
async def schema_ready(engine) -> bool:
    """Assert the schema exists, without creating it.

    DELIBERATELY DOES NOT CALL `Base.metadata.create_all()`.

    Creating tables from metadata would produce a schema with no
    `alembic_version` row and without the CHECK constraints and partial indexes
    the migration emits. The suite would then pass against a schema that is not
    the one production runs — and the migration itself would never be
    exercised, so a broken migration would ship green.

    Running `alembic upgrade head` is a prerequisite, not something the test
    suite papers over.
    """
    from sqlalchemy import inspect

    def _tables(sync_conn):
        return set(inspect(sync_conn).get_table_names())

    async with engine.connect() as conn:
        present = await conn.run_sync(_tables)

    expected = {t.name for t in Base.metadata.sorted_tables}
    missing = expected - present
    if missing:
        pytest.skip(
            f"schema not migrated - missing {len(missing)} table(s). Run: alembic upgrade head"
        )
    return True


@pytest_asyncio.fixture
async def session(engine, schema_ready) -> AsyncGenerator[AsyncSession]:
    """A session whose writes are discarded at teardown.

    THE NESTED TRANSACTION IS THE MECHANISM. The outer transaction is never
    committed; the session joins it via a SAVEPOINT, so a `commit()` inside the
    code under test releases the savepoint instead of making anything durable.
    Rolling back the outer transaction at teardown discards everything.

    This is what allows a test to call a repository that flushes, or a seeder
    that commits, without polluting the next test — and without paying for a
    truncation between every one.
    """
    connection = await engine.connect()
    outer = await connection.begin()

    factory = async_sessionmaker(bind=connection, expire_on_commit=False, autoflush=False)
    async with factory() as db_session:
        await db_session.begin_nested()
        try:
            yield db_session
        finally:
            await db_session.close()

    await outer.rollback()
    await connection.close()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest_asyncio.fixture
async def client(session):
    """A TestClient whose requests share the test's rollback transaction.

    WITHOUT THE OVERRIDE THIS DOES NOT WORK. The API's `get_session`
    dependency builds its own session from the process-wide factory, which is
    bound to a different connection — so a user created by a request would
    commit for real and survive the test, while a user created by the test
    fixture would be invisible to the request that needs it.

    Overriding the dependency to yield the SAME session makes the two halves
    of a test see one consistent view, and makes the whole thing disappear on
    rollback.

    `_ensure_clean` is deliberately NOT a commit: the outer transaction in the
    `session` fixture is what gets rolled back, and committing here would
    defeat it.
    """
    from fastapi.testclient import TestClient

    from app.db.session import get_session
    from app.main import create_app

    app = create_app()

    async def _override():
        yield session

    app.dependency_overrides[get_session] = _override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest_asyncio.fixture(autouse=True)
async def _reset_redis_between_tests():
    """Clear the denylist and release the Redis client around every test.

    TWO SEPARATE PROBLEMS, both of which produce confusing failures.

    1. REDIS IS NOT ROLLED BACK BY THE DATABASE TRANSACTION. The denylist
       lives in Redis, so a token revoked in one test stays revoked. `jti`
       values are random UUIDs and will not collide in practice, but a test
       that revokes a SESSION and a later test reusing a fixed session id
       would — and it would look like a logic bug rather than pollution.

    2. AN ASYNC REDIS CONNECTION IS BOUND TO THE EVENT LOOP THAT CREATED IT.
       `get_redis()` caches a process-wide client, while `TestClient` runs each
       request in its own portal loop. A client created in one test's loop and
       reused in the next produces:

           RuntimeError: Task <...> got Future attached to a different loop

       which points at asyncio internals and says nothing about the cause.
       Disposing the client on both sides means each test's first Redis call
       builds a connection in whatever loop is actually current.

    Both halves are best-effort: a contributor without Redis still runs the
    unit tests.
    """
    from app.db.redis import close_redis

    with contextlib.suppress(Exception):
        await close_redis()

    yield

    with contextlib.suppress(Exception):
        from app.core.denylist import clear_denylist

        await clear_denylist()

    with contextlib.suppress(Exception):
        # RATE-LIMIT COUNTERS MUST GO TOO, and this is not a nicety.
        #
        # Every request from `TestClient` resolves to the same principal — one
        # process, one IP, no proxy header — so the `auth` bucket's twenty per
        # fifteen minutes would be exhausted by the twenty-first login ANYWHERE in
        # the suite, and every test after it would fail with a 429 that had nothing
        # to do with what it was testing.
        #
        # Redis is not rolled back by the database transaction, so nothing else
        # clears these.
        from app.db.redis import get_redis

        redis = get_redis()
        for pattern in ("rl:*", "auth:*"):
            async for key in redis.scan_iter(match=pattern, count=500):
                await redis.delete(key)

    with contextlib.suppress(Exception):
        await close_redis()
