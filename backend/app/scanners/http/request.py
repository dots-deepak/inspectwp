"""`HTTPRequest` and timeout configuration.

PURPOSE
    Describe a request the scanner intends to make, and bound how long each
    phase of it may take.

RESPONSIBILITIES
    Value objects. Nothing here performs IO.

WHY IT EXISTS
    A recorded request is half of a finding's evidence. A rule that reports
    "the login page did not send `X-Frame-Options`" is only checkable if the
    record says which URL was fetched, with which method and headers — and
    SCANNER_MODULES.md §3 requires every module to "Produce evidence".

    Separating the request from the client also makes the request cache
    possible: two modules asking for the same thing produce equal
    `HTTPRequest` values, which is how §3's "Avoid duplicate requests" is
    enforced rather than merely intended.

FUTURE MODULES THAT WILL USE IT
    Every module. Step 12's HTTP scanner issues `OPTIONS` to enumerate methods;
    Step 14's WordPress detection issues `HEAD` against `/wp-login.php` and
    `/xmlrpc.php`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class HTTPMethod(StrEnum):
    """The methods the scanner may issue.

    THREE, AND ONLY THREE. ADR-006 restricts InspectWP to PASSIVE analysis, and
    these are the safe-by-definition methods (RFC 9110 §9.2.1): they do not
    change server state.

    `POST`, `PUT`, `DELETE`, and `PATCH` are absent DELIBERATELY and
    structurally — a rule cannot issue one because the enum has no member for
    it. Making it impossible is stronger than making it forbidden, and this is
    the boundary between a security scanner and an attack tool.

    `TRACE` is also absent, even though SRV-002 reports on it. That rule
    detects TRACE by reading the `Allow` header from an `OPTIONS` response, not
    by issuing one — detecting a dangerous method must not require using it.
    """

    GET = "GET"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"


@dataclass(frozen=True, slots=True)
class TimeoutConfig:
    """Per-phase timeouts.

    FOUR SEPARATE BOUNDS, because one number cannot express what is needed. A
    single 15-second timeout lets a server accept a connection instantly and
    then dribble one byte per second for the full budget — the connection is
    never idle, so a read timeout alone never fires.

    `total` is the backstop that closes that: whatever the individual phases
    do, one request cannot exceed it.
    """

    #: TCP connect and TLS handshake.
    connect: float = 5.0
    #: Between bytes of the response.
    read: float = 10.0
    #: Sending the request. Small — a scanner request has no body.
    write: float = 5.0
    #: Wall-clock ceiling for the whole request, including redirects.
    total: float = 15.0

    def __post_init__(self) -> None:
        if self.total < max(self.connect, self.read, self.write):
            raise ValueError(
                "TimeoutConfig.total must be at least as large as its phase timeouts; "
                "a smaller total makes the phase values unreachable."
            )


@dataclass(frozen=True, slots=True)
class HTTPRequest:
    """One request the scanner intends to make.

    FROZEN AND HASHABLE, which is what makes the per-scan request cache work:
    two modules asking for the same URL with the same method produce equal
    values, so the second is served from cache and the target sees one request
    instead of two (SCANNER_MODULES.md §3).
    """

    url: str
    method: HTTPMethod = HTTPMethod.GET
    headers: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    #: Whether a non-2xx status raises. False by default: a 404 on
    #: `/xmlrpc.php` is a RESULT, not an error, and most probes are looking for
    #: exactly that.
    raise_on_status: bool = False

    def cache_key(self) -> tuple[str, str, tuple[tuple[str, str], ...]]:
        """The identity used for deduplication within one scan.

        HEADERS ARE PART OF THE KEY. Two modules fetching one URL with
        different `Accept` values may genuinely receive different
        representations, and serving one from the other's cache would attribute
        evidence to a response that was never received.
        """
        return (self.method.value, self.url, self.headers)

    def with_header(self, name: str, value: str) -> HTTPRequest:
        """A copy carrying an additional header."""
        return HTTPRequest(
            url=self.url,
            method=self.method,
            headers=(*self.headers, (name, value)),
            raise_on_status=self.raise_on_status,
        )

    def to_evidence(self) -> dict[str, object]:
        """Evidence-safe representation.

        REQUEST HEADERS ARE NOT INCLUDED. The scanner sends no credential
        today, but a future authenticated-scanning capability (websites.md §16,
        Phase 4) would — and evidence written today is read for years. Omitting
        them now means that capability cannot retroactively leak into stored
        findings.
        """
        return {"method": self.method.value, "url": self.url}


__all__ = ["HTTPMethod", "HTTPRequest", "TimeoutConfig"]
