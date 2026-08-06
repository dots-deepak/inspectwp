"""Password reset tokens — `docs/04_API/AUTHENTICATION.md` §9.

PURPOSE
    Issue, look up and consume the single-use token that authorises a password
    reset for someone who cannot sign in.

RESPONSIBILITIES
    Token generation, hashing, storage and consumption. It decides nothing about
    who may reset a password and sends no mail — `AuthService` does the first and
    nothing does the second yet.

ARCHITECTURE DECISIONS

    STORED IN REDIS, NOT IN A TABLE, AND THIS IS A DEPARTURE WORTH DEFENDING.
    `refresh_tokens` is a table because it is an audit trail: families, rotation,
    revocation reasons, reuse detection, the session list a user reads to spot an
    unfamiliar device. A reset token has none of that. It lives thirty minutes, is
    used once, and is then of no further interest to anybody.

    A table would therefore need a purge job to stop it filling with dead rows,
    and `../03_DATABASE/` specifies no such table — so inventing one would also be
    inventing its retention policy. Redis expires the key itself, which is the
    same mechanism the access-token denylist already relies on for exactly the
    same reason.

    THE COST, STATED: a Redis flush or failover silently invalidates every
    outstanding reset token, and the user has to request another. That is a
    thirty-second inconvenience on a flow that is already asynchronous. It also
    means there is no persistent record of reset REQUESTS — so each one is logged,
    and the audit trail lives in the log rather than the database.

    ONLY A HASH IS STORED. §9.2: reset tokens are "stored as hashes". The same
    reasoning as `refresh_tokens.token_hash` — a Redis dump, a debug log, or a
    support engineer reading keys must not yield a usable credential. SHA-256 and
    not Argon2id, because the token is 32 bytes of CSPRNG output: there is no
    low-entropy secret to slow an attacker down against, and a per-request KDF on
    a lookup key buys nothing.

    THE TOKEN IS BOUND TO THE PASSWORD HASH IT WAS ISSUED AGAINST.
    §9.2: "bound to the user's current password hash — so a token becomes void if
    the password changes by any other route." What is stored is a FINGERPRINT of
    that hash, not the hash: enough to detect a change, useless if disclosed.

    Without this, two flows collide badly. A user requests a reset, remembers the
    password, signs in and changes it normally — and the emailed link still works
    for thirty minutes. If the reset was requested by an attacker who had read the
    inbox, the legitimate change would not lock them out.

SECURITY CONSIDERATIONS
    * `secrets.token_urlsafe` draws from the OS CSPRNG.
    * Consumption is a DELETE, so a token cannot be replayed even by a caller who
      raced two requests: the second finds nothing.
    * Nothing here logs the plaintext token. The one place it appears is the log
      line that stands in for the unsent email, which is deliberate and marked.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.db.redis import get_redis
from app.exceptions.base import ServiceUnavailableError

logger = get_logger(__name__)

#: §9.2's documented prefix. A prefixed secret is recognisable in a paste, which
#: makes accidental disclosure easier to spot and easier to grep for in a leak.
RESET_TOKEN_PREFIX = "prt_"

#: 32 bytes of CSPRNG output. `token_urlsafe` expands to ~43 characters.
RESET_TOKEN_BYTES = 32

#: §9.2 — "valid 30 minutes". Long enough to find the email and follow the link on
#: another device, short enough that a link left in an inbox is not a standing key.
RESET_TOKEN_MINUTES = 30

_KEY_PREFIX = "pwreset:"


@dataclass(slots=True)
class IssuedResetToken:
    """A newly minted reset token.

    Carries the PLAINTEXT, which exists only here and at the caller that delivers
    it. It is never stored and never returned in an API response.
    """

    plaintext: str
    expires_at: datetime


@dataclass(slots=True)
class ResetTokenRecord:
    """What was stored against a token."""

    user_id: UUID
    password_fingerprint: str


def _key(token: str) -> str:
    return f"{_KEY_PREFIX}{hash_reset_token(token)}"


def hash_reset_token(token: str) -> str:
    """SHA-256 of the plaintext — the lookup key.

    Deterministic on purpose: the token arrives as an opaque string and has to be
    found. A salted hash would be unsearchable, which is why `refresh_tokens` uses
    the same construction for the same reason.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def fingerprint_password_hash(password_hash: str) -> str:
    """A short, non-reversible marker for "the password has not changed".

    TWELVE HEX CHARACTERS OF A SHA-256, NOT THE HASH ITSELF. The purpose is
    change detection, and 48 bits is far beyond what an accidental collision
    needs. Storing the Argon2id hash in Redis would put a password verifier
    somewhere it has no business being, for no additional capability.
    """
    return hashlib.sha256(password_hash.encode()).hexdigest()[:12]


