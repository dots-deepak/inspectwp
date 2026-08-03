"""SRV-011 — Improper Redirect Configuration.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented SRV range; recorded in
ROADMAP.md.

PURPOSE
    Report a redirect chain that downgrades to plaintext, loops, runs longer than it
    should, or was stopped by the scanner for a reason worth telling the customer.

DETECTION LOGIC
    The homepage's `redirect_chain` shows one of four things, in descending
    seriousness:

      1. A SCHEME DOWNGRADE — `https://` to `http://`. High.
      2. A LOOP, or the chain hitting the hop ceiling. Medium.
      3. A CHAIN OF THREE OR MORE HOPS. Low.
      4. A CHAIN STOPPED BY THE SCANNER for a cross-domain hop. Info.

    THE CHAIN IS ALREADY RECORDED — no request is made. `ScannerHTTPClient` follows
    redirects by hand and records every hop with the decision it took, precisely so a
    rule can report on the chain rather than re-walking it.

    WHY A DOWNGRADE IS THE SERIOUS CASE. A chain that goes `https://` -> `http://`
    moves an already-encrypted session to cleartext. Whatever the destination does
    afterwards, the request in between was in the clear, and the browser followed it
    without warning. It is usually an artefact: a canonical redirect written with a
    hardcoded `http://` prefix that was never updated after the certificate was
    installed.

    WHY THREE HOPS IS ONLY LOW. Long chains are slow and they multiply the number of
    places a mistake can be made, but they are not a vulnerability. Reporting them
    higher would put a performance observation beside a cleartext downgrade.

EVIDENCE
    Every hop with its status and destination, the decision the scanner took at each,
    and the final URL. The chain is the finding, so it is quoted in full.

SEVERITY
    Varies by case, per DETECTION LOGIC — High for a downgrade with CVSS 7.4, Medium
    for a loop with 4.3, Low for a long chain with 3.1, Info for a scanner-stopped
    cross-domain hop with no score.

    The DECLARED severity is Low, because that is the commonest case; the serious
    cases escalate. `BaseRule.fail` carries a matching CVSS for each.

KNOWLEDGE BASE
    KB-SRV-011.

FALSE POSITIVE PREVENTION
    * A SINGLE REDIRECT IS NOT A FINDING. `http://` to `https://`, `example.com` to
      `www.example.com`, a trailing-slash normalisation — all normal, all pass. Only
      three or more hops are reported, and then only at Low.
    * A CROSS-DOMAIN HOP IS NOT REPORTED AS A DEFECT. The scanner stops at one by
      configuration for verification scans; for a full scan it follows. Where a stop
      was recorded, the finding is Info and says the SCANNER stopped — not that the
      site is wrong. Presenting our own limit as the customer's misconfiguration
      would be the worst kind of false positive: unfalsifiable from their side.
    * A downgrade that the scanner REFUSED to follow is still reported, because the
      site sent it. The decision recorded on the hop distinguishes the two.
    * SKIPS nothing — a chain of zero hops simply passes.

PERFORMANCE
    No request. One pass over a list that is at most `DEFAULT_MAX_REDIRECTS` long.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.http.redirects import RedirectDecision
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import (
    OWASP_CRYPTO_FAILURES,
    OWASP_MISCONFIGURATION,
    ServerRule,
)

#: Hops beyond which a chain is worth reporting.
#:
#: THREE. One redirect is normal, two is common — `http://example.com` to
#: `https://example.com` to `https://www.example.com` is a correct and widespread
#: configuration. Three is where a chain starts to indicate rules stacked without
#: anyone reading the others.
_LONG_CHAIN_HOPS = 3

_CVSS_DOWNGRADE = 7.4
_CVSS_LOOP = 4.3
_CVSS_LONG = 3.1


@register_rule
class ImproperRedirectConfiguration(ServerRule):
    rule_id = "SRV-011"
    slug = "improper_redirect_configuration"
    rule_name = "Improper Redirect Configuration"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-SRV-011"
    owasp = (OWASP_MISCONFIGURATION, OWASP_CRYPTO_FAILURES)
    cwe = ("CWE-601", "CWE-319")
    cvss = _CVSS_LONG
    priority = 55

    async def detect(self, context: RuleContext) -> RuleResult | None:
        response = context.response
        if response is None:  # pragma: no cover - requires_response guarantees this
            return None

        chain = response.redirect_chain
        if not len(chain):
            return None

        hops = self._hop_evidence(chain, response.final_url)

        if chain.has_scheme_downgrade:
            downgrade = next(hop for hop in chain if hop.is_scheme_downgrade)
            hops.insert(
                0,
                Evidence(
                    subject="HTTPS to HTTP downgrade in the redirect chain",
                    observed=f"{downgrade.from_url} -> {downgrade.to_url}",
                    expected="every hop staying on https://",
                    location=response.final_url,
                    method="redirect_chain",
                ),
            )
            return self.fail(
                hops,
                detail_code="scheme_downgrade_in_chain",
                severity=Severity.HIGH,
                cvss=_CVSS_DOWNGRADE,
            )

        stopped = [hop for hop in chain if hop.decision is not RedirectDecision.FOLLOW]
        loop_or_ceiling = [
            hop
            for hop in stopped
            if hop.decision in (RedirectDecision.STOP_LOOP, RedirectDecision.STOP_MAX_REDIRECTS)
        ]
        if loop_or_ceiling:
            hops.insert(
                0,
                Evidence(
                    subject="Redirect chain did not terminate",
                    observed=loop_or_ceiling[0].decision.value,
                    expected="a chain that reaches a final document",
                    location=response.final_url,
                    method="redirect_chain",
                ),
            )
            return self.fail(
                hops,
                detail_code="redirect_loop_or_ceiling",
                severity=Severity.MEDIUM,
                cvss=_CVSS_LOOP,
            )

        if len(chain) >= _LONG_CHAIN_HOPS:
            hops.insert(
                0,
                Evidence(
                    subject="Redirect chain length",
                    observed=f"{len(chain)} hops",
                    expected=f"fewer than {_LONG_CHAIN_HOPS}",
                    location=response.final_url,
                    method="redirect_chain",
                ),
            )
            return self.fail(hops, detail_code="long_redirect_chain")

        cross_domain = [
            hop for hop in stopped if hop.decision is RedirectDecision.STOP_CROSS_DOMAIN
        ]
        if cross_domain:
            # OUR limit, not their defect. See FALSE POSITIVE PREVENTION.
            hops.insert(
                0,
                Evidence(
                    subject="Scanner stopped at a cross-domain redirect",
                    observed=(
                        "the scanner declined to follow this hop — the site is not "
                        "necessarily misconfigured"
                    ),
                    expected="informational only",
                    location=response.final_url,
                    method="redirect_chain",
                ),
            )
            return self.fail(
                hops,
                detail_code="scanner_stopped_cross_domain",
                severity=Severity.INFO,
                cvss=None,
            )

        return None

    @staticmethod
    def _hop_evidence(chain, final_url: str) -> list[Evidence]:
        """One item per hop. The chain IS the finding, so it is quoted in full."""
        return [
            Evidence(
                subject=f"Hop {index + 1}",
                observed=f"{hop.status_code} -> {hop.to_url}",
                expected="a direct response, or the shortest correct chain",
                location=hop.from_url,
                raw=f"{hop.from_url} -> {hop.status_code} -> {hop.to_url} [{hop.decision.value}]",
                method="redirect_chain",
            )
            for index, hop in enumerate(chain)
        ] + [
            Evidence(
                subject="Final URL",
                observed=final_url,
                expected="reached in as few hops as possible",
                location=final_url,
                method="redirect_chain",
            )
        ]
