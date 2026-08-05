"""FIL-003 — Public Backup Files.

PURPOSE
    Report a backup archive, database dump, or backed-up PHP source file readable
    over HTTP.

DETECTION LOGIC
    A collector-confirmed artifact exists for `/backup.zip`, `/backup.sql`, or
    `/wp-config.php.bak`.

    EACH SIGNATURE MATCHES CONTENT, NOT THE EXTENSION WE REQUESTED:

      * `/backup.zip` must begin with archive magic bytes — `PK\\x03\\x04` and
        friends. A server returning an HTML page for that path has no archive, and
        only the bytes can say so.
      * `/backup.sql` must contain `CREATE TABLE`, `INSERT INTO`, or a dump header.
      * `/wp-config.php.bak` must contain `<?php` or a `define('DB_...')` call.

    THE `.bak` CASE IS THE MOST SEVERE AND THE LEAST OBVIOUS. A server hands `.php`
    to the interpreter, so `wp-config.php` is never seen. Rename it to
    `wp-config.php.bak` — which is what an administrator does before editing it —
    and the extension is no longer `.php`, so the server treats it as a static file
    and serves the source. The database credentials are in that source.

    ONLY DETERMINISTIC NAMES ARE PROBED. `/backup-2024-03-11.zip` is a guess, and
    guessing filenames is brute force, which ADR-006 and the Step 17 brief both
    exclude. Three conventional names, three requests.

EVIDENCE
    Each confirmed path with its status, content type, byte count, a REDACTED
    excerpt, and the absolute URL. The byte count matters here more than elsewhere:
    a 400 MB `backup.sql` tells the customer this is a full database, not a
    fragment.

SEVERITY
    High, per SCANNER_CATALOG.md §7. CVSS 7.5
    (AV:N/AC:L/PR:N/UI:N/S:N/C:H/I:N/A:N).

    ESCALATED TO CRITICAL when the confirmed file is a SQL dump or a PHP config
    backup, with CVSS 9.8. A readable archive of unknown contents is High; a
    readable database dump is a complete data breach and a readable `wp-config`
    backup is a set of live credentials. Reporting those at the same severity as a
    generic `.zip` would understate both.

KNOWLEDGE BASE
    KB-FIL-003.

FALSE POSITIVE PREVENTION
    * Content signatures, not extensions — see DETECTION LOGIC. This is the
      control that matters: `/backup.zip` returning a soft-404 HTML page is the
      single most likely false positive in this pack, and archive magic bytes
      exclude it absolutely.
    * The soft-404 baseline is applied by the collector before this rule runs.
    * An unprobed path SKIPS rather than passing.

PERFORMANCE
    No request of its own. The collector's read is capped at eight kilobytes, so
    probing a multi-gigabyte dump transfers eight kilobytes — the scan identifies
    the file without becoming the largest consumer of the exposure it reports.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.collectors.artifacts import FetchedArtifact
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, FileExposureRule
from app.scanners.rules.disclosure.known import BACKUP_PATHS

_EXPECTED = "404 or 403 — backups must live outside the document root"

#: Paths whose confirmed content is credentials or a full dataset rather than an
#: archive of unknown contents. See SEVERITY.
_CRITICAL_PATHS = frozenset({"/backup.sql", "/wp-config.php.bak"})
_CVSS_CRITICAL = 9.8


@register_rule
class PublicBackupFiles(FileExposureRule):
    rule_id = "FIL-003"
    slug = "public_backup_files"
    rule_name = "Public Backup Files"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-FIL-003"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-530", "CWE-200")
    cvss = 7.5
    priority = 10
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.2's criterion — "exploitable by requesting a URL in a browser". A
    #: readable database dump needs one GET, exactly as FIL-005 and FIL-006 do.
    exploitability = Exploitability.TRIVIAL

    paths = BACKUP_PATHS

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        evidence = [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable]

        critical = [a for a in readable if a.path in _CRITICAL_PATHS]
        if critical:
            evidence.append(self._impact_evidence(critical))
            return self.fail(
                evidence,
                detail_code="credential_or_dataset_backup_readable",
                severity=Severity.CRITICAL,
                cvss=_CVSS_CRITICAL,
            )

        return self.fail(evidence, detail_code="backup_file_readable")

    @staticmethod
    def _impact_evidence(critical: list[FetchedArtifact]) -> Evidence:
        """Why these paths are worse than a generic archive.

        Stated in the finding rather than left to the article, because it is what
        determines whether the customer treats this as an urgent incident or as a
        housekeeping task — and that decision is made from the finding.
        """
        if any(a.path.endswith(".sql") for a in critical):
            observed = "a database dump, readable without authentication"
            expected = "unreachable, and the exposure treated as a data breach"
        else:
            observed = "PHP configuration source, containing live database credentials"
            expected = "unreachable, and every credential in the file rotated"

        return Evidence(
            subject="Backup contents",
            observed=observed,
            expected=expected,
            location=critical[0].url,
            method="file_probe",
        )
