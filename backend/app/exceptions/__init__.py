"""Application exceptions and global handlers.

NOT in DEVELOPMENT_BLUEPRINT.md §7's package list — added in Step 2 because
the alternative was scattering the error contract across `core/` and `api/`.
Flagged as an extension rather than a redesign: it adds a package, changes no
layer boundary, and every shape it produces is the one specified in
docs/04_API/ERROR_HANDLING.md §4.
"""

from app.exceptions.base import (
    AppError,
    DatabaseUnavailableError,
    InternalError,
    MalformedJSONError,
    MethodNotAllowedError,
    NotFoundError,
    PayloadTooLargeError,
    ServiceUnavailableError,
    UnsupportedMediaTypeError,
    ValidationFailedError,
)
from app.exceptions.handlers import register_exception_handlers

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
    "register_exception_handlers",
]
