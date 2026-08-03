"""SRV-009 — Missing HTTPS Redirect.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report an HTTPS site whose plaintext version serves content instead of
    redirecting to HTTPS.

DETECTION LOGIC
    The scan target is HTTPS, the same host over `http://` returns a success status,
    and the response did NOT arrive via a redirect to HTTPS.

    THE REDIRECT CHAIN IS WHAT DECIDES, not the status. `HTTPResponse.redirect_chain`
    records every hop, and `upgraded_to_https` says whether the chain moved from
    plaintext to HTTPS. A site that answers `http://` with a 301 to `https://` is
    correctly configured, and the client follows that redirect — so the final
    response is a 200 either way. Reading only the status would report every
    correctly configured site.

    IT DEFERS ENTIRELY WHEN THERE IS NO HTTPS. A site reachable only over plaintext
    is `SSL-001 HTTPS Not Enabled`, documented at Critical with `KB-SSL-001` already
    published. This rule is about a site that HAS working HTTPS and does not enforce
    it — a different finding with a different fix, and reporting both would put a Low
    beside a Critical for one cause.

    WHY IT MATTERS EVEN WITH HSTS. HSTS only protects a browser that has already seen
    the header. The first visit, a stale bookmark, a typed hostname, an emailed
    `http://` link — each makes one request in the clear. If the plaintext version
    serves the page rather than redirecting, that request completes: the session
    cookie goes out unencrypted and an attacker on the path can rewrite the response.
    A redirect at least limits the exposure to one request; serving content removes
    even that limit.

EVIDENCE
    The plaintext URL, its status, the redirect chain as observed, and the target's
    HTTPS URL for comparison.

SEVERITY
    Medium. CVSS 5.9 (AV:N/AC:H/PR:N/UI:N/S:N/C:H/I:N/A:N) — high confidentiality
    impact, but it needs an attacker positioned on the network path, which is what
    keeps the access complexity high.

    ESCALATED TO HIGH when the plaintext response sets a cookie. A cookie issued over
    plaintext is transmitted in the clear on that response and on every subsequent
    plaintext request, which turns a positioning problem into a session-theft one.

KNOWLEDGE BASE
    KB-SRV-009.

FALSE POSITIVE PREVENTION
    * A 301 or 308 to `https://` PASSES, detected via the redirect chain — see
      DETECTION LOGIC. This is the control that matters.
    * A redirect to a DIFFERENT host over HTTPS also passes. A site that sends
      `http://example.com` to `https://www.example.com` is enforcing HTTPS; demanding
      the same host would flag a normal canonical redirect.
    * A plaintext request that fails to connect PASSES. A host refusing port 80
      entirely is the strongest configuration, and the collector records the refusal
      as an observation rather than an error.
    * SKIPS when the opposite scheme was not probed.
    * SKIPS when the target is `http://` — that is SSL-001's finding.

PERFORMANCE
    No request of its own; the opposite-scheme probe is shared with SRV-010.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import (
    OWASP_CRYPTO_FAILURES,
    OWASP_MISCONFIGURATION,
    ServerRule,
)

_EXPECTED = "301 or 308 to the https:// URL"
_CVSS_WITH_COOKIE = 7.4


@register_rule
class MissingHTTPSRedirect(ServerRule):
    rule_id = "SRV-009"
    slug = "missing_https_redirect"
    rule_name = "Missing HTTPS Redirect"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-SRV-009"
    owasp = (OWASP_MISCONFIGURATION, OWASP_CRYPTO_FAILURES)
    cwe = ("CWE-319",)
    cvss = 5.9
    priority = 50

    requires_probe = True
    requires_opposite_scheme = True
    #: Only an HTTPS site can fail to enforce HTTPS. A plaintext-only site is
    #: SSL-001's finding — see DETECTION LOGIC.
    requires_https = True

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = context.server_probe
        response = probe.opposite_response

        # The host refused plaintext entirely. The strongest configuration.
        if response is None:
            return None

        if not response.is_success:
            return None

        # A chain that ended on HTTPS is a correctly configured redirect, whatever
        # the final status. See DETECTION LOGIC.
        if response.final_url.lower().startswith("https://"):
            return None
        if response.redirect_chain.upgraded_to_https:
            return None

        sets_cookie = response.headers.has("set-cookie")

        evidence: list[Evidence] = [
            self.response_evidence(
                subject="Plaintext HTTP response",
                observed="served content instead of redirecting",
                expected=_EXPECTED,
                url=response.final_url,
                status=response.status_code,
                method="scheme_probe",
            ),
            Evidence(
                subject="Redirect chain observed",
                observed=(
                    " -> ".join(
                        f"{hop.status_code} {hop.to_url}" for hop in response.redirect_chain
                    )
                    if len(response.redirect_chain)
                    else "(none — the plaintext URL answered directly)"
                ),
                expected=f"a redirect ending at {context.target_url}",
                location=response.final_url,
                method="scheme_probe",
            ),
        ]

        if sets_cookie:
            evidence.append(
                Evidence(
                    subject="Set-Cookie on the plaintext response",
                    # The NAMES are not quoted — the point is that a cookie was
                    # issued in the clear, and COK rules own the attributes.
                    observed="a cookie was issued over an unencrypted connection",
                    expected="no cookie issued before the connection is encrypted",
                    location=response.final_url,
                    method="scheme_probe",
                )
            )
            return self.fail(
                evidence,
                detail_code="plaintext_serves_content_and_sets_cookie",
                severity=Severity.HIGH,
                cvss=_CVSS_WITH_COOKIE,
            )

        return self.fail(evidence, detail_code="plaintext_serves_content")
