"""Project exceptions — docs/04_API/projects.md §6.4, §8.4, §12.5.

PURPOSE
    Give each documented project failure a typed class, so the status and code
    a client receives are decided once rather than at every raise site.

RESPONSIBILITIES
    Carry status, code, category, and the structured `details` the spec shows.
    They extend `AppError`, so Step 2's global handlers serialize them into the
    documented envelope with no new handler.

ARCHITECTURE DECISIONS
    * `details` payloads mirror the spec's examples exactly. §6.4's
      `project_name_taken` includes `existing_project_id` deliberately —
      "Naming the existing project lets the frontend offer to open it instead
      of leaving the user to search."
    * State-transition failures are 409, not 422. The request was well-formed;
      it conflicts with the resource's CURRENT STATE, which is what 409 means.

SECURITY CONSIDERATIONS
    * NOTHING HERE IS RAISED FOR AN UNOWNED PROJECT. §13.1 and
      API_GUIDELINES.md §13.4 answer another user's project with `404
      resource_not_found`, never 403 — a 403 would confirm the project exists
      and turn UUID identifiers into an enumeration oracle. Ownership is
      resolved by query predicate, so an unowned row is simply not found.
    * `project_name_taken` returns `existing_project_id`, which is safe only
      because the collision is necessarily with a project the CALLER owns:
      uniqueness is scoped per user (§6.3), so the id can never belong to
      anyone else.
"""

from __future__ import annotations

from uuid import UUID

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class ProjectNameTakenError(AppError):
    """The user already has a project with this name — §6.3, §6.4.

    409 rather than 422: the payload is valid and would have been accepted a
    moment earlier. The conflict is with current state.

    NOT AN ENUMERATION RISK. Uniqueness is scoped per owner (§6.3: "Same name
    across users — Permitted"), so this can only ever report a collision with
    the caller's own project.
    """

    status_code = 409
    code = ErrorCode.PROJECT_NAME_TAKEN
    category = ErrorCategory.BUSINESS
    message = "You already have a project with this name."

    def __init__(self, project_name: str, existing_project_id: UUID | None = None) -> None:
        details: dict[str, object] = {"project_name": project_name}
        if existing_project_id is not None:
            # §6.4: "Naming the existing project lets the frontend offer to
            # open it instead of leaving the user to search."
            details["existing_project_id"] = str(existing_project_id)
        super().__init__(f"You already have a project named '{project_name}'.", details=details)


class ProjectArchivedError(AppError):
    """The project is archived and rejects edits — §8.4.

    403 rather than 409, following the spec's table.

    §8.4 explains the choice: "An archived project rejects edits with 403
    resource_archived rather than accepting them silently. projects.md §5
    states that archived projects cannot accept new websites until restored,
    and extending that to edits keeps archival a meaningful state rather than a
    display flag."
    """

    status_code = 403
    code = ErrorCode.RESOURCE_ARCHIVED
    category = ErrorCategory.AUTHORIZATION
    message = "This project is archived. Restore it before making changes."


class InvalidStateTransitionError(AppError):
    """Archiving an archived project, or restoring an active one — §12.5.

    409, and NOT idempotent-by-silence. Returning 200 for a no-op archive would
    hide a client bug: a UI that fires archive twice looks correct while its
    state machine is wrong, and the same defect on a destructive transition
    would matter.
    """

    status_code = 409
    code = ErrorCode.INVALID_STATE_TRANSITION
    category = ErrorCategory.BUSINESS
    message = "The project is not in a state that permits this transition."

    def __init__(self, current: str, attempted: str) -> None:
        super().__init__(
            f"Cannot {attempted} a project with status '{current}'.",
            details={"current_status": current, "attempted_transition": attempted},
        )


class PlanLimitExceededError(AppError):
    """The project count limit is reached — §6.6, §12.5.

    §6.6: "Archived projects do not count toward the limit. A user at their
    limit can archive an unused project to make room without losing its scan
    history."

    NOT ENFORCED IN STEP 6. Plan limits are configuration owned by
    RATE_LIMITING.md §7, and no plan model exists yet. The class is defined
    because §12.2 requires RESTORE to fail with it, and because a code path
    that will need to raise it should raise something typed rather than
    inventing a shape later.
    """

    status_code = 403
    code = ErrorCode.PLAN_LIMIT_EXCEEDED
    category = ErrorCategory.AUTHORIZATION
    message = "Your plan's project limit has been reached."

    def __init__(self, limit: int, used: int) -> None:
        super().__init__(
            f"Your plan includes {limit} project{'s' if limit != 1 else ''}. "
            "Archive a project or upgrade to add more.",
            details={"quota": "projects", "limit": limit, "used": used},
        )


class PreconditionFailedError(AppError):
    """`If-Match` did not match the current ETag — §8.4.

    412 is the optimistic-concurrency failure. It means someone else modified
    the project between the client reading it and writing it back, so applying
    the write would silently discard their change — the lost-update problem.

    Distinct from 409: the request is not in conflict with a business rule, it
    is stale.
    """

    status_code = 412
    code = ErrorCode.PRECONDITION_FAILED
    category = ErrorCategory.BUSINESS
    message = "The resource has been modified since you last read it. Re-read and retry."


class UnsupportedFilterError(AppError):
    """A filter or sort field is not in the resource's allow-list — §6.

    422 with the valid set enumerated, because FILTERING_AND_SORTING.md §6 says
    "The error enumerates the valid set, so a developer can correct the call
    without opening documentation."

    §3.4 requires REJECTION rather than silent ignoring, and the reason is
    specific to this product: "a client that believes it requested
    severity=critical and receives every finding may report a filtered view
    that is not filtered."
    """

    status_code = 422
    code = ErrorCode.UNSUPPORTED_FILTER
    category = ErrorCategory.VALIDATION
    message = "The requested filter is not supported on this resource."

    def __init__(self, field: str, supported: list[str]) -> None:
        super().__init__(
            f"The field '{field}' cannot be filtered on this resource.",
            details={"field": field, "filterable_fields": sorted(supported)},
        )


__all__ = [
    "InvalidStateTransitionError",
    "PlanLimitExceededError",
    "PreconditionFailedError",
    "ProjectArchivedError",
    "ProjectNameTakenError",
    "UnsupportedFilterError",
]
