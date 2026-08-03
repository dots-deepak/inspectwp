"""Security headers for API responses.

NOT in your Step 2 list — added because docs/08_SECURITY/HEADERS.md §6
specifies these on every API response, and §9.2 requires them to be applied
by MIDDLEWARE rather than per route: middleware covers every response
including exception handlers and validation failures that never reach a
route, so a new endpoint is protected by default.

The values here are the API set (HEADERS.md §6), which is stricter than the
application set. Nginx additionally sets HSTS
(docs/10_DEPLOYMENT/NGINX.md §8.2) — both layers set it, because when the
application returns 502 the proxy generates the response and application
headers are absent. A browser that learns the policy only from successful
responses has a gap during an outage (HEADERS.md §9.1).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config.settings import get_settings

#: docs/08_SECURITY/HEADERS.md §6. Applied to every response.
_STATIC_HEADERS: dict[str, str] = {
    # A CSP on JSON looks like theatre and is not: if a Content-Type mistake
    # or a sniffing failure caused a findings response to be treated as a
    # document, this denies script execution. Findings contain scanned-site
    # content, so that chain would be a stored-XSS delivery path (§6.1).
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    # Without this a browser may infer HTML from content and render as a
    # document something served as JSON (docs/08_SECURITY/API_SECURITY.md §7.4).
    "X-Content-Type-Options": "nosniff",
    # Superseded by frame-ancestors in modern browsers, and still sent: it is
    # what a scanner and a compliance checklist look for — including our own
    # HDR- rules, which must pass against our own domains (HEADERS.md §4.2).
    "X-Frame-Options": "DENY",
    # The API never navigates, so there is no legitimate need to send a
    # referrer at all — stricter than the application surface (§6.2).
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
}

#: HSTS is set here too, not only at Nginx — see the module docstring.
_HSTS = "max-age=63072000; includeSubDomains; preload"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach the documented header set to every response."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)

        for header, value in _STATIC_HEADERS.items():
            response.headers.setdefault(header, value)

        settings = get_settings()

        # Sending HSTS over plaintext is meaningless and, in local
        # development over http://, would poison the developer's browser into
        # refusing http://localhost for two years.
        if settings.is_production or request.url.scheme == "https":
            response.headers.setdefault("Strict-Transport-Security", _HSTS)

        # `no-store`, not `no-cache`: no-cache permits STORAGE with
        # revalidation, while no-store forbids storage. A findings response
        # must not persist in a shared proxy or on disk
        # (docs/08_SECURITY/HEADERS.md §6.3). Applied to API paths only, so
        # static and probe responses stay cacheable.
        if request.url.path.startswith(settings.API_PREFIX):
            response.headers.setdefault("Cache-Control", "no-store")

        # Version disclosure is a finding under our own SRV- rules, and
        # docs/08_SECURITY/README.md §2.1 requires the platform to pass its
        # own scanner.
        #
        # NOTE: Starlette's MutableHeaders has no `.pop()` — `del` on a
        # missing key raises, so membership is checked first.
        for header in ("server", "x-powered-by"):
            if header in response.headers:
                del response.headers[header]

        return response


__all__ = ["SecurityHeadersMiddleware"]
