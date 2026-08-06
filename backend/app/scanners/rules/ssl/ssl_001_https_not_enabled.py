"""SSL-001 — the site is not reachable over HTTPS at all.

WHAT IT CHECKS
    Whether the host answers on HTTPS. The registered URL is tried first; when
    that is plaintext, the server probe's opposite-scheme attempt is what
    establishes whether HTTPS exists.

WHY IT MATTERS
    Without HTTPS every request and response is readable and modifiable by anyone
    on the path — the visitor's network, their ISP, any intermediary. That is not
    a weakness in the site's configuration so much as the absence of the control
    every other web protection assumes.

    Passwords and session cookies travel in cleartext. So does the content, which
    means an intermediary can also CHANGE it: inject a script, rewrite a bank
    detail, add an advert. A site can have perfect headers, perfect cookies and
    perfect WordPress hardening, and none of it survives a plaintext connection.

    It is the only Critical finding in this pack, and one of two in the product.

DISTINCT FROM SRV-009 AND SRV-010, WHICH LOOK SIMILAR
    SRV-009 fires when HTTPS works but plain HTTP does not redirect to it.
    SRV-010 fires when both schemes serve content independently.
    This one fires when HTTPS is not there at all — a different problem with a
    different fix, and reporting it as "missing redirect" would tell a customer to
    configure a redirect to a listener that does not exist.

DETECTION
    Passive, and adds NO requests of its own. The registered URL was fetched
    anyway, and `ServerProbeCollector` already tries the opposite scheme for
    SRV-009 and SRV-010. This rule reads both results.

SEVERITY
    Critical, per SCANNER_CATALOG.md §7. CVSS 9.1
    (AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:N) — confidentiality and integrity, with no
    privileges and no user interaction required, bounded only by an attacker
    needing a position on the path.

FALSE POSITIVE PREVENTION
    * AN UNPROBED OPPOSITE SCHEME IS A SKIP, NEVER A FINDING. If the budget ran
      out before the HTTPS attempt, the scanner does not know whether HTTPS
      exists — and reporting "no HTTPS" on that basis would be the most alarming
      possible way to be wrong.
    * A REDIRECT FROM HTTP TO HTTPS IS A PASS. The plaintext URL answering with a
      301 to `https://` is HTTPS working correctly, not HTTPS missing.
    * A CONNECTION ERROR IS NOT AUTOMATICALLY A FINDING. It is treated as one only
      when the plaintext side worked — a host that answered neither scheme was
      unreachable, which is a scan problem rather than a TLS problem.
"""

from __future__ import annotations

from app.models.enums import RuleCategory, Severity
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult

#: `SCANNER_CATALOG.md` maps transport failures to A02 — a cryptographic failure
#: rather than a misconfiguration, because the control is absent rather than wrong.
OWASP_CRYPTO_FAILURE = "A02:2021"


@register_rule
class HttpsNotEnabled(BaseRule):
    rule_id = "SSL-001"
    slug = "https_not_enabled"
    rule_name = "HTTPS Not Enabled"
    version = "1.0.0"
    category = RuleCategory.SSL_TLS
    severity = Severity.CRITICAL
    knowledge_base_id = "KB-SSL-001"
    owasp = (OWASP_CRYPTO_FAILURE,)
    cwe = ("CWE-319", "CWE-311")
    cvss = 9.1
    evidence_type = "http_response"
    supports_verification = True
    #: First. A site with no HTTPS makes several other findings moot, and a report
    #: reading top-down should say so before it discusses cookie flags.
    priority = 2

    async def detect(self, context: RuleContext) -> RuleResult | None:
        response = context.response
        if response is None:
            return self.skip("the site was not reachable")

        # The scan reached the site over HTTPS, so HTTPS exists. Whether it is
        # CONFIGURED WELL is SSL-002 through SSL-007's business.
        if response.final_url.lower().startswith("https://"):
            return None

        # Plaintext, but the chain climbed to HTTPS on its own — that is a
        # correctly configured redirect, which is SRV-009's subject when absent.
        if response.redirect_chain.upgraded_to_https:
            return None

        probe = context.server_probe
        if probe is None or not probe.opposite_probed:
            # NOT PROBED IS NOT ABSENT. Without the HTTPS attempt the scanner
            # cannot tell "no HTTPS" from "did not look", and the wrong answer
            # here is the most alarming one the product can give.
            return self.skip("HTTPS availability was not probed")

        secure = probe.opposite_response
        if secure is not None and secure.is_success:
            # HTTPS is there; the plaintext URL simply does not redirect to it.
            # SRV-009's finding, not this one.
            return None

        return self.fail(
            Evidence(
                subject="HTTPS",
                observed=(
                    f"no HTTPS listener ({probe.opposite_error})"
                    if probe.opposite_error
                    else "no HTTPS listener"
                ),
                expected="the site served over HTTPS",
                location=probe.opposite_scheme_url or response.final_url,
                method="scheme_probe",
            ),
            detail_code="https_unavailable",
        )
