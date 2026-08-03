"""HDR-003 — Missing X-Frame-Options.

PURPOSE
    Report a site that can be framed by any other site, enabling clickjacking.

DETECTION LOGIC
    `X-Frame-Options` is absent AND the CSP has no `frame-ancestors` directive.

    THE CSP CHECK IS THE ENTIRE DIFFICULTY OF THIS RULE. `frame-ancestors`
    supersedes X-Frame-Options in the CSP specification, and every current
    browser prefers it when both are present. A site that ships
    `Content-Security-Policy: frame-ancestors 'self'` and no X-Frame-Options is
    correctly protected by modern standards.

    A rule that reported it anyway would be telling a customer who did the modern
    thing to add a deprecated header. That is not a harmless false positive —
    it actively pushes configuration backwards, and it makes the scanner look
    like it does not understand the standards it audits.

EVIDENCE
    Absent X-Frame-Options, `DENY` or `SAMEORIGIN` as the expectation, and the
    final URL. When a CSP exists but lacks `frame-ancestors`, the policy is
    quoted so the customer sees which header to extend rather than which to add.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 4.3
    (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:L/A:N) — clickjacking needs the victim to
    interact, and its impact is limited to actions that user could already take.

FALSE POSITIVE PREVENTION
    * `frame-ancestors` in the CSP satisfies the rule — see above.
    * `frame-ancestors 'none'` and a restrictive allowlist both count; only its
      absence triggers the finding.
    * A present-but-weak X-Frame-Options is HDR-010's finding, not this one. This
      rule reports only absence, so a site with `ALLOW-FROM` gets one accurate
      finding rather than two overlapping ones.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import parse_csp

_FRAME_ANCESTORS = "frame-ancestors"


@register_rule
class MissingXFrameOptions(HeaderRule):
    rule_id = "HDR-003"
    slug = "missing_x_frame_options"
    rule_name = "Missing X-Frame-Options"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-HDR-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1021",)
    cvss = 4.3

    header_name = c.X_FRAME_OPTIONS
    priority = 30

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if context.has_header(self.header_name) and context.header(self.header_name):
            return None

        # The modern equivalent. See DETECTION LOGIC — treating this as
        # unprotected would push a correctly configured site backwards.
        policy = parse_csp(context.header(c.CSP))
        if policy is not None and policy.has(_FRAME_ANCESTORS):
            return None

        evidence = [self.header_evidence(context, expected="DENY or SAMEORIGIN")]

        if policy is not None:
            evidence.append(
                self.header_evidence(
                    context,
                    header=c.CSP,
                    observed=policy.raw,
                    expected=f"a {_FRAME_ANCESTORS} directive in the existing policy",
                )
            )

        return self.fail(
            evidence,
            detail_code="no_framing_protection",
        )
