"""Redis connection helper.

Redis is an AUTHENTICATION DEPENDENCY here, not a cache
(docs/10_DEPLOYMENT/REDIS.md §1). The token denylist check fails closed, so
Redis being unavailable does not degrade InspectWP — it stops authenticated
requests entirely. That is why `check_redis()` failing is escalated at
database severity (docs/10_DEPLOYMENT/MONITORING.md §6.3) rather than as a
cache warning, and why this module lives beside the SQLAlchemy wiring rather
than in a `cache/` package.

Two logical databases (REDIS.md §4.2): DB 0 is the Celery broker and result
backend, DB 1 is application state — denylist, rate limits, cache. The split
exists so eviction policy can differ per namespace: `allkeys-lru` across one
combined database would let AI-cache growth evict denylist entries, silently
restoring revoked sessions.
"""

from __future__ import annotations

from redis.asyncio import ConnectionPool, Redis

from app.config.settings import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_pool: ConnectionPool | None = None
_client: Redis | None = None


def _build_pool(settings: Settings) -> ConnectionPool:
    """Create the connection pool for the APPLICATION logical database."""
    return ConnectionPool.from_url(
        settings.app_redis_url,
        # Callers get `str`, not `bytes`. Decoding once here keeps every call
        # site from repeating it and from occasionally forgetting.
        decode_responses=True,
        max_connections=20,
        socket_timeout=5,
        socket_connect_timeout=5,
        # Detects a connection dropped by an intervening restart before it is
        # handed to a caller, rather than surfacing as an intermittent error.
        health_check_interval=30,
    )


def get_redis() -> Redis:
    """Return the process-wide Redis client, creating it on first use.

    A single client over a shared pool. Creating a client per request would
    exhaust connections under the load profile in
    docs/09_TESTING/LOAD_TESTING.md §6.
    """
    global _pool, _client
    if _client is None:
        _pool = _build_pool(get_settings())
        _client = Redis(connection_pool=_pool)
    return _client


async def check_redis() -> bool:
    """Return True when Redis answers PING.

    Consumed by the readiness probe. Because the denylist fails closed, a
    False here means authenticated requests are failing — not that a cache is
    cold (REDIS.md §8.4).
    """
    try:
        return bool(await get_redis().ping())
    except Exception as exc:
        logger.error("redis.healthcheck_failed", error_class=type(exc).__name__)
        return False


async def close_redis() -> None:
    """Release Redis connections. Called on application shutdown."""
    global _pool, _client
    if _client is not None:
        await _client.aclose()
        _client = None
    if _pool is not None:
        await _pool.disconnect()
        _pool = None


__all__ = ["check_redis", "close_redis", "get_redis"]
