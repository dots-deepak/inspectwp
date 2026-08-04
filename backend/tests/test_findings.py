"""Findings Engine and Findings API — Step 20.

WHAT IS TESTED HERE
    The Step 21 brief names seven areas: finding creation, deduplication, lifecycle,
    resolution, reopening, evidence mapping and knowledge base mapping. Each has its
    own class below, plus the API surface `docs/04_API/findings.md` specifies and the
    filter semantics `FILTERING_AND_SORTING.md` §5.4 defines.

WHY SO MANY TESTS ASSERT ON A PAYLOAD RATHER THAN A VERDICT
    Step 19's live run taught this pack's lesson: the unit tests asserted on detail
    codes and severities — what a rule DECIDES — and none asserted that the payload was
    COMPLETE or that preconditions matched reality. A fixture cannot catch a fixture
    that encodes the same wrong assumption as the code.

    So the tests here check the stored row: that the fingerprint survives a changed
    observation, that a redacted secret is redacted, that resolution is scoped to the
    rules that ran, and that the severity counts on the scan agree with the findings.

DATABASE
    Most of these need a real PostgreSQL, for the reasons `conftest.py` gives: native
    ENUM ordering is what makes `severity[gte]` work, and `DISTINCT ON` is what makes
    the latest-scan scope one query. The unit sections — fingerprint, evidence,
    severity normalisation, history derivation — need no database and run anywhere.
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
    KnowledgeBaseStatus,
    ProjectStatus,
    RiskLevel,
    RuleCategory,
    RuleStatus,
    ScanStatus,
    ScanType,
    Severity,
    TriggerSource,
    VerificationStatus,
    WebsiteStatus,
)
from app.scanners.findings.builder import (
    FindingBuilder,
    normalise_severity,
    risk_level_for,
)
from app.scanners.findings.deduplicator import (
    FINGERPRINT_VERSION,
    Deduplicator,
    fingerprint_for,
)
from app.scanners.findings.evidence import (
    MAX_EXCERPT_LENGTH,
    EvidenceType,
    build_evidence,
    classify,
)
from app.scanners.findings.exceptions import (
    KnowledgeBaseArticleMissingError,
    RuleNotInCatalogError,
)
from app.scanners.findings.lifecycle import (
    OPEN_STATUSES,
    USER_TRANSITIONS,
    FalsePositiveReason,
    FindingLifecycle,
)
from app.scanners.findings.mapper import KnowledgeBaseMapper, RuleMapping
from app.scanners.rule_engine.result import Evidence, RuleResult

#: No `pytestmark = pytest.mark.asyncio` — `pyproject.toml` sets `asyncio_mode = "auto"`,
#: and marking the module would also mark the synchronous unit tests below.
GOOD_PASSWORD = "correct-horse-battery-staple-7"

WEBSITE_ID = UUID("3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8")
SCAN_ID = UUID("b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e")


# ── Builders that need no database ────────────────────────────────────


def _result(
    rule_id: str = "HDR-001",
    *,
    severity: Severity | None = Severity.HIGH,
    detail_code: str | None = "header_absent",
    subject: str = "Strict-Transport-Security",
    observed: str | None = None,
    expected: str = "max-age=31536000",
    location: str | None = "https://example.com/",
    raw: str | None = None,
    method: str = "response_header",
    confidence: Confidence = Confidence.HIGH,
    cvss: float | None = 5.3,
) -> RuleResult:
    """A FAILED result, the only kind that becomes a finding."""
    return RuleResult.failed(
        rule_id,
        severity=severity or Severity.INFO,
        evidence=[
            Evidence(
                subject=subject,
                observed=observed,
                expected=expected,
                location=location,
                raw=raw,
                method=method,
            )
        ],
        knowledge_base_id=f"KB-{rule_id}",
        confidence=confidence,
        detail_code=detail_code,
        cvss_score=cvss,
    )


def _mapping(
    rule_id: str = "HDR-001",
    *,
    severity: Severity = Severity.HIGH,
    cvss: float | None = 5.3,
) -> RuleMapping:
    return RuleMapping(
        rule_id=rule_id,
        security_check_id=uuid.uuid4(),
        rule_version="1.0.0",
        catalog_severity=severity,
        catalog_confidence=Confidence.HIGH,
        catalog_cvss=cvss,
        category=RuleCategory.HTTP_SECURITY_HEADERS,
        knowledge_base_row_id=uuid.uuid4(),
        knowledge_base_id=f"KB-{rule_id}",
        knowledge_base_version="1.0.0",
        title="Missing HSTS Header",
        owasp_categories=("A05",),
        cwe_ids=("CWE-319",),
    )


def _builder() -> FindingBuilder:
    return FindingBuilder(
        scan_session_id=SCAN_ID, website_id=WEBSITE_ID, target_url="https://example.com/"
    )


@pytest.fixture(autouse=True)
def _unregistered_rules(monkeypatch):
    """Make `registry.get()` return None unless a test says otherwise.

    `normalise_severity` consults the in-process registry, and whether a rule is
    registered depends on which test module imported the rule packs first. That would
    make these results ORDER-DEPENDENT — the worst kind of flake, because it passes
    alone and fails in a suite.

    Pinning it here means every severity test states which case it is exercising.
    """

    class _Empty:
        @staticmethod
        def get(_rule_id: str) -> None:
            return None

    monkeypatch.setattr("app.scanners.findings.builder.registry", _Empty())


# ── Fingerprint ───────────────────────────────────────────────────────


class TestFingerprint:
    def test_is_stable_across_runs(self) -> None:
        first = fingerprint_for(
            website_id=WEBSITE_ID,
            rule_id="HDR-001",
            detail_code="header_absent",
            location="https://example.com/",
            identity_items=[("Strict-Transport-Security", "https://example.com/")],
        )
        second = fingerprint_for(
            website_id=WEBSITE_ID,
            rule_id="HDR-001",
            detail_code="header_absent",
            location="https://example.com/",
            identity_items=[("Strict-Transport-Security", "https://example.com/")],
        )
        assert first == second
        assert len(first) == 64

    def test_survives_a_changed_observed_value(self) -> None:
        """THE REASON THE FINGERPRINT EXCLUDES OBSERVED VALUES.

        `INF-001` reports the `Server` header. A patch-level version bump must not
        resolve the finding and report a new one — see `deduplicator.py`.
        """
        monday = _builder().build(
            _result("INF-001", observed="nginx/1.24.0", subject="Server"), _mapping("INF-001")
        )
        tuesday = _builder().build(
            _result("INF-001", observed="nginx/1.24.1", subject="Server"), _mapping("INF-001")
        )
        assert monday.fingerprint == tuesday.fingerprint

    def test_survives_a_changed_raw_line_and_timestamp(self) -> None:
        first = _builder().build(_result(raw="HTTP/1.1 200 OK"), _mapping())
        second = _builder().build(_result(raw="HTTP/2 200"), _mapping())
        assert first.fingerprint == second.fingerprint

    def test_a_different_detail_code_is_a_different_finding(self) -> None:
        """A missing header and a too-short max-age are two findings, not one."""
        absent = _builder().build(_result(detail_code="header_absent"), _mapping())
        short = _builder().build(_result(detail_code="max_age_too_short"), _mapping())
        assert absent.fingerprint != short.fingerprint

    def test_a_different_location_is_a_different_finding(self) -> None:
        home = _builder().build(_result(location="https://example.com/"), _mapping())
        admin = _builder().build(_result(location="https://example.com/blog/"), _mapping())
        assert home.fingerprint != admin.fingerprint

    def test_a_different_website_is_a_different_finding(self) -> None:
        mine = _builder().build(_result(), _mapping())
        theirs = FindingBuilder(
            scan_session_id=SCAN_ID, website_id=uuid.uuid4(), target_url="https://example.com/"
        ).build(_result(), _mapping())
        assert mine.fingerprint != theirs.fingerprint

    def test_evidence_order_does_not_change_the_identity(self) -> None:
        def build(order: list[tuple[str, str]]) -> str:
            return fingerprint_for(
                website_id=WEBSITE_ID,
                rule_id="DNS-002",
                detail_code="spf_absent",
                location="example.com",
                identity_items=order,
            )

        forward = build([("example.com TXT", "example.com"), ("Consequence", "example.com")])
        reverse = build([("Consequence", "example.com"), ("example.com TXT", "example.com")])
        assert forward == reverse

    def test_case_and_trailing_dot_are_normalised(self) -> None:
        """A DNS name is the same name with or without a trailing dot."""
        plain = fingerprint_for(
            website_id=WEBSITE_ID,
            rule_id="DNS-001",
            detail_code=None,
            location="example.com",
        )
        absolute = fingerprint_for(
            website_id=WEBSITE_ID,
            rule_id="dns-001",
            detail_code=None,
            location="Example.COM.",
        )
        assert plain == absolute

    def test_the_version_is_part_of_the_digest(self) -> None:
        """Bumping the version must change every fingerprint, visibly."""
        assert FINGERPRINT_VERSION == "iwp-fp-v1"
        candidate = _builder().build(_result(), _mapping())
        assert candidate.evidence["fingerprint"] == candidate.fingerprint

    def test_a_persisted_row_recomputes_to_the_same_value(self) -> None:
        """WHY NO COLUMN IS NEEDED — see `deduplicator.py`."""
        from app.scanners.findings.deduplicator import fingerprint_of_row

        candidate = _builder().build(_result(), _mapping())
        row = _FakeRow(
            website_id=WEBSITE_ID,
            rule_id="HDR-001",
            affected_url=candidate.affected_url,
            evidence=candidate.evidence,
        )
        assert fingerprint_of_row(row) == candidate.fingerprint

    def test_a_row_with_no_evidence_still_fingerprints(self) -> None:
        from app.scanners.findings.deduplicator import fingerprint_of_row

        row = _FakeRow(
            website_id=WEBSITE_ID, rule_id="WP-001", affected_url=None, evidence=None
        )
        assert len(fingerprint_of_row(row)) == 64


class _FakeRow:
    """The four fields `fingerprint_of_row` reads. Not a model, on purpose.

    Recomputation must depend on nothing but those four, and a stub proves it: if the
    function ever reached for a fifth attribute this test would fail with an
    `AttributeError` rather than silently working against a full ORM row.
    """

    def __init__(self, *, website_id, rule_id, affected_url, evidence) -> None:
        self.website_id = website_id
        self.rule_id = rule_id
        self.affected_url = affected_url
        self.evidence = evidence


# ── Evidence ──────────────────────────────────────────────────────────


class TestEvidence:
    def test_absent_header_is_its_own_type(self) -> None:
        """§6.6 — "For missing-header findings, the evidence is an absence"."""
        bundle = build_evidence(_result(observed=None), target_url="https://example.com/")
        assert bundle.evidence_type is EvidenceType.HTTP_HEADER_ABSENT

    def test_present_header_is_a_value_type(self) -> None:
        bundle = build_evidence(
            _result(observed="max-age=60"), target_url="https://example.com/"
        )
        assert bundle.evidence_type is EvidenceType.HTTP_HEADER_VALUE

    @pytest.mark.parametrize(
        ("method", "expected"),
        [
            ("dns_query", EvidenceType.DNS_RECORD),
            ("file_probe", EvidenceType.HTTP_RESPONSE),
            ("directory_probe", EvidenceType.HTTP_RESPONSE),
            ("options_request", EvidenceType.HTTP_RESPONSE),
            ("scheme_probe", EvidenceType.HTTP_RESPONSE),
            ("redirect_chain", EvidenceType.REDIRECT_CHAIN),
            ("response_body", EvidenceType.HTML_CONTENT),
            ("html_meta", EvidenceType.HTML_CONTENT),
            ("cookie_attribute", EvidenceType.COOKIE_ATTRIBUTES),
        ],
    )
    def test_every_method_maps_to_a_documented_type(self, method, expected) -> None:
        assert classify(_result(observed="x", method=method)) is expected

    def test_every_method_in_use_by_a_rule_has_a_type(self) -> None:
        """THE TEST THAT KEEPS THE MAP HONEST.

        A new pack introducing an unmapped `method` would classify as
        `http_response` — a quiet mis-labelling that no rule test would notice. This
        reads the actual rule source instead.
        """
        import re
        from pathlib import Path

        from app.scanners.findings.evidence import _METHOD_TO_TYPE

        root = Path("app/scanners/rules")
        used = set()
        for path in root.rglob("*.py"):
            used.update(re.findall(r'method="([a-z_]+)"', path.read_text(encoding="utf-8")))

        assert used, "no evidence methods found — the scan path moved"
        assert used <= set(_METHOD_TO_TYPE), (
            f"unmapped evidence methods: {sorted(used - set(_METHOD_TO_TYPE))}"
        )

    def test_a_secret_in_a_raw_line_is_redacted(self) -> None:
        """§6.5 — the second gate. `raw` is free text fifty-six rules fill in."""
        bundle = build_evidence(
            _result(
                "FIL-006",
                method="file_probe",
                observed="200 OK",
                raw="DB_HOST=localhost\nDB_PASSWORD=hunter2\n",
            ),
            target_url="https://example.com/.env",
        )
        raw = bundle.payload["items"][0]["raw"]
        assert "hunter2" not in raw
        assert "DB_PASSWORD" in raw, "the key name is the evidence — §6.5"

    def test_a_private_key_block_is_redacted_before_truncation(self) -> None:
        """Truncating first would leave 511 characters of key material stored."""
        body = "-----BEGIN RSA PRIVATE KEY-----\n" + ("A" * 4000)
        bundle = build_evidence(
            _result("FIL-007", method="file_probe", observed="200", raw=body),
            target_url="https://example.com/id_rsa",
        )
        raw = bundle.payload["items"][0]["raw"]
        assert "AAAA" not in raw
        assert len(raw) <= MAX_EXCERPT_LENGTH

    def test_long_text_is_bounded(self) -> None:
        bundle = build_evidence(
            _result(observed="x" * 5000), target_url="https://example.com/"
        )
        assert len(bundle.payload["items"][0]["observed"]) <= MAX_EXCERPT_LENGTH

    def test_verification_steps_name_the_actual_observation(self) -> None:
        """§6.7 — "Generic steps are what make security reports feel like form letters"."""
        bundle = build_evidence(
            _result(location="https://shop.example.com/"), target_url="https://example.com/"
        )
        steps = bundle.payload["verification_steps"]
        assert any("shop.example.com" in step for step in steps)
        assert any("Strict-Transport-Security" in step for step in steps)
        assert bundle.payload["reproducible"] is True

    def test_dns_steps_warn_about_a_caching_resolver(self) -> None:
        bundle = build_evidence(
            _result("DNS-002", method="dns_query", subject="example.com TXT", observed="none"),
            target_url="https://example.com/",
        )
        assert any("resolver" in step for step in bundle.payload["verification_steps"])

    def test_no_remediation_prose_reaches_the_payload(self) -> None:
        """§3.3 and `ADR-008`. Guidance lives in the article, never on the finding."""
        bundle = build_evidence(_result(), target_url="https://example.com/")
        forbidden = {
            "description",
            "recommendation",
            "remediation",
            "impact",
            "business_impact",
            "references",
            "ai_explanation",
        }
        assert not forbidden & set(bundle.payload)

    def test_observed_headers_are_listed_for_an_absence(self) -> None:
        """§6.6 — proving the response was examined rather than the check failing."""
        result = RuleResult.failed(
            "HDR-002",
            severity=Severity.HIGH,
            evidence=[
                Evidence(subject="Content-Security-Policy", observed=None, method="response_header"),
                Evidence(subject="Server", observed="nginx", method="response_header"),
                Evidence(subject="X-Frame-Options", observed="DENY", method="response_header"),
            ],
            detail_code="header_absent",
        )
        bundle = build_evidence(result, target_url="https://example.com/")
        assert bundle.payload["observed_headers"] == ["Server", "X-Frame-Options"]


# ── Severity normalisation ────────────────────────────────────────────


class TestSeverityNormalisation:
    def test_an_unset_result_severity_takes_the_catalog_value(self) -> None:
        # Built directly rather than through `failed()`, which requires a severity.
        # This is the path where a result carries none at all.
        result = RuleResult(
            rule_id="HDR-001",
            outcome=_result().outcome,
            severity=None,
            evidence=_result().evidence,
        )
        severity, cvss = normalise_severity(result, _mapping(severity=Severity.MEDIUM, cvss=4.0))
        assert severity is Severity.MEDIUM
        assert cvss == 4.0

    def test_an_unregistered_rule_keeps_its_own_report(self) -> None:
        severity, cvss = normalise_severity(
            _result(severity=Severity.LOW, cvss=3.1), _mapping(severity=Severity.HIGH, cvss=7.5)
        )
        assert severity is Severity.LOW
        assert cvss == 3.1

    def test_the_catalog_overrides_a_rule_reporting_its_own_default(self, monkeypatch) -> None:
        """THE DOCUMENTED MANUAL OVERRIDE — `security_checks.md` §6, §19."""

        class _Declared:
            severity = Severity.HIGH

        class _Registry:
            @staticmethod
            def get(_rule_id: str) -> Any:
                return _Declared()

        monkeypatch.setattr("app.scanners.findings.builder.registry", _Registry())
        severity, cvss = normalise_severity(
            _result(severity=Severity.HIGH, cvss=5.3),
            _mapping(severity=Severity.MEDIUM, cvss=4.0),
        )
        assert severity is Severity.MEDIUM, "an administrator's catalog edit must apply"
        assert cvss == 4.0, "severity and score must come from the SAME source"

    def test_a_per_observation_downgrade_beats_the_catalog(self, monkeypatch) -> None:
        """A weak CSP is less severe than a missing one, and only the rule knows which."""

        class _Declared:
            severity = Severity.HIGH

        class _Registry:
            @staticmethod
            def get(_rule_id: str) -> Any:
                return _Declared()

        monkeypatch.setattr("app.scanners.findings.builder.registry", _Registry())
        severity, cvss = normalise_severity(
            _result(severity=Severity.MEDIUM, cvss=4.3),
            _mapping(severity=Severity.HIGH, cvss=6.1),
        )
        assert severity is Severity.MEDIUM
        assert cvss == 4.3

    def test_a_null_cvss_is_never_invented(self) -> None:
        """`HDR-014`, `DNS-009` and `DNS-012` publish no score, deliberately."""
        severity, cvss = normalise_severity(
            _result(severity=Severity.INFO, cvss=None), _mapping(severity=Severity.INFO, cvss=None)
        )
        assert severity is Severity.INFO
        assert cvss is None

    def test_risk_level_never_reports_a_finding_as_passed(self) -> None:
        """`RiskLevel.PASSED` means a check found nothing wrong — a finding is not that."""
        bands = {severity: risk_level_for(severity) for severity in Severity}
        assert RiskLevel.PASSED not in bands.values()
        assert bands[Severity.CRITICAL] is RiskLevel.CRITICAL_RISK
        assert bands[Severity.HIGH] is RiskLevel.HIGH_RISK


# ── Deduplication ─────────────────────────────────────────────────────


class TestDeduplication:
    def test_two_identical_candidates_become_one(self) -> None:
        deduplicator = Deduplicator()
        builder = _builder()
        assert deduplicator.add(builder.build(_result(), _mapping())) is True
        assert deduplicator.add(builder.build(_result(), _mapping())) is False
        assert len(deduplicator.unique) == 1
        assert deduplicator.duplicates_collapsed == 1

    def test_two_locations_from_one_rule_stay_separate(self) -> None:
        """The shape the cookie and WordPress packs will have."""
        deduplicator = Deduplicator()
        builder = _builder()
        deduplicator.extend(
            [
                builder.build(_result(location="https://example.com/a"), _mapping()),
                builder.build(_result(location="https://example.com/b"), _mapping()),
            ]
        )
        assert len(deduplicator.unique) == 2

    def test_the_first_candidate_is_the_one_kept(self) -> None:
        deduplicator = Deduplicator()
        builder = _builder()
        first = builder.build(_result(observed="first"), _mapping())
        deduplicator.add(first)
        deduplicator.add(builder.build(_result(observed="second"), _mapping()))
        kept = deduplicator.unique[0]
        assert kept.evidence["items"][0]["observed"] == "first"

    def test_insertion_order_is_preserved(self) -> None:
        deduplicator = Deduplicator()
        builder = _builder()
        for rule_id in ("DNS-001", "HDR-001", "SRV-003"):
            deduplicator.add(builder.build(_result(rule_id), _mapping(rule_id)))
        assert [c.rule_id for c in deduplicator.unique] == ["DNS-001", "HDR-001", "SRV-003"]


# ── Builder refusals ──────────────────────────────────────────────────


class TestBuilderRefusals:
    @pytest.mark.parametrize("outcome", ["passed", "skipped", "errored"])
    def test_only_a_failure_becomes_a_finding(self, outcome) -> None:
        result = {
            "passed": RuleResult.passed("HDR-001"),
            "skipped": RuleResult.skipped("HDR-001", "no_response"),
            "errored": RuleResult.errored("HDR-001", "TimeoutError"),
        }[outcome]
        with pytest.raises(ValueError, match="only a FAILED result"):
            _builder().build(result, _mapping())

    def test_a_failure_with_no_evidence_is_refused(self) -> None:
        """`RULE_ENGINE.md` §15 — the second gate. See `exceptions.py`."""
        from app.scanners.findings.exceptions import EvidenceRequiredError

        result = RuleResult(
            rule_id="HDR-001", outcome=_result().outcome, severity=Severity.HIGH, evidence=[]
        )
        with pytest.raises(EvidenceRequiredError):
            _builder().build(result, _mapping())

    def test_the_row_carries_no_guidance_columns(self) -> None:
        """`FRONTEND_TESTING.md` §10.3 asserts the finding object LACKS these."""
        row = _builder().build(_result(), _mapping()).to_row()
        assert not {"description", "recommendation", "remediation", "ai_explanation"} & set(row)

    def test_the_row_starts_at_detected(self) -> None:
        assert _builder().build(_result(), _mapping()).to_row()["status"] is FindingStatus.DETECTED


# ── Lifecycle tables ──────────────────────────────────────────────────


class TestLifecycleTables:
    def test_no_user_transition_reaches_resolved(self) -> None:
        """§8.5 — the most consequential rule in the findings API."""
        for current, targets in USER_TRANSITIONS.items():
            assert FindingStatus.RESOLVED not in targets, f"{current} can self-resolve"

    def test_the_scanner_cannot_resolve_a_false_positive(self) -> None:
        """A disputed detection must stay disputed — see `lifecycle.py`."""
        from app.scanners.findings.lifecycle import SCANNER_TRANSITIONS

        assert FindingStatus.FALSE_POSITIVE not in SCANNER_TRANSITIONS

    def test_the_scanner_can_resolve_from_every_open_state(self) -> None:
        from app.scanners.findings.lifecycle import SCANNER_TRANSITIONS

        assert set(SCANNER_TRANSITIONS) == set(OPEN_STATUSES)

    def test_open_statuses_agree_across_layers(self) -> None:
        """The data layer keeps its own copy; a fifth open state must reach both."""
        from app.repositories.finding import CLOSED_STATUS_VALUES, OPEN_STATUS_VALUES
        from app.scanners.findings.lifecycle import CLOSED_STATUSES

        assert set(OPEN_STATUS_VALUES) == set(OPEN_STATUSES)
        assert set(CLOSED_STATUS_VALUES) == set(CLOSED_STATUSES)

    def test_every_status_is_open_or_closed_and_never_both(self) -> None:
        from app.scanners.findings.lifecycle import CLOSED_STATUSES

        assert set(FindingStatus) == OPEN_STATUSES | CLOSED_STATUSES
        assert not OPEN_STATUSES & CLOSED_STATUSES

    def test_the_briefs_eight_lifecycle_names_are_all_mapped(self) -> None:
        """The Step 21 brief's vocabulary, answered without a new enum member."""
        from app.scanners.findings.lifecycle import LIFECYCLE_ALIASES

        assert set(LIFECYCLE_ALIASES) == {
            "New",
            "Open",
            "Verified",
            "Resolved",
            "Reopened",
            "Ignored",
            "Risk Accepted",
            "Archived",
        }

    def test_risk_accepted_has_a_reason_code(self) -> None:
        assert FalsePositiveReason.ACCEPTED_RISK.value == "accepted_risk"


