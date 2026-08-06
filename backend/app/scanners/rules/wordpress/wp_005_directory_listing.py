"""WP-005 — a WordPress directory is served as a browsable index.

WHAT IT CHECKS
    The directory indexes the server probe already found, for paths that belong to
    WordPress — `/wp-content/`, `/wp-includes/` and their children.

WHY IT MATTERS
    An index turns a directory into a catalogue. For `/wp-content/uploads/` it
    lists every file ever uploaded, including the ones nobody linked — draft
    attachments, exported spreadsheets, a database dump somebody dropped there
    once. For `/wp-content/plugins/` it names every plugin and version, which is
    the plugin inventory an attacker would otherwise have to guess for.

DETECTION
    Passive, and this rule adds NO requests of its own. `ServerProbeCollector`
    already looks for indexes at paths the SITE ITSELF referenced — an asset URL
    in the homepage markup, an entry in `robots.txt`. This rule reads that result
    and reports the WordPress ones.

    That constraint is why there is no `/wp-content/backups/` here: guessing
    directory names is brute force, which ADR-006 excludes.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N).

FALSE POSITIVE PREVENTION
    * ONLY DIRECTORIES THE SITE REFERENCED. Nothing is guessed, so nothing is
      reported that the scanner had to go looking for.
    * A DELIBERATE INDEX IS STILL REPORTED, at Medium. A file-listing page is
      occasionally intentional; a user can accept it once, and staying silent
      would also silence the uploads directory next to it.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.wordpress.base import (
    OWASP_ACCESS_CONTROL,
    WordPressRule,
)

#: Path prefixes that belong to WordPress. A listing anywhere else is FIL-004's
#: business, not this pack's — two rules reporting one directory would produce
#: two findings a user has to resolve separately for one fix.
_WORDPRESS_PREFIXES = ("/wp-content", "/wp-includes")


@register_rule
class DirectoryListingEnabled(WordPressRule):
    rule_id = "WP-005"
    slug = "wordpress_directory_listing"
    rule_name = "Directory Listing Enabled"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-WP-005"
    owasp = (OWASP_ACCESS_CONTROL,)
    cwe = ("CWE-548",)
    cvss = 5.3
    priority = 32

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        probe = context.server_probe
        listings = getattr(probe, "directory_listings", None) if probe else None
        if not listings:
            return None

        evidence = [
            Evidence(
                subject=path,
                observed="directory index served",
                expected="403, or an index.php in the directory",
                location=path,
                method="directory_probe",
            )
            for path in sorted(listings)
            if any(
                str(path).startswith(prefix) or prefix in str(path)
                for prefix in _WORDPRESS_PREFIXES
            )
        ]
        if not evidence:
            return None
        return self.fail(evidence, detail_code="directory_listing_enabled")
