"""Scanner HTTP exceptions.

PURPOSE
    Name each way a scan request can fail, so a rule and a user learn something
    actionable rather than "the scan failed".

RESPONSIBILITIES
    Classification. Each carries the documented scanner failure code and a
    `retryable` flag.

WHY IT EXISTS
    docs/04_API/scans.md §8.2 requires a failed scan to report a `code`, a
    `failed_stage`, whether it is `retryable`, and `guidance`. §8.4 then splits
    behaviour on retryability: "Transient failures are retried by the worker up
    to three times... Non-retryable failures — `target_now_private`,
    `content_too_large` — fail immediately."

    Retrying a non-retryable failure is not merely wasteful — it directs three
    more requests at a third party's server for a scan that cannot succeed,
    which is exactly the behaviour the per-domain ceiling exists to prevent.

FUTURE MODULES THAT WILL USE IT
    Every scanner module. The orchestrator maps these onto the scan's
    `failure_reason`, and Steps 16-17's rules distinguish "the site is
    unreachable" from "the site returned something unexpected".
"""

from __future__ import annotations

from typing import Any


class ScannerHTTPError(Exception):
    """Base for every scanner request failure.

    `retryable` DEFAULTS TO FALSE. A new failure class added without thought
    is then retried zero times rather than three — the safe default when the
    cost of being wrong is extra traffic aimed at someone else's server.
    """

    code = "scanner_http_error"
    retryable = False
    guidance = "The scan could not complete a request to the website."

    def __init__(self, message: str | None = None, **details: Any) -> None:
        self.details = details
        super().__init__(message or self.guidance)


# ── Transport ─────────────────────────────────────────────────────────


class TargetUnreachableError(ScannerHTTPError):
    """The host did not accept a connection — scans.md §8.1's worked example.

    RETRYABLE: a site can be briefly down, overloaded, or rate-limiting, and
    the same request seconds later often succeeds.
    """

    code = "target_unreachable"
    retryable = True
    guidance = (
        "Confirm the website is publicly reachable and not blocking automated "
        "requests. If a firewall or WAF is in place, allowlist the InspectWP scanner."
    )


class RequestTimeoutError(ScannerHTTPError):
    """A request exceeded its timeout.

    RETRYABLE, and distinct from unreachable: the host ACCEPTED the connection
    and then did not answer in time, which usually means load rather than
    misconfiguration. The guidance differs accordingly.
    """

    code = "request_timeout"
    retryable = True
    guidance = (
        "The website did not respond within the timeout. This usually indicates "
        "heavy load or a slow backend."
    )


class DNSResolutionError(ScannerHTTPError):
    """The hostname did not resolve.

    RETRYABLE because DNS is genuinely flaky — a resolver timeout is common and
    transient. A domain that has actually expired fails all three attempts and
    is reported once.
    """

    code = "dns_resolution_failed"
    retryable = True
    guidance = "The domain name could not be resolved. Check its DNS configuration."


class TLSError(ScannerHTTPError):
    """The TLS handshake failed.

    NOT RETRYABLE. An expired certificate, a hostname mismatch, or an
    unsupported protocol version fails identically every time, and retrying
    directs three connections at a server for a result already known.

    REPORTED AS A FAILURE, NOT SILENTLY DOWNGRADED. Retrying without
    verification would be the obvious "fix" and would make every SSL finding
    meaningless — the scanner would be reporting on a connection it did not
    validate.
    """

    code = "tls_error"
    retryable = False
    guidance = (
        "The site's TLS configuration prevented a secure connection. This is "
        "usually an expired certificate, a hostname mismatch, or an outdated "
        "protocol version."
    )


class TooManyRedirectsError(ScannerHTTPError):
    """The redirect chain exceeded its limit.

    NOT RETRYABLE: a redirect loop is deterministic.
    """

    code = "redirect_loop"
    retryable = False
    guidance = "The website's redirect configuration produced too many hops."


# ── Policy ────────────────────────────────────────────────────────────


class BlockedTargetError(ScannerHTTPError):
    """The target resolved into denied address space.

    NOT RETRYABLE, and it is the one failure here that is a SECURITY OUTCOME
    rather than a network one.

    scans.md §8.4 names `target_now_private` among the non-retryable failures,
    and INPUT_VALIDATION.md §6.6 explains why it exists: a hostname that
    resolved publicly at registration can resolve privately at scan time, and
    "Without this stage, every earlier check is a one-time formality an
    attacker waits out."

    RETRYING WOULD BE ACTIVELY WRONG. Three more resolutions is three more
    chances for the attacker to win the rebinding race.
    """

    code = "target_now_private"
    retryable = False
    guidance = (
        "This website now resolves to a private or reserved network address and "
        "cannot be scanned. InspectWP only scans publicly accessible websites."
    )


class ContentTooLargeError(ScannerHTTPError):
    """The response exceeded the size ceiling.

    NOT RETRYABLE — scans.md §8.4 names it explicitly. The response will be the
    same size next time, and reading it again wastes both parties' bandwidth.
    """

    code = "content_too_large"
    retryable = False
    guidance = (
        "The page is larger than the scanner will read. Very large pages are "
        "usually a sign of an unoptimised template or an unexpected file."
    )


class UnexpectedStatusError(ScannerHTTPError):
    """A status the caller did not expect.

    NOT RETRYABLE BY DEFAULT. Most non-2xx statuses are stable — a 404 stays a
    404 — and the caller can override where a specific status is known to be
    transient.
    """

    code = "unexpected_status"
    retryable = False
    guidance = "The website returned an unexpected HTTP status."

    def __init__(self, status_code: int, message: str | None = None, **details: Any) -> None:
        self.status_code = status_code
        super().__init__(
            message or f"The website returned HTTP {status_code}.",
            status_code=status_code,
            **details,
        )


__all__ = [
    "BlockedTargetError",
    "ContentTooLargeError",
    "DNSResolutionError",
    "RequestTimeoutError",
    "ScannerHTTPError",
    "TLSError",
    "TargetUnreachableError",
    "TooManyRedirectsError",
    "UnexpectedStatusError",
]
