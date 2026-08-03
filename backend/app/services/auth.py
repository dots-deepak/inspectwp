"""Authentication service — registration, login, refresh, logout.

PURPOSE
    Implement the flows in docs/04_API/AUTHENTICATION.md §6 to §11. This is
    where the decisions live: what counts as valid, what gets revoked, what is
    audited.

RESPONSIBILITIES
    Orchestrate repositories, hashing, tokens, and the denylist into the
    documented flows. It owns the TRANSACTION BOUNDARY, because §6.4 requires
    registration to be atomic and a partially created account is worse than a
    failed one.

SECURITY CONSIDERATIONS
    * Login is uniform on failure. Unknown email and wrong password produce
      the same code, the same message, and — via `dummy_verify()` — the same
      approximate timing (§7.4).
    * Refresh rotation treats a consumed token as theft (§3.3), revoking the
      whole family rather than just refusing the request.
    * The `sid` claim is what makes session-wide revocation possible in one
      write, since access tokens are not stored and cannot be enumerated.
    * Nothing here logs a password, a token, or a hash. Audit events carry the
      user id, the outcome, and a truncated IP.

BEST PRACTICES
    No HTTP in this layer — it raises domain exceptions and the API maps them
    (DEVELOPMENT_BLUEPRINT.md §9). It does not read request objects or set
    cookies; both are the router's job.

WHY THIS ARCHITECTURE
    Putting the flows in one service rather than in route handlers is what
    lets registration be one transaction, and what keeps reuse detection in a
    single readable place instead of implied by a sequence of repository calls
    in a handler.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.core import denylist
from app.core.logging import get_logger
from app.core.security import dummy_verify, hash_password, needs_rehash, verify_password
from app.core.tokens import (
    GeneratedRefreshToken,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
)
from app.db.utils import transaction
from app.exceptions.auth import (
    AccountInactiveError,
    AccountSuspendedError,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
    SessionExpiredError,
    TokenExpiredError,
    TokenReuseDetectedError,
    TokenRevokedError,
    WeakPasswordError,
)
from app.exceptions.database import ResourceConflictError
from app.models.enums import ClientType, RevocationReason, UserStatus
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.repositories.profile import ProfileRepository
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.user import UserRepository

logger = get_logger(__name__)


@dataclass(slots=True)
class IssuedTokens:
    """Everything a caller needs to build a token response.

    Carries the refresh token's PLAINTEXT, which exists only here and at the
    router that delivers it. It is never returned to the service's own callers
    beyond this object, and never persisted.
    """

    access_token: str
    access_expires_in: int
    refresh_plaintext: str
    refresh_expires_in: int
    session_id: UUID
    user: User


class AuthService:
    """Authentication flows.

    Constructed per request with a session, so it holds no cross-request
    state. That matters for a service handling credentials: a module-level
    cache of user objects would be a cross-tenant leak waiting to happen.
    """

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.users = UserRepository(session)
        self.profiles = ProfileRepository(session)
        self.tokens = RefreshTokenRepository(session)

    # ── Registration ──────────────────────────────────────────────────

    async def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
        policy_violations: list[str],
    ) -> User:
        """Create an account and its profile — §6.

        ONE TRANSACTION, per §6.4. "If any step fails, the whole transaction
        rolls back. A user without a Profile would violate the invariant in
        profiles.md §5 that every user has exactly one profile."

        THE DUPLICATE CHECK IS NOT THE GUARANTEE. Two simultaneous
        registrations for one address can both see "no such user"; the UNIQUE
        index is what actually arbitrates, and the loser's
        `ResourceConflictError` is translated below. The pre-check exists to
        produce the documented `409 email_already_registered` in the ordinary
        case rather than a generic conflict.

        RETURNS NO TOKENS — §6.3, and a deliberate divergence from the Step 5
        brief. Keeping session creation in exactly one place (login) means
        refresh-token issuance, cookie handling, and audit logging are written
        once.
        """
        if policy_violations:
            raise WeakPasswordError(details={"violations": policy_violations})

        normalized_email = email.strip().lower()

        if await self.users.email_exists(normalized_email):
            # §6.5's considered disclosure. Note this IS an existence oracle,
            # accepted because registration is unusable without an honest
            # answer and the endpoint is IP rate limited.
            raise EmailAlreadyRegisteredError()

        # Hashing happens BEFORE the transaction opens. Argon2id takes
        # 100-150 ms by design, and holding a database transaction open across
        # it would pin a pooled connection for the duration — turning a
        # registration burst into pool exhaustion.
        password_hash = hash_password(password)

        try:
            async with transaction(self.session):
                user = await self.users.create(
                    email=normalized_email,
                    display_name=display_name,
                    password_hash=password_hash,
                    status=UserStatus.PENDING_VERIFICATION,
                )
                # §6.4 creates the profile in the same transaction. Defaults
                # come from the model, per profiles.md §11.
                await self.profiles.create(user_id=user.id, display_name=display_name)
        except ResourceConflictError as exc:
            # The race the pre-check cannot close: another transaction
            # committed the same address between the check and the insert.
            raise EmailAlreadyRegisteredError() from exc

        logger.info(
            "auth.registered",
            user_id=str(user.id),
            # The address itself is NOT logged. AUDIT_LOGGING.md treats it as
            # personal data; the user id is the stable identifier for the
            # audit trail and is not personally identifying on its own.
            status=user.status,
        )
        return user

    # ── Login ─────────────────────────────────────────────────────────

    async def login(
        self,
        *,
        email: str,
        password: str,
        client_type: ClientType = ClientType.BROWSER,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> IssuedTokens:
        """Exchange credentials for tokens — §7.

        THE FAILURE PATHS ARE UNIFORM BY CONSTRUCTION. An unknown email runs
        `dummy_verify()` and raises the same error a wrong password raises, so
        neither the response nor the timing distinguishes them (§7.4). Getting
        this wrong turns the login endpoint into a bulk account-existence
        oracle, which is what an attacker validating a harvested address list
        wants most.
        """
        normalized_email = email.strip().lower()
        user = await self.users.get_by_email(normalized_email)

        if user is None:
            # Burn the same ~100 ms a real verification costs. Returning here
            # without it makes the unknown-email path roughly 50x faster, which
            # is measurable without any statistical care at all.
            dummy_verify()
            logger.info("auth.login_failed", reason="unknown_email")
            raise InvalidCredentialsError()

        if not verify_password(password, user.password_hash):
            logger.info("auth.login_failed", user_id=str(user.id), reason="bad_password")
            raise InvalidCredentialsError()

        # Status is checked AFTER password verification, deliberately.
        # Checking first would let an unauthenticated caller learn that an
        # address exists and is suspended, without proving they own it.
        self._assert_account_usable(user)

        # PASSWORD_POLICY.md §5.1 — transparent upgrade. This is the only
        # moment the plaintext exists, so it is the only moment a rehash is
        # possible.
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            logger.info("auth.password_rehashed", user_id=str(user.id))

        async with transaction(self.session):
            await self.users.record_login(user)
            issued = await self._issue_session(
                user=user,
                client_type=client_type,
                user_agent=user_agent,
                ip_address=ip_address,
            )

        logger.info(
            "auth.login_succeeded",
            user_id=str(user.id),
            session_id=str(issued.session_id),
            client_type=client_type,
        )
        return issued

    # ── Refresh ───────────────────────────────────────────────────────

    async def refresh(
        self,
        *,
        presented_token: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> IssuedTokens:
        """Rotate a refresh token — §8.2.

        THE ORDER OF CHECKS IS THE ORDER IN §8.2's FLOWCHART, and it matters:
        `revoked` is checked before `expired`, and both before `consumed`, so
        a token that is both revoked and replayed reports the revocation
        rather than triggering reuse detection on an already-dead family.
        """
        token_hash = hash_refresh_token(presented_token)
        stored = await self.tokens.get_by_hash(token_hash)

        if stored is None:
            # Indistinguishable from a fabricated token, and treated the same.
            raise InvalidTokenError()

        if stored.revoked_at is not None:
            raise TokenRevokedError()

        now = datetime.now(UTC)
        if stored.expires_at <= now:
            raise TokenExpiredError()

        # §8.4's absolute ceiling. Refreshing cannot extend it, so this is a
        # different outcome from an expired token: the client must re-login
        # rather than retry.
        if stored.session_expires_at <= now:
            raise SessionExpiredError()

        if stored.consumed_at is not None:
            return await self._handle_consumed_token(stored, now)

        user = await self.users.get_by_id(stored.user_id)
        if user is None:
            raise InvalidTokenError()
        self._assert_account_usable(user)

        async with transaction(self.session):
            issued = await self._rotate(
                stored=stored,
                user=user,
                user_agent=user_agent,
                ip_address=ip_address,
            )

        return issued

    async def _handle_consumed_token(self, stored: RefreshToken, now: datetime) -> IssuedTokens:
        """A consumed token was presented — grace window, or theft.

        §8.5's GRACE WINDOW EXISTS FOR A REAL PROBLEM, not a theoretical one.
        Two browser tabs refreshing simultaneously both present the same valid
        token; one wins, and the loser presents a token that was consumed
        milliseconds ago. That is indistinguishable from replay by signature
        alone, and treating it as theft logs users out for using the
        application normally.

        So: inside the window, return the successor. Outside it, this is
        §3.3's evidence of theft — revoke the entire family, because the
        legitimate user's current token is also in the attacker's hands.
        """
        within_grace = (now - stored.consumed_at) <= timedelta(
            seconds=self.settings.REFRESH_GRACE_SECONDS
        )

        if within_grace and stored.replaced_by_id is not None:
            successor = await self.tokens.get_by_id(stored.replaced_by_id)
            if successor is not None and successor.revoked_at is None:
                logger.info(
                    "auth.refresh_grace_window",
                    session_id=str(stored.session_id),
                    # Recorded because a HIGH RATE here is a frontend defect —
                    # §8.5 requires the client to serialize refresh calls, and
                    # a spike means it stopped doing so.
                    age_ms=int((now - stored.consumed_at).total_seconds() * 1000),
                )
                # The successor's plaintext is not recoverable — only its hash
                # was stored. So the correct response is to rotate the
                # SUCCESSOR, which yields a fresh pair for the losing tab
                # without treating it as an attack.
                user = await self.users.get_by_id(successor.user_id)
                if user is None:
                    raise InvalidTokenError()
                async with transaction(self.session):
                    return await self._rotate(stored=successor, user=user)

        # Outside the window, or the successor is gone. §8.2: revoke the family,
        # deny-list the access tokens carrying this sid, audit it.
        await self._revoke_family_for_reuse(stored)
        raise TokenReuseDetectedError()

    async def _revoke_family_for_reuse(self, stored: RefreshToken) -> None:
        """Revoke a session family after reuse detection — §8.2."""
        async with transaction(self.session):
            revoked = await self.tokens.revoke_session_family(
                stored.session_id, RevocationReason.REUSE_DETECTED
            )

        # Deny-list the sid so outstanding ACCESS tokens stop working too.
        # Without this the attacker keeps a working access token for up to its
        # remaining lifetime, which is exactly the window revocation exists to
        # close.
        await denylist.revoke_session(
            stored.session_id,
            datetime.now(UTC) + timedelta(minutes=self.settings.ACCESS_TOKEN_MINUTES),
        )

        # WARNING, not INFO. §8.2 calls for notifying the account owner by
        # email; that notification is queued by the notification layer, which
        # does not exist yet. Logging at WARNING means the event is visible to
        # monitoring in the meantime rather than silently absent.
        logger.warning(
            "auth.token_reuse_detected",
            user_id=str(stored.user_id),
            session_id=str(stored.session_id),
            tokens_revoked=revoked,
            action_required="notify account owner by email (§8.2)",
        )

    # ── Logout ────────────────────────────────────────────────────────

    async def logout(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        jti: UUID,
        access_expires_at: datetime,
    ) -> None:
        """Revoke the current session — §11.1.

        IDEMPOTENT, as §11.1 requires: "calling it without a valid session
        still returns 204". Revoking an already-revoked session is a no-op
        rather than an error, because a client retrying a logout after a
        network failure must not be told it failed.

        BOTH HALVES ARE NEEDED. Revoking the refresh token stops new access
        tokens being minted; deny-listing stops the access token the caller is
        holding right now. Doing only the first leaves a working credential for
        up to fifteen minutes — the window a user closing a shared browser
        assumes is already shut.
        """
        async with transaction(self.session):
            await self.tokens.revoke_session_family(session_id, RevocationReason.LOGOUT)

        await denylist.revoke_token(jti, access_expires_at)
        await denylist.revoke_session(session_id, access_expires_at)

        logger.info("auth.logout", user_id=str(user_id), session_id=str(session_id))

    async def logout_all(self, *, user_id: UUID, access_expires_at: datetime) -> int:
        """Revoke every session for a user — §11.2.

        Returns the number of refresh tokens revoked.

        NOTE THE INCOMPLETENESS, stated rather than hidden: access tokens for
        OTHER sessions are not deny-listed here, because their `sid` values are
        not knowable from this request. Each session's refresh token is dead,
        so no session can renew — but an access token already issued to another
        device stays valid for up to its remaining lifetime.

        Closing that gap needs a per-user revocation epoch checked during
        verification. It is not in §11.2's contract, so it is recorded here as
        a known bound rather than implemented speculatively.
        """
        async with transaction(self.session):
            count = await self.tokens.revoke_all_for_user(user_id, RevocationReason.LOGOUT_ALL)
        logger.info("auth.logout_all", user_id=str(user_id), sessions_revoked=count)
        return count

    # ── Internals ─────────────────────────────────────────────────────

    def _assert_account_usable(self, user: User) -> None:
        """Reject accounts that must not authenticate — §7.4, §4.4 step 7.

        `PENDING_VERIFICATION` IS ALLOWED THROUGH, deliberately. §3.5:
        verification gates scanning, not login, because locking unverified
        users out "produces support tickets rather than security". What they
        cannot do is create a Website or start a Scan — enforced by a separate
        dependency, at the operations that matter.
        """
        if user.deleted_at is not None:
            raise AccountInactiveError()
        if user.status == UserStatus.SUSPENDED:
            raise AccountSuspendedError()
        if user.status == UserStatus.ARCHIVED:
            raise AccountInactiveError()

    async def _issue_session(
        self,
        *,
        user: User,
        client_type: ClientType,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> IssuedTokens:
        """Create a NEW session family — login only.

        A fresh `session_id` and a fresh absolute ceiling. Refresh reuses both
        via `_rotate`, which is what keeps §8.4's ceiling anchored to the
        original login rather than sliding forward on every rotation.
        """
        session_id = uuid4()
        session_expires_at = datetime.now(UTC) + timedelta(days=self.settings.SESSION_ABSOLUTE_DAYS)
        refresh = create_refresh_token(settings=self.settings)

        await self.tokens.create_for_session(
            user_id=user.id,
            session_id=session_id,
            token_hash=refresh.token_hash,
            expires_at=refresh.expires_at,
            session_expires_at=session_expires_at,
            client_type=client_type,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        return self._build_tokens(user=user, session_id=session_id, refresh=refresh)

    async def _rotate(
        self,
        *,
        stored: RefreshToken,
        user: User,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> IssuedTokens:
        """Consume a token and issue its replacement — §8.2.

        The replacement inherits `session_id` and `session_expires_at`
        UNCHANGED. Inheriting the session id keeps the family linkable for
        revocation; inheriting the ceiling is what stops sliding expiry
        extending a session indefinitely (§8.4).
        """
        refresh = create_refresh_token(settings=self.settings)

        replacement = await self.tokens.create_for_session(
            user_id=user.id,
            session_id=stored.session_id,
            token_hash=refresh.token_hash,
            expires_at=refresh.expires_at,
            session_expires_at=stored.session_expires_at,
            client_type=stored.client_type,
            user_agent=user_agent or stored.user_agent,
            ip_address=ip_address or stored.ip_address,
        )
        await self.tokens.mark_consumed(stored, replacement)

        return self._build_tokens(user=user, session_id=stored.session_id, refresh=refresh)

    def _build_tokens(
        self, *, user: User, session_id: UUID, refresh: GeneratedRefreshToken
    ) -> IssuedTokens:
        """Mint the access token and assemble the result."""
        access_token, _jti, access_expires_at = create_access_token(
            user_id=user.id,
            session_id=session_id,
            role=user.role,
            email_verified=user.is_email_verified,
            settings=self.settings,
        )
        now = datetime.now(UTC)
        return IssuedTokens(
            access_token=access_token,
            access_expires_in=int((access_expires_at - now).total_seconds()),
            refresh_plaintext=refresh.plaintext,
            refresh_expires_in=int((refresh.expires_at - now).total_seconds()),
            session_id=session_id,
            user=user,
        )


__all__ = ["AuthService", "IssuedTokens"]
