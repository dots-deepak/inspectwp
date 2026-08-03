"""WebsiteService — the business rules for websites.

PURPOSE
    Implement docs/04_API/websites.md §5 to §11: registration with URL
    normalization and SSRF validation, the archive/restore/delete lifecycle,
    project moves, and the security overview.

RESPONSIBILITIES
    Every decision. What a URL normalizes to, whether a target may be
    registered, whether a project move is permitted, what a delete cascades to.

ARCHITECTURE DECISIONS
    * OWNERSHIP IS RESOLVED THROUGH THE PROJECT, never denormalized onto the
      website. §9 of the entity document and §13.1 of the API document both
      model it as `websites -> projects.user_id = current_user`.
    * DNS RESOLUTION RUNS IN A THREAD. It is blocking IO against a nameserver
      a hostile registrant controls, so calling it inline would let one
      registration stall the event loop.
    * The resolver is INJECTED, so tests exercise the blocking logic without a
      network and without flakiness.

VALIDATION RULES
    Delegated to `app/utils/url.py`, which implements §6.3's rejected classes
    and INPUT_VALIDATION.md §6.3-§6.9.

SECURITY CONSIDERATIONS
    THIS SERVICE IS THE SSRF BOUNDARY AT REGISTRATION. websites.md §1: getting
    URL validation wrong "turns a passive security scanner into a server-side
    request forgery proxy and an unwitting load generator — the two failure
    modes that would most directly violate the ethical commitments in
    PROJECT_VISION.md §13."

    Registration performs NO outbound HTTP request. §5.2: "registration
    performs no outbound request beyond DNS validation." Detection fields stay
    null until a scan runs, which keeps this endpoint from being a
    request-generation tool.

    An unowned website is answered 404, never 403 (§13.1).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import NotFoundError, ValidationFailedError
from app.exceptions.database import ResourceConflictError
from app.exceptions.project import InvalidStateTransitionError
from app.exceptions.website import (
    ProjectArchivedError,
    WebsiteArchivedError,
    WebsiteUrlTakenError,
)
from app.models.enums import ProjectStatus, ScanType, VerificationStatus, WebsiteStatus
from app.models.website import Website
from app.repositories.pagination import Page
from app.repositories.project import ProjectRepository
from app.repositories.website import WebsiteRepository
from app.utils.slug import unique_slug
from app.utils.url import (
    RESERVED_WEBSITE_SLUGS,
    Resolver,
    UrlValidationError,
    domain_to_slug,
    normalize_url,
    system_resolver,
    validate_target,
)

logger = get_logger(__name__)


class WebsiteService:
    """Website business logic.

    Constructed per request with a session, so it holds no cross-request
    state — a module-level cache of websites would be a cross-tenant leak.
    """

    def __init__(self, session: AsyncSession, *, resolver: Resolver | None = None) -> None:
        self.session = session
        self.websites = WebsiteRepository(session)
        self.projects = ProjectRepository(session)
        # Defaults to the real system resolver. Tests inject a stub so the
        # blocking logic is exercised deterministically — §17 requires the
        # DNS-blocking test to "fail the build if broken", which means it must
        # not depend on a live DNS record.
        self._resolver = resolver or system_resolver

    # ── Read ──────────────────────────────────────────────────────────

    async def get(self, website_id: UUID, owner_id: UUID) -> Website:
        """Fetch one website the caller owns.

        RAISES `NotFoundError` FOR BOTH "does not exist" AND "not yours"
        (§13.1). The repository applies the ownership join as a predicate, so
        an unowned row is never loaded — this method cannot leak it by
        accident, because it never has it.

        A soft-deleted website is also not found (§10.3), inherited from the
        base select rather than re-implemented.
        """
        website = await self.websites.get_owned(website_id, owner_id)
        if website is None:
            raise NotFoundError()
        return website

    async def list(
        self,
        owner_id: UUID,
        *,
        query: str | None = None,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        include_total: bool = False,
    ) -> Page[Website]:
        """List the caller's websites — §9.1.

        ARCHIVED WEBSITES ARE INCLUDED BY DEFAULT, matching the project rule:
        a user who archived an asset and wants it back must be able to find it.
        `status=archived` narrows to them; `status=active` excludes them.

        SOFT-DELETED WEBSITES ARE NEVER INCLUDED and there is no filter to
        request them (§10.3: the website "returns 404 on every subsequent
        request"). This is a deliberate divergence from the Step 7 brief, which
        listed a `deleted` filter.
        """
        return await self.websites.search_for_owner(
            owner_id,
            query=query,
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
        project_id: UUID,
        name: str,
        raw_url: str,
        default_scan_type: ScanType = ScanType.FULL_SCAN,
        auto_scan_enabled: bool = False,
    ) -> Website:
        """Register a website — §5.

        THE ORDER OF OPERATIONS IS DELIBERATE:

          1. Resolve and validate the PROJECT first. An unowned project must
             404 before anything else runs, so a caller cannot use registration
             timing to probe which project ids exist.
          2. Normalize the URL (§6.1).
          3. Validate the target, including DNS (§6.3, §6.4). This is the SSRF
             boundary.
          4. Check for a duplicate (§5.4).
          5. Derive the slug (§7) and insert.

        Steps 2 and 3 come before the duplicate check because a malformed URL
        has no normalized domain to check against — and because reporting
        "already registered" for an invalid URL would be nonsense.

        A NEW WEBSITE IS `pending_verification` AND CANNOT BE SCANNED (§5.2).
        Detection fields stay null: "registration performs no outbound request
        beyond DNS validation."
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()
        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()

        normalized = await self._normalize_and_validate(raw_url)

        duplicate = await self.websites.find_duplicate_for_owner(
            owner_id, normalized.normalized_domain
        )
        if duplicate is not None:
            existing_project = await self.projects.get_owned(duplicate.project_id, owner_id)
            raise WebsiteUrlTakenError(
                normalized.normalized_domain,
                existing_website_id=duplicate.id,
                existing_project_id=duplicate.project_id,
                existing_project_name=existing_project.name if existing_project else None,
            )

        slug = await self._derive_slug(project_id, normalized.normalized_domain)

        try:
            async with transaction(self.session):
                website = await self.websites.create(
                    project_id=project_id,
                    name=name.strip(),
                    primary_url=normalized.primary_url,
                    display_url=normalized.display_url,
                    normalized_domain=normalized.normalized_domain,
                    slug=slug,
                    status=WebsiteStatus.PENDING_VERIFICATION,
                    verification_status=VerificationStatus.PENDING,
                    default_scan_type=default_scan_type,
                    auto_scan_enabled=auto_scan_enabled,
                )
        except ResourceConflictError as exc:
            # The race the pre-check cannot close: another transaction
            # committed the same (project_id, normalized_domain) in between.
            raise WebsiteUrlTakenError(normalized.normalized_domain) from exc

        logger.info(
            "website.created",
            website_id=str(website.id),
            project_id=str(project_id),
            owner_id=str(owner_id),
            # The DOMAIN is logged; the resolved address deliberately is not —
            # §6.5 keeps resolution results out of anything a caller can read.
            normalized_domain=website.normalized_domain,
        )
        return website

    # ── Update ────────────────────────────────────────────────────────

    async def update(self, website_id: UUID, owner_id: UUID, changes: dict[str, Any]) -> Website:
        """Apply changes to a website — §9.2, §9.3.

        AN ARCHIVED WEBSITE REJECTS EDITS with `403 resource_archived` (§9.5),
        matching the project rule: archival must actually prevent management,
        or it is a display flag.

        A PROJECT MOVE IS VALIDATED AS A SEPARATE CONCERN (§9.3), because it
        crosses a containment boundary and the target has its own rules — owned
        by the caller, not archived, slug re-checked for uniqueness there.
        """
        website = await self.get(website_id, owner_id)

        if website.status == WebsiteStatus.ARCHIVED:
            raise WebsiteArchivedError()

        if not changes:
            return website

        moved_to: UUID | None = None
        target_project_id = changes.get("project_id")
        if target_project_id is not None and target_project_id != website.project_id:
            moved_to = await self._validate_move(website, owner_id, target_project_id)
            # §9.3: "The slug is re-checked for uniqueness in the target
            # project and suffixed on collision." Slugs are unique per project,
            # so a move can collide even though nothing about the website
            # changed.
            changes["slug"] = await self._derive_slug(
                target_project_id, website.normalized_domain, exclude=website.slug
            )

        try:
            async with transaction(self.session):
                await self.websites.update(website, **changes)
        except ResourceConflictError as exc:
            raise WebsiteUrlTakenError(website.normalized_domain) from exc

        await self.session.refresh(website)

        logger.info(
            "website.updated",
            website_id=str(website.id),
            owner_id=str(owner_id),
            fields=sorted(changes),
        )
        if moved_to is not None:
            # §15 records a move as its own audit event, separate from an
            # ordinary update — it changes which project's dashboard the asset
            # appears in, which is a materially different change.
            logger.info(
                "website.moved",
                website_id=str(website.id),
                owner_id=str(owner_id),
                to_project_id=str(moved_to),
            )
        return website

    async def _validate_move(
        self, website: Website, owner_id: UUID, target_project_id: UUID
    ) -> UUID:
        """Validate a move to another project — §9.3.

        THE TARGET MUST BE OWNED BY THE CALLER. §9.3: "A website cannot be
        reassigned directly between users. Moving between projects of the same
        user does not cross an ownership boundary, so it is permitted; the
        target project's ownership is validated on write."

        An unowned target returns 404 rather than 403, so a caller cannot use
        a move attempt to discover which project ids exist. §17 requires this:
        "Move to another user's project — Returns 404."

        SCAN HISTORY MOVES WITH THE WEBSITE and requires no work here — §9.3:
        "they belong to the website, not the project." Findings and reports
        reference the website, so nothing has to be rewritten.
        """
        target = await self.projects.get_owned(target_project_id, owner_id)
        if target is None:
            raise NotFoundError()
        if target.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()
        return target.id

    # ── Lifecycle ─────────────────────────────────────────────────────

    async def archive(self, website_id: UUID, owner_id: UUID) -> Website:
        """Archive a website — §10.1.

        REJECTS AN ALREADY-ARCHIVED WEBSITE with `409
        invalid_state_transition` (§10.4) rather than succeeding silently.

        SCAN HISTORY IS UNTOUCHED. §10.1 preserves "every Scan Session, Finding
        Instance, and Report", and §8 of the entity document requires archived
        websites to retain all historical security information. Archival hides
        an asset from active management without touching what it produced.

        The denormalized score columns are LEFT AS THEY ARE. An archived
        website keeps its last known posture, so restoring it does not present
        a previously-scanned asset as never scanned.
        """
        website = await self.get(website_id, owner_id)

        if website.status == WebsiteStatus.ARCHIVED:
            raise InvalidStateTransitionError(str(website.status), "archive")

        async with transaction(self.session):
            website.status = WebsiteStatus.ARCHIVED
            website.archived_at = datetime.now(UTC)
            await self.session.flush()

        await self.session.refresh(website)

        logger.info(
            "website.archived",
            website_id=str(website.id),
            owner_id=str(owner_id),
            scan_history_preserved=True,
        )
        return website

    async def restore(self, website_id: UUID, owner_id: UUID) -> Website:
        """Restore an archived website — §10.2.

        RESTORES TO `active` OR `pending_verification`, depending on
        verification state. §10.2: "Restores `status` to `active`, or to
        `pending_verification` if verification expired while archived."

        Since Step 7 does not implement verification, an unverified website
        restores to `pending_verification` — which is correct rather than a
        placeholder: it has genuinely never been verified, so presenting it as
        active would claim a proof of control that was never established.

        RESTORING INTO AN ARCHIVED PROJECT IS REFUSED with `409
        project_archived` (§10.2): "The project must be restored first, since a
        website cannot be active inside an inactive container."
        """
        website = await self.get(website_id, owner_id)

        if website.status != WebsiteStatus.ARCHIVED:
            raise InvalidStateTransitionError(str(website.status), "restore")

        project = await self.projects.get_owned(website.project_id, owner_id)
        if project is None:
            raise NotFoundError()
        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()

        async with transaction(self.session):
            website.status = (
                WebsiteStatus.ACTIVE
                if website.verification_status == VerificationStatus.VERIFIED
                else WebsiteStatus.PENDING_VERIFICATION
            )
            website.archived_at = None
            await self.session.flush()

        await self.session.refresh(website)

        logger.info(
            "website.restored",
            website_id=str(website.id),
            owner_id=str(owner_id),
            restored_to=str(website.status),
        )
        return website

    async def delete(self, website_id: UUID, owner_id: UUID, *, confirmation: str) -> None:
        """Soft-delete a website — §10.3.

        THE CONFIRMATION MUST EQUAL `normalized_domain`. Checked AFTER
        ownership resolution, so a wrong confirmation on a website you do not
        own still returns 404 rather than revealing the domain — §17's
        "Ownership isolation" assertion applies to this path too.

        SOFT DELETE ONLY. relationships.md §15 "states plainly that deleting a
        website should never remove scan sessions, findings, or reports"
        (§10.3). Those records are immutable under ADR-010, and immutability a
        delete request can override is not immutability.
        """
        website = await self.get(website_id, owner_id)

        if confirmation.strip().lower() != website.normalized_domain:
            raise ValidationFailedError(
                "The confirmation value does not match the website domain.",
                details={
                    "fields": [
                        {
                            "field": "confirmation",
                            "code": "confirmation_mismatch",
                            "message": "Type the website domain exactly to confirm deletion.",
                        }
                    ]
                },
            )

        async with transaction(self.session):
            await self.websites.delete(website)

        logger.info(
            "website.deleted",
            website_id=str(website.id),
            owner_id=str(owner_id),
            scan_history_preserved=True,
        )

    # ── Overview ──────────────────────────────────────────────────────

    async def overview(self, website_id: UUID, owner_id: UUID) -> dict[str, Any]:
        """Security overview — §11.

        SHAPE-COMPLETE, VALUES PARTIAL, and the boundary is exact.

        REAL, read from denormalized columns: score, grade, scan reference,
        every severity count, total scan count, and the infrastructure
        detection fields. They are null or zero because no scan has run — which
        is exactly what §11.4 requires them to be, not a placeholder.

        PLACEHOLDER, awaiting Finding Instances: `category_breakdown`,
        `top_findings`, `resolved_total`, `false_positive_total`, and `trend`.
        Returned as empty lists and nulls rather than omitted, so the response
        shape is stable and a frontend can build against the real contract now.

        §11.4's rule is honoured throughout: "A score of `0` means 'scanned and
        catastrophic'. A score of `null` means 'not yet scanned'."
        """
        website = await self.get(website_id, owner_id)

        return {
            "website_id": website.id,
            "website_name": website.name,
            "primary_url": website.primary_url,
            "normalized_domain": website.normalized_domain,
            "status": website.status,
            "verification_status": website.verification_status,
            "current": {
                "security_score": website.latest_security_score,
                "grade": website.latest_grade,
                # Risk level is derived from the score by the Security Score
                # Engine; deriving it here would duplicate that rule and the
                # two would eventually disagree.
                "risk_level": None,
                "scan_id": website.latest_scan_id,
                "scan_number": None,
                "scanned_at": website.latest_scan_at,
                "scanner_version": None,
                "rule_set_version": None,
            },
            "findings": {
                "open_total": website.open_finding_count,
                "critical": website.critical_count,
                "high": website.high_count,
                "medium": website.medium_count,
                "low": website.low_count,
                "info": website.info_count,
                # Needs Finding Instances — see the docstring.
                "resolved_total": 0,
                "false_positive_total": 0,
            },
            "category_breakdown": [],
            "top_findings": [],
            "infrastructure": {
                "platform": website.platform,
                "cms_version_detected": website.cms_version_detected,
                "hosting_provider": website.hosting_provider,
                "cdn_detected": None,
                "waf_detected": None,
                "server_software": None,
                "ip_address": website.last_known_ip,
                "country_code": website.country_code,
                # NULL, NOT DERIVED FROM THE SCHEME. `https_enabled` is a
                # DETECTION result — whether the site actually serves HTTPS —
                # not a restatement of what the user typed. Inferring it from
                # `primary_url` would report a site as HTTPS-enabled because it
                # was registered that way, which is the exact opposite of what
                # SSL-001 exists to detect.
                "https_enabled": None,
                "tls_version": None,
                "certificate_expires_at": None,
            },
            "trend": {
                "previous_score": None,
                "score_change": None,
                "direction": "unknown",
                "scans_last_30_days": 0,
                "new_findings_last_scan": 0,
                "resolved_findings_last_scan": 0,
            },
            "activity": {
                "total_scan_count": website.total_scan_count,
                "first_scan_at": None,
                "last_scan_at": website.latest_scan_at,
                "running_scan_id": None,
                "next_scheduled_scan_at": None,
            },
            "computed_at": datetime.now(UTC),
        }

    # ── Internals ─────────────────────────────────────────────────────

    async def _normalize_and_validate(self, raw_url: str):
        """Normalize a URL and run the SSRF checks — §6.

        DNS RESOLUTION RUNS IN A THREAD. `system_resolver` is blocking IO
        against a nameserver the REGISTRANT CONTROLS. Calling it inline would
        let one registration of a domain whose nameserver never answers stall
        the entire event loop — a denial of service that costs the attacker one
        request.

        `UrlValidationError` carries the documented field code, which is
        translated here into the §6.6 field-error envelope so the client sees
        `blocked_url_target` rather than a generic message.
        """
        try:
            normalized = normalize_url(raw_url)
        except UrlValidationError as exc:
            raise self._field_error(exc, raw_url) from exc

        try:
            await asyncio.to_thread(validate_target, normalized, resolver=self._resolver)
        except UrlValidationError as exc:
            raise self._field_error(exc, raw_url) from exc

        return normalized

    @staticmethod
    def _field_error(exc: UrlValidationError, raw_url: str) -> ValidationFailedError:
        """Translate a URL rejection into the §6.6 error envelope.

        The submitted value IS echoed back, matching §6.6's example. That is
        safe here: it is the caller's own input, and showing it is what lets a
        UI highlight the offending field.
        """
        return ValidationFailedError(
            "The request contains 1 invalid field.",
            details={
                "fields": [
                    {
                        "field": "primary_url",
                        "code": str(exc.code),
                        "message": str(exc),
                        "value": raw_url[:200],
                    }
                ]
            },
        )

    async def _derive_slug(
        self, project_id: UUID, normalized_domain: str, *, exclude: str | None = None
    ) -> str:
        """Derive a slug unique within the project — §7.

        `exclude` lets a MOVE keep its slug when the target project has no
        collision: without it, moving a website would always suffix, because
        its own current slug would look like a competing one.
        """
        taken = await self.websites.slugs_in_project(project_id)
        if exclude is not None:
            taken.discard(exclude)
        base = domain_to_slug(normalized_domain)
        return unique_slug(
            base,
            taken | RESERVED_WEBSITE_SLUGS,
            fallback="website",
        )


__all__ = ["WebsiteService"]
