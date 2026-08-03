"""DNS-002 — SPF Missing.

PURPOSE
    Report a domain with no SPF record, so any host on the internet can send mail
    claiming to be it.

DETECTION LOGIC
    The apex `TXT` lookup is conclusive and contains no record beginning `v=spf1`.

    SPF LIVES IN A TXT RECORD, NOT IN THE `SPF` RECORD TYPE. RFC 7208 §3.1 retired RR
    type 99 in 2014; publishing SPF there and nowhere else means no receiver reads it.
    A domain in that state gets this finding — the policy exists and is invisible — and
    DNS-011 additionally reports the deprecated record.

    WHY IT MATTERS EVEN FOR A DOMAIN THAT SENDS NO MAIL. SPF's absence is what makes a
    domain usable for phishing: an attacker sends invoices "from" the company, and
    receivers have nothing to check against. A parked or web-only domain is a MORE
    attractive target for that, not less, because nobody is watching its mail flow.

    RFC 7505's null MX is the correct way to say "this domain sends and receives no
    mail", and a domain publishing one still wants `v=spf1 -all`.

EVIDENCE
    The apex `TXT` lookup with every record it returned, the resolver, and the TTL —
    so a customer can see exactly what we asked and what came back.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:H/A:N) — no confidentiality impact, high integrity
    impact: mail can be forged as the domain. Requires the recipient to act on the
    forgery, which is what keeps it out of the High band.

KNOWLEDGE BASE
    KB-DNS-002.

FALSE POSITIVE PREVENTION
    * SKIPS when the `TXT` lookup is not conclusive. A `SERVFAIL` is not an absent SPF
      record, and this is the pack's likeliest false positive if the guard is missed.
    * A record present but malformed — not starting `v=spf1` — is NOT reported here.
      DNS-005 owns weak and malformed policies, so a domain gets one finding about its
      SPF rather than two.
    * TXT strings are concatenated without a separator, as RFC 7208 §3.3 requires. A
      long SPF record is split into multiple character-strings, and joining them with a
      space would corrupt the policy and could make a valid record look absent.
    * The check is case-insensitive: `V=SPF1` is valid.

PERFORMANCE
    No query of its own — the apex `TXT` lookup serves this rule, DNS-005 and DNS-011.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.helpers import find_spf
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.dns.base import (
    OWASP_IDENTIFICATION_FAILURES,
    OWASP_MISCONFIGURATION,
    DNSRule,
)

_EXPECTED = 'a TXT record beginning "v=spf1", ending "-all"'


@register_rule
class SPFMissing(DNSRule):
    rule_id = "DNS-002"
    slug = "spf_missing"
    rule_name = "SPF Missing"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-002"
    owasp = (OWASP_MISCONFIGURATION, OWASP_IDENTIFICATION_FAILURES)
    cwe = ("CWE-290", "CWE-16")
    cvss = 5.3
    priority = 20

    required_lookups = (("TXT", None),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        txt = self.lookup(context, "TXT")
        if txt is None:  # pragma: no cover - applies_to already skipped
            return None

        if find_spf(txt.values) is not None:
            return None

        evidence = [
            self.dns_evidence(
                txt,
                expected=_EXPECTED,
                observed=(
                    f"{len(txt.records)} TXT record(s), none beginning v=spf1"
                    if txt.records
                    else "no TXT records"
                ),
            )
        ]

        # A deprecated SPF RR carrying the policy is worth naming here, because the
        # operator believes they have SPF and the finding otherwise reads as wrong.
        deprecated = self.lookup(context, "SPF")
        if deprecated is not None and deprecated.found:
            evidence.append(
                self.dns_evidence(
                    deprecated,
                    expected="the policy moved into a TXT record",
                    observed=(
                        "an SPF policy exists in the deprecated SPF record type (RR 99), "
                        "which RFC 7208 retired and no receiver reads"
                    ),
                )
            )
            return self.fail(evidence, detail_code="spf_only_in_deprecated_record")

        return self.fail(evidence, detail_code="spf_absent")
