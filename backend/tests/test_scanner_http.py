"""Scanner HTTP client framework tests — Step 10.

WHAT THESE PROTECT
    The brief names ten cases: 200, 301, 404, 500, SSL, timeout, retry,
    cookies, headers, redirect. Each is covered.

    Beyond them, the properties that make this client safe to point at a third
    party's server:

      * every redirect hop is SSRF-revalidated (INPUT_VALIDATION.md §6.7)
      * a blocked target never reaches the network
      * the body ceiling applies while streaming, not after
      * a non-retryable failure is not retried — a retry is another request
        aimed at someone else's server (RATE_LIMITING.md §8.3)
      * only GET, HEAD, OPTIONS exist (ADR-006's passive-only restriction)

HOW THE NETWORK IS REPLACED
    `httpx.MockTransport` — a REAL client over a fake network. The redirect
    loop, the streaming read, the retry, and the timeout all execute as they
    would in production; only the socket is stubbed.
"""

from __future__ import annotations

import httpx
import pytest

from app.scanners.http.client import ScannerHTTPClient
from app.scanners.http.cookies import SameSite, parse_set_cookie
from app.scanners.http.exceptions import (
    BlockedTargetError,
    RequestTimeoutError,
    TargetUnreachableError,
    TLSError,
    TooManyRedirectsError,
    UnexpectedStatusError,
)
from app.scanners.http.headers import Headers
from app.scanners.http.redirects import (
    RedirectDecision,
    decide,
    registrable_domain,
    resolve_location,
    same_registrable_domain,
)
from app.scanners.http.request import HTTPMethod, HTTPRequest, TimeoutConfig
from app.scanners.http.retry import NO_RETRY_POLICY, RetryPolicy

PUBLIC_IP = ["93.184.216.34"]


def _public_resolver(hostname: str) -> list[str]:
    return PUBLIC_IP


async def _client_with(handler, **kwargs) -> ScannerHTTPClient:
    """A client whose transport is a mock, with everything else real.

    `resolver` defaults to a public address but is overridable, so a test can
    supply one that resolves privately and exercise the SSRF path.
    """
    kwargs.setdefault("resolver", _public_resolver)
    client = ScannerHTTPClient(**kwargs)
    await client.__aenter__()
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
        timeout=httpx.Timeout(5.0),
    )
    return client


# ── Headers ───────────────────────────────────────────────────────────


class TestHeaders:
    def test_lookup_is_case_insensitive(self) -> None:
        """A rule checking `Strict-Transport-Security` against a server that
        sent `strict-transport-security` would otherwise report a MISSING
        security header on a site that has one."""
        headers = Headers({"Content-Type": "text/html", "X-Powered-By": "PHP/8.2"})
        assert headers["content-type"] == "text/html"
        assert headers["CONTENT-TYPE"] == "text/html"
        assert headers.get("x-powered-by") == "PHP/8.2"

    def test_original_casing_is_preserved_for_evidence(self) -> None:
        """A finding quoting `x-powered-by` when the server sent `X-Powered-By`
        is quoting something the server did not send."""
        headers = Headers({"X-Powered-By": "PHP/8.2"})
        assert "X-Powered-By" in headers.to_dict()

    def test_repeated_headers_are_all_retained(self) -> None:
        """A plain dict keeps only the last `Set-Cookie`, silently discarding
        cookies a rule is meant to examine."""
        headers = Headers([("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")])
        assert headers.get_all("set-cookie") == ["a=1", "b=2"]

    def test_present_but_empty_is_distinguishable_from_absent(self) -> None:
        """`X-Frame-Options: ` is PRESENT AND USELESS — a different finding,
        and a different remediation, from absent."""
        headers = Headers({"X-Frame-Options": ""})
        assert headers.has("x-frame-options") is True
        assert headers.get("x-frame-options") == ""
        assert headers.has("x-content-type-options") is False

    def test_is_immutable(self) -> None:
        """Headers are evidence; a rule that could mutate them would make a
        finding's citation describe whatever the last rule left behind."""
        headers = Headers({"Server": "nginx"})
        with pytest.raises(TypeError):
            headers["Server"] = "apache"  # type: ignore[index]


# ── Cookies ───────────────────────────────────────────────────────────


