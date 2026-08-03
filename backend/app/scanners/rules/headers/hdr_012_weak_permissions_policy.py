"""HDR-012 — Weak Permissions-Policy.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report a Permissions-Policy that grants a sensitive browser feature to every
    origin, including third-party frames.

DETECTION LOGIC
    The header is present (so HDR-006 passed) and one of `camera`, `microphone` or
    `geolocation` is granted with a `*` allowlist.

    THE HEADER ONLY CONSTRAINS WHAT IT NAMES, and this rule respects that
    asymmetry. A feature ABSENT from the header is not weakly configured — it
    simply keeps the browser default, which for these three is "allow same-origin,
    prompt the user". Reporting an absent feature would mean reporting every site
    with a Permissions-Policy for every feature it did not list, which is most
    features on most sites.

    So `camera=*` is a finding and no `camera` entry is not. That distinction is
    the difference between a rule customers act on and one they mute.

    THE FEATURE LIST IS DELIBERATELY THREE ITEMS. Camera, microphone and location
    reach hardware a user would object to sharing. A longer list produces a longer
    finding without making the site safer, and this rule is Low severity precisely
    because the header is defence in depth.

EVIDENCE
    One item per over-permissive feature, naming the feature, its `*` allowlist,
    and `()` as the expectation. The full header is quoted once.

SEVERITY
    Low, matching HDR-006. A wildcard here does not grant access to a camera — the
    browser still prompts the user. It removes a barrier that would have stopped an
    embedded third party from asking at all.

    CVSS 3.1 (AV:N/AC:H/PR:N/UI:R/S:N/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * An absent feature is not reported — see above.
    * `()` (deny everywhere) and `(self)` both pass.
    * A missing header is HDR-006's finding; this rule returns None for it.
    * `Feature-Policy` is not judged here. Its syntax differs and it is obsolete;
      HDR-016 reports its presence, which is the actionable finding for a site
      still using it.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.headers import constants as c
from app.scanners.rules.headers.base import OWASP_MISCONFIGURATION, HeaderRule
from app.scanners.rules.headers.parsers import parse_permissions_policy


@register_rule
class WeakPermissionsPolicy(HeaderRule):
    rule_id = "HDR-012"
    slug = "weak_permissions_policy"
    rule_name = "Weak Permissions-Policy"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-HDR-012"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-16",)
    cvss = 3.1

    header_name = c.PERMISSIONS_POLICY
    priority = 61

    async def detect(self, context: RuleContext) -> RuleResult | None:
        raw = context.header(self.header_name)
        policy = parse_permissions_policy(raw)

        # Absent or empty — HDR-006's finding.
        if policy is None or not policy.features:
            return None

        location = self._location(context)
        weaknesses: list[Evidence] = []

        for feature in c.PERMISSIONS_SENSITIVE_FEATURES:
            # Absent means "browser default", not "weakly configured".
            # See DETECTION LOGIC.
            if feature not in policy.features:
                continue
            if policy.is_restricted(feature):
                continue

            weaknesses.append(
                Evidence(
                    subject=f"Permissions-Policy: {feature}",
                    observed=f"{feature}=*",
                    expected=f"{feature}=() or {feature}=(self)",
                    location=location,
                    raw=policy.raw,
                    method="response_header",
                )
            )

        if not weaknesses:
            return None

        weaknesses.append(
            self.header_evidence(
                context,
                expected="no sensitive feature granted to every origin",
            )
        )

        return self.fail(weaknesses, detail_code="wildcard_allowlist")
