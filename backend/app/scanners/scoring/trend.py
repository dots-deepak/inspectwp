"""Trend — the direction a score is moving, and by how much.

PURPOSE
    Turn a score history into the trend object `websites.md` §11.3 documents, plus
    the four figures the Step 22 brief adds.

RESPONSIBILITIES
    Deterministic arithmetic over a `ScoreHistory`. It takes `now` as an argument
    rather than reading the clock — see ARCHITECTURE DECISIONS.

ARCHITECTURE DECISIONS

    THE DOCUMENTED FIELDS KEEP THEIR DOCUMENTED NAMES.
    `websites.md` §11.3 defines `previous_score`, `score_change`, `direction`,
    `scans_last_30_days`; `projects.md` §9.3 adds `score_change_30_days`. The Step 22
    brief asks additionally for best, worst, weekly change and score history. The
    documented names are unchanged and the new figures are added beside them — a
    client written against §11.3 keeps working.

    THE ±2 STABLE BAND IS DOCUMENTED, NOT INVENTED.
    `RISK_PRIORITIZATION.md` §8.1: direction is "`improving`, `declining`, `stable`
    within ±2 points, `unknown` with no prior". §8.3 gives the reason: "Scores move
    slightly between scans for benign reasons — a rule set update, a transient
    response difference. Reporting a one-point movement as 'improving' would
    overstate, and `00_PROJECT_VISION.md` §4 forbids exaggeration in both
    directions."

    A one-point improvement is therefore reported as `stable` with
    `score_change: 1`. Both are true, and the direction is the claim while the delta
    is the observation.

    `now` IS A PARAMETER, NOT `datetime.now()`.
    The weekly and monthly windows are relative to a moment, and a function that
    reads the clock is not deterministic — the Step 22 brief requires the engine to
    be. It also means a test asserting "the monthly change over this history" does
    not need to construct timestamps relative to the real present, and a report
    regenerated later can reproduce the trend as of the scan.

    A TREND ACROSS A VERSION CHANGE IS FLAGGED, NOT SUPPRESSED.
    Two points produced by different scoring algorithms are still a real change in
    what the customer is told, so the delta is reported — but `spans_versions` says
    the algorithm moved as well. Without it a client would attribute an algorithm
    revision to the site's security posture, which is the same misattribution
    `scans.md` §11.5 guards against for rule set changes: "a rule may be absent
    because it was removed rather than because the issue was fixed."

PERFORMANCE
    Pure arithmetic over an in-memory series bounded by `HISTORY_LIMIT`. No I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.scanners.scoring.history import (
    MONTH_DAYS,
    WEEK_DAYS,
    ScoreHistory,
    ScorePoint,
)

#: `RISK_PRIORITIZATION.md` §8.1 and §8.3 — a change within ±2 points is `stable`.
STABLE_BAND = 2


class TrendDirection(StrEnum):
    """`websites.md` §11.3's `direction` values.

    `UNKNOWN` is a first-class member rather than a null. §11.3's never-scanned
    example returns `"direction": "unknown"` explicitly, because a client rendering
    an arrow needs to know there is nothing to point at — and `null` would be
    rendered as a missing field rather than as an absent comparison.
    """

    IMPROVING = "improving"
    DECLINING = "declining"
    STABLE = "stable"
    UNKNOWN = "unknown"


def direction_for(change: int | None) -> TrendDirection:
    """Classify a delta. See ARCHITECTURE DECISIONS for the ±2 band."""
    if change is None:
        return TrendDirection.UNKNOWN
    if abs(change) <= STABLE_BAND:
        return TrendDirection.STABLE
    return TrendDirection.IMPROVING if change > 0 else TrendDirection.DECLINING


@dataclass(frozen=True, slots=True)
class ScoreTrend:
    """Everything the Step 22 brief's trend section asks for, plus §11.3's fields."""

    current_score: int | None = None
    previous_score: int | None = None
    #: Current minus previous — `RISK_PRIORITIZATION.md` §8.1's "score change".
    score_change: int | None = None
    direction: TrendDirection = TrendDirection.UNKNOWN

    best_score: int | None = None
    best_at: datetime | None = None
    worst_score: int | None = None
    worst_at: datetime | None = None

    #: Change over the last 7 and 30 days. `None` with no basis in the window.
    weekly_change: int | None = None
    monthly_change: int | None = None
    #: `projects.md` §9.3's name for the monthly figure, kept so a client written
    #: against that document finds the field it expects.
    score_change_30_days: int | None = None

    scans_last_30_days: int = 0
    total_scans_scored: int = 0
    first_scored_at: datetime | None = None

    #: True when the compared points were produced by different algorithms.
    spans_versions: bool = False

    #: The chart series, newest last.
    history: tuple[dict[str, object], ...] = ()

    @classmethod
    def from_history(
        cls,
        history: ScoreHistory,
        *,
        now: datetime,
        series_limit: int | None = 30,
    ) -> ScoreTrend:
        """Derive a trend. An empty history yields an all-`None` trend, not zeros."""
        latest: ScorePoint | None = history.latest
        if latest is None:
            return cls()

        previous = history.previous
        change = None if previous is None else latest.score - previous.score
        monthly = history.window_change(MONTH_DAYS, now=now)

        best = history.best
        worst = history.worst

        return cls(
            current_score=latest.score,
            previous_score=None if previous is None else previous.score,
            score_change=change,
            direction=direction_for(change),
            best_score=None if best is None else best.score,
            best_at=None if best is None else best.completed_at,
            worst_score=None if worst is None else worst.score,
            worst_at=None if worst is None else worst.completed_at,
            weekly_change=history.window_change(WEEK_DAYS, now=now),
            monthly_change=monthly,
            # The same number under §9.3's name. Computed once and shared, so the
            # two fields can never disagree — which they would the first time
            # someone changed one window and not the other.
            score_change_30_days=monthly,
            scans_last_30_days=len(history.since(now - _days(MONTH_DAYS))),
            total_scans_scored=len(history),
            first_scored_at=history.first.completed_at if history.first else None,
            spans_versions=(
                previous is not None
                and previous.algorithm_version is not None
                and latest.algorithm_version is not None
                and previous.algorithm_version != latest.algorithm_version
            ),
            history=tuple(history.to_series(series_limit)),
        )

    def to_payload(self) -> dict[str, object]:
        """The trend object as the API returns it.

        `websites.md` §11.3's three field names come first, because a client written
        against that document reads them and should find them where it expects.
        """
        return {
            "previous_score": self.previous_score,
            "score_change": self.score_change,
            "direction": self.direction.value,
            "scans_last_30_days": self.scans_last_30_days,
            "current_score": self.current_score,
            "best_score": self.best_score,
            "best_at": self.best_at,
            "worst_score": self.worst_score,
            "worst_at": self.worst_at,
            "weekly_change": self.weekly_change,
            "monthly_change": self.monthly_change,
            "score_change_30_days": self.score_change_30_days,
            "total_scans_scored": self.total_scans_scored,
            "first_scored_at": self.first_scored_at,
            "spans_algorithm_versions": self.spans_versions,
            "history": list(self.history),
        }


def _days(count: int):
    from datetime import timedelta

    return timedelta(days=count)


__all__ = ["STABLE_BAND", "ScoreTrend", "TrendDirection", "direction_for"]
