"""`/api/v1/auth` endpoints.

PURPOSE
    Expose the flows in docs/04_API/AUTHENTICATION.md §6 to §11 over HTTP.

RESPONSIBILITIES
    Translate HTTP into service calls and back: read the body, read the cookie,
    set the cookie, choose the status code. NO business logic — every decision
    belongs to `services/auth.py`.

SECURITY CONSIDERATIONS
    * `Cache-Control: no-store` on every token-bearing response (§7.2). Without
      it an intermediate cache or the browser's back-forward cache can retain a
      credential, and a shared machine hands it to the next person.
    * The refresh cookie is `HttpOnly`, `Secure`, `SameSite=Strict`, and scoped
      to `/api/v1/auth` (§3.4). Script cannot read it, so cross-site scripting
      cannot exfiltrate the long-lived credential; the path scope means it is
      not attached to ordinary API calls at all.
    * `Secure` is relaxed ONLY on local development, where there is no HTTPS.
      It is unconditional everywhere else — see `_set_refresh_cookie`.
    * Logout is idempotent and returns 204 even when nothing was revoked
      (§11.1), so a client cannot distinguish "you had no session" from "your
      session ended" — and a retry after a network failure is not an error.

BEST PRACTICES
    Response models are explicit, so a field added to a schema cannot leak
    through an endpoint that never intended to return it.

WHY THIS ARCHITECTURE
    Thin handlers mean the security-critical logic lives in one service that
    can be tested without HTTP, while the parts that genuinely are HTTP —
    cookies, status codes, headers — stay where the framework can see them.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status

from app.config.settings import Settings, get_settings
from app.dependencies.auth import (
    ActiveUser,
    ClaimsDep,
    SessionDep,
    client_ip,
    user_agent,
)
from app.exceptions.auth import InvalidTokenError
from app.models.enums import ClientType
from app.repositories.profile import ProfileRepository
from app.schemas.auth import (
    AuthenticatedUser,
    CurrentUserResponse,
    LoginRequest,
    ProfileSummary,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
)
from app.schemas.common import CollectionResponse, Pagination
from app.schemas.password_reset import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
)
from app.schemas.session import SessionSummary
from app.services.auth import AuthService, IssuedTokens

router = APIRouter(prefix="/auth", tags=["authentication"])

#: §7.2. Scoped to `/api/v1/auth` so the cookie is sent ONLY to the endpoints
#: that need it — refresh and logout — and is absent from every other API call.
#: A cookie scoped to `/` would ride along on requests that have no use for it,
#: widening the surface on which it can leak.
REFRESH_COOKIE_NAME = "inspectwp_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"

SettingsDep = Annotated[Settings, Depends(get_settings)]


def _no_store(response: Response) -> None:
    """Forbid caching of a token-bearing response — §7.2.

    `no-store` rather than `no-cache`: the latter permits storage and merely
    requires revalidation, which still leaves the credential on disk.
    """
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    """Deliver the refresh token as a hardened cookie — §3.4, §7.2.

    Each attribute earns its place:

      HttpOnly            script cannot read it, so XSS cannot exfiltrate the
                          long-lived credential
      Secure              never transmitted over plaintext HTTP
      SameSite=Strict     not attached to cross-site requests at all, which is
                          the CSRF control §15 relies on for this cookie
      Path=/api/v1/auth   sent only to the endpoints that consume it
      Max-Age             matches the token's own lifetime

    `Secure` IS RELAXED ONLY ON LOCAL DEVELOPMENT. A `Secure` cookie is
    discarded by the browser over plain HTTP, so local development would
    silently never receive a refresh cookie and every session would end after
    fifteen minutes. The condition is pinned to `ENVIRONMENT == "local"`, and
    settings validation refuses to let production run with that value.
    """
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=token,
        max_age=settings.REFRESH_TOKEN_DAYS * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.ENVIRONMENT != "local",
        samesite="strict",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    """Expire the refresh cookie — §11.1.

    The attributes must MATCH those used when setting it. A browser identifies
    a cookie by name, domain, and path; clearing it with a different path
    leaves the original in place, and the user stays logged in while being told
    they are not.
    """
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.ENVIRONMENT != "local",
        samesite="strict",
    )


def _token_response(
    issued: IssuedTokens,
    *,
    client_type: ClientType,
    include_user: bool,
) -> TokenResponse:
    """Build the response body, respecting the browser/service split.

    THE REFRESH TOKEN IS IN THE BODY ONLY FOR SERVICE CLIENTS (§7.3). A
    browser gets it as a cookie and must not also receive it here — putting it
    in the body would place a 30-day credential where any script on the origin
    can read it, which is precisely what §3.4's cookie design prevents.
    """
    is_service = client_type is ClientType.SERVICE
    return TokenResponse(
        access_token=issued.access_token,
        token_type="Bearer",
        expires_in=issued.access_expires_in,
        refresh_token=issued.refresh_plaintext if is_service else None,
        refresh_expires_in=issued.refresh_expires_in if is_service else None,
        user=(
            AuthenticatedUser(
                user_id=issued.user.id,
                email=issued.user.email,
                display_name=issued.user.display_name,
                role=issued.user.role,
                status=issued.user.status,
                email_verified=issued.user.is_email_verified,
            )
            if include_user
            else None
        ),
    )


# ── Register ──────────────────────────────────────────────────────────


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
)
async def register(
    payload: RegisterRequest,
    session: SessionDep,
    response: Response,
    settings: SettingsDep,
) -> RegisterResponse:
    """Create an account and its profile — §6.

    RETURNS NO TOKENS. This diverges from the Step 5 brief, which asked
    registration to "Return JWT", and follows §6.3: "Registration returns no
    tokens. The client is expected to call `/auth/login`. Separating the two
    keeps one code path for session creation and prevents a partially
    initialized session existing during the transaction."

    The `Location` header points at the account resource, per §6.3.
    """
    user = await AuthService(session, settings).register(
        email=payload.email,
        password=payload.password.get_secret_value(),
        display_name=payload.display_name,
        policy_violations=payload.policy_violations(),
    )

    response.headers["Location"] = "/api/v1/users/me"
    _no_store(response)

    return RegisterResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        status=user.status,
        email_verified=user.is_email_verified,
        created_at=user.created_at,
    )


# ── Login ─────────────────────────────────────────────────────────────


@router.post("/login", response_model=TokenResponse, summary="Exchange credentials for tokens")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> TokenResponse:
    """Authenticate and open a session — §7.

    Every failure mode — unknown email, wrong password, suspended, archived —
    is decided by the service, which keeps them uniform (§7.4). This handler
    does not branch on any of them.
    """
    issued = await AuthService(session, settings).login(
        email=payload.email,
        password=payload.password.get_secret_value(),
        client_type=payload.client_type,
        user_agent=user_agent(request),
        ip_address=client_ip(request),
    )

    _no_store(response)
    if payload.client_type is ClientType.BROWSER:
        _set_refresh_cookie(response, issued.refresh_plaintext, settings)

    return _token_response(issued, client_type=payload.client_type, include_user=True)


# ── Refresh ───────────────────────────────────────────────────────────


@router.post("/refresh", response_model=TokenResponse, summary="Rotate the refresh token")
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    payload: RefreshRequest | None = None,
) -> TokenResponse:
    """Rotate the refresh token and mint a new access token — §8.

    ACCEPTS THE TOKEN FROM EITHER TRANSPORT. Browser clients present the
    cookie automatically; service clients send it in the body (§8.1).

    THE COOKIE IS PREFERRED WHEN BOTH ARE PRESENT. A request carrying both is
    ambiguous, and the cookie is the one the browser attached itself — a body
    value in that situation could have been placed there by a cross-site
    script that cannot read the cookie but can write a body. Preferring the
    cookie means the harder-to-forge credential wins.
    """
    cookie_token = request.cookies.get(REFRESH_COOKIE_NAME)
    body_token = payload.refresh_token if payload else None
    presented = cookie_token or body_token

    if not presented:
        raise InvalidTokenError("No refresh token was presented.")

    # The transport determines the response shape: a request that arrived by
    # cookie is a browser and gets a cookie back, never a body token.
    client_type = ClientType.BROWSER if cookie_token else ClientType.SERVICE

    issued = await AuthService(session, settings).refresh(
        presented_token=presented,
        user_agent=user_agent(request),
        ip_address=client_ip(request),
    )

    _no_store(response)
    if client_type is ClientType.BROWSER:
        _set_refresh_cookie(response, issued.refresh_plaintext, settings)

    # No `user` object — §8.3: the refresh response is "identical in shape to
    # the login response, minus the `user` object".
    return _token_response(issued, client_type=client_type, include_user=False)


# ── Logout ────────────────────────────────────────────────────────────


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current session",
)
async def logout(
    claims: ClaimsDep,
    session: SessionDep,
    settings: SettingsDep,
) -> Response:
    """Revoke the current session — §11.1.

    DEPENDS ON `ClaimsDep`, NOT ON `ActiveUser`, deliberately.

    Requiring a full user lookup would mean a suspended or archived user cannot
    log out — their token is rejected before the handler runs, so the session
    stays open and the refresh token stays live. Logout must work for exactly
    the accounts that most need their sessions terminated.

    The claims are still cryptographically verified, so this is not
    unauthenticated: the caller proved they hold a validly signed token for
    that session.
    """
    await AuthService(session, settings).logout(
        user_id=claims.user_id,
        session_id=claims.session_id,
        jti=claims.jti,
        access_expires_at=claims.expires_at,
    )

    result = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(result, settings)
    _no_store(result)
    return result


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke every session for this user",
)
async def logout_all(
    claims: ClaimsDep,
    session: SessionDep,
    settings: SettingsDep,
) -> Response:
    """Revoke every session across all devices — §11.2."""
    await AuthService(session, settings).logout_all(
        user_id=claims.user_id,
        access_expires_at=claims.expires_at,
    )

    result = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(result, settings)
    _no_store(result)
    return result


# ── Current user ──────────────────────────────────────────────────────


@router.get("/me", response_model=CurrentUserResponse, summary="The authenticated user")
async def me(user: ActiveUser, session: SessionDep) -> CurrentUserResponse:
    """Return the current user and their profile.

    THE PROFILE IS FETCHED EXPLICITLY rather than through the relationship.
    Models declare `lazy="raise"`, so touching `user.profile` on an instance
    loaded without it raises — which under async SQLAlchemy is a
    `MissingGreenlet` at serialization time, far from its cause. An explicit
    query keeps the second round trip visible in the code that asked for it.
    """
    profile = await ProfileRepository(session).get_by_user_id(user.id)

    return CurrentUserResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        status=user.status,
        email_verified=user.is_email_verified,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        profile=ProfileSummary.model_validate(profile) if profile else None,
    )


@router.get(
    "/sessions",
    response_model=CollectionResponse[SessionSummary],
    summary="List active sessions",
)
async def list_sessions(
    claims: ClaimsDep,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> CollectionResponse[SessionSummary]:
    """§11.3 — where this account is signed in.

    THIS ENDPOINT EXISTS TO BE READ BY A WORRIED USER. §795 lists it under
    security controls: "`GET /auth/sessions` lets users detect unfamiliar devices."
    So it returns user agent, IP, first sign-in and last use — the things a person
    can actually recognise themselves by — and marks which row is the browser they
    are reading it in.

    `no-store`. The response enumerates a user's devices and IP addresses, which is
    exactly the sort of thing that should not persist in a disk cache.

    THE PAGINATION ENVELOPE IS PRESENT AND NOT YET USED. §11.3 shows it, and
    `PAGINATION.md` §364 gives the collection a default sort — but a user has a
    handful of sessions, so everything fits one page and `has_more` is always false.
    The envelope is returned anyway so the shape does not change when a cursor is
    added; a client that ships against a bare array would break then.
    """
    sessions = await AuthService(session).list_sessions(
        user_id=user.id, current_session_id=claims.session_id
    )
    _no_store(response)
    return CollectionResponse[SessionSummary](
        data=sessions,
        pagination=Pagination(limit=len(sessions) or 1, has_more=False, next_cursor=None),
    )


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke one session",
)
async def revoke_session(
    session_id: UUID,
    claims: ClaimsDep,
    user: ActiveUser,
    session: SessionDep,
) -> Response:
    """§11.4 — sign one device out.

    A `session_id` BELONGING TO ANOTHER USER RETURNS 404. §11.4 is explicit, citing
    `API_GUIDELINES.md` §13.4: a 403 would confirm the identifier belongs to
    somebody, making this route a way to test whether a session id is real.

    THE REVOKED DEVICE IS SIGNED OUT IMMEDIATELY, not within one access-token
    lifetime. Its `sid` is deny-listed alongside its refresh family — see the
    service method, which explains why this route can do what `logout_all` cannot.
    A user revoking a session is signing out a device they no longer trust, and
    "in up to fifteen minutes" is not what the button appears to promise.

    REVOKING THE CURRENT SESSION IS PERMITTED and is equivalent to a logout. The
    caller's next request fails with an expired session, which is the correct
    outcome and not an error to prevent.
    """
    await AuthService(session).revoke_session(
        user_id=user.id,
        session_id=session_id,
        current_session_id=claims.session_id,
        access_expires_at=claims.expires_at,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Password reset — §9 ───────────────────────────────────────────────


@router.post(
    "/password/forgot",
    response_model=ForgotPasswordResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: SessionDep,
    response: Response,
) -> ForgotPasswordResponse:
    """§9.1 — always 202, always the same body.

    THE RESPONSE DOES NOT DEPEND ON WHETHER THE ACCOUNT EXISTS, and the handler is
    written so that it CANNOT. The service returns `None` in every case, so there is
    no value here to branch on — which is stronger than remembering not to branch.

    §9.1: "Registration requires an honest answer to be usable; reset does not, and
    an unauthenticated existence oracle here would let an attacker validate a
    harvested address list."

    `202 Accepted` RATHER THAN `200 OK`, because the work is not finished when the
    response is sent: a mail is meant to be dispatched afterwards. The status says
    "understood, in progress" — which is honest even now, when what happens
    afterwards is a log line rather than an email.

    NO RATE LIMIT IS APPLIED, AND THAT IS A GAP. `RATE_LIMITING.md` scopes this
    endpoint by IP; nothing in this codebase implements it yet. Until it does, this
    route will accept an unbounded stream of requests for arbitrary addresses.
    Recorded in `ROADMAP.md`.
    """
    await AuthService(session).request_password_reset(
        email=payload.email,
        ip_address=client_ip(request),
    )
    # No caching: the body is constant, but a cached 202 for one address served to
    # another would be a confusing lie, and there is nothing to gain by storing it.
    _no_store(response)
    return ForgotPasswordResponse()


@router.post(
    "/password/reset",
    response_model=ResetPasswordResponse,
    summary="Complete a password reset",
)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: SessionDep,
    response: Response,
) -> ResetPasswordResponse:
    """§9.2 — set the password and end every session.

    NO TOKENS ARE ISSUED HERE, unlike `POST /users/me/password`. §9.3 requires the
    reset to "terminate all existing access", and handing the caller a fresh session
    would exempt exactly one participant from that — possibly the attacker, since
    this flow exists for the case where the account may already be compromised. The
    user signs in with the password they just chose, which also proves they retained
    it.

    THE TOKEN IS CONSUMED EVEN IF THE NEW PASSWORD IS REJECTED. See the service
    method: a token that survives its own use is not single-use, and an attacker
    holding one would otherwise get unlimited attempts at a password the policy
    accepts.
    """
    await AuthService(session).complete_password_reset(
        token=payload.token.get_secret_value(),
        new_password=payload.new_password.get_secret_value(),
        ip_address=client_ip(request),
    )
    _no_store(response)
    # The refresh cookie belonged to a session that no longer exists. Clearing it
    # means the browser stops presenting a dead credential on every /auth call.
    _clear_refresh_cookie(response, get_settings())
    return ResetPasswordResponse()


__all__ = ["REFRESH_COOKIE_NAME", "REFRESH_COOKIE_PATH", "router"]
