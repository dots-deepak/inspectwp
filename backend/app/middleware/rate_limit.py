"""Rate limiting middleware — `docs/04_API/RATE_LIMITING.md` §5, §10.

PURPOSE
    Choose a bucket for each request, consume from it, and attach §10.1's headers.

RESPONSIBILITIES
    Route-to-bucket mapping and HTTP. `core/rate_limit.py` owns the counter;
    `core/login_attempts.py` owns credential lockout, which is a different control
    on a different key.

ARCHITECTURE DECISIONS

    MIDDLEWARE RATHER THAN A DEPENDENCY, and the difference matters. A dependency
    has to be added to each route, so a new endpoint is unlimited until somebody
    remembers. Middleware sees every request by construction — including routes
    added later by someone who has never read this file.

    THE BUCKET IS CHOSEN FROM THE PATH AND METHOD, most specific first. §3.3 groups
    by cost, so the mapping is a short ordered list rather than a table of every
    route: `GET /scans/{id}/status` is the `status` bucket, every other `GET` is
    `read`, every other mutation is `write`.

    THE PRINCIPAL IS READ FROM THE TOKEN WITHOUT VERIFYING IT CRYPTOGRAPHICALLY.
    §4 resolves identity to `user:{id}` when a valid token is present and
    `ip:{addr}` otherwise. Middleware runs before routing, so no dependency has
    validated anything yet — and doing a full verification here would double the
    work on every request.

    The consequence is bounded and worth stating: a caller presenting a FORGED
    token gets limited under the user key it claims rather than under their IP. It
    buys them nothing — the request is still rejected at authentication a
    millisecond later, and the only thing they can affect is the rate budget of an
    account they cannot access, which is a denial-of-service against one victim's
    request rate that a flood of IP-keyed requests achieves anyway. Full
    verification here would cost a signature check on every request to close a hole
    nobody can profit from.

    HEADERS GO ON SUCCESS RESPONSES TOO — §10.1: "on every rate-limited response",
    not only on a 429. A client that only learns its budget when it runs out cannot
    pace itself.

SECURITY CONSIDERATIONS
    * Fails open on Redis failure (§3.5), which is the one place in this codebase
      where a Redis error is swallowed rather than raised.
    * `/health` and `/metrics` are exempt: rate-limiting a liveness probe means an
      orchestrator declares the service dead during exactly the traffic spike the
      limiter exists to survive.
"""

from __future__ import annotations

import re

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.logging import get_logger
from app.core.rate_limit import check

logger = get_logger(__name__)

#: Paths the limiter never touches.
#:
#: A LIVENESS PROBE MUST NEVER BE RATE LIMITED. Throttling one means the
#: orchestrator concludes the service is dead during the traffic spike the limiter
#: exists to survive, and restarts it — turning a load event into an outage.
#:
#: THE PREFIX IS OPTIONAL, AND THAT MATTERS. Probes exist at BOTH the root and under
#: the API version: `api/router.py` mounts `/health` at the root for
#: `DOCKER.md` §10.1's container healthcheck, while `/api/v1/health` and
#: `/api/v1/system/{health,ready}` serve `MONITORING.md` §4.2. An anchor on `^/health`
#: alone exempts the container check and throttles the monitoring system — which a
#: live run caught and a unit test asserting only the root path did not.
EXEMPT = re.compile(r"^(/api/v\d+)?/(system/)?(health|ready|live|metrics|docs|redoc|openapi\.json)")

#: §5.1's mapping, evaluated in order. Most specific first.
#:
#: A LIST RATHER THAN A DECORATOR ON EACH ROUTE, because §3.3's buckets are about
#: COST and the cost of a route is a property of what it does, not of who declared
#: it. Keeping the mapping in one place means the whole policy is readable at once.
ROUTE_BUCKETS: tuple[tuple[re.Pattern[str], frozenset[str] | None, str], ...] = (
    (re.compile(r"^/api/v1/scans/[^/]+/status$"), frozenset({"GET"}), "status"),
    (re.compile(r"^/api/v1/scans$"), frozenset({"POST"}), "scan"),
    (re.compile(r"^/api/v1/auth/password/forgot$"), frozenset({"POST"}), "auth_recovery"),
    (re.compile(r"^/api/v1/auth/email/resend$"), frozenset({"POST"}), "auth_recovery"),
    (
        re.compile(r"^/api/v1/auth/(login|register|refresh)$"),
        frozenset({"POST"}),
        "auth",
    ),
    (
        re.compile(r"^/api/v1/(knowledge-base|security-checks)"),
        frozenset({"GET"}),
        "knowledge_base",
    ),
    (re.compile(r"^/api/v1/reports/[^/]+/download$"), frozenset({"GET"}), "download"),
    (re.compile(r"^/api/v1/.*/reports$"), frozenset({"POST"}), "report"),
)

