"""Serializer — a stored score becomes an API payload.

PURPOSE
    Produce the three score payloads the Step 22 brief's API returns, from data that
    was stored at scan time.

RESPONSIBILITIES
    Read-side shaping. It computes no score and resolves no guidance prose.

ARCHITECTURE DECISIONS

    THE PAYLOAD IS BUILT FROM THE STORED SNAPSHOT, NEVER RECOMPUTED.
    `finding_instances.md` §11: "Historical reports must always display the stored
    snapshot rather than recalculating risk using newer rules." A scan's overall
    score, grade, risk level and version live in columns; the category breakdown and
    the ranked recommendations live in `rule_execution_summary.score`.

    Recomputing the breakdown under today's algorithm would produce category rows
    that do not combine to the stored overall score beside them — a payload that
    visibly contradicts itself, and the first thing a customer would report as a bug.

    THE GRADE SCALE IS RETURNED WITH THE GRADE.
    `EXECUTIVE_REPORT.md` §7.1: "A grade without its scale is uninterpretable to a
    first-time reader." Returning it from the server also means the client never
    hardcodes the bands, so the printed scale and the computed grade cannot diverge
    the day a boundary moves.

    RECOMMENDATIONS ARE FILTERED, NOT REORDERED.
    The stored ranking is frozen with the scan so a regenerated report matches
    (`RISK_PRIORITIZATION.md` §5.8). But §7.4 excludes findings the customer has
    since disputed, and a resolved finding should not be recommended either. So the
    stored list is filtered by CURRENT status at read time and its order is left
    alone — which honours both rules without recomputing a ranking.

    TITLES ARE SUBSTITUTED HERE, from the finding's pinned article.
    The stored recommendation carries a rule id and the finding's evidence summary,
    because putting article prose inside a scan record is what `ADR-008` forbids.
    The human-facing title is resolved at read time, the same way
    `findings.md` §3.4 resolves it for a finding.

    A NEVER-SCORED SCAN RETURNS NULLS, NOT ZEROS.
    `websites.md` §11.4: "A score of `0` means 'scanned and catastrophic'. A score of
    `null` means 'not yet scanned'." Every field that could be mistaken for a
    measurement is `null` when there was no measurement.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from app.models.enums import FindingStatus
from app.scanners.scoring.grading import GRADE_SCALE, band_label
from app.scanners.scoring.trend import ScoreTrend

#: Statuses whose findings are dropped from a stored recommendation list.
#:
#: `RESOLVED` and `CLOSED` join `FALSE_POSITIVE` because recommending an action on a
#: finding the scanner has confirmed is gone would send a customer to fix something
#: they already fixed — the same category of error as §7.4's disputed finding.
_SUPPRESSED_IN_RECOMMENDATIONS = frozenset(
    {FindingStatus.FALSE_POSITIVE, FindingStatus.RESOLVED, FindingStatus.CLOSED}
)


def score_payload(
    *,
    scan_id: UUID | None,
    website_id: UUID | None,
    security_score: int | None,
    grade: str | None,
    risk_level: Any,
    algorithm_version: str | None,
    stored: dict[str, Any] | None,
    findings: dict[str, int] | None = None,
    trend: ScoreTrend | None = None,
    titles: dict[str, str] | None = None,
    statuses: dict[str, str] | None = None,
    scan_number: int | None = None,
    completed_at: datetime | None = None,
    computed_at: datetime | None = None,
) -> dict[str, Any]:
    """The score payload for one scan.

    `stored` is `rule_execution_summary["score"]`. When it is absent — a scan from
    before Step 22, or one that failed before scoring — the score object still
    returns the columns, and `category_scores` is empty rather than invented.
    """
    record = stored or {}

    return {
        "scan_id": scan_id,
        "website_id": website_id,
        "scan_number": scan_number,
        "completed_at": completed_at,
        "score": {
            "security_score": security_score,
            "grade": grade,
            "grade_label": None if grade is None else band_label(grade),
            "risk_level": getattr(risk_level, "value", risk_level),
            # `scans.md` §12.3 names this field `algorithm_version`; the Step 22 brief
            # calls it `score_version`. Both are returned, from one value, so a client
            # written against either finds what it expects and the two can never
            # disagree.
            "algorithm_version": algorithm_version,
            "score_version": algorithm_version,
            "scale": list(GRADE_SCALE),
        },
        "category_scores": _categories(record),
        "findings": findings or {},
        "recommendations": _recommendations(record, titles or {}, statuses or {}),
        "trend": None if trend is None else trend.to_payload(),
        "computed_at": computed_at,
    }


def _categories(record: dict[str, Any]) -> list[dict[str, Any]]:
    """`scans.md` §12.5's `category_scores`, from the stored breakdown.

    UNASSESSED CATEGORIES ARE INCLUDED, flagged rather than omitted. A customer whose
    DNS could not be resolved should see that DNS was not assessed; a category that
    silently vanished reads as a category with nothing wrong in it.
    """
    rows = record.get("categories")
    if not isinstance(rows, list):
        return []
    return [
        {
            "category": row.get("category"),
            "score": row.get("score"),
            "weight": row.get("weight"),
            "effective_weight": row.get("effective_weight"),
            "findings": row.get("findings"),
            "penalty": row.get("penalty"),
            "assessed": row.get("assessed", False),
            "worst_severity": row.get("worst_severity"),
        }
        for row in rows
        if isinstance(row, dict)
    ]


def _recommendations(
    record: dict[str, Any],
    titles: dict[str, str],
    statuses: dict[str, str],
) -> list[dict[str, Any]]:
    """The stored ranking, filtered by current status and titled.

    Order is preserved exactly — see ARCHITECTURE DECISIONS. `position` is assigned
    AFTER filtering so a client rendering "1, 2, 3" does not show a gap where a
    resolved finding used to be.
    """
    rows = record.get("recommendations")
    if not isinstance(rows, list):
        return []

    payload: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):  # pragma: no cover - written by us
            continue
        finding_id = row.get("finding_id")
        current = statuses.get(str(finding_id)) if finding_id else None
        if current is not None and _is_suppressed(current):
            continue
        payload.append(
            {
                "position": len(payload) + 1,
                "rule_id": row.get("rule_id"),
                "finding_id": finding_id,
                "knowledge_base_id": row.get("knowledge_base_id"),
                # The pinned article's title when the caller resolved it; the stored
                # evidence summary otherwise. Never invented prose.
                "title": titles.get(str(row.get("rule_id")), row.get("title")),
                "severity": row.get("severity"),
                "status": current,
                "priority_score": row.get("priority_score"),
                "factors": row.get("factors", {}),
            }
        )
    return payload


def _is_suppressed(status: str) -> bool:
    try:
        return FindingStatus(status) in _SUPPRESSED_IN_RECOMMENDATIONS
    except ValueError:  # pragma: no cover
        return False


def portfolio_payload(
    *,
    scope: str,
    scope_id: UUID,
    scores: list[int],
    grades: list[str],
    findings: dict[str, int],
    websites_total: int,
    websites_never_scanned: int,
    trend: ScoreTrend | None = None,
    computed_at: datetime | None = None,
) -> dict[str, Any]:
    """The aggregate score for a project — `projects.md` §9.3's `security` object.

    `average_security_score` IS UNWEIGHTED, per §9.5: "Each website contributes
    equally. Weighting by traffic or importance would require data InspectWP does not
    have, and an invented weighting would misrepresent risk."

    WEBSITES NEVER SCANNED ARE EXCLUDED AND COUNTED SEPARATELY, per §9.5: "Including
    them as zero would show a portfolio as critically insecure when it is merely
    incompletely onboarded — a false alarm that erodes trust in the score."
    """
    average = None if not scores else _mean(scores)
    return {
        "scope": scope,
        "scope_id": scope_id,
        "websites": {
            "total": websites_total,
            "scored": len(scores),
            "never_scanned": websites_never_scanned,
        },
        "security": {
            "average_security_score": average,
            "lowest_security_score": min(scores) if scores else None,
            "highest_security_score": max(scores) if scores else None,
            # The grade of the AVERAGE, not the average of the grades — a letter has
            # no arithmetic. §9.3 reports one `average_grade`, and deriving it from
            # the mean score is the only reading that is reproducible.
            "average_grade": None if average is None else _grade(average),
            "grade_label": None if average is None else band_label(_grade(average)),
            "risk_level": None if average is None else _risk(average, findings),
            "grade_distribution": _distribution(grades),
            "scale": list(GRADE_SCALE),
        },
        "findings": findings,
        "trend": None if trend is None else trend.to_payload(),
        "computed_at": computed_at,
    }


def _mean(scores: list[int]) -> int:
    from app.scanners.scoring.calculator import round_half_up

    return round_half_up(sum(scores) / len(scores))


def _grade(score: int) -> str:
    from app.scanners.scoring.grading import grade_for

    return grade_for(score)


def _risk(score: int, findings: dict[str, int]) -> str:
    from app.scanners.scoring.grading import risk_level_for

    total = sum(value for value in findings.values() if isinstance(value, int))
    return risk_level_for(score, findings_count=total).value


def _distribution(grades: list[str]) -> dict[str, int]:
    """How many websites hold each grade, in scale order.

    Every band is present with a zero. A client drawing a bar per grade must not have
    to distinguish "no websites scored D" from "the key is missing".
    """
    counts = {str(row["grade"]): 0 for row in GRADE_SCALE}
    for grade in grades:
        if grade in counts:
            counts[grade] += 1
    return counts


__all__ = ["portfolio_payload", "score_payload"]
