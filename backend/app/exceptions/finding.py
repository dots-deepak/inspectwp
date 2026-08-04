"""Finding lifecycle exceptions — docs/04_API/findings.md §8.7, §9.7.

PURPOSE
    Give each refused lifecycle transition the documented code, and — for the one
    that matters most — the endpoint that achieves what the caller wanted.

RESPONSIBILITIES
    Status, code, category and structured `details`.

ARCHITECTURE DECISIONS
    THE 409 FOR A DIRECT RESOLVE NAMES `/verify`, AND THAT IS THE POINT.
    §8.7's example response body reads: "A finding cannot be marked resolved
    directly. Run a verification scan to confirm the fix." — and its `details` carry
    `allowed_transitions` and `verify_endpoint`.

    §8.7 states the reason plainly: "The error enumerates the permitted transitions
    and names the endpoint that achieves the intended outcome, so a developer can
    correct the call without reading this document." An error that only says no
    leaves the developer to guess that resolution is scanner-only, and the guess
    they will make is that the API is broken.

    TWO CODES, NOT ONE. `finding_already_resolved` exists separately because the
    client's remedy differs: a forbidden transition is corrected by asking for a
    permitted one, while an already-resolved finding is not awaiting any action at
    all. Collapsing them would make the second indistinguishable from a bug.

    409, NOT 422. The request was well-formed and the caller is permitted; the
    resource is simply in a state that does not allow it — `ERROR_HANDLING.md` §6.1's
    distinction, and the same reasoning as `ScanNotCancellableError`.
"""

from __future__ import annotations

from uuid import UUID

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class InvalidFindingTransitionError(AppError):
    """The requested status is not reachable from the current one — §8.2, §8.7."""

    status_code = 409
    code = ErrorCode.INVALID_FINDING_TRANSITION
    category = ErrorCategory.BUSINESS
    message = "This finding cannot move to the requested status."

    def __init__(
        self,
        finding_id: UUID,
        *,
        current: str,
        requested: str,
        allowed: list[str],
    ) -> None:
        message = self.message
        if requested == "resolved":
            # §8.5 — the most consequential rule in the document, restated where a
            # developer will actually meet it.
            message = (
                "A finding cannot be marked resolved directly. "
                "Run a verification scan to confirm the fix."
            )
        super().__init__(
            message,
            details={
                "finding_id": str(finding_id),
                "current_status": current,
                "requested_status": requested,
                "allowed_transitions": allowed,
                "verify_endpoint": f"/api/v1/findings/{finding_id}/verify",
            },
        )


class FindingAlreadyResolvedError(AppError):
    """The finding is `resolved` or `closed` — §8.7, §9.7.

    Raised for a status change and for a false-positive claim alike. A fixed finding
    cannot be disputed after the fact: the dispute would apply to a detection the
    scanner has already confirmed is gone.
    """

    status_code = 409
    code = ErrorCode.FINDING_ALREADY_RESOLVED
    category = ErrorCategory.BUSINESS
    message = "This finding is already resolved and no longer accepts changes."

    def __init__(self, finding_id: UUID, current: str) -> None:
        super().__init__(
            self.message,
            details={"finding_id": str(finding_id), "current_status": current},
        )


__all__ = ["FindingAlreadyResolvedError", "InvalidFindingTransitionError"]
