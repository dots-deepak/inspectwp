"""Server configuration rule pack tests — Step 18.

WHAT THESE PROTECT
    SCANNER_CATALOG.md §13's four required kinds for all thirteen rules, plus the
    Step 18 brief's "Different Web Servers" case, and four properties that matter
    more than any individual rule:

      1. A PROBE THAT DID NOT HAPPEN IS A SKIP, NEVER A PASS. An `Allow` header
         nobody requested is not a server that allows nothing. This is the pack's
         most dangerous failure mode because it is silent in the permissive
         direction.
      2. NO PATH IS EVER GUESSED. `derive_directories` returns only paths the site
         referenced, and `test_no_directory_is_ever_guessed` asserts it.
      3. A CDN IS ANNOTATED, NOT SUPPRESSED. Nine of the brief's fifteen checks can
         be produced by an edge, and the pack says so without deciding the origin is
         fine.
      4. ONE MISCONFIGURATION PRODUCES ONE FINDING. The `Server` header, `TRACE`, and
         error output each have exactly one owning rule.

    The default-page rules carry the pack's highest false-positive risk: a naive
    signature fires on any page that mentions nginx, and this suite tests that
    directly.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.models.enums import Confidence, RuleCategory, RuleStatus, Severity
from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact
from app.scanners.collectors.error_page import SoftErrorBaseline
from app.scanners.collectors.server import (
    MAX_DIRECTORY_PROBES,
    ServerProbe,
    derive_directories,
    looks_like_directory_index,
    opposite_scheme_url,
)
from app.scanners.http.headers import Headers
from app.scanners.http.redirects import Redirect, RedirectChain, RedirectDecision
from app.scanners.http.request import HTTPMethod, HTTPRequest
from app.scanners.http.response import HTTPResponse
from app.scanners.rule_engine import RuleContext, RuleOutcome, RuleResult
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rules.server import (
    DefaultApachePage,
    DefaultErrorPage,
    DefaultIISPage,
    DefaultNginxPage,
    DirectoryBrowsingEnabled,
    ImproperCacheControl,
    ImproperMimeConfiguration,
    ImproperRedirectConfiguration,
    MissingHTTPSRedirect,
    MixedSchemeAvailability,
    OptionsMethodExposure,
    TraceMethodEnabled,
    WeakCompressionConfiguration,
)
from scripts.seed_data.knowledge_base import KNOWLEDGE_BASE_ARTICLES
from scripts.seed_data.security_checks import SECURITY_CHECKS
from tests.helpers import executable_source

BASE = "https://example.com/"
PLAIN = "http://example.com/"

_HTML = "<!doctype html><html><head><title>Acme</title></head><body>hello</body></html>"

#: A response that discloses nothing. Every rule must pass against it.
CLEAN_HEADERS = {
    "Content-Type": "text/html; charset=UTF-8",
    "Cache-Control": "private, no-cache",
    "X-Content-Type-Options": "nosniff",
}

ALL_RULES: tuple[type[BaseRule], ...] = (
    TraceMethodEnabled,
    OptionsMethodExposure,
    DirectoryBrowsingEnabled,
    DefaultApachePage,
    DefaultNginxPage,
    DefaultIISPage,
    DefaultErrorPage,
    MissingHTTPSRedirect,
    MixedSchemeAvailability,
    ImproperRedirectConfiguration,
    ImproperCacheControl,
    WeakCompressionConfiguration,
    ImproperMimeConfiguration,
)

#: Rules that need the `ServerProbe` and must SKIP without it.
PROBE_RULES: tuple[type[BaseRule], ...] = (
    TraceMethodEnabled,
    OptionsMethodExposure,
    DirectoryBrowsingEnabled,
    MissingHTTPSRedirect,
    MixedSchemeAvailability,
)


# ══════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════


def response(
    headers: dict[str, str] | None = None,
    *,
    body: str = _HTML,
    status: int = 200,
    url: str = BASE,
    chain: RedirectChain | None = None,
) -> HTTPResponse:
    return HTTPResponse(
        request=HTTPRequest(method=HTTPMethod.GET, url=url),
        status_code=status,
        headers=Headers(headers or {}),
        body=body,
        final_url=url,
        redirect_chain=chain or RedirectChain(),
    )


def probe(
    *,
    allow: str | None = None,
    options_headers: dict[str, str] | None = None,
    options_status: int = 200,
    opposite: HTTPResponse | None = None,
    opposite_url: str | None = PLAIN,
    directories: dict[str, str] | None = None,
    unprobed_directories: bool = False,
    robots: str | None = None,
    no_options: bool = False,
) -> ServerProbe:
    """A `ServerProbe` with only the parts a test needs."""
    options_response = None
    if not no_options:
        headers = dict(options_headers or {})
        if allow is not None:
            headers["Allow"] = allow
        options_response = response(headers, body="", status=options_status, url=BASE)

    artifacts = ArtifactSet()
    for path, body in (directories or {}).items():
        artifacts.add(
            FetchedArtifact(
                path=path,
                url=BASE.rstrip("/") + path,
                status_code=200,
                content_type="text/html",
                content_length=len(body),
                body_snippet=body,
                confirmed=looks_like_directory_index(body),
            )
        )
    if unprobed_directories:
        artifacts.add(
            FetchedArtifact(path="/assets/", url=BASE + "assets/", skip_reason="budget_exhausted")
        )

    return ServerProbe(
        options_response=options_response,
        opposite_scheme_url=opposite_url,
        opposite_response=opposite,
        robots_txt=robots,
        directories=artifacts,
    )


def ctx(
    headers: dict[str, str] | None = None,
    *,
    body: str = _HTML,
    url: str = BASE,
    chain: RedirectChain | None = None,
    server_probe: ServerProbe | None = None,
    error_body: str | None = None,
    error_status: int = 404,
) -> RuleContext:
    baseline = SoftErrorBaseline()
    if error_body is not None:
        baseline = SoftErrorBaseline(
            available=True,
            status_code=error_status,
            body_length=len(error_body),
            body_fingerprint="fp",
            response=response(body=error_body, status=error_status, url=f"{url}missing"),
        )

    return RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=url,
        normalized_domain="example.com",
        response=response(headers, body=body, url=url, chain=chain),
        error_baseline=baseline,
        server_probe=server_probe if server_probe is not None else probe(),
    )


async def run(rule: BaseRule, context: RuleContext) -> RuleResult:
    return await rule.execute(context)


def assert_failed(result: RuleResult, *, detail_code: str | None = None) -> None:
    assert result.outcome is RuleOutcome.FAILED, f"expected FAILED, got {result.outcome}"
    assert result.evidence, "a failing rule must produce evidence (§15)"
    if detail_code is not None:
        assert result.detail_code == detail_code


def assert_passed(result: RuleResult) -> None:
    assert result.outcome is RuleOutcome.PASSED, (
        f"expected PASSED, got {result.outcome} ({result.detail_code})"
    )


def hop(from_url: str, to_url: str, status: int = 301, decision=RedirectDecision.FOLLOW):
    return Redirect(from_url=from_url, to_url=to_url, status_code=status, decision=decision)


# ══════════════════════════════════════════════════════════════════════
# The baseline
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_well_configured_server_produces_no_finding(rule_class: type[BaseRule]) -> None:
    """THE MOST IMPORTANT TEST IN THE FILE.

    Thirteen rules against a correctly configured server: read-only methods, a
    custom error page, HTTPS enforced, no default page, correct types. Any rule that
    fires here is a false positive reaching every well-configured customer.
    """
    context = ctx(
        CLEAN_HEADERS,
        error_body="<html><body><h1>Sorry, page not found</h1></body></html>",
        server_probe=probe(
            allow="GET, HEAD, POST, OPTIONS",
            opposite=response({}, status=301, url=BASE, chain=RedirectChain([hop(PLAIN, BASE)])),
            directories={"/assets/": "<html><body>nothing here</body></html>"},
        ),
    )

    assert_passed(await run(rule_class(), context))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", PROBE_RULES, ids=lambda r: r.rule_id)
async def test_probe_rules_skip_when_nothing_was_probed(rule_class: type[BaseRule]) -> None:
    """A PROBE THAT DID NOT HAPPEN IS A SKIP, NEVER A PASS.

    The pack's most dangerous failure mode: an `Allow` header nobody requested is not
    a server that allows nothing, and a pass here would say "we checked and it is
    fine" when nothing was checked.
    """
    context = RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=BASE,
        normalized_domain="example.com",
        response=response(CLEAN_HEADERS),
        server_probe=None,
    )

    result = await run(rule_class(), context)

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_applicable"


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_errors_on_malformed_input(rule_class: type[BaseRule]) -> None:
    """Headers and bodies are attacker-controlled. A rule that raised would become an
    ERROR result, silently disabling the check for that site."""
    malformed = {
        "Allow": ",,,",
        "Cache-Control": "=,;",
        "Content-Type": "\x00",
        "Content-Encoding": "",
        "Set-Cookie": "=novalue",
    }
    context = ctx(
        malformed,
        body="<<<>>>",
        error_body="\x00\x01",
        server_probe=probe(
            allow="\x00",
            opposite=response({}, body="", status=999, url=PLAIN),
            directories={"/x/": "\x00"},
        ),
    )

    result = await run(rule_class(), context)

    assert result.outcome is not RuleOutcome.ERROR, result.error


# ══════════════════════════════════════════════════════════════════════
# SRV-002 — TRACE
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv002_reports_trace() -> None:
    result = await run(
        TraceMethodEnabled(), ctx(server_probe=probe(allow="GET, HEAD, POST, TRACE, OPTIONS"))
    )

    assert_failed(result, detail_code="trace_method_advertised")
    assert result.severity is Severity.HIGH
    assert result.cvss_score == 5.3
    assert result.knowledge_base_id == "KB-SRV-002"


@pytest.mark.asyncio
async def test_srv002_reports_track() -> None:
    result = await run(TraceMethodEnabled(), ctx(server_probe=probe(allow="GET, TRACK")))

    assert_failed(result, detail_code="trace_method_advertised")


@pytest.mark.asyncio
async def test_srv002_escalates_debug_to_critical() -> None:
    """Attaching a debugger to a production process is code execution, not a
    disclosure."""
    result = await run(TraceMethodEnabled(), ctx(server_probe=probe(allow="GET, DEBUG")))

    assert_failed(result, detail_code="debug_method_advertised")
    assert result.severity is Severity.CRITICAL
    assert result.cvss_score == 8.6


@pytest.mark.asyncio
async def test_srv002_read_only_allow_passes() -> None:
    assert_passed(
        await run(TraceMethodEnabled(), ctx(server_probe=probe(allow="GET, HEAD, POST, OPTIONS")))
    )


@pytest.mark.asyncio
async def test_srv002_does_not_match_a_substring() -> None:
    """The header is split on commas, so a hypothetical `X-TRACE` does not fire."""
    assert_passed(
        await run(TraceMethodEnabled(), ctx(server_probe=probe(allow="GET, X-TRACE-ROUTE")))
    )


@pytest.mark.asyncio
async def test_srv002_annotates_an_edge() -> None:
    """A CDN commonly answers OPTIONS itself and may advertise a different set."""
    result = await run(
        TraceMethodEnabled(),
        ctx({"CF-Ray": "abc123", **CLEAN_HEADERS}, server_probe=probe(allow="GET, TRACE")),
    )

    assert_failed(result)
    assert any("Cloudflare" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv002_missing_allow_header_passes() -> None:
    """OPTIONS was probed and the server sent no `Allow`. That is a different state
    from not probing, and it is not a finding."""
    assert_passed(await run(TraceMethodEnabled(), ctx(server_probe=probe(allow=None))))


# ══════════════════════════════════════════════════════════════════════
# SRV-003 — OPTIONS exposure
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv003_reports_write_methods() -> None:
    result = await run(
        OptionsMethodExposure(), ctx(server_probe=probe(allow="GET, HEAD, PUT, DELETE"))
    )

    assert_failed(result, detail_code="write_methods_advertised")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_srv003_reports_webdav() -> None:
    result = await run(
        OptionsMethodExposure(),
        ctx(server_probe=probe(allow="GET, OPTIONS", options_headers={"DAV": "1,2"})),
    )

    assert_failed(result, detail_code="webdav_advertised")


@pytest.mark.asyncio
async def test_srv003_plain_read_only_allow_passes() -> None:
    """FALSE POSITIVE PREVENTION, AND THE WHOLE RULE.

    `OPTIONS` is documented HTTP and CORS preflight requires it. Firing on every
    `OPTIONS` response would fire on every well-configured site.
    """
    assert_passed(
        await run(
            OptionsMethodExposure(), ctx(server_probe=probe(allow="GET, HEAD, POST, OPTIONS"))
        )
    )


@pytest.mark.asyncio
async def test_srv003_does_not_report_trace() -> None:
    """SRV-002 owns TRACE at High. One `Allow` header must not produce two findings
    at different severities."""
    assert_passed(await run(OptionsMethodExposure(), ctx(server_probe=probe(allow="GET, TRACE"))))


@pytest.mark.asyncio
async def test_srv003_a_405_for_options_passes() -> None:
    """The server declining to answer is the conservative configuration."""
    assert_passed(
        await run(
            OptionsMethodExposure(),
            ctx(server_probe=probe(allow="GET, PUT", options_status=405)),
        )
    )


# ══════════════════════════════════════════════════════════════════════
# SRV-004 — Directory browsing
# ══════════════════════════════════════════════════════════════════════

APACHE_INDEX = (
    "<html><head><title>Index of /wp-content/uploads</title></head>"
    "<body><h1>Index of /wp-content/uploads</h1><pre>"
    '<a href="?C=N;O=A">Name</a> ... <a href="draft.pdf">draft.pdf</a></pre></body></html>'
)
NGINX_INDEX = "<html><head><title>Index of /assets/</title></head><body><h1>Index of /assets/</h1>"
IIS_INDEX = "<html><head><title>example.com - /files/</title></head><body>[To Parent Directory]"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("label", "body"),
    [("apache", APACHE_INDEX), ("nginx", NGINX_INDEX), ("iis", IIS_INDEX)],
)
async def test_srv004_detects_each_server_autoindex(label: str, body: str) -> None:
    """DIFFERENT WEB SERVERS — the Step 18 brief asks for this explicitly."""
    result = await run(
        DirectoryBrowsingEnabled(), ctx(server_probe=probe(directories={"/d/": body}))
    )

    assert_failed(result, detail_code="directory_index_returned")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_srv004_quotes_the_marker_not_the_listing() -> None:
    """A customer does not need their own file names quoted back to be convinced."""
    result = await run(
        DirectoryBrowsingEnabled(), ctx(server_probe=probe(directories={"/d/": APACHE_INDEX}))
    )

    raws = " ".join(item.raw or "" for item in result.evidence)
    assert "Index of" in raws
    assert "draft.pdf" not in raws


@pytest.mark.asyncio
async def test_srv004_a_real_page_passes() -> None:
    """A directory with an index document is correctly configured."""
    assert_passed(
        await run(
            DirectoryBrowsingEnabled(),
            ctx(server_probe=probe(directories={"/d/": "<html><body>Our team</body></html>"})),
        )
    )


@pytest.mark.asyncio
async def test_srv004_a_page_mentioning_index_of_passes() -> None:
    """FALSE POSITIVE PREVENTION: "Index of" appears in article titles.

    The signature is anchored to `<title>Index of /`, which an autoindex produces
    and very little else does.
    """
    article = (
        "<html><head><title>An Index of Terms</title></head><body>Index of topics</body></html>"
    )

    assert_passed(
        await run(DirectoryBrowsingEnabled(), ctx(server_probe=probe(directories={"/d/": article})))
    )


@pytest.mark.asyncio
async def test_srv004_skips_when_no_directory_was_probed() -> None:
    """ "We found nothing to check" is not "nothing is indexable"."""
    result = await run(
        DirectoryBrowsingEnabled(), ctx(server_probe=probe(unprobed_directories=True))
    )

    assert result.outcome is RuleOutcome.SKIPPED


@pytest.mark.asyncio
async def test_srv004_states_how_the_directory_was_found() -> None:
    """Answers the first question a customer asks: how did you know that path
    existed?"""
    result = await run(
        DirectoryBrowsingEnabled(), ctx(server_probe=probe(directories={"/d/": NGINX_INDEX}))
    )

    assert any("no path was guessed" in (item.observed or "") for item in result.evidence)


# ══════════════════════════════════════════════════════════════════════
# SRV-005 / 006 / 007 — default pages, per server
# ══════════════════════════════════════════════════════════════════════

APACHE_DEFAULT_PAGE = (
    "<html><head><title>Apache2 Ubuntu Default Page: It works</title></head>"
    "<body><h1>It works!</h1><p>This is the default welcome page used to test the "
    "correct operation of the Apache2 server.</p></body></html>"
)
NGINX_DEFAULT_PAGE = (
    "<html><head><title>Welcome to nginx!</title></head><body><h1>Welcome to nginx!</h1>"
    "<p>If you see this page, the nginx web server is successfully installed and "
    "working. Further configuration is required.</p></body></html>"
)
IIS_DEFAULT_PAGE = (
    "<html><head><title>IIS Windows Server</title></head><body>"
    '<img src="iisstart.png" alt="IIS"></body></html>'
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("rule_class", "body"),
    [
        (DefaultApachePage, APACHE_DEFAULT_PAGE),
        (DefaultNginxPage, NGINX_DEFAULT_PAGE),
        (DefaultIISPage, IIS_DEFAULT_PAGE),
    ],
    ids=["apache", "nginx", "iis"],
)
async def test_default_page_detected(rule_class: type[BaseRule], body: str) -> None:
    """DIFFERENT WEB SERVERS — one default page each."""
    result = await run(rule_class(), ctx(CLEAN_HEADERS, body=body))

    assert_failed(result, detail_code="default_document_served")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rule_class", [DefaultApachePage, DefaultNginxPage, DefaultIISPage], ids=lambda r: r.rule_id
)
async def test_a_page_about_the_server_is_not_a_default_page(rule_class: type[BaseRule]) -> None:
    """FALSE POSITIVE PREVENTION, AND THE HIGHEST-RISK CASE IN THE PACK.

    A naive signature matches "Welcome to nginx" and fires on a blog post explaining
    nginx configuration. Every signature requires two independent signals or one
    unambiguous marker.
    """
    article = (
        "<html><head><title>Configuring nginx and Apache on Ubuntu</title></head><body>"
        "<h1>How to configure nginx</h1><p>Apache and IIS are alternatives. When you "
        "install nginx you will see a welcome page.</p></body></html>"
    )

    assert_passed(await run(rule_class(), ctx(CLEAN_HEADERS, body=article)))


@pytest.mark.asyncio
async def test_default_page_rules_do_not_key_on_the_server_header() -> None:
    """A site correctly served by nginx sends `Server: nginx` on every response.

    Keying on it would fire on a large share of the web, and INF-001 already reports
    the banner.
    """
    assert_passed(await run(DefaultNginxPage(), ctx({"Server": "nginx/1.24.0", **CLEAN_HEADERS})))


@pytest.mark.asyncio
async def test_default_nginx_page_names_the_likely_cause() -> None:
    """Points at the fix: no matching server_name block."""
    result = await run(DefaultNginxPage(), ctx(CLEAN_HEADERS, body=NGINX_DEFAULT_PAGE))

    assert any("server_name" in (item.observed or "") for item in result.evidence)


# ══════════════════════════════════════════════════════════════════════
# SRV-008 — default error pages
# ══════════════════════════════════════════════════════════════════════

APACHE_404 = (
    "<html><head><title>404 Not Found</title></head><body><h1>Not Found</h1>"
    "<p>The requested URL was not found on this server.</p><hr>"
    "<address>Apache/2.4.41 (Ubuntu) Server at example.com Port 443</address></body></html>"
)
NGINX_404 = (
    "<html><head><title>404 Not Found</title></head><body><center><h1>404 Not Found</h1>"
    "</center><hr><center>nginx/1.24.0</center></body></html>"
)
CUSTOM_404 = (
    "<html><head><title>Oops</title></head><body><h1>We could not find that</h1></body></html>"
)
CLOUDFLARE_404 = (
    "<html><head><title>Error 1016</title></head><body><h1>Origin DNS error</h1>"
    "<p>Cloudflare Ray ID: abc</p></body></html>"
)


@pytest.mark.asyncio
async def test_srv008_apache_default_404_with_version_is_medium() -> None:
    """`ServerTokens Prod` does not remove the version from every distribution's
    error document."""
    result = await run(DefaultErrorPage(), ctx(CLEAN_HEADERS, error_body=APACHE_404))

    assert_failed(result, detail_code="default_error_page_with_version")
    assert result.severity is Severity.MEDIUM
    assert any("2.4.41" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv008_nginx_default_404_is_reported() -> None:
    result = await run(DefaultErrorPage(), ctx(CLEAN_HEADERS, error_body=NGINX_404))

    assert_failed(result)
    assert any("nginx" in (item.subject or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv008_custom_error_page_passes() -> None:
    assert_passed(await run(DefaultErrorPage(), ctx(CLEAN_HEADERS, error_body=CUSTOM_404)))


@pytest.mark.asyncio
async def test_srv008_cdn_error_page_passes() -> None:
    """FALSE POSITIVE PREVENTION: a Cloudflare error page is not a stock origin page."""
    assert_passed(await run(DefaultErrorPage(), ctx(CLEAN_HEADERS, error_body=CLOUDFLARE_404)))


@pytest.mark.asyncio
async def test_srv008_defers_to_inf008_on_diagnostic_output() -> None:
    """A debug page must produce ONE finding. INF-008 owns diagnostic output."""
    php = (
        "<br /><b>Warning</b>:  mysqli_connect(): failed in "
        "<b>/var/www/site/db.php</b> on line 5<hr><center>nginx</center>"
    )

    assert_passed(await run(DefaultErrorPage(), ctx(CLEAN_HEADERS, error_body=php)))


@pytest.mark.asyncio
async def test_srv008_skips_without_an_error_probe() -> None:
    result = await run(DefaultErrorPage(), ctx(CLEAN_HEADERS))

    assert result.outcome is RuleOutcome.SKIPPED


# ══════════════════════════════════════════════════════════════════════
# SRV-009 / SRV-010 — schemes
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv009_reports_plaintext_serving_content() -> None:
    result = await run(
        MissingHTTPSRedirect(),
        ctx(server_probe=probe(opposite=response({}, body=_HTML, url=PLAIN))),
    )

    assert_failed(result, detail_code="plaintext_serves_content")
    assert result.severity is Severity.MEDIUM
    assert result.cvss_score == 5.9


@pytest.mark.asyncio
async def test_srv009_escalates_when_plaintext_sets_a_cookie() -> None:
    """A cookie issued over plaintext turns a positioning problem into session theft."""
    result = await run(
        MissingHTTPSRedirect(),
        ctx(
            server_probe=probe(
                opposite=response({"Set-Cookie": "PHPSESSID=abc; path=/"}, url=PLAIN)
            )
        ),
    )

    assert_failed(result, detail_code="plaintext_serves_content_and_sets_cookie")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_srv009_a_redirect_to_https_passes() -> None:
    """FALSE POSITIVE PREVENTION, AND THE CONTROL THAT MATTERS.

    The client follows the redirect, so the final status is 200 either way. Reading
    only the status would report every correctly configured site.
    """
    redirected = response({}, url=BASE, chain=RedirectChain([hop(PLAIN, BASE)]))

    assert_passed(await run(MissingHTTPSRedirect(), ctx(server_probe=probe(opposite=redirected))))


@pytest.mark.asyncio
async def test_srv009_a_redirect_to_a_different_https_host_passes() -> None:
    """A canonical redirect to `www` over HTTPS is enforcing HTTPS."""
    redirected = response(
        {},
        url="https://www.example.com/",
        chain=RedirectChain([hop(PLAIN, "https://www.example.com/")]),
    )

    assert_passed(await run(MissingHTTPSRedirect(), ctx(server_probe=probe(opposite=redirected))))


@pytest.mark.asyncio
async def test_srv009_a_refused_plaintext_connection_passes() -> None:
    """A host refusing port 80 entirely is the strongest configuration."""
    assert_passed(await run(MissingHTTPSRedirect(), ctx(server_probe=probe(opposite=None))))


@pytest.mark.asyncio
async def test_srv009_skips_on_a_plaintext_target() -> None:
    """No HTTPS at all is SSL-001's finding, documented at Critical."""
    result = await run(
        MissingHTTPSRedirect(),
        ctx(url=PLAIN, server_probe=probe(opposite=response({}, url=BASE), opposite_url=BASE)),
    )

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_https"


