"""`HTTPResponse` and `Timing` — what a scanner module reads.

PURPOSE
    One response type that every scanner module and every rule consumes.

RESPONSIBILITIES
    Hold what was received and expose it conveniently. It judges nothing and
    detects nothing — `is_html` is an observation, not a verdict.

WHY IT EXISTS
    This is the object the Step 11 architecture diagram starts from:
    HTTP Response -> Technology Detection Engine. Every detection method reads
    from it, and every rule cites it as evidence.

    It is IMMUTABLE for the same reason `Headers` is: a finding quotes what the
    server sent, and a rule able to mutate the response would make that
    citation describe whatever the last rule left behind.

FUTURE MODULES THAT WILL USE IT
    Step 11 reads `.headers`, `.cookies`, `.body`. Step 12 reads
    `.redirect_chain`, `.timing`, `.protocol`, `.content_length`. Step 13 reads
    `.tls`. Steps 16-17's rules read all of it and store `.to_evidence()`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.scanners.http.cookies import Cookie
from app.scanners.http.headers import Headers
from app.scanners.http.redirects import RedirectChain
from app.scanners.http.request import HTTPRequest

#: How much of a body is retained as evidence.
#:
#: A finding quotes a fragment to show what it saw; storing the whole page
#: would put a customer's full HTML into the database for every rule that
#: fires. finding_instances.md bounds evidence for exactly this reason.
EVIDENCE_BODY_LIMIT = 2048

#: Extracts the charset from a Content-Type.
_CHARSET = re.compile(r"charset=([^\s;]+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Timing:
    """How long each phase took, in milliseconds.

    WHY PHASES RATHER THAN ONE NUMBER. A slow total tells a user nothing they
    can act on. Slow DNS is a nameserver problem; a slow handshake is a TLS
    configuration problem; a slow first byte is a backend problem. They have
    different owners and different fixes, so reporting them separately is what
    makes the number useful.

    Fields are None when a phase did not occur or could not be measured — an
    HTTP request has no TLS phase, and reporting 0 would read as
    "instantaneous" rather than "not applicable".
    """

    total_ms: float
    dns_ms: float | None = None
    connect_ms: float | None = None
    tls_ms: float | None = None
    first_byte_ms: float | None = None
    download_ms: float | None = None

    def to_evidence(self) -> dict[str, object]:
        return {
            "total_ms": round(self.total_ms, 1),
            "dns_ms": round(self.dns_ms, 1) if self.dns_ms is not None else None,
            "connect_ms": round(self.connect_ms, 1) if self.connect_ms is not None else None,
            "tls_ms": round(self.tls_ms, 1) if self.tls_ms is not None else None,
            "first_byte_ms": (
                round(self.first_byte_ms, 1) if self.first_byte_ms is not None else None
            ),
        }


@dataclass(frozen=True, slots=True)
class TLSInfo:
    """Observed TLS properties.

    COLLECTED HERE, ANALYSED IN STEP 13. This module records the protocol
    version and cipher the connection actually negotiated; deciding whether
    TLS 1.0 is a finding is SSL-004's job.

    Separating them matters: the same observation feeds several rules, and each
    should read one recorded fact rather than re-establishing a connection.
    """

    protocol: str | None = None
    cipher: str | None = None
    peer_certificate_subject: str | None = None
    peer_certificate_expires_at: datetime | None = None

    def to_evidence(self) -> dict[str, object]:
        return {
            "protocol": self.protocol,
            "cipher": self.cipher,
            "certificate_expires_at": (
                self.peer_certificate_expires_at.isoformat()
                if self.peer_certificate_expires_at
                else None
            ),
        }


@dataclass(frozen=True, slots=True)
class HTTPResponse:
    """One response, as received.

    `body` IS ALREADY BOUNDED by the client's read ceiling. `truncated` says
    whether it was cut short, so a rule that finds nothing in the body knows
    whether "absent" means absent or merely beyond the limit — reporting a
    missing meta tag on a truncated page would be a false positive.
    """

    request: HTTPRequest
    status_code: int
    headers: Headers
    body: str
    final_url: str

    cookies: tuple[Cookie, ...] = field(default_factory=tuple)
    redirect_chain: RedirectChain = field(default_factory=RedirectChain)
    timing: Timing = field(default_factory=lambda: Timing(total_ms=0.0))
    tls: TLSInfo | None = None

    #: `HTTP/1.1`, `HTTP/2`. Step 12 reports on it; it is not judged here.
    protocol: str | None = None

    #: The address actually connected to.
    #:
    #: RECORDED FOR EVIDENCE, AND NEVER RETURNED TO AN API CALLER.
    #: API_SECURITY.md §10.5 and INPUT_VALIDATION.md §6.5 keep resolution
    #: results out of anything a caller reads, or registration becomes a DNS
    #: oracle. It is available to a rule and excluded from `to_evidence`.
    remote_address: str | None = None

    truncated: bool = False
    received_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    # ── Observations ──────────────────────────────────────────────────

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def is_redirect(self) -> bool:
        return 300 <= self.status_code < 400

    @property
    def content_type(self) -> str | None:
        """The media type, without parameters.

        Split from the charset because rules ask about them separately, and
        because `text/html; charset=UTF-8` compared as a whole string against
        `text/html` fails on a perfectly ordinary response.
        """
        raw = self.headers.get("content-type")
        return raw.split(";", 1)[0].strip().lower() if raw else None

    @property
    def encoding(self) -> str | None:
        raw = self.headers.get("content-type")
        if not raw:
            return None
        match = _CHARSET.search(raw)
        return match.group(1).strip().strip('"').lower() if match else None

    @property
    def is_html(self) -> bool:
        """Whether the body is HTML.

        AN OBSERVATION, NOT A VERDICT. A module uses it to decide whether
        parsing the body is meaningful — running an HTML parser over a JPEG
        produces noise that looks like evidence.
        """
        return self.content_type in {"text/html", "application/xhtml+xml"}

    @property
    def content_length(self) -> int:
        """The body length ACTUALLY RECEIVED, in bytes.

        Not the `Content-Length` header, which a server can misreport and which
        is absent under chunked encoding. A rule commenting on response size
        should read what arrived.
        """
        return len(self.body.encode("utf-8", errors="replace"))

    @property
    def server_banner(self) -> str | None:
        return self.headers.get("server")

    def cookie(self, name: str) -> Cookie | None:
        """One cookie by name, case-sensitively.

        Cookie names ARE case-sensitive (RFC 6265), unlike header names —
        `PHPSESSID` and `phpsessid` are different cookies.
        """
        return next((c for c in self.cookies if c.name == name), None)

    def body_excerpt(self, limit: int = EVIDENCE_BODY_LIMIT) -> str:
        return self.body[:limit]

    def to_evidence(self) -> dict[str, object]:
        """Evidence-safe representation for a finding.

        THREE OMISSIONS, EACH DELIBERATE:

          * `remote_address` — see the field comment; it would be a DNS oracle.
          * cookie VALUES — `Cookie.to_evidence` drops them; a session cookie's
            value is a live credential.
          * the full body — bounded to an excerpt, so a finding does not carry
            a customer's entire page.
        """
        return {
            "request": self.request.to_evidence(),
            "status_code": self.status_code,
            "final_url": self.final_url,
            "protocol": self.protocol,
            "content_type": self.content_type,
            "encoding": self.encoding,
            "content_length": self.content_length,
            "truncated": self.truncated,
            "headers": self.headers.to_dict(),
            "cookies": [cookie.to_evidence() for cookie in self.cookies],
            "redirect_chain": self.redirect_chain.to_evidence(),
            "timing": self.timing.to_evidence(),
            "tls": self.tls.to_evidence() if self.tls else None,
            "received_at": self.received_at.isoformat(),
        }


__all__ = ["EVIDENCE_BODY_LIMIT", "HTTPResponse", "TLSInfo", "Timing"]
