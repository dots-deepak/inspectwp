"""SRV-002 — TRACE Method Enabled.

PURPOSE
    Report a server that advertises `TRACE`, `TRACK` or `DEBUG` among its allowed
    methods.

DETECTION LOGIC
    The `Allow` header from an `OPTIONS /` response contains `TRACE`, `TRACK`, or
    `DEBUG`.

    DETECTED BY READING WHAT THE SERVER ADVERTISES, NEVER BY SENDING `TRACE`.
    `HTTPMethod` has only GET, HEAD and OPTIONS, so there is no member that could
    issue one — this is structural rather than a policy. Detecting a dangerous
    method must not require using it, and a `TRACE` request against a customer's
    server is exactly the intrusive testing the Step 18 brief excludes.

    THE HONEST LIMITATION: a server that supports `TRACE` and does not advertise it
    is missed. That is a known false negative and the correct trade — the
    alternative is issuing the request, which we will not do. The evidence says the
    observation came from `Allow` rather than implying completeness.

    WHY `TRACE` MATTERS. It echoes the request back, including headers. Cross-Site
    Tracing used that to read cookies marked `HttpOnly`, because the echo put them
    in a response body that script could read. Modern browsers block the method
    outright, which is why this is High rather than Critical — but the server is
    still advertising a debugging facility that has no place in production, and a
    proxy or an older client in the path can still reach it.

    `TRACK` is the IIS equivalent. `DEBUG` is used by some ASP.NET debugging setups
    and permits attaching a debugger, which is worse than either.

EVIDENCE
    The `Allow` header exactly as sent, which of the dangerous methods it names, the
    URL that was asked, and an edge annotation when a CDN is in front.

SEVERITY
    High, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:N/C:L/I:N/A:N) — below what the severity alone suggests,
    because browser mitigations removed the primary exploitation path. The
    documented severity is followed; the score reflects what is actually reachable.

    ESCALATED TO CRITICAL for `DEBUG`, with CVSS 8.6. Attaching a debugger to a
    production process is not a disclosure — it is code execution.

KNOWLEDGE BASE
    KB-SRV-002.

FALSE POSITIVE PREVENTION
    * SKIPS when `OPTIONS` was not probed. An `Allow` header nobody requested is not
      a server that allows nothing — `requires_options` enforces this, and it is the
      most consequential guard in the pack.
    * A CDN commonly answers `OPTIONS` itself and may advertise a different set from
      the origin. The finding is annotated with the detected edge rather than
      suppressed: the advertised set is what a client sees, and claiming the origin
      is fine would be guessing about a configuration we cannot observe.
    * `TRACE` inside a longer token is not matched — the header is split on commas
      and compared token by token, so a hypothetical `X-TRACE` method does not fire.

PERFORMANCE
    No request of its own. One header split over a value under 200 bytes; the
    `OPTIONS` request was made once by the collector and is shared with SRV-003.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

#: Methods that should never be advertised in production.
_DANGEROUS = {
    "TRACE": "echoes the request back, including headers — the Cross-Site Tracing vector",
    "TRACK": "the IIS equivalent of TRACE, with the same echo behaviour",
    "DEBUG": "permits attaching a debugger to the running application",
}

_EXPECTED = "GET, HEAD, POST, OPTIONS only"
_CVSS_DEBUG = 8.6


@register_rule
class TraceMethodEnabled(ServerRule):
    rule_id = "SRV-002"
    slug = "trace_method_enabled"
    rule_name = "TRACE Method Enabled"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-SRV-002"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16", "CWE-489")
    cvss = 5.3
    priority = 10
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.3 names this rule explicitly: "Requires a crafted request."
    exploitability = Exploitability.LOW_EFFORT

    requires_probe = True
    requires_options = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = context.server_probe
        methods = probe.allowed_methods

        found = [method for method in methods if method in _DANGEROUS]
        if not found:
            return None

        allow_header = probe.options_response.headers.get("allow")
        url = probe.options_response.final_url

        evidence: list[Evidence] = [
            self.response_evidence(
                subject="Allow (OPTIONS response)",
                observed=allow_header,
                expected=_EXPECTED,
                url=url,
                status=probe.options_response.status_code,
                raw=f"Allow: {allow_header}",
                method="options_request",
            )
        ]
        evidence.extend(
            Evidence(
                subject=f"{method} method advertised",
                observed=_DANGEROUS[method],
                expected="not advertised, and disabled at the server",
                location=url,
                method="options_request",
            )
            for method in found
        )

        edge = self.edge_evidence(context)
        if edge is not None:
            evidence.append(edge)

        if "DEBUG" in found:
            # Not a disclosure. Attaching a debugger to a production process is
            # code execution — see SEVERITY.
            return self.fail(
                evidence,
                detail_code="debug_method_advertised",
                severity=Severity.CRITICAL,
                cvss=_CVSS_DEBUG,
            )

        return self.fail(evidence, detail_code="trace_method_advertised")
