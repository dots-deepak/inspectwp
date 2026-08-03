"""INF-008 — Verbose Error Page.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented INF range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report an application that returns diagnostic detail — warnings, notices,
    database errors, filesystem paths — to a visitor instead of a generic message.

DETECTION LOGIC
    A response body contains a framework diagnostic signature that is NOT a full
    stack trace, or contains an absolute server filesystem path.

    TWO BODIES ARE EXAMINED, and only these two:

      1. The error-probe response — a `GET` for one fixed, obviously-synthetic
         path that cannot exist. This is where a framework in debug mode discloses
         the most, because the homepage renders fine.
      2. The homepage body, because a site with `display_errors` on frequently
         emits a warning above its own markup.

    ONE PROBE, NOT A SEQUENCE. Requesting several paths to find one that behaves
    differently is fuzzing, which the Step 17 brief and ADR-006 both exclude.

    IT DEFERS TO INF-009. When a full stack trace is present, this rule returns
    None and INF-009 reports it at High. Without that deference a debug page would
    produce two findings for one cause, and a customer who fixed one would still
    see the other.

EVIDENCE
    Which signature matched, what that signature discloses in plain terms, a
    REDACTED excerpt, the status code, and the URL examined.

SEVERITY
    Medium. Below INF-009's High because a warning discloses a path and a function
    name, where a trace discloses the call stack, the library versions and
    sometimes credentials. CVSS 5.3 (AV:N/AC:L/PR:N/UI:N/S:N/C:L/I:N/A:N).

KNOWLEDGE BASE
    KB-INF-008.

FALSE POSITIVE PREVENTION
    This rule has the highest false-positive risk in the pack, so the controls are
    explicit:

    * SIGNATURE-BASED, NEVER HEURISTIC. A page containing the word "error" is not
      a finding. Each pattern matches text only a framework's diagnostic output
      produces — `Warning: mysqli_connect()`, `WordPress database error`,
      `SQLSTATE[`.
    * A CUSTOM ERROR PAGE PASSES. A styled 404 with friendly copy trips no
      signature, which is why signatures rather than status codes are used.
    * A CDN ERROR PAGE PASSES. Cloudflare and Fastly error pages contain no
      framework diagnostics.
    * A FILESYSTEM PATH ALONE IS REPORTED AT LOW, not Medium. A path can appear in
      a legitimate page — a documentation site quoting a config example — so the
      finding is made at a severity that reflects the weaker evidence, and the
      excerpt lets the customer judge.
    * Stack traces defer to INF-009 — see above.

PERFORMANCE
    Eleven compiled regexes over at most two bodies, each already bounded by the
    client's read ceiling. No additional request: the error probe was made once by
    the collector and is shared by this rule and INF-009.
"""

from __future__ import annotations

from app.models.enums import Severity
from app.scanners.collectors.artifacts import redact
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.registry import register_rule
from app.scanners.rule_engine.result import Evidence, RuleResult
from app.scanners.rules.disclosure.base import OWASP_MISCONFIGURATION, DisclosureRule
from app.scanners.rules.disclosure.patterns import (
    ERROR_SIGNATURES,
    FILESYSTEM_PATH,
    matched_signatures,
    snippet_around,
)

#: Label -> compiled pattern, so a matched label can be re-used to cut an excerpt.
_PATTERN_BY_LABEL = {label: pattern for label, pattern, _ in ERROR_SIGNATURES}

#: Signature labels that mean a full stack trace. INF-009 owns these.
_TRACE_LABELS = frozenset(
    {"python_traceback", "java_trace", "dotnet_trace", "node_trace", "rails_trace"}
)

_EXPECTED = "a generic error page with no diagnostic detail"
_CVSS_PATH_ONLY = 3.7


@register_rule
class VerboseErrorPage(DisclosureRule):
    rule_id = "INF-008"
    slug = "verbose_error_page"
    rule_name = "Verbose Error Page"
    version = "1.0.0"
    severity = Severity.MEDIUM
    knowledge_base_id = "KB-INF-008"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-209", "CWE-200")
    cvss = 5.3
    priority = 60

    async def detect(self, context: RuleContext) -> RuleResult | None:
        for label, body, url, status in self._bodies(context):
            signatures = matched_signatures(body)

            # A full trace is INF-009's finding. See DETECTION LOGIC.
            if any(name in _TRACE_LABELS for name, _ in signatures):
                return None

            diagnostics = [item for item in signatures if item[0] not in _TRACE_LABELS]
            if diagnostics:
                return self._report(body, url, status, label, diagnostics)

            path_match = FILESYSTEM_PATH.search(body)
            if path_match:
                # Weaker evidence, reported at a weaker severity — see FALSE
                # POSITIVE PREVENTION.
                return self.fail(
                    [
                        Evidence(
                            subject="Absolute server path in response",
                            observed=redact(path_match.group(0)),
                            expected=_EXPECTED,
                            location=url,
                            raw=redact(snippet_around(body, FILESYSTEM_PATH)),
                            method="response_body",
                        ),
                        Evidence(
                            subject=f"{label} response status",
                            observed=str(status),
                            expected="an error page with no server paths",
                            location=url,
                            method="response_body",
                        ),
                    ],
                    detail_code="filesystem_path_disclosed",
                    severity=Severity.LOW,
                    cvss=_CVSS_PATH_ONLY,
                )

        return None

    def _report(
        self,
        body: str,
        url: str,
        status: int | None,
        source: str,
        diagnostics: list[tuple[str, str]],
    ) -> RuleResult:
        evidence: list[Evidence] = []
        for label, discloses in diagnostics:
            pattern = _PATTERN_BY_LABEL[label]
            evidence.append(
                Evidence(
                    subject=f"Diagnostic output ({label})",
                    observed=f"discloses {discloses}",
                    expected=_EXPECTED,
                    # REDACTED — a diagnostic message can carry a connection
                    # string, and this text reaches a PDF and the AI context.
                    raw=redact(snippet_around(body, pattern)),
                    location=url,
                    method="response_body",
                )
            )

        evidence.append(
            Evidence(
                subject=f"{source} response status",
                observed=str(status),
                expected="a generic error response",
                location=url,
                method="response_body",
            )
        )
        return self.fail(evidence, detail_code="diagnostic_output_disclosed")

    @staticmethod
    def _bodies(context: RuleContext) -> list[tuple[str, str, str, int | None]]:
        """The bodies to examine, error probe first.

        The probe is examined first because it is where debug output appears; the
        homepage is checked second so a site with `display_errors` on is still
        caught.
        """
        bodies: list[tuple[str, str, str, int | None]] = []

        baseline = context.error_baseline
        probe = getattr(baseline, "response", None) if baseline is not None else None
        if probe is not None and probe.body:
            bodies.append(("error probe", probe.body, probe.final_url, probe.status_code))

        if context.html:
            status = context.response.status_code if context.response else None
            bodies.append(("homepage", context.html, context.target_url, status))

        return bodies
