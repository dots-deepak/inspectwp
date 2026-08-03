"""Application exception hierarchy.

Every failure the API reports deliberately carries four things: an HTTP
status for intermediaries, a stable `code` for clients, a `category` for
monitoring, and optional structured `details` so a client can act without
parsing prose (docs/04_API/ERROR_HANDLING.md §3).

Raising a typed exception rather than returning an error object keeps the
service layer free of HTTP concerns — a service raises `NotFoundError` and
the handler in `handlers.py` decides that this means 404. That is what lets
docs/01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md §9's rule hold: the service
layer must not contain HTTP.
"""

from __future__ import annotations

from typing import Any

from app.constants.errors import ErrorCategory, ErrorCode


class AppError(Exception):
    """Base class for every deliberate application failure.

    Subclasses set `status_code`, `code`, and `category` as class attributes
    so a raise site only supplies what varies — usually a message and some
    details.
    """

    status_code: int = 500
    code: str = ErrorCode.INTERNAL_ERROR
    category: ErrorCategory = ErrorCategory.INFRASTRUCTURE
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
        retry_after: int | None = None,
    ) -> None:
        self.message = message or self.message
        self.details = details
        self.retry_after = retry_after
        super().__init__(self.message)


# ── Validation ────────────────────────────────────────────────────────


class ValidationFailedError(AppError):
    """Request failed semantic validation.

    422 rather than 400: the request was syntactically valid JSON, so the
    problem is meaning rather than form — ERROR_HANDLING.md §6.1.
    """

    status_code = 422
    code = ErrorCode.VALIDATION_FAILED
    category = ErrorCategory.VALIDATION
    message = "The request contains invalid fields."


class NotFoundError(AppError):
    """A resource does not exist, OR exists and is not the caller's.

    Both cases return an IDENTICAL body. A 403 would confirm existence, so
    cross-tenant probing must be indistinguishable from a genuine miss
    (docs/08_SECURITY/AUTHORIZATION.md §8.2).

    The distinction is preserved internally: the authorization layer logs
    `ownership_violation` while the client sees `resource_not_found`.
    Collapsing both in the LOG too would make cross-tenant probing invisible
    (docs/08_SECURITY/SECURITY_ARCHITECTURE.md §11.4).
    """

    status_code = 404
    code = ErrorCode.RESOURCE_NOT_FOUND
    category = ErrorCategory.VALIDATION
    message = "The requested resource was not found."


class MethodNotAllowedError(AppError):
    """The method is not defined for this route.

    Reached for mutation attempts on immutable resources. ADR-010 enforces
    immutability by endpoints that DO NOT EXIST rather than by permission
    checks, so no role, plan, or future grant can reach them
    (docs/08_SECURITY/AUTHORIZATION.md §7.3).
    """

    status_code = 405
    code = ErrorCode.METHOD_NOT_ALLOWED
    category = ErrorCategory.VALIDATION
    message = "This method is not supported for this resource."


class UnsupportedMediaTypeError(AppError):
    """Body was not `application/json`.

    Also a CSRF control: an HTML form cannot send JSON — it is limited to
    urlencoded, multipart, and text/plain — so requiring JSON means every
    cross-origin state change must preflight
    (docs/08_SECURITY/CSRF.md §6.1).
    """

    status_code = 415
    code = ErrorCode.UNSUPPORTED_MEDIA_TYPE
    category = ErrorCategory.VALIDATION
    message = "Request body must be application/json."


class PayloadTooLargeError(AppError):
    status_code = 413
    code = ErrorCode.PAYLOAD_TOO_LARGE
    category = ErrorCategory.VALIDATION
    message = "Request body exceeds the maximum permitted size."


class MalformedJSONError(AppError):
    status_code = 400
    code = ErrorCode.MALFORMED_JSON
    category = ErrorCategory.VALIDATION
    message = "Request body is not valid JSON."


# ── Infrastructure ────────────────────────────────────────────────────


class InternalError(AppError):
    """Catch-all for an unhandled failure.

    Its message is FIXED and never describes the cause. An unhandled driver
    exception frequently contains the connection string; an HTTP client
    exception frequently contains request headers, `Authorization` included.
    Returning either to a client is a full credential disclosure through a
    code path nobody wrote deliberately
    (docs/08_SECURITY/API_SECURITY.md §10.2).
    """

    status_code = 500
    code = ErrorCode.INTERNAL_ERROR
    category = ErrorCategory.INFRASTRUCTURE
    message = "An unexpected error occurred. Please contact support with the request ID."


class ServiceUnavailableError(AppError):
    """A dependency is unavailable and the operation cannot proceed.

    Used where a check FAILS CLOSED. docs/08_SECURITY/RATE_LIMITING.md §9.1:
    InspectWP may accept a risk it bears itself, and may not accept one that
    lands on a third party during an outage nobody is watching. So general
    rate limiting fails open while quota, per-domain, and denylist checks
    fail closed and surface here.
    """

    status_code = 503
    code = ErrorCode.SERVICE_TEMPORARILY_UNAVAILABLE
    category = ErrorCategory.INFRASTRUCTURE
    message = "The service is temporarily unavailable. Please retry shortly."


class DatabaseUnavailableError(ServiceUnavailableError):
    code = ErrorCode.DATABASE_UNAVAILABLE
    category = ErrorCategory.DATABASE
    message = "The service is temporarily unavailable. Please retry shortly."


__all__ = [
    "AppError",
    "DatabaseUnavailableError",
    "InternalError",
    "MalformedJSONError",
    "MethodNotAllowedError",
    "NotFoundError",
    "PayloadTooLargeError",
    "ServiceUnavailableError",
    "UnsupportedMediaTypeError",
    "ValidationFailedError",
]
