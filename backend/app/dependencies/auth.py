"""Authentication dependencies — the enforcement points.

PURPOSE
    Turn a Bearer token into an authenticated `User`, and refuse the request
    if anything about it is wrong. Every protected endpoint depends on
    something here.

RESPONSIBILITIES
    Complete the verification sequence in docs/04_API/AUTHENTICATION.md §4.4,
    and provide the role and verification gates from §13's stages 2 and 3.

SECURITY CONSIDERATIONS
    * THE ORDER IN §4.4 IS PRESERVED EXACTLY. Cheap checks reject first, and
      each stage may assume its predecessors passed. Signature before
      denylist means a forged token never costs a Redis round trip — which
      also means an attacker cannot use garbage tokens to load Redis.
    * The denylist check FAILS CLOSED. A Redis outage stops authenticated
      requests rather than silently accepting revoked sessions.
    * The account-active check is re-read from the DATABASE, not taken from
      the token. A user suspended two minutes ago still holds a valid token,
      and §4.4 step 7 exists precisely to stop it working.
    * `auto_error=False` on the bearer scheme so a missing header produces the
      documented `unauthenticated` code rather than FastAPI's default body,
      which does not match the ERROR_HANDLING.md envelope.

BEST PRACTICES
    Dependencies are composed, not copied: `get_current_active_user` builds on
    `get_current_user`, and the role gates build on that. A new endpoint picks
    a level rather than reimplementing a check.

WHY THIS ARCHITECTURE
    §13 requires authorization to run BEFORE any handler executes. Expressing
    it as dependencies means a route either declares its requirement or is
    public — there is no third state where a handler forgot to check, because
    the check is not something a handler does.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import denylist
from app.core.logging import get_logger
from app.core.tokens import AccessTokenClaims, verify_token
from app.db.session import get_session
from app.exceptions.auth import (
    AccountInactiveError,
    AccountSuspendedError,
    AuthenticationError,
    EmailNotVerifiedError,
    InvalidTokenError,
    PermissionDeniedError,
    TokenRevokedError,
)
from app.models.enums import UserRole, UserStatus
from app.models.user import User
from app.repositories.user import UserRepository

logger = get_logger(__name__)

#: `auto_error=False` so a MISSING credential reaches our code rather than
#: FastAPI raising its own 403 with a body that does not match the documented
#: error envelope. §16 specifies `unauthenticated` with a 401; FastAPI's
#: default is a 403 with `{"detail": "Not authenticated"}`.
bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


async def get_token_claims(credentials: CredentialsDep) -> AccessTokenClaims:
    """Verify the token's stateless properties — §4.4 steps 1 to 5.

    Signature, issuer, audience, type, and expiry. No IO, so a malformed or
    forged token is rejected before it can cost a Redis or database round
    trip — which is both a latency property and a small denial-of-service
    control.
    """
    if credentials is None or not credentials.credentials:
        raise AuthenticationError()
    return verify_token(credentials.credentials, expected_type="access")


ClaimsDep = Annotated[AccessTokenClaims, Depends(get_token_claims)]


async def get_current_user(claims: ClaimsDep, session: SessionDep) -> User:
    """Resolve the authenticated user — §4.4 steps 6 and 7.

    TWO CHECKS REMAIN AFTER SIGNATURE VERIFICATION, and both require IO:

    1. DENYLIST. A token can be cryptographically perfect and still revoked —
       the user logged out, reset their password, or a reuse event killed the
       session. Both `jti` and `sid` are checked, because revocation happens
       at both granularities.

    2. USER STILL ACTIVE. Re-read from the database rather than trusted from
       the token. §4.2's principle applied to the account itself: a token
       minted before suspension must not keep working, and the token cannot
       know it was suspended.

    The database read is why §3.1's "no database round trip" claim is about
    AUTHORIZATION rather than authentication — the ownership checks avoid extra
    queries, but establishing the principal costs one.
    """
    # Fails closed: a Redis outage raises rather than returning False.
    if await denylist.is_denylisted(claims.jti, claims.session_id):
        logger.info(
            "auth.token_denylisted",
            user_id=str(claims.user_id),
            session_id=str(claims.session_id),
        )
        raise TokenRevokedError()

    user = await UserRepository(session).get_by_id(claims.user_id)

    if user is None:
        # A valid signature over a user that no longer exists. Either the
        # account was hard-deleted or the signing key is compromised; both mean
        # the token must not authenticate.
        logger.warning("auth.token_user_missing", user_id=str(claims.user_id))
        raise InvalidTokenError()

    if user.deleted_at is not None or user.status == UserStatus.ARCHIVED:
        raise AccountInactiveError()
    if user.status == UserStatus.SUSPENDED:
        raise AccountSuspendedError()

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_active_user(user: CurrentUser) -> User:
    """The authenticated user, confirmed usable.

    CURRENTLY EQUIVALENT TO `get_current_user`, and that is intentional rather
    than an oversight.

    `get_current_user` already rejects archived, deleted, and suspended
    accounts, because §4.4 places those checks in the verification sequence
    itself — a revoked account must not authenticate at all, not merely be
    denied at a later stage.

    This exists as the SEMANTIC name for "a principal permitted to act", so
    endpoints declare intent rather than relying on the other one happening to
    check status. If a future state is added that authenticates but may not
    act — a payment hold, a pending deletion grace period — it is enforced
    here, and every endpoint using this dependency inherits it without
    changing a line.
    """
    return user


ActiveUser = Annotated[User, Depends(get_current_active_user)]


async def get_verified_user(user: ActiveUser) -> User:
    """Require a verified email — §13 stage 3, §10.3.

    GATES SCANNING, NOT LOGIN. §3.5: an unverified user may log in, see the
    dashboard, manage their profile, and create a Project. What they may not
    do is create a Website, start a Scan, or generate a Report — the
    operations that generate outbound traffic to a third party's server, which
    is why proving control of an address matters before they are permitted.

    Not used by any Step 5 endpoint; it exists so Steps 7 and 8 attach it
    rather than re-deriving the rule.
    """
    if not user.is_email_verified:
        raise EmailNotVerifiedError()
    return user


VerifiedUser = Annotated[User, Depends(get_verified_user)]


def require_role(*allowed: UserRole):
    """Build a dependency enforcing a role allow-list — §13 stage 2.

        @router.get("/admin/users", dependencies=[Depends(require_role(UserRole.ADMINISTRATOR))])

    AN ALLOW-LIST, NOT A HIERARCHY. Roles are deliberately not ordered, even
    though `administrator > premium > free` looks natural. §13.1 is explicit
    that "Administrators do not bypass ownership resolution for tenant data" —
    an ordering invites `role >= X` comparisons, and the first place someone
    writes that, an administrator silently gains access to customer findings
    that §13.1 reserves for a Phase 3 support-access flow.

    Listing the permitted roles makes each grant a deliberate, reviewable act.
    """
    allowed_set = frozenset(allowed)

    async def _dependency(user: ActiveUser) -> User:
        if user.role not in allowed_set:
            # Logged because a legitimate user hitting a role wall repeatedly
            # is a UI defect — §12.1 expects the frontend to hide controls the
            # role cannot use — while a spike from one principal is probing.
            logger.info(
                "auth.permission_denied",
                user_id=str(user.id),
                role=user.role,
                required=sorted(allowed_set),
            )
            raise PermissionDeniedError()
        return user

    return _dependency


async def get_current_admin(
    user: Annotated[User, Depends(require_role(UserRole.ADMINISTRATOR))],
) -> User:
    """Administrator-only dependency — §12.2.

    THE PLACEHOLDER STEP 5 ASKS FOR, wired to the real role check rather than
    stubbed. There are no administrator endpoints yet; §12.2 namespaces them
    under `/api/v1/admin/*` so that "authorization can be asserted by a single
    router-level dependency, and so a missing check is visible in review rather
    than hidden in a handler".

    Providing it now means the first admin route attaches it instead of
    inventing its own check under time pressure.
    """
    return user


AdminUser = Annotated[User, Depends(get_current_admin)]


def client_ip(request: Request) -> str | None:
    """Best-effort client IP for session records. Returns None if unparseable.

    ONLY TRUSTS `X-Forwarded-For` WHEN A PROXY IS CONFIGURED. The header is
    client-supplied and trivially forged, so honouring it unconditionally lets
    anyone write whatever address they like into their own session record —
    and into the audit trail built to identify them.

    Settings validation already refuses to start in staging or production with
    an empty `TRUSTED_PROXIES` (API_SECURITY.md §12.4), so the unset case here
    is local development, where the direct peer address is correct anyway.

    THE VALUE IS VALIDATED BEFORE IT IS RETURNED, and that is not cosmetic.
    It flows into `refresh_tokens.ip_address`, which is a PostgreSQL `INET`
    column — so a value that is not an IP address raises:

        psycopg.errors.InvalidTextRepresentation (SQLSTATE 22P02)

    and the login request becomes a 500. Since `X-Forwarded-For` is
    attacker-influenced, that is a trivially reachable denial of the login
    endpoint: send one junk header and the request fails after the password
    was already verified.

    Returning None on a malformed value degrades gracefully — the session
    record simply has no IP, which costs a line in the session-management view
    and breaks nothing.

    The full-precision value is stored for the ACCOUNT OWNER to see in session
    management (§11.3); PRIVACY.md governs truncation in application LOGS,
    which is a separate concern handled by the logging middleware.
    """
    import ipaddress

    from app.config.settings import get_settings

    candidate: str | None = None
    settings = get_settings()

    if settings.TRUSTED_PROXIES:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # Left-most entry is the original client; the rest are proxies.
            candidate = forwarded.split(",")[0].strip()

    if candidate is None:
        candidate = request.client.host if request.client else None

    if not candidate:
        return None

    try:
        # Normalises as a side effect, so an IPv6 address is stored in one
        # canonical form rather than several equivalent spellings.
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        # Not an IP address. Common in tests (`testserver`) and reachable in
        # production via a forged or mis-set header.
        logger.debug("auth.client_ip_unparseable")
        return None


def user_agent(request: Request) -> str | None:
    """User agent for session display — §11.3. Bounded at 512 characters."""
    value = request.headers.get("user-agent")
    return value[:512] if value else None


__all__ = [
    "ActiveUser",
    "AdminUser",
    "ClaimsDep",
    "CurrentUser",
    "SessionDep",
    "VerifiedUser",
    "bearer_scheme",
    "client_ip",
    "get_current_active_user",
    "get_current_admin",
    "get_current_user",
    "get_token_claims",
    "get_verified_user",
    "require_role",
    "user_agent",
]
