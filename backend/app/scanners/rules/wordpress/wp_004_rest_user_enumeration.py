"""WP-004 — the REST API publishes the list of usernames.

WHAT IT CHECKS
    Whether `/wp-json/wp/v2/users` returns a JSON array containing `slug` fields.

WHY IT MATTERS
    A `slug` is the username. Publishing the list turns password guessing from two
    unknowns into one — an attacker stops guessing who and only guesses what. It
    also names the administrator, which is who they will target.

    WordPress serves this by design so that themes can list authors, so it is
    Medium rather than High: it is a default that suits a magazine and not a
    business site.

DETECTION
    A GET to a fixed, documented API path on a site already identified as
    WordPress. The response is READ, never iterated: the rule does not walk
    `?page=2`, and it does not request `/users/1`, `/users/2` and so on. That
    would be enumeration, which `PASSIVE_SCANNING.md` and ADR-006 exclude.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * AN EMPTY ARRAY IS NOT A FINDING. A site with no public authors returns `[]`,
      which discloses nothing — the confirmation requires a `slug` field.
    * THE USERNAMES ARE COUNTED, NOT LISTED, in the evidence. Copying them into
      the finding would put the target list into the report and into whatever the
      customer forwards it to.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import RuleResult
from app.scanners.rules.wordpress.base import (
    OWASP_ACCESS_CONTROL,
    WordPressRule,
)


@register_rule
class RestApiUserEnumeration(WordPressRule):
    rule_id = "WP-004"
    slug = "rest_api_user_enumeration"
    rule_name = "REST API User Enumeration"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-WP-004"
    owasp = (OWASP_ACCESS_CONTROL,)
    cwe = ("CWE-200",)
    cvss = 5.3
    probe_path = "/wp-json/wp/v2/users"
    priority = 31

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        artifact = self.artifact(context)
        if artifact is None or artifact.skip_reason:
            return self.skip("the users endpoint was not probed")
        if not artifact.confirmed:
            return None

        # COUNTED, NOT LISTED. See FALSE POSITIVE PREVENTION — the point of the
        # finding is that names are published, and republishing them in the report
        # would be doing the same thing again.
        disclosed = artifact.body_snippet.count('"slug"')
        observed = (
            f"{disclosed} username{'' if disclosed == 1 else 's'} published"
            if disclosed
            else "usernames published"
        )
        return self.fail(
            self.file_evidence(
                artifact,
                expected="401, or the endpoint restricted to authenticated callers",
                observed=observed,
            ),
            detail_code="user_enumeration_possible",
        )
