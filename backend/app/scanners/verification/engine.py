"""Verification engine — loading two scans and comparing them.

PURPOSE
    The one entry point for comparing scans: resolve the baseline, enforce §11.5's
    constraints, load what is needed, and return a `ComparisonResult`.

RESPONSIBILITIES
    Loading, validation and sequencing. Every classification belongs to `diff.py`, every
    number to `statistics.py`.

ARCHITECTURE DECISIONS

    §11.5's CONSTRAINTS ARE ENFORCED BEFORE ANY DATA IS LOADED.
    A comparison that cannot be valid should cost one indexed lookup, not two finding sets
    and a history query. The order also matters for what a caller learns: ownership first,
    so an unowned scan is a 404 before any other condition confirms it exists.

    THE BASELINE DEFAULTS TO THE PREVIOUS COMPLETED SCAN, per §11.2's parameter table.
    A caller comparing "against last time" should not have to find last time itself, and
    letting each client pick its own default is how two surfaces end up comparing against
    different baselines.

    A VERIFICATION SCAN AS THE CURRENT SCAN IS THE CASE THAT NEEDS CARE.
    It runs one rule (`RULE_ENGINE.md` §18), so every other baseline finding is absent
    from it. §11.5 permits the comparison and constrains it: "only verified rules are
    compared." `_available_rule_ids` is how that holds — a baseline finding whose rule did
    not run is reported in `rules_no_longer_available` rather than as resolved.

    WITHOUT THAT GUARD, verifying one header fix would report every other finding on the
    site as fixed. It is the same failure the Findings Engine guards against when it
    refuses to resolve findings for rules that did not run, and the same one that made the
    latest-scan scope skip verification scans in Step 20.

    WHICH RULES RAN IS READ FROM THE SCAN'S OWN RECORD.
    `rule_execution_summary.modules[].results` holds every rule id and outcome, written by
    the scan that produced it. Reading it means the comparison uses what THAT scan did,
    not what the current release would do — and a scan recorded before that summary
    existed yields `None`, which is treated as "everything ran": the only safe default,
    because reading silence as "nothing ran" would report every finding as unavailable.

PERFORMANCE
    Per comparison: two indexed scan lookups, two findings queries by
    `scan_session_id` (`idx_finding_instances_scan_session_id`), one bounded prior-findings
    query for the reappearance history, and one bounded timeline query. Everything after
    that is arithmetic over tens of rows.

FUTURE EXTENSIONS
    A verification scan that re-runs a single rule and closes the loop end to end is Step
    26; this engine already reports its outcome correctly, which is what made it possible
    to build the two in either order.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog

from app.models.enums import ScanStatus
from app.scanners.verification.comparator import ComparisonResult
from app.scanners.verification.diff import classify
from app.scanners.verification.history import FindingHistoryIndex
from app.scanners.verification.matcher import match
from app.scanners.verification.timeline import TIMELINE_LIMIT, Timeline

logger = structlog.get_logger(__name__)

#: How many prior findings to load when deciding `introduced` versus `reappeared`.
#:
#: Scoped to the rules the current scan produced findings for, so this bounds the number
#: of occurrences PER RULE rather than the whole history. Fifty covers a fingerprint that
#: has come and gone twenty-five times.
HISTORY_WINDOW = 50


class VerificationEngine:
    """Compares two scans. Holds the caller's session."""

    def __init__(self, session: Any) -> None:
        self.session = session

    async def compare(
        self,
        *,
        current_scan_id: UUID,
        owner_id: UUID,
        baseline_scan_id: UUID | None = None,
        include_timeline: bool = True,
    ) -> ComparisonResult:
        """Compare a scan against a baseline — §11.

        `baseline_scan_id` defaults to the previous completed scan of the same website
        (§11.2). Raises `NotFoundError` for an unowned or missing scan, and the §11.5
        errors for a comparison that cannot be made.
        """
        from app.exceptions.base import NotFoundError, ValidationFailedError
        from app.exceptions.scan import ScanNotCompletedError, SourceScanInvalidError
        from app.repositories.scan_session import ScanSessionRepository

        scans = ScanSessionRepository(self.session)

        current = await scans.get_owned(current_scan_id, owner_id)
        if current is None:
            # OWNERSHIP FIRST. An unowned scan is answered 404 before any other condition
            # can confirm it exists — AUTHORIZATION.md §8.2.
            raise NotFoundError()

        if baseline_scan_id is None:
            baseline = await self._previous_completed(current)
            if baseline is None:
                raise SourceScanInvalidError(
                    "This is the website's first completed scan, so there is nothing to "
                    "compare it against."
                )
        else:
            if baseline_scan_id == current_scan_id:
                # §11.5 — "Comparing a scan with itself: 422 validation_failed."
                raise ValidationFailedError(
                    "A scan cannot be compared with itself.",
                    details={
                        "fields": [
                            {
                                "field": "against",
                                "code": "inconsistent_fields",
                                "message": "Choose a different baseline scan.",
                            }
                        ]
                    },
                )
            baseline = await scans.get_owned(baseline_scan_id, owner_id)
            if baseline is None:
                raise NotFoundError()

        if baseline.website_id != current.website_id:
            # §11.5 — comparing across websites compares unrelated things.
            raise SourceScanInvalidError(
                "Both scans must belong to the same website."
            )

        for scan, role in ((baseline, "baseline"), (current, "current")):
            if scan.status is not ScanStatus.COMPLETED:
                raise ScanNotCompletedError(scan.id, scan.status.value, role=role)

        return await self._compare_loaded(
            baseline=baseline, current=current, include_timeline=include_timeline
        )

    async def _compare_loaded(
        self, *, baseline: Any, current: Any, include_timeline: bool
    ) -> ComparisonResult:
        """Load the findings and history, then classify."""
        from app.repositories.finding import FindingRepository

        findings = FindingRepository(self.session)
        baseline_findings = await findings.list_for_scan_all(baseline.id)
        current_findings = await findings.list_for_scan_all(current.id)

        matched = match(baseline_findings, current_findings)

        history = await self._history_for(
            website_id=current.website_id,
            current_findings=current_findings,
            exclude_scan_ids=(baseline.id, current.id),
        )
        # BOUNDED BY THE CURRENT SCAN, with the two compared scans already excluded from
        # the index. So "previously seen" means any occurrence on this website, in any
        # OTHER scan, before now — which is §11.4's "previously ... on this website".
        #
        # Using the BASELINE's moment instead would misclassify the ordinary regression
        # shape: present in scan 25, absent in 26, present in 27 is a reappearance, and
        # scan 25 is not before the baseline.
        previously_seen = history.fingerprints_before(current.completed_at)

        diff = classify(
            matched,
            previously_seen=previously_seen,
            available_rule_ids=_available_rule_ids(current),
        )

        timeline = Timeline()
        if include_timeline:
            from app.repositories.scan_session import ScanSessionRepository

            scans = ScanSessionRepository(self.session)
            rows = await scans.score_history(current.website_id, limit=TIMELINE_LIMIT * 2)
            timeline = Timeline.from_scans(rows, limit=TIMELINE_LIMIT)

        result = ComparisonResult.build(
            baseline=baseline,
            current=current,
            match=matched,
            diff=diff,
            history=history,
            timeline=timeline,
        )

        logger.info(
            "verification.compared",
            website_id=str(current.website_id),
            baseline_scan_id=str(baseline.id),
            current_scan_id=str(current.id),
            verified=result.verified,
            rule_set_changed=result.rule_set_changed,
            partial_scan=result.partial_scan,
            **result.summary,
        )
        return result

    async def _previous_completed(self, current: Any) -> Any | None:
        """§11.2's default baseline — the previous completed scan of the same website.

        THE PREVIOUS ONE BY COMPLETION TIME, not by scan number. They almost always agree,
        but two scans queued together can complete out of order, and "the scan before this
        one" means the one whose results the customer saw last.
        """
        from app.repositories.scan_session import ScanSessionRepository

        return await ScanSessionRepository(self.session).previous_completed(
            website_id=current.website_id, before=current.completed_at
        )

    async def _history_for(
        self,
        *,
        website_id: UUID,
        current_findings: list[Any],
        exclude_scan_ids: tuple[UUID, ...],
    ) -> FindingHistoryIndex:
        """Prior occurrences of the rules the current scan found, for §11.4's distinction.

        SCOPED TO THE RULES INVOLVED. Only a finding whose rule appears in the current scan
        can be a reappearance, so loading the website's whole history would read thousands
        of rows to answer a question about tens.
        """
        from app.repositories.finding import FindingRepository

        rule_ids = sorted({str(getattr(item, "rule_id", "")) for item in current_findings} - {""})
        if not rule_ids:
            return FindingHistoryIndex()

        rows = await FindingRepository(self.session).prior_for_rules(
            website_id,
            rule_ids=rule_ids,
            limit=HISTORY_WINDOW * len(rule_ids),
        )
        return FindingHistoryIndex.from_findings(
            [row for row in rows if row.scan_session_id not in exclude_scan_ids]
        )


