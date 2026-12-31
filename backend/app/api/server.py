"""HTTP route for the static server and response-header audit."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.audits.server import ServerAuditResponse, analyze_server_response
from app.core.context import ScanContext
from app.core.models import AuditRequest
from app.core.safe_fetch import FetchError, SafeFetcher


router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


def get_safe_fetcher() -> SafeFetcher:
    return SafeFetcher()


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


@router.post(
    "/server",
    response_model=ServerAuditResponse,
    responses={
        422: {"description": "Invalid request or target"},
        429: {"description": "Per-scan request budget exceeded"},
        502: {"description": "The target request could not be completed safely"},
        504: {"description": "The target request timed out"},
    },
)
async def audit_server(
    request: AuditRequest,
    fetcher: Annotated[SafeFetcher, Depends(get_safe_fetcher)],
) -> ServerAuditResponse | JSONResponse:
    context = ScanContext()
    try:
        result = await fetcher.fetch(request.url, context)
    except FetchError as exc:
        if exc.code in {
            "invalid_url",
            "invalid_host",
            "userinfo_not_allowed",
            "port_not_allowed",
            "unsafe_destination",
            "unsafe_redirect",
            "redirect_out_of_scope",
        }:
            return _error(422, "invalid_target", "The URL is invalid or outside the allowed target policy.")
        if exc.code == "request_budget_exceeded":
            return _error(429, "request_budget_exceeded", "The scan request budget was exhausted.")
        if exc.code == "timeout":
            return _error(504, "target_timeout", "The target request exceeded its time limit.")
        return _error(502, "fetch_failed", "The target request could not be completed safely.")

    return analyze_server_response(result, started_at=context.started_at)
