"""`CookieRule` — what the four cookie rules share.

PURPOSE
    Remove the repetition from four rules that all iterate the same cookie jar
    and judge one attribute of each cookie.

RESPONSIBILITIES
    Category defaults, the shared skip conditions, and evidence construction. It
    contains no check; every judgement belongs to a rule.

ARCHITECTURE DECISIONS

    THE VALUE IS NEVER IN THE EVIDENCE. `Cookie.to_evidence()` already refuses to
    include it, and this class never reaches around that. A session cookie's value
    IS the credential — a finding quoting one would put a live session token into
    the database, into a report, and into whatever the customer forwards that
    report to.

    Its LENGTH is published instead, which is what anything commenting on entropy
    or truncation actually needs.

    A DELETED COOKIE IS NOT A FINDING, and this is the false positive that would
    otherwise dominate the pack. The standard way to clear a cookie is to re-send
    it already expired — `Max-Age=0` or a date in the past — and such a cookie
    carries no flags because it carries nothing at all. Reporting "missing Secure
    flag" on a logout response is reporting the logout.

    ONE FINDING PER COOKIE, NOT ONE PER RULE. A site setting eight cookies without
    `HttpOnly` has eight problems in eight places, and a single finding saying
    "some cookies lack HttpOnly" cannot be verified, cannot be resolved
    individually, and cannot be deduplicated when one of them is fixed. The
    Findings Engine fingerprints on `location`, so the cookie name goes there.

    RELEVANCE IS WEIGHTED BY NAME, AND NEVER TREATED AS PROOF.
    `Cookie.looks_like_auth_cookie` is a heuristic over the cookie's NAME. It is
    used to RAISE severity on a cookie that is probably a session token, never to
    suppress a finding on one that is probably not — a rule that stayed silent
    because a name looked harmless would miss every session cookie with a custom
    name, which is most of them.

SECURITY CONSIDERATIONS
    Every rule in this pack is READ-ONLY over cookies already parsed from a
    response the scanner had fetched anyway. None issues a request, sets a cookie,
    or replays one. ADR-006's passive-only guarantee holds structurally.
"""

from __future__ import annotations

from app.models.enums import Confidence, RuleCategory, Severity
from app.scanners.http.cookies import Cookie
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence

#: `SCANNER_CATALOG.md` maps this pack to A05. A missing cookie flag is a
#: configuration that was never set, not a broken access control.
OWASP_MISCONFIGURATION = "A05:2021"


class CookieRule(BaseRule):
    """Shared behaviour for the cookie pack.

    `evidence_type` is `cookie` so a client rendering a finding knows the shape
    before it reads one — the same contract `supports_verification` provides for
    the Verify button.
    """

    category = RuleCategory.COOKIES
    confidence = Confidence.HIGH
    evidence_type = "cookie"
    supports_verification = True

    def relevant_cookies(self, context: RuleContext) -> list[Cookie]:
        """The cookies worth judging.

        EXPIRED COOKIES ARE EXCLUDED. See the module docstring: an expired cookie
        is a deletion, and a deletion has no flags to be missing.

        AN EMPTY JAR IS NOT AN ERROR, it is the normal state of a static site.
        Returning an empty list makes every rule in the pack pass, which is
        correct: a site that sets no cookies has no cookie problems.
        """
        return [cookie for cookie in context.cookies if not cookie.is_expired]

    def cookie_evidence(
        self,
        context: RuleContext,
        cookie: Cookie,
        *,
        expected: str,
        observed: str,
    ) -> Evidence:
        """One `Evidence` item describing one cookie.

        `subject` IS THE COOKIE NAME, and `location` is the name too rather than
        the URL. The Findings Engine fingerprints on `location`, so putting the URL
        there would collapse eight cookies on one page into one finding that
        resolves the moment any single cookie is fixed.

        `raw` IS THE ATTRIBUTE LIST, NEVER THE `Set-Cookie` LINE. The real header
        contains the value. What a customer needs to compare against is the flags,
        and those are safe to quote.
        """
        return Evidence(
            subject=cookie.name,
            observed=observed,
            expected=expected,
            location=cookie.name,
            raw=self._attributes(cookie),
            method="cookie_attribute",
        )

    @staticmethod
    def _attributes(cookie: Cookie) -> str:
        """The cookie's attributes, reconstructed without its value.

        Deliberately looks like the `Set-Cookie` line a customer would recognise,
        with `<redacted>` where the credential was — so it is comparable against
        their own configuration without being quotable as one.
        """
        parts = [f"{cookie.name}=<redacted>"]
        if cookie.domain:
            parts.append(f"Domain={cookie.domain}")
        if cookie.path:
            parts.append(f"Path={cookie.path}")
        if cookie.max_age is not None:
            parts.append(f"Max-Age={cookie.max_age}")
        if cookie.expires is not None:
            parts.append(f"Expires={cookie.expires.isoformat()}")
        if cookie.secure:
            parts.append("Secure")
        if cookie.http_only:
            parts.append("HttpOnly")
        if cookie.same_site.value != "absent":
            parts.append(f"SameSite={cookie.same_site.value}")
        return "; ".join(parts)

    def severity_for(self, cookie: Cookie, *, base: Severity, raised: Severity) -> Severity:
        """`raised` when the name suggests a credential, `base` otherwise.

        A missing `HttpOnly` on a session cookie means cross-site scripting yields
        the session; the same flag missing on a language preference means an
        attacker learns the language. Reporting both at one severity makes the
        first invisible in a list sorted by severity.

        NEVER USED TO SUPPRESS. See the module docstring — the heuristic reads a
        name, and most session cookies have custom names.
        """
        return raised if cookie.looks_like_auth_cookie else base


__all__ = ["OWASP_MISCONFIGURATION", "CookieRule"]
