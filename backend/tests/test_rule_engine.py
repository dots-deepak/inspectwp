"""Rule engine framework tests — Step 12.

WHAT THESE PROTECT
    The brief names six cases: rule registration, rule discovery, rule
    execution, failed rule isolation, execution order, timeout handling. Each
    is covered.

    Beyond them, the properties that make a scan's output trustworthy:

      * a duplicate rule id or slug is FATAL, because a shadowed rule is a
        security check that stops running with no signal (§8)
      * a broken rule produces an ERROR result, never a pass — a crashed check
        must not read as a clean bill of health (§17)
      * a skipped rule is not a pass either, or the score inflates
      * `CancelledError` propagates, so cancelling a scan cancels it
      * a FAILED result without evidence is refused at construction (§15)
      * execution order comes from §12's category table, never from import
        order
      * no code in the engine names a header or a WordPress path — the §2
        separation test, applied to the source with prose stripped

NO REAL RULES ARE USED
    Every rule here is a fixture defined in this file. If these tests needed a
    real rule they would be testing Step 13, and a change to an HDR rule would
    break the engine's test suite — which is the coupling this whole package
    exists to prevent.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from app.models.enums import Confidence, RuleCategory, RuleStatus, Severity
from app.scanners.http.headers import Headers
from app.scanners.http.request import HTTPMethod, HTTPRequest
from app.scanners.http.response import HTTPResponse
from app.scanners.rule_engine import (
    BaseRule,
    Evidence,
    RuleContext,
    RuleEngine,
    RuleExecutor,
    RuleOutcome,
    RuleRegistrationError,
    RuleRegistry,
    RuleResult,
    RuleValidationError,
)
from tests.helpers import executable_source

# ══════════════════════════════════════════════════════════════════════
# Fixtures
# ══════════════════════════════════════════════════════════════════════


def build_context(
    *,
    headers: dict[str, str] | None = None,
    url: str = "https://example.com/",
    with_response: bool = True,
    html: str = "<html></html>",
) -> RuleContext:
    """A context around a synthetic response.

    Built through `from_response` rather than by hand, so the convenience views
    are populated the same way production populates them — a test that set
    `headers=` directly would pass even if `from_response` stopped copying it.
    """
    response = None
    if with_response:
        response = HTTPResponse(
            request=HTTPRequest(method=HTTPMethod.GET, url=url),
            status_code=200,
            headers=Headers(headers or {}),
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


class _BaseFixtureRule(BaseRule):
    """Shared metadata so each fixture declares only what it is testing.

    Carries the SCANNER_CATALOG.md §8 mappings `validate()` requires — OWASP, CWE
    and a Knowledge Base id — because every rule must, and a fixture that omitted
    them would be testing a class the registry refuses.
    """

    category = RuleCategory.SECURITY_BEST_PRACTICES
    severity = Severity.LOW
    version = "1.0.0"
    knowledge_base_id = "KB-TST-000"
    owasp = ("A05:2021",)
    cwe = ("CWE-16",)


class AlwaysPasses(_BaseFixtureRule):
    rule_id = "TST-001"
    slug = "always_passes"
    rule_name = "Always Passes"

    async def detect(self, context: RuleContext) -> RuleResult | None:
        return None


class AlwaysFails(_BaseFixtureRule):
    rule_id = "TST-002"
    slug = "always_fails"
    rule_name = "Always Fails"
    severity = Severity.HIGH
    knowledge_base_id = "KB-TST-002"

    async def detect(self, context: RuleContext) -> RuleResult | None:
        return self.fail(
            Evidence(subject="fixture", observed="bad", expected="good"),
            detail_code="fixture_failure",
        )


class AlwaysRaises(_BaseFixtureRule):
    rule_id = "TST-003"
    slug = "always_raises"
    rule_name = "Always Raises"

    async def detect(self, context: RuleContext) -> RuleResult | None:
        raise RuntimeError("the response body was <secret-token-in-page>")


class NeverFinishes(_BaseFixtureRule):
    rule_id = "TST-004"
    slug = "never_finishes"
    rule_name = "Never Finishes"
    timeout_seconds = 0.05

    async def detect(self, context: RuleContext) -> RuleResult | None:
        await asyncio.sleep(10)
        return None


class HttpsOnly(_BaseFixtureRule):
    rule_id = "TST-005"
    slug = "https_only"
    rule_name = "HTTPS Only"
    requires_https = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        return self.fail(Evidence(subject="fixture"), detail_code="ran")


class Disabled(_BaseFixtureRule):
    rule_id = "TST-006"
    slug = "disabled_rule"
    rule_name = "Disabled"
    enabled = False

    async def detect(self, context: RuleContext) -> RuleResult | None:
        return None


class DraftStatus(_BaseFixtureRule):
    rule_id = "TST-007"
    slug = "draft_rule"
    rule_name = "Draft"
    status = RuleStatus.DRAFT

    async def detect(self, context: RuleContext) -> RuleResult | None:
        return None


@pytest.fixture
def registry() -> RuleRegistry:
    """An ISOLATED registry.

    Never the process-wide one: a test registering a fixture rule globally
    would leak it into every later test, and in the worst case into a scan.
    """
    return RuleRegistry()


# ══════════════════════════════════════════════════════════════════════
# Rule registration — §8
# ══════════════════════════════════════════════════════════════════════


def test_registers_a_valid_rule(registry: RuleRegistry) -> None:
    registry.register(AlwaysPasses)

    assert len(registry) == 1
    assert "TST-001" in registry
    assert registry.get("TST-001") is registry.get_by_slug("always_passes")


def test_registers_one_shared_instance(registry: RuleRegistry) -> None:
    """Rules are stateless (§1), so one instance serves every scan."""
    registry.register(AlwaysPasses)

    assert registry.get("TST-001") is registry.get("TST-001")


def test_duplicate_id_is_fatal(registry: RuleRegistry) -> None:
    """A shadowed rule is a check that stops running with no signal."""

    class Clashing(_BaseFixtureRule):
        rule_id = "TST-001"
        slug = "different_slug"
        rule_name = "Clashing"

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    registry.register(AlwaysPasses)

    with pytest.raises(RuleRegistrationError, match="Duplicate rule id"):
        registry.register(Clashing)

    # The original survives; the duplicate did not partially register.
    assert registry.get("TST-001") is not None
    assert type(registry.get("TST-001")) is AlwaysPasses
    assert registry.get_by_slug("different_slug") is None


def test_duplicate_slug_is_fatal(registry: RuleRegistry) -> None:
    class Clashing(_BaseFixtureRule):
        rule_id = "TST-999"
        slug = "always_passes"
        rule_name = "Clashing"

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    registry.register(AlwaysPasses)

    with pytest.raises(RuleRegistrationError, match="Duplicate rule slug"):
        registry.register(Clashing)

    assert "TST-999" not in registry


@pytest.mark.parametrize(
    ("attribute", "value", "expected"),
    [
        ("rule_id", "", "rule_id"),
        ("slug", "", "slug"),
        ("rule_name", "", "rule_name"),
        ("version", "", "version"),
        ("category", None, "category"),
        ("severity", None, "severity"),
        ("slug", "Not-A-Slug", "slug"),
        ("timeout_seconds", 0, "timeout_seconds"),
        # SCANNER_CATALOG.md §8's standards mappings and §12's article. Required
        # because a finding without an article is one a customer cannot act on,
        # and it reaches them looking exactly like one they can.
        ("knowledge_base_id", None, "knowledge_base_id"),
        ("cwe", (), "cwe"),
        ("owasp", (), "owasp"),
        ("cvss", 11.0, "cvss"),
        ("cvss", -1.0, "cvss"),
    ],
)
def test_malformed_metadata_is_rejected(
    registry: RuleRegistry, attribute: str, value: object, expected: str
) -> None:
    """§8 "Validate manifests" — at import, naming the field that is wrong."""
    namespace = {
        "rule_id": "TST-100",
        "slug": "valid_slug",
        "rule_name": "Valid",
        "category": RuleCategory.SECURITY_BEST_PRACTICES,
        "severity": Severity.LOW,
        "version": "1.0.0",
        "knowledge_base_id": "KB-TST-100",
        "owasp": ("A05:2021",),
        "cwe": ("CWE-16",),
        "detect": AlwaysPasses.detect,
        attribute: value,
    }
    broken = type("Broken", (BaseRule,), namespace)

    with pytest.raises(RuleValidationError, match=expected):
        registry.register(broken)


def test_info_rules_may_omit_the_owasp_mapping(registry: RuleRegistry) -> None:
    """The Top 10 categorises WEAKNESSES.

    An informational observation is not one, so forcing a mapping would mean
    inventing a classification — worse than recording none. HDR-014 and HDR-015
    rely on this.
    """

    class InfoRule(_BaseFixtureRule):
        rule_id = "TST-102"
        slug = "info_rule"
        rule_name = "Info"
        severity = Severity.INFO
        owasp = ()

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    registry.register(InfoRule)

    assert "TST-102" in registry


def test_a_non_info_rule_may_not_omit_owasp(registry: RuleRegistry) -> None:
    """The mirror of the previous test — the exemption is scoped to INFO."""

    class LowRule(_BaseFixtureRule):
        rule_id = "TST-103"
        slug = "low_rule"
        rule_name = "Low"
        severity = Severity.LOW
        owasp = ()

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    with pytest.raises(RuleValidationError, match="owasp"):
        registry.register(LowRule)


def test_wrong_enum_type_is_rejected(registry: RuleRegistry) -> None:
    """A string severity would silently break comparisons against `Severity`."""

    class StringSeverity(_BaseFixtureRule):
        rule_id = "TST-101"
        slug = "string_severity"
        rule_name = "String Severity"
        severity = "high"  # type: ignore[assignment]

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    with pytest.raises(RuleValidationError, match="must be a Severity"):
        registry.register(StringSeverity)


def test_frozen_registry_refuses_registration(registry: RuleRegistry) -> None:
    """A scan's rule set must be a property of the deployed version."""
    registry.register(AlwaysPasses)
    registry.freeze()

    assert registry.is_frozen
    with pytest.raises(RuleRegistrationError, match="frozen"):
        registry.register(AlwaysFails)


