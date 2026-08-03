"""HDR-004 — Missing X-Content-Type-Options.

PURPOSE
    Report a site that allows browsers to guess a resource's type instead of
    trusting the declared `Content-Type`.

DETECTION LOGIC
    `X-Content-Type-Options` is absent, or present with any value other than
    `nosniff`.

    This is the simplest rule in the pack, because the header has exactly one
    valid value. There is no configuration to weigh and no modern equivalent that
    supersedes it — which is why it is also the rule least likely to produce a
    false positive.

EVIDENCE
    Header name as sent, the value if any, `nosniff` as the expectation, and the
    final URL.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 4.3
    (AV:N/AC:L/PR:N/UI:R/S:N/C:N/I:L/A:N) — exploitation requires an upload path
    or other attacker-controlled content already being served.

FALSE POSITIVE PREVENTION
    * Comparison is case-insensitive and whitespace-tolerant: `NOSNIFF` and
      ` nosniff ` are correct configurations, and flagging them would be flagging
      formatting.
    * A value like `nosniff, nosniff` — which duplicated middleware produces —
      is accepted, because a browser reads the first token and behaves correctly.
      Reporting it would be reporting a cosmetic issue as a security finding.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import split_list

_NOSNIFF = "nosniff"


@register_rule
class MissingXContentTypeOptions(HeaderRule):
    rule_id = "HDR-004"
    slug = "missing_x_content_type_options"
    rule_name = "Missing X-Content-Type-Options"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-HDR-004"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16", "CWE-430")
    cvss = 4.3

    header_name = c.X_CONTENT_TYPE_OPTIONS
    priority = 40

    async def detect(self, context: RuleContext) -> RuleResult | None:
        value = context.header(self.header_name)

        # A duplicated header still works: the browser reads the first token.
        # See FALSE POSITIVE PREVENTION.
        if _NOSNIFF in split_list(value):
            return None

        return self.fail(
            self.header_evidence(context, expected=_NOSNIFF),
            detail_code="header_absent" if value is None else "unexpected_value",
        )
