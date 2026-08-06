"""Sliding-window rate limiting — `docs/04_API/RATE_LIMITING.md`.

PURPOSE
    Bound request rate per principal, per bucket, so that one caller cannot exhaust
    a shared database, a worker pool, or somebody else's website.

RESPONSIBILITIES
    The counter and the decision. Which bucket a route belongs to is the
    middleware's job; what to do about a refusal is the caller's.

ARCHITECTURE DECISIONS

    A SLIDING WINDOW, NOT A FIXED ONE — §3.2.
    A fixed window permits double the limit across a boundary: 60 requests at
    11:59:59 and 60 more at 12:00:01 against a 60-per-minute limit. This keeps two
    counters and takes a weighted sum of them, which costs one extra `GET` and
    removes the burst entirely.

    A precise sliding LOG — a sorted set of per-request timestamps — was rejected
    for the reason §3.2 gives: it is materially more expensive per request, and the
    approximation is wrong only in the direction of being slightly stricter near a
    boundary.

    BUCKETS BY COST, NOT BY ROUTE — §3.3.
    A findings query and a projects query both cost one indexed read and share the
    `read` bucket. Per-route limits "multiply configuration surface, and a client
    can exhaust the database by rotating across many cheap routes, which per-route
    limits do not prevent."

    FAIL OPEN — §3.5.
    If Redis is unavailable the request PROCEEDS and the failure is logged at
    `ERROR`. "Losing the limiter should not take down the API." Note that quotas
    behave oppositely and deliberately: a quota is a commercial commitment, so a
    quota check that cannot run refuses the scan.

    This is the one place in the codebase where a Redis failure is swallowed. It is
    justified here and nowhere else — the denylist raises, because a failed
    revocation that reports success leaves a working credential.

SECURITY CONSIDERATIONS
    * Email addresses are hashed before use as keys (§6.1), so a Redis disclosure
      does not yield a list of registered addresses.
    * Administrators are subject to the same buckets (§4): "An administrator with
      unlimited request budget is an unlimited liability if the account is
      compromised."
    * The client IP comes from the trusted-proxy resolution in
      `dependencies/auth.py`, never from a raw client-supplied header — accepting
      one "would let any caller bypass every IP-based limit by fabricating the
      header."
"""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.db.redis import get_redis

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Bucket:
    """One rate-limit bucket — §5.1.

    `unauthenticated` is `None` where the bucket has no anonymous limit because
    the endpoints in it require authentication; reaching one without a token is a
    401 before the limiter is consulted.
    """

    name: str
    window_seconds: int
    authenticated: int | None
    unauthenticated: int | None
    premium: int | None = None

    def limit_for(self, *, authenticated: bool, premium: bool) -> int | None:
        """The ceiling that applies to this caller. `None` means unlimited."""
        if not authenticated:
            return self.unauthenticated
        if premium and self.premium is not None:
            return self.premium
        return self.authenticated


#: §5.1's table, with §5.4's premium column.
#:
#: `status` IS NOT RAISED FOR PREMIUM, and §5.4 says why: it "is already well above
#: any real need and raising it would only mask inefficient client polling."
BUCKETS: dict[str, Bucket] = {
    "read": Bucket("read", 60, authenticated=300, unauthenticated=60, premium=600),
    "write": Bucket("write", 60, authenticated=60, unauthenticated=None, premium=120),
    "scan": Bucket("scan", 3600, authenticated=30, unauthenticated=None, premium=120),
    "status": Bucket("status", 60, authenticated=600, unauthenticated=None),
    "report": Bucket("report", 3600, authenticated=60, unauthenticated=None, premium=200),
    "download": Bucket("download", 60, authenticated=30, unauthenticated=None, premium=60),
    "auth": Bucket("auth", 900, authenticated=None, unauthenticated=20),
    "auth_recovery": Bucket("auth_recovery", 3600, authenticated=None, unauthenticated=5),
    "knowledge_base": Bucket(
        "knowledge_base", 60, authenticated=300, unauthenticated=120, premium=300
    ),
    "ai": Bucket("ai", 3600, authenticated=100, unauthenticated=None, premium=400),
}


