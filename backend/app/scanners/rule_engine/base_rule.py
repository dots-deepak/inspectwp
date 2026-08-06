"""`BaseRule` — the contract every security rule implements.

PURPOSE
    Define the one shape all rules share, so the engine can run any of them
    without knowing what any of them check.

RESPONSIBILITIES
    The contract and the machinery around a rule: preconditions, timing,
    normalizing "no finding" into a pass. It contains no check of its own.

ARCHITECTURE DECISIONS
    THE SUBCLASS IMPLEMENTS `detect`; THE ENGINE CALLS `execute`.
    RULE_ENGINE.md §9 fixes the rule-author-facing interface as
    `detect(context) -> Finding | None`. `execute()` is the concrete wrapper
    around it, and it is not overridden.

    That split is what makes §9's "A rule should never throw an unhandled
    exception" achievable rather than aspirational. If every rule had to
    implement its own timing, its own precondition checks, and its own
    try/except, then every rule would be a place to get those wrong — and
    getting them wrong means a scan that dies partway with no findings. Here
    they are written once.

    METADATA IS DECLARED IN CODE, NOT IN `manifest.yaml`.
    §6 and §7 place each rule in its own directory with a `manifest.yaml`
    carrying `id`, `slug`, `name`, `category`, `severity`, `enabled`,
    `version`. Every one of those fields is present and required here — as
    class attributes on the rule, validated at import.

    The reason for the change of medium is that a manifest is a second place
    for a rule's severity to live, and two places for one fact means they can
    disagree. A rule whose manifest says Medium while its detector emits High
    is not caught by any test that runs the rule, because the manifest is not
    on that path. Declaring the metadata where the detector is means the
    mismatch cannot exist.

    `to_manifest()` emits the exact §7 document, so the manifest is generated
    from the rule rather than maintained alongside it — the file §6 asks for
    still exists, it is simply no longer hand-written. This reconciliation is
    recorded in ROADMAP.md.

    A RULE DECLARES ITS PRECONDITIONS INSTEAD OF CHECKING THEM.
    `requires_response` and `requires_https` are class attributes the engine
    reads before calling `detect`. An HSTS rule sets `requires_https = True`
    and is skipped on a plaintext site — it never has to write that check, and
    more importantly it cannot forget to, which would have it report a missing
    HSTS header on a site where the header would be meaningless.

SECURITY CONSIDERATIONS
    NO RULE PERFORMS I/O. `detect` receives a context and returns a verdict;
    it has no client and no session. ADR-006 confines InspectWP to passive
    observation, and a rule that could issue its own request would be a hole
    in that — it would bypass the shared client's per-hop SSRF revalidation,
    its rate limiting, and its bounded reads, all of which live in
    `ScannerHTTPClient` and not here.

    That confinement is structural, not documentary: there is nothing in the
    context to make a request with.

    NO RULE TOUCHES THE DATABASE. A rule returns a `RuleResult`; Step 18's
    Findings Engine writes. ADR-010 makes findings immutable once written, and
    a rule holding a session could update one.

FUTURE INTEGRATION
    Step 13's HDR pack subclasses this. Later packs (SSL, cookies, WordPress,
    DNS) subclass the same class without changing it — a rule pack adds
    subclasses, never engine code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from time import perf_counter
from typing import Any, ClassVar

from app.models.enums import (
    Confidence,
    Exploitability,
    RuleCategory,
    RuleStatus,
    Severity,
)
from app.scanners.rule_engine.context import RuleContext
from app.scanners.rule_engine.exceptions import RuleValidationError
from app.scanners.rule_engine.result import Evidence, RuleResult

#: Default per-rule execution budget.
#:
#: GENEROUS, BECAUSE IT IS A BACKSTOP AND NOT A TARGET. A header rule finishes
#: in microseconds; anything approaching two seconds is a defect — an
#: accidental unbounded loop over a large document, say. The timeout exists so
#: that defect costs one rule instead of the whole scan.
DEFAULT_RULE_TIMEOUT_SECONDS = 2.0

#: Default ordering weight. Lower runs earlier. See `registry.execution_order`.
DEFAULT_RULE_PRIORITY = 100


class _Unset:
    """Sentinel for "argument not supplied", distinct from `None`.

    Needed by `BaseRule.fail`, where `cvss=None` is a MEANINGFUL value — "this
    observation has no CVSS score" — and therefore cannot double as the default.
    See that method's docstring for the bug this prevents.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "<UNSET>"


_UNSET = _Unset()


