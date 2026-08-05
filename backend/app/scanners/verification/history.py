"""History — what a website has seen before this comparison.

PURPOSE
    Supply the one fact `diff.py` cannot derive from two scans: whether a finding that is
    new to the baseline has been seen on this website before.

RESPONSIBILITIES
    Structure and lookup over rows it is given. The query belongs to
    `FindingRepository`.

ARCHITECTURE DECISIONS

    THIS EXISTS BECAUSE `introduced` AND `reappeared` ARE INDISTINGUISHABLE FROM A PAIR.
    Both are "present now, absent in the baseline". Only the website's earlier scans tell
    them apart, and `scans.md` §11.4 requires the distinction: a regression "means a fix
    was undone, which usually indicates a deployment or configuration process problem
    rather than an unknown weakness."

    HISTORY IS BOUNDED BY THE BASELINE, NOT BY THE PRESENT.
    `fingerprints_before` takes a moment and considers only occurrences STRICTLY EARLIER
    than it. Comparing scan 26 against scan 27 must not be influenced by scan 28 — a
    comparison of two fixed points in time has a fixed answer, and one that changed as new
    scans arrived would make a regenerated report differ from the original.

    IT IS SCOPED TO THE RULES INVOLVED, not to the whole website.
    Only findings whose rule appears in the current scan can be reappearances, so the
    query filters on those rule ids. On a website with two years of history that is the
    difference between loading tens of rows and loading thousands, and
    `idx_finding_instances_website_rule` is the composite `finding_instances.md` §15
    documents for it.

PERFORMANCE
    One indexed query, and one pass to compute fingerprints. Both bounded by the rules the
    current scan produced findings for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.models.enums import FindingStatus
from app.scanners.findings.deduplicator import fingerprint_of_row


@dataclass(slots=True)
class FindingHistoryIndex:
    """Every prior occurrence of a set of rules on one website.

    Keyed by fingerprint rather than by rule id, so it answers the question `diff.py`
    actually asks: has THIS issue been here before, not has this rule ever fired.
    """

    occurrences: dict[str, list[Any]] = field(default_factory=dict)

    @classmethod
    def from_findings(cls, findings: list[Any]) -> FindingHistoryIndex:
        index: dict[str, list[Any]] = {}
        for finding in findings:
            index.setdefault(fingerprint_of_row(finding), []).append(finding)
        for series in index.values():
            # Oldest first, so `first_seen` is the head and the caller need not know how
            # the repository ordered its result.
            series.sort(key=lambda row: (row.detected_at, row.id))
        return cls(occurrences=index)

    def fingerprints_before(self, moment: datetime) -> set[str]:
        """Fingerprints with an occurrence STRICTLY before `moment`.

        Strictly, so the baseline scan's own findings do not count as prior sightings of
        themselves — which would classify every persisting finding as a reappearance.
        """
        return {
            fingerprint
            for fingerprint, series in self.occurrences.items()
            if any(row.detected_at < moment for row in series)
        }

    def resolved_before(self, moment: datetime) -> set[str]:
        """Fingerprints that were RESOLVED or CLOSED before `moment`.

        A STRICTER READING OF §11.4's "previously resolved on this website" than
        `fingerprints_before` offers, and available for a caller that wants it. The
        classification uses the looser one: a fingerprint seen and then absent is a
        reappearance whether or not the reconciler managed to write a resolution, because
        an interrupted scan can leave a finding open while the issue is plainly gone.

        Reported separately so the difference is legible rather than assumed.
        """
        terminal = (FindingStatus.RESOLVED, FindingStatus.CLOSED)
        return {
            fingerprint
            for fingerprint, series in self.occurrences.items()
            if any(
                row.detected_at < moment and _status(row) in terminal for row in series
            )
        }

    def first_seen(self, fingerprint: str) -> datetime | None:
        """§11.3's `first_detected_at` for a persisting finding."""
        series = self.occurrences.get(fingerprint)
        return series[0].detected_at if series else None

    def occurrence_count(self, fingerprint: str) -> int:
        """§11.3's `occurrences` — how many times this issue has been recorded.

        §11.4: "`persisting` entries carry `first_detected_at` and `occurrences`, so an
        issue open across four scans is visibly stale rather than looking newly reported."
        """
        return len(self.occurrences.get(fingerprint, ()))


def _status(finding: Any) -> FindingStatus | None:
    raw = getattr(finding, "status", None)
    if isinstance(raw, FindingStatus):
        return raw
    if isinstance(raw, str):
        try:
            return FindingStatus(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


__all__ = ["FindingHistoryIndex"]
