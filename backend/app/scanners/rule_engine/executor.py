"""`RuleExecutor` — runs rules and refuses to let one of them stop a scan.

PURPOSE
    Execute a list of rules against one context, isolating every failure.

RESPONSIBILITIES
    RULE_ENGINE.md §17's guarantee, in one place: "Log the error, Continue
    scanning, Mark the rule as failed, Do not terminate the scan." It decides
    nothing about what a rule checks and nothing about what happens to the
    results.

ARCHITECTURE DECISIONS
    THE EXCEPTION BOUNDARY IS HERE, AND ONLY HERE.
    `BaseRule.execute` deliberately does not catch. §17 is not really about
    catching exceptions — it is about what the SCAN does when a rule breaks,
    and that decision belongs to the thing that owns the loop. Split across
    two files, "does a broken rule stop the scan?" would have two answers.

    A BROKEN RULE PRODUCES AN `ERROR` RESULT, NOT A PASS.
    The tempting shortcut is to swallow the exception and move on. That
    produces a scan where a rule that crashed on every site looks exactly like
    a rule that found nothing wrong — the customer sees a clean report, we see
    no signal, and the check silently stops working. `RuleOutcome.ERROR` keeps
    it visible in `rules_failed` on the scan session and in the logs.

    `asyncio.CancelledError` IS NOT AN ERROR RESULT.
    It means the scan is being torn down — a user cancelled, or the task hit
    its ceiling. Recording it as a rule failure would blame the rule for a
    decision made above it, and swallowing it would break cancellation
    entirely. It is recorded and re-raised, the same contract
    `ScanOrchestrator` already follows.

SECURITY CONSIDERATIONS
    THE PER-RULE TIMEOUT IS PARTIAL, AND SAYING SO MATTERS.
    `asyncio.timeout` can only interrupt a coroutine at an `await`. A rule that
    does pure computation — which most header rules are — cannot be interrupted
    by it, so a genuine runaway loop inside a rule will block the event loop
    until the scan-level timeout in the Celery task fires.

    That is the real backstop, and it is why `DEFAULT_SCAN_TIMEOUT_SECONDS`
    exists at the orchestrator level. The per-rule timeout catches the case it
    can catch — a rule awaiting something slow — and its presence here is not a
    claim that a rule cannot hang the loop. Keeping rules I/O-free is what makes
    that acceptable.

FUTURE INTEGRATION
    `run_parallel` implements §13. It is available and not the default; see its
    docstring for why turning it on for header rules would buy nothing.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter

import structlog

from app.models.enums import RuleCategory
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.exceptions import RuleExecutionError, RuleTimeoutError
from app.scanners.rule_engine.result import RuleOutcome, RuleResult

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class ExecutionReport:
    """What one execution pass produced.

    The counts are DERIVED, never incremented as the pass runs. A counter
    updated in a loop can disagree with the results it counts — one `continue`
    in the wrong place and the scan reports 46 rules while holding 47 results.
    Deriving them means they cannot.
    """

    results: list[RuleResult] = field(default_factory=list)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
    duration_ms: int = 0

    @property
    def findings(self) -> list[RuleResult]:
        """Only the failures. These become Finding Instances."""
        return [r for r in self.results if r.is_finding]

    @property
    def rules_executed(self) -> int:
        return sum(1 for r in self.results if r.counts_as_executed)

    @property
    def rules_passed(self) -> int:
        return sum(1 for r in self.results if r.outcome is RuleOutcome.PASSED)

    @property
    def rules_failed(self) -> int:
        """Rules that FOUND something. Not rules that broke — see `rules_errored`.

        The word "failed" is overloaded and the distinction is the whole point:
        a rule that failed the target found a problem, a rule that errored found
        nothing at all. Reporting them as one number would let a scanner defect
        read as a set of security findings.
        """
        return sum(1 for r in self.results if r.outcome is RuleOutcome.FAILED)

    @property
    def rules_skipped(self) -> int:
        return sum(1 for r in self.results if r.outcome is RuleOutcome.SKIPPED)

    @property
    def rules_errored(self) -> int:
        return sum(1 for r in self.results if r.outcome is RuleOutcome.ERROR)

    @property
    def error_rate(self) -> float:
        """Fraction of rules that broke.

        Watched rather than displayed: a rate above zero across many scans is a
        scanner defect, and it will not show up anywhere else — a broken rule
        produces no findings, and missing findings are invisible.
        """
        return self.rules_errored / len(self.results) if self.results else 0.0

    def to_summary(self) -> dict[str, object]:
        return {
            "rules_total": len(self.results),
            "rules_executed": self.rules_executed,
            "rules_passed": self.rules_passed,
            "rules_failed": self.rules_failed,
            "rules_skipped": self.rules_skipped,
            "rules_errored": self.rules_errored,
            "findings": len(self.findings),
            "duration_ms": self.duration_ms,
        }


class RuleExecutor:
    """Runs rules against a context, isolating each one."""

    __slots__ = ("_timeout_override",)

    def __init__(self, *, timeout_override: float | None = None) -> None:
        """`timeout_override` replaces every rule's declared budget.

        For tests, which need a short timeout without editing a rule, and for
        an operator who needs to tighten every budget at once during an
        incident. `None` — the normal case — means each rule's own
        `timeout_seconds` applies.
        """
        self._timeout_override = timeout_override

    # ── Sequential execution — the default ────────────────────────────

    async def run(self, rules: Sequence[BaseRule], context: RuleContext) -> ExecutionReport:
        """Run every rule in the order given.

        THE ORDER IS THE CALLER'S. `RuleRegistry.rules_for_scan` has already
        applied §12; re-sorting here would make the registry's ordering
        advisory, and two places deciding order means neither is authoritative.
        """
        report = ExecutionReport()
        started = perf_counter()

        for rule in rules:
            report.results.append(await self.run_rule(rule, context))

        report.duration_ms = int((perf_counter() - started) * 1000)
        report.completed_at = datetime.now(UTC)

        logger.info(
            "rule_execution_completed",
            scan_id=str(context.scan_id),
            **report.to_summary(),
        )
        return report

    # ── Parallel execution — RULE_ENGINE.md §13 ───────────────────────

    async def run_parallel(
        self, rules: Sequence[BaseRule], context: RuleContext
    ) -> ExecutionReport:
        """Run independent category groups simultaneously — §13.

        §13's example is Headers, SSL and DNS running at once. Groups are
        categories, because §2 makes every rule independent of every other, so
        the only reason to keep any order at all is §12's request efficiency —
        and that reason applies BETWEEN categories, not within them.

        AVAILABLE, NOT THE DEFAULT, and the reason is worth stating plainly:
        header rules are pure string inspection with no `await` in them, so
        gathering them concurrently on one event loop runs them in exactly the
        same sequence at exactly the same speed, plus task overhead. This path
        becomes worth using when a category does real I/O — DNS lookups,
        certificate fetches — and it exists now so those modules do not have to
        add it under time pressure.

        RESULTS COME BACK IN THE CALLER'S ORDER, NOT COMPLETION ORDER — the
        same principle `run` states, applied at group granularity. Groups are
        formed by first appearance in `rules`, so a list from
        `RuleRegistry.rules_for_scan` produces §12 order here as well, and a
        slow DNS group still precedes a fast header group in the report.

        This matters more than it looks: §2 requires rules to be deterministic,
        and a report whose row order depended on which group happened to finish
        first would make two identical scans produce two different documents.
        """
        report = ExecutionReport()
        started = perf_counter()

        # `defaultdict` preserves insertion order, so groups appear in the
        # order their first rule appeared in `rules` — see the docstring. That
        # is deliberately NOT a re-sort: re-deriving §12 order here would make
        # the registry's ordering advisory, and two places deciding order means
        # neither is authoritative.
        groups: dict[RuleCategory | None, list[BaseRule]] = defaultdict(list)
        for rule in rules:
            groups[rule.category].append(rule)

        ordered_groups = list(groups.items())
        completed = await asyncio.gather(
            *(self._run_group(group, context) for _, group in ordered_groups)
        )

        for group_results in completed:
            report.results.extend(group_results)

        report.duration_ms = int((perf_counter() - started) * 1000)
        report.completed_at = datetime.now(UTC)

        logger.info(
            "rule_execution_completed",
            scan_id=str(context.scan_id),
            mode="parallel",
            groups=len(ordered_groups),
            **report.to_summary(),
        )
        return report

    async def _run_group(self, rules: Sequence[BaseRule], context: RuleContext) -> list[RuleResult]:
        """One category, in order. Groups run against each other, not within."""
        return [await self.run_rule(rule, context) for rule in rules]

    # ── The §17 boundary ──────────────────────────────────────────────

    async def run_rule(self, rule: BaseRule, context: RuleContext) -> RuleResult:
        """Run one rule. NEVER RAISES for an ordinary failure.

        This is §17 in code. Every path returns a `RuleResult`; the only
        exception that escapes is `CancelledError`, and a `BaseException` that
        is not `Exception` — `KeyboardInterrupt`, `SystemExit` — which must
        propagate because the process is going down and pretending otherwise
        would just delay it.
        """
        timeout = self._timeout_override or rule.timeout_seconds
        started = perf_counter()

        try:
            async with asyncio.timeout(timeout):
                return await rule.execute(context)

        except asyncio.CancelledError:
            # The SCAN is being cancelled, not the rule. Recorded so the log
            # shows where the scan stopped, then re-raised so cancellation
            # actually cancels. See ARCHITECTURE DECISIONS.
            logger.info(
                "rule_cancelled",
                scan_id=str(context.scan_id),
                rule_id=rule.rule_id,
            )
            raise

        except TimeoutError:
            # `asyncio.timeout` raises the builtin TimeoutError on 3.11+.
            # Distinct from an exception because the causes differ — see
            # `RuleTimeoutError`'s docstring.
            duration_ms = int((perf_counter() - started) * 1000)
            logger.warning(
                "rule_timeout",
                scan_id=str(context.scan_id),
                rule_id=rule.rule_id,
                timeout_seconds=timeout,
                duration_ms=duration_ms,
            )
            # Constructed rather than raised: the message is single-sourced
            # with the exception a caller would see if timeouts ever became
            # fatal, so the two cannot drift into describing the same event
            # differently.
            result = RuleResult.errored(rule.rule_id, str(RuleTimeoutError(rule.rule_id, timeout)))
            result.duration_ms = duration_ms
            return result

        except Exception as exc:
            duration_ms = int((perf_counter() - started) * 1000)
            # `exc_info` carries the traceback; the message alone is rarely
            # enough to find a defect in a rule nobody is watching.
            logger.error(
                "rule_execution_failed",
                scan_id=str(context.scan_id),
                rule_id=rule.rule_id,
                rule_version=rule.version,
                error_type=type(exc).__name__,
                duration_ms=duration_ms,
                exc_info=exc,
            )
            # The error TYPE, not `str(exc)`. An exception message can carry
            # the target's response content, and this string is stored on the
            # scan and shown to the user — a rule that crashed on a page
            # fragment must not paste that fragment into the report.
            # `RuleExecutionError` formats exactly that, and nothing more.
            result = RuleResult.errored(rule.rule_id, str(RuleExecutionError(rule.rule_id, exc)))
            result.duration_ms = duration_ms
            return result


__all__ = ["ExecutionReport", "RuleExecutor"]
