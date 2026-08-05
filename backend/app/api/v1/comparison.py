"""Scan comparison endpoints — docs/04_API/scans.md §11.

PURPOSE
    Expose "what changed between these two scans?".

RESPONSIBILITIES
    HTTP translation. Every decision belongs to `VerificationEngine`.

ARCHITECTURE DECISIONS

    THE DOCUMENTED ROUTE IS CANONICAL, AND THE BRIEF'S TWO ARE ALIASES.
    §11.2 specifies `GET /scans/{scan_id}/comparison?against={other_id}`. The Step 24 brief
    asks for `GET /scans/{id}/verification` and `GET /scans/{old}/compare/{new}`.

    All three are registered and all three call one service method, because §11.1's whole
    argument for computing comparison server-side is that "one implementation guarantees
    the dashboard and the report agree" — and three implementations of one comparison would
    be exactly the disagreement it warns about. The documented path is in the published
    OpenAPI document; the brief's two are hidden, the same resolution Step 8 used for
    `/verification/token` and Step 9 for `/scans/{id}/retry`. Recorded in `ROADMAP.md`.

    `/compare/{new}` READS OLD-THEN-NEW; THE OTHERS READ CURRENT-THEN-BASELINE.
    The brief's path is `{old}/compare/{new}`, so the scan in the path prefix is the
    BASELINE and the one in the suffix is the current scan — the opposite of §11.2, where
    the path scan is current and `against` is the baseline. The alias swaps them, so a
    comparison of the same two scans returns the same answer whichever route asked for it.
    Getting this backwards would report every fix as a regression.

    `GET` ONLY, AND NOTHING IS STORED.
    A comparison is a pure function of two immutable scans, so there is nothing to create,
    update or delete. Its cacheability follows from the same fact: §11.3's documented
    `private, max-age=300` is safe because a cached comparison of two completed scans can
    never be stale-but-wrong.

SECURITY CONSIDERATIONS
    * Both scans are ownership-checked, not only the one in the path — otherwise a caller
      could compare their own scan against another tenant's and read their findings out of
      the `resolved` and `introduced` groups.
    * An unowned or unknown scan returns 404, never 403.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, SessionDep
from app.schemas.comparison import ComparisonResponse
from app.services.scan_comparison import ScanComparisonService

logger = get_logger(__name__)

router = APIRouter(prefix="/scans", tags=["comparison"])

#: §11.3's documented cache policy. Both scans are immutable, so a cached comparison can
#: never be stale-but-wrong.
COMPARISON_CACHE = "private, max-age=300"


@router.get(
    "/{scan_id}/comparison",
    response_model=ComparisonResponse,
    summary="Compare a scan against a baseline",
)
async def get_comparison(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    against: Annotated[
        UUID | None,
        Query(description="Baseline scan. Defaults to the previous completed scan — §11.2."),
    ] = None,
    include_timeline: Annotated[bool, Query()] = True,
) -> ComparisonResponse:
    """§11 — what changed between two scans.

    THE BASELINE DEFAULTS TO THE PREVIOUS COMPLETED SCAN of the same website (§11.2), so a
    client asking "what changed since last time" does not have to find last time itself.

    A rule that did not RUN in the current scan is reported in `rules_no_longer_available`,
    never as resolved. §11.5: "Silently reporting a removed rule as a fix would tell the
    user they solved a problem they never touched." This is the normal case when the current
    scan is a verification scan, which runs one rule.
    """
    payload = await ScanComparisonService(session).compare(
        current_scan_id=scan_id,
        owner_id=user.id,
        baseline_scan_id=against,
        include_timeline=include_timeline,
    )
    response.headers["Cache-Control"] = COMPARISON_CACHE
    return ComparisonResponse.model_validate(payload)


@router.get(
    "/{scan_id}/verification",
    response_model=ComparisonResponse,
    summary="Verification result for a scan (alias of /comparison)",
    include_in_schema=False,
)
async def get_verification(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    against: Annotated[UUID | None, Query()] = None,
) -> ComparisonResponse:
    """The Step 24 brief's `/verification`. Identical to `/comparison`.

    Hidden from OpenAPI because §11.2's path is the published contract — see the module
    docstring. The payload carries `verified`, which is the question this name asks: was
    something fixed, and was nothing new introduced.
    """
    return await get_comparison(
        scan_id, user, session, response, against=against, include_timeline=True
    )


@router.get(
    "/{baseline_scan_id}/compare/{current_scan_id}",
    response_model=ComparisonResponse,
    summary="Compare two scans explicitly (alias of /comparison)",
    include_in_schema=False,
)
async def compare_two(
    baseline_scan_id: UUID,
    current_scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ComparisonResponse:
    """The Step 24 brief's `/{old}/compare/{new}`.

    NOTE THE ORDER. The brief's path is old-then-new, so the PREFIX is the baseline and the
    SUFFIX is the current scan — the opposite of §11.2, where the path scan is current. The
    two are swapped here so both routes give the same answer for the same pair; reversing
    them would report every fix as a regression and every regression as a fix.
    """
    payload = await ScanComparisonService(session).compare(
        current_scan_id=current_scan_id,
        owner_id=user.id,
        baseline_scan_id=baseline_scan_id,
    )
    response.headers["Cache-Control"] = COMPARISON_CACHE
    return ComparisonResponse.model_validate(payload)


__all__ = ["router"]
