"""COK-004 — a cookie whose scope or lifetime is wider than it needs to be.

WHAT IT CHECKS
    Two weak configurations that are not about a missing flag:

      * a `Domain` broadened beyond the host that set it, so every subdomain
        receives the cookie;
      * a credential-looking cookie that persists for more than a year.

WHY IT MATTERS
    These are the cookie problems that survive a `Secure; HttpOnly; SameSite`
    audit. A session cookie scoped to `example.com` rather than `app.example.com`
    is readable by every subdomain — including the marketing site on shared
    hosting, and including whatever a subdomain takeover would put there. A
    session that persists for a year is a live credential on a shared computer
    long after the user has forgotten the site.

DETECTION
    `Set-Cookie` attributes, parsed from a response already fetched. Passive.

SEVERITY
    Medium, and MEDIUM CONFIDENCE — unlike the rest of this pack, which is High.
    A wide `Domain` can be entirely deliberate: a product genuinely spanning
    `app.` and `www.` needs one. The rule reports what it observed and declares
    that the judgement is an inference.

FALSE POSITIVE PREVENTION
    * MEDIUM CONFIDENCE, DECLARED IN THE RULE. `SCANNER_CATALOG.md` reserves High
      for what is directly observed and unambiguous. That the `Domain` is broad is
      observed; that it is WRONG is inferred, and the confidence says which is
      which rather than leaving a reader to guess.
    * THE LIFETIME CHECK APPLIES ONLY TO PROBABLE CREDENTIALS. A year-long
      preference cookie is normal and correct; reporting every one would bury the
      year-long session cookie among dozens of them.
    * `Path=/` IS NEVER REPORTED. It is the default and almost always right;
      a rule that flagged it would fire on essentially every site.
    * A `Domain` EQUAL TO THE HOST IS NOT BROAD. Setting it explicitly is
      redundant, not insecure, and redundancy is not a security finding.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.http.cookies import Cookie
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.cookies.base import OWASP_MISCONFIGURATION, CookieRule

#: A year. Long enough that no session needs it, short enough that ordinary
#: "remember me" cookies of thirty to ninety days are not swept up.
_LONG_LIVED_SECONDS = 365 * 24 * 60 * 60


@register_rule
class WeakCookieConfiguration(CookieRule):
    rule_id = "COK-004"
    slug = "weak_cookie_configuration"
    rule_name = "Weak Cookie Configuration"
    version = "1.0.0"
    severity = Severity.MEDIUM
    confidence = Confidence.MEDIUM
    confidence_strategy = "heuristic"
    knowledge_base_id = "KB-COK-004"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-565", "CWE-539")
    cvss = 4.3
    priority = 53

    async def detect(self, context: RuleContext) -> RuleResult | None:
        evidence = []

        for cookie in self.relevant_cookies(context):
            if self._domain_is_broad(cookie, context):
                evidence.append(
                    self.cookie_evidence(
                        context,
                        cookie,
                        expected="no Domain attribute, or the exact host",
                        observed=f"Domain={cookie.domain}",
                    )
                )
            if self._persists_too_long(cookie):
                evidence.append(
                    self.cookie_evidence(
                        context,
                        cookie,
                        expected="a session cookie, or a lifetime under a year",
                        observed=f"Max-Age={cookie.max_age}",
                    )
                )

        if not evidence:
            return None
        return self.fail(evidence, detail_code="weak_cookie_scope")

    @staticmethod
    def _domain_is_broad(cookie: Cookie, context: RuleContext) -> bool:
        """Whether `Domain` widens the cookie beyond the host that set it.

        A LEADING DOT IS NOT THE TEST, and testing for one would miss half of
        them. `Domain=example.com` and `Domain=.example.com` behave identically in
        current browsers — both match subdomains — because the leading dot was
        deprecated. What matters is whether the value is a proper SUFFIX of the
        host, which is exactly the condition under which extra subdomains receive
        the cookie.
        """
        if not cookie.domain:
            return False
        domain = cookie.domain.lstrip(".").lower()
        host = context.normalized_domain.lower()
        return bool(domain) and domain != host and host.endswith(domain)

    @staticmethod
    def _persists_too_long(cookie: Cookie) -> bool:
        """A credential-looking cookie that outlives a year.

        `Max-Age` ONLY, NOT `Expires`. Both express a lifetime, and `Max-Age` wins
        where both are present — but an `Expires` date has to be compared against
        the clock, which makes the check depend on when the scan ran. A finding
        that appears and disappears with the calendar is one a user cannot act on,
        so the rule reports the unambiguous form and stays silent on the other.
        """
        if not cookie.looks_like_auth_cookie or cookie.is_session_cookie:
            return False
        return cookie.max_age is not None and cookie.max_age > _LONG_LIVED_SECONDS
