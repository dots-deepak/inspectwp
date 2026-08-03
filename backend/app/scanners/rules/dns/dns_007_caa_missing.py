"""DNS-007 — CAA Record Missing.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range; recorded in
ROADMAP.md.

PURPOSE
    Report a domain that does not restrict which certificate authorities may issue for
    it.

DETECTION LOGIC
    The apex `CAA` lookup is conclusive and absent, or present with only an `iodef`
    property and no `issue` property.

    WHAT CAA ACTUALLY DOES, because it is often overstated. Since 2017 every publicly
    trusted CA is required by the CA/Browser Forum baseline requirements to check CAA
    before issuing. With no CAA record, any of the hundred-plus trusted CAs may issue a
    certificate for the domain — so an attacker who can pass any one CA's domain
    validation gets a certificate the whole world trusts.

    CAA narrows that to the CAs you name. It does not stop a compromised CA and it does
    not stop an attacker who controls your DNS — a CAA record is only as strong as the
    zone it lives in, which is why this pairs with DNSSEC.

    AN `iodef`-ONLY RECORD IS REPORTED SEPARATELY. `iodef` supplies a contact for
    violation reports and restricts nothing. A domain with only `iodef` has a CAA record
    and no issuance policy, which reads as configured and is not.

EVIDENCE
    The `CAA` lookup with every property it returned, the resolver, and the TTL.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:L/A:N) — mis-issuance requires an
    attacker to pass a CA's domain validation, which is a high bar, and CAA is a
    narrowing control rather than a barrier.

    Deliberately not Medium: the great majority of well-run domains have no CAA record,
    and a Medium here would rank it alongside a missing SPF policy, which is materially
    more exploitable.

KNOWLEDGE BASE
    KB-DNS-007.

FALSE POSITIVE PREVENTION
    * SKIPS when the `CAA` lookup is not conclusive.
    * A record with any `issue` or `issuewild` property PASSES, whatever CA it names.
      Deciding that a customer named the wrong CA would be a judgement about their
      procurement, not a security observation.
    * `issue ";"` — which forbids all issuance — PASSES. It is a valid and deliberate
      policy for a domain that should never have a certificate.
    * CAA is checked by CAs walking UP the tree from the requested name, so a parent's
      record covers a subdomain. This scanner examines the domain it was given; the
      article says to check the organisational domain, because publishing at the apex is
      the fix either way.

PERFORMANCE
    No query — the apex `CAA` lookup was collected once.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.dns.base import OWASP_MISCONFIGURATION, DNSRule

_EXPECTED = '0 issue "the CA you use" at the apex'

#: Properties that actually restrict issuance. `iodef` does not.
_RESTRICTING = ("issue", "issuewild")


@register_rule
class CAARecordMissing(DNSRule):
    rule_id = "DNS-007"
    slug = "caa_record_missing"
    rule_name = "CAA Record Missing"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-DNS-007"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-295",)
    cvss = 3.7
    priority = 50

    required_lookups = (("CAA", None),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        caa = self.lookup(context, "CAA")
        if caa is None:  # pragma: no cover - applies_to already skipped
            return None

        if not caa.found:
            return self.fail(
                [
                    self.dns_evidence(caa, expected=_EXPECTED, observed="no CAA records"),
                    self.note(
                        context,
                        subject="Consequence",
                        observed=(
                            "any publicly trusted certificate authority may issue for this "
                            "domain — an attacker who passes any one CA's domain validation "
                            "gets a universally trusted certificate"
                        ),
                        expected="issuance restricted to the CAs you actually use",
                    ),
                ],
                detail_code="caa_absent",
            )

        # Present. Does anything actually restrict issuance?
        restricting = [
            value for value in caa.values if any(prop in value.lower() for prop in _RESTRICTING)
        ]
        if restricting:
            return None

        return self.fail(
            [
                self.dns_evidence(
                    caa,
                    expected=_EXPECTED,
                    observed="CAA records present, but none carries an issue or issuewild property",
                ),
                self.note(
                    context,
                    subject="What the existing record does",
                    observed=(
                        "iodef supplies a contact for violation reports and restricts "
                        "nothing — the record reads as configured and permits every CA"
                    ),
                    expected="an issue property naming your CA, alongside the iodef contact",
                ),
            ],
            detail_code="caa_no_issue_property",
        )