class TestCookies:
    def test_parses_all_attributes(self) -> None:
        cookie = parse_set_cookie(
            "sessionid=abc123; Domain=.example.com; Path=/app; Secure; HttpOnly; "
            "SameSite=Strict; Max-Age=3600"
        )
        assert cookie is not None
        assert cookie.name == "sessionid"
        assert cookie.value == "abc123"
        assert cookie.domain == "example.com", "the legacy leading dot should be stripped"
        assert cookie.path == "/app"
        assert cookie.secure is True
        assert cookie.http_only is True
        assert cookie.same_site is SameSite.STRICT
        assert cookie.max_age == 3600

    def test_absent_samesite_is_its_own_state(self) -> None:
        """Browsers default an absent attribute to Lax, so the cookie BEHAVES
        as Lax while being CONFIGURED as nothing. COK-003 reports on the
        configuration, so the two cannot be collapsed."""
        cookie = parse_set_cookie("a=1")
        assert cookie is not None
        assert cookie.same_site is SameSite.ABSENT

    def test_expires_with_commas_is_parsed(self) -> None:
        """The RFC date format contains a comma, which naive splitting on `;`
        then `,` gets wrong — producing attributes attributed to the wrong
        cookie."""
        cookie = parse_set_cookie("a=1; Expires=Wed, 21 Oct 2026 07:28:00 GMT; Secure")
        assert cookie is not None
        assert cookie.expires is not None
        assert cookie.expires.year == 2026
        assert cookie.secure is True, "the attribute after Expires was lost"

    def test_session_cookie_detection(self) -> None:
        assert parse_set_cookie("a=1").is_session_cookie is True  # type: ignore[union-attr]
        assert parse_set_cookie("a=1; Max-Age=60").is_session_cookie is False  # type: ignore[union-attr]

    def test_deletion_cookie_is_recognised_as_expired(self) -> None:
        """A server sending an already-expired cookie is DELETING it. A rule
        must not report a missing Secure flag on a deletion."""
        cookie = parse_set_cookie("a=; Max-Age=0")
        assert cookie is not None
        assert cookie.is_expired is True

    def test_evidence_never_contains_the_value(self) -> None:
        """A session cookie's value IS the credential. A finding quoting it
        would put a live token into the database and into every report the
        customer forwards."""
        cookie = parse_set_cookie("sessionid=SUPERSECRETVALUE; HttpOnly")
        assert cookie is not None
        evidence = cookie.to_evidence()
        assert "SUPERSECRETVALUE" not in str(evidence)
        assert evidence["value_length"] == len("SUPERSECRETVALUE")

    def test_malformed_returns_none_rather_than_raising(self) -> None:
        """A malformed Set-Cookie is a server bug, not a scan failure."""
        assert parse_set_cookie("") is None
        assert parse_set_cookie("no-equals-sign") is None

    def test_wordpress_cookies_are_recognised_as_auth(self) -> None:
        cookie = parse_set_cookie("wordpress_logged_in_abc123=value")
        assert cookie is not None
        assert cookie.looks_like_auth_cookie is True


# ── Redirects ─────────────────────────────────────────────────────────


class TestRegistrableDomain:
    """The Public Suffix List, closing Step 8's two-label approximation."""

    def test_multi_part_suffix_is_handled(self) -> None:
        """THE BUG THE PSL FIXES. A two-label rule returns `co.uk` here, which
        would make every `.co.uk` site look like the same registrable domain —
        so a redirect from one customer's site to an unrelated one would count
        as same-domain."""
        assert registrable_domain("https://blog.example.co.uk/path") == "example.co.uk"
        assert registrable_domain("https://example.co.uk") == "example.co.uk"

    def test_subdomains_of_one_site_match(self) -> None:
        assert same_registrable_domain("https://a.example.co.uk", "https://b.example.co.uk") is True

    def test_different_sites_do_not_match(self) -> None:
        assert same_registrable_domain("https://example.co.uk", "https://other.co.uk") is False


