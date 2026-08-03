"""DNS-008 — Wildcard DNS Record Detected.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range; recorded in
ROADMAP.md.

PURPOSE
    Report a zone that resolves names nobody configured, so every possible subdomain
    points at the site.

DETECTION LOGIC
    One fixed, obviously synthetic label resolves to an address.

    THE LABEL IS A CONSTANT, NOT A GUESS, and that is what keeps this rule out of
    enumeration territory. `inspectwp-wildcard-probe-should-not-exist.<domain>` cannot
    plausibly be configured, so an answer means the zone answers for everything. One
    query, and asking several to see which resolve would BE enumeration.

    It is also deterministic: two scans of one domain ask the identical question, so a
    difference in findings is attributable to the domain rather than to the scanner. A
    random label would make the finding unreproducible.

    WHY A WILDCARD IS A SECURITY FINDING RATHER THAN A CONVENIENCE. Three consequences,
    and the second is the one operators do not expect:

      * every typo and every guessed name resolves, so phishing hostnames under the
        real domain work without the attacker touching DNS
      * a cookie scoped to the parent domain is sent to every one of those hostnames,
        so an attacker who can serve content on any of them — a shared host, a
        misconfigured vhost, a stale service — receives session cookies
      * certificate issuance for arbitrary names becomes easier, because HTTP-01
        validation succeeds wherever the wildcard points

    A WILDCARD IS ALSO LEGITIMATE, and the finding says so. Multi-tenant platforms and
    preview environments need one. It is reported at Low with the consequences named,
    not as a defect.

EVIDENCE
    The probe name and what it resolved to, the resolver, the TTL, and whether the
    answer matches the apex — a wildcard pointing at the same host as the apex is the
    ordinary catch-all shape.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:R/S:N/C:L/I:L/A:N) — no direct exposure; it
    broadens the surface for phishing and cookie leakage, both of which need further
    conditions.

KNOWLEDGE BASE
    KB-DNS-008.

FALSE POSITIVE PREVENTION
    * SKIPS when the probe lookup is not conclusive. A `SERVFAIL` on a synthetic name is
      not a wildcard.
    * `NXDOMAIN` for the probe is the expected, correct answer and passes.
    * A wildcard is presented as a configuration with consequences rather than an error,
      because for many architectures it is required. Reporting it at Medium would flag
      every SaaS platform.
    * The rule does not attempt to determine whether the wildcard is `*` at the apex or
      at a deeper label. That would need enumeration, and the consequence for the
      customer is the same either way.

PERFORMANCE
    No query of its own — one probe was made by the collector.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.collector import WILDCARD_PROBE_LABEL
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import OWASP_MISCONFIGURATION, DNSRule

_EXPECTED = "NXDOMAIN for a name that was never configured"


@register_rule
class WildcardDNSRecord(DNSRule):
    rule_id = "DNS-008"
    slug = "wildcard_dns_record"
    rule_name = "Wildcard DNS Record Detected"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-DNS-008"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = 3.7
    priority = 60

    required_lookups = (("A", WILDCARD_PROBE_LABEL),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = self.lookup(context, "A", WILDCARD_PROBE_LABEL)
        if probe is None:  # pragma: no cover - applies_to already skipped
            return None

        if not probe.found:
            return None

        evidence: list[Evidence] = [
            self.dns_evidence(
                probe,
                expected=_EXPECTED,
                observed=f"resolved to {', '.join(probe.values)}",
            ),
            self.note(
                context,
                subject="Consequence",
                observed=(
                    "every possible subdomain resolves, so a cookie scoped to the parent "
                    "domain is sent to hostnames nobody configured"
                ),
                expected=(
                    "a wildcard only where the architecture needs one, with cookies "
                    "scoped to the exact host"
                ),
            ),
        ]

        apex = self.lookup(context, "A")
        if apex is not None and apex.found:
            same = set(probe.values) == set(apex.values)
            evidence.append(
                self.note(
                    context,
                    subject="Wildcard target",
                    observed=(
                        "the same address as the apex — the ordinary catch-all shape"
                        if same
                        else f"a different address from the apex ({', '.join(apex.values)})"
                    ),
                    expected=(
                        "informational — a wildcard is legitimate for multi-tenant "
                        "platforms and preview environments"
                    ),
                )
            )

        return self.fail(evidence, detail_code="wildcard_resolves")
