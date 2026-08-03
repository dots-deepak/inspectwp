"""`/api/v1/scans` endpoints — docs/04_API/scans.md.

PURPOSE
    Expose scan creation, listing, retrieval, status, and cancellation.

RESPONSIBILITIES
    HTTP translation and enqueueing. Every decision belongs to `ScanService`.

ARCHITECTURE DECISIONS
    THE TASK IS ENQUEUED AFTER THE ROW COMMITS. CELERY.md §6.7: enqueueing
    inside the transaction "lets a worker pick up a task referring to a
    rolled-back row, which fails in a way that is invisible from the worker's
    logs". The service commits, then this handler enqueues.

    THERE IS NO `PATCH`, `PUT`, OR `DELETE`. §4: "Completed scans are immutable
    under ADR-010... Their absence is a contract guarantee, not an omission to
    be filled in later."

    `POST /scans/{id}/retry` — DIVERGENCE, STATED. The Step 9 brief asks for it;
    §4's endpoint list does not contain it, and §8.4 makes retries automatic and
    invisible: "the scan stays `running` throughout and reaches `failed` only
    after retries are exhausted." A client-visible retry of the SAME scan would
    contradict immutability. The brief's own rule — "Retry creates a new scan
    session" — is what `POST /scans` already does, so `/retry` is registered as
    a hidden convenience that creates a NEW scan for the same website.

SECURITY CONSIDERATIONS
    * Every route requires the owner; an unowned scan returns 404, never 403.
    * `Cache-Control` follows §7: terminal scans are cacheable because they are
      immutable; in-flight scans are `no-store`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status

from app.core import scan_progress
from app.core.logging import get_logger
from app.dependencies.auth import ActiveUser, SessionDep
from app.exceptions.project import UnsupportedFilterError
from app.exceptions.scan import ScanQueueUnavailableError
from app.models.enums import ScanStatus, ScanType
from app.models.scan_session import ScanSession
from app.schemas.common import Pagination
from app.schemas.scan import (
    TERMINAL_STATUSES,
    CancelScanResponse,
    CreateScanRequest,
    CreateScanResponse,
    ScanListResponse,
    ScanResponse,
    ScanStatusResponse,
)
from app.services.scan import ScanService

logger = get_logger(__name__)

router = APIRouter(prefix="/scans", tags=["scans"])

#: FILTERING_AND_SORTING.md §5.3 — wire names mapped to columns.
FILTERABLE_FIELDS: dict[str, str] = {
    "website_id": "website_id",
    "project_id": "project_id",
    "scan_status": "status",
    "scan_type": "scan_type",
}

#: Only indexed columns — §3.1 of that document.
SORTABLE_FIELDS: dict[str, str] = {
    "created_at": "created_at",
    "started_at": "started_at",
    "completed_at": "completed_at",
    "security_score": "security_score",
    "scan_number": "scan_number",
}


def _resolve_sort(sort: str | None) -> str | None:
    """Translate a wire sort into column names, through an allow-list."""
    if not sort:
        return None
    resolved: list[str] = []
    for raw in sort.split(","):
        token = raw.strip()
        if not token:
            continue
        descending = token.startswith("-")
        field = token.lstrip("-+")
        if field not in SORTABLE_FIELDS:
            raise UnsupportedFilterError(field, list(SORTABLE_FIELDS))
        resolved.append(("-" if descending else "") + SORTABLE_FIELDS[field])
    return ",".join(resolved) if resolved else None


def _cache_for(scan: ScanSession, response: Response) -> None:
    """§7's cache policy.

    "Terminal scans are cacheable because they are immutable — a cached copy
    can never be stale-but-wrong."
    """
    if scan.status in TERMINAL_STATUSES:
        response.headers["Cache-Control"] = "private, max-age=300, must-revalidate"
    else:
        response.headers["Cache-Control"] = "no-store"


def _enqueue(scan_id: UUID, request_id: str | None) -> None:
    """Hand the scan to the `scans` queue.

    CALLED AFTER THE ROW HAS COMMITTED — see the module docstring.

    A broker failure raises `ScanQueueUnavailableError` (503, §5.5). The scan
    row already exists at that point and would sit at `queued` with no task; a
    sweeper is the right long-term answer, and until then the 503 tells the
    client to retry, which creates a fresh scan rather than resurrecting a
    stranded one.
    """
    from app.workers.tasks.scan import execute_scan

    try:
        execute_scan.delay(str(scan_id), request_id)
    except Exception as exc:
        logger.error("scan.enqueue_failed", scan_id=str(scan_id), error_class=type(exc).__name__)
        raise ScanQueueUnavailableError() from exc


# ── Create ────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=CreateScanResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create a scan",
)
async def create_scan(
    payload: CreateScanRequest,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    request: Request,
) -> CreateScanResponse:
    """Create and enqueue a scan — §5.

    `202 Accepted`, not `201`: "the resource exists but the work it represents
    has not been performed."

    The six gates in §5.4 run inside the service. Gate 2 (verified email) and
    gate 4 (quota) are not enforced — see `ScanService.create` for why each is
    deferred rather than silently dropped.
    """
    service = ScanService(session)
    request_id = getattr(request.state, "request_id", None)

    scan, queue_reason = await service.create(
        owner_id=user.id,
        website_id=payload.website_id,
        scan_type=payload.scan_type,
        source_scan_id=payload.source_scan_id,
        request_id=request_id,
    )

    _enqueue(scan.id, request_id)

    response.headers["Location"] = f"{request.url.path}/{scan.id}"
    response.headers["Cache-Control"] = "no-store"

    estimated = ScanService.estimated_duration_seconds(scan.scan_type)
    return CreateScanResponse(
        scan_id=scan.id,
        website_id=scan.website_id,
        scan_number=scan.scan_number,
        scan_type=scan.scan_type,
        scan_status=scan.status,
        queue_position=1 if queue_reason is None else None,
        queue_reason=queue_reason,
        estimated_start_at=datetime.now(UTC) + timedelta(seconds=3 if not queue_reason else 60),
        estimated_duration_seconds=estimated,
        created_at=scan.created_at,
        queued_at=scan.queued_at,
        started_at=scan.started_at,
        completed_at=scan.completed_at,
        security_score=scan.security_score,
        failure=None,
    )


@router.post(
    "/{scan_id}/retry",
    response_model=CreateScanResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a scan (creates a new scan)",
    include_in_schema=False,
)
async def retry_scan(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
    request: Request,
) -> CreateScanResponse:
    """Create a NEW scan for the same website — the Step 9 brief's `/retry`.

    IT DOES NOT RE-RUN THE ORIGINAL SCAN. ADR-010 makes a terminal scan
    immutable, and §8.3 keeps failed scans in history permanently; re-running
    one in place would overwrite the record of what happened.

    Hidden from OpenAPI because §4's endpoint list is the published contract —
    see the module docstring.
    """
    original = await ScanService(session).get(scan_id, user.id)
    return await create_scan(
        CreateScanRequest(website_id=original.website_id, scan_type=original.scan_type),
        user,
        session,
        response,
        request,
    )


# ── List ──────────────────────────────────────────────────────────────


@router.get("", response_model=ScanListResponse, summary="List scans")
async def list_scans(
    user: ActiveUser,
    session: SessionDep,
    website_id: Annotated[UUID | None, Query()] = None,
    project_id: Annotated[UUID | None, Query()] = None,
    scan_status: Annotated[ScanStatus | None, Query(alias="scan_status")] = None,
    scan_type: Annotated[ScanType | None, Query()] = None,
    sort: Annotated[str | None, Query()] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    include_total: Annotated[bool, Query()] = False,
) -> ScanListResponse:
    """List the caller's scans across every website they own."""
    candidates = {
        "website_id": website_id,
        "project_id": project_id,
        "scan_status": scan_status,
        "scan_type": scan_type,
    }
    filters = {
        FILTERABLE_FIELDS[wire]: value for wire, value in candidates.items() if value is not None
    }

    page = await ScanService(session).list(
        user.id,
        filters=filters,
        sort=_resolve_sort(sort),
        cursor=cursor,
        limit=limit,
        include_total=include_total,
    )

    return ScanListResponse(
        data=[ScanResponse.from_model(scan) for scan in page.items],
        pagination=Pagination(
            limit=page.limit,
            has_more=page.has_more,
            next_cursor=page.next_cursor,
            prev_cursor=page.prev_cursor,
            total_count=page.total_count,
        ),
    )


