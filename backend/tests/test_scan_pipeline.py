"""Scan pipeline tests — Step 17.

WHAT THESE PROTECT
    Until Step 17 the rule engine was unreachable from a scan: sixteen production
    rules were registered and `ScanOrchestrator._MODULES` was empty, so `POST
    /scans` ran, succeeded, and reported zero findings. These tests protect the
    join, and the properties that make it trustworthy:

      1. THE HOMEPAGE IS FETCHED ONCE, and every rule reads that one response.
      2. AN UNREACHABLE TARGET IS A SCAN THAT STILL RUNS. Rules skip, the module
         succeeds, and the scan says "we could not reach this site" rather than
         failing or — worse — reporting no findings.
      3. COLLECTORS DO NOT RUN AGAINST A HOST THAT JUST REFUSED THE HOMEPAGE.
      4. THE COUNTERS MEAN WHAT THEIR NAMES SAY. `rules_executed` was previously
         the number of scanner MODULES, so a whole scan reported 1.
      5. AN EMPTY MODULE REGISTRY IS A FAILURE MODE, not a quiet zero.

HOW THE NETWORK IS REPLACED
    `httpx.MockTransport`, patched into `ScannerHTTPClient.__aenter__` so the module
    builds its clients exactly as it does in production and only the socket differs.
"""

from __future__ import annotations

import httpx
import pytest

from app.models.enums import Severity
from app.scanners.collectors.budget import MAX_PROBE_REQUESTS_PER_SCAN, RequestBudget
from app.scanners.collectors.dns.collector import APEX_TYPES, DNSCollector
from app.scanners.collectors.dns.records import DNSLookup, DNSSnapshot, DNSStatus
from app.scanners.collectors.error_page import ERROR_PROBE_PATH
from app.scanners.context import ScanContext
from app.scanners.http.client import ScannerHTTPClient
from app.scanners.modules import load_modules
from app.scanners.modules.evidence import EvidenceScanModule
from app.scanners.orchestrator import (
    ModuleResult,
    ScanOrchestrator,
    clear_modules,
    register_module,
    registered_modules,
)
from app.scanners.rule_engine import RuleEngine, RuleRegistry
from app.scanners.rules import load_all
from app.workers.tasks.scan import _severity_counts

BASE = "https://example.com"

CLEAN_PAGE = "<html><head><title>Example</title></head><body><p>hello</p></body></html>"
LEAKY_HEADERS = {
    "Server": "nginx/1.18.0",
    "X-Powered-By": "PHP/7.4.33",
    "Content-Type": "text/html; charset=UTF-8",
}
ENV_BODY = "APP_ENV=production\nDB_PASSWORD=hunter2\n"


@pytest.fixture
def context() -> ScanContext:
    from uuid import uuid4

    return ScanContext(
        scan_id=uuid4(),
        scan_number=1,
        scan_type="full",
        website_id=uuid4(),
        primary_url=BASE,
        normalized_domain="example.com",
        project_id=uuid4(),
        owner_id=uuid4(),
        scanner_version="0.1.0",
        rule_set_version="0.1.0",
        knowledge_base_version="0.1.0",
        score_algorithm_version="0.1.0",
        # Short, so the pacing delay does not make the suite slow. The delay itself
        # is tested in `test_collectors.py`.
        request_timeout_seconds=5,
    )


@pytest.fixture(autouse=True)
def _patch_transport(monkeypatch: pytest.MonkeyPatch):
    """Give every `ScannerHTTPClient` a mock transport and a public resolver.

    Patched at `__aenter__` so the module constructs its own clients — including the
    separate probe client with the smaller read ceiling — exactly as it does in
    production.
    """
    handlers: dict[str, object] = {}

    original = ScannerHTTPClient.__aenter__

    async def patched(self):
        self._resolver = lambda hostname: ["93.184.216.34"]
        await original(self)
        self._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handlers["handler"]),
            follow_redirects=False,
            timeout=httpx.Timeout(5.0),
        )
        return self

    monkeypatch.setattr(ScannerHTTPClient, "__aenter__", patched)

    # Skip the inter-probe pacing so a fourteen-path sweep does not cost two
    # seconds per test. `pace` is patched rather than `delay_seconds`, because
    # `RequestBudget` is a slots dataclass — assigning to the class attribute
    # replaces the slot DESCRIPTOR, after which instances cannot read the field at
    # all. That failed as an AttributeError inside the module rather than as an
    # obvious test error, which is exactly how a mistake in a fixture hides.
    #
    # The pacing behaviour itself is asserted in `test_collectors.py`.
    async def _no_pause(self) -> None:
        return None

    monkeypatch.setattr(RequestBudget, "pace", _no_pause)

    # DNS IS STUBBED. Without this the module resolves `context.normalized_domain`
    # against the real internet on every test in this file — twenty-five live queries
    # each, which is slow, flaky offline, and rude to whatever domain the fixture names.
    #
    # A snapshot with every lookup conclusively ABSENT, so the DNS rules run and report
    # rather than skipping. The rules themselves are tested in `test_rules_dns.py`; what
    # matters here is that the pipeline reaches them.
    async def _stub_dns(self, domain: str, cache=None):
        snapshot = DNSSnapshot(domain=domain, resolver="stub")
        for record_type in (*APEX_TYPES, "DNSKEY"):
            snapshot.add(
                DNSLookup(
                    name=domain,
                    record_type=record_type,
                    status=DNSStatus.NO_RECORDS,
                    resolver="stub",
                )
            )
        return snapshot

    monkeypatch.setattr(DNSCollector, "collect", _stub_dns)
    return handlers