def test_manifest_matches_section_seven_shape(registry: RuleRegistry) -> None:
    """§7's field names, generated rather than hand-written."""
    registry.register(AlwaysFails)

    manifest = registry.manifest()[0]

    assert manifest["id"] == "TST-002"
    assert manifest["slug"] == "always_fails"
    assert manifest["name"] == "Always Fails"
    assert manifest["category"] == RuleCategory.SECURITY_BEST_PRACTICES.value
    assert manifest["severity"] == Severity.HIGH.value
    assert manifest["enabled"] is True
    assert manifest["version"] == "1.0.0"


# ══════════════════════════════════════════════════════════════════════
# Rule discovery and selection
# ══════════════════════════════════════════════════════════════════════


def test_disabled_rules_do_not_run(registry: RuleRegistry) -> None:
    """§8: "Skip disabled rules." Still listed, so an operator can see them."""
    registry.register(AlwaysPasses)
    registry.register(Disabled)

    assert len(registry.all_rules()) == 2
    assert [r.rule_id for r in registry.rules_for_scan()] == ["TST-001"]


def test_non_production_rules_do_not_run(registry: RuleRegistry) -> None:
    """A DRAFT rule's false-positive rate is unknown."""
    registry.register(AlwaysPasses)
    registry.register(DraftStatus)

    assert [r.rule_id for r in registry.rules_for_scan()] == ["TST-001"]


