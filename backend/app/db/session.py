"""Async SQLAlchemy engine, session factory, and the session dependency.

Async rather than sync because docs/09_TESTING/README.md §4 states SQLAlchemy
2.x and httpx are async throughout, and FastAPI blocks its event loop on a
synchronous driver.

The session is DEPENDENCY-INJECTED rather than module-global. That is the one
place testing shaped application structure
(docs/09_TESTING/TEST_DATA.md §10.3): overriding this dependency with a
transaction-bound session lets a test roll back what a request handler wrote,
which is ~1 ms per test against ~50 ms for truncation — over two minutes
across the suite, and the difference between a 12-minute and a 15-minute
pull-request check.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger
from app.db.config import build_engine_options, describe_pool

logger = get_logger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _build_engine(settings: Settings) -> AsyncEngine:
    """Create the engine with environment-appropriate pool configuration.

    Pool values come from docs/10_DEPLOYMENT/DATABASE.md §6.1. Totals across
    every replica and worker must stay below the server's `max_connections`
    (§6.2 budgets 78 of 100) — exceeding it produces connection refusals that
    surface as application errors with no obvious cause, during peak load,
    when every pool has reached `max_overflow` simultaneously.

    The options themselves are built by `app/db/config.py` rather than inline
    here, because respecting that budget requires knowing how many PROCESSES
    exist — which is an environment fact, not a database fact. CI in
    particular must not pool at all: each parallel pytest worker is a separate
    process with its own pool, so a pool of 10 across 8 workers claims 80
    connections before a single test runs.
    """
    options = build_engine_options(settings)
    logger.info("database.engine_configured", **describe_pool(settings))
    return create_async_engine(str(settings.DATABASE_URL), **options)


def get_engine() -> AsyncEngine:
    """Return the process-wide engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = _build_engine(get_settings())
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            # Attributes stay usable after commit. Without this, reading a
            # field on a committed object triggers lazy IO after the request
            # has moved on, which in async code is a hard error rather than a
            # slow query.
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession]:
    """FastAPI dependency yielding a session scoped to one request.

    Commit is the CALLER's responsibility, not this dependency's. A service
    that owns a unit of work commits it; a read-only handler commits nothing.
    Auto-committing here would make every request a transaction boundary and
    would defeat the enqueue-after-commit ordering that
    docs/10_DEPLOYMENT/CELERY.md §6.7 requires — enqueueing inside a
    transaction lets a worker pick up a task referring to a rolled-back row,
    which fails in a way that is invisible from the worker's logs.

    Rollback on exception is unconditional, so a failed request never leaves a
    partial write for the next user of the connection.
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database() -> bool:
    """Return True when the database answers a trivial query.

    Used by the readiness probe. Deliberately trivial: a health check that
    exercised real work would make dependency latency a restart trigger
    (docs/10_DEPLOYMENT/DOCKER.md §10.6).
    """
    from sqlalchemy import text

    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        # The exception CLASS, never the message: a driver exception frequently
        # contains the connection string, password included
        # (docs/08_SECURITY/SECRETS_MANAGEMENT.md §7.4).
        logger.error("database.healthcheck_failed", error_class=type(exc).__name__)
        return False


async def dispose_engine() -> None:
    """Close pooled connections. Called on application shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


__all__ = [
    "check_database",
    "dispose_engine",
    "get_engine",
    "get_session",
    "get_session_factory",
]
