"""ASGI middleware — request context, logging, and security headers.

Applied globally so a new route is covered by default rather than by
decoration (docs/08_SECURITY/HEADERS.md §9.2).

ORDER MATTERS. Starlette runs middleware outermost-first on the way in and
innermost-first on the way out, so registration order is the REVERSE of
execution order. That ordering is owned by `main.py:_setup_middleware()` in
one place, rather than being an emergent property of the sequence of
`add_middleware` calls.
"""

from app.middleware.logging import RequestLoggingMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_id import (
    REQUEST_ID_HEADER,
    RequestIDMiddleware,
    get_request_id,
)
from app.middleware.security_headers import SecurityHeadersMiddleware

__all__ = [
    "REQUEST_ID_HEADER",
    "RateLimitMiddleware",
    "RequestIDMiddleware",
    "RequestLoggingMiddleware",
    "SecurityHeadersMiddleware",
    "get_request_id",
]