def test_verification_scan_selects_only_named_rules(registry: RuleRegistry) -> None:
    """§18: "Runs only the rules associated with selected findings.\" """
    registry.register(AlwaysPasses)
    registry.register(AlwaysFails)

    selected = registry.rules_for_scan(rule_ids=["TST-002"])

    assert [r.rule_id for r in selected] == ["TST-002"]


def test_verification_scan_tolerates_a_retired_rule(registry: RuleRegistry) -> None:
    """One retired rule must not fail a rescan of four others."""
    registry.register(AlwaysFails)

    selected = registry.rules_for_scan(rule_ids=["TST-002", "GONE-001"])

    assert [r.rule_id for r in selected] == ["TST-002"]


def test_category_filter(registry: RuleRegistry) -> None:
    class Headerish(_BaseFixtureRule):
        rule_id = "TST-200"
        slug = "categorised"
        rule_name = "Categorised"
        category = RuleCategory.DNS

        async def detect(self, context: RuleContext) -> RuleResult | None:
            return None

    registry.register(AlwaysPasses)
    registry.register(Headerish)

    selected = registry.rules_for_scan(categories=[RuleCategory.DNS])

    assert [r.rule_id for r in selected] == ["TST-200"]
    assert registry.categories() == [
        RuleCategory.DNS,
        RuleCategory.SECURITY_BEST_PRACTICES,
    ]


