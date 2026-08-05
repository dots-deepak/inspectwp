"""Security Score Engine — Step 22.

WHAT IS TESTED HERE
    The Step 22 brief names seven areas: empty findings, critical findings, resolved
    findings, duplicates, trend calculation, category scores and weight changes. Each
    has a class below, plus score versioning (the brief's bonus), the determinism the
    brief requires, and the three API endpoints.

TWO TESTS CARRY MORE WEIGHT THAN THE REST

    `test_matches_the_documented_worked_example` reproduces all six rows AND the
    resulting order of `RISK_PRIORITIZATION.md` §5.7. A priority formula that agrees
    with its own specification's worked example is verified against something written
    before the code, which no fixture of mine can claim.

    `test_an_unassessed_category_does_not_inflate_the_score` is the one that would
    catch the most damaging possible defect: four of nine categories have no rules
    yet, and scoring them 100 for having no findings would hand every site 65% of a
    perfect score for nothing.

MOST OF THIS FILE NEEDS NO DATABASE. The arithmetic is pure by construction — no
clock, no randomness, no I/O — which is what makes the brief's determinism
requirement checkable rather than asserted.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any
from uuid import UUID

import pytest

from app.models.enums import (
    Confidence,
    Exploitability,
    FindingStatus,
    ProjectStatus,
    RiskLevel,
    RuleCategory,
    ScanStatus,
    ScanType,
    Severity,
    TriggerSource,
    VerificationStatus,
    WebsiteStatus,
)
from app.scanners.scoring.calculator import (
    PriorityInput,
    build_breakdown,
    priority_score,
    rank,
    round_half_up,
    score_category,
)
from app.scanners.scoring.categories import CategoryAssessment, assess
from app.scanners.scoring.exceptions import InvalidWeightsError, UnknownScoreVersionError
from app.scanners.scoring.grading import (
    GRADE_BANDS,
    GRADE_SCALE,
    band_label,
    grade_for,
    risk_level_for,
)
from app.scanners.scoring.history import ScoreHistory, ScorePoint
from app.scanners.scoring.trend import STABLE_BAND, ScoreTrend, TrendDirection
from app.scanners.scoring.weights import (
    CATEGORY_WEIGHTS,
    CURRENT_SCORE_VERSION,
    SCORING_V1,
    SCORING_VERSIONS,
    SEVERITY_PENALTY,
    ScoringConfig,
    config_for,
    effort_bonus,
    recurrence_factor,
)

#: No `pytestmark` — `pyproject.toml` sets `asyncio_mode = "auto"`, and marking the
#: module would also mark the synchronous unit tests.
GOOD_PASSWORD = "correct-horse-battery-staple-7"


class _Finding:
    """The seven fields scoring reads off a finding.

    A STUB RATHER THAN AN ORM ROW, and deliberately: scoring is duck-typed on these
    fields so its arithmetic can be tested without a database. If a future change
    reached for an eighth attribute, these tests would fail with `AttributeError`
    rather than silently working against a full row.
    """

    def __init__(
        self,
        *,
        rule_id: str = "HDR-001",
        severity: Severity = Severity.HIGH,
        category: RuleCategory = RuleCategory.HTTP_SECURITY_HEADERS,
        status: FindingStatus = FindingStatus.DETECTED,
        confidence: Confidence = Confidence.HIGH,
        cvss_score: float | None = 5.3,
        affected_url: str | None = "https://example.com/",
        evidence: dict[str, Any] | None = None,
        finding_id: UUID | None = None,
        website_id: UUID | None = None,
    ) -> None:
        self.rule_id = rule_id
        self.severity = severity
        self.category = category
        self.status = status
        self.confidence = confidence
        self.cvss_score = cvss_score
        self.affected_url = affected_url
        self.evidence = evidence if evidence is not None else {"detail_code": "header_absent"}
        self.id = finding_id or uuid.uuid4()
        self.website_id = website_id or uuid.uuid4()
        self.knowledge_base_id = uuid.uuid4()
        self.detected_at = datetime(2026, 8, 1, tzinfo=UTC)
        self.evidence_summary = f"{rule_id} summary"


def _assessment(
    category: RuleCategory = RuleCategory.HTTP_SECURITY_HEADERS,
    *,
    severities: list[Severity] | None = None,
    assessed: bool = True,
) -> CategoryAssessment:
    return CategoryAssessment(
        category=category,
        assessed=assessed,
        rules_executed=1 if assessed else 0,
        findings=[_Finding(severity=severity, category=category) for severity in severities or []],
    )


# ── Determinism and the AI prohibition ────────────────────────────────


class TestDeterminism:
    def test_no_ai_in_the_scoring_package(self) -> None:
        """The Step 22 brief forbids AI twice. Asserted against the SOURCE.

        The same enforcement the rule packs use for the HTTP client: a review can be
        skipped, an import cannot hide from `ast.unparse`.
        """
        from pathlib import Path

        from tests.helpers import executable_source

        forbidden = ("openai", "anthropic", "ollama", "app.ai", "llm", "prompt")
        for path in Path("app/scanners/scoring").glob("*.py"):
            source = executable_source(path)
            for token in forbidden:
                assert token not in source, f"{path.name} references {token!r}"

    def test_nothing_in_the_package_reads_the_clock(self) -> None:
        """`now` is a parameter everywhere, so the same inputs give the same output.

        `datetime.now()` in the scoring path would make a trend depend on when it was
        asked for — and a report regenerated next month would differ from the one the
        customer read, which `reports.md` §10.4 forbids.
        """
        from pathlib import Path

        from tests.helpers import executable_source

        for path in Path("app/scanners/scoring").glob("*.py"):
            source = executable_source(path)
            assert "datetime.now" not in source, f"{path.name} reads the clock"
            assert "random" not in source, f"{path.name} uses randomness"

    def test_the_same_findings_always_score_the_same(self) -> None:
        findings = [Severity.HIGH, Severity.MEDIUM, Severity.LOW]
        results = {
            build_breakdown(
                {RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=findings)},
                SCORING_V1,
            ).overall
            for _ in range(20)
        }
        assert len(results) == 1

    def test_rounding_is_half_up_not_bankers(self) -> None:
        """Python's `round()` is half-to-EVEN, which is asymmetric at a band boundary."""
        assert round_half_up(84.5) == 85
        assert round_half_up(85.5) == 86
        assert round(84.5) == 84, "the stdlib behaviour this avoids"


# ── Empty findings ────────────────────────────────────────────────────


class TestEmptyFindings:
    def test_an_assessed_category_with_no_findings_scores_100(self) -> None:
        """Every rule ran and passed. That is a genuine 100."""
        assert score_category(_assessment(severities=[]), SCORING_V1) == 100

    def test_a_clean_scan_scores_100_and_grades_a_plus(self) -> None:
        breakdown = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[]),
                RuleCategory.DNS: _assessment(RuleCategory.DNS, severities=[]),
            },
            SCORING_V1,
        )
        assert breakdown.overall == 100
        assert grade_for(breakdown.overall) == "A+"

    def test_a_clean_scan_is_passed_not_excellent(self) -> None:
        """`RiskLevel.PASSED` — "a check that found nothing wrong is a RESULT"."""
        assert risk_level_for(100, findings_count=0) is RiskLevel.PASSED
        assert risk_level_for(100, findings_count=1) is RiskLevel.EXCELLENT

    def test_a_scan_that_assessed_nothing_scores_none_not_zero(self) -> None:
        """`websites.md` §11.4 — 0 means catastrophic, null means never measured."""
        breakdown = build_breakdown(
            {RuleCategory.SSL_TLS: _assessment(RuleCategory.SSL_TLS, assessed=False)},
            SCORING_V1,
        )
        assert breakdown.overall is None
        assert breakdown.assessed_weight == 0

    def test_no_assessments_at_all_scores_none(self) -> None:
        assert build_breakdown({}, SCORING_V1).overall is None


