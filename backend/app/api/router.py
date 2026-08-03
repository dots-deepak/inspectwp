"""Top-level API router and the root container probes.

Two surfaces, deliberately separate:

  `api_router`    everything under `/api/v1`, the client-facing API
  `probe_router`  `/health`, `/health/live`, `/health/ready` at the ROOT

The root probes are not part of the API. They exist because
docs/10_DEPLOYMENT/DOCKER.md §10.1 defines the container healthcheck as
`curl /health`, and docs/10_DEPLOYMENT/MONITORING.md §4.2 names all three.
Placing them under `/api/v1` would couple an orchestrator's liveness check to
an API version — the container would need a new healthcheck on the day `/v2`
ships.

They are excluded from the OpenAPI schema (`include_in_schema=False`): they
are infrastructure, not contract, and listing them would put them into the
generated client that docs/04_API/openapi.md governs.
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.v1 import router as v1_router
from app.config.settings import get_settings
from app.db.redis import check_redis
from app.db.session import check_database

# ── Client-facing API ─────────────────────────────────────────────────

api_router = APIRouter()
api_router.include_router(v1_router)


# ── Container / orchestrator probes ───────────────────────────────────

probe_router = APIRouter(include_in_schema=False)


@probe_router.get("/health", status_code=status.HTTP_200_OK)
async def container_health() -> dict[str, str]:
    """Container healthcheck target — DOCKER.md §10.1.

    Deliberately shallow. docs/10_DEPLOYMENT/MONITORING.md §4.4 accepts that a
    prolonged database outage restarts API containers: that is noisy and not
    harmful, because they restart into a state that immediately fails
    readiness rather than serving errors.
    """
    settings = get_settings()
    return {"status": "healthy", "version": settings.APP_VERSION}


@probe_router.get("/health/live", status_code=status.HTTP_200_OK)
async def liveness() -> dict[str, str]:
    """Process-only liveness. A failure here means restart."""
    return {"status": "alive"}


@probe_router.get("/health/ready")
async def readiness(response: Response) -> dict[str, object]:
    """Dependency readiness. A failure means route around, do not restart."""
    database_ok = await check_database()
    redis_ok = await check_redis()
    ready_now = database_ok and redis_ok

    if not ready_now:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready_now else "not_ready",
        "database": {"status": "up" if database_ok else "down"},
        "redis": {"status": "up" if redis_ok else "down"},
    }


__all__ = ["api_router", "probe_router"]
