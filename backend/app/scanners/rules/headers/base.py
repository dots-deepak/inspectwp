"""`HeaderRule` — what the sixteen header rules share.

PURPOSE
    Remove the repetition from sixteen rules that all read one response header
    and judge its value.

RESPONSIBILITIES
    Category defaults and evidence construction. It contains no check; every
    judgement belongs to a rule.

ARCHITECTURE DECISIONS
    EVIDENCE IS BUILT HERE, ONCE.
    SCANNER_CATALOG.md §11 wants evidence "sufficient for users to verify the
    finding", and for a header rule that means: the header name as the server
    cased it, the value as sent, what was expected instead, and the URL the
    observation came from.

    Sixteen rules each assembling that by hand would produce sixteen slightly
    different shapes, and a report rendering them would have to accommodate all
    sixteen. Worse, the one that forgot `location` would produce a finding a
    customer cannot reproduce, and nothing would fail.

    THE ORIGINAL HEADER CASING IS QUOTED, NOT THE LOOKUP KEY.
    `Headers` preserves what arrived. A finding that says `strict-transport-
    security` when the server sent `Strict-Transport-Security` is quoting
    something the server did not send — a small inaccuracy, and the kind that
    makes a security report arguable when a customer pastes it to their host.

    THE FINAL URL IS THE LOCATION, NOT THE REGISTERED ONE.
    Headers were observed on the response that was actually served. If
    `http://example.com` redirected to `https://www.example.com`, the header came
    from the latter, and telling a customer to check the former sends them to
    look at the wrong server.

SECURITY CONSIDERATIONS
    Every rule in this pack is READ-ONLY over an already-fetched response. None
    issues a request; ADR-006's passive-only guarantee holds structurally,
    because `RuleContext` carries no client.

FUTURE INTEGRATION
    A cookie pack gets its own base with the same shape. Nothing here is
    reusable across categories, and pretending otherwise would produce a base
    class that serves neither.
"""

from __future__ import annotations

from app.models.enums import RuleCategory
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence

#: OWASP Top 10 2021 categories used across the pack.
OWASP_MISCONFIGURATION = "A05:2021"  # Security Misconfiguration
OWASP_CRYPTO_FAILURES = "A02:2021"  # Cryptographic Failures
OWASP_ACCESS_CONTROL = "A01:2021"  # Broken Access Control


class HeaderRule(BaseRule):
    """Base for every rule in the HTTP security headers pack.

    A subclass declares its metadata and implements `detect`. It does not
    override `category`, and it does not build `Evidence` by hand.
    """

    category = RuleCategory.HTTP_SECURITY_HEADERS

    #: Every rule here reads a response, so the precondition is universal.
    #:
    #: Declared once rather than sixteen times — and because it is declared, the
    #: engine skips the rule on an unreachable target instead of the rule
    #: reporting a missing header on a site that never answered.
    requires_response = True

    #: The header this rule is about. Used for evidence and for the default
    #: `observed` lookup; a rule that examines several headers leaves it empty
    #: and passes names explicitly.
    header_name: str = ""

    # ── Evidence construction — SCANNER_CATALOG.md §11 ────────────────

    def header_evidence(
        self,
        context: RuleContext,
        *,
        header: str | None = None,
        expected: str,
        observed: str | None = None,
        method: str = "response_header",
    ) -> Evidence:
        """One `Evidence` item describing a header observation.

        `observed=None` is passed through as genuinely absent — §15's "Header /
        Strict-Transport-Security / Not Found" case. It is NOT replaced with a
        placeholder string, because a report needs to distinguish "the header was
        not sent" from "the header was sent with the literal value 'Not Found'".
        """
        name = header or self.header_name
        wire_name = self._wire_name(context, name)
        value = observed if observed is not None else context.header(name)

        return Evidence(
            subject=wire_name,
            observed=value,
            expected=expected,
            location=self._location(context),
            # The reconstructed header line, which is what a customer compares
            # against `curl -I` output. Omitted when the header is absent —
            # there is no line to quote.
            raw=f"{wire_name}: {value}" if value is not None else None,
            method=method,
        )

    @staticmethod
    def _wire_name(context: RuleContext, name: str) -> str:
        """The header name as the server cased it, falling back to canonical.

        `Headers.raw_pairs()` preserves arrival casing. When the header is
        absent there is nothing to preserve, so the canonical form is used —
        a finding about a missing header still has to name it.
        """
        lowered = name.lower()
        for wire, _ in context.headers.raw_pairs():
            if wire.lower() == lowered:
                return wire
        return _canonical_case(name)

    @staticmethod
    def _location(context: RuleContext) -> str:
        """Where the observation was made. See the module docstring."""
        if context.response is not None:
            return context.response.final_url
        return context.target_url


def _canonical_case(name: str) -> str:
    """`strict-transport-security` -> `Strict-Transport-Security`.

    Only for headers that were never sent. Hyphen-separated title case matches
    how every specification and every server writes these names, so a finding
    reads the way the documentation a customer will consult reads.
    """
    return "-".join(part.capitalize() for part in name.split("-"))


__all__ = [
    "OWASP_ACCESS_CONTROL",
    "OWASP_CRYPTO_FAILURES",
    "OWASP_MISCONFIGURATION",
    "HeaderRule",
]
