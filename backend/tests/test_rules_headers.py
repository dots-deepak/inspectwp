"""HTTP security headers rule pack tests — Step 13.

WHAT THESE PROTECT
    SCANNER_CATALOG.md §13 requires unit, positive, negative and edge-case tests
    for every rule. All sixteen have all four.

    The most valuable tests here are the FALSE POSITIVE ones, and it is worth
    saying why. A missed finding is a gap. A false positive is worse than a gap,
    because a customer who is told to fix something that is already correct stops
    believing the next finding too — and several of these rules exist in a space
    where the naive check is wrong:

      * a CSP `frame-ancestors` directive supersedes X-Frame-Options
      * a nonce makes CSP `'unsafe-inline'` inert
      * a CSP or referrer policy can be delivered by `<meta>`
      * `Feature-Policy` expresses the same intent as `Permissions-Policy`
      * `same-origin-allow-popups` is correct for OAuth flows
      * `X-XSS-Protection: 0` is the recommended setting, not a defect
      * a wildcard CORS origin without credentials is usually fine
      * `COEP: require-corp` breaks sites, so HDR-014 only fires on half-done
        cross-origin isolation

    Each of those has a test asserting the rule does NOT fire.

    Beyond the per-rule cases: `test_catalog_parity` binds the rule classes to
    `SECURITY_CHECKS`, which is what makes two copies of severity, OWASP, CWE and
    CVSS safe to keep.

HOW RULES ARE INVOKED
    Through `rule.execute(context)`, not `rule.detect(context)`. `execute` is what
    the engine calls, and it applies the declared preconditions — a test that
    called `detect` directly would bypass `requires_https` and pass while the real
    scan skipped the rule.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from app.models.enums import Confidence, RuleCategory, RuleStatus, Severity
from app.scanners.http.headers import Headers
from app.scanners.http.request import HTTPMethod, HTTPRequest
from app.scanners.http.response import HTTPResponse
from app.scanners.rule_engine import RuleContext, RuleOutcome, RuleResult
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rules import load_all
from app.scanners.rules.headers import (
    DeprecatedSecurityHeaders,
    InsecureCORS,
    MissingCOEP,
    MissingCOOP,
    MissingCORP,
    MissingCSP,
    MissingHSTS,
    MissingPermissionsPolicy,
    MissingReferrerPolicy,
    MissingXContentTypeOptions,
    MissingXFrameOptions,
    WeakCSP,
    WeakHSTS,
    WeakPermissionsPolicy,
    WeakReferrerPolicy,
    WeakXFrameOptions,
)
from app.scanners.rules.headers.parsers import (
    parse_csp,
    parse_hsts,
    parse_permissions_policy,
    split_list,
)
from scripts.seed_data.knowledge_base import KNOWLEDGE_BASE_ARTICLES
from scripts.seed_data.security_checks import SECURITY_CHECKS
from tests.helpers import executable_source

# ══════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════

#: A minimal HTML document. Rules with `requires_html` need a non-empty body, and
#: a body that is not HTML would be a different test.
_HTML = "<html><head><title>t</title></head><body>x</body></html>"


def ctx(
    headers: dict[str, str] | None = None,
    *,
    url: str = "https://example.com/",
    html: str = _HTML,
    raw_headers: list[tuple[str, str]] | None = None,
) -> RuleContext:
    """A context around a synthetic response.

    `raw_headers` is for the casing and duplicate-header cases a dict cannot
    express — `Headers` preserves arrival order and casing, and evidence quotes it.
    """
    response = HTTPResponse(
        request=HTTPRequest(method=HTTPMethod.GET, url=url),
        status_code=200,
        headers=Headers(raw_headers if raw_headers is not None else (headers or {})),
        body=html,
        final_url=url,
    )
    return RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url=url,
        normalized_domain="example.com",
        response=response,
    )


async def run(rule: BaseRule, context: RuleContext) -> RuleResult:
    """Execute a rule the way the engine does. See the module docstring."""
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


#: A response with every header configured well. The negative-case baseline: every
#: rule must pass against it, which is asserted collectively below.
GOOD_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'nonce-abc123'; "
        "frame-ancestors 'self'; base-uri 'self'"
    ),
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self)",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin",
}

ALL_RULES: tuple[type[BaseRule], ...] = (
    MissingHSTS,
    MissingCSP,
    MissingXFrameOptions,
    MissingXContentTypeOptions,
    MissingReferrerPolicy,
    MissingPermissionsPolicy,
    WeakCSP,
    InsecureCORS,
    WeakHSTS,
    WeakXFrameOptions,
    WeakReferrerPolicy,
    WeakPermissionsPolicy,
    MissingCOOP,
    MissingCOEP,
    MissingCORP,
    DeprecatedSecurityHeaders,
)


# ══════════════════════════════════════════════════════════════════════
# The baseline — a well-configured site produces no findings
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_well_configured_site_produces_no_finding(rule_class: type[BaseRule]) -> None:
    """THE MOST IMPORTANT TEST IN THE FILE.

    Sixteen rules against one correctly configured response. Any rule that fires
    here is a false positive that would reach every well-configured customer, and
    that is the failure that makes a scanner untrustworthy.
    """
    result = await run(rule_class(), ctx(GOOD_HEADERS))
    assert_passed(result)


#: Rules that report the ABSENCE of a header. On a bare response every one of
#: these must fire — a pass would mean a check that can never produce a finding.
ABSENCE_RULES: tuple[type[BaseRule], ...] = (
    MissingHSTS,
    MissingCSP,
    MissingXFrameOptions,
    MissingXContentTypeOptions,
    MissingReferrerPolicy,
    MissingPermissionsPolicy,
    MissingCOOP,
    MissingCORP,
)

#: Rules that judge a header's VALUE. On a bare response every one of these must
#: pass, because there is no value to judge and its absence is another rule's
#: finding.
#:
#: THE SPLIT IS THE PACK'S CENTRAL DESIGN DECISION. Two rules per header — one for
#: missing, one for weak — exist because a finding is immutable and tracked per
#: rule (ADR-010). A site that fixes a missing header by adding a weak value has
#: resolved one problem and introduced another; with a single rule that reads as a
#: finding that never went away.
#:
#: HDR-008 and HDR-016 belong here for the same reason: both judge headers that
#: are absent on most sites and whose absence is correct.
VALUE_RULES: tuple[type[BaseRule], ...] = (
    WeakHSTS,
    WeakCSP,
    WeakXFrameOptions,
    WeakReferrerPolicy,
    WeakPermissionsPolicy,
    InsecureCORS,
    MissingCOEP,
    DeprecatedSecurityHeaders,
)


def test_every_rule_is_classified() -> None:
    """The two lists above must together cover the pack.

    A new rule that lands in neither list escapes both baseline tests, which are
    the ones that catch a rule that can never fire and a rule that fires on
    everything.
    """
    assert set(ABSENCE_RULES) | set(VALUE_RULES) == set(ALL_RULES)
    assert not set(ABSENCE_RULES) & set(VALUE_RULES)


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ABSENCE_RULES, ids=lambda r: r.rule_id)
async def test_absence_rules_fire_on_a_bare_response(rule_class: type[BaseRule]) -> None:
    """A response with no security headers at all.

    Every absence rule must report. A PASS here would mean a rule that can never
    fire — a check that silently does nothing, which is indistinguishable from a
    clean result to the customer.
    """
    assert_failed(await run(rule_class(), ctx({})))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", VALUE_RULES, ids=lambda r: r.rule_id)
async def test_value_rules_stay_silent_on_a_bare_response(rule_class: type[BaseRule]) -> None:
    """No value present means nothing for these rules to judge.

    Firing here would produce TWO findings for one missing header, and a customer
    who fixed the first would still see the second.
    """
    assert_passed(await run(rule_class(), ctx({})))


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_errors_on_a_bare_response(rule_class: type[BaseRule]) -> None:
    """§17's boundary should never be needed by a rule in this pack.

    An ERROR result means a defect in the rule, and a defect that only shows on a
    minimal response would reach every site with sparse headers.
    """
    result = await run(rule_class(), ctx({}))

    assert result.outcome is not RuleOutcome.ERROR, result.error


@pytest.mark.asyncio
@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
async def test_no_rule_errors_on_malformed_headers(rule_class: type[BaseRule]) -> None:
    """Header values are attacker-controlled strings.

    A rule that raised on odd input would become an ERROR result — the check
    silently stops working for that site while the scan reports success. Every
    parser in the pack is total for this reason.
    """
    malformed = {
        "Strict-Transport-Security": "max-age=abc; ;;",
        "Content-Security-Policy": ";;; script-src",
        "X-Frame-Options": "\x00\x01",
        "X-Content-Type-Options": ",,,",
        "Referrer-Policy": ",,",
        "Permissions-Policy": "camera=((()))",
        "Cross-Origin-Opener-Policy": "  ",
        "Cross-Origin-Embedder-Policy": "?",
        "Cross-Origin-Resource-Policy": "\t",
        "Access-Control-Allow-Origin": "*, https://a.test",
        "Access-Control-Allow-Credentials": "maybe",
        "X-XSS-Protection": "1; mode=",
    }

    result = await run(rule_class(), ctx(malformed))

    assert result.outcome is not RuleOutcome.ERROR, result.error


# ══════════════════════════════════════════════════════════════════════
# HDR-001 — Missing HSTS
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr001_reports_absent_header() -> None:
    result = await run(MissingHSTS(), ctx({}))

    assert_failed(result, detail_code="header_absent")
    assert result.severity is Severity.HIGH
    assert result.confidence is Confidence.HIGH
    assert result.knowledge_base_id == "KB-HDR-001"
    assert result.cvss_score == 6.5

    evidence = result.evidence[0]
    assert evidence.subject == "Strict-Transport-Security"
    assert evidence.observed is None
    assert "max-age=31536000" in (evidence.expected or "")
    assert evidence.location == "https://example.com/"


@pytest.mark.asyncio
async def test_hdr001_passes_when_present() -> None:
    assert_passed(await run(MissingHSTS(), ctx({"Strict-Transport-Security": "max-age=600"})))


@pytest.mark.asyncio
async def test_hdr001_skipped_on_plaintext_not_failed() -> None:
    """A browser IGNORES HSTS over HTTP, so this site cannot have working HSTS.

    SSL-001 covers the actual problem at Critical. Reporting it here as well would
    be two findings for one cause, and a PASS would tell the score model the site
    is fine on HSTS.
    """
    result = await run(MissingHSTS(), ctx({}, url="http://example.com/"))

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_https"


@pytest.mark.asyncio
async def test_hdr001_max_age_zero_is_not_missing() -> None:
    """`max-age=0` is a deliberate instruction, not an absent header.

    It is HDR-009's finding. Calling it missing would misdescribe a site that is
    intentionally backing out of HTTPS enforcement.
    """
    assert_passed(await run(MissingHSTS(), ctx({"Strict-Transport-Security": "max-age=0"})))


@pytest.mark.asyncio
async def test_hdr001_reports_header_with_no_max_age() -> None:
    """Edge case: present, non-empty, and useless."""
    result = await run(MissingHSTS(), ctx({"Strict-Transport-Security": "includeSubDomains"}))

    assert_failed(result, detail_code="no_max_age_directive")


@pytest.mark.asyncio
async def test_hdr001_evidence_quotes_the_servers_casing() -> None:
    """A finding must quote what the server sent, not the lookup key."""
    result = await run(
        MissingHSTS(),
        ctx(raw_headers=[("STRICT-TRANSPORT-SECURITY", "")]),
    )

    assert_failed(result)
    assert result.evidence[0].subject == "STRICT-TRANSPORT-SECURITY"


# ══════════════════════════════════════════════════════════════════════
# HDR-002 — Missing CSP
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr002_reports_absent_header() -> None:
    result = await run(MissingCSP(), ctx({}))

    assert_failed(result, detail_code="header_absent")
    assert result.severity is Severity.HIGH
    assert result.knowledge_base_id == "KB-HDR-002"


@pytest.mark.asyncio
async def test_hdr002_passes_with_a_policy() -> None:
    assert_passed(await run(MissingCSP(), ctx({"Content-Security-Policy": "default-src 'self'"})))


@pytest.mark.asyncio
async def test_hdr002_accepts_a_meta_delivered_policy() -> None:
    """FALSE POSITIVE PREVENTION: `<meta http-equiv>` is a valid delivery mechanism.

    WordPress plugins commonly inject the policy this way. Reporting a protected
    site as unprotected is the failure that loses a customer's trust fastest.
    """
    html = (
        "<html><head>"
        '<meta http-equiv="Content-Security-Policy" content="default-src \'self\'">'
        "</head><body></body></html>"
    )
    assert_passed(await run(MissingCSP(), ctx({}, html=html)))


@pytest.mark.asyncio
async def test_hdr002_accepts_meta_with_reversed_attribute_order() -> None:
    """Edge case: attribute order in HTML is not fixed."""
    html = (
        "<html><head>"
        '<meta content="default-src \'self\'" http-equiv="content-security-policy">'
        "</head><body></body></html>"
    )
    assert_passed(await run(MissingCSP(), ctx({}, html=html)))


@pytest.mark.asyncio
async def test_hdr002_report_only_is_reported_distinctly() -> None:
    """Report-only observes and blocks nothing — but it is deliberate work.

    Recorded with its own detail code so a customer mid-rollout reads a different
    message from one who never started.
    """
    result = await run(
        MissingCSP(),
        ctx({"Content-Security-Policy-Report-Only": "default-src 'self'"}),
    )

    assert_failed(result, detail_code="report_only_mode")
    assert any("Report-Only" in (item.subject or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr002_reporting_directives_alone_are_not_a_policy() -> None:
    """Edge case: `report-uri` is syntactically a policy and enforces nothing."""
    result = await run(MissingCSP(), ctx({"Content-Security-Policy": "report-uri /csp"}))

    assert_failed(result, detail_code="reporting_directives_only")


# ══════════════════════════════════════════════════════════════════════
# HDR-003 — Missing X-Frame-Options
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr003_reports_when_no_framing_protection() -> None:
    result = await run(MissingXFrameOptions(), ctx({}))

    assert_failed(result, detail_code="no_framing_protection")
    assert result.severity is Severity.MEDIUM


@pytest.mark.asyncio
async def test_hdr003_passes_with_the_header() -> None:
    assert_passed(await run(MissingXFrameOptions(), ctx({"X-Frame-Options": "DENY"})))


@pytest.mark.asyncio
async def test_hdr003_accepts_csp_frame_ancestors_instead() -> None:
    """FALSE POSITIVE PREVENTION: `frame-ancestors` supersedes X-Frame-Options.

    A site that shipped the modern directive is protected. Reporting it would tell
    a customer who did the right thing to add a deprecated header — advice that
    pushes configuration backwards.
    """
    assert_passed(
        await run(
            MissingXFrameOptions(),
            ctx({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'"}),
        )
    )


@pytest.mark.asyncio
async def test_hdr003_quotes_the_existing_csp_when_it_lacks_frame_ancestors() -> None:
    """The customer needs to know which header to extend, not which to add."""
    result = await run(
        MissingXFrameOptions(),
        ctx({"Content-Security-Policy": "default-src 'self'"}),
    )

    assert_failed(result)
    assert any("frame-ancestors" in (item.expected or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr003_ignores_an_empty_header() -> None:
    """Edge case: present and empty is no protection."""
    assert_failed(await run(MissingXFrameOptions(), ctx({"X-Frame-Options": ""})))


# ══════════════════════════════════════════════════════════════════════
# HDR-004 — Missing X-Content-Type-Options
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr004_reports_absent_header() -> None:
    result = await run(MissingXContentTypeOptions(), ctx({}))

    assert_failed(result, detail_code="header_absent")


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["nosniff", "NOSNIFF", " nosniff ", "nosniff, nosniff"])
async def test_hdr004_accepts_valid_forms(value: str) -> None:
    """FALSE POSITIVE PREVENTION: casing, whitespace and duplication are cosmetic.

    A duplicated header is a middleware artefact; the browser reads the first
    token and behaves correctly.
    """
    assert_passed(await run(MissingXContentTypeOptions(), ctx({"X-Content-Type-Options": value})))


@pytest.mark.asyncio
async def test_hdr004_reports_an_unexpected_value() -> None:
    result = await run(MissingXContentTypeOptions(), ctx({"X-Content-Type-Options": "sniff"}))

    assert_failed(result, detail_code="unexpected_value")


# ══════════════════════════════════════════════════════════════════════
# HDR-005 — Missing Referrer-Policy
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr005_reports_absent_header() -> None:
    result = await run(MissingReferrerPolicy(), ctx({}))

    assert_failed(result, detail_code="header_absent")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_hdr005_passes_with_any_policy() -> None:
    assert_passed(await run(MissingReferrerPolicy(), ctx({"Referrer-Policy": "no-referrer"})))


@pytest.mark.asyncio
async def test_hdr005_accepts_a_meta_delivered_policy() -> None:
    """FALSE POSITIVE PREVENTION: privacy plugins deliver this in HTML."""
    html = '<html><head><meta name="referrer" content="no-referrer"></head><body></body></html>'
    assert_passed(await run(MissingReferrerPolicy(), ctx({}, html=html)))


@pytest.mark.asyncio
async def test_hdr005_does_not_judge_a_permissive_policy() -> None:
    """A weak policy is HDR-011's finding, so a site gets one accurate finding."""
    assert_passed(await run(MissingReferrerPolicy(), ctx({"Referrer-Policy": "unsafe-url"})))


