"""`/security-checks` — the published rule catalog.

PURPOSE
    `docs/04_API/knowledge_base.md` §6: browse the catalog, retrieve one rule,
    summarise the categories.

RESPONSIBILITIES
    HTTP translation and cache headers. `CatalogService` assembles every payload.

ARCHITECTURE DECISIONS

    `/categories` IS DECLARED BEFORE `/{rule_id}`, AND THE ORDER IS LOAD-BEARING.
    Starlette matches routes in registration order, and `/{rule_id}` matches the
    literal string `categories`. Declared the other way round, `GET
    /security-checks/categories` would look up a rule whose `rule_id` is
    `CATEGORIES`, find none, and return `404` — a bug that looks like a missing
    endpoint rather than a routing mistake, which is why it gets a comment at the
    route rather than a note in a docstring nobody reads while debugging.

    PUBLIC, WITH NO AUTHENTICATION DEPENDENCY AT ALL.
    §58 and `AUTHENTICATION.md` §14 make these routes unauthenticated. The absence
    of `ActiveUser` is the enforcement; §60's reasoning is that the catalog is
    "published capability documentation: a prospective customer evaluating
    InspectWP should be able to see exactly which checks it performs."

    `public, max-age=3600`, FROM §6.5's OWN EXAMPLE.
    `public` — not `private` — because there is no per-caller variation: the same
    bytes are correct for every client, authenticated or not, so a CDN or a shared
    proxy caching them is a benefit rather than a leak. This is the one family of
    endpoints in the API where that is true, and it is true precisely because §62
    guarantees no tenant data is reachable.

SECURITY CONSIDERATIONS
    * No ownership dimension exists on this resource, so there is nothing to
      authorize. §62: "Neither resource contains a finding, a website, or a score."
    * `internal_notes` is not in the response schema, per §192.
    * The catalog is deliberately enumerable — §180. That is a decision about
      published documentation, not an oversight about tenant data.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.logging import get_logger
from app.dependencies.auth import SessionDep
from app.schemas.catalog import (
    CategoryCollection,
    SecurityCheckResponse,
)
from app.services.catalog import CatalogService

logger = get_logger(__name__)

router = APIRouter(prefix="/security-checks", tags=["catalog"])

#: §6.5's documented policy. Shared-cacheable because the response does not vary
#: by caller — see the module docstring.
PUBLIC_CACHE = "public, max-age=3600"


@router.get(
    "/categories",
    response_model=CategoryCollection,
    summary="List rule categories with counts",
)
async def list_categories(session: SessionDep, response: Response) -> CategoryCollection:
    """§6.5 — every category, with rule counts and a severity breakdown.

    DECLARED FIRST. See the module docstring: `/{rule_id}` below would otherwise
    match the literal `categories` and return `404`.

    A CATEGORY WITH NO RULES IS LISTED WITH `rule_count: 0` rather than omitted.
    Four rule packs are specified and unbuilt, and a client that receives five
    categories has no way to know two are missing — while `0` says so plainly.
    """
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return CategoryCollection(data=await CatalogService(session).categories())


@router.get(
    "",
    response_model=list[SecurityCheckResponse],
    summary="List the rule catalog",
)
async def list_security_checks(
    session: SessionDep, response: Response
) -> list[SecurityCheckResponse]:
    """§6 — the whole catalog.

    UNPAGINATED, DELIBERATELY. The catalog grows by release rather than by user
    action and is bounded by how many rules exist. It is also the one collection
    where a truncated response actively misleads: a first page reads as "these are
    all the checks InspectWP performs", and a prospective customer has no reason to
    suspect a cursor.
    """
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return await CatalogService(session).list_all()


@router.get(
    "/{rule_id}",
    response_model=SecurityCheckResponse,
    summary="Retrieve one rule",
)
async def get_security_check(
    rule_id: str, session: SessionDep, response: Response
) -> SecurityCheckResponse:
    """§5.3 — addressed by `rule_id`, e.g. `HDR-001`, not by UUID.

    §180 makes this an explicit exception to `ADR-005`: "UUIDs exist to prevent
    enumeration of tenant data; a rule catalog is published documentation that is
    meant to be enumerable." Using a UUID here would create a second identifier
    for something already named in `SCANNER_CATALOG.md`, in findings, and in
    customer conversations.
    """
    payload = await CatalogService(session).get(rule_id)
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return payload


__all__ = ["router"]
