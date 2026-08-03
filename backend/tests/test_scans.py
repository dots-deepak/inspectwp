"""Scan queue and orchestrator tests — Step 9.

WHAT THESE PROTECT
    The Step 9 brief names seven cases; each is covered. Beyond them, the
    invariants that make the queue safe to run against third-party servers:

      * only VERIFIED websites are scanned (websites.md §8.1)
      * one active scan per website (scans.md §5.4 gate 5)
      * the per-domain ceiling counts ACROSS TENANTS and queues rather than
        rejects (RATE_LIMITING.md §8.3)
      * a scan ALWAYS reaches a terminal state, whatever a module does

HOW CELERY IS KEPT OUT
    `execute_scan.delay` is patched, so creation is tested without a broker.
    The orchestrator is tested directly, which is where the execution logic
    actually lives — running it through Celery would test Celery.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from app.models.enums import (
    ProjectStatus,
    ScanStatus,
    ScanType,
    VerificationStatus,
    WebsiteStatus,
)
from app.scanners.context import ScanContext
from app.scanners.orchestrator import (
    ModuleResult,
    ScanOrchestrator,
    clear_modules,
    register_module,
    registered_modules,
)

GOOD_PASSWORD = "correct-horse-battery-staple-7"


@pytest.fixture(autouse=True)
def _stub_dns(monkeypatch):
    from app.services import website as website_service

    monkeypatch.setattr(website_service, "system_resolver", lambda hostname: ["93.184.216.34"])


@pytest.fixture(autouse=True)
def _stub_enqueue(monkeypatch):
    """Keep Celery out of the API tests.

    Patched where the ROUTER binds it, so the service, the gates, and the
    response shape all run unchanged — only the broker hop is replaced.
    """
    sent: list[tuple[str, str | None]] = []

    class _FakeTask:
        @staticmethod
        def delay(scan_id: str, request_id: str | None = None):
            sent.append((scan_id, request_id))
            return None

    import app.api.v1.scans as scans_api

    def _fake_enqueue(scan_id, request_id):
        sent.append((str(scan_id), request_id))

    monkeypatch.setattr(scans_api, "_enqueue", _fake_enqueue)
    return sent


def _register_and_login(client) -> dict[str, str]:
    address = f"scan-{uuid.uuid4().hex[:12]}@example.com"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": address,
            "password": GOOD_PASSWORD,
            "display_name": "Scan Tester",
            "accepted_terms": True,
        },
    )
    token = client.post(
        "/api/v1/auth/login", json={"email": address, "password": GOOD_PASSWORD}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _make_verified_website(session, *, domain: str | None = None):
    """Create a user, project, and VERIFIED website directly.

    Built through repositories rather than the API because verification
    requires an outbound fetch — stubbing that here would test the stub. What
    these tests need is a website in the verified STATE.
    """
    from app.repositories.project import ProjectRepository
    from app.repositories.user import UserRepository
    from app.repositories.website import WebsiteRepository

    user = await UserRepository(session).create(
        email=f"s9-{uuid.uuid4().hex[:10]}@example.com",
        display_name="Scan Owner",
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
        primary_url=f"https://{domain or 'example.com'}",
        normalized_domain=domain or "example.com",
        slug=f"site-{uuid.uuid4().hex[:8]}",
        status=WebsiteStatus.ACTIVE,
        verification_status=VerificationStatus.VERIFIED,
        verified_at=datetime.now(UTC),
    )
    await session.flush()
    return user, project, website


def _context(**overrides) -> ScanContext:
    base = {
        "scan_id": uuid.uuid4(),
        "scan_number": 1,
        "scan_type": "full_scan",
        "website_id": uuid.uuid4(),
        "primary_url": "https://example.com",
        "normalized_domain": "example.com",
        "project_id": uuid.uuid4(),
        "owner_id": uuid.uuid4(),
        "scanner_version": "0.1.0",
        "rule_set_version": "0.1.0",
        "knowledge_base_version": "0.1.0",
        "score_algorithm_version": "0.1.0",
    }
    base.update(overrides)
    return ScanContext(**base)


# ── Orchestrator, no database ─────────────────────────────────────────


class _StubModule:
    def __init__(self, name: str, *, raises: Exception | None = None, delay: float = 0.0):
        self.name = name
        self._raises = raises
        self._delay = delay
        self.ran = False

    async def run(self, context: ScanContext) -> ModuleResult:
        import asyncio

        self.ran = True
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._raises:
            raise self._raises
        return ModuleResult(module_name=self.name, succeeded=True, duration_ms=0)


class TestOrchestrator:
    """Execution mechanics, with no scanner modules of substance."""

    async def test_completes_with_no_modules(self) -> None:
        """THE STEP 9 DELIVERABLE. The orchestrator is complete and correct with
        an empty registry — Steps 11-17 add modules without editing it."""
        result = await ScanOrchestrator(_context(), modules=[]).run()
        assert result.status == "completed"
        assert result.modules_run == []
        assert result.duration_ms >= 0

    async def test_runs_modules_in_registration_order(self) -> None:
        """SCANNER_MODULES.md §4 defines an execution priority — cheap
        reachability before expensive analysis."""
        order: list[str] = []

        class _Recording(_StubModule):
            async def run(self, context):
                order.append(self.name)
                return await super().run(context)

        modules = [_Recording("http"), _Recording("dns"), _Recording("wordpress")]
        await ScanOrchestrator(_context(), modules=modules).run()
        assert order == ["http", "dns", "wordpress"]

    async def test_one_module_failing_does_not_fail_the_scan(self) -> None:
        """SCANNER_MODULES.md §3 requires module independence.

        A DNS module that raises must not cost the user their header analysis.
        """
        good_before = _StubModule("http")
        bad = _StubModule("dns", raises=RuntimeError("boom"))
        good_after = _StubModule("wordpress")

        result = await ScanOrchestrator(_context(), modules=[good_before, bad, good_after]).run()

        assert result.status == "completed", "one module failure failed the whole scan"
        assert good_after.ran, "a later module was skipped after an earlier failure"
        assert result.modules_failed == 1
        assert result.modules_succeeded == 2

    async def test_timeout_is_terminal_and_distinct_from_failure(self) -> None:
        """scans.md separates `timed_out` from `failed`, and the distinction is
        user-facing: a timeout is usually a slow target and worth retrying."""
        slow = _StubModule("slow", delay=5.0)
        result = await ScanOrchestrator(_context(timeout_seconds=1), modules=[slow]).run()

        assert result.status == "timed_out"
        assert result.failure_reason == "scan_timeout"

    async def test_any_ordinary_exception_still_reaches_a_terminal_state(self) -> None:
        """THE CENTRAL GUARANTEE.

        A raise escaping `run()` leaves the Scan Session at `running` forever:
        the client polls indefinitely, and the per-website concurrency gate
        blocks every future scan of that site until someone intervenes by hand.

        A module raising is already isolated by `_run_one`, so this exercises
        the OUTER net — a failure in the orchestrator's own machinery, which is
        the case that would otherwise escape.

        Progress recording is the realistic trigger: it runs between modules,
        outside the per-module try block, and it talks to Redis.
        """
        import app.scanners.orchestrator as orchestrator_module

        async def _explode(*args, **kwargs):
            raise RuntimeError("progress backend is broken")

        original = orchestrator_module.scan_progress.set_stage
        orchestrator_module.scan_progress.set_stage = _explode
        try:
            result = await ScanOrchestrator(_context(), modules=[_StubModule("http")]).run()
        finally:
            orchestrator_module.scan_progress.set_stage = original

        assert result.status == "failed"
        assert result.failure_reason == "orchestrator_error"
        assert result.completed_at is not None

    async def test_keyboard_interrupt_is_not_swallowed(self) -> None:
        """`BaseException` IS NOT CAUGHT, deliberately.

        A scan record is not worth preventing an operator from stopping a
        process — so `KeyboardInterrupt` and `SystemExit` propagate while every
        ordinary exception becomes a terminal result.
        """

        class _Interrupting:
            name = "interrupting"

            async def run(self, context):
                raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            await ScanOrchestrator(_context(), modules=[_Interrupting()]).run()

    async def test_cancellation_stops_between_modules(self) -> None:
        """A scan cancelled while queued whose task was delivered anyway.

        Stopping at a module boundary leaves a coherent partial record; §9.2
        refuses to kill a scan mid-request precisely to avoid the opposite.
        """
        second = _StubModule("second")

        async def _cancelled() -> bool:
            return True

        result = await ScanOrchestrator(
            _context(), modules=[_StubModule("first"), second], cancelled=_cancelled
        ).run()

        assert result.status == "cancelled"
        assert not second.ran


class TestModuleRegistry:
    def test_the_evidence_module_is_registered(self) -> None:
        """UPDATED IN STEP 17. This asserted the registry was EMPTY, which was the
        Step 9 deliverable: the orchestrator was complete and correct with zero
        modules, and later steps registered theirs without editing it.

        Step 17 registered the first one, so the assertion inverts. Leaving the old
        one would have meant either a permanently failing test or a registry
        nobody could populate.
        """
        names = {module.name for module in registered_modules()}

        assert "evidence_and_rules" in names, (
            "the scan pipeline is disconnected — scans would report zero findings"
        )

    def test_duplicate_registration_is_refused(self) -> None:
        """Two modules with one name would make `current_stage` ambiguous and
        the execution order undefined."""
        try:
            register_module(_StubModule("dup"))
            with pytest.raises(ValueError, match="already registered"):
                register_module(_StubModule("dup"))
        finally:
            clear_modules()


class TestScanContext:
    def test_is_immutable(self) -> None:
        """A module must not be able to change what a later module sees —
        otherwise ordering becomes load-bearing in a way nobody documents."""
        context = _context()
        with pytest.raises(AttributeError):
            context.primary_url = "https://elsewhere.com"  # type: ignore[misc]

    def test_log_fields_exclude_the_full_url(self) -> None:
        """The domain is searchable; a URL with a path can carry
        customer-identifying detail into logs PRIVACY.md governs."""
        fields = _context().log_fields()
        assert fields["domain"] == "example.com"
        assert "primary_url" not in fields


# ── Creation gates ────────────────────────────────────────────────────


@pytest.mark.requires_db
class TestCreationGates:
    async def test_unverified_website_is_refused(self, session) -> None:
        """websites.md §8.1 — THE GATE THAT MAKES THIS A SECURITY PRODUCT.

        "Without it, InspectWP would scan any URL on request."
        """
        from app.exceptions.scan import WebsiteNotVerifiedError
        from app.repositories.website import WebsiteRepository
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        await WebsiteRepository(session).update(
            website, verification_status=VerificationStatus.PENDING
        )
        await session.flush()

        with pytest.raises(WebsiteNotVerifiedError) as exc:
            await ScanService(session).create(owner_id=user.id, website_id=website.id)

        # §5.5 — "The error names the endpoint that resolves it."
        assert "verification_url" in exc.value.details

    async def test_archived_website_is_refused(self, session) -> None:
        from app.exceptions.scan import WebsiteArchivedForScanError
        from app.repositories.website import WebsiteRepository
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        await WebsiteRepository(session).update(website, status=WebsiteStatus.ARCHIVED)
        await session.flush()

        with pytest.raises(WebsiteArchivedForScanError):
            await ScanService(session).create(owner_id=user.id, website_id=website.id)

    async def test_another_users_website_is_not_found(self, session) -> None:
        """404, not 403 — a 403 would confirm the website exists."""
        from app.exceptions.base import NotFoundError
        from app.services.scan import ScanService

        _, _, website = await _make_verified_website(session)
        stranger, _, _ = await _make_verified_website(session, domain="other.com")

        with pytest.raises(NotFoundError):
            await ScanService(session).create(owner_id=stranger.id, website_id=website.id)

    async def test_queues_a_scan(self, session) -> None:
        """Step 9's "Queue Scan"."""
        from app.services.scan import ScanService

        user, project, website = await _make_verified_website(session)
        scan, queue_reason = await ScanService(session).create(
            owner_id=user.id, website_id=website.id
        )

        assert scan.status is ScanStatus.QUEUED
        assert scan.queued_at is not None
        assert scan.scan_number == 1
        assert scan.project_id == project.id, "project_id must be denormalized at creation"
        assert queue_reason is None

    async def test_second_active_scan_is_refused(self, session) -> None:
        """Step 9's "Duplicate Scan", scans.md §5.4 gate 5.

        Two concurrent scans of one site would produce overlapping evidence
        with no defined ordering, and the website's denormalized overview
        columns would be written by whichever finished last.
        """
        from app.exceptions.scan import ScanAlreadyRunningError
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        first, _ = await service.create(owner_id=user.id, website_id=website.id)

        with pytest.raises(ScanAlreadyRunningError) as exc:
            await service.create(owner_id=user.id, website_id=website.id)

        # The existing scan is named so the client can link to it.
        assert exc.value.details["existing_scan_id"] == str(first.id)

    async def test_scan_numbers_increment_per_website(self, session) -> None:
        """§3.1 — "Sequential number within the website, starting at 1"."""
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)

        first, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.record_result(first.id, status=ScanStatus.COMPLETED, duration_ms=100)
        second, _ = await service.create(owner_id=user.id, website_id=website.id)

        assert (first.scan_number, second.scan_number) == (1, 2)

    async def test_verification_scan_requires_a_source(self, session) -> None:
        """ADR-012 — a verification scan re-checks specific findings, so
        without a source there is nothing to verify against."""
        from app.exceptions.scan import SourceScanRequiredError
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)

        with pytest.raises(SourceScanRequiredError):
            await ScanService(session).create(
                owner_id=user.id,
                website_id=website.id,
                scan_type=ScanType.VERIFICATION_SCAN,
            )

    async def test_verification_scan_rejects_an_incomplete_source(self, session) -> None:
        from app.exceptions.scan import SourceScanInvalidError
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        source, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.cancel(source.id, user.id)

        with pytest.raises(SourceScanInvalidError):
            await service.create(
                owner_id=user.id,
                website_id=website.id,
                scan_type=ScanType.VERIFICATION_SCAN,
                source_scan_id=source.id,
            )