# ══════════════════════════════════════════════════════════════════════
# HDR-006 — Missing Permissions-Policy
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr006_reports_absent_header() -> None:
    assert_failed(await run(MissingPermissionsPolicy(), ctx({})), detail_code="header_absent")


@pytest.mark.asyncio
async def test_hdr006_passes_with_a_policy() -> None:
    assert_passed(await run(MissingPermissionsPolicy(), ctx({"Permissions-Policy": "camera=()"})))


@pytest.mark.asyncio
async def test_hdr006_accepts_the_deprecated_feature_policy() -> None:
    """FALSE POSITIVE PREVENTION: the operator made the decision this rule wants.

    Telling them they configured nothing would be wrong; the correct advice is
    "migrate the header", which is HDR-016's finding.
    """
    assert_passed(await run(MissingPermissionsPolicy(), ctx({"Feature-Policy": "camera 'none'"})))


# ══════════════════════════════════════════════════════════════════════
# HDR-007 — Weak CSP
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr007_reports_unsafe_inline_in_script_src() -> None:
    result = await run(
        WeakCSP(),
        ctx(
            {
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                    "frame-ancestors 'self'; base-uri 'self'"
                )
            }
        ),
    )

    assert_failed(result, detail_code="weak_directives")
    assert result.confidence is Confidence.MEDIUM, "§16 reserves High for observation"
    assert any(item.observed == "'unsafe-inline'" for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr007_nonce_neutralizes_unsafe_inline() -> None:
    """FALSE POSITIVE PREVENTION: the most common error in CSP tooling.

    CSP Level 2+ browsers IGNORE `'unsafe-inline'` when the directive also carries
    a nonce; sites keep it deliberately for older ones. Reporting this would flag a
    correctly configured policy.
    """
    assert_passed(
        await run(
            WeakCSP(),
            ctx(
                {
                    "Content-Security-Policy": (
                        "default-src 'self'; "
                        "script-src 'self' 'unsafe-inline' 'nonce-r4nd0m'; "
                        "frame-ancestors 'self'; base-uri 'self'"
                    )
                }
            ),
        )
    )


@pytest.mark.asyncio
async def test_hdr007_hash_also_neutralizes_unsafe_inline() -> None:
    assert_passed(
        await run(
            WeakCSP(),
            ctx(
                {
                    "Content-Security-Policy": (
                        "default-src 'self'; "
                        "script-src 'unsafe-inline' 'sha256-abc='; "
                        "frame-ancestors 'self'; base-uri 'self'"
                    )
                }
            ),
        )
    )


@pytest.mark.asyncio
async def test_hdr007_ignores_unsafe_inline_in_style_src() -> None:
    """FALSE POSITIVE PREVENTION: nearly every real site needs this.

    It enables CSS-based exfiltration, not script execution. Reporting it would
    fire on almost every scan and train customers to ignore the rule.
    """
    assert_passed(
        await run(
            WeakCSP(),
            ctx(
                {
                    "Content-Security-Policy": (
                        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                        "frame-ancestors 'self'; base-uri 'self'"
                    )
                }
            ),
        )
    )


@pytest.mark.asyncio
async def test_hdr007_reports_unsafe_eval() -> None:
    result = await run(
        WeakCSP(),
        ctx(
            {
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self' 'unsafe-eval'; "
                    "frame-ancestors 'self'; base-uri 'self'"
                )
            }
        ),
    )

    assert_failed(result)
    assert any(item.observed == "'unsafe-eval'" for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr007_reports_missing_frame_ancestors_and_base_uri() -> None:
    """Neither is covered by `default-src`, so absence is a real gap."""
    result = await run(WeakCSP(), ctx({"Content-Security-Policy": "default-src 'self'"}))

    assert_failed(result)
    subjects = {item.subject for item in result.evidence}
    assert "Content-Security-Policy: frame-ancestors" in subjects
    assert "Content-Security-Policy: base-uri" in subjects


@pytest.mark.asyncio
async def test_hdr007_ignores_default_src_when_script_src_overrides_it() -> None:
    """FALSE POSITIVE PREVENTION: `default-src`'s sources do not apply to scripts here.

    With `script-src` present, `default-src *` is irrelevant to script execution.
    Reporting it would attribute a permissive image policy to script loading.
    """
    assert_passed(
        await run(
            WeakCSP(),
            ctx(
                {
                    "Content-Security-Policy": (
                        "default-src *; script-src 'self'; frame-ancestors 'self'; base-uri 'self'"
                    )
                }
            ),
        )
    )


@pytest.mark.asyncio
async def test_hdr007_does_not_fire_when_there_is_no_policy() -> None:
    """That is HDR-002's finding. Two findings for one problem gets one fix."""
    assert_passed(await run(WeakCSP(), ctx({})))


# ══════════════════════════════════════════════════════════════════════
# HDR-008 — Insecure CORS
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr008_reports_wildcard_with_credentials() -> None:
    result = await run(
        InsecureCORS(),
        ctx(
            {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Credentials": "true",
            }
        ),
    )

    assert_failed(result, detail_code="wildcard_with_credentials")
    assert result.severity is Severity.HIGH
    assert result.cvss_score == 7.5


@pytest.mark.asyncio
async def test_hdr008_reports_null_origin_with_credentials() -> None:
    """`null` is what a sandboxed iframe sends — any attacker page can produce one."""
    result = await run(
        InsecureCORS(),
        ctx(
            {
                "Access-Control-Allow-Origin": "null",
                "Access-Control-Allow-Credentials": "true",
            }
        ),
    )

    assert_failed(result, detail_code="null_origin_with_credentials")
    assert result.severity is Severity.HIGH


@pytest.mark.asyncio
async def test_hdr008_downgrades_a_wildcard_without_credentials() -> None:
    """FALSE POSITIVE PREVENTION: common and frequently correct.

    A public API or font endpoint needs this. Reporting it at High would bury the
    cases that matter, so it is reported at Low with a matching CVSS.
    """
    result = await run(InsecureCORS(), ctx({"Access-Control-Allow-Origin": "*"}))

    assert_failed(result, detail_code="wildcard_without_credentials")
    assert result.severity is Severity.LOW
    assert result.cvss_score == 3.7


@pytest.mark.asyncio
async def test_hdr008_passes_a_specific_origin() -> None:
    """The scanner cannot see the server's allowlist, so it does not guess.

    Reflection detection needs an active probe with a forged Origin, which
    ADR-006 excludes.
    """
    assert_passed(
        await run(
            InsecureCORS(),
            ctx(
                {
                    "Access-Control-Allow-Origin": "https://app.example.com",
                    "Access-Control-Allow-Credentials": "true",
                }
            ),
        )
    )


@pytest.mark.asyncio
async def test_hdr008_passes_when_no_cors_headers_are_present() -> None:
    assert_passed(await run(InsecureCORS(), ctx({})))


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["1", "yes", "TRUE "])
async def test_hdr008_only_literal_true_enables_credentials(value: str) -> None:
    """Edge case: browsers honour only `true`.

    `TRUE ` normalizes to `true` and DOES count; `1` and `yes` do not. Treating
    them as enabled would overstate the finding.
    """
    result = await run(
        InsecureCORS(),
        ctx(
            {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Credentials": value,
            }
        ),
    )

    expected = (
        "wildcard_with_credentials"
        if value.strip().lower() == "true"
        else ("wildcard_without_credentials")
    )
    assert_failed(result, detail_code=expected)


