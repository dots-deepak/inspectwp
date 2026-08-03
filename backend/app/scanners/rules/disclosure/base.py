"""Bases for the disclosure and file-exposure packs.

PURPOSE
    Share the two evidence shapes these rules need: a disclosing header, and a
    readable file.

RESPONSIBILITIES
    Category defaults and evidence construction. No detection.

ARCHITECTURE DECISIONS
    TWO BASES, BECAUSE THERE ARE TWO CATEGORIES.
    `DisclosureRule` is `INFORMATION_DISCLOSURE`; `FileExposureRule` is
    `FILES_AND_DIRECTORIES`. SCANNER_CATALOG.md §7 puts them in separate sections
    with separate rule-id prefixes, and category drives both §12's execution order
    and how a report groups findings. One base with a settable category would let
    a rule land in the wrong section by omission.

    A FILE FINDING'S EVIDENCE IS BUILT FROM THE ARTIFACT, NOT RE-DERIVED.
    The collector already recorded the status, content type, length and a
    redacted snippet. A rule re-reading the response would be a second chance to
    disagree with the collector about what was found.

SECURITY CONSIDERATIONS
    `file_evidence` uses `FetchedArtifact.redacted_snippet()`, never
    `body_snippet`. The raw snippet from a `.env` file is a set of credentials,
    and this text flows into a finding, a PDF report, and the AI layer's context.

    Redaction happens at the artifact, so every rule in both packs gets it
    without having to remember. `tests/test_rules_disclosure.py` asserts that no
    rule reaches for the raw field.

FUTURE INTEGRATION
    A WordPress pack's file rules subclass `FileExposureRule` and read artifacts
    its own collector produced.
"""

from __future__ import annotations

from app.models.enums import RuleCategory
from app.scanners.collectors.artifacts import FetchedArtifact, redact
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence

#: OWASP Top 10 2021 categories used across both packs.
OWASP_MISCONFIGURATION = "A05:2021"  # Security Misconfiguration
OWASP_VULNERABLE_COMPONENTS = "A06:2021"  # Vulnerable and Outdated Components


class _EvidenceHelpers(BaseRule):
    """Shared construction. Not registered and not a rule on its own."""

    def location(self, context: RuleContext) -> str:
        """The URL the observation came from — the FINAL one after redirects.

        Naming the registered URL would send a customer to check a server that
        did not serve the response.
        """
        if context.response is not None:
            return context.response.final_url
        return context.target_url

    def header_evidence(
        self,
        context: RuleContext,
        header: str,
        *,
        expected: str,
        observed: str | None = None,
    ) -> Evidence:
        """A disclosing header, quoted as the server cased it.

        The raw value is passed through `redact` because a header can carry more
        than a version — some application servers put a build identifier or an
        internal hostname in `Server`, and an internal hostname in a customer's
        PDF is a disclosure we created.
        """
        wire_name = self._wire_name(context, header)
        value = observed if observed is not None else context.header(header)
        safe = redact(value) if value else value

        return Evidence(
            subject=wire_name,
            observed=safe,
            expected=expected,
            location=self.location(context),
            raw=f"{wire_name}: {safe}" if safe else None,
            method="response_header",
        )

    def file_evidence(self, artifact: FetchedArtifact, *, expected: str) -> Evidence:
        """A readable file, described from the collector's artifact.

        `observed` states the status and content type rather than the content:
        "200 text/plain, 1284 bytes" is what makes the finding reproducible, and
        the redacted snippet goes in `raw` where a report renders it as a quote.
        """
        observed = (
            f"HTTP {artifact.status_code}"
            f"{f' {artifact.content_type}' if artifact.content_type else ''}"
            f"{f', {artifact.content_length} bytes' if artifact.content_length else ''}"
        )
        return Evidence(
            subject=artifact.path,
            observed=observed,
            expected=expected,
            location=artifact.url,
            # REDACTED. See SECURITY CONSIDERATIONS.
            raw=artifact.redacted_snippet(),
            method="file_probe",
        )

    @staticmethod
    def _wire_name(context: RuleContext, name: str) -> str:
        """The header name as the server cased it, falling back to canonical."""
        lowered = name.lower()
        for wire, _ in context.headers.raw_pairs():
            if wire.lower() == lowered:
                return wire
        return "-".join(part.capitalize() for part in name.split("-"))

    # ── Artifact preconditions ────────────────────────────────────────

    def artifacts_for(self, context: RuleContext, paths: tuple[str, ...]):
        """The artifact set, or None when this rule's paths were never probed.

        THE GUARD EVERY FILE RULE NEEDS. When no collector ran — an unreachable
        target, an exhausted budget — the rule has no evidence either way and must
        SKIP. Passing would convert an unspent request budget into a clean bill of
        health, which is the most dangerous bug this layer could have.
        """
        artifacts = context.artifacts
        if artifacts is None or not artifacts.any_probed(*paths):
            return None
        return artifacts


class DisclosureRule(_EvidenceHelpers):
    """Base for `INF-*` rules. Reads headers and the response body."""

    category = RuleCategory.INFORMATION_DISCLOSURE
    requires_response = True


class FileExposureRule(_EvidenceHelpers):
    """Base for `FIL-*` rules. Reads collected artifacts.

    `requires_response` stays True: when the homepage was unreachable no
    collector ran, so there is nothing to judge and the rule skips.
    """

    category = RuleCategory.FILES_AND_DIRECTORIES
    requires_response = True

    #: The paths this rule judges. Used by `applies_to` to skip when none was
    #: probed, so each rule declares its paths instead of repeating the guard.
    paths: tuple[str, ...] = ()

    def applies_to(self, context: RuleContext) -> bool:
        return self.artifacts_for(context, self.paths) is not None


__all__ = [
    "OWASP_MISCONFIGURATION",
    "OWASP_VULNERABLE_COMPONENTS",
    "DisclosureRule",
    "FileExposureRule",
]
