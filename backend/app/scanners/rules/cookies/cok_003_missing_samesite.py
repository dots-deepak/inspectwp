"""COK-003 — a cookie sent without a `SameSite` attribute.

WHAT IT CHECKS
    Every non-expired cookie for an explicit `SameSite` attribute, and reports
    `SameSite=None` without `Secure` as the more serious variant.

WHY IT MATTERS
    `SameSite` is what stops a cookie riding along on a request the user did not
    make — the cross-site request forgery defence that needs no token. Browsers now
    default an absent attribute to `Lax`, which is why this is Medium rather than
    High: the protection is usually there, but it is the browser's default rather
    than the site's decision, and it varies by browser and by version.

    `SameSite=None` is the case worth separating. It explicitly opts OUT of the
    protection, and the specification requires `Secure` alongside it — a browser
    seeing `None` without `Secure` rejects the cookie entirely, so the
    configuration is both less safe and usually simply broken.

DETECTION
    `Set-Cookie` attributes, parsed from a response already fetched. Passive.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 4.3
    (AV:N/AC:L/PR:N/UI:R/S:U/C:N/I:L/A:N) — cross-site request forgery requires a
    user to visit an attacker's page.

FALSE POSITIVE PREVENTION
    * EXPIRED COOKIES ARE SKIPPED — see COK-001.
    * `SameSite=None` WITH `Secure` IS NOT REPORTED. It is a deliberate and
      correctly-configured choice: a payment iframe or an embedded widget
      genuinely needs cross-site cookies, and flagging it would flag a
      requirement.
    * `Lax` AND `Strict` ARE BOTH ACCEPTED. Preferring `Strict` is a usability
      trade-off a scanner has no basis to make for a site it cannot log into.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.http.cookies import SameSite
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.cookies.base import OWASP_MISCONFIGURATION, CookieRule


@register_rule
class MissingSameSiteAttribute(CookieRule):
    rule_id = "COK-003"
    slug = "missing_samesite_attribute"
    rule_name = "Missing SameSite Attribute"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-COK-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-1275", "CWE-352")
    cvss = 4.3
    priority = 52

    async def detect(self, context: RuleContext) -> RuleResult | None:
        absent = []
        none_without_secure = []

        for cookie in self.relevant_cookies(context):
            if cookie.same_site is SameSite.ABSENT:
                absent.append(cookie)
            elif cookie.same_site is SameSite.NONE and not cookie.secure:
                # `None` without `Secure` is rejected outright by current
                # browsers, so this is a broken cookie as well as an unsafe one.
                none_without_secure.append(cookie)

        if not absent and not none_without_secure:
            return None

        evidence = [
            self.cookie_evidence(
                context, cookie, expected="SameSite=Lax or SameSite=Strict", observed="absent"
            )
            for cookie in absent
        ] + [
            self.cookie_evidence(
                context,
                cookie,
                expected="SameSite=None with Secure, or SameSite=Lax",
                observed="SameSite=None without Secure",
            )
            for cookie in none_without_secure
        ]

        # The broken variant leads, because it is the one a browser is already
        # refusing — a user reading "missing SameSite" would not learn that their
        # cookie is being dropped entirely.
        detail = "samesite_none_without_secure" if none_without_secure else "samesite_absent"
        return self.fail(evidence, detail_code=detail)
