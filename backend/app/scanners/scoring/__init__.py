"""Security Score Engine — findings become a score, a grade and a ranked action list.

WHAT IS HERE
    The layer after the Findings Engine. `RULE_ENGINE.md` §3 puts the Score Calculator
    between the Knowledge Base and the Scan Artifact, and this is it.

THE PIPELINE, IN THE ORDER THE STEP 22 BRIEF SPECIFIES

        FindingInstance rows
            |
        engine.py         status filtering, deduplication, lookups
            |
        categories.py     grouped by category; which categories were ASSESSED
            |
        weights.py        severity penalties and category weights, versioned
            |
        calculator.py     category scores, then the weighted overall score
            |
        grading.py        letter grade and risk level
            |
        calculator.py     the priority ranking behind the recommendations
            |
        engine.py         ScoreResult -> columns + the stored breakdown

    `history.py` and `trend.py` are the time dimension; `serializer.py` turns a
    stored score into an API payload.

THE THREE DECISIONS EVERYTHING ELSE FOLLOWS FROM

    1. AN UNASSESSED CATEGORY IS EXCLUDED, NOT SCORED 100.
       Four of the nine categories have no rules yet, and SSL/TLS alone carries a
       documented weight of 0.25. If a category with no rules scored full marks for
       having no findings, the four unbuilt packs would together hand every site 65%
       of a perfect score for nothing.

       `00_PROJECT_VISION.md` §4 forbids exaggeration and
       `HALLUCINATION_PREVENTION.md` §4.5 forbids asserting that a site is secure.
       Scoring an unchecked category 100 is that assertion, written as arithmetic.

    2. THE ALGORITHM IS VERSIONED AS ONE OBJECT, AND VERSIONS ARE APPEND-ONLY.
       `scan_sessions.md` §8 requires it and `scans.md` §12.5 records
       `algorithm_version` so "a historical score remains interpretable after the
       algorithm changes". A version covers every weight, factor and flag together,
       because a partially versioned algorithm reproduces a number from the wrong
       inputs — which looks right and is not.

    3. THE SCORE IS COMPUTED ONCE AND STORED; THE API NEVER RECOMPUTES IT.
       Overall score, grade, risk level and version go to columns; the category
       breakdown and the ranked recommendations go to
       `rule_execution_summary.score`. `finding_instances.md` §11: "Historical
       reports must always display the stored snapshot rather than recalculating risk
       using newer rules."

WHAT THIS PACKAGE MUST NEVER DO
    * Call AI. The Step 22 brief forbids it twice, `ADR-015` keeps AI out of
      detection, and `test_no_ai_in_the_scoring_package` asserts it against the
      source rather than trusting review.
    * Read the clock. Every window takes `now` as a parameter, so the same inputs
      always produce the same output.
    * Modify a finding. Scoring reads; the lifecycle belongs to the Findings Engine.
    * Recompute a historical score under a newer algorithm.

FUTURE INTEGRATION
    Step 23's dashboard and Step 24's reports read the stored snapshot through
    `serializer.py`. The AI layer is given the ranking and asked only to phrase it —
    `RISK_PRIORITIZATION.md` §9.1 — never to compute it.
"""

from app.scanners.scoring.calculator import (
    CategoryScore,
    PriorityInput,
    PriorityScore,
    ScoreBreakdown,
    build_breakdown,
    rank,
)
from app.scanners.scoring.categories import CategoryAssessment, assess
from app.scanners.scoring.engine import (
    MAX_RECOMMENDATIONS,
    ScoreEngine,
    ScoreResult,
)
from app.scanners.scoring.exceptions import (
    InvalidWeightsError,
    ScoringError,
    UnknownScoreVersionError,
)
from app.scanners.scoring.grading import GRADE_SCALE, grade_for, risk_level_for
from app.scanners.scoring.history import ScoreHistory, ScorePoint
from app.scanners.scoring.serializer import portfolio_payload, score_payload
from app.scanners.scoring.trend import ScoreTrend, TrendDirection
from app.scanners.scoring.weights import (
    CURRENT_SCORE_VERSION,
    SCORING_VERSIONS,
    ScoringConfig,
    config_for,
)

__all__ = [
    "CURRENT_SCORE_VERSION",
    "GRADE_SCALE",
    "MAX_RECOMMENDATIONS",
    "SCORING_VERSIONS",
    "CategoryAssessment",
    "CategoryScore",
    "InvalidWeightsError",
    "PriorityInput",
    "PriorityScore",
    "ScoreBreakdown",
    "ScoreEngine",
    "ScoreHistory",
    "ScorePoint",
    "ScoreResult",
    "ScoreTrend",
    "ScoringConfig",
    "ScoringError",
    "TrendDirection",
    "UnknownScoreVersionError",
    "assess",
    "build_breakdown",
    "config_for",
    "grade_for",
    "portfolio_payload",
    "rank",
    "risk_level_for",
    "score_payload",
]
