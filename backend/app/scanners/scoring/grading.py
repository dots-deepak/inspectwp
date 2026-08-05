"""Letter grade and risk level from a score.

PURPOSE
    Turn 0–100 into the two labels the product shows: a letter grade and a risk
    level.

RESPONSIBILITIES
    Two total functions over one integer. No I/O, no configuration, no state.

ARCHITECTURE DECISIONS

    EIGHT BANDS WITH PLUS GRADES — A DOCUMENTED DIVERGENCE, CONFIRMED.
    `EXECUTIVE_REPORT.md` §7 prints a five-band scale (A 90–100, B 80–89,
    C 65–79, D 50–64, F 0–49). The Step 22 brief specifies eight. A+/A subdivide
    the documented A exactly and B+/B subdivide B, but C, D and F boundaries
    genuinely differ — a score of 62 grades C here and D there.

    The brief's scale is used, for a reason in the schema rather than in either
    document: `scan_sessions.grade` is `String(2)`, and a five-band scale of single
    letters needs `String(1)`. The column was sized for plus grades before either
    scale was written down. `EXECUTIVE_REPORT.md` §7's printed scale needs
    amending; recorded in `ROADMAP.md`.

    THE BANDS ARE A TOTAL, GAPLESS COVER OF 0–100.
    `test_every_score_grades` walks all 101 values, because an off-by-one in a
    boundary produces a `None` grade for exactly one score — the kind of defect
    that reaches a customer rather than a test.

    RISK LEVEL COMES FROM THE SCORE, NOT FROM THE WORST FINDING.
    `scan_sessions.md` §8 pairs scores with words directly: 95 Excellent, 82 Good,
    61 Needs Improvement, 34 High Risk. So the mapping is a band lookup, and a site
    with one critical finding among many passes is graded on its whole posture
    rather than on its worst item.

    That is the honest reading of a SCORE. The worst finding is already reported as
    a severity, and `DESIGN_SYSTEM.md` §10.3 is explicit that the two must not be
    conflated: "A score of 60 does not mean 'medium severity'; it means the
    weighted algorithm produced 60."

    `RiskLevel.PASSED` IS RESERVED FOR A CLEAN SCAN.
    A perfect score with findings is not the same as a scan that found nothing, and
    only the caller knows which it has — so `risk_level_for` takes the finding count
    and `PASSED` is unreachable without it. The `RiskLevel` docstring makes the
    distinction: "a check that found nothing wrong is a RESULT, not an absence."

    `scans.md` §12.3's example shows `"risk_level": "medium"`, which is not a
    `RiskLevel` member. The ENUM is followed — it is the database contract and it
    matches §8's own vocabulary. Recorded in `ROADMAP.md`.
"""

from __future__ import annotations

from app.models.enums import RiskLevel

#: Grade bands as `(minimum score, grade)`, highest first. The FIRST match wins.
#:
#: Ordered descending and matched on `>=` so the table reads as the scale a
#: customer is shown, and so adding a band cannot leave a gap — only a wrong
#: boundary, which the exhaustive test catches.
GRADE_BANDS: tuple[tuple[int, str], ...] = (
    (95, "A+"),
    (90, "A"),
    (85, "B+"),
    (80, "B"),
    (70, "C+"),
    (60, "C"),
    (40, "D"),
    (0, "F"),
)

#: The scale, as printed to a customer. `EXECUTIVE_REPORT.md` §7.1: "A grade
#: without its scale is uninterpretable to a first-time reader."
#:
#: Returned by the API alongside the grade so the client never hardcodes it —
#: which is what keeps the printed scale and the computed grade from diverging the
#: day a band moves.
GRADE_SCALE: tuple[dict[str, object], ...] = (
    {"grade": "A+", "min": 95, "max": 100, "label": "Excellent"},
    {"grade": "A", "min": 90, "max": 94, "label": "Strong"},
    {"grade": "B+", "min": 85, "max": 89, "label": "Very good"},
    {"grade": "B", "min": 80, "max": 84, "label": "Good"},
    {"grade": "C+", "min": 70, "max": 79, "label": "Fair"},
    {"grade": "C", "min": 60, "max": 69, "label": "Needs improvement"},
    {"grade": "D", "min": 40, "max": 59, "label": "Weak"},
    {"grade": "F", "min": 0, "max": 39, "label": "High risk"},
)

#: Score thresholds for `RiskLevel`, highest first — `scan_sessions.md` §8's own
#: pairings: 95 Excellent, 82 Good, 61 Needs Improvement, 34 High Risk.
#:
#: `CRITICAL_RISK` has no example in §8 and is placed below `HIGH_RISK` at 20,
#: because the enum declares it and a scanned site can be worse than "high risk" —
#: a score of 4 and a score of 34 should not read identically.
RISK_BANDS: tuple[tuple[int, RiskLevel], ...] = (
    (90, RiskLevel.EXCELLENT),
    (75, RiskLevel.GOOD),
    (50, RiskLevel.NEEDS_IMPROVEMENT),
    (20, RiskLevel.HIGH_RISK),
    (0, RiskLevel.CRITICAL_RISK),
)


def grade_for(score: int) -> str:
    """The letter grade for a score. Total over 0–100.

    A score outside the range is clamped rather than rejected. `calculator.py`
    cannot produce one — the CHECK constraint on `security_score` would refuse it
    — so this is defence against a future caller, and clamping keeps a grade
    available for a number that should not exist.
    """
    clamped = max(0, min(100, score))
    for minimum, grade in GRADE_BANDS:
        if clamped >= minimum:
            return grade
    # Unreachable: the table's last band starts at 0 and `clamped` is >= 0.
    raise AssertionError(f"GRADE_BANDS does not cover {clamped}")  # pragma: no cover


def risk_level_for(score: int, *, findings_count: int) -> RiskLevel:
    """The risk band for a score.

    `PASSED` REQUIRES A CLEAN SCAN, not merely a perfect score — see ARCHITECTURE
    DECISIONS. A site scoring 100 with four informational findings is `EXCELLENT`;
    a site with no findings at all is `PASSED`.
    """
    if findings_count == 0:
        return RiskLevel.PASSED
    clamped = max(0, min(100, score))
    for minimum, level in RISK_BANDS:
        if clamped >= minimum:
            return level
    raise AssertionError(f"RISK_BANDS does not cover {clamped}")  # pragma: no cover


def band_label(grade: str) -> str | None:
    """The customer-facing label for a grade, e.g. `"Good"` for `B`."""
    for row in GRADE_SCALE:
        if row["grade"] == grade:
            return str(row["label"])
    return None


__all__ = [
    "GRADE_BANDS",
    "GRADE_SCALE",
    "RISK_BANDS",
    "band_label",
    "grade_for",
    "risk_level_for",
]
