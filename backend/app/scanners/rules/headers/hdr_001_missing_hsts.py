"""HDR-001 — Missing HSTS Header.

PURPOSE
    Report an HTTPS site that does not instruct browsers to use HTTPS.

DETECTION LOGIC
    On an HTTPS response, `Strict-Transport-Security` is absent, empty, or
    parses to no `max-age`.

    THE RULE ONLY RUNS ON HTTPS, and that is not an optimization. A browser
    IGNORES an HSTS header received over plaintext (RFC 6797 §8.1) — precisely
    so an attacker cannot inject one. A site with no TLS therefore cannot have
    working HSTS, and reporting it here would be reporting the same problem
    twice: SSL-001 already covers "HTTPS Not Enabled" at Critical, which is the
    finding that actually needs fixing first.

    `requires_https` handles this, so the rule is SKIPPED rather than passed on a
    plaintext site — a pass would tell the score model this site is fine on HSTS.

EVIDENCE
    Header name as sent, the absent value, `max-age=31536000; includeSubDomains`
    as the expectation, and the final URL. §15's canonical example is exactly
    this shape: "Strict-Transport-Security / Not Found".

SEVERITY
    High, per SCANNER_CATALOG.md §7.

    SECURITY_KNOWLEDGE_BASE.md §18 and TRACEABILITY_MATRIX.md §7 both say Medium
    with CVSS 5.3 for the same check. The catalog is followed because §7 is
    labelled the authoritative rule catalog and is what `security_checks` is
    seeded from; the conflict is recorded in ROADMAP.md.

    CVSS 6.5 (AV:N/AC:H/PR:N/UI:R/S:N/C:H/I:L/A:N) — network reachable, but it
    needs an attacker on the path and a user action, which is why it is not
    higher.

FALSE POSITIVE PREVENTION
    * Skipped, not failed, when the site is not HTTPS — see above.
    * `max-age=0` is treated as a WEAK configuration, not a missing header, and
      belongs to HDR-009. A site deliberately backing out of HTTPS sent that
      header on purpose, and calling it missing would misdescribe it.
    * An empty value counts as ineffective rather than absent, and the evidence
      quotes the empty string so the customer can see what was actually sent.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import (
    OWASP_CRYPTO_FAILURES,
    OWASP_MISCONFIGURATION,
    HeaderRule,
)
from app.scanners.rules.headers.parsers import parse_hsts


@register_rule
class MissingHSTS(HeaderRule):
    rule_id = "HDR-001"
    slug = "missing_hsts"
    rule_name = "Missing HSTS Header"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-HDR-001"
    owasp = (OWASP_MISCONFIGURATION, OWASP_CRYPTO_FAILURES)
    cwe = ("CWE-319",)
    cvss = 6.5

    header_name = c.HSTS
    requires_https = True

    #: Runs before the weak-configuration rules in the same category, so a
    #: report lists "missing" above "weak" for the same header.
    priority = 10

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(self.header_name)
        policy = parse_hsts(value)

        # Present with a parseable max-age — including `max-age=0`, which
        # HDR-009 judges. Nothing missing here.
        if policy is not None and policy.max_age is not None:
            return None

        return self.fail(
            self.header_evidence(
                context,
                expected=f"max-age={c.HSTS_RECOMMENDED_MAX_AGE}; includeSubDomains",
            ),
            detail_code="header_absent" if value is None else "no_max_age_directive",
        )
