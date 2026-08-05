"""Verification Scan Engine — Step 22 (the brief's Step 24).

WHAT IS TESTED HERE
    The Step 24 brief names six areas: resolved findings, new findings, reopened findings,
    severity change, score change and history. Each has a class below, plus §11.4's
    classification rules, §11.5's constraints, and the API.

THE TWO TESTS THAT WOULD CATCH THE WORST DEFECTS

    `test_a_verification_scan_does_not_report_every_other_finding_as_fixed` — a
    verification scan runs ONE rule, so every other baseline finding is absent from it.
    Without the guard, verifying one header fix tells the customer they fixed forty things
    they never touched. §11.5 forbids exactly that.

    `test_a_fix_on_one_path_is_visible_when_the_rule_still_fails_elsewhere` — the case that
    justifies matching by fingerprint rather than by `rule_id`. Under rule-id matching the
    fix is invisible, and a verification scan that cannot show a fix has no purpose.

NOT `test_verification.py`
    That name belongs to Step 8's website-ownership verification, which is a different
    thing that shares a word. `scan_sessions.md` §5's `verification_scan` and
    `websites.md` §8's ownership verification have nothing else in common, and keeping the
    file names apart is what stops the next contributor reading one for the other.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from app.models.enums import (
    Confidence,
    FindingStatus,
    ProjectStatus,
    ScanStatus,
    ScanType,
    Severity,
    TriggerSource,
    VerificationStatus,
    WebsiteStatus,
)
from app.scanners.verification.diff import classify, detect_changes
from app.scanners.verification.history import FindingHistoryIndex
from app.scanners.verification.matcher import group_by_rule, index_by_fingerprint, match
from app.scanners.verification.statistics import (
    DECLINED,
    IMPROVED,
    UNCHANGED,
    UNKNOWN,
    category_deltas,
    score_delta,
    severity_delta,
    summary,
)
from app.scanners.verification.timeline import TIMELINE_LIMIT, Timeline

WEBSITE = UUID("3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8")


class _Finding:
    """The fields the verification package reads off a finding.

    Duck-typed, so matching and classification can be tested without a database — and so a
    future change that reached for another attribute fails loudly here.
    """

    def __init__(
        self,
        *,
        rule_id: str = "HDR-001",
        severity: Severity = Severity.HIGH,
        status: FindingStatus = FindingStatus.DETECTED,
        location: str | None = "https://example.com/",
        detail_code: str = "header_absent",
        observed: str | None = None,
        subject: str = "Strict-Transport-Security",
        kb_version: str = "1.0.0",
        detected_at: datetime | None = None,
        scan_session_id: UUID | None = None,
        website_id: UUID = WEBSITE,
        summary_text: str | None = None,
    ) -> None:
        self.id = uuid.uuid4()
        self.rule_id = rule_id
        self.severity = severity
        self.status = status
        self.affected_url = location
        self.website_id = website_id
        self.knowledge_base_version = kb_version
        self.detected_at = detected_at or datetime(2026, 8, 1, tzinfo=UTC)
        self.scan_session_id = scan_session_id or uuid.uuid4()
        self.confidence = Confidence.HIGH
        self.cvss_score = 5.3
        self.evidence_summary = summary_text or f"{subject}: {observed or 'not present'}"
        self.evidence = {
            "detail_code": detail_code,
            "items": [{"subject": subject, "location": location, "observed": observed}],
        }


class _Scan:
    """The fields the statistics read off a scan session."""

    def __init__(
        self,
        *,
        number: int = 1,
        score: int | None = 82,
        grade: str | None = "B",
        counts: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0),
        rule_set: str = "1.0.0",
        algorithm: str = "1.0.0",
        scan_type: ScanType = ScanType.FULL_SCAN,
        stored_score: dict[str, Any] | None = None,
        minutes_ago: int = 0,
    ) -> None:
        self.id = uuid.uuid4()
        self.scan_number = number
        self.scan_type = scan_type
        self.security_score = score
        self.grade = grade
        self.status = ScanStatus.COMPLETED
        self.website_id = WEBSITE
        self.completed_at = datetime(2026, 8, 1, tzinfo=UTC) - timedelta(minutes=minutes_ago)
        self.rule_set_version = rule_set
        self.score_algorithm_version = algorithm
        self.findings_count = sum(counts)
        (
            self.critical_count,
            self.high_count,
            self.medium_count,
            self.low_count,
            self.info_count,
        ) = counts
        self.rule_execution_summary = (
            {"score": stored_score} if stored_score is not None else None
        )


# ── Matching ──────────────────────────────────────────────────────────


class TestMatching:
    def test_the_same_issue_pairs_across_scans(self) -> None:
        result = match([_Finding()], [_Finding()])
        assert len(result.matched) == 1
        assert result.baseline_only == []
        assert result.current_only == []

    def test_a_changed_observed_value_still_pairs(self) -> None:
        """The fingerprint excludes observed values — see `deduplicator.py`.

        A `Server` header moving from `nginx/1.24.0` to `1.24.1` must not report the
        finding as resolved and a new one introduced on a site where nothing happened.
        """
        result = match(
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.0")],
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.1")],
        )
        assert len(result.matched) == 1

    def test_a_different_location_does_not_pair(self) -> None:
        result = match(
            [_Finding(location="https://example.com/a")],
            [_Finding(location="https://example.com/b")],
        )
        assert result.matched == []
        assert len(result.baseline_only) == 1
        assert len(result.current_only) == 1

    def test_a_different_detail_code_does_not_pair(self) -> None:
        """A missing header and a too-short max-age are two findings, not one."""
        result = match(
            [_Finding(detail_code="header_absent")],
            [_Finding(detail_code="max_age_too_short", observed="max-age=60")],
        )
        assert result.matched == []

    def test_the_pairing_is_exhaustive_and_disjoint(self) -> None:
        """A finding that fell out of every group would silently vanish from the comparison.

        The most likely one to vanish is the one the customer just fixed.
        """
        baseline = [
            _Finding(rule_id="HDR-001"),
            _Finding(rule_id="HDR-002", location="https://example.com/x"),
        ]
        current = [
            _Finding(rule_id="HDR-001"),
            _Finding(rule_id="SRV-003", location="https://example.com/y"),
        ]
        result = match(baseline, current)

        assert len(result.matched) + len(result.baseline_only) == len(baseline)
        assert len(result.matched) + len(result.current_only) == len(current)
        matched_ids = {pair.baseline.id for pair in result.matched}
        assert matched_ids.isdisjoint({row.id for row in result.baseline_only})

    def test_a_duplicate_fingerprint_in_one_scan_is_counted(self) -> None:
        """Step 20 guarantees one row per fingerprint per scan; a regression is visible."""
        result = match([_Finding(), _Finding()], [_Finding()])
        assert result.duplicates_ignored == 1
        assert len(result.matched) == 1

    def test_indexing_keeps_the_first_occurrence(self) -> None:
        index, duplicates = index_by_fingerprint(
            [_Finding(summary_text="first"), _Finding(summary_text="second")]
        )
        assert duplicates == 1
        assert next(iter(index.values())).evidence_summary == "first"

    def test_grouping_by_rule_preserves_order(self) -> None:
        grouped = group_by_rule(
            [
                _Finding(rule_id="HDR-001", location="https://example.com/a"),
                _Finding(rule_id="SRV-003", location="https://example.com/b"),
                _Finding(rule_id="HDR-001", location="https://example.com/c"),
            ]
        )
        assert list(grouped) == ["HDR-001", "SRV-003"]
        assert len(grouped["HDR-001"]) == 2


# ── Resolved findings ─────────────────────────────────────────────────


class TestResolved:
    def test_a_finding_absent_from_the_current_scan_is_resolved(self) -> None:
        """The brief's VERIFY FIX example: missing HSTS, then HSTS present."""
        diff = classify(match([_Finding(rule_id="HDR-001")], []))
        assert len(diff.resolved) == 1
        assert diff.resolved[0].rule_id == "HDR-001"

    def test_a_fix_on_one_path_is_visible_when_the_rule_still_fails_elsewhere(self) -> None:
        """THE CASE THAT JUSTIFIES FINGERPRINT MATCHING.

        Under `rule_id` matching this reads as "persisting" and the fix is INVISIBLE. A
        verification scan that cannot show a fix has no purpose.
        """
        baseline = [
            _Finding(rule_id="HDR-002", location="https://example.com/a"),
            _Finding(rule_id="HDR-002", location="https://example.com/b"),
        ]
        current = [_Finding(rule_id="HDR-002", location="https://example.com/b")]

        diff = classify(match(baseline, current))
        assert len(diff.resolved) == 1
        assert diff.resolved[0].affected_url == "https://example.com/a"
        assert len(diff.persisting) == 1

    def test_a_disputed_finding_is_not_reported_as_fixed(self) -> None:
        """Claiming credit for a remediation the customer said was never needed."""
        diff = classify(match([_Finding(status=FindingStatus.FALSE_POSITIVE)], []))
        assert diff.resolved == []
        assert len(diff.excluded) == 1

    def test_an_already_resolved_finding_is_not_reported_again(self) -> None:
        """Reporting it twice would credit the same fix twice."""
        diff = classify(match([_Finding(status=FindingStatus.RESOLVED)], []))
        assert diff.resolved == []
        assert len(diff.excluded) == 1

    @pytest.mark.parametrize(
        "status",
        [
            FindingStatus.DETECTED,
            FindingStatus.ACKNOWLEDGED,
            FindingStatus.IN_PROGRESS,
            FindingStatus.VERIFICATION,
        ],
    )
    def test_every_open_status_can_be_resolved(self, status) -> None:
        assert len(classify(match([_Finding(status=status)], [])).resolved) == 1

    def test_a_rule_that_did_not_run_is_not_reported_as_fixed(self) -> None:
        """§11.5's most consequential line, and the guard against a lie.

        "Silently reporting a removed rule as a fix would tell the user they solved a
        problem they never touched."
        """
        diff = classify(
            match([_Finding(rule_id="HDR-001")], []), available_rule_ids={"SRV-003"}
        )
        assert diff.resolved == []
        assert len(diff.unavailable) == 1

    def test_a_verification_scan_does_not_report_every_other_finding_as_fixed(self) -> None:
        """THE WORST DEFECT THIS MODULE COULD HAVE.

        A verification scan runs ONE rule, so every other baseline finding is absent from
        it. Forty findings reported as fixed would be forty fixes the customer never made.
        """
        baseline = [
            _Finding(rule_id="HDR-001"),
            _Finding(rule_id="HDR-002", location="https://example.com/x"),
            _Finding(rule_id="SRV-003", location="https://example.com/y"),
            _Finding(rule_id="DNS-002", location="example.com"),
        ]
        diff = classify(match(baseline, []), available_rule_ids={"HDR-001"})

        assert len(diff.resolved) == 1
        assert diff.resolved[0].rule_id == "HDR-001"
        assert len(diff.unavailable) == 3

    def test_unknown_rule_availability_assumes_every_rule_ran(self) -> None:
        """The only safe default — the alternative hides every genuine fix."""
        diff = classify(match([_Finding()], []), available_rule_ids=None)
        assert len(diff.resolved) == 1
        assert diff.unavailable == []


