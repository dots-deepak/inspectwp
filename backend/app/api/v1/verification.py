"""`/api/v1/websites/{id}/verification` — docs/04_API/websites.md §8.

PURPOSE
    Expose ownership verification: read state, issue a token, run a check.

ARCHITECTURE
    A separate router from `websites.py`, mounted under the same prefix. The
    verification lifecycle is its own concern with its own rate limits (§13.2
    gives `/verification/check` a dedicated bucket), and keeping it in one file
    means the outbound-request surface is reviewable in one place.

    ENDPOINT NAMING — DIVERGENCE, STATED. The Step 8 brief proposed
    `POST /verification/token` and `POST /verification/reset`. §4 and §8.4 of
    the documentation define `POST /verification` for both: "Switching methods
    issues a new token and invalidates the previous one" — issuing IS
    resetting, so a separate reset endpoint would be a second path to one
    operation.

    `/token` and `/reset` are registered as ALIASES so the brief's contract
    also works, both delegating to the same handler. One implementation, three
    paths, no second set of rules.

SECURITY CONSIDERATIONS
    * Every route requires the website's OWNER (§13.1). An unowned website
      returns 404 before a token is ever serialized.
    * `POST /verification/check` is the only endpoint in the platform that
      makes an outbound request to a customer-supplied URL. §13.2 gives it a
      dedicated limit "because without a dedicated limit it would be a
      general-purpose request-generation endpoint".
    * Responses carrying a token are `Cache-Control: no-store`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response, status

from app.dependencies.auth import ActiveUser, SessionDep
from app.models.enums import VerificationMethod
from app.schemas.verification import (
    IssueTokenRequest,
    VerificationCheckResponse,
    VerificationStateResponse,
)
from app.services.verification import MAX_ATTEMPTS, VerificationService, VerificationState

router = APIRouter(prefix="/websites/{website_id}/verification", tags=["verification"])


def _state_response(state: VerificationState) -> VerificationStateResponse:
    website = state.website
    return VerificationStateResponse(
        website_id=website.id,
        verification_status=website.verification_status,
        verification_method=website.verification_method,
        verification_token=website.verification_token,
        issued_at=website.verification_token_issued_at,
        expires_at=website.verification_token_expires_at,
        last_check_at=website.last_verification_check_at,
        last_check_result=website.last_verification_result,
        attempts=website.verification_attempts,
        max_attempts=MAX_ATTEMPTS,
        available_methods=state.available_methods,
        instructions=state.instructions,
    )


def _no_store(response: Response) -> None:
    """A response carrying a verification token must not be cached.

    The token is a bearer proof of domain ownership. A cached copy on a shared
    machine, or in an intermediate proxy, is a copy someone else can publish.
    """
    response.headers["Cache-Control"] = "no-store"


# ── Read state ────────────────────────────────────────────────────────


@router.get(
    "",
    response_model=VerificationStateResponse,
    summary="Read verification state and instructions",
)
async def get_verification(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> VerificationStateResponse:
    """Read verification state — §8.3.

    INSTRUCTIONS COME FROM THE API, not the client. §8.3: "the WordPress
    plugin, the CLI, and the web application all present identical guidance,
    and a change to the verification mechanism does not require a frontend
    release."
    """
    _no_store(response)
    return _state_response(await VerificationService(session).get_state(website_id, user.id))


# ── Issue a token ─────────────────────────────────────────────────────


@router.post(
    "",
    response_model=VerificationStateResponse,
    summary="Choose a method and issue a token",
)
async def issue_token(
    website_id: UUID,
    payload: IssueTokenRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> VerificationStateResponse:
    """Issue a verification token — §8.4.

    ISSUING INVALIDATES ANY PREVIOUS TOKEN and resets the attempt count. §8.4:
    "a token left in place from an abandoned attempt cannot be reused."

    This is also the RESET operation the Step 8 brief asks for — see the module
    docstring.
    """
    _no_store(response)
    state = await VerificationService(session).issue_token(
        website_id, user.id, payload.verification_method
    )
    return _state_response(state)


@router.post(
    "/token",
    response_model=VerificationStateResponse,
    summary="Generate a verification token (alias)",
    include_in_schema=False,
)
async def issue_token_alias(
    website_id: UUID,
    payload: IssueTokenRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> VerificationStateResponse:
    """Alias for `POST /verification` — the Step 8 brief's path.

    `include_in_schema=False` so the OpenAPI document advertises the ONE
    documented path (§4). Publishing three synonyms would make a generated
    client offer three ways to do one thing.
    """
    return await issue_token(website_id, payload, user, session, response)


@router.post(
    "/reset",
    response_model=VerificationStateResponse,
    summary="Generate a new verification token (alias)",
    include_in_schema=False,
)
async def reset_token(
    website_id: UUID,
    payload: IssueTokenRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> VerificationStateResponse:
    """Alias for `POST /verification` — the Step 8 brief's reset path.

    Reset and issue are the same operation: §8.4 already specifies that issuing
    invalidates the previous token, so there is nothing a distinct reset would
    do differently.
    """
    return await issue_token(website_id, payload, user, session, response)


# ── Check ─────────────────────────────────────────────────────────────


@router.post(
    "/check",
    response_model=VerificationCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Attempt verification",
)
async def check_verification(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> VerificationCheckResponse:
    """Run a verification check — §8.5.

    THE ONLY ENDPOINT THAT FETCHES A CUSTOMER-SUPPLIED URL. Every bound in
    §8.6 applies: a 10-second timeout, at most 3 same-domain redirects, a
    512 KB response ceiling, an identifiable user agent, 20 attempts per token,
    and a 10-second minimum interval.

    A failed check raises `VerificationFailedError`, which carries the §8.5
    reason and an actionable hint — the difference between a support ticket and
    a user purging their own cache.
    """
    _no_store(response)
    website = await VerificationService(session).check(website_id, user.id)

    return VerificationCheckResponse(
        website_id=website.id,
        verification_status=website.verification_status,
        verification_method=website.verification_method,
        verification_date=website.verified_at,
        status=website.status,
        checked_at=website.last_verification_check_at,
        attempts=website.verification_attempts,
    )


__all__ = ["VerificationMethod", "router"]
