"""FIL-008 — Package Manifest Accessible.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented FIL range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report `package.json`, `package-lock.json` or `yarn.lock` readable over HTTP.

DETECTION LOGIC
    A collector-confirmed artifact exists for one of the three paths. JSON manifests
    are parsed and must name a recognised key; `yarn.lock` must carry its header
    comment or a `__metadata` block.

    LOW, AND LOWER THAN FIL-007, FOR A SPECIFIC REASON. A PHP `composer.lock`
    describes software running on the server. A JavaScript `package.json` usually
    describes the BUILD, and its dependencies mostly ran on a developer's machine —
    the deployed artifact is bundled output. The disclosure is therefore about the
    toolchain rather than about the running application's attack surface.

    THE PART THAT IS WORTH MORE THAN THE DEPENDENCY LIST is `scripts`. Build
    scripts routinely contain deployment commands, internal registry URLs, staging
    hostnames, and occasionally a token passed on a command line. When the manifest
    names a private registry or a non-public host, the finding is raised to Medium,
    because that is topology rather than a package list.

EVIDENCE
    Each confirmed path with its status, content type, a REDACTED excerpt, and the
    absolute URL. When a private registry or internal host appears, a second item
    names that specifically — with the value redacted if it carried credentials.

SEVERITY
    Low. CVSS 3.7 (AV:N/AC:H/PR:N/UI:N/S:N/C:L/I:N/A:N).

    Raised to Medium with CVSS 5.3 when the manifest discloses a private registry
    or an internal hostname.

KNOWLEDGE BASE
    KB-FIL-008.

FALSE POSITIVE PREVENTION
    * JSON parsing with a required key, plus the truncated-read fallback described
      in FIL-007.
    * A `package.json` in a public repository is not a secret, and this rule does
      not claim otherwise — the finding is Low and its wording says the risk is
      reconnaissance. Overstating it would be the more damaging error here, because
      a great many sites legitimately have this file present.
    * The registry escalation requires a host that is NOT a public registry. A
      `registry.npmjs.org` reference is normal and is not escalated.
    * An unprobed path SKIPS rather than passing.

PERFORMANCE
    No request of its own. Three lookups against the shared artifact set, and one
    bounded substring scan over an excerpt already capped at eight kilobytes.
"""

from __future__ import annotations

import re

from app.models.enums import Exploitability, Severity
from app.scanners.collectors.artifacts import FetchedArtifact, redact
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, FileExposureRule
from app.scanners.rules.disclosure.known import PACKAGE_PATHS

_EXPECTED = "404 or 403 — build manifests do not belong in the document root"

#: A registry or repository URL in a manifest.
_REGISTRY_URL = re.compile(
    r"(?i)\b(?:registry|repository)[\"']?\s*[:=]\s*[\"']?(https?://[^\"'\s,}]+)"
)

#: Hosts that are public package registries. A reference to one is normal.
_PUBLIC_REGISTRIES = (
    "registry.npmjs.org",
    "registry.yarnpkg.com",
    "npm.pkg.github.com",
    "github.com",
    "gitlab.com",
    "bitbucket.org",
)

_CVSS_INTERNAL_HOST = 5.3


@register_rule
class PackageManifestAccessible(FileExposureRule):
    rule_id = "FIL-008"
    slug = "package_manifest_accessible"
    rule_name = "Package Manifest Accessible"
    version = "1.0.0"
    severity = Severity.LOW
    knowledge_base_id = "KB-FIL-008"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-200",)
    cvss = 3.7
    priority = 30
    #: Remediation-priority input — docs/06_AI/RISK_PRIORITIZATION.md §6.
    #: §6.2 — as FIL-007.
    exploitability = Exploitability.TRIVIAL

    paths = PACKAGE_PATHS

    async def detect(self, context: RuleContext) -> RuleResult | None:
        artifacts = self.artifacts_for(context, self.paths)
        if artifacts is None:  # pragma: no cover - applies_to already skipped
            return None

        readable = artifacts.readable(*self.paths)
        if not readable:
            return None

        evidence = [self.file_evidence(artifact, expected=_EXPECTED) for artifact in readable]

        private = self._private_registry(readable)
        if private is not None:
            artifact, host = private
            evidence.append(
                Evidence(
                    subject="Non-public registry or host in manifest",
                    # REDACTED: a registry URL is a documented place for an inline
                    # auth token, and this text reaches a report.
                    observed=redact(host),
                    expected="no internal hostnames or private registries in a served file",
                    location=artifact.url,
                    method="file_probe",
                )
            )
            return self.fail(
                evidence,
                detail_code="manifest_discloses_internal_host",
                severity=Severity.MEDIUM,
                cvss=_CVSS_INTERNAL_HOST,
            )

        return self.fail(evidence, detail_code="package_manifest_readable")

    @staticmethod
    def _private_registry(
        readable: list[FetchedArtifact],
    ) -> tuple[FetchedArtifact, str] | None:
        """The first non-public registry URL found, with the artifact it came from.

        Reads `body_snippet` rather than the redacted form BECAUSE IT IS MATCHING,
        not reporting — the host has to be seen to be classified. Everything that
        leaves this method is redacted at the call site above.
        """
        for artifact in readable:
            for match in _REGISTRY_URL.finditer(artifact.body_snippet):
                url = match.group(1)
                if not any(public in url.lower() for public in _PUBLIC_REGISTRIES):
                    return artifact, url
        return None
