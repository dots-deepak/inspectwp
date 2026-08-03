"""DNS-011 — Deprecated DNS Record Types.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range; recorded in
ROADMAP.md.

PURPOSE
    Report record types that either no longer do what publishing them implies, or that
    disclose information nobody intends to publish.

DETECTION LOGIC
    Two types are queried, and each is a finding for a different reason:

      1. `SPF` (RR type 99). Retired by RFC 7208 §3.1 in 2014. No receiver reads it, so
         a policy published there is invisible — the operator believes they have SPF and
         nothing tells them otherwise. Low.
      2. `HINFO` (RR type 13). Publishes the host's CPU architecture and operating
         system as free text. It was designed for a network where that was useful; today
         it is an information disclosure with no consumer. Medium.

    `HINFO` IS THE MORE SERIOUS OF THE TWO, which is why it escalates. `SPF` being
    stale costs the operator a control they think they have; `HINFO` actively publishes
    the operating system, which narrows an attacker's exploit selection in exactly the
    way INF-001 and INF-002 describe for HTTP headers.

    ONLY TYPES THAT CAN BE ASKED FOR ARE CHECKED. DNS offers no way to enumerate which
    types exist at a name, so a rule about deprecated records can only ask about
    specific ones. Two queries, both individually justified — asking about a dozen
    obsolete types on the chance one exists would spend the query ceiling for nothing.

    Types NOT checked, and why: `MD`, `MF`, `MB`, `MG`, `MR`, `NULL` and `WKS` are
    obsolete to the point that no modern nameserver software will serve them, so a query
    would return `NO_RECORDS` on every domain forever. `A6` and `NXT` were never
    deployed. `KEY` and `SIG` are superseded by `DNSKEY` and `RRSIG` and their presence
    is harmless.

EVIDENCE
    Each deprecated record found, verbatim, with the RFC that retired it and the
    resolver.

SEVERITY
    Low for a stale `SPF` record with CVSS 3.1. Medium for `HINFO` with CVSS 5.3 —
    operating-system disclosure, matching INF-002's band for a version disclosure.

    Declared Low, because the `SPF` case is the commoner one.

KNOWLEDGE BASE
    KB-DNS-011.

FALSE POSITIVE PREVENTION
    * SKIPS when neither lookup is conclusive.
    * An `SPF` record that DUPLICATES a valid TXT record is still reported, but the
      evidence says the TXT record is doing the work — so the customer knows this is
      cleanup rather than an outage. A domain with the policy ONLY in the SPF type is
      DNS-002's finding, and this rule says so rather than repeating it.
    * `HINFO` with an empty or placeholder value is still reported. Some panels publish
      `RFC8482` in HINFO as a stand-in for refused `ANY` queries, which is legitimate —
      so that specific value is recognised and NOT reported.

PERFORMANCE
    No query of its own — two lookups were made once by the collector.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.helpers import find_spf
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import OWASP_MISCONFIGURATION, DNSRule

#: A HINFO value that is NOT a disclosure.
#:
#: RFC 8482 replaced `ANY` responses with a synthesised HINFO carrying this string.
#: Cloudflare and others use it, and reporting it would flag a correct implementation of
#: an anti-amplification measure as an information disclosure.
_RFC8482_MARKER = "rfc8482"

_CVSS_STALE_SPF = 3.1
_CVSS_HINFO = 5.3


@register_rule
class DeprecatedDNSRecords(DNSRule):
    rule_id = "DNS-011"
    slug = "deprecated_dns_records"
    rule_name = "Deprecated DNS Record Types"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-DNS-011"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200", "CWE-1104")
    cvss = _CVSS_STALE_SPF
    priority = 90

    async def detect(self, context: RuleContext) -> RuleResult | None:
        hinfo = self._hinfo_finding(context)
        if hinfo is not None:
            return hinfo
        return self._spf_finding(context)

    # ── HINFO — the more serious case ─────────────────────────────────

    def _hinfo_finding(self, context: RuleContext) -> RuleResult | None:
        lookup = self.lookup(context, "HINFO")
        if lookup is None or not lookup.found:
            return None

        # RFC 8482's synthesised HINFO is a correct anti-amplification measure, not a
        # disclosure. See `_RFC8482_MARKER`.
        if all(_RFC8482_MARKER in value.lower() for value in lookup.values):
            return None

        return self.fail(
            [
                self.dns_evidence(
                    lookup,
                    expected="no HINFO record — nothing consumes it and it publishes the OS",
                    observed=f"HINFO publishes {', '.join(lookup.values)}",
                ),
                self.note(
                    context,
                    subject="What this discloses",
                    observed=(
                        "the host's CPU architecture and operating system, which narrows "
                        "an attacker's exploit selection before they touch the service"
                    ),
                    expected="the record removed from the zone",
                ),
            ],
            detail_code="hinfo_record_present",
            severity=Severity.MEDIUM,
            cvss=_CVSS_HINFO,
        )

    # ── SPF RR type 99 — retired ──────────────────────────────────────

    def _spf_finding(self, context: RuleContext) -> RuleResult | None:
        lookup = self.lookup(context, "SPF")
        if lookup is None or not lookup.found:
            return None

        evidence: list[Evidence] = [
            self.dns_evidence(
                lookup,
                expected="the policy in a TXT record only — RFC 7208 §3.1 retired RR type 99",
                observed=", ".join(lookup.values),
            )
        ]

        txt = self.lookup(context, "TXT")
        has_txt_spf = txt is not None and txt.found and find_spf(txt.values) is not None

        if has_txt_spf:
            # Cleanup rather than an outage. Saying so stops the customer treating this
            # as urgent when their SPF is in fact working.
            evidence.append(
                self.note(
                    context,
                    subject="Is SPF working?",
                    observed=(
                        "yes — a valid TXT record is present and receivers use it. This "
                        "record is a leftover"
                    ),
                    expected="the deprecated SPF record removed",
                )
            )
            return self.fail(evidence, detail_code="stale_spf_record_type")

        # The policy exists ONLY in the retired type. DNS-002 reports the missing TXT
        # record; this rule names the deprecated one rather than repeating that.
        evidence.append(
            self.note(
                context,
                subject="Is SPF working?",
                observed=(
                    "no — the policy exists only in the retired record type, which no "
                    "receiver reads. DNS-002 reports the missing TXT record"
                ),
                expected="the same policy copied into a TXT record",
            )
        )
        return self.fail(evidence, detail_code="spf_only_in_deprecated_type")
