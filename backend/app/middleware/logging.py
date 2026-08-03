"""Request logging middleware.

Emits ONE structured event per request, carrying what Nginx cannot know: the
resolved route, the handler's own duration, and eventually the authenticated
user. Uvicorn's access log is disabled in `core/logging.py` because it
duplicates Nginx and triples volume for no added information
(docs/10_DEPLOYMENT/LOGGING.md §7.3).

Fields follow docs/01_ARCHITECTURE/ARCHITECTURE.md §15: request id, timestamp,
execution time, severity, module. `user_id` and `scan_id` are bound by later
layers via contextvars and appear automatically once they exist.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger

logger = get_logger(__name__)

#: Paths excluded from access logging. At the health-check intervals in
#: docs/10_DEPLOYMENT/DOCKER.md §10.1 these would dominate the log stream
#: while carrying no diagnostic value.
_UNLOGGED_PATHS: frozenset[str] = frozenset(
    {"/health", "/health/live", "/health/ready", "/metrics"}
)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log one event per completed request, with its duration."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in _UNLOGGED_PATHS:
            return await call_next(request)

        start = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            # The exception handler logs the detail; this records that the
            # request terminated abnormally and how long it took to do so.
            duration_ms = (time.perf_counter() - start) * 1000
            logger.warning(
                "request.aborted",
                method=request.method,
                path=request.url.path,
                route=self._route_pattern(request),
                duration_ms=round(duration_ms, 2),
            )
            raise

        duration_ms = (time.perf_counter() - start) * 1000

        logger.info(
            "request.completed",
            method=request.method,
            path=request.url.path,
            # The PATTERN, not the concrete path: `/websites/{website_id}`
            # rather than a URL containing a UUID. Concrete paths are
            # unbounded cardinality and are customer data
            # (docs/10_DEPLOYMENT/OBSERVABILITY.md §4.5).
            route=self._route_pattern(request),
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
            # Truncated per docs/08_SECURITY/AUDIT_LOGGING.md §7 — a /24
            # retains network operator and region while removing attribution
            # to a specific connection.
            client_ip_prefix=self._client_prefix(request),
        )

        return response

    @staticmethod
    def _route_pattern(request: Request) -> str | None:
        """Return the matched route template, if routing resolved one."""
        route = request.scope.get("route")
        return getattr(route, "path", None)

    @staticmethod
    def _client_prefix(request: Request) -> str | None:
        """Truncate the client address — IPv4 to /24, IPv6 to /48.

        NOTE: this uses the DIRECT peer address. Resolving the real client
        through the trusted-proxy chain is deliberately NOT done here — that
        belongs with rate limiting, and taking the leftmost X-Forwarded-For
        value unconditionally would let a client choose its own identity
        (docs/08_SECURITY/API_SECURITY.md §12.2).
        """
        if request.client is None:
            return None

        host = request.client.host
        if ":" in host:  # IPv6
            groups = host.split(":")[:3]
            return ":".join(groups) + "::/48"
        octets = host.split(".")
        if len(octets) == 4:
            return ".".join(octets[:3]) + ".0/24"
        return None


__all__ = ["RequestLoggingMiddleware"]
