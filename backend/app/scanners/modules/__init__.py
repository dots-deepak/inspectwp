"""Scanner modules — the pieces `ScanOrchestrator` runs.

PURPOSE
    Hold the modules registered with the orchestrator, and register them.

WHY THIS PACKAGE EXISTS
    `ScanOrchestrator` drives a scan and, by design, knows nothing about what a
    scan does. Its module registry was empty from Step 9 onward, which meant
    every rule pack built since was registered with the rule engine and
    unreachable from `POST /scans` — a scan ran, succeeded, and reported zero
    findings.

    This package is the join. A module fetches, collects, and hands evidence to
    the rule engine; the orchestrator sequences modules and owns the scan's
    terminal state.

ARCHITECTURE DECISIONS
    REGISTRATION IS AN IMPORT SIDE EFFECT, AS IT IS FOR RULES. `load_modules()`
    imports each module and registers it, so a module that fails to import fails
    at startup rather than producing a scan that quietly does less.

    ONE MODULE, NOT ONE PER RULE PACK. `EvidenceScanModule` fetches the homepage
    once, runs the collectors once, builds one `RuleContext`, and runs every
    registered rule against it.

    A module per pack would fetch the homepage per pack — SCANNER_CATALOG.md §14
    asks rules to "avoid duplicate network calls", and the client's per-scan cache
    would mask the duplication rather than remove it. It would also give each pack
    its own request budget, which is the growth `collectors/budget.py` exists to
    prevent.

FUTURE INTEGRATION
    An SSL module and a DNS module join this list when their collectors exist,
    each contributing fields to the context the rule module builds. Step 18's
    Findings Engine consumes `ScanResult.findings`, which this module populates
    with `RuleResult` objects.
"""

from __future__ import annotations

import structlog

from app.scanners.orchestrator import register_module, registered_modules

logger = structlog.get_logger(__name__)


def load_modules() -> int:
    """Register every scanner module. Returns how many are registered.

    IDEMPOTENT, like `app.scanners.rules.load_all`. Both the FastAPI lifespan and
    a Celery worker call it without knowing whether the other did, and
    `register_module` raises on a duplicate name.
    """
    from app.scanners.modules.evidence import EvidenceScanModule

    existing = {module.name for module in registered_modules()}

    if EvidenceScanModule.name not in existing:
        register_module(EvidenceScanModule())

    count = len(registered_modules())
    logger.info("scanner_modules_loaded", modules=count)
    return count


__all__ = ["load_modules"]
