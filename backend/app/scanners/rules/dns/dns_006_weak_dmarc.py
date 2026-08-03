"""DNS-006 — Weak DMARC Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range; recorded in
ROADMAP.md.

PURPOSE
    Report a DMARC record that exists but asks receivers to do nothing, or applies to
    only a fraction of mail.

DETECTION LOGIC
    The record exists (so DNS-003 passed) and one of:

      1. `p=` absent or unrecognised — RFC 7489 §6.3 requires it, so the record is
         invalid and receivers ignore it. Medium.
      2. `p=none` — monitoring mode. Medium.
      3. `p=quarantine` or `p=reject` with `pct` below 100 — the policy applies to a
         sample. Medium.
      4. `p=none` with no `rua=` — monitoring mode with nobody receiving the
         monitoring. Medium, and named separately.
      5. `sp=none` under an enforcing `p=` — subdomains are unprotected while the
         parent is. Low.

    CASE 4 IS THE ONE WORTH SEPARATING, and it is the commonest DMARC state on the
    internet. `p=none` is the correct first step: it asks receivers to report without
    acting, so an operator can see what enforcement would break before enabling it.

    Without `rua=`, nobody receives those reports. The record cannot progress to
    enforcement, because the information needed to progress is being discarded. It is
    not a rollout in progress; it is a rollout that never started, and it will sit there
    for years. Saying that is more useful than reporting `p=none` generically.

    CASE 3 IS THE QUIET ONE. `p=reject; pct=10` rejects a tenth of forgeries and
    delivers nine tenths, while the record reads as fully enforcing. `pct` is a rollout
    control and is frequently left behind.

EVIDENCE
    The record verbatim, the effective policy, the percentage, whether reporting is
    configured, and the subdomain policy.

SEVERITY
    Medium for cases 1–4 with CVSS 5.3 — the same band as DNS-003, because a policy
    receivers ignore is close to no policy. Low for case 5 with CVSS 3.7: the
    organisational domain is protected and the gap is subdomains.

KNOWLEDGE BASE
    KB-DNS-006.

FALSE POSITIVE PREVENTION
    * `p=quarantine` and `p=reject` at `pct=100` PASS. Quarantine is a legitimate
      permanent choice for a domain that cannot risk false rejections.
    * An absent record is DNS-003's finding; this rule returns None for it.
    * `p=none` WITH `rua` is still reported, but as a rollout in progress rather than a
      dead configuration — the detail code and evidence differ, so a customer mid-rollout
      reads a different message.
    * A non-numeric `pct` is treated as 100, which is what RFC 7489 says receivers do.
      Treating it as 0 would invent a finding from a typo.
    * SKIPS when the `_dmarc` lookup is not conclusive.

PERFORMANCE
    No query — the `_dmarc` lookup is shared with DNS-003.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.helpers import DMARC_PREFIX_LABEL, find_dmarc, parse_dmarc
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import (
    OWASP_IDENTIFICATION_FAILURES,
    OWASP_MISCONFIGURATION,
    DNSRule,
)

_VALID_POLICIES = ("none", "quarantine", "reject")
_ENFORCING = ("quarantine", "reject")

_EXPECTED = "p=reject (or p=quarantine) at pct=100, with rua= configured"
_CVSS_WEAK = 5.3
_CVSS_SUBDOMAIN = 3.7


@register_rule
class WeakDMARCPolicy(DNSRule):
    rule_id = "DNS-006"
    slug = "weak_dmarc_policy"
    rule_name = "Weak DMARC Policy"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-006"
    owasp = (OWASP_MISCONFIGURATION, OWASP_IDENTIFICATION_FAILURES)
    cwe = ("CWE-290", "CWE-16")
    cvss = _CVSS_WEAK
    priority = 31

    required_lookups = (("TXT", DMARC_PREFIX_LABEL),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        lookup = self.lookup(context, "TXT", DMARC_PREFIX_LABEL)
        if lookup is None:  # pragma: no cover - applies_to already skipped
            return None

        raw = find_dmarc(lookup.values)
        if raw is None:
            # Absent — DNS-003's finding.
            return None

        policy = parse_dmarc(raw)
        if policy is None:  # pragma: no cover - raw is not None here
            return None

        base = self.dns_evidence(lookup, expected=_EXPECTED, observed=raw)

        # Case 1 — no usable policy tag.
        if policy.policy not in _VALID_POLICIES:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="p tag",
                        observed=(
                            f"{policy.policy!r} is not one of none, quarantine, reject"
                            if policy.policy
                            else "absent"
                        ),
                        expected=(
                            "p=reject — RFC 7489 §6.3 requires the tag, and without it "
                            "receivers ignore the record"
                        ),
                    ),
                ],
                detail_code="dmarc_policy_tag_invalid",
            )

        # Cases 2 and 4 — monitoring mode.
        if policy.is_monitor_only:
            evidence: list[Evidence] = [
                base,
                self.note(
                    context,
                    subject="Policy",
                    observed="p=none — receivers are asked to report but not to act",
                    expected="p=quarantine, then p=reject once reports show nothing legitimate fails",
                ),
            ]
            if not policy.has_reporting:
                # The dead configuration. See DETECTION LOGIC.
                evidence.append(
                    self.note(
                        context,
                        subject="Aggregate reporting",
                        observed=(
                            "no rua= address, so nobody receives the reports p=none exists "
                            "to produce — the policy cannot progress to enforcement"
                        ),
                        expected="rua=mailto:dmarc@yourdomain, then raise the policy",
                    )
                )
                return self.fail(evidence, detail_code="dmarc_monitor_only_without_reporting")

            evidence.append(
                self.note(
                    context,
                    subject="Aggregate reporting",
                    observed=f"reports go to {', '.join(policy.rua)}",
                    expected="a rollout in progress — raise the policy once reports are clean",
                )
            )
            return self.fail(evidence, detail_code="dmarc_monitor_only")

        # Case 3 — enforcing but partially applied.
        if policy.is_partially_applied:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="Percentage applied",
                        observed=(
                            f"pct={policy.percentage} — p={policy.policy} applies to "
                            f"{policy.percentage}% of mail, and the rest is delivered"
                        ),
                        expected="pct=100, or the tag removed since 100 is the default",
                    ),
                ],
                detail_code="dmarc_partially_applied",
            )

        # Case 5 — subdomains excluded from an otherwise enforcing policy.
        if policy.policy in _ENFORCING and policy.subdomain_policy == "none":
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="Subdomain policy",
                        observed=(
                            f"sp=none while p={policy.policy} — every subdomain is "
                            "spoofable, including ones that do not exist"
                        ),
                        expected=f"sp={policy.policy}, or the tag removed so p applies",
                    ),
                ],
                detail_code="dmarc_subdomains_unprotected",
                severity=Severity.LOW,
                cvss=_CVSS_SUBDOMAIN,
            )

        return None
