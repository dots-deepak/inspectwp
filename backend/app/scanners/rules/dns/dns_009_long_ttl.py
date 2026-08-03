"""DNS-009 — Long DNS TTL.

NEW RULE, INFORMATIONAL. Numbered above SCANNER_CATALOG.md §7's documented DNS range;
recorded in ROADMAP.md.

PURPOSE
    Note a TTL long enough that moving the domain during an incident would take a day
    or more to take effect.

DETECTION LOGIC
    The apex `A` or `MX` TTL is at or above 86400 seconds — one day.

    THIS IS AN INCIDENT-RESPONSE OBSERVATION, NOT A VULNERABILITY, and the severity says
    so. A long TTL exposes nothing. What it does is remove your ability to act quickly:
    if the host is compromised and you need to move the domain to a clean server,
    resolvers that already cached the old address keep sending visitors there for the
    remainder of the TTL. At 86400 that is up to a day of traffic you cannot redirect.

    The same applies to a certificate emergency, a DDoS you need to move behind a
    scrubbing service, and a mail outage where MX must change.

    THE THRESHOLD IS A JUDGEMENT AND IS STATED AS ONE. A day is where the delay stops
    being an inconvenience and starts being an outage you cannot shorten. Plenty of
    well-run domains use 86400 deliberately for stability, which is exactly why this is
    Info rather than Low — the finding informs a trade-off rather than reporting a
    defect.

EVIDENCE
    Which record carries the long TTL, the value in seconds and in hours, and the
    resolver. Seconds are given because that is what an operator edits.

SEVERITY
    Info, with no CVSS published. There is no attack vector to score, and publishing a
    number would give an operational note the appearance of a measured risk — the same
    reasoning as HDR-014 and HDR-015.

KNOWLEDGE BASE
    KB-DNS-009.

FALSE POSITIVE PREVENTION
    * SKIPS when the lookups are not conclusive.
    * A TTL observed through a caching resolver is the REMAINING lifetime, not the
      configured one — a resolver counts it down. So the observed value is a LOWER
      BOUND: a record configured at 86400 and cached for an hour reports 82800. The
      evidence says this, because a customer comparing our number to their zone file will
      otherwise think we read it wrong.
    * That also means the rule cannot report a short TTL as long, only the reverse — it
      fails safe.
    * `SOA` and `NS` TTLs are not judged. Long TTLs there are normal and intentional.

PERFORMANCE
    No query — the apex `A` and `MX` lookups are shared with several rules.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import DNSRule

#: Seconds at or above which a TTL is worth noting.
#:
#: 86400 — one day. See DETECTION LOGIC for why this is a judgement and why the rule is
#: Info rather than Low.
LONG_TTL_SECONDS = 86_400

#: Records whose TTL affects incident response. `SOA` and `NS` are excluded — long
#: values there are normal.
_JUDGED_TYPES = ("A", "MX")


@register_rule
class LongDNSTTL(DNSRule):
    rule_id = "DNS-009"
    slug = "long_dns_ttl"
    rule_name = "Long DNS TTL"
    version = "1.0.0"
    severity = Severity.INFO
    knowledge_base_id = "KB-DNS-009"
    #: No OWASP mapping. The Top 10 categorises weaknesses, and a cache lifetime is an
    #: operational trade-off — `BaseRule.validate` permits the omission for INFO rules.
    cwe = ("CWE-16",)
    #: No CVSS — see SEVERITY.
    cvss = None
    priority = 70

    async def detect(self, context: RuleContext) -> RuleResult | None:
        long_ttls: list[Evidence] = []

        for record_type in _JUDGED_TYPES:
            lookup = self.lookup(context, record_type)
            if lookup is None or not lookup.found:
                continue
            ttl = lookup.max_ttl
            if ttl is None or ttl < LONG_TTL_SECONDS:
                continue

            long_ttls.append(
                self.dns_evidence(
                    lookup,
                    expected=f"under {LONG_TTL_SECONDS} seconds, or lowered before a planned change",
                    observed=f"TTL {ttl} seconds ({ttl // 3600} hours)",
                    subject=f"{lookup.name} {record_type} TTL",
                )
            )

        if not long_ttls:
            return None

        long_ttls.extend(
            (
                self.note(
                    context,
                    subject="Why this matters",
                    observed=(
                        "if this host is compromised, resolvers that cached the address "
                        "keep sending visitors to it for the remainder of the TTL"
                    ),
                    expected="a TTL short enough to move the domain within your response time",
                ),
                # Said explicitly — see FALSE POSITIVE PREVENTION. A customer comparing
                # our number to their zone file will otherwise think we read it wrong.
                self.note(
                    context,
                    subject="How to read this value",
                    observed=(
                        "observed through a caching resolver, so it is the REMAINING "
                        "lifetime and a lower bound on the configured value"
                    ),
                    expected="compare against the TTL in your zone, not this number",
                ),
            )
        )

        return self.fail(long_ttls, detail_code="long_ttl_observed")
