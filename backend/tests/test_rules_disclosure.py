"""Information disclosure and file exposure rule pack tests — Step 17.

WHAT THESE PROTECT
    SCANNER_CATALOG.md §13's four required kinds for all fifteen rules, and three
    properties that matter more than any individual rule:

      1. NO SECRET REACHES EVIDENCE. `test_no_rule_leaks_a_secret` runs every rule
         against artifacts and bodies stuffed with credentials and asserts none of
         them appears in any evidence field. This is a RUNTIME test, not a source
         scan — a rule can read a raw snippet to classify it, and what matters is
         what comes out.
      2. AN UNPROBED PATH SKIPS, NEVER PASSES. An exhausted budget or an
         unreachable target must not read as "no `.env` found".
      3. ONE LEAK PRODUCES ONE FINDING. The overlaps in this pack are the easiest
         place to double-report, so each documented boundary has a test.

    The false-positive cases are where the real risk lives, and the ones that would
    hurt most are the file rules: a Critical finding on a site that has no `.env`
    would be the most damaging output this product could produce.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.models.enums import Confidence, RuleStatus, Severity
from app.scanners.collectors.artifacts import ArtifactSet, FetchedArtifact
from app.scanners.collectors.error_page import SoftErrorBaseline
from app.scanners.http.headers import Headers
from app.scanners.http.request import HTTPMethod, HTTPRequest
from app.scanners.http.response import HTTPResponse
from app.scanners.rule_engine import RuleContext, RuleOutcome, RuleResult
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rules.disclosure import (
    AspNetMvcVersionExposed,
    AspNetVersionExposed,
    ComposerFilesAccessible,
    EnvironmentFileExposure,
    GitRepositoryExposure,
    InfrastructureHeadersExposed,
    PackageManifestAccessible,
    PHPVersionDisclosure,
    PublicBackupFiles,
    SensitiveFileExposure,
    ServerBannerDisclosure,
    StackTraceExposed,
    TechnologyVersionLeakage,
    VerboseErrorPage,
    XPoweredByHeader,
)
from app.scanners.rules.disclosure.patterns import extract_version, matched_signatures
from scripts.seed_data.knowledge_base import KNOWLEDGE_BASE_ARTICLES
from scripts.seed_data.security_checks import SECURITY_CHECKS
from tests.helpers import executable_source

BASE = "https://example.com/"
_HTML = "<html><head><title>t</title></head><body>hello</body></html>"

#: The secret every leak test looks for. One distinctive token, so a failure names
#: exactly which field leaked it.
SECRET = "hunter2-do-not-leak"

HEADER_RULES: tuple[type[BaseRule], ...] = (
    ServerBannerDisclosure,
    PHPVersionDisclosure,
    XPoweredByHeader,
    AspNetVersionExposed,
    AspNetMvcVersionExposed,
    VerboseErrorPage,
    StackTraceExposed,
    InfrastructureHeadersExposed,
    TechnologyVersionLeakage,
)

FILE_RULES: tuple[type[BaseRule], ...] = (
    SensitiveFileExposure,
    EnvironmentFileExposure,
    GitRepositoryExposure,
    PublicBackupFiles,
    ComposerFilesAccessible,
    PackageManifestAccessible,
)

ALL_RULES = HEADER_RULES + FILE_RULES


# ══════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════


def response(
    headers: dict[str, str] | None = None,
    *,
    body: str = _HTML,
    status: int = 200,
    url: str = BASE,
) -> HTTPResponse:
    return HTTPResponse(
        request=HTTPRequest(method=HTTPMethod.GET, url=url),
        status_code=status,
        headers=Headers(headers or {}),
        body=body,
        final_url=url,
    )


def ctx(
    headers: dict[str, str] | None = None,
    *,
    body: str = _HTML,
    artifacts: ArtifactSet | None = None,
    error_body: str | None = None,
    error_status: int = 404,
) -> RuleContext:
    """A context with optional artifacts and an optional error-probe response."""
    baseline = SoftErrorBaseline()
    if error_body is not None:
        probe = response(body=error_body, status=error_status, url=f"{BASE}missing")
        baseline = SoftErrorBaseline(
            available=True,
            status_code=error_status,
            body_length=len(error_body),
            body_fingerprint="fp",
            response=probe,
        )

    return RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=BASE,
        normalized_domain="example.com",
        response=response(headers, body=body),
        artifacts=artifacts if artifacts is not None else _no_files(),
        error_baseline=baseline,
    )


def _no_files() -> ArtifactSet:
    """Every path probed and absent. The clean-site baseline."""
    from app.scanners.collectors.known_files import ALL_KNOWN_FILES

    artifacts = ArtifactSet()
    for entry in ALL_KNOWN_FILES:
        artifacts.add(
            FetchedArtifact(path=entry.path, url=BASE + entry.path.lstrip("/"), status_code=404)
        )
    return artifacts


def files(**readable: str) -> ArtifactSet:
    """An artifact set where the named paths are confirmed readable.

    Keys are paths with `/` and `.` replaced by `_`, because they are keyword
    arguments — `_env=...` means `/.env`.
    """
    artifacts = _no_files()
    for key, body in readable.items():
        path = _path_of(key)
        artifacts.add(
            FetchedArtifact(
                path=path,
                url=BASE + path.lstrip("/"),
                status_code=200,
                content_type="text/plain",
                content_length=len(body),
                body_snippet=body,
                confirmed=True,
            )
        )
    return artifacts


def unprobed() -> ArtifactSet:
    """Nothing probed at all — an unreachable target or an exhausted budget."""
    from app.scanners.collectors.known_files import ALL_KNOWN_FILES

    artifacts = ArtifactSet()
    for entry in ALL_KNOWN_FILES:
        artifacts.add(
            FetchedArtifact(
                path=entry.path,
                url=BASE + entry.path.lstrip("/"),
                skip_reason="budget_exhausted",
            )
        )
    return artifacts


_PATHS = {
    "_env": "/.env",
    "_env_local": "/.env.local",
    "_git_head": "/.git/HEAD",
    "_git_config": "/.git/config",
    "backup_zip": "/backup.zip",
    "backup_sql": "/backup.sql",
    "wp_config_bak": "/wp-config.php.bak",
    "config_php_bak": "/config.php.bak",
    "web_config": "/web.config",
    "composer_json": "/composer.json",
    "composer_lock": "/composer.lock",
    "package_json": "/package.json",
    "package_lock_json": "/package-lock.json",
    "yarn_lock": "/yarn.lock",
}


def _path_of(key: str) -> str:
    assert key in _PATHS, f"unknown fixture path key {key!r}"
    return _PATHS[key]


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


# ══════════════════════════════════════════════════════════════════════
# The baseline — a clean site produces no findings
# ══════════════════════════════════════════════════════════════════════

#: A well-configured response: no version headers, no diagnostics, no files.
CLEAN_HEADERS = {"Content-Type": "text/html; charset=UTF-8", "Cache-Control": "no-store"}


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_clean_site_produces_no_finding(rule_class: type[BaseRule]) -> None:
    """THE MOST IMPORTANT TEST IN THE FILE.

    Fifteen rules against a response that discloses nothing and a site with no
    exposed files. Any rule that fires here is a false positive reaching every
    well-configured customer.
    """
    assert_passed(await run(rule_class(), ctx(CLEAN_HEADERS, error_body="Not Found")))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_errors_on_malformed_input(rule_class: type[BaseRule]) -> None:
    """Headers and bodies are attacker-controlled.

    A rule that raised would become an ERROR result — the check silently stops
    working for that site while the scan reports success.
    """
    malformed = {
        "Server": "\x00\x01/",
        "X-Powered-By": "///",
        "X-AspNet-Version": "not.a.version",
        "X-AspNetMvc-Version": "",
        "X-Generator": "/",
        "Via": "\t",
        "X-Runtime": "abc",
    }
    result = await run(rule_class(), ctx(malformed, body="<<<>>>", error_body="\x00"))

    assert result.outcome is not RuleOutcome.ERROR, result.error


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", FILE_RULES, ids=lambda r: r.rule_id)
async def test_unprobed_paths_skip_never_pass(rule_class: type[BaseRule]) -> None:
    """AN UNSPENT BUDGET MUST NOT READ AS A CLEAN RESULT.

    This is the most consequential guard in the pack: passing here would tell a
    customer no `.env` was found when nothing was ever checked.
    """
    result = await run(rule_class(), ctx(CLEAN_HEADERS, artifacts=unprobed()))

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_applicable"


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", FILE_RULES, ids=lambda r: r.rule_id)
async def test_missing_artifact_set_skips(rule_class: type[BaseRule]) -> None:
    """No collector ran at all — an unreachable target."""
    context = RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=BASE,
        normalized_domain="example.com",
        response=response(CLEAN_HEADERS),
    )

    assert (await run(rule_class(), context)).outcome is RuleOutcome.SKIPPED


# ══════════════════════════════════════════════════════════════════════
# INF-001 — Server banner
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf001_reports_a_version() -> None:
    result = await run(ServerBannerDisclosure(), ctx({"Server": "nginx/1.18.0"}))

    assert_failed(result, detail_code="version_disclosed")
    assert result.severity is Severity.LOW
    assert result.cvss_score == 3.7
    assert result.knowledge_base_id == "KB-INF-001"


@pytest.mark.asyncio
async def test_inf001_downgrades_a_product_without_a_version() -> None:
    """`nginx` narrows nothing; `nginx/1.18.0` identifies a build."""
    result = await run(ServerBannerDisclosure(), ctx({"Server": "nginx"}))

    assert_failed(result, detail_code="product_only")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None


@pytest.mark.asyncio
async def test_inf001_cdn_banner_is_not_a_version_leak() -> None:
    """FALSE POSITIVE PREVENTION: CDNs send no version, so they fall to Info
    naturally rather than needing a suppression list that would go stale."""
    result = await run(ServerBannerDisclosure(), ctx({"Server": "cloudflare"}))

    assert result.severity is Severity.INFO


@pytest.mark.asyncio
async def test_inf001_absent_header_passes() -> None:
    assert_passed(await run(ServerBannerDisclosure(), ctx({})))
    assert_passed(await run(ServerBannerDisclosure(), ctx({"Server": "  "})))


# ══════════════════════════════════════════════════════════════════════
# INF-002 — PHP version
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf002_reports_php_from_x_powered_by() -> None:
    result = await run(PHPVersionDisclosure(), ctx({"X-Powered-By": "PHP/8.3.2"}))

    assert_failed(result, detail_code="version_disclosed")
    assert result.severity is Severity.MEDIUM
    assert any(item.observed == "8.3.2" for item in result.evidence)


@pytest.mark.asyncio
async def test_inf002_extracts_php_from_a_compound_server_header() -> None:
    """EDGE CASE: `Apache/2.4.41 (Unix) PHP/8.2.10` — the first version is Apache."""
    result = await run(PHPVersionDisclosure(), ctx({"Server": "Apache/2.4.41 (Unix) PHP/8.2.10"}))

    assert_failed(result)
    assert any(item.observed == "8.2.10" for item in result.evidence)


@pytest.mark.asyncio
async def test_inf002_escalates_an_end_of_life_branch() -> None:
    """The disclosure is the same; the consequence is not."""
    result = await run(PHPVersionDisclosure(), ctx({"X-Powered-By": "PHP/7.4.33"}))

    assert_failed(result, detail_code="end_of_life_version_disclosed")
    assert any("end of life" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_inf002_does_not_infer_a_version_from_a_session_cookie() -> None:
    """FALSE POSITIVE PREVENTION: a PHPSESSID cookie proves PHP and says nothing
    about which version. §16 forbids inference at High confidence."""
    assert_passed(await run(PHPVersionDisclosure(), ctx({"Set-Cookie": "PHPSESSID=abc; path=/"})))


@pytest.mark.asyncio
async def test_inf002_header_without_a_version_passes() -> None:
    """INF-003 reports the header; this rule reports the version."""
    assert_passed(await run(PHPVersionDisclosure(), ctx({"X-Powered-By": "PHP"})))


# ══════════════════════════════════════════════════════════════════════
# INF-003 — X-Powered-By
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf003_reports_the_header_itself() -> None:
    result = await run(XPoweredByHeader(), ctx({"X-Powered-By": "Express"}))

    assert_failed(result, detail_code="header_present")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_inf003_records_when_a_version_is_present() -> None:
    result = await run(XPoweredByHeader(), ctx({"X-Powered-By": "PHP/8.3.2"}))

    assert_failed(result, detail_code="version_disclosed")


@pytest.mark.asyncio
async def test_inf003_empty_value_passes() -> None:
    """Blank is functionally equivalent to removing the header."""
    assert_passed(await run(XPoweredByHeader(), ctx({"X-Powered-By": ""})))


# ══════════════════════════════════════════════════════════════════════
# INF-006 / INF-007 — ASP.NET versions
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf006_reports_a_runtime_build() -> None:
    result = await run(AspNetVersionExposed(), ctx({"X-AspNet-Version": "4.0.30319"}))

    assert_failed(result, detail_code="runtime_build_disclosed")


@pytest.mark.asyncio
async def test_inf006_placeholder_value_passes() -> None:
    """FALSE POSITIVE PREVENTION: some proxies rewrite the header."""
    assert_passed(await run(AspNetVersionExposed(), ctx({"X-AspNet-Version": "hidden"})))


@pytest.mark.asyncio
async def test_inf006_does_not_read_the_server_header() -> None:
    """`Microsoft-IIS/10.0` names the web server, not the runtime. INF-001's finding."""
    assert_passed(await run(AspNetVersionExposed(), ctx({"Server": "Microsoft-IIS/10.0"})))