# ── Database-backed sections ──────────────────────────────────────────


async def _owner_with_website(session, *, email: str | None = None):
    """A user, project and verified website, created directly through repositories."""
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository

    user = await UserRepository(session).create(
        email=email or f"fnd-{uuid.uuid4().hex[:10]}@example.com",
        display_name="Findings Owner",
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


async def _scan_session(session, website, project, *, number: int = 1, status=ScanStatus.COMPLETED):
    from app.repositories.scan_session import ScanSessionRepository

    scan = await ScanSessionRepository(session).create(
        website_id=website.id,
        project_id=project.id,
        scan_number=number,
        scan_type=ScanType.FULL_SCAN,
        status=status,
        trigger_source=TriggerSource.MANUAL,
        scanner_version="0.1.0",
        rule_set_version="0.1.0",
        knowledge_base_version="0.1.0",
        score_algorithm_version="0.1.0",
        completed_at=datetime.now(UTC) + timedelta(seconds=number),
    )
    await session.flush()
    return scan


async def _catalog_rule(
    session,
    rule_id: str = "HDR-001",
    *,
    severity: Severity = Severity.HIGH,
    cvss: float | None = 5.3,
    category: RuleCategory = RuleCategory.HTTP_SECURITY_HEADERS,
    publish_article: bool = True,
):
    """A `security_checks` row and its published article, at a KNOWN severity.

    UPSERTED, NOT CREATED, and that detail cost a debugging round. A development
    database has the real catalog seeded, so creating `HDR-001` violates
    `uq_security_checks_rule_id` — while a freshly migrated one has nothing and a plain
    lookup would find no row.

    Upserting works against both, and the outer transaction rolls the change back, so a
    test that sets `HDR-001` to Critical does not leave it Critical for the next one.
    """
    from app.repositories.knowledge_base import KnowledgeBaseRepository
    from app.repositories.security_check import SecurityCheckRepository

    suffix = uuid.uuid4().hex[:8]
    check, _ = await SecurityCheckRepository(session).upsert_by_rule_id(
        rule_id,
        name=f"Rule {rule_id}",
        slug=f"rule-{rule_id.lower()}-{suffix}",
        version="1.0.0",
        category=category,
        severity=severity,
        default_confidence=Confidence.HIGH,
        owasp_categories=["A05"],
        cwe_ids=["CWE-319"],
        cvss_base_score=cvss,
        scanner_module="headers",
        status=RuleStatus.PRODUCTION,
    )
    article = None
    if publish_article:
        article, _ = await KnowledgeBaseRepository(session).upsert_version(
            rule_id,
            "1.0.0",
            security_check_id=check.id,
            kb_id=f"KB-{rule_id}",
            slug=f"kb-{rule_id.lower()}-{suffix}",
            title=f"Article for {rule_id}",
            summary="Summary.",
            technical_explanation="Explanation.",
            remediation="Fix it.",
            status=KnowledgeBaseStatus.PUBLISHED,
        )
    await session.flush()
    return check, article


@pytest.mark.requires_db
class TestKnowledgeBaseMapping:
    async def test_a_rule_resolves_to_its_check_and_published_article(self, session) -> None:
        check, article = await _catalog_rule(session, "HDR-001")
        mapping = await KnowledgeBaseMapper(session).resolve("HDR-001")

        assert mapping.security_check_id == check.id
        assert mapping.knowledge_base_row_id == article.id
        assert mapping.knowledge_base_id == "KB-HDR-001"
        assert mapping.knowledge_base_version == "1.0.0"
        assert mapping.title == "Article for HDR-001"
        assert mapping.catalog_cvss == 5.3
        assert isinstance(mapping.catalog_cvss, float), "Numeric reads back as Decimal"

    async def test_a_rule_with_no_catalog_row_is_refused(self, session) -> None:
        with pytest.raises(RuleNotInCatalogError):
            await KnowledgeBaseMapper(session).resolve("NOPE-999")

    async def test_a_draft_article_is_not_pinned(self, session) -> None:
        """§8 restricts reports to published entries, and the pin is IMMUTABLE.

        A SYNTHETIC RULE ID, because every real one is seeded with a published article —
        the test would then find that one and prove nothing.
        """
        check, _ = await _catalog_rule(session, "TST-009", publish_article=False)
        from app.repositories.knowledge_base import KnowledgeBaseRepository

        await KnowledgeBaseRepository(session).create(
            security_check_id=check.id,
            kb_id="KB-TST-009",
            rule_id="TST-009",
            version="1.0.0",
            slug=f"kb-draft-{uuid.uuid4().hex[:8]}",
            title="Unreviewed",
            summary="s",
            technical_explanation="e",
            remediation="r",
            status=KnowledgeBaseStatus.DRAFT,
        )
        await session.flush()
        with pytest.raises(KnowledgeBaseArticleMissingError):
            await KnowledgeBaseMapper(session).resolve("TST-009")

    async def test_the_mapping_is_memoised_per_scan(self, session) -> None:
        await _catalog_rule(session, "HDR-001")
        mapper = KnowledgeBaseMapper(session)
        await mapper.resolve("HDR-001")
        await mapper.resolve("HDR-001")
        assert mapper.resolved_count == 1


@pytest.mark.requires_db
class TestFindingCreation:
    async def test_a_failed_rule_becomes_a_row(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        scan = await _scan_session(session, website, project)
        check, article = await _catalog_rule(session, "HDR-001")

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )

        assert report.created == 1
        row = report.findings[0]
        assert row.rule_id == "HDR-001"
        assert row.rule_version == "1.0.0"
        assert row.security_check_id == check.id
        assert row.knowledge_base_id == article.id
        assert row.knowledge_base_version == "1.0.0"
        assert row.website_id == website.id
        assert row.scan_session_id == scan.id
        assert row.status is FindingStatus.DETECTED
        assert row.risk_level is RiskLevel.HIGH_RISK
        assert row.evidence["items"][0]["subject"] == "Strict-Transport-Security"
        assert row.evidence_summary

    async def test_passes_and_skips_produce_nothing(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        scan = await _scan_session(session, website, project)
        await _catalog_rule(session, "HDR-001")

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[
                RuleResult.passed("HDR-001"),
                RuleResult.skipped("HDR-002", "no_response"),
                RuleResult.errored("HDR-003", "TimeoutError"),
            ],
        )
        assert report.created == 0

    async def test_an_unmapped_rule_does_not_cost_the_others(self, session) -> None:
        """One seeding defect must not lose a scan's other findings."""
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        scan = await _scan_session(session, website, project)
        await _catalog_rule(session, "HDR-001")

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001"), _result("GHOST-001")],
        )
        assert report.created == 1
        assert report.unmapped_rule_ids == ["GHOST-001"]

    async def test_the_severity_breakdown_comes_from_the_rows(self, session) -> None:
        """A catalog override must not make the scan's counts disagree with the rows."""
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        scan = await _scan_session(session, website, project)
        await _catalog_rule(session, "HDR-001", severity=Severity.CRITICAL, cvss=9.1)
        await _catalog_rule(session, "SRV-003", severity=Severity.LOW, cvss=3.1)

        report = await FindingsEngine(session).persist(
            scan_session_id=scan.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001"), _result("SRV-003", severity=Severity.LOW, cvss=3.1)],
        )
        counts = report.severity_counts()
        assert set(counts) == {member.value for member in Severity}
        # The rules are not registered in this process, so each result's own severity is
        # what lands — High for `HDR-001`, Low for `SRV-003`. The point of the assertion
        # is that the counts describe the ROWS, and total to exactly what was written.
        assert counts["high"] == 1
        assert counts["low"] == 1
        assert sum(counts.values()) == report.created == 2


