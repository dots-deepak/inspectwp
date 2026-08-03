"""`DNSRule` — what the twelve DNS rules share.

PURPOSE
    Give the pack one category, one precondition, and one evidence shape.

RESPONSIBILITIES
    Defaults and construction. Every judgement is a rule's.

ARCHITECTURE DECISIONS
    A LOOKUP THAT WAS NOT CONCLUSIVE CANNOT SUPPORT A FINDING, and this base is where
    that becomes structural rather than a habit.

    DNS has five outcomes and two of them mean "we do not know". A rule that read
    `SERVFAIL` as absence would report "SPF missing" because a resolver was briefly
    unwell — and it would do so at High confidence, on a domain that is correctly
    configured. That is the pack's most likely false positive and the one that would
    damage trust most, because the customer can see their own record.

    So `require_conclusive()` is the guard, every absence-reporting rule calls it, and
    the rule SKIPS rather than passing when the answer is unknown. `rules_skipped` then
    says honestly that a check did not run.

    `requires_response` IS FALSE FOR THIS PACK ALONE.
    Every other rule in the scanner needs the HTTP response. DNS rules do not: a domain
    whose web server is down still has SPF, DMARC and DNSSEC records, and its email
    posture is exactly as reportable. Inheriting the default would silently drop twelve
    rules for every site having a bad day.

    THE RESOLVER IS NAMED IN EVERY FINDING. DNS answers differ by vantage point, so a
    finding a customer cannot reproduce from their own network is one they will dispute.
    `dns_evidence` includes it, which is also what the Step 19 brief's evidence list
    requires.

SECURITY CONSIDERATIONS
    No rule here resolves anything. `BaseRule` has no resolver and `RuleContext` carries
    none — the collector made every query, so the brief's exclusions on zone transfers,
    enumeration and amplification hold for the rules by construction.

FUTURE INTEGRATION
    An MTA-STS or BIMI rule subclasses this and reads a lookup the collector added.
"""

from __future__ import annotations

from typing import Any

from app.models.enums import RuleCategory
from app.scanners.collectors.dns.records import DNSLookup, DNSSnapshot
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence

#: OWASP Top 10 2021 categories used across the pack.
OWASP_MISCONFIGURATION = "A05:2021"  # Security Misconfiguration
OWASP_IDENTIFICATION_FAILURES = "A07:2021"  # Identification and Authentication Failures
OWASP_INTEGRITY_FAILURES = "A08:2021"  # Software and Data Integrity Failures


class DNSRule(BaseRule):
    """Base for every `DNS-*` rule."""

    category = RuleCategory.DNS

    #: DNS needs no HTTP response — see ARCHITECTURE DECISIONS.
    requires_response = False

    #: Lookups this rule needs, as `(record_type, name_or_None)`. `None` means the
    #: scanned domain. Used by `applies_to` so each rule declares its dependencies
    #: instead of repeating the guard.
    required_lookups: tuple[tuple[str, str | None], ...] = ()

    def applies_to(self, context: RuleContext) -> bool:
        """Skip when the DNS phase did not produce what this rule needs.

        Checks CONCLUSIVENESS, not merely presence. A `SERVFAIL` lookup exists in the
        snapshot and cannot support a finding either way.
        """
        snapshot = self.snapshot(context)
        if snapshot is None:
            return False

        for record_type, name in self.required_lookups:
            lookup = snapshot.get(record_type, self._resolve_name(snapshot, name))
            if lookup is None or not lookup.conclusive:
                return False
        return True

    # ── Access ────────────────────────────────────────────────────────

    @staticmethod
    def snapshot(context: RuleContext) -> DNSSnapshot | None:
        """The DNS snapshot, or None when the phase did not run."""
        return context.dns_snapshot

    def lookup(
        self, context: RuleContext, record_type: str, name: str | None = None
    ) -> DNSLookup | None:
        snapshot = self.snapshot(context)
        if snapshot is None:
            return None
        return snapshot.get(record_type, self._resolve_name(snapshot, name))

    @staticmethod
    def _resolve_name(snapshot: DNSSnapshot, name: str | None) -> str:
        """A relative label becomes absolute against the scanned domain.

        `"_dmarc"` -> `"_dmarc.example.com"`. Absolute names pass through, so a rule can
        pass either without knowing which it has.
        """
        if name is None:
            return snapshot.domain
        if name.endswith(snapshot.domain):
            return name
        return f"{name}.{snapshot.domain}"

    # ── Evidence ──────────────────────────────────────────────────────

    def dns_evidence(
        self,
        lookup: DNSLookup,
        *,
        expected: str,
        observed: str | None = None,
        subject: str | None = None,
    ) -> Evidence:
        """One DNS observation, with the brief's five required fields.

        Queried record, returned value, resolver, TTL, timestamp — the last three
        folded into `raw` and `observed_at` so a report renders them without needing to
        know the DNS model.
        """
        values = ", ".join(str(record) for record in lookup.records)
        return Evidence(
            subject=subject or f"{lookup.name} {lookup.record_type}",
            observed=observed if observed is not None else (values or None),
            expected=expected,
            location=lookup.name,
            raw=(
                f"{lookup.name} {lookup.record_type} -> {lookup.status.value}"
                f"{f': {values}' if values else ''}"
                f" [resolver {lookup.resolver}"
                f"{f', ttl {lookup.min_ttl}' if lookup.min_ttl is not None else ''}]"
            ),
            method="dns_query",
        )

    def note(
        self,
        context: RuleContext,
        *,
        subject: str,
        observed: str | None,
        expected: str,
    ) -> Evidence:
        """An observation that is not itself a lookup — a count, a conclusion, a caveat."""
        snapshot = self.snapshot(context)
        return Evidence(
            subject=subject,
            observed=observed,
            expected=expected,
            location=snapshot.domain if snapshot else context.normalized_domain,
            method="dns_query",
        )

    def require_conclusive(self, *lookups: Any) -> bool:
        """Whether every supplied lookup can support a finding.

        Used inside `detect` for lookups a rule needs only on some paths, where
        `required_lookups` would skip the rule unnecessarily.
        """
        return all(lookup is not None and lookup.conclusive for lookup in lookups)


__all__ = [
    "OWASP_IDENTIFICATION_FAILURES",
    "OWASP_INTEGRITY_FAILURES",
    "OWASP_MISCONFIGURATION",
    "DNSRule",
]
