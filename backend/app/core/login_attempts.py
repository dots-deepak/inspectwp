"""Authentication attempt tracking — `docs/04_API/RATE_LIMITING.md` §6.

PURPOSE
    The dedicated controls that generic rate limiting cannot provide against
    credential stuffing.

RESPONSIBILITIES
    Count failures, decide lockout, apply the progressive delay, and clear on
    success. It does not verify passwords and does not know what a session is.

ARCHITECTURE DECISIONS

    WHY THIS EXISTS SEPARATELY FROM `rate_limit.py`. §6: "Authentication receives
    dedicated controls because generic rate limiting is insufficient against
    credential stuffing. An attacker distributing attempts across many IP addresses
    stays under any per-IP limit while still attacking one account."

    A bucket counts REQUESTS against a principal. These count FAILURES against an
    account, which is a different question with a different key.

    THREE COUNTERS, ALL EVALUATED — §6.1. Passing the IP limit does not exempt a
    request from the per-email counters, "which is precisely what defeats a
    distributed attack against one account." The sustained 24-hour counter exists
    because a patient attacker can stay under a 15-minute threshold indefinitely.

    THE DELAY IS APPLIED TO THE RESPONSE, NOT TO THE COMPARISON — §6.2, and this
    is the subtle part. Delaying the credential check would make response time a
    function of how many failures that address has accumulated, which is an
    existence oracle: an unregistered address never accumulates failures. Delaying
    the response after the work is done applies "identically whether or not the
    email is registered, preserving the uniform-timing property required by
    `AUTHENTICATION.md` §7.4."

    A SUCCESSFUL LOGIN CLEARS THE COUNTERS — §6.4. "A legitimate user who mistyped
    a password four times is not penalized once they succeed." So does a completed
    password reset, "because a locked-out user who resets their password has
    demonstrably proven mailbox control."

SECURITY CONSIDERATIONS
    * Keys are hashed email addresses (§6.1), never the address itself.
    * `is_locked` is consulted BEFORE the password is verified, so a locked account
      spends no Argon2id time — which is also what stops lockout from becoming a
      CPU-exhaustion lever.
    * Failure counts are never disclosed. A response that said "3 attempts
      remaining" would tell an attacker exactly how much budget they have.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.core.rate_limit import hash_email
from app.db.redis import get_redis

logger = get_logger(__name__)

#: §6.1's per-email threshold and window.
EMAIL_FAILURE_LIMIT = 10
EMAIL_WINDOW_SECONDS = 15 * 60
LOCKOUT_SECONDS = 15 * 60

#: §6.1's sustained counter. A patient attacker stays under the 15-minute
#: threshold indefinitely; this is what bounds them over a day.
DAILY_FAILURE_LIMIT = 50
DAILY_WINDOW_SECONDS = 24 * 60 * 60
DAILY_LOCKOUT_SECONDS = 24 * 60 * 60

#: §6.2's table. Index is the failure count; the value is seconds.
PROGRESSIVE_DELAY: dict[int, int] = {5: 1, 6: 2, 7: 4, 8: 8, 9: 16}


@dataclass(frozen=True, slots=True)
class LockoutState:
    """Whether an account is locked, and until when."""

    locked: bool
    locked_until: datetime | None = None
    retry_after: int = 0


def _failure_key(email: str) -> str:
    return f"auth:email:{hash_email(email)}"


def _daily_key(email: str) -> str:
    return f"auth:email:day:{hash_email(email)}"


def _lock_key(email: str) -> str:
    return f"auth:lock:{hash_email(email)}"


async def is_locked(email: str) -> LockoutState:
    """§6.3 — whether this address is currently locked out.

    CHECKED BEFORE THE PASSWORD IS VERIFIED. A locked account should not spend
    150ms of Argon2id per attempt: that would make lockout a lever for CPU
    exhaustion rather than a defence against guessing.

    FAILS OPEN, like the buckets. A Redis outage that locked every account out of
    the product would be a worse failure than one that let guessing through for
    the duration.
    """
    try:
        ttl = await get_redis().ttl(_lock_key(email))
    except RedisError as exc:
        logger.error("login_attempts.lock_check_failed", error_class=type(exc).__name__)
        return LockoutState(locked=False)

    # `-2` is "no such key", `-1` is "no expiry". Neither is a live lockout.
    if ttl is None or ttl < 0:
        return LockoutState(locked=False)

    return LockoutState(
        locked=True,
        locked_until=datetime.now(UTC) + timedelta(seconds=ttl),
        retry_after=ttl,
    )


async def record_failure(email: str) -> tuple[int, int]:
    """Count one failed attempt. Returns `(window_failures, daily_failures)`.

    LOCKS OUT AT THE THRESHOLD, in the same call. Splitting "count" from "lock"
    would leave a window in which several concurrent attempts each see a count of
    nine and none of them locks.
    """
    try:
        redis = get_redis()
        pipeline = redis.pipeline()
        pipeline.incr(_failure_key(email))
        pipeline.expire(_failure_key(email), EMAIL_WINDOW_SECONDS)
        pipeline.incr(_daily_key(email))
        pipeline.expire(_daily_key(email), DAILY_WINDOW_SECONDS)
        results = await pipeline.execute()
        window_failures = int(results[0])
        daily_failures = int(results[2])

        if daily_failures >= DAILY_FAILURE_LIMIT:
            await redis.set(_lock_key(email), "1", ex=DAILY_LOCKOUT_SECONDS)
            # §6.1 says to notify the account owner. Email delivery is not built,
            # so the event is logged rather than silently skipped.
            logger.warning(
                "auth.sustained_attack_lockout",
                email_hash=hash_email(email),
                failures=daily_failures,
                notification_delivered=False,
            )
        elif window_failures >= EMAIL_FAILURE_LIMIT:
            await redis.set(_lock_key(email), "1", ex=LOCKOUT_SECONDS)
            logger.warning(
                "auth.lockout",
                email_hash=hash_email(email),
                failures=window_failures,
            )

        return window_failures, daily_failures
    except (RedisError, ValueError, TypeError) as exc:
        logger.error("login_attempts.record_failed", error_class=type(exc).__name__)
        return 0, 0


async def clear(email: str) -> None:
    """§6.4 — a successful login or completed reset clears the counters.

    "A legitimate user who mistyped a password four times is not penalized once
    they succeed." The lock key is cleared too: a password reset proves mailbox
    control, which is a stronger signal than the failures that caused the lockout.
    """
    try:
        await get_redis().delete(_failure_key(email), _daily_key(email), _lock_key(email))
    except RedisError as exc:
        logger.error("login_attempts.clear_failed", error_class=type(exc).__name__)


def delay_for(failures: int) -> int:
    """§6.2's progressive delay, in seconds.

    Applied to the RESPONSE, never to the credential comparison — see the module
    docstring. The caller is responsible for that ordering, because only it knows
    when the work is finished.
    """
    return PROGRESSIVE_DELAY.get(failures, 0)


__all__ = [
    "DAILY_FAILURE_LIMIT",
    "EMAIL_FAILURE_LIMIT",
    "LOCKOUT_SECONDS",
    "LockoutState",
    "clear",
    "delay_for",
    "is_locked",
    "record_failure",
]
