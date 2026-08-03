"""Scan request and response schemas — docs/04_API/scans.md §3, §5, §6.

PURPOSE
    Define the wire contract for `/api/v1/scans`.

ARCHITECTURE DECISIONS
    EVERY FIELD IS PRESENT WITH `null` WHERE A VALUE DOES NOT YET EXIST. §3.3:
    "The shape never changes between states, so a client binds once."

    `finding_count` IS NULL, NOT ZERO, ON AN INCOMPLETE SCAN. §3.3 is explicit
    about why: "`0` would mean 'scanned and clean' — the most favourable
    possible result — and reporting that for a scan which has not run would be
    actively misleading in a security product."

FUTURE INTEGRATION POINTS
    Step 18 fills the finding counts, Step 19 the score, grade, and risk level.
    The field names exist now so neither step changes the contract.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ScanStatus, ScanType, TriggerSource
from app.models.scan_session import ScanSession

#: §6.4 — "`is_terminal` exists so clients do not have to hardcode the terminal
#: set. A client that enumerates completed, failed, cancelled, timed_out will
#: poll forever when a new terminal state is added."
TERMINAL_STATUSES: frozenset[ScanStatus] = frozenset(
    {ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.CANCELLED, ScanStatus.TIMED_OUT}
)


class CreateScanRequest(BaseModel):
    """`POST /scans` — §5.1.

    NO DEPTH, AGGRESSIVENESS, RATE, OR RULE-SELECTION PARAMETER. §5.1: "ADR-006
    restricts InspectWP to passive analysis, and exposing intensity as a
    client-tunable dimension would be the first step away from that. A Full
    Scan runs every enabled production rule, always."

    `extra="forbid"` therefore does real work here: it rejects an invented
    `intensity` or `rate_limit` rather than ignoring it, so a client cannot
    believe it tuned something it did not.
    """

    model_config = ConfigDict(extra="forbid")

    website_id: UUID = Field(description="Must be owned, verified, and not archived.")
    scan_type: ScanType | None = Field(
        default=None, description="Defaults to the website's default_scan_type."
    )
    source_scan_id: UUID | None = Field(
        default=None, description="Required for verification_scan — §5.3."
    )


class ScanResponse(BaseModel):
    """The scan representation — §3.1, §3.2.

    Built explicitly from named fields rather than dumped from the ORM object,
    so `failure_detail` and any column added later cannot leak by default.
    """

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID
    website_id: UUID
    project_id: UUID
    scan_number: int
    scan_type: ScanType
    scan_status: ScanStatus
    trigger_source: TriggerSource
    source_scan_id: UUID | None

    scanner_version: str
    rule_set_version: str
    score_algorithm_version: str

    created_at: datetime
    queued_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None

    security_score: int | None
    grade: str | None
    risk_level: str | None

    finding_count: int | None
    critical_count: int | None
    high_count: int | None
    medium_count: int | None
    low_count: int | None
    info_count: int | None

    rules_total: int | None
    rules_executed: int | None
    rules_passed: int | None
    rules_skipped: int | None
    rules_failed: int | None

    retry_count: int
    has_artifact: bool
    ai_summary_available: bool
    failure: dict[str, Any] | None

    @classmethod
    def from_model(cls, scan: ScanSession) -> ScanResponse:
        """Map an ORM row onto the wire contract.

        `duration_seconds` is derived from the stored milliseconds: the column
        is `duration_ms` for precision, and §3.1 publishes seconds because that
        is the unit a human reads.

        `failure` is assembled only for a failed scan (§8.2) — a `failure`
        object on a successful scan would be a shape clients must branch on for
        no reason.
        """
        terminal = scan.status in TERMINAL_STATUSES
        completed = scan.status is ScanStatus.COMPLETED

        return cls(
            scan_id=scan.id,
            website_id=scan.website_id,
            project_id=scan.project_id,
            scan_number=scan.scan_number,
            scan_type=scan.scan_type,
            scan_status=scan.status,
            trigger_source=scan.trigger_source,
            source_scan_id=scan.previous_scan_id,
            scanner_version=scan.scanner_version,
            rule_set_version=scan.rule_set_version,
            score_algorithm_version=scan.score_algorithm_version,
            created_at=scan.created_at,
            queued_at=scan.queued_at,
            started_at=scan.started_at,
            completed_at=scan.completed_at,
            duration_seconds=(scan.duration_ms / 1000) if scan.duration_ms is not None else None,
            security_score=scan.security_score,
            grade=scan.grade,
            risk_level=scan.risk_level.value if scan.risk_level else None,
            # NULL UNTIL COMPLETED — §3.3. `0` would read as "scanned and
            # clean", the most favourable possible result.
            finding_count=scan.findings_count if completed else None,
            critical_count=scan.critical_count if completed else None,
            high_count=scan.high_count if completed else None,
            medium_count=scan.medium_count if completed else None,
            low_count=scan.low_count if completed else None,
            info_count=scan.info_count if completed else None,
            rules_total=scan.rules_total,
            rules_executed=scan.rules_executed if terminal else None,
            rules_passed=scan.rules_passed if terminal else None,
            rules_skipped=scan.rules_skipped if terminal else None,
            rules_failed=scan.rules_failed if terminal else None,
            retry_count=scan.retry_count,
            has_artifact=bool(scan.scan_artifact_path),
            ai_summary_available=False,
            failure=_failure_object(scan),
        )


def _failure_object(scan: ScanSession) -> dict[str, Any] | None:
    """§8.2's failure object, or None.

    `guidance` is included because §8.2 requires it: "a scan failure is often
    something the *user* must fix — a WAF blocking the scanner, an unreachable
    host, a TLS misconfiguration. PROJECT_VISION.md §4 requires that users are
    never left wondering how to resolve an issue, and that applies to scan
    failures as much as to findings."
    """
    if scan.status not in (ScanStatus.FAILED, ScanStatus.TIMED_OUT) or not scan.failure_reason:
        return None

    return {
        "code": scan.failure_reason,
        "message": scan.failure_detail or "The scan did not complete.",
        "category": "scanner",
        "failed_at": scan.completed_at,
        "failed_stage": None,
        "retryable": scan.status is ScanStatus.TIMED_OUT,
        "retry_count": scan.retry_count,
        "details": {},
        "guidance": _GUIDANCE.get(
            scan.failure_reason,
            "Confirm the website is publicly reachable and not blocking automated requests.",
        ),
    }


#: §8.2's actionable guidance per failure code.
_GUIDANCE: dict[str, str] = {
    "scan_timeout": (
        "The scan exceeded its time limit. This usually means the site responded very "
        "slowly. Try again, and confirm the site is not under heavy load."
    ),
    "orchestrator_error": (
        "The scan engine encountered an unexpected error. This is not something you can "
        "fix — please retry, and contact support with the scan ID if it persists."
    ),
}


class CreateScanResponse(BaseModel):
    """`202 Accepted` — §5.2.

    `202` RATHER THAN `201`: "the resource exists but the work it represents
    has not been performed."

    `queue_position` and `estimated_start_at` exist so "the interface can set an
    expectation instead of showing an indefinite spinner".
    """

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID
    website_id: UUID
    scan_number: int
    scan_type: ScanType
    scan_status: ScanStatus
    queue_position: int | None = None
    queue_reason: str | None = Field(
        default=None,
        description="`domain_concurrency` when the per-domain ceiling deferred it — §8.3.",
    )
    estimated_start_at: datetime | None = None
    estimated_duration_seconds: int
    created_at: datetime
    queued_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    security_score: int | None
    failure: dict[str, Any] | None


class ScanStatusResponse(BaseModel):
    """`GET /scans/{id}/status` — §6.2, §6.3.

    SMALL BY DESIGN. §6.4: "The full scan resource is roughly forty fields;
    polling it every two seconds transfers all of them to learn one."
    """

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID
    scan_status: ScanStatus
    progress_percent: int
    current_stage: str | None
    stages_completed: int
    stages_total: int
    rules_executed: int
    rules_total: int
    findings_so_far: int
    started_at: datetime | None
    completed_at: datetime | None = None
    elapsed_seconds: float | None
    estimated_remaining_seconds: int | None
    is_terminal: bool
    security_score: int | None = None
    grade: str | None = None


class CancelScanResponse(BaseModel):
    """`POST /scans/{id}/cancel` — §9."""

    model_config = ConfigDict(extra="forbid")

    scan_id: UUID
    scan_status: ScanStatus
    cancelled_at: datetime | None
    completed_at: datetime | None
    quota_refunded: bool


class ScanListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: list[ScanResponse]
    pagination: Any


__all__ = [
    "TERMINAL_STATUSES",
    "CancelScanResponse",
    "CreateScanRequest",
    "CreateScanResponse",
    "ScanListResponse",
    "ScanResponse",
    "ScanStatusResponse",
]
