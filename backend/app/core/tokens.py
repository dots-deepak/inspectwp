"""Token creation and verification.

PURPOSE
    Mint and verify the two credentials in docs/04_API/AUTHENTICATION.md §4:
    a signed JWT access token, and an opaque random refresh token.

RESPONSIBILITIES
    Pure token mechanics — encode, decode, validate claims, generate and hash
    opaque values. It performs NO database or Redis access, so it can be
    tested without either, and every stateful decision (is this jti
    denylisted? is this refresh token consumed?) belongs to callers.

SECURITY CONSIDERATIONS
    * THE TWO TOKEN TYPES ARE DELIBERATELY DIFFERENT MECHANISMS. §3.1: access
      tokens are self-contained so verification costs no round trip; refresh
      tokens are opaque and stored server-side so they can be REVOKED. A JWT
      cannot be revoked, which is the whole reason refresh tokens are not one.
    * `typ` is validated on every decode. Without it a refresh token could be
      replayed as an access token — §4.1 lists the claim for exactly this.
    * `iss` and `aud` are validated, not merely present. PyJWT only checks
      them when explicitly asked, and a token accepted from another issuer is
      a token minted by someone else.
    * The algorithm is PINNED to a single-element allow-list. Passing the
      token's own `alg` back to the verifier is the classic algorithm-confusion
      bug, where `alg: none` turns signature verification into a no-op.
    * Refresh tokens are compared by SHA-256 hash using `compare_digest`, so
      lookup is neither a plaintext comparison nor timing-variable.

BEST PRACTICES
    Every failure raises a typed error carrying the documented error code from
    §16, so the API layer maps `token_expired` to a silent refresh and
    `invalid_token` to a login redirect without re-deriving the distinction.

WHY THIS ARCHITECTURE
    Splitting mechanics from state keeps the security-critical parsing in one
    small, dependency-free module. The alternative — verification that also
    reads Redis and the database — cannot be unit-tested and tends to grow
    branches where a failure returns None instead of raising.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.config.settings import Settings, get_settings
from app.exceptions.auth import InvalidTokenError as AppInvalidTokenError
from app.exceptions.auth import TokenExpiredError

#: HS256 — §4.1. Phase 3 SSO introduces RS256 with a published JWKS; the `kid`
#: header exists now so that migration is additive rather than breaking.
ALGORITHM = "HS256"

#: Prefix on the opaque refresh token, matching the §4.3 example. Purely a
#: debugging aid: it makes a leaked credential recognisable in a log or a
#: support ticket, so it can be revoked rather than puzzled over.
REFRESH_TOKEN_PREFIX = "rt_"

#: 256 bits — §4.3. At this size, guessing is not a threat model, which is why
#: the server-side hash can be a fast SHA-256 rather than a slow KDF.
REFRESH_TOKEN_BYTES = 32

TokenType = Literal["access", "refresh"]


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Decoded, validated access token claims — §4.1.

    A typed object rather than a raw dict so a typo in a claim name is an
    AttributeError at the call site instead of a silent `None` that a
    permission check then treats as absent.
    """

    user_id: UUID
    session_id: UUID
    jti: UUID
    role: str
    email_verified: bool
    issued_at: datetime
    expires_at: datetime

    @property
    def sub(self) -> str:
        return str(self.user_id)


@dataclass(frozen=True, slots=True)
class GeneratedRefreshToken:
    """A newly minted refresh token.

    Carries BOTH the plaintext and its hash, because they go to different
    places and exactly once each: the plaintext to the client and never to
    disk, the hash to the database and never to the client. Returning them
    together makes that pairing explicit at the one point where both exist.
    """

    plaintext: str
    token_hash: str
    expires_at: datetime


# ── Access tokens ─────────────────────────────────────────────────────


