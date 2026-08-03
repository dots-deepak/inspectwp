"""`/api/v1/websites` endpoints — docs/04_API/websites.md.

PURPOSE
    Expose the Websites resource over HTTP, matching the documented contract.

RESPONSIBILITIES
    Parse and validate query parameters, call the service, shape the response,
    set ETag and Location headers. NO business logic.

ARCHITECTURE DECISIONS
    * WIRE NAMES ARE TRANSLATED TO COLUMN NAMES HERE, through an explicit
      allow-list, so no client string reaches the query builder as a column
      name (FILTERING_AND_SORTING.md §3.2).
    * Filter VALUES are coerced against the enum they belong to, so a bad
      value returns 422 rather than reaching the database as a string.

VALIDATION RULES
    Query parameters are bounded here; URL validation is the service's, since
    it requires DNS.

SECURITY CONSIDERATIONS
    * Every route depends on `ActiveUser`. There is no route here without it.
    * Ownership comes from the token and resolves through the project join —
      no request parameter can act as another user.
    * An unowned website is answered 404, not 403 (§13.1), so UUIDs cannot be
      probed for existence.
    * WEBSITE CREATION REQUIRES A VERIFIED EMAIL (§13.1) — see `create_website`.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response, status

from app.dependencies.auth import ActiveUser, SessionDep
from app.exceptions.project import PreconditionFailedError, UnsupportedFilterError
from app.models.enums import VerificationStatus, WebsiteStatus
from app.models.website import Website
from app.repositories.website import FILTERABLE_FIELDS, SORTABLE_FIELDS
from app.schemas.common import Pagination
from app.schemas.website import (
    SEARCH_MAX_LENGTH,
    SEARCH_MIN_LENGTH,
    CreateWebsiteRequest,
    DeleteWebsiteRequest,
    UpdateWebsiteRequest,
    WebsiteListResponse,
    WebsiteOverviewResponse,
    WebsiteResponse,
)
from app.services.website import WebsiteService

router = APIRouter(prefix="/websites", tags=["websites"])


def _etag(website: Website) -> str:
    """Weak ETag from identity and last modification — same scheme as projects."""
    material = f"{website.id}:{website.updated_at.isoformat()}"
    return f'W/"{hashlib.sha256(material.encode()).hexdigest()[:16]}"'


def _check_if_match(if_match: str | None, website: Website) -> None:
    """Enforce `If-Match` when present — §9.2, §9.5.

    Optional, for the reason given in the projects router: a website has one
    owner, so concurrent modification means the same person in two tabs.
    """
    if if_match is None or if_match.strip() == "*":
        return
    if _etag(website) not in {tag.strip() for tag in if_match.split(",")}:
        raise PreconditionFailedError()


def _resolve_sort(sort: str | None) -> str | None:
    """Translate a wire sort expression into column names — §9.1.

    THE ALLOW-LIST IS BOTH A SECURITY AND A PERFORMANCE CONTROL. §3.2: "No
    client-supplied string ever reaches a query builder as a column name." §3.1:
    only indexed fields are sortable, because an unindexed ORDER BY over a
    portfolio is a full table sort.
    """
    if not sort:
        return None

    resolved: list[str] = []
    for raw in sort.split(","):
        token = raw.strip()
        if not token:
            continue
        descending = token.startswith("-")
        field = token.lstrip("-+")
        if field not in SORTABLE_FIELDS:
            raise UnsupportedFilterError(field, list(SORTABLE_FIELDS))
        column = SORTABLE_FIELDS[field]
        resolved.append(f"-{column}" if descending else column)

    return ",".join(resolved) if resolved else None


def _build_filters(
    project_id: UUID | None,
    website_status: WebsiteStatus | None,
    verification_status: VerificationStatus | None,
    normalized_domain: str | None,
    platform: str | None,
    auto_scan_enabled: bool | None,
) -> dict[str, Any]:
    """Map wire filter names to column names — §9.1, FILTERING_AND_SORTING §5.2.

    EACH PARAMETER IS DECLARED EXPLICITLY rather than accepting an arbitrary
    query dict. §3.4 requires strict rejection of an unknown filter, and
    FastAPI already rejects an undeclared parameter — so the allow-list is
    enforced by the signature rather than by a runtime check that could be
    forgotten.

    `latest_security_score` and `latest_scan_date` are FILTERABLE per §5.2 but
    require range operators (`[lt]`, `[gte]`), which the operator grammar in
    §4 of that document defines. They are omitted here rather than half-
    implemented as equality, which would be a filter that silently means
    something different from what it says.
    """
    candidates: dict[str, Any] = {
        "project_id": project_id,
        "status": website_status,
        "verification_status": verification_status,
        "normalized_domain": normalized_domain.strip().lower() if normalized_domain else None,
        "platform": platform,
        "auto_scan_enabled": auto_scan_enabled,
    }
    return {
        FILTERABLE_FIELDS[wire]: value for wire, value in candidates.items() if value is not None
    }


# ── List ──────────────────────────────────────────────────────────────


@router.get("", response_model=WebsiteListResponse, summary="List websites")
async def list_websites(
    user: ActiveUser,
    session: SessionDep,
    q: Annotated[
        str | None,
        Query(
            min_length=SEARCH_MIN_LENGTH,
            max_length=SEARCH_MAX_LENGTH,
            description="Search website_name, normalized_domain, primary_url — §8.2.",
        ),
    ] = None,
    project_id: Annotated[UUID | None, Query(description="Narrow to one project.")] = None,
    website_status: Annotated[
        WebsiteStatus | None, Query(alias="status", description="Lifecycle status.")
    ] = None,
    verification_status: Annotated[VerificationStatus | None, Query()] = None,
    normalized_domain: Annotated[str | None, Query(max_length=253)] = None,
    platform: Annotated[str | None, Query(max_length=64)] = None,
    auto_scan_enabled: Annotated[bool | None, Query()] = None,
    sort: Annotated[
        str | None,
        Query(
            description=(
                "created_at, updated_at, website_name, normalized_domain, "
                "latest_security_score, latest_scan_date. Prefix with - for descending."
            )
        ),
    ] = None,
    cursor: Annotated[str | None, Query(description="Opaque cursor — PAGINATION.md §7.")] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    include_total: Annotated[bool, Query()] = False,
) -> WebsiteListResponse:
    """List the caller's websites across every project they own — §9.1.

    `sort=latest_security_score` ascending produces the worst-first triage view
    §9.1 calls "the most useful default for an agency triaging a portfolio".

    Archived websites are included unless `status` excludes them; soft-deleted
    websites are never returned and no filter requests them (§10.3).
    """
    page = await WebsiteService(session).list(
        user.id,
        query=q,
        filters=_build_filters(
            project_id,
            website_status,
            verification_status,
            normalized_domain,
            platform,
            auto_scan_enabled,
        ),
        sort=_resolve_sort(sort),
        cursor=cursor,
        limit=limit,
        include_total=include_total,
    )

    return WebsiteListResponse(
        data=[WebsiteResponse.from_model(website) for website in page.items],
        pagination=Pagination(
            limit=page.limit,
            has_more=page.has_more,
            next_cursor=page.next_cursor,
            prev_cursor=page.prev_cursor,
            total_count=page.total_count,
        ),
    )


# ── Create ────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=WebsiteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a website",
)
async def create_website(
    payload: CreateWebsiteRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    request: Request,
) -> WebsiteResponse:
    """Register a website — §5.

    THE URL IS NORMALIZED AND VALIDATED SERVER-SIDE (§6). Registration
    performs no outbound HTTP request; the only network activity is DNS
    resolution, which §6.4 requires because "a hostname such as
    `internal.attacker.example` can resolve to `10.0.0.5`, passing every string
    check while pointing at private infrastructure".

    EMAIL VERIFICATION GATING — DIVERGENCE, STATED. §13.1 and
    AUTHENTICATION.md §10.3 require a verified email to create a website,
    "because creating a website is the first step toward making outbound
    requests to a third party".

    `get_verified_user` exists and enforces exactly this. It is NOT attached
    here because the EMAIL-verification flow (AUTHENTICATION.md §10 —
    `POST /auth/email/verify` and `/auth/email/resend`) is not implemented, so
    no account can currently become email-verified. Attaching it would make
    website creation unreachable for every user.

    NOT RESOLVED BY STEP 8. Step 8 delivers WEBSITE OWNERSHIP verification,
    which is a different control answering a different question: ownership
    verification proves the user controls the TARGET, while email verification
    proves the user controls the ADDRESS they registered with. The two gate
    different things and neither substitutes for the other.

    The dependency is a one-line addition once §10's flow exists. Recorded here
    rather than silently omitted, because it is a real gap in a control the
    documentation places deliberately.
    """
    website = await WebsiteService(session).create(
        owner_id=user.id,
        project_id=payload.project_id,
        name=payload.website_name,
        raw_url=payload.primary_url,
        default_scan_type=payload.default_scan_type,
        auto_scan_enabled=payload.auto_scan_enabled,
    )

    response.headers["Location"] = f"{request.url.path}/{website.id}"
    response.headers["ETag"] = _etag(website)
    return WebsiteResponse.from_model(website)


# ── Retrieve ──────────────────────────────────────────────────────────


@router.get("/{website_id}", response_model=WebsiteResponse, summary="Retrieve a website")
async def get_website(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> WebsiteResponse:
    """Retrieve one website.

    A website owned by someone else returns `404 resource_not_found`, not 403
    (§13.1) — a 403 would confirm it exists.
    """
    website = await WebsiteService(session).get(website_id, user.id)
    response.headers["ETag"] = _etag(website)
    return WebsiteResponse.from_model(website)


# ── Update ────────────────────────────────────────────────────────────


@router.patch("/{website_id}", response_model=WebsiteResponse, summary="Partially update")
async def patch_website(
    website_id: UUID,
    payload: UpdateWebsiteRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> WebsiteResponse:
    """Partially update a website — §9.2.

    Mutable: `website_name`, `project_id`, `default_scan_type`,
    `auto_scan_enabled`. `primary_url` and `slug` are immutable and return
    `immutable_field` (§9.4).
    """
    service = WebsiteService(session)

    if if_match is not None:
        _check_if_match(if_match, await service.get(website_id, user.id))

    website = await service.update(website_id, user.id, payload.changes())
    response.headers["ETag"] = _etag(website)
    return WebsiteResponse.from_model(website)


# ── Lifecycle ─────────────────────────────────────────────────────────


@router.post("/{website_id}/archive", response_model=WebsiteResponse, summary="Archive")
async def archive_website(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> WebsiteResponse:
    """Archive a website — §10.1.

    Preserves every Scan Session, Finding Instance, and Report; blocks new
    scans; excludes the website from plan limit counts.
    """
    website = await WebsiteService(session).archive(website_id, user.id)
    response.headers["ETag"] = _etag(website)
    return WebsiteResponse.from_model(website)


@router.post("/{website_id}/restore", response_model=WebsiteResponse, summary="Restore")
async def restore_website(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> WebsiteResponse:
    """Restore an archived website — §10.2.

    Returns to `active`, or to `pending_verification` when the website was
    never verified. Restoring into an archived project returns `409
    project_archived`.
    """
    website = await WebsiteService(session).restore(website_id, user.id)
    response.headers["ETag"] = _etag(website)
    return WebsiteResponse.from_model(website)


@router.delete(
    "/{website_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete a website",
)
async def delete_website(
    website_id: UUID,
    payload: DeleteWebsiteRequest,
    user: ActiveUser,
    session: SessionDep,
) -> Response:
    """Soft-delete a website — §10.3.

    REQUIRES A BODY. `confirmation` must equal `normalized_domain`, the same
    friction rule projects apply.

    Scan Sessions, Finding Instances, and Reports are preserved; the website
    returns 404 on every subsequent request.
    """
    await WebsiteService(session).delete(website_id, user.id, confirmation=payload.confirmation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Overview (dashboard) ──────────────────────────────────────────────


@router.get(
    "/{website_id}/overview",
    response_model=WebsiteOverviewResponse,
    summary="Website security overview",
)
async def website_overview(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> Any:
    """Security overview for one website — §11.

    `Cache-Control: private, max-age=60` per §11.3. PRIVATE because the payload
    is tenant data — a shared cache holding it would be a cross-tenant leak.

    A never-scanned website returns NULL scores and ZERO counts (§11.4): "A
    score of `0` means 'scanned and catastrophic'. A score of `null` means 'not
    yet scanned'."
    """
    response.headers["Cache-Control"] = "private, max-age=60"
    return await WebsiteService(session).overview(website_id, user.id)


__all__ = ["router"]