@pytest.mark.requires_db
class TestPerDomainCeiling:
    """RATE_LIMITING.md §8.3 — the control that most directly discharges the
    ethical commitment in PROJECT_VISION.md §13."""

    async def test_counts_across_tenants_and_queues_rather_than_rejects(self, session) -> None:
        """§8.3's exact threat: "Twenty accounts each scanning example.com once
        would satisfy every per-user rule while directing twenty simultaneous
        scans at one server."

        Three DIFFERENT users, one domain. The third is QUEUED with a reason,
        not rejected — "the caller has done nothing wrong".
        """
        from app.services.scan import MAX_CONCURRENT_SCANS_PER_DOMAIN, ScanService

        domain = f"shared-{uuid.uuid4().hex[:8]}.com"
        service = ScanService(session)
        reasons: list[str | None] = []

        for _ in range(MAX_CONCURRENT_SCANS_PER_DOMAIN + 1):
            user, _, website = await _make_verified_website(session, domain=domain)
            _, reason = await service.create(owner_id=user.id, website_id=website.id)
            reasons.append(reason)

        assert reasons[:MAX_CONCURRENT_SCANS_PER_DOMAIN] == [None] * MAX_CONCURRENT_SCANS_PER_DOMAIN
        assert reasons[-1] == "domain_concurrency", "the ceiling did not engage across tenants"

    def test_the_ceiling_is_a_constant_not_configuration(self) -> None:
        """RATE_LIMITING.md §7.2 — "Not premium, not enterprise, not by
        administrative override, not by a support exception, not by a
        configuration flag."

        Asserts there is no settings field to raise it. A limit a deployment can
        raise is a limit that will eventually be raised for a large account.
        """
        from app.config.settings import Settings
        from app.services import scan as scan_service

        assert scan_service.MAX_CONCURRENT_SCANS_PER_DOMAIN == 2
        assert scan_service.MAX_SCANS_PER_DOMAIN_PER_HOUR == 10

        fields = set(Settings.model_fields)
        for forbidden in ("MAX_CONCURRENT_SCANS_PER_DOMAIN", "SCAN_DOMAIN_CONCURRENCY"):
            assert forbidden not in fields, "the per-domain ceiling became configurable"