def create_access_token(
    *,
    user_id: UUID,
    session_id: UUID,
    role: str,
    email_verified: bool,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, UUID, datetime]:
    """Mint a signed access token. Returns `(token, jti, expires_at)`.

    The `jti` is returned rather than only embedded because the caller needs
    it to denylist this specific token on logout (§11.1), and re-decoding the
    token just to read back an identifier we generated is wasteful.

    CLAIMS ARE EXACTLY THOSE IN §4.1 — no more. §4.2 is explicit that the
    token carries no project list, no website list, and no permission set:
    "A token minted before a Project was archived must not keep granting
    access to it." Every ownership check re-reads current state.

    `role` and `email_verified` ARE cached in the token, and the distinction
    is deliberate: both are single scalars whose staleness is bounded by the
    15-minute lifetime, whereas a resource list would go stale the moment any
    resource changed.
    """
    settings = settings or get_settings()
    now = datetime.now(UTC)
    lifetime = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_MINUTES)
    expires_at = now + lifetime
    jti = uuid4()

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(jti),
        "typ": "access",
        "role": role,
        "email_verified": email_verified,
        "sid": str(session_id),
    }

    token = jwt.encode(
        payload,
        _signing_key(settings),
        algorithm=ALGORITHM,
        # Identifies the signing key so keys can be rotated without
        # invalidating outstanding tokens (§4.1).
        headers={"kid": settings.JWT_ACTIVE_KID},
    )
    return token, jti, expires_at


def decode_token(
    token: str, *, settings: Settings | None = None, verify_exp: bool = True
) -> dict[str, Any]:
    """Decode and verify a JWT, returning its raw claims.

    THE VALIDATION SET IS EXPLICIT, not defaulted. PyJWT verifies `exp` by
    default but does NOT verify `iss` or `aud` unless they are passed, so
    omitting them silently accepts a token minted for a different audience —
    a failure that looks like working code.

    `algorithms` is a single-element allow-list. Deriving the algorithm from
    the token's own header is the algorithm-confusion vulnerability class: a
    token claiming `alg: none`, or an HMAC token verified against a public key
    as if it were the shared secret.

    `verify_exp=False` exists ONLY for logout, which must be able to read the
    `jti` and `sid` of an already-expired token in order to denylist it — and
    logout is documented as idempotent (§11.1).
    """
    settings = settings or get_settings()
    try:
        return jwt.decode(
            token,
            _signing_key(settings),
            algorithms=[ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            options={
                "verify_signature": True,
                "verify_exp": verify_exp,
                "verify_iss": True,
                "verify_aud": True,
                "require": ["sub", "exp", "iat", "jti", "typ", "sid"],
            },
        )
    except ExpiredSignatureError as exc:
        # DISTINCT FROM invalid_token ON PURPOSE — §16: it tells the client to
        # refresh silently rather than redirect to the login screen. Collapsing
        # the two would log every user out every fifteen minutes.
        raise TokenExpiredError() from exc
    except InvalidTokenError as exc:
        # Every other failure — bad signature, wrong issuer, wrong audience,
        # missing required claim, malformed structure — collapses to one code.
        # The client can do exactly one thing about any of them, and naming
        # which check failed tells a prober how to iterate.
        raise AppInvalidTokenError() from exc


def verify_token(
    token: str,
    *,
    expected_type: TokenType = "access",
    settings: Settings | None = None,
) -> AccessTokenClaims:
    """Decode, verify, and return typed claims — §4.4 steps 1 to 5.

    THE REMAINING STEPS ARE NOT DONE HERE. §4.4 continues with the Redis
    denylist check and the account-active check; both require IO and belong to
    `app/dependencies/auth.py`. This function covers exactly the stateless
    portion, which is what makes it unit-testable without a database.

    `expected_type` enforces the `typ` claim. Without it a refresh token —
    longer-lived and held in a cookie — could be presented as an access token,
    which would defeat the short access-token lifetime that §3.2 relies on.
    """
    claims = decode_token(token, settings=settings)

    if claims.get("typ") != expected_type:
        raise AppInvalidTokenError(details={"reason": "wrong_token_type"})

    try:
        return AccessTokenClaims(
            user_id=UUID(claims["sub"]),
            session_id=UUID(claims["sid"]),
            jti=UUID(claims["jti"]),
            role=str(claims["role"]),
            email_verified=bool(claims.get("email_verified", False)),
            issued_at=datetime.fromtimestamp(claims["iat"], tz=UTC),
            expires_at=datetime.fromtimestamp(claims["exp"], tz=UTC),
        )
    except (KeyError, ValueError, TypeError) as exc:
        # A structurally valid, correctly signed token whose claims are the
        # wrong shape. Only reachable if something else signed with our key, so
        # it is worth failing closed rather than tolerating a partial claim set.
        raise AppInvalidTokenError(details={"reason": "malformed_claims"}) from exc


# ── Refresh tokens ────────────────────────────────────────────────────


def create_refresh_token(*, settings: Settings | None = None) -> GeneratedRefreshToken:
    """Generate an opaque refresh token and its stored hash.

    NOT A JWT, AND THAT IS THE POINT. §4.3 specifies "an opaque,
    cryptographically random 256-bit value". A JWT is valid until it expires
    and cannot be withdrawn, which would make logout advisory and "log out
    everywhere" impossible — the exact capability §3.1 says revocation exists
    to provide.

    `secrets.token_urlsafe` draws from the OS CSPRNG. `random` would be
    catastrophic here: its output is predictable from observed values, so one
    leaked token would expose every token issued around it.

    Only the HASH is returned for storage. §4.3: "A database disclosure
    therefore does not yield usable refresh tokens."
    """
    settings = settings or get_settings()
    raw = secrets.token_urlsafe(REFRESH_TOKEN_BYTES)
    plaintext = f"{REFRESH_TOKEN_PREFIX}{raw}"
    expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_DAYS)
    return GeneratedRefreshToken(
        plaintext=plaintext,
        token_hash=hash_refresh_token(plaintext),
        expires_at=expires_at,
    )


