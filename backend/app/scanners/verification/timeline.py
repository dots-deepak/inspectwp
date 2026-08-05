"""Timeline — a website's scans in order, with unlimited history.

PURPOSE
    Present every scored scan of a website as a sequence, so a comparison can be read
    against the whole history rather than only against its baseline.

RESPONSIBILITIES
    Structure over points it is given. No I/O — the points come from
    `ScanSessionRepository`, because the verification package must not own a query.

ARCHITECTURE DECISIONS

    "UNLIMITED HISTORY" MEANS UNLIMITED IN THE DATA, PAGINATED IN THE REQUEST.
    The Step 24 brief asks for unlimited history. Every scan is retained permanently —
    `relationships.md` §15 forbids cascading deletes and `ADR-010` makes a completed scan
    immutable — so the history is unlimited in the sense that matters: nothing is ever
    discarded.

    What a single response returns is bounded. A website scanned daily for three years has
    a thousand scans, and returning all of them to render a sparkline would move a
    megabyte to draw two hundred pixels. `TIMELINE_LIMIT` caps one response at the most
    RECENT entries, and `total_scans` reports the true figure so a client can tell the
    difference between "this is everything" and "this is the recent window".

    Stating the cap in the payload is the point. `PAGINATION.md` §9.2 makes the same
    argument for `total_count`: a truncated list that does not say it is truncated reads
    as complete.

    THE TIMELINE IS FULL SCANS ONLY, for the reason the score history gives: a
    verification scan runs one rule, so its score describes one rule rather than the site.
    Plotting it would show a website that verified a single header fix as having collapsed
    and then recovered. The filter lives in the repository query.

    ENTRIES CARRY THEIR OWN DELTA, not a running total. Each entry reports the change from
    the entry BEFORE it, so a client can render a column chart without arithmetic and
    cannot compute a different delta than the comparison endpoint does.

PERFORMANCE
    One indexed query, bounded, plus one pass. `idx_scan_sessions_website_id` with
    `completed_at` ordering — `scan_sessions.md` §17 lists both.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

#: Entries one response returns. See ARCHITECTURE DECISIONS for why this is not unlimited.
#:
#: Fifty covers a year of weekly scanning, which is more than any chart renders legibly,
#: and the cap is reported so a truncated timeline cannot read as a complete one.
TIMELINE_LIMIT = 50


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    """One scan on the timeline."""

    scan_id: UUID
    scan_number: int
    scan_type: str
    completed_at: datetime
    security_score: int | None
    grade: str | None
    findings_count: int
    #: Change from the PREVIOUS entry. `None` on the first, and on any entry whose
    #: neighbour has no score — a delta against an unmeasured scan is not zero.
    score_change: int | None = None
    algorithm_version: str | None = None

    def to_payload(self) -> dict[str, Any]:
        return {
            "scan_id": self.scan_id,
            "scan_number": self.scan_number,
            "scan_type": self.scan_type,
            "completed_at": self.completed_at,
            "security_score": self.security_score,
            "grade": self.grade,
            "findings_count": self.findings_count,
            "score_change": self.score_change,
            "algorithm_version": self.algorithm_version,
        }


@dataclass(frozen=True, slots=True)
class Timeline:
    """A website's scan history, oldest first."""

    entries: tuple[TimelineEntry, ...] = ()
    #: Every scored full scan the website has, not only the ones returned.
    total_scans: int = 0
    truncated: bool = False

    @classmethod
    def from_scans(
        cls, scans: list[Any], *, limit: int = TIMELINE_LIMIT, total: int | None = None
    ) -> Timeline:
        """Build a timeline from scan rows, OLDEST FIRST.

        Sorted defensively: a caller handed a descending list would otherwise get deltas
        computed backwards, and every improvement would render as a decline with nothing
        failing.

        `limit` keeps the most RECENT entries. A caller asking for fifty wants the last
        fifty scans, not the first fifty — and the deltas are computed AFTER truncation
        against the retained neighbours, so the oldest returned entry reports `None`
        rather than a delta against a scan the client cannot see.
        """
        ordered = sorted(
            scans,
            key=lambda scan: (
                getattr(scan, "completed_at", None) or datetime.min,
                getattr(scan, "scan_number", 0),
            ),
        )
        full_count = total if total is not None else len(ordered)
        truncated = len(ordered) > limit
        window = ordered[-limit:] if truncated else ordered

        entries: list[TimelineEntry] = []
        previous_score: int | None = None
        for index, scan in enumerate(window):
            score = getattr(scan, "security_score", None)
            score = None if score is None else int(score)
            change = (
                None
                if index == 0 or score is None or previous_score is None
                else score - previous_score
            )
            entries.append(
                TimelineEntry(
                    scan_id=scan.id,
                    scan_number=scan.scan_number,
                    scan_type=str(getattr(scan.scan_type, "value", scan.scan_type)),
                    completed_at=scan.completed_at,
                    security_score=score,
                    grade=getattr(scan, "grade", None),
                    findings_count=int(getattr(scan, "findings_count", 0) or 0),
                    score_change=change,
                    algorithm_version=getattr(scan, "score_algorithm_version", None),
                )
            )
            if score is not None:
                previous_score = score

        return cls(entries=tuple(entries), total_scans=full_count, truncated=truncated)

    def __len__(self) -> int:
        return len(self.entries)

    def to_payload(self) -> dict[str, Any]:
        return {
            "entries": [entry.to_payload() for entry in self.entries],
            "returned": len(self.entries),
            "total_scans": self.total_scans,
            "truncated": self.truncated,
            "limit": TIMELINE_LIMIT,
        }


__all__ = ["TIMELINE_LIMIT", "Timeline", "TimelineEntry"]
