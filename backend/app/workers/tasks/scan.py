"""Scan execution task — the Celery boundary.

PURPOSE
    Take a scan id off the `scans` queue, run the orchestrator, and write the
    outcome back.

RESPONSIBILITIES
    Bridging Celery's synchronous task model to the async application. It
    contains no scan logic — the orchestrator has that, and the service owns
    every state transition.

ARCHITECTURE DECISIONS
    THE TASK ARGUMENT IS A SCAN ID AND NOTHING ELSE. CELERY.md §6.6: "Task
    Arguments Are Identifiers Only." A serialized context in the message would
    be stale by the time it ran, and would put a target URL into the broker
    where it outlives the scan.

    THE TASK IS IDEMPOTENT, which `acks_late` requires (§6.4). A redelivered
    task finds the scan already terminal and returns without re-running it —
    otherwise a worker crash would scan the target a second time, which is
    exactly the outbound traffic the per-domain ceiling exists to bound.

    IT OWNS ITS OWN EVENT LOOP AND SESSION. Celery's prefork pool runs tasks in
    a synchronous worker process with no loop, so `asyncio.run` creates one per
    task. A module-level engine would be shared across forked children and
    produce cross-process connection corruption; building it inside the task
    keeps every connection in the process that opened it.

    THE QUEUE IS `scans`, NOT `scan_queue`. CELERY.md §4.1 names the queues,
    and §4.3 makes an unrouted task a configuration error rather than a
    default. The Step 9 brief proposed `scan_queue`; the documented name wins.

FUTURE INTEGRATION POINTS
    Steps 11-17 register scanner modules; this task changes not at all. Step 18
    consumes `ScanResult.findings`, and Step 19 supplies score and grade to
    `record_result`.
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

from app.core.logging import get_logger
from app.core.platform import configure_event_loop_policy
from app.workers.celery_app import celery_app

logger = get_logger(__name__)

#: docs/04_API/scans.md §8.4 — "Transient failures are retried by the worker up
#: to three times with backoff before the scan is marked failed."
#:
#: §8.4: "Retries are invisible to the client: the scan stays `running`
#: throughout and reaches `failed` only after retries are exhausted." That is
#: why the retry lives HERE rather than as an endpoint — a client-visible retry
#: would contradict the documented contract.
MAX_TASK_RETRIES = 3
RETRY_BACKOFF_SECONDS = 5


@celery_app.task(
    # THE NAME MUST MATCH THE CONFIGURED ROUTE. `celery_app.py` registers
    # `app.workers.tasks.scan.*` -> `scans`, so a task named
    # `backend.tasks.scan.execute` — the literal prefix in CELERY.md §4.2 —
    # would match no route and land on `default`, where a worker sized for
    # email would run a thirty-second HTTP scan.
    #
    # §4.2's documented property is that routing is EXPLICIT per task, not that
    # the prefix is spelled `backend`; the prefix here follows the actual
    # package path, which is what Celery matches against.
    name="app.workers.tasks.scan.execute",
    bind=True,
    max_retries=MAX_TASK_RETRIES,
    # `acks_late` is set globally per CELERY.md §6.3; stated here because the
    # idempotency this task provides is what makes it safe.
    acks_late=True,
)
def execute_scan(self: Any, scan_id: str, request_id: str | None = None) -> dict[str, Any]:
    """Execute one scan. Called by a `scans` worker.

    RETURNS A SUMMARY DICT rather than raising on scan failure. A scan that
    fails is a successful TASK — scans.md §8.1: "The HTTP request succeeded;
    the scan did not." Raising would make Celery retry a scan that already
    reached a terminal state and recorded why.

    The task retries only on INFRASTRUCTURE failure — the database being
    unreachable, the event loop failing to start — because those leave no
    record at all.
    """
    # Must run before the loop is created; psycopg rejects Windows' default
    # ProactorEventLoop.
    configure_event_loop_policy()

    try:
        return asyncio.run(_execute(UUID(scan_id), request_id))
    except Exception as exc:
        logger.error(
            "scan.task_failed",
            scan_id=scan_id,
            error_class=type(exc).__name__,
            retries=self.request.retries,
        )
        # Retry only if a record was never written. Exhausting retries leaves
        # the scan wherever `_execute` left it, which is terminal in every path
        # that got far enough to matter.
        raise self.retry(exc=exc, countdown=RETRY_BACKOFF_SECONDS * (2**self.request.retries))


def _severity_counts(findings: list[Any]) -> dict[str, int]:
    """Count findings per severity for the scan session's breakdown columns.

    DUCK-TYPED ON `severity` RATHER THAN IMPORTING `RuleResult`. This task module
    is the boundary between Celery and the scanner, and giving it a typed
    dependency on the rule engine's result class would make the worker's import
    graph reach into the engine for the sake of five integers.

    A finding whose severity is missing or unrecognised is not counted, and the
    scan's `findings_count` still includes it — so the breakdown can undercount
    while the total stays right, which is the safe direction: a missing row in a
    severity chart is visible, an inflated Critical count is not.
    """
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for finding in findings:
        severity = getattr(finding, "severity", None)
        key = getattr(severity, "value", severity)
        if isinstance(key, str) and key in counts:
            counts[key] += 1
    return counts


async def _execute(scan_id: UUID, request_id: str | None) -> dict[str, Any]:
    """The async half. One session, closed before the loop ends."""
    from app.db.session import dispose_engine, get_session_factory
    from app.scanners.orchestrator import ScanOrchestrator
    from app.services.scan import ScanService

    factory = get_session_factory()

    try:
        async with factory() as session:
            service = ScanService(session)

            scan = await service.mark_running(scan_id)
            if scan is None:
                # IDEMPOTENCY. The scan is already terminal — cancelled while
                # queued, or this task was redelivered after a crash. Returning
                # without running is what makes `acks_late` safe.
                logger.info("scan.task_skipped", scan_id=str(scan_id), reason="not_queued")
                return {"scan_id": str(scan_id), "status": "skipped"}

            context = await service.build_context(scan_id, request_id=request_id)

            orchestrator = ScanOrchestrator(
                context,
                cancelled=lambda: service.is_cancelled(scan_id),
            )
            result = await orchestrator.run()

            from app.models.enums import ScanStatus

            totals = result.rule_totals

            await service.record_result(
                scan_id,
                status=ScanStatus(result.status),
                duration_ms=result.duration_ms,
                failure_reason=result.failure_reason,
                failure_detail=result.failure_detail,
                # RULE COUNTS, NOT MODULE COUNTS. Before the rule engine was
                # wired these columns held the number of modules that ran, so a
                # whole scan reported `rules_executed=1`. They now hold what
                # their names say — see `ScanService.record_result`.
                rules_total=totals["rules_total"],
                rules_executed=totals["rules_executed"],
                rules_passed=totals["rules_passed"],
                # `rules_failed` is rules that FOUND something, which is what the
                # column means to a reader. A rule that ERRORED found nothing, and
                # counting it here would let a scanner defect read as a set of
                # security findings.
                rules_failed=totals["rules_failed"],
                rules_skipped=totals["rules_skipped"],
                findings_count=totals["findings"],
                severity_counts=_severity_counts(result.findings),
                rule_execution_summary=result.rule_execution_summary(),
            )

            return {
                "scan_id": str(scan_id),
                "status": result.status,
                "duration_ms": result.duration_ms,
                "modules_run": len(result.modules_run),
                "findings": totals["findings"],
            }
    finally:
        # The engine must not outlive the loop that created its connections.
        # Leaving it open leaks a pool per task in a prefork worker.
        await dispose_engine()


__all__ = ["MAX_TASK_RETRIES", "execute_scan"]
