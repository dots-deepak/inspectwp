"""INF-003 — X-Powered-By Header.

PURPOSE
    Report the presence of a header whose only purpose is to name the technology
    stack.

DETECTION LOGIC
    `X-Powered-By` is present and non-empty.

    THE HEADER ITSELF IS THE FINDING, not its value. Unlike `Server`, which HTTP
    defines and which some infrastructure needs, `X-Powered-By` has no protocol
    function whatsoever — nothing consumes it, no client behaviour depends on it,
    and removing it breaks nothing. It exists to advertise the stack.

    That is what makes this rule unusually clean: there is no configuration to
    weigh, no legitimate use to preserve, and the remediation is one directive.

EVIDENCE
    The header as sent with its value, `omitted entirely` as the expectation, and
    the final URL.

SEVERITY
    Low, per SCANNER_CATALOG.md §7. CVSS 3.7
    (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N) — reconnaissance value only.

    Deliberately Low even when the value carries a version. The VERSION is
    INF-002's finding for PHP and INF-011's for anything else; this rule reports
    the header's presence, so a site running PHP gets one Medium for the version
    and one Low for the header, each with its own remediation.

KNOWLEDGE BASE
    KB-INF-003.

FALSE POSITIVE PREVENTION
    * An empty value passes. Some middleware sets the header blank, which
      discloses nothing and is functionally equivalent to removing it.
    * A value that discloses only a framework name and no version is still
      reported, because the header should not be there at all — but the evidence
      states what was disclosed so the customer can judge urgency.
    * No inference: the rule reads one header and reports what it contains.

PERFORMANCE
    One header lookup. No request.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.patterns import has_version

_HEADER = "x-powered-by"
_EXPECTED = "omitted entirely — the header has no protocol function"


@register_rule
class XPoweredByHeader(DisclosureRule):
    rule_id = "INF-003"
    slug = "x_powered_by_header"
    rule_name = "X-Powered-By Header"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-INF-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 30

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(_HEADER)
        if not value or not value.strip():
            return None

        return self.fail(
            self.header_evidence(context, _HEADER, expected=_EXPECTED),
            detail_code="version_disclosed" if has_version(value) else "header_present",
        )
