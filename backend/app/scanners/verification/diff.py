"""Diff — classifying what the pairing means.

PURPOSE
    Turn a `MatchResult` into `scans.md` §11.4's four categories, plus the three kinds of
    change a persisting finding can carry.

RESPONSIBILITIES
    Classification. It loads nothing; the caller supplies the one piece of history the
    classification needs.

ARCHITECTURE DECISIONS

    §11.4's FOUR CATEGORIES, IMPLEMENTED AS DOCUMENTED:

        resolved     open in the baseline, absent in the current scan
        introduced   absent in the baseline, present now, NEVER SEEN BEFORE on this site
        persisting   present in both
        reappeared   present now, absent in the baseline, but previously resolved here

    THE `introduced` / `reappeared` DISTINCTION NEEDS HISTORY THE TWO SCANS DO NOT HOLD.
    Both categories look identical from the pair alone — present now, absent then. Only
    the website's earlier scans can tell them apart, which is why `classify` takes
    `previously_seen` rather than deriving it. §11.4 explains why the distinction is worth
    a query: "a regression deserves different attention from a first-time detection: it
    means a fix was undone, which usually indicates a deployment or configuration process
    problem rather than an unknown weakness."

    A REMOVED RULE IS NOT A FIX, AND THIS IS THE MOST DANGEROUS CASE IN THE FILE.
    §11.5: "When rule set versions differ, a rule may be absent because it was removed
    rather than because the issue was fixed... Silently reporting a removed rule as a fix
    would tell the user they solved a problem they never touched."

    So a baseline finding whose rule did not RUN in the current scan is reported in
    `rules_no_longer_available`, never in `resolved`. `available_rule_ids` is how the
    caller states which rules ran, and passing `None` means "unknown", which is treated
    as "everything ran" — the pre-Step-21 behaviour, and the only safe default for a
    caller that cannot tell.

    A VERIFICATION SCAN MAKES THIS THE NORMAL CASE, not an edge one. It runs one rule
    (`RULE_ENGINE.md` §18), so every OTHER baseline finding is absent from it. Without
    this guard, verifying one header fix would report every other finding on the site as
    resolved — the same failure mode the Findings Engine guards against when it refuses to
    resolve findings for rules that did not run. §11.5: "Comparing a Verification Scan is
    permitted; only verified rules are compared."

    THREE KINDS OF CHANGE ARE DETECTED ON A PERSISTING FINDING, and none of them makes it
    resolved:

      SEVERITY   the snapshot differs between scans. Usually the rule's severity was
                 revised, or it downgraded for this observation — the finding did not
                 change, our assessment of it did.
      EVIDENCE   the observed values differ while the fingerprint holds. A `Server`
                 header moving from `nginx/1.24.0` to `1.24.1` is exactly this, and
                 exactly why the fingerprint excludes observed values.
      ARTICLE    the pinned `knowledge_base_version` differs, so the guidance the
                 customer is now given is not the guidance they were given before.

PERFORMANCE
    One pass over each group. No I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models.enums import FindingStatus, Severity
from app.scanners.findings.lifecycle import OPEN_STATUSES
from app.scanners.verification.matcher import MatchedPair, MatchResult

#: Statuses whose findings are excluded from `resolved`.
#:
#: A finding the customer DISPUTED is not a finding they fixed. If a false positive
#: stopped being observed, reporting it as resolved would claim credit for a remediation
#: that never happened and would overwrite the customer's own assessment — the same
#: reasoning that keeps `FALSE_POSITIVE` out of the Findings Engine's scanner transitions.
_NOT_A_FIX = frozenset({FindingStatus.FALSE_POSITIVE})


@dataclass(frozen=True, slots=True)
class FindingChange:
    """One difference between the two occurrences of a persisting finding."""

    kind: str
    before: str | None
    after: str | None


@dataclass(frozen=True, slots=True)
class PersistingFinding:
    """A finding present in both scans, with whatever changed about it."""

    pair: MatchedPair
    changes: tuple[FindingChange, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.changes)

    def change_kinds(self) -> tuple[str, ...]:
        return tuple(change.kind for change in self.changes)


@dataclass(slots=True)
class DiffResult:
    """§11.4's four categories, plus the two the constraints require."""

    resolved: list[Any] = field(default_factory=list)
    introduced: list[Any] = field(default_factory=list)
    reappeared: list[Any] = field(default_factory=list)
    persisting: list[PersistingFinding] = field(default_factory=list)

    #: Baseline findings whose rule did not run in the current scan — §11.5.
    #: NOT counted as resolved. See ARCHITECTURE DECISIONS.
    unavailable: list[Any] = field(default_factory=list)
    #: Baseline findings that were disputed or already closed, so their absence is not a
    #: fix to report.
    excluded: list[Any] = field(default_factory=list)

    @property
    def net_change(self) -> int:
        """§11.3's `summary.net_change` — findings added minus findings removed.

        POSITIVE MEANS WORSE. A scan that introduced two and fixed one reports `1`, which
        is what §11.3's own example shows (2 introduced, 1 resolved, `net_change: 1`).
        Stated because the opposite sign convention is equally natural and would invert
        every arrow a client draws.
        """
        return len(self.introduced) + len(self.reappeared) - len(self.resolved)

    def changed_persisting(self) -> list[PersistingFinding]:
        return [item for item in self.persisting if item.changed]


