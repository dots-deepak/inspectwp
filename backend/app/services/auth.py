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

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.core import denylist, login_attempts, rate_limit, reset_tokens
from app.core.logging import get_logger
from app.core.password_policy import validate_password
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
    TooManyAttemptsError,
    WeakPasswordError,
)
from app.exceptions.base import NotFoundError, ValidationFailedError
from app.exceptions.database import ResourceConflictError
from app.models.enums import ClientType, RevocationReason, UserStatus
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.repositories.profile import ProfileRepository
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.user import UserRepository
from app.schemas.session import SessionSummary
from app.services import email as email_content
from app.workers.tasks import email as email_tasks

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

        # `RATE_LIMITING.md` §6.3 — CHECKED BEFORE THE PASSWORD IS VERIFIED, so a
        # locked account spends no Argon2id time. Verifying first would make lockout
        # a CPU-exhaustion lever rather than a defence against guessing.
        #
        # The check runs for UNKNOWN ADDRESSES TOO. An address that is not registered
        # never accumulates failures, so it is never locked — but taking the branch
        # unconditionally keeps the timing of the two paths the same, which is the
        # property §7.4 spends `dummy_verify()` to preserve.
        lockout = await login_attempts.is_locked(normalized_email)
        if lockout.locked:
            logger.warning("auth.login_locked_out", retry_after=lockout.retry_after)
            raise TooManyAttemptsError(
                message=(
                    "Too many failed sign-in attempts. Try again in "
                    f"{max(1, round(lockout.retry_after / 60))} minutes."
                ),
                details={
                    "locked_until": (
                        lockout.locked_until.isoformat() if lockout.locked_until else None
                    )
                },
                retry_after=lockout.retry_after,
            )

        user = await self.users.get_by_email(normalized_email)

        if user is None:
            # Burn the same ~100 ms a real verification costs. Returning here
            # without it makes the unknown-email path roughly 50x faster, which
            # is measurable without any statistical care at all.
            dummy_verify()
            logger.info("auth.login_failed", reason="unknown_email")
            # COUNTED EVEN THOUGH THE ADDRESS DOES NOT EXIST. §6.2 requires the
            # progressive delay to apply "identically whether or not the email is
            # registered", and a counter that only advanced for real accounts would
            # make the delay itself an existence oracle.
            await self._record_login_failure(normalized_email)
            raise InvalidCredentialsError()

        if not verify_password(password, user.password_hash):
            logger.info("auth.login_failed", user_id=str(user.id), reason="bad_password")
            await self._record_login_failure(normalized_email)
            raise InvalidCredentialsError()

        # §6.4 — "A successful login clears the per-email failure counters
        # immediately. A legitimate user who mistyped a password four times is not
        # penalized once they succeed."
        await login_attempts.clear(normalized_email)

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

    # ── Session management — AUTHENTICATION.md §11.3–§11.4 ────────────

    async def list_sessions(
        self, *, user_id: UUID, current_session_id: UUID
    ) -> list[SessionSummary]:
        """Every active session for a user — §11.3.

        ONE ENTRY PER SESSION, NOT PER TOKEN. `refresh_tokens` holds a row per
        ROTATION, so a session that has refreshed fifty times has fifty rows sharing
        a `session_id`. The user has one session on one laptop, and telling them they
        have fifty would be both alarming and false.

        `created_at` IS THE FAMILY'S ORIGIN, NOT THE LATEST ROTATION. "When did this
        device sign in" means the login; the newest row's `issued_at` is the last
        refresh, which for an active session is minutes ago and answers nothing.
        `expires_at` uses `session_expires_at` for the same reason — it is anchored
        to the original login by `_issue_session`, so it is the ceiling the user
        actually faces rather than the next rotation deadline.
        """
        rows = await self.tokens.list_active_sessions(user_id)

        newest: dict[UUID, RefreshToken] = {}
        origin: dict[UUID, datetime] = {}
        for row in rows:
            # `list_active_sessions` orders newest first, so the first row seen for a
            # family is the one carrying its current state.
            if row.session_id not in newest:
                newest[row.session_id] = row
            earliest = origin.get(row.session_id)
            if earliest is None or row.issued_at < earliest:
                origin[row.session_id] = row.issued_at

        return [
            SessionSummary(
                session_id=session_id,
                client_type=str(row.client_type),
                user_agent=row.user_agent,
                # §11.3 — the full address, for the owner only, truncated in logs.
                # `INET` renders as an object, so it is stringified here.
                ip_address=str(row.ip_address) if row.ip_address is not None else None,
                created_at=origin[session_id],
                last_used_at=row.last_used_at,
                expires_at=row.session_expires_at,
                is_current=session_id == current_session_id,
            )
            for session_id, row in newest.items()
        ]

    async def revoke_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        current_session_id: UUID,
        access_expires_at: datetime,
    ) -> None:
        """Revoke one session — §11.4.

        A SESSION THAT IS NOT THE CALLER'S IS A 404, NOT A 403. §11.4 defers to
        `API_GUIDELINES.md` §13.4's enumeration rule: a 403 confirms the identifier
        belongs to somebody, which turns this route into a way to test whether a
        session id is real.

        THE REVOKED SESSION'S ACCESS TOKEN IS DENY-LISTED TOO, WHICHEVER SESSION IT
        IS. Revoking the refresh family alone only stops the device RENEWING; a
        token already in its hands keeps working for up to its remaining lifetime.
        `logout_all` documents that as a known bound because it cannot know the other
        sessions' `sid` values — but this route is GIVEN one in the path, and
        deny-listing is keyed by `sid`.

        That distinction matters because of what this endpoint is for. A user
        revoking a session is signing out a device they no longer trust — a lost
        laptop, an unfamiliar entry in the list. "Signed out in up to fifteen
        minutes" is not what the button appears to promise, and the promise is
        cheap to keep.

        `access_expires_at` bounds the deny-list entry: no access token can outlive
        the caller's own expiry window, so there is nothing to remember after it.

        REVOKING YOUR OWN SESSION IS ALLOWED. §11.4 does not exclude it, and a user
        who wants this device signed out should not have to find a different button.
        """
        active = await self.tokens.list_active_sessions(user_id)
        if not any(row.session_id == session_id for row in active):
            raise NotFoundError(message="No such session.")

        async with transaction(self.session):
            await self.tokens.revoke_session_family(session_id, RevocationReason.SESSION_REVOKED)

        await denylist.revoke_session(session_id, access_expires_at)

        logger.info(
            "auth.session_revoked",
            user_id=str(user_id),
            session_id=str(session_id),
            was_current=session_id == current_session_id,
        )

    # ── Password change — users.md §7 ─────────────────────────────────

    async def change_password(
        self,
        *,
        user_id: UUID,
        current_session_id: UUID,
        current_password: str,
        new_password: str,
        revoke_other_sessions: bool,
        client_type: ClientType,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[IssuedTokens, int]:
        """Change the password and reissue the current session — §7.

        Returns `(tokens, sessions_revoked)`.

        THE CURRENT PASSWORD IS REQUIRED THOUGH THE CALLER IS ALREADY AUTHENTICATED.
        §7.3: "An access token proves possession of a session; it does not prove
        knowledge of the password. Without this requirement, a fifteen-minute token
        stolen from a browser could be escalated into permanent account takeover."

        THE CURRENT SESSION IS REVOKED AND IMMEDIATELY REISSUED, NOT SPARED.
        Sparing it would leave a refresh token issued BEFORE the credential changed
        alive afterwards. Revoking everything and minting a fresh session means no
        token predating the change survives, and the user still keeps the tab they
        are in. §7.3 frames the second half as avoiding "the most common support
        complaint about this flow"; the first half is why this ordering is the only
        correct one.

        `sessions_revoked` COUNTS OTHER DEVICES, NOT TOKEN ROWS. §7.2's example shows
        it beside a response that plainly keeps the caller signed in, so the caller's
        own session is excluded — and it is a count of `session_id`s rather than of
        revoked rows, because a device that has refreshed forty times is one device.
        """
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError(message="Account not found.")
        self._assert_account_usable(user)

        if not verify_password(current_password, user.password_hash):
            # §7.4's `invalid_credentials`. The same error login raises, so an
            # authenticated caller learns only that the password was wrong.
            logger.warning("auth.password_change_rejected", user_id=str(user_id))
            raise InvalidCredentialsError()

        # §7.3 — "The new password is rejected if it matches the current one, with
        # field code `weak_password` and `constraint.rule` set to `reuse`." Returning
        # 200 here would tell a user whose password was compromised that they had
        # just secured the account.
        #
        # A DIVERGENCE FROM `register`, WHICH RAISES `WeakPasswordError`: §7.4 gives
        # this endpoint `validation_failed` at the top level with `weak_password` as
        # the FIELD code, so the frontend can bind the message to the input. Followed
        # as documented rather than made consistent with the other endpoint.
        if verify_password(new_password, user.password_hash):
            raise ValidationFailedError(
                message="The request contains 1 invalid field.",
                details={
                    "fields": [
                        {
                            "field": "new_password",
                            "code": "weak_password",
                            "message": "The new password must differ from the current one.",
                            "constraint": {"rule": "reuse"},
                        }
                    ]
                },
            )

        violations = validate_password(
            new_password, email=user.email, display_name=user.display_name
        )
        if violations:
            raise ValidationFailedError(
                message=f"The request contains {len(violations)} invalid fields.",
                details={
                    "fields": [
                        {
                            "field": "new_password",
                            # `weak_password` at the field level and the specific
                            # rule underneath, matching the shape the reuse check
                            # above already produces. `PolicyViolation` carries
                            # `rule` and `message` — it has no `code`, and reading
                            # one was an AttributeError waiting for the first user
                            # to trip a policy rule rather than a length bound.
                            "code": "weak_password",
                            "message": violation.message,
                            "constraint": {"rule": violation.rule},
                        }
                        for violation in violations
                    ]
                },
            )

        # Counted BEFORE anything is revoked — afterwards there is nothing left to
        # count, and counting revoked rows would report forty for one laptop.
        other_sessions = {
            row.session_id
            for row in await self.tokens.list_active_sessions(user_id)
            if row.session_id != current_session_id
        }

        async with transaction(self.session):
            user.password_hash = hash_password(new_password)
            if revoke_other_sessions:
                await self.tokens.revoke_all_for_user(user_id, RevocationReason.PASSWORD_CHANGED)
                sessions_revoked = len(other_sessions)
            else:
                # Still revoke the caller's own family: it predates the new
                # credential, and it is replaced immediately below.
                await self.tokens.revoke_session_family(
                    current_session_id, RevocationReason.PASSWORD_CHANGED
                )
                sessions_revoked = 0
            await self.session.flush()

        tokens = await self._issue_session(
            user=user,
            client_type=client_type,
            user_agent=user_agent,
            ip_address=ip_address,
        )

        # ── Deny-list every access token that predates the change ──────
        #
        # REVOKING THE REFRESH FAMILY IS NOT ENOUGH, AND THIS IS THE ONE FLOW WHERE
        # THAT MATTERS MOST. A revoked refresh token stops a device RENEWING, but an
        # access token already in its hands stays valid for its remaining lifetime.
        # `logout_all` documents that gap as a known bound because it cannot know the
        # other sessions' `sid` values.
        #
        # Here they ARE known — `other_sessions` was collected above — so the gap is
        # closed rather than inherited. §7.3's premise is that "the usual reason to
        # change a password is suspected compromise": leaving an attacker's stolen
        # token working for fifteen minutes after the user takes the one action they
        # know to take would make this endpoint feel protective without being so.
        deny_until = datetime.now(UTC) + timedelta(minutes=self.settings.ACCESS_TOKEN_MINUTES)

        # The caller's own token predates the change too. Its `jti` is not knowable
        # here, so the SESSION is deny-listed — sufficient, because the replacement
        # session issued above carries a new `sid`.
        await denylist.revoke_session(current_session_id, deny_until)

        if revoke_other_sessions:
            for revoked_session_id in other_sessions:
                await denylist.revoke_session(revoked_session_id, deny_until)

        logger.info(
            "auth.password_changed",
            user_id=str(user_id),
            sessions_revoked=sessions_revoked,
            revoked_others=revoke_other_sessions,
        )
        # §7.3 — a confirmation carrying "the timestamp and source IP, so an
        # unauthorized change is visible to the owner". THIS MESSAGE IS A DETECTION
        # CONTROL, not a courtesy: it is the only signal a user gets that somebody
        # else changed their credentials.
        email_tasks.queue(
            email_content.password_changed(
                to=user.email,
                changed_at=datetime.now(UTC),
                ip_address=ip_address,
            ),
        )
        return tokens, sessions_revoked

    # ── Password reset — AUTHENTICATION.md §9 ─────────────────────────

    async def request_password_reset(self, *, email: str, ip_address: str | None = None) -> None:
        """§9.1 — issue a reset token for an address, if it belongs to anybody.

        RETURNS `None` IN EVERY CASE, AND THAT IS THE CONTRACT. §9.1: "Response is
        always the same, regardless of whether the address exists." Returning a
        boolean would put the decision in the route, and a route holding "did this
        account exist" is one refactor away from leaking it — a different status
        code, a log line, an early return with different timing.

        THE UNKNOWN-ADDRESS PATH DOES THE SAME WORK. A caller who can measure
        response time can otherwise distinguish the two: the real path hashes
        nothing but does two round trips, so the miss path performs the same lookup
        and returns. This is weaker than login's `dummy_verify` because there is no
        password to verify here — the remaining signal is a Redis write, which is
        sub-millisecond against an email lookup that dominates it.

        THE EMAIL IS NOT SENT, BECAUSE EMAIL DELIVERY IS NOT BUILT. The token is
        issued, stored and logged with its link. That is a deliberate, temporary
        arrangement and it is marked as such in the log: an operator can complete a
        reset for a user who asks, and the moment a mailer exists, one call replaces
        one log line. Recorded in `ROADMAP.md`.
        """
        normalized = email.strip().lower()

        # §6.5 — five per hour PER EMAIL ADDRESS, on top of the middleware's
        # per-IP `auth_recovery` bucket. Both are needed: the IP limit stops one
        # host mail-bombing many addresses, this stops many hosts mail-bombing one.
        #
        # IT RETURNS SILENTLY RATHER THAN RAISING 429, which is the part worth
        # reading twice. §6.5: "Both endpoints return `202 Accepted` with a
        # non-disclosing message even when rate limited by email, so the response
        # cannot be used to determine whether an address is registered." A 429 here
        # would confirm that this address had been asked about five times — which is
        # only interesting if it belongs to somebody.
        budget = await rate_limit.check(
            key=f"recovery:{rate_limit.hash_email(normalized)}",
            bucket="auth_recovery",
            authenticated=False,
        )
        if budget is not None and not budget.allowed:
            logger.warning(
                "auth.password_reset_throttled",
                email_hash=rate_limit.hash_email(normalized),
                ip_address=ip_address,
            )
            return

        user = await self.users.get_by_email(normalized)

        if user is None:
            # Logged, because a burst of these against unknown addresses is what a
            # harvested list being validated looks like — and the log is the only
            # place that signal can appear, since the response cannot carry it.
            logger.info("auth.password_reset_requested_unknown", ip_address=ip_address)
            return

        if user.status == UserStatus.SUSPENDED:
            # A suspended account must not be recoverable by its holder — that is
            # what the suspension is. Silent, for the same reason as above.
            logger.warning("auth.password_reset_requested_suspended", user_id=str(user.id))
            return

        issued = reset_tokens.generate()
        await reset_tokens.store(
            issued.plaintext, user_id=user.id, password_hash=user.password_hash
        )

        logger.info(
            "auth.password_reset_requested",
            user_id=str(user.id),
            ip_address=ip_address,
            expires_at=issued.expires_at.isoformat(),
        )
        # §9.1's link, queued rather than sent inline: an SMTP handshake against a
        # sick provider blocks for seconds, and a password reset must not wait on a
        # third party. `queue` never raises — see its docstring.
        email_tasks.queue(
            email_content.password_reset(to=user.email, token=issued.plaintext),
        )

    async def complete_password_reset(
        self, *, token: str, new_password: str, ip_address: str | None = None
    ) -> None:
        """§9.2 — consume the token, set the password, end every session.

        THE TOKEN IS VALIDATED AGAINST, THEN CONSUMED — NOT THE OTHER WAY ROUND,
        AND THE FIRST VERSION HAD IT BACKWARDS.

        Consuming first looked more secure and was not. It meant a user who typed a
        password the policy refuses lost their link and had to go back to their
        inbox, while an attacker holding a stolen token lost nothing at all: an
        attacker CHOOSES the new password and satisfies the policy on the first
        attempt, so retries were never worth anything to them.

        Worse, the behaviour was inconsistent. `new_password` has a length bound on
        the request schema, so a too-short password was rejected before this method
        ran and the token survived; a policy violation reached this method and burned
        it. Two rejections that look identical to a user, with different outcomes.

        So: peek, validate everything, then `consume` as the last gate before the
        write. Single-use is still absolute — `consume` is a `GETDEL`, so of two
        racing requests exactly one proceeds. What changed is that a REJECTED
        request no longer counts as a use.

        THE PASSWORD-HASH BINDING IS CHECKED HERE. §9.2: a token is "bound to the
        user's current password hash — so a token becomes void if the password
        changes by any other route". The concrete case: a user requests a reset,
        then remembers the password and changes it normally. Without this check the
        link in their inbox still works for thirty minutes — and if that inbox is
        what an attacker had, the legitimate change would not have locked them out.

        EVERY SESSION ENDS. §9.3: "A password reset is the standard response to
        suspected compromise, so it must terminate all existing access." Both
        halves are done — refresh families revoked, and every session's `sid`
        deny-listed so access tokens already issued stop working now rather than in
        fifteen minutes.
        """
        record = await reset_tokens.peek(token)
        if record is None:
            raise InvalidTokenError("This reset link is invalid or has already been used.")

        user = await self.users.get_by_id(record.user_id)
        if user is None:
            # The account went away inside the token's lifetime. Same error as an
            # unknown token: the caller learns nothing either way.
            raise InvalidTokenError("This reset link is invalid or has already been used.")

        if (
            reset_tokens.fingerprint_password_hash(user.password_hash)
            != record.password_fingerprint
        ):
            logger.warning("auth.password_reset_stale_token", user_id=str(user.id))
            # Consumed, unlike the rejections below. A stale token is not a user
            # mistake to be forgiven — it is a credential that should already be
            # dead, and leaving it readable serves nobody.
            await reset_tokens.consume(token)
            raise InvalidTokenError(
                "This reset link is no longer valid because the password has since changed."
            )

        violations = validate_password(
            new_password, email=user.email, display_name=user.display_name
        )
        if violations:
            # The token survives — see the docstring. The user fixes the password
            # and submits the same link again.
            raise ValidationFailedError(
                message=f"The request contains {len(violations)} invalid fields.",
                details={
                    "fields": [
                        {
                            "field": "new_password",
                            # `weak_password` at the field level and the specific
                            # rule underneath, matching the shape the reuse check
                            # above already produces. `PolicyViolation` carries
                            # `rule` and `message` — it has no `code`, and reading
                            # one was an AttributeError waiting for the first user
                            # to trip a policy rule rather than a length bound.
                            "code": "weak_password",
                            "message": violation.message,
                            "constraint": {"rule": violation.rule},
                        }
                        for violation in violations
                    ]
                },
            )

        # THE LAST GATE. Everything above can be retried; this cannot. Two requests
        # racing the same token reach here together and exactly one gets a value, so
        # exactly one goes on to change the password.
        if await reset_tokens.consume(token) is None:
            raise InvalidTokenError("This reset link is invalid or has already been used.")

        # Enumerated before revocation, for the same reason as `change_password`:
        # afterwards there is nothing left to deny-list.
        sessions = {row.session_id for row in await self.tokens.list_active_sessions(user.id)}

        async with transaction(self.session):
            user.password_hash = hash_password(new_password)
            await self.tokens.revoke_all_for_user(user.id, RevocationReason.PASSWORD_RESET)
            await self.session.flush()

        deny_until = datetime.now(UTC) + timedelta(minutes=self.settings.ACCESS_TOKEN_MINUTES)
        for session_id in sessions:
            await denylist.revoke_session(session_id, deny_until)

        # §6.4 — "A completed password reset also clears them, because a locked-out
        # user who resets their password has demonstrably proven mailbox control."
        # Without this, a user who locked themselves out and then reset their
        # password would still be unable to sign in with the password they just set.
        await login_attempts.clear(user.email)

        logger.info(
            "auth.password_reset_completed",
            user_id=str(user.id),
            ip_address=ip_address,
            sessions_revoked=len(sessions),
        )
        # §9.3's confirmation. SEPARATE FROM THE CHANGE NOTICE, because the two
        # describe different events to a reader deciding whether to panic: a change
        # was made by someone holding the old password, a reset by someone holding
        # this mailbox.
        email_tasks.queue(
            email_content.password_reset_completed(
                to=user.email,
                completed_at=datetime.now(UTC),
                ip_address=ip_address,
            ),
        )

    async def _record_login_failure(self, email: str) -> None:
        """Count a failure and apply §6.2's progressive delay.

        THE DELAY IS APPLIED HERE, AFTER THE WORK, NOT BEFORE IT — and that ordering
        is the whole point. §6.2: "The delay is applied to the RESPONSE, not the
        credential comparison, so it cannot be used as a timing oracle for account
        existence."

        Delaying before verification would make response time a function of how many
        failures an address has accumulated, and an unregistered address accumulates
        none — so the delay would announce which addresses are real. Sleeping after
        the verification has already happened costs the same wall-clock time for both.
        """
        failures, _daily = await login_attempts.record_failure(email)
        delay = login_attempts.delay_for(failures)
        if delay:
            logger.info("auth.login_delay_applied", failures=failures, delay_seconds=delay)
            await asyncio.sleep(delay)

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