# ── Critical findings ─────────────────────────────────────────────────


class TestCriticalFindings:
    def test_one_critical_takes_a_category_to_zero(self) -> None:
        assert score_category(_assessment(severities=[Severity.CRITICAL]), SCORING_V1) == 0

    def test_a_category_never_scores_below_zero(self) -> None:
        assert (
            score_category(
                _assessment(severities=[Severity.CRITICAL] * 5), SCORING_V1
            )
            == 0
        )

    @pytest.mark.parametrize(
        ("severities", "expected"),
        [
            ([Severity.HIGH], 60),
            ([Severity.HIGH, Severity.HIGH], 20),
            ([Severity.HIGH] * 3, 0),
            ([Severity.MEDIUM], 85),
            ([Severity.MEDIUM] * 3, 55),
            ([Severity.LOW], 95),
            ([Severity.LOW] * 4, 80),
            ([Severity.INFO] * 10, 100),
        ],
    )
    def test_penalties_match_the_brief(self, severities, expected) -> None:
        assert score_category(_assessment(severities=severities), SCORING_V1) == expected

    def test_info_findings_never_cost_a_point(self) -> None:
        """A rule reporting a fact must not be a liability to its author."""
        assert SEVERITY_PENALTY[Severity.INFO] == 0
        assert score_category(_assessment(severities=[Severity.INFO] * 20), SCORING_V1) == 100

    def test_critical_costs_more_than_medium_or_low(self) -> None:
        """`01_PRD.md` §11's only quantitative requirement."""
        assert (
            SEVERITY_PENALTY[Severity.CRITICAL]
            > SEVERITY_PENALTY[Severity.HIGH]
            > SEVERITY_PENALTY[Severity.MEDIUM]
            > SEVERITY_PENALTY[Severity.LOW]
            >= SEVERITY_PENALTY[Severity.INFO]
        )

    def test_a_critical_finding_drags_the_overall_score_down(self) -> None:
        clean = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[]),
                RuleCategory.FILES_AND_DIRECTORIES: _assessment(
                    RuleCategory.FILES_AND_DIRECTORIES, severities=[]
                ),
            },
            SCORING_V1,
        )
        exposed = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[]),
                RuleCategory.FILES_AND_DIRECTORIES: _assessment(
                    RuleCategory.FILES_AND_DIRECTORIES, severities=[Severity.CRITICAL]
                ),
            },
            SCORING_V1,
        )
        assert clean.overall == 100
        assert exposed.overall is not None
        assert exposed.overall < clean.overall


# ── Category scores ───────────────────────────────────────────────────


class TestCategoryScores:
    def test_every_rule_category_has_a_weight(self) -> None:
        """A new `RuleCategory` must not silently contribute nothing."""
        missing = [item.value for item in RuleCategory if item not in CATEGORY_WEIGHTS]
        assert not missing, f"unweighted categories: {missing}"

    def test_the_six_documented_weights_are_verbatim(self) -> None:
        """`scans.md` §12.5, also quoted in `CONTEXT_ENGINE.md` and `AI_SUMMARIES.md`."""
        assert CATEGORY_WEIGHTS[RuleCategory.HTTP_SECURITY_HEADERS] == 0.25
        assert CATEGORY_WEIGHTS[RuleCategory.SSL_TLS] == 0.25
        assert CATEGORY_WEIGHTS[RuleCategory.WORDPRESS] == 0.20
        assert CATEGORY_WEIGHTS[RuleCategory.COOKIES] == 0.15
        assert CATEGORY_WEIGHTS[RuleCategory.INFORMATION_DISCLOSURE] == 0.10
        assert CATEGORY_WEIGHTS[RuleCategory.FILES_AND_DIRECTORIES] == 0.05

    def test_an_unassessed_category_does_not_inflate_the_score(self) -> None:
        """THE MOST IMPORTANT TEST IN THIS FILE.

        Four of nine categories have no rules. If an unassessed category scored 100
        for having no findings, a site InspectWP has never checked for a single TLS
        weakness would be handed a quarter of its score for transport security.
        """
        headers_only = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(
                    severities=[Severity.HIGH, Severity.HIGH]
                ),
                RuleCategory.SSL_TLS: _assessment(RuleCategory.SSL_TLS, assessed=False),
                RuleCategory.WORDPRESS: _assessment(RuleCategory.WORDPRESS, assessed=False),
                RuleCategory.COOKIES: _assessment(RuleCategory.COOKIES, assessed=False),
            },
            SCORING_V1,
        )
        # Headers alone, scoring 20 — not 20 diluted by three unearned 100s.
        assert headers_only.overall == 20

    def test_weights_are_renormalised_over_assessed_categories(self) -> None:
        breakdown = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[Severity.HIGH]),
                RuleCategory.DNS: _assessment(RuleCategory.DNS, severities=[]),
            },
            SCORING_V1,
        )
        assert breakdown.assessed_weight == pytest.approx(0.35)
        shares = {row.category: row.effective_weight for row in breakdown.categories}
        assert shares[RuleCategory.HTTP_SECURITY_HEADERS] == pytest.approx(0.25 / 0.35, abs=1e-4)
        assert shares[RuleCategory.DNS] == pytest.approx(0.10 / 0.35, abs=1e-4)
        # 60 × (0.25/0.35) + 100 × (0.10/0.35) = 71.43 -> 71
        assert breakdown.overall == 71

    def test_effective_weights_sum_to_one_over_assessed_categories(self) -> None:
        breakdown = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[]),
                RuleCategory.DNS: _assessment(RuleCategory.DNS, severities=[]),
                RuleCategory.SERVER_CONFIGURATION: _assessment(
                    RuleCategory.SERVER_CONFIGURATION, severities=[]
                ),
                RuleCategory.SSL_TLS: _assessment(RuleCategory.SSL_TLS, assessed=False),
            },
            SCORING_V1,
        )
        total = sum(row.effective_weight for row in breakdown.categories)
        assert total == pytest.approx(1.0, abs=1e-3)

    def test_an_unassessed_category_is_reported_not_omitted(self) -> None:
        """A category that silently vanished reads as a category with nothing wrong."""
        breakdown = build_breakdown(
            {
                RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[]),
                RuleCategory.SSL_TLS: _assessment(RuleCategory.SSL_TLS, assessed=False),
            },
            SCORING_V1,
        )
        ssl = next(row for row in breakdown.categories if row.category is RuleCategory.SSL_TLS)
        assert ssl.assessed is False
        assert ssl.effective_weight == 0.0

    def test_categories_are_grouped_by_the_findings_own_category(self) -> None:
        """Not by rule id prefix — `FIL-` and `INF-` share a package, not a category."""
        findings = [
            _Finding(rule_id="INF-001", category=RuleCategory.INFORMATION_DISCLOSURE),
            _Finding(rule_id="FIL-006", category=RuleCategory.FILES_AND_DIRECTORIES),
        ]
        grouped = assess(findings)
        assert grouped[RuleCategory.INFORMATION_DISCLOSURE].finding_count == 1
        assert grouped[RuleCategory.FILES_AND_DIRECTORIES].finding_count == 1

    def test_worst_severity_is_reported_per_category(self) -> None:
        assessment = _assessment(
            severities=[Severity.LOW, Severity.CRITICAL, Severity.MEDIUM]
        )
        assert assessment.worst_severity() is Severity.CRITICAL

    def test_a_category_with_only_skips_is_not_assessed(self) -> None:
        grouped = assess(
            [],
            executed_by_category={},
            skipped_by_category={RuleCategory.DNS: 12},
        )
        assert grouped[RuleCategory.DNS].assessed is False
        assert grouped[RuleCategory.DNS].rules_skipped == 12


