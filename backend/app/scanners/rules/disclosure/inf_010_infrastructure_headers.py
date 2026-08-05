"""INF-010 — Sensitive HTTP Headers Exposed.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented INF range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report headers that disclose internal infrastructure — backend hostnames,
    cache topology, debug tokens, request timings.

DETECTION LOGIC
    Any header in `_SENSITIVE_HEADERS` is present with a non-empty value.

    THIS IS ABOUT TOPOLOGY, NOT VERSIONS. INF-001 to INF-007 and INF-011 report
    version disclosure; this reports the shape of the deployment:

      * `X-Backend-Server: web03.internal.example.com` names a host, and an
        internal hostname is a target for the next SSRF or DNS-rebinding attempt.
      * `X-Debug-Token` / `X-Debug-Token-Link` are Symfony's profiler handles. The
        profiler itself, if reachable, renders the request, the SQL, and the
        environment — so the token is a pointer at a far larger disclosure.
      * `X-Runtime` gives per-request timing precise enough to support a timing
        oracle against a login or a lookup endpoint.
      * `Via` and `X-Served-By` map the proxy chain.

    SEVERITY VARIES BY WHAT IS LEAKED, and this rule is the one place in the pack
    where that variation is worth encoding: a debug token is Medium because it
    points at an interactive profiler; a cache-hit counter is Info because it
    reveals nothing an attacker can act on.

EVIDENCE
    One item per disclosing header — the header as sent, its REDACTED value, what
    it discloses, and the final URL.

SEVERITY
    Low by default; Medium when a debug-profiler header is present; Info when only
    cache-statistics headers are found. CVSS 3.7, 5.3 and none respectively.

KNOWLEDGE BASE
    KB-INF-010.

FALSE POSITIVE PREVENTION
    * A CDN's own headers are the common case and are treated as Info, NOT as an
      infrastructure leak. `X-Cache: HIT`, `X-Cache-Hits: 3`, `Age: 120` and
      `CF-Ray` are normal, useful, and disclose no internal name. Reporting them at
      Low would fire on every CDN-fronted site — which is most sites — and train
      customers to ignore the rule.
    * A header whose value is an opaque identifier rather than a hostname is
      reported as such. `X-Served-By: cache-lhr1234` is a CDN node label;
      `X-Served-By: app02.corp.internal` is an internal name. The rule reports the
      value and lets the evidence show the difference rather than guessing.
    * An empty value passes.

PERFORMANCE
    One pass over the response headers. No request.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.artifacts import redact
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule

#: Header -> what it discloses. The value becomes evidence, so each entry has to
#: be a statement a customer can act on.
_SENSITIVE_HEADERS: dict[str, str] = {
    "x-backend-server": "the hostname of an internal application server",
    "x-served-by": "which node served the request, and often its naming scheme",
    "x-real-ip": "an address from the internal request chain",
    "x-forwarded-host": "the host header the origin was given, reflected back",
    "x-runtime": "per-request processing time, precise enough to support a timing oracle",
    "x-debug-token": "a handle for the Symfony profiler, which renders the full request",
    "x-debug-token-link": "a direct URL to the Symfony profiler for this request",
    "via": "the proxy chain, sometimes including internal hostnames",
}

#: DELIBERATELY ABSENT FROM THE LIST ABOVE, so one leak produces one finding:
#:
#:   `Server`, `X-Powered-By`              INF-001, INF-003
#:   `X-AspNet-Version`, `X-AspNetMvc-*`   INF-006, INF-007
#:   `X-Generator`, `X-Drupal-*`           INF-011
#:
#: Each is a version disclosure with its own rule and its own remediation. Listing
#: them here as well would report a site's `Server` header twice, and a customer
#: who removed it would see one finding resolve and the other persist.

#: Headers whose presence means an interactive debug surface may be reachable.
#:
#: MEDIUM RATHER THAN LOW, because the header is a pointer rather than the
#: disclosure — the profiler behind it renders the request, the SQL and the
#: environment.
_DEBUG_HEADERS = frozenset({"x-debug-token", "x-debug-token-link"})

#: CDN cache statistics. Normal, harmless, and reported at Info only.
#:
#: See FALSE POSITIVE PREVENTION — reporting these at Low would fire on nearly
#: every site behind a CDN.
_CACHE_HEADERS: dict[str, str] = {
    "x-cache": "whether the response came from cache",
    "x-cache-hits": "how many times this object has been served from cache",
    "x-timer": "CDN-internal request timing",
    "cf-ray": "a Cloudflare request identifier",
    "x-amz-cf-id": "a CloudFront request identifier",
}

_EXPECTED = "omitted — strip infrastructure headers at the edge"
_CVSS_DEBUG = 5.3
_CVSS_DEFAULT = 3.7


@register_rule
class InfrastructureHeadersExposed(DisclosureRule):
    rule_id = "INF-010"
    slug = "infrastructure_headers_exposed"
    rule_name = "Sensitive HTTP Headers Exposed"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-010"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = _CVSS_DEFAULT
    priority = 80
    #: This rule's observed values change on every request BY DESIGN — `CF-Ray`,
    #: `X-Request-Id` and `X-Runtime` are per-request identifiers and timings.
    #:
    #: Set after a live run: two comparisons of an unchanged site reported an
    #: "evidence changed" signal because `cf-ray` differed, and every future comparison
    #: of any CDN-fronted site would have reported one forever. The finding is still
    #: paired correctly across scans — the fingerprint excludes observed values — and
    #: the header is still reported. What is suppressed is a CHANGE notice about a value
    #: that was never stable.
    volatile_evidence = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        location = self.location(context)

        sensitive: list[Evidence] = []
        debug_present = False

        for header, discloses in _SENSITIVE_HEADERS.items():
            value = context.header(header)
            if not value or not value.strip():
                continue
            if header in _DEBUG_HEADERS:
                debug_present = True
            sensitive.append(
                Evidence(
                    subject=self._wire_name(context, header),
                    # REDACTED. `Via` and `X-Backend-Server` values have been seen
                    # carrying inline credentials in proxy configurations.
                    observed=redact(value),
                    expected=f"{_EXPECTED} — this one discloses {discloses}",
                    location=location,
                    raw=f"{self._wire_name(context, header)}: {redact(value)}",
                    method="response_header",
                )
            )

        if sensitive:
            if debug_present:
                return self.fail(
                    sensitive,
                    detail_code="debug_profiler_header_present",
                    severity=Severity.MEDIUM,
                    cvss=_CVSS_DEBUG,
                )
            return self.fail(sensitive, detail_code="infrastructure_headers_present")

        # Nothing internal. Cache headers alone are recorded at Info — see FALSE
        # POSITIVE PREVENTION for why they are not Low.
        cache: list[Evidence] = [
            Evidence(
                subject=self._wire_name(context, header),
                observed=value,
                expected=f"informational — discloses {discloses}",
                location=location,
                method="response_header",
            )
            for header, discloses in _CACHE_HEADERS.items()
            if (value := context.header(header))
        ]

        if cache:
            return self.fail(
                cache, detail_code="cache_headers_present", severity=Severity.INFO, cvss=None
            )

        return None
