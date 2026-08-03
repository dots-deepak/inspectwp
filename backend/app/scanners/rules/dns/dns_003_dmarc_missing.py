"""DNS-003 — DMARC Missing.

PURPOSE
    Report a domain with no DMARC record, so receivers have no instruction about what
    to do when SPF and DKIM fail.

DETECTION LOGIC
    The `_dmarc.<domain>` `TXT` lookup is conclusive and contains no record beginning
    `v=DMARC1`.

    DMARC IS WHAT MAKES SPF AND DKIM WORTH HAVING. SPF authorises sending hosts and
    DKIM signs messages, but neither tells a receiver what to DO on failure — and
    neither checks the address the recipient actually sees. DMARC supplies both: the
    policy, and alignment between the visible `From` header and the authenticated
    domain.

    Without it, a forgery that fails SPF is still delivered, because nothing asked the
    receiver to reject it. A domain with a perfect `-all` SPF record and no DMARC is
    still spoofable in every mailbox whose provider defaults to accepting.

    THE FINDING IS WORSE WHEN SPF EXISTS, and the evidence says so. It means the
    operator did the harder half and stopped before the half that produces the effect.

EVIDENCE
    The `_dmarc` lookup with its status, the resolver, and whether SPF is present — so
    the customer can see how close they already are.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:H/A:N) — as DNS-002. High integrity impact, needing
    recipient action.

KNOWLEDGE BASE
    KB-DNS-003.

FALSE POSITIVE PREVENTION
    * SKIPS when the `_dmarc` lookup is not conclusive. A `SERVFAIL` on `_dmarc` looks
      exactly like absence to a naive check, and this is where that mistake would be
      made.
    * `NXDOMAIN` for `_dmarc` IS a conclusive absence — the label does not exist, which
      is the normal way a domain has no DMARC.
    * A record present but weak — `p=none` — is NOT reported here. DNS-006 owns that,
      so a domain gets one DMARC finding rather than two.
    * The check is case-insensitive on the tag but the value is compared exactly:
      `v=DMARC1` only. RFC 7489 §6.3 requires that exact version string.
    * An organisational-domain DMARC record covers subdomains, but this scanner
      examines the domain it was given. A subdomain scan reporting "DMARC missing" when
      the parent has a record is a real false positive, and the article says to check
      the organisational domain — the passive fix is for the operator to publish at the
      level they intend.

PERFORMANCE
    No query of its own — the `_dmarc` lookup serves this rule and DNS-006.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.helpers import DMARC_PREFIX_LABEL, find_dmarc, find_spf
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.dns.base import (
    OWASP_IDENTIFICATION_FAILURES,
    OWASP_MISCONFIGURATION,
    DNSRule,
)

_EXPECTED = 'a TXT record at _dmarc beginning "v=DMARC1", with p=reject and rua='


@register_rule
class DMARCMissing(DNSRule):
    rule_id = "DNS-003"
    slug = "dmarc_missing"
    rule_name = "DMARC Missing"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-003"
    owasp = (OWASP_MISCONFIGURATION, OWASP_IDENTIFICATION_FAILURES)
    cwe = ("CWE-290", "CWE-16")
    cvss = 5.3
    priority = 30

    required_lookups = (("TXT", DMARC_PREFIX_LABEL),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        dmarc = self.lookup(context, "TXT", DMARC_PREFIX_LABEL)
        if dmarc is None:  # pragma: no cover - applies_to already skipped
            return None

        if find_dmarc(dmarc.values) is not None:
            return None

        evidence = [
            self.dns_evidence(
                dmarc,
                expected=_EXPECTED,
                observed=(
                    f"{len(dmarc.records)} TXT record(s), none beginning v=DMARC1"
                    if dmarc.records
                    else f"no record at {dmarc.name} ({dmarc.status.value})"
                ),
            )
        ]

        apex_txt = self.lookup(context, "TXT")
        if apex_txt is not None and apex_txt.found and find_spf(apex_txt.values):
            # The operator did the harder half. Saying so changes the message from
            # "you have done nothing" to "you are one record away".
            evidence.append(
                self.note(
                    context,
                    subject="SPF is already published",
                    observed=(
                        "SPF authorises sending hosts, but nothing tells receivers what "
                        "to do when it fails, and nothing checks the visible From address"
                    ),
                    expected="a DMARC record to make the existing SPF record effective",
                )
            )
            return self.fail(evidence, detail_code="dmarc_absent_with_spf_present")

        return self.fail(evidence, detail_code="dmarc_absent")
