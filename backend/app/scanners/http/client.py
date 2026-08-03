"""`ScannerHTTPClient` — the one client every scanner module shares.

PURPOSE
    Issue bounded, SSRF-checked, retried HTTP requests and return an
    `HTTPResponse` every module can read.

RESPONSIBILITIES
    Connection management, redirect following, retry, bounding, and response
    assembly. It analyses nothing.

ARCHITECTURE DECISIONS
    ONE CLIENT PER SCAN, shared by every module. SCANNER_MODULES.md §3 requires
    modules to "Avoid duplicate requests", and a per-scan request cache is how
    that is enforced rather than merely hoped for: two modules asking for the
    homepage produce one request to the target.

    REDIRECTS ARE FOLLOWED BY HAND. `follow_redirects=True` validates nothing
    between hops, and INPUT_VALIDATION.md §6.7 requires "Every hop re-validated
    through stages 1-3 — a redirect is a new target."

    THE METHOD SET IS THE ENUM. `HTTPMethod` has three members, so a module
    physically cannot issue a `POST`. ADR-006's passive-only restriction is
    structural rather than a convention someone must remember.

    IT DOES NOT REPLACE `app/utils/http_fetch.py`. That is verification's
    fetcher with tighter bounds and a narrower purpose; collapsing them would
    loosen verification to suit the scanner. Both call the SAME SSRF validator.

FUTURE MODULES THAT WILL USE IT
    All of them. Step 11 calls `get()` for the homepage; Step 12 calls
    `options()` to enumerate methods; Step 14 calls `head()` against WordPress
    paths. None of them configure it — the orchestrator builds one per scan.
"""

from __future__ import annotations

import asyncio
import ssl
import time
from types import TracebackType

import httpx

from app.core.logging import get_logger
from app.scanners.http.cookies import parse_cookies
from app.scanners.http.exceptions import (
    BlockedTargetError,
    DNSResolutionError,
    RequestTimeoutError,
    ScannerHTTPError,
    TargetUnreachableError,
    TLSError,
    TooManyRedirectsError,
    UnexpectedStatusError,
)
from app.scanners.http.headers import Headers
from app.scanners.http.redirects import (
    DEFAULT_MAX_REDIRECTS,
    REDIRECT_STATUSES,
    Redirect,
    RedirectChain,
    RedirectDecision,
    decide,
    resolve_location,
)
from app.scanners.http.request import HTTPMethod, HTTPRequest, TimeoutConfig
from app.scanners.http.response import HTTPResponse, Timing, TLSInfo
from app.scanners.http.retry import DEFAULT_RETRY_POLICY, RetryPolicy
from app.scanners.http.user_agent import SCANNER_USER_AGENT
from app.utils.url import (
    Resolver,
    UrlRejection,
    UrlValidationError,
    normalize_url,
    system_resolver,
    validate_target,
)

logger = get_logger(__name__)

#: Response read ceiling.
#:
#: Larger than verification's 512 KB (websites.md §8.6) because verification
#: needs only the `<head>` while a scanner analyses the whole page. Still
#: bounded: an unbounded read lets one hostile endpoint exhaust worker memory,
#: and `content_too_large` is a documented non-retryable failure (scans.md
#: §8.4).
DEFAULT_MAX_RESPONSE_BYTES = 5 * 1024 * 1024

#: Connection pool size for one scan.
#:
#: Small deliberately. The pool bounds how many sockets one scan can hold
#: against ONE target, and a scanner that opened dozens would be a load
#: generator regardless of its per-domain scan ceiling. Modules run
#: sequentially today, so this is headroom rather than parallelism.
DEFAULT_POOL_LIMIT = 4