@pytest.mark.asyncio
async def test_srv010_reports_a_parallel_copy() -> None:
    """The same document served over both schemes."""
    result = await run(
        MixedSchemeAvailability(),
        ctx(CLEAN_HEADERS, server_probe=probe(opposite=response({}, body=_HTML, url=PLAIN))),
    )

    assert_failed(result)
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_srv010_lists_the_headers_plaintext_lacks() -> None:
    """THE MOST USEFUL ITEM IN THE FINDING — it turns "two copies" into a concrete
    list of protections a plaintext visitor does not receive."""
    secure = {
        "Content-Type": "text/html",
        "Strict-Transport-Security": "max-age=31536000",
        "Content-Security-Policy": "default-src 'self'",
    }

    result = await run(
        MixedSchemeAvailability(),
        ctx(secure, server_probe=probe(opposite=response({}, body=_HTML, url=PLAIN))),
    )

    assert_failed(result, detail_code="parallel_copy_missing_security_headers")
    observed = " ".join(item.observed or "" for item in result.evidence)
    assert "strict-transport-security" in observed
    assert "content-security-policy" in observed


@pytest.mark.asyncio
async def test_srv010_a_different_page_on_plaintext_passes() -> None:
    """FALSE POSITIVE PREVENTION: a parked page or hosting notice over plaintext is
    not a duplicate of the site."""
    parked = "<html><head><title>Domain parked</title></head><body>Coming soon</body></html>"

    assert_passed(
        await run(
            MixedSchemeAvailability(),
            ctx(CLEAN_HEADERS, server_probe=probe(opposite=response({}, body=parked, url=PLAIN))),
        )
    )


