"""DNS-005 — Weak SPF Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented DNS range so DNS-001 to
DNS-004 keep their documented meanings. Recorded in ROADMAP.md.

PURPOSE
    Report an SPF record that exists but authorises too much, or that receivers will
    discard entirely.

DETECTION LOGIC
    The record exists (so DNS-002 passed) and one of:

      1. `+all`, or a BARE `all` — the record authorises every host on the internet.
         High.
      2. TWO OR MORE SPF records — RFC 7208 §3.2 makes this a `permerror`, and the
         domain has no working SPF at all. High.
      3. MORE THAN TEN DNS-LOOKUP MECHANISMS — RFC 7208 §4.6.4's limit. Also a
         `permerror`. High.
      4. `?all` (neutral) — the record expresses no opinion. Medium.
      5. No `all` mechanism at all — the default is neutral. Medium.
      6. Malformed — does not begin `v=spf1`. Medium.

    A BARE `all` IS THE TRAP, and it is why `SPFPolicy.effective_all` exists. RFC 7208
    §4.6.2 defaults an unqualified mechanism to `+`, so
    `v=spf1 include:_spf.example.com all` looks restrictive and permits the entire
    internet. An operator reading their own record would not see it.

    THE TEN-LOOKUP LIMIT IS THE DEFECT OPERATORS MOST OFTEN HAVE WITHOUT KNOWING.
    Each `include`, `a`, `mx`, `ptr`, `exists` and `redirect` costs a DNS lookup, and
    exceeding ten makes the record a `permerror` — which most receivers treat as no SPF.
    So a domain can have a carefully written `-all` policy that does nothing, and
    nothing in its own configuration says so. Counting it needs no extra queries: the
    mechanisms are visible in the record text.

    `~all` (SOFTFAIL) IS NOT REPORTED. It is the recommended setting during rollout and
    a legitimate permanent choice — receivers usually treat softfail as a strong spam
    signal. Reporting it would flag the configuration most correctly-run domains have.

EVIDENCE
    The record verbatim, the effective `all` qualifier, the lookup count against the
    limit, and the resolver.

SEVERITY
    High for cases 1–3 with CVSS 7.1, Medium for 4–6 with 5.3. Declared Medium.

    Cases 1–3 are High because the domain has NO effective sender authorisation despite
    appearing to. Cases 4–6 are Medium because the record is weak rather than absent —
    the same band as DNS-002.

KNOWLEDGE BASE
    KB-DNS-005.

FALSE POSITIVE PREVENTION
    * `~all` passes — see DETECTION LOGIC. This is the control that keeps the rule from
      firing on well-run domains.
    * `-all` passes.
    * An absent record is DNS-002's finding; this rule returns None for it.
    * The lookup count is derived from the record text and is an UPPER BOUND on what a
      receiver would count: nested `include` chains cost more lookups than the record
      shows, so a record this rule considers within the limit may still exceed it. The
      evidence says the count is of directly visible mechanisms, so the finding never
      claims more precision than it has. Resolving the chain would cost a query per
      include and is not worth the budget.
    * TXT strings are concatenated per RFC 7208 §3.3 before parsing.

PERFORMANCE
    No query — the apex `TXT` lookup is shared with DNS-002 and DNS-011.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.dns.helpers import (
    SPF_MAX_LOOKUPS,
    count_spf_records,
    find_spf,
    parse_spf,
)
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.dns.base import (
    OWASP_IDENTIFICATION_FAILURES,
    OWASP_MISCONFIGURATION,
    DNSRule,
)

_EXPECTED = 'a single record ending "-all", with ten or fewer lookup mechanisms'
_CVSS_INEFFECTIVE = 7.1
_CVSS_WEAK = 5.3


@register_rule
class WeakSPFPolicy(DNSRule):
    rule_id = "DNS-005"
    slug = "weak_spf_policy"
    rule_name = "Weak SPF Policy"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-005"
    owasp = (OWASP_MISCONFIGURATION, OWASP_IDENTIFICATION_FAILURES)
    cwe = ("CWE-290", "CWE-16")
    cvss = _CVSS_WEAK
    priority = 21

    required_lookups = (("TXT", None),)

    async def detect(self, context: RuleContext) -> RuleResult | None:
        txt = self.lookup(context, "TXT")
        if txt is None:  # pragma: no cover - applies_to already skipped
            return None

        raw = find_spf(txt.values)
        if raw is None:
            # Absent — DNS-002's finding.
            return None

        policy = parse_spf(raw)
        if policy is None:  # pragma: no cover - raw is not None here
            return None

        record_count = count_spf_records(txt.values)
        base = self.dns_evidence(txt, expected=_EXPECTED, observed=raw)

        # ── Cases that make the record ineffective ────────────────────

        if record_count > 1:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="SPF record count",
                        observed=f"{record_count} records beginning v=spf1",
                        expected=(
                            "exactly one — RFC 7208 §3.2 makes multiple records a "
                            "permerror, so the domain has no working SPF"
                        ),
                    ),
                ],
                detail_code="multiple_spf_records",
                severity=Severity.HIGH,
                cvss=_CVSS_INEFFECTIVE,
            )

        if policy.permits_everything:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="Effective all qualifier",
                        observed=(
                            f"{policy.effective_all}all — every host on the internet is "
                            "authorised to send as this domain"
                            + (
                                " (a bare `all` defaults to `+all` per RFC 7208 §4.6.2)"
                                if policy.all_qualifier == ""
                                else ""
                            )
                        ),
                        expected="-all",
                    ),
                ],
                detail_code="spf_permits_all_senders",
                severity=Severity.HIGH,
                cvss=_CVSS_INEFFECTIVE,
            )

        if policy.exceeds_lookup_limit:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="DNS lookup mechanisms",
                        observed=(
                            f"{policy.lookup_count} directly visible, over RFC 7208 "
                            f"§4.6.4's limit of {SPF_MAX_LOOKUPS} — the record is a "
                            "permerror and most receivers ignore it entirely"
                        ),
                        expected=f"{SPF_MAX_LOOKUPS} or fewer, flattening includes if needed",
                    ),
                ],
                detail_code="spf_exceeds_lookup_limit",
                severity=Severity.HIGH,
                cvss=_CVSS_INEFFECTIVE,
            )

        # ── Cases that make the record weak ───────────────────────────

        if policy.malformed:
            return self.fail([base, self._malformed_note(context)], detail_code="spf_malformed")

        if policy.is_neutral:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="Effective all qualifier",
                        observed="?all — the record expresses no opinion, which receivers treat as no SPF",
                        expected="-all, or ~all during rollout",
                    ),
                ],
                detail_code="spf_neutral",
            )

        if policy.all_qualifier is None:
            return self.fail(
                [
                    base,
                    self.note(
                        context,
                        subject="all mechanism",
                        observed="absent — receivers apply a neutral result by default",
                        expected="-all, or ~all during rollout",
                    ),
                    self._lookup_note(context, policy),
                ],
                detail_code="spf_no_all_mechanism",
            )

        return None

    def _malformed_note(self, context: RuleContext) -> Evidence:
        return self.note(
            context,
            subject="Record syntax",
            observed='does not begin "v=spf1", so no receiver will parse it as SPF',
            expected='the record beginning exactly "v=spf1"',
        )

    def _lookup_note(self, context: RuleContext, policy) -> Evidence:
        """The count, stated as an upper bound. See FALSE POSITIVE PREVENTION."""
        return self.note(
            context,
            subject="DNS lookup mechanisms",
            observed=(
                f"{policy.lookup_count} directly visible (nested includes cost more, "
                "which this check does not resolve)"
            ),
            expected=f"{SPF_MAX_LOOKUPS} or fewer counted by the receiver",
        )