@pytest.mark.requires_db
class TestCancellation:
    async def test_queued_scan_is_cancellable(self, session) -> None:
        """Step 9's "Cancel Scan", scans.md §9.1."""
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)

        cancelled = await service.cancel(scan.id, user.id)
        assert cancelled.status is ScanStatus.CANCELLED
        assert cancelled.completed_at is not None

    async def test_running_scan_cannot_be_cancelled(self, session) -> None:
        """§9.2 — "A running scan has already issued requests to the target
        website. Killing it mid-execution would consume the target's resources
        while producing no usable record — the worst of both outcomes."
        """
        from app.exceptions.scan import ScanNotCancellableError
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.mark_running(scan.id)

        with pytest.raises(ScanNotCancellableError):
            await service.cancel(scan.id, user.id)

    async def test_terminal_scan_cannot_be_cancelled(self, session) -> None:
        """A completed scan is immutable under ADR-010."""
        from app.exceptions.scan import ScanNotCancellableError
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.record_result(scan.id, status=ScanStatus.COMPLETED, duration_ms=1000)

        with pytest.raises(ScanNotCancellableError):
            await service.cancel(scan.id, user.id)

    async def test_cancelling_frees_the_website_for_a_new_scan(self, session) -> None:
        """The concurrency gate must not be left permanently held by a
        cancelled scan."""
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        first, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.cancel(first.id, user.id)

        second, _ = await service.create(owner_id=user.id, website_id=website.id)
        assert second.id != first.id


