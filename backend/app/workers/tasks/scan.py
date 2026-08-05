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

THE FINDINGS ENGINE AND THE SCAN RECORD COMMIT TOGETHER.
    `DATABASE_SCHEMA.md` §19 requires both finding creation and scan completion to be
    transactional, and they have to be the SAME transaction. A scan recorded with a
    partial finding list understates the customer's risk while looking entirely
    successful, and nothing in the record says otherwise.

    So both calls sit inside one `transaction()` block. `transaction()` nests safely
    and the OUTERMOST block commits, so the service's own inner block joins this one
    rather than committing early.

    IF PERSISTENCE FAILS, THE SCAN IS STILL RECORDED.
    The rollback would otherwise leave the scan at `running` forever: the client polls
    indefinitely and the per-website concurrency gate blocks every future scan of that
    site. So the failure is caught, the scan reaches its terminal state with its rule
    counters, and the summary says findings were not written — which is the same
    reasoning that makes `ScanOrchestrator.run` promise never to raise.

FUTURE INTEGRATION POINTS
    Steps 11-19 register scanner modules; this task changes not at all for a new pack.
    Step 21 supplies score, grade and risk level to `record_result`, computed from the
    rows the Findings Engine has by then written.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.core.logging import get_logger
from app.core.platform import configure_event_loop_policy
from app.db.utils import transaction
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

    THE FALLBACK ONLY. Since Step 20 the authoritative counts come from
    `FindingsReport.severity_counts()`, computed from the rows that were actually
    written — because an administrator's catalog edit can change a finding's severity
    relative to what the rule reported (`findings/builder.py`, `normalise_severity`),
    and a count taken from the results could then disagree with the findings it claims
    to describe. `GET /scans/{id}` and `GET /findings?severity=critical` returning
    different numbers for one scan is precisely the quiet inaccuracy that erodes
    trust in every other number on the page.

    This remains for the path where persistence failed: the counters must still say
    something true about what the scanner saw.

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


@dataclass(slots=True)
class _RecordArgs:
    """The scan-record fields that do not depend on whether findings persisted.

    Grouped so the two `record_result` call sites — the normal path and the
    persistence-failed path — cannot drift apart. Two call sites with twelve
    keyword arguments each is how one of them ends up missing `rules_skipped`.
    """

    status: Any
    duration_ms: int
    failure_reason: str | None
    failure_detail: str | None
    totals: dict[str, int]
    #: Step 22's score columns. Empty when scoring did not run, so `record_result`
    #: writes `None` and the scan reads as "not measured" rather than as zero.
    #:
    #: Assigned after construction rather than defaulted, because `slots=True` plus a
    #: mutable default needs `field(default_factory=...)` and ruff's RUF009 rejects a
    #: call in a dataclass default. One line in `__post_init__` is the plainer fix.
    score: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.score is None:
            self.score = {}


async def _record(
    service: Any,
    scan_id: UUID,
    args: _RecordArgs,
    severity_counts: dict[str, int],
    summary: dict[str, Any],
) -> None:
    """Write the terminal scan record.

    RULE COUNTS, NOT MODULE COUNTS. Before the rule engine was wired these columns
    held the number of modules that ran, so a whole scan reported
    `rules_executed=1`.

    `rules_failed` is rules that FOUND something, which is what the column means to a
    reader. A rule that ERRORED found nothing, and counting it here would let a
    scanner defect read as a set of security findings.
    """
    await service.record_result(
        scan_id,
        status=args.status,
        duration_ms=args.duration_ms,
        failure_reason=args.failure_reason,
        failure_detail=args.failure_detail,
        rules_total=args.totals["rules_total"],
        rules_executed=args.totals["rules_executed"],
        rules_passed=args.totals["rules_passed"],
        rules_failed=args.totals["rules_failed"],
        rules_skipped=args.totals["rules_skipped"],
        findings_count=args.totals["findings"],
        severity_counts=severity_counts,
        rule_execution_summary=summary,
        **args.score,
    )


async def _persist_findings(session: Any, context: Any, result: Any) -> Any:
    """Convert this scan's rule results into `finding_instances` rows.

    RECONCILIATION IS SKIPPED FOR A SCAN THAT DID NOT COMPLETE. A failed, timed-out
    or cancelled scan observed only part of the site, and treating its silence as
    absence would resolve findings nobody checked — the same mistake as reading a DNS
    `SERVFAIL` as a missing record, one layer up.

    The findings it DID produce are still stored: they were observed, and discarding
    real evidence because a later module timed out would lose information the customer
    needs.
    """
    from app.scanners.findings.engine import FindingsEngine

    engine = FindingsEngine(session)
    return await engine.persist(
        scan_session_id=context.scan_id,
        website_id=context.website_id,
        target_url=context.primary_url,
        results=[item for item in result.results if hasattr(item, "outcome")],
        reconcile=result.status == "completed",
    )