# ── Grading ───────────────────────────────────────────────────────────


class TestGrading:
    def test_the_briefs_bands_are_used(self) -> None:
        expected = {
            100: "A+", 95: "A+", 94: "A", 90: "A",
            89: "B+", 85: "B+", 84: "B", 80: "B",
            79: "C+", 70: "C+", 69: "C", 60: "C",
            59: "D", 40: "D", 39: "F", 0: "F",
        }
        assert {score: grade_for(score) for score in expected} == expected

    def test_every_score_grades(self) -> None:
        """An off-by-one in a boundary produces a gap for exactly one score."""
        assert all(grade_for(score) for score in range(101))

    def test_the_bands_are_contiguous_and_gapless(self) -> None:
        rows = sorted(GRADE_SCALE, key=lambda row: int(row["min"]))
        assert int(rows[0]["min"]) == 0
        assert int(rows[-1]["max"]) == 100
        for lower, upper in pairwise(rows):
            assert int(upper["min"]) == int(lower["max"]) + 1

    def test_the_scale_matches_the_bands(self) -> None:
        """The printed scale and the computed grade must not diverge."""
        for row in GRADE_SCALE:
            assert grade_for(int(row["min"])) == row["grade"]
            assert grade_for(int(row["max"])) == row["grade"]

    def test_bands_are_declared_highest_first(self) -> None:
        minimums = [minimum for minimum, _grade in GRADE_BANDS]
        assert minimums == sorted(minimums, reverse=True)

    def test_a_grade_carries_a_label(self) -> None:
        assert band_label("B") == "Good"
        assert band_label("F") == "High risk"
        assert band_label("Z") is None

    def test_risk_level_never_reports_a_finding_bearing_scan_as_passed(self) -> None:
        for score in range(101):
            assert risk_level_for(score, findings_count=1) is not RiskLevel.PASSED

    def test_risk_bands_follow_the_documented_examples(self) -> None:
        """`scan_sessions.md` §8: 95 Excellent, 82 Good, 61 Needs Improvement, 34 High Risk."""
        assert risk_level_for(95, findings_count=1) is RiskLevel.EXCELLENT
        assert risk_level_for(82, findings_count=1) is RiskLevel.GOOD
        assert risk_level_for(61, findings_count=1) is RiskLevel.NEEDS_IMPROVEMENT
        assert risk_level_for(34, findings_count=1) is RiskLevel.HIGH_RISK


# ── Duplicates ────────────────────────────────────────────────────────


class TestDuplicates:
    def test_a_duplicate_fingerprint_is_counted_once(self) -> None:
        """The brief: "Duplicate findings → never double count"."""
        from app.scanners.scoring.engine import _dedupe

        website = uuid.uuid4()
        evidence = {
            "detail_code": "header_absent",
            "items": [{"subject": "HSTS", "location": "https://example.com/"}],
        }
        one = _Finding(website_id=website, evidence=evidence)
        two = _Finding(website_id=website, evidence=dict(evidence))
        unique, duplicates = _dedupe([one, two])
        assert len(unique) == 1
        assert duplicates == 1

    def test_two_genuinely_different_findings_both_count(self) -> None:
        from app.scanners.scoring.engine import _dedupe

        website = uuid.uuid4()
        unique, duplicates = _dedupe(
            [
                _Finding(website_id=website, affected_url="https://example.com/a"),
                _Finding(website_id=website, affected_url="https://example.com/b"),
            ]
        )
        assert len(unique) == 2
        assert duplicates == 0

    def test_a_finding_whose_fingerprint_cannot_be_computed_is_kept(self) -> None:
        """Dropping it would silently lower the customer's penalty."""
        from app.scanners.scoring.engine import _dedupe

        class _Bare:
            severity = Severity.HIGH

        unique, duplicates = _dedupe([_Bare(), _Bare()])
        assert len(unique) == 2
        assert duplicates == 0


# ── Resolved and disputed findings ────────────────────────────────────


class TestStatusFiltering:
    def _engine(self, config: ScoringConfig | None = None):
        from app.scanners.scoring.engine import ScoreEngine

        return ScoreEngine(session=None, config=config or SCORING_V1)

    def test_a_resolved_finding_carries_no_penalty(self) -> None:
        """The brief: "Resolved findings → no penalty"."""
        scored, excluded = self._engine()._filter_by_status(
            [
                _Finding(status=FindingStatus.RESOLVED),
                _Finding(status=FindingStatus.DETECTED),
            ]
        )
        assert len(scored) == 1
        assert len(excluded) == 1

    def test_a_closed_finding_carries_no_penalty(self) -> None:
        scored, excluded = self._engine()._filter_by_status(
            [_Finding(status=FindingStatus.CLOSED)]
        )
        assert scored == []
        assert len(excluded) == 1

    def test_a_false_positive_is_excluded(self) -> None:
        """`findings.md` §9.5 — excluded from score."""
        scored, excluded = self._engine()._filter_by_status(
            [_Finding(status=FindingStatus.FALSE_POSITIVE)]
        )
        assert scored == []
        assert len(excluded) == 1

    @pytest.mark.parametrize(
        "status",
        [
            FindingStatus.DETECTED,
            FindingStatus.ACKNOWLEDGED,
            FindingStatus.IN_PROGRESS,
            FindingStatus.VERIFICATION,
        ],
    )
    def test_every_open_status_still_counts(self, status) -> None:
        """Acknowledging an issue does not fix it."""
        scored, excluded = self._engine()._filter_by_status([_Finding(status=status)])
        assert len(scored) == 1
        assert excluded == []

    def test_counting_false_positives_is_configurable(self) -> None:
        """The brief: "Ignored findings → optional configuration"."""
        config = ScoringConfig(version="test", count_false_positives=True)
        scored, excluded = self._engine(config)._filter_by_status(
            [_Finding(status=FindingStatus.FALSE_POSITIVE)]
        )
        assert len(scored) == 1
        assert excluded == []

    def test_counting_resolved_is_configurable(self) -> None:
        config = ScoringConfig(version="test", count_resolved=True)
        scored, _excluded = self._engine(config)._filter_by_status(
            [_Finding(status=FindingStatus.RESOLVED)]
        )
        assert len(scored) == 1


# ── Weight changes ────────────────────────────────────────────────────


