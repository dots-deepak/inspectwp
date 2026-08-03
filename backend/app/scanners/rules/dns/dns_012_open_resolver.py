"""DNS-012 — Open Resolver Detection.

NEW RULE, INFORMATIONAL. Numbered above SCANNER_CATALOG.md §7's documented DNS range;
recorded in ROADMAP.md.

PURPOSE
    Note that one of the domain's authoritative nameservers also advertises recursion,
    which is the configuration an open resolver has.

DETECTION LOGIC
    A nameserver, asked for the domain's own `SOA` with recursion NOT requested, returns
    a response with the `RA` (Recursion Available) flag set.

    HOW THIS IS THE PASSIVE FORM, AND WHY THAT MATTERS MORE THAN THE FINDING.
    The Step 19 brief says informational only and explicitly forbids abuse testing. An
    actual open-resolver test asks a nameserver to resolve a domain it has no authority
    over, and an amplification test measures the response size. This does neither:

      * the query is for a record the server is AUTHORITATIVE for — the single most
        ordinary DNS transaction that server exists to handle
      * the `RD` bit is CLEARED. We do not ask for recursion; we read whether the server
        volunteers it
      * nothing about an unrelated domain is requested
      * no `ANY` query, no EDNS buffer stuffing, no response-size measurement

    The `RA` flag is the server's own declaration. Reading it costs one ordinary query
    and establishes the condition without exercising it.

    WHAT THE FINDING CANNOT ESTABLISH, and says so. `RA` means the server offers
    recursion to SOMEBODY. Many operators run one process that is authoritative for
    their zones and recursive for their own network, with access controls that refuse
    recursion from outside — a correct configuration that still sets `RA`. Confirming
    whether recursion is actually open to the internet would require the abuse test this
    rule refuses to perform.

    So it is INFO, it reports the observation rather than a conclusion, and the evidence
    states the limit.

EVIDENCE
    Which nameserver advertised recursion, the query made, the resolver path, and an
    explicit statement of what the observation does and does not establish.

SEVERITY
    Info, with no CVSS. There is no vulnerability being asserted — see DETECTION LOGIC —
    and publishing a score would give an observation the appearance of a measured risk.

KNOWLEDGE BASE
    KB-DNS-012.

FALSE POSITIVE PREVENTION
    * SKIPS when no nameserver was probed, or when the probes were not conclusive.
    * The finding NEVER claims the resolver is open to the internet. That is the whole
      design: it reports `RA` and names what it cannot know.
    * Capped at two nameservers by the collector. A third would say nothing the first
      two did not.
    * A nameserver that does not set `RA` passes, which is the correct configuration for
      a purely authoritative server.

PERFORMANCE
    No query of its own — up to two `SOA` probes were made once by the collector.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import OWASP_MISCONFIGURATION, DNSRule

#: Suffix the collector stores RA probes under.
_PROBE_SUFFIX = "(ra probe)"


@register_rule
class OpenResolverDetection(DNSRule):
    rule_id = "DNS-012"
    slug = "open_resolver_detection"
    rule_name = "Open Resolver Detection"
    version = "1.0.0"
    severity = Severity.INFO
    knowledge_base_id = "KB-DNS-012"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    #: No CVSS — see SEVERITY.
    cvss = None
    #: The `RA` flag is directly observed; what it IMPLIES about openness is not, and
    #: the rule declines to infer it. §16 reserves High for a directly observed finding.
    confidence = Confidence.MEDIUM
    priority = 95

    def applies_to(self, context: RuleContext) -> bool:
        """Skip unless at least one RA probe was made and answered."""
        return bool(self._probes(context))

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probes = self._probes(context)
        recursive = [lookup for lookup in probes if lookup.recursion_available]
        if not recursive:
            return None

        evidence: list[Evidence] = [
            Evidence(
                subject=lookup.name.replace(f" {_PROBE_SUFFIX}", ""),
                observed="advertises recursion (the RA flag was set in its response)",
                expected=(
                    "RA clear on a purely authoritative server, or recursion restricted "
                    "to your own networks"
                ),
                location=lookup.name,
                # `resolver` rather than `server`, matching `dns_evidence` across the rest
                # of the pack. The Step 19 brief lists the resolver as a required evidence
                # field, and one rule labelling the same thing differently makes the
                # payload inconsistent for anything that reads it.
                raw=f"SOA query with RD cleared -> RA set [resolver {lookup.resolver}]",
                method="dns_query",
            )
            for lookup in recursive
        ]

        evidence.extend(
            (
                # THE MOST IMPORTANT ITEM IN THIS FINDING. Without it the customer reads
                # an Info observation as an assertion that they run an open resolver.
                self.note(
                    context,
                    subject="What this does NOT establish",
                    observed=(
                        "whether recursion is actually available to the internet. Many "
                        "operators run one process that is authoritative for their zones "
                        "and recursive for their own network, with access controls that "
                        "refuse outside queries — a correct setup that still sets RA"
                    ),
                    expected=("confirm from outside your network, or check your access controls"),
                ),
                self.note(
                    context,
                    subject="How this was observed",
                    observed=(
                        "one SOA query for your own domain, with recursion NOT requested. "
                        "No query about an unrelated domain, no ANY query, and no "
                        "response-size measurement were made"
                    ),
                    expected="informational — no abuse testing was performed",
                ),
            )
        )

        return self.fail(evidence, detail_code="nameserver_advertises_recursion")

    def _probes(self, context: RuleContext) -> list:
        """The RA probe lookups the collector recorded."""
        snapshot = self.snapshot(context)
        if snapshot is None:
            return []
        return [
            lookup
            for (name, record_type), lookup in snapshot.lookups.items()
            if _PROBE_SUFFIX in name and record_type == "SOA" and lookup.conclusive
        ]
