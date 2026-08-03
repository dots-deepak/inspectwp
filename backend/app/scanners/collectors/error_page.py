"""`ErrorPageCollector` — one probe that answers two questions.

PURPOSE
    Request a path that cannot exist, and record how the server behaves.

RESPONSIBILITIES
    One `GET` and the observation of its response. It judges nothing.

WHY ONE PROBE SERVES TWO PURPOSES
    A single request to a random path gives the scan both of the things it most
    needs, which is why this collector runs first and is never skipped:

    1. THE ERROR-HANDLING OBSERVATION. INF-008 and INF-009 need a response that
       actually errored. A framework in debug mode answers an unknown route with
       a stack trace naming file paths, library versions and sometimes database
       credentials — and it will not do that on the homepage, which renders fine.

    2. THE SOFT-404 BASELINE. This is the more valuable half. A great many sites
       answer ANY unknown path with a styled page and status 200. Without a
       baseline, every file probe against such a site returns 200 and the scan
       reports a readable `.env`, `.git/config` and `backup.sql` on a site that
       has none of them — three Critical false positives on one scan, which is
       the worst output this product could produce.

       Comparing each probe against this response is what prevents that.

ARCHITECTURE DECISIONS
    THE PATH IS DERIVED, NOT RANDOM.
    A random path would make the scan non-reproducible: two scans of one site
    would request different URLs, so a difference in findings could not be
    attributed to the site. The path is a fixed, obviously-synthetic constant.

    It is also deliberately self-identifying. A customer reading their access log
    should be able to tell immediately that the request came from a scanner and
    was not an attempted intrusion — `docs/08_SECURITY/` puts detection evasion
    out of scope, and this is the same principle applied to a probe.

    THE BASELINE IS A FINGERPRINT, NOT THE BODY.
    `body_fingerprint` is a length-bucketed hash rather than the text. Two soft
    404s from one site are usually byte-identical, and where they differ it is
    normally the requested path echoed into the page — so an exact comparison
    would fail on precisely the sites that need it. The fingerprint tolerates
    that while still distinguishing a real file.

SECURITY CONSIDERATIONS
    ONE REQUEST, NEVER A SEQUENCE. This is not directory discovery: a single
    known-nonexistent path is requested to observe error handling. Requesting
    several to find one that behaves differently would be fuzzing, which the
    Step 17 brief and ADR-006 both exclude.

FUTURE INTEGRATION
    Any later collector that probes paths uses `SoftErrorBaseline.matches()`
    before believing a 200.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

import structlog

from app.scanners.collectors.budget import PROBE_MAX_BYTES, RequestBudget
from app.scanners.http.client import ScannerHTTPClient
from app.scanners.http.exceptions import ScannerHTTPError
from app.scanners.http.response import HTTPResponse

logger = structlog.get_logger(__name__)

#: The path requested to observe error handling.
#:
#: FIXED AND SELF-IDENTIFYING — see ARCHITECTURE DECISIONS. Long enough that a
#: collision with a real route is not a practical concern, and readable enough
#: that a customer grepping their log understands what it was.
ERROR_PROBE_PATH = "/inspectwp-scanner-probe-404-do-not-create"

#: Body sizes are bucketed before hashing, so a page that echoes the requested
#: path still fingerprints the same as one that does not.
_LENGTH_BUCKET = 512


#: Anything that looks like a URL path. Normalised away — see `_fingerprint`.
_PATH_LIKE = re.compile(r"/[A-Za-z0-9._~%\-]+(?:/[A-Za-z0-9._~%\-]+)*")


def _fingerprint(body: str) -> str:
    """A tolerant fingerprint of a response body.

    Hashes the STRUCTURE rather than the bytes: the surrounding markup with the
    variable parts removed, plus a bucketed length.

    THREE THINGS ARE NORMALISED AWAY, AND THE THIRD IS THE ONE THAT MATTERS.

      * the probe token, so our own path does not distinguish anything
      * digits, which covers timestamps and request ids
      * PATH-LIKE TEXT, because a great many soft-404 pages echo the requested
        path into the page — "we could not find /.env". Without this, the page
        returned for `/.env` and the page returned for `/.git/HEAD` fingerprint
        differently, and gate 2 lets both through to be judged on content alone.

    Gate 3 would still reject them, since a styled HTML page satisfies no content
    signature. But relying on that would mean gate 2 quietly does nothing on
    exactly the sites it exists for, and a later signature loosened for a good
    reason would then have no second line behind it.

    Deliberately tolerant in the direction of over-matching HTML pages to each
    other. The cost of two error pages fingerprinting alike is nothing; the cost of
    a real file fingerprinting as an error page is a missed Critical finding, and
    that is prevented by the strictness of the comparison rather than here — a real
    `.env` has no markup, so its structure cannot resemble a styled page.
    """
    normalised = body.strip().lower()
    for token in ("inspectwp-scanner-probe-404-do-not-create", "inspectwp"):
        normalised = normalised.replace(token, "")
    normalised = _PATH_LIKE.sub("", normalised)
    stripped = "".join(char for char in normalised if not char.isdigit())
    bucket = len(stripped) // _LENGTH_BUCKET
    head = stripped[:256]
    tail = stripped[-256:]
    return hashlib.sha256(f"{bucket}|{head}|{tail}".encode()).hexdigest()[:32]


@dataclass(slots=True)
class SoftErrorBaseline:
    """How the target responds to a path that does not exist.

    `available` is False when the probe could not be made. A rule that reads this
    must then treat a 200 from a file probe as UNCONFIRMED rather than as a
    finding — no baseline means no way to rule out a soft 404, and guessing in
    the permissive direction is what produces Critical false positives.
    """

    available: bool = False
    status_code: int | None = None
    content_type: str | None = None
    body_length: int = 0
    body_fingerprint: str = ""
    #: The response itself, for INF-008 and INF-009 to inspect.
    response: HTTPResponse | None = None
    error: str | None = None

    @property
    def is_soft_error(self) -> bool:
        """Whether the target answers a missing path with a success status.

        THE PROPERTY THAT MATTERS MOST IN THIS FILE. When True, a 200 from any
        file probe means nothing on its own and only the content signature can
        confirm a file.
        """
        return self.status_code is not None and 200 <= self.status_code < 300

    def matches(self, response: HTTPResponse) -> bool:
        """Whether a probe response is indistinguishable from the error page.

        THE FINGERPRINT ALONE, DELIBERATELY. An earlier version added a fallback:
        when the fingerprint differed, treat the response as the error page anyway
        if its length was within one bucket and the status matched. That was wrong,
        and wrong in the dangerous direction.

        A real `.env` file is roughly eighty bytes. A styled 404 page is roughly two
        hundred. Both come back with status 200 on a soft-404 site, and the
        difference is inside one 512-byte bucket — so the fallback dismissed a
        genuine credential exposure as an error page. A missed Critical finding is a
        far worse outcome than an occasional soft 404 reaching gate 3.

        Strictness here is safe precisely BECAUSE gate 3 exists. If this comparison
        misses a soft 404, the content signature still has to confirm the file, and
        a styled HTML page satisfies none of them. The two gates fail in opposite
        directions, which is what makes the pair reliable.

        The fingerprint is already tolerant of what the fallback was meant to cover:
        digits are stripped and length is bucketed, so a page interpolating the
        requested path or a request id still fingerprints the same.
        """
        if not self.available:
            return False
        return _fingerprint(response.body) == self.body_fingerprint


class ErrorPageCollector:
    """Issues the single error probe. See the module docstring."""

    name = "error_page"

    async def collect(
        self,
        client: ScannerHTTPClient,
        base_url: str,
        budget: RequestBudget,
    ) -> SoftErrorBaseline:
        """Probe once and return the baseline.

        NEVER RAISES. A failure returns an unavailable baseline, and the rules
        that depend on it skip. A collector that raised would fail the scan over
        a target that merely refused one request.
        """
        url = base_url.rstrip("/") + ERROR_PROBE_PATH

        if not budget.try_acquire(ERROR_PROBE_PATH):
            # Should not happen — this collector runs first, so the budget is
            # untouched. Handled anyway: an assumption about ordering that is
            # only true today is not a guarantee.
            return SoftErrorBaseline(error="budget_exhausted")

        try:
            response = await client.get(url)
        except ScannerHTTPError as exc:
            logger.info("error_probe_failed", url=url, error=type(exc).__name__)
            return SoftErrorBaseline(error=type(exc).__name__)
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning("error_probe_unexpected", url=url, error=type(exc).__name__)
            return SoftErrorBaseline(error=type(exc).__name__)

        baseline = SoftErrorBaseline(
            available=True,
            status_code=response.status_code,
            content_type=response.content_type,
            body_length=len(response.body),
            body_fingerprint=_fingerprint(response.body),
            response=response,
        )

        logger.debug(
            "error_probe_complete",
            url=url,
            status=baseline.status_code,
            soft_error=baseline.is_soft_error,
            body_length=baseline.body_length,
        )
        return baseline


__all__ = [
    "ERROR_PROBE_PATH",
    "PROBE_MAX_BYTES",
    "ErrorPageCollector",
    "SoftErrorBaseline",
]