class TestWeightChanges:
    def test_a_different_severity_table_changes_the_score(self) -> None:
        gentle = ScoringConfig(
            version="gentle",
            severity_penalty={
                Severity.CRITICAL: 50,
                Severity.HIGH: 20,
                Severity.MEDIUM: 5,
                Severity.LOW: 1,
                Severity.INFO: 0,
            },
        )
        assessment = {RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[Severity.HIGH])}
        assert build_breakdown(assessment, SCORING_V1).overall == 60
        assert build_breakdown(assessment, gentle).overall == 80

    def test_a_different_category_weighting_changes_the_score(self) -> None:
        flipped = ScoringConfig(
            version="flipped",
            category_weights={
                RuleCategory.HTTP_SECURITY_HEADERS: 0.10,
                RuleCategory.DNS: 0.90,
            },
        )
        assessments = {
            RuleCategory.HTTP_SECURITY_HEADERS: _assessment(severities=[Severity.CRITICAL]),
            RuleCategory.DNS: _assessment(RuleCategory.DNS, severities=[]),
        }
        assert build_breakdown(assessments, SCORING_V1).overall == 29
        assert build_breakdown(assessments, flipped).overall == 90

    def test_a_severity_missing_from_the_table_is_refused(self) -> None:
        with pytest.raises(InvalidWeightsError, match="missing"):
            ScoringConfig(version="broken", severity_penalty={Severity.CRITICAL: 100})

    def test_a_negative_penalty_is_refused(self) -> None:
        """A negative weight would make a finding IMPROVE a score."""
        with pytest.raises(InvalidWeightsError, match="negative"):
            ScoringConfig(
                version="broken",
                severity_penalty={
                    Severity.CRITICAL: -1,
                    Severity.HIGH: 40,
                    Severity.MEDIUM: 15,
                    Severity.LOW: 5,
                    Severity.INFO: 0,
                },
            )

    def test_empty_category_weights_are_refused(self) -> None:
        with pytest.raises(InvalidWeightsError, match="empty"):
            ScoringConfig(version="broken", category_weights={})

    def test_all_zero_category_weights_are_refused(self) -> None:
        with pytest.raises(InvalidWeightsError, match="sum to zero"):
            ScoringConfig(
                version="broken", category_weights={RuleCategory.DNS: 0.0}
            )


# ── Score versioning (the brief's bonus) ──────────────────────────────


class TestScoreVersioning:
    def test_the_current_version_is_registered(self) -> None:
        assert CURRENT_SCORE_VERSION == "1.0.0"
        assert config_for(CURRENT_SCORE_VERSION) is SCORING_V1
        assert config_for(None) is SCORING_V1

    def test_an_unknown_version_is_refused_never_silently_upgraded(self) -> None:
        """A historical score must be explained by the algorithm that produced it."""
        with pytest.raises(UnknownScoreVersionError) as caught:
            config_for("9.9.9")
        assert "1.0.0" in str(caught.value)

    def test_a_registered_version_reproduces_its_own_numbers(self) -> None:
        assessment = {
            RuleCategory.HTTP_SECURITY_HEADERS: _assessment(
                severities=[Severity.HIGH, Severity.MEDIUM]
            )
        }
        first = build_breakdown(assessment, config_for("1.0.0")).overall
        second = build_breakdown(assessment, config_for("1.0.0")).overall
        assert first == second == 45

    def test_the_version_fits_the_column(self) -> None:
        """`scan_sessions.score_algorithm_version` is `String(20)`."""
        assert all(len(version) <= 20 for version in SCORING_VERSIONS)

    def test_a_config_is_frozen(self) -> None:
        """A config is shared across every scan in a worker."""
        with pytest.raises(Exception):  # noqa: B017 - dataclasses raise FrozenInstanceError
            SCORING_V1.version = "2.0.0"  # type: ignore[misc]


# ── Priority and recommendations ──────────────────────────────────────


class TestPriorityRanking:
    def test_matches_the_documented_worked_example(self) -> None:
        """`RISK_PRIORITIZATION.md` §5.7, all six rows AND the resulting order.

        THE STRONGEST TEST IN THIS FILE, because the expected values were written
        before the code and by someone else.
        """
        rows = [
            ("env file", Severity.CRITICAL, Confidence.HIGH, Exploitability.TRIVIAL, 1, None, None, 130.0),
            ("CSP", Severity.HIGH, Confidence.HIGH, Exploitability.CONDITIONAL, 4, None, None, 72.0),
            ("TRACE", Severity.HIGH, Confidence.HIGH, Exploitability.LOW_EFFORT, 1, "easy", 30, 74.0),
            ("HSTS", Severity.HIGH, Confidence.HIGH, Exploitability.CONDITIONAL, 1, "easy", 10, 68.0),
            ("SameSite", Severity.MEDIUM, Confidence.HIGH, Exploitability.CONDITIONAL, 2, "easy", 10, 41.0),
            ("banner", Severity.LOW, Confidence.MEDIUM, Exploitability.THEORETICAL, 1, "easy", 10, 14.8),
        ]
        items = [
            PriorityInput(
                rule_id=name,
                severity=severity,
                confidence=confidence,
                exploitability=exploitability,
                occurrence_count=occurrences,
                fix_difficulty=difficulty,
                fix_minutes=minutes,
            )
            for name, severity, confidence, exploitability, occurrences, difficulty, minutes, _ in rows
        ]
        expected = {name: score for name, *_rest, score in rows}

        for item in items:
            assert priority_score(item, SCORING_V1).score == expected[item.rule_id]

        assert [item.rule_id for item in rank(items, SCORING_V1)] == [
            "env file",
            "TRACE",
            "CSP",
            "HSTS",
            "SameSite",
            "banner",
        ]

    def test_a_low_confidence_critical_outranks_a_certain_medium(self) -> None:
        """§5.3 — "100 × 0.65 = 65 against 30 × 1.00 = 30 — which is correct"."""
        critical = priority_score(
            PriorityInput(
                rule_id="A",
                severity=Severity.CRITICAL,
                confidence=Confidence.LOW,
                exploitability=Exploitability.CONDITIONAL,
            ),
            SCORING_V1,
        )
        medium = priority_score(
            PriorityInput(
                rule_id="B",
                severity=Severity.MEDIUM,
                confidence=Confidence.HIGH,
                exploitability=Exploitability.CONDITIONAL,
            ),
            SCORING_V1,
        )
        assert critical.score == 65.0
        assert medium.score == 30.0

    def test_the_effort_bonus_never_reorders_severity_bands(self) -> None:
        """§5.6 — "A five-minute low finding scores 10 + 8 = 18 against a high's 60"."""
        quick_low = priority_score(
            PriorityInput(
                rule_id="low",
                severity=Severity.LOW,
                confidence=Confidence.HIGH,
                exploitability=Exploitability.CONDITIONAL,
                fix_difficulty="easy",
                fix_minutes=5,
            ),
            SCORING_V1,
        )
        slow_high = priority_score(
            PriorityInput(
                rule_id="high",
                severity=Severity.HIGH,
                confidence=Confidence.HIGH,
                exploitability=Exploitability.CONDITIONAL,
            ),
            SCORING_V1,
        )
        assert quick_low.score == 18.0
        assert slow_high.score == 60.0

    @pytest.mark.parametrize(
        ("difficulty", "minutes", "bonus"),
        [
            ("easy", 10, 8),
            ("easy", 30, 5),
            ("medium", 30, 3),
            ("hard", 10, 0),
            ("easy", 120, 0),
            (None, 10, 0),
            ("easy", None, 0),
        ],
    )
    def test_the_effort_bonus_table(self, difficulty, minutes, bonus) -> None:
        assert effort_bonus(difficulty, minutes) == bonus

    @pytest.mark.parametrize(
        ("occurrences", "reappeared", "factor"),
        [(1, False, 1.00), (2, False, 1.10), (3, False, 1.10), (4, False, 1.20), (9, False, 1.20), (1, True, 1.25), (9, True, 1.25)],
    )
    def test_the_recurrence_table(self, occurrences, reappeared, factor) -> None:
        assert recurrence_factor(occurrence_count=occurrences, reappeared=reappeared) == factor

    def test_reappearance_outranks_persistence(self) -> None:
        """§5.5 — "a regression means a fix was undone"."""
        assert recurrence_factor(occurrence_count=1, reappeared=True) > recurrence_factor(
            occurrence_count=9, reappeared=False
        )

    def test_ties_break_deterministically(self) -> None:
        """§5.8 — a non-deterministic tie-break would change a regenerated report."""
        base = {
            "severity": Severity.HIGH,
            "confidence": Confidence.HIGH,
            "exploitability": Exploitability.CONDITIONAL,
        }
        items = [
            PriorityInput(rule_id="ZZZ-001", cvss_score=5.0, **base),
            PriorityInput(rule_id="AAA-001", cvss_score=5.0, **base),
            PriorityInput(rule_id="MMM-001", cvss_score=9.0, **base),
        ]
        for _ in range(10):
            assert [item.rule_id for item in rank(items, SCORING_V1)] == [
                "MMM-001",
                "AAA-001",
                "ZZZ-001",
            ]

    def test_a_missing_cvss_never_wins_a_tie(self) -> None:
        base = {
            "severity": Severity.HIGH,
            "confidence": Confidence.HIGH,
            "exploitability": Exploitability.CONDITIONAL,
        }
        items = [
            PriorityInput(rule_id="AAA-001", cvss_score=None, **base),
            PriorityInput(rule_id="ZZZ-001", cvss_score=1.0, **base),
        ]
        assert [item.rule_id for item in rank(items, SCORING_V1)] == ["ZZZ-001", "AAA-001"]

    def test_info_findings_score_zero_priority(self) -> None:
        """§5.2 — "info weights zero, so informational findings never appear"."""
        assert (
            priority_score(
                PriorityInput(
                    rule_id="WP-001",
                    severity=Severity.INFO,
                    confidence=Confidence.HIGH,
                    exploitability=Exploitability.TRIVIAL,
                ),
                SCORING_V1,
            ).score
            == 0.0
        )

    def test_the_exploitability_classifications_match_the_documented_examples(self) -> None:
        """`RISK_PRIORITIZATION.md` §6.3's table, against the registered rules."""
        from app.scanners.rule_engine.registry import registry
        from app.scanners.rules import load_all

        load_all()
        expected = {
            "FIL-006": Exploitability.TRIVIAL,
            "FIL-005": Exploitability.TRIVIAL,
            "SRV-002": Exploitability.LOW_EFFORT,
            "HDR-001": Exploitability.CONDITIONAL,
            "HDR-002": Exploitability.CONDITIONAL,
            "INF-001": Exploitability.THEORETICAL,
            "DNS-001": Exploitability.THEORETICAL,
        }
        for rule_id, level in expected.items():
            rule = registry.get(rule_id)
            assert rule is not None, f"{rule_id} is not registered"
            assert rule.exploitability is level, rule_id