@pytest.mark.requires_db
class TestWorkerCallbacks:
    async def test_mark_running_refuses_a_cancelled_scan(self, session) -> None:
        """IDEMPOTENCY, which `acks_late` requires.

        A task redelivered after a worker crash must not resurrect a scan that
        was cancelled in the meantime.
        """
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.cancel(scan.id, user.id)

        assert await service.mark_running(scan.id) is None

    async def test_record_result_writes_a_terminal_state(self, session) -> None:
        """Step 9's "Worker Failure" — a failed scan is PRESERVED (§8.3)."""
        from app.services.scan import ScanService

        user, _, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)
        await service.mark_running(scan.id)

        recorded = await service.record_result(
            scan.id,
            status=ScanStatus.FAILED,
            duration_ms=4200,
            failure_reason="target_unreachable",
            failure_detail="The website did not respond.",
        )

        assert recorded is not None
        assert recorded.status is ScanStatus.FAILED
        assert recorded.failure_reason == "target_unreachable"
        assert recorded.duration_ms == 4200

    async def test_build_context_carries_the_target_and_versions(self, session) -> None:
        """The worker builds the context from a scan id alone — CELERY.md §6.6
        keeps task arguments to identifiers."""
        from app.services.scan import ScanService

        user, project, website = await _make_verified_website(session)
        service = ScanService(session)
        scan, _ = await service.create(owner_id=user.id, website_id=website.id)

        context = await service.build_context(scan.id, request_id="req-1")
        assert context.scan_id == scan.id
        assert context.primary_url == website.primary_url
        assert context.owner_id == user.id
        assert context.project_id == project.id
        assert context.request_id == "req-1"
        assert context.rule_set_version == scan.rule_set_version


