"""DNS-001 — DNSSEC Not Enabled.

PURPOSE
    Report a zone that publishes no DNSSEC keys, so its answers cannot be verified.

DETECTION LOGIC
    The apex `DNSKEY` lookup is conclusive and absent.

    TWO SIGNALS ARE READ, AND THE SECOND IS THE INTERESTING ONE:

      1. `DNSKEY` present or absent — whether the zone is signed at all.
      2. The `AD` flag on the apex `A` answer — whether a VALIDATING resolver verified
         the chain. Keys published with a broken chain of trust are worse than no keys,
         because the zone becomes unreachable for validating resolvers rather than
         merely unverified.

    A `SERVFAIL` ON A SIGNED ZONE IS A SPECIFIC AND SERIOUS STATE. A validating
    resolver returns SERVFAIL when signatures do not verify. So `DNSKEY` present plus
    `SERVFAIL` elsewhere means the zone is signed and BROKEN — visitors using a
    validating resolver, which now includes most public resolvers, cannot resolve the
    domain at all. That is reported at High, not Low, because it is an outage rather
    than a missing control.

EVIDENCE
    The `DNSKEY` lookup, the resolver that answered, and whether the `AD` flag was set
    on an independent lookup.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:N/I:L/A:N) —
    unsigned DNS permits answer forgery by an attacker positioned to do it, which is a
    high bar; the impact is integrity rather than confidentiality.

    ESCALATED TO HIGH with CVSS 7.5 when keys are published and validation fails. That
    is an availability finding: the domain is unresolvable for validating clients.

KNOWLEDGE BASE
    KB-DNS-001.

FALSE POSITIVE PREVENTION
    * SKIPS when the `DNSKEY` lookup is not conclusive. A timeout is not an unsigned
      zone.
    * The `AD` flag is only INTERPRETED when the resolver in use validates. A missing
      `AD` on a non-validating resolver means nothing, so its absence alone never
      produces the escalated finding — that requires `DNSKEY` present AND a SERVFAIL.
    * DNSSEC being absent is extremely common and is a deliberate choice for many
      operators. The finding is Low and the article says so, rather than implying
      negligence.

PERFORMANCE
    No query of its own; `DNSKEY` and the apex `A` were collected once.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.collectors.dns.records import DNSStatus
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import (
    OWASP_INTEGRITY_FAILURES,
    OWASP_MISCONFIGURATION,
    DNSRule,
)

_EXPECTED = "DNSKEY records published, and a DS record in the parent zone"
_CVSS_BROKEN_CHAIN = 7.5


@register_rule
class DNSSECNotEnabled(DNSRule):
    rule_id = "DNS-001"
    slug = "dnssec_not_enabled"
    rule_name = "DNSSEC Not Enabled"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-DNS-001"
    owasp = (OWASP_MISCONFIGURATION, OWASP_INTEGRITY_FAILURES)
    cwe = ("CWE-350",)
    cvss = 3.7
    priority = 10
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.3 names this rule explicitly: "Requires DNS-level interference."
    exploitability = Exploitability.THEORETICAL

    required_lookups = (("DNSKEY", None),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        dnskey = self.lookup(context, "DNSKEY")
        if dnskey is None:  # pragma: no cover - applies_to already skipped
            return None

        apex = self.lookup(context, "A")

        if dnskey.found:
            # Signed. The only remaining question is whether the chain verifies —
            # see DETECTION LOGIC for why a broken chain is worse than no signing.
            if apex is not None and apex.status is DNSStatus.SERVFAIL:
                return self.fail(
                    [
                        self.dns_evidence(
                            dnskey,
                            expected="a signed zone whose signatures verify",
                            observed=f"{len(dnskey.records)} DNSKEY record(s) published",
                        ),
                        self.dns_evidence(
                            apex,
                            expected="a resolvable address record",
                            observed="SERVFAIL — a validating resolver refused the answer",
                        ),
                        self.note(
                            context,
                            subject="Consequence",
                            observed=(
                                "the domain does not resolve for validating resolvers, "
                                "which now includes most public ones"
                            ),
                            expected="a verifying chain of trust, or DNSSEC removed cleanly",
                        ),
                    ],
                    detail_code="dnssec_validation_failing",
                    severity=Severity.HIGH,
                    cvss=_CVSS_BROKEN_CHAIN,
                )
            return None

        evidence: list[Evidence] = [
            self.dns_evidence(dnskey, expected=_EXPECTED, observed="no DNSKEY records")
        ]
        if apex is not None and apex.found:
            evidence.append(
                Evidence(
                    subject="Answer authentication",
                    observed=(
                        "the resolver did not mark answers as authenticated"
                        if not apex.authenticated
                        else "answers were marked authenticated"
                    ),
                    expected="authenticated answers, which requires a signed zone",
                    location=apex.name,
                    method="dns_query",
                )
            )

        return self.fail(evidence, detail_code="zone_not_signed")