# ── New and reopened findings ─────────────────────────────────────────


class TestIntroducedAndReappeared:
    def test_a_finding_new_to_the_website_is_introduced(self) -> None:
        diff = classify(match([], [_Finding()]), previously_seen=set())
        assert len(diff.introduced) == 1
        assert diff.reappeared == []

    def test_a_finding_seen_before_is_a_reappearance(self) -> None:
        """§11.4 — "a regression means a fix was undone"."""
        from app.scanners.findings.deduplicator import fingerprint_of_row

        returning = _Finding()
        diff = classify(
            match([], [returning]), previously_seen={fingerprint_of_row(returning)}
        )
        assert diff.reappeared and diff.introduced == []

    def test_a_reappearance_and_a_new_finding_are_told_apart(self) -> None:
        from app.scanners.findings.deduplicator import fingerprint_of_row

        returning = _Finding(rule_id="HDR-001")
        fresh = _Finding(rule_id="SRV-003", location="https://example.com/new")
        diff = classify(
            match([], [returning, fresh]),
            previously_seen={fingerprint_of_row(returning)},
        )
        assert [row.rule_id for row in diff.reappeared] == ["HDR-001"]
        assert [row.rule_id for row in diff.introduced] == ["SRV-003"]

    def test_net_change_is_positive_when_the_scan_got_worse(self) -> None:
        """§11.3's example: 2 introduced, 1 resolved, `net_change: 1`."""
        diff = classify(
            match(
                [_Finding(rule_id="COK-001")],
                [
                    _Finding(rule_id="HDR-008", location="https://example.com/1"),
                    _Finding(rule_id="SRV-002", location="https://example.com/2"),
                ],
            )
        )
        assert diff.net_change == 1
        assert summary(diff)["net_change"] == 1

    def test_the_summary_counts_every_group(self) -> None:
        diff = classify(
            match(
                [_Finding(rule_id="A"), _Finding(rule_id="B", location="https://e/b")],
                [
                    _Finding(rule_id="B", location="https://e/b"),
                    _Finding(rule_id="C", location="https://e/c"),
                ],
            )
        )
        counts = summary(diff)
        assert counts["resolved_count"] == 1
        assert counts["introduced_count"] == 1
        assert counts["persisting_count"] == 1
        assert counts["reappeared_count"] == 0