def test_summary_counts(registry: RuleRegistry) -> None:
    registry.register(AlwaysPasses)
    registry.register(Disabled)

    assert registry.summary() == {
        "total": 2,
        "runnable": 1,
        "disabled": 1,
        "categories": 1,
    }


def test_discover_imports_a_package(registry: RuleRegistry) -> None:
    """§6's per-rule modules, registered by importing them."""
    import app.scanners.rule_engine as package

    # The engine package holds no rules by design, so discovery over it finds
    # none. The assertion that matters is that walking a package is safe and
    # returns a count rather than raising.
    assert registry.discover(package) == 0


# ══════════════════════════════════════════════════════════════════════
# Execution order — §12
# ══════════════════════════════════════════════════════════════════════


def test_execution_order_follows_category_not_import_order(
    registry: RuleRegistry,
) -> None:
    """§12: DNS, SSL, Headers, Cookies, ... regardless of registration order."""

    def make(rule_id: str, slug: str, category: RuleCategory) -> type[BaseRule]:
        return type(
            slug,
            (_BaseFixtureRule,),
            {
                "rule_id": rule_id,
                "slug": slug,
                "rule_name": slug,
                "category": category,
                "detect": AlwaysPasses.detect,
            },
        )

    # Registered in deliberately reverse order.
    registry.register(make("TST-304", "info_rule", RuleCategory.INFORMATION_DISCLOSURE))
    registry.register(make("TST-303", "cookie_rule", RuleCategory.COOKIES))
    registry.register(make("TST-302", "header_rule", RuleCategory.HTTP_SECURITY_HEADERS))
    registry.register(make("TST-301", "ssl_rule", RuleCategory.SSL_TLS))
    registry.register(make("TST-300", "dns_rule", RuleCategory.DNS))

    order = [r.slug for r in registry.rules_for_scan()]

    assert order == [
        "dns_rule",
        "ssl_rule",
        "header_rule",
        "cookie_rule",
        "info_rule",
    ]


def test_priority_breaks_ties_within_a_category(registry: RuleRegistry) -> None:
    def make(rule_id: str, slug: str, priority: int) -> type[BaseRule]:
        return type(
            slug,
            (_BaseFixtureRule,),
            {
                "rule_id": rule_id,
                "slug": slug,
                "rule_name": slug,
                "category": RuleCategory.HTTP_SECURITY_HEADERS,
                "priority": priority,
                "detect": AlwaysPasses.detect,
            },
        )

    registry.register(make("TST-401", "late", 90))
    registry.register(make("TST-400", "early", 10))

    assert [r.slug for r in registry.rules_for_scan()] == ["early", "late"]