# ── API ───────────────────────────────────────────────────────────────


@pytest.mark.requires_db
class TestScanEndpoints:
    def test_every_endpoint_requires_authentication(self, client) -> None:
        scan_id = uuid.uuid4()
        calls = [
            ("GET", "/api/v1/scans", None),
            ("POST", "/api/v1/scans", {"website_id": str(uuid.uuid4())}),
            ("GET", f"/api/v1/scans/{scan_id}", None),
            ("GET", f"/api/v1/scans/{scan_id}/status", None),
            ("POST", f"/api/v1/scans/{scan_id}/cancel", None),
        ]
        for method, url, body in calls:
            assert client.request(method, url, json=body).status_code == 401

    def test_unowned_scan_returns_404(self, client) -> None:
        headers = _register_and_login(client)
        assert client.get(f"/api/v1/scans/{uuid.uuid4()}", headers=headers).status_code == 404

    def test_unsupported_sort_is_rejected(self, client) -> None:
        headers = _register_and_login(client)
        response = client.get("/api/v1/scans?sort=failure_detail", headers=headers)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "unsupported_filter"

    def test_list_is_empty_for_a_new_user(self, client) -> None:
        headers = _register_and_login(client)
        body = client.get("/api/v1/scans", headers=headers).json()
        assert body["data"] == []
        assert body["pagination"]["has_more"] is False