# ── Change detection on a persisting finding ──────────────────────────


class TestChangeDetection:
    def test_a_severity_change_is_detected(self) -> None:
        result = match(
            [_Finding(severity=Severity.MEDIUM)], [_Finding(severity=Severity.CRITICAL)]
        )
        changes = detect_changes(result.matched[0])
        assert [change.kind for change in changes] == ["severity"]
        assert changes[0].before == "medium"
        assert changes[0].after == "critical"

    def test_a_severity_change_does_not_resolve_the_finding(self) -> None:
        """A customer whose finding got worse must not see it leave "remaining issues"."""
        diff = classify(
            match([_Finding(severity=Severity.MEDIUM)], [_Finding(severity=Severity.CRITICAL)])
        )
        assert len(diff.persisting) == 1
        assert diff.resolved == []
        assert len(diff.changed_persisting()) == 1

    def test_an_evidence_change_is_detected(self) -> None:
        result = match(
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.0")],
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.1")],
        )
        assert [change.kind for change in detect_changes(result.matched[0])] == ["evidence"]

    def test_a_knowledge_base_version_change_is_detected(self) -> None:
        """The guidance the customer is now given is not the guidance they had."""
        result = match([_Finding(kb_version="1.0.0")], [_Finding(kb_version="2.0.0")])
        assert [change.kind for change in detect_changes(result.matched[0])] == [
            "knowledge_base"
        ]

    def test_an_unchanged_finding_reports_no_changes(self) -> None:
        assert detect_changes(match([_Finding()], [_Finding()]).matched[0]) == []

    def test_a_volatile_rules_evidence_change_is_not_reported(self) -> None:
        """FOUND BY A LIVE RUN, AND IT WOULD HAVE BEEN PERMANENT NOISE.

        `INF-010` reports Cloudflare's `CF-Ray`, a per-request trace identifier. Two scans
        of an unchanged site differed, so every comparison of any CDN-fronted site would
        have reported an evidence change forever.
        """
        from app.scanners.rule_engine.registry import registry
        from app.scanners.rules import load_all

        load_all()
        assert registry.get("INF-010").volatile_evidence is True

        result = match(
            [_Finding(rule_id="INF-010", subject="cf-ray", observed="a263e927-BOM")],
            [_Finding(rule_id="INF-010", subject="cf-ray", observed="a263e94f-BOM")],
        )
        assert detect_changes(result.matched[0]) == []
        # Still PAIRED, which is the part that matters — the fingerprint excludes values.
        assert len(result.matched) == 1

    def test_a_non_volatile_rules_evidence_change_is_still_reported(self) -> None:
        """The default. A `Server` version bump is exactly what a comparison should show."""
        from app.scanners.rule_engine.registry import registry
        from app.scanners.rules import load_all

        load_all()
        assert registry.get("INF-001").volatile_evidence is False

        result = match(
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.0")],
            [_Finding(rule_id="INF-001", subject="Server", observed="nginx/1.24.1")],
        )
        assert [change.kind for change in detect_changes(result.matched[0])] == ["evidence"]

    def test_only_one_rule_declares_volatile_evidence(self) -> None:
        """A guard against the flag becoming a way to silence inconvenient changes.

        It suppresses a customer-visible signal, so each use needs the author's argument in
        the rule file. If this count grows, the reason for each addition should be in its
        rule's docstring — and this test failing is where that gets noticed.
        """
        from app.scanners.rule_engine.registry import registry
        from app.scanners.rules import load_all

        load_all()
        volatile = sorted(
            rule.rule_id for rule in registry.all_rules() if rule.volatile_evidence
        )
        assert volatile == ["INF-010"], f"volatile rules: {volatile}"

    def test_changes_are_reported_in_a_fixed_order(self) -> None:
        """A regenerated report must list them identically — `reports.md` §10.4."""
        result = match(
            [_Finding(severity=Severity.LOW, observed="a", kb_version="1.0.0")],
            [_Finding(severity=Severity.HIGH, observed="b", kb_version="2.0.0")],
        )
        kinds = [change.kind for change in detect_changes(result.matched[0])]
        assert kinds == ["severity", "evidence", "knowledge_base"]