def test_ordering_is_total(registry: RuleRegistry) -> None:
    """Same category, same priority — rule id decides, not insertion order."""

    def make(rule_id: str, slug: str) -> type[BaseRule]:
        return type(
            slug,
            (_BaseFixtureRule,),
            {
                "rule_id": rule_id,
                "slug": slug,
                "rule_name": slug,
                "detect": AlwaysPasses.detect,
            },
        )

    registry.register(make("TST-502", "c"))
    registry.register(make("TST-500", "a"))
    registry.register(make("TST-501", "b"))

    assert [r.rule_id for r in registry.rules_for_scan()] == [
        "TST-500",
        "TST-501",
        "TST-502",
    ]


# ══════════════════════════════════════════════════════════════════════
# Rule execution
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_none_becomes_a_pass() -> None:
    """§9: "Finding or None". A rule never writes its own pass."""
    result = await AlwaysPasses().execute(build_context())

    assert result.outcome is RuleOutcome.PASSED
    assert result.rule_id == "TST-001"
    assert result.is_finding is False


@pytest.mark.asyncio
async def test_failure_carries_metadata_from_the_rule() -> None:
    result = await AlwaysFails().execute(build_context())

    assert result.outcome is RuleOutcome.FAILED
    assert result.is_finding is True
    assert result.severity is Severity.HIGH
    assert result.confidence is Confidence.HIGH
    assert result.knowledge_base_id == "KB-TST-002"
    assert result.detail_code == "fixture_failure"
    assert len(result.evidence) == 1


@pytest.mark.asyncio
async def test_failure_without_evidence_is_refused() -> None:
    """§15: "Every finding requires evidence.\" """
    with pytest.raises(ValueError, match="no evidence"):
        RuleResult.failed("TST-XXX", severity=Severity.LOW, evidence=[])


@pytest.mark.asyncio
async def test_missing_response_skips_rather_than_fails() -> None:
    """Reporting an absent header on an unreachable site is a false positive."""
    result = await AlwaysFails().execute(build_context(with_response=False))

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "no_response"
    assert result.is_finding is False
    assert result.counts_as_executed is False


@pytest.mark.asyncio
async def test_declared_precondition_skips_the_rule() -> None:
    """A rule cannot forget a precondition it declares rather than checks."""
    result = await HttpsOnly().execute(build_context(url="http://example.com/"))

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_https"


@pytest.mark.asyncio
async def test_https_is_read_from_the_final_url() -> None:
    """A site that redirects http → https is serving HTTPS."""
    response = HTTPResponse(
        request=HTTPRequest(method=HTTPMethod.GET, url="http://example.com/"),
        status_code=200,
        headers=Headers(),
        body="",
        final_url="https://example.com/",
    )
    context = RuleContext.from_response(
        scan_id=uuid4(),
        website_id=uuid4(),
        target_url="http://example.com/",
        normalized_domain="example.com",
        response=response,
    )

    assert context.is_https is True
    assert (await HttpsOnly().execute(context)).outcome is RuleOutcome.FAILED


@pytest.mark.asyncio
async def test_applies_to_can_skip() -> None:
    class Conditional(_BaseFixtureRule):
        rule_id = "TST-600"
        slug = "conditional"
        rule_name = "Conditional"

        def applies_to(self, context: RuleContext) -> bool:
            return False

        async def detect(self, context: RuleContext) -> RuleResult | None:
            raise AssertionError("must not run")

    result = await Conditional().execute(build_context())

    assert result.outcome is RuleOutcome.SKIPPED
    assert result.detail_code == "not_applicable"


@pytest.mark.asyncio
async def test_duration_is_recorded() -> None:
    result = await AlwaysPasses().execute(build_context())

    assert result.duration_ms >= 0


def test_context_is_frozen() -> None:
    """§10: "Rules must never modify it.\" """
    context = build_context()

    with pytest.raises(Exception):  # noqa: B017 - FrozenInstanceError is a dataclass detail
        context.target_url = "https://evil.example/"  # type: ignore[misc]