async def _calculate_score(session: Any, context: Any, result: Any, report: Any) -> Any:
    """Score the scan from the rows the Findings Engine just wrote.

    RETURNS `None` FOR A SCAN THAT DID NOT COMPLETE, so `record_result` writes a null
    score. A failed, timed-out or cancelled scan observed only part of the site, and a
    score computed from a partial observation is not a low score — it is a wrong one.
    `websites.md` §11.4: "A score of `0` means 'scanned and catastrophic'. A score of
    `null` means 'not yet scanned'."

    `executed_rule_ids` IS THE INPUT THAT KEEPS THE SCORE HONEST. Only categories with
    a rule that actually evaluated the target are scored, so the four unbuilt packs
    contribute nothing instead of contributing full marks — see
    `scoring/categories.py`.
    """
    if result.status != "completed":
        return None

    from app.scanners.scoring.engine import ScoreEngine

    executed: set[str] = set()
    skipped: set[str] = set()
    for item in result.results:
        outcome = getattr(getattr(item, "outcome", None), "value", None)
        rule_id = getattr(item, "rule_id", None)
        if not rule_id:  # pragma: no cover - every result carries one
            continue
        if outcome in ("passed", "failed"):
            executed.add(rule_id)
        elif outcome is not None:
            skipped.add(rule_id)

    return await ScoreEngine(session).score_scan(
        scan_session_id=context.scan_id,
        website_id=context.website_id,
        findings=list(report.findings),
        executed_rule_ids=executed,
        skipped_rule_ids=skipped,
    )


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
            summary = result.rule_execution_summary()
            severity_counts = _severity_counts(result.findings)
            persisted = 0

            record = _RecordArgs(
                status=ScanStatus(result.status),
                duration_ms=result.duration_ms,
                failure_reason=result.failure_reason,
                failure_detail=result.failure_detail,
                totals=totals,
            )

            try:
                # ONE TRANSACTION FOR THE FINDINGS, THE SCORE AND THE SCAN RECORD —
                # see the module docstring. The service's own `transaction()` block
                # nests inside this one, so this block owns the commit.
                async with transaction(session):
                    report = await _persist_findings(session, context, result)
                    persisted = report.created
                    summary["findings_engine"] = report.to_summary()
                    severity_counts = report.severity_counts()

                    # SCORING READS THE PERSISTED ROWS, NOT THE RULE RESULTS. An
                    # administrator's catalog edit can change what a finding was
                    # STORED with, so a score taken from the results could disagree
                    # with the findings a customer is looking at.
                    score = await _calculate_score(session, context, result, report)
                    if score is not None:
                        record.score = score.to_columns()
                        summary["score"] = score.to_summary()

                    # THE LAST STATEMENT IN THE TRANSACTION, AND IT MUST STAY HERE.
                    # This call is what makes the scan terminal. An edit to the block
                    # above once removed it, and every one of 1471 unit tests still
                    # passed — because none of them drives `_execute`. A live run found
                    # a scan stuck at `running` with a score that had been computed and
                    # thrown away. `test_the_task_records_the_scan_and_its_score` now
                    # exercises this path.
                    await _record(service, scan_id, record, severity_counts, summary)
            except Exception as exc:
                # THE SCAN STILL REACHES A TERMINAL STATE. Leaving it at `running`
                # blocks the website's concurrency gate indefinitely, which is worse
                # than a scan whose findings are missing and which says so.
                logger.error(
                    "findings.persistence_failed",
                    scan_id=str(scan_id),
                    error_class=type(exc).__name__,
                )
                summary["findings_engine"] = {
                    "created": 0,
                    "persistence_error": type(exc).__name__,
                }
                await _record(service, scan_id, record, severity_counts, summary)

            return {
                "scan_id": str(scan_id),
                "status": result.status,
                "duration_ms": result.duration_ms,
                "modules_run": len(result.modules_run),
                "findings": totals["findings"],
                "findings_persisted": persisted,
            }
    finally:
        # The engine must not outlive the loop that created its connections.
        # Leaving it open leaks a pool per task in a prefork worker.
        await dispose_engine()


__all__ = ["MAX_TASK_RETRIES", "execute_scan"]