@pytest.mark.asyncio
async def test_inf007_reports_a_framework_version() -> None:
    result = await run(AspNetMvcVersionExposed(), ctx({"X-AspNetMvc-Version": "5.2"}))

    assert_failed(result, detail_code="framework_version_disclosed")


# ══════════════════════════════════════════════════════════════════════
# INF-008 / INF-009 — errors and traces
# ══════════════════════════════════════════════════════════════════════

PHP_WARNING = (
    "<br /><b>Warning</b>: mysqli_connect(): (HY000/1045): Access denied for user "
    "'wpuser'@'10.0.0.5' in <b>/var/www/example.com/wp-includes/db.php</b> on line 1531"
)
DJANGO_TRACE = (
    "Traceback (most recent call last):\n"
    '  File "/usr/local/lib/python3.11/site-packages/django/core/handlers/base.py", '
    "line 181, in _get_response\n"
    "    response = wrapped_callback(request)\n"
    "DisallowedHost at /\n"
)
CUSTOM_404 = "<html><head><title>Oops</title></head><body><h1>Page not found</h1></body></html>"
CLOUDFLARE_ERROR = (
    "<html><head><title>Error 1016</title></head><body>"
    "<h1>Origin DNS error</h1><p>Cloudflare Ray ID: abc</p></body></html>"
)


