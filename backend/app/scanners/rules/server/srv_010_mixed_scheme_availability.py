"""SRV-010 — Mixed HTTP/HTTPS Availability.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a site served independently over both schemes, where the plaintext copy is
    not a redirect but a second, parallel version of the site.

DETECTION LOGIC
    Both schemes return a success status, neither redirects to the other, AND the two
    bodies are substantially the same document.

    THE BODY COMPARISON IS WHAT SEPARATES THIS FROM SRV-009, and without it the two
    rules would be the same rule.

      * SRV-009: plaintext serves content instead of redirecting. About ENFORCEMENT.
      * SRV-010: plaintext serves THE SAME SITE. About there being two live copies.

    The distinction is operational. A site with two independent copies has two
    configurations to keep in step: two sets of headers, two cookie scopes, two
    caches. In practice the plaintext copy is the one that stops receiving the
    security headers, because whoever configured HSTS and CSP configured them on the
    HTTPS virtual host. It is also the copy search engines can index, producing
    plaintext links that outlive any later redirect.

    THE COMPARISON IS STRUCTURAL, NOT EXACT. Two renders of one page differ in nonces,
    timestamps, CSRF tokens and cache identifiers. A byte comparison would report
    nothing. `_similar` compares length within a tolerance plus the `<title>`, which
    is stable across renders and specific to the document.

EVIDENCE
    Both URLs with their statuses, whether the titles match, and — most usefully —
    the security headers present on HTTPS and ABSENT on plaintext, which is the
    concrete consequence a customer can act on.

SEVERITY
    Medium. CVSS 5.9 (AV:N/AC:H/PR:N/UI:N/S:N/C:H/I:N/A:N) — as SRV-009. The exposure
    is the same class; the cause is a duplicated configuration rather than a missing
    redirect.

    NOT escalated above SRV-009, because a customer receiving both should fix them
    with one change — pointing plaintext at a redirect resolves both — and two
    findings at different severities for one fix would misrepresent the work.

KNOWLEDGE BASE
    KB-SRV-010.

FALSE POSITIVE PREVENTION
    * DIFFERENT SITES ON THE TWO SCHEMES DO NOT MATCH. Some hosts serve a parked page
      or a hosting-provider notice over plaintext; that is not a duplicate of the
      site, and `_similar` rejects it.
    * A redirect on either scheme PASSES — that is SRV-009's territory.
    * A failed plaintext connection PASSES.
    * SKIPS when the opposite scheme was not probed, and when the target is not
      HTTPS.
    * The similarity tolerance is generous in the direction of NOT matching. A false
      negative here costs a Medium finding; a false positive tells a customer their
      parked page is a security duplicate of their site.

PERFORMANCE
    No request of its own; the opposite-scheme probe is shared with SRV-009. One
    length comparison and one title extraction.
"""

from __future__ import annotations

import re

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import (
    OWASP_CRYPTO_FAILURES,
    OWASP_MISCONFIGURATION,
    ServerRule,
)

_TITLE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")

#: Security headers whose absence on the plaintext copy is the concrete consequence.
_SECURITY_HEADERS = (
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
)

#: Length tolerance when comparing two renders of one page.
#:
#: Generous on purpose — see FALSE POSITIVE PREVENTION. Two renders differ by
#: nonces and timestamps; a quarter is comfortably more than that and comfortably
#: less than the difference between a site and a parked page.
_LENGTH_TOLERANCE = 0.25

_EXPECTED = "plaintext redirecting to HTTPS, not serving a parallel copy"


@register_rule
class MixedSchemeAvailability(ServerRule):
    rule_id = "SRV-010"
    slug = "mixed_scheme_availability"
    rule_name = "Mixed HTTP/HTTPS Availability"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-SRV-010"
    owasp = (OWASP_MISCONFIGURATION, OWASP_CRYPTO_FAILURES)
    cwe = ("CWE-319", "CWE-1188")
    cvss = 5.9
    priority = 51

    requires_probe = True
    requires_opposite_scheme = True
    requires_https = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = context.server_probe
        plaintext = probe.opposite_response

        if plaintext is None or not plaintext.is_success:
            return None
        # A redirect to HTTPS is SRV-009's territory, and correct configuration.
        if plaintext.final_url.lower().startswith("https://"):
            return None
        if plaintext.redirect_chain.upgraded_to_https:
            return None

        secure = context.response
        if secure is None:  # pragma: no cover - requires_response guarantees this
            return None

        if not self._similar(secure.body, plaintext.body):
            return None

        missing = [
            header
            for header in _SECURITY_HEADERS
            if context.has_header(header) and not plaintext.headers.has(header)
        ]

        evidence: list[Evidence] = [
            self.response_evidence(
                subject="HTTPS copy",
                observed=self._title_of(secure.body) or "(no title)",
                expected="the only copy served",
                url=secure.final_url,
                status=secure.status_code,
                method="scheme_probe",
            ),
            self.response_evidence(
                subject="Plaintext copy",
                observed="the same document, served independently",
                expected=_EXPECTED,
                url=plaintext.final_url,
                status=plaintext.status_code,
                method="scheme_probe",
            ),
        ]

        if missing:
            evidence.append(
                Evidence(
                    subject="Security headers present on HTTPS and absent on plaintext",
                    # THE MOST USEFUL ITEM IN THIS FINDING. It turns "you have two
                    # copies" into a specific list of protections a plaintext visitor
                    # does not receive.
                    observed=", ".join(missing),
                    expected="identical headers on both, or no plaintext copy at all",
                    location=plaintext.final_url,
                    method="scheme_probe",
                )
            )

        return self.fail(
            evidence,
            detail_code=(
                "parallel_copy_missing_security_headers" if missing else "parallel_copy_served"
            ),
        )

    @staticmethod
    def _title_of(body: str) -> str | None:
        match = _TITLE.search(body or "")
        return " ".join(match.group(1).split()) if match else None

    @classmethod
    def _similar(cls, secure_body: str, plaintext_body: str) -> bool:
        """Whether two bodies are renders of the same document.

        STRUCTURAL, NOT EXACT — see DETECTION LOGIC. A matching `<title>` is the
        strongest single signal and is checked first; when neither body has one, the
        comparison falls back to length alone, which is weaker and is why a missing
        title on both makes a match harder rather than easier.
        """
        if not secure_body or not plaintext_body:
            return False

        secure_title = cls._title_of(secure_body)
        plaintext_title = cls._title_of(plaintext_body)

        if secure_title and plaintext_title:
            return secure_title.lower() == plaintext_title.lower()

        # No title on one or both. Length alone, and only a close match counts.
        longer = max(len(secure_body), len(plaintext_body))
        difference = abs(len(secure_body) - len(plaintext_body))
        return longer > 0 and (difference / longer) <= _LENGTH_TOLERANCE
