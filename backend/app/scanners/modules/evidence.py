"""`EvidenceScanModule` — fetch, collect, and run the rules.

PURPOSE
    Turn a `ScanContext` into rule results: fetch the target, run the collectors
    under one budget, build one `RuleContext`, and execute every registered rule.

RESPONSIBILITIES
    Sequencing and context construction. It detects nothing — every judgement is
    a rule's — and it persists nothing, because the orchestrator holds no session
    and neither does this.

ARCHITECTURE DECISIONS
    THE HOMEPAGE IS FETCHED ONCE, HERE.
    Every rule reads the same response. SCANNER_CATALOG.md §14 asks rules to
    "reuse shared scan context" and "avoid duplicate network calls"; fetching in
    one place is how that is achieved rather than asserted.

    AN UNREACHABLE TARGET IS A SCAN THAT STILL RUNS.
    When the homepage fetch fails, the module does NOT fail. It builds a context
    with no response and runs the rules anyway, each of which skips with
    `no_response`. The result is a scan that says "we could not reach this site,
    so nothing was checked" — which is true and useful — rather than a scan that
    failed with a stack trace, or worse, one that reported no findings.

    That distinction matters because a failed scan and a clean scan look
    identical to a customer who only reads the finding count.

    COLLECTORS RUN ONLY WHEN THE TARGET IS REACHABLE.
    Fourteen probes against a host that just refused the homepage would be
    fourteen more refusals: pointless load on a server that is already unwell,
    and two seconds of pacing to achieve nothing.

    THE ERROR PROBE RUNS BEFORE THE FILE PROBES, ALWAYS.
    Its response is the soft-404 baseline every file probe is measured against.
    Without it, a site answering every path with a styled 200 page would produce
    a sweep of Critical false positives — `.env`, `.git/config` and `backup.sql`
    all "found" on a site that has none of them.

SECURITY CONSIDERATIONS
    ONE CLIENT, SO ONE SET OF GUARANTEES. Every request in the scan goes through
    `ScannerHTTPClient`: SSRF revalidation on every redirect hop, a bounded read,
    retry limits, and a self-identifying user agent. A rule cannot make a request
    at all, and a collector is handed the client rather than building one.

    THE PROBE CLIENT READS LESS THAN THE PAGE CLIENT. Probes use a separate client
    with `max_response_bytes=PROBE_MAX_BYTES`, because a probe for `/backup.sql`
    may find a multi-gigabyte dump and the scan needs a few hundred bytes to
    identify it. Two clients rather than a per-request override, because the cap
    must be enforced while streaming — after the fact is too late.

    ADR-006 holds structurally: `HTTPMethod` has only GET, HEAD and OPTIONS, so
    nothing in this path can change server state.

FUTURE INTEGRATION
    Step 20's Findings Engine reads `ModuleResult.results` — every `RuleResult`, not
    only the failures — and resolves each to a `FindingInstance`. Step 21's scorer
    reads the persisted rows instead. Neither is referenced here: this module
    persists nothing, because the orchestrator holds no session and neither does it.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

import structlog

from app.scanners.collectors.budget import PROBE_MAX_BYTES, RequestBudget
from app.scanners.collectors.dns.collector import DNSCollector
from app.scanners.collectors.dns.records import DNSSnapshot
from app.scanners.collectors.error_page import ErrorPageCollector, SoftErrorBaseline
from app.scanners.collectors.files import KnownFileCollector
from app.scanners.collectors.known_files import ALL_KNOWN_FILES, WORDPRESS_FILES
from app.scanners.collectors.server import ServerProbe, ServerProbeCollector
from app.scanners.collectors.wordpress import fingerprint
from app.scanners.context import ScanContext
from app.scanners.http.client import ScannerHTTPClient
from app.scanners.http.exceptions import ScannerHTTPError
from app.scanners.http.request import TimeoutConfig
from app.scanners.http.response import HTTPResponse
from app.scanners.orchestrator import ModuleResult
from app.scanners.rule_engine import RuleContext
from app.scanners.rule_engine.engine import RuleEngine

logger = structlog.get_logger(__name__)


class EvidenceScanModule:
    """Fetches evidence and runs the rules over it.

    Stateless and shared: one instance is registered for the process lifetime and
    serves every concurrent scan. Per-scan state lives in the local variables of
    `run` — a field on this object would leak one customer's target into another's
    results the moment two scans ran in one worker, which is the normal case.
    """

    name = "evidence_and_rules"

    def __init__(self, engine: RuleEngine | None = None) -> None:
        """`engine` is injectable for tests; production gets the process engine."""
        self._engine = engine or RuleEngine()

    async def run(self, context: ScanContext) -> ModuleResult:
        """Fetch, collect, evaluate. Returns results; never persists.

        Raises nothing for an ordinary failure — the orchestrator would record it
        as a module failure, but a module that fails costs the scan every rule it
        would have run, so the failure paths here are handled rather than thrown.
        """
        started = perf_counter()
        budget = RequestBudget()

        timeouts = TimeoutConfig(
            connect=min(10.0, context.request_timeout_seconds),
            read=float(context.request_timeout_seconds),
            write=min(10.0, context.request_timeout_seconds),
            total=float(context.request_timeout_seconds),
        )

        response: HTTPResponse | None = None
        baseline = SoftErrorBaseline()
        artifacts: Any = None
        server_probe: ServerProbe | None = None
        fetch_error: str | None = None

        async with ScannerHTTPClient(
            timeouts=timeouts, user_agent=context.user_agent
        ) as page_client:
            response, fetch_error = await self._fetch_homepage(page_client, context)

            if response is not None:
                # A SEPARATE CLIENT WITH A SMALLER READ CEILING — see SECURITY
                # CONSIDERATIONS. Nested so both close deterministically.
                async with ScannerHTTPClient(
                    timeouts=timeouts,
                    user_agent=context.user_agent,
                    max_response_bytes=PROBE_MAX_BYTES,
                ) as probe_client:
                    baseline = await ErrorPageCollector().collect(
                        probe_client, context.primary_url, budget
                    )
                    # WORDPRESS PATHS ARE PROBED ONLY WHEN THE HOMEPAGE SAYS
                    # WORDPRESS. `known_files.py` reserved ten requests for the
                    # packs that followed and the WordPress pack spends seven of
                    # them — but spending those on a Django site would burn the
                    # reserve on the majority of targets that are not WordPress,
                    # and would put `/wp-json/` requests in their logs for nothing.
                    #
                    # The homepage has already been fetched at this point, which is
                    # what makes the decision available before the probes run.
                    wordpress = fingerprint(
                        response.body, {k: v for k, v in response.headers.items()}
                    )
                    probe_set = ALL_KNOWN_FILES + (
                        WORDPRESS_FILES if wordpress.detected else ()
                    )
                    artifacts = await KnownFileCollector(probe_set).collect(
                        probe_client, context.primary_url, budget, baseline
                    )
                    # LAST, because its directory probes are derived from the
                    # homepage's own markup and from `robots.txt` — see
                    # `collectors/server.py`. It needs the page body, which the
                    # earlier collectors do not.
                    server_probe = await ServerProbeCollector().collect(
                        probe_client, context.primary_url, response.body, budget
                    )

        # DNS IS COLLECTED WHETHER OR NOT THE SITE ANSWERED, and that is deliberate.
        # A domain whose web server is down still has DNS records, and its SPF, DMARC
        # and DNSSEC posture is exactly as reportable as it would be otherwise. Making
        # this conditional on reachability would silently drop twelve rules for every
        # site having a bad day.
        #
        # It also runs OUTSIDE the HTTP clients' context managers: DNS needs no HTTP
        # connection, and holding a pool open across the DNS phase would keep sockets
        # against a customer's server for twenty seconds for nothing.
        dns_snapshot = await self._collect_dns(context)

        rule_context = RuleContext.from_response(
            scan_id=context.scan_id,
            website_id=context.website_id,
            target_url=context.primary_url,
            normalized_domain=context.normalized_domain,
            response=response,
            scan_context=context,
            artifacts=artifacts,
            error_baseline=baseline,
            server_probe=server_probe,
            # Fills the field declared since Step 12. A rule reads
            # `context.robots_txt` without knowing which collector fetched it.
            robots_txt=server_probe.robots_txt if server_probe else None,
            dns_snapshot=dns_snapshot,
        )

        # `verifying_rule_ids` is empty for a full scan and names the rules to
        # re-run for a verification scan (ADR-012, RULE_ENGINE.md §18). Passing it
        # straight through means this module does not need to know which of §18's
        # two scan types it is performing.
        report = await self._engine.run(
            rule_context,
            rule_ids=context.verifying_rule_ids or None,
            enabled_rule_ids=context.enabled_rule_ids,
        )
        duration_ms = int((perf_counter() - started) * 1000)

        logger.info(
            "evidence_module_complete",
            scan_id=str(context.scan_id),
            reachable=response is not None,
            probes_spent=budget.spent,
            **report.to_summary(),
        )

        return ModuleResult(
            module_name=self.name,
            # SUCCEEDED EVEN WHEN THE TARGET WAS UNREACHABLE. The module did its
            # job: it tried, recorded that it could not, and ran the rules, which
            # skipped honestly. Reporting failure would attribute the target's
            # state to our own machinery.
            succeeded=True,
            duration_ms=duration_ms,
            findings=list(report.findings),
            # EVERY result, including the passes and skips. Step 20's Findings Engine
            # needs them to know which rules actually observed the target — only those
            # may resolve an earlier finding. See `ModuleResult.results`.
            results=list(report.results),
            evidence={
                "reachable": response is not None,
                "fetch_error": fetch_error,
                "final_url": response.final_url if response else None,
                "status_code": response.status_code if response else None,
                "probe_budget": budget.to_summary(),
                "error_baseline": {
                    "available": baseline.available,
                    "status_code": baseline.status_code,
                    "soft_error": baseline.is_soft_error,
                },
                "server_probe": server_probe.to_summary() if server_probe else None,
                "dns": dns_snapshot.to_summary() if dns_snapshot else None,
                "rule_execution": report.to_summary(),
                "results": [
                    {
                        "rule_id": result.rule_id,
                        "outcome": result.outcome.value,
                        "severity": result.severity.value if result.severity else None,
                        "detail_code": result.detail_code,
                        "duration_ms": result.duration_ms,
                    }
                    for result in report.results
                ],
            },
        )

    async def _collect_dns(self, context: ScanContext) -> DNSSnapshot | None:
        """Collect DNS for the scanned domain. Returns None only on an unexpected error.

        The collector already never raises for a DNS-level failure and runs under its
        own phase timeout, so this wrapper exists for the one case it cannot cover: a
        defect in the collector itself. Returning None makes every DNS rule skip, which
        is honest — where an exception would have failed the module and cost the scan
        its thirty-two HTTP-based rules as well.
        """
        try:
            return await DNSCollector().collect(context.normalized_domain)
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning(
                "dns_collection_failed",
                scan_id=str(context.scan_id),
                error=type(exc).__name__,
            )
            return None

    async def _fetch_homepage(
        self, client: ScannerHTTPClient, context: ScanContext
    ) -> tuple[HTTPResponse | None, str | None]:
        """Fetch the target. Returns `(response, error_type)`.

        The error TYPE, never the message: a scanner exception carries the target
        URL and sometimes response content, and this string is stored on the scan
        session and shown to the user.
        """
        try:
            return await client.get(context.primary_url), None
        except ScannerHTTPError as exc:
            logger.info(
                "homepage_fetch_failed",
                scan_id=str(context.scan_id),
                error=type(exc).__name__,
            )
            return None, type(exc).__name__
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning(
                "homepage_fetch_unexpected",
                scan_id=str(context.scan_id),
                error=type(exc).__name__,
            )
            return None, type(exc).__name__


__all__ = ["EvidenceScanModule"]