def isolated_engine() -> RuleEngine:
    """An engine over the REAL registry, so the real rules run.

    Not an isolated registry: the point of these tests is that the pipeline reaches
    the rules that are actually registered.
    """
    load_all(freeze=False)
    return RuleEngine()


# ══════════════════════════════════════════════════════════════════════
# EvidenceScanModule
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_module_fetches_the_homepage_once(_patch_transport, context) -> None:
    """§14: "avoid duplicate network calls". Every rule reads one response.

    COUNTS METHOD, SCHEME AND PATH, not the path alone. Step 18 added two probes that
    legitimately target `/`: `OPTIONS /` for the advertised methods, and a `GET` of the
    same path over the OPPOSITE scheme for the HTTPS-enforcement rules. An earlier
    version of this test counted `/` and started failing on those — the assertion was
    too loose, not the module.

    The property that matters is that the homepage itself is fetched once.
    """
    requests: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.scheme, request.url.path))
        return httpx.Response(200, text=CLEAN_PAGE, headers={"Content-Type": "text/html"})

    _patch_transport["handler"] = handler

    await EvidenceScanModule(isolated_engine()).run(context)

    homepage_fetches = [r for r in requests if r == ("GET", "https", "/")]
    assert len(homepage_fetches) == 1, f"the homepage was fetched {len(homepage_fetches)} times"

    # And the two deliberate `/` probes are present and distinct from it.
    assert ("OPTIONS", "https", "/") in requests
    assert ("GET", "http", "/") in requests


@pytest.mark.asyncio
async def test_module_runs_the_error_probe_before_the_file_probes(
    _patch_transport, context
) -> None:
    """The probe's response is the soft-404 baseline every file probe is measured
    against. Running it second would leave the first probes unbaselined."""
    order: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        order.append(request.url.path)
        return httpx.Response(404, text="not found")

    _patch_transport["handler"] = handler

    await EvidenceScanModule(isolated_engine()).run(context)

    assert order[0] == "/"
    assert order[1] == ERROR_PROBE_PATH


@pytest.mark.asyncio
async def test_module_stays_inside_the_request_budget(_patch_transport, context) -> None:
    """One homepage fetch plus at most the ceiling in probes."""
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        return httpx.Response(404, text="nope")

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    probes = result.evidence["probe_budget"]["spent"]
    assert probes <= MAX_PROBE_REQUESTS_PER_SCAN
    assert len(requests) == probes + 1, "one homepage fetch plus the probes"


@pytest.mark.asyncio
async def test_module_produces_findings_from_the_real_rules(_patch_transport, context) -> None:
    """THE TEST THAT PROVES THE PIPELINE IS CONNECTED.

    A leaky response and an exposed `.env` must produce findings from the registered
    rules — INF-002 for the EOL PHP version, FIL-006 for the environment file.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.env":
            return httpx.Response(200, text=ENV_BODY)
        if request.url.path == "/":
            return httpx.Response(200, text=CLEAN_PAGE, headers=LEAKY_HEADERS)
        return httpx.Response(404, text="not found")

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    rule_ids = {finding.rule_id for finding in result.findings}
    assert "INF-002" in rule_ids, "PHP version disclosure was not reported"
    assert "FIL-006" in rule_ids, "the exposed .env was not reported"
    assert result.succeeded is True
    assert result.evidence["reachable"] is True


@pytest.mark.asyncio
async def test_no_finding_carries_the_env_password(_patch_transport, context) -> None:
    """End-to-end containment: the credential must not survive the pipeline."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.env":
            return httpx.Response(200, text=ENV_BODY)
        return httpx.Response(200, text=CLEAN_PAGE, headers=LEAKY_HEADERS)

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    payloads = str([finding.to_evidence_payload() for finding in result.findings])
    assert "hunter2" not in payloads