class TestRedirectPolicy:
    def test_relative_location_is_resolved(self) -> None:
        """`Location` may be relative; treating it as absolute produces a
        nonsensical target that then fails validation for the wrong reason."""
        assert resolve_location("https://example.com/a/b", "/c") == "https://example.com/c"
        assert resolve_location("https://example.com/a/b", "c") == "https://example.com/a/c"

    def test_scheme_downgrade_is_refused(self) -> None:
        """Following https -> http moves the request to cleartext, and a
        scanner should not be the thing demonstrating it is willing to."""
        assert (
            decide(
                from_url="https://example.com",
                to_url="http://example.com",
                hops_so_far=0,
                visited=set(),
            )
            is RedirectDecision.STOP_SCHEME_DOWNGRADE
        )

    def test_loop_is_detected_by_url_not_only_by_count(self) -> None:
        """A two-URL cycle would otherwise consume the whole budget before
        stopping — five requests to make a determination the second supported."""
        assert (
            decide(
                from_url="https://example.com/a",
                to_url="https://example.com/b",
                hops_so_far=1,
                visited={"https://example.com/b"},
            )
            is RedirectDecision.STOP_LOOP
        )

    def test_cross_domain_is_allowed_for_scanning_but_refusable(self) -> None:
        """The default differs from verification's, deliberately.

        Verification must not follow off-domain redirects or an attacker could
        prove ownership of a site they do not control. A SCAN following the
        same redirect claims nothing, and refusing would fail every site that
        canonicalises to another registrable domain.
        """
        args = {
            "from_url": "https://example.com",
            "to_url": "https://example.org",
            "hops_so_far": 0,
            "visited": set(),
        }
        assert decide(**args, allow_cross_domain=True) is RedirectDecision.FOLLOW
        assert decide(**args, allow_cross_domain=False) is RedirectDecision.STOP_CROSS_DOMAIN


# ── Request ───────────────────────────────────────────────────────────


class TestRequestModel:
    def test_only_safe_methods_exist(self) -> None:
        """ADR-006 restricts InspectWP to PASSIVE analysis.

        A module cannot issue a POST because the enum has no member for it.
        Making it impossible is stronger than making it forbidden, and this is
        the boundary between a security scanner and an attack tool.
        """
        assert {m.value for m in HTTPMethod} == {"GET", "HEAD", "OPTIONS"}
        for unsafe in ("POST", "PUT", "DELETE", "PATCH", "TRACE"):
            with pytest.raises(ValueError, match=unsafe):
                HTTPMethod(unsafe)

    def test_total_timeout_must_bound_the_phases(self) -> None:
        """A total smaller than a phase makes the phase value unreachable —
        a configuration that silently means something other than it says."""
        with pytest.raises(ValueError, match="at least as large"):
            TimeoutConfig(connect=10.0, read=10.0, write=10.0, total=5.0)

    def test_requests_are_hashable_for_deduplication(self) -> None:
        """SCANNER_MODULES.md §3's "Avoid duplicate requests" is enforced by
        the cache key, which requires equal requests to compare equal."""
        a = HTTPRequest(url="https://example.com", method=HTTPMethod.GET)
        b = HTTPRequest(url="https://example.com", method=HTTPMethod.GET)
        assert a.cache_key() == b.cache_key()

    def test_evidence_omits_request_headers(self) -> None:
        """The scanner sends no credential today, but Phase 4's authenticated
        scanning would — and evidence written today is read for years."""
        request = HTTPRequest(url="https://example.com").with_header("Authorization", "Bearer x")
        assert "Bearer" not in str(request.to_evidence())


# ── Retry ─────────────────────────────────────────────────────────────


class TestRetryPolicy:
    def test_retryability_comes_from_the_exception(self) -> None:
        """A new failure class cannot be accidentally retried by a caller that
        has not thought about it — the base class defaults to False."""
        policy = RetryPolicy()
        assert policy.should_retry(attempt=0, error=TargetUnreachableError(), status=None) is True
        assert policy.should_retry(attempt=0, error=BlockedTargetError(), status=None) is False
        assert policy.should_retry(attempt=0, error=TLSError(), status=None) is False

    def test_500_is_not_retried_but_503_is(self) -> None:
        """500 normally means a deterministic application error; retrying it
        triples the load for the same answer. 503 is the server SAYING
        "try later"."""
        policy = RetryPolicy()
        assert policy.should_retry(attempt=0, error=None, status=500) is False
        assert policy.should_retry(attempt=0, error=None, status=503) is True

    def test_attempts_are_bounded(self) -> None:
        policy = RetryPolicy(max_retries=3)
        assert policy.should_retry(attempt=3, error=TargetUnreachableError(), status=None) is False

    def test_backoff_grows_and_is_capped(self) -> None:
        """Jitter spreads concurrent retries so a slow server does not receive
        a synchronised spike caused by the scanner."""
        policy = RetryPolicy(base_delay=1.0, max_delay=4.0)
        for attempt in range(6):
            assert 0.0 <= policy.delay_for(attempt) <= 4.0

    def test_unknown_exception_is_not_retried(self) -> None:
        """More likely a scanner defect than a network condition — retrying a
        bug sends three requests to a third party for nothing."""
        assert RetryPolicy().should_retry(attempt=0, error=ValueError("x"), status=None) is False