WRITE_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})


def bucket_for(path: str, method: str) -> str | None:
    """Which bucket this request consumes from, or `None` if exempt."""
    if EXEMPT.match(path):
        return None

    for pattern, methods, bucket in ROUTE_BUCKETS:
        if pattern.match(path) and (methods is None or method in methods):
            return bucket

    if method == "GET":
        return "read"
    if method in WRITE_METHODS:
        return "write"
    # `OPTIONS` and `HEAD` — a CORS preflight is not a request the caller chose to
    # make, and limiting it would break browsers rather than attackers.
    return None


def _principal(request: Request) -> tuple[str, bool, bool]:
    """§4's identity resolution. Returns `(key, authenticated, premium)`.

    The token is DECODED, NOT VERIFIED — see the module docstring for why that is
    both cheap and safe here.
    """
    # IMPORTED HERE, NOT AT MODULE LEVEL. `dependencies.auth` imports from the
    # middleware package, so a top-level import is a cycle — and the cycle only
    # appears once this module is registered, which is the worst time to find it.
    from app.dependencies.auth import client_ip

    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        try:
            import jwt

            claims = jwt.decode(
                header.removeprefix("Bearer "),
                options={"verify_signature": False, "verify_exp": False},
            )
            subject = claims.get("sub")
            if subject:
                return f"user:{subject}", True, claims.get("role") in ("premium_user",)
        except Exception:
            pass

    return f"ip:{client_ip(request) or 'unknown'}", False, False


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Consume one unit per request and attach §10.1's headers."""

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        bucket = bucket_for(request.url.path, request.method)
        if bucket is None:
            return await call_next(request)

        key, authenticated, premium = _principal(request)
        decision = await check(key=key, bucket=bucket, authenticated=authenticated, premium=premium)

        # `None` means the bucket does not govern this caller, or Redis failed and
        # the limiter failed open (§3.5). Either way the request proceeds with no
        # headers — a client must not read a budget that was never enforced.
        if decision is None:
            return await call_next(request)

        if not decision.allowed:
            logger.warning(
                "rate_limit.exceeded",
                bucket=bucket,
                # The KEY is logged, which for an anonymous caller is their IP and
                # for an authenticated one is their user id. Neither is the email
                # address, per AUDIT_LOGGING.md's treatment of personal data.
                principal=key,
                path=request.url.path,
            )
            return self._refusal(decision, request)

        response: Response = await call_next(request)
        for name, value in decision.headers.items():
            response.headers[name] = value
        return response

    @staticmethod
    def _refusal(decision, request: Request) -> JSONResponse:  # type: ignore[no-untyped-def]
        """§10.2's body.

        BUILT HERE RATHER THAN RAISED AS AN `AppError`. Middleware runs outside the
        exception handlers — an exception raised at this layer becomes a 500 —
        so the envelope is constructed directly. It matches `ERROR_HANDLING.md`'s
        shape field for field, and a test pins that so the two cannot drift.
        """
        from datetime import UTC, datetime

        window = decision.reset_at - int(datetime.now(UTC).timestamp())
        body = {
            "error": {
                "code": "rate_limit_exceeded",
                "message": (
                    f"Rate limit exceeded for the {decision.bucket} bucket. "
                    f"Retry in {decision.retry_after} seconds."
                ),
                "category": "business",
                "details": {
                    "bucket": decision.bucket,
                    "limit": decision.limit,
                    "window_seconds": max(window, 0),
                    "resets_at": datetime.fromtimestamp(decision.reset_at, UTC).isoformat(),
                },
                "retry_after": decision.retry_after,
                "request_id": getattr(request.state, "request_id", None),
                "timestamp": datetime.now(UTC).isoformat(),
                "documentation_url": ("https://docs.inspectwp.com/api/errors/rate_limit_exceeded"),
            }
        }
        headers = dict(decision.headers)
        headers["Retry-After"] = str(decision.retry_after)
        return JSONResponse(status_code=429, content=body, headers=headers)


__all__ = ["ROUTE_BUCKETS", "RateLimitMiddleware", "bucket_for"]