def test_header_lookup_is_case_insensitive() -> None:
    context = build_context(headers={"Strict-Transport-Security": "max-age=1"})

    assert context.header("strict-transport-security") == "max-age=1"
    assert context.has_header("STRICT-TRANSPORT-SECURITY") is True
    assert context.header("x-absent") is None
    assert context.has_header("x-absent") is False


def test_present_but_empty_header_is_not_absent() -> None:
    """Present-and-useless is a different finding from absent."""
    context = build_context(headers={"X-Frame-Options": ""})

    assert context.has_header("x-frame-options") is True
    assert context.header("x-frame-options") == ""


# ══════════════════════════════════════════════════════════════════════
# Failed rule isolation — §17
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_a_raising_rule_does_not_stop_the_scan() -> None:
    """§17: "A single rule failure must never stop the entire scan.\" """
    report = await RuleExecutor().run(
        [AlwaysPasses(), AlwaysRaises(), AlwaysFails()], build_context()
    )

    assert len(report.results) == 3
    assert report.rules_passed == 1
    assert report.rules_failed == 1
    assert report.rules_errored == 1


@pytest.mark.asyncio
async def test_a_broken_rule_is_not_a_pass() -> None:
    """A crashed check must not read as a clean bill of health."""
    report = await RuleExecutor().run([AlwaysRaises()], build_context())

    result = report.results[0]
    assert result.outcome is RuleOutcome.ERROR
    assert result.is_finding is False
    assert result.counts_as_executed is False
    assert report.rules_passed == 0
    assert report.error_rate == 1.0


@pytest.mark.asyncio
async def test_error_text_does_not_leak_the_response() -> None:
    """The recorded error is the type, not the message.

    `AlwaysRaises` raises with a fragment of a page in its message. That string
    is stored on the scan and shown to the user; a rule that crashed on a page
    must not paste that page into the report.
    """
    report = await RuleExecutor().run([AlwaysRaises()], build_context())

    error = report.results[0].error or ""
    assert "RuntimeError" in error
    assert "secret-token-in-page" not in error


@pytest.mark.asyncio
async def test_cancellation_propagates() -> None:
    """Cancelling a scan must cancel it, not be recorded as a rule failure."""

    class Cancels(_BaseFixtureRule):
        rule_id = "TST-700"
        slug = "cancels"
        rule_name = "Cancels"

        async def detect(self, context: RuleContext) -> RuleResult | None:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await RuleExecutor().run([Cancels()], build_context())


# ══════════════════════════════════════════════════════════════════════
# Timeout handling
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_a_hanging_rule_times_out() -> None:
    report = await RuleExecutor().run([NeverFinishes()], build_context())

    result = report.results[0]
    assert result.outcome is RuleOutcome.ERROR
    assert "exceeded" in (result.error or "")


@pytest.mark.asyncio
async def test_a_timeout_does_not_stop_the_scan() -> None:
    report = await RuleExecutor().run([NeverFinishes(), AlwaysPasses()], build_context())

    assert len(report.results) == 2
    assert report.rules_errored == 1
    assert report.rules_passed == 1


@pytest.mark.asyncio
async def test_timeout_override_applies_to_every_rule() -> None:
    class Slow(_BaseFixtureRule):
        rule_id = "TST-800"
        slug = "slow"
        rule_name = "Slow"
        timeout_seconds = 30.0

        async def detect(self, context: RuleContext) -> RuleResult | None:
            await asyncio.sleep(10)
            return None

    report = await RuleExecutor(timeout_override=0.05).run([Slow()], build_context())

    assert report.results[0].outcome is RuleOutcome.ERROR


