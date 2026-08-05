"""Statistics — the deltas a comparison reports.

PURPOSE
    Compute `scans.md` §11.3's `score`, `severity_delta` and `summary` objects, plus the
    per-category comparison the Step 24 brief asks for.

RESPONSIBILITIES
    Arithmetic over two scans and one diff. No I/O, no clock, no randomness — so a
    comparison is reproducible, which `reports.md` §10.4 requires of a regenerated report.

ARCHITECTURE DECISIONS

    THE SCORE DELTA READS THE STORED SNAPSHOTS, NEVER RECOMPUTES THEM.
    Both scans already carry `security_score`, `grade` and the algorithm version that
    produced them. Recomputing either under today's algorithm would compare a historical
    scan against a number it never reported — and `finding_instances.md` §11 forbids
    exactly that: "Historical reports must always display the stored snapshot rather than
    recalculating risk using newer rules."

    A COMPARISON ACROSS SCORE ALGORITHM VERSIONS IS FLAGGED, NOT SUPPRESSED.
    The delta is real — it is what the customer was told — but part of it may be the
    algorithm rather than the site. `algorithm_changed` says so, for the same reason
    §11.5 flags `rule_set_changed`: "a rule may be absent because it was removed rather
    than because the issue was fixed."

    `direction` USES §11.3's VOCABULARY, WHICH IS NOT THE TREND'S.
    §11.3's example reads `"direction": "declined"` — past tense, describing one
    transition — while `websites.md` §11.3's trend uses `declining`, a continuing state.
    Both are followed where each is documented rather than unified, because a client
    matches on the string and changing either would break it.

    THE ±2 STABLE BAND IS NOT APPLIED HERE.
    `RISK_PRIORITIZATION.md` §8.3's band belongs to a TREND, which smooths benign
    movement between scans. A comparison answers "what changed between these two", and a
    three-point change reported as `unchanged` would contradict the `change: 3` printed
    beside it. §11.3's own example calls a -3 change `declined`, with no band.

    CATEGORY COMPARISON READS THE STORED BREAKDOWNS.
    Step 21 stores each scan's category scores in `rule_execution_summary.score`. A
    category present in one scan and absent from the other is reported with a `null` on
    the missing side — never a zero, and never omitted. A zero would read as "scored
    catastrophically"; omission would hide that the SSL pack shipped between the two
    scans, which is the most interesting thing such a comparison can say.

PERFORMANCE
    Linear in the number of findings and categories, over data the caller already loaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.enums import Severity
from app.scanners.verification.diff import DiffResult

#: §11.3's `score.direction` values. Past tense — see ARCHITECTURE DECISIONS.
IMPROVED = "improved"
DECLINED = "declined"
UNCHANGED = "unchanged"
UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ScoreDelta:
    """§11.3's `score` object, extended with the brief's percentage."""

    before: int | None
    after: int | None
    change: int | None
    #: Change as a percentage of the baseline, to one decimal. `None` when there is no
    #: baseline to divide by, and when the baseline is ZERO — a rise from 0 to 40 is not
    #: an infinite improvement, and reporting one would be worse than reporting nothing.
    percentage: float | None
    direction: str
    grade_before: str | None
    grade_after: str | None
    grade_changed: bool
    #: True when the two scans were scored by different algorithm versions.
    algorithm_changed: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "change": self.change,
            "direction": self.direction,
            "grade_changed": self.grade_changed,
            "previous_score": self.before,
            "current_score": self.after,
            "percentage_change": self.percentage,
            "previous_grade": self.grade_before,
            "current_grade": self.grade_after,
            "algorithm_changed": self.algorithm_changed,
        }


def score_delta(baseline: Any, current: Any) -> ScoreDelta:
    """Compare two scans' stored scores.

    A scan with no score yields `direction: unknown` and a `None` change rather than
    treating the absence as zero — `websites.md` §11.4's distinction: "A score of `0`
    means 'scanned and catastrophic'. A score of `null` means 'not yet scanned'."
    """
    before = getattr(baseline, "security_score", None)
    after = getattr(current, "security_score", None)
    grade_before = getattr(baseline, "grade", None)
    grade_after = getattr(current, "grade", None)

    change = None if before is None or after is None else int(after) - int(before)
    percentage = (
        round(change / before * 100, 1) if change is not None and before else None
    )

    if change is None:
        direction = UNKNOWN
    elif change > 0:
        direction = IMPROVED
    elif change < 0:
        direction = DECLINED
    else:
        direction = UNCHANGED

    return ScoreDelta(
        before=None if before is None else int(before),
        after=None if after is None else int(after),
        change=change,
        percentage=percentage,
        direction=direction,
        grade_before=grade_before,
        grade_after=grade_after,
        # Both present AND different. A scan with no grade has not changed grade; it has
        # no grade, and reporting `grade_changed: true` would send a client looking for a
        # transition that never happened.
        grade_changed=bool(grade_before and grade_after and grade_before != grade_after),
        algorithm_changed=_versions_differ(baseline, current),
    )


def _versions_differ(baseline: Any, current: Any) -> bool:
    before = getattr(baseline, "score_algorithm_version", None)
    after = getattr(current, "score_algorithm_version", None)
    return bool(before and after and before != after)


def severity_delta(baseline: Any, current: Any) -> dict[str, dict[str, int]]:
    """§11.3's `severity_delta`, from each scan's own breakdown columns.

    EVERY SEVERITY IS PRESENT, including the ones that are zero on both sides. §11.3's
    example includes `info` at 0/0, and a client rendering five rows must not have to
    distinguish "no critical findings" from "the key is missing".

    Read from the scan's columns rather than counted from the findings, because those
    columns are what `GET /scans/{id}` reports — and a comparison that disagreed with the
    scan resource it compares would be reporting on something else.
    """
    columns = {
        Severity.CRITICAL: "critical_count",
        Severity.HIGH: "high_count",
        Severity.MEDIUM: "medium_count",
        Severity.LOW: "low_count",
        Severity.INFO: "info_count",
    }
    delta: dict[str, dict[str, int]] = {}
    for severity, column in columns.items():
        before = int(getattr(baseline, column, 0) or 0)
        after = int(getattr(current, column, 0) or 0)
        delta[severity.value] = {
            "before": before,
            "after": after,
            "change": after - before,
        }
    return delta


def summary(diff: DiffResult) -> dict[str, int]:
    """§11.3's `summary` object.

    `net_change` is positive when the scan got WORSE — §11.3's example has 2 introduced,
    1 resolved and `net_change: 1`.
    """
    return {
        "resolved_count": len(diff.resolved),
        "introduced_count": len(diff.introduced),
        "persisting_count": len(diff.persisting),
        "reappeared_count": len(diff.reappeared),
        "net_change": diff.net_change,
        "changed_count": len(diff.changed_persisting()),
        "unavailable_count": len(diff.unavailable),
    }


@dataclass(frozen=True, slots=True)
class CategoryDelta:
    """One category's change between two scans."""

    category: str
    before: int | None
    after: int | None
    change: int | None
    findings_before: int | None
    findings_after: int | None
    assessed_before: bool
    assessed_after: bool

    @property
    def improved(self) -> bool:
        return self.change is not None and self.change > 0

    def to_payload(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "previous_score": self.before,
            "current_score": self.after,
            "change": self.change,
            "previous_findings": self.findings_before,
            "current_findings": self.findings_after,
            "assessed_previously": self.assessed_before,
            "assessed_currently": self.assessed_after,
        }


