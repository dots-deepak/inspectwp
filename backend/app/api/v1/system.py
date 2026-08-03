"""System probes — the documented health surface.

docs/04_API/API_GUIDELINES.md §2 exempts these from the response conventions:
they "intentionally return minimal, unenveloped payloads for load balancer
consumption". docs/04_API/AUTHENTICATION.md §774 lists them as public.

Three distinct questions, deliberately not collapsed into one endpoint
(docs/10_DEPLOYMENT/MONITORING.md §4.1):

  /system/health   is the process responsive?     -> container LIVENESS
  /system/ready    can it serve traffic?          -> load balancer READINESS
  /system/version  what is deployed?              -> deployment verification

Separating liveness from readiness prevents a restart loop: if the container
health check verified dependencies, a database outage would restart every API
container repeatedly, turning a recoverable dependency failure into a
cascading one (MONITORING.md §4.3).

NOTHING HERE EXERCISES BUSINESS WORK. No scan, no report, no AI call. A health
check that did would make dependency latency a restart trigger — an AI
provider timing out would cycle every container
(docs/10_DEPLOYMENT/DOCKER.md §10.6).
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.config.settings import get_settings
from app.db.redis import check_redis
from app.db.session import check_database

router = APIRouter(prefix="/system", tags=["system"])


@router.get(
    "/health",
    summary="Liveness probe",
    response_model=None,
    status_code=status.HTTP_200_OK,
)
async def health() -> dict[str, str]:
    """Return 200 while the process is responsive.

    Checks NOTHING but itself. If this fails the process is wedged and a
    restart is the correct remedy.
    """
    settings = get_settings()
    return {"status": "healthy", "version": settings.APP_VERSION}


@router.get("/ready", summary="Readiness probe", response_model=None)
async def ready(response: Response) -> dict[str, object]:
    """Return 200 only when dependencies are reachable.

    A 503 tells the load balancer to route around this replica WITHOUT
    restarting it — the distinction §4.3 depends on.

    Redis being down is reported at the same weight as the database, not as a
    degraded cache: the token denylist check fails closed, so an unreachable
    Redis stops authenticated requests entirely
    (docs/10_DEPLOYMENT/REDIS.md §8.4).
    """
    database_ok = await check_database()
    redis_ok = await check_redis()
    ready_now = database_ok and redis_ok

    if not ready_now:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready_now else "not_ready",
        # Presence and reachability only — NEVER a credential, a connection
        # string, a key length, or a prefix. This endpoint is unauthenticated
        # and frequently scraped, which makes it a plausible disclosure
        # surface (docs/08_SECURITY/SECRETS_MANAGEMENT.md §9.1).
        "database": {"status": "up" if database_ok else "down"},
        "redis": {"status": "up" if redis_ok else "down"},
    }


@router.get("/version", summary="Deployed version", response_model=None)
async def version() -> dict[str, object]:
    """Report what is deployed — docs/04_API/VERSIONING.md §93.

    Used after a deployment to confirm EVERY replica is running the intended
    image: a replica still reporting the previous version means the rolling
    restart did not complete (docs/10_DEPLOYMENT/CI_CD.md §5.7). A
    load-balanced request would only ever confirm whichever replica answered,
    so the check queries each one.

    `deprecations` is present and empty by contract — VERSIONING.md §313
    requires it to be current immediately, and a client that only sees the key
    appear once something is deprecated has to special-case its absence.
    """
    settings = get_settings()
    return {
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "api_version": "v1",
        "deprecations": [],
    }