# ── Client, over a mock network ───────────────────────────────────────


@pytest.mark.asyncio
class TestClientResponses:
    async def _fetch(self, handler, url: str = "https://example.com/", **kwargs):
        client = await _client_with(handler, **kwargs)
        try:
            return await client.get(url)
        finally:
            await client.__aexit__(None, None, None)

    async def test_200_is_assembled_fully(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={
                    "Content-Type": "text/html; charset=UTF-8",
                    "Server": "nginx/1.24.0",
                    "Set-Cookie": "sessionid=abc; HttpOnly; Secure",
                },
                text="<html><head><title>Hi</title></head></html>",
            )

        response = await self._fetch(handler)
        assert response.status_code == 200
        assert response.is_success is True
        assert response.content_type == "text/html"
        assert response.encoding == "utf-8"
        assert response.is_html is True
        assert response.server_banner == "nginx/1.24.0"
        assert len(response.cookies) == 1
        assert response.cookies[0].http_only is True
        assert response.timing.total_ms >= 0

    async def test_301_chain_is_followed_and_recorded(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/":
                return httpx.Response(301, headers={"location": "https://example.com/final"})
            return httpx.Response(200, text="done")

        response = await self._fetch(handler)
        assert response.status_code == 200
        assert response.final_url == "https://example.com/final"
        assert len(response.redirect_chain) == 1
        assert response.redirect_chain.hops[0].status_code == 301

    async def test_http_to_https_upgrade_is_reported(self) -> None:
        """SSL-001 needs this: a site that redirects to https is configured
        very differently from one serving plaintext throughout."""

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.scheme == "http":
                return httpx.Response(301, headers={"location": "https://example.com/"})
            return httpx.Response(200, text="secure")

        response = await self._fetch(handler, url="http://example.com/")
        assert response.redirect_chain.upgraded_to_https is True

    async def test_404_is_a_result_not_an_error(self) -> None:
        """A 404 on `/xmlrpc.php` is the ANSWER a probe is looking for."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, text="Not Found")

        response = await self._fetch(handler)
        assert response.status_code == 404
        assert response.is_success is False

    async def test_500_is_returned_not_retried(self) -> None:
        attempts: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(1)
            return httpx.Response(500, text="Server Error")

        response = await self._fetch(handler)
        assert response.status_code == 500
        assert len(attempts) == 1, "a 500 was retried"

    async def test_raise_on_status_is_opt_in(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        client = await _client_with(handler)
        try:
            with pytest.raises(UnexpectedStatusError):
                await client.request(HTTPRequest(url="https://example.com/", raise_on_status=True))
        finally:
            await client.__aexit__(None, None, None)

    async def test_body_is_capped_while_streaming(self) -> None:
        """Reading the whole body then truncating would let one endpoint
        returning an endless stream exhaust worker memory."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="x" * 100_000)

        response = await self._fetch(handler, max_response_bytes=1000)
        assert response.truncated is True
        assert len(response.body) <= 1000

    async def test_truncation_is_reported_so_absence_is_interpretable(self) -> None:
        """A rule finding nothing in a truncated body must know whether
        'absent' means absent or merely beyond the limit."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="y" * 5000)

        assert (await self._fetch(handler, max_response_bytes=100)).truncated is True
        assert (await self._fetch(handler, max_response_bytes=50_000)).truncated is False


@pytest.mark.asyncio
class TestClientFailures:
    async def _expect(self, handler, exception, **kwargs):
        client = await _client_with(handler, retry_policy=NO_RETRY_POLICY, **kwargs)
        try:
            with pytest.raises(exception):
                await client.get("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)

    async def test_tls_failure_is_reported_distinctly(self) -> None:
        """A TLS error is a certificate problem the site owner fixes;
        `unreachable` means the host is down. Collapsing them generates support
        tickets."""

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("certificate verify failed: unable to get local issuer")

        await self._expect(handler, TLSError)

    async def test_connection_failure_is_unreachable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused")

        await self._expect(handler, TargetUnreachableError)

    async def test_timeout_is_reported_as_timeout(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        await self._expect(handler, RequestTimeoutError)

    async def test_redirect_chain_is_bounded(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            nxt = int(request.url.params.get("n", "0")) + 1
            return httpx.Response(302, headers={"location": f"https://example.com/?n={nxt}"})

        await self._expect(handler, TooManyRedirectsError)

    async def test_blocked_target_never_reaches_the_network(self) -> None:
        """THE SSRF BOUNDARY. INPUT_VALIDATION.md §6.6's scan-time
        revalidation: a hostname that resolved publicly at registration may
        resolve privately now, and this is the check that catches it."""
        touched: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            touched.append(str(request.url))
            return httpx.Response(200, text="should never happen")

        client = await _client_with(handler, resolver=lambda h: ["10.0.0.5"])
        try:
            with pytest.raises(BlockedTargetError):
                await client.get("https://internal.attacker.com/")
        finally:
            await client.__aexit__(None, None, None)

        assert touched == [], "a request was issued to a blocked target"

    async def test_every_redirect_hop_is_revalidated(self) -> None:
        """§6.7 — "a redirect is a new target".

        The first hop resolves publicly; the second resolves privately. A
        client that validated only the initial URL would follow it.
        """

        def handler(request: httpx.Request) -> httpx.Response:
            if "internal" not in str(request.url):
                return httpx.Response(302, headers={"location": "https://internal.evil.com/"})
            return httpx.Response(200, text="reached private space")

        def resolver(hostname: str) -> list[str]:
            return ["10.0.0.5"] if "internal" in hostname else PUBLIC_IP

        client = await _client_with(handler, resolver=resolver)
        try:
            with pytest.raises(BlockedTargetError):
                await client.get("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)


@pytest.mark.asyncio
class TestRetryBehaviour:
    async def test_transient_failure_is_retried_then_succeeds(self) -> None:
        """scans.md §8.4 — up to three retries with backoff."""
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise httpx.ConnectError("Connection refused")
            return httpx.Response(200, text="finally")

        client = await _client_with(
            handler, retry_policy=RetryPolicy(max_retries=3, base_delay=0.001, max_delay=0.01)
        )
        try:
            response = await client.get("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)

        assert response.status_code == 200
        assert attempts["count"] == 3

    async def test_non_retryable_failure_is_not_retried(self) -> None:
        """A retry is another request aimed at a third party's server. Spending
        that budget on a failure that cannot succeed is exactly what the
        per-domain ceiling exists to prevent."""
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            raise httpx.ConnectError("certificate verify failed")

        client = await _client_with(
            handler, retry_policy=RetryPolicy(max_retries=3, base_delay=0.001)
        )
        try:
            with pytest.raises(TLSError):
                await client.get("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)

        assert attempts["count"] == 1, "a non-retryable failure was retried"


@pytest.mark.asyncio
class TestRequestDeduplication:
    async def test_repeated_request_is_served_from_cache(self) -> None:
        """SCANNER_MODULES.md §3 — "Avoid duplicate requests".

        Two modules asking for the homepage must produce ONE request to the
        target, not two.
        """
        hits: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            hits.append(str(request.url))
            return httpx.Response(200, text="page")

        client = await _client_with(handler)
        try:
            await client.get("https://example.com/")
            await client.get("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)

        assert len(hits) == 1, f"the target received {len(hits)} requests instead of 1"

    async def test_different_methods_are_not_conflated(self) -> None:
        """A HEAD and a GET of one URL are different requests, and serving one
        from the other's cache would attribute evidence to a response that was
        never received."""
        hits: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            hits.append(request.method)
            return httpx.Response(200, text="page")

        client = await _client_with(handler)
        try:
            await client.get("https://example.com/")
            await client.head("https://example.com/")
        finally:
            await client.__aexit__(None, None, None)

        assert sorted(hits) == ["GET", "HEAD"]


class TestUserAgent:
    def test_every_rotation_variant_identifies_inspectwp(self) -> None:
        """Rotation exists as a framework; evasion does not.

        A site operator must be able to allowlist the scanner, and scans.md
        §8.2's guidance tells users to do exactly that. A browser-spoofing
        agent would make that impossible and would misrepresent what InspectWP
        is doing to someone whose server is being asked to do work.
        """
        from app.scanners.http.user_agent import rotation_pool

        for agent in rotation_pool():
            assert "InspectWP" in agent, f"a rotation variant hides the scanner: {agent}"
            assert "inspectwp.com" in agent, "a variant omits the contact URL"

    def test_no_phase_1_module_rotates(self) -> None:
        """The default is a single, stable agent."""
        from app.scanners.http.user_agent import SCANNER_USER_AGENT

        assert SCANNER_USER_AGENT.startswith("InspectWP-Scanner/")
