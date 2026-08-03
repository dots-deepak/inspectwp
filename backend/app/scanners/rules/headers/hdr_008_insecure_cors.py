"""HDR-008 — Insecure CORS Configuration.

PURPOSE
    Report a cross-origin policy that lets another site read this site's
    authenticated responses.

DETECTION LOGIC
    Three distinct failures, in descending order of seriousness:

      1. `Access-Control-Allow-Origin: *` together with
         `Access-Control-Allow-Credentials: true`.
      2. `Access-Control-Allow-Origin: null` with credentials.
      3. `Access-Control-Allow-Origin: *` alone.

    CASE 1 IS THE SERIOUS ONE, and it is worth being precise about why, because
    the two headers are individually unremarkable. Browsers REFUSE the wildcard
    when credentials are allowed — the combination is invalid and the request
    fails. So the misconfiguration does not work as the operator intended, which
    is exactly what makes it dangerous: it signals a server that echoes back
    whatever origin it is given, and against such a server any site can read
    authenticated responses. The scanner cannot confirm reflection passively, so
    it reports the signal at High and says what it observed.

    CASE 2 is forgeable by design: `null` is the origin a sandboxed iframe sends,
    and any attacker page can produce one.

    CASE 3 without credentials is common and often correct — a public API, a font
    endpoint, a CDN asset. It is reported at LOW, not High, because on a site
    that serves nothing authenticated from that origin it is not a vulnerability.

EVIDENCE
    Both CORS headers as sent, the specific combination as the observation, and
    an explicit-origin allowlist as the expectation.

SEVERITY
    High for cases 1 and 2, per SCANNER_CATALOG.md §7. Downgraded to LOW for case
    3, with a matching CVSS — a wildcard on a public endpoint is a configuration
    note, and reporting it at High would bury the cases that matter.

    CVSS 7.5 (AV:N/AC:H/PR:N/UI:N/S:N/C:H/I:H/A:N) for the credentialed cases;
    3.7 for the wildcard alone.

FALSE POSITIVE PREVENTION
    * The wildcard alone is downgraded rather than reported at High — see above.
    * `Access-Control-Allow-Credentials` is only honoured when its value is
      literally `true`; any other value is ignored by browsers, so it is not
      treated as enabling credentials.
    * A specific origin — even a permissive-looking one — is NOT reported. The
      scanner cannot see the allowlist the server applies, and guessing would
      produce findings it cannot support. Reflection detection needs an active
      probe with a forged `Origin`, which ADR-006 excludes.
    * CORS headers appear on the homepage response only. A site whose API lives
      elsewhere is not judged here, and the finding's `location` says which URL
      was examined so the customer is not misled about scope.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import (
    OWASP_ACCESS_CONTROL,
    OWASP_MISCONFIGURATION,
    HeaderRule,
)
from app.scanners.rules.headers.parsers import normalize_token

_EXPECTED = "an explicit origin, not a wildcard, when credentials are allowed"

#: CVSS for the wildcard-without-credentials case. See SEVERITY.
_CVSS_WILDCARD_ONLY = 3.7


@register_rule
class InsecureCORS(HeaderRule):
    rule_id = "HDR-008"
    slug = "insecure_cors_configuration"
    rule_name = "Insecure CORS Configuration"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-HDR-008"
    owasp = (OWASP_MISCONFIGURATION, OWASP_ACCESS_CONTROL)
    cwe = ("CWE-942", "CWE-346")
    cvss = 7.5

    header_name = c.ACCESS_CONTROL_ALLOW_ORIGIN
    priority = 80

    async def detect(self, context: RuleContext) -> RuleResult | None:
        origin = normalize_token(context.header(self.header_name))
        if not origin:
            return None

        # Only the literal `true` enables credentials. Browsers ignore anything
        # else, so treating `1` or `yes` as enabled would overstate the finding.
        credentials = normalize_token(context.header(c.ACCESS_CONTROL_ALLOW_CREDENTIALS)) == "true"

        evidence = [
            self.header_evidence(context, expected=_EXPECTED),
            self.header_evidence(
                context,
                header=c.ACCESS_CONTROL_ALLOW_CREDENTIALS,
                expected="false, or omitted, when the origin is a wildcard",
            ),
        ]

        if credentials and origin == c.CORS_WILDCARD:
            return self.fail(evidence, detail_code="wildcard_with_credentials")

        if credentials and origin == c.CORS_NULL_ORIGIN:
            return self.fail(evidence, detail_code="null_origin_with_credentials")

        if origin == c.CORS_WILDCARD:
            # Common and frequently correct. Reported so the customer knows it is
            # there, at a severity that reflects what it actually risks.
            return self.fail(
                [
                    self.header_evidence(
                        context,
                        expected="an explicit origin allowlist if this endpoint serves private data",
                    ),
                    Evidence(
                        subject="Access-Control-Allow-Credentials",
                        observed=None,
                        expected="absent, which it is",
                        location=self._location(context),
                        method="response_header",
                    ),
                ],
                detail_code="wildcard_without_credentials",
                severity=Severity.LOW,
                cvss=_CVSS_WILDCARD_ONLY,
            )

        # A specific origin. Not judged — see FALSE POSITIVE PREVENTION.
        return None
