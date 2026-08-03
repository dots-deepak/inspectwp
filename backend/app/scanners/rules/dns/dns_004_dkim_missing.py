"""DNS-004 — DKIM Missing.

PURPOSE
    Report a mail-using domain with no discoverable DKIM key, so its messages carry no
    cryptographic signature.

DETECTION LOGIC
    None of the eight known selectors under `_domainkey` returns a usable key.

    THIS RULE REPORTS AT MEDIUM CONFIDENCE, AND THAT IS THE MOST IMPORTANT THING ABOUT
    IT. DNS offers no way to enumerate names under `_domainkey`, so DKIM can only be
    found by asking for selectors you already know. If a domain uses a custom selector —
    `mail2024`, `corp-eu`, anything — this rule cannot see it and would be wrong to
    claim otherwise.

    So the finding states which selectors were checked, says plainly that a custom one
    would not be found, and reports Confidence.MEDIUM. §16 reserves High for a directly
    observed fact; "we asked eight names and none answered" is not the same fact as
    "there is no DKIM".

    IT ONLY FIRES ON A DOMAIN THAT USES EMAIL. A domain with no MX and no SPF may not
    use mail at all, and telling it to configure DKIM would be advice about a service it
    does not run. Presence of MX (it receives) or SPF (it sends) is the precondition.

    A REVOKED KEY IS NOT A PRESENT KEY. RFC 6376 §3.6.1 makes an empty `p=` a
    revocation, and `example.com` publishes exactly that under a wildcard to signal that
    it sends no mail. A rule that treated `v=DKIM1; p=` as DKIM being configured would
    pass every such domain — which is why `DKIMKey.is_present` checks the key material
    rather than the record's existence.

EVIDENCE
    Every selector queried with its outcome, the resolver, and an explicit statement of
    the method's limit.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:H/A:N) — as DNS-002 and DNS-003.

KNOWLEDGE BASE
    KB-DNS-004.

FALSE POSITIVE PREVENTION
    * MEDIUM CONFIDENCE, with the reason in the evidence — see DETECTION LOGIC.
    * SKIPS entirely when no MX and no SPF exist: no evidence the domain uses email.
    * SKIPS when the selector lookups were not conclusive.
    * A revoked key (`p=` empty) is treated as absent, and a key in testing mode
      (`t=y`) is treated as present but noted — receivers are asked to ignore its
      results, so it is not yet doing anything.
    * Eight selectors, each a documented provider default. A longer guessed list would
      be brute force, which the Step 19 brief excludes.

PERFORMANCE
    No query of its own — the eight selector lookups were made once by the collector.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.collectors.dns.helpers import (
    DKIM_SELECTORS,
    dkim_name,
    find_spf,
    parse_dkim,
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

_EXPECTED = "a DKIM key published at the selector the mail provider signs with"


@register_rule
class DKIMMissing(DNSRule):
    rule_id = "DNS-004"
    slug = "dkim_missing"
    rule_name = "DKIM Missing"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-DNS-004"
    owasp = (OWASP_MISCONFIGURATION, OWASP_IDENTIFICATION_FAILURES)
    cwe = ("CWE-290",)
    cvss = 5.3
    #: See DETECTION LOGIC. Selector probing cannot establish absence.
    confidence = Confidence.MEDIUM
    priority = 40

    def applies_to(self, context: RuleContext) -> bool:
        """Only for a domain that demonstrably uses email, with conclusive lookups."""
        snapshot = self.snapshot(context)
        if snapshot is None:
            return False

        if not self._uses_email(context):
            return False

        # Every selector must have been conclusively answered. A partially probed set
        # cannot support "none of them exists".
        for selector, _provider in DKIM_SELECTORS:
            lookup = snapshot.get("TXT", dkim_name(selector, snapshot.domain))
            if lookup is None or not lookup.conclusive:
                return False
        return True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        snapshot = self.snapshot(context)
        if snapshot is None:  # pragma: no cover - applies_to already skipped
            return None

        evidence: list[Evidence] = []
        testing_only: list[str] = []

        for selector, provider in DKIM_SELECTORS:
            lookup = snapshot.get("TXT", dkim_name(selector, snapshot.domain))
            if lookup is None:  # pragma: no cover - applies_to already skipped
                return None

            key = None
            for value in lookup.values:
                candidate = parse_dkim(selector, value)
                if candidate is not None and candidate.is_present:
                    key = candidate
                    break

            if key is not None:
                if not key.testing:
                    # A usable key exists. Nothing to report.
                    return None
                testing_only.append(selector)

            # `dns_evidence` rather than a hand-built `Evidence`, so the resolver and
            # TTL reach the payload. Constructed by hand at first, and a live check
            # caught that the resolver — which the Step 19 brief lists as a required
            # evidence field — was missing from every DKIM finding.
            evidence.append(
                self.dns_evidence(
                    lookup,
                    expected=_EXPECTED,
                    observed=self._describe(lookup),
                    subject=f"{selector}._domainkey ({provider})",
                )
            )

        if testing_only:
            # A key exists but receivers are asked to ignore its results, so DKIM is
            # published and not yet doing anything.
            evidence.append(
                self.note(
                    context,
                    subject="Selector in testing mode",
                    observed=f"{', '.join(testing_only)} publishes t=y",
                    expected="testing mode removed so receivers act on the signature",
                )
            )
            return self.fail(evidence, detail_code="dkim_testing_mode_only")

        evidence.append(self._limit_note(context))
        return self.fail(evidence, detail_code="no_known_selector_found")

    # ── Helpers ───────────────────────────────────────────────────────

    def _uses_email(self, context: RuleContext) -> bool:
        """Whether the domain receives or sends mail.

        A domain with neither MX nor SPF may not use email, and advising it to configure
        DKIM would be advice about a service it does not run.

        TWO DECLARATIONS OF "NO MAIL" ARE HONOURED, and both were needed:

          * A NULL MX. RFC 7505's `0 .` is the domain declaring it accepts no mail — the
            opposite of evidence that it does.
          * `v=spf1 -all` WITH NO MECHANISMS. This one was found by a live check: an
            earlier version read the mere PRESENCE of an SPF record as the domain sending
            mail, and so reported DKIM missing on `example.com` — which publishes a null
            MX and `-all` precisely to declare that it does neither.

        `SPFPolicy.authorises_no_sender` is the test. A record that authorises any host
        still counts as evidence of sending, which is the point.
        """
        mx = self.lookup(context, "MX")
        if mx is not None and mx.found:
            real_targets = [record for record in mx.records if record.value not in ("", ".")]
            if real_targets:
                return True

        txt = self.lookup(context, "TXT")
        if txt is None or not txt.found:
            return False

        raw = find_spf(txt.values)
        if raw is None:
            return False

        policy = parse_spf(raw)
        return policy is not None and not policy.authorises_no_sender

    @staticmethod
    def _describe(lookup) -> str:
        if not lookup.found:
            return f"no record ({lookup.status.value})"
        for value in lookup.values:
            key = parse_dkim(lookup.name, value)
            if key is None:
                continue
            if key.revoked:
                # RFC 6376 §3.6.1 — a deliberate revocation, not a missing record.
                return "present but REVOKED (p= is empty)"
            if key.testing:
                return f"present in testing mode (t=y), {key.key_length} chars of key material"
        return "present but no usable key material"

    def _limit_note(self, context: RuleContext) -> Evidence:
        """The method's limit, stated in the finding rather than hidden.

        This is what justifies Medium confidence, and a customer whose custom selector
        we could not see needs to read it before disputing the finding.
        """
        return self.note(
            context,
            subject="Limit of this check",
            observed=(
                "DNS cannot be enumerated, so only known provider selectors were "
                f"queried ({', '.join(name for name, _ in DKIM_SELECTORS)}). A custom "
                "selector would not be found by this method"
            ),
            expected="confirm the selector your mail provider signs with",
        )