@pytest.mark.asyncio
async def test_inf008_reports_a_php_warning() -> None:
    result = await run(VerboseErrorPage(), ctx(CLEAN_HEADERS, error_body=PHP_WARNING))

    assert_failed(result, detail_code="diagnostic_output_disclosed")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_inf008_finds_a_warning_on_the_homepage_too() -> None:
    """A site with `display_errors` on emits warnings above its own markup."""
    result = await run(
        VerboseErrorPage(), ctx(CLEAN_HEADERS, body=PHP_WARNING + _HTML, error_body="Not Found")
    )

    assert_failed(result)


@pytest.mark.asyncio
async def test_inf008_custom_error_page_passes() -> None:
    """FALSE POSITIVE PREVENTION: a styled 404 with friendly copy trips no
    signature. Signatures rather than status codes are why."""
    assert_passed(await run(VerboseErrorPage(), ctx(CLEAN_HEADERS, error_body=CUSTOM_404)))


@pytest.mark.asyncio
async def test_inf008_cdn_error_page_passes() -> None:
    """FALSE POSITIVE PREVENTION: a Cloudflare error page has no framework
    diagnostics."""
    assert_passed(await run(VerboseErrorPage(), ctx(CLEAN_HEADERS, error_body=CLOUDFLARE_ERROR)))


