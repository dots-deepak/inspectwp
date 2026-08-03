"""`GET /api/v1/health` — the endpoint specified in Step 2 §7.

This path is NOT the one in docs/04_API/API_GUIDELINES.md §2, which places
the probes under `/api/v1/system`. Both exist:

  * `/api/v1/system/health` — the documented API contract (`system.py`)
  * `/api/v1/health`        — this module, the explicitly requested path
  * `/health`, `/health/live`, `/health/ready` — root probes for the
    container healthcheck, which docs/10_DEPLOYMENT/DOCKER.md §10.1 curls

All three answer the same question and none of them is expensive. Keeping
them in separate modules rather than aliasing one route makes the divergence
visible in the tree instead of hidden behind a decorator — and makes it a
one-line deletion once the docs and the implementation are reconciled.

RECOMMENDATION: fold this into `/api/v1/system/health` and amend Step 2's
spec, or amend API_GUIDELINES.md §2 to name `/api/v1/health`. Three paths for
one question is two too many.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from app.config.settings import get_settings

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    summary="Health check",
    response_model=None,
    status_code=status.HTTP_200_OK,
)
async def health() -> dict[str, str]:
    """Return the exact payload specified in Step 2 §7.

    `version` is `APP_VERSION` from configuration. Note that
    docs/10_DEPLOYMENT/MONITORING.md §4.7 specifies the deployed COMMIT SHA
    here instead, because its purpose is verifying that a rolling restart
    reached every replica — a semantic version string cannot distinguish two
    builds of the same release. Recorded as a divergence rather than silently
    changed, since Step 2 §7 states the literal value.
    """
    settings = get_settings()
    return {"status": "healthy", "version": settings.APP_VERSION}
