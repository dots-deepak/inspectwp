"""FindingService — reading findings, and moving their lifecycle.

PURPOSE
    Implement docs/04_API/findings.md §5 to §9: retrieval, filtering, the evidence
    object, and the lifecycle transitions a user may request.

RESPONSIBILITIES
    Ownership, query assembly, and the read-side joins a finding payload needs. Every
    lifecycle DECISION belongs to `scanners/findings/lifecycle.py`; this calls it.

ARCHITECTURE DECISIONS

    FINDINGS ARE CREATED ONLY BY THE SCANNER, AND THIS SERVICE HAS NO CREATE METHOD.
    §4: "A client-created finding would be an assertion with no evidence, which
    contradicts the evidence-driven principle in `RULE_ENGINE.md` §2." The absence of
    the method is the enforcement — no route, no permission and no future grant can
    reach a creation path that does not exist.

    THE CONTEXT JOINS ARE BATCHED PER PAGE, NEVER PER ROW.
    A finding payload needs four values it does not store: `project_id`, `title`,
    `category`, and the standards mappings. Resolved naively that is four queries per
    finding — 200 queries for a page of 50, which is the N+1 that §3.5's expansion
    mechanism exists to avoid. `_load_contexts` issues three queries for a whole page
    regardless of its size.

    HISTORY IS DERIVED ON THE DETAIL PAYLOAD ONLY.
    `FindingHistory` needs the whole series for a fingerprint — one indexed query per
    finding. Doing that for a page would reintroduce the N+1 the batching just
    removed, so the list omits the history fields rather than guessing them. §3.1's
    `occurrence_count` appears on the detail view, which is where a user asks "how
    long has this been here".

SECURITY CONSIDERATIONS
    * Ownership is a WHERE clause, never a post-load check (`AUTHORIZATION.md` §5.4),
      and an unowned finding is answered 404 rather than 403 (§11.1).
    * `Project.deleted_at IS NULL` is part of every ownership predicate, so a
      soft-deleted project's findings stop being reachable.
    * No filter can widen visibility: `FindingQuery.owner_id` is set by the route from
      the authenticated user and is not a request parameter (§3.5).

FUTURE INTEGRATION
    `GET /findings/{id}/guidance` (§7) belongs to Step 22, which owns article
    rendering; `POST /findings/{id}/verify` (§10) belongs to Step 26, which owns
    verification scans. Both are declared in the roadmap rather than stubbed, because
    a route that returns a partial article is harder to remove than one that does not
    exist.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import NotFoundError
from app.models.enums import FindingStatus
from app.models.finding_instance import FindingInstance
from app.models.knowledge_base import KnowledgeBase
from app.models.security_check import SecurityCheck
from app.models.website import Website
from app.repositories.finding import FindingQuery, FindingRepository
from app.repositories.knowledge_base import KnowledgeBaseRepository
from app.repositories.pagination import Page
from app.repositories.security_check import SecurityCheckRepository
from app.repositories.website import WebsiteRepository
from app.scanners.findings.lifecycle import (
    FalsePositiveReason,
    FindingLifecycle,
    TransitionOutcome,
)
from app.scanners.findings.serializer import (
    FindingContext,
    FindingHistory,
    serialize_finding,
)

logger = get_logger(__name__)

#: §9.6 — a suppression lasts twelve months, "then expires".
#:
#: DECLARED, NOT ENFORCED. Suppression needs a table this schema does not have, and
#: §9.6's behaviour is specific: the rule keeps EXECUTING and its findings are created
#: with `status: false_positive`. Implementing half of that — skipping the rule —
#: would create the permanent blind spot §9.6 warns about: "Skipping the rule would
#: create a permanent blind spot, which is how suppression features become security
#: incidents."
SUPPRESSION_MONTHS = 12


class FindingService:
    """Finding read and lifecycle business logic."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.findings = FindingRepository(session)
        self.websites = WebsiteRepository(session)
        self.checks = SecurityCheckRepository(session)
        self.articles = KnowledgeBaseRepository(session)
        self.lifecycle = FindingLifecycle()

    # ── Read ──────────────────────────────────────────────────────────

    async def get(self, finding_id: UUID, owner_id: UUID) -> FindingInstance:
        """One finding the caller owns, or 404 — §11.1."""
        finding = await self.findings.get_owned(finding_id, owner_id)
        if finding is None:
            raise NotFoundError()
        return finding

    async def get_payload(
        self, finding_id: UUID, owner_id: UUID, *, include_evidence: bool = False
    ) -> dict[str, Any]:
        """§3.1's representation WITH history — the detail view.

        The series is loaded by `(website_id, rule_id)` and then narrowed to the rows
        sharing this finding's fingerprint. Two steps rather than one because the
        composite index `idx_finding_instances_website_rule` can serve the first and
        nothing can serve the second — a fingerprint is not a column, by the design
        argued in `deduplicator.py`.

        The rule id is the correct coarse filter: a fingerprint always contains one, so
        every row sharing a fingerprint shares the rule.
        """
        finding = await self.get(finding_id, owner_id)
        contexts = await self._load_contexts([finding])
        history = await self._history_for(finding)
        return serialize_finding(
            finding,
            contexts[finding.id],
            history=history,
            include_evidence=include_evidence,
        )

    async def list_payloads(
        self,
        query: FindingQuery,
        *,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        max_limit: int | None = None,
        include_total: bool = False,
    ) -> tuple[list[dict[str, Any]], Page[FindingInstance]]:
        """A page of §3.1 representations, WITHOUT the history fields.

        Returns the payloads and the page, because the route needs the pagination
        metadata and the payloads are not on the page object.
        """
        page = await self.findings.search(
            query,
            sort=sort,
            cursor=cursor,
            limit=limit,
            max_limit=max_limit,
            include_total=include_total,
        )
        contexts = await self._load_contexts(page.items)
        payloads = [
            serialize_finding(finding, contexts[finding.id]) for finding in page.items
        ]
        return payloads, page

    async def evidence_payload(self, finding_id: UUID, owner_id: UUID) -> dict[str, Any]:
        """§6.3's evidence object.

        A finding with no evidence returns the envelope with `evidence: null` (§6.8) —
        `finding_instances.md` §14 permits empty evidence "only where a rule explicitly
        allows it — typically informational findings such as `WP-001 WordPress
        Detected`, where the detection itself is the observation".
        """
        finding = await self.get(finding_id, owner_id)
        evidence = finding.evidence if isinstance(finding.evidence, dict) else None
        steps = evidence.get("verification_steps") if evidence else None
        items = evidence.get("items") if evidence else None

        return {
            "finding_id": finding.id,
            "rule_id": finding.rule_id,
            "rule_version": finding.rule_version,
            "collected_at": finding.detected_at,
            "confidence": finding.confidence,
            # The METHOD of the primary observation — §6.3's `detection_method`.
            "detection_method": (
                items[0].get("method")
                if isinstance(items, list) and items and isinstance(items[0], dict)
                else None
            ),
            "evidence": evidence,
            "verification_steps": list(steps) if isinstance(steps, list) else [],
            "reproducible": bool(evidence and evidence.get("reproducible")),
        }

    # ── Lifecycle ─────────────────────────────────────────────────────

    async def transition(
        self,
        finding_id: UUID,
        owner_id: UUID,
        *,
        status: FindingStatus,
        note: str | None = None,
    ) -> tuple[FindingInstance, TransitionOutcome]:
        """Move a finding's lifecycle at the user's request — §8.

        THE SERVICE DOES NOT DECIDE WHAT IS PERMITTED. `FindingLifecycle` holds the
        two transition tables, and the one for users has no edge to `resolved` — see
        §8.5. Putting the check here as a conditional is how that guarantee gets lost
        in a later refactor.
        """
        finding = await self.get(finding_id, owner_id)

        # THE REFUSAL HAPPENS BEFORE THE TRANSACTION OPENS, and that ordering matters.
        # `FindingLifecycle` validates before it mutates, so raising here leaves the
        # object untouched — whereas raising INSIDE the block would roll back a
        # transaction the caller may be sharing, turning a business refusal into a
        # discarded unit of work. `ScanService.create` runs its gates the same way.
        outcome = self.lifecycle.user_transition(
            finding, status, actor_id=owner_id, note=note
        )
        async with transaction(self.session):
            await self.session.flush()
        await self.session.refresh(finding)
        return finding, outcome

    async def mark_false_positive(
        self,
        finding_id: UUID,
        owner_id: UUID,
        *,
        reason: FalsePositiveReason,
        note: str,
        apply_to_future_scans: bool = False,
    ) -> tuple[FindingInstance, TransitionOutcome, dict[str, Any]]:
        """§9 — record a disputed detection. Returns the suppression descriptor too.

        THE SUPPRESSION IS REPORTED AS NOT ACTIVE WHEN IT WAS REQUESTED.
        §9.6's suppression needs storage this schema does not have, and the honest
        response is to say so rather than to return `apply_to_future_scans: true` for
        something that will not happen. A client told a rule is suppressed and then
        shown the finding again next scan has been misled by the API, not by the
        scanner.
        """
        finding = await self.get(finding_id, owner_id)
        # Refused before the transaction opens — see `transition`.
        outcome = self.lifecycle.mark_false_positive(
            finding, actor_id=owner_id, reason=reason, note=note
        )
        async with transaction(self.session):
            await self.session.flush()
        await self.session.refresh(finding)

        suppression: dict[str, Any] = {
            "reason": reason.value,
            "note": note,
            "marked_at": finding.updated_at,
            "marked_by": str(owner_id),
            "apply_to_future_scans": False,
            "suppression": None,
        }
        if apply_to_future_scans:
            suppression["suppression_status"] = "not_supported"
            suppression["suppression_note"] = (
                "Per-rule suppression is not yet available, so this finding was "
                "recorded as a false positive without suppressing the rule. The rule "
                "will report again on the next scan."
            )
        return finding, outcome, suppression

    def score_impact(self) -> dict[str, Any]:
        """§9.4's `score_impact`. See §9.5 for why nothing is recalculated."""
        return {
            "excluded_from_score": True,
            "recalculated_score": None,
            "note": (
                "The security score of the originating scan is immutable. Future scans "
                "will exclude this rule while suppression is active."
            ),
        }

    # ── History ───────────────────────────────────────────────────────

    async def history(self, finding_id: UUID, owner_id: UUID) -> FindingHistory:
        """The derived history of one finding's series."""
        finding = await self.get(finding_id, owner_id)
        return await self._history_for(finding)

    async def _history_for(self, finding: FindingInstance) -> FindingHistory:
        """Load the series and derive history. See `get_payload` for the two-step."""
        from app.scanners.findings.deduplicator import fingerprint_of_row

        target = fingerprint_of_row(finding)
        candidates = await self.findings.series_for_rule(
            finding.website_id, finding.rule_id
        )
        series = [row for row in candidates if fingerprint_of_row(row) == target]
        return FindingHistory.from_series(series, current=finding)

    # ── Context joins ─────────────────────────────────────────────────

    async def _load_contexts(
        self, findings: list[FindingInstance]
    ) -> dict[UUID, FindingContext]:
        """Resolve the four joined values for a whole page — three queries, not 4N.

        Every value comes from a table the finding already references by foreign key,
        and is resolved at read time rather than denormalised onto the row, which is
        what §3.3 requires.
        """
        if not findings:
            return {}

        website_ids = sorted({finding.website_id for finding in findings})
        check_ids = sorted({finding.security_check_id for finding in findings})
        article_ids = sorted({finding.knowledge_base_id for finding in findings})

        websites: list[Website] = await self.websites.get_all(
            filters={"id": website_ids}, sort="id"
        )
        checks: list[SecurityCheck] = await self.checks.get_all(
            filters={"id": check_ids}, sort="id"
        )
        articles: list[KnowledgeBase] = await self.articles.get_all(
            filters={"id": article_ids}, sort="id"
        )

        project_by_website = {row.id: row.project_id for row in websites}
        check_by_id = {row.id: row for row in checks}
        article_by_id = {row.id: row for row in articles}

        contexts: dict[UUID, FindingContext] = {}
        for finding in findings:
            check = check_by_id.get(finding.security_check_id)
            article = article_by_id.get(finding.knowledge_base_id)
            contexts[finding.id] = FindingContext(
                project_id=project_by_website.get(finding.website_id),
                # The PINNED article's title, resolved through the finding's own FK —
                # never the current version's. §3.4: titles are stable across versions,
                # and the pin is what keeps a historical report accurate.
                title=article.title if article else finding.rule_id,
                category=str(check.category) if check else "",
                # §3.1 carries SINGULAR `owasp_category` and `cwe_id` while the catalog
                # stores arrays (`security_checks.md` §11, §12 say "one or more"). The
                # PRIMARY mapping — the first — is what the payload reports; the full
                # set is available on the security check itself through §3.5's
                # `expand=security_check`.
                owasp_category=_first(check.owasp_categories if check else None),
                cwe_id=_first(check.cwe_ids if check else None),
                current_knowledge_base_version=None,
            )
        return contexts


def _first(values: list[str] | None) -> str | None:
    return values[0] if values else None


__all__ = ["SUPPRESSION_MONTHS", "FindingService"]