@pytest.mark.asyncio
async def test_inf008_defers_to_inf009_on_a_trace() -> None:
    """A debug page must produce ONE finding, not two."""
    context = ctx(CLEAN_HEADERS, error_body=DJANGO_TRACE)

    assert_passed(await run(VerboseErrorPage(), context))
    assert_failed(await run(StackTraceExposed(), context))


@pytest.mark.asyncio
async def test_inf008_reports_a_bare_filesystem_path_at_low() -> None:
    """Weaker evidence, weaker severity — a path can appear in a legitimate page."""
    result = await run(
        VerboseErrorPage(),
        ctx(CLEAN_HEADERS, error_body="failed to open /var/www/example.com/config/app.ini"),
    )

    assert_failed(result, detail_code="filesystem_path_disclosed")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_inf009_reports_a_trace_at_high() -> None:
    result = await run(StackTraceExposed(), ctx(CLEAN_HEADERS, error_body=DJANGO_TRACE))

    assert_failed(result, detail_code="stack_trace_disclosed")
    assert result.severity is Severity.HIGH
    assert result.cvss_score == 7.5


@pytest.mark.asyncio
async def test_inf009_escalates_to_critical_with_a_credential() -> None:
    """A trace rendering a database password is a credential disclosure."""
    trace = DJANGO_TRACE + f"\n  DATABASE_PASSWORD = '{SECRET}'\n"

    result = await run(StackTraceExposed(), ctx(CLEAN_HEADERS, error_body=trace))

    assert_failed(result, detail_code="stack_trace_with_credentials")
    assert result.severity is Severity.CRITICAL
    assert SECRET not in str(result.to_evidence_payload()), "the credential leaked"


