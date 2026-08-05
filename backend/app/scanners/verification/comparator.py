"""Comparator — one comparison, assembled from the parts.

PURPOSE
    Hold the complete result of comparing two scans, and build it from a pairing, a diff
    and the two scans' stored scores.

RESPONSIBILITIES
    Composition. It performs no I/O — `engine.py` loads, this arranges.

ARCHITECTURE DECISIONS

    THE COMPARISON IS A VALUE, COMPUTED ON DEMAND AND NEVER STORED.
    Both scans are immutable (`ADR-010`), and every input — findings, scores, category
    breakdowns — is already persisted. So a comparison is a pure function of two scan ids
    and is reproducible forever; storing it would be a second copy of a derivable fact,
    and the copy is what goes stale.

    That is also what makes `Cache-Control: private, max-age=300` correct for the endpoint:
    a cached comparison of two completed scans can never be stale-but-wrong.

    IT IS COMPUTED SERVER-SIDE, WHICH IS THE POINT OF THE WHOLE MODULE.
    §11.1: "Doing this server-side rather than in the client matters because the comparison
    logic must match what Verification Reports contain (`reports.md` §9). One
    implementation guarantees the dashboard and the report agree."

    So the dashboard, the report and this endpoint all read the same
    `ComparisonResult` — and a client is never asked to subtract two lists of findings for
    itself, which is how two surfaces end up disagreeing about how many issues were fixed.

FUTURE EXTENSIONS
    Step 24's Verification Report renders this object; the AI layer is given it and asked
    only to narrate — `RISK_PRIORITIZATION.md` §8.2: the model "does not compute a delta,
    classify a finding as resolved, or judge whether a three-point change is significant".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.scanners.verification.diff import DiffResult
from app.scanners.verification.history import FindingHistoryIndex
from app.scanners.verification.matcher import MatchResult
from app.scanners.verification.statistics import (
    CategoryDelta,
    ScoreDelta,
    category_deltas,
    score_delta,
    severity_delta,
    summary,
)
from app.scanners.verification.timeline import Timeline


@dataclass(slots=True)
class ComparisonResult:
    """Everything `scans.md` §11.3 returns, plus the brief's additions."""

    baseline: Any
    current: Any
    match: MatchResult
    diff: DiffResult
    score: ScoreDelta
    severity: dict[str, dict[str, int]]
    categories: list[CategoryDelta] = field(default_factory=list)
    history: FindingHistoryIndex = field(default_factory=FindingHistoryIndex)
    timeline: Timeline = field(default_factory=Timeline)

    #: §11.5's flag. True when the two scans ran different rule sets, so an absent rule
    #: may have been REMOVED rather than fixed.
    rule_set_changed: bool = False
    #: True when the current scan is a verification scan, which runs only some rules.
    partial_scan: bool = False

    @property
    def summary(self) -> dict[str, int]:
        return summary(self.diff)

    @property
    def verified(self) -> bool:
        """Whether this comparison shows a fix.

        THE QUESTION THE ENDPOINT EXISTS TO ANSWER — the Step 24 brief's VERIFY FIX
        example: missing HSTS, then HSTS present, therefore resolved.

        True when something was resolved and nothing was introduced or reappeared. A scan
        that fixed one issue and introduced two has not verified a fix; it has traded one
        problem for two, and reporting success would be the exaggeration
        `00_PROJECT_VISION.md` §4 forbids.
        """
        return bool(self.diff.resolved) and not (self.diff.introduced or self.diff.reappeared)

    @classmethod
    def build(
        cls,
        *,
        baseline: Any,
        current: Any,
        match: MatchResult,
        diff: DiffResult,
        history: FindingHistoryIndex | None = None,
        timeline: Timeline | None = None,
    ) -> ComparisonResult:
        """Assemble a comparison from its parts."""
        return cls(
            baseline=baseline,
            current=current,
            match=match,
            diff=diff,
            score=score_delta(baseline, current),
            severity=severity_delta(baseline, current),
            categories=category_deltas(
                _stored_score(baseline), _stored_score(current)
            ),
            history=history or FindingHistoryIndex(),
            timeline=timeline or Timeline(),
            rule_set_changed=_rule_sets_differ(baseline, current),
            partial_scan=_is_verification(current),
        )


def _stored_score(scan: Any) -> dict[str, Any] | None:
    """`rule_execution_summary["score"]` — Step 21's stored category breakdown.

    `None` for a scan completed before Step 21, whose categories were never recorded. The
    comparison then reports an empty category list rather than recomputing the breakdown
    under today's algorithm, which would compare a historical scan against numbers it
    never reported.
    """
    summary_payload = getattr(scan, "rule_execution_summary", None)
    if not isinstance(summary_payload, dict):
        return None
    stored = summary_payload.get("score")
    return stored if isinstance(stored, dict) else None


def _rule_sets_differ(baseline: Any, current: Any) -> bool:
    before = getattr(baseline, "rule_set_version", None)
    after = getattr(current, "rule_set_version", None)
    return bool(before and after and before != after)


def _is_verification(scan: Any) -> bool:
    scan_type = getattr(scan, "scan_type", None)
    return str(getattr(scan_type, "value", scan_type)) == "verification_scan"


__all__ = ["ComparisonResult"]