@pytest.mark.asyncio
async def test_unreachable_target_still_runs_the_rules(_patch_transport, context) -> None:
    """A failed scan and a clean scan look identical to someone reading a count.

    So an unreachable target produces a module that SUCCEEDED, HTTP rules that SKIPPED,
    and a recorded reason — not a failure, and not silence.

    UPDATED IN STEP 19. This asserted `rules_skipped == rules_total`, which stopped being
    true when the DNS pack landed: a domain whose web server is down still has SPF, DMARC
    and DNSSEC records, and its email posture is exactly as reportable. Making DNS
    conditional on reachability would silently drop twelve rules for every site having a
    bad day — so the assertion changed rather than the behaviour.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    assert result.succeeded is True
    assert result.evidence["reachable"] is False
    assert result.evidence["fetch_error"] is not None

    summary = result.evidence["rule_execution"]
    assert summary["rules_total"] > 0, "the rules ran"

    # Every HTTP-dependent rule skipped. A skip must never read as a pass.
    http_results = [
        row for row in result.evidence["results"] if not row["rule_id"].startswith("DNS")
    ]
    assert http_results, "there are HTTP rules registered"
    assert all(row["outcome"] == "skipped" for row in http_results), (
        "an HTTP rule reported without a response"
    )

    # DNS rules are unaffected by an unreachable web server — see the docstring.
    dns_results = [row for row in result.evidence["results"] if row["rule_id"].startswith("DNS")]
    assert dns_results, "the DNS rules are registered"


@pytest.mark.asyncio
async def test_collectors_do_not_run_against_an_unreachable_host(_patch_transport, context) -> None:
    """Fourteen probes against a host that just refused the homepage would be
    fourteen more refusals — pointless load on a server already unwell."""
    attempts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request.url.path)
        raise httpx.ConnectError("refused")

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    # Every attempt was the homepage. There are several because a connection
    # failure is transient and `RetryPolicy` retries it — that is correct, and it
    # is not what this test is about.
    assert set(attempts) == {"/"}, f"a probe was attempted: {sorted(set(attempts))}"
    assert result.evidence["probe_budget"]["spent"] == 0


@pytest.mark.asyncio
async def test_a_soft_404_site_produces_no_file_findings(_patch_transport, context) -> None:
    """THE FALSE POSITIVE THAT WOULD DAMAGE THE PRODUCT MOST.

    A site answering every path with a styled 200 page would otherwise report a
    readable `.env`, `.git/config` and `backup.sql` — three Critical findings on a
    site that has none of them.
    """
    soft = (
        "<!doctype html><html><head><title>Not found</title></head>"
        "<body><h1>We could not find that page</h1></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text=CLEAN_PAGE)
        return httpx.Response(200, text=soft)

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    file_findings = [f for f in result.findings if f.rule_id.startswith("FIL")]
    assert file_findings == [], f"soft 404 produced file findings: {file_findings}"
    assert result.evidence["error_baseline"]["soft_error"] is True


@pytest.mark.asyncio
async def test_module_records_a_per_rule_summary(_patch_transport, context) -> None:
    """A support conversation about "why did this scan report nothing" is answered
    by this record, not by the counters."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=CLEAN_PAGE, headers=LEAKY_HEADERS)

    _patch_transport["handler"] = handler

    result = await EvidenceScanModule(isolated_engine()).run(context)

    results = result.evidence["results"]
    assert len(results) == result.evidence["rule_execution"]["rules_total"]
    assert all({"rule_id", "outcome", "duration_ms"} <= set(row) for row in results)