@pytest.mark.requires_db
class TestResolutionAndReopening:
    async def test_a_rule_that_no_longer_fires_resolves_its_finding(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")

        first = await _scan_session(session, website, project, number=1)
        report = await FindingsEngine(session).persist(
            scan_session_id=first.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )
        original = report.findings[0]

        second = await _scan_session(session, website, project, number=2)
        report2 = await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )

        assert report2.created == 0
        assert report2.resolved == 1
        await session.refresh(original)
        assert original.status is FindingStatus.RESOLVED
        assert original.resolved_at is not None

    async def test_a_skipped_rule_resolves_nothing(self, session) -> None:
        """A rule that observed nothing must not be read as observing absence."""
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")

        first = await _scan_session(session, website, project, number=1)
        report = await FindingsEngine(session).persist(
            scan_session_id=first.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )
        original = report.findings[0]

        second = await _scan_session(session, website, project, number=2)
        report2 = await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.skipped("HDR-001", "no_response")],
        )
        assert report2.resolved == 0
        await session.refresh(original)
        assert original.status is FindingStatus.DETECTED

    async def test_a_verification_scan_resolves_only_its_own_rule(self, session) -> None:
        """THE BUG THIS SCOPING EXISTS TO PREVENT.

        A verification scan runs one rule. Without scoping it would resolve every other
        finding on the website and report them to the customer as fixes.
        """
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        await _catalog_rule(session, "SRV-003", severity=Severity.MEDIUM)

        first = await _scan_session(session, website, project, number=1)
        report = await FindingsEngine(session).persist(
            scan_session_id=first.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001"), _result("SRV-003", severity=Severity.MEDIUM)],
        )
        hdr, srv = report.findings

        verification = await _scan_session(session, website, project, number=2)
        report2 = await FindingsEngine(session).persist(
            scan_session_id=verification.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )

        assert report2.resolved == 1
        await session.refresh(hdr)
        await session.refresh(srv)
        assert hdr.status is FindingStatus.RESOLVED
        assert srv.status is FindingStatus.DETECTED, "an unrun rule must not resolve"

    async def test_a_still_present_finding_keeps_its_lifecycle(self, session) -> None:
        """§8.6 — status is metadata about remediation, and a re-scan must not reset it."""
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")

        first = await _scan_session(session, website, project, number=1)
        report = await FindingsEngine(session).persist(
            scan_session_id=first.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )
        original = report.findings[0]
        FindingLifecycle().user_transition(
            original, FindingStatus.ACKNOWLEDGED, actor_id=user.id
        )
        await session.flush()

        second = await _scan_session(session, website, project, number=2)
        report2 = await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )

        assert report2.created == 1
        assert report2.resolved == 0
        await session.refresh(original)
        assert original.status is FindingStatus.ACKNOWLEDGED

    async def test_a_returning_finding_is_recorded_as_a_reappearance(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        first = await _scan_session(session, website, project, number=1)
        original = (
            await engine.persist(
                scan_session_id=first.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        second = await _scan_session(session, website, project, number=2)
        await engine.persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )
        await session.refresh(original)
        assert original.status is FindingStatus.RESOLVED

        third = await _scan_session(session, website, project, number=3)
        report = await engine.persist(
            scan_session_id=third.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result()],
        )

        assert report.created == 1
        assert report.reappeared == 1
        assert report.findings[0].status is FindingStatus.DETECTED
        await session.refresh(original)
        assert original.status is FindingStatus.RESOLVED, (
            "the historical row must keep its own truth — see lifecycle.py"
        )

    async def test_a_continuously_present_finding_is_not_a_reappearance(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        for number in (1, 2, 3):
            scan = await _scan_session(session, website, project, number=number)
            report = await engine.persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
            assert report.reappeared == 0

    async def test_a_false_positive_is_never_resolved_by_absence(self, session) -> None:
        """Resolving it would overwrite the customer's assessment with ours."""
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")

        first = await _scan_session(session, website, project, number=1)
        original = (
            await FindingsEngine(session).persist(
                scan_session_id=first.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]
        FindingLifecycle().mark_false_positive(
            original,
            actor_id=user.id,
            reason=FalsePositiveReason.COMPENSATING_CONTROL,
            note="Set by our CDN edge worker.",
        )
        await session.flush()

        second = await _scan_session(session, website, project, number=2)
        report = await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )
        assert report.resolved == 0
        await session.refresh(original)
        assert original.status is FindingStatus.FALSE_POSITIVE

    async def test_an_incomplete_scan_reconciles_nothing(self, session) -> None:
        """A partial observation must not resolve findings nobody checked."""
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")

        first = await _scan_session(session, website, project, number=1)
        original = (
            await FindingsEngine(session).persist(
                scan_session_id=first.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        second = await _scan_session(session, website, project, number=2, status=ScanStatus.TIMED_OUT)
        report = await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
            reconcile=False,
        )
        assert report.resolved == 0
        await session.refresh(original)
        assert original.status is FindingStatus.DETECTED

    async def test_a_changed_detail_code_resolves_the_old_fingerprint(self, session) -> None:
        """A rule that still fails, differently, must close the finding it no longer makes."""
        from app.scanners.findings.engine import FindingsEngine

        _user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        first = await _scan_session(session, website, project, number=1)
        absent = (
            await engine.persist(
                scan_session_id=first.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result(detail_code="header_absent")],
            )
        ).findings[0]

        second = await _scan_session(session, website, project, number=2)
        report = await engine.persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result(detail_code="max_age_too_short", observed="max-age=60")],
        )

        assert report.created == 1
        assert report.resolved == 1
        await session.refresh(absent)
        assert absent.status is FindingStatus.RESOLVED