# ══════════════════════════════════════════════════════════════════════
# Report arithmetic
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_counts_are_derived_from_the_results() -> None:
    report = await RuleExecutor().run(
        [
            AlwaysPasses(),
            AlwaysFails(),
            AlwaysRaises(),
            HttpsOnly(),  # skipped: the context below is plaintext
        ],
        build_context(url="http://example.com/"),
    )

    summary = report.to_summary()
    assert summary["rules_total"] == 4
    assert summary["rules_passed"] == 1
    assert summary["rules_failed"] == 1
    assert summary["rules_errored"] == 1
    assert summary["rules_skipped"] == 1
    # Executed excludes skipped AND errored: neither evaluated the target.
    assert summary["rules_executed"] == 2
    assert summary["findings"] == 1


@pytest.mark.asyncio
async def test_only_failures_become_findings() -> None:
    report = await RuleExecutor().run(
        [AlwaysPasses(), AlwaysFails(), AlwaysRaises()], build_context()
    )

    assert [f.rule_id for f in report.findings] == ["TST-002"]


def test_evidence_payload_shape() -> None:
    result = RuleResult.failed(
        "TST-002",
        severity=Severity.HIGH,
        evidence=[Evidence(subject="header", observed=None, expected="present")],
        knowledge_base_id="KB-TST-002",
        detail_code="header_absent",
    )

    payload = result.to_evidence_payload()

    assert payload["rule_id"] == "TST-002"
    assert payload["detail_code"] == "header_absent"
    assert payload["confidence"] == "high"
    assert payload["items"][0]["subject"] == "header"
    assert payload["items"][0]["observed"] is None
    assert payload["items"][0]["expected"] == "present"


# ══════════════════════════════════════════════════════════════════════
# Parallel execution — §13
# ══════════════════════════════════════════════════════════════════════


def _delayed_rule(rule_id: str, slug: str, category: RuleCategory, delay: float) -> BaseRule:
    async def detect(self, context):
        await asyncio.sleep(delay)
        return None

    return type(
        slug,
        (_BaseFixtureRule,),
        {
            "rule_id": rule_id,
            "slug": slug,
            "rule_name": slug,
            "category": category,
            "detect": detect,
        },
    )()


@pytest.mark.asyncio
async def test_parallel_results_follow_the_caller_not_the_event_loop() -> None:
    """§2: "Rules must be deterministic." Completion order must not leak in.

    The DNS group sleeps; the header group returns immediately. If group order
    came from `gather` completion, headers would come back first.
    """
    rules = [
        _delayed_rule("TST-900", "dns_slow", RuleCategory.DNS, 0.03),
        _delayed_rule("TST-901", "headers_fast", RuleCategory.HTTP_SECURITY_HEADERS, 0.0),
    ]

    report = await RuleExecutor().run_parallel(rules, build_context())

    assert [r.rule_id for r in report.results] == ["TST-900", "TST-901"]


@pytest.mark.asyncio
async def test_parallel_group_order_is_the_input_order_not_a_re_sort() -> None:
    """The executor does not re-derive §12 order — the registry owns that.

    Passing headers before DNS, which is the reverse of §12, must produce
    headers before DNS. Two places deciding order means neither is
    authoritative, so this pins the executor to following rather than deciding.
    """
    rules = [
        _delayed_rule("TST-911", "headers_first", RuleCategory.HTTP_SECURITY_HEADERS, 0.03),
        _delayed_rule("TST-910", "dns_second", RuleCategory.DNS, 0.0),
    ]

    report = await RuleExecutor().run_parallel(rules, build_context())

    assert [r.rule_id for r in report.results] == ["TST-911", "TST-910"]


@pytest.mark.asyncio
async def test_parallel_groups_actually_overlap() -> None:
    """§13: independent groups run simultaneously.

    Three groups sleeping 60ms each finish in about 60ms together and about
    180ms in sequence. The assertion is loose enough to survive a slow CI box
    and tight enough that a serialized implementation cannot pass it.
    """
    rules = [
        _delayed_rule("TST-920", "group_a", RuleCategory.DNS, 0.06),
        _delayed_rule("TST-921", "group_b", RuleCategory.SSL_TLS, 0.06),
        _delayed_rule("TST-922", "group_c", RuleCategory.COOKIES, 0.06),
    ]

    report = await RuleExecutor().run_parallel(rules, build_context())

    assert report.duration_ms < 150
    assert [r.rule_id for r in report.results] == ["TST-920", "TST-921", "TST-922"]


