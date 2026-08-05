"""The arithmetic — category scores, the overall score, and the priority ranking.

PURPOSE
    Every number the score engine produces, computed from inputs it is handed.

RESPONSIBILITIES
    Pure functions. No I/O, no database, no clock, no randomness — which is what
    makes the Step 22 brief's "MUST be deterministic" checkable rather than
    asserted.

THE SCORING FORMULA

    Per category, over the findings that count:

        penalty         = Σ severity_penalty[finding.severity]
        category_score  = max(0, 100 - penalty)

    Overall, over the categories the scan ASSESSED:

        overall = round_half_up( Σ (category_score × weight) / Σ weight )

    `01_PRD.md` §11 requires exactly two properties and both fall out of this:
    "categories contribute weighted scores", and "critical issues reduce the score
    more than medium or low issues".

ARCHITECTURE DECISIONS

    SUBTRACTION, NOT A CURVE. A category starts at 100 and each finding takes points
    away. It is the formula a customer can check by hand from the numbers the API
    returns, which is what `00_PROJECT_VISION.md` §8 means by transparency — and an
    unexplainable score in a security product is a score nobody acts on.

    The consequence is deliberate saturation: three High findings, or seven Mediums,
    take a category to zero. A category cannot be worse than zero, so the twentieth
    finding costs nothing — a real limitation, stated rather than hidden, and the
    reason `finding_count` travels beside every category score. A future `1.1.0` may
    introduce diminishing returns; it will be a new version, not an edit.

    THE DENOMINATOR IS THE ASSESSED WEIGHT, NOT 1.0. See `categories.py`: four
    packs do not exist, and dividing by a constant 1.0 would hand every site the
    weight of every category nobody checked. Renormalising is also what lets the six
    documented weights stay verbatim while three more are added — only ratios
    matter.

    ROUNDING IS HALF-UP AND EXPLICIT. Python's `round()` is half-to-EVEN: `round(0.5)`
    is 0 and `round(1.5)` is 2. For a score that is both surprising and, worse,
    asymmetric — 84.5 would round to 84 (grade B) while 85.5 rounds to 86 (grade B+),
    so two sites half a point apart could land two bands apart. `math.floor(x + 0.5)`
    is monotonic, which a grade boundary requires.

    A SCAN THAT ASSESSED NOTHING SCORES `None`, NEVER 0.
    `scan_sessions.py` already states this for the column and `websites.md` §11.4
    for the payload: "A score of `0` means 'scanned and catastrophic'. A score of
    `null` means 'not yet scanned'. Conflating them would show a newly onboarded
    site as the least secure asset in the portfolio." An unreachable target assesses
    nothing, so it scores `None` — not 0, and not 100.

PERFORMANCE
    Linear in the number of findings, with no allocation beyond the breakdown it
    returns. A scan produces tens of findings; this is microseconds, and it runs in
    a worker after the network phase.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from app.models.enums import Confidence, Exploitability, RuleCategory, Severity
from app.scanners.scoring.categories import CategoryAssessment
from app.scanners.scoring.weights import ScoringConfig, effort_bonus, recurrence_factor

#: The perfect score, and the value a category starts from before penalties.
MAX_SCORE = 100
MIN_SCORE = 0


def round_half_up(value: float) -> int:
    """Round half away from zero. See ARCHITECTURE DECISIONS for why not `round()`.

    Scores are non-negative, so `floor(x + 0.5)` is sufficient and is monotonic
    across every band boundary.
    """
    return math.floor(value + 0.5)


@dataclass(frozen=True, slots=True)
class CategoryScore:
    """One row of `scans.md` §12.5's `category_scores`, plus the inputs behind it."""

    category: RuleCategory
    score: int
    #: The RAW configured weight, as documented. Reported so a client can see the
    #: intended ratio, not only its renormalised share.
    weight: float
    #: The weight's share of the assessed total — what actually multiplied the score.
    #: Present because a reader who multiplies `score × weight` and does not reach
    #: the overall figure would reasonably conclude the API is wrong.
    effective_weight: float
    findings: int
    penalty: int
    assessed: bool
    worst_severity: Severity | None = None

    def contribution(self) -> float:
        """This category's points in the overall score."""
        return self.score * self.effective_weight


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    """The full result of one scoring pass."""

    #: `None` when nothing was assessed — see ARCHITECTURE DECISIONS.
    overall: int | None
    categories: tuple[CategoryScore, ...]
    #: Weight actually available to divide by. Zero means nothing was assessed.
    assessed_weight: float
    scored_findings: int
    excluded_findings: int

    def assessed_categories(self) -> tuple[CategoryScore, ...]:
        return tuple(row for row in self.categories if row.assessed)


