"""Scan exceptions — docs/04_API/scans.md §5.5, §9.3.

PURPOSE
    Give each gate in §5.4's creation sequence a typed failure carrying the
    documented code, so the client can respond correctly to each.

RESPONSIBILITIES
    Status, code, category, and structured `details`. Nothing else.

ARCHITECTURE DECISIONS
    §5.4's six gates each return a DISTINCT code, and the distinctions drive
    different client behaviour: `website_not_verified` routes the user to
    verification, `scan_quota_exceeded` shows an upgrade prompt,
    `scan_already_running` links to the in-flight scan. Collapsing them into
    one "cannot scan" error would make every one of those unreachable.

FUTURE INTEGRATION POINTS
    `ScanQuotaExceededError` and `ScanConcurrencyExceededError` are defined but
    not raised in Step 9 — no plan model exists. They are declared now because
    §5.4 places them in the gate sequence, and a path that will need to raise
    them should raise something typed rather than inventing a shape later.
"""

from __future__ import annotations

from uuid import UUID

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class WebsiteNotVerifiedError(AppError):
    """Ownership has not been proven — §5.4 gate 3, §5.5.

    403, and THE ERROR NAMES THE ENDPOINT THAT RESOLVES IT. §5.5: "The error
    names the endpoint that resolves it, so the frontend can route the user
    directly to verification."

    This is the gate that makes InspectWP a security product rather than a
    directed traffic tool (websites.md §8.1).
    """

    status_code = 403
    code = ErrorCode.WEBSITE_NOT_VERIFIED
    category = ErrorCategory.AUTHORIZATION
    message = "This website must be verified before it can be scanned."

    def __init__(self, website_id: UUID, verification_status: str) -> None:
        super().__init__(
            self.message,
            details={
                "website_id": str(website_id),
                "verification_status": verification_status,
                "verification_url": f"/api/v1/websites/{website_id}/verification",
            },
        )


class WebsiteArchivedForScanError(AppError):
    """The website is archived — §5.4 gate 3, §5.5.

    409 rather than 403: the caller has permission, but the resource is in a
    state that does not permit scanning. websites.md §10.1 lists blocking new
    scans as part of what archival means.
    """

    status_code = 409
    code = ErrorCode.WEBSITE_ARCHIVED
    category = ErrorCategory.BUSINESS
    message = "This website is archived. Restore it before scanning."


class ScanAlreadyRunningError(AppError):
    """A scan is already active for this website — §5.4 gate 5, §5.5.

    409, and the existing scan id is returned so the client can link to it
    rather than leaving the user to find it.

    ONE ACTIVE SCAN PER WEBSITE is not merely a resource control: two
    concurrent scans of one site would produce two Scan Sessions with
    overlapping evidence and no defined ordering, and the website's
    denormalized overview columns would be written by whichever finished last.
    """

    status_code = 409
    code = ErrorCode.SCAN_ALREADY_RUNNING
    category = ErrorCategory.BUSINESS
    message = "A scan is already running for this website."

    def __init__(self, existing_scan_id: UUID, existing_status: str) -> None:
        super().__init__(
            self.message,
            details={
                "existing_scan_id": str(existing_scan_id),
                "existing_scan_status": existing_status,
            },
        )


class ScanNotCancellableError(AppError):
    """The scan cannot be cancelled — §9.1, §9.3.

    409. §9.2 explains why a RUNNING scan is refused: "A running scan has
    already issued requests to the target website. Killing it mid-execution
    would consume the target's resources while producing no usable record —
    the worst of both outcomes."

    A terminal scan is refused because it is immutable (ADR-010).
    """

    status_code = 409
    code = ErrorCode.SCAN_NOT_CANCELLABLE
    category = ErrorCategory.BUSINESS
    message = "This scan can no longer be cancelled."

    def __init__(self, current_status: str) -> None:
        super().__init__(
            f"A scan with status '{current_status}' cannot be cancelled.",
            details={
                "scan_status": current_status,
                "cancellable_states": ["pending", "queued"],
            },
        )