def classify(
    matched: MatchResult,
    *,
    previously_seen: set[str] | None = None,
    available_rule_ids: set[str] | None = None,
) -> DiffResult:
    """Classify a pairing into §11.4's categories.

    `previously_seen` holds the fingerprints this website has produced BEFORE the baseline
    scan, and is what separates `introduced` from `reappeared`.

    `available_rule_ids` holds the rules the current scan actually ran. `None` means
    unknown and is treated as "all rules ran" — the only safe default, because a caller
    that cannot tell must not have its silence read as "no rules ran", which would report
    every finding as unavailable.
    """
    seen = previously_seen or set()
    result = DiffResult()

    for finding in matched.baseline_only:
        status = _status(finding)
        if status is not None and status in _NOT_A_FIX:
            result.excluded.append(finding)
            continue
        if status is not None and status not in OPEN_STATUSES:
            # Already resolved or closed BEFORE this comparison. Its absence now is not
            # news, and reporting it again would credit the same fix twice.
            result.excluded.append(finding)
            continue
        if available_rule_ids is not None and str(
            getattr(finding, "rule_id", "")
        ) not in available_rule_ids:
            result.unavailable.append(finding)
            continue
        result.resolved.append(finding)

    for finding in matched.current_only:
        from app.scanners.findings.deduplicator import fingerprint_of_row

        if fingerprint_of_row(finding) in seen:
            result.reappeared.append(finding)
        else:
            result.introduced.append(finding)

    result.persisting = [
        PersistingFinding(pair=pair, changes=tuple(detect_changes(pair)))
        for pair in matched.matched
    ]
    return result


def detect_changes(pair: MatchedPair) -> list[FindingChange]:
    """The three kinds of change a persisting finding can carry.

    ORDER IS FIXED — severity, evidence, article — so a regenerated report lists them
    identically. `reports.md` §10.4 promises identical content on regeneration, and an
    unordered set of changes would break that for no reason.
    """
    changes: list[FindingChange] = []

    before_severity = _severity(pair.baseline)
    after_severity = _severity(pair.current)
    if before_severity is not None and after_severity is not None and before_severity != after_severity:
        changes.append(
            FindingChange(
                kind="severity",
                before=before_severity.value,
                after=after_severity.value,
            )
        )

    before_evidence = _evidence_values(pair.baseline)
    after_evidence = _evidence_values(pair.current)
    if before_evidence != after_evidence and not _volatile(pair.rule_id):
        # The OBSERVED VALUES moved while the identity held. Reported as a change to a
        # persisting finding, never as a resolution — see the module docstring.
        changes.append(
            FindingChange(
                kind="evidence",
                before=_summarise(pair.baseline),
                after=_summarise(pair.current),
            )
        )

    before_article = getattr(pair.baseline, "knowledge_base_version", None)
    after_article = getattr(pair.current, "knowledge_base_version", None)
    if before_article != after_article:
        # The customer is now given different guidance for the same issue. Worth
        # surfacing: `knowledge_base.md` §7 makes a major version a substantive
        # remediation change, so the fix they were told to apply may have changed.
        changes.append(
            FindingChange(kind="knowledge_base", before=before_article, after=after_article)
        )

    return changes


def _volatile(rule_id: str) -> bool:
    """Whether this rule's observed values change every request by design.

    FOUND BY A LIVE RUN. `INF-010` reports Cloudflare's `CF-Ray`, a per-request trace
    identifier, so two scans of an unchanged site reported an evidence change — and every
    comparison of any CDN-fronted site would have reported one forever. A signal that
    fires on every scan is a signal nobody reads.

    The rule declares it (`BaseRule.volatile_evidence`), so the judgement sits with the
    author who knows what the value is. A rule that is not registered in this process
    reports `False`, which is the safe direction: a change is reported rather than
    silently dropped.
    """
    from app.scanners.rule_engine.registry import registry

    rule = registry.get(rule_id)
    return bool(getattr(rule, "volatile_evidence", False))


def _evidence_values(finding: Any) -> tuple[tuple[str, str], ...]:
    """The observed values of a finding's evidence, for change detection.

    Reads `observed` per item — the field the fingerprint deliberately EXCLUDES. So this
    detects exactly what the identity ignores, which is the point: together they say
    "the same issue, reporting something different".

    `raw` is not compared. It carries a redacted response line that can differ between
    scans for reasons that are not the finding — a timestamp inside a snippet, a byte
    count — and comparing it would report a change on every scan.
    """
    evidence = getattr(finding, "evidence", None)
    if not isinstance(evidence, dict):
        return ()
    items = evidence.get("items")
    if not isinstance(items, list):
        return ()
    return tuple(
        sorted(
            (str(item.get("subject") or ""), str(item.get("observed") or ""))
            for item in items
            if isinstance(item, dict)
        )
    )


def _summarise(finding: Any) -> str | None:
    return getattr(finding, "evidence_summary", None)


def _severity(finding: Any) -> Severity | None:
    raw = getattr(finding, "severity", None)
    if isinstance(raw, Severity):
        return raw
    if isinstance(raw, str):
        try:
            return Severity(raw)
        except ValueError:  # pragma: no cover
            return None
    return None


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


__all__ = [
    "DiffResult",
    "FindingChange",
    "PersistingFinding",
    "classify",
    "detect_changes",
]
