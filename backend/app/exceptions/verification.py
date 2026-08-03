"""Verification exceptions — docs/04_API/websites.md §8.2, §8.5, §8.6.

PURPOSE
    Give each documented verification failure a typed class carrying the
    ACTIONABLE detail §8.5 requires.

ARCHITECTURE
    All extend `AppError`, so Step 2's global handlers serialize them into the
    documented envelope with no new handler.

SECURITY CONSIDERATIONS
    * NO EXCEPTION CARRIES THE TOKEN. These objects reach logs and error
      responses; the token is a bearer proof of domain ownership, and leaking
      it would let a reader verify a domain they do not control.
    * `VerificationFailedError` carries the OBSERVED HTTP STATUS and a reason,
      which is a deliberate disclosure: the caller owns the website and is
      fetching their own site, so nothing is revealed that they cannot see by
      loading the page themselves.
    * Attempt counts are returned so a client can show progress toward the cap
      rather than hitting it without warning.
"""

from __future__ import annotations

from typing import Any

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class VerificationFailedError(AppError):
    """A check ran and did not verify — §8.5.

    422, not 500: the check completed successfully and its ANSWER was "no".

    §8.5's `details` carry the reason, the check URL, the observed status, the
    attempt count, and a hint. §8.5 explains why the hint is not optional:
    "Every reason maps to something the user can act on. A verification failure
    that says only 'failed' generates a support ticket; one that says 'purge
    your cache' resolves itself."
    """

    status_code = 422
    code = ErrorCode.VERIFICATION_FAILED
    category = ErrorCategory.VALIDATION
    message = "Verification could not be completed."

    def __init__(
        self,
        *,
        reason: str,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"reason": reason}
        payload.update(details or {})
        super().__init__(message or self.message, details=payload)


class VerificationMethodUnsupportedError(AppError):
    """A Phase 2 method was requested — §8.2.

    422, "naming the methods currently available" (§8.2), so a client that
    asked for `dns_txt` learns what it CAN use rather than only what it cannot.
    """

    status_code = 422
    code = ErrorCode.VERIFICATION_METHOD_UNSUPPORTED
    category = ErrorCategory.VALIDATION
    message = "That verification method is not available yet."

    def __init__(self, requested: str, available: list[str]) -> None:
        super().__init__(
            f"The verification method '{requested}' is not available yet.",
            details={"requested_method": requested, "available_methods": available},
        )


class VerificationTokenExpiredError(AppError):
    """The token passed its seven-day lifetime — §8.6.

    422 with a remedy the client can act on immediately: request a new token.
    Distinct from a failed check, because retrying the same check will never
    succeed.
    """

    status_code = 422
    code = ErrorCode.VERIFICATION_TOKEN_EXPIRED
    category = ErrorCategory.VALIDATION
    message = "This verification token has expired. Request a new token and place it again."


class VerificationTooManyAttemptsError(AppError):
    """The per-token attempt cap was reached — §8.6.

    429 rather than 422: no check was performed, so reporting a verification
    result would be inaccurate.

    §8.6: the cap "Prevents using the check endpoint as a request-generation
    tool". The remedy is a new token, which resets the budget — so a user who
    genuinely cannot place a tag is not locked out permanently.
    """

    status_code = 429
    code = ErrorCode.TOO_MANY_ATTEMPTS
    category = ErrorCategory.VALIDATION
    message = "Too many verification attempts for this token. Request a new token."

    def __init__(self, attempts: int, maximum: int) -> None:
        super().__init__(
            self.message,
            details={
                "attempts": attempts,
                "max_attempts": maximum,
                "hint": "Request a new verification token to reset the attempt count.",
            },
        )


class VerificationRateLimitedError(AppError):
    """Checks are arriving faster than the minimum interval — §8.6.

    429 with `Retry-After`. The interval exists to bound the rate of outbound
    requests InspectWP directs at a third party's server, which is the same
    concern the per-domain scan ceiling addresses at a larger scale.
    """

    status_code = 429
    code = ErrorCode.TOO_MANY_ATTEMPTS
    category = ErrorCategory.VALIDATION
    message = "Please wait before checking verification again."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            f"Please wait {retry_after_seconds} seconds before checking again.",
            details={"retry_after_seconds": retry_after_seconds},
            retry_after=retry_after_seconds,
        )


__all__ = [
    "VerificationFailedError",
    "VerificationMethodUnsupportedError",
    "VerificationRateLimitedError",
    "VerificationTokenExpiredError",
    "VerificationTooManyAttemptsError",
]