# ══════════════════════════════════════════════════════════════════════
# HDR-009 — Weak HSTS
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr009_reports_max_age_zero_as_medium() -> None:
    """A deliberate rollback, named precisely rather than grouped with 'short'."""
    result = await run(WeakHSTS(), ctx({"Strict-Transport-Security": "max-age=0"}))

    assert_failed(result, detail_code="max_age_zero")
    assert result.severity is Severity.MEDIUM
    assert result.cvss_score == 4.8


@pytest.mark.asyncio
async def test_hdr009_reports_a_short_max_age() -> None:
    result = await run(WeakHSTS(), ctx({"Strict-Transport-Security": "max-age=300"}))

    assert_failed(result, detail_code="weak_policy")
    assert result.severity is Severity.LOW
    assert any(item.observed == "300" for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr009_reports_missing_include_subdomains() -> None:
    result = await run(WeakHSTS(), ctx({"Strict-Transport-Security": "max-age=31536000"}))

    assert_failed(result, detail_code="weak_policy")
    assert any("includeSubDomains" in (item.subject or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr009_passes_a_strong_policy() -> None:
    assert_passed(
        await run(
            WeakHSTS(),
            ctx({"Strict-Transport-Security": "max-age=31536000; includeSubDomains"}),
        )
    )


@pytest.mark.asyncio
async def test_hdr009_does_not_require_preload() -> None:
    """Preload is irreversible for months; recommending it as a baseline would be
    advising customers into a decision they cannot undo."""
    assert_passed(
        await run(
            WeakHSTS(),
            ctx({"Strict-Transport-Security": "max-age=31536000; includeSubDomains"}),
        )
    )


@pytest.mark.asyncio
async def test_hdr009_does_not_fire_when_the_header_is_absent() -> None:
    """That is HDR-001's finding."""
    assert_passed(await run(WeakHSTS(), ctx({})))


@pytest.mark.asyncio
async def test_hdr009_parses_a_quoted_max_age() -> None:
    """Edge case: RFC 6797 §6.1.1 permits the quoted form."""
    result = await run(WeakHSTS(), ctx({"Strict-Transport-Security": 'max-age="300"'}))

    assert_failed(result, detail_code="weak_policy")


# ══════════════════════════════════════════════════════════════════════
# HDR-010 — Weak X-Frame-Options
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr010_reports_allow_from() -> None:
    """Removed from the spec and ignored by every browser — worse than absent,
    because the configuration says otherwise."""
    result = await run(
        WeakXFrameOptions(),
        ctx({"X-Frame-Options": "ALLOW-FROM https://partner.example.com"}),
    )

    assert_failed(result, detail_code="allow_from_deprecated")
    assert result.severity is Severity.MEDIUM
    assert any("frame-ancestors" in (item.subject or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr010_reports_an_unrecognized_value() -> None:
    result = await run(WeakXFrameOptions(), ctx({"X-Frame-Options": "SAMEORGIN"}))

    assert_failed(result, detail_code="unrecognized_value")


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["DENY", "deny", " SameOrigin ", "SAMEORIGIN, SAMEORIGIN"])
async def test_hdr010_accepts_valid_forms(value: str) -> None:
    """FALSE POSITIVE PREVENTION: casing, whitespace, and duplicate middleware."""
    assert_passed(await run(WeakXFrameOptions(), ctx({"X-Frame-Options": value})))


@pytest.mark.asyncio
async def test_hdr010_downgrades_when_csp_covers_framing() -> None:
    """The browser IS protected; the header is merely misleading.

    Reported at Low rather than suppressed — the stale header still misleads
    whoever reads the configuration next.
    """
    result = await run(
        WeakXFrameOptions(),
        ctx(
            {
                "X-Frame-Options": "ALLOW-FROM https://partner.example.com",
                "Content-Security-Policy": "frame-ancestors 'self'",
            }
        ),
    )

    assert_failed(result, detail_code="allow_from_deprecated_csp_covers_it")
    assert result.severity is Severity.LOW
    assert result.cvss_score == 2.0


@pytest.mark.asyncio
async def test_hdr010_does_not_fire_when_the_header_is_absent() -> None:
    """That is HDR-003's finding."""
    assert_passed(await run(WeakXFrameOptions(), ctx({})))


# ══════════════════════════════════════════════════════════════════════
# HDR-011 — Weak Referrer-Policy
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr011_reports_unsafe_url() -> None:
    result = await run(WeakReferrerPolicy(), ctx({"Referrer-Policy": "unsafe-url"}))

    assert_failed(result, detail_code="full_url_disclosed")
    assert result.severity is Severity.LOW


@pytest.mark.asyncio
async def test_hdr011_judges_the_last_recognised_token() -> None:
    """The specification's fallback list: the LAST value the browser understands wins.

    Reading only the first token would judge the fallback and report a correctly
    configured site.
    """
    result = await run(
        WeakReferrerPolicy(),
        ctx({"Referrer-Policy": "no-referrer, unsafe-url"}),
    )

    assert_failed(result, detail_code="full_url_disclosed")
    assert any(item.observed == "unsafe-url" for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr011_accepts_a_strict_value_at_the_end_of_a_list() -> None:
    """FALSE POSITIVE PREVENTION: the mirror of the previous case."""
    assert_passed(
        await run(
            WeakReferrerPolicy(),
            ctx({"Referrer-Policy": "unsafe-url, strict-origin-when-cross-origin"}),
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "value",
    ["no-referrer", "same-origin", "strict-origin", "origin", "no-referrer-when-downgrade"],
)
async def test_hdr011_accepts_every_policy_that_withholds_the_path(value: str) -> None:
    """Flagging `origin` or `no-referrer-when-downgrade` would flag a preference."""
    assert_passed(await run(WeakReferrerPolicy(), ctx({"Referrer-Policy": value})))


@pytest.mark.asyncio
async def test_hdr011_reports_an_unrecognized_value_as_ineffective() -> None:
    """Edge case: the browser falls back to its own default, so this is not a leak."""
    result = await run(WeakReferrerPolicy(), ctx({"Referrer-Policy": "no-refferer"}))

    assert_failed(result, detail_code="unrecognized_value")


@pytest.mark.asyncio
async def test_hdr011_does_not_fire_when_the_header_is_absent() -> None:
    assert_passed(await run(WeakReferrerPolicy(), ctx({})))


# ══════════════════════════════════════════════════════════════════════
# HDR-012 — Weak Permissions-Policy
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr012_reports_a_wildcard_allowlist() -> None:
    result = await run(WeakPermissionsPolicy(), ctx({"Permissions-Policy": "camera=*"}))

    assert_failed(result, detail_code="wildcard_allowlist")
    assert result.severity is Severity.LOW
    assert any(item.observed == "camera=*" for item in result.evidence)


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["camera=()", "camera=(self)", 'camera=(self "https://a.test")'])
async def test_hdr012_accepts_restricted_allowlists(value: str) -> None:
    assert_passed(await run(WeakPermissionsPolicy(), ctx({"Permissions-Policy": value})))


@pytest.mark.asyncio
async def test_hdr012_does_not_report_a_feature_the_header_omits() -> None:
    """FALSE POSITIVE PREVENTION: absent means "browser default", not "weak".

    Reporting absent features would mean reporting every site with a
    Permissions-Policy for every feature it did not list — most features on most
    sites.
    """
    assert_passed(await run(WeakPermissionsPolicy(), ctx({"Permissions-Policy": "camera=()"})))


@pytest.mark.asyncio
async def test_hdr012_reports_each_over_permissive_feature() -> None:
    result = await run(
        WeakPermissionsPolicy(),
        ctx({"Permissions-Policy": "camera=*, microphone=*, geolocation=(self)"}),
    )

    assert_failed(result)
    observed = {item.observed for item in result.evidence}
    assert "camera=*" in observed
    assert "microphone=*" in observed
    assert "geolocation=*" not in observed


@pytest.mark.asyncio
async def test_hdr012_does_not_fire_when_the_header_is_absent() -> None:
    assert_passed(await run(WeakPermissionsPolicy(), ctx({})))


@pytest.mark.asyncio
async def test_hdr012_does_not_judge_feature_policy() -> None:
    """Its syntax differs and it is obsolete; HDR-016 reports its presence."""
    assert_passed(await run(WeakPermissionsPolicy(), ctx({"Feature-Policy": "camera *"})))


# ══════════════════════════════════════════════════════════════════════
# HDR-013 — Missing COOP
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr013_reports_absent_header() -> None:
    assert_failed(await run(MissingCOOP(), ctx({})), detail_code="header_absent")


@pytest.mark.asyncio
async def test_hdr013_accepts_same_origin_allow_popups() -> None:
    """FALSE POSITIVE PREVENTION: the correct setting for OAuth and payment flows.

    Requiring bare `same-origin` would tell such a site to break its own login.
    """
    assert_passed(
        await run(
            MissingCOOP(),
            ctx({"Cross-Origin-Opener-Policy": "same-origin-allow-popups"}),
        )
    )


@pytest.mark.asyncio
async def test_hdr013_names_an_explicit_opt_out() -> None:
    """A customer who chose `unsafe-none` should see the scanner read their choice."""
    result = await run(MissingCOOP(), ctx({"Cross-Origin-Opener-Policy": "unsafe-none"}))

    assert_failed(result, detail_code="explicit_unsafe_none")


@pytest.mark.asyncio
async def test_hdr013_skipped_on_a_non_html_response() -> None:
    """COOP governs browsing contexts, which a JSON response does not have."""
    result = await run(MissingCOOP(), ctx({}, html=""))

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "no_html_body"


# ══════════════════════════════════════════════════════════════════════
# HDR-014 — Missing COEP
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr014_reports_only_incomplete_isolation() -> None:
    """Fires when COOP is same-origin and COEP is absent — isolation intended,
    inactive."""
    result = await run(MissingCOEP(), ctx({"Cross-Origin-Opener-Policy": "same-origin"}))

    assert_failed(result, detail_code="isolation_incomplete")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None


@pytest.mark.asyncio
async def test_hdr014_silent_without_coop() -> None:
    """FALSE POSITIVE PREVENTION, AND THE MOST IMPORTANT ONE IN THIS FILE.

    `require-corp` refuses every cross-origin resource that has not opted in —
    fonts, embeds, analytics, ad tags. Recommending it to every site would break
    sites, and a scanner whose advice breaks sites will not be followed twice.
    """
    assert_passed(await run(MissingCOEP(), ctx({})))


@pytest.mark.asyncio
async def test_hdr014_silent_for_allow_popups() -> None:
    """`same-origin-allow-popups` is incompatible with isolation by design, so the
    site chose popups rather than half-configuring isolation."""
    assert_passed(
        await run(
            MissingCOEP(),
            ctx({"Cross-Origin-Opener-Policy": "same-origin-allow-popups"}),
        )
    )


@pytest.mark.asyncio
async def test_hdr014_accepts_credentialless() -> None:
    """It achieves isolation without requiring every resource to opt in, and is the
    better choice for most sites."""
    assert_passed(
        await run(
            MissingCOEP(),
            ctx(
                {
                    "Cross-Origin-Opener-Policy": "same-origin",
                    "Cross-Origin-Embedder-Policy": "credentialless",
                }
            ),
        )
    )


# ══════════════════════════════════════════════════════════════════════
# HDR-015 — Missing CORP
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr015_reports_absent_header_as_info() -> None:
    result = await run(MissingCORP(), ctx({}))

    assert_failed(result, detail_code="header_absent")
    assert result.severity is Severity.INFO
    assert result.cvss_score is None


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["same-origin", "same-site"])
async def test_hdr015_accepts_restrictive_values(value: str) -> None:
    assert_passed(await run(MissingCORP(), ctx({"Cross-Origin-Resource-Policy": value})))


@pytest.mark.asyncio
async def test_hdr015_accepts_an_explicit_cross_origin() -> None:
    """FALSE POSITIVE PREVENTION: a CDN or public asset host needs this.

    It is the header doing its job by explicitly permitting what should be
    permitted.
    """
    assert_passed(await run(MissingCORP(), ctx({"Cross-Origin-Resource-Policy": "cross-origin"})))


# ══════════════════════════════════════════════════════════════════════
# HDR-016 — Deprecated headers
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_hdr016_reports_x_xss_protection() -> None:
    result = await run(
        DeprecatedSecurityHeaders(),
        ctx({"X-XSS-Protection": "1; mode=block"}),
    )

    assert_failed(result, detail_code="deprecated_headers_present")
    assert result.severity is Severity.LOW
    assert result.cvss_score is None
    assert any("Content-Security-Policy" in (item.expected or "") for item in result.evidence)


@pytest.mark.asyncio
async def test_hdr016_accepts_x_xss_protection_zero() -> None:
    """FALSE POSITIVE PREVENTION: `0` is the documented way to disable the auditor
    and is what current hardening guides recommend. Reporting it would report the
    fix as the problem."""
    assert_passed(await run(DeprecatedSecurityHeaders(), ctx({"X-XSS-Protection": "0"})))


@pytest.mark.asyncio
async def test_hdr016_reports_all_of_them_in_one_finding() -> None:
    """They arrive together from one copied snippet; four findings would pad the
    report without adding information."""
    result = await run(
        DeprecatedSecurityHeaders(),
        ctx(
            {
                "X-XSS-Protection": "1; mode=block",
                "Public-Key-Pins": 'pin-sha256="abc="; max-age=5184000',
                "Expect-CT": "max-age=86400, enforce",
                "Feature-Policy": "camera 'none'",
            }
        ),
    )

    assert_failed(result)
    subjects = {item.subject for item in result.evidence}
    assert "X-Xss-Protection" in subjects or "X-XSS-Protection" in subjects
    assert "Public-Key-Pins" in subjects
    assert "Expect-Ct" in subjects or "Expect-CT" in subjects
    assert "Feature-Policy" in subjects


@pytest.mark.asyncio
async def test_hdr016_passes_when_none_are_present() -> None:
    assert_passed(await run(DeprecatedSecurityHeaders(), ctx({})))


# ══════════════════════════════════════════════════════════════════════
# Parsers
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    ("value", "max_age", "subdomains", "preload"),
    [
        ("max-age=31536000; includeSubDomains; preload", 31536000, True, True),
        ("max-age=0", 0, False, False),
        ('max-age="300"', 300, False, False),
        ("MAX-AGE=100; INCLUDESUBDOMAINS", 100, True, False),
        ("includeSubDomains", None, True, False),
        ("", None, False, False),
    ],
)
def test_parse_hsts(value: str, max_age: int | None, subdomains: bool, preload: bool) -> None:
    policy = parse_hsts(value)

    assert policy is not None
    assert policy.max_age == max_age
    assert policy.include_subdomains is subdomains
    assert policy.preload is preload


def test_parse_hsts_distinguishes_zero_from_absent() -> None:
    """`max-age=0` is a valid instruction; `None` is a parse failure."""
    assert parse_hsts("max-age=0").max_age == 0
    assert parse_hsts("nonsense").max_age is None
    assert parse_hsts(None) is None


def test_parse_hsts_is_effective() -> None:
    assert parse_hsts("max-age=1").is_effective is True
    assert parse_hsts("max-age=0").is_effective is False
    assert parse_hsts("garbage").is_effective is False


def test_parse_csp_keeps_the_first_duplicate_directive() -> None:
    """Browsers ignore later duplicates (CSP §8.1). Keeping the last would judge a
    policy no browser enforces."""
    policy = parse_csp("script-src 'self'; script-src 'unsafe-inline'")

    assert policy is not None
    assert policy.sources("script-src") == ("'self'",)


def test_parse_csp_models_the_default_src_fallback() -> None:
    """A policy of `default-src 'self'` DOES restrict scripts."""
    policy = parse_csp("default-src 'self'")

    assert policy is not None
    assert policy.effective_sources("script-src") == ("'self'",)
    assert policy.has("script-src") is False


def test_parse_csp_tolerates_malformed_input() -> None:
    """Total by design: a parser that raised would turn an odd header into an
    ERROR result, silently disabling the check for that site."""
    for value in ("", ";;;", "   ", "script-src", "no-semicolons here"):
        assert parse_csp(value) is not None


def test_parse_permissions_policy_forms() -> None:
    policy = parse_permissions_policy(
        'camera=(), microphone=*, geolocation=(self "https://a.test")'
    )

    assert policy is not None
    assert policy.features["camera"] == ()
    assert policy.features["microphone"] == ("*",)
    assert policy.is_restricted("camera") is True
    assert policy.is_restricted("microphone") is False
    assert policy.is_restricted("geolocation") is True
    assert policy.is_restricted("payment") is False, "absent is not restricted"


def test_split_list_lowercases_and_strips() -> None:
    assert split_list(" A , b ,, C ") == ("a", "b", "c")
    assert split_list(None) == ()
    assert split_list("") == ()


# ══════════════════════════════════════════════════════════════════════
# Catalog parity — the test that makes two copies of one fact safe
# ══════════════════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def catalog() -> dict[str, dict]:
    return {row["rule_id"]: row for row in SECURITY_CHECKS}


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_catalog_parity(rule_class: type[BaseRule], catalog: dict[str, dict]) -> None:
    """Every rule agrees with its `security_checks` row.

    THIS IS WHY THE METADATA MAY LIVE IN TWO PLACES. The seed table cannot be
    derived from the registry — it holds rows for 48 rules of which 16 have
    detectors — so the two representations are bound by assertion instead. Without
    this test, a rule could report Medium while the catalog and every report
    template said High, and nothing would notice.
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
    assert row["version"] == rule_class.version


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_implemented_rules_are_production_in_the_catalog(
    rule_class: type[BaseRule], catalog: dict[str, dict]
) -> None:
    """A DRAFT catalog row for a rule that runs would misreport the catalog.

    The registry decides execution; the catalog is what the API reports as
    available. They must agree, or a customer sees a check listed as unavailable
    while it is producing their findings.
    """
    assert catalog[rule_class.rule_id]["status"] is RuleStatus.PRODUCTION
    assert rule_class.status is RuleStatus.PRODUCTION


@pytest.mark.parametrize("rule_class", ALL_RULES, ids=lambda r: r.rule_id)
def test_every_rule_has_a_published_article(rule_class: type[BaseRule]) -> None:
    """SCANNER_CATALOG.md §12: exactly one Knowledge Base entry per rule.

    A rule citing a missing article produces a finding with no remediation — it
    tells a customer they have a problem and nothing about fixing it.
    """
    by_kb_id = {article["kb_id"]: article for article in KNOWLEDGE_BASE_ARTICLES}

    article = by_kb_id.get(rule_class.knowledge_base_id)
    assert article is not None, f"{rule_class.rule_id} cites missing {rule_class.knowledge_base_id}"
    assert article["rule_id"] == rule_class.rule_id
    assert article["remediation"], "an article without remediation is not actionable"


def test_knowledge_base_ids_follow_the_documented_scheme() -> None:
    """§12 maps `HDR-001 -> KB-HDR-001`."""
    for rule_class in ALL_RULES:
        assert rule_class.knowledge_base_id == f"KB-{rule_class.rule_id}"


# ══════════════════════════════════════════════════════════════════════
# Pack registration
# ══════════════════════════════════════════════════════════════════════


def test_the_pack_registers_every_rule() -> None:
    """`load_all()` is what application and worker startup call."""
    from app.scanners.rule_engine import registry

    load_all(freeze=False)

    for rule_class in ALL_RULES:
        assert rule_class.rule_id in registry, f"{rule_class.rule_id} did not register"


def test_load_all_is_idempotent() -> None:
    """A duplicate registration is fatal (§8), and both the FastAPI lifespan and a
    Celery worker call this without knowing whether the other did."""
    first = load_all(freeze=False)
    second = load_all(freeze=False)

    assert first == second


def test_missing_and_weak_rules_are_adjacent_in_execution_order() -> None:
    """A report should read in the order a customer would fix things."""
    from app.scanners.rule_engine import registry

    load_all(freeze=False)
    order = [
        r.rule_id for r in registry.rules_for_scan(categories=[RuleCategory.HTTP_SECURITY_HEADERS])
    ]

    for missing, weak in (
        ("HDR-001", "HDR-009"),
        ("HDR-003", "HDR-010"),
        ("HDR-005", "HDR-011"),
        ("HDR-006", "HDR-012"),
    ):
        assert order.index(weak) == order.index(missing) + 1, f"{missing} then {weak}"


def test_no_rule_can_issue_a_request() -> None:
    """ADR-006 — passive only — held structurally rather than by review.

    A rule receives a context and returns a verdict. If any rule acquired a
    client, it would bypass the shared client's per-hop SSRF revalidation, its
    rate limiting, and its bounded reads.

    Applied to CODE, not prose. These modules discuss cross-origin requests at
    length, and a substring scan over the raw file flags that discussion as a
    network call — see `tests/helpers.executable_source`.
    """
    forbidden = (
        "httpx",
        "scannerhttpclient",
        "aiohttp",
        "urllib",
        "socket",
        "import requests",
        "await client",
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


def test_no_rule_touches_the_database() -> None:
    """ADR-010 — findings immutable — held the same way.

    A rule returns a `RuleResult`; the Findings Engine writes. A rule holding a
    session could update a finding that is supposed to be a permanent record.
    """
    # NARROW, AND DELIBERATELY SO. `select(` and `repository` were in this list and
    # produced a false positive: FIL-008's regex for a manifest's registry URL
    # contains the word "repository", which is a package-manifest key and not a
    # data-access layer. A test that flags a legitimate string literal teaches
    # people to edit the test, which is how the check stops meaning anything.
    forbidden = (
        "asyncsession",
        "sessionmaker",
        "sqlalchemy",
        "from app.repositories",
        "from app.db",
        "session.execute",
        "session.commit",
    )

    pack = Path(__file__).parent.parent / "app" / "scanners" / "rules"
    offenders = [
        f"{path.name}: {term}"
        for path in sorted(pack.rglob("*.py"))
        for term in forbidden
        if term in executable_source(path)
    ]

    assert not offenders, f"a rule can reach the database: {offenders}"