# ── Score and severity deltas ─────────────────────────────────────────


class TestScoreChange:
    def test_the_documented_example(self) -> None:
        """§11.3: baseline 82 grade B, current 79 grade C, change -3, declined."""
        delta = score_delta(_Scan(score=82, grade="B"), _Scan(score=79, grade="C", number=2))
        assert delta.change == -3
        assert delta.direction == DECLINED
        assert delta.grade_changed is True

    def test_an_improvement(self) -> None:
        delta = score_delta(_Scan(score=53, grade="D"), _Scan(score=89, grade="B+", number=2))
        assert delta.change == 36
        assert delta.direction == IMPROVED
        assert delta.percentage == pytest.approx(67.9, abs=0.1)

    def test_an_unchanged_score(self) -> None:
        delta = score_delta(_Scan(score=82, grade="B"), _Scan(score=82, grade="B", number=2))
        assert delta.change == 0
        assert delta.direction == UNCHANGED
        assert delta.grade_changed is False

    def test_a_one_point_change_is_not_smoothed(self) -> None:
        """The ±2 band belongs to a TREND. A comparison reports what changed."""
        delta = score_delta(_Scan(score=80), _Scan(score=81, number=2))
        assert delta.change == 1
        assert delta.direction == IMPROVED

    def test_a_missing_score_is_unknown_not_zero(self) -> None:
        delta = score_delta(_Scan(score=None, grade=None), _Scan(score=82, number=2))
        assert delta.change is None
        assert delta.direction == UNKNOWN
        assert delta.percentage is None

    def test_a_zero_baseline_yields_no_percentage(self) -> None:
        """A rise from 0 to 40 is not an infinite improvement."""
        delta = score_delta(_Scan(score=0, grade="F"), _Scan(score=40, grade="D", number=2))
        assert delta.change == 40
        assert delta.percentage is None

    def test_a_grade_change_needs_both_grades(self) -> None:
        delta = score_delta(_Scan(score=None, grade=None), _Scan(score=82, grade="B", number=2))
        assert delta.grade_changed is False

    def test_an_algorithm_change_is_flagged(self) -> None:
        """Part of the difference may be the algorithm rather than the site."""
        delta = score_delta(
            _Scan(score=82, algorithm="1.0.0"), _Scan(score=70, algorithm="2.0.0", number=2)
        )
        assert delta.algorithm_changed is True
        assert delta.change == -12, "the change is still reported"

    def test_severity_delta_covers_every_severity(self) -> None:
        """§11.3's example includes `info` at 0/0."""
        delta = severity_delta(
            _Scan(counts=(1, 3, 6, 4, 0)), _Scan(counts=(1, 4, 6, 4, 0), number=2)
        )
        assert set(delta) == {"critical", "high", "medium", "low", "info"}
        assert delta["high"] == {"before": 3, "after": 4, "change": 1}
        assert delta["info"] == {"before": 0, "after": 0, "change": 0}


# ── Category comparison ───────────────────────────────────────────────


def _stored(categories: list[dict[str, Any]]) -> dict[str, Any]:
    return {"version": "1.0.0", "categories": categories}


