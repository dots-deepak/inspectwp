"""HDR-013 — Missing Cross-Origin-Opener-Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report a page that shares its browsing context group with any window that
    opens it, leaving it reachable through a `window.opener` reference.

DETECTION LOGIC
    `Cross-Origin-Opener-Policy` is absent, or set to `unsafe-none`.

    THE RULE APPLIES TO HTML DOCUMENTS ONLY. COOP governs browsing contexts, and
    a JSON or image response has none — the header is meaningless there and
    browsers ignore it. `requires_html` handles this, so a scan of an API endpoint
    skips the rule rather than reporting a header that would do nothing.

EVIDENCE
    Absent header, `same-origin` as the expectation, and the final URL.

SEVERITY
    Low. Without COOP a cross-origin opener retains a handle to this window, which
    enables cross-window attacks and the timing side channels that motivated the
    header. None of that is exploitable on its own — it requires the victim to
    have been opened from an attacker's page.

    CVSS 3.1 (AV:N/AC:H/PR:N/UI:R/S:N/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * `same-origin-allow-popups` PASSES. It is the correct setting for a site with
      OAuth or payment popups, which need to keep an opener relationship to the
      window they opened. Requiring bare `same-origin` would tell such a site to
      break its own login flow — a recommendation actively worse than the finding.
    * `unsafe-none` is treated as a present-and-explicit opt-out and reported with
      its own `detail_code`, so a customer who chose it deliberately can see the
      scanner read their choice correctly rather than assuming the header was lost.
    * Non-HTML responses are skipped, not passed.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import normalize_token

_UNSAFE_NONE = "unsafe-none"


@register_rule
class MissingCOOP(HeaderRule):
    rule_id = "HDR-013"
    slug = "missing_cross_origin_opener_policy"
    rule_name = "Missing Cross-Origin-Opener-Policy"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-013"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1021",)
    cvss = 3.1

    header_name = c.COOP
    #: COOP governs browsing contexts, which only a document has. See DETECTION
    #: LOGIC — this makes the rule skip rather than misreport on an API response.
    requires_html = True
    priority = 90

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = normalize_token(context.header(self.header_name))

        # `same-origin-allow-popups` is correct for OAuth and payment flows.
        # See FALSE POSITIVE PREVENTION.
        if value in c.COOP_STRONG_VALUES:
            return None

        return self.fail(
            self.header_evidence(context, expected="same-origin or same-origin-allow-popups"),
            detail_code="explicit_unsafe_none" if value == _UNSAFE_NONE else "header_absent",
        )