class ScannerHTTPClient:
    """Bounded, SSRF-checked HTTP client for one scan.

    Use as an async context manager so the pool is closed deterministically:

        async with ScannerHTTPClient(...) as client:
            response = await client.get(url)
    """

    def __init__(
        self,
        *,
        timeouts: TimeoutConfig | None = None,
        retry_policy: RetryPolicy | None = None,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        user_agent: str = SCANNER_USER_AGENT,
        resolver: Resolver | None = None,
        allow_cross_domain_redirects: bool = True,
        verify_tls: bool = True,
        cache_enabled: bool = True,
    ) -> None:
        self._timeouts = timeouts or TimeoutConfig()
        self._retry = retry_policy or DEFAULT_RETRY_POLICY
        self._max_redirects = max_redirects
        self._max_bytes = max_response_bytes
        self._user_agent = user_agent
        self._resolver = resolver or system_resolver
        self._allow_cross_domain = allow_cross_domain_redirects

        # `verify_tls` EXISTS AND DEFAULTS TO TRUE, and is never set False in
        # production code. It is here so Step 13's SSL scanner can deliberately
        # observe a certificate it knows to be invalid — the analysis it exists
        # to perform. Disabling it for convenience would make every TLS finding
        # meaningless, since the scanner would be reporting on a connection it
        # did not validate.
        self._verify_tls = verify_tls

        self._cache_enabled = cache_enabled
        self._cache: dict[tuple[str, str, tuple[tuple[str, str], ...]], HTTPResponse] = {}
        self._client: httpx.AsyncClient | None = None

    # ── Lifecycle ─────────────────────────────────────────────────────

    async def __aenter__(self) -> ScannerHTTPClient:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=self._timeouts.connect,
                read=self._timeouts.read,
                write=self._timeouts.write,
                pool=self._timeouts.connect,
            ),
            # Followed by hand — see the module docstring.
            follow_redirects=False,
            verify=self._verify_tls,
            limits=httpx.Limits(
                max_connections=DEFAULT_POOL_LIMIT,
                # No keep-alive across requests. A scan issues a handful of
                # requests over a few seconds; holding sockets open against a
                # customer's server for the whole scan is a cost with no
                # benefit at this volume.
                max_keepalive_connections=0,
            ),
            headers={
                "User-Agent": self._user_agent,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                # Compression IS accepted — httpx decodes it transparently, and
                # refusing it would make the scanner ask a customer's server to
                # send more bytes than a browser would.
                "Accept-Encoding": "gzip, deflate",
                "Accept-Language": "en",
            },
            # HTTP/2 is negotiated when the `h2` extra is installed and falls
            # back to 1.1 otherwise, so `protocol` reports what was actually
            # used rather than what was requested.
            http2=False,
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ── Public API ────────────────────────────────────────────────────

    async def get(self, url: str, **kwargs) -> HTTPResponse:
        return await self.request(HTTPRequest(url=url, method=HTTPMethod.GET), **kwargs)

    async def head(self, url: str, **kwargs) -> HTTPResponse:
        """A `HEAD` request.

        PREFERRED FOR EXISTENCE PROBES. Checking whether `/xmlrpc.php` exists
        needs the status, not the body — and asking for the body transfers
        bytes from a customer's server for nothing.
        """
        return await self.request(HTTPRequest(url=url, method=HTTPMethod.HEAD), **kwargs)

    async def options(self, url: str, **kwargs) -> HTTPResponse:
        """An `OPTIONS` request, for the `Allow` header.

        This is how SRV-002 detects an enabled `TRACE` method — by reading what
        the server ADVERTISES rather than by issuing a TRACE. Detecting a
        dangerous method must not require using it.
        """
        return await self.request(HTTPRequest(url=url, method=HTTPMethod.OPTIONS), **kwargs)

    async def request(
        self, request: HTTPRequest, *, retry_policy: RetryPolicy | None = None
    ) -> HTTPResponse:
        """Issue a request, following redirects and retrying transient failures.

        SERVED FROM CACHE WHEN THE SAME REQUEST WAS ALREADY MADE — §3's "Avoid
        duplicate requests". The cache is per client instance, so it is per
        scan: no cross-scan reuse, and therefore no stale evidence.
        """
        if self._client is None:
            raise RuntimeError("ScannerHTTPClient must be used as an async context manager.")

        key = request.cache_key()
        if self._cache_enabled and key in self._cache:
            logger.debug("scanner.http_cache_hit", url=request.url, method=request.method.value)
            return self._cache[key]

        policy = retry_policy or self._retry
        attempt = 0
        last_error: ScannerHTTPError | None = None

        while True:
            try:
                response = await self._execute(request)
            except ScannerHTTPError as exc:
                last_error = exc
                if not policy.should_retry(attempt=attempt, error=exc, status=None):
                    raise
                await policy.wait(attempt, context={"url": request.url, "reason": exc.code})
                attempt += 1
                continue

            if policy.should_retry(attempt=attempt, error=None, status=response.status_code):
                await policy.wait(
                    attempt, context={"url": request.url, "status": response.status_code}
                )
                attempt += 1
                continue

            if request.raise_on_status and not response.is_success:
                raise UnexpectedStatusError(response.status_code, url=request.url)

            if self._cache_enabled:
                self._cache[key] = response
            return response

        # Unreachable; the loop either returns or raises.
        raise last_error or ScannerHTTPError()

    # ── Execution ─────────────────────────────────────────────────────

    async def _execute(self, request: HTTPRequest) -> HTTPResponse:
        """One attempt, including the whole redirect chain."""
        assert self._client is not None

        started = time.perf_counter()
        current_url = request.url
        chain = RedirectChain()
        visited: set[str] = set()

        # The TOTAL timeout wraps the entire chain, not each hop. Five hops
        # each just under the per-request limit would otherwise take five times
        # longer than the caller's stated ceiling.
        try:
            return await asyncio.wait_for(
                self._follow(request, current_url, chain, visited, started),
                timeout=self._timeouts.total,
            )
        except TimeoutError as exc:
            raise RequestTimeoutError(
                url=request.url, timeout_seconds=self._timeouts.total
            ) from exc

    async def _follow(
        self,
        request: HTTPRequest,
        current_url: str,
        chain: RedirectChain,
        visited: set[str],
        started: float,
    ) -> HTTPResponse:
        """Walk the redirect chain, validating every hop."""
        assert self._client is not None

        while True:
            self._validate(current_url)
            visited.add(current_url)

            raw = await self._send(request.method, current_url, request.headers)

            if raw.status_code in REDIRECT_STATUSES:
                location = raw.headers.get("location")
                if location:
                    target = resolve_location(current_url, location)
                    decision = decide(
                        from_url=current_url,
                        to_url=target,
                        hops_so_far=len(chain),
                        visited=visited,
                        max_redirects=self._max_redirects,
                        allow_cross_domain=self._allow_cross_domain,
                    )
                    chain.hops.append(
                        Redirect(
                            from_url=current_url,
                            to_url=target,
                            status_code=raw.status_code,
                            decision=decision,
                        )
                    )

                    if decision is RedirectDecision.STOP_MAX_REDIRECTS:
                        raise TooManyRedirectsError(url=request.url, hops=len(chain))
                    if decision is RedirectDecision.FOLLOW:
                        current_url = target
                        await raw.aclose()
                        continue

                    # Any other decision stops the chain and returns the
                    # redirect itself. That is EVIDENCE: a rule reporting on an
                    # off-domain redirect needs the response that produced it.

            return await self._build_response(request, raw, current_url, chain, started)

    def _validate(self, url: str) -> None:
        """Run the SSRF stages against one hop — INPUT_VALIDATION.md §6.7.

        THE SAME VALIDATOR AS REGISTRATION AND VERIFICATION. A second
        implementation would eventually diverge, and the one that diverged
        would be the one that let a private address through.

        §6.6's scan-time revalidation lives here: a hostname that resolved
        publicly at registration may resolve privately now, and this is the
        check that catches it — reported as `target_now_private`, which
        scans.md §8.4 marks non-retryable.
        """
        try:
            normalized = normalize_url(url)
            validate_target(normalized, resolver=self._resolver)
        except UrlValidationError as exc:
            if exc.code is UrlRejection.DNS_RESOLUTION_FAILED:
                raise DNSResolutionError(str(exc), url=url) from exc
            raise BlockedTargetError(str(exc), url=url) from exc

    async def _send(
        self, method: HTTPMethod, url: str, extra_headers: tuple[tuple[str, str], ...]
    ) -> httpx.Response:
        """Issue one request, mapping transport failures to typed exceptions."""
        assert self._client is not None

        try:
            request = self._client.build_request(
                method.value, url, headers=dict(extra_headers) or None
            )
            return await self._client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            raise RequestTimeoutError(url=url) from exc
        except httpx.ConnectError as exc:
            if _is_tls_failure(exc):
                raise TLSError(url=url) from exc
            if _is_dns_failure(exc):
                raise DNSResolutionError(url=url) from exc
            raise TargetUnreachableError(url=url) from exc
        except httpx.TooManyRedirects as exc:
            raise TooManyRedirectsError(url=url) from exc
        except httpx.HTTPError as exc:
            if _is_tls_failure(exc):
                raise TLSError(url=url) from exc
            raise TargetUnreachableError(url=url) from exc

    async def _build_response(
        self,
        request: HTTPRequest,
        raw: httpx.Response,
        final_url: str,
        chain: RedirectChain,
        started: float,
    ) -> HTTPResponse:
        """Read a bounded body and assemble the response."""
        body, truncated = await self._read_bounded(raw)
        await raw.aclose()

        headers = Headers(list(raw.headers.multi_items()))
        elapsed_ms = (time.perf_counter() - started) * 1000

        return HTTPResponse(
            request=request,
            status_code=raw.status_code,
            headers=headers,
            body=body,
            final_url=final_url,
            cookies=tuple(parse_cookies(headers)),
            redirect_chain=chain,
            timing=Timing(total_ms=elapsed_ms),
            tls=_tls_info(raw),
            protocol=raw.http_version or None,
            remote_address=_remote_address(raw),
            truncated=truncated,
        )

    async def _read_bounded(self, raw: httpx.Response) -> tuple[str, bool]:
        """Read up to the ceiling, then stop.

        BOUNDED WHILE STREAMING, not after. Reading the whole body and slicing
        would let one endpoint returning an endless stream exhaust memory — the
        bound has to apply before the bytes are held.

        A `HEAD` response has no body, which is the point of using it.
        """
        chunks: list[bytes] = []
        total = 0
        truncated = False

        async for chunk in raw.aiter_bytes():
            remaining = self._max_bytes - total
            if remaining <= 0:
                truncated = True
                break
            if len(chunk) > remaining:
                chunks.append(chunk[:remaining])
                truncated = True
                break
            chunks.append(chunk)
            total += len(chunk)

        # `errors="replace"` rather than strict: a server declaring one
        # encoding and sending another is common, and a decode failure must not
        # become a scan failure the user cannot diagnose.
        return b"".join(chunks).decode(raw.encoding or "utf-8", errors="replace"), truncated