class TestCategoryChanges:
    def test_a_category_improvement_is_reported(self) -> None:
        deltas = category_deltas(
            _stored([{"category": "http_security_headers", "score": 60, "findings": 2, "assessed": True}]),
            _stored([{"category": "http_security_headers", "score": 100, "findings": 0, "assessed": True}]),
        )
        assert len(deltas) == 1
        assert deltas[0].change == 40
        assert deltas[0].improved is True

    def test_a_category_absent_from_one_side_reports_null_not_zero(self) -> None:
        """A zero would read as "scored catastrophically"; omission would hide the change."""
        deltas = {
            delta.category: delta
            for delta in category_deltas(
                _stored([{"category": "dns", "score": 95, "findings": 1, "assessed": True}]),
                _stored(
                    [
                        {"category": "dns", "score": 95, "findings": 1, "assessed": True},
                        {"category": "ssl_tls", "score": 70, "findings": 3, "assessed": True},
                    ]
                ),
            )
        }
        assert deltas["ssl_tls"].before is None
        assert deltas["ssl_tls"].after == 70
        assert deltas["ssl_tls"].assessed_before is False

    def test_an_unassessed_category_reports_a_null_score(self) -> None:
        delta = category_deltas(
            _stored([{"category": "ssl_tls", "score": 100, "findings": 0, "assessed": False}]),
            _stored([{"category": "ssl_tls", "score": 80, "findings": 2, "assessed": True}]),
        )[0]
        assert delta.before is None
        assert delta.after == 80
        assert delta.change is None

    def test_worst_change_is_reported_first(self) -> None:
        deltas = category_deltas(
            _stored(
                [
                    {"category": "dns", "score": 100, "findings": 0, "assessed": True},
                    {"category": "http_security_headers", "score": 100, "findings": 0, "assessed": True},
                ]
            ),
            _stored(
                [
                    {"category": "dns", "score": 100, "findings": 0, "assessed": True},
                    {"category": "http_security_headers", "score": 40, "findings": 4, "assessed": True},
                ]
            ),
        )
        assert deltas[0].category == "http_security_headers"
        assert deltas[0].change == -60

    def test_a_scan_with_no_stored_breakdown_yields_no_deltas(self) -> None:
        """A scan completed before Step 21 recorded no categories; none are invented."""
        assert category_deltas(None, None) == []


# ── Timeline and history ──────────────────────────────────────────────


def _scan_row(score: int | None, *, number: int, minutes_ago: int) -> _Scan:
    return _Scan(number=number, score=score, minutes_ago=minutes_ago)


class TestTimeline:
    def test_entries_are_oldest_first_with_deltas(self) -> None:
        timeline = Timeline.from_scans(
            [
                _scan_row(70, number=1, minutes_ago=30),
                _scan_row(75, number=2, minutes_ago=20),
                _scan_row(82, number=3, minutes_ago=10),
            ]
        )
        assert [entry.scan_number for entry in timeline.entries] == [1, 2, 3]
        assert [entry.score_change for entry in timeline.entries] == [None, 5, 7]

    def test_a_descending_input_is_sorted_defensively(self) -> None:
        """A caller handed a descending list would otherwise see every rise as a fall."""
        timeline = Timeline.from_scans(
            [
                _scan_row(82, number=3, minutes_ago=10),
                _scan_row(70, number=1, minutes_ago=30),
                _scan_row(75, number=2, minutes_ago=20),
            ]
        )
        assert [entry.score_change for entry in timeline.entries] == [None, 5, 7]

    def test_history_is_unlimited_in_the_data_and_bounded_in_a_response(self) -> None:
        """The brief asks for unlimited history; `total_scans` reports the true figure."""
        scans = [
            _scan_row(50 + index, number=index, minutes_ago=200 - index)
            for index in range(TIMELINE_LIMIT + 20)
        ]
        timeline = Timeline.from_scans(scans)
        assert len(timeline) == TIMELINE_LIMIT
        assert timeline.total_scans == TIMELINE_LIMIT + 20
        assert timeline.truncated is True
        assert timeline.entries[-1].scan_number == TIMELINE_LIMIT + 19

    def test_a_truncated_timeline_says_so_in_its_payload(self) -> None:
        """A truncated list that does not say it is truncated reads as complete."""
        payload = Timeline.from_scans(
            [_scan_row(60, number=i, minutes_ago=100 - i) for i in range(TIMELINE_LIMIT + 5)]
        ).to_payload()
        assert payload["truncated"] is True
        assert payload["returned"] == TIMELINE_LIMIT
        assert payload["total_scans"] == TIMELINE_LIMIT + 5

    def test_an_unscored_scan_breaks_the_delta_chain(self) -> None:
        """A delta against an unmeasured scan is not zero."""
        timeline = Timeline.from_scans(
            [
                _scan_row(70, number=1, minutes_ago=30),
                _scan_row(None, number=2, minutes_ago=20),
                _scan_row(82, number=3, minutes_ago=10),
            ]
        )
        changes = [entry.score_change for entry in timeline.entries]
        assert changes[1] is None
        assert changes[2] == 12, "measured against the last SCORED scan"

    def test_an_empty_timeline_is_empty_not_absent(self) -> None:
        payload = Timeline.from_scans([]).to_payload()
        assert payload["entries"] == []
        assert payload["total_scans"] == 0


