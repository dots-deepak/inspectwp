"""WebsiteRepository — data access for `websites`.

WHY IT EXISTS
    A website is the scan target, so this repository serves two very different
    callers: the API, which needs owner-scoped lookups, and the SCANNER, which
    needs domain-keyed lookups for rate limiting.

    That second caller is the reason `find_by_normalized_domain` exists. The
    per-domain scan ceiling in docs/08_SECURITY/RATE_LIMITING.md §7.2 protects
    a THIRD PARTY who is not our customer, and it can only be enforced if
    every registration of the same domain resolves to the same key — across
    all tenants.

RESPONSIBILITY
    Row access for `websites`. It does NOT normalize URLs, verify ownership of
    a domain, resolve DNS, or decide whether a scan may proceed.

CLEAN ARCHITECTURE
    Data layer. Ownership reaches it through the parent project, so isolation
    here is a JOIN predicate rather than a column comparison — see
    `get_owned`.

BEST PRACTICES
    Domain matching uses the stored `normalized_domain` column, never the
    display URL, so `https://Example.com/` and `http://example.com` cannot
    become two independent rate-limit buckets.
"""

from __future__ import annotations

from uuid import UUID

from app.models.enums import WebsiteStatus
from app.models.project import Project
from app.models.website import Website
from app.repositories.base import BaseRepository
from app.repositories.pagination import Page

#: docs/04_API/websites.md §9.1 and FILTERING_AND_SORTING.md §5.2 — the
#: filterable set, in WIRE names mapped to columns.
#:
#: `project_id` IS filterable here, unlike `owner_id` on projects. §3.5 of the
#: filtering document forbids filtering on OWNERSHIP, not on containment: a
#: project id narrows within what the caller already owns, and the ownership
#: join is applied regardless, so it cannot widen the result set.
FILTERABLE_FIELDS: dict[str, str] = {
    "project_id": "project_id",
    "status": "status",
    "verification_status": "verification_status",
    "normalized_domain": "normalized_domain",
    "platform": "platform",
    "auto_scan_enabled": "auto_scan_enabled",
    "latest_security_score": "latest_security_score",
    "latest_scan_date": "latest_scan_at",
    "created_at": "created_at",
}

#: §9.1 — sortable fields, in WIRE names. Every one is indexed.
#:
#: §9.1 notes why `latest_security_score` matters: "Sorting ascending by
#: latest_security_score produces a worst-first list, which is the most useful
#: default for an agency triaging a portfolio."
SORTABLE_FIELDS: dict[str, str] = {
    "created_at": "created_at",
    "updated_at": "updated_at",
    "website_name": "name",
    "normalized_domain": "normalized_domain",
    "latest_security_score": "latest_security_score",
    "latest_scan_date": "latest_scan_at",
}

