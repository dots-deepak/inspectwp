"""DNS-010 — Multiple MX Misconfiguration.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range; recorded in
ROADMAP.md.

PURPOSE
    Report MX records that will not deliver mail reliably, or that contradict each
    other.

DETECTION LOGIC
    Four defects, in descending seriousness:

      1. AN MX TARGET THAT IS A CNAME. RFC 2181 §10.3 forbids it outright. Some senders
         follow it anyway, some reject the domain, so delivery becomes
         sender-dependent — the worst kind of mail fault to diagnose. Medium.
      2. AN MX TARGET THAT DOES NOT RESOLVE. Mail to the domain fails at that priority.
         Medium.
      3. A NULL MX ALONGSIDE REAL ONES. RFC 7505's `0 .` means "this domain accepts no
         mail"; publishing it with real exchangers is a contradiction receivers resolve
         inconsistently. Medium.
      4. EVERY MX AT THE SAME PRIORITY, with more than one. Low.

    CASE 4 IS DELIBERATELY LOW AND IS NOT A DEFECT IN ITSELF. Equal priorities mean
    senders distribute across the hosts rather than preferring one — which is exactly
    what a load-balanced mail platform wants, and Google Workspace and Microsoft 365
    both publish sets with distinct priorities while plenty of correct setups do not.
    It is reported because the operator may have intended failover ordering and not got
    it, and the evidence says which reading applies.

    A NULL MX ALONE PASSES. It is the correct, standards-blessed way to declare a domain
    accepts no mail, and `example.com` itself publishes one. Reporting it would flag the
    correct configuration.

EVIDENCE
    Every MX record with its priority and target, the resolution outcome for the two
    highest-priority targets, and the resolver.

SEVERITY
    Medium for cases 1–3 with CVSS 5.3 — mail delivery is affected, which is
    availability with an integrity edge where a fallback host is less well secured. Low
    for case 4 with CVSS 3.1. Declared Medium.

KNOWLEDGE BASE
    KB-DNS-010.

FALSE POSITIVE PREVENTION
    * A NULL MX ALONE PASSES — see DETECTION LOGIC. This is the control that matters,
      because the naive check reports it as "MX target does not resolve".
    * No MX at all PASSES. A domain that receives no mail is not misconfigured, and
      DNS-002 and DNS-003 already cover its spoofability.
    * Only the two highest-priority targets are resolved, so a domain with twelve
      exchangers does not spend the query ceiling. The evidence says how many were
      checked, so the finding never implies the whole set was verified.
    * SKIPS when the MX lookup is not conclusive, and a target whose own lookup was
      inconclusive is not reported as unresolvable.

PERFORMANCE
    No query of its own — the MX lookup and up to two target resolutions were made once.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.collector import MAX_MX_TARGETS
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import OWASP_MISCONFIGURATION, DNSRule

#: RFC 7505's null MX target.
NULL_MX = "."

_EXPECTED = "each MX pointing at a resolvable A or AAAA name, never a CNAME"
_CVSS_DELIVERY = 5.3
_CVSS_PRIORITY = 3.1


@register_rule
class MXMisconfiguration(DNSRule):
    rule_id = "DNS-010"
    slug = "mx_misconfiguration"
    rule_name = "Multiple MX Misconfiguration"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-010"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = _CVSS_DELIVERY
    priority = 80

    required_lookups = (("MX", None),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        mx = self.lookup(context, "MX")
        if mx is None or not mx.found:
            # No MX — the domain receives no mail, which is not a misconfiguration.
            return None

        real = [record for record in mx.records if record.value != NULL_MX]
        null_mx = [record for record in mx.records if record.value == NULL_MX]

        # A null MX alone is correct. See FALSE POSITIVE PREVENTION.
        if null_mx and not real:
            return None

        base = self.dns_evidence(
            mx,
            expected=_EXPECTED,
            observed=", ".join(f"{r.priority} {r.value}" for r in mx.records),
        )

        # Case 3 — the contradiction.
        if null_mx and real:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="Null MX alongside real exchangers",
                        observed=(
                            "RFC 7505's `0 .` declares the domain accepts no mail, and it "
                            "is published beside hosts that do — receivers resolve the "
                            "contradiction inconsistently"
                        ),
                        expected="either the null MX alone, or only real exchangers",
                    ),
                ],
                detail_code="null_mx_with_real_exchangers",
            )

        # Cases 1 and 2 — the targets actually checked.
        checked = sorted(real, key=lambda record: record.priority or 0)[:MAX_MX_TARGETS]
        problems: list[Evidence] = []

        for record in checked:
            cname = self.lookup(context, "CNAME", record.value)
            if cname is not None and cname.found:
                problems.append(
                    self.dns_evidence(
                        cname,
                        expected="an A or AAAA record, not a CNAME",
                        observed=(
                            f"{record.value} is a CNAME to {', '.join(cname.values)} — "
                            "RFC 2181 §10.3 forbids this and delivery becomes sender-dependent"
                        ),
                        subject=f"MX target {record.value}",
                    )
                )
                continue

            address = self.lookup(context, "A", record.value)
            # Only report unresolvable when the lookup CONCLUSIVELY says so.
            if address is not None and address.conclusive and not address.found:
                problems.append(
                    self.dns_evidence(
                        address,
                        expected="a resolvable address",
                        observed=f"{record.value} does not resolve ({address.status.value})",
                        subject=f"MX target {record.value}",
                    )
                )

        if problems:
            problems.insert(0, base)
            problems.append(self._coverage_note(context, len(checked), len(real)))
            detail = (
                "mx_target_is_cname"
                if any("CNAME" in (item.observed or "") for item in problems)
                else "mx_target_unresolvable"
            )
            return self.fail(problems, detail_code=detail)

        # Case 4 — no failover ordering.
        priorities = {record.priority for record in real}
        if len(real) > 1 and len(priorities) == 1:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="MX priorities",
                        observed=(
                            f"all {len(real)} exchangers share priority "
                            f"{next(iter(priorities))}, so senders distribute across them "
                            "rather than preferring one"
                        ),
                        expected=(
                            "distinct priorities if failover ordering was intended — equal "
                            "priorities are correct for a load-balanced platform"
                        ),
                    ),
                ],
                detail_code="mx_no_failover_ordering",
                severity=Severity.LOW,
                cvss=_CVSS_PRIORITY,
            )

        return None

    def _coverage_note(self, context: RuleContext, checked: int, total: int) -> Evidence:
        """How many targets were resolved, so the finding does not imply all were."""
        return self.note(
            context,
            subject="Targets checked",
            observed=f"{checked} of {total} exchangers resolved, highest priority first",
            expected="verify the remainder yourself if the set is large",
        )
