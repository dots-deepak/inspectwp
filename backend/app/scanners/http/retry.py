"""Retry policy with exponential backoff and jitter.

PURPOSE
    Decide whether a failed request is worth attempting again, and how long to
    wait first.

RESPONSIBILITIES
    The decision and the delay. It performs no IO and issues no request — the
    client asks it and acts.

WHY IT EXISTS
    scans.md §8.4: "Transient failures are retried by the worker up to three
    times with backoff before the scan is marked failed. Non-retryable
    failures — `target_now_private`, `content_too_large` — fail immediately."

    THE ASYMMETRY IS THE POINT. A retry is not free: it is another request
    aimed at a third party's server, and InspectWP's per-domain ceiling exists
    because that cost lands on someone who is not the customer
    (RATE_LIMITING.md §8.3). Retrying a failure that cannot succeed spends that
    budget for nothing, so retryability is a property of the exception rather
    than a decision made at the call site.

WHY JITTER
    Without it, N scans failing against one overloaded host retry in lockstep
    and arrive together — turning a slow server into a load spike caused by the
    scanner. Jitter spreads them, which matters more here than in most retry
    loops because the thing being protected is someone else's infrastructure.

FUTURE MODULES THAT WILL USE IT
    The client applies it to every request. Step 12 onward inherits it without
    configuration.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass

from app.core.logging import get_logger
from app.scanners.http.exceptions import ScannerHTTPError

logger = get_logger(__name__)

#: scans.md §8.4 — three attempts after the first.
DEFAULT_MAX_RETRIES = 3

#: Base delay. Small, because a scan's whole budget is ~30 seconds
#: (scans.md §9.2) and a long backoff would consume it waiting.
DEFAULT_BASE_DELAY = 0.5

#: Ceiling on one wait, so exponential growth cannot exceed the scan budget.
DEFAULT_MAX_DELAY = 4.0


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """When to retry and how long to wait."""

    max_retries: int = DEFAULT_MAX_RETRIES
    base_delay: float = DEFAULT_BASE_DELAY
    max_delay: float = DEFAULT_MAX_DELAY

    #: Statuses worth retrying.
    #:
    #: DELIBERATELY NARROW. 429 and 503 are the server SAYING "try later"; 502
    #: and 504 are usually a transient upstream failure. 500 is ABSENT — it
    #: normally means a deterministic application error, and retrying it three
    #: times triples the load for the same answer.
    retry_statuses: frozenset[int] = frozenset({429, 502, 503, 504})

    def should_retry(self, *, attempt: int, error: Exception | None, status: int | None) -> bool:
        """Whether to try again.

        RETRYABILITY COMES FROM THE EXCEPTION, not from this call site. Each
        `ScannerHTTPError` declares it, so a new failure class cannot be
        accidentally retried by a caller that has not thought about it — the
        base class defaults to False.
        """
        if attempt >= self.max_retries:
            return False

        if isinstance(error, ScannerHTTPError):
            return error.retryable

        if status is not None:
            return status in self.retry_statuses

        # An unrecognised exception is NOT retried. It is more likely a defect
        # in the scanner than a transient network condition, and retrying a bug
        # three times sends three requests to a third party for nothing.
        return False

    def delay_for(self, attempt: int) -> float:
        """The wait before attempt `attempt`, with full jitter.

        FULL JITTER — a uniform draw from `[0, backoff]` rather than
        `backoff ± a bit`. It spreads retries most effectively, which is what
        stops concurrent scans of one overloaded host from synchronising.

        `secrets.randbelow` rather than `random`: no seeding, and one source of
        randomness in the codebase. The choice is consistency, not
        cryptography — jitter has no security requirement.
        """
        backoff = min(self.base_delay * (2**attempt), self.max_delay)
        return backoff * (secrets.randbelow(1000) / 1000.0)

    async def wait(self, attempt: int, *, context: dict[str, object] | None = None) -> None:
        """Sleep before the next attempt, logging the wait.

        LOGGED because a scan that appears slow may simply be backing off, and
        a rate of retries against one domain is a signal worth seeing —
        RATE_LIMITING.md §8.3's concern made observable.
        """
        delay = self.delay_for(attempt)
        logger.info(
            "scanner.http_retry",
            attempt=attempt + 1,
            max_retries=self.max_retries,
            delay_seconds=round(delay, 3),
            **(context or {}),
        )
        await asyncio.sleep(delay)


#: The policy used unless a module overrides it.
DEFAULT_RETRY_POLICY = RetryPolicy()

#: No retries at all.
#:
#: For probes where a failure IS the answer — `HEAD /xmlrpc.php` returning a
#: connection error is a result, not something to retry. Retrying would add
#: three requests per probe across dozens of probes per scan.
NO_RETRY_POLICY = RetryPolicy(max_retries=0)


__all__ = [
    "DEFAULT_BASE_DELAY",
    "DEFAULT_MAX_DELAY",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_RETRY_POLICY",
    "NO_RETRY_POLICY",
    "RetryPolicy",
]
