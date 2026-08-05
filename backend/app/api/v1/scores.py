"""`/score` endpoints — the Step 22 brief's three routes.

PURPOSE
    Expose the stored security score for a scan, a website and a project.

RESPONSIBILITIES
    HTTP translation. Every value was computed at scan time by `ScoreEngine`; this
    reads it.

ARCHITECTURE DECISIONS

    THREE ROUTES ON THREE ROUTERS, REGISTERED AFTER THEIR PARENTS.
    `/scans/{id}/score`, `/websites/{id}/score` and `/projects/{id}/score` are nested
    under resources whose routers already exist, so each gets its own prefixed router
    registered afterwards — the same pattern `verification.py` and the findings nested
    collections use. Starlette matches in registration order and none of these paths
    overlaps an existing one.

    A DIVERGENCE, STATED: none of the three appears in `scans.md` §4, `websites.md` §4
    or `projects.md` §4's endpoint lists. The documented surfaces for this data are
    `GET /scans/{id}/summary` (§12), `GET /websites/{id}/overview` (§11) and
    `GET /projects/{id}/summary` (§9), each of which returns the score inside a larger
    payload that also carries AI narrative, infrastructure detail or activity counts.

    The brief asks for a score-only surface, and it is a reasonable one: a score card
    needs neither an AI summary nor a certificate expiry. So these are registered as
    additive routes returning a SUBSET of documented fields under their documented
    names — a client can move between the two without remapping anything — and the
    larger documented payloads remain for Steps 23 and 24 to build. Recorded in
    `ROADMAP.md`.

    THEY ARE `GET`-ONLY, AND THERE IS NO WAY TO SET A SCORE.
    A score is a computed property of an immutable scan. `ADR-010` makes a completed
    scan immutable and the absence of any write route is how that holds — the same
    enforcement `scans.md` §4 uses for the scan itself.

    A NEVER-SCANNED RESOURCE RETURNS 200 WITH NULLS, NOT 404.
    The website exists; it has no measurement. `websites.md` §11.4 shows exactly this
    payload, and returning 404 would make "not yet scanned" indistinguishable from
    "not yours".

SECURITY CONSIDERATIONS
    * Every route requires the authenticated owner; an unowned id returns 404.
    * `Cache-Control` follows `scans.md` §12.3's `private, max-age=300` for a scan
      score, which is immutable, and `websites.md` §11.3's `max-age=60` for the
      website and project views, whose latest scan can change.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response

from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, SessionDep
from app.schemas.score import (
    ProjectScoreResponse,
    ScanScoreResponse,
    WebsiteScoreResponse,
)
from app.services.score import ScoreService

logger = get_logger(__name__)

scan_router = APIRouter(prefix="/scans", tags=["scores"])
website_router = APIRouter(prefix="/websites", tags=["scores"])
project_router = APIRouter(prefix="/projects", tags=["scores"])

#: §12.3's documented cache policy for a scan score. Immutable data, so a cached copy
#: can never be stale-but-wrong.
IMMUTABLE_CACHE = "private, max-age=300"
#: §11.3's policy for a view whose underlying scan can change.
CURRENT_CACHE = "private, max-age=60"


@scan_router.get(
    "/{scan_id}/score",
    response_model=ScanScoreResponse,
    summary="Security score for one scan",
)
async def get_scan_score(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ScanScoreResponse:
    """One scan's stored score, grade, category breakdown and recommendations.

    SERVED FROM THE SNAPSHOT, NEVER RECOMPUTED. A scan scored under algorithm `1.0.0`
    keeps reporting what `1.0.0` produced, which is what `scan_sessions.md` §8's
    versioning exists for and what makes a report regenerated months later match the
    one the customer first read.

    A scan that failed, timed out, or completed before Step 22 returns nulls and an
    empty breakdown. A score of `0` would claim a measurement that was never taken.
    """
    payload = await ScoreService(session).scan_score(scan_id, user.id)
    response.headers["Cache-Control"] = IMMUTABLE_CACHE
    return ScanScoreResponse.model_validate(payload)


@website_router.get(
    "/{website_id}/score",
    response_model=WebsiteScoreResponse,
    summary="Current security score for a website",
)
async def get_website_score(
    website_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> WebsiteScoreResponse:
    """The website's current score — its latest completed FULL scan, plus the trend.

    FULL SCANS ONLY. A verification scan runs one rule (`RULE_ENGINE.md` §18), so its
    score describes one rule rather than the site; treating it as current would report
    a website that verified a single header fix as having collapsed. Its outcome
    reaches the user through the lifecycle of the findings it confirmed instead.
    """
    payload = await ScoreService(session).website_score(website_id, user.id)
    response.headers["Cache-Control"] = CURRENT_CACHE
    return WebsiteScoreResponse.model_validate(payload)


@project_router.get(
    "/{project_id}/score",
    response_model=ProjectScoreResponse,
    summary="Aggregate security score for a project",
)
async def get_project_score(
    project_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ProjectScoreResponse:
    """The project's aggregate score — `projects.md` §9.3's `security` object.

    UNWEIGHTED, per §9.5: "Each website contributes equally. Weighting by traffic or
    importance would require data InspectWP does not have, and an invented weighting
    would misrepresent risk."

    WEBSITES NEVER SCANNED ARE EXCLUDED AND COUNTED SEPARATELY, per §9.5: "Including
    them as zero would show a portfolio as critically insecure when it is merely
    incompletely onboarded — a false alarm that erodes trust in the score."
    """
    payload = await ScoreService(session).project_score(project_id, user.id)
    response.headers["Cache-Control"] = CURRENT_CACHE
    return ProjectScoreResponse.model_validate(payload)


__all__ = ["project_router", "scan_router", "website_router"]
