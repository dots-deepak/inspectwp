"""ProjectRepository — data access for `projects`.

WHY IT EXISTS
    Projects are the first OWNED resource in the hierarchy
    (User -> Project -> Website -> Scan), which makes this the layer where
    tenant isolation starts. Every query here takes an `owner_id`, and that is
    not a convenience parameter — it is the isolation boundary.

RESPONSIBILITY
    Row access for `projects`, always scoped by owner. It does not decide who
    the owner is, enforce plan limits, or cascade anything.

CLEAN ARCHITECTURE
    Data layer. It APPLIES an ownership predicate; it does not DETERMINE
    ownership. The service supplies `owner_id` from the authenticated
    principal, and this layer trusts that it was authenticated — a repository
    is the wrong place to re-derive identity.

BEST PRACTICES
    Ownership is a WHERE clause, never a post-filter
    (docs/08_SECURITY/AUTHORIZATION.md §5.4).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.models.enums import ProjectStatus
from app.models.project import Project
from app.repositories.base import BaseRepository
from app.repositories.pagination import Page

#: docs/04_API/FILTERING_AND_SORTING.md §5.1 — the filterable set for
#: `GET /projects`, in WIRE names. §3.1 of that document requires every entry
#: to be indexed: exposing an unindexed filter "would let one client turn a
#: 20 ms indexed lookup into a sequential scan".
#:
#: `owner_id` is deliberately absent. §3.5: "Ownership is enforced, not
#: filtered" — `?owner_id=` is not a filter that reaches other tenants, it does
#: not exist.
FILTERABLE_FIELDS: dict[str, str] = {
    "status": "status",
    "slug": "slug",
    "created_at": "created_at",
    "updated_at": "updated_at",
}

#: §5.3 and FILTERING_AND_SORTING.md §7.3 — sortable fields, in WIRE names
#: mapped to columns. Only indexed columns appear.
SORTABLE_FIELDS: dict[str, str] = {
    "created_at": "created_at",
    "updated_at": "updated_at",
    "project_name": "name",
    "slug": "slug",
}

#: §8.2 of FILTERING_AND_SORTING.md — `/projects` searches `project_name` and
#: `description`, case-insensitively, as a substring.
SEARCHABLE_COLUMNS: tuple[str, ...] = ("name", "description")


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so they match literally — FILTERING_AND_SORTING.md §8.3.

    "Wildcards are not supported; `%` and `_` are escaped and treated
    literally."

    WITHOUT THIS, `q=%` matches every row the caller owns, and a user searching
    for a literal underscore in a project name gets every single-character
    match instead. Neither is an injection — the value is still a bind
    parameter — but both are wrong answers.

    THE BACKSLASH IS ESCAPED FIRST. Doing it last would re-escape the
    backslashes introduced by the other two replacements, turning an escaped
    `%` back into a literal-backslash-then-wildcard and matching the wrong
    thing. Order is load-bearing, not stylistic.
    """
    return value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


