"""Token denylist — the revocation half of a stateless token model.

PURPOSE
    Access tokens are self-contained and verified by signature alone, so
    nothing about the token itself can express "this was revoked five minutes
    ago". This module is that expression.

RESPONSIBILITIES
    Record a revoked `jti` or `sid` in Redis with a TTL, and answer whether
    either is currently denylisted.

SECURITY CONSIDERATIONS
    * IT FAILS CLOSED. If Redis is unreachable, `is_denylisted()` raises rather
      than returning False. Returning False would mean a Redis outage silently
      re-enables every revoked session — logout stops working, and nothing in
      the logs says so. docs/10_DEPLOYMENT/REDIS.md §1 already treats Redis as
      an authentication dependency rather than a cache for exactly this reason.
    * TTL EQUALS THE TOKEN'S REMAINING LIFETIME. §4.4: the denylist "holds only
      tokens revoked before natural expiry". A permanent entry would grow
      without bound while protecting nothing — after `exp` passes, signature
      verification rejects the token anyway.
    * Session-level revocation (`sid`) is what makes "log out everywhere"
      possible in one write, rather than one write per outstanding token.

BEST PRACTICES
    Keys are namespaced so the denylist cannot collide with rate-limit or
    cache keys sharing the logical database, and so `SCAN` during an incident
    can enumerate revocations specifically.

WHY THIS ARCHITECTURE
    §3.1 accepts a deliberate trade: a revoked user keeps a valid access token
    for at most its remaining lifetime, in exchange for authentication costing
    no database round trip. The denylist narrows that window to zero for the
    revocations that actually happen — logout, password reset, reuse detection
    — while staying small, because it only ever holds tokens revoked EARLY.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.db.redis import get_redis
from app.exceptions.base import ServiceUnavailableError

logger = get_logger(__name__)

#: Namespaces. Two, because a token is revoked either individually (one
#: logout) or as a whole session family (logout-all, reuse detection), and
#: checking both is what lets a single write revoke many tokens.
JTI_PREFIX = "denylist:jti:"
SID_PREFIX = "denylist:sid:"


def _jti_key(jti: UUID | str) -> str:
    return f"{JTI_PREFIX}{jti}"


def _sid_key(session_id: UUID | str) -> str:
    return f"{SID_PREFIX}{session_id}"


def _ttl_seconds(expires_at: datetime) -> int:
    """Seconds until a token expires naturally, floored at 1.

    An entry that outlives the token protects nothing: once `exp` passes,
    signature verification rejects it regardless. Sizing the TTL to the
    remaining lifetime is what keeps the denylist bounded by the revocations
    that occurred inside one token lifetime — §4.4's "It stays small".

    Floored at 1 rather than 0 because Redis treats a non-positive TTL on
    `SET ... EX` as an error, and a token that expires this instant is exactly
    the case a logout races with.
    """
    remaining = int((expires_at - datetime.now(UTC)).total_seconds())
    return max(remaining, 1)


async def revoke_token(jti: UUID | str, expires_at: datetime) -> None:
    """Deny-list one access token by `jti`.

    Used by logout (§11.1) to revoke the specific token that made the request.

    RAISES ON REDIS FAILURE rather than swallowing. A logout that reports
    success while leaving the token usable is worse than a logout that fails
    visibly — the user believes they are signed out and behaves accordingly,
    which is precisely when they hand the device back.
    """
    try:
        await get_redis().set(_jti_key(jti), "1", ex=_ttl_seconds(expires_at))
    except RedisError as exc:
        logger.error("denylist.revoke_failed", error_class=type(exc).__name__, scope="jti")
        raise ServiceUnavailableError("Unable to complete sign-out. Please retry.") from exc


async def revoke_session(session_id: UUID | str, expires_at: datetime) -> None:
    """Deny-list every access token carrying a `sid`.

    ONE WRITE REVOKES A WHOLE FAMILY. Access tokens are not enumerable — we do
    not store them — so revoking a session by walking its tokens is not
    possible even in principle. Denylisting the session identifier they all
    carry is what makes logout-all, password reset (§9.3), and reuse detection
    (§8.2) enforceable.

    `expires_at` should be the furthest-out expiry among tokens that could
    carry this `sid`, which in practice is now plus one access-token lifetime.
    """
    try:
        await get_redis().set(_sid_key(session_id), "1", ex=_ttl_seconds(expires_at))
    except RedisError as exc:
        logger.error("denylist.revoke_failed", error_class=type(exc).__name__, scope="sid")
        raise ServiceUnavailableError("Unable to complete sign-out. Please retry.") from exc


async def is_denylisted(jti: UUID | str, session_id: UUID | str) -> bool:
    """Whether this token or its session has been revoked — §4.4 step 6.

    BOTH ARE CHECKED, in one round trip. A token can be revoked individually
    (its own logout) or as part of a family (logout-all, password reset, reuse
    detection), and checking only one leaves the other class of revocation
    unenforced.

    FAILS CLOSED. A Redis outage raises `ServiceUnavailableError`, so
    authenticated requests stop rather than proceeding without a revocation
    check. That is a real availability cost, chosen knowingly: the alternative
    is that an outage silently restores every revoked session, including those
    revoked because an account was compromised.

    docs/08_SECURITY/RATE_LIMITING.md §9.1 draws the same line — InspectWP may
    accept a risk it bears itself, and may not accept one that lands on a user
    during an outage nobody is watching.
    """
    try:
        # MGET so both checks cost one round trip rather than two. At ~1 ms of
        # network latency per call, doing them separately would double the
        # authentication overhead on every single request.
        values = await get_redis().mget(_jti_key(jti), _sid_key(session_id))
    except RedisError as exc:
        logger.error("denylist.check_failed", error_class=type(exc).__name__)
        raise ServiceUnavailableError(
            "Authentication is temporarily unavailable. Please retry."
        ) from exc

    return any(value is not None for value in values)


async def clear_denylist() -> None:
    """Remove every denylist entry. TESTS ONLY.

    Scans by prefix rather than issuing `FLUSHDB`, which would also destroy
    rate-limit counters and cached data sharing the logical database — and, if
    ever run against the wrong database, the Celery broker.
    """
    redis = get_redis()
    for prefix in (JTI_PREFIX, SID_PREFIX):
        async for key in redis.scan_iter(match=f"{prefix}*"):
            await redis.delete(key)


__all__ = [
    "JTI_PREFIX",
    "SID_PREFIX",
    "clear_denylist",
    "is_denylisted",
    "revoke_session",
    "revoke_token",
]
