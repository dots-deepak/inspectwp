"""Verification Scan Engine — comparing two scans.

WHAT IS HERE
    The answer to "what changed?" — the question behind the remediation loop. A customer
    fixes something, rescans, and needs to be told whether it worked.

THE PIPELINE

        baseline scan          current scan
              |                      |
              +----------+-----------+
                         |
        matcher.py    pair them by FINGERPRINT
                         |
        history.py    what this website has seen before
                         |
        diff.py       resolved / introduced / persisting / reappeared,
                      plus severity, evidence and article changes
                         |
        statistics.py score delta, severity delta, category deltas
                         |
        comparator.py one ComparisonResult
                         |
        serializer.py the documented payload

    `timeline.py` is the whole history the comparison sits inside; `engine.py` loads the
    scans and enforces §11.5's constraints.

THE THREE DECISIONS EVERYTHING ELSE FOLLOWS FROM

    1. MATCHING IS BY FINGERPRINT, NOT BY RULE ID.
       `scans.md` §11.4 says comparison is "by `rule_id`, not by `finding_id`", and its
       argument — a per-scan id cannot match across scans — is correct. It was written
       before the fingerprint existed.

       The fingerprint is strictly finer and agrees with `rule_id` for every rule shipped
       today. They diverge when a rule reports per object: a fix on one path with the same
       rule still failing on another reads as "persisting" under rule-id matching, and the
       fix is INVISIBLE. A verification scan exists to show a customer their fix worked, so
       the finer key wins. Reported grouped by rule, so §11.3's shape is unchanged.

    2. AN ABSENT RULE IS NOT A FIX.
       §11.5: "a rule may be absent because it was removed rather than because the issue
       was fixed... Silently reporting a removed rule as a fix would tell the user they
       solved a problem they never touched."

       This is the normal case, not an edge one: a verification scan runs ONE rule, so
       every other baseline finding is absent from it. Without the guard, verifying one
       header fix would report every other finding on the site as fixed. Baseline findings
       whose rule did not run go to `rules_no_longer_available`.

    3. A COMPARISON IS COMPUTED, NEVER STORED.
       Both scans are immutable (`ADR-010`) and every input is already persisted, so a
       comparison is a pure function of two scan ids and reproducible forever. §11.1
       requires it be computed server-side "because the comparison logic must match what
       Verification Reports contain... One implementation guarantees the dashboard and the
       report agree."

WHAT THIS PACKAGE MUST NEVER DO
    * Call AI. `RISK_PRIORITIZATION.md` §8.2: the model "does not compute a delta, classify
      a finding as resolved, or judge whether a three-point change is significant".
    * Recompute a score. Both scans carry the score their own algorithm version produced.
    * Modify a finding. The Findings Engine owns the lifecycle; this reads.
    * Read the clock in a way that changes a result — a comparison of two fixed points has
      a fixed answer, or a regenerated report would differ from the original.

FUTURE INTEGRATION
    Step 24's Verification Report renders `ComparisonResult` directly. Step 26's
    verification flow creates the scan whose outcome this reports, and needs nothing here
    to change: `_available_rule_ids` already narrows a single-rule scan correctly.
"""

from app.scanners.verification.comparator import ComparisonResult
from app.scanners.verification.diff import (
    DiffResult,
    FindingChange,
    PersistingFinding,
    classify,
    detect_changes,
)
from app.scanners.verification.engine import VerificationEngine
from app.scanners.verification.history import FindingHistoryIndex
from app.scanners.verification.matcher import MatchedPair, MatchResult, match
from app.scanners.verification.serializer import comparison_payload
from app.scanners.verification.statistics import (
    CategoryDelta,
    ScoreDelta,
    category_deltas,
    score_delta,
    severity_delta,
    summary,
)
from app.scanners.verification.timeline import Timeline, TimelineEntry

__all__ = [
    "CategoryDelta",
    "ComparisonResult",
    "DiffResult",
    "FindingChange",
    "FindingHistoryIndex",
    "MatchResult",
    "MatchedPair",
    "PersistingFinding",
    "ScoreDelta",
    "Timeline",
    "TimelineEntry",
    "VerificationEngine",
    "category_deltas",
    "classify",
    "comparison_payload",
    "detect_changes",
    "match",
    "score_delta",
    "severity_delta",
    "summary",
]
