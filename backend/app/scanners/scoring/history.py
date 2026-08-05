"""Score history — the series a trend is derived from.

PURPOSE
    Hold a website's scores over time in a form the trend calculation can read, and
    answer the four questions that need the whole series rather than two points.

RESPONSIBILITIES
    Structure and lookup over points it is given. It performs no I/O — the points
    come from `ScanSessionRepository.score_history`, because scoring must not own a
    query.

ARCHITECTURE DECISIONS

    THE HISTORY IS THE SCAN SESSIONS, NOT A SEPARATE TABLE.
    Every completed scan already stores `security_score`, `grade`, `completed_at`
    and `score_algorithm_version`. A `score_history` table would be a second copy of
    data that is already immutable (`ADR-010`), and the two would eventually
    disagree — the same argument that keeps finding history derived rather than
    counted.

    FULL SCANS ONLY, and this is the same trap the Findings Engine hit.
    A verification scan runs one rule (`RULE_ENGINE.md` §18), so its score describes
    one rule rather than the site. Plotting it on a trend line would show a website
    that verified a single header fix as having collapsed to a near-zero score — and
    then "recovered" on the next full scan. The filter lives in the repository query
    so no caller can forget it.

    SCORES OF `None` ARE EXCLUDED FROM THE SERIES.
    A failed or timed-out scan stores `None` deliberately (see `scan_sessions.py`):
    "the first tells a customer their site scored zero when it was never measured".
    A `None` in a trend would either crash the arithmetic or, worse, be coerced to
    zero and reported as a catastrophic decline.

    POINTS ARE ORDERED OLDEST FIRST, and every method assumes it. Stated because a
    caller handed a descending list would silently get a reversed trend: `previous`
    would return the newest scan and `first` the latest, and nothing would fail.
    `from_points` sorts defensively rather than trusting the caller.

PERFORMANCE
    One indexed query per website, bounded by `HISTORY_LIMIT`. The index is
    `idx_scan_sessions_website_id` with `completed_at` ordering; §17 of
    `scan_sessions.md` lists both. A website scanned daily for two years has 730
    points, so the cap is what keeps a trend request from loading a growing history
    to compute two deltas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

#: How many completed full scans a trend reads.
#:
#: 180 covers six months of daily scanning, which is more than the monthly delta
#: needs and enough for a chart. Bounded because history grows without limit and a
#: trend needs a window, not an archive.
HISTORY_LIMIT = 180

#: `RISK_PRIORITIZATION.md` §8.1's windows.
WEEK_DAYS = 7
MONTH_DAYS = 30


@dataclass(frozen=True, slots=True)
class ScorePoint:
    """One completed full scan's score.

    `algorithm_version` travels with the score because two points may have been
    produced by different algorithms. A trend across a version change is still
    reported — the customer's score did change — but `ScoreTrend.spans_versions`
    flags it, so a client can say the algorithm changed rather than implying the site
    did.
    """

    scan_id: UUID
    scan_number: int
    score: int
    grade: str | None
    completed_at: datetime
    algorithm_version: str | None = None


@dataclass(frozen=True, slots=True)
class ScoreHistory:
    """A website's scores, oldest first."""

    points: tuple[ScorePoint, ...] = ()

    @classmethod
    def from_points(cls, points: list[ScorePoint]) -> ScoreHistory:
        """Build a history, sorting oldest first and dropping nothing.

        Sorted here rather than trusted from the caller — see ARCHITECTURE
        DECISIONS. `(completed_at, scan_number)` because two scans can share a
        timestamp to the second and `scan_number` is monotonic per website, so the
        ordering is total.
        """
        return cls(tuple(sorted(points, key=lambda point: (point.completed_at, point.scan_number))))

    def __len__(self) -> int:
        return len(self.points)

    @property
    def latest(self) -> ScorePoint | None:
        return self.points[-1] if self.points else None

    @property
    def previous(self) -> ScorePoint | None:
        """The scan before the latest one. `None` for a first-ever scan."""
        return self.points[-2] if len(self.points) >= 2 else None

    @property
    def first(self) -> ScorePoint | None:
        return self.points[0] if self.points else None

    @property
    def best(self) -> ScorePoint | None:
        """The highest score ever recorded, EARLIEST on a tie.

        Earliest, so "best score" identifies when the site first reached its peak
        rather than the most recent time it matched it. A customer asking when they
        were last in good shape wants the former.
        """
        if not self.points:
            return None
        return min(self.points, key=lambda point: (-point.score, point.completed_at))

    @property
    def worst(self) -> ScorePoint | None:
        """The lowest score ever recorded, EARLIEST on a tie."""
        if not self.points:
            return None
        return min(self.points, key=lambda point: (point.score, point.completed_at))

    def at_or_before(self, moment: datetime) -> ScorePoint | None:
        """The most recent point at or before `moment`, or None.

        The comparison basis for a weekly or monthly delta. AT OR BEFORE, not
        nearest: a site scanned weekly has no point exactly 30 days old, and the
        honest comparison is against the last score that was true 30 days ago —
        never a later one, which would compare the present against itself.
        """
        candidates = [point for point in self.points if point.completed_at <= moment]
        return candidates[-1] if candidates else None

    def since(self, moment: datetime) -> tuple[ScorePoint, ...]:
        """Every point after `moment` — the input to `scans_last_30_days`."""
        return tuple(point for point in self.points if point.completed_at > moment)

    def window_change(self, days: int, *, now: datetime) -> int | None:
        """Score change over a window, or `None` when there is no basis.

        `None` RATHER THAN 0. A website with one scan has not held its score steady
        for a month; it has no month of history. Reporting 0 would present a brand
        new site as stable, and `websites.md` §11.4 makes the same distinction for
        the score itself.
        """
        latest = self.latest
        if latest is None:
            return None
        basis = self.at_or_before(now - timedelta(days=days))
        if basis is None or basis.scan_id == latest.scan_id:
            return None
        return latest.score - basis.score

    def to_series(self, limit: int | None = None) -> list[dict[str, object]]:
        """The chart series — newest last, so a client plots it left to right.

        `limit` takes the most RECENT points, not the first. A caller asking for 30
        points wants the last thirty scans.
        """
        points = self.points[-limit:] if limit else self.points
        return [
            {
                "scan_id": point.scan_id,
                "scan_number": point.scan_number,
                "score": point.score,
                "grade": point.grade,
                "completed_at": point.completed_at,
                "algorithm_version": point.algorithm_version,
            }
            for point in points
        ]


__all__ = ["HISTORY_LIMIT", "MONTH_DAYS", "WEEK_DAYS", "ScoreHistory", "ScorePoint"]