class TestHistoryIndex:
    def test_prior_occurrences_are_indexed_by_fingerprint(self) -> None:
        from app.scanners.findings.deduplicator import fingerprint_of_row

        old = _Finding(detected_at=datetime(2026, 7, 1, tzinfo=UTC))
        older = _Finding(detected_at=datetime(2026, 6, 1, tzinfo=UTC))
        index = FindingHistoryIndex.from_findings([old, older])

        fingerprint = fingerprint_of_row(old)
        assert index.occurrence_count(fingerprint) == 2
        assert index.first_seen(fingerprint) == datetime(2026, 6, 1, tzinfo=UTC)

    def test_only_occurrences_strictly_before_the_moment_count(self) -> None:
        """Otherwise a finding counts as a prior sighting of itself."""
        from app.scanners.findings.deduplicator import fingerprint_of_row

        finding = _Finding(detected_at=datetime(2026, 8, 1, tzinfo=UTC))
        index = FindingHistoryIndex.from_findings([finding])

        assert index.fingerprints_before(datetime(2026, 8, 1, tzinfo=UTC)) == set()
        assert fingerprint_of_row(finding) in index.fingerprints_before(
            datetime(2026, 8, 2, tzinfo=UTC)
        )

    def test_resolved_before_is_stricter_than_seen_before(self) -> None:
        from app.scanners.findings.deduplicator import fingerprint_of_row

        seen = _Finding(detected_at=datetime(2026, 7, 1, tzinfo=UTC))
        index = FindingHistoryIndex.from_findings([seen])
        moment = datetime(2026, 8, 1, tzinfo=UTC)

        assert fingerprint_of_row(seen) in index.fingerprints_before(moment)
        assert index.resolved_before(moment) == set(), "it was never resolved"


# ── Database-backed: the engine and the API ───────────────────────────


