"""Live scan progress, held in Redis.

PURPOSE
    Serve `GET /scans/{id}/status` without touching PostgreSQL.

RESPONSIBILITIES
    Store and read the progress of an in-flight scan. It holds NO authoritative
    state — every value here is provisional, and the Scan Session row is the
    record of truth once a scan reaches a terminal state.

ARCHITECTURE DECISIONS
    docs/04_API/scans.md §6.4: the status sub-resource is "served from Redis
    progress state rather than PostgreSQL, which is why it carries a
    600-per-minute limit". §6.5 has clients polling every two seconds until
    `is_terminal`.

    Writing progress to PostgreSQL instead would mean an UPDATE per stage per
    scan, on the largest append-only table in the schema, purely so a
    progress bar can move. Redis absorbs that; a row that is also being read by
    the dashboard should not.

    PROGRESS IS LOSSY BY DESIGN. If Redis restarts mid-scan the progress
    vanishes and the status endpoint falls back to the database row. That is
    acceptable precisely because nothing depends on it: a lost progress bar is
    a cosmetic failure, and treating it as durable would mean putting scan
    state somewhere it can disagree with the authoritative record.

FUTURE INTEGRATION POINTS
    The orchestrator (Step 10 onward) calls `set_stage` as each scanner module
    begins, and `increment_findings` as rules produce results. The module names
    come from SCANNER_MODULES.md §4's execution order, so `current_stage`
    renders as "Checking WordPress security" rather than an unlabelled bar.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.db.redis import get_redis

logger = get_logger(__name__)

#: Namespaced so progress cannot collide with the denylist or rate-limit keys
#: sharing the logical database.
PROGRESS_PREFIX = "scan:progress:"

#: TTL on a progress record.
#:
#: Generous relative to a scan's ~30-second budget, because the record must
#: outlive the scan long enough for a client's final poll to see the terminal
#: state. Short enough that abandoned records cannot accumulate — the key space
#: is bounded by concurrent scans, not by scan history.
PROGRESS_TTL_SECONDS = 900


@dataclass(slots=True)
class ScanProgress:
    """Provisional progress for one in-flight scan — §6.2.

    EVERY FIELD IS PROVISIONAL. §6.4: "`findings_so_far` is provisional and may
    increase until the scan completes. It is shown to make progress feel real;
    the authoritative count is on the completed resource."
    """

    scan_id: str
    status: str
    progress_percent: int = 0
    current_stage: str | None = None
    stages_completed: int = 0
    stages_total: int = 0
    rules_executed: int = 0
    rules_total: int = 0
    findings_so_far: int = 0
    started_at: str | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> ScanProgress:
        return cls(**json.loads(raw))


def _key(scan_id: UUID | str) -> str:
    return f"{PROGRESS_PREFIX}{scan_id}"


async def initialize(scan_id: UUID, *, stages_total: int, rules_total: int) -> None:
    """Record a scan as queued, before any work begins.

    Written at ENQUEUE time rather than at execution, so a client polling
    immediately after `202 Accepted` gets a real answer instead of a miss that
    it cannot distinguish from a lost scan.
    """
    await _write(
        ScanProgress(
            scan_id=str(scan_id),
            status="queued",
            stages_total=stages_total,
            rules_total=rules_total,
        )
    )


async def mark_running(scan_id: UUID, *, started_at: datetime) -> None:
    """Transition progress to running."""
    progress = await read(scan_id) or ScanProgress(scan_id=str(scan_id), status="running")
    progress.status = "running"
    progress.started_at = started_at.isoformat()
    progress.updated_at = datetime.now(UTC).isoformat()
    await _write(progress)


async def set_stage(
    scan_id: UUID,
    *,
    stage: str,
    stages_completed: int,
    rules_executed: int | None = None,
) -> None:
    """Record the scanner module currently executing — §6.4.

    "`current_stage` maps to scanner module execution order from
    SCANNER_MODULES.md §4, giving the interface something meaningful to
    display: 'Checking WordPress security' rather than an unlabelled bar."

    PERCENT IS DERIVED FROM STAGES, not from elapsed time. A time-based bar
    lies whenever a scan is faster or slower than the estimate, and a security
    scan's duration varies with the target. Stage-based progress is monotonic
    and truthful, at the cost of moving in visible steps.
    """
    progress = await read(scan_id)
    if progress is None:
        return

    progress.current_stage = stage
    progress.stages_completed = stages_completed
    if rules_executed is not None:
        progress.rules_executed = rules_executed
    if progress.stages_total:
        progress.progress_percent = min(99, int(100 * stages_completed / progress.stages_total))
    progress.updated_at = datetime.now(UTC).isoformat()
    await _write(progress)


async def increment_findings(scan_id: UUID, count: int = 1) -> None:
    """Bump the provisional finding count."""
    progress = await read(scan_id)
    if progress is None:
        return
    progress.findings_so_far += count
    progress.updated_at = datetime.now(UTC).isoformat()
    await _write(progress)


async def mark_terminal(scan_id: UUID, status: str) -> None:
    """Record a terminal state.

    `progress_percent` is forced to 100 only for a COMPLETED scan. A failed or
    cancelled scan keeps the percentage it reached — showing 100% for a scan
    that failed at stage 3 would misrepresent what happened.
    """
    progress = await read(scan_id)
    if progress is None:
        progress = ScanProgress(scan_id=str(scan_id), status=status)

    progress.status = status
    progress.current_stage = None
    if status == "completed":
        progress.progress_percent = 100
        progress.stages_completed = progress.stages_total
    progress.updated_at = datetime.now(UTC).isoformat()
    await _write(progress)


async def read(scan_id: UUID) -> ScanProgress | None:
    """Read progress, or None when absent.

    FAILS OPEN, unlike the token denylist. A Redis outage here means the status
    endpoint falls back to the database row and reports coarse status without
    a progress bar — degraded, not broken. The denylist fails CLOSED because a
    missed revocation is a security failure; a missed progress bar is not, and
    applying the same severity to both would take the API down over a cosmetic
    dependency.
    """
    try:
        raw = await get_redis().get(_key(scan_id))
    except RedisError as exc:
        logger.warning("scan_progress.read_failed", error_class=type(exc).__name__)
        return None

    if raw is None:
        return None
    try:
        return ScanProgress.from_json(raw)
    except (ValueError, TypeError) as exc:
        # A malformed record is discarded rather than raised. It can only be a
        # value written by a different version of this module.
        logger.warning("scan_progress.malformed", error_class=type(exc).__name__)
        return None


async def clear(scan_id: UUID) -> None:
    """Delete a progress record. Used by cancellation and by tests."""
    # Suppressed: clearing progress is best-effort cleanup, and the TTL
    # removes the record anyway.
    with contextlib.suppress(RedisError):
        await get_redis().delete(_key(scan_id))


async def _write(progress: ScanProgress) -> None:
    """Persist with a TTL. Never raises — see `read`."""
    try:
        await get_redis().set(_key(progress.scan_id), progress.to_json(), ex=PROGRESS_TTL_SECONDS)
    except RedisError as exc:
        logger.warning("scan_progress.write_failed", error_class=type(exc).__name__)


def to_status_payload(progress: ScanProgress | None, fallback: dict[str, Any]) -> dict[str, Any]:
    """Merge Redis progress over a database-derived fallback — §6.2, §6.3.

    THE FALLBACK IS THE DATABASE ROW, so the endpoint answers correctly even
    when Redis has nothing: an old scan whose progress expired, or a Redis
    restart mid-flight. The client sees coarse status rather than an error.
    """
    if progress is None:
        return fallback

    merged = dict(fallback)
    merged.update(
        {
            "progress_percent": progress.progress_percent,
            "current_stage": progress.current_stage,
            "stages_completed": progress.stages_completed,
            "stages_total": progress.stages_total,
            "rules_executed": progress.rules_executed,
            "rules_total": progress.rules_total or fallback.get("rules_total") or 0,
            "findings_so_far": progress.findings_so_far,
        }
    )
    return merged


__all__ = [
    "PROGRESS_PREFIX",
    "PROGRESS_TTL_SECONDS",
    "ScanProgress",
    "clear",
    "increment_findings",
    "initialize",
    "mark_running",
    "mark_terminal",
    "read",
    "set_stage",
    "to_status_payload",
]
