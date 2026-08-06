"""`/knowledge-base` — published security guidance.

PURPOSE
    `docs/04_API/knowledge_base.md` §8: list articles, retrieve the current
    version, list versions, retrieve one version.

RESPONSIBILITIES
    HTTP translation and cache headers. `KnowledgeBaseService` owns the
    published-only rule and every payload.

ARCHITECTURE DECISIONS

    `/versions` IS DECLARED BEFORE `/{kb_id}` FOR THE SAME REASON `/categories` IS
    IN `catalog.py`. Starlette matches in registration order, so the more specific
    paths go first. Here the risk is narrower — `/{kb_id}/versions` cannot be
    confused with `/{kb_id}` — but `/{kb_id}/versions/{version}` and
    `/{kb_id}/versions` must be ordered against each other, and keeping the whole
    family in most-specific-first order is what makes that safe by construction
    rather than by luck.

    THREE DIFFERENT CACHE POLICIES, EACH FROM THE DOCUMENT.
    §8.1 gives the current version `max-age=3600, stale-while-revalidate=86400`;
    §8.2 gives a pinned version `max-age=86400, immutable`; §8.3 gives the version
    list `max-age=3600`. The `immutable` one is the interesting case and it is
    correct: a specific version of an article never changes, because §8.4 makes a
    revision a NEW version rather than an edit. That is what lets a historical
    report render identically years later.

SECURITY CONSIDERATIONS
    * Public and unauthenticated, per §58. §60: the Knowledge Base "is general
      security guidance, not customer data — what HSTS is and how to enable it on
      Nginx belongs to the industry, not to one tenant."
    * Draft and review articles are invisible, and invisible as 404 rather than 403
      (§596). The service enforces this, not this module.
    * `author` is not in the response schema (§355).
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.logging import get_logger
from app.dependencies.auth import SessionDep
from app.schemas.knowledge_base import (
    ArticleSummary,
    KnowledgeBaseArticle,
    VersionCollection,
)
from app.services.knowledge_base import KnowledgeBaseService

logger = get_logger(__name__)

router = APIRouter(prefix="/knowledge-base", tags=["knowledge-base"])

#: §8.1. `stale-while-revalidate` lets a cache serve the previous copy while it
#: refetches, so a published revision propagates without a latency spike.
CURRENT_CACHE = "public, max-age=3600, stale-while-revalidate=86400"
#: §8.2. `immutable` because §8.4 makes a revision a new version, never an edit —
#: so a pinned version genuinely cannot change and a cache never needs to ask.
PINNED_CACHE = "public, max-age=86400, immutable"
#: §8.3. The list changes when a version is published.
LIST_CACHE = "public, max-age=3600"


@router.get(
    "",
    response_model=list[ArticleSummary],
    summary="List published articles",
)
async def list_articles(session: SessionDep, response: Response) -> list[ArticleSummary]:
    """§8 — published articles, metadata only.

    NO REMEDIATION IN THE LIST. An article's remediation object carries hosting
    guidance for up to eleven environments; fifty of them in one response is a
    payload nobody reads. `findings.md` §6 makes the same call for evidence.
    """
    response.headers["Cache-Control"] = LIST_CACHE
    return await KnowledgeBaseService(session).list_articles()


@router.get(
    "/{kb_id}/versions",
    response_model=VersionCollection,
    summary="List every version of an article",
)
async def list_versions(kb_id: str, session: SessionDep, response: Response) -> VersionCollection:
    """§8.3 — what a reader on an old version needs.

    §559: seeing `is_current_version: false` raises the question "is the newer
    version a wording improvement or a substantive change to the remediation" —
    "the difference between ignoring it and acting on it".
    """
    payload = await KnowledgeBaseService(session).list_versions(kb_id)
    response.headers["Cache-Control"] = LIST_CACHE
    return payload


@router.get(
    "/{kb_id}/versions/{version}",
    response_model=KnowledgeBaseArticle,
    summary="Retrieve a specific version",
)
async def get_version(
    kb_id: str, version: str, session: SessionDep, response: Response
) -> KnowledgeBaseArticle:
    """§8.2 — a pinned version, served `immutable`.

    THIS IS THE ENDPOINT THAT MAKES HISTORICAL REPORTS HONEST. §74: findings store
    both `knowledge_base_id` and `knowledge_base_version`, and "an API that could
    only return the current version would break every historical report the moment
    an article was revised."

    A DEPRECATED VERSION IS STILL SERVED, for the same reason. Only draft and
    review are withheld — those were never published.
    """
    payload = await KnowledgeBaseService(session).get_version(kb_id, version)
    response.headers["Cache-Control"] = PINNED_CACHE
    return payload


@router.get(
    "/{kb_id}",
    response_model=KnowledgeBaseArticle,
    summary="Retrieve the current version",
)
async def get_article(kb_id: str, session: SessionDep, response: Response) -> KnowledgeBaseArticle:
    """§8.1 — the current published version of one article."""
    payload = await KnowledgeBaseService(session).get_current(kb_id)
    response.headers["Cache-Control"] = CURRENT_CACHE
    return payload


__all__ = ["router"]