def category_deltas(
    baseline_score: dict[str, Any] | None, current_score: dict[str, Any] | None
) -> list[CategoryDelta]:
    """Per-category comparison, from the stored breakdowns Step 21 wrote.

    ORDERED BY THE SIZE OF THE CHANGE, worst first, then by category name. A comparison is
    read to find out what moved, and the categories that did not move are the least
    interesting rows on the page. Ties break on the name so the order is total and a
    regenerated report matches.

    A category absent from one side is reported with a `null` score and
    `assessed_previously: false` — see ARCHITECTURE DECISIONS for why not zero.
    """
    before_rows = _category_index(baseline_score)
    after_rows = _category_index(current_score)

    deltas: list[CategoryDelta] = []
    for name in sorted(set(before_rows) | set(after_rows)):
        before = before_rows.get(name)
        after = after_rows.get(name)
        before_assessed = bool(before and before.get("assessed"))
        after_assessed = bool(after and after.get("assessed"))
        before_value = int(before["score"]) if before_assessed and before else None
        after_value = int(after["score"]) if after_assessed and after else None
        deltas.append(
            CategoryDelta(
                category=name,
                before=before_value,
                after=after_value,
                change=(
                    None
                    if before_value is None or after_value is None
                    else after_value - before_value
                ),
                findings_before=None if before is None else int(before.get("findings") or 0),
                findings_after=None if after is None else int(after.get("findings") or 0),
                assessed_before=before_assessed,
                assessed_after=after_assessed,
            )
        )

    deltas.sort(key=lambda item: (item.change if item.change is not None else 0, item.category))
    return deltas


def _category_index(stored: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(stored, dict):
        return {}
    rows = stored.get("categories")
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("category")): row
        for row in rows
        if isinstance(row, dict) and row.get("category")
    }


__all__ = [
    "DECLINED",
    "IMPROVED",
    "UNCHANGED",
    "UNKNOWN",
    "CategoryDelta",
    "ScoreDelta",
    "category_deltas",
    "score_delta",
    "severity_delta",
    "summary",
]