@pytest.mark.asyncio
async def test_srv010_a_redirect_passes() -> None:
    """That is SRV-009's territory, and correct configuration."""
    redirected = response({}, url=BASE, chain=RedirectChain([hop(PLAIN, BASE)]))

    assert_passed(
        await run(
            MixedSchemeAvailability(), ctx(CLEAN_HEADERS, server_probe=probe(opposite=redirected))
        )
    )


# ══════════════════════════════════════════════════════════════════════
# SRV-011 — redirects
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv011_reports_a_scheme_downgrade_at_high() -> None:
    chain = RedirectChain([hop(BASE, PLAIN, 301)])

    result = await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS, chain=chain))

    assert_failed(result, detail_code="scheme_downgrade_in_chain")
    assert result.severity is Severity.HIGH
    assert result.cvss_score == 7.4


@pytest.mark.asyncio
async def test_srv011_reports_a_loop() -> None:
    chain = RedirectChain([hop(BASE, BASE, 301, RedirectDecision.STOP_LOOP)])

    result = await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS, chain=chain))

    assert_failed(result, detail_code="redirect_loop_or_ceiling")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_srv011_reports_a_long_chain_at_low() -> None:
    chain = RedirectChain(
        [
            hop(PLAIN, "http://www.example.com/"),
            hop("http://www.example.com/", "https://www.example.com/"),
            hop("https://www.example.com/", BASE),
        ]
    )

    result = await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS, chain=chain))

    assert_failed(result, detail_code="long_redirect_chain")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_srv011_a_single_redirect_passes() -> None:
    """FALSE POSITIVE PREVENTION: one redirect is normal on most sites."""
    assert_passed(
        await run(
            ImproperRedirectConfiguration(),
            ctx(CLEAN_HEADERS, chain=RedirectChain([hop(PLAIN, BASE)])),
        )
    )


