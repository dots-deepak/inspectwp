"""ScanService — creating, cancelling, and recording scans.

PURPOSE
    Implement docs/04_API/scans.md §5 to §9: the six-gate creation sequence,
    cancellation, and the state transitions a worker reports back.

RESPONSIBILITIES
    Every decision about whether a scan may be created and what state it is in.
    It does NOT execute scans — that is the orchestrator's, running in a
    worker.

ARCHITECTURE DECISIONS
    THE GATES RUN IN THE DOCUMENTED ORDER (§5.4), and the order is not
    cosmetic. Ownership is checked first so an unowned website 404s before any
    other condition leaks information about it; the per-domain check is last
    because it QUEUES rather than rejects.

    ONLY VERIFIED WEBSITES ARE SCANNED. websites.md §8.1: without that gate
    "anyone could direct scan traffic at a website they have no relationship
    with". This service is where that becomes true.

    THE PER-DOMAIN CEILING IS NOT A REJECTION. §8.3 of RATE_LIMITING.md queues
    the scan instead, "since the caller has done nothing wrong" — the limit
    protects a third party, not the platform, and punishing the customer for it
    would be the wrong response.

SECURITY CONSIDERATIONS
    * An unowned website is answered 404, never 403 (§5.5).
    * The per-domain ceiling reads NO PLAN. RATE_LIMITING.md §7.2: "There is no
      code path that reads a plan when evaluating a per-domain limit." A limit
      a paying customer can raise protects revenue rather than the third party.
    * A scan is enqueued only AFTER its row commits — see `create`.

FUTURE INTEGRATION POINTS
    Quota gates (4 and 5) are declared and not enforced; they arrive with the
    plan model. Step 18's Findings Engine calls `record_completion` with real
    counts, and Step 19's scoring engine supplies score, grade, and risk level.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import scan_progress
from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import NotFoundError
from app.exceptions.scan import (
    ScanAlreadyRunningError,
    ScanNotCancellableError,
    SourceScanInvalidError,
    SourceScanRequiredError,
    WebsiteArchivedForScanError,
    WebsiteNotVerifiedError,
)
from app.models.enums import (
    RiskLevel,
    ScanStatus,
    ScanType,
    TriggerSource,
    VerificationStatus,
    WebsiteStatus,
)
from app.models.scan_session import ScanSession
from app.repositories.pagination import Page
from app.repositories.scan_session import ACTIVE_STATUSES, ScanSessionRepository
from app.repositories.website import WebsiteRepository
from app.scanners.context import (
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_SCAN_TIMEOUT_SECONDS,
    ScanContext,
)
from app.scanners.scoring.weights import CURRENT_SCORE_VERSION

logger = get_logger(__name__)

#: docs/08_SECURITY/RATE_LIMITING.md §7.2 — CONSTANTS IN CODE, NOT SETTINGS.
#:
#: "Not premium, not enterprise, not by administrative override, not by a
#: support exception, not by a configuration flag. The limits exist to protect
#: a third party who is not InspectWP's customer and has no voice in the
#: matter."
#:
#: There is deliberately no environment variable for either value. A limit a
#: deployment can raise is a limit that will eventually be raised for a large
#: account, and the commitment stops being true.
MAX_CONCURRENT_SCANS_PER_DOMAIN = 2
MAX_SCANS_PER_DOMAIN_PER_HOUR = 10

#: Version stamps recorded on every scan — scan_sessions.md §5.
#:
#: Placeholders until the scanner ships. They are STORED rather than left null
#: because a scan must be explicable later: a finding from a scan whose rule
#: set version is unknown cannot be reproduced or defended.
SCANNER_VERSION = "0.1.0"
RULE_SET_VERSION = "0.1.0"
KNOWLEDGE_BASE_VERSION = "0.1.0"
#: Step 22's Score Engine version, recorded on every scan at creation so a scan
#: whose scoring never ran still names the algorithm that would have scored it.
#: `record_result` overwrites it with the version that actually produced the score.
SCORE_ALGORITHM_VERSION = CURRENT_SCORE_VERSION

#: §5.2 returns this so the interface can set an expectation "instead of
#: showing an indefinite spinner".
ESTIMATED_FULL_SCAN_SECONDS = 30
ESTIMATED_VERIFICATION_SCAN_SECONDS = 8


class ScanService:
    """Scan lifecycle business logic."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.scans = ScanSessionRepository(session)
        self.websites = WebsiteRepository(session)

    # ── Read ──────────────────────────────────────────────────────────

    async def get(self, scan_id: UUID, owner_id: UUID) -> ScanSession:
        """Fetch one scan the caller owns — §7.

        Ownership resolves through website -> project -> owner. An unowned scan
        is indistinguishable from a missing one (§7's error table lists only
        404), so a scan id cannot be probed for existence.
        """
        scan = await self.scans.get_owned(scan_id, owner_id)
        if scan is None:
            raise NotFoundError()
        return scan

    async def list(
        self,
        owner_id: UUID,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        include_total: bool = False,
    ) -> Page[ScanSession]:
        """List the caller's scans across every website they own."""
        return await self.scans.list_for_owner(
            owner_id,
            filters=filters,
            sort=sort,
            cursor=cursor,
            limit=limit,
            include_total=include_total,
        )

    # ── Create ────────────────────────────────────────────────────────

    async def create(
        self,
        *,
        owner_id: UUID,
        website_id: UUID,
        scan_type: ScanType | None = None,
        source_scan_id: UUID | None = None,
        request_id: str | None = None,
    ) -> tuple[ScanSession, str | None]:
        """Create a scan and enqueue it — §5.4's gate sequence.

        Returns `(scan, queue_reason)`. `queue_reason` is `"domain_concurrency"`
        when gate 6 deferred the scan, and None otherwise (§8.3).

        THE GATES RUN IN DOCUMENTED ORDER:

          1. Website owned and exists     -> 404 resource_not_found
          2. Email verified               -> 403 email_not_verified   [see below]
          3. Website verified, not archived -> 403 / 409
          4. Monthly quota                -> 429                      [see below]
          5. Concurrency, per user then per website -> 429 / 409
          6. Per-domain capacity          -> 202 with queue_reason

        GATE 2 IS NOT ENFORCED, and this is the same open gap Step 7 recorded.
        §5.4 requires a verified email, but the email-verification flow
        (AUTHENTICATION.md §10) does not exist, so no account can satisfy it.
        Enforcing it would make scanning unreachable for every user. It is a
        one-line dependency once §10's flow ships.

        GATE 4 AND THE PER-USER HALF OF GATE 5 ARE NOT ENFORCED: quotas are
        configuration owned by RATE_LIMITING.md §7 and no plan model exists.
        The typed exceptions are declared so the paths raise something specific
        when they are wired.

        THE ROW COMMITS BEFORE THE TASK IS ENQUEUED. Reversing that order is a
        real defect: a worker can pick up the task before the transaction
        commits, look up the scan, and find nothing — CELERY.md §6.7 names this
        exactly. The caller enqueues after this method returns.
        """
        website = await self.websites.get_owned(website_id, owner_id)
        if website is None:
            raise NotFoundError()  # gate 1

        # Gate 3 — the gate that makes this a security product rather than a
        # directed traffic tool (websites.md §8.1).
        if website.verification_status is not VerificationStatus.VERIFIED:
            raise WebsiteNotVerifiedError(website.id, website.verification_status.value)
        if website.status is WebsiteStatus.ARCHIVED:
            raise WebsiteArchivedForScanError()

        # Gate 5, per-website half. §5.5's `scan_already_running`.
        active = await self.scans.find_active_for_website(website.id)
        if active is not None:
            raise ScanAlreadyRunningError(active.id, active.status.value)

        effective_type = scan_type or website.default_scan_type
        if effective_type is ScanType.VERIFICATION_SCAN:
            await self._validate_source_scan(website.id, source_scan_id)

        # Gate 6 — QUEUES, never rejects.
        queue_reason = await self._domain_capacity_reason(website.normalized_domain)

        now = datetime.now(UTC)
        async with transaction(self.session):
            scan = await self.scans.create(
                website_id=website.id,
                project_id=website.project_id,
                scan_number=await self.scans.next_scan_number(website.id),
                scan_type=effective_type,
                status=ScanStatus.QUEUED,
                trigger_source=TriggerSource.MANUAL,
                scanner_version=SCANNER_VERSION,
                rule_set_version=RULE_SET_VERSION,
                knowledge_base_version=KNOWLEDGE_BASE_VERSION,
                score_algorithm_version=SCORE_ALGORITHM_VERSION,
                previous_scan_id=source_scan_id,
                queued_at=now,
            )

        await self.session.refresh(scan)
        await scan_progress.initialize(scan.id, stages_total=0, rules_total=0)

        # ScanQueued — §Events.
        logger.info(
            "scan.queued",
            scan_id=str(scan.id),
            website_id=str(website.id),
            owner_id=str(owner_id),
            domain=website.normalized_domain,
            scan_type=effective_type.value,
            queue_reason=queue_reason,
            request_id=request_id,
        )
        return scan, queue_reason

    async def _validate_source_scan(self, website_id: UUID, source_scan_id: UUID | None) -> None:
        """Validate a verification scan's source — §5.5.

        ADR-012 and RULE_ENGINE.md §18 require a verification scan to reference
        the findings being re-checked; without a completed source there is
        nothing to verify against.
        """
        if source_scan_id is None:
            raise SourceScanRequiredError()

        source = await self.scans.get_by_id(source_scan_id)
        if source is None or source.website_id != website_id:
            raise SourceScanInvalidError()
        if source.status is not ScanStatus.COMPLETED:
            raise SourceScanInvalidError(
                "The source scan did not complete, so it has no findings to verify."
            )

    async def _domain_capacity_reason(self, normalized_domain: str) -> str | None:
        """Gate 6 — per-domain capacity. Returns a queue reason, never raises.

        RATE_LIMITING.md §8.3: "at most two concurrent scans against any single
        domain across the entire platform, and at most 10 scans per domain per
        hour."

        COUNTED ACROSS EVERY TENANT, which is the entire point. §8.3: "Twenty
        accounts each scanning example.com once would satisfy every per-user
        rule while directing twenty simultaneous scans at one server." A
        per-user count cannot see that pattern.

        §8.3: "Of every control in this document, the per-domain limit is the
        one that most directly discharges the ethical commitment in
        PROJECT_VISION.md §13."

        DEFERRAL, NOT REFUSAL. The scan is created and queued either way; the
        reason is reported so the interface can explain the wait.
        """
        concurrent = await self.scans.count_active_for_domain(normalized_domain)
        if concurrent >= MAX_CONCURRENT_SCANS_PER_DOMAIN:
            return "domain_concurrency"

        since = datetime.now(UTC) - timedelta(hours=1)
        hourly = await self.scans.count_since_for_domain(normalized_domain, since)
        if hourly >= MAX_SCANS_PER_DOMAIN_PER_HOUR:
            return "domain_hourly_limit"

        return None

    # ── Cancel ────────────────────────────────────────────────────────

    async def cancel(self, scan_id: UUID, owner_id: UUID) -> ScanSession:
        """Cancel a pending or queued scan — §9.

        A RUNNING SCAN IS REFUSED. §9.2: "A running scan has already issued
        requests to the target website. Killing it mid-execution would consume
        the target's resources while producing no usable record — the worst of
        both outcomes."

        The wait is short by design — a Full Scan completes in about thirty
        seconds — and the resulting immutable Scan Session at least justifies
        the cost already imposed on the target.

        A terminal scan is refused because it is immutable (ADR-010).
        """
        scan = await self.get(scan_id, owner_id)

        if scan.status not in (ScanStatus.PENDING, ScanStatus.QUEUED):
            raise ScanNotCancellableError(scan.status.value)

        now = datetime.now(UTC)
        async with transaction(self.session):
            scan.status = ScanStatus.CANCELLED
            scan.completed_at = now
            await self.session.flush()

        await self.session.refresh(scan)
        await scan_progress.mark_terminal(scan.id, ScanStatus.CANCELLED.value)

        # ScanCancelled — §Events. Quota is reported as refunded because §9.1
        # refunds a queued cancellation; with no quota model the value is
        # constant, and stating it now keeps the contract stable.
        logger.info(
            "scan.cancelled",
            scan_id=str(scan.id),
            owner_id=str(owner_id),
            quota_refunded=True,
        )
        return scan

    # ── Worker callbacks ──────────────────────────────────────────────

    async def mark_running(self, scan_id: UUID) -> ScanSession | None:
        """Transition a scan to running — called by the worker.

        RETURNS None IF THE SCAN IS NO LONGER QUEUED. A task can be delivered
        after the scan was cancelled: `acks_late` means a task redelivered
        after a worker crash may arrive for a scan whose state has since
        changed. Returning None tells the worker to stop rather than resurrect
        a cancelled scan.
        """
        scan = await self.scans.get_by_id(scan_id)
        if scan is None or scan.status not in (ScanStatus.PENDING, ScanStatus.QUEUED):
            return None

        async with transaction(self.session):
            scan.status = ScanStatus.RUNNING
            scan.started_at = datetime.now(UTC)
            await self.session.flush()

        await self.session.refresh(scan)
        logger.info("scan.started", scan_id=str(scan.id))
        return scan

    async def record_result(
        self,
        scan_id: UUID,
        *,
        status: ScanStatus,
        duration_ms: int,
        failure_reason: str | None = None,
        failure_detail: str | None = None,
        rules_executed: int = 0,
        rules_failed: int = 0,
        rules_total: int = 0,
        rules_passed: int = 0,
        rules_skipped: int = 0,
        findings_count: int = 0,
        severity_counts: dict[str, int] | None = None,
        rule_execution_summary: dict[str, Any] | None = None,
        security_score: int | None = None,
        grade: str | None = None,
        risk_level: RiskLevel | None = None,
        score_algorithm_version: str | None = None,
    ) -> ScanSession | None:
        """Write a terminal outcome — called by the worker.

        THE LAST WRITE A SCAN EVER RECEIVES. After this the row is immutable
        (ADR-010), and the enforcement is architectural: no endpoint exists that
        can reach a completed scan, so no role or future permission grant can
        modify one.

        A FAILED SCAN IS PRESERVED, not deleted. §8.3: failed scans "remain in
        scan history permanently" and keep whatever was collected before the
        failure — which is what makes a support conversation about a failed
        scan possible at all.

        THE COUNTERS ARE RULE COUNTS, NOT MODULE COUNTS. Until Step 17 these
        columns held the number of scanner MODULES that ran, because no rule was
        reachable — `rules_executed=1` for a whole scan. They now hold what their
        names say, which is what `GET /scans/{id}` reports and what a customer
        reads as "47 checks performed".

        `severity_counts` keys are `Severity` values. Unknown keys are ignored
        rather than raising: a future severity that this method does not know
        about must not fail the only write a scan gets.
        """
        scan = await self.scans.get_by_id(scan_id)
        if scan is None:
            return None

        counts = severity_counts or {}
        now = datetime.now(UTC)
        async with transaction(self.session):
            scan.status = status
            scan.completed_at = now
            scan.duration_ms = duration_ms
            scan.rules_total = rules_total
            scan.rules_executed = rules_executed
            scan.rules_passed = rules_passed
            scan.rules_failed = rules_failed
            scan.rules_skipped = rules_skipped
            scan.findings_count = findings_count
            scan.critical_count = counts.get("critical", 0)
            scan.high_count = counts.get("high", 0)
            scan.medium_count = counts.get("medium", 0)
            scan.low_count = counts.get("low", 0)
            scan.info_count = counts.get("info", 0)
            # ── The score — Step 22 ───────────────────────────────────
            #
            # `None` IS WRITTEN AS `None`, NEVER COERCED TO ZERO. A failed or
            # unreachable scan assessed nothing, and `scan_sessions.py` is explicit
            # that "a score of 0 tells a customer their site scored zero when it was
            # never measured". So these are assigned unconditionally: a re-recorded
            # scan that produced no score must not keep a stale one.
            scan.security_score = security_score
            scan.grade = grade
            scan.risk_level = risk_level
            if score_algorithm_version is not None:
                # Only overwritten when scoring actually ran. The value stamped at
                # creation identifies the release that WOULD have scored it, which is
                # still the honest answer for a scan that never got that far.
                scan.score_algorithm_version = score_algorithm_version
            if rule_execution_summary is not None:
                # scan_sessions.md §5: a scan records what produced it, so a
                # finding from July stays explicable in September. This JSONB is
                # the per-rule record — outcome and duration for every rule —
                # which is what makes a scan reproducible rather than merely
                # repeatable.
                scan.rule_execution_summary = rule_execution_summary
            if failure_reason is not None:
                # Bounded: the reason originates from an exception, and an
                # unbounded message in a column is both a storage concern and a
                # place where internal detail leaks into an API response.
                scan.failure_reason = failure_reason[:100]
            if failure_detail is not None:
                scan.failure_detail = failure_detail[:1000]
            await self.session.flush()

        await self.session.refresh(scan)
        await self._refresh_website_overview(scan)

        # ScanCompleted / ScanFailed — §Events.
        logger.info(
            "scan.recorded",
            scan_id=str(scan.id),
            status=status.value,
            duration_ms=duration_ms,
            failure_reason=failure_reason,
        )
        return scan

    async def _refresh_website_overview(self, scan: ScanSession) -> None:
        """Copy a completed scan's score onto the website's denormalized columns.

        WHY THIS IS NOT OPTIONAL. `projects.md` §9.4 states that every project
        aggregate "derives from the latest completed Scan Session of each website in
        the project, using the denormalized overview columns", and
        `FILTERING_AND_SORTING.md` §5.2 makes `latest_security_score` a FILTERABLE
        field on the websites collection — "show me every website scoring below 60"
        is an indexed range scan, "not computed at request time".

        Without this the columns stay null forever and both are silently broken: the
        project score reports no data for websites that have been scanned, and the
        filter returns nothing.

        ONLY A COMPLETED FULL SCAN UPDATES THEM, and both filters matter:

          * A FAILED scan must not blank a website's last known good score. The
            score would read null — "never scanned" — for a site scanned yesterday.
          * A VERIFICATION scan runs one rule, so its score describes one rule. Left
            unfiltered, verifying one header fix would overwrite the site's whole
            posture with a one-rule figure.

        BEST EFFORT, DELIBERATELY. A failure here logs and returns: the scan itself
        is recorded and immutable, and refusing to acknowledge a completed scan
        because a denormalized copy failed would leave it at `running` and block the
        website. The columns are a cache of data that still exists on the scan.
        """
        if scan.status is not ScanStatus.COMPLETED or scan.scan_type is not ScanType.FULL_SCAN:
            return

        try:
            website = await self.websites.get_by_id(scan.website_id)
            if website is None:  # pragma: no cover - the FK guarantees it exists
                return
            async with transaction(self.session):
                website.latest_scan_id = scan.id
                website.latest_scan_at = scan.completed_at
                website.latest_security_score = scan.security_score
                website.latest_grade = scan.grade
                await self.session.flush()
        except Exception as exc:  # pragma: no cover - defence in depth
            logger.warning(
                "scan.website_overview_refresh_failed",
                scan_id=str(scan.id),
                website_id=str(scan.website_id),
                error_class=type(exc).__name__,
            )

    # ── Context ───────────────────────────────────────────────────────

    async def build_context(self, scan_id: UUID, request_id: str | None = None) -> ScanContext:
        """Assemble the immutable context a worker hands to the orchestrator.

        BUILT IN THE WORKER, from the scan id alone. CELERY.md §6.6 requires
        task arguments to be identifiers only — a serialized context in the
        message would be stale by the time it ran, and would put a target URL
        into the broker where it outlives the scan.
        """
        scan = await self.scans.get_by_id(scan_id)
        if scan is None:
            raise NotFoundError()

        website = await self.websites.get_by_id(scan.website_id)
        if website is None:
            raise NotFoundError()

        from app.repositories.project import ProjectRepository

        project = await ProjectRepository(self.session).get_by_id(website.project_id)
        if project is None:
            raise NotFoundError()

        # §10.1 — "Disabling a rule takes effect on subsequent scans." THIS QUERY IS
        # WHAT MAKES THAT SENTENCE TRUE. `list_executable()` returns the rules the
        # catalog permits (`status = production AND is_enabled`), and the registry
        # applies it as a veto: it can stop a rule the code says is runnable, never
        # enable one the code does not have.
        #
        # Until this existed, `PATCH /admin/security-checks/{rule_id}` wrote to a
        # column nothing read — an administrator disabling a rule got `200 OK`,
        # watched the catalog change, and the rule kept firing on every scan.
        from app.repositories.security_check import SecurityCheckRepository

        executable = frozenset(
            check.rule_id for check in await SecurityCheckRepository(self.session).list_executable()
        )

        return ScanContext(
            enabled_rule_ids=executable,
            scan_id=scan.id,
            scan_number=scan.scan_number,
            scan_type=scan.scan_type.value,
            website_id=website.id,
            primary_url=website.primary_url,
            normalized_domain=website.normalized_domain,
            project_id=project.id,
            owner_id=project.owner_id,
            scanner_version=scan.scanner_version,
            rule_set_version=scan.rule_set_version,
            knowledge_base_version=scan.knowledge_base_version,
            score_algorithm_version=scan.score_algorithm_version,
            request_id=request_id,
            timeout_seconds=DEFAULT_SCAN_TIMEOUT_SECONDS,
            request_timeout_seconds=DEFAULT_REQUEST_TIMEOUT_SECONDS,
            source_scan_id=scan.previous_scan_id,
            started_at=scan.started_at,
        )

    async def is_cancelled(self, scan_id: UUID) -> bool:
        """Whether a scan was cancelled after being enqueued.

        Polled by the orchestrator between modules. A scan cancelled while
        queued may still have its task delivered, and this is how the worker
        learns to stop.
        """
        scan = await self.scans.get_by_id(scan_id)
        return scan is not None and scan.status is ScanStatus.CANCELLED

    @staticmethod
    def estimated_duration_seconds(scan_type: ScanType) -> int:
        """§5.2 and §5.3's `estimated_duration_seconds`."""
        return (
            ESTIMATED_VERIFICATION_SCAN_SECONDS
            if scan_type is ScanType.VERIFICATION_SCAN
            else ESTIMATED_FULL_SCAN_SECONDS
        )


__all__ = [
    "ACTIVE_STATUSES",
    "MAX_CONCURRENT_SCANS_PER_DOMAIN",
    "MAX_SCANS_PER_DOMAIN_PER_HOUR",
    "RULE_SET_VERSION",
    "SCANNER_VERSION",
    "ScanService",
]
