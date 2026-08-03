"""SRV-004 — Directory Browsing Enabled.

PURPOSE
    Report a directory that returns a server-generated file listing instead of a
    document or a refusal.

DETECTION LOGIC
    A directory the SITE ITSELF REFERENCED returns a success status and a body
    carrying an autoindex marker — Apache's `<title>Index of /`, nginx's
    `<h1>Index of `, or IIS's `[To Parent Directory]`.

    THE PATHS ARE DERIVED, NEVER GUESSED, and this is what makes the rule possible
    at all. Step 17 left INF-004 unimplemented precisely because detecting a
    directory index needs a directory, and requesting candidate names —
    `/backup/`, `/old/`, `/admin/` — is brute force, which ADR-006 and every one of
    these briefs exclude.

    The way out is that the page's own markup contains real directory paths. An
    `<img src="/wp-content/uploads/2024/03/hero.jpg">` proves
    `/wp-content/uploads/2024/03/` exists, because the site just served a file from
    it. `robots.txt` names paths more explicitly still. Requesting those is
    following a published reference, not guessing.

    `collectors/server.py` does the derivation and probes at most three, deepest
    first — a deep asset directory is far likelier to be an unconfigured autoindex
    than a shallow one, because shallow directories are the ones people remember to
    configure.

    WHY IT MATTERS. A listing is not itself a vulnerability; it is a map. It reveals
    filenames nobody linked — an editor's backup, an exported spreadsheet, a
    developer's note — and turns "guess what is in this directory" into "read the
    list". On a WordPress uploads directory it also exposes files that were uploaded
    to a draft and never published.

EVIDENCE
    Each indexable directory with its status, the autoindex marker that identified
    it, and the absolute URL. The marker is quoted rather than the listing: a
    customer needs to confirm the finding, not to receive their own file names back.

SEVERITY
    Medium, per SCANNER_CATALOG.md §7. CVSS 5.3
    (AV:N/AC:L/PR:N/UI:N/S:N/C:L/I:N/A:N) — an unauthenticated read of information
    the site did not intend to publish, with no integrity or availability impact.

KNOWLEDGE BASE
    KB-SRV-004.

FALSE POSITIVE PREVENTION
    * SIGNATURE-ANCHORED. "Index of" alone appears in article titles and
      documentation; `<title>Index of /` is produced by an autoindex and by very
      little else.
    * A directory returning a real page — a `index.html`, a WordPress archive — does
      not match, because it carries no autoindex marker.
    * A 403 PASSES. The server refusing the directory is the correct configuration.
    * SKIPS when no directory was probed at all, rather than passing. A page with no
      same-origin asset references and no `robots.txt` yields no candidates, and
      "we found nothing to check" is not "nothing is indexable".
    * `/wp-admin/`, `/wp-login.php` and similar are never probed — see
      `collectors/server.py`. Requesting them puts scanner traffic in a customer's
      auth logs and can trip a login-protection lockout, which would be the scan
      causing an operational problem rather than detecting one.

PERFORMANCE
    No request of its own; the collector probed at most three directories once. Each
    read is capped at 8 KB, so an autoindex of a directory with ten thousand files
    transfers 8 KB — enough to confirm it is an index.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.server import autoindex_marker_in
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.server.base import OWASP_MISCONFIGURATION, ServerRule

_EXPECTED = "403, 404, or an index document — never a generated listing"


@register_rule
class DirectoryBrowsingEnabled(ServerRule):
    rule_id = "SRV-004"
    slug = "directory_browsing_enabled"
    rule_name = "Directory Browsing Enabled"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-SRV-004"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-548", "CWE-200")
    cvss = 5.3
    priority = 30

    requires_probe = True

    def applies_to(self, context: RuleContext) -> bool:
        """Skip when nothing was probed — see FALSE POSITIVE PREVENTION."""
        if not super().applies_to(context):
            return False
        directories = context.server_probe.directories
        return any(artifact.was_probed for artifact in directories.items.values())

    async def detect(self, context: RuleContext) -> RuleResult | None:
        probe = context.server_probe
        indexable = [
            artifact for artifact in probe.directories.items.values() if artifact.is_readable
        ]
        if not indexable:
            return None

        evidence: list[Evidence] = []
        for artifact in indexable:
            evidence.append(
                self.response_evidence(
                    subject=artifact.path,
                    observed="a server-generated directory listing",
                    expected=_EXPECTED,
                    url=artifact.url,
                    status=artifact.status_code,
                    # The MARKER, not the listing. A customer does not need their
                    # own file names quoted back to be convinced. Uses the
                    # collector's own matcher, so the rule cannot quote a marker
                    # the collector did not actually match on.
                    raw=autoindex_marker_in(artifact.body_snippet),
                    method="directory_probe",
                )
            )

        evidence.append(
            Evidence(
                subject="How this directory was found",
                # Stated because it answers the first question a customer asks:
                # "how did you know that path existed?"
                observed=(
                    "referenced by the page's own markup or named in robots.txt — "
                    "no path was guessed"
                ),
                expected="directories not listed, whether or not they are referenced",
                location=self.location(context),
                method="directory_probe",
            )
        )

        return self.fail(evidence, detail_code="directory_index_returned")