@dataclass(frozen=True, slots=True)
class Decision:
    """The outcome of one limit check, and everything §10.1's headers need."""

    allowed: bool
    bucket: str
    limit: int
    remaining: int
    reset_at: int
    retry_after: int

    @property
    def headers(self) -> dict[str, str]:
        """§10.1 — on EVERY rate-limited response, not only on a 429.

        `X-RateLimit-Bucket` is included because §10.1 makes the case: "a client
        hitting a limit needs to know WHICH limit. Without it, a developer seeing
        `429` on a page that issues several kinds of request cannot tell whether
        they exhausted reads, writes, or scans."
        """
        return {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(self.remaining, 0)),
            "X-RateLimit-Reset": str(self.reset_at),
            "X-RateLimit-Bucket": self.bucket,
        }


def hash_email(email: str) -> str:
    """§6.1 — emails are hashed before use as Redis keys.

    "so that a Redis disclosure does not yield a list of registered addresses."
    Normalised first, because `Priya@Example.com` and `priya@example.com` are one
    account and must share one counter.
    """
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:32]


async def check(
    *, key: str, bucket: str, authenticated: bool, premium: bool = False
) -> Decision | None:
    """Consume one unit from `bucket` for `key`.

    Returns `None` when the bucket does not apply to this caller — an unlimited
    principal, or a bucket with no limit for their authentication state. Returning
    `None` rather than an "allowed" decision keeps the headers off responses the
    limiter did not actually govern, which stops a client reading a limit that was
    never enforced.

    FAILS OPEN. §3.5: a Redis error logs at `ERROR` and the request proceeds.

    THE ALGORITHM, since it is short enough to state:

        estimate = previous_window_count * (fraction of window remaining)
                 + current_window_count

    At 25% into a minute, 75% of the previous minute's traffic still counts. That
    is what stops the boundary burst a fixed window permits.
    """
    definition = BUCKETS.get(bucket)
    if definition is None:
        logger.error("rate_limit.unknown_bucket", bucket=bucket)
        return None

    limit = definition.limit_for(authenticated=authenticated, premium=premium)
    if limit is None:
        return None

    window = definition.window_seconds
    now = time.time()
    window_start = math.floor(now / window) * window
    current_key = f"rl:{bucket}:{key}:{int(window_start)}"
    previous_key = f"rl:{bucket}:{key}:{int(window_start - window)}"

    try:
        redis = get_redis()
        pipeline = redis.pipeline()
        pipeline.incr(current_key)
        # Two windows of TTL, so the previous counter is still readable for the
        # whole of the current window and expires on its own afterwards. No sweeper.
        pipeline.expire(current_key, window * 2)
        pipeline.get(previous_key)
        results = await pipeline.execute()
        current = int(results[0])
        previous = int(results[2] or 0)
    except (RedisError, ValueError, TypeError) as exc:
        # §3.5 — the one place a Redis failure is swallowed in this codebase.
        logger.error(
            "rate_limit.check_failed",
            error_class=type(exc).__name__,
            bucket=bucket,
            outcome="failed_open",
        )
        return None

    elapsed = now - window_start
    weight = max(0.0, (window - elapsed) / window)
    estimate = previous * weight + current

    reset_at = int(window_start + window)
    allowed = estimate <= limit

    return Decision(
        allowed=allowed,
        bucket=bucket,
        limit=limit,
        remaining=max(int(limit - estimate), 0),
        reset_at=reset_at,
        # At least 1: a `Retry-After: 0` invites an immediate retry that is
        # certain to fail again.
        retry_after=max(int(reset_at - now), 1),
    )


async def reset(*, key: str, bucket: str) -> None:
    """Clear a caller's counters for one bucket.

    Used by tests and by §6.4's "a successful login clears the per-email failure
    counters immediately". Deletes both windows, because clearing only the current
    one leaves the previous window still weighting against the caller.
    """
    definition = BUCKETS.get(bucket)
    if definition is None:
        return

    window = definition.window_seconds
    window_start = math.floor(time.time() / window) * window
    try:
        await get_redis().delete(
            f"rl:{bucket}:{key}:{int(window_start)}",
            f"rl:{bucket}:{key}:{int(window_start - window)}",
        )
    except RedisError as exc:
        logger.error("rate_limit.reset_failed", error_class=type(exc).__name__, bucket=bucket)


__all__ = ["BUCKETS", "Bucket", "Decision", "check", "hash_email", "reset"]