def _available_rule_ids(scan: Any) -> set[str] | None:
    """The rules that actually RAN in a scan, from its own execution record.

    Returns `None` when the scan has no record of which rules ran — a scan from before the
    summary existed. `None` means "assume everything ran", which is the safe direction: the
    alternative would report every baseline finding as unavailable and hide every genuine
    fix.

    Reads `rule_execution_summary.modules[].results`, which the scan that produced it
    wrote. `RuleOutcome` values `passed` and `failed` mean the rule evaluated the target;
    `skipped` and `error` mean it did not, and a rule that did not evaluate cannot have
    verified anything.
    """
    summary = getattr(scan, "rule_execution_summary", None)
    if not isinstance(summary, dict):
        return None
    modules = summary.get("modules")
    if not isinstance(modules, list):
        return None

    available: set[str] = set()
    found_any = False
    for module in modules:
        if not isinstance(module, dict):
            continue
        results = module.get("results")
        if not isinstance(results, list):
            continue
        found_any = True
        for entry in results:
            if not isinstance(entry, dict):
                continue
            if entry.get("outcome") in ("passed", "failed") and entry.get("rule_id"):
                available.add(str(entry["rule_id"]))

    return available if found_any else None


__all__ = ["HISTORY_WINDOW", "VerificationEngine"]