class SourceScanRequiredError(AppError):
    """A verification scan without `source_scan_id` — §5.5.

    422. ADR-012 and RULE_ENGINE.md §18 require a verification scan to
    reference the findings being re-checked; without a source there is nothing
    to verify against.
    """

    status_code = 422
    code = ErrorCode.SOURCE_SCAN_REQUIRED
    category = ErrorCategory.VALIDATION
    message = "A verification scan requires source_scan_id."


class SourceScanInvalidError(AppError):
    """The source scan is unusable — §5.5.

    422. Either it belongs to a different website, or it did not complete — a
    scan that never finished has no findings to verify.
    """

    status_code = 422
    code = ErrorCode.SOURCE_SCAN_INVALID
    category = ErrorCategory.VALIDATION
    message = "The source scan does not belong to this website or did not complete."


class ScanNotCompletedError(AppError):
    """A scan has not completed, so it cannot be compared — §11.5.

    409 rather than 422: the request is well-formed and the caller is permitted; the
    scan is simply in a state that has nothing to compare. A running scan has produced
    no findings yet, and a failed one observed only part of the site — comparing either
    would report absences as fixes.

    Names WHICH scan and what state it is in, because a comparison involves two and a
    message that says only "a scan is not completed" leaves the client guessing.
    """

    status_code = 409
    code = ErrorCode.SCAN_NOT_COMPLETED
    category = ErrorCategory.BUSINESS
    message = "Both scans must be completed before they can be compared."

    def __init__(self, scan_id: UUID, status: str, *, role: str = "scan") -> None:
        super().__init__(
            self.message,
            details={"scan_id": str(scan_id), "scan_status": status, "role": role},
        )


class ScanQuotaExceededError(AppError):
    """The monthly scan quota is exhausted — §5.4 gate 4, §5.5.

    429. NOT ENFORCED IN STEP 9 — quotas are configuration owned by
    RATE_LIMITING.md §7 and no plan model exists. Declared because §5.4 places
    it in the gate sequence.

    §8.3 records a rule worth keeping when it is enforced: "Failed scans
    consume quota. The scan was attempted, and the target's resources were
    consumed by the attempt."
    """

    status_code = 429
    code = ErrorCode.SCAN_QUOTA_EXCEEDED
    category = ErrorCategory.BUSINESS
    message = "Your monthly scan quota has been used."


class ScanConcurrencyExceededError(AppError):
    """The per-user concurrency limit is reached — §5.4 gate 5, §5.5.

    429. NOT ENFORCED IN STEP 9 — see `ScanQuotaExceededError`.

    Distinct from the PER-DOMAIN limit, which never rejects: §8.3 queues those
    "since the caller has done nothing wrong".
    """

    status_code = 429
    code = ErrorCode.SCAN_CONCURRENCY_EXCEEDED
    category = ErrorCategory.BUSINESS
    message = "You have reached the maximum number of simultaneous scans."


class ScanQueueUnavailableError(AppError):
    """The broker is unreachable — §5.5.

    503. The Scan Session is NOT created when this is raised: a scan row with
    no queued task would sit at `pending` forever, and a client polling it
    would never see a terminal state.
    """

    status_code = 503
    code = ErrorCode.SCAN_QUEUE_UNAVAILABLE
    category = ErrorCategory.INFRASTRUCTURE
    message = "The scan queue is temporarily unavailable. Please retry shortly."


__all__ = [
    "ScanAlreadyRunningError",
    "ScanConcurrencyExceededError",
    "ScanNotCancellableError",
    "ScanQueueUnavailableError",
    "ScanQuotaExceededError",
    "SourceScanInvalidError",
    "SourceScanRequiredError",
    "WebsiteArchivedForScanError",
    "WebsiteNotVerifiedError",
]
