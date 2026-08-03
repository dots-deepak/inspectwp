"""SRV-012 — Improper Cache-Control Headers.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a page that a shared cache may store when it should not, or that declares
    nothing about caching at all.

DETECTION LOGIC
    Three cases, and the first is the only one above Info:

      1. `Cache-Control: public` on a response that also SETS A COOKIE. Medium.
      2. No `Cache-Control` and no `Expires` at all. Low.
      3. `Cache-Control: no-store` missing on a page that looks authenticated. Info.

    CASE 1 IS THE ONE THAT MATTERS, and it is worth being precise about why. A shared
    cache — a CDN, a corporate proxy — stores a `public` response and serves it to
    other users. If that response also carried a `Set-Cookie`, the cache may serve one
    visitor's session cookie to the next. The combination is the finding; neither
    header alone is.

    This is a real and recurring failure. A caching plugin marks everything `public`
    for performance, the login page issues a session cookie, and the two meet at the
    CDN.

    CASE 2 IS LOW BECAUSE THE DEFAULT IS USUALLY BENIGN. Without directives, a cache
    applies heuristic freshness — typically brief, and shared caches are conservative
    about responses with cookies. Declaring intent is better; its absence is not an
    exposure.

    CASE 3 IS INFO AND DELIBERATELY WEAK EVIDENCE. Whether a page is "authenticated"
    cannot be determined passively — a scan is never logged in. The signal used is a
    `Set-Cookie` with a session-shaped name, which indicates the page participates in
    sessions. Anything stronger would be inference, which §16 forbids at High
    confidence.

EVIDENCE
    The `Cache-Control` and `Expires` headers as sent, whether a cookie was issued
    alongside, the URL, and an edge annotation — a CDN frequently rewrites these, so
    the customer needs to know where to look.

SEVERITY
    Medium for case 1 with CVSS 5.3; Low for case 2 with 3.1; Info for case 3 with no
    score. Declared Low, because case 2 is the commonest.

    Case 1 is not High: exploitation needs a shared cache in the path that ignores the
    cookie, and well-behaved caches do not. Reporting it at High would overstate what
    the scanner can see, since it cannot observe the cache's behaviour.

KNOWLEDGE BASE
    KB-SRV-012.

FALSE POSITIVE PREVENTION
    * `public` ALONE IS NOT REPORTED. A static marketing page marked `public` is
      correct and desirable, and flagging it would fire on most well-run sites.
    * `private` with a cookie PASSES. `private` is exactly the right directive there —
      a browser cache may store it, a shared cache may not.
    * `no-store` or `no-cache` with a cookie PASSES.
    * A CDN is annotated, not suppressed. `Cache-Control` is one of the headers an
      edge most often rewrites, so the origin may differ — but what the visitor
      receives is what was observed.
    * Case 3 requires a session-shaped cookie name, not merely any cookie. An
      analytics cookie does not make a page authenticated.

PERFORMANCE
    No request. Three header lookups and one directive split.
"""

from __future__ import annotations

from app.models.enums import Confidence, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

_CACHE_CONTROL = "cache-control"
_EXPIRES = "expires"
_SET_COOKIE = "set-cookie"

#: Directives that stop a shared cache storing the response.
_PROTECTIVE = ("private", "no-store", "no-cache")

#: Cookie-name fragments that indicate the page participates in sessions.
#:
#: Used ONLY for the Info case, and only as a weak signal — see DETECTION LOGIC.
_SESSION_HINTS = ("session", "sess", "sid", "auth", "token", "logged_in", "wordpress_")

_CVSS_PUBLIC_WITH_COOKIE = 5.3
_CVSS_NO_DIRECTIVES = 3.1


@register_rule
class ImproperCacheControl(ServerRule):
    rule_id = "SRV-012"
    slug = "improper_cache_control"
    rule_name = "Improper Cache-Control Headers"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-012"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-524", "CWE-525")
    cvss = _CVSS_NO_DIRECTIVES
    #: The `public`-with-cookie case is directly observed, but the "authenticated
    #: page" signal is a judgement about a cookie name. §16 reserves High for direct
    #: observation, so the rule declares Medium.
    confidence = Confidence.MEDIUM
    priority = 60

    async def detect(self, context: RuleContext) -> RuleResult | None:
        raw = context.header(_CACHE_CONTROL)
        directives = self._directives(raw)
        cookie_names = self._cookie_names(context)

        edge = self.edge_evidence(context)

        # Case 1 — a shared cache may store a response that carried a cookie.
        if "public" in directives and cookie_names and not (set(directives) & set(_PROTECTIVE)):
            evidence = [
                self.header_evidence(
                    context,
                    _CACHE_CONTROL,
                    expected="private, no-store, or no-cache on any response that sets a cookie",
                ),
                Evidence(
                    subject="Set-Cookie on a publicly cacheable response",
                    # The NAMES, not the values. A cookie value is a credential;
                    # COK rules own the attributes and this rule owns the pairing.
                    observed=f"cookies issued: {', '.join(cookie_names)}",
                    expected="no cookie on a response a shared cache may store",
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(
                evidence,
                detail_code="public_cache_with_cookie",
                severity=Severity.MEDIUM,
                cvss=_CVSS_PUBLIC_WITH_COOKIE,
            )

        # Case 2 — nothing declared at all.
        if raw is None and context.header(_EXPIRES) is None:
            evidence = [
                self.header_evidence(
                    context,
                    _CACHE_CONTROL,
                    expected="an explicit directive — the caching intent should be stated",
                ),
                Evidence(
                    subject="Expires",
                    observed=None,
                    expected="present, or Cache-Control used instead",
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(evidence, detail_code="no_cache_directives")

        # Case 3 — a session page without no-store.
        if cookie_names and self._session_like(cookie_names) and "no-store" not in directives:
            evidence = [
                self.header_evidence(
                    context,
                    _CACHE_CONTROL,
                    expected="no-store on a page that participates in sessions",
                ),
                Evidence(
                    subject="Session-shaped cookie issued",
                    observed=", ".join(cookie_names),
                    expected=(
                        "informational — the scan is never authenticated, so whether "
                        "this page is behind a login cannot be observed"
                    ),
                    location=self.location(context),
                    method="response_header",
                ),
            ]
            if edge is not None:
                evidence.append(edge)
            return self.fail(
                evidence,
                detail_code="session_page_without_no_store",
                severity=Severity.INFO,
                cvss=None,
            )

        return None

    @staticmethod
    def _directives(raw: str | None) -> tuple[str, ...]:
        if not raw:
            return ()
        return tuple(
            token.strip().lower().split("=")[0] for token in raw.split(",") if token.strip()
        )

    @staticmethod
    def _cookie_names(context: RuleContext) -> tuple[str, ...]:
        """Cookie NAMES from every `Set-Cookie` header. Never the values."""
        names: list[str] = []
        for value in context.headers.get_all(_SET_COOKIE):
            name = value.split("=", 1)[0].strip()
            if name:
                names.append(name)
        return tuple(names)

    @staticmethod
    def _session_like(names: tuple[str, ...]) -> bool:
        lowered = [name.lower() for name in names]
        return any(hint in name for name in lowered for hint in _SESSION_HINTS)
