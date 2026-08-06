"""`/api/v1/admin` — administrator endpoints.

PURPOSE
    `users.md` §10 and `knowledge_base.md` §10: account lifecycle, rule
    administration, Knowledge Base authoring.

RESPONSIBILITIES
    HTTP translation. `AdminService` owns every decision, including the ones that
    look like validation — a schema cannot know who is calling, and half the rules
    here are about that.

ARCHITECTURE DECISIONS

    EVERY ROUTE IN THIS MODULE REQUIRES `AdminUser`, AND NONE OF THEM READS TENANT
    DATA. `users.md` §494 draws the line: administrator capability "does not
    include reading a customer's projects, websites, findings, or reports.
    `AUTHENTICATION.md` §13.1 states that administrators do not bypass ownership
    resolution for tenant data, and support access is a deliberate Phase 3 decision
    rather than an accidental default."

    That is why there is no `GET /admin/projects` and no `GET /admin/findings`
    here, and why their absence is worth a paragraph: an administrator endpoint
    that returned a customer's findings would be a one-line addition and a
    fundamental change to what this product promises.

    THE ROUTER IS SEPARATE RATHER THAN MIXED INTO `users.py` AND `catalog.py`.
    Every path under `/admin` carries the same authorization requirement, and
    keeping them in one file makes that checkable by reading one module rather than
    by trusting that no route in three files forgot its dependency.

    `/admin/security-checks/{rule_id}` DECLARES NO CREATE AND NO DELETE, and the
    omission is the enforcement. `knowledge_base.md` §640: `manifest.yaml` is the
    source of truth and rules are registered by the Rule Registry, so "a rule
    created through the API would have no detector". §643: rules are never
    physically deleted — "The API offers no delete method, so that constraint
    cannot be violated."

SECURITY CONSIDERATIONS
    * `AdminUser` resolves the role from the access token on every request. A role
      changed by another administrator takes effect at the next request, because
      the claim is re-read rather than cached.
    * Every mutation logs the actor. §10.3's mandatory `note` is what makes the log
      answer "why" six months later.
    * Nothing here can set a password or mint a token for another account.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.logging import get_logger
from app.dependencies.auth import AdminUser, SessionDep
from app.schemas.admin import (
    AdminActionResponse,
    AdminUserPatch,
    AdminUserSummary,
    ArticleCreate,
    ArticlePatch,
    DeprecateRequest,
    PublishRequest,
    ReinstateRequest,
    RuleAdminPatch,
    SuspendRequest,
)
from app.schemas.common import CollectionResponse, Pagination
from app.services.admin import AdminService

logger = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


def _no_store(response: Response) -> None:
    """Administrator responses are never cached.

    They carry other people's email addresses and account states — the definition
    of what should not sit in a shared or disk cache. The public catalog is
    cacheable precisely because it carries none of this.
    """
    response.headers["Cache-Control"] = "no-store"


# ── Accounts — users.md §10 ───────────────────────────────────────────


@router.get(
    "/users",
    response_model=CollectionResponse[AdminUserSummary],
    summary="List accounts",
)
async def list_users(
    admin: AdminUser,
    session: SessionDep,
    response: Response,
    status: Annotated[str | None, Query(description="Filter by account status.")] = None,
    role: Annotated[str | None, Query(description="Filter by role.")] = None,
    q: Annotated[str | None, Query(description="Search email and display name.")] = None,
    sort: Annotated[str | None, Query(description="Default `-created_at`.")] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> CollectionResponse[AdminUserSummary]:
    """§10.1 — every account, newest first.

    CURSOR PAGINATION, LIKE EVERY OTHER COLLECTION. `ADR-016` rejects offset
    pagination and `paginate()` offers no offset parameter, so this route could not
    have drifted even if it wanted to.

    FILTERS ARE APPLIED SERVER-SIDE, which for an administrator screen is not a
    performance nicety: a client-side filter over one page of a growing account
    table would report "3 suspended accounts" when it means "3 on this page".
    """
    filters: dict[str, object] = {}
    if status:
        filters["status"] = status
    if role:
        filters["role"] = role
    if q:
        filters["q"] = q

    summaries, page = await AdminService(session).list_users(
        filters=filters or None, sort=sort, cursor=cursor, limit=limit
    )
    _no_store(response)
    logger.info("admin.users_listed", actor_id=str(admin.id), returned=len(summaries))
    return CollectionResponse[AdminUserSummary](
        data=summaries,
        pagination=Pagination(
            limit=page.limit,
            has_more=page.has_more,
            next_cursor=page.next_cursor,
        ),
    )


@router.get(
    "/users/{user_id}",
    response_model=AdminUserSummary,
    summary="Read one account",
)
async def get_user(
    user_id: UUID, admin: AdminUser, session: SessionDep, response: Response
) -> AdminUserSummary:
    """§10.2 — the same representation the list returns."""
    payload = await AdminService(session).get_user(user_id)
    _no_store(response)
    logger.info("admin.user_read", actor_id=str(admin.id), user_id=str(user_id))
    return payload


@router.patch(
    "/users/{user_id}",
    response_model=AdminUserSummary,
    summary="Change role or status",
)
async def update_user(
    user_id: UUID,
    payload: AdminUserPatch,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminUserSummary:
    """§10.3 — change a role, a status, or both.

    SELF-DEMOTION AND SELF-SUSPENSION RETURN 409. §10.3: "This prevents the
    platform from being left with no administrator through a single mistaken
    request." The check belongs to the service because it needs the caller.
    """
    result = await AdminService(session).update_user(user_id=user_id, actor=admin, patch=payload)
    _no_store(response)
    return result


@router.post(
    "/users/{user_id}/suspend",
    response_model=AdminUserSummary,
    summary="Suspend an account",
)
async def suspend_user(
    user_id: UUID,
    payload: SuspendRequest,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminUserSummary:
    """§10.4 — suspend, revoke, and cancel queued work.

    THE SUSPENDED USER IS SIGNED OUT IMMEDIATELY, not within one access-token
    lifetime. Refresh families are revoked and every session `sid` is deny-listed —
    a suspension that leaves the user working for another fifteen minutes is not a
    suspension.

    QUEUED SCANS ARE CANCELLED; RUNNING ONES ARE NOT. §10.4: "running scans
    complete and are preserved."
    """
    result = await AdminService(session).suspend_user(user_id=user_id, actor=admin, payload=payload)
    _no_store(response)
    return result


@router.post(
    "/users/{user_id}/reinstate",
    response_model=AdminUserSummary,
    summary="Reinstate a suspended account",
)
async def reinstate_user(
    user_id: UUID,
    payload: ReinstateRequest,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminUserSummary:
    """§10.4 — restore `status` to `active`.

    THE USER MUST SIGN IN AGAIN. §10.4 says so, and there is nothing else this
    could do: the refresh families were revoked, and un-revoking a credential is
    not an operation this system has.
    """
    result = await AdminService(session).reinstate_user(
        user_id=user_id, actor=admin, note=payload.note
    )
    _no_store(response)
    return result


# ── Rules — knowledge_base.md §10.1 ───────────────────────────────────


@router.patch(
    "/security-checks/{rule_id}",
    response_model=AdminActionResponse,
    summary="Enable, disable, or change a rule's status",
)
async def update_rule(
    rule_id: str,
    payload: RuleAdminPatch,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminActionResponse:
    """§10.1 — the only write this API offers on a rule.

    IT TAKES EFFECT ON THE NEXT SCAN AND CHANGES NOTHING HISTORICAL. §10.1: "It
    never alters historical findings, which continue to reference the rule and its
    version." A disabled rule whose past findings disappeared would rewrite every
    report that cited them.
    """
    check = await AdminService(session).update_rule(rule_id=rule_id, actor=admin, patch=payload)
    _no_store(response)
    return AdminActionResponse(
        message="Rule updated.",
        resource_id=check.rule_id,
        status=check.status.value,
    )


# ── Knowledge Base authoring — knowledge_base.md §10.2–§10.4 ──────────


@router.post(
    "/knowledge-base",
    response_model=AdminActionResponse,
    status_code=201,
    summary="Create a draft article",
)
async def create_article(
    payload: ArticleCreate,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminActionResponse:
    """§10.2 — always a draft.

    `status` IS NOT ACCEPTED FROM THE CALLER. A request that could post
    `status: published` would bypass the review §10.3 exists to enforce, so the
    field is absent from the schema rather than validated away.
    """
    article = await AdminService(session).create_article(actor=admin, payload=payload)
    _no_store(response)
    return AdminActionResponse(
        message="Draft created.",
        resource_id=article.kb_id,
        status=article.status.value,
    )


@router.patch(
    "/knowledge-base/{kb_id}",
    response_model=AdminActionResponse,
    summary="Update a draft",
)
async def update_article(
    kb_id: str,
    payload: ArticlePatch,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
    version: Annotated[str | None, Query(description="Defaults to the newest version.")] = None,
) -> AdminActionResponse:
    """§10.3 — a draft only.

    A PUBLISHED VERSION RETURNS 409, and the message names the version-creation
    path. §10.3: "This is what makes the `immutable` cache directive in §9
    truthful, and what makes historical version references trustworthy." The public
    read endpoint really does serve pinned versions as `immutable`; an editable
    published article would make that header a lie for every cache that honoured it.
    """
    article = await AdminService(session).update_article(
        kb_id=kb_id, version=version, actor=admin, patch=payload
    )
    _no_store(response)
    return AdminActionResponse(
        message="Draft updated.",
        resource_id=article.kb_id,
        status=article.status.value,
    )


@router.post(
    "/knowledge-base/{kb_id}/publish",
    response_model=AdminActionResponse,
    summary="Publish a draft version",
)
async def publish_article(
    kb_id: str,
    payload: PublishRequest,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
    version: Annotated[str | None, Query(description="Defaults to the newest version.")] = None,
) -> AdminActionResponse:
    """§10.3 — publish, and deprecate the version it supersedes.

    `reviewed_by` MUST BE A DIFFERENT ADMINISTRATOR. §717: "Security guidance is
    exactly the kind of content where a second reader catches an error that would
    otherwise reach every customer, and requiring a distinct reviewer enforces that
    rather than trusting it." The service also checks that the reviewer EXISTS and
    is an administrator — a `reviewed_by` pointing at a random UUID satisfies
    "differs from the publisher" while providing no review at all.
    """
    article = await AdminService(session).publish_article(
        kb_id=kb_id, version=version, actor=admin, payload=payload
    )
    _no_store(response)
    return AdminActionResponse(
        message="Article published.",
        resource_id=article.kb_id,
        status=article.status.value,
    )


@router.post(
    "/knowledge-base/{kb_id}/deprecate",
    response_model=AdminActionResponse,
    summary="Deprecate a version",
)
async def deprecate_article(
    kb_id: str,
    payload: DeprecateRequest,
    admin: AdminUser,
    session: SessionDep,
    response: Response,
) -> AdminActionResponse:
    """§10.4 — retire a version without removing it.

    A DEPRECATED VERSION REMAINS RETRIEVABLE, per §10.4 and `relationships.md` §15:
    older versions must "remain available for historical findings". This changes a
    status and deletes nothing, which is what stops every report citing it from
    breaking.
    """
    article = await AdminService(session).deprecate_article(
        kb_id=kb_id, actor=admin, payload=payload
    )
    _no_store(response)
    return AdminActionResponse(
        message="Version deprecated.",
        resource_id=article.kb_id,
        status=article.status.value,
    )


__all__ = ["router"]