# ══════════════════════════════════════════════════════════════════════
# Orchestrator aggregation
# ══════════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_orchestrator_sums_rule_counters(_patch_transport, context) -> None:
    """`rules_executed` was previously the number of MODULES, so a whole scan
    reported 1. It now holds what its name says."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=CLEAN_PAGE, headers=LEAKY_HEADERS)

    _patch_transport["handler"] = handler

    orchestrator = ScanOrchestrator(context, modules=[EvidenceScanModule(isolated_engine())])
    result = await orchestrator.run()

    totals = result.rule_totals
    assert totals["rules_total"] > 20, "every registered rule ran"
    assert totals["rules_executed"] >= totals["rules_passed"]
    assert totals["findings"] > 0


@pytest.mark.asyncio
async def test_rule_totals_are_zero_with_no_modules(context) -> None:
    """The orchestrator stays ignorant of rules: it reads a documented key out of a
    dict a module supplied, and returns zeros when nobody supplied one."""
    orchestrator = ScanOrchestrator(context, modules=[])
    result = await orchestrator.run()

    assert result.rule_totals == {
        "rules_total": 0,
        "rules_executed": 0,
        "rules_passed": 0,
        "rules_failed": 0,
        "rules_skipped": 0,
        "rules_errored": 0,
        "findings": 0,
    }


@pytest.mark.asyncio
async def test_rule_execution_summary_carries_module_evidence(_patch_transport, context) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=CLEAN_PAGE, headers=LEAKY_HEADERS)

    _patch_transport["handler"] = handler

    orchestrator = ScanOrchestrator(context, modules=[EvidenceScanModule(isolated_engine())])
    summary = (await orchestrator.run()).rule_execution_summary()

    assert summary["totals"]["rules_total"] > 0
    module = summary["modules"][0]
    assert module["module"] == "evidence_and_rules"
    assert module["reachable"] is True
    assert "probe_budget" in module


def test_a_module_reporting_no_summary_contributes_zero() -> None:
    """A module that reports a partial summary must not corrupt the total."""
    from datetime import UTC, datetime

    from app.scanners.orchestrator import ScanResult

    now = datetime.now(UTC)
    result = ScanResult(
        status="completed",
        started_at=now,
        completed_at=now,
        duration_ms=0,
        modules_run=[
            ModuleResult(module_name="a", succeeded=True, duration_ms=1, evidence={}),
            ModuleResult(
                module_name="b",
                succeeded=True,
                duration_ms=1,
                evidence={"rule_execution": {"rules_total": 5, "findings": 2}},
            ),
        ],
    )

    totals = result.rule_totals
    assert totals["rules_total"] == 5
    assert totals["findings"] == 2
    assert totals["rules_passed"] == 0


# ══════════════════════════════════════════════════════════════════════
# Severity breakdown
# ══════════════════════════════════════════════════════════════════════


def test_severity_counts_groups_findings() -> None:
    class Finding:
        def __init__(self, severity) -> None:
            self.severity = severity

    counts = _severity_counts(
        [
            Finding(Severity.CRITICAL),
            Finding(Severity.HIGH),
            Finding(Severity.HIGH),
            Finding(Severity.INFO),
        ]
    )

    assert counts == {"critical": 1, "high": 2, "medium": 0, "low": 0, "info": 1}


def test_severity_counts_ignores_an_unknown_severity() -> None:
    """The breakdown may undercount; the total stays right.

    That is the safe direction — a missing row in a severity chart is visible, an
    inflated Critical count is not.
    """

    class Finding:
        severity = None

    assert _severity_counts([Finding()]) == {
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "info": 0,
    }


# ══════════════════════════════════════════════════════════════════════
# Module registration
# ══════════════════════════════════════════════════════════════════════


def test_load_modules_registers_the_evidence_module() -> None:
    clear_modules()
    try:
        assert load_modules() == 1
        assert [m.name for m in registered_modules()] == ["evidence_and_rules"]
    finally:
        clear_modules()


def test_load_modules_is_idempotent() -> None:
    """`register_module` raises on a duplicate name, and both the FastAPI lifespan
    and a Celery worker call this without knowing whether the other did."""
    clear_modules()
    try:
        assert load_modules() == load_modules() == 1
    finally:
        clear_modules()


def test_duplicate_module_registration_is_refused() -> None:
    clear_modules()
    try:
        register_module(EvidenceScanModule())
        with pytest.raises(ValueError, match="already registered"):
            register_module(EvidenceScanModule())
    finally:
        clear_modules()


def test_an_empty_module_registry_is_visible() -> None:
    """An empty registry means the orchestrator collects nothing, reaches no rule,
    and still reports `completed`. `load_modules` returning a count is what makes
    that visible at startup."""
    clear_modules()
    try:
        assert registered_modules() == ()
    finally:
        clear_modules()
        load_modules()


def test_the_engine_is_injectable_for_tests() -> None:
    """Production constructs `EvidenceScanModule()` and gets the process engine."""
    registry = RuleRegistry()
    module = EvidenceScanModule(RuleEngine(rule_registry=registry))

    assert module._engine.rule_registry is registry