#: FILTERING_AND_SORTING.md §8.2 — `/websites` searches `website_name`,
#: `normalized_domain`, and `primary_url`.
SEARCHABLE_COLUMNS: tuple[str, ...] = ("name", "normalized_domain", "primary_url")


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so they match literally — §8.3.

    Backslash first; see `repositories/project.py` for why the order is
    load-bearing.
    """
    return value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


class WebsiteRepository(BaseRepository[Website]):
    model = Website
    #: PAGINATION.md §8.1 — "Newest websites first".
    default_sort = "-created_at"
    #: Column names, not wire names — the base repository sorts on columns.
    sortable_fields = frozenset(
        {
            "created_at",
            "updated_at",
            "name",
            "normalized_domain",
            "latest_security_score",
            "latest_scan_at",
            "status",
            "verification_status",
            "id",
        }
    )

    def _owned_select(self, owner_id: UUID):
        """A SELECT joined to `projects` and filtered to one owner.

        THE JOIN IS THE ISOLATION BOUNDARY. `websites` has no `owner_id`
        column: ownership is inherited through `project_id`, exactly as
        websites.md §9 and AUTHENTICATION.md §13.1 model it —
        `websites -> projects.user_id = current_user`.

        Denormalizing an owner column onto websites would create a second
        source of truth that can disagree with the project after a move, and
        the disagreement would be a cross-tenant read.

        The join also excludes websites whose PROJECT was soft-deleted, which
        a `project_id` equality check alone would happily return.
        """
        return (
            self._base_select()
            .join(Project, Website.project_id == Project.id)
            .where(Project.owner_id == owner_id, Project.deleted_at.is_(None))
        )

    async def search_for_owner(
        self,
        owner_id: UUID,
        *,
        query: str | None = None,
        filters: dict[str, object] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[Website]:
        """Paginated websites across every project the caller owns.

        SEARCH IS OR-ed ACROSS FIELDS, AND-ed WITH FILTERS, AND-ed WITH
        OWNERSHIP (§8.3, §3.5). No value of `q` can reach another tenant's
        website, because the ownership join is on the same statement rather
        than applied afterwards.
        """
        from sqlalchemy import or_

        statement = self._owned_select(owner_id)
        statement = self._apply_filters(statement, filters)

        if query:
            pattern = f"%{_escape_like(query)}%"
            statement = statement.where(
                or_(
                    *(
                        getattr(Website, column).ilike(pattern, escape="\\")
                        for column in SEARCHABLE_COLUMNS
                    )
                )
            )

        return await self._paginate_statement(
            statement,
            # `owner_id` and `q` are included in the cursor's filter hash even
            # though they are not column predicates here, so a cursor from one
            # owner's or one search's traversal cannot be replayed against
            # another (PAGINATION.md §7.2).
            filters={"owner_id": owner_id, **(filters or {}), **({"q": query} if query else {})},
            sort=sort,
            cursor=cursor,
            limit=limit,
            include_total=include_total,
        )

    async def find_duplicate_for_owner(
        self, owner_id: UUID, normalized_domain: str
    ) -> Website | None:
        """The caller's existing website for a domain, in ANY of their projects.

        §5.4: uniqueness is enforced on `(project_id, normalized_domain)` "with
        an additional check across the user's other projects to prevent
        accidental duplication".

        THE DATABASE CONSTRAINT IS PER PROJECT; THIS CHECK IS PER USER. The
        wider check is a usability control rather than an integrity one —
        registering the same domain in two of your own projects fragments its
        scan history across two records for no benefit.

        Scoped to the OWNER, never globally. §5.4: "different users may monitor
        the same public website... Two agencies auditing the same client site
        is a legitimate and expected scenario."
        """
        statement = self._owned_select(owner_id).where(
            Website.normalized_domain == normalized_domain.strip().lower()
        )
        result = await self.session.execute(statement.limit(1))
        return result.scalar_one_or_none()

    async def slugs_in_project(self, project_id: UUID) -> set[str]:
        """Every live slug in a project, for §7's collision suffixing.

        Loads only the slug column — a project with many websites would
        otherwise transfer every full record to compute one string.
        """
        from sqlalchemy import select

        statement = select(Website.slug).where(
            Website.project_id == project_id, Website.deleted_at.is_(None)
        )
        result = await self.session.execute(statement)
        return set(result.scalars().all())

    async def count_for_owner(self, owner_id: UUID, *, exclude_archived: bool = True) -> int:
        """Live website count for an owner, for plan accounting.

        §10.1: archiving "Excludes the website from plan limit counts", so the
        default excludes them.
        """
        from sqlalchemy import func as sa_func

        statement = self._owned_select(owner_id)
        if exclude_archived:
            statement = statement.where(Website.status != WebsiteStatus.ARCHIVED)
        statement = statement.with_only_columns(sa_func.count(Website.id)).order_by(None)
        result = await self.session.execute(statement)
        return int(result.scalar_one())

    async def get_owned(self, website_id: UUID, owner_id: UUID) -> Website | None:
        """Fetch a website only if the caller owns its PROJECT.

        WHY A JOIN. `websites` has no `owner_id` — ownership is inherited
        through `project_id`, exactly as relationships.md models the hierarchy.
        Denormalizing an owner column onto websites would create a second
        source of truth that can disagree with the project after a transfer,
        and the disagreement would be a cross-tenant read.

        So the predicate joins to `projects` and filters there. This is the
        six-stage authorization gate's resource-ownership stage expressed as
        SQL: the row is never loaded unless it belongs to the caller.

        The join also excludes websites whose PROJECT was soft-deleted, which
        a `project_id` equality check alone would happily return.

        Built on `_owned_select` so every ownership-scoped query in this
        repository shares ONE definition of what "owned" means. Two hand-built
        joins would eventually differ, and the difference would be a
        cross-tenant read in whichever one was missed.
        """
        statement = self._owned_select(owner_id).where(Website.id == website_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def list_for_project(
        self,
        project_id: UUID,
        *,
        status: WebsiteStatus | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
    ) -> Page[Website]:
        """Paginated websites within a project.

        The CALLER must already have established that it owns `project_id` —
        typically by fetching the project through `ProjectRepository.get_owned`.
        This method does not re-check, because a repository that re-derived
        authorization on every call would be making policy decisions.
        """
        filters: dict[str, object] = {"project_id": project_id}
        if status is not None:
            filters["status"] = status
        return await self.paginate(filters=filters, sort=sort, cursor=cursor, limit=limit)

    async def find_by_normalized_domain(self, normalized_domain: str) -> list[Website]:
        """Every website registered for a domain, ACROSS ALL TENANTS.

        DELIBERATELY NOT OWNER-SCOPED, and this is the one query in the layer
        where that is correct.

        docs/08_SECURITY/RATE_LIMITING.md §7.2 caps concurrent and hourly scans
        PER DOMAIN, and §7.2's reasoning is that the limit protects the scanned
        site's operator — who is not our customer and has not consented to
        anything. If the cap were scoped per tenant, ten customers registering
        the same domain would produce ten times the agreed load on a third
        party's server.

        The result must therefore never be returned to an API caller: it would
        disclose that another tenant monitors the same domain. It exists for
        the scheduler's internal accounting only.
        """
        statement = self._base_select().where(
            Website.normalized_domain == normalized_domain.strip().lower()
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def domain_registered_for_project(self, project_id: UUID, normalized_domain: str) -> bool:
        """Whether this project already tracks this domain.

        Scoped to the project so the answer never reveals another tenant's
        registrations — the opposite decision from the method above, for the
        opposite reason: this one's result IS shown to a user.
        """
        return await self.exists(
            project_id=project_id, normalized_domain=normalized_domain.strip().lower()
        )

    async def list_scannable(self, *, limit: int = 500) -> list[Website]:
        """Verified, active websites with automatic scanning enabled.

        For the scheduler. `auto_scan_enabled` alone is insufficient:
        docs/03_DATABASE/websites.md requires verification before scanning, and
        scanning an unverified domain would mean generating traffic against a
        site nobody proved they control — which is the line between a security
        product and an abuse vector.
        """
        from app.models.enums import VerificationStatus

        return await self.get_all(
            filters={
                "auto_scan_enabled": True,
                "status": WebsiteStatus.ACTIVE,
                "verification_status": VerificationStatus.VERIFIED,
            },
            limit=limit,
        )


__all__ = ["WebsiteRepository"]