def category_penalty(assessment: CategoryAssessment, config: ScoringConfig) -> int:
    """Points subtracted from one category, summed over its findings."""
    total = 0
    for finding in assessment.findings:
        severity = _severity(finding)
        if severity is not None:
            total += config.penalty_for(severity)
    return total


def score_category(assessment: CategoryAssessment, config: ScoringConfig) -> int:
    """One category's 0–100 score.

    An ASSESSED category with no findings scores 100, and that is a real result: every
    rule in it ran and passed. An UNASSESSED category also computes 100 here, which is
    why `overall_score` excludes it by weight rather than by value — a caller reading
    `score` alone must not mistake the second for the first, so `assessed` travels
    with it everywhere.
    """
    return max(MIN_SCORE, MAX_SCORE - category_penalty(assessment, config))


def build_breakdown(
    assessments: Mapping[RuleCategory, CategoryAssessment],
    config: ScoringConfig,
    *,
    excluded_findings: int = 0,
) -> ScoreBreakdown:
    """Score every category, then combine the assessed ones into an overall score."""
    assessed_weight = sum(
        config.weight_for(category)
        for category, assessment in assessments.items()
        if assessment.assessed
    )

    rows: list[CategoryScore] = []
    for category, assessment in assessments.items():
        weight = config.weight_for(category)
        effective = (
            weight / assessed_weight if assessment.assessed and assessed_weight > 0 else 0.0
        )
        rows.append(
            CategoryScore(
                category=category,
                score=score_category(assessment, config),
                weight=round(weight, 4),
                effective_weight=round(effective, 4),
                findings=assessment.finding_count,
                penalty=category_penalty(assessment, config),
                assessed=assessment.assessed,
                worst_severity=assessment.worst_severity(),
            )
        )

    rows.sort(key=lambda row: (-row.weight, row.category.value))

    overall: int | None = None
    if assessed_weight > 0:
        # Computed from the RAW weights over the raw assessed total, not from the
        # rounded `effective_weight` values — rounding those to four places first
        # would let the reported shares fail to sum to 1 and shift the overall
        # score by a point.
        weighted = sum(
            row.score * config.weight_for(row.category) for row in rows if row.assessed
        )
        overall = round_half_up(weighted / assessed_weight)
        overall = max(MIN_SCORE, min(MAX_SCORE, overall))

    return ScoreBreakdown(
        overall=overall,
        categories=tuple(rows),
        assessed_weight=round(assessed_weight, 4),
        scored_findings=sum(row.findings for row in rows),
        excluded_findings=excluded_findings,
    )


# ─────────────────────────────────────────────────────────────────────
# Remediation priority — `RISK_PRIORITIZATION.md` §5
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class PriorityInput:
    """One finding's inputs to the priority formula.

    A SEPARATE STRUCT RATHER THAN THE FINDING ITSELF, because four of the six inputs
    are not on the finding: exploitability is rule metadata from the registry, fix
    difficulty and time come from the pinned Knowledge Base article, and recurrence
    comes from derived history. Assembling them where they are available keeps this
    module free of every query needed to obtain them.
    """

    rule_id: str
    severity: Severity
    confidence: Confidence
    exploitability: Exploitability
    occurrence_count: int = 1
    reappeared: bool = False
    fix_difficulty: str | None = None
    fix_minutes: int | None = None
    cvss_score: float | None = None
    #: For §5.8's tie-break: older first.
    first_detected_at: object | None = None
    #: Carried through so the caller can map a ranking back to a finding.
    finding_id: object | None = None
    title: str | None = None
    knowledge_base_id: str | None = None


