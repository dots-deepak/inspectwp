"""Findings Engine — the one place a `finding_instances` row is written.

PURPOSE
    Take a scan's rule results and leave the database consistent: new findings
    inserted, findings that are no longer observed resolved, reappearances recorded.

RESPONSIBILITIES
    Sequencing the stages and owning the write. It detects nothing, scores nothing,
    and renders nothing.

ARCHITECTURE DECISIONS

    THE WHOLE SCAN IS ONE UNIT OF WORK.
    `DATABASE_SCHEMA.md` §19 lists finding creation among the operations that
    require a transaction. `FindingRepository.bulk_create` puts every finding in one
    flush, and the caller wraps this call and `record_result` in one
    `transaction()` — so a scan is recorded with all of its findings or with none.

    A scan persisted with a PARTIAL finding list is the worst available outcome: it
    understates the customer's risk while looking entirely successful, and nothing
    in the record says otherwise.

    ONE UNMAPPED RULE DOES NOT COST A SCAN ITS OTHER FINDINGS.
    A rule with no catalog row or no published article cannot be stored, and the
    engine records its id and continues. The alternative — abort the scan — trades
    fifty real findings for a seeding defect that a log line reports just as well.
    The count is in the summary, so the gap is visible rather than silent.

    RESOLUTION IS SCOPED TO THE RULES THAT ACTUALLY OBSERVED THE TARGET.
    This is the correctness question the whole reconciliation turns on. A
    verification scan runs ONE rule (`RULE_ENGINE.md` §18). If absence were read as
    resolution without asking which rules ran, verifying `FIL-006` would resolve
    every other finding on the website — reported to the customer as forty fixes
    they never made.

    `observed_rule_ids` therefore carries only rules whose outcome was PASSED or
    FAILED. A SKIPPED rule evaluated nothing and an ERRORED rule evaluated nothing;
    both are excluded, for the same reason the DNS pack refuses to read `SERVFAIL`
    as absence. It is the same mistake, one layer up.

    A RULE THAT FAILED IS STILL AN OBSERVER, and that matters. If `HDR-001` failed
    last scan with `header_absent` and fails this scan with `max_age_too_short`,
    those are two different fingerprints: the first is gone and must resolve, the
    second is new. Excluding failed rules from the observer set would leave the old
    fingerprint open forever, and the customer would see a problem they fixed sitting
    beside the one they introduced.

    THE SEVERITY BREAKDOWN COMES FROM THE PERSISTED ROWS, NOT FROM THE RESULTS.
    `normalise_severity` lets an administrator's catalog edit change a finding's
    severity, so a count taken from `RuleResult.severity` can disagree with the rows
    it claims to describe. `scan_sessions.critical_count` and
    `GET /scans/{id}/findings?severity=critical` would then return different numbers
    for the same scan, and there would be no way to tell which was wrong.

PERFORMANCE
    Per scan: one pair of catalog queries per DISTINCT rule that fired (memoised by
    the mapper), one insert for every finding, one query for the website's open
    findings, and one query for recent prior findings of the rules that fired.
    Everything is index-backed — `security_checks.rule_id` unique,
    `idx_knowledge_base_published`, `idx_finding_instances_status`, and
    `idx_finding_instances_website_rule`, the composite `finding_instances.md` §15
    documents for exactly this comparison.

    It runs in a Celery worker after the network phase, so it competes with nothing
    a user is waiting on.

FUTURE INTEGRATION
    Step 21's score engine reads the rows this writes rather than the results it was
    given, so a score can never disagree with the findings behind it. Step 26's
    verification flow supplies a one-element `observed_rule_ids`, and the scoping
    above is what makes that safe.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import structlog

from app.models.enums import Severity
from app.models.finding_instance import FindingInstance
from app.repositories.finding import FindingRepository
from app.scanners.findings.builder import CandidateFinding, FindingBuilder
from app.scanners.findings.deduplicator import Deduplicator, fingerprint_of_row
from app.scanners.findings.exceptions import FindingsEngineError
from app.scanners.findings.lifecycle import FindingLifecycle
from app.scanners.findings.mapper import KnowledgeBaseMapper
from app.scanners.rule_engine.result import RuleResult

logger = structlog.get_logger(__name__)

#: How many prior findings to load per rule when looking for a reappearance.
#:
#: A reappearance only needs the most recent prior occurrence of a fingerprint, so a
#: small window is sufficient and a large one would load a website's whole history
#: into a worker every scan. Twenty-five is generous: it covers a fingerprint that
#: has come and gone twelve times.
REAPPEARANCE_WINDOW = 25


@dataclass(slots=True)
class FindingsReport:
    """What the engine did, for the scan record and for support.

    Every counter here answers a question a support conversation actually asks.
    "The scan says 16 findings and I see 15" is answered by `unmapped_rule_ids`;
    "why did three findings disappear" is answered by `resolved`.
    """

    findings: list[FindingInstance] = field(default_factory=list)
    resolved: int = 0
    reappeared: int = 0
    duplicates_collapsed: int = 0
    #: Rules that fired but could not be stored — a seeding defect. See §7.7.
    unmapped_rule_ids: list[str] = field(default_factory=list)
    rules_resolved_against: int = 0

    @property
    def created(self) -> int:
        return len(self.findings)

    def severity_counts(self) -> dict[str, int]:
        """Per-severity counts, from the PERSISTED rows. See ARCHITECTURE DECISIONS.

        Every severity is present with a zero rather than omitted. A caller
        rendering a chart must not have to distinguish "no critical findings" from
        "the key is missing", and a sparse dict guarantees that eventually someone
        will not.
        """
        counts = {member.value: 0 for member in Severity}
        for finding in self.findings:
            key = getattr(finding.severity, "value", finding.severity)
            if isinstance(key, str) and key in counts:
                counts[key] += 1
        return counts

    def to_summary(self) -> dict[str, Any]:
        """The `rule_execution_summary.findings_engine` record."""
        return {
            "created": self.created,
            "resolved": self.resolved,
            "reappeared": self.reappeared,
            "duplicates_collapsed": self.duplicates_collapsed,
            "unmapped_rule_ids": list(self.unmapped_rule_ids),
            "rules_resolved_against": self.rules_resolved_against,
            "severity_counts": self.severity_counts(),
        }


class FindingsEngine:
    """Persists a scan's findings. One instance per scan; holds the caller's session."""

    def __init__(self, session: Any) -> None:
        self.session = session
        self.findings = FindingRepository(session)
        self.mapper = KnowledgeBaseMapper(session)
        self.lifecycle = FindingLifecycle()

    async def persist(
        self,
        *,
        scan_session_id: UUID,
        website_id: UUID,
        target_url: str,
        results: list[RuleResult],
        reconcile: bool = True,
    ) -> FindingsReport:
        """Convert a scan's results into rows, then reconcile earlier findings.

        DOES NOT COMMIT. The caller owns the transaction, so a scan's findings and
        its counters become durable together — see ARCHITECTURE DECISIONS.

        `reconcile=False` exists for a scan that must not touch history: a failed or
        timed-out scan observed only part of the site, and treating its silence as
        absence would resolve findings nobody checked. The caller decides, because
        only it knows the scan's terminal state.
        """
        report = FindingsReport()

        candidates = await self._build(
            results,
            scan_session_id=scan_session_id,
            website_id=website_id,
            target_url=target_url,
            report=report,
        )

        if candidates:
            report.findings = await self.findings.bulk_create(
                [candidate.to_row() for candidate in candidates]
            )
            for candidate, row in zip(candidates, report.findings, strict=True):
                FindingLifecycle.record_created(
                    candidate.rule_id,
                    finding_id=row.id,
                    scan_session_id=scan_session_id,
                )

        if reconcile:
            await self._reconcile(
                website_id=website_id,
                scan_session_id=scan_session_id,
                results=results,
                candidates=candidates,
                report=report,
            )

        logger.info(
            "findings.persisted",
            scan_id=str(scan_session_id),
            website_id=str(website_id),
            **{key: value for key, value in report.to_summary().items() if key != "severity_counts"},
        )
        return report

    # ── Build ─────────────────────────────────────────────────────────

    async def _build(
        self,
        results: list[RuleResult],
        *,
        scan_session_id: UUID,
        website_id: UUID,
        target_url: str,
        report: FindingsReport,
    ) -> list[CandidateFinding]:
        """Map, build and deduplicate every failed result."""
        builder = FindingBuilder(
            scan_session_id=scan_session_id,
            website_id=website_id,
            target_url=target_url,
        )
        deduplicator = Deduplicator()

        for result in results:
            if not result.is_finding:
                continue
            try:
                mapping = await self.mapper.resolve(result.rule_id)
                deduplicator.add(builder.build(result, mapping))
            except FindingsEngineError as exc:
                # A PLATFORM DATA DEFECT, LOGGED LOUDLY AND SURVIVED. See
                # `exceptions.py`: the alternative loses every other finding in the
                # scan to fix a counter.
                report.unmapped_rule_ids.append(result.rule_id)
                logger.error(
                    "findings.rule_not_storable",
                    rule_id=result.rule_id,
                    scan_id=str(scan_session_id),
                    reason=type(exc).__name__,
                    detail=str(exc),
                )

        report.duplicates_collapsed = deduplicator.duplicates_collapsed
        return deduplicator.unique

    # ── Reconcile ─────────────────────────────────────────────────────

    async def _reconcile(
        self,
        *,
        website_id: UUID,
        scan_session_id: UUID,
        results: list[RuleResult],
        candidates: list[CandidateFinding],
        report: FindingsReport,
    ) -> None:
        """Resolve what is gone, and note what has come back."""
        observed = sorted({result.rule_id for result in results if result.counts_as_executed})
        report.rules_resolved_against = len(observed)
        present = {candidate.fingerprint for candidate in candidates}

        if observed:
            await self._resolve_absent(
                website_id=website_id,
                scan_session_id=scan_session_id,
                observed_rule_ids=observed,
                present=present,
                report=report,
            )

        if candidates:
            await self._note_reappearances(
                website_id=website_id,
                scan_session_id=scan_session_id,
                candidates=candidates,
                report=report,
            )

    async def _resolve_absent(
        self,
        *,
        website_id: UUID,
        scan_session_id: UUID,
        observed_rule_ids: list[str],
        present: set[str],
        report: FindingsReport,
    ) -> None:
        """Mark every open finding this scan looked for and did not find.

        THE WHOLE SERIES IS RESOLVED, not only the most recent row. A fingerprint
        present in scans 1 to 5 left five open rows, and resolving only the newest
        would leave four permanently open — inflating `count_open_for_website` and
        every dashboard built on it with issues that no longer exist.

        Rows from THIS scan are excluded at the query, not filtered afterwards: they
        were just inserted, their fingerprints are in `present` by definition, and
        loading them back only to skip them is work with a chance of a mistake in it.
        """
        open_findings = await self.findings.open_for_website(
            website_id,
            rule_ids=observed_rule_ids,
            exclude_scan_session_id=scan_session_id,
        )

        for finding in open_findings:
            if fingerprint_of_row(finding) in present:
                # Still present. Its lifecycle is untouched: the customer's
                # acknowledgement or in-progress state survives a re-scan, which is
                # what `findings.md` §8.6 means by status being metadata about
                # remediation rather than part of the detection.
                continue
            if self.lifecycle.resolve_absent(finding, scan_session_id=scan_session_id) is not None:
                report.resolved += 1

        if report.resolved:
            await self.session.flush()

    async def _note_reappearances(
        self,
        *,
        website_id: UUID,
        scan_session_id: UUID,
        candidates: list[CandidateFinding],
        report: FindingsReport,
    ) -> None:
        """Emit `finding.reappeared` for a series whose earlier occurrence was closed.

        NOTHING IS WRITTEN. §12 requires the event; `lifecycle.py` explains why the
        historical resolved row is not edited — scan 12's record that the issue was
        absent at scan 12 was true, and an immutable record must not be made to say
        otherwise.

        ONE QUERY FOR EVERY RULE THAT FIRED, not one per candidate. Grouping in
        Python costs nothing and keeps the reconciliation at a fixed number of
        queries however many findings a scan produced.
        """
        rule_ids = sorted({candidate.rule_id for candidate in candidates})
        prior = await self.findings.prior_for_rules(
            website_id,
            rule_ids=rule_ids,
            exclude_scan_session_id=scan_session_id,
            limit=REAPPEARANCE_WINDOW * len(rule_ids),
        )

        by_fingerprint: dict[str, list[FindingInstance]] = defaultdict(list)
        for row in prior:
            by_fingerprint[fingerprint_of_row(row)].append(row)

        for candidate, row in zip(candidates, report.findings, strict=False):
            series = by_fingerprint.get(candidate.fingerprint)
            if not series:
                continue
            # `prior_for_rules` returns newest first, so the head is the occurrence
            # immediately before this one. Only IT decides: a fingerprint resolved
            # once and continuously present since is not reappearing now.
            if str(getattr(series[0].status, "value", series[0].status)) in (
                "resolved",
                "closed",
            ):
                FindingLifecycle.record_reappearance(
                    finding_id=row.id,
                    rule_id=candidate.rule_id,
                    website_id=website_id,
                    scan_session_id=scan_session_id,
                )
                report.reappeared += 1


__all__ = ["REAPPEARANCE_WINDOW", "FindingsEngine", "FindingsReport"]