class ProjectRepository(BaseRepository[Project]):
    model = Project
    #: docs/04_API/PAGINATION.md §8.1 — "Newest projects first".
    default_sort = "-created_at"
    #: Column names, not wire names — the base repository sorts on columns.
    #: Each maps to an index: `idx_projects_created_at`, `idx_projects_status`,
    #: and the composite `idx_projects_owner_status_created`.
    sortable_fields = frozenset({"created_at", "updated_at", "name", "slug", "status", "id"})

    async def get_owned(self, project_id: UUID, owner_id: UUID) -> Project | None:
        """Fetch a project only if this owner holds it.

        WHY OWNERSHIP IS IN THE QUERY. AUTHORIZATION.md §5.4 requires the
        predicate rather than a post-filter, because a post-filter has already
        loaded another tenant's row into memory — from where it reaches logs,
        error messages, and serializer caches even when the response is
        correctly denied.

        Returning `None` for "not yours" and "does not exist" alike is what
        makes §8.2's 404-over-403 rule implementable: the caller cannot tell
        the two apart, so neither can an attacker probing for valid ids.
        """
        return await self.get_by_id(project_id, owner_id=owner_id)

    async def list_for_owner(
        self,
        owner_id: UUID,
        *,
        status: ProjectStatus | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[Project]:
        """Paginated projects for one owner.

        `owner_id` is part of `filters`, so it is included in the cursor's
        filter hash — a cursor from one owner's traversal is structurally
        unusable against another's (PAGINATION.md §7.2). That is a pleasant
        second-order property of the hash, not the primary control: the
        `owner_id` predicate is what actually isolates the data.
        """
        filters: dict[str, object] = {"owner_id": owner_id}
        if status is not None:
            filters["status"] = status
        return await self.paginate(
            filters=filters, sort=sort, cursor=cursor, limit=limit, include_total=include_total
        )

    async def search_for_owner(
        self,
        owner_id: UUID,
        *,
        query: str | None = None,
        filters: dict[str, Any] | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        sort: str | None = None,
        include_total: bool = False,
    ) -> Page[Project]:
        """Paginated projects with free-text search — FILTERING_AND_SORTING.md §8.

        SEARCH IS OR-ed ACROSS FIELDS AND AND-ed WITH FILTERS (§8.3):

            ?q=client&status=active
            -> (name ILIKE %client% OR description ILIKE %client%)
               AND status = 'active' AND owner_id = <caller>

        WILDCARDS ARE ESCAPED, NOT INTERPRETED. §8.3: "`%` and `_` are escaped
        and treated literally." Without escaping, a search for `%` matches
        every row — which is a mild denial of service on a large table, and
        more importantly means a user searching for a literal percent sign
        gets nonsense.

        The escape happens on the VALUE, never on the pattern structure, and
        the value is still a bind parameter — so this is not an injection
        surface. `ILIKE` gives the documented case-insensitive substring
        match without a second lowercase index.

        OWNERSHIP IS APPLIED SEPARATELY FROM SEARCH, and always. §3.5: filters
        narrow, they never widen. No value of `q` can reach another tenant's
        project, because `owner_id` is a predicate on the same query rather
        than a post-filter.
        """
        from sqlalchemy import or_

        combined: dict[str, Any] = {"owner_id": owner_id, **(filters or {})}

        statement = self._base_select()
        statement = self._apply_filters(statement, combined)

        if query:
            pattern = f"%{_escape_like(query)}%"
            statement = statement.where(
                or_(
                    *(
                        getattr(Project, column).ilike(pattern, escape="\\")
                        for column in SEARCHABLE_COLUMNS
                    )
                )
            )

        # `paginate()` cannot take a pre-built statement, so search results go
        # through the same keyset machinery by way of a dedicated path below.
        return await self._paginate_statement(
            statement,
            filters=combined | ({"q": query} if query else {}),
            sort=sort,
            cursor=cursor,
            limit=limit,
            include_total=include_total,
        )

    async def slug_exists(self, owner_id: UUID, slug: str) -> bool:
        """Whether this owner already uses a slug.

        Scoped to the owner because project slugs are unique PER OWNER, not
        globally — two customers may both have a project called `main-site`.
        A global check would leak the existence of other tenants' projects
        by rejecting a name for no visible reason.
        """
        return await self.exists(owner_id=owner_id, slug=slug)

    async def name_exists(
        self, owner_id: UUID, name: str, *, exclude_id: UUID | None = None
    ) -> Project | None:
        """The owner's project with this name, if one exists.

        RETURNS THE PROJECT, NOT A BOOLEAN, because §6.4's error payload
        carries `existing_project_id`: "Naming the existing project lets the
        frontend offer to open it instead of leaving the user to search."
        A boolean would force a second query to build the documented response.

        `exclude_id` is for RENAME. Without it, renaming a project to its own
        current name reports a conflict with itself.

        CASE-INSENSITIVE, unlike the database constraint. The partial unique
        index is case-SENSITIVE, so `Client A` and `client a` can both exist.
        Reporting a conflict here is the friendlier behaviour — two projects
        differing only in case are indistinguishable in a list — while the
        index remains the backstop for the race this check cannot close.
        """
        from sqlalchemy import func as sa_func

        statement = self._base_select().where(
            Project.owner_id == owner_id,
            sa_func.lower(Project.name) == name.strip().lower(),
        )
        if exclude_id is not None:
            statement = statement.where(Project.id != exclude_id)
        result = await self.session.execute(statement.limit(1))
        return result.scalar_one_or_none()

    async def slugs_for_owner(self, owner_id: UUID) -> set[str]:
        """Every live slug this owner holds, for collision suffixing (§7.1).

        Loads only the SLUG COLUMN, not whole rows. A user with two hundred
        projects would otherwise transfer two hundred full records to compute
        one string.

        Bounded by the per-user project count, which plan limits keep small.
        """
        from sqlalchemy import select

        statement = select(Project.slug).where(
            Project.owner_id == owner_id, Project.deleted_at.is_(None)
        )
        result = await self.session.execute(statement)
        return set(result.scalars().all())

    async def count_for_owner(self, owner_id: UUID, *, status: ProjectStatus | None = None) -> int:
        """Live project count for an owner, optionally by status.

        Excludes soft-deleted rows via the base select. Intended for quota
        display; the ENFORCEMENT of a plan limit is business logic and belongs
        to a service, not here.

        `status` exists because §6.6 counts only ACTIVE projects against a plan
        limit: "Archived projects do not count toward the limit."
        """
        filters: dict[str, Any] = {"owner_id": owner_id}
        if status is not None:
            filters["status"] = status
        return await self.count(filters=filters)

    async def website_counts(self, project_ids: list[UUID]) -> dict[UUID, int]:
        """Non-archived website counts for several projects, in ONE query.

        §3.1 defines `website_count` as "Non-archived websites in this
        project", so archived and soft-deleted websites are excluded.

        BATCHED DELIBERATELY. This is the N+1 that §3.3 warns about: a list of
        25 projects each fetching its own count is 25 extra round trips on
        every page load, and §3.3 keeps `GET /projects` inside the 300 ms
        collection budget precisely by avoiding that shape.

        Projects with no websites are absent from the result rather than
        present with zero — the caller fills them in, which keeps the query
        from needing an outer join.
        """
        from sqlalchemy import func as sa_func
        from sqlalchemy import select

        from app.models.enums import WebsiteStatus
        from app.models.website import Website

        if not project_ids:
            return {}

        statement = (
            select(Website.project_id, sa_func.count(Website.id))
            .where(
                Website.project_id.in_(project_ids),
                Website.deleted_at.is_(None),
                Website.status != WebsiteStatus.ARCHIVED,
            )
            .group_by(Website.project_id)
        )
        result = await self.session.execute(statement)
        return {project_id: int(count) for project_id, count in result.all()}

    async def get_with_websites(self, project_id: UUID, owner_id: UUID) -> Project | None:
        """Fetch a project with its websites eagerly loaded.

        `selectinload` issues a second SELECT keyed by the parent ids rather
        than a JOIN. For a one-to-many that is usually the better shape: a JOIN
        multiplies the parent row by its children and transfers the project
        columns once per website.

        Explicit because the relationship is `lazy="raise"` — see
        `UserRepository.get_with_profile` for why implicit loading is refused.
        """
        from sqlalchemy.orm import selectinload

        statement = (
            self._base_select()
            .where(Project.id == project_id, Project.owner_id == owner_id)
            .options(selectinload(Project.websites))
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()


__all__ = ["ProjectRepository"]
