"""Every number the score depends on, in one place, versioned.

PURPOSE
    Hold the severity weights, category weights and priority factors, and bind a
    complete set of them to a version string a scan can cite forever.

RESPONSIBILITIES
    Configuration and validation. It computes nothing — `calculator.py` does the
    arithmetic and reads these.

ARCHITECTURE DECISIONS

    THE WHOLE CONFIGURATION IS VERSIONED AS ONE OBJECT, NOT FIELD BY FIELD.
    `scan_sessions.md` §8: "The scoring algorithm is versioned to ensure
    historical consistency", and `scans.md` §12.5 records `algorithm_version` "so
    a historical score remains interpretable after the algorithm changes".

    A version has to cover every input together. If severity weights were
    versioned but category weights were not, a scan stamped `1.0.0` could not be
    re-explained after someone adjusted a category — the number would be
    reproducible from the wrong inputs, which is worse than not reproducible,
    because it looks right.

    So `SCORING_VERSIONS` maps a version string to a frozen `ScoringConfig`, and
    `config_for()` is the only way to obtain one. Publishing a new version means
    adding an entry; it never means editing an existing one.

    CONFIGURABLE, BUT NOT BY A DEPLOYMENT AT RUNTIME.
    `01_PRD.md` §11 says "the scoring algorithm should remain configurable" and the
    Step 22 brief asks for configurable weights. Both are satisfied by a new
    VERSION, not by an environment variable.

    An env-var-tunable weight would mean two deployments produce different scores
    for the same findings, and a score stamped `1.0.0` would no longer identify what
    produced it — which defeats the versioning in the same breath as satisfying the
    configurability. Tests pass a config explicitly, which is what
    `test_weight_changes` exercises.

    TWO SEVERITY WEIGHT TABLES EXIST, AND THAT IS DELIBERATE.
    They answer different questions and the documents assign them different numbers:

      `SEVERITY_PENALTY`   how much a finding SUBTRACTS from a category score.
                           Step 22's brief: critical 100, high 40, medium 15,
                           low 5, info 0.

      `PRIORITY_SEVERITY`  how a finding RANKS for remediation.
                           `RISK_PRIORITIZATION.md` §5.2: critical 100, high 60,
                           medium 30, low 10, info 0.

    `RISK_PRIORITIZATION.md` §2 puts the score algorithm explicitly out of its own
    scope ("the security score algorithm — `../04_API/scans.md` §12.5"), so the two
    tables are not a contradiction to reconcile; they are two documented scales for
    two documented purposes.

    Keeping them separate matters in one direction especially: a priority list must
    order a High above three Mediums (60 > 30), while a score must let three Mediums
    cost more than one High (45 > 40). One table cannot do both.

FUTURE EXTENSIBILITY
    A `1.1.0` that adds diminishing returns, or reweights a category after the SSL
    pack ships, is a new `ScoringConfig` in `SCORING_VERSIONS`. Every scan already
    scored keeps citing `1.0.0` and keeps resolving to these numbers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from app.models.enums import Confidence, Exploitability, RuleCategory, Severity
from app.scanners.scoring.exceptions import InvalidWeightsError, UnknownScoreVersionError

#: The version stamped onto every score this release produces.
#:
#: `scan_sessions.score_algorithm_version` is `String(20)`, and this is the value
#: `ScanService` records at creation and the engine confirms at completion.
CURRENT_SCORE_VERSION = "1.0.0"

# ─────────────────────────────────────────────────────────────────────
# Severity — the score penalty
# ─────────────────────────────────────────────────────────────────────

#: How many points each open finding subtracts from its category's score.
#:
#: The Step 22 brief's table. NON-LINEAR AND SHARPLY SO, which is exactly what
#: `01_PRD.md` §11 requires: "Critical issues reduce the score more than medium or
#: low issues."
#:
#: ONE CRITICAL FINDING TAKES A CATEGORY TO ZERO, and that is the intended
#: reading rather than an artefact of the arithmetic. An exposed `.env` file is
#: not a category scoring 60 — there is nothing else about that category worth
#: reporting until the credentials are rotated.
#:
#: INFO WEIGHS ZERO. `SCANNER_CATALOG.md` §5 describes info as informational, and
#: `WP-001 WordPress Detected` requires no action. A rule that reports a fact must
#: not cost a customer a point, or the honest reporting of facts becomes a
#: liability and the next rule author reaches for Low instead.
SEVERITY_PENALTY: Mapping[Severity, int] = MappingProxyType(
    {
        Severity.CRITICAL: 100,
        Severity.HIGH: 40,
        Severity.MEDIUM: 15,
        Severity.LOW: 5,
        Severity.INFO: 0,
    }
)

# ─────────────────────────────────────────────────────────────────────
# Categories
# ─────────────────────────────────────────────────────────────────────

#: How much each category contributes to the overall score.
#:
#: THE SIX DOCUMENTED WEIGHTS ARE VERBATIM FROM `scans.md` §12.5, which is also
#: quoted in `CONTEXT_ENGINE.md` §5.3 and `AI_SUMMARIES.md` §5. They are not
#: renumbered, and that is possible only because of the renormalisation below.
#:
#: THREE CATEGORIES HAD NO DOCUMENTED WEIGHT — `dns`, `server_configuration` and
#: `security_best_practices`. §12.5's set covers six of the nine `RuleCategory`
#: values, and 25 of the 56 shipped rules are SRV and DNS: applied literally, a
#: quarter of the scanner would contribute nothing to the score. Confirmed with
#: the user and recorded in `ROADMAP.md`.
#:
#: THE RAW TOTAL IS 1.30, NOT 1.00, AND THAT IS FINE. `calculator.py` renormalises
#: over the categories a scan actually ASSESSED, so only the RATIOS matter. Forcing
#: the sum to 1.00 would have meant rescaling the six documented figures — changing
#: numbers three documents quote — to no arithmetic benefit.
CATEGORY_WEIGHTS: Mapping[RuleCategory, float] = MappingProxyType(
    {
        # ── Documented in `scans.md` §12.5, unchanged ──
        RuleCategory.HTTP_SECURITY_HEADERS: 0.25,
        RuleCategory.SSL_TLS: 0.25,
        RuleCategory.WORDPRESS: 0.20,
        RuleCategory.COOKIES: 0.15,
        RuleCategory.INFORMATION_DISCLOSURE: 0.10,
        RuleCategory.FILES_AND_DIRECTORIES: 0.05,
        # ── Added in Step 22 ──
        #
        # SERVER CONFIGURATION AT 0.15, the highest of the three. It is the
        # category that exposes the application directly: a directory index, a
        # default error page or a readable backup is reachable with one request,
        # and `RISK_PRIORITIZATION.md` §6.3 classes that shape of issue `trivial`.
        RuleCategory.SERVER_CONFIGURATION: 0.15,
        # DNS AT 0.10, below server configuration and equal to information
        # disclosure. The pack is mostly mail authentication and registry hygiene
        # — real, and rarely the path by which a site is compromised. §6.3 itself
        # classes `DNS-001` as `theoretical`.
        RuleCategory.DNS: 0.10,
        # SECURITY BEST PRACTICES AT 0.05, matching files and directories. It is a
        # hardening category: the absence of an improvement, not the presence of a
        # defect. Weighting it higher would let advisory findings outweigh
        # exposures.
        RuleCategory.SECURITY_BEST_PRACTICES: 0.05,
    }
)

# ─────────────────────────────────────────────────────────────────────
# Priority — `RISK_PRIORITIZATION.md` §5
# ─────────────────────────────────────────────────────────────────────

#: §5.2's severity weight for REMEDIATION PRIORITY. See ARCHITECTURE DECISIONS
#: for why this differs from `SEVERITY_PENALTY`.
#:
#: §5.2: "Non-linear, and deliberately so. A critical finding is not three times a
#: medium one in practical terms — it is the thing that must be fixed today while
#: the medium one can wait for the next maintenance window."
PRIORITY_SEVERITY: Mapping[Severity, int] = MappingProxyType(
    {
        Severity.CRITICAL: 100,
        Severity.HIGH: 60,
        Severity.MEDIUM: 30,
        Severity.LOW: 10,
        Severity.INFO: 0,
    }
)

#: §5.3. "A low-confidence critical finding still outranks a high-confidence
#: medium one — 100 × 0.65 = 65 against 30 × 1.00 = 30 — which is correct."
CONFIDENCE_FACTOR: Mapping[Confidence, float] = MappingProxyType(
    {
        Confidence.HIGH: 1.00,
        Confidence.MEDIUM: 0.85,
        Confidence.LOW: 0.65,
    }
)

#: §5.4. Rule metadata, read from the registry — see `Exploitability`.
EXPLOITABILITY_FACTOR: Mapping[Exploitability, float] = MappingProxyType(
    {
        Exploitability.TRIVIAL: 1.30,
        Exploitability.LOW_EFFORT: 1.15,
        Exploitability.CONDITIONAL: 1.00,
        Exploitability.THEORETICAL: 0.80,
    }
)

#: §5.5's recurrence factors, keyed by what the finding's history shows.
#:
#: "A finding open across four scans has been reported four times and not
#: addressed. Raising its priority surfaces it rather than letting it sit
#: permanently mid-list."
#:
#: Reappearance carries the highest factor because "a regression means a fix was
#: undone — usually a deployment or process problem — and that deserves attention
#: beyond the finding itself."
RECURRENCE_FIRST = 1.00
RECURRENCE_TWO_TO_THREE = 1.10
RECURRENCE_FOUR_PLUS = 1.20
RECURRENCE_REAPPEARED = 1.25

#: §5.6's effort bonus, in descending order of generosity. The FIRST matching row
#: applies.
#:
#: "An additive bonus rather than a multiplier, capped small... It is additive and
#: small so it can never promote a low finding above a high one. A five-minute low
#: finding scores 10 + 8 = 18 against a high finding's 60. Effort adjusts order
#: within a severity band; it does not reorder bands."
EFFORT_BONUSES: tuple[tuple[str, int, int], ...] = (
    ("easy", 10, 8),
    ("easy", 30, 5),
    ("medium", 30, 3),
)


def effort_bonus(difficulty: str | None, minutes: int | None) -> int:
    """§5.6's bonus for a quick win. Zero when either input is unknown.

    ZERO RATHER THAN A GUESS. An article with no recorded fix time is not a
    difficult fix — it is an unmeasured one, and awarding a bonus for an
    unmeasured fix would rank undocumented findings above documented quick wins.
    """
    if difficulty is None or minutes is None:
        return 0
    normalised = difficulty.strip().lower()
    for level, ceiling, bonus in EFFORT_BONUSES:
        if normalised == level and minutes <= ceiling:
            return bonus
    return 0


def recurrence_factor(*, occurrence_count: int, reappeared: bool) -> float:
    """§5.5's factor from a finding's derived history.

    REAPPEARANCE WINS OVER PERSISTENCE, checked first. A finding that was resolved
    and came back is a regression whatever its occurrence count, and §5.5 gives it
    the highest factor for a reason the count cannot express.
    """
    if reappeared:
        return RECURRENCE_REAPPEARED
    if occurrence_count >= 4:
        return RECURRENCE_FOUR_PLUS
    if occurrence_count >= 2:
        return RECURRENCE_TWO_TO_THREE
    return RECURRENCE_FIRST


# ─────────────────────────────────────────────────────────────────────
# The versioned configuration
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ScoringConfig:
    """One complete, immutable scoring configuration, identified by `version`.

    FROZEN AND VALIDATED AT CONSTRUCTION. A config is shared across every scan in
    a worker; a mutable one is a single stray assignment away from scoring one
    customer's site with another's weights.
    """

    version: str
    severity_penalty: Mapping[Severity, int] = field(default=SEVERITY_PENALTY)
    category_weights: Mapping[RuleCategory, float] = field(default=CATEGORY_WEIGHTS)
    priority_severity: Mapping[Severity, int] = field(default=PRIORITY_SEVERITY)
    confidence_factor: Mapping[Confidence, float] = field(default=CONFIDENCE_FACTOR)
    exploitability_factor: Mapping[Exploitability, float] = field(
        default=EXPLOITABILITY_FACTOR
    )

    #: Whether a finding the customer disputed still costs them points.
    #:
    #: FALSE, following `findings.md` §9.5: a false positive is "excluded from
    #: score". The Step 22 brief calls this "Ignored → optional configuration" and
    #: "Risk Accepted → visible but configurable", and both are the same lifecycle
    #: state with different §9.3 reason codes — so one flag governs both, and it is
    #: part of the VERSIONED config rather than a runtime switch.
    count_false_positives: bool = False

    #: Whether a resolved finding still costs points. FALSE — the Step 22 brief:
    #: "Resolved findings → no penalty". A fixed issue that still lowered the score
    #: would make the remediation loop pointless.
    count_resolved: bool = False

    def __post_init__(self) -> None:
        for severity in Severity:
            if severity not in self.severity_penalty:
                raise InvalidWeightsError(
                    f"severity_penalty is missing {severity.value!r}. Every severity must "
                    "have a weight, or a future member would silently score zero."
                )
            if self.severity_penalty[severity] < 0:
                raise InvalidWeightsError(
                    f"severity_penalty[{severity.value!r}] is negative, which would make a "
                    "finding IMPROVE a score."
                )
        if not self.category_weights:
            raise InvalidWeightsError("category_weights is empty; nothing could be scored.")
        for category, weight in self.category_weights.items():
            if weight < 0:
                raise InvalidWeightsError(
                    f"category_weights[{category.value!r}] is negative."
                )
        if sum(self.category_weights.values()) <= 0:
            raise InvalidWeightsError(
                "category_weights sum to zero, so no category could contribute."
            )

    def penalty_for(self, severity: Severity) -> int:
        return self.severity_penalty[severity]

    def weight_for(self, category: RuleCategory) -> float:
        """The category's weight. An unlisted category weighs zero.

        Zero rather than raising: a `RuleCategory` added in a later release must not
        make every scan fail before someone assigns it a weight. It contributes
        nothing until it is weighted, and `test_every_category_has_a_weight` fails
        in CI so nobody discovers it from a customer's score.
        """
        return self.category_weights.get(category, 0.0)


#: Version 1.0.0 — the first published algorithm.
SCORING_V1 = ScoringConfig(version=CURRENT_SCORE_VERSION)

#: Every algorithm a stored score may cite. APPEND ONLY.
#:
#: An entry is never edited. `finding_instances.md` §11 requires historical reports
#: to "display the stored snapshot rather than recalculating risk using newer
#: rules", and editing `1.0.0` would silently restate every score ever produced
#: under it.
SCORING_VERSIONS: Mapping[str, ScoringConfig] = MappingProxyType(
    {CURRENT_SCORE_VERSION: SCORING_V1}
)


def config_for(version: str | None = None) -> ScoringConfig:
    """The configuration a version identifies. Defaults to the current one.

    Raises `UnknownScoreVersionError` for a version that is not registered —
    never falls back. See `exceptions.py` for why that refusal is the point.
    """
    if version is None:
        return SCORING_V1
    try:
        return SCORING_VERSIONS[version]
    except KeyError as exc:
        raise UnknownScoreVersionError(version, tuple(SCORING_VERSIONS)) from exc


__all__ = [
    "CATEGORY_WEIGHTS",
    "CONFIDENCE_FACTOR",
    "CURRENT_SCORE_VERSION",
    "EFFORT_BONUSES",
    "EXPLOITABILITY_FACTOR",
    "PRIORITY_SEVERITY",
    "RECURRENCE_FIRST",
    "RECURRENCE_FOUR_PLUS",
    "RECURRENCE_REAPPEARED",
    "RECURRENCE_TWO_TO_THREE",
    "SCORING_V1",
    "SCORING_VERSIONS",
    "SEVERITY_PENALTY",
    "ScoringConfig",
    "config_for",
    "effort_bonus",
    "recurrence_factor",
]