# ── Retrieve ──────────────────────────────────────────────────────────


@router.get("/{scan_id}", response_model=ScanResponse, summary="Retrieve a scan")
async def get_scan(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> ScanResponse:
    """Retrieve one scan — §7.

    A FAILED SCAN RETURNS 200. §8.1: "The HTTP request succeeded; the scan did
    not." Returning an error status for a scan that failed would conflate a
    transport problem with a result.
    """
    scan = await ScanService(session).get(scan_id, user.id)
    _cache_for(scan, response)
    return ScanResponse.from_model(scan)


# ── Status ────────────────────────────────────────────────────────────


@router.get("/{scan_id}/status", response_model=ScanStatusResponse, summary="Scan progress")
async def get_scan_status(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> Any:
    """Lightweight status and progress — §6.

    SERVED FROM REDIS OVER A DATABASE FALLBACK. §6.4: polling the full resource
    "transfers all of them to learn one". If Redis has nothing — an old scan,
    or a restart — the row still answers, with coarse status and no bar.

    `is_terminal` is DERIVED HERE (§6.4): "A client that enumerates completed,
    failed, cancelled, timed_out will poll forever when a new terminal state is
    added."
    """
    scan = await ScanService(session).get(scan_id, user.id)
    response.headers["Cache-Control"] = "no-store"

    is_terminal = scan.status in TERMINAL_STATUSES
    elapsed = None
    if scan.started_at is not None:
        end = scan.completed_at or datetime.now(UTC)
        elapsed = round((end - scan.started_at).total_seconds(), 1)

    fallback: dict[str, Any] = {
        "scan_id": scan.id,
        "scan_status": scan.status,
        "progress_percent": 100 if scan.status is ScanStatus.COMPLETED else 0,
        "current_stage": None,
        "stages_completed": 0,
        "stages_total": 0,
        "rules_executed": scan.rules_executed or 0,
        "rules_total": scan.rules_total or 0,
        "findings_so_far": scan.findings_count or 0,
        "started_at": scan.started_at,
        "completed_at": scan.completed_at,
        "elapsed_seconds": elapsed,
        "estimated_remaining_seconds": 0 if is_terminal else None,
        "is_terminal": is_terminal,
        "security_score": scan.security_score if is_terminal else None,
        "grade": scan.grade if is_terminal else None,
    }

    progress = await scan_progress.read(scan.id)
    merged = scan_progress.to_status_payload(progress, fallback)
    # The DATABASE is authoritative for status and terminality; Redis only
    # supplies the progress detail. A stale progress record must never report a
    # scan as running after it completed.
    merged["scan_status"] = scan.status
    merged["is_terminal"] = is_terminal
    return merged


# ── Cancel ────────────────────────────────────────────────────────────


@router.post("/{scan_id}/cancel", response_model=CancelScanResponse, summary="Cancel a scan")
async def cancel_scan(
    scan_id: UUID,
    user: ActiveUser,
    session: SessionDep,
    response: Response,
) -> CancelScanResponse:
    """Cancel a pending or queued scan — §9.

    A RUNNING SCAN IS REFUSED with `409 scan_not_cancellable` (§9.1). §9.2:
    killing it "would consume the target's resources while producing no usable
    record — the worst of both outcomes".
    """
    scan = await ScanService(session).cancel(scan_id, user.id)
    response.headers["Cache-Control"] = "no-store"
    return CancelScanResponse(
        scan_id=scan.id,
        scan_status=scan.status,
        cancelled_at=scan.completed_at,
        completed_at=scan.completed_at,
        quota_refunded=True,
    )


__all__ = ["router"]