@pytest.mark.asyncio
async def test_parallel_execution_isolates_failures_too() -> None:
    report = await RuleExecutor().run_parallel([AlwaysRaises(), AlwaysPasses()], build_context())

    assert report.rules_errored == 1
    assert report.rules_passed == 1


# ══════════════════════════════════════════════════════════════════════
# Engine facade — §18
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_full_scan_runs_every_enabled_rule(registry: RuleRegistry) -> None:
    registry.register(AlwaysPasses)
    registry.register(AlwaysFails)
    registry.register(Disabled)

    report = await RuleEngine(rule_registry=registry).run_full_scan(build_context())

    assert len(report.results) == 2


@pytest.mark.asyncio
async def test_verification_scan_runs_only_the_named_rule(
    registry: RuleRegistry,
) -> None:
    registry.register(AlwaysPasses)
    registry.register(AlwaysFails)

    report = await RuleEngine(rule_registry=registry).run_verification_scan(
        build_context(), ["TST-002"]
    )

    assert [r.rule_id for r in report.results] == ["TST-002"]


@pytest.mark.asyncio
async def test_run_dispatches_on_rule_ids(registry: RuleRegistry) -> None:
    registry.register(AlwaysPasses)
    registry.register(AlwaysFails)
    engine = RuleEngine(rule_registry=registry)

    full = await engine.run(build_context())
    verification = await engine.run(build_context(), rule_ids=["TST-001"])

    assert len(full.results) == 2
    assert len(verification.results) == 1


def test_engine_reports_its_rule_count(registry: RuleRegistry) -> None:
    registry.register(AlwaysPasses)
    registry.register(Disabled)

    assert RuleEngine(rule_registry=registry).rule_count() == 1


# ══════════════════════════════════════════════════════════════════════
# The separation test — §2
# ══════════════════════════════════════════════════════════════════════


def test_the_engine_names_no_security_check() -> None:
    """No detection may live in the engine — RULE_ENGINE.md §2.

    A new rule must be addable without touching the engine. The moment a
    detection lives here, that stops being true: the engine acquires a reason
    to change whenever a rule does.

    This is the mechanical form of that promise, applied to the code rather
    than the prose — see `tests/helpers.executable_source`.
    """
    package = Path(__file__).parent.parent / "app" / "scanners" / "rule_engine"
    forbidden = (
        "hsts",
        "strict-transport-security",
        "content-security-policy",
        "x-frame-options",
        "x-content-type-options",
        "referrer-policy",
        "permissions-policy",
        "wp-admin",
        "wp-content",
        "xmlrpc",
        "readme.html",
    )

    offenders: list[str] = []
    for path in sorted(package.glob("*.py")):
        code = executable_source(path)
        offenders.extend(f"{path.name}: {term}" for term in forbidden if term in code)

    assert not offenders, f"Detection logic leaked into the engine: {offenders}"


def test_wordpress_appears_only_as_a_data_slot_and_a_category() -> None:
    """The word is unavoidable in exactly two places, and no others.

    §10 lists "WordPress fingerprint" among the things the context carries, and
    §12 puts WordPress checks in the execution order — so `context.py` declares
    the field and `registry.py` weights `RuleCategory.WORDPRESS`. Neither is a
    detection: one is a slot another module fills, the other is a sort key.

    Pinning the set means a third file acquiring the word is a test failure
    rather than a quiet drift, which is how "no rules in the engine" stops
    being true one edit at a time.
    """
    package = Path(__file__).parent.parent / "app" / "scanners" / "rule_engine"

    naming_it = {
        path.name for path in sorted(package.glob("*.py")) if "wordpress" in executable_source(path)
    }

    assert naming_it == {"context.py", "registry.py"}