@pytest.mark.requires_db
class TestProgress:
    async def test_progress_round_trips(self, session) -> None:
        """Step 9's "Progress Updates"."""
        from app.core import scan_progress

        scan_id = uuid.uuid4()
        await scan_progress.initialize(scan_id, stages_total=4, rules_total=47)
        await scan_progress.mark_running(scan_id, started_at=datetime.now(UTC))
        await scan_progress.set_stage(scan_id, stage="http", stages_completed=1)

        progress = await scan_progress.read(scan_id)
        assert progress is not None
        assert progress.current_stage == "http"
        assert progress.stages_completed == 1
        assert progress.progress_percent == 25
        await scan_progress.clear(scan_id)

    async def test_percent_never_reaches_100_before_terminal(self, session) -> None:
        """A bar at 100% while a scan is still running is a lie the user acts
        on — they close the page believing it finished."""
        from app.core import scan_progress

        scan_id = uuid.uuid4()
        await scan_progress.initialize(scan_id, stages_total=3, rules_total=10)
        await scan_progress.set_stage(scan_id, stage="last", stages_completed=3)

        progress = await scan_progress.read(scan_id)
        assert progress is not None
        assert progress.progress_percent == 99
        await scan_progress.clear(scan_id)

    async def test_failed_scan_keeps_the_percentage_it_reached(self, session) -> None:
        """Showing 100% for a scan that failed at stage 3 would misrepresent
        what happened."""
        from app.core import scan_progress

        scan_id = uuid.uuid4()
        await scan_progress.initialize(scan_id, stages_total=10, rules_total=10)
        await scan_progress.set_stage(scan_id, stage="third", stages_completed=3)
        await scan_progress.mark_terminal(scan_id, "failed")

        progress = await scan_progress.read(scan_id)
        assert progress is not None
        assert progress.status == "failed"
        assert progress.progress_percent == 30
        await scan_progress.clear(scan_id)

    async def test_status_falls_back_when_redis_is_empty(self) -> None:
        """A Redis restart mid-flight must degrade, not break — progress fails
        OPEN, unlike the token denylist."""
        from app.core import scan_progress

        fallback = {"scan_status": "running", "progress_percent": 0, "rules_total": 47}
        assert scan_progress.to_status_payload(None, fallback) == fallback
