"""Matching — deciding that two findings from two scans are the same issue.

PURPOSE
    Pair the baseline scan's findings with the current scan's, so everything else can be
    derived from what paired and what did not.

RESPONSIBILITIES
    Identity and pairing. It classifies nothing — `diff.py` reads the pairing and decides
    what is resolved, introduced, persisting or reappeared.

THE MATCHING KEY, AND A DOCUMENTED DIVERGENCE

    `scans.md` §11.4 says: "Comparison is by `rule_id`, not by `finding_id`. Finding
    Instances are per-scan and immutable, so the same issue produces a different
    `finding_id` on every scan; the rule is what identifies the issue across time."

    That sentence's argument is against `finding_id`, and it is correct — a per-scan
    identifier cannot match across scans. It was written before the fingerprint existed.

    MATCHING IS BY FINGERPRINT, which the Step 21 brief asks for and which Step 20 built
    for exactly this purpose: `(website, rule_id, detail_code, location, evidence
    identity)`. It is strictly FINER than `rule_id`, and the two agree for every rule
    shipped today, because each produces at most one finding per scan.

    They diverge the moment a rule reports per object, which the Cookie and WordPress
    packs will:

        baseline   HDR-002 missing on /a   and   HDR-002 missing on /b
        current    HDR-002 missing on /b

        by rule_id      -> "persisting". The fix on /a is INVISIBLE.
        by fingerprint  -> /a resolved, /b persisting. Which is what happened.

    A verification scan exists to show a customer that their fix worked. A matching key
    that can hide a fix defeats the feature, so the finer key wins and the divergence is
    recorded in `ROADMAP.md`.

    THE REPORTED SHAPE IS UNCHANGED. §11.3's entries are keyed by `rule_id` and carry no
    location, so `diff.py` groups by `rule_id` for the payload and adds `location`
    alongside. A client written against §11.3 sees the same fields; a client that wants
    the finer granularity has it.

WHY NOT COMPARE EVIDENCE VALUES
    The fingerprint deliberately excludes observed values — see `deduplicator.py`. If it
    did not, a `Server` header changing from `nginx/1.24.0` to `nginx/1.24.1` would
    report the finding as resolved and a new one introduced, on a site where nothing
    happened. Evidence CHANGE is detected separately, in `diff.py`, and reported as a
    change to a persisting finding rather than as a resolution.

PERFORMANCE
    Two dictionaries and one pass over each side: O(baseline + current). Fingerprints are
    recomputed from the rows rather than read from a column — see `deduplicator.py` for
    why that is stronger than storing them — which costs one SHA-256 per finding over a
    handful of short strings.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.scanners.findings.deduplicator import fingerprint_of_row


@dataclass(frozen=True, slots=True)
class MatchedPair:
    """One issue present in both scans."""

    fingerprint: str
    baseline: Any
    current: Any

    @property
    def rule_id(self) -> str:
        return str(getattr(self.current, "rule_id", ""))


@dataclass(slots=True)
class MatchResult:
    """The complete pairing of two scans' findings.

    THE THREE LISTS ARE EXHAUSTIVE AND DISJOINT. Every baseline finding is in exactly one
    of `matched` or `baseline_only`, and every current finding in exactly one of `matched`
    or `current_only`. `test_the_pairing_is_exhaustive_and_disjoint` asserts it, because a
    finding that fell out of every group would silently disappear from the comparison —
    and the most likely one to disappear is the one the customer just fixed.
    """

    matched: list[MatchedPair] = field(default_factory=list)
    baseline_only: list[Any] = field(default_factory=list)
    current_only: list[Any] = field(default_factory=list)
    #: Findings dropped because two in one scan shared a fingerprint. Should always be
    #: zero: Step 20's Findings Engine guarantees one row per fingerprint per scan. Kept
    #: as a counter so a regression there is visible here rather than silently halving a
    #: comparison.
    duplicates_ignored: int = 0

    def fingerprints(self) -> set[str]:
        return (
            {pair.fingerprint for pair in self.matched}
            | {fingerprint_of_row(row) for row in self.baseline_only}
            | {fingerprint_of_row(row) for row in self.current_only}
        )


def index_by_fingerprint(findings: list[Any]) -> tuple[dict[str, Any], int]:
    """`fingerprint -> finding`, and how many collided.

    THE FIRST OCCURRENCE WINS on a collision, matching `Deduplicator`'s behaviour so the
    two layers agree about which row represents an issue. Ordered input therefore gives
    an ordered, stable result.
    """
    index: dict[str, Any] = {}
    duplicates = 0
    for finding in findings:
        fingerprint = fingerprint_of_row(finding)
        if fingerprint in index:
            duplicates += 1
            continue
        index[fingerprint] = finding
    return index, duplicates


def match(baseline: list[Any], current: list[Any]) -> MatchResult:
    """Pair two scans' findings by fingerprint.

    Order is preserved from the CURRENT scan for matched and current-only entries, and
    from the BASELINE for baseline-only ones. Both inputs arrive sorted by severity then
    detection time (the findings repository's default), so a comparison reads
    highest-risk first without re-sorting — and a regenerated report matches, which
    `reports.md` §10.4 requires.
    """
    baseline_index, baseline_duplicates = index_by_fingerprint(baseline)
    current_index, current_duplicates = index_by_fingerprint(current)

    matched: list[MatchedPair] = []
    current_only: list[Any] = []
    for fingerprint, finding in current_index.items():
        counterpart = baseline_index.get(fingerprint)
        if counterpart is None:
            current_only.append(finding)
        else:
            matched.append(
                MatchedPair(fingerprint=fingerprint, baseline=counterpart, current=finding)
            )

    baseline_only = [
        finding
        for fingerprint, finding in baseline_index.items()
        if fingerprint not in current_index
    ]

    return MatchResult(
        matched=matched,
        baseline_only=baseline_only,
        current_only=current_only,
        duplicates_ignored=baseline_duplicates + current_duplicates,
    )


def group_by_rule(findings: list[Any]) -> dict[str, list[Any]]:
    """`rule_id -> findings`, preserving order within each rule.

    Used to render §11.3's rule-keyed payload from fingerprint-level matching. One
    remediation fixes every instance of a rule, so grouping is also what stops a single
    recurring rule from filling a summary — the same reasoning
    `RISK_PRIORITIZATION.md` §7.2 applies to recommendations.
    """
    grouped: dict[str, list[Any]] = defaultdict(list)
    for finding in findings:
        grouped[str(getattr(finding, "rule_id", ""))].append(finding)
    return dict(grouped)


__all__ = ["MatchResult", "MatchedPair", "group_by_rule", "index_by_fingerprint", "match"]