# ── Trend ─────────────────────────────────────────────────────────────


def _point(score: int, *, days_ago: int, number: int = 1, version: str = "1.0.0") -> ScorePoint:
    return ScorePoint(
        scan_id=uuid.uuid4(),
        scan_number=number,
        score=score,
        grade=grade_for(score),
        completed_at=datetime(2026, 8, 1, tzinfo=UTC) - timedelta(days=days_ago),
        algorithm_version=version,
    )


NOW = datetime(2026, 8, 1, tzinfo=UTC)


class TestTrend:
    def test_an_empty_history_is_unknown_not_zero(self) -> None:
        trend = ScoreTrend.from_history(ScoreHistory(), now=NOW)
        assert trend.direction is TrendDirection.UNKNOWN
        assert trend.current_score is None
        assert trend.score_change is None

    def test_a_first_scan_has_no_direction(self) -> None:
        """§8.1 — "`unknown` with no prior"."""
        history = ScoreHistory.from_points([_point(82, days_ago=0)])
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.current_score == 82
        assert trend.previous_score is None
        assert trend.direction is TrendDirection.UNKNOWN

    def test_the_documented_example_reads_as_improving(self) -> None:
        """`websites.md` §11.3: previous 79, current 82, change 3, improving."""
        history = ScoreHistory.from_points(
            [_point(79, days_ago=7, number=25), _point(82, days_ago=0, number=26)]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.previous_score == 79
        assert trend.score_change == 3
        assert trend.direction is TrendDirection.IMPROVING

    @pytest.mark.parametrize(
        ("change", "direction"),
        [
            (0, TrendDirection.STABLE),
            (1, TrendDirection.STABLE),
            (2, TrendDirection.STABLE),
            (-2, TrendDirection.STABLE),
            (3, TrendDirection.IMPROVING),
            (-3, TrendDirection.DECLINING),
        ],
    )
    def test_the_stable_band_prevents_overstatement(self, change, direction) -> None:
        """§8.3 — "Reporting a one-point movement as 'improving' would overstate"."""
        from app.scanners.scoring.trend import direction_for

        assert STABLE_BAND == 2
        assert direction_for(change) is direction

    def test_a_one_point_change_is_stable_but_still_reported(self) -> None:
        history = ScoreHistory.from_points(
            [_point(80, days_ago=1, number=1), _point(81, days_ago=0, number=2)]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.direction is TrendDirection.STABLE
        assert trend.score_change == 1, "the delta is the observation; direction is the claim"

    def test_best_and_worst_span_the_whole_history(self) -> None:
        history = ScoreHistory.from_points(
            [
                _point(60, days_ago=30, number=1),
                _point(95, days_ago=20, number=2),
                _point(41, days_ago=10, number=3),
                _point(82, days_ago=0, number=4),
            ]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.best_score == 95
        assert trend.worst_score == 41
        assert trend.current_score == 82

    def test_weekly_and_monthly_change_use_their_windows(self) -> None:
        history = ScoreHistory.from_points(
            [
                _point(50, days_ago=40, number=1),
                _point(60, days_ago=20, number=2),
                _point(70, days_ago=3, number=3),
                _point(80, days_ago=0, number=4),
            ]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        # 7 days ago the last score was 60; 30 days ago it was 50.
        assert trend.weekly_change == 20
        assert trend.monthly_change == 30
        assert trend.score_change_30_days == 30

    def test_a_window_with_no_basis_is_none_not_zero(self) -> None:
        """A new site has not held its score steady for a month."""
        history = ScoreHistory.from_points([_point(82, days_ago=0)])
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.weekly_change is None
        assert trend.monthly_change is None

    def test_scans_in_the_last_30_days_are_counted(self) -> None:
        history = ScoreHistory.from_points(
            [
                _point(50, days_ago=40, number=1),
                _point(60, days_ago=20, number=2),
                _point(70, days_ago=3, number=3),
            ]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.scans_last_30_days == 2

    def test_a_version_change_is_flagged(self) -> None:
        """Otherwise a client attributes an algorithm revision to the site."""
        history = ScoreHistory.from_points(
            [
                _point(80, days_ago=7, number=1, version="1.0.0"),
                _point(70, days_ago=0, number=2, version="2.0.0"),
            ]
        )
        trend = ScoreTrend.from_history(history, now=NOW)
        assert trend.spans_versions is True
        assert trend.score_change == -10, "the change is still reported"

    def test_history_is_sorted_defensively(self) -> None:
        """A caller handed a descending list must not get a reversed trend."""
        descending = [_point(90, days_ago=0, number=2), _point(70, days_ago=7, number=1)]
        history = ScoreHistory.from_points(descending)
        assert history.latest is not None
        assert history.latest.score == 90
        assert history.previous is not None
        assert history.previous.score == 70

    def test_the_series_returns_the_most_recent_points(self) -> None:
        history = ScoreHistory.from_points(
            [_point(50 + index, days_ago=40 - index, number=index) for index in range(40)]
        )
        series = history.to_series(limit=5)
        assert len(series) == 5
        assert [row["score"] for row in series] == [85, 86, 87, 88, 89]

    def test_best_reports_the_earliest_peak(self) -> None:
        history = ScoreHistory.from_points(
            [_point(90, days_ago=20, number=1), _point(90, days_ago=0, number=2)]
        )
        best = history.best
        assert best is not None
        assert best.scan_number == 1


# ── Database-backed: the engine and the API ───────────────────────────


async def _owner_project_website(session):
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository

    user = await UserRepository(session).create(
        email=f"score-{uuid.uuid4().hex[:10]}@example.com",
        display_name="Score Owner",
        password_hash="argon2id$placeholder",
    )
    project = await ProjectRepository(session).create(
        owner_id=user.id,
        name=f"P {uuid.uuid4().hex[:8]}",
        slug=f"p-{uuid.uuid4().hex[:8]}",
        status=ProjectStatus.ACTIVE,
    )
    website = await WebsiteRepository(session).create(
        project_id=project.id,
        name="Site",
        primary_url="https://example.com",
        normalized_domain=f"{uuid.uuid4().hex[:8]}.example.com",
        slug=f"site-{uuid.uuid4().hex[:8]}",
        status=WebsiteStatus.ACTIVE,
        verification_status=VerificationStatus.VERIFIED,
        verified_at=datetime.now(UTC),
    )
    await session.flush()
    return user, project, website


async def _completed_scan(
    session,
    website,
    project,
    *,
    number: int = 1,
    score: int | None = None,
    grade: str | None = None,
    scan_type: ScanType = ScanType.FULL_SCAN,
    summary: dict[str, Any] | None = None,
    minutes_ago: int = 0,
):
    from app.repositories.scan_session import ScanSessionRepository

    scan = await ScanSessionRepository(session).create(
        website_id=website.id,
        project_id=project.id,
        scan_number=number,
        scan_type=scan_type,
        status=ScanStatus.COMPLETED,
        trigger_source=TriggerSource.MANUAL,
        scanner_version="0.1.0",
        rule_set_version="0.1.0",
        knowledge_base_version="0.1.0",
        score_algorithm_version=CURRENT_SCORE_VERSION,
        completed_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        security_score=score,
        grade=grade,
        rule_execution_summary=summary,
        findings_count=0,
    )
    await session.flush()
    return scan


@pytest.mark.requires_db
class TestScoreEngineAgainstTheDatabase:
    async def test_it_scores_persisted_findings(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine
        from app.scanners.scoring.engine import ScoreEngine
        from tests.test_findings import _catalog_rule, _result

        _user, project, website = await _owner_project_website(session)
        scan = await _completed_scan(session, website, project)
        await _catalog_rule(session, "HDR-001", severity=Severity.HIGH, cvss=5.3)

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001", severity=Severity.HIGH)],
        )
        result = await ScoreEngine(session).score_scan(
            scan_session_id=scan.id,
            website_id=website.id,
            findings=list(report.findings),
            executed_rule_ids={"HDR-001"},
        )

        assert result.overall == 60, "one High in the only assessed category"
        assert result.grade == "C"
        assert result.risk_level is RiskLevel.NEEDS_IMPROVEMENT
        assert result.version == CURRENT_SCORE_VERSION
        assert result.to_columns()["security_score"] == 60

    async def test_the_stored_summary_carries_the_breakdown(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine
        from app.scanners.scoring.engine import ScoreEngine
        from tests.test_findings import _catalog_rule, _result

        _user, project, website = await _owner_project_website(session)
        scan = await _completed_scan(session, website, project)
        await _catalog_rule(session, "HDR-001")

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001")],
        )
        summary = (
            await ScoreEngine(session).score_scan(
                scan_session_id=scan.id,
                website_id=website.id,
                findings=list(report.findings),
                executed_rule_ids={"HDR-001"},
            )
        ).to_summary()

        assert summary["version"] == CURRENT_SCORE_VERSION
        assert summary["categories"], "the breakdown must be stored, not recomputed"
        assert summary["recommendations"], "the ranking must be frozen with the scan"
        assert summary["grade_label"]

    async def test_a_disputed_finding_does_not_lower_the_score(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine
        from app.scanners.findings.lifecycle import FalsePositiveReason, FindingLifecycle
        from app.scanners.scoring.engine import ScoreEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        scan = await _completed_scan(session, website, project)
        await _catalog_rule(session, "HDR-001")

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001")],
        )
        FindingLifecycle().mark_false_positive(
            report.findings[0],
            actor_id=user.id,
            reason=FalsePositiveReason.COMPENSATING_CONTROL,
            note="Set by our CDN edge worker.",
        )
        await session.flush()

        result = await ScoreEngine(session).score_scan(
            scan_session_id=scan.id,
            website_id=website.id,
            findings=list(report.findings),
            executed_rule_ids={"HDR-001"},
        )
        assert result.overall == 100
        assert result.excluded_by_status == 1

    async def test_a_scan_that_assessed_nothing_scores_none(self, session) -> None:
        from app.scanners.scoring.engine import ScoreEngine

        _user, project, website = await _owner_project_website(session)
        scan = await _completed_scan(session, website, project)

        result = await ScoreEngine(session).score_scan(
            scan_session_id=scan.id,
            website_id=website.id,
            findings=[],
            executed_rule_ids=set(),
        )
        assert result.overall is None
        assert result.grade is None
        assert result.risk_level is None
        assert result.to_columns()["security_score"] is None

    async def test_recommendations_are_grouped_by_rule(self, session) -> None:
        """§7.2 — one recurring rule must not fill all five slots."""
        from app.scanners.findings.engine import FindingsEngine
        from app.scanners.scoring.engine import ScoreEngine
        from tests.test_findings import _catalog_rule, _result

        _user, project, website = await _owner_project_website(session)
        scan = await _completed_scan(session, website, project)
        await _catalog_rule(session, "HDR-001")
        await _catalog_rule(session, "SRV-003", severity=Severity.MEDIUM)

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[
                _result("HDR-001", location="https://example.com/a"),
                _result("HDR-001", location="https://example.com/b"),
                _result("SRV-003", severity=Severity.MEDIUM),
            ],
        )
        result = await ScoreEngine(session).score_scan(
            scan_session_id=scan.id,
            website_id=website.id,
            findings=list(report.findings),
            executed_rule_ids={"HDR-001", "SRV-003"},
        )
        rule_ids = [item.rule_id for item in result.recommendations]
        assert rule_ids == sorted(set(rule_ids), key=rule_ids.index)
        assert rule_ids.count("HDR-001") == 1

    async def test_score_history_excludes_verification_scans(self, session) -> None:
        """A one-rule scan must not appear on a trend line."""
        from app.repositories.scan_session import ScanSessionRepository

        _user, project, website = await _owner_project_website(session)
        await _completed_scan(session, website, project, number=1, score=82, grade="B", minutes_ago=10)
        await _completed_scan(
            session,
            website,
            project,
            number=2,
            score=5,
            grade="F",
            scan_type=ScanType.VERIFICATION_SCAN,
            minutes_ago=5,
        )

        history = await ScanSessionRepository(session).score_history(website.id)
        assert [row.security_score for row in history] == [82]

    async def test_score_history_excludes_unscored_scans(self, session) -> None:
        from app.repositories.scan_session import ScanSessionRepository

        _user, project, website = await _owner_project_website(session)
        await _completed_scan(session, website, project, number=1, score=82, grade="B", minutes_ago=10)
        await _completed_scan(session, website, project, number=2, score=None, minutes_ago=5)

        history = await ScanSessionRepository(session).score_history(website.id)
        assert [row.security_score for row in history] == [82]


@pytest.mark.requires_db
class TestTheWorkerTaskItself:
    """The Celery task body — the one path no other test exercised.

    THE GAP THIS CLASS CLOSES WAS FOUND BY A LIVE RUN. An edit to the transaction
    block in `_execute` removed the `_record` call from the success path, and all 1471
    unit tests still passed: every one of them called the Findings Engine or the Score
    Engine directly, and none drove the task that wires them to the scan record.

    The symptom was a scan left at `running` forever — which blocks the website's
    concurrency gate — with a score that had been correctly computed and discarded.
    """

    async def test_the_task_records_the_scan_and_its_score(self, session, monkeypatch) -> None:
        from app.repositories.scan_session import ScanSessionRepository
        from app.scanners.orchestrator import ModuleResult, ScanResult
        from app.workers.tasks import scan as task
        from tests.test_findings import _catalog_rule, _result

        _user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001", severity=Severity.HIGH, cvss=5.3)

        queued = await ScanSessionRepository(session).create(
            website_id=website.id,
            project_id=project.id,
            scan_number=1,
            scan_type=ScanType.FULL_SCAN,
            status=ScanStatus.QUEUED,
            trigger_source=TriggerSource.MANUAL,
            scanner_version="0.1.0",
            rule_set_version="0.1.0",
            knowledge_base_version="0.1.0",
            score_algorithm_version=CURRENT_SCORE_VERSION,
            queued_at=datetime.now(UTC),
        )
        await session.flush()

        # The ORCHESTRATOR is stubbed — the scanner's network phase is not what this
        # test is about — but everything after it is the real code path: the Findings
        # Engine, the Score Engine, the transaction, and `record_result`.
        results = [_result("HDR-001", severity=Severity.HIGH)]
        now = datetime.now(UTC)

        class _Orchestrator:
            def __init__(self, *_args, **_kwargs) -> None:
                pass

            async def run(self) -> ScanResult:
                return ScanResult(
                    status="completed",
                    started_at=now,
                    completed_at=now,
                    duration_ms=1234,
                    modules_run=[
                        ModuleResult(
                            module_name="evidence_and_rules",
                            succeeded=True,
                            duration_ms=1234,
                            findings=list(results),
                            results=list(results),
                            evidence={
                                "rule_execution": {
                                    "rules_total": 1,
                                    "rules_executed": 1,
                                    "rules_passed": 0,
                                    "rules_failed": 1,
                                    "rules_skipped": 0,
                                    "findings": 1,
                                }
                            },
                        )
                    ],
                    findings=list(results),
                    results=list(results),
                )

        monkeypatch.setattr("app.scanners.orchestrator.ScanOrchestrator", _Orchestrator)
        monkeypatch.setattr(
            "app.db.session.get_session_factory",
            lambda: _factory_yielding(session),
        )
        monkeypatch.setattr("app.db.session.dispose_engine", _noop)

        summary = await task._execute(queued.id, request_id="test")

        assert summary["status"] == "completed"
        assert summary["findings_persisted"] == 1

        await session.refresh(queued)
        assert queued.status is ScanStatus.COMPLETED, "the scan must reach a terminal state"
        assert queued.security_score == 60, "one High in the only assessed category"
        assert queued.grade == "C"
        assert queued.risk_level is RiskLevel.NEEDS_IMPROVEMENT
        assert queued.score_algorithm_version == CURRENT_SCORE_VERSION
        assert queued.findings_count == 1
        assert queued.high_count == 1

        stored = (queued.rule_execution_summary or {}).get("score")
        assert stored, "the breakdown must reach rule_execution_summary"
        assert stored["overall"] == 60
        assert stored["version"] == CURRENT_SCORE_VERSION

    async def test_the_websites_denormalized_columns_are_refreshed(
        self, session, monkeypatch
    ) -> None:
        """`projects.md` §9.4 reads these, and `FILTERING_AND_SORTING.md` §5.2 filters on them."""
        from app.repositories.scan_session import ScanSessionRepository
        from app.services.scan import ScanService

        _user, project, website = await _owner_project_website(session)
        scan = await ScanSessionRepository(session).create(
            website_id=website.id,
            project_id=project.id,
            scan_number=1,
            scan_type=ScanType.FULL_SCAN,
            status=ScanStatus.RUNNING,
            trigger_source=TriggerSource.MANUAL,
            scanner_version="0.1.0",
            rule_set_version="0.1.0",
            knowledge_base_version="0.1.0",
            score_algorithm_version=CURRENT_SCORE_VERSION,
        )
        await session.flush()

        await ScanService(session).record_result(
            scan.id,
            status=ScanStatus.COMPLETED,
            duration_ms=100,
            security_score=82,
            grade="B",
            risk_level=RiskLevel.GOOD,
            score_algorithm_version=CURRENT_SCORE_VERSION,
        )
        await session.refresh(website)

        assert website.latest_security_score == 82
        assert website.latest_grade == "B"
        assert website.latest_scan_id == scan.id
        assert website.latest_scan_at is not None

    async def test_a_failed_scan_does_not_blank_a_known_good_score(
        self, session
    ) -> None:
        """Otherwise a site scanned yesterday reads as never scanned."""
        from app.repositories.scan_session import ScanSessionRepository
        from app.services.scan import ScanService

        _user, project, website = await _owner_project_website(session)
        good = await ScanSessionRepository(session).create(
            website_id=website.id,
            project_id=project.id,
            scan_number=1,
            scan_type=ScanType.FULL_SCAN,
            status=ScanStatus.RUNNING,
            trigger_source=TriggerSource.MANUAL,
            scanner_version="0.1.0",
            rule_set_version="0.1.0",
            knowledge_base_version="0.1.0",
        )
        await session.flush()
        await ScanService(session).record_result(
            good.id,
            status=ScanStatus.COMPLETED,
            duration_ms=100,
            security_score=82,
            grade="B",
            risk_level=RiskLevel.GOOD,
        )

        failed = await ScanSessionRepository(session).create(
            website_id=website.id,
            project_id=project.id,
            scan_number=2,
            scan_type=ScanType.FULL_SCAN,
            status=ScanStatus.RUNNING,
            trigger_source=TriggerSource.MANUAL,
            scanner_version="0.1.0",
            rule_set_version="0.1.0",
            knowledge_base_version="0.1.0",
        )
        await session.flush()
        await ScanService(session).record_result(
            failed.id,
            status=ScanStatus.FAILED,
            duration_ms=100,
            failure_reason="orchestrator_error",
        )
        await session.refresh(website)

        assert website.latest_security_score == 82, "the last known good score survives"
        assert website.latest_scan_id == good.id
        assert failed.security_score is None


def _factory_yielding(session):
    """A session factory that hands back the TEST's session.

    The task opens `async with factory() as session`, so the context manager must not
    close the shared session — the outer transaction in the `session` fixture is what
    gets rolled back, and closing it here would end the test's own unit of work.
    """
    import contextlib

    @contextlib.asynccontextmanager
    async def _cm():
        yield session

    return _cm


async def _noop() -> None:
    return None


@pytest.mark.requires_db
class TestScoreAPI:
    async def test_a_scan_score_is_served_from_the_snapshot(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        _website, _project, scan = await _scored_scan(session, email)

        body = client.get(f"/api/v1/scans/{scan.id}/score", headers=headers).json()
        assert body["score"]["security_score"] == 72
        assert body["score"]["grade"] == "C+"
        assert body["score"]["algorithm_version"] == CURRENT_SCORE_VERSION
        assert body["score"]["score_version"] == CURRENT_SCORE_VERSION
        assert body["score"]["scale"], "the bands travel with the grade"
        assert body["category_scores"]

    async def test_the_scan_score_is_cacheable(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        _website, _project, scan = await _scored_scan(session, email)

        response = client.get(f"/api/v1/scans/{scan.id}/score", headers=headers)
        assert response.headers["cache-control"] == "private, max-age=300"

    async def test_a_website_score_uses_the_latest_full_scan(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        website, project, first = await _scored_scan(session, email)
        second = await _completed_scan(
            session, website, project, number=2, score=91, grade="A", minutes_ago=0
        )

        body = client.get(f"/api/v1/websites/{website.id}/score", headers=headers).json()
        assert body["scan_id"] == str(second.id)
        assert body["score"]["security_score"] == 91
        assert body["trend"]["previous_score"] == 72
        assert body["trend"]["score_change"] == 19
        assert body["trend"]["direction"] == "improving"
        assert first.id != second.id

    async def test_a_never_scanned_website_returns_nulls_not_404(self, client, session) -> None:
        """`websites.md` §11.4 — the website exists; it has no measurement."""
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        website = await _website_for(session, email)

        response = client.get(f"/api/v1/websites/{website.id}/score", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert body["scan_id"] is None
        assert body["score"]["security_score"] is None
        assert body["score"]["grade"] is None
        assert body["trend"]["direction"] == "unknown"

    async def test_a_project_score_averages_its_websites(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        _website, project, _scan = await _scored_scan(session, email, score=60, grade="C")

        from app.repositories.website import WebsiteRepository

        other = await WebsiteRepository(session).create(
            project_id=project.id,
            name="Other",
            primary_url="https://other.example.com",
            normalized_domain=f"{uuid.uuid4().hex[:8]}.example.com",
            slug=f"site-{uuid.uuid4().hex[:8]}",
            status=WebsiteStatus.ACTIVE,
            verification_status=VerificationStatus.VERIFIED,
            latest_security_score=90,
            latest_grade="A",
        )
        await session.flush()

        body = client.get(f"/api/v1/projects/{project.id}/score", headers=headers).json()
        assert body["security"]["average_security_score"] == 75
        assert body["security"]["lowest_security_score"] == 60
        assert body["security"]["highest_security_score"] == 90
        assert body["security"]["average_grade"] == "C+"
        assert body["websites"]["scored"] == 2
        assert other.id

    async def test_a_never_scanned_website_is_excluded_from_the_average(
        self, client, session
    ) -> None:
        """§9.5 — "Including them as zero would show a portfolio as critically insecure"."""
        from app.repositories.website import WebsiteRepository
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        _website, project, _scan = await _scored_scan(session, email, score=80, grade="B")
        await WebsiteRepository(session).create(
            project_id=project.id,
            name="New",
            primary_url="https://new.example.com",
            normalized_domain=f"{uuid.uuid4().hex[:8]}.example.com",
            slug=f"site-{uuid.uuid4().hex[:8]}",
            status=WebsiteStatus.ACTIVE,
            verification_status=VerificationStatus.PENDING,
        )
        await session.flush()

        body = client.get(f"/api/v1/projects/{project.id}/score", headers=headers).json()
        assert body["security"]["average_security_score"] == 80
        assert body["websites"]["never_scanned"] == 1
        assert body["websites"]["scored"] == 1

    async def test_an_empty_project_scores_null_not_zero(self, client, session) -> None:
        from app.repositories.project import ProjectRepository
        from app.repositories.user import UserRepository
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        user = await UserRepository(session).get_by_email(email)
        project = await ProjectRepository(session).create(
            owner_id=user.id,
            name=f"Empty {uuid.uuid4().hex[:8]}",
            slug=f"empty-{uuid.uuid4().hex[:8]}",
            status=ProjectStatus.ACTIVE,
        )
        await session.flush()

        body = client.get(f"/api/v1/projects/{project.id}/score", headers=headers).json()
        assert body["security"]["average_security_score"] is None
        assert body["security"]["average_grade"] is None
        assert body["websites"]["total"] == 0

    async def test_another_users_score_is_not_found(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, _email = _register_and_login(client)
        _other_headers, other_email = _register_and_login(client)
        website, project, scan = await _scored_scan(session, other_email)

        assert client.get(f"/api/v1/scans/{scan.id}/score", headers=headers).status_code == 404
        assert (
            client.get(f"/api/v1/websites/{website.id}/score", headers=headers).status_code == 404
        )
        assert (
            client.get(f"/api/v1/projects/{project.id}/score", headers=headers).status_code == 404
        )

    async def test_unauthenticated_access_is_refused(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        _headers, email = _register_and_login(client)
        _website, _project, scan = await _scored_scan(session, email)
        assert client.get(f"/api/v1/scans/{scan.id}/score").status_code == 401

    async def test_there_is_no_way_to_set_a_score(self, client, session) -> None:
        """A score is a computed property of an immutable scan."""
        from tests.test_findings import _register_and_login

        headers, email = _register_and_login(client)
        _website, _project, scan = await _scored_scan(session, email)

        for method in (client.post, client.put, client.patch, client.delete):
            response = method(f"/api/v1/scans/{scan.id}/score", headers=headers)
            assert response.status_code == 405, method.__name__


async def _website_for(session, email: str):
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository

    user = await UserRepository(session).get_by_email(email)
    project = await ProjectRepository(session).create(
        owner_id=user.id,
        name=f"P {uuid.uuid4().hex[:8]}",
        slug=f"p-{uuid.uuid4().hex[:8]}",
        status=ProjectStatus.ACTIVE,
    )
    website = await WebsiteRepository(session).create(
        project_id=project.id,
        name="Site",
        primary_url="https://example.com",
        normalized_domain=f"{uuid.uuid4().hex[:8]}.example.com",
        slug=f"site-{uuid.uuid4().hex[:8]}",
        status=WebsiteStatus.ACTIVE,
        verification_status=VerificationStatus.VERIFIED,
        verified_at=datetime.now(UTC),
    )
    await session.flush()
    return website


async def _scored_scan(session, email: str, *, score: int = 72, grade: str = "C+"):
    """A website whose latest full scan carries a stored score and breakdown."""
    from app.repositories.project import ProjectRepository
    from app.repositories.website import WebsiteRepository

    website = await _website_for(session, email)
    project = await ProjectRepository(session).get_by_id(website.project_id)

    summary = {
        "score": {
            "version": CURRENT_SCORE_VERSION,
            "overall": score,
            "grade": grade,
            "categories": [
                {
                    "category": "http_security_headers",
                    "score": 60,
                    "weight": 0.25,
                    "effective_weight": 0.7143,
                    "findings": 1,
                    "penalty": 40,
                    "assessed": True,
                    "worst_severity": "high",
                },
                {
                    "category": "dns",
                    "score": 100,
                    "weight": 0.10,
                    "effective_weight": 0.2857,
                    "findings": 0,
                    "penalty": 0,
                    "assessed": True,
                    "worst_severity": None,
                },
            ],
            "recommendations": [
                {
                    "rule_id": "HDR-001",
                    "finding_id": None,
                    "title": "HDR-001 summary",
                    "knowledge_base_id": "KB-HDR-001",
                    "severity": "high",
                    "priority_score": 60.0,
                    "factors": {},
                }
            ],
        }
    }
    scan = await _completed_scan(
        session,
        website,
        project,
        number=1,
        score=score,
        grade=grade,
        summary=summary,
        minutes_ago=10,
    )
    # The denormalized columns `ScanService._refresh_website_overview` maintains.
    await WebsiteRepository(session).update(
        website,
        latest_scan_id=scan.id,
        latest_scan_at=scan.completed_at,
        latest_security_score=score,
        latest_grade=grade,
    )
    await session.flush()
    return website, project, scan
