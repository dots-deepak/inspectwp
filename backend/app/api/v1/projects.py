"""`/api/v1/projects` endpoints — docs/04_API/projects.md.

PURPOSE
    Expose the Projects resource over HTTP, matching the documented contract.

RESPONSIBILITIES
    Parse and validate query parameters, call the service, shape the response,
    set ETag and Location headers. NO business logic — every decision belongs
    to `services/project.py`.

ARCHITECTURE DECISIONS
    * WIRE NAMES ARE TRANSLATED TO COLUMN NAMES HERE, at the edge. The API
      sorts on `project_name`; the database sorts on `name`. Mapping through
      an explicit allow-list means no client string ever reaches the query
      builder as a column name.
    * ETags are weak and derived from `updated_at`, which is sufficient for
      the optimistic-concurrency use in §8.2 and costs nothing to compute.

SECURITY CONSIDERATIONS
    * Every route depends on `ActiveUser`, so an unauthenticated request never
      reaches a handler. There is no route here that omits it.
    * `owner_id` comes from the token, never from the request. There is no
      parameter a client could send to act as another user.
    * Sort and filter fields are ALLOW-LISTED (FILTERING_AND_SORTING.md §3.2:
      "Allowlists, never passthrough"), which removes the filter surface as an
      injection vector entirely.
    * An unowned project is answered 404, not 403 (§13.1), so UUIDs cannot be
      probed for existence.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response, status

from app.dependencies.auth import ActiveUser, SessionDep
from app.exceptions.project import PreconditionFailedError, UnsupportedFilterError
from app.models.enums import ProjectStatus
from app.models.project import Project
from app.repositories.project import SORTABLE_FIELDS
from app.schemas.common import Pagination
from app.schemas.project import (
    SEARCH_MAX_LENGTH,
    SEARCH_MIN_LENGTH,
    ArchiveProjectRequest,
    CreateProjectRequest,
    DeleteProjectRequest,
    ProjectListResponse,
    ProjectResponse,
    ProjectSummaryResponse,
    ReplaceProjectRequest,
    RestoreProjectRequest,
    UpdateProjectRequest,
)
from app.services.project import ProjectService, ProjectWithCount

router = APIRouter(prefix="/projects", tags=["projects"])


def _etag(project: Project) -> str:
    """Weak ETag derived from the project's identity and last modification.

    WEAK (`W/`) BECAUSE IT IS NOT BYTE-EXACT. The same project serialized with
    different `expand` parameters produces different bytes but the same tag —
    which is precisely what a weak validator means, and is correct for the
    optimistic-concurrency use in §8.2 where the question is "has this resource
    changed", not "are these bytes identical".

    Derived from `updated_at` rather than from a version counter because
    `TimestampMixin` already maintains it on every UPDATE, so there is no
    second field to keep in sync.
    """
    material = f"{project.id}:{project.updated_at.isoformat()}"
    return f'W/"{hashlib.sha256(material.encode()).hexdigest()[:16]}"'


def _check_if_match(if_match: str | None, project: Project) -> None:
    """Enforce `If-Match` when the client sends it — §8.2, §8.4.

    OPTIONAL, NOT REQUIRED. §8.2 shows the header in its example but §8.4
    lists `412 precondition_failed` only for the case where it "did not
    match" — so a client that omits it is not rejected.

    That is the right default for a single-owner resource: only one user can
    edit a project, so concurrent modification means the same person in two
    tabs. Making the header mandatory would break every simple client to guard
    against a rare self-inflicted case, while honouring it when present gives
    careful clients the protection they asked for.

    `*` matches any current representation, per RFC 9110.
    """
    if if_match is None:
        return
    if if_match.strip() == "*":
        return

    current = _etag(project)
    # A client may send several candidates, comma-separated.
    candidates = {tag.strip() for tag in if_match.split(",")}
    if current not in candidates:
        raise PreconditionFailedError()


def _resolve_sort(sort: str | None) -> str | None:
    """Translate a wire sort expression into column names.

    THE ALLOW-LIST IS THE SECURITY CONTROL. FILTERING_AND_SORTING.md §3.2:
    "No client-supplied string ever reaches a query builder as a column name,
    an operator, or a direction."

    It is also a PERFORMANCE control (§3.1, §8.3): only indexed columns are
    sortable, because an unindexed ORDER BY is a full sort of the table.

    An unsupported field returns 422 enumerating the valid set (§6), so a
    developer can correct the call without opening documentation.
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