def _is_tls_failure(exc: Exception) -> bool:
    """Whether a transport failure was a TLS problem.

    Reported separately because the remedy differs entirely: a TLS error is a
    certificate or protocol problem the site owner fixes, while `unreachable`
    means the host is down.
    """
    cause: BaseException | None = exc
    for _ in range(5):
        if cause is None:
            break
        if isinstance(cause, ssl.SSLError):
            return True
        cause = cause.__cause__
    text = str(exc).lower()
    return "ssl" in text or "certificate" in text or "tls" in text


def _is_dns_failure(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "name or service not known",
            "nodename nor servname",
            "getaddrinfo",
            "temporary failure in name resolution",
            "no address associated",
        )
    )


def _tls_info(raw: httpx.Response) -> TLSInfo | None:
    """Extract negotiated TLS properties, when the connection had any.

    RECORDED, NOT JUDGED. Step 13 decides whether TLS 1.0 is a finding; this
    only reports what was negotiated.
    """
    extensions = getattr(raw, "extensions", {}) or {}
    ssl_object = extensions.get("ssl_object")
    if ssl_object is None:
        return None

    cipher = ssl_object.cipher()
    return TLSInfo(
        protocol=ssl_object.version(),
        cipher=cipher[0] if cipher else None,
    )


def _remote_address(raw: httpx.Response) -> str | None:
    """The address connected to, for evidence.

    NEVER RETURNED TO AN API CALLER — see `HTTPResponse.remote_address`.
    """
    extensions = getattr(raw, "extensions", {}) or {}
    info = extensions.get("network_stream")
    if info is None:
        return None
    try:
        peer = info.get_extra_info("server_addr")
    except Exception:
        return None
    return str(peer[0]) if peer else None


__all__ = [
    "DEFAULT_MAX_RESPONSE_BYTES",
    "DEFAULT_POOL_LIMIT",
    "ScannerHTTPClient",
]
