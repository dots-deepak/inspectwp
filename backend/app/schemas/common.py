"""Reusable response schemas.

Shapes are fixed by docs/04_API/API_GUIDELINES.md §7 and
docs/04_API/ERROR_HANDLING.md §4.

NOTE ON THE ABSENT `success` FIELD
----------------------------------
There is deliberately no `{"success": true, ...}` envelope. ERROR_HANDLING.md
§4.2 states the response body "never contains more than one top-level key.
There is no partial-success response: an operation either succeeded or it did
not." The HTTP status code already carries that signal, and a `success` flag
invites clients to check the body instead of the status — which then
disagrees with intermediaries that only see the status.

So:
  * a single resource is returned BARE, unenveloped
  * a collection is `{"data": [...], "pagination": {...}}`
  * a failure is `{"error": {...}}`
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.constants.errors import ErrorCategory

T = TypeVar("T")


class FieldError(BaseModel):
    """One invalid field inside `details.fields` — ERROR_HANDLING.md §4.3."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(description="Dotted path, e.g. `primary_url` or `items.0.url`")
    code: str = Field(description="Machine-readable field error code")
    message: str = Field(description="Human-readable explanation")
    value: Any | None = Field(
        default=None,
        description=(
            "The offending input, so the client can highlight it. Redacted for "
            "sensitive fields and truncated beyond 200 characters (§4.4)."
        ),
    )
    constraint: dict[str, Any] | None = Field(
        default=None, description="The violated bound, e.g. {'max_length': 255}"
    )


class ErrorDetail(BaseModel):
    """The error object — ERROR_HANDLING.md §4.1."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    code: str = Field(description="Stable identifier. THIS is the contract, not `message`.")
    message: str = Field(description="One or two sentences. May be reworded in any release.")
    category: ErrorCategory = Field(description="Architectural cause — §5")
    details: dict[str, Any] | None = Field(
        default=None, description="Structured, code-specific context"
    )
    request_id: str = Field(description="Correlation id, mirrored in the X-Request-ID header")
    timestamp: datetime = Field(description="RFC 3339, UTC")
    documentation_url: str = Field(description="Canonical documentation for this code")
    retry_after: int | None = Field(
        default=None, description="Seconds before retrying; mirrors the Retry-After header"
    )


class ErrorResponse(BaseModel):
    """The single top-level failure envelope. One key, always."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class Pagination(BaseModel):
    """Cursor (keyset) pagination — ADR-016, docs/04_API/PAGINATION.md.

    Offset pagination is explicitly REJECTED, not merely discouraged. Scan
    sessions and findings are append-only and immutable (ADR-010), so rows
    arrive while a client is paging. `OFFSET 40` then skips or duplicates
    rows depending on how many were inserted above the window. A keyset
    cursor names a POSITION rather than a count, so new rows cannot disturb
    an iteration already in progress.

    It also does not degrade with depth: `OFFSET 500` reads and discards 500
    rows, while a keyset seek goes straight there
    (docs/09_TESTING/PERFORMANCE_TESTING.md §6.2).
    """

    model_config = ConfigDict(extra="forbid")

    limit: int = Field(ge=1, le=100, description="Page size. Clamped, never rejected.")
    has_more: bool = Field(description="Whether a further page exists")
    next_cursor: str | None = Field(
        default=None,
        description="Opaque. Tampered cursors are rejected, never reinterpreted (§7.4).",
    )
    prev_cursor: str | None = Field(default=None, description="Opaque")
    total_count: int | None = Field(
        default=None,
        description=(
            "Omitted when counting is expensive. Null means 'not computed', "
            "never 'zero' — clients must not render it as 0."
        ),
    )


class CollectionResponse(BaseModel, Generic[T]):
    """A paginated collection — API_GUIDELINES.md §7.

    The envelope exists because a collection genuinely carries information
    beyond its items: where the page ends and how to continue. A single
    resource carries no such extra information and is therefore returned
    bare, without a wrapper.
    """

    model_config = ConfigDict(extra="forbid")

    data: list[T]
    pagination: Pagination


class HealthResponse(BaseModel):
    """Minimal, UNENVELOPED probe payload.

    API_GUIDELINES.md §2 exempts the health and readiness probes from the
    response conventions precisely so a load balancer can parse them without
    understanding the API. `extra="allow"` lets richer probes add dependency
    fields without a second model.
    """

    model_config = ConfigDict(extra="allow")

    status: str
    version: str


__all__ = [
    "CollectionResponse",
    "ErrorDetail",
    "ErrorResponse",
    "FieldError",
    "HealthResponse",
    "Pagination",
]