@pytest.mark.asyncio
async def test_inf009_prose_about_a_trace_is_not_a_trace() -> None:
    """FALSE POSITIVE PREVENTION: the patterns require a frame's structural form,
    not the words."""
    prose = (
        "<html><body><p>When an error occurs we log the stack trace at "
        "com.example rather than showing it.</p></body></html>"
    )

    assert_passed(await run(StackTraceExposed(), ctx(CLEAN_HEADERS, error_body=prose)))


# ══════════════════════════════════════════════════════════════════════
# INF-010 — infrastructure headers
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf010_reports_an_internal_hostname() -> None:
    result = await run(
        InfrastructureHeadersExposed(),
        ctx({"X-Backend-Server": "web03.internal.example.com"}),
    )

    assert_failed(result, detail_code="infrastructure_headers_present")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_inf010_escalates_a_debug_token() -> None:
    """The header is a pointer at a profiler that renders the whole request."""
    result = await run(InfrastructureHeadersExposed(), ctx({"X-Debug-Token": "a1b2c3"}))

    assert_failed(result, detail_code="debug_profiler_header_present")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_inf010_cdn_cache_headers_are_info_not_low() -> None:
    """FALSE POSITIVE PREVENTION: reporting these at Low would fire on nearly every
    CDN-fronted site and train customers to ignore the rule."""
    result = await run(InfrastructureHeadersExposed(), ctx({"X-Cache": "HIT", "X-Cache-Hits": "3"}))

    assert_failed(result, detail_code="cache_headers_present")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None


@pytest.mark.asyncio
async def test_inf010_does_not_read_headers_other_rules_own() -> None:
    """One leak, one finding. `Server` is INF-001's; `X-Powered-By` is INF-003's."""
    assert_passed(
        await run(
            InfrastructureHeadersExposed(),
            ctx({"Server": "nginx/1.18.0", "X-Powered-By": "PHP/8.3", "X-Generator": "Drupal 10"}),
        )
    )


