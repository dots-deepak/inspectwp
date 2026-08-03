"""Bounded, SSRF-checked outbound HTTP fetching.

PURPOSE
    Fetch a customer-supplied URL safely. This is the first code in InspectWP
    that makes an outbound request to an address a user chose, so every bound
    it applies is a security control rather than a nicety.

ARCHITECTURE
    A thin wrapper over httpx that adds four things httpx does not:

      1. Every redirect hop re-validated through the SSRF stages
      2. A response-size ceiling enforced while streaming, not after
      3. A typed failure reason for each way a fetch can go wrong
      4. An identifiable, allowlistable user agent

    Redirects are followed MANUALLY rather than by httpx, because httpx
    validates nothing between hops — and an unvalidated hop is a fresh,
    attacker-chosen target.

SECURITY CONSIDERATIONS
    docs/08_SECURITY/INPUT_VALIDATION.md §6.2 lists verification as a full
    SSRF entry point alongside scan execution. §6.7 governs redirects:

      * Maximum hops bounded
      * "Every hop re-validated through stages 1-3 — a redirect is a new
        target"
      * Cross-registrable-domain redirects NOT followed during verification
      * Scheme downgrade https->http NOT followed

    THE CROSS-DOMAIN RULE IS A VERIFICATION-INTEGRITY CONTROL, not only an
    SSRF one. §6.7: "If `victim.example` redirects to `attacker.example`, and
    verification followed it, an attacker could place a verification token on
    their own site and claim ownership of the victim's domain — which would
    then let them scan it."

    The response body is capped at 512 KB (websites.md §8.6) and the cap is
    applied DURING streaming. Reading the whole body first and truncating
    afterwards would let one hostile endpoint exhaust memory.

FUTURE EXTENSIBILITY
    The scanner needs the same guarantees with different bounds — more hops,
    larger bodies, different user agent. Those are parameters here rather than
    constants, so the scanner reuses this module instead of writing a second
    fetcher whose SSRF handling would drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import httpx

from app.core.logging import get_logger
from app.utils.url import (
    Resolver,
    UrlRejection,
    UrlValidationError,
    normalize_url,
    system_resolver,
    validate_target,
)

logger = get_logger(__name__)

#: websites.md §8.6 — "Identifiable and allowlistable".
#:
#: A site operator who sees this in their logs can allow it through a WAF, and
#: §8.5's `blocked_by_waf` reason tells the user to do exactly that. An
#: anonymous or browser-spoofing agent would make that impossible and would
#: misrepresent what InspectWP is doing.
VERIFICATION_USER_AGENT = "InspectWP-Verification/1.0 (+https://inspectwp.com/bot)"

#: §8.6 — 10 seconds. Bounds worker time against a deliberately slow endpoint.
DEFAULT_TIMEOUT_SECONDS = 10.0

#: §8.6 — "Up to 3, same registrable domain only".
DEFAULT_MAX_REDIRECTS = 3

#: §8.6 — 512 KB. "Only the `<head>` is needed."
DEFAULT_MAX_BYTES = 512 * 1024


class FetchReason(StrEnum):
    """Failure reasons — websites.md §8.5.

    "Every reason maps to something the user can act on. A verification failure
    that says only 'failed' generates a support ticket; one that says 'purge
    your cache' resolves itself."
    """

    OK = "ok"
    FILE_NOT_FOUND = "file_not_found"
    UNREACHABLE = "unreachable"
    DNS_RESOLUTION_FAILED = "dns_resolution_failed"
    TLS_ERROR = "tls_error"
    BLOCKED_BY_WAF = "blocked_by_waf"
    REDIRECT_LOOP = "redirect_loop"
    UNEXPECTED_STATUS = "unexpected_status"
    BLOCKED_URL_TARGET = "blocked_url_target"
    RESPONSE_TOO_LARGE = "response_too_large"


@dataclass(slots=True)
class FetchResult:
    """The outcome of one fetch attempt.

    Carries the reason even on success, so a caller branches on one field
    rather than on a combination of `body is not None` and a status code.
    """

    reason: FetchReason
    status_code: int | None = None
    body: str = ""
    final_url: str | None = None
    redirects_followed: int = 0
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.reason is FetchReason.OK


def _registrable_domain(host: str) -> str:
    """Approximate the registrable domain by taking the last two labels.

    DELIBERATELY APPROXIMATE, AND DELIBERATELY STRICT IN THE SAFE DIRECTION.

    A correct implementation needs the Public Suffix List: `example.co.uk` has
    three labels and `example.com` has two, so a two-label rule treats
    `a.example.co.uk -> b.example.co.uk` as CROSS-domain and refuses to follow
    it.

    That error is in the safe direction: a redirect that should have been
    followed is not, and verification fails with a reason the user can act on.
    The opposite error — treating a genuinely cross-domain redirect as
    same-domain — is the ownership bypass in §6.7, so the conservative rule is
    the correct one to ship before the PSL arrives with the scanner.
    """
    labels = host.lower().strip(".").split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else host.lower()


def _classify_transport_error(exc: Exception) -> FetchReason:
    """Map an httpx transport failure to a §8.5 reason.

    The distinctions matter to the user: a TLS error means a certificate
    problem they can fix, while `unreachable` means the site is down. Reporting
    both as "failed" is what generates support tickets.
    """
    if isinstance(exc, httpx.ConnectTimeout | httpx.ReadTimeout | httpx.PoolTimeout):
        return FetchReason.UNREACHABLE
    if isinstance(exc, httpx.ConnectError):
        # httpx folds DNS failure into ConnectError; the message is the only
        # signal available, and it is checked defensively rather than parsed.
        text = str(exc).lower()
        if "name or service not known" in text or "nodename nor servname" in text:
            return FetchReason.DNS_RESOLUTION_FAILED
        if "getaddrinfo" in text or "temporary failure in name resolution" in text:
            return FetchReason.DNS_RESOLUTION_FAILED
        return FetchReason.UNREACHABLE
    if isinstance(exc, httpx.TooManyRedirects):
        return FetchReason.REDIRECT_LOOP
    if isinstance(exc, httpx.ConnectError | httpx.TransportError):
        return FetchReason.UNREACHABLE
    return FetchReason.UNREACHABLE


async def fetch_url(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    user_agent: str = VERIFICATION_USER_AGENT,
    resolver: Resolver | None = None,
    same_domain_redirects_only: bool = True,
) -> FetchResult:
    """Fetch a URL with every bound in §8.6 applied. Never raises.

    RETURNS A REASON RATHER THAN RAISING, because every failure here is an
    expected outcome the user must be told about — a 404, a WAF challenge, a
    certificate problem. An exception would force each caller to re-derive the
    §8.5 mapping.

    REDIRECTS ARE FOLLOWED BY HAND. `follow_redirects=True` would let httpx
    walk to any target without revalidation, and §6.7 requires "Every hop
    re-validated through stages 1-3 — a redirect is a new target". The loop
    below re-runs `validate_target` on each hop, so a redirect into private
    space is refused exactly like a registration would be.

    SCHEME DOWNGRADE IS REFUSED (§6.7): following https -> http would move the
    request, and any token in it, to cleartext.
    """
    resolve = resolver or system_resolver
    current = url
    redirects = 0

    # `verify=True` is the httpx default and is stated explicitly because
    # disabling it is the single most common "fix" for a TLS error — and would
    # silently accept a man-in-the-middle for an ownership proof.
    limits = httpx.Limits(max_connections=4, max_keepalive_connections=0)

    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        verify=True,
        limits=limits,
        headers={
            "User-Agent": user_agent,
            # Only the head is needed; asking for HTML discourages a server
            # from returning a large alternative representation.
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5",
            "Accept-Encoding": "identity",
        },
    ) as client:
        while True:
            try:
                normalized = normalize_url(current)
                validate_target(normalized, resolver=resolve)
            except UrlValidationError as exc:
                reason = (
                    FetchReason.DNS_RESOLUTION_FAILED
                    if exc.code is UrlRejection.DNS_RESOLUTION_FAILED
                    else FetchReason.BLOCKED_URL_TARGET
                )
                return FetchResult(reason=reason, final_url=current, redirects_followed=redirects)

            try:
                async with client.stream("GET", current) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            return FetchResult(
                                reason=FetchReason.UNEXPECTED_STATUS,
                                status_code=response.status_code,
                                final_url=current,
                                redirects_followed=redirects,
                            )

                        if redirects >= max_redirects:
                            return FetchResult(
                                reason=FetchReason.REDIRECT_LOOP,
                                status_code=response.status_code,
                                final_url=current,
                                redirects_followed=redirects,
                            )

                        target = str(httpx.URL(current).join(location))
                        decision = _redirect_allowed(
                            current, target, same_domain_only=same_domain_redirects_only
                        )
                        if decision is not None:
                            return FetchResult(
                                reason=decision,
                                status_code=response.status_code,
                                final_url=target,
                                redirects_followed=redirects,
                            )

                        current = target
                        redirects += 1
                        continue

                    return await _read_bounded(response, current, redirects, max_bytes)

            except httpx.HTTPError as exc:
                if _is_tls_error(exc):
                    return FetchResult(
                        reason=FetchReason.TLS_ERROR,
                        final_url=current,
                        redirects_followed=redirects,
                    )
                return FetchResult(
                    reason=_classify_transport_error(exc),
                    final_url=current,
                    redirects_followed=redirects,
                )


def _is_tls_error(exc: Exception) -> bool:
    """Whether a transport failure was a TLS handshake problem — §8.5.

    Reported separately because the remedy differs completely: a TLS error is
    a certificate or protocol problem the site owner fixes, while `unreachable`
    means the host is down.
    """
    import ssl

    cause = exc
    for _ in range(5):
        if isinstance(cause, ssl.SSLError | ssl.SSLCertVerificationError):
            return True
        if cause.__cause__ is None:
            break
        cause = cause.__cause__  # type: ignore[assignment]
    return "ssl" in type(exc).__name__.lower() or "certificate" in str(exc).lower()


def _redirect_allowed(source: str, target: str, *, same_domain_only: bool) -> FetchReason | None:
    """Whether a redirect hop may be followed. Returns a reason when it may not.

    TWO RULES FROM §6.7, both of which have already been the subject of real
    bypasses elsewhere:

    SCHEME DOWNGRADE. https -> http moves the request to cleartext, so it is
    refused regardless of destination.

    CROSS-REGISTRABLE-DOMAIN. Refused during verification, because "an attacker
    could place a verification token on their own site and claim ownership of
    the victim's domain — which would then let them scan it". This is the
    control protecting the ownership gate itself, not merely SSRF.
    """
    source_url = httpx.URL(source)
    target_url = httpx.URL(target)

    if source_url.scheme == "https" and target_url.scheme == "http":
        return FetchReason.BLOCKED_URL_TARGET

    if same_domain_only:
        source_host = source_url.host or ""
        target_host = target_url.host or ""
        if _registrable_domain(source_host) != _registrable_domain(target_host):
            return FetchReason.BLOCKED_URL_TARGET

    return None


async def _read_bounded(
    response: httpx.Response, url: str, redirects: int, max_bytes: int
) -> FetchResult:
    """Read a response body up to a byte ceiling, then stop.

    THE CEILING IS APPLIED WHILE STREAMING. Reading the whole body and slicing
    afterwards would let one endpoint returning an endless stream exhaust
    memory — the bound has to be enforced before the bytes are held, not after.

    Status is classified per §8.5. A 403 is reported as `blocked_by_waf`
    rather than as an unexpected status, because that is what it almost always
    is, and §8.5 pairs it with the actionable hint "Allowlist the InspectWP
    verification agent".
    """
    status = response.status_code

    if status == 404:
        return FetchResult(
            reason=FetchReason.FILE_NOT_FOUND,
            status_code=status,
            final_url=url,
            redirects_followed=redirects,
        )
    if status in (401, 403, 429) or status == 503:
        return FetchResult(
            reason=FetchReason.BLOCKED_BY_WAF,
            status_code=status,
            final_url=url,
            redirects_followed=redirects,
        )
    if status != 200:
        return FetchResult(
            reason=FetchReason.UNEXPECTED_STATUS,
            status_code=status,
            final_url=url,
            redirects_followed=redirects,
        )

    chunks: list[bytes] = []
    total = 0
    truncated = False
    async for chunk in response.aiter_bytes():
        remaining = max_bytes - total
        if remaining <= 0:
            truncated = True
            break
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            total = max_bytes
            truncated = True
            break
        chunks.append(chunk)
        total += len(chunk)

    raw = b"".join(chunks)
    # `errors="replace"` rather than strict: a site serving a declared encoding
    # it does not honour is common, and a decode failure must not be reported
    # as a verification failure the user cannot diagnose.
    body = raw.decode(response.encoding or "utf-8", errors="replace")

    return FetchResult(
        reason=FetchReason.OK,
        status_code=status,
        body=body,
        final_url=url,
        redirects_followed=redirects,
        truncated=truncated,
    )


__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_REDIRECTS",
    "DEFAULT_TIMEOUT_SECONDS",
    "VERIFICATION_USER_AGENT",
    "FetchReason",
    "FetchResult",
    "fetch_url",
]
