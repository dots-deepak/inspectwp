"""HTTP route for passive static security observations."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.audits.security import SecurityAuditResponse, analyze_security_response
from app.core.context import ScanContext
from app.core.models import AuditRequest
from app.core.safe_fetch import FetchError, SafeFetcher
from app.api.server import get_safe_fetcher


router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


def _safe_fetch_error(exc: FetchError) -> JSONResponse:
    if exc.code in {
        "invalid_url", "invalid_host", "userinfo_not_allowed", "port_not_allowed",
        "unsafe_destination", "unsafe_redirect", "redirect_out_of_scope",
    }:
        return JSONResponse(status_code=422, content={"error": {
            "code": "invalid_target", "message": "The URL is invalid or outside the allowed target policy."
        }})
    if exc.code == "request_budget_exceeded":
        return JSONResponse(status_code=429, content={"error": {
            "code": "request_budget_exceeded", "message": "The scan request budget was exhausted."
        }})
    if exc.code == "timeout":
        return JSONResponse(status_code=504, content={"error": {
            "code": "target_timeout", "message": "The target request exceeded its time limit."
        }})
    if exc.code == "tls_verification_failed":
        return JSONResponse(status_code=502, content={"error": {
            "code": "tls_verification_failed", "message": "The target TLS certificate could not be verified."
        }})
    return JSONResponse(status_code=502, content={"error": {
        "code": "fetch_failed", "message": "The target request could not be completed safely."
    }})


@router.post(
    "/security",
    response_model=SecurityAuditResponse,
    responses={
        422: {"description": "Invalid request or target"},
        429: {"description": "Per-scan request budget exceeded"},
        502: {"description": "The target request could not be completed safely"},
        504: {"description": "The target request timed out"},
    },
)
async def audit_security(
    request: AuditRequest,
    fetcher: Annotated[SafeFetcher, Depends(get_safe_fetcher)],
) -> SecurityAuditResponse | JSONResponse:
    context = ScanContext()
    try:
        result = await fetcher.fetch(request.url, context)
    except FetchError as exc:
        return _safe_fetch_error(exc)
    return analyze_security_response(result, started_at=context.started_at)