@pytest.mark.asyncio
async def test_srv011_two_redirects_pass() -> None:
    """`http://example.com` -> `https://example.com` -> `https://www.example.com` is a
    correct and widespread configuration."""
    chain = RedirectChain([hop(PLAIN, BASE), hop(BASE, "https://www.example.com/")])

    assert_passed(await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS, chain=chain)))


@pytest.mark.asyncio
async def test_srv011_a_scanner_stop_is_info_and_says_so() -> None:
    """OUR limit, not their defect. Presenting a scanner limit as the customer's
    misconfiguration would be unfalsifiable from their side."""
    chain = RedirectChain(
        [hop(BASE, "https://other.example/", 302, RedirectDecision.STOP_CROSS_DOMAIN)]
    )

    result = await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS, chain=chain))

    assert_failed(result, detail_code="scanner_stopped_cross_domain")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None
    assert any("not necessarily misconfigured" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv011_no_redirect_passes() -> None:
    assert_passed(await run(ImproperRedirectConfiguration(), ctx(CLEAN_HEADERS)))


# ══════════════════════════════════════════════════════════════════════
# SRV-012 — Cache-Control
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv012_reports_public_with_a_cookie() -> None:
    """The combination is the finding; neither header alone is."""
    result = await run(
        ImproperCacheControl(),
        ctx({"Cache-Control": "public, max-age=3600", "Set-Cookie": "PHPSESSID=abc"}),
    )

    assert_failed(result, detail_code="public_cache_with_cookie")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_srv012_public_alone_passes() -> None:
    """FALSE POSITIVE PREVENTION: a static page marked `public` is correct and
    desirable. Flagging it would fire on most well-run sites."""
    assert_passed(
        await run(ImproperCacheControl(), ctx({"Cache-Control": "public, max-age=31536000"}))
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("directive", ["private", "no-store", "no-cache"])
async def test_srv012_protective_directives_prevent_the_medium_finding(directive: str) -> None:
    """A protective directive means a shared cache will not store the response.

    Asserts the MEDIUM case does not fire, rather than a blanket pass. `private` and
    `no-cache` still fall through to the Info case for a session-shaped cookie —
    `no-store` is the only one that fully satisfies the rule — and asserting a pass
    would have meant weakening the Info case to make the test green.
    """
    result = await run(
        ImproperCacheControl(),
        ctx({"Cache-Control": f"public, {directive}", "Set-Cookie": "PHPSESSID=abc"}),
    )

    assert result.detail_code != "public_cache_with_cookie"
    assert result.severity is not Severity.MEDIUM


@pytest.mark.asyncio
async def test_srv012_no_store_with_a_session_cookie_fully_passes() -> None:
    """The one directive that satisfies every case in the rule."""
    assert_passed(
        await run(
            ImproperCacheControl(),
            ctx({"Cache-Control": "no-store", "Set-Cookie": "PHPSESSID=abc"}),
        )
    )


@pytest.mark.asyncio
async def test_srv012_reports_no_directives_at_low() -> None:
    result = await run(ImproperCacheControl(), ctx({"Content-Type": "text/html"}))

    assert_failed(result, detail_code="no_cache_directives")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_srv012_session_page_without_no_store_is_info() -> None:
    """Whether a page is authenticated cannot be observed passively — the scan is
    never logged in — so this is Info on a weak signal."""
    result = await run(
        ImproperCacheControl(),
        ctx({"Cache-Control": "private", "Set-Cookie": "wordpress_logged_in_x=1"}),
    )

    assert_failed(result, detail_code="session_page_without_no_store")
    assert result.severity is Severity.INFO


@pytest.mark.asyncio
async def test_srv012_a_non_session_cookie_does_not_trigger_the_info_case() -> None:
    """An analytics cookie does not make a page authenticated."""
    assert_passed(
        await run(ImproperCacheControl(), ctx({"Cache-Control": "private", "Set-Cookie": "_ga=1"}))
    )


# ══════════════════════════════════════════════════════════════════════
# SRV-013 — compression
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv013_reports_compression_with_a_session_cookie() -> None:
    result = await run(
        WeakCompressionConfiguration(),
        ctx({"Content-Encoding": "gzip", "Set-Cookie": "PHPSESSID=abc", **CLEAN_HEADERS}),
    )

    assert_failed(result, detail_code="compression_with_session_cookie")
    assert result.severity is Severity.LOW
    assert result.confidence is Confidence.MEDIUM


@pytest.mark.asyncio
async def test_srv013_states_what_was_not_checked() -> None:
    """A scanner can observe one of BREACH's four preconditions passively. A finding
    that implied otherwise would assert a vulnerability it cannot see."""
    result = await run(
        WeakCompressionConfiguration(),
        ctx({"Content-Encoding": "br", "Set-Cookie": "sessionid=abc", **CLEAN_HEADERS}),
    )

    assert any("NOT checked" in (item.subject or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv013_compression_alone_passes() -> None:
    """FALSE POSITIVE PREVENTION: compression is correct and on almost every site."""
    assert_passed(
        await run(
            WeakCompressionConfiguration(), ctx({"Content-Encoding": "gzip", **CLEAN_HEADERS})
        )
    )


@pytest.mark.asyncio
async def test_srv013_a_non_session_cookie_passes() -> None:
    assert_passed(
        await run(
            WeakCompressionConfiguration(),
            ctx({"Content-Encoding": "gzip", "Set-Cookie": "_ga=1", **CLEAN_HEADERS}),
        )
    )


@pytest.mark.asyncio
async def test_srv013_large_uncompressed_html_is_info() -> None:
    """Reported because the configuration is observable, at a severity that says it is
    a performance matter."""
    large = "<html><body>" + ("x" * 40_000) + "</body></html>"

    result = await run(
        WeakCompressionConfiguration(),
        ctx({"Content-Type": "text/html; charset=UTF-8"}, body=large),
    )

    assert_failed(result, detail_code="large_response_uncompressed")
    assert result.severity is Severity.INFO


@pytest.mark.asyncio
async def test_srv013_a_small_uncompressed_page_passes() -> None:
    assert_passed(await run(WeakCompressionConfiguration(), ctx({"Content-Type": "text/html"})))


# ══════════════════════════════════════════════════════════════════════
# SRV-014 — MIME types
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_srv014_html_as_text_plain_without_nosniff_is_high() -> None:
    """The combination that matters: the page DEPENDS on sniffing to render, so
    HDR-004's remediation would break it until this is fixed first."""
    result = await run(ImproperMimeConfiguration(), ctx({"Content-Type": "text/plain"}))

    assert_failed(result, detail_code="html_mislabelled_and_sniffable")
    assert result.severity is Severity.HIGH
    assert any("FIRST" in (item.expected or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_srv014_html_as_text_plain_with_nosniff_is_medium() -> None:
    result = await run(
        ImproperMimeConfiguration(),
        ctx({"Content-Type": "text/plain", "X-Content-Type-Options": "nosniff"}),
    )

    assert_failed(result, detail_code="html_mislabelled")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content_type",
    ["text/html; charset=UTF-8", "text/html;charset=utf-8", "application/xhtml+xml"],
)
async def test_srv014_correct_markup_types_pass(content_type: str) -> None:
    """Bare `text/html` is deliberately NOT in this list.

    It is a correct MEDIA TYPE and still trips the Info charset case, which
    `test_srv014_missing_charset_is_info` covers. Including it here would have forced
    a choice between weakening that case and a failing test — and the case is right.
    """
    assert_passed(
        await run(
            ImproperMimeConfiguration(),
            ctx({"Content-Type": content_type, "X-Content-Type-Options": "nosniff"}),
        )
    )


@pytest.mark.asyncio
async def test_srv014_bare_text_html_is_only_the_charset_note() -> None:
    """The media type is right; only the charset parameter is missing."""
    result = await run(
        ImproperMimeConfiguration(),
        ctx({"Content-Type": "text/html", "X-Content-Type-Options": "nosniff"}),
    )

    assert_failed(result, detail_code="charset_not_declared")
    assert result.severity is Severity.INFO


@pytest.mark.asyncio
async def test_srv014_a_fragment_is_not_judged() -> None:
    """FALSE POSITIVE PREVENTION: a template snippet is legitimately served as text."""
    assert_passed(
        await run(
            ImproperMimeConfiguration(),
            ctx({"Content-Type": "text/plain; charset=UTF-8"}, body="<div>a fragment</div>"),
        )
    )


@pytest.mark.asyncio
async def test_srv014_absent_content_type_is_reported() -> None:
    result = await run(ImproperMimeConfiguration(), ctx({}, body="not markup at all"))

    assert_failed(result, detail_code="content_type_absent")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_srv014_missing_charset_is_info() -> None:
    result = await run(
        ImproperMimeConfiguration(),
        ctx({"Content-Type": "text/html", "X-Content-Type-Options": "nosniff"}, body="plain"),
    )

    assert_failed(result, detail_code="charset_not_declared")
    assert result.severity is Severity.INFO


# ══════════════════════════════════════════════════════════════════════
# Path derivation — the reason this pack is not brute force
# ══════════════════════════════════════════════════════════════════════


def test_directories_are_derived_from_the_page() -> None:
    html = (
        '<html><head><link href="/assets/css/site.css" rel="stylesheet"></head>'
        '<body><img src="/wp-content/uploads/2024/03/hero.jpg">'
        '<a href="/about/">About</a></body></html>'
    )

    paths = derive_directories(html, BASE)

    assert "/wp-content/uploads/2024/03/" in paths
    assert "/assets/css/" in paths


def test_deepest_directories_come_first() -> None:
    """A deep asset directory is far likelier to be an unconfigured autoindex than a
    shallow one, because shallow directories are the ones people configure."""
    html = '<img src="/a/b/c/d/deep.jpg"><img src="/x/shallow.jpg">'

    paths = derive_directories(html, BASE)

    assert paths[0] == "/a/b/c/d/"


def test_robots_txt_paths_are_used() -> None:
    """The site naming its own paths explicitly."""
    robots = "User-agent: *\nDisallow: /private/\nDisallow: /tmp/\nAllow: /public/\n"

    paths = derive_directories("", BASE, robots)

    assert "/private/" in paths
    assert "/public/" in paths


def test_no_directory_is_ever_guessed() -> None:
    """THE PACK'S CENTRAL CONSTRAINT.

    Step 17 left INF-004 unimplemented because requesting candidate directory names
    is brute force. Every path here must come from the page or from robots.txt.
    """
    paths = derive_directories("<html><body>nothing referenced</body></html>", BASE)

    assert paths == ()


def test_cross_origin_references_are_ignored() -> None:
    """A CDN's directory is not this site's configuration, and probing it would be
    scanning a third party the customer never registered."""
    html = '<img src="https://cdn.other.example/img/a.jpg"><img src="/local/b.jpg">'

    paths = derive_directories(html, BASE)

    assert paths == ("/local/",)


def test_auth_paths_are_never_probed() -> None:
    """Requesting them puts scanner traffic in a customer's auth logs and can trip a
    login-protection lockout — the scan causing a problem rather than detecting one."""
    html = '<a href="/wp-admin/index.php">Admin</a><a href="/wp-login.php">Login</a>'

    assert derive_directories(html, BASE) == ()


@pytest.mark.parametrize(
    "reference", ["#anchor", "data:image/png;base64,x", "javascript:void(0)", "mailto:a@b.c", "/"]
)
def test_non_path_references_are_ignored(reference: str) -> None:
    assert derive_directories(f'<a href="{reference}">x</a>', BASE) == ()


def test_derivation_is_total() -> None:
    """A parser that raised would become an ERROR result."""
    for html in ("", "   ", "\x00", "<<<>>>", "<img src=", "x" * 50_000):
        assert isinstance(derive_directories(html, BASE), tuple)


def test_opposite_scheme() -> None:
    assert opposite_scheme_url(BASE) == PLAIN
    assert opposite_scheme_url(PLAIN) == BASE
    assert opposite_scheme_url("example.com") is None


def test_probe_list_stays_inside_the_budget() -> None:
    """Six requests: OPTIONS, opposite scheme, robots.txt, three directories."""
    from app.scanners.collectors.budget import MAX_PROBE_REQUESTS_PER_SCAN
    from app.scanners.collectors.known_files import ALL_KNOWN_FILES

    step_17 = 1 + len(ALL_KNOWN_FILES)
    step_18 = 3 + MAX_DIRECTORY_PROBES

    assert step_17 + step_18 <= MAX_PROBE_REQUESTS_PER_SCAN
    assert step_18 == 6


# ══════════════════════════════════════════════════════════════════════
# Catalog parity and structural guarantees
# ══════════════════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def catalog() -> dict[str, dict]:
    return {row["rule_id"]: row for row in SECURITY_CHECKS}


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_catalog_parity(rule_class: type[BaseRule], catalog: dict[str, dict]) -> None:
    row = catalog.get(rule_class.rule_id)
    assert row is not None, f"{rule_class.rule_id} is not in SECURITY_CHECKS"

    assert row["severity"] is rule_class.severity
    assert row["name"] == rule_class.rule_name
    assert row["category"] is rule_class.category
    assert tuple(row["owasp_categories"]) == rule_class.owasp
    assert tuple(row["cwe_ids"]) == rule_class.cwe
    assert row["cvss_base_score"] == rule_class.cvss
    assert row["default_confidence"] is rule_class.confidence
    assert row["status"] is RuleStatus.PRODUCTION


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_every_rule_has_a_published_article(rule_class: type[BaseRule]) -> None:
    by_kb_id = {article["kb_id"]: article for article in KNOWLEDGE_BASE_ARTICLES}

    article = by_kb_id.get(rule_class.knowledge_base_id)
    assert article is not None, f"{rule_class.rule_id} cites missing {rule_class.knowledge_base_id}"
    assert article["rule_id"] == rule_class.rule_id
    assert article["remediation"]
    assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"


def test_srv001_is_not_implemented() -> None:
    """SRV-001 "Server Information Disclosure" IS the `Server` header, which INF-001
    already reports. A second rule would give a customer two findings, two severities
    and two articles for one directive — and the brief's own SRV-010 is the same check
    a third time.

    It stays DRAFT rather than being deleted, because relationships.md §15 keeps rules
    permanently: a historical finding may reference it.
    """
    from app.scanners.rule_engine import registry
    from app.scanners.rules import load_all

    load_all(freeze=False)

    assert "SRV-001" not in registry
    row = next(r for r in SECURITY_CHECKS if r["rule_id"] == "SRV-001")
    assert row["status"] is RuleStatus.DRAFT
    assert "INF-001" in row["description"]


def test_no_srv_rule_reads_the_server_header() -> None:
    """One misconfiguration, one finding. INF-001 owns the `Server` header.

    The default-page rules may QUOTE it as supporting evidence, but none may key a
    finding on it — so the assertion is that no rule matches on its value.
    """
    pack = Path(__file__).parent.parent / "app" / "scanners" / "rules" / "server"
    offenders = [
        path.name
        for path in sorted(pack.glob("*.py"))
        if 'header("server") ==' in executable_source(path)
        or "'server' in" in executable_source(path)
    ]

    assert not offenders, f"a SRV rule keys on the Server header: {offenders}"


def test_every_rule_is_in_the_server_category() -> None:
    """Category drives §12's execution order and how a report groups findings."""
    for rule_class in ALL_RULES:
        assert rule_class.category is RuleCategory.SERVER_CONFIGURATION, rule_class.rule_id


def test_no_rule_can_issue_a_request() -> None:
    """ADR-006 — passive only. `TRACE` in particular is detected by reading `Allow`,
    never by sending it, and `HTTPMethod` has no member that could."""
    from app.scanners.http.request import HTTPMethod as Method

    assert {member.value for member in Method} == {"GET", "HEAD", "OPTIONS"}

    forbidden = ("httpx", "scannerhttpclient", "aiohttp", "socket", "import requests")
    pack = Path(__file__).parent.parent / "app" / "scanners" / "rules" / "server"
    offenders = [
        f"{path.name}: {term}"
        for path in sorted(pack.glob("*.py"))
        for term in forbidden
        if term in executable_source(path)
    ]

    assert not offenders, f"a rule can reach the network: {offenders}"
