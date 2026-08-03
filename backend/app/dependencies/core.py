"""FastAPI dependency providers.

docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §12. Dependencies are declared
rather than imported at the point of use for one reason that matters more
than the others: `app.dependency_overrides` can replace them in tests.
Overriding `get_db` with a transaction-bound session is what lets the suite
roll back per test instead of truncating
(docs/09_TESTING/TEST_DATA.md §10.3).

The `Annotated` aliases at the bottom exist so a handler signature reads
`db: DbSession` rather than
`db: AsyncSession = Depends(get_db)` — the type is visible and the wiring is
not repeated at every call site.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.db.redis import get_redis as _get_redis_client
from app.db.session import get_session


async def get_db() -> AsyncGenerator[AsyncSession]:
    """Yield a request-scoped database session.

    Thin wrapper over `db.session.get_session` so that the DEPENDENCY and the
    session factory can be overridden independently — a test may want a real
    factory but a transaction-bound dependency.
    """
    async for session in get_session():
        yield session


async def get_redis() -> Redis:
    """Return the shared Redis client.

    Not a generator: the client wraps a connection pool and is not closed per
    request. Shutdown is handled by the application lifespan.
    """
    return _get_redis_client()


def get_config() -> Settings:
    """Return the cached Settings.

    A dependency rather than a bare import so tests can override configuration
    per test without mutating a module global.
    """
    return get_settings()


# ── Annotated aliases ─────────────────────────────────────────────────

DbSession = Annotated[AsyncSession, Depends(get_db)]
RedisClient = Annotated[Redis, Depends(get_redis)]
Config = Annotated[Settings, Depends(get_config)]


__all__ = [
    "Config",
    "DbSession",
    "RedisClient",
    "get_config",
    "get_db",
    "get_redis",
]
