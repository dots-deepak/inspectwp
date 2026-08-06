"""COK-001 — a cookie sent without the `Secure` flag.

WHAT IT CHECKS
    Every non-expired cookie in the response for the `Secure` attribute.

WHY IT MATTERS
    Without `Secure`, the browser sends the cookie over plain HTTP. Any request to
    an `http://` URL on the domain — a hardcoded image, a mistyped link, an
    attacker-injected resource on a shared network — carries the cookie in
    cleartext. For a session cookie that is the session, handed over without any
    interaction from the user.

    HSTS reduces this and does not remove it: the first visit before the policy is
    cached is unprotected, and a subdomain outside the policy is unprotected
    permanently.

DETECTION
    `Set-Cookie` attributes, parsed from a response already fetched. Passive: no
    request is issued and no cookie is replayed.

SEVERITY
    High on a cookie whose name suggests a credential, Medium otherwise. CVSS 6.5
    (AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:N/A:N) — network position is required, which is
    what keeps it off Critical.

FALSE POSITIVE PREVENTION
    * EXPIRED COOKIES ARE SKIPPED. Clearing a cookie means re-sending it expired,
      and a deletion carries no flags. Reporting one would report every logout.
    * A cookie set over plain HTTP is still reported. `Secure` is legal there and
      simply ignored by the browser — but the site should be sending it, and a
      rule that stayed silent would go silent for exactly the sites most at risk.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.cookies.base import OWASP_MISCONFIGURATION, CookieRule


@register_rule
class MissingSecureFlag(CookieRule):
    rule_id = "COK-001"
    slug = "missing_secure_flag"
    rule_name = "Missing Secure Flag"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-COK-001"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-614", "CWE-311")
    cvss = 6.5
    priority = 50

    async def detect(self, context: RuleContext) -> RuleResult | None:
        offenders = [c for c in self.relevant_cookies(context) if not c.secure]
        if not offenders:
            return None

        # ONE EVIDENCE ITEM PER COOKIE, and the severity of the WORST one. The
        # Findings Engine fingerprints on location, so each cookie remains
        # separately resolvable; the rule-level severity has to be a single value,
        # and taking the lowest would bury a session cookie behind a preference.
        evidence = [
            self.cookie_evidence(context, cookie, expected="Secure", observed="absent")
            for cookie in offenders
        ]
        severity = max(
            (self.severity_for(c, base=Severity.MEDIUM, raised=Severity.HIGH) for c in offenders),
            key=lambda s: (s == Severity.HIGH),
        )
        return self.fail(evidence, detail_code="secure_flag_missing", severity=severity)
