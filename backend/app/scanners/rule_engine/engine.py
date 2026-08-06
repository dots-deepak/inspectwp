"""`RuleEngine` — the one entry point the rest of the system uses.

PURPOSE
    Turn "scan this context" into a set of verified results, by selecting rules
    from the registry and running them through the executor.

RESPONSIBILITIES
    Composition and the two scan types RULE_ENGINE.md §18 defines. It selects
    nothing new and executes nothing itself — `RuleRegistry` decides which
    rules, `RuleExecutor` runs them.

ARCHITECTURE DECISIONS
    A FACADE, NOT A THIRD IMPLEMENTATION.
    Registry and executor are separately useful and separately testable — a
    test of duplicate detection should not need an event loop, and a test of
    the §17 boundary should not need a registry. But every caller wants both,
    and if each caller wired them itself, each would decide independently
    whether disabled rules run and whether §12 order applies. This class makes
    that decision once.

    §1: "The Rule Engine should never know how reports are generated, how AI
    works, or how the frontend displays results. Its responsibility ends after
    producing verified findings." So `run()` returns an `ExecutionReport` and
    stops. It writes nothing, scores nothing, and holds no database session.

    THE ENGINE IS STATELESS AND SHARED.
    One instance serves every scan; per-scan state lives in the context and the
    report. A field on the engine holding the current scan would be a
    cross-tenant data leak the moment two scans ran concurrently in one worker,
    which is the normal case.

SECURITY CONSIDERATIONS
    ADR-006 — passive only — holds structurally rather than by review: the
    engine receives an already-fetched context and passes it to rules that have
    no client. There is no path from a rule to a request, so no rule can be
    written that probes a target, regardless of what its author intends.

    ADR-010 — findings immutable — holds for the same reason: the engine
    produces values, and Step 18 decides what is written.

FUTURE INTEGRATION
    Step 13 registers the HDR pack, and this file does not change. Step 18
    consumes `ExecutionReport.findings`. Step 19's score calculator consumes
    the same report. Neither is referenced here, per §1.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import structlog

from app.models.enums import RuleCategory
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.executor import ExecutionReport, RuleExecutor
from app.scanners.rule_engine.registry import RuleRegistry
from app.scanners.rule_engine.registry import registry as default_registry

logger = structlog.get_logger(__name__)


class RuleEngine:
    """Selects rules and runs them. See the module docstring."""

    __slots__ = ("_executor", "_registry")

    def __init__(
        self,
        *,
        rule_registry: RuleRegistry | None = None,
        executor: RuleExecutor | None = None,
    ) -> None:
        """Both dependencies are injectable, and both default to the real one.

        Injection is for TESTS, which need a registry holding two fixture rules
        rather than the production catalog. Production constructs
        `RuleEngine()` and gets the process registry.
        """
        self._registry = rule_registry if rule_registry is not None else default_registry
        self._executor = executor if executor is not None else RuleExecutor()

    @property
    def rule_registry(self) -> RuleRegistry:
        return self._registry

    # ── §18 Rescan Workflow ───────────────────────────────────────────

    async def run_full_scan(
        self,
        context: RuleContext,
        *,
        categories: Iterable[RuleCategory] | None = None,
        enabled_rule_ids: frozenset[str] | None = None,
    ) -> ExecutionReport:
        """§18: "Runs every enabled rule."

        `categories` narrows the pass without changing what "enabled" means —
        for a scan type that covers only headers, or for a plan tier that does
        not include DNS checks. Narrowing is the caller's decision; the engine
        does not know what a plan is.
        """
        rules = self._registry.rules_for_scan(
            categories=categories, enabled_rule_ids=enabled_rule_ids
        )
        logger.info(
            "full_scan_started",
            scan_id=str(context.scan_id),
            rules=len(rules),
            categories=[c.value for c in categories] if categories else None,
        )
        return await self._executor.run(rules, context)

    async def run_verification_scan(
        self, context: RuleContext, rule_ids: Sequence[str]
    ) -> ExecutionReport:
        """§18: "Runs only the rules associated with selected findings."

        This is how a user confirms a fix. §18 wants it to "complete within
        seconds whenever possible", which it does for a reason that has nothing
        to do with this method: the expensive part of a scan is fetching the
        target, and re-running four rules against an already-fetched context
        costs microseconds.

        Unknown ids are skipped rather than fatal — see
        `RuleRegistry.rules_for_scan` for why a retired rule must not fail the
        whole rescan.
        """
        rules = self._registry.rules_for_scan(rule_ids=rule_ids)
        logger.info(
            "verification_scan_started",
            scan_id=str(context.scan_id),
            requested=len(rule_ids),
            resolved=len(rules),
        )
        return await self._executor.run(rules, context)

    async def run(
        self,
        context: RuleContext,
        *,
        rule_ids: Sequence[str] | None = None,
        categories: Iterable[RuleCategory] | None = None,
        enabled_rule_ids: frozenset[str] | None = None,
    ) -> ExecutionReport:
        """Dispatch on whether specific rules were requested.

        The single call site for a caller that does not want to know which of
        §18's two scan types it is performing — the scan orchestrator, which
        reads `rule_ids` off the scan session and passes it through.
        """
        if rule_ids:
            return await self.run_verification_scan(context, rule_ids)
        return await self.run_full_scan(
            context, categories=categories, enabled_rule_ids=enabled_rule_ids
        )

    # ── Introspection ─────────────────────────────────────────────────

    def rule_count(self) -> int:
        """How many rules would run in a full scan.

        Reported at startup. A deployment that silently registers fewer rules
        than the previous one is a regression nothing else would surface — the
        scans keep succeeding, they just check less.
        """
        return len(self._registry.rules_for_scan())

    def catalog(self) -> list[dict[str, object]]:
        """Every rule's §7 manifest, for the rule catalog endpoint."""
        return self._registry.manifest()


#: The process-wide engine, over the process-wide registry.
engine = RuleEngine()


__all__ = ["RuleEngine", "engine"]
