"""INF-009 — Stack Trace Exposed.

NEW RULE. Numbered above SCANNER_CATALOG.md §7's documented INF range; recorded in
ROADMAP.md as a catalog amendment.

PURPOSE
    Report an application that returns a full call stack to a visitor.

DETECTION LOGIC
    A response body contains a stack-trace signature: a Python `Traceback`, a Java
    or Scala `at package.Class.method(` frame, a .NET `System.*Exception`, a Node
    frame naming `node_modules`, or a Rails controller path.

    WHY THIS IS HIGH WHERE INF-008 IS MEDIUM. A warning discloses one file path
    and one function name. A stack trace discloses:

      * the full source layout, including the deployment username
      * every library on the call path, with versions inferable from paths
      * the framework and its configuration state
      * frequently, argument values — and in a database frame those arguments are
        the connection string

    A Django debug page goes further and renders the settings object and local
    variables outright. That is not reconnaissance; it is a partial source and
    configuration disclosure, which is why it is not grouped with warnings.

    The same two bodies as INF-008 are examined — the error probe first, then the
    homepage — and no additional request is made. The probe was issued once by the
    collector and is shared.

EVIDENCE
    Which trace signature matched, what it discloses in plain terms, a REDACTED
    excerpt of the trace, and the URL examined.

SEVERITY
    High. CVSS 7.5 (AV:N/AC:L/PR:N/UI:N/S:N/C:H/I:N/A:N) — an unauthenticated
    remote read of application internals, with no user interaction required.

    Escalated to CRITICAL when the excerpt contains a credential-shaped
    assignment: a trace that renders a database password is a direct credential
    disclosure, which is a materially different finding from a trace that renders
    file paths. The credential itself is redacted out of the evidence; only the
    fact of its presence is reported.

KNOWLEDGE BASE
    KB-INF-009.

FALSE POSITIVE PREVENTION
    * SIGNATURE-BASED. A page describing a stack trace — a developer blog, this
      project's own documentation — does not match, because the patterns require
      the structural form of a frame rather than the words.
    * The Java pattern requires a lowercase dotted package path followed by a
      capitalised class and a method call with an open parenthesis. Prose about
      "at com.example" does not satisfy it.
    * A CDN or custom error page trips nothing.
    * The rule reports what it observed and never infers. §16's High confidence is
      justified because a trace frame is directly present in the response.

PERFORMANCE
    Five compiled regexes over at most two already-bounded bodies. No request.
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
    matched_signatures,
    snippet_around,
)

#: Signatures that constitute a full stack trace. The complement of INF-008's set.
_TRACE_LABELS = frozenset(
    {"python_traceback", "java_trace", "dotnet_trace", "node_trace", "rails_trace", "django_debug"}
)

_PATTERN_BY_LABEL = {label: pattern for label, pattern, _ in ERROR_SIGNATURES}

_EXPECTED = "a generic error page; traces logged server-side only"
_CVSS_WITH_CREDENTIALS = 9.1


@register_rule
class StackTraceExposed(DisclosureRule):
    rule_id = "INF-009"
    slug = "stack_trace_exposed"
    rule_name = "Stack Trace Exposed"
    version = "1.0.0"
    severity = Severity.HIGH
    knowledge_base_id = "KB-INF-009"
    owasp = (OWASP_MISCONFIGURATION,)
    cwe = ("CWE-209", "CWE-497")
    cvss = 7.5
    priority = 70

    async def detect(self, context: RuleContext) -> RuleResult | None:
        for source, body, url, status in self._bodies(context):
            traces = [item for item in matched_signatures(body) if item[0] in _TRACE_LABELS]
            if not traces:
                continue
            return self._report(body, url, status, source, traces)
        return None

    def _report(
        self,
        body: str,
        url: str,
        status: int | None,
        source: str,
        traces: list[tuple[str, str]],
    ) -> RuleResult:
        evidence: list[Evidence] = []
        contains_credential = False

        for label, discloses in traces:
            pattern = _PATTERN_BY_LABEL[label]
            raw_excerpt = snippet_around(body, pattern, width=240)
            safe_excerpt = redact(raw_excerpt)
            # A redaction that CHANGED the text means a credential was in it.
            # Detected by comparison rather than by re-scanning, so the check and
            # the redaction cannot disagree about what counts as a secret.
            if safe_excerpt != raw_excerpt:
                contains_credential = True

            evidence.append(
                Evidence(
                    subject=f"Stack trace ({label})",
                    observed=f"discloses {discloses}",
                    expected=_EXPECTED,
                    raw=safe_excerpt,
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

        if contains_credential:
            evidence.append(
                Evidence(
                    subject="Credential-shaped content in the trace",
                    observed="present — redacted from this report",
                    expected="no credentials in any response",
                    location=url,
                    method="response_body",
                )
            )
            return self.fail(
                evidence,
                detail_code="stack_trace_with_credentials",
                severity=Severity.CRITICAL,
                cvss=_CVSS_WITH_CREDENTIALS,
            )

        return self.fail(evidence, detail_code="stack_trace_disclosed")

    @staticmethod
    def _bodies(context: RuleContext) -> list[tuple[str, str, str, int | None]]:
        """Error probe first, then the homepage. No additional request."""
        bodies: list[tuple[str, str, str, int | None]] = []

        baseline = context.error_baseline
        probe = getattr(baseline, "response", None) if baseline is not None else None
        if probe is not None and probe.body:
            bodies.append(("error probe", probe.body, probe.final_url, probe.status_code))

        if context.html:
            status = context.response.status_code if context.response else None
            bodies.append(("homepage", context.html, context.target_url, status))

        return bodies