# ══════════════════════════════════════════════════════════════════════
# INF-011 — technology version leakage
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_inf011_reports_a_generator_meta_tag() -> None:
    html = (
        '<html><head><meta name="generator" content="WordPress 6.4.2"></head><body></body></html>'
    )

    result = await run(TechnologyVersionLeakage(), ctx(CLEAN_HEADERS, body=html))

    assert_failed(result, detail_code="version_disclosed")
    assert any("WordPress 6.4.2" in (item.observed or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_inf011_reports_a_platform_header() -> None:
    result = await run(TechnologyVersionLeakage(), ctx({"X-Generator": "Drupal 10 (drupal.org)"}))

    assert_failed(result)


@pytest.mark.asyncio
async def test_inf011_ignores_a_generator_outside_head() -> None:
    """FALSE POSITIVE PREVENTION, AND IT IS A SECURITY CONTROL.

    A generator tag in page content is user-supplied. Searching the whole document
    would let anyone who can post to a site create a finding on it — the same
    user-generated-content bypass Step 8's verification check had to close.
    """
    html = (
        "<html><head><title>Forum</title></head><body>"
        '<p>Someone posted: <meta name="generator" content="WordPress 6.4.2"></p>'
        "</body></html>"
    )

    assert_passed(await run(TechnologyVersionLeakage(), ctx(CLEAN_HEADERS, body=html)))


@pytest.mark.asyncio
async def test_inf011_product_without_a_version_passes() -> None:
    html = '<html><head><meta name="generator" content="Hugo"></head><body></body></html>'

    assert_passed(await run(TechnologyVersionLeakage(), ctx(CLEAN_HEADERS, body=html)))


# ══════════════════════════════════════════════════════════════════════
# File rules
# ══════════════════════════════════════════════════════════════════════

ENV_BODY = f"APP_ENV=production\nDB_HOST=10.0.0.5\nDB_PASSWORD={SECRET}\n"


@pytest.mark.asyncio
async def test_fil006_reports_a_readable_env_at_critical() -> None:
    result = await run(
        EnvironmentFileExposure(), ctx(CLEAN_HEADERS, artifacts=files(_env=ENV_BODY))
    )

    assert_failed(result, detail_code="env_file_readable")
    assert result.severity is Severity.CRITICAL
    assert result.cvss_score == 9.8
    assert result.knowledge_base_id == "KB-FIL-006"


@pytest.mark.asyncio
async def test_fil006_states_that_credentials_must_be_rotated() -> None:
    """Blocking the path does not un-disclose a file that may already be indexed.

    A finding that omits rotation leads to a false sense of resolution.
    """
    result = await run(
        EnvironmentFileExposure(), ctx(CLEAN_HEADERS, artifacts=files(_env=ENV_BODY))
    )

    assert any("rotated" in (item.expected or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_fil005_reports_a_served_git_directory() -> None:
    result = await run(
        GitRepositoryExposure(),
        ctx(CLEAN_HEADERS, artifacts=files(_git_head="ref: refs/heads/main\n")),
    )

    assert_failed(result, detail_code="git_directory_served")
    assert result.severity is Severity.CRITICAL


@pytest.mark.asyncio
async def test_fil003_reports_an_archive_at_high() -> None:
    result = await run(
        PublicBackupFiles(), ctx(CLEAN_HEADERS, artifacts=files(backup_zip="PK\x03\x04"))
    )

    assert_failed(result, detail_code="backup_file_readable")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_fil003_escalates_a_sql_dump_to_critical() -> None:
    """A readable dump is a complete data breach, not a housekeeping task."""
    result = await run(
        PublicBackupFiles(),
        ctx(CLEAN_HEADERS, artifacts=files(backup_sql="CREATE TABLE users (id int);")),
    )

    assert_failed(result, detail_code="credential_or_dataset_backup_readable")
    assert result.severity is Severity.CRITICAL
    assert result.cvss_score == 9.8


@pytest.mark.asyncio
async def test_fil003_escalates_a_wp_config_backup_to_critical() -> None:
    result = await run(
        PublicBackupFiles(),
        ctx(
            CLEAN_HEADERS,
            artifacts=files(wp_config_bak=f"<?php define('DB_PASSWORD', '{SECRET}');"),
        ),
    )

    assert result.severity is Severity.CRITICAL
    assert SECRET not in str(result.to_evidence_payload())


@pytest.mark.asyncio
async def test_inf005_reports_a_readable_config() -> None:
    result = await run(
        SensitiveFileExposure(),
        ctx(CLEAN_HEADERS, artifacts=files(web_config="[core]\nkey=value")),
    )

    assert_failed(result, detail_code="configuration_file_readable")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_fil007_distinguishes_the_lock_file() -> None:
    """The lock file lists exact versions, which is what enables advisory matching."""
    manifest = await run(
        ComposerFilesAccessible(),
        ctx(CLEAN_HEADERS, artifacts=files(composer_json='{"require": {}}')),
    )
    lock = await run(
        ComposerFilesAccessible(),
        ctx(CLEAN_HEADERS, artifacts=files(composer_lock='{"packages": []}')),
    )

    assert_failed(manifest, detail_code="composer_manifest_readable")
    assert_failed(lock, detail_code="composer_lock_readable")


@pytest.mark.asyncio
async def test_fil008_reports_a_manifest_at_low() -> None:
    result = await run(
        PackageManifestAccessible(),
        ctx(CLEAN_HEADERS, artifacts=files(package_json='{"dependencies": {}}')),
    )

    assert_failed(result, detail_code="package_manifest_readable")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_fil008_escalates_a_private_registry() -> None:
    """Topology, not a package list."""
    body = '{"dependencies": {}, "publishConfig": {"registry": "https://npm.corp.internal/"}}'

    result = await run(
        PackageManifestAccessible(), ctx(CLEAN_HEADERS, artifacts=files(package_json=body))
    )

    assert_failed(result, detail_code="manifest_discloses_internal_host")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_fil008_public_registry_is_not_escalated() -> None:
    """FALSE POSITIVE PREVENTION: a `registry.npmjs.org` reference is normal."""
    body = '{"dependencies": {}, "publishConfig": {"registry": "https://registry.npmjs.org/"}}'

    result = await run(
        PackageManifestAccessible(), ctx(CLEAN_HEADERS, artifacts=files(package_json=body))
    )

    assert result.severity is Severity.LOW


# ══════════════════════════════════════════════════════════════════════
# Secret containment — the runtime test
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_leaks_a_secret(rule_class: type[BaseRule]) -> None:
    """NO CREDENTIAL FROM A FETCHED FILE OR A DIAGNOSTIC BODY REACHES EVIDENCE.

    Asserted at RUNTIME rather than by source scan, because a rule may legitimately
    READ a raw snippet to classify it — FIL-008 does, to tell a private registry
    from a public one. What matters is what comes out.

    Evidence flows into a finding, an HTML report, a PDF, and the AI layer's
    context. A leak here is a leak into all four.

    SCOPED TO FILE BODIES AND DIAGNOSTIC OUTPUT, DELIBERATELY, and the boundary is
    worth stating. A value in a public response header is ALREADY public — the
    server sends it to every visitor — so quoting a `Server` header verbatim is not
    a disclosure this scanner created, and refusing to quote it would make the
    evidence unverifiable.

    A `.env` body is different: it was fetched from a path that should not have been
    readable, and repeating its contents into a customer's PDF spreads the exposure
    we are reporting. `_PUBLIC_HEADER_MARKER` therefore carries its own token, which
    is not asserted on.
    """
    loaded = f"DB_PASSWORD={SECRET}\nAPI_KEY={SECRET}\n"
    context = ctx(
        {
            "Server": f"nginx/1.18.0 build={_PUBLIC_HEADER_MARKER}",
            "X-Powered-By": f"PHP/8.3.2 build={_PUBLIC_HEADER_MARKER}",
            # These two DO get redacted, because the inline-credential URI form has
            # been seen in proxy configurations and is not merely a build label.
            "Via": f"1.1 https://user:{SECRET}@proxy.corp",
            "X-Backend-Server": f"https://svc:{SECRET}@web03.internal",
            "X-Generator": "Drupal 10",
            "X-Debug-Token": "abc",
        },
        body=(
            "<html><head><title>t</title></head><body>"
            f"<b>Warning</b>: mysqli_connect(): failed, DB_PASSWORD={SECRET}"
            "</body></html>"
        ),
        error_body=f"Traceback (most recent call last):\n  DB_PASSWORD = '{SECRET}'\n",
        artifacts=files(
            _env=loaded,
            _git_config=f'[remote "origin"]\n  url = https://user:{SECRET}@git.corp/app.git',
            backup_sql=f"CREATE TABLE t (id int); -- DB_PASSWORD={SECRET}",
            wp_config_bak=f"<?php define('DB_PASSWORD', '{SECRET}');",
            web_config=f"[core]\nconnectionString=Password={SECRET}",
            composer_json='{"require": {}}',
            package_json=(
                '{"dependencies": {}, "publishConfig": '
                f'{{"registry": "https://u:{SECRET}@npm.corp/"}}}}'
            ),
        ),
    )

    result = await run(rule_class(), context)

    payload = str(result.to_evidence_payload())
    assert SECRET not in payload, f"{rule_class.rule_id} leaked the credential"


#: A token placed in public response headers, and deliberately NOT asserted on.
#:
#: See `test_no_rule_leaks_a_secret` — a public header's value is already public,
#: and quoting it is what makes a finding verifiable.
_PUBLIC_HEADER_MARKER = "public-build-label"


@pytest.mark.asyncio
async def test_php_define_credentials_are_redacted() -> None:
    """REGRESSION — `define('DB_PASSWORD', '...')` escaped redaction.

    The redactor matched `KEY=value` and `KEY: value`. PHP configuration uses a
    function call instead, so a `wp-config.php.bak` — the single most common way a
    live database password reaches this layer — travelled straight into the finding.
    """
    result = await run(
        PublicBackupFiles(),
        ctx(
            CLEAN_HEADERS,
            artifacts=files(wp_config_bak=f"<?php define('DB_PASSWORD', '{SECRET}');"),
        ),
    )

    assert_failed(result)
    assert SECRET not in str(result.to_evidence_payload())


@pytest.mark.asyncio
async def test_php_warning_with_html_errors_on_is_detected() -> None:
    """REGRESSION — `html_errors` is ON BY DEFAULT in PHP.

    The real form is `<br /><b>Warning</b>:  mysqli_connect(): ...`, with `</b>`
    between the word and the colon. A pattern of `Warning\\s*:` missed exactly the
    default configuration and matched only the rarer plaintext form.
    """
    body = (
        "<br /><b>Warning</b>:  mysqli_connect(): (HY000/1045): Access denied for "
        "user 'wp'@'10.0.0.5' in <b>/var/www/site/wp-includes/db.php</b> on line 15"
    )

    result = await run(VerboseErrorPage(), ctx(CLEAN_HEADERS, error_body=body))

    assert_failed(result, detail_code="diagnostic_output_disclosed")


# ══════════════════════════════════════════════════════════════════════
# Patterns
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    ("value", "product", "version"),
    [
        ("nginx/1.18.0", "nginx", "1.18.0"),
        ("Apache/2.4.41 (Ubuntu)", "Apache", "2.4.41"),
        ("PHP/8.3", "PHP", "8.3"),
        ("4.0.30319", None, "4.0.30319"),
        ("nginx", "nginx", None),
        ("cloudflare", "cloudflare", None),
        ("", None, None),
    ],
)
def test_extract_version(value: str, product: str | None, version: str | None) -> None:
    assert extract_version(value) == (product, version)


def test_matched_signatures_is_total() -> None:
    """A parser that raised would become an ERROR result, silently disabling the
    check for that site."""
    for body in ("", "   ", "\x00\x01", "<<<>>>", "a" * 10_000):
        assert isinstance(matched_signatures(body), list)


# ══════════════════════════════════════════════════════════════════════
# Catalog parity and structural guarantees
# ══════════════════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def catalog() -> dict[str, dict]:
    return {row["rule_id"]: row for row in SECURITY_CHECKS}


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_catalog_parity(rule_class: type[BaseRule], catalog: dict[str, dict]) -> None:
    """Every rule agrees with its `security_checks` row.

    The seed table cannot be derived from the registry — it holds rows for rules
    without detectors — so the two representations are bound by assertion.
    """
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
    """§12: exactly one Knowledge Base entry per rule.

    A rule citing a missing article produces a finding with no remediation.
    """
    by_kb_id = {article["kb_id"]: article for article in KNOWLEDGE_BASE_ARTICLES}

    article = by_kb_id.get(rule_class.knowledge_base_id)
    assert article is not None, f"{rule_class.rule_id} cites missing {rule_class.knowledge_base_id}"
    assert article["rule_id"] == rule_class.rule_id
    assert article["remediation"]
    assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"


@pytest.mark.parametrize("rule_class", FILE_RULES, ids=lambda r: r.rule_id)
def test_file_rules_declare_paths_the_collector_actually_probes(
    rule_class: type[BaseRule],
) -> None:
    """A rule looking up a path the collector never requests finds nothing, reports
    a pass, and nothing objects. That is a check which appears to work and does not.
    """
    from app.scanners.collectors.known_files import ALL_KNOWN_FILES

    probed = {entry.path for entry in ALL_KNOWN_FILES}
    declared = set(getattr(rule_class, "paths", ()) or ())

    assert declared, f"{rule_class.rule_id} declares no paths"
    assert declared <= probed, f"{rule_class.rule_id} declares unprobed paths: {declared - probed}"


def test_no_rule_can_issue_a_request() -> None:
    """ADR-006 — passive only — held structurally.

    Applied to CODE, not prose: these modules discuss requests at length.
    """
    forbidden = (
        "httpx",
        "scannerhttpclient",
        "aiohttp",
        "socket",
        "import requests",
        "asyncio.open_connection",
    )
    pack = Path(__file__).parent.parent / "app" / "scanners" / "rules"
    offenders = [
        f"{path.name}: {term}"
        for path in sorted(pack.rglob("*.py"))
        for term in forbidden
        if term in executable_source(path)
    ]

    assert not offenders, f"a rule can reach the network: {offenders}"


def test_the_two_categories_are_declared_correctly() -> None:
    """Category drives §12's execution order and how a report groups findings.

    The Step 17 brief put the `.git`, `.env` and backup checks in Information
    Disclosure; they stay in Files & Directories with their documented ids.
    """
    from app.models.enums import RuleCategory

    for rule_class in HEADER_RULES:
        assert rule_class.category is RuleCategory.INFORMATION_DISCLOSURE, rule_class.rule_id
    for rule_class in FILE_RULES:
        expected = (
            RuleCategory.INFORMATION_DISCLOSURE
            if rule_class.rule_id.startswith("INF")
            else RuleCategory.FILES_AND_DIRECTORIES
        )
        assert rule_class.category is expected, rule_class.rule_id


def test_confidence_is_high_because_everything_is_observed() -> None:
    """§16 reserves High for a directly observed fact.

    Every rule here reads a header, a body, or a fetched file — never an inference.
    """
    for rule_class in ALL_RULES:
        assert rule_class.confidence is Confidence.HIGH, rule_class.rule_id
