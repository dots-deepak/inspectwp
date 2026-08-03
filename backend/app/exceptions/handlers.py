"""Global exception handlers producing the documented error envelope.

ONE SHAPE FOR EVERY FAILURE (docs/04_API/ERROR_HANDLING.md §3.1). A client
writes one error path, not one per status code. Four handlers cover every
route:

  AppError            deliberate application failures
  RequestValidationError   FastAPI/Pydantic input validation
  StarletteHTTPException   framework-raised 404, 405, 415 …
  Exception           the catch-all that must never leak

Registered globally rather than per route, so a NEW ROUTE IS COVERED BY
DEFAULT — the mistake required to expose an unhandled error is removing
something, not forgetting something
(docs/08_SECURITY/HEADERS.md §9.2 makes the same argument for headers).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config.settings import get_settings
from app.constants.errors import (
    MAX_ECHOED_VALUE_LENGTH,
    REDACTED_FIELDS,
    ErrorCategory,
    ErrorCode,
)
from app.core.logging import get_logger
from app.exceptions.base import AppError
from app.middleware.request_id import get_request_id

logger = get_logger(__name__)

#: Framework status codes mapped onto the documented registry, so a 404 raised
#: by Starlette is indistinguishable from one raised by our own NotFoundError.
_STATUS_TO_CODE: dict[int, tuple[str, ErrorCategory]] = {
    400: (ErrorCode.MALFORMED_JSON, ErrorCategory.VALIDATION),
    404: (ErrorCode.RESOURCE_NOT_FOUND, ErrorCategory.VALIDATION),
    405: (ErrorCode.METHOD_NOT_ALLOWED, ErrorCategory.VALIDATION),
    413: (ErrorCode.PAYLOAD_TOO_LARGE, ErrorCategory.VALIDATION),
    415: (ErrorCode.UNSUPPORTED_MEDIA_TYPE, ErrorCategory.VALIDATION),
    422: (ErrorCode.VALIDATION_FAILED, ErrorCategory.VALIDATION),
    500: (ErrorCode.INTERNAL_ERROR, ErrorCategory.INFRASTRUCTURE),
    503: (ErrorCode.SERVICE_TEMPORARILY_UNAVAILABLE, ErrorCategory.INFRASTRUCTURE),
}


def _documentation_url(code: str) -> str:
    """Every error links to its own documentation — ERROR_HANDLING.md §4.2."""
    return f"https://docs.inspectwp.com/api/errors/{code}"


def _redact(field_name: str, value: Any) -> Any:
    """Mask sensitive values and truncate long ones — ERROR_HANDLING.md §4.4.

    The offending value is echoed so the frontend can highlight it, which is
    genuinely useful — and would be a credential disclosure for a password
    field, so the field name decides.
    """
    leaf = field_name.rsplit(".", maxsplit=1)[-1].lower()
    if leaf in REDACTED_FIELDS:
        return "[redacted]"
    if isinstance(value, str) and len(value) > MAX_ECHOED_VALUE_LENGTH:
        return value[:MAX_ECHOED_VALUE_LENGTH] + "…"
    return value


def _build_response(
    *,
    request: Request,
    status_code: int,
    code: str,
    message: str,
    category: ErrorCategory,
    details: dict[str, Any] | None = None,
    retry_after: int | None = None,
) -> JSONResponse:
    """Assemble the single documented envelope."""
    request_id = get_request_id(request)

    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "category": category.value,
        "request_id": request_id,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "documentation_url": _documentation_url(code),
    }
    if details:
        error["details"] = details
    if retry_after is not None:
        error["retry_after"] = retry_after

    headers = {"X-Request-ID": request_id}
    if retry_after is not None:
        # Mirror the machine-readable header so intermediaries and clients
        # that never parse the body still back off correctly.
        headers["Retry-After"] = str(retry_after)

    return JSONResponse(status_code=status_code, content={"error": error}, headers=headers)


# ── Handlers ──────────────────────────────────────────────────────────


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    """Deliberate application failures. Safe to expose — we wrote the message."""
    logger.warning(
        "request.failed",
        error_code=exc.code,
        category=exc.category.value,
        status_code=exc.status_code,
        path=request.url.path,
        method=request.method,
    )
    return _build_response(
        request=request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        category=exc.category,
        details=exc.details,
        retry_after=exc.retry_after,
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Pydantic validation failures, flattened into `details.fields`.

    ALL field errors are returned together, not just the first
    (ERROR_HANDLING.md §6.3). Returning one at a time makes a user fix five
    fields across five round trips, which is a poor experience and interacts
    badly with rate limiting. docs/05_FRONTEND/FORMS.md §7 maps this array
    straight onto form fields, which is why the shape is part of the contract.
    """
    fields: list[dict[str, Any]] = []

    for error in exc.errors():
        # loc is ('body', 'primary_url') or ('body', 'items', 0, 'url').
        # Drop the source segment; keep the dotted path — §6.4.
        location = [str(part) for part in error["loc"][1:]] or [str(error["loc"][0])]
        field_path = ".".join(location)

        entry: dict[str, Any] = {
            "field": field_path,
            "code": error["type"],
            "message": error["msg"],
        }
        if "input" in error:
            entry["value"] = _redact(field_path, error["input"])
        if ctx := error.get("ctx"):
            entry["constraint"] = {k: v for k, v in ctx.items() if isinstance(v, (int, float, str))}

        fields.append(entry)

    logger.info(
        "request.validation_failed",
        path=request.url.path,
        method=request.method,
        field_count=len(fields),
        # Field NAMES are safe and diagnostic; values are not logged.
        fields=[f["field"] for f in fields],
    )

    return _build_response(
        request=request,
        status_code=422,
        code=ErrorCode.VALIDATION_FAILED,
        message="The request contains invalid fields.",
        category=ErrorCategory.VALIDATION,
        details={"fields": fields},
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Framework-raised HTTPExceptions, remapped into the documented envelope.

    Without this, FastAPI's default `{"detail": "Not Found"}` would escape and
    the API would have two error shapes — which §3.1 exists to prevent.
    """
    code, category = _STATUS_TO_CODE.get(
        exc.status_code, (ErrorCode.INTERNAL_ERROR, ErrorCategory.INFRASTRUCTURE)
    )

    # `detail` is framework-supplied and safe for 4xx. For 5xx it may carry
    # internals, so the fixed message wins.
    message = str(exc.detail) if exc.status_code < 500 else AppErrorMessages.INTERNAL

    logger.warning(
        "request.http_exception",
        status_code=exc.status_code,
        error_code=code,
        path=request.url.path,
        method=request.method,
    )

    return _build_response(
        request=request,
        status_code=exc.status_code,
        code=code,
        message=message,
        category=category,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """The catch-all. Logs everything, discloses nothing.

    docs/08_SECURITY/API_SECURITY.md §10.2 — the body is FIXED: no exception
    type, no message, no stack frame, no query, no table name, no file path.
    The full detail is logged against `request_id`, and
    docs/04_API/ERROR_HANDLING.md §10.3 makes that identifier the support
    entry point, which is what makes the opacity workable rather than merely
    obstructive.
    """
    logger.exception(
        "request.unhandled_exception",
        error_class=type(exc).__name__,
        path=request.url.path,
        method=request.method,
    )

    return _build_response(
        request=request,
        status_code=500,
        code=ErrorCode.INTERNAL_ERROR,
        message=AppErrorMessages.INTERNAL,
        category=ErrorCategory.INFRASTRUCTURE,
    )


class AppErrorMessages:
    """Fixed messages that must never vary with the underlying cause."""

    INTERNAL = "An unexpected error occurred. Please contact support with the request ID."


def register_exception_handlers(app: FastAPI) -> None:
    """Attach every handler. Called once from the application factory."""
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_exception_handler)

    settings = get_settings()
    logger.info("exception_handlers.registered", environment=settings.ENVIRONMENT)


__all__ = [
    "app_error_handler",
    "http_exception_handler",
    "register_exception_handlers",
    "unhandled_exception_handler",
    "validation_error_handler",
]
