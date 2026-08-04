"""ScanOrchestrator — executing one scan.

PURPOSE
    Drive a single scan from `queued` to a terminal state: build the context,
    run the registered modules in order, record progress, and write the
    outcome.

RESPONSIBILITIES
    Execution mechanics ONLY. It detects nothing, evaluates no rule, and
    produces no finding. Every module it runs is registered from outside, so
    this file never grows a security check.

ARCHITECTURE DECISIONS
    THE MODULE REGISTRY IS EMPTY IN STEP 9. That is the deliverable, not a
    placeholder: the orchestrator is complete and correct with zero modules,
    and Steps 11 to 17 register theirs without editing this file.

    A SCAN ALWAYS REACHES A TERMINAL STATE. Every failure path — module error,
    timeout, cancellation, an exception nobody anticipated — ends in
    `completed`, `failed`, `cancelled`, or `timed_out`. A scan stuck at
    `running` is worse than a failed one: the client polls forever, and the
    per-website concurrency gate blocks every subsequent scan of that site.

    ONE MODULE'S FAILURE DOES NOT FAIL THE SCAN. SCANNER_MODULES.md §3
    requires modules to be independent, so a module that raises is recorded in
    `rules_failed` and the scan continues. A DNS module failing should not cost
    the user their header analysis.

    THE TIMEOUT IS ENFORCED AROUND THE WHOLE RUN, not per module. A scan that
    exceeds its ceiling is `timed_out` rather than `failed`, because scans.md
    distinguishes them and a timeout is retryable while a genuine failure may
    not be.

FUTURE INTEGRATION POINTS
    * Step 10 supplies the HTTP client the modules share.
    * Steps 11-14 register scanner modules via `register_module`.
    * Step 15's rule engine becomes a module that runs rules over collected
      evidence.
    * Step 18's Findings Engine consumes `ScanResult.findings`.
    * Step 19's scoring engine fills `security_score`, `grade`, `risk_level`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from app.core import scan_progress
from app.core.logging import get_logger
from app.scanners.context import ScanContext

logger = get_logger(__name__)


@dataclass(slots=True)
class ModuleResult:
    """What one scanner module produced.

    `findings` is deliberately untyped in Step 9. The Finding Instance shape
    belongs to the Findings Engine (Step 18), and committing to a structure
    here would fix it before the layer that owns it exists.
    """

    module_name: str
    succeeded: bool
    duration_ms: int
    findings: list[object] = field(default_factory=list)
    #: EVERY rule result, not only the ones that found something.
    #:
    #: Added in Step 20 for the Findings Engine, and the reason is a correctness one
    #: rather than a convenience. Resolving a finding requires knowing which rules
    #: ACTUALLY OBSERVED the target: a rule that skipped observed nothing, and reading
    #: its silence as absence would resolve findings nobody checked.
    #:
    #: `findings` cannot answer that — it holds only failures. So the full list
    #: travels alongside it, still as `list[object]`, so the orchestrator keeps no
    #: compile-time dependency on the rule engine.
    results: list[object] = field(default_factory=list)
    evidence: dict[str, object] = field(default_factory=dict)
    error: str | None = None


@dataclass(slots=True)
class ScanResult:
    """The outcome of one complete scan run."""

    status: str
    started_at: datetime
    completed_at: datetime
    duration_ms: int
    modules_run: list[ModuleResult] = field(default_factory=list)
    findings: list[object] = field(default_factory=list)
    #: Every rule result across every module — see `ModuleResult.results`.
    results: list[object] = field(default_factory=list)
    failure_reason: str | None = None
    failure_detail: str | None = None

    @property
    def modules_failed(self) -> int:
        return sum(1 for module in self.modules_run if not module.succeeded)

    @property
    def modules_succeeded(self) -> int:
        return sum(1 for module in self.modules_run if module.succeeded)

    # ── Rule aggregates ───────────────────────────────────────────────
    #
    # DERIVED FROM THE MODULES' EVIDENCE, not tracked separately. The
    # orchestrator still knows nothing about rules: it reads a documented key out
    # of a dict a module supplied, and returns zeros when no module supplied one.
    #
    # That indirection is deliberate. A typed `rule_report` field here would give
    # the orchestrator a compile-time dependency on the rule engine, and
    # RULE_ENGINE.md §2 requires a pack to be addable without touching the
    # engine — which has to include the thing that runs it.

    @property
    def rule_totals(self) -> dict[str, int]:
        """Summed `rule_execution` counters across every module that reported one.

        Summed rather than taken from one module, because a later SSL or DNS
        module will report its own. Absent keys contribute zero, so a module that
        reports a partial summary cannot corrupt the total.
        """
        keys = (
            "rules_total",
            "rules_executed",
            "rules_passed",
            "rules_failed",
            "rules_skipped",
            "rules_errored",
            "findings",
        )
        totals = dict.fromkeys(keys, 0)
        for module in self.modules_run:
            summary = module.evidence.get("rule_execution")
            if not isinstance(summary, dict):
                continue
            for key in keys:
                value = summary.get(key)
                if isinstance(value, int):
                    totals[key] += value
        return totals

    def rule_execution_summary(self) -> dict[str, object]:
        """The per-scan JSONB record for `scan_sessions.rule_execution_summary`.

        Carries each module's evidence verbatim alongside the totals. A support
        conversation about "why did this scan report nothing" is answered by the
        `reachable` flag and the probe budget in here, not by the counters.
        """
        return {
            "totals": self.rule_totals,
            "modules": [
                {
                    "module": module.module_name,
                    "succeeded": module.succeeded,
                    "duration_ms": module.duration_ms,
                    "error": module.error,
                    **module.evidence,
                }
                for module in self.modules_run
            ],
        }


class ScannerModule(Protocol):
    """The contract every scanner module implements.

    ONE METHOD, TAKING A CONTEXT AND RETURNING A RESULT. SCANNER_MODULES.md §3
    requires modules to be independent and to "never call one another
    directly"; a single-method protocol makes that structural rather than a
    convention, since a module holds no reference to any other.

    `name` maps to SCANNER_MODULES.md §4's execution order and is what
    `current_stage` reports to the status endpoint (scans.md §6.4).
    """

    name: str

    async def run(self, context: ScanContext) -> ModuleResult: ...


#: The registry. EMPTY IN STEP 9 — see the module docstring.
#:
#: Ordered, because SCANNER_MODULES.md §4 defines an execution priority: cheap
#: reachability checks precede expensive analysis, so an unreachable target
#: fails fast instead of after every module has timed out in turn.
_MODULES: list[ScannerModule] = []


def register_module(module: ScannerModule) -> None:
    """Register a scanner module. Called at import by Steps 11 onward.

    REGISTRATION IS ORDER-SENSITIVE and deliberately so — see `_MODULES`.
    """
    if any(existing.name == module.name for existing in _MODULES):
        raise ValueError(f"A scanner module named {module.name!r} is already registered.")
    _MODULES.append(module)
    logger.info("scanner.module_registered", module=module.name, position=len(_MODULES))


def registered_modules() -> tuple[ScannerModule, ...]:
    """The modules that will run, in order."""
    return tuple(_MODULES)


def clear_modules() -> None:
    """Empty the registry. TESTS ONLY."""
    _MODULES.clear()


class ScanOrchestrator:
    """Runs one scan.

    Constructed per scan. Holds no database session: persistence is the
    caller's, which keeps the orchestrator testable without a database and
    stops a module writing rows directly.
    """

    def __init__(
        self,
        context: ScanContext,
        *,
        modules: list[ScannerModule] | None = None,
        cancelled: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        self.context = context
        # Injected for tests; defaults to the global registry.
        self._modules = modules if modules is not None else list(_MODULES)
        # Polled between modules — see `run`.
        self._cancelled = cancelled

    async def run(self) -> ScanResult:
        """Execute every module and return the outcome. NEVER RAISES.

        THAT GUARANTEE IS THE POINT OF THIS METHOD. A raise here would leave
        the Scan Session at `running` forever: the client polls indefinitely,
        and the per-website concurrency gate blocks every future scan of that
        site until someone intervenes by hand.

        So every ordinary exception becomes a terminal `ScanResult`.

        `CancelledError` IS HANDLED SEPARATELY AND RE-RAISED. A worker shutting
        down mid-scan must still leave a coherent record — otherwise the scan
        sits at `running` and blocks the website forever — but swallowing the
        cancellation would also stop the worker from shutting down, so the
        record is written and the exception continues.

        `BaseException` IS NOT CAUGHT. `KeyboardInterrupt` and `SystemExit` must
        propagate: a scan record is not worth preventing an operator from
        stopping a process.
        """
        started_at = datetime.now(UTC)
        fields = self.context.log_fields()
        logger.info("scan.started", **fields, modules=len(self._modules))

        await scan_progress.mark_running(self.context.scan_id, started_at=started_at)

        try:
            result = await asyncio.wait_for(
                self._run_modules(started_at),
                timeout=self.context.timeout_seconds,
            )
        except TimeoutError:
            # DISTINCT FROM `failed`. scans.md separates the two, and the
            # distinction matters to the user: a timeout is usually a slow or
            # unresponsive target and is worth retrying, while a failure may
            # not be.
            logger.warning("scan.timed_out", **fields, timeout_seconds=self.context.timeout_seconds)
            result = self._terminal(
                "timed_out",
                started_at,
                failure_reason="scan_timeout",
                failure_detail=(
                    f"The scan exceeded its {self.context.timeout_seconds}-second ceiling."
                ),
            )
        except asyncio.CancelledError:
            # A worker shutting down mid-scan. The record is written so the scan
            # does not sit at `running` and block the website, and the
            # cancellation is then re-raised so the shutdown proceeds.
            logger.warning("scan.interrupted", **fields)
            await scan_progress.mark_terminal(self.context.scan_id, "cancelled")
            await self._record_interrupted(started_at)
            raise
        except Exception as exc:
            # The exception CLASS, never its message. A scanner exception can
            # carry a target URL with a path, and a driver exception can carry
            # a connection string (SECRETS_MANAGEMENT.md §7.4).
            logger.error("scan.crashed", **fields, error_class=type(exc).__name__)
            result = self._terminal(
                "failed",
                started_at,
                failure_reason="orchestrator_error",
                failure_detail=f"The scan engine failed with {type(exc).__name__}.",
            )

        await scan_progress.mark_terminal(self.context.scan_id, result.status)
        logger.info(
            "scan.finished",
            **fields,
            status=result.status,
            duration_ms=result.duration_ms,
            modules_run=len(result.modules_run),
            modules_failed=result.modules_failed,
        )
        return result

    async def _record_interrupted(self, started_at: datetime) -> ScanResult:
        """Shape a terminal result for an interrupted scan.

        Separate from `_terminal` only so the cancellation path reads as one
        statement at its call site — the record must be written before the
        exception is re-raised, and burying that in a longer expression is how
        it gets dropped in a later edit.
        """
        return self._terminal(
            "cancelled",
            started_at,
            failure_reason="worker_shutdown",
            failure_detail="The worker shut down while this scan was running.",
        )

    async def _run_modules(self, started_at: datetime) -> ScanResult:
        """Run each registered module in order."""
        results: list[ModuleResult] = []
        findings: list[object] = []
        rule_results: list[object] = []
        total = len(self._modules)

        for index, module in enumerate(self._modules):
            # CANCELLATION IS CHECKED BETWEEN MODULES, never inside one.
            #
            # scans.md §9.2 refuses to cancel a RUNNING scan through the API
            # precisely because killing it mid-request wastes the target's
            # resources. This check exists for the other case: a scan cancelled
            # while queued, whose task the worker picked up anyway. Stopping at
            # a module boundary leaves a coherent partial record.
            if self._cancelled is not None and await self._cancelled():
                logger.info("scan.cancelled_mid_run", **self.context.log_fields())
                return self._terminal("cancelled", started_at, modules_run=results)

            await scan_progress.set_stage(
                self.context.scan_id,
                stage=module.name,
                stages_completed=index,
            )

            results.append(await self._run_one(module))
            findings.extend(results[-1].findings)
            rule_results.extend(results[-1].results)

        await scan_progress.set_stage(self.context.scan_id, stage=None, stages_completed=total)

        result = self._terminal("completed", started_at, modules_run=results)
        result.findings = findings
        result.results = rule_results
        return result

    async def _run_one(self, module: ScannerModule) -> ModuleResult:
        """Run one module, converting any failure into a recorded result.

        A MODULE FAILURE DOES NOT FAIL THE SCAN. SCANNER_MODULES.md §3 requires
        independence, so a DNS module that raises must not cost the user their
        header analysis. The failure is recorded and the scan continues — which
        is also what `rules_failed` on the Scan Session reports.
        """
        began = datetime.now(UTC)
        try:
            result = await module.run(self.context)
            result.duration_ms = self._elapsed_ms(began)
            return result
        except Exception as exc:
            logger.warning(
                "scan.module_failed",
                **self.context.log_fields(),
                module=module.name,
                error_class=type(exc).__name__,
            )
            return ModuleResult(
                module_name=module.name,
                succeeded=False,
                duration_ms=self._elapsed_ms(began),
                error=type(exc).__name__,
            )

    def _terminal(
        self,
        status: str,
        started_at: datetime,
        *,
        modules_run: list[ModuleResult] | None = None,
        failure_reason: str | None = None,
        failure_detail: str | None = None,
    ) -> ScanResult:
        completed_at = datetime.now(UTC)
        return ScanResult(
            status=status,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=int((completed_at - started_at).total_seconds() * 1000),
            modules_run=modules_run or [],
            failure_reason=failure_reason,
            failure_detail=failure_detail,
        )

    @staticmethod
    def _elapsed_ms(since: datetime) -> int:
        return int((datetime.now(UTC) - since).total_seconds() * 1000)


__all__ = [
    "ModuleResult",
    "ScanOrchestrator",
    "ScanResult",
    "ScannerModule",
    "clear_modules",
    "register_module",
    "registered_modules",
]
