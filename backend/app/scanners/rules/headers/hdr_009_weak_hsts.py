"""HDR-009 — Weak HSTS Configuration.

NEW RULE. Not in SCANNER_CATALOG.md §7; numbered above the documented range so
HDR-001–008 keep their documented meanings. Recorded in ROADMAP.md as a catalog
amendment.

PURPOSE
    Report an HSTS header that is present but grants less protection than it
    appears to.

DETECTION LOGIC
    The header exists (so HDR-001 passed) and at least one of:

      1. `max-age=0` — a deliberate instruction to FORGET this host's HSTS entry;
      2. `max-age` below one day, so the memory expires between ordinary visits;
      3. `max-age` below one year, which is the preload floor;
      4. no `includeSubDomains`.

    CASE 1 IS REPORTED AT MEDIUM, NOT LOW, and separately from the others.
    `max-age=0` is valid and means the site is backing out of HTTPS enforcement.
    That may be intentional and correct — it is how a site recovers from a
    premature rollout. But it is indistinguishable from a mistake, and its effect
    is that HSTS is doing nothing. Naming it precisely is more useful than
    grouping it with "max-age is a bit short".

    CASES 3 AND 4 ARE LOW. A site at `max-age=2592000` (30 days) without
    `includeSubDomains` is meaningfully protected. Reporting that at High would
    put it beside a site with no HSTS at all, which is not true and would make the
    severity scale useless.

EVIDENCE
    The header as sent, the specific shortfall, and the recommended value. The
    parsed `max-age` is quoted in seconds, as the header expresses it, rather than
    converted to days — a customer editing the header edits seconds.

SEVERITY
    Medium for `max-age=0`, Low otherwise. Below HDR-001's High in both cases: a
    weak HSTS header is still HSTS.

    CVSS 4.8 for `max-age=0`; 3.1 for a short lifetime or missing subdomains.

FALSE POSITIVE PREVENTION
    * A missing header is HDR-001's finding, not this one.
    * A short `max-age` during the gradual rollout KB-HDR-001 recommends is
      correct process. It is reported at LOW with the rollout named in the
      evidence, because a stalled rollout looks identical from outside and only
      the operator can tell the difference.
    * `includeSubDomains` is reported as a separate, additive weakness rather than
      required — a site with subdomains that do not yet serve HTTPS is right to
      omit it, and the KB article says so.
    * `preload` is NOT required. Preload submission is irreversible for months and
      recommending it as a baseline would be advising customers into a decision
      they cannot undo.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import (
    OWASP_CRYPTO_FAILURES,
    OWASP_MISCONFIGURATION,
    HeaderRule,
)
from app.scanners.rules.headers.parsers import parse_hsts

_CVSS_DISABLED = 4.8
_CVSS_SHORT = 3.1


@register_rule
class WeakHSTS(HeaderRule):
    rule_id = "HDR-009"
    slug = "weak_hsts_configuration"
    rule_name = "Weak HSTS Configuration"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-009"
    owasp = (OWASP_MISCONFIGURATION, OWASP_CRYPTO_FAILURES)
    cwe = ("CWE-319",)
    cvss = _CVSS_SHORT

    header_name = c.HSTS
    requires_https = True
    priority = 11

    async def detect(self, context: RuleContext) -> RuleResult | None:
        policy = parse_hsts(context.header(self.header_name))

        # Absent, or present with no max-age at all — HDR-001's finding.
        if policy is None or policy.max_age is None:
            return None

        location = self._location(context)
        recommended = f"max-age={c.HSTS_RECOMMENDED_MAX_AGE}; includeSubDomains"

        # `max-age=0` is a distinct, deliberate state. Named precisely rather
        # than grouped with "short". See DETECTION LOGIC.
        if policy.max_age == 0:
            return self.fail(
                self.header_evidence(context, expected=recommended),
                detail_code="max_age_zero",
                severity=Severity.MEDIUM,
                cvss=_CVSS_DISABLED,
            )

        weaknesses: list[Evidence] = []

        if policy.max_age < c.HSTS_MINIMUM_MAX_AGE:
            weaknesses.append(
                Evidence(
                    subject="Strict-Transport-Security: max-age",
                    observed=str(policy.max_age),
                    expected=(
                        f"at least {c.HSTS_MINIMUM_MAX_AGE} seconds, "
                        f"and {c.HSTS_RECOMMENDED_MAX_AGE} once the rollout is complete"
                    ),
                    location=location,
                    raw=policy.raw,
                    method="response_header",
                )
            )
        elif policy.max_age < c.HSTS_RECOMMENDED_MAX_AGE:
            weaknesses.append(
                Evidence(
                    subject="Strict-Transport-Security: max-age",
                    observed=str(policy.max_age),
                    expected=f"{c.HSTS_RECOMMENDED_MAX_AGE} seconds (one year)",
                    location=location,
                    raw=policy.raw,
                    method="response_header",
                )
            )

        if not policy.include_subdomains:
            weaknesses.append(
                Evidence(
                    subject="Strict-Transport-Security: includeSubDomains",
                    observed=None,
                    expected="includeSubDomains, once every subdomain serves valid HTTPS",
                    location=location,
                    raw=policy.raw,
                    method="response_header",
                )
            )

        if not weaknesses:
            return None

        return self.fail(weaknesses, detail_code="weak_policy")
