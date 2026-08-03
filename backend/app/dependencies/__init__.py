"""FastAPI dependency providers — docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §12.

Session, settings, and Redis. Current-user and pagination dependencies arrive
with authentication and with the first collection endpoint respectively.
"""

from app.dependencies.core import (
    Config,
    DbSession,
    RedisClient,
    get_config,
    get_db,
    get_redis,
)

__all__ = [
    "Config",
    "DbSession",
    "RedisClient",
    "get_config",
    "get_db",
    "get_redis",
]
