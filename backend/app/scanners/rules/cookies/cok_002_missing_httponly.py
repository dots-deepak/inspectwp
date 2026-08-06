"""COK-002 — a cookie sent without the `HttpOnly` flag.

WHAT IT CHECKS
    Every non-expired cookie in the response for the `HttpOnly` attribute.

WHY IT MATTERS
    Without `HttpOnly`, `document.cookie` can read the value. That turns any
    cross-site scripting flaw — in the theme, in a plugin, in an analytics snippet
    somebody added — into session theft rather than defacement. The flag does not
    prevent the flaw; it removes the most valuable thing the flaw can reach.

DETECTION
    `Set-Cookie` attributes, parsed from a response already fetched.

SEVERITY
    High on a cookie whose name suggests a credential, Medium otherwise. CVSS 6.5
    (AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:N/A:N).

FALSE POSITIVE PREVENTION
    * EXPIRED COOKIES ARE SKIPPED — see COK-001.
    * COOKIES THAT SCRIPT IS *SUPPOSED* TO READ ARE STILL REPORTED, at the lower
      severity. A consent banner or an A/B flag legitimately needs
      `document.cookie`, and this rule cannot know which is which — but reporting
      it as Medium lets a user mark it accepted once, where staying silent would
      also silence the session cookie sitting next to it.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.cookies.base import OWASP_MISCONFIGURATION, CookieRule


@register_rule
class MissingHttpOnlyFlag(CookieRule):
    rule_id = "COK-002"
    slug = "missing_httponly_flag"
    rule_name = "Missing HttpOnly Flag"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-COK-002"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1004",)
    cvss = 6.5
    priority = 51

    async def detect(self, context: RuleContext) -> RuleResult | None:
        offenders = [c for c in self.relevant_cookies(context) if not c.http_only]
        if not offenders:
            return None

        evidence = [
            self.cookie_evidence(context, cookie, expected="HttpOnly", observed="absent")
            for cookie in offenders
        ]
        severity = max(
            (self.severity_for(c, base=Severity.MEDIUM, raised=Severity.HIGH) for c in offenders),
            key=lambda s: (s == Severity.HIGH),
        )
        return self.fail(evidence, detail_code="httponly_flag_missing", severity=severity)