async def _owner_project_website(session):
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository

    user = await UserRepository(session).create(
        email=f"cmp-{uuid.uuid4().hex[:10]}@example.com",
        display_name="Comparison Owner",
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


async def _scan_with(
    session,
    website,
    project,
    *,
    number: int,
    results: list[Any],
    status: ScanStatus = ScanStatus.COMPLETED,
    scan_type: ScanType = ScanType.FULL_SCAN,
    minutes_ago: int = 0,
    score: int | None = None,
    grade: str | None = None,
):
    """A scan whose findings were written by the REAL Findings Engine.

    `reconcile=False` so the engine does not resolve the previous scan's findings while the
    fixture is being built — the comparison must be tested against the rows as they were,
    not as a reconciliation left them.
    """
    from app.repositories.scan_session import ScanSessionRepository
    from app.scanners.findings.engine import FindingsEngine

    scan = await ScanSessionRepository(session).create(
        website_id=website.id,
        project_id=project.id,
        scan_number=number,
        scan_type=scan_type,
        status=status,
        trigger_source=TriggerSource.MANUAL,
        scanner_version="0.1.0",
        rule_set_version="1.0.0",
        knowledge_base_version="0.1.0",
        score_algorithm_version="1.0.0",
        completed_at=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        security_score=score,
        grade=grade,
        rule_execution_summary={
            "modules": [
                {
                    "module": "evidence_and_rules",
                    "results": [
                        {"rule_id": item.rule_id, "outcome": item.outcome.value}
                        for item in results
                    ],
                }
            ]
        },
    )
    await session.flush()

    report = await FindingsEngine(session).persist(
        scan_session_id=scan.id,
        website_id=website.id,
        target_url="https://example.com/",
        results=results,
        reconcile=False,
    )

    # A FINDING IS DETECTED DURING ITS SCAN, so `detected_at` must sit at the scan's own
    # moment. `RuleResult.evaluated_at` defaults to `now`, so a backdated scan would
    # otherwise carry findings that look NEWER than a later scan — and the reappearance
    # classification, which compares a prior occurrence against the current scan's
    # completion time, would read an older finding as if it came afterwards.
    #
    # Found by `test_a_reappearance_is_recognised_across_three_scans` failing: the fixture
    # was dishonest about time in a way production never is.
    for row in report.findings:
        row.detected_at = scan.completed_at
    await session.flush()
    return scan, report


@pytest.mark.requires_db
class TestEngineAgainstTheDatabase:
    async def test_a_fix_is_reported_as_resolved(self, session) -> None:
        """The brief's VERIFY FIX example, end to end through real rows."""
        from app.scanners.rule_engine.result import RuleResult
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001", severity=Severity.HIGH)

        baseline, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")],
            minutes_ago=20, score=60, grade="C",
        )
        current, _ = await _scan_with(
            session, website, project, number=2, results=[RuleResult.passed("HDR-001")],
            minutes_ago=10, score=100, grade="A+",
        )

        result = await VerificationEngine(session).compare(
            current_scan_id=current.id, owner_id=user.id, baseline_scan_id=baseline.id
        )

        assert len(result.diff.resolved) == 1
        assert result.diff.resolved[0].rule_id == "HDR-001"
        assert result.verified is True
        assert result.score.change == 40
        assert result.score.direction == IMPROVED

    async def test_the_baseline_defaults_to_the_previous_completed_scan(self, session) -> None:
        """§11.2 — so a client asking "since last time" need not find last time."""
        from app.scanners.rule_engine.result import RuleResult
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")

        baseline, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")], minutes_ago=20
        )
        current, _ = await _scan_with(
            session, website, project, number=2,
            results=[RuleResult.passed("HDR-001")], minutes_ago=5,
        )

        result = await VerificationEngine(session).compare(
            current_scan_id=current.id, owner_id=user.id
        )
        assert result.baseline.id == baseline.id

    async def test_a_verification_scan_narrows_what_it_can_resolve(self, session) -> None:
        """§11.5 — "only verified rules are compared", against real execution records."""
        from app.scanners.rule_engine.result import RuleResult
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")
        await _catalog_rule(session, "SRV-003", severity=Severity.MEDIUM)

        baseline, _ = await _scan_with(
            session, website, project, number=1,
            results=[_result("HDR-001"), _result("SRV-003", severity=Severity.MEDIUM)],
            minutes_ago=20,
        )
        verification, _ = await _scan_with(
            session, website, project, number=2, results=[RuleResult.passed("HDR-001")],
            scan_type=ScanType.VERIFICATION_SCAN, minutes_ago=10,
        )

        result = await VerificationEngine(session).compare(
            current_scan_id=verification.id, owner_id=user.id, baseline_scan_id=baseline.id
        )

        assert [row.rule_id for row in result.diff.resolved] == ["HDR-001"]
        assert [row.rule_id for row in result.diff.unavailable] == ["SRV-003"]
        assert result.partial_scan is True

    async def test_a_reappearance_is_recognised_across_three_scans(self, session) -> None:
        from app.scanners.rule_engine.result import RuleResult
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")

        await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")], minutes_ago=30
        )
        clean, _ = await _scan_with(
            session, website, project, number=2,
            results=[RuleResult.passed("HDR-001")], minutes_ago=20,
        )
        returned, _ = await _scan_with(
            session, website, project, number=3, results=[_result("HDR-001")], minutes_ago=10
        )

        result = await VerificationEngine(session).compare(
            current_scan_id=returned.id, owner_id=user.id, baseline_scan_id=clean.id
        )
        assert len(result.diff.reappeared) == 1
        assert result.diff.introduced == []
        assert result.verified is False, "a regression is not a verified fix"

    async def test_a_persisting_finding_carries_its_history(self, session) -> None:
        """§11.4 — "an issue open across four scans is visibly stale"."""
        from app.repositories.scan_session import ScanSessionRepository
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")

        for number in (1, 2, 3):
            await _scan_with(
                session, website, project, number=number,
                results=[_result("HDR-001")], minutes_ago=40 - number * 10,
            )
        latest, _ = await _scan_with(
            session, website, project, number=4, results=[_result("HDR-001")], minutes_ago=5
        )
        baseline = await ScanSessionRepository(session).previous_completed(
            website_id=website.id, before=latest.completed_at
        )

        result = await VerificationEngine(session).compare(
            current_scan_id=latest.id, owner_id=user.id, baseline_scan_id=baseline.id
        )
        assert len(result.diff.persisting) == 1
        fingerprint = result.diff.persisting[0].pair.fingerprint
        # Two prior occurrences (scans 1 and 2); the two being compared are excluded.
        assert result.history.occurrence_count(fingerprint) == 2

    async def test_comparing_a_scan_with_itself_is_refused(self, session) -> None:
        from app.exceptions.base import ValidationFailedError
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")
        scan, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")]
        )

        with pytest.raises(ValidationFailedError):
            await VerificationEngine(session).compare(
                current_scan_id=scan.id, owner_id=user.id, baseline_scan_id=scan.id
            )

    async def test_an_incomplete_scan_cannot_be_compared(self, session) -> None:
        """§11.5 — a running scan has produced nothing to compare."""
        from app.exceptions.scan import ScanNotCompletedError
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")
        baseline, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")], minutes_ago=20
        )
        running, _ = await _scan_with(
            session, website, project, number=2, results=[],
            status=ScanStatus.RUNNING, minutes_ago=5,
        )

        with pytest.raises(ScanNotCompletedError) as caught:
            await VerificationEngine(session).compare(
                current_scan_id=running.id, owner_id=user.id, baseline_scan_id=baseline.id
            )
        assert (caught.value.details or {})["role"] == "current"

    async def test_scans_from_different_websites_cannot_be_compared(self, session) -> None:
        from app.exceptions.scan import SourceScanInvalidError
        from app.repositories.website import WebsiteRepository
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")
        mine, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")], minutes_ago=20
        )

        other = await WebsiteRepository(session).create(
            project_id=project.id,
            name="Other",
            primary_url="https://other.example.com",
            normalized_domain=f"{uuid.uuid4().hex[:8]}.example.com",
            slug=f"site-{uuid.uuid4().hex[:8]}",
            status=WebsiteStatus.ACTIVE,
            verification_status=VerificationStatus.VERIFIED,
        )
        await session.flush()
        theirs, _ = await _scan_with(
            session, other, project, number=1, results=[_result("HDR-001")], minutes_ago=10
        )

        with pytest.raises(SourceScanInvalidError):
            await VerificationEngine(session).compare(
                current_scan_id=theirs.id, owner_id=user.id, baseline_scan_id=mine.id
            )

    async def test_a_first_scan_has_nothing_to_compare_against(self, session) -> None:
        from app.exceptions.scan import SourceScanInvalidError
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")
        first, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")]
        )

        with pytest.raises(SourceScanInvalidError, match="first completed scan"):
            await VerificationEngine(session).compare(
                current_scan_id=first.id, owner_id=user.id
            )

    async def test_another_users_scan_cannot_be_compared_against(self, session) -> None:
        """Otherwise their findings leak through `resolved` and `introduced`."""
        from app.exceptions.base import NotFoundError
        from app.scanners.verification.engine import VerificationEngine
        from tests.test_findings import _catalog_rule, _result

        user, project, website = await _owner_project_website(session)
        _other_user, other_project, other_website = await _owner_project_website(session)
        await _catalog_rule(session, "HDR-001")

        mine, _ = await _scan_with(
            session, website, project, number=1, results=[_result("HDR-001")], minutes_ago=20
        )
        theirs, _ = await _scan_with(
            session, other_website, other_project, number=1,
            results=[_result("HDR-001")], minutes_ago=10,
        )

        with pytest.raises(NotFoundError):
            await VerificationEngine(session).compare(
                current_scan_id=mine.id, owner_id=user.id, baseline_scan_id=theirs.id
            )