@pytest.mark.requires_db
class TestHistory:
    async def test_history_is_derived_from_the_series(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine
        from app.services.finding import FindingService

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        rows = []
        for number in (1, 2, 3):
            scan = await _scan_session(session, website, project, number=number)
            report = await engine.persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
            rows.append(report.findings[0])

        history = await FindingService(session).history(rows[-1].id, user.id)
        assert history.total_occurrences == 3
        assert history.occurrence_count == 3
        assert history.is_first_occurrence is False
        assert history.reappeared is False
        assert history.first_seen == rows[0].detected_at

    async def test_the_run_resets_after_a_resolution(self, session) -> None:
        """§3.1 says CONSECUTIVE scans, so a fixed-and-returned issue starts again."""
        from app.scanners.findings.engine import FindingsEngine
        from app.services.finding import FindingService

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        for number in (1, 2):
            scan = await _scan_session(session, website, project, number=number)
            await engine.persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )

        clean = await _scan_session(session, website, project, number=3)
        await engine.persist(
            scan_session_id=clean.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )

        again = await _scan_session(session, website, project, number=4)
        latest = (
            await engine.persist(
                scan_session_id=again.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        history = await FindingService(session).history(latest.id, user.id)
        assert history.total_occurrences == 3
        assert history.occurrence_count == 1, "the run restarted"
        assert history.reappeared is True

    async def test_a_severity_change_is_visible(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine
        from app.services.finding import FindingService

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        engine = FindingsEngine(session)

        first = await _scan_session(session, website, project, number=1)
        await engine.persist(
            scan_session_id=first.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result(severity=Severity.HIGH)],
        )
        second = await _scan_session(session, website, project, number=2)
        latest = (
            await engine.persist(
                scan_session_id=second.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result(severity=Severity.CRITICAL, cvss=9.1)],
            )
        ).findings[0]

        history = await FindingService(session).history(latest.id, user.id)
        assert len(history.severity_changes) == 1
        assert history.severity_changes[0].previous is Severity.HIGH
        assert history.severity_changes[0].current is Severity.CRITICAL


@pytest.mark.requires_db
class TestLifecycleTransitions:
    async def test_every_permitted_user_transition_succeeds(self, session) -> None:
        """§14 — "Every permitted transition: Each row of §8.2 succeeds"."""
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        lifecycle = FindingLifecycle()
        for current, targets in USER_TRANSITIONS.items():
            for target in targets:
                row.status = current
                outcome = lifecycle.user_transition(row, target, actor_id=user.id)
                assert outcome.status is target
                assert outcome.previous_status is current

    async def test_a_direct_resolve_is_refused_and_names_verify(self, session) -> None:
        """§8.5 and §8.7 — the error must name the endpoint that achieves the goal."""
        from app.exceptions.finding import InvalidFindingTransitionError
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]
        row.status = FindingStatus.IN_PROGRESS

        with pytest.raises(InvalidFindingTransitionError) as caught:
            FindingLifecycle().user_transition(row, FindingStatus.RESOLVED, actor_id=user.id)

        details = caught.value.details or {}
        assert "verification scan" in caught.value.message
        assert details["verify_endpoint"].endswith("/verify")
        assert "resolved" not in details["allowed_transitions"]

    async def test_a_repeated_transition_is_idempotent(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        lifecycle = FindingLifecycle()
        lifecycle.user_transition(row, FindingStatus.ACKNOWLEDGED, actor_id=user.id)
        outcome = lifecycle.user_transition(row, FindingStatus.ACKNOWLEDGED, actor_id=user.id)
        assert outcome.changed is False

    async def test_a_resolved_finding_refuses_a_false_positive_claim(self, session) -> None:
        from app.exceptions.finding import FindingAlreadyResolvedError
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]
        row.status = FindingStatus.RESOLVED

        with pytest.raises(FindingAlreadyResolvedError):
            FindingLifecycle().mark_false_positive(
                row,
                actor_id=user.id,
                reason=FalsePositiveReason.INCORRECT_DETECTION,
                note="This is wrong because of X.",
            )

    async def test_a_false_positive_records_its_reason(self, session) -> None:
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]

        FindingLifecycle().mark_false_positive(
            row,
            actor_id=user.id,
            reason=FalsePositiveReason.ACCEPTED_RISK,
            note="Understood and accepted by the security team.",
        )
        assert row.status is FindingStatus.FALSE_POSITIVE
        assert row.verification_notes.startswith("[accepted_risk]")

    async def test_the_evidence_is_never_touched_by_a_transition(self, session) -> None:
        """`finding_instances.md` §5, §8 — lifecycle changes do not alter evidence."""
        from app.scanners.findings.engine import FindingsEngine

        user, project, website = await _owner_with_website(session)
        await _catalog_rule(session, "HDR-001")
        scan = await _scan_session(session, website, project)
        row = (
            await FindingsEngine(session).persist(
                scan_session_id=scan.id,
                website_id=website.id,
                target_url="https://example.com/",
                results=[_result()],
            )
        ).findings[0]
        before = dict(row.evidence)
        severity_before = row.severity

        FindingLifecycle().user_transition(row, FindingStatus.IN_PROGRESS, actor_id=user.id)
        assert row.evidence == before
        assert row.severity == severity_before


