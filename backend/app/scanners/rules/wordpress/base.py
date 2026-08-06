"""`WordPressRule` — what the ten WordPress rules share.

PURPOSE
    Give every rule in the pack the same gate, the same evidence shape, and the
    same answer to "was this path actually probed?".

RESPONSIBILITIES
    Category defaults, the WordPress gate, and evidence construction. No rule's
    judgement lives here.

ARCHITECTURE DECISIONS

    EVERY RULE IN THIS PACK IS GATED ON DETECTION, AND SKIPS RATHER THAN PASSES
    WHEN THE SITE IS NOT WORDPRESS. The distinction matters more than it looks.
    A pass means "checked, and fine"; a skip means "not applicable". Reporting
    `xmlrpc.php` as absent on a Django site would be true and useless, and it
    would let a customer read nine green WordPress checks as evidence their
    WordPress is healthy when the scanner never found any WordPress at all.

    THREE STATES, NEVER TWO. `ArtifactSet` distinguishes present, absent, and NOT
    PROBED, and every rule here has to honour all three. Treating "not probed" as
    "absent" turns an exhausted request budget into a clean bill of health — the
    single most dangerous mistake a scanner can make, because it is silent and it
    reads as good news.

    A FILE IS CONFIRMED BY CONTENT, NOT BY STATUS CODE. The collector already
    applies a signature to each path and measures it against the soft-404
    baseline, so a rule reading `artifact.confirmed` is reading "this really was
    the file", not "the server returned 200". WordPress sites are unusually prone
    to soft 404s — a missing page renders the theme's 404 template with a 200 —
    which is exactly why the signatures exist.

SECURITY CONSIDERATIONS
    * No rule in this pack issues a request. Every observation comes from the
      homepage the scanner already fetched or from an artifact the collector
      already gathered.
    * No rule guesses a path, a plugin name, or a user id. `PASSIVE_SCANNING.md`
      and ADR-006 exclude enumeration, and there is nowhere in this class to put
      it.
    * Evidence never quotes a credential found in a leaked file. WP-008 and WP-009
      report that the file is readable and what kind of file it is; a finding that
      pasted the database password would move the breach into the report.
"""

from __future__ import annotations

from typing import Any

from app.models.enums import Confidence, RuleCategory
from app.scanners.collectors.wordpress import WordPressFingerprint, fingerprint
from app.scanners.rule_engine.base_rule import BaseRule
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.result import Evidence, RuleResult

#: `SCANNER_CATALOG.md` maps most of this pack to A05 — a default left in place.
OWASP_MISCONFIGURATION = "A05:2021"
#: Disclosure findings map to A01 where the exposure is of data rather than of
#: configuration: a readable debug log is broken access control, not a setting.
OWASP_ACCESS_CONTROL = "A01:2021"


class WordPressRule(BaseRule):
    """Shared behaviour for the WordPress pack."""

    category = RuleCategory.WORDPRESS
    confidence = Confidence.HIGH
    evidence_type = "http_response"
    supports_verification = True

    #: Overridden by the rules that read a probed path.
    probe_path: str | None = None

    def wordpress(self, context: RuleContext) -> WordPressFingerprint:
        """The homepage fingerprint.

        RECOMPUTED FROM THE CONTEXT rather than passed in. `modules/evidence.py`
        already computed one to decide whether to probe, but threading it through
        `RuleContext` would add a field that only this pack reads — and the
        function is a pure regex pass over a string already in memory.
        """
        return fingerprint(context.html, dict(context.headers.items()))

    def not_wordpress(self, context: RuleContext) -> RuleResult | None:
        """A skip when the site is not WordPress, or `None` to continue.

        Returned as a SKIP rather than a pass — see the class docstring. A rule
        calls this first and returns the result unchanged when it is not `None`.
        """
        if self.wordpress(context).detected:
            return None
        return self.skip("not a WordPress site")

    def artifact(self, context: RuleContext, path: str | None = None) -> Any | None:
        """The probed artifact for a path, or `None` if it was never probed.

        `None` HERE MEANS "NOT PROBED", which the caller must translate into a
        skip. It is deliberately the same shape as "no such artifact" because both
        mean the scan has no observation — and an observation the scan did not
        make must never be reported as an absence.
        """
        target = path or self.probe_path
        if target is None or context.artifacts is None:
            return None
        return context.artifacts.get(target)

    def file_evidence(
        self,
        artifact: Any,
        *,
        expected: str,
        observed: str | None = None,
    ) -> Evidence:
        """One `Evidence` item for a probed path.

        `location` IS THE URL, so a customer can paste it into a browser and see
        the same thing the scanner saw. `SCANNER_CATALOG.md` §11 wants evidence
        "sufficient for users to verify the finding", and for a file that means
        the address of the file.

        THE BODY IS NEVER QUOTED. A leaked `wp-config.php.save` contains the
        database password and a `debug.log` contains query fragments; putting
        either in `raw` would copy the breach into the finding, the report, and
        wherever the customer forwards it. The status and content type are enough
        to establish that the file is served.
        """
        return Evidence(
            subject=artifact.path,
            observed=observed or f"HTTP {artifact.status_code}",
            expected=expected,
            location=artifact.url,
            raw=None,
            method="file_probe",
        )


__all__ = ["OWASP_ACCESS_CONTROL", "OWASP_MISCONFIGURATION", "WordPressRule"]