@pytest.mark.requires_db
class TestComparisonAPI:
    async def test_the_documented_route_returns_the_documented_shape(
        self, client, session
    ) -> None:
        headers, baseline, current = await _api_fixture(client, session)

        response = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        )
        body = response.json()
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, max-age=300"

        for key in (
            "current_scan",
            "baseline_scan",
            "score",
            "severity_delta",
            "resolved",
            "introduced",
            "persisting",
            "reappeared",
            "summary",
            "computed_at",
        ):
            assert key in body, key
        assert body["current_scan"]["scan_id"] == str(current.id)
        assert body["baseline_scan"]["scan_id"] == str(baseline.id)
        assert body["resolved"][0]["rule_id"] == "HDR-001"
        assert body["resolved"][0]["baseline_finding_id"]
        assert body["summary"]["resolved_count"] == 1
        assert body["verified"] is True

    async def test_empty_groups_are_present_as_empty_lists(self, client, session) -> None:
        """§11.3's own example shows `"reappeared": []`."""
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        ).json()
        assert body["reappeared"] == []
        assert body["introduced"] == []

    async def test_the_baseline_defaults_when_omitted(self, client, session) -> None:
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(f"/api/v1/scans/{current.id}/comparison", headers=headers).json()
        assert body["baseline_scan"]["scan_id"] == str(baseline.id)

    async def test_the_verification_alias_returns_the_same_answer(
        self, client, session
    ) -> None:
        headers, baseline, current = await _api_fixture(client, session)
        documented = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        ).json()
        alias = client.get(
            f"/api/v1/scans/{current.id}/verification?against={baseline.id}", headers=headers
        ).json()
        assert alias["summary"] == documented["summary"]
        assert alias["verified"] == documented["verified"]

    async def test_the_compare_alias_reads_old_then_new(self, client, session) -> None:
        """THE ORDER MATTERS. Reversed, every fix would report as a regression."""
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(
            f"/api/v1/scans/{baseline.id}/compare/{current.id}", headers=headers
        ).json()
        assert body["current_scan"]["scan_id"] == str(current.id)
        assert body["baseline_scan"]["scan_id"] == str(baseline.id)
        assert body["summary"]["resolved_count"] == 1, "a fix, not a regression"

    async def test_the_timeline_is_returned(self, client, session) -> None:
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        ).json()
        assert body["timeline"]["total_scans"] >= 1
        assert "entries" in body["timeline"]

    async def test_the_timeline_can_be_omitted(self, client, session) -> None:
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(
            f"/api/v1/scans/{current.id}/comparison"
            f"?against={baseline.id}&include_timeline=false",
            headers=headers,
        ).json()
        assert body["timeline"] is None

    async def test_entry_titles_come_from_the_article(self, client, session) -> None:
        headers, baseline, current = await _api_fixture(client, session)
        body = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        ).json()
        assert body["resolved"][0]["title"] != "HDR-001", "a real title, not the rule id"

    async def test_comparing_a_scan_with_itself_returns_422(self, client, session) -> None:
        headers, _baseline, current = await _api_fixture(client, session)
        response = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={current.id}", headers=headers
        )
        assert response.status_code == 422

    async def test_another_users_comparison_is_not_found(self, client, session) -> None:
        from tests.test_findings import _register_and_login

        headers, _email = _register_and_login(client)
        _other, baseline, current = await _api_fixture(client, session)

        response = client.get(
            f"/api/v1/scans/{current.id}/comparison?against={baseline.id}", headers=headers
        )
        assert response.status_code == 404

    async def test_unauthenticated_access_is_refused(self, client, session) -> None:
        _headers, baseline, current = await _api_fixture(client, session)
        assert (
            client.get(
                f"/api/v1/scans/{current.id}/comparison?against={baseline.id}"
            ).status_code
            == 401
        )

    async def test_there_is_no_way_to_write_a_comparison(self, client, session) -> None:
        """A comparison is a pure function of two immutable scans."""
        headers, _baseline, current = await _api_fixture(client, session)
        for method in (client.post, client.put, client.patch, client.delete):
            response = method(f"/api/v1/scans/{current.id}/comparison", headers=headers)
            assert response.status_code == 405, method.__name__


async def _api_fixture(client, session):
    """A logged-in owner with two scans: one finding, then fixed."""
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository
    from app.scanners.rule_engine.result import RuleResult
    from tests.test_findings import _catalog_rule, _register_and_login, _result

    headers, email = _register_and_login(client)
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
    await _catalog_rule(session, "HDR-001", severity=Severity.HIGH)

    baseline, _ = await _scan_with(
        session, website, project, number=1, results=[_result("HDR-001")],
        minutes_ago=20, score=60, grade="C",
    )
    current, _ = await _scan_with(
        session, website, project, number=2, results=[RuleResult.passed("HDR-001")],
        minutes_ago=5, score=100, grade="A+",
    )
    await session.flush()
    return headers, baseline, current
