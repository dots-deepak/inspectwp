"""FIL-005 — Git Repository Exposure.

PURPOSE
    Report a served `.git` directory, which exposes the application's source
    history.

DETECTION LOGIC
    A collector-confirmed artifact exists for `/.git/HEAD` or `/.git/config`.

    Confirmation is strict: `HEAD` must contain `ref: refs/...` or a 40-character
    hex SHA, and `config` must contain a `[core]` or `[remote "..."]` section. A
    plaintext 404 page satisfies neither, which is the point — "not HTML" would
    have matched one.

    WHY TWO PATHS AND NOT A TREE WALK. `HEAD` proves the directory is served;
    `config` names the remote, which is what turns "exposed" into "your private
    repository URL is public". Fetching objects to reconstruct the source would be
    repository extraction — that is exploitation, which ADR-006 excludes, and it
    would mean downloading a customer's source code to prove it is downloadable.

    Two requests establish the finding. Everything beyond that serves the report
    no better and the customer's bandwidth considerably worse.

    WHAT AN ATTACKER GETS. Full commit history, which routinely includes
    credentials that were committed and later removed — removal from the working
    tree does not remove them from history. Also the source itself, branch names
    revealing unreleased work, and committer email addresses.

EVIDENCE
    Each confirmed path with its status, content type, a REDACTED excerpt, and the
    absolute URL. When `.git/config` is readable, the excerpt shows the remote
    stanza — with any inline credentials in the URL redacted.

SEVERITY
    Critical, per SCANNER_CATALOG.md §7. CVSS 9.1
    (AV:N/AC:L/PR:N/UI:N/S:N/C:H/I:H/A:N) — unauthenticated read of source and
    history, which frequently yields credentials and therefore write access.

KNOWLEDGE BASE
    KB-FIL-005.

FALSE POSITIVE PREVENTION
    * A confirmed signature is required, and the signatures are anchored: `HEAD`
      must MATCH from the start of the body, not merely contain a ref somewhere.
    * The soft-404 baseline is applied by the collector before this rule sees the
      artifact, so a site answering everything with 200 produces no finding here.
    * An unprobed path SKIPS rather than passing.
    * A `.git` directory that is present but returns 403 is NOT reported. The
      server is refusing it, which is the correct configuration, and the status
      gate handles it without a special case.

PERFORMANCE
    No request of its own. Two lookups against the shared artifact set.
"""

from __future__ import annotations

from app.models.enums import Exploitability, Severity
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, FileExposureRule
from app.scanners.rules.disclosure.known import GIT_PATHS

_EXPECTED = "404 or 403 — deny the whole .git directory at the server"


@register_rule
class GitRepositoryExposure(FileExposureRule):
    rule_id = "FIL-005"
    slug = "git_repository_exposure"
    rule_name = "Git Repository Exposure"
    version = "1.0.0"
    severity = Severity.CRITICAL
    knowledge_base_id = "KB-FIL-005"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-527", "CWE-200")
    cvss = 9.1
    priority = 6
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.3 names this rule explicitly, with the same reasoning as FIL-006.
    exploitability = Exploitability.TRIVIAL

    paths = GIT_PATHS

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        evidence = [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable]
        evidence.append(
            Evidence(
                subject="Commit history exposure",
                # Said explicitly because it changes the remediation. Blocking the
                # directory does not remove a credential from the history that was
                # already downloadable, and a customer who only blocks the path
                # believes they are finished.
                observed="the full history is reachable, including secrets committed and later removed",
                expected="the directory unreachable, and any historically committed secret rotated",
                location=readable[0].url,
                method="file_probe",
            )
        )

        return self.fail(evidence, detail_code="git_directory_served")
