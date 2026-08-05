"""Score response schemas — the Step 22 brief's three endpoints.

PURPOSE
    Define the wire contract for `/score` on a scan, a website and a project.

ARCHITECTURE DECISIONS

    THE DOCUMENTED FIELD NAMES ARE THE CONTRACT.
    `scans.md` §12.3 names the score object's fields (`security_score`, `grade`,
    `risk_level`, `algorithm_version`) and §12.5 names the category rows
    (`category`, `score`, `weight`, `findings`). `websites.md` §11.3 names the trend
    fields and `projects.md` §9.3 the aggregate ones. All are unchanged; the Step 22
    brief's additions sit beside them.

    `score_version` AND `algorithm_version` ARE BOTH RETURNED, from one value. The
    brief asks for the first and §12.3 documents the second. Returning both from a
    single field means a client written against either finds what it expects, and the
    two can never disagree — which two independently-populated fields eventually
    would.

    NESTED ROWS ARE TYPED AS DICTS, DELIBERATELY.
    A `CategoryScoreRow` model would be a second declaration of a shape that is
    already fixed by `scoring/serializer.py`, and the two would drift. The same
    choice `ScanResponse.failure` makes, and `GET /scans/{id}/status` makes for its
    whole payload.

    NULLS, NEVER ZEROS, FOR AN UNMEASURED SCORE.
    `websites.md` §11.4: "A score of `0` means 'scanned and catastrophic'. A score of
    `null` means 'not yet scanned'. Conflating them would show a newly onboarded site
    as the least secure asset in the portfolio." Every score field here is optional
    for that reason, and a never-scanned website returns 200 with nulls rather than
    404 — the resource exists, it simply has no measurement.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ScoreObject(BaseModel):
    """The score itself — `scans.md` §12.3's `score` object, extended."""

    model_config = ConfigDict(extra="forbid")

    security_score: int | None = Field(default=None, ge=0, le=100)
    grade: str | None = None
    #: `EXECUTIVE_REPORT.md` §7.1 — "A grade without its scale is uninterpretable to
    #: a first-time reader."
    grade_label: str | None = None
    risk_level: str | None = None
    algorithm_version: str | None = None
    #: The Step 22 brief's name for `algorithm_version`. Same value.
    score_version: str | None = None
    #: The bands, returned so no client hardcodes them.
    scale: list[dict[str, Any]] = Field(default_factory=list)


class ScanScoreResponse(BaseModel):
    """`GET /scans/{id}/score`.

    Served entirely from the stored snapshot — the columns plus
    `rule_execution_summary.score`. Nothing is recomputed, so a scan scored under
    `1.0.0` keeps reporting what `1.0.0` produced.
    """

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID
    website_id: UUID | None = None
    scan_number: int | None = None
    completed_at: datetime | None = None
    score: ScoreObject
    category_scores: list[dict[str, Any]] = Field(default_factory=list)
    findings: dict[str, int] = Field(default_factory=dict)
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    trend: dict[str, Any] | None = None
    computed_at: datetime | None = None


class WebsiteScoreResponse(ScanScoreResponse):
    """`GET /websites/{id}/score`.

    The same shape as a scan's score, because it IS one — the latest completed full
    scan's. `websites.md` §11.4: "All values derive from the latest completed scan."
    Returning a different shape for the same data would make a client parse two
    payloads to render one card.

    A website with no completed full scan returns 200 with `scan_id: null` and a null
    score. The website exists; it has no measurement.
    """

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID | None = None  # type: ignore[assignment]
    website_id: UUID


class ProjectScoreResponse(BaseModel):
    """`GET /projects/{id}/score` — `projects.md` §9.3's `security` object.

    `average_security_score` IS UNWEIGHTED (§9.5) and websites never scanned are
    EXCLUDED and counted separately, because "including them as zero would show a
    portfolio as critically insecure when it is merely incompletely onboarded".
    """

    model_config = ConfigDict(extra="forbid")

    scope: str
    scope_id: UUID
    websites: dict[str, int]
    security: dict[str, Any]
    findings: dict[str, int]
    trend: dict[str, Any] | None = None
    computed_at: datetime | None = None


__all__ = [
    "ProjectScoreResponse",
    "ScanScoreResponse",
    "ScoreObject",
    "WebsiteScoreResponse",
]
