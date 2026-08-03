"""ProjectService — the business rules for projects.

PURPOSE
    Implement the behaviour in docs/04_API/projects.md §6 to §12: creation with
    slug derivation, uniqueness, the archive/restore/delete lifecycle, and the
    summary aggregate.

RESPONSIBILITIES
    Every decision. Uniqueness, slug generation, state transitions, what a
    delete cascades to, what a summary contains. The repository below it only
    reads and writes rows; the router above it only speaks HTTP.

ARCHITECTURE DECISIONS
    * OWNERSHIP IS A PARAMETER, NOT A LOOKUP. Every method takes `owner_id`
      from the authenticated principal and passes it down as a query
      predicate. This layer never re-derives identity.
    * TRANSACTIONS ARE OWNED HERE, matching DATABASE_SCHEMA.md §19. Archiving a
      project and its websites is one unit of work: a half-archived project is
      a state the lifecycle does not define.
    * The service raises DOMAIN exceptions and never HTTP ones, per
      DEVELOPMENT_BLUEPRINT.md §9.

SECURITY CONSIDERATIONS
    * A project the caller does not own is INDISTINGUISHABLE from one that does
      not exist. Both produce `NotFoundError` -> 404, per §13.1 and
      API_GUIDELINES.md §13.4. A 403 would confirm existence and make UUIDs an
      enumeration oracle.
    * Deletion is soft and NEVER cascades to scan history (§12.4). ADR-010
      makes completed scans immutable, and "immutability that any delete
      request can override is not immutability".
    * The uniqueness pre-check is advisory; the partial unique index is
      authoritative. Two concurrent creates are arbitrated by the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import NotFoundError, ValidationFailedError
from app.exceptions.database import ResourceConflictError
from app.exceptions.project import (
    InvalidStateTransitionError,
    ProjectArchivedError,
    ProjectNameTakenError,
)
from app.models.enums import ProjectStatus, WebsiteStatus
from app.models.project import Project
from app.repositories.pagination import Page
from app.repositories.project import ProjectRepository
from app.utils.slug import unique_slug

logger = get_logger(__name__)


@dataclass(slots=True)
class ProjectWithCount:
    """A project paired with its website count.

    The count is not a column (projects.md §4 lists it as "Calculated values
    only", §17 forbids storing derived values), so it travels beside the model
    rather than on it. Bundling them keeps the router from having to know how
    the count was obtained.
    """

    project: Project
    website_count: int


class ProjectService:
    """Project business logic.

    Constructed per request with a session, so it holds no cross-request
    state — a module-level cache of projects would be a cross-tenant leak.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.projects = ProjectRepository(session)

    # ── Read ──────────────────────────────────────────────────────────

    async def get(self, project_id: UUID, owner_id: UUID) -> ProjectWithCount:
        """Fetch one project the caller owns — §8.1.

        RAISES `NotFoundError` FOR BOTH "does not exist" AND "not yours".
        §8.1: "A project belonging to another user returns 404
        resource_not_found, per the enumeration rule in API_GUIDELINES.md
        §13.4."

        The repository already applies `owner_id` as a predicate, so an
        unowned row is never loaded — this method cannot leak it even by
        accident, because it never has it.

        A SOFT-DELETED PROJECT IS ALSO NOT FOUND. §12.3: it "returns 404 on
        every subsequent request, including by its former owner". The base
        select excludes `deleted_at IS NOT NULL` by default, so this is
        inherited rather than re-implemented.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        counts = await self.projects.website_counts([project.id])
        return ProjectWithCount(project, counts.get(project.id, 0))

    async def list(
        self,
        owner_id: UUID,
        *,
        query: str | None = None,
        status: ProjectStatus | None = None,
        slug: str | None = None,
        sort: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        include_total: bool = False,
    ) -> tuple[Page[Project], dict[UUID, int]]:
        """List the caller's projects — §5.

        ARCHIVED PROJECTS ARE INCLUDED BY DEFAULT. §5.3 is explicit and gives
        the reason: "Hiding archived projects by default would make them
        undiscoverable — a user who archived a project and wants it back would
        have no way to find it through the API." A client wanting only active
        projects sends `status=active`.

        SOFT-DELETED PROJECTS ARE NEVER INCLUDED, and there is no filter to
        include them. §12.3: "Project no longer appears in any collection."
        This is a deliberate divergence from the Step 6 brief, which listed a
        `deleted` filter — exposing one would contradict the documented
        behaviour that a deleted project is invisible to its former owner.

        Website counts are returned ALONGSIDE the page rather than attached to
        each model, fetched in ONE batched query. §3.3 keeps this endpoint
        inside the 300 ms collection budget by refusing to do per-row
        aggregate work.
        """
        filters: dict[str, Any] = {}
        if status is not None:
            filters["status"] = status
        if slug is not None:
            filters["slug"] = slug

        page = await self.projects.search_for_owner(
            owner_id,
            query=query,
            filters=filters,
            sort=sort,
            cursor=cursor,
            limit=limit,
            include_total=include_total,
        )
        counts = await self.projects.website_counts([p.id for p in page.items])
        return page, counts

    # ── Create ────────────────────────────────────────────────────────

    async def create(
        self, *, owner_id: UUID, name: str, description: str | None
    ) -> ProjectWithCount:
        """Create a project — §6.

        UNIQUENESS IS CHECKED, THEN ENFORCED BY THE DATABASE. The pre-check
        produces the documented `409 project_name_taken` with
        `existing_project_id` in the ordinary case; the partial unique index
        arbitrates the race two concurrent creates can always produce. Neither
        alone is sufficient: the check cannot be atomic, and the index cannot
        name the conflicting project.

        THE SLUG IS DERIVED SERVER-SIDE (§6.1, §7.1) from the set of slugs the
        owner already holds, so collisions get `-2`, `-3`, and reserved words
        get a suffix rather than a rejection (§7.2).

        A PROJECT IS CREATED EMPTY (§6.2). projects.md §5 permits a project
        without websites, "which matters because the natural workflow is to
        create the container before adding assets to it".

        PLAN LIMITS ARE NOT ENFORCED HERE. §6.6 defines the error and §6.4
        lists it, but the limits themselves are configuration owned by
        RATE_LIMITING.md §7 and no plan model exists. Enforcing an invented
        limit would be worse than enforcing none.
        """
        clean_name = name.strip()

        existing = await self.projects.name_exists(owner_id, clean_name)
        if existing is not None:
            raise ProjectNameTakenError(clean_name, existing.id)

        taken = await self.projects.slugs_for_owner(owner_id)
        slug = unique_slug(clean_name, taken)

        try:
            async with transaction(self.session):
                project = await self.projects.create(
                    owner_id=owner_id,
                    name=clean_name,
                    slug=slug,
                    description=description,
                    status=ProjectStatus.ACTIVE,
                )
        except ResourceConflictError as exc:
            # The race the pre-check cannot close: another transaction
            # committed the same name or slug in between. Reported as the
            # documented conflict rather than a generic one.
            raise ProjectNameTakenError(clean_name) from exc

        logger.info(
            "project.created",
            project_id=str(project.id),
            owner_id=str(owner_id),
            slug=project.slug,
        )
        return ProjectWithCount(project, 0)

    # ── Update ────────────────────────────────────────────────────────

    async def update(
        self, project_id: UUID, owner_id: UUID, changes: dict[str, Any]
    ) -> ProjectWithCount:
        """Apply changes to a project — §8.2, §8.3.

        AN ARCHIVED PROJECT REJECTS EDITS with `403 resource_archived` (§8.4),
        rather than accepting them silently. §8.4's reasoning: projects.md §5
        says archived projects cannot accept new websites until restored, and
        "extending that to edits keeps archival a meaningful state rather than
        a display flag".

        RENAMING DOES NOT CHANGE THE SLUG (§7.3). The slug is derived once at
        creation and is immutable, because it appears in URLs people bookmark
        and share — "stability is worth more than cosmetic agreement".

        `changes` arrives already reduced to the fields the client actually
        sent, so an omitted field is genuinely absent here and cannot
        accidentally overwrite anything.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()

        if not changes:
            # A PATCH with no recognised fields is a no-op, not an error. The
            # client sent a syntactically valid request; returning the current
            # state is the honest answer.
            counts = await self.projects.website_counts([project.id])
            return ProjectWithCount(project, counts.get(project.id, 0))

        new_name = changes.get("name")
        if new_name is not None and new_name != project.name:
            # `exclude_id` so renaming a project to its own current name — or
            # to a case variant of it — is not a conflict with itself.
            clash = await self.projects.name_exists(owner_id, new_name, exclude_id=project.id)
            if clash is not None:
                raise ProjectNameTakenError(new_name, clash.id)

        try:
            async with transaction(self.session):
                await self.projects.update(project, **changes)
        except ResourceConflictError as exc:
            raise ProjectNameTakenError(new_name or project.name) from exc

        await self._reload(project)

        logger.info(
            "project.updated",
            project_id=str(project.id),
            owner_id=str(owner_id),
            fields=sorted(changes),
        )
        counts = await self.projects.website_counts([project.id])
        return ProjectWithCount(project, counts.get(project.id, 0))

    # ── Lifecycle ─────────────────────────────────────────────────────

    async def archive(
        self, project_id: UUID, owner_id: UUID, *, archive_websites: bool = True
    ) -> ProjectWithCount:
        """Archive a project — §12.1.

        REJECTS AN ALREADY-ARCHIVED PROJECT with `409
        invalid_state_transition` (§12.5) rather than succeeding silently. A UI
        that fires archive twice is a state-machine bug, and hiding it here
        means the same defect goes unnoticed on a transition where it matters.

        CASCADES TO WEBSITES when `archive_websites` is true, in the SAME
        transaction. A project archived while its websites were not is a state
        the lifecycle does not define, and §12.1 lists the cascade as part of
        what archiving means.

        SCAN HISTORY IS UNTOUCHED. §12.1: archiving "Preserves every Scan
        Session, Finding Instance, and Report."

        `website_count` becomes 0 afterwards because the count excludes
        archived websites (§12.1) — the websites are still present and
        reachable with `status=archived`.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        if project.status == ProjectStatus.ARCHIVED:
            raise InvalidStateTransitionError(str(project.status), "archive")

        now = datetime.now(UTC)
        websites_affected = 0

        async with transaction(self.session):
            project.status = ProjectStatus.ARCHIVED
            project.archived_at = now

            if archive_websites:
                websites_affected = await self._archive_project_websites(project.id, now)

            await self.session.flush()

        await self._reload(project)

        # §14 requires `project.archived` to record the number of websites
        # affected and whether scan history was preserved — "which it always
        # is. That record is what allows a recovery request to be answered with
        # certainty."
        logger.info(
            "project.archived",
            project_id=str(project.id),
            owner_id=str(owner_id),
            websites_affected=websites_affected,
            scan_history_preserved=True,
        )
        return ProjectWithCount(project, 0)

    async def restore(
        self, project_id: UUID, owner_id: UUID, *, restore_websites: bool = True
    ) -> ProjectWithCount:
        """Restore an archived project — §12.2.

        RESTORATION IS SELECTIVE, and this is the reason `archived_at` exists
        as a column rather than a boolean. §12.2: "websites archived by the
        project archival are restored; websites archived individually
        beforehand remain archived, so restoration does not resurrect
        something the user removed deliberately."

        Deciding which websites those are means comparing each website's
        archival time against the project's — a question a status flag alone
        cannot answer.

        PLAN LIMITS WOULD APPLY HERE (§12.2 fails with `plan_limit_exceeded`
        if the user is already at their limit). Not enforced in Step 6 — see
        `create()`.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        if project.status != ProjectStatus.ARCHIVED:
            raise InvalidStateTransitionError(str(project.status), "restore")

        archived_at = project.archived_at
        websites_affected = 0

        async with transaction(self.session):
            project.status = ProjectStatus.ACTIVE
            project.archived_at = None

            if restore_websites and archived_at is not None:
                websites_affected = await self._restore_project_websites(project.id, archived_at)

            await self.session.flush()

        await self._reload(project)

        logger.info(
            "project.restored",
            project_id=str(project.id),
            owner_id=str(owner_id),
            websites_affected=websites_affected,
        )
        counts = await self.projects.website_counts([project.id])
        return ProjectWithCount(project, counts.get(project.id, 0))

    async def delete(self, project_id: UUID, owner_id: UUID, *, confirmation: str) -> None:
        """Soft-delete a project — §12.3.

        THE CONFIRMATION MUST EQUAL THE SLUG. §12.3: "Requiring the user to
        type an identifier makes accidental deletion of the wrong project
        substantially harder — a plain confirmation dialogue does not."

        The check is compared against the slug the caller's project actually
        has, AFTER ownership resolution — so a wrong confirmation on a project
        you do not own still returns 404 rather than revealing the slug.

        SOFT DELETE ONLY. DATABASE_SCHEMA.md §12 permits it for projects and
        forbids it for scan sessions, findings, and reports. §12.4 gives the
        reason: ADR-010 makes completed scans immutable, and "immutability that
        any delete request can override is not immutability". It also protects
        the user — a project deleted in error is recoverable by an
        administrator with its history intact.

        WEBSITES ARE ARCHIVED, NOT DELETED (§12.3's flow diagram), so the scan
        history beneath them keeps its parent chain intact.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        if confirmation.strip() != project.slug:
            raise ValidationFailedError(
                "The confirmation value does not match the project slug.",
                details={
                    "fields": [
                        {
                            "field": "confirmation",
                            "code": "confirmation_mismatch",
                            "message": "Type the project slug exactly to confirm deletion.",
                        }
                    ]
                },
            )

        now = datetime.now(UTC)
        async with transaction(self.session):
            websites_affected = await self._archive_project_websites(project.id, now)
            await self.projects.delete(project)

        logger.info(
            "project.deleted",
            project_id=str(project.id),
            owner_id=str(owner_id),
            websites_affected=websites_affected,
            scan_history_preserved=True,
        )

    # ── Summary ───────────────────────────────────────────────────────

    async def summary(self, project_id: UUID, owner_id: UUID) -> dict[str, Any]:
        """Project security summary — §9.

        SHAPE-COMPLETE, VALUES PARTIAL, and the boundary is exact.

        §9.4 sources `security`, `findings`, `activity`, and `trend` from
        denormalized columns on `websites` — `latest_security_score`,
        `latest_scan_date`, and per-website severity counts. Those columns do
        not exist yet; they arrive with the Websites module. The Step 6 brief
        anticipates this, asking for a "Security Score Placeholder" and an
        "Open Findings Placeholder".

        What IS real: the `websites` block, computed from indexed counts on
        `websites.status` and `verification_status` exactly as §9.4 specifies.

        THE PLACEHOLDERS RETURN WHAT AN EMPTY PROJECT RETURNS (§9.6): null
        scores, zero counts. That is the honest choice — §9.6 requires scores
        to be null rather than 0 because "a project with no data has no score,
        and 0 would render as a catastrophic security posture", and a project
        whose scores cannot yet be computed is in exactly that position.
        """
        project = await self.projects.get_owned(project_id, owner_id)
        if project is None:
            raise NotFoundError()

        websites = await self._website_status_counts(project.id)

        return {
            "project_id": project.id,
            "project_name": project.name,
            "websites": websites,
            # Null, not zero — §9.6. See the docstring.
            "security": {
                "average_security_score": None,
                "lowest_security_score": None,
                "highest_security_score": None,
                "average_grade": None,
                "risk_level": None,
            },
            "findings": {
                "open_total": 0,
                "critical": 0,
                "high": 0,
                "medium": 0,
                "low": 0,
                "info": 0,
                "resolved_last_30_days": 0,
                "false_positive": 0,
            },
            "activity": {
                "total_scans": 0,
                "last_scan_at": None,
                "last_scan_id": None,
                "scans_last_30_days": 0,
                "running_scans": 0,
            },
            "trend": {
                "score_change_30_days": None,
                "direction": "unknown",
                "new_findings_30_days": 0,
                "resolved_findings_30_days": 0,
            },
            "computed_at": datetime.now(UTC),
        }

    # ── Internals ─────────────────────────────────────────────────────

    async def _reload(self, project: Project) -> Project:
        """Repopulate server-computed columns after a write.

        REQUIRED AFTER EVERY UPDATE, and the failure it prevents is not
        obvious.

        `TimestampMixin.updated_at` carries `onupdate=func.now()`, which
        PostgreSQL evaluates during the UPDATE. SQLAlchemy cannot know the
        resulting value, so it marks the attribute EXPIRED. The next read —
        the ETag, a serializer, a log line — triggers a lazy refresh, and under
        async SQLAlchemy a lazy refresh is not a slow query but a hard failure:

            sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called;
            can't call await_only() here.

        It surfaces far from its cause, in whatever happened to touch the
        attribute first. Refreshing explicitly, inside the async context where
        IO is legal, is what `app/db/utils.py:refresh()` exists for.

        `expire_on_commit=False` does NOT cover this. That setting stops COMMIT
        from expiring attributes; it says nothing about an attribute the ORM
        expired because the database computed it.
        """
        await self.session.refresh(project)
        return project

    async def _archive_project_websites(self, project_id: UUID, at: datetime) -> int:
        """Archive every live website in a project. Returns the count.

        ONE UPDATE, not a loop. This runs inside the caller's transaction as
        part of an atomic archive or delete; a per-row loop could fail partway
        and leave a project archived with some websites still active, which is
        a state the lifecycle does not define.

        Only NON-ARCHIVED websites are touched, so a website the user archived
        individually keeps its own `updated_at` — which is what makes §12.2's
        selective restore able to tell the two apart.
        """
        from sqlalchemy import update

        from app.models.website import Website

        statement = (
            update(Website)
            .where(
                Website.project_id == project_id,
                Website.deleted_at.is_(None),
                Website.status != WebsiteStatus.ARCHIVED,
            )
            .values(status=WebsiteStatus.ARCHIVED, updated_at=at)
        )
        result = await self.session.execute(statement)
        return int(result.rowcount or 0)

    async def _restore_project_websites(self, project_id: UUID, archived_at: datetime) -> int:
        """Restore websites archived BY the project archival — §12.2.

        THE TIMESTAMP COMPARISON IS THE SELECTIVITY. `_archive_project_websites`
        stamped `updated_at` with the project's archival time, so a website
        carrying that exact timestamp was archived by the cascade, while one
        archived individually beforehand carries an earlier one.

        A one-second tolerance absorbs clock granularity between the Python
        timestamp and what PostgreSQL stored, without being wide enough to
        catch a genuinely separate archival.

        Restores to ACTIVE. A website's verification state is a separate axis
        (`verification_status`), so restoring status does not claim anything
        about whether the domain is still verified.
        """
        from datetime import timedelta

        from sqlalchemy import update

        from app.models.website import Website

        window_start = archived_at - timedelta(seconds=1)
        window_end = archived_at + timedelta(seconds=1)

        statement = (
            update(Website)
            .where(
                Website.project_id == project_id,
                Website.deleted_at.is_(None),
                Website.status == WebsiteStatus.ARCHIVED,
                Website.updated_at >= window_start,
                Website.updated_at <= window_end,
            )
            .values(status=WebsiteStatus.ACTIVE)
        )
        result = await self.session.execute(statement)
        return int(result.rowcount or 0)

    async def _website_status_counts(self, project_id: UUID) -> dict[str, int]:
        """Website counts by status — §9.3's `websites` block.

        ONE GROUPED QUERY rather than five counts. §9.4 sources this from
        "Indexed counts on `websites.status` and `verification_status`".

        `never_scanned` is 0 in Step 6: determining it needs a scan-date
        column that arrives with the Websites module. Reported as 0 rather
        than omitted, so the response shape stays stable.
        """
        from sqlalchemy import func as sa_func
        from sqlalchemy import select

        from app.models.enums import VerificationStatus
        from app.models.website import Website

        statement = (
            select(Website.status, sa_func.count(Website.id))
            .where(Website.project_id == project_id, Website.deleted_at.is_(None))
            .group_by(Website.status)
        )
        by_status = {
            str(status): int(count)
            for status, count in (await self.session.execute(statement)).all()
        }

        pending_statement = select(sa_func.count(Website.id)).where(
            Website.project_id == project_id,
            Website.deleted_at.is_(None),
            Website.verification_status == VerificationStatus.PENDING,
        )
        pending = int((await self.session.execute(pending_statement)).scalar_one())

        return {
            "total": sum(by_status.values()),
            "active": by_status.get(WebsiteStatus.ACTIVE.value, 0),
            "archived": by_status.get(WebsiteStatus.ARCHIVED.value, 0),
            "pending_verification": pending,
            "never_scanned": 0,
        }


__all__ = ["ProjectService", "ProjectWithCount"]
