"""`/users/me` — the authenticated account.

PURPOSE
    `docs/04_API/users.md` §7: change the password.

RESPONSIBILITIES
    HTTP translation — read the body, set the replacement refresh cookie, forbid
    caching. `AuthService.change_password` owns every decision.

ARCHITECTURE DECISIONS

    THERE IS NO PATH PARAMETER, AND THAT IS THE SECURITY PROPERTY.
    §154: "`/users/me` resolves from the `sub` claim of the access token rather than
    from a path parameter. There is no way to request another account through this
    route, which removes an entire category of authorization bug." No `user_id` is
    accepted anywhere in this module.

    ONLY `POST /users/me/password` IS BUILT HERE.
    `users.md` §107 also lists `GET`/`PATCH`/`DELETE /users/me` and
    `GET /users/me/quotas`. `GET /users/me` is already served by `/auth/me` with the
    same payload; the other three are later chunks. Adding stubs now would publish
    routes that do nothing, which is worse than their absence — a client cannot tell
    a stub from a bug.

SECURITY CONSIDERATIONS
    * `Cache-Control: no-store`, because the response carries a new access token.
    * The replacement refresh cookie is set with the same hardened attributes as
      login's, reusing `auth.py`'s helper so the two cannot drift apart. A cookie set
      here without `HttpOnly` would undo §3.4 for every user who changes a password.
    * §7.4 requires `429 too_many_attempts` on repeated wrong `current_password`,
      "because this endpoint is otherwise an unthrottled password oracle for a caller
      holding a stolen token." No rate limiter exists in this codebase yet, so that
      protection is ABSENT — recorded in `ROADMAP.md` rather than left implied. Every
      failure is logged with the user id, so the attempts are at least visible.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api.v1.auth import _no_store, _set_refresh_cookie
from app.config.settings import Settings, get_settings
from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, ClaimsDep, SessionDep, client_ip, user_agent
from app.models.enums import ClientType
from app.schemas.session import PasswordChangeRequest, PasswordChangeResponse
from app.services.auth import AuthService

logger = get_logger(__name__)

router = APIRouter(prefix="/users", tags=["users"])


@router.post(
    "/me/password",
    response_model=PasswordChangeResponse,
    summary="Change the password",
)
async def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    claims: ClaimsDep,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> PasswordChangeResponse:
    """§7 — change the password and stay signed in.

    THE RESPONSE CARRIES A NEW ACCESS TOKEN AND A NEW REFRESH COOKIE, because the
    old session was revoked along with the others. §7.3: "The current session is
    deliberately preserved and reissued, so the user is not logged out of the tab
    they just used." Preserving it literally — leaving the original refresh token
    alive — would keep a credential issued before the credential changed, so it is
    replaced instead.

    THE CLIENT TYPE IS INFERRED AS `BROWSER`. This endpoint is reached from a
    settings screen, and a service client changing a password interactively is not a
    flow §7 describes. The consequence is that the refresh token is delivered as a
    cookie and never in the body — the safe direction to be wrong in.
    """
    settings: Settings = get_settings()

    tokens, sessions_revoked = await AuthService(session, settings).change_password(
        user_id=user.id,
        current_session_id=claims.session_id,
        current_password=payload.current_password.get_secret_value(),
        new_password=payload.new_password.get_secret_value(),
        revoke_other_sessions=payload.revoke_other_sessions,
        client_type=ClientType.BROWSER,
        user_agent=user_agent(request),
        ip_address=client_ip(request),
    )

    _no_store(response)
    _set_refresh_cookie(response, tokens.refresh_plaintext, settings)

    return PasswordChangeResponse(
        access_token=tokens.access_token,
        expires_in=tokens.access_expires_in,
        sessions_revoked=sessions_revoked,
    )


__all__ = ["router"]
