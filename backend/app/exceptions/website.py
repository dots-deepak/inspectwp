"""Website exceptions — docs/04_API/websites.md §5.3, §9.5, §10.4.

PURPOSE
    Give each documented website failure a typed class, so status and code are
    decided once rather than at every raise site.

RESPONSIBILITIES
    Carry status, code, category, and the structured `details` the spec shows.

ARCHITECTURE DECISIONS
    `ProjectArchivedError` is 409, not 403 — unlike `ProjectArchivedError` for
    editing a project, which §8.4 of projects.md makes 403. The difference is
    which resource is archived: editing an archived project is a permission
    question about that project (403), while creating a website inside one is
    a state conflict with a DIFFERENT resource (409). §5.3 and §10.4 both list
    409 for this.

VALIDATION RULES
    None here — these are raised after validation, by the service.

SECURITY CONSIDERATIONS
    * NOTHING HERE IS RAISED FOR AN UNOWNED WEBSITE. §13.1 answers another
      user's website with `404 resource_not_found`, never 403, so UUIDs cannot
      be probed for existence.
    * `website_url_taken` names the existing project (§5.4), which is safe
      only because uniqueness is scoped per user — the named project always
      belongs to the caller.
"""

from __future__ import annotations

from uuid import UUID

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class WebsiteUrlTakenError(AppError):
    """This user already monitors this domain — §5.4.

    409 rather than 422: the payload is valid and would have been accepted a
    moment earlier. The conflict is with current state.

    §5.4: "Naming the existing project is what makes the error actionable: the
    user's next move is almost always to open the existing record rather than
    to create a new one."

    SCOPED PER USER, not globally. §5.4: "different users may monitor the same
    public website... Two agencies auditing the same client site is a
    legitimate and expected scenario." A global constraint would let the first
    registrant of a domain lock everyone else out of it.
    """

    status_code = 409
    code = ErrorCode.WEBSITE_URL_TAKEN
    category = ErrorCategory.BUSINESS
    message = "You already monitor this domain."

    def __init__(
        self,
        normalized_domain: str,
        *,
        existing_website_id: UUID | None = None,
        existing_project_id: UUID | None = None,
        existing_project_name: str | None = None,
    ) -> None:
        details: dict[str, object] = {"normalized_domain": normalized_domain}
        if existing_website_id is not None:
            details["existing_website_id"] = str(existing_website_id)
        if existing_project_id is not None:
            details["existing_project_id"] = str(existing_project_id)
        if existing_project_name is not None:
            details["existing_project_name"] = existing_project_name

        if existing_project_name:
            message = (
                f"You already monitor {normalized_domain} in the project '{existing_project_name}'."
            )
        else:
            message = f"You already monitor {normalized_domain}."

        super().__init__(message, details=details)


class ProjectArchivedError(AppError):
    """The target project is archived — §5.3, §9.5, §10.4.

    Raised when creating a website in an archived project, moving one into an
    archived project, or restoring a website whose project is archived.

    §10.2 gives the reason for the last case: "The project must be restored
    first, since a website cannot be active inside an inactive container."
    """

    status_code = 409
    code = ErrorCode.PROJECT_ARCHIVED
    category = ErrorCategory.BUSINESS
    message = "The project is archived. Restore it before making this change."


class WebsiteArchivedError(AppError):
    """The website is archived and rejects edits — §9.5.

    403 `resource_archived`, matching the equivalent rule for projects. §10.1:
    archival "hides an asset from active management without touching its
    history" — so it must actually prevent management, or it is a display flag.
    """

    status_code = 403
    code = ErrorCode.RESOURCE_ARCHIVED
    category = ErrorCategory.AUTHORIZATION
    message = "This website is archived. Restore it before making changes."


class WebsiteLimitReachedError(AppError):
    """The plan's website limit is reached — §5.3, §10.4.

    NOT ENFORCED IN STEP 7. Website limits are configuration owned by
    RATE_LIMITING.md §7 and no plan model exists. Defined because §10.2
    requires RESTORE to fail with it, and a path that will need to raise it
    should raise something typed rather than inventing a shape later.
    """

    status_code = 403
    code = ErrorCode.WEBSITE_LIMIT_REACHED
    category = ErrorCategory.AUTHORIZATION
    message = "Your plan's website limit has been reached."

    def __init__(self, limit: int, used: int) -> None:
        super().__init__(
            f"Your plan includes {limit} website{'s' if limit != 1 else ''}. "
            "Archive a website or upgrade to add more.",
            details={"quota": "websites", "limit": limit, "used": used},
        )


__all__ = [
    "ProjectArchivedError",
    "WebsiteArchivedError",
    "WebsiteLimitReachedError",
    "WebsiteUrlTakenError",
]