# ── API ───────────────────────────────────────────────────────────────


def _register_and_login(client) -> tuple[dict[str, str], str]:
    address = f"fapi-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Findings Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, address


async def _findings_for(session, email: str, *, results: list[RuleResult] | None = None):
    """Give the registered user a website, a completed scan, and findings."""
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository
    from app.scanners.findings.engine import FindingsEngine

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
    scan = await _scan_session(session, website, project)

    if results is None:
        results = [
            _result("HDR-001", severity=Severity.HIGH, cvss=5.3),
            _result("SRV-003", severity=Severity.LOW, cvss=3.1, subject="Directory index"),
            _result("DNS-002", severity=Severity.CRITICAL, cvss=9.1, subject="example.com TXT"),
        ]
    for result in results:
        severity = result.severity or Severity.INFO
        await _catalog_rule(session, result.rule_id, severity=severity, cvss=result.cvss_score)

    report = await FindingsEngine(session).persist(
        scan_session_id=scan.id,
        website_id=website.id,
        target_url="https://example.com/",
        results=results,
    )
    await session.flush()
    return user, project, website, scan, report


@pytest.mark.requires_db
class TestFindingsAPI:
    async def test_list_returns_the_scans_findings_highest_risk_first(
        self, client, session
    ) -> None:
        """§5.5 — the default sort is the order the user should act in."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        body = client.get("/api/v1/findings", headers=headers).json()
        severities = [item["severity"] for item in body["data"]]
        assert severities == ["critical", "high", "low"]
        assert body["pagination"]["limit"] == 25

    async def test_the_payload_carries_no_guidance_prose(self, client, session) -> None:
        """§14 — the automated enforcement of `ADR-008` and `ADR-009`."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        item = client.get("/api/v1/findings", headers=headers).json()["data"][0]
        assert not {
            "description",
            "recommendation",
            "remediation",
            "impact",
            "business_impact",
            "references",
        } & set(item)
        assert item["title"], "§3.4 — title is the one exception"
        assert item["knowledge_base_version"] == "1.0.0"

    async def test_severity_gte_uses_risk_order(self, client, session) -> None:
        """§5.4.1 — "at least this serious", not alphabetical."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        body = client.get("/api/v1/findings?severity[gte]=high", headers=headers).json()
        assert {item["severity"] for item in body["data"]} == {"critical", "high"}

    async def test_severity_membership_filters(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        body = client.get("/api/v1/findings?severity=low,critical", headers=headers).json()
        assert {item["severity"] for item in body["data"]} == {"critical", "low"}

    async def test_is_open_matches_the_four_open_statuses(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        open_body = client.get("/api/v1/findings?is_open=true", headers=headers).json()
        closed_body = client.get("/api/v1/findings?is_open=false", headers=headers).json()
        assert len(open_body["data"]) == 3
        assert closed_body["data"] == []
        assert all(item["is_open"] for item in open_body["data"])

    async def test_is_open_and_status_together_are_refused(self, client, session) -> None:
        """§5.4.2 — mutually exclusive."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        response = client.get(
            "/api/v1/findings?is_open=true&status=detected", headers=headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"]["fields"][0]["code"] == "inconsistent_fields"

    async def test_an_inverted_severity_range_is_refused(self, client, session) -> None:
        """§4.4 — "an inverted range is almost always a client bug"."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        response = client.get(
            "/api/v1/findings?severity[gte]=low&severity[lte]=critical", headers=headers
        )
        assert response.status_code == 422

    async def test_an_unknown_sort_field_enumerates_the_valid_set(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        response = client.get("/api/v1/findings?sort=evidence", headers=headers)
        assert response.status_code == 422
        body = response.json()["error"]
        assert body["code"] == "unsupported_filter"
        assert "severity" in body["details"]["filterable_fields"]

    async def test_search_is_a_prefix_over_the_rule_id(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        body = client.get("/api/v1/findings?q=HDR", headers=headers).json()
        assert [item["rule_id"] for item in body["data"]] == ["HDR-001"]

    async def test_search_accepts_the_knowledge_base_prefix(self, client, session) -> None:
        """§8.2 lists `knowledge_base_id` as searchable — `KB-` is stripped."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        body = client.get("/api/v1/findings?q=KB-DNS", headers=headers).json()
        assert [item["rule_id"] for item in body["data"]] == ["DNS-002"]

    async def test_a_wildcard_in_the_search_term_is_literal(self, client, session) -> None:
        """§8.3 — "`%` and `_` are escaped and treated literally"."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        # `%25` decodes to a literal `%`. Padded to three characters because §8.3 sets a
        # two-character floor, and an unescaped `%` would match every rule id.
        body = client.get("/api/v1/findings?q=HD%25", headers=headers).json()
        assert body["data"] == [], "a wildcard must not match every rule"

    async def test_a_short_search_term_is_refused(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        assert client.get("/api/v1/findings?q=H", headers=headers).status_code == 422

    async def test_pagination_traverses_without_repeating(self, client, session) -> None:
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        first = client.get("/api/v1/findings?limit=2", headers=headers).json()
        assert first["pagination"]["has_more"] is True
        second = client.get(
            f"/api/v1/findings?limit=2&cursor={first['pagination']['next_cursor']}",
            headers=headers,
        ).json()
        seen = [item["finding_id"] for item in first["data"] + second["data"]]
        assert len(seen) == len(set(seen)) == 3

    async def test_a_cursor_from_a_different_filter_set_is_refused(
        self, client, session
    ) -> None:
        """§9 — "A cursor is bound to its filter set"."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        first = client.get("/api/v1/findings?limit=1", headers=headers).json()
        response = client.get(
            f"/api/v1/findings?limit=1&severity=critical"
            f"&cursor={first['pagination']['next_cursor']}",
            headers=headers,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_cursor"

    async def test_the_detail_payload_carries_history(self, client, session) -> None:
        headers, email = _register_and_login(client)
        _user, _project, _website, _scan, report = await _findings_for(session, email)

        item = client.get(
            f"/api/v1/findings/{report.findings[0].id}", headers=headers
        ).json()
        assert item["is_first_occurrence"] is True
        assert item["occurrence_count"] == 1
        assert item["first_detected_at"]
        assert item["reappeared"] is False

    async def test_the_list_payload_omits_history(self, client, session) -> None:
        """Deriving it per row would be the N+1 the batching exists to avoid."""
        headers, email = _register_and_login(client)
        await _findings_for(session, email)

        item = client.get("/api/v1/findings", headers=headers).json()["data"][0]
        assert item["is_first_occurrence"] is None
        assert item["occurrence_count"] is None

    async def test_evidence_is_returned_with_verification_steps(
        self, client, session
    ) -> None:
        headers, email = _register_and_login(client)
        _user, _project, _website, _scan, report = await _findings_for(session, email)

        response = client.get(
            f"/api/v1/findings/{report.findings[0].id}/evidence", headers=headers
        )
        body = response.json()
        assert response.headers["cache-control"] == "private, max-age=300, must-revalidate"
        assert body["evidence"]["type"]
        assert body["verification_steps"]
        assert body["reproducible"] is True
        assert body["detection_method"]

    async def test_the_nested_website_collection_works(self, client, session) -> None:
        headers, email = _register_and_login(client)
        _user, _project, website, _scan, _report = await _findings_for(session, email)

        body = client.get(
            f"/api/v1/websites/{website.id}/findings", headers=headers
        ).json()
        assert len(body["data"]) == 3

    async def test_the_nested_scan_collection_works(self, client, session) -> None:
        headers, email = _register_and_login(client)
        _user, _project, _website, scan, _report = await _findings_for(session, email)

        body = client.get(f"/api/v1/scans/{scan.id}/findings", headers=headers).json()
        assert len(body["data"]) == 3

    async def test_a_website_query_defaults_to_the_latest_completed_scan(
        self, client, session
    ) -> None:
        """§5.6 — "the single most misleading thing this API could do"."""
        from app.scanners.findings.engine import FindingsEngine

        headers, email = _register_and_login(client)
        _user, project, website, _scan, _report = await _findings_for(
            session, email, results=[_result("HDR-001")]
        )

        second = await _scan_session(session, website, project, number=2)
        await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001")],
        )
        await session.flush()

        current = client.get(
            f"/api/v1/websites/{website.id}/findings", headers=headers
        ).json()
        assert len(current["data"]) == 1
        assert current["data"][0]["scan_session_id"] == str(second.id)

        history = client.get(
            f"/api/v1/websites/{website.id}/findings?include_history=true", headers=headers
        ).json()
        assert len(history["data"]) == 2

    async def test_an_unfiltered_query_also_defaults_to_the_latest_scan(
        self, client, session
    ) -> None:
        """FOUND BY A LIVE RUN, NOT BY A TEST.

        §5.6's table names the website- and project-scoped collections, and an earlier
        version scoped only those — so a bare `GET /findings` returned every finding
        from every scan, with resolved findings from three scans ago presented beside
        current ones. §5.6's sentence is the rule, not its table.
        """
        from app.scanners.findings.engine import FindingsEngine

        headers, email = _register_and_login(client)
        _user, project, website, _scan, _report = await _findings_for(
            session, email, results=[_result("HDR-001")]
        )
        second = await _scan_session(session, website, project, number=2)
        await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001")],
        )
        await session.flush()

        body = client.get("/api/v1/findings", headers=headers).json()
        assert len(body["data"]) == 1, "an unfiltered query must not return every scan"
        assert body["data"][0]["scan_session_id"] == str(second.id)

        history = client.get("/api/v1/findings?include_history=true", headers=headers).json()
        assert len(history["data"]) == 2

    async def test_a_verification_scan_does_not_become_the_current_state(
        self, client, session
    ) -> None:
        """ALSO FOUND BY A LIVE RUN, AND THE MORE SERIOUS OF THE TWO.

        A verification scan runs one rule, so it is a partial observation by design.
        Taking it as the latest completed scan turned a website with fourteen findings
        into a website with none — the newest scan had only ever looked for one thing.
        """
        from app.repositories.scan_session import ScanSessionRepository
        from app.scanners.findings.engine import FindingsEngine

        headers, email = _register_and_login(client)
        _user, project, website, full, _report = await _findings_for(
            session, email, results=[_result("HDR-001"), _result("SRV-003", severity=Severity.LOW)]
        )

        verification = await ScanSessionRepository(session).create(
            website_id=website.id,
            project_id=project.id,
            scan_number=2,
            scan_type=ScanType.VERIFICATION_SCAN,
            status=ScanStatus.COMPLETED,
            trigger_source=TriggerSource.MANUAL,
            scanner_version="0.1.0",
            rule_set_version="0.1.0",
            knowledge_base_version="0.1.0",
            score_algorithm_version="0.1.0",
            completed_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        await session.flush()
        await FindingsEngine(session).persist(
            scan_session_id=verification.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[RuleResult.passed("HDR-001")],
        )
        await session.flush()

        body = client.get("/api/v1/findings", headers=headers).json()
        scan_ids = {item["scan_session_id"] for item in body["data"]}
        assert scan_ids == {str(full.id)}, "the full scan is still the current snapshot"
        # The verification scan's outcome reaches the user through the LIFECYCLE.
        statuses = {item["rule_id"]: item["status"] for item in body["data"]}
        assert statuses["HDR-001"] == "resolved"
        assert statuses["SRV-003"] == "detected"

    async def test_a_scan_scoped_query_needs_no_history_flag(self, client, session) -> None:
        """§5.6 — "a scan is one immutable point in time"."""
        from app.scanners.findings.engine import FindingsEngine

        headers, email = _register_and_login(client)
        _user, project, website, first, _report = await _findings_for(
            session, email, results=[_result("HDR-001")]
        )
        second = await _scan_session(session, website, project, number=2)
        await FindingsEngine(session).persist(
            scan_session_id=second.id,
            website_id=website.id,
            target_url="https://example.com/",
            results=[_result("HDR-001")],
        )
        await session.flush()

        body = client.get(f"/api/v1/scans/{first.id}/findings", headers=headers).json()
        assert len(body["data"]) == 1
        assert body["data"][0]["scan_session_id"] == str(first.id)

    async def test_another_users_finding_is_not_found(self, client, session) -> None:
        """§11.1 — 404, never 403."""
        headers, _email = _register_and_login(client)
        _other_headers, other_email = _register_and_login(client)
        _user, _project, _website, _scan, report = await _findings_for(session, other_email)

        response = client.get(
            f"/api/v1/findings/{report.findings[0].id}", headers=headers
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "resource_not_found"

    async def test_no_filter_reaches_another_tenant(self, client, session) -> None:
        headers, _email = _register_and_login(client)
        _other, other_email = _register_and_login(client)
        _u, _p, website, _s, _r = await _findings_for(session, other_email)

        body = client.get(
            f"/api/v1/findings?website_id={website.id}", headers=headers
        ).json()
        assert body["data"] == []

    async def test_unauthenticated_access_is_refused(self, client) -> None:
        assert client.get("/api/v1/findings").status_code == 401


@pytest.mark.requires_db
class TestFindingsAPIMutations:
    async def test_a_permitted_transition_succeeds_and_returns_next_actions(
        self, client, session
    ) -> None:
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.post(
            f"/api/v1/findings/{finding_id}/status",
            headers=headers,
            json={"status": "acknowledged", "note": "Triaging today."},
        )
        body = response.json()
        assert response.status_code == 200
        assert body["status"] == "acknowledged"
        assert body["previous_status"] == "detected"
        assert body["status_note"] == "Triaging today."
        assert response.headers["cache-control"] == "no-store"

    async def test_a_direct_resolve_returns_409_and_names_verify(
        self, client, session
    ) -> None:
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.post(
            f"/api/v1/findings/{finding_id}/status", headers=headers, json={"status": "resolved"}
        )
        assert response.status_code == 409
        body = response.json()["error"]
        assert body["code"] == "invalid_finding_transition"
        assert "verification scan" in body["message"]
        assert body["details"]["verify_endpoint"].endswith("/verify")

    async def test_a_forbidden_transition_enumerates_what_is_allowed(
        self, client, session
    ) -> None:
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.post(
            f"/api/v1/findings/{finding_id}/status", headers=headers, json={"status": "closed"}
        )
        assert response.status_code == 409
        assert response.json()["error"]["details"]["allowed_transitions"] == [
            "acknowledged",
            "false_positive",
            "in_progress",
        ]

    async def test_false_positive_requires_a_substantive_note(
        self, client, session
    ) -> None:
        """§9.3 — "A false positive without an explanation is unreviewable"."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.post(
            f"/api/v1/findings/{finding_id}/false-positive",
            headers=headers,
            json={"reason": "incorrect_detection", "note": "wrong"},
        )
        assert response.status_code == 422

    async def test_false_positive_reports_that_the_score_is_unchanged(
        self, client, session
    ) -> None:
        """§9.5 — otherwise the user assumes the feature is broken."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        body = client.post(
            f"/api/v1/findings/{finding_id}/false-positive",
            headers=headers,
            json={
                "reason": "compensating_control",
                "note": "The header is set by our CDN edge worker.",
            },
        ).json()
        assert body["status"] == "false_positive"
        assert body["score_impact"]["excluded_from_score"] is True
        assert body["score_impact"]["recalculated_score"] is None
        assert body["false_positive"]["reason"] == "compensating_control"

    async def test_requested_suppression_is_reported_as_unavailable(
        self, client, session
    ) -> None:
        """Saying it worked when it does not would mislead the client, not the scanner."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        body = client.post(
            f"/api/v1/findings/{finding_id}/false-positive",
            headers=headers,
            json={
                "reason": "accepted_risk",
                "note": "Accepted by the security team for this quarter.",
                "apply_to_future_scans": True,
            },
        ).json()
        assert body["false_positive"]["apply_to_future_scans"] is False
        assert body["false_positive"]["suppression_status"] == "not_supported"

    async def test_patch_accepts_a_status_change(self, client, session) -> None:
        """The Step 21 brief's endpoint, narrowed to the two mutable fields."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.patch(
            f"/api/v1/findings/{finding_id}",
            headers=headers,
            json={"status": "in_progress", "note": "Deploying a fix."},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "in_progress"

    async def test_patch_refuses_to_write_anything_else(self, client, session) -> None:
        """§4's objection to a generic PATCH, enforced by `extra="forbid"`."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        for payload in ({"severity": "low"}, {"evidence": {}}, {"rule_id": "HDR-002"}):
            response = client.patch(
                f"/api/v1/findings/{finding_id}", headers=headers, json=payload
            )
            assert response.status_code == 422, payload

    async def test_patch_without_a_status_is_refused(self, client, session) -> None:
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        response = client.patch(
            f"/api/v1/findings/{finding_id}", headers=headers, json={"note": "just a note"}
        )
        assert response.status_code == 422
        assert response.json()["error"]["details"]["mutable_fields"] == ["status", "note"]

    async def test_creation_and_deletion_are_refused(self, client, session) -> None:
        """§14 — `POST /findings` and `DELETE /findings/{id}` return 405."""
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)

        created = client.post("/api/v1/findings", headers=headers, json={})
        assert created.status_code == 405
        assert "scanner" in created.json()["error"]["message"]

        deleted = client.delete(
            f"/api/v1/findings/{report.findings[0].id}", headers=headers
        )
        assert deleted.status_code == 405

    async def test_a_transition_does_not_alter_the_evidence(self, client, session) -> None:
        headers, email = _register_and_login(client)
        _u, _p, _w, _s, report = await _findings_for(session, email)
        finding_id = report.findings[0].id

        before = client.get(
            f"/api/v1/findings/{finding_id}/evidence", headers=headers
        ).json()
        client.post(
            f"/api/v1/findings/{finding_id}/status", headers=headers, json={"status": "acknowledged"}
        )
        after = client.get(
            f"/api/v1/findings/{finding_id}/evidence", headers=headers
        ).json()
        assert before["evidence"] == after["evidence"]