def generate() -> IssuedResetToken:
    """Mint a token. Nothing is stored until `store` is called."""
    raw = secrets.token_urlsafe(RESET_TOKEN_BYTES)
    return IssuedResetToken(
        plaintext=f"{RESET_TOKEN_PREFIX}{raw}",
        expires_at=datetime.now(UTC) + timedelta(minutes=RESET_TOKEN_MINUTES),
    )


async def store(token: str, *, user_id: UUID, password_hash: str) -> None:
    """Record a token against a user and their current password hash.

    RAISES ON REDIS FAILURE rather than swallowing. The caller's response is
    "if an account exists, a link has been sent" — and saying that after failing
    to store the token would send a user to wait for a link that can never work.
    """
    fingerprint = fingerprint_password_hash(password_hash)
    try:
        await get_redis().set(
            _key(token),
            f"{user_id}:{fingerprint}",
            ex=RESET_TOKEN_MINUTES * 60,
        )
    except RedisError as exc:
        logger.error("password_reset.store_failed", error_class=type(exc).__name__)
        raise ServiceUnavailableError("Unable to start a password reset. Please retry.") from exc


def _parse(raw: object | None) -> ResetTokenRecord | None:
    """Decode a stored value. `None` for absent or malformed.

    A malformed record cannot arise from this module's own writes, and treating it
    as "no such token" fails in the safe direction.
    """
    if raw is None:
        return None

    value = raw.decode() if isinstance(raw, bytes) else str(raw)
    user_id, _, fingerprint = value.partition(":")
    if not user_id or not fingerprint:
        logger.error("password_reset.malformed_record")
        return None

    try:
        return ResetTokenRecord(user_id=UUID(user_id), password_fingerprint=fingerprint)
    except ValueError:
        logger.error("password_reset.malformed_user_id")
        return None


async def peek(token: str) -> ResetTokenRecord | None:
    """Look the token up WITHOUT consuming it. `None` if unknown.

    WHY A NON-CONSUMING READ EXISTS AT ALL. The caller has to validate the new
    password against the account's own email and display name, which it cannot do
    until it knows whose account this is — and burning the token to find that out
    would mean a rejected password costs the user their link.

    A user who types a password the policy refuses has done nothing wrong enough to
    be sent back to their inbox. And burning it protects nothing: an attacker
    holding a token chooses their own password and satisfies the policy on the first
    attempt, so retries buy them no information they did not already have.

    THE RACE THIS OPENS IS CLOSED BY `consume`. Two concurrent requests can both
    peek successfully; only one `GETDEL` returns a value, so only one goes on to
    change the password. Single-use is enforced at the write, which is the only
    place it can be enforced.
    """
    try:
        raw = await get_redis().get(_key(token))
    except RedisError as exc:
        logger.error("password_reset.peek_failed", error_class=type(exc).__name__)
        raise ServiceUnavailableError("Unable to complete the reset. Please retry.") from exc
    return _parse(raw)


async def consume(token: str) -> ResetTokenRecord | None:
    """Look the token up AND delete it, atomically. `None` if it is unknown.

    SINGLE-USE IS ENFORCED BY THE DELETE, AND THE DELETE IS PART OF THE READ.
    `GETDEL` is one round trip, so two requests racing the same token cannot both
    succeed — the loser gets `None`. A read-then-delete would leave a window in
    which a token forwarded to two places works twice, which for a
    password-reset credential is the whole property that matters.

    A malformed stored value returns `None` rather than raising — see `_parse`.
    """
    try:
        raw = await get_redis().getdel(_key(token))
    except RedisError as exc:
        logger.error("password_reset.consume_failed", error_class=type(exc).__name__)
        raise ServiceUnavailableError("Unable to complete the reset. Please retry.") from exc

    return _parse(raw)


__all__ = [
    "RESET_TOKEN_MINUTES",
    "RESET_TOKEN_PREFIX",
    "IssuedResetToken",
    "ResetTokenRecord",
    "consume",
    "fingerprint_password_hash",
    "generate",
    "hash_reset_token",
    "peek",
    "store",
]