class BaseRule(ABC):
    """The interface every security rule implements.

    A subclass declares its metadata as class attributes and implements
    `detect`. Everything else is inherited.

    Rules are STATELESS — §1 requires it, and the registry holds one instance
    of each rule for the process lifetime, shared across every concurrent scan.
    A rule storing per-scan state on `self` would leak one customer's target
    into another's results. Everything a rule needs arrives in the context.
    """

    # ── Required metadata — RULE_ENGINE.md §7 ─────────────────────────
    #
    # Declared as ClassVar with an empty default so `validate()` can name
    # exactly which one a rule author forgot, at import, rather than the rule
    # failing with an AttributeError partway through a customer's scan.

    #: Catalog identifier — `HDR-001`. Unique across every rule.
    rule_id: ClassVar[str] = ""
    #: Stable directory-style name — `missing_hsts`. Unique across every rule.
    slug: ClassVar[str] = ""
    #: Human-readable title. NOT a description; §14 keeps prose in the
    #: Knowledge Base.
    rule_name: ClassVar[str] = ""
    category: ClassVar[RuleCategory | None] = None
    #: The DEFAULT severity. A result may carry a different one — see
    #: `RuleResult` — but this is what the catalog and the score model assume.
    severity: ClassVar[Severity | None] = None
    #: Semantic version of the DETECTION LOGIC.
    #:
    #: Bumped when what the rule considers a failure changes, because a finding
    #: records the version that produced it. Two scans that disagree are then
    #: explicable: the rule changed, the site did not.
    version: ClassVar[str] = ""

    # ── Standards mappings — SCANNER_CATALOG.md §8 ────────────────────
    #
    # §8 requires every rule to define an OWASP mapping, a CWE mapping, and an
    # author; SECURITY_KNOWLEDGE_BASE.md §4 adds a CVSS score. They live on the
    # rule as well as on the `security_checks` row because a finding is produced
    # by the RULE, and a rule that could not state its own classification would
    # have to query the database to describe what it just found.
    #
    # THE TWO REPRESENTATIONS ARE BOUND BY A TEST, not by trust.
    # `security_checks` is seeded from SCANNER_CATALOG.md §7 and holds rows for
    # rules whose detector does not exist yet, so it cannot be derived from the
    # registry. A parity test asserts that every registered rule agrees with its
    # catalog row on severity, OWASP, CWE and CVSS — which is what makes two
    # copies of one fact safe. Without it this would be the same drift the
    # `manifest.yaml` reconciliation exists to avoid.

    #: OWASP Top 10 2021 categories — `("A05:2021",)`.
    owasp: ClassVar[tuple[str, ...]] = ()
    #: CWE identifiers — `("CWE-319",)`.
    cwe: ClassVar[tuple[str, ...]] = ()
    #: CVSS v3.1 base score for the DEFAULT severity.
    #:
    #: Published on the rule rather than computed, because a base score is a
    #: judgement about a class of misconfiguration and not something a detector
    #: can measure. A rule that adjusts its severity for a specific observation
    #: returns an adjusted score on the result.
    cvss: ClassVar[float | None] = None
    #: §8: "Author". Who is accountable for the detection logic.
    author: ClassVar[str] = "InspectWP Security Engineering"

    # ── Optional metadata ─────────────────────────────────────────────

    #: The Knowledge Base article a finding cites — `KB-HDR-001`.
    #:
    #: §12: "Each rule maps to exactly one Knowledge Base entry." Required in
    #: practice for any rule that can fail — see `validate()`.
    knowledge_base_id: ClassVar[str | None] = None
    #: §8: "Skip disabled rules."
    enabled: ClassVar[bool] = True
    #: Only PRODUCTION rules run in an ordinary scan (`RuleStatus` docstring).
    status: ClassVar[RuleStatus] = RuleStatus.PRODUCTION
    #: Lower runs earlier, within the category order §12 fixes.
    priority: ClassVar[int] = DEFAULT_RULE_PRIORITY
    timeout_seconds: ClassVar[float] = DEFAULT_RULE_TIMEOUT_SECONDS
    #: Default confidence. §16: "High — Missing HTTP Header", because the
    #: absence of a header is directly observed rather than inferred.
    confidence: ClassVar[Confidence] = Confidence.HIGH

    #: How practically exploitable this rule's finding is —
    #: docs/06_AI/RISK_PRIORITIZATION.md §6, added in Step 21.
    #:
    #: A REMEDIATION-PRIORITY INPUT, NOT A SEVERITY INPUT, and the distinction is
    #: what makes it worth having. Severity says how bad the issue is; this says
    #: how likely anyone is to act on it today. §6.3 puts `FIL-006` (one GET
    #: returns credentials) and `HDR-001` (needs an attacker on the network path)
    #: at the same High severity and different exploitability, which is why a
    #: priority list orders them differently from a severity sort.
    #:
    #: `CONDITIONAL` IS THE DEFAULT because its factor is 1.00 — a rule that has
    #: not been classified contributes no adjustment rather than a guessed one.
    #: §6.1 makes this an authoring judgement reviewed under §25's checklist, so
    #: an unreviewed default must be neutral.
    exploitability: ClassVar[Exploitability] = Exploitability.CONDITIONAL

    #: Whether this rule's observed values change on every request BY DESIGN.
    #:
    #: Added in Step 22 for scan comparison, and found by a live run rather than by
    #: reasoning. `INF-010` reports Cloudflare's `CF-Ray`, which is a per-request trace
    #: identifier: two scans of an unchanged site seconds apart reported an "evidence
    #: changed" signal, and every future comparison of any CDN-fronted site would have
    #: reported one forever.
    #:
    #: The FINGERPRINT is unaffected either way — it excludes observed values, so the
    #: finding stays correctly paired. This flag governs only whether a DIFFERENCE in
    #: those values is worth telling a customer about. A trace id that changed is not a
    #: change to their site, and a signal that fires on every scan is a signal nobody
    #: reads.
    #:
    #: FALSE BY DEFAULT, because most observed values are meaningful: a `Server` version
    #: bump or a shortened `max-age` is exactly what a comparison should surface.
    volatile_evidence: ClassVar[bool] = False

    # ── Published catalog metadata ─────────────────────────────────────
    #
    # `../../../docs/04_API/knowledge_base.md` §5.1 publishes these three on
    # `GET /security-checks`. They live on the RULE CLASS rather than in the
    # `security_checks` table, and §5.4 is the reason: they describe what the rule
    # DOES, and a column describing behaviour can disagree with the behaviour.
    #
    # §188: `supports_verification` "tells a client whether POST
    # /findings/{id}/verify will work for findings from this rule. Without it, the
    # frontend cannot decide whether to show a Verify button" — so a stale column
    # here is a button that 404s, which §10.5 of `findings.md` exists to avoid.

    #: §125 — `deterministic` | `heuristic` | `fingerprint`.
    #:
    #: NOT THE SAME FIELD AS `default_confidence`, which is `high`/`medium`/`low`.
    #: This says HOW the rule decides; that says how sure it is about the answer.
    #: A rule that reads a header and compares it to a required value is
    #: deterministic and High confidence; a rule that infers a platform from a
    #: pattern is heuristic and could be either.
    #:
    #: `deterministic` BY DEFAULT because that is what every rule in the current
    #: catalog is: all 65 inspect a value that was actually observed in a response,
    #: which is also what `PASSIVE_SCANNING.md` requires and what makes
    #: "Confidence: High — only when directly observed. Never infer" achievable.
    #: A heuristic rule must say so explicitly, which is the right direction for
    #: the default to fail in.
    confidence_strategy: ClassVar[str] = "deterministic"

    #: §5.1, §188 — whether a finding from this rule can be re-checked on its own.
    #:
    #: TRUE BY DEFAULT because a passive rule is a pure function of a fetched
    #: response: fetch again, evaluate again. A rule for which that does NOT hold —
    #: one whose result depends on state the scanner cannot re-observe in
    #: isolation — has to opt out, and there are none today.
    supports_verification: ClassVar[bool] = True

    #: §5.1, §190 — the evidence shape, "so an evidence renderer can be selected
    #: before the evidence is fetched". `None` means the rule has not declared one
    #: and the client should fall back to a generic renderer rather than guess.
    evidence_type: ClassVar[str | None] = None

    # ── Declared preconditions ────────────────────────────────────────
    #
    # See the module docstring: declared, so the engine applies them and a rule
    # cannot forget to.

    requires_response: ClassVar[bool] = True
    requires_https: ClassVar[bool] = False
    requires_html: ClassVar[bool] = False

    # ── The rule author's method ──────────────────────────────────────

    @abstractmethod
    async def detect(self, context: RuleContext) -> RuleResult | None:
        """Evaluate the target — RULE_ENGINE.md §9.

        Returns a FAILED `RuleResult` when the issue is present, or `None`
        when it is not. §9 specifies "Finding or None"; `None` is normalized to
        a passing result by `execute`, so a rule never writes the pass case.

        Async because §1 requires the engine to be asynchronous, and because a
        uniform signature means the executor needs one code path rather than
        two. A rule that does no awaiting is perfectly ordinary — most header
        rules are pure string inspection.

        A rule SHOULD NOT raise. If it does, the executor records the failure
        and the scan continues (§17) — but that rule contributed nothing, and a
        silent gap in coverage is exactly what this project must not ship.
        """

    def collect_evidence(self, context: RuleContext) -> list[Evidence]:
        """Gather the observations supporting this rule's verdict — §15.

        Overridable, with an empty default, because most rules build evidence
        inline where they find the problem — the header they just read is
        right there. It exists as a named hook for rules whose evidence
        gathering is worth separating from the decision, and for tests that
        want to inspect what a rule observed without asserting on a verdict.
        """
        return []

    # ── The engine's method ───────────────────────────────────────────

    async def execute(self, context: RuleContext) -> RuleResult:
        """Run the rule with its preconditions and timing applied.

        NOT OVERRIDDEN. This is where the rule's declared preconditions turn
        into skips, where duration is measured, and where `None` becomes a
        pass. A subclass overriding it would opt out of all three.

        Exceptions are NOT caught here — `RuleExecutor` owns the §17 boundary,
        because it is also what records the failure on the scan and decides
        that the scan continues. Splitting that decision across two files would
        make "does a broken rule stop the scan?" a question with two answers.
        """
        started = perf_counter()

        skip_reason = self._precondition_failure(context)
        if skip_reason is not None:
            result = RuleResult.skipped(self.rule_id, skip_reason)
            result.duration_ms = int((perf_counter() - started) * 1000)
            return result

        outcome = await self.detect(context)

        # §9: `None` means "no issue found". A rule therefore never has to
        # construct its own passing result, which removes the most common way
        # to accidentally report a pass with the wrong rule id.
        result = outcome if outcome is not None else RuleResult.passed(self.rule_id)
        result.duration_ms = int((perf_counter() - started) * 1000)
        return result

    def _precondition_failure(self, context: RuleContext) -> str | None:
        """Which declared precondition is unmet, if any.

        Returns the SKIP REASON rather than a boolean, so the result records
        why the check did not run. "Skipped" with no reason is indistinguishable
        from a bug in the engine.
        """
        if self.requires_response and not context.can_evaluate():
            return "no_response"
        if self.requires_https and not context.is_https:
            return "not_https"
        if self.requires_html and not context.html:
            return "no_html_body"
        if not self.applies_to(context):
            return "not_applicable"
        return None

    def applies_to(self, context: RuleContext) -> bool:
        """Whether this rule is relevant to this target.

        The escape hatch for conditions the declared flags cannot express — a
        WordPress rule that only applies when WordPress was detected, say.
        Default True.
        """
        return True

    # ── Result helpers ────────────────────────────────────────────────
    #
    # So a rule states its verdict without repeating its own id, severity and
    # knowledge base reference at every return — repetition being how a rule
    # ends up citing the wrong article.

    def fail(
        self,
        evidence: list[Evidence] | Evidence,
        *,
        detail_code: str,
        severity: Severity | None = None,
        confidence: Confidence | None = None,
        cvss: float | None | _Unset = _UNSET,
    ) -> RuleResult:
        """A failing result, prefilled from this rule's metadata.

        `severity`, `confidence` and `cvss` override the rule's declarations for
        one observation. A rule that downgrades severity SHOULD pass a matching
        `cvss` — a Medium finding carrying the High score is a contradiction a
        report will display without resolving it.

        `cvss` USES A SENTINEL, NOT `None`, and the reason is a bug this once had.
        Several rules downgrade an observation to INFO, where no CVSS should be
        published — an inert header or an unused optional feature has no attack
        vector to score. With `None` as the default, `cvss=None` was
        indistinguishable from "not supplied", so the class default was applied and
        the result carried an INFO severity beside a Low score.

        That is precisely the contradiction this method's own docstring says it
        prevents, and a report would have rendered both numbers without resolving
        them. The sentinel makes "no score for this observation" expressible.
        """
        items = [evidence] if isinstance(evidence, Evidence) else evidence
        return RuleResult.failed(
            self.rule_id,
            severity=severity or self._required_severity(),
            evidence=items,
            knowledge_base_id=self.knowledge_base_id,
            confidence=confidence or self.confidence,
            detail_code=detail_code,
            cvss_score=self.cvss if cvss is _UNSET else cvss,
        )

    def passed(self, evidence: list[Evidence] | None = None) -> RuleResult:
        """An explicit pass, for rules that want to record what they saw.

        Rarely needed — returning `None` from `detect` is the usual way — but a
        rule that verified a strong configuration may want the observed value
        kept, so a later scan can show the value changed.
        """
        return RuleResult.passed(self.rule_id, evidence=evidence)

    def skip(self, reason: str) -> RuleResult:
        return RuleResult.skipped(self.rule_id, reason)

    def _required_severity(self) -> Severity:
        if self.severity is None:  # pragma: no cover - validate() prevents this
            raise RuleValidationError(
                f"Rule {self.rule_id or type(self).__name__} declares no severity"
            )
        return self.severity

    # ── Metadata validation — §8 "Validate manifests" ─────────────────

    @classmethod
    def validate(cls) -> None:
        """Check this rule's declared metadata.

        CALLED AT REGISTRATION, WHICH IS AT IMPORT. §8 makes validating
        manifests the registry's job; because the manifest is now class
        attributes, validating it means validating the class — and doing so at
        import means a malformed rule stops the process at startup rather than
        producing a broken finding during a customer's scan.

        Raises `RuleValidationError`, which the registry surfaces.
        """
        name = cls.__name__

        for attribute in ("rule_id", "slug", "rule_name", "version"):
            if not getattr(cls, attribute, ""):
                raise RuleValidationError(f"{name} does not declare {attribute}")

        if cls.category is None:
            raise RuleValidationError(f"{name} does not declare category")
        if cls.severity is None:
            raise RuleValidationError(f"{name} does not declare severity")

        if not isinstance(cls.category, RuleCategory):
            raise RuleValidationError(
                f"{name}.category must be a RuleCategory, got {cls.category!r}"
            )
        if not isinstance(cls.severity, Severity):
            raise RuleValidationError(f"{name}.severity must be a Severity, got {cls.severity!r}")

        # A slug is a directory name in §6's layout and is used in URLs and
        # filenames, so it is restricted to what is safe in both.
        if not cls.slug.replace("_", "").isalnum() or not cls.slug.islower():
            raise RuleValidationError(
                f"{name}.slug must be lowercase alphanumeric with underscores, got {cls.slug!r}"
            )

        if cls.timeout_seconds <= 0:
            raise RuleValidationError(f"{name}.timeout_seconds must be positive")

        # §8 requires an OWASP and a CWE mapping on every rule, and §12 requires
        # exactly one Knowledge Base entry. Enforced here rather than left to
        # review: a finding without an article is a finding a customer cannot
        # act on, and it reaches them looking exactly like one they can.
        if not cls.knowledge_base_id:
            raise RuleValidationError(
                f"{name} does not declare knowledge_base_id; SCANNER_CATALOG.md §12 "
                "requires every rule to map to exactly one Knowledge Base entry"
            )
        if not cls.cwe:
            raise RuleValidationError(f"{name} does not declare cwe (SCANNER_CATALOG.md §8)")

        # OWASP is required except for INFO rules. The Top 10 categorises
        # weaknesses, and an informational observation — "robots.txt is present"
        # — is not one. Forcing a mapping there would mean inventing a
        # classification, which is worse than recording none.
        if cls.severity is not Severity.INFO and not cls.owasp:
            raise RuleValidationError(f"{name} does not declare owasp (SCANNER_CATALOG.md §8)")

        if cls.cvss is not None and not 0.0 <= cls.cvss <= 10.0:
            raise RuleValidationError(f"{name}.cvss must be within 0.0 to 10.0, got {cls.cvss}")

    @classmethod
    def to_manifest(cls) -> dict[str, Any]:
        """This rule's metadata in the §7 manifest shape.

        Generated rather than hand-written — see the module docstring. Keeping
        the exact §7 field names means a manifest file written from this is the
        document the specification describes, not an approximation of it.
        """
        return {
            "id": cls.rule_id,
            "slug": cls.slug,
            "name": cls.rule_name,
            "category": cls.category.value if cls.category else None,
            "severity": cls.severity.value if cls.severity else None,
            "enabled": cls.enabled,
            "version": cls.version,
            # Beyond §7, which explicitly allows it: "Future fields can be
            # added without changing the engine." These are SCANNER_CATALOG.md
            # §8's remaining required fields.
            "status": cls.status.value,
            "priority": cls.priority,
            "knowledge_base_id": cls.knowledge_base_id,
            "owasp": list(cls.owasp),
            "cwe": list(cls.cwe),
            "cvss": cls.cvss,
            "author": cls.author,
        }

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.rule_id} v{self.version}>"


__all__ = [
    "DEFAULT_RULE_PRIORITY",
    "DEFAULT_RULE_TIMEOUT_SECONDS",
    "BaseRule",
]
