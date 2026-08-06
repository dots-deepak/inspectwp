"""WP-009 — a `wp-config.php` backup is served as plain text.

WHAT IT CHECKS
    `/wp-config.php.bak` and `/wp-config.php.save` for PHP source.

WHY IT MATTERS
    `wp-config.php` holds the database name, host, username and password, plus the
    authentication salts. PHP never serves the file itself because the interpreter
    executes it — but rename it to `.bak` and the extension no longer maps to PHP,
    so the server sends the source.

    That is the entire database, and on shared hosting frequently more than one
    site's. It is the most severe finding this scanner produces, and it is
    produced by an editor's default backup behaviour rather than by an attack.

DETECTION
    A GET to two fixed, conventional filenames on a site already identified as
    WordPress, confirmed on PHP source markers.

    NO OTHER SUFFIXES ARE GUESSED. Trying `.bak1`, `.old2`, `~`, `.orig` and so on
    is filename brute force, which ADR-006 excludes — these two are conventions
    with fixed names, which is the line `known_files.py` draws.

SEVERITY
    Critical, per SCANNER_CATALOG.md §7. CVSS 9.8
    (AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H) — the credentials permit read and write
    to the whole database.

FALSE POSITIVE PREVENTION
    * CONFIRMED ON PHP SOURCE MARKERS, so a soft-404 rendering the theme does not
      qualify.
    * THE FILE'S CONTENT IS NEVER QUOTED. Putting the database password into the
      finding would move the breach into the report and into every copy of it.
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

#: Both conventional suffixes. `.bak` was already probed for FIL-003; `.save` is
#: this pack's addition, and is what `nano` writes.
_BACKUP_PATHS = ("/wp-config.php.bak", "/wp-config.php.save")


@register_rule
class WpConfigBackupDetected(WordPressRule):
    rule_id = "WP-009"
    slug = "wp_config_backup_detected"
    rule_name = "wp-config Backup Detected"
    version = "1.0.0"
    severity = Severity.CRITICAL
    knowledge_base_id = "KB-WP-009"
    owasp = (OWASP_ACCESS_CONTROL,)
    cwe = ("CWE-530",)
    cvss = 9.8
    priority = 1

    async def detect(self, context: RuleContext) -> RuleResult | None:
        if (skipped := self.not_wordpress(context)) is not None:
            return skipped

        probed_any = False
        evidence = []
        for path in _BACKUP_PATHS:
            artifact = self.artifact(context, path)
            if artifact is None or artifact.skip_reason:
                continue
            probed_any = True
            if artifact.confirmed:
                evidence.append(
                    self.file_evidence(
                        artifact,
                        expected="404, and the backup deleted",
                        observed=f"HTTP {artifact.status_code}, PHP source served as text",
                    )
                )

        if not probed_any:
            return self.skip("no wp-config backup path was probed")
        if not evidence:
            return None
        return self.fail(evidence, detail_code="wp_config_backup_readable")