@dataclass(frozen=True, slots=True)
class PriorityScore:
    """A ranked finding, with every factor that produced its position.

    THE FACTORS ARE RETURNED, NOT ONLY THE TOTAL. A recommendation a customer cannot
    interrogate is a recommendation they have to take on trust, and
    `00_PROJECT_VISION.md` §8 asks for the opposite. It is also what lets the AI layer
    explain a ranking without recomputing it — `RISK_PRIORITIZATION.md` §9.1 gives the
    model the ranking and asks it only to phrase the action.
    """

    rule_id: str
    score: float
    severity: Severity
    severity_weight: int
    confidence_factor: float
    exploitability_factor: float
    recurrence_factor: float
    effort_bonus: int
    finding_id: object | None = None
    title: str | None = None
    knowledge_base_id: str | None = None
    cvss_score: float | None = None


def priority_score(item: PriorityInput, config: ScoringConfig) -> PriorityScore:
    """§5.1's formula.

        severity_weight × confidence × exploitability × recurrence + effort_bonus

    Verified against §5.7's worked example by
    `test_matches_the_documented_worked_example`, which reproduces all six rows.
    """
    weight = config.priority_severity[item.severity]
    confidence = config.confidence_factor[item.confidence]
    exploitability = config.exploitability_factor[item.exploitability]
    recurrence = recurrence_factor(
        occurrence_count=item.occurrence_count, reappeared=item.reappeared
    )
    bonus = effort_bonus(item.fix_difficulty, item.fix_minutes)

    total = weight * confidence * exploitability * recurrence + bonus
    return PriorityScore(
        rule_id=item.rule_id,
        # Rounded to one place: the factors are two-decimal constants, so binary
        # floating point produces 74.00000000000001 for §5.7's TRACE row and an
        # unrounded value would make a documented example fail to match itself.
        score=round(total, 1),
        severity=item.severity,
        severity_weight=weight,
        confidence_factor=confidence,
        exploitability_factor=exploitability,
        recurrence_factor=recurrence,
        effort_bonus=bonus,
        finding_id=item.finding_id,
        title=item.title,
        knowledge_base_id=item.knowledge_base_id,
        cvss_score=item.cvss_score,
    )


def rank(items: list[PriorityInput], config: ScoringConfig) -> list[PriorityScore]:
    """§5.8's deterministic ordering.

    "Broken by, in order: CVSS descending, first detection ascending (older first),
    then rule identifier ascending."

    DETERMINISM HERE IS A CONTRACT, NOT A PREFERENCE. §5.8: "`reports.md` §10.4
    promises that a regenerated report contains identical content, and a
    non-deterministic tie-break would produce a different recommendation order on
    regeneration." A missing CVSS sorts last among ties, and a missing timestamp
    sorts last among those — absent data never wins a tie it cannot justify.
    """
    scored = [(priority_score(item, config), item) for item in items]
    scored.sort(
        key=lambda pair: (
            -pair[0].score,
            -(pair[1].cvss_score if pair[1].cvss_score is not None else -1.0),
            _sortable(pair[1].first_detected_at),
            pair[1].rule_id,
        )
    )
    return [score for score, _item in scored]


def _sortable(value: object) -> tuple[int, str]:
    """A total, type-safe sort key for a possibly-absent timestamp.

    `(0, isoformat)` for a real value and `(1, "")` for None, so absent timestamps
    sort last without comparing a `datetime` against a `None` — which raises rather
    than ordering, and would do so only for the scan that happened to have one.
    """
    if value is None:
        return (1, "")
    isoformat = getattr(value, "isoformat", None)
    return (0, isoformat() if callable(isoformat) else str(value))


def _severity(finding: object) -> Severity | None:
    raw = getattr(finding, "severity", None)
    if isinstance(raw, Severity):
        return raw
    if isinstance(raw, str):
        try:
            return Severity(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


__all__ = [
    "MAX_SCORE",
    "MIN_SCORE",
    "CategoryScore",
    "PriorityInput",
    "PriorityScore",
    "ScoreBreakdown",
    "build_breakdown",
    "category_penalty",
    "priority_score",
    "rank",
    "round_half_up",
    "score_category",
]