def _response(item: ProjectWithCount) -> ProjectResponse:
    return ProjectResponse.from_model(item.project, website_count=item.website_count)


# ── List ──────────────────────────────────────────────────────────────


@router.get("", response_model=ProjectListResponse, summary="List projects")
async def list_projects(
    user: ActiveUser,
    session: SessionDep,
    q: Annotated[
        str | None,
        Query(
            min_length=SEARCH_MIN_LENGTH,
            max_length=SEARCH_MAX_LENGTH,
            description="Free-text search over project_name and description — §8.2.",
        ),
    ] = None,
    project_status: Annotated[
        ProjectStatus | None,
        Query(alias="status", description="Filter by lifecycle status."),
    ] = None,
    slug: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[
        str | None,
        Query(
            description="created_at, updated_at, project_name, slug. Prefix with - for descending."
        ),
    ] = None,
    cursor: Annotated[str | None, Query(description="Opaque cursor — PAGINATION.md §7.")] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    include_total: Annotated[bool, Query(description="Compute total_count — §9.1.")] = False,
) -> ProjectListResponse:
    """List the caller's projects — §5.

    ARCHIVED PROJECTS ARE INCLUDED unless `status=active` is sent. §5.3:
    "Hiding archived projects by default would make them undiscoverable — a
    user who archived a project and wants it back would have no way to find it
    through the API."

    SOFT-DELETED PROJECTS ARE NEVER RETURNED and there is no filter to request
    them (§12.3). This diverges from the Step 6 brief's `deleted` filter — see
    the service docstring.

    `status` is received under a Python-safe parameter name and aliased back to
    the documented `status` query key, because `status` shadows the FastAPI
    import used for status codes in this module.
    """
    page, counts = await ProjectService(session).list(
        user.id,
        query=q,
        status=project_status,
        slug=slug,
        sort=_resolve_sort(sort),
        cursor=cursor,
        limit=limit,
        include_total=include_total,
    )

    return ProjectListResponse(
        data=[
            ProjectResponse.from_model(project, website_count=counts.get(project.id, 0))
            for project in page.items
        ],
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
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project",
)
async def create_project(
    payload: CreateProjectRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    request: Request,
) -> ProjectResponse:
    """Create a project — §6.

    `slug` is derived server-side and is not accepted from the client (§6.1).
    The `Location` header points at the created resource, per §6.2.
    """
    item = await ProjectService(session).create(
        owner_id=user.id,
        name=payload.project_name,
        description=payload.description,
    )

    response.headers["Location"] = f"{request.url.path}/{item.project.id}"
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


# ── Retrieve ──────────────────────────────────────────────────────────