def hash_refresh_token(token: str) -> str:
    """SHA-256 of a refresh token, hex-encoded.

    FAST BY DESIGN, unlike password hashing, and the difference is not an
    inconsistency. A password is low-entropy and human-chosen, so a stolen
    hash must be made expensive to attack. A refresh token is 256 bits of
    CSPRNG output: brute force is infeasible whatever the hash costs, so a
    slow KDF would add latency to every refresh and buy nothing.

    No salt, for the same reason a lookup needs to be possible: the server
    receives the plaintext and must find the matching row, which a per-row
    salt would prevent without scanning every token.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def refresh_tokens_equal(presented: str, stored_hash: str) -> bool:
    """Constant-time comparison of a presented token against a stored hash.

    `hmac.compare_digest` rather than `==`. Python's string equality
    short-circuits on the first differing byte, so its timing reveals how many
    leading characters matched — enough, over many requests, to reconstruct a
    valid token one character at a time.

    The practical exposure here is small, because lookup is by indexed hash
    rather than by scanning. This exists for the paths that compare a candidate
    directly, so the safe primitive is the one available to reach for.
    """
    return hmac.compare_digest(hash_refresh_token(presented), stored_hash)


def _signing_key(settings: Settings) -> str:
    """Return the JWT signing secret.

    SEPARATE FROM `SECRET_KEY`, enforced at startup. ENCRYPTION.md §8.2: no
    key serves two purposes, or rotating one function's key breaks the other.
    Settings validation rejects a configuration where they match, and rejects
    startup entirely when this one is absent — so the `None` branch here is
    defence in depth rather than a live path.
    """
    if settings.JWT_SECRET_KEY is None:  # pragma: no cover - startup rejects this
        raise AppInvalidTokenError("JWT signing key is not configured.")
    return settings.JWT_SECRET_KEY.get_secret_value()


__all__ = [
    "ALGORITHM",
    "REFRESH_TOKEN_BYTES",
    "REFRESH_TOKEN_PREFIX",
    "AccessTokenClaims",
    "GeneratedRefreshToken",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "hash_refresh_token",
    "refresh_tokens_equal",
    "verify_token",
]
