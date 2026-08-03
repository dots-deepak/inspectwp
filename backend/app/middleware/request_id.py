"""Request ID middleware.

Every request receives a correlation identifier
(docs/01_ARCHITECTURE/ARCHITECTURE.md §15). One identifier traverses the API,
worker, AI, report, and database logs, and
docs/04_API/ERROR_HANDLING.md §10.3 makes it the SUPPORT ENTRY POINT — which
is what makes an opaque 500 body workable rather than merely obstructive.

The id is stored in a `contextvar`, not passed as a parameter. Threading it
through every function signature guarantees it is omitted somewhere, and that
log line becomes uncorrelatable at exactly the moment correlation is needed
(docs/10_DEPLOYMENT/LOGGING.md §7.2).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from structlog.contextvars import bind_contextvars, clear_contextvars

REQUEST_ID_HEADER = "X-Request-ID"

#: Bound to `request.state` so handlers can read it without touching
#: structlog internals.
_STATE_ATTR = "request_id"


def get_request_id(request: Request) -> str:
    """Return this request's id, or a generated one if middleware did not run.

    The fallback matters for directly-constructed test requests and for
    exception handlers reached before the middleware stack completed.
    """
    existing = getattr(request.state, _STATE_ATTR, None)
    if isinstance(existing, str):
        return existing
    return str(uuid.uuid4())


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assign a request id, bind it for logging, and echo it on the response."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = self._resolve(request)

        setattr(request.state, _STATE_ATTR, request_id)

        # Every log line in this request now carries request_id automatically.
        clear_contextvars()
        bind_contextvars(request_id=request_id)

        try:
            response = await call_next(request)
        finally:
            # contextvars are per-task, and the worker task is reused. Failing
            # to clear leaks one request's id into the next.
            clear_contextvars()

        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    @staticmethod
    def _resolve(request: Request) -> str:
        """Accept a client-supplied id only when it is a well-formed UUID.

        Echoing an arbitrary client string would put unvalidated input into
        every log line and into a response header — a log-injection and
        header-injection vector at once
        (docs/08_SECURITY/OUTPUT_ENCODING.md §9.1, §10.1). Requiring UUID
        form means the value is constrained to hex and hyphens.

        Accepting one at all is deliberate: Nginx sets `X-Request-ID`
        (docs/10_DEPLOYMENT/NGINX.md §6.2), and regenerating it here would
        break correlation between the proxy access log and the application.
        """
        candidate = request.headers.get(REQUEST_ID_HEADER)
        if candidate:
            try:
                return str(uuid.UUID(candidate))
            except ValueError:
                pass  # malformed — fall through and generate our own
        return str(uuid.uuid4())


__all__ = ["REQUEST_ID_HEADER", "RequestIDMiddleware", "get_request_id"]
