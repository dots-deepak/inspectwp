"""`/profile` — the authenticated user's preferences.

PURPOSE
    `docs/04_API/profile.md` §5–§7: read the profile, merge an update, reset
    groups to defaults.

RESPONSIBILITIES
    HTTP translation — bind the body, set `ETag` and `Cache-Control`, enforce
    `If-Match`. Every decision about what a merge means belongs to
    `ProfileService`.

ARCHITECTURE DECISIONS

    A SINGLETON WITH NO IDENTIFIER IN THE PATH.
    `API_GUIDELINES.md` §91: "`/profile` is a singleton: it always resolves to the
    authenticated user's profile and takes no identifier." The security property
    is a consequence — there is no object reference in the URL, so there is no
    insecure-direct-object-reference to test for. `/profile/{id}` would need an
    ownership check on every route and would fail one of them eventually.

    NO `PUT`, NO `POST`, NO `DELETE` — AND THE ABSENCE IS THE ENFORCEMENT.
    §233: a profile is created during registration and removed with the user, so
    neither is a client operation; exposing them "would allow a user to reach a
    state the entity forbids: an account without a profile". §235 rules out `PUT`
    because full replacement of a thirty-field nested resource means a client
    that omits a group silently resets every preference in it.

    `Cache-Control: no-store`, FROM §252.
    A profile carries a display name, a job title and an employer. Those belong in
    no shared cache, and `no-store` — rather than `private` — also keeps them out
    of the browser's disk cache on a shared machine.

SECURITY CONSIDERATIONS
    * Every route requires an active user and resolves to that user's own row.
    * §6.4: no route here revokes a session, rotates a refresh token, or clears
      the refresh cookie. Changing a theme must never log anyone out.
    * A missing profile raises `ProfileDataDefect`, which reaches the client as
      `500` through the generic handler — §278's requirement. A `404` would tell
      the client to correct a request that is already correct.
"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Header, Response, status

from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, SessionDep
from app.exceptions.project import PreconditionFailedError
from app.models.profile import Profile
from app.schemas.profile import (
    ProfileResetRequest,
    ProfileResponse,
    ProfileUpdateRequest,
)
from app.services.profile import ProfileService

logger = get_logger(__name__)

router = APIRouter(prefix="/profile", tags=["profile"])

#: §252. Not `private, max-age=…` — a profile holds a name, a job title and an
#: employer, and those should not survive in a disk cache after a logout.
NO_STORE = "no-store"


def _etag(profile: Profile) -> str:
    """Weak ETag from identity and last modification.

    IDENTICAL DERIVATION TO `projects.py`, DELIBERATELY. The two resources support
    the same optimistic-concurrency contract, and a second scheme would mean a
    client's `If-Match` handling has to know which resource it is talking to.

    Weak (`W/`) because it is not byte-exact: the question §6.5 asks is "has this
    resource changed", not "are these bytes identical".
    """
    material = f"{profile.id}:{profile.updated_at.isoformat()}"
    return f'W/"{hashlib.sha256(material.encode()).hexdigest()[:16]}"'


def _check_if_match(if_match: str | None, profile: Profile) -> None:
    """Enforce `If-Match` when the client sends it — §6.5's `412`.

    OPTIONAL, NOT REQUIRED, matching `projects.py`. §6.1 shows the header and
    §6.5 lists `412` only for the case where it "did not match", so a client that
    omits it is not rejected. For a single-owner resource, concurrent
    modification means the same person in two tabs — worth protecting for clients
    that ask, not worth breaking every simple client to mandate.

    `*` matches any current representation, per RFC 9110.
    """
    if if_match is None or if_match.strip() == "*":
        return
    if _etag(profile) not in {tag.strip() for tag in if_match.split(",")}:
        raise PreconditionFailedError()


@router.get(
    "",
    response_model=ProfileResponse,
    summary="Read the authenticated user's profile",
)
async def get_profile(
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ProfileResponse:
    """§5 — every group, every field, always present.

    THERE IS NO `404` ON THIS ROUTE. §278: every authenticated user has a profile
    by construction, so an absent row means the registration transaction failed
    and the honest answer is `500`. Returning `404` would ask the client to fix a
    request that is correct.
    """
    profile = await ProfileService(session).get(user.id)
    response.headers["ETag"] = _etag(profile)
    response.headers["Cache-Control"] = NO_STORE
    return ProfileService.serialize(profile)


@router.patch(
    "",
    response_model=ProfileResponse,
    summary="Update one or more preference groups",
)
async def update_profile(
    payload: ProfileUpdateRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> ProfileResponse:
    """§6 — field-level merge within each supplied group.

    THE FULL RESOURCE COMES BACK, NOT THE CHANGED FIELDS. §353: "so a client can
    replace its local state without a follow-up read." It also means the response
    is the same shape as `GET`, so a client has one parser rather than two.

    `If-Match` IS CHECKED AGAINST THE ROW AS READ INSIDE THIS REQUEST, which is
    what makes it a concurrency control rather than a formality.
    """
    service = ProfileService(session)
    current = await service.get(user.id)
    _check_if_match(if_match, current)

    profile = await service.update(user.id, payload)
    response.headers["ETag"] = _etag(profile)
    response.headers["Cache-Control"] = NO_STORE
    return ProfileService.serialize(profile)


@router.post(
    "/reset",
    response_model=ProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Reset preference groups to their defaults",
)
async def reset_profile(
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    payload: ProfileResetRequest | None = None,
) -> ProfileResponse:
    """§7 — restore documented defaults for whole groups.

    `POST` RATHER THAN `DELETE`. Nothing is removed: a reset writes documented
    default values, and the profile exists before and after. `DELETE /profile`
    is also forbidden outright by §233.

    AN ABSENT BODY IS VALID and means every group except `identity` — §423. The
    parameter is therefore optional, because requiring `{}` to say "reset
    everything" would be a validation error for the most obvious way to call it.
    """
    groups = payload.groups if payload is not None else None
    profile = await ProfileService(session).reset(user.id, list(groups) if groups else None)
    response.headers["ETag"] = _etag(profile)
    response.headers["Cache-Control"] = NO_STORE
    return ProfileService.serialize(profile)


__all__ = ["router"]