@router.get("/{project_id}", response_model=ProjectResponse, summary="Retrieve a project")
async def get_project(
    project_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ProjectResponse:
    """Retrieve one project — §8.1.

    A project owned by someone else returns `404 resource_not_found`, not 403.
    §13.1 and API_GUIDELINES.md §13.4: a 403 would confirm the project exists,
    turning UUIDs into an enumeration oracle.
    """
    item = await ProjectService(session).get(project_id, user.id)
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


# ── Update ────────────────────────────────────────────────────────────


@router.patch("/{project_id}", response_model=ProjectResponse, summary="Partially update")
async def patch_project(
    project_id: UUID,
    payload: UpdateProjectRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> ProjectResponse:
    """Partially update a project — §8.2.

    Only the fields the client SENT are applied. Sending `"description": null`
    clears it; omitting it leaves it unchanged. `UpdateProjectRequest.changes()`
    makes that distinction; a plain `None` default could not.
    """
    service = ProjectService(session)

    if if_match is not None:
        # Read first so the precondition is checked against the current state
        # before anything is written. `get` also resolves ownership, so an
        # unowned project 404s before the ETag is ever compared.
        existing = await service.get(project_id, user.id)
        _check_if_match(if_match, existing.project)

    item = await service.update(project_id, user.id, payload.changes())
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


@router.put("/{project_id}", response_model=ProjectResponse, summary="Replace a project")
async def put_project(
    project_id: UUID,
    payload: ReplaceProjectRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> ProjectResponse:
    """Fully replace a project's mutable fields — §8.3.

    DIFFERENT FROM PATCH: an omitted `description` is set to `null` rather
    than preserved. §8.3 offers PUT "for contract completeness" and recommends
    PATCH; clients that cannot compute a complete representation must use
    PATCH.
    """
    service = ProjectService(session)

    if if_match is not None:
        existing = await service.get(project_id, user.id)
        _check_if_match(if_match, existing.project)

    item = await service.update(project_id, user.id, payload.changes())
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


# ── Lifecycle ─────────────────────────────────────────────────────────


@router.post("/{project_id}/archive", response_model=ProjectResponse, summary="Archive")
async def archive_project(
    project_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    payload: ArchiveProjectRequest | None = None,
) -> ProjectResponse:
    """Archive a project — §12.1.

    The body is OPTIONAL: `archive_websites` defaults to `true`, so a client
    with nothing to say can send nothing at all.

    Archiving preserves every Scan Session, Finding Instance, and Report.
    `website_count` becomes 0 because it counts non-archived websites; the
    websites remain reachable with `status=archived`.
    """
    options = payload or ArchiveProjectRequest()
    item = await ProjectService(session).archive(
        project_id, user.id, archive_websites=options.archive_websites
    )
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


@router.post("/{project_id}/restore", response_model=ProjectResponse, summary="Restore")
async def restore_project(
    project_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    payload: RestoreProjectRequest | None = None,
) -> ProjectResponse:
    """Restore an archived project — §12.2.

    Websites archived by the project archival are restored; websites archived
    individually beforehand stay archived, "so restoration does not resurrect
    something the user removed deliberately".
    """
    options = payload or RestoreProjectRequest()
    item = await ProjectService(session).restore(
        project_id, user.id, restore_websites=options.restore_websites
    )
    response.headers["ETag"] = _etag(item.project)
    return _response(item)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete a project",
)
async def delete_project(
    project_id: UUID,
    payload: DeleteProjectRequest,
    user: ActiveUser,
    session: SessionDep,
) -> Response:
    """Soft-delete a project — §12.3.

    REQUIRES A BODY, unusually for DELETE. §12.3 mandates a `confirmation`
    field equal to the project's slug: "Requiring the user to type an
    identifier makes accidental deletion of the wrong project substantially
    harder — a plain confirmation dialogue does not."

    Deletion is soft. Scan Sessions, Finding Instances, and Reports are
    preserved (§12.4), and the project's websites are archived rather than
    removed.
    """
    await ProjectService(session).delete(project_id, user.id, confirmation=payload.confirmation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Summary ───────────────────────────────────────────────────────────


@router.get(
    "/{project_id}/summary",
    response_model=ProjectSummaryResponse,
    summary="Project security summary",
)
async def project_summary(
    project_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> Any:
    """Security summary for one project — §9.

    `Cache-Control: private, max-age=60` per §9.3. PRIVATE because the payload
    is tenant data: a shared cache holding it would be a cross-tenant leak.
    Sixty seconds is short enough that a dashboard reflects a completed scan
    promptly, and long enough that a reload does not re-aggregate.

    SHAPE-COMPLETE, VALUES PARTIAL in Step 6. The `websites` block is real;
    security, findings, activity, and trend return the documented EMPTY-PROJECT
    values (§9.6) because §9.4 sources them from denormalized website columns
    that arrive with the Websites module. Scores are `null`, never `0`.
    """
    response.headers["Cache-Control"] = "private, max-age=60"
    return await ProjectService(session).summary(project_id, user.id)


__all__ = ["router"]
