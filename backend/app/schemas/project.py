"""Project request and response schemas — docs/04_API/projects.md §3, §6, §8.

PURPOSE
    Define the wire contract for `/api/v1/projects`, matching the documented
    representation field for field.

RESPONSIBILITIES
    Shape and validate input; shape output. No database access, no business
    rules that require other rows (uniqueness lives in the service, because it
    needs a query).

ARCHITECTURE DECISIONS
    * THE WIRE NAMES DIFFER FROM THE COLUMN NAMES, deliberately. The API says
      `project_id` and `project_name`; the model says `id` and `name`. The
      documented contract is authoritative for the wire, and the model is
      authoritative for storage — this module is the single translation point,
      so neither has to compromise.
    * `slug` is response-only. §6.1 does not accept it on create, and §7.3
      makes it immutable. Sending it returns 422 with `immutable_field`.
    * PATCH uses a sentinel to distinguish "omitted" from "explicitly null".
      §8.2: sending `"description": null` clears it; omitting it leaves it
      unchanged. A plain `None` default cannot express both.

SECURITY CONSIDERATIONS
    * `extra="forbid"` on every request model, so a client cannot smuggle
      `owner_id` or `status` and have it silently ignored — it gets a 422.
    * HTML is rejected in name and description (§6.3 `html_not_allowed`). This
      is defence in depth: OUTPUT_ENCODING.md governs safe rendering, and
      rejecting angle brackets at input costs a project name nothing real.
    * Responses are built explicitly from named fields rather than dumped from
      the ORM object, so `owner_id`, `deleted_at`, and any column added later
      cannot leak by default.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import ProjectStatus
from app.models.project import Project

#: §6.1 — "1-255 characters, trimmed".
NAME_MIN_LENGTH = 1
NAME_MAX_LENGTH = 255

#: §6.1 — "Maximum 2000 characters, plain text".
DESCRIPTION_MAX_LENGTH = 2000

#: FILTERING_AND_SORTING.md §8.3 — 2 to 128 characters.
SEARCH_MIN_LENGTH = 2
SEARCH_MAX_LENGTH = 128


class _Undefined(StrEnum):
    """Sentinel distinguishing an omitted field from an explicit null.

    A `StrEnum` with one member, because Pydantic needs a type it can validate
    against and a bare object is not one. The single value is never seen by a
    client: it exists only as a default that means "the client did not send
    this key at all".

    Without it, PATCH cannot honour §8.2. `description: str | None = None`
    makes an omitted field and an explicit `null` identical, so either every
    PATCH silently clears the description, or no PATCH can ever clear it.
    """

    UNSET = "__unset__"


UNSET = _Undefined.UNSET


def _reject_html(value: str | None, field: str) -> str | None:
    """§6.3 — "HTML in name or description returns html_not_allowed"."""
    if value and ("<" in value or ">" in value):
        raise ValueError(f"{field} must not contain HTML.")
    return value


class _Request(BaseModel):
    """Base for request bodies. `extra="forbid"` — see the module docstring."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ── Create ────────────────────────────────────────────────────────────


class CreateProjectRequest(_Request):
    """`POST /projects` — §6.1."""

    project_name: str = Field(
        min_length=NAME_MIN_LENGTH,
        max_length=NAME_MAX_LENGTH,
        description="1-255 characters, trimmed. Unique per user. HTML rejected.",
    )
    description: str | None = Field(
        default=None,
        max_length=DESCRIPTION_MAX_LENGTH,
        description="Optional. Maximum 2000 characters, plain text. HTML rejected.",
    )

    @field_validator("project_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        """§6.3 — trimmed, non-empty after trimming, no HTML.

        The emptiness check runs AFTER `str_strip_whitespace`, so a name of
        `"   "` is rejected as required rather than stored as an empty string.
        `min_length` alone would not catch it: it is measured before stripping.
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name is required.")
        _reject_html(stripped, "Project name")
        return stripped

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        _reject_html(value, "Description")
        # An empty description is stored as NULL rather than "". Two
        # representations of "no description" would mean every reader has to
        # check for both.
        return value or None


# ── Update ────────────────────────────────────────────────────────────


class UpdateProjectRequest(_Request):
    """`PATCH /projects/{id}` — §8.2.

    EVERY FIELD DEFAULTS TO THE SENTINEL, not to `None`. §8.2: "Sending
    `"description": null` clears it; omitting the field leaves it unchanged."
    Only a three-state field can express that.

    `slug` is declared so that sending it produces the documented
    `immutable_field` error (§7.3) rather than the generic "extra fields not
    permitted" that `extra="forbid"` would give — the spec names a specific
    code, and a client correcting the call benefits from the specific one.
    """

    project_name: (
        Annotated[str, Field(min_length=NAME_MIN_LENGTH, max_length=NAME_MAX_LENGTH)] | _Undefined
    ) = UNSET
    description: Annotated[str | None, Field(max_length=DESCRIPTION_MAX_LENGTH)] | _Undefined = (
        UNSET
    )
    slug: Any | _Undefined = UNSET

    @field_validator("project_name")
    @classmethod
    def _validate_name(cls, value: str | _Undefined) -> str | _Undefined:
        if isinstance(value, _Undefined):
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name is required.")
        _reject_html(stripped, "Project name")
        return stripped

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None | _Undefined) -> str | None | _Undefined:
        if isinstance(value, _Undefined):
            return value
        if value is None:
            return None  # explicit null — §8.2 clears the field
        _reject_html(value, "Description")
        return value or None

    @field_validator("slug")
    @classmethod
    def _reject_slug(cls, value: Any) -> Any:
        """§7.3 — "Attempting to set `slug` returns 422 with field code
        `immutable_field`".

        Slugs appear in bookmarked URLs. §7.3 accepts that a renamed project
        keeps a slug matching its old name, "because slugs appear in frontend
        URLs that people bookmark and share" — stability beats cosmetic
        agreement.
        """
        if not isinstance(value, _Undefined):
            raise ValueError("slug is immutable and cannot be updated.")
        return value

    def changes(self) -> dict[str, Any]:
        """The fields the client actually sent, sentinel values removed.

        This is what makes PATCH semantics correct downstream: the service
        receives only what changed, so it cannot accidentally overwrite a field
        the client never mentioned.
        """
        return {
            field: value
            for field, value in (
                ("name", self.project_name),
                ("description", self.description),
            )
            if not isinstance(value, _Undefined)
        }


class ReplaceProjectRequest(_Request):
    """`PUT /projects/{id}` — §8.3.

    DIFFERENT SEMANTICS FROM PATCH, which is the whole point of offering both.
    §8.3: "`project_name` is required, and an omitted `description` is set to
    `null`." A PUT replaces the mutable fields; anything not sent is cleared,
    not preserved.

    §8.3 recommends PATCH and offers PUT "for contract completeness".
    """

    project_name: str = Field(min_length=NAME_MIN_LENGTH, max_length=NAME_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)

    _validate_name = field_validator("project_name")(CreateProjectRequest._validate_name.__func__)
    _validate_description = field_validator("description")(
        CreateProjectRequest._validate_description.__func__
    )

    def changes(self) -> dict[str, Any]:
        """Every mutable field, including the ones left out — see the docstring."""
        return {"name": self.project_name, "description": self.description}


# ── Lifecycle transitions ─────────────────────────────────────────────


class ArchiveProjectRequest(_Request):
    """`POST /projects/{id}/archive` — §12.1."""

    archive_websites: bool = Field(
        default=True,
        description="Also archive the websites in this project. Default true per §12.1.",
    )


class RestoreProjectRequest(_Request):
    """`POST /projects/{id}/restore` — §12.2."""

    restore_websites: bool = Field(
        default=True,
        description=(
            "Restore websites archived BY the project archival. Websites archived "
            "individually beforehand stay archived (§12.2)."
        ),
    )


class DeleteProjectRequest(_Request):
    """`DELETE /projects/{id}` — §12.3.

    §12.3: "`confirmation` must equal the project's `slug`. Requiring the user
    to type an identifier makes accidental deletion of the wrong project
    substantially harder — a plain confirmation dialogue does not."

    Deletion removes an entire client portfolio from view, so the friction is
    proportionate.
    """

    confirmation: str = Field(
        description="Must equal the project's slug. Required by §12.3.",
    )


# ── Responses ─────────────────────────────────────────────────────────


class ProjectResponse(BaseModel):
    """The project representation — §3.1, §3.2.

    CARRIES `website_count` AND NOTHING MORE EXPENSIVE. §3.3 is explicit about
    why: projects.md §4 lists five statistics, but computing four aggregates
    per project would make listing twenty projects an eighty-query operation.
    The expensive four live behind `/summary`.
    """

    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    project_name: str
    slug: str
    description: str | None
    status: ProjectStatus
    website_count: int = Field(description="Non-archived websites in this project — §3.1.")
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None

    @classmethod
    def from_model(cls, project: Project, *, website_count: int = 0) -> ProjectResponse:
        """Build from an ORM object, mapping column names to wire names.

        EXPLICIT FIELD-BY-FIELD, not `model_validate(project)`. A future column
        — an internal note, a billing flag, a moderation state — would be
        picked up automatically by attribute-based validation and returned to
        clients. Listing the fields means adding a column is never accidentally
        a public API change.

        `website_count` is passed in rather than read from the relationship,
        because the relationship is `lazy="raise"` and because the count must
        exclude archived websites (§3.1) — a rule the relationship does not
        know.
        """
        return cls(
            project_id=project.id,
            project_name=project.name,
            slug=project.slug,
            description=project.description,
            status=project.status,
            website_count=website_count,
            created_at=project.created_at,
            updated_at=project.updated_at,
            archived_at=project.archived_at,
        )


class ProjectListResponse(BaseModel):
    """A paginated projects collection — API_GUIDELINES.md §7.

    A concrete model rather than `CollectionResponse[ProjectResponse]` so the
    generated OpenAPI document names a `ProjectListResponse` schema. A generic
    produces a synthesised name that reads poorly in generated clients.
    """

    model_config = ConfigDict(extra="forbid")

    data: list[ProjectResponse]
    pagination: Any = Field(description="Cursor pagination metadata — PAGINATION.md §6.2.")


# ── Summary ───────────────────────────────────────────────────────────


class WebsiteCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int = 0
    active: int = 0
    archived: int = 0
    pending_verification: int = 0
    never_scanned: int = 0


class SecuritySummary(BaseModel):
    """§9.3's `security` block.

    EVERY FIELD IS NULLABLE AND DEFAULTS TO NULL, NOT ZERO. §9.6: "Scores are
    `null`, not `0`. A project with no data has no score, and `0` would render
    as a catastrophic security posture."
    """

    model_config = ConfigDict(extra="forbid")

    average_security_score: int | None = None
    lowest_security_score: int | None = None
    highest_security_score: int | None = None
    average_grade: str | None = None
    risk_level: str | None = None


class FindingsSummary(BaseModel):
    """§9.3's `findings` block. Counts default to 0 — an absent finding is
    genuinely zero findings, unlike an absent score."""

    model_config = ConfigDict(extra="forbid")

    open_total: int = 0
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    info: int = 0
    resolved_last_30_days: int = 0
    false_positive: int = 0


class ActivitySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_scans: int = 0
    last_scan_at: datetime | None = None
    last_scan_id: UUID | None = None
    scans_last_30_days: int = 0
    running_scans: int = 0


class TrendSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score_change_30_days: int | None = None
    direction: Literal["improving", "declining", "stable", "unknown"] = "unknown"
    new_findings_30_days: int = 0
    resolved_findings_30_days: int = 0


class ProjectSummaryResponse(BaseModel):
    """`GET /projects/{id}/summary` — §9.3.

    THE SHAPE IS COMPLETE; SOME VALUES ARE PLACEHOLDERS IN STEP 6, and that is
    stated rather than hidden.

    §9.4 sources `security`, `findings`, and `activity` from denormalized
    columns on `websites` — `latest_security_score`, `latest_scan_date`, and
    per-website severity counts. Those columns do not exist yet; they arrive
    with the Websites module. Until then the aggregates return the same values
    an empty project returns (§9.6): null scores and zero counts.

    Returning the documented SHAPE now means the frontend can build against the
    real contract, and filling in the values later changes no field names.
    """

    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    project_name: str
    websites: WebsiteCounts
    security: SecuritySummary
    findings: FindingsSummary
    activity: ActivitySummary
    trend: TrendSummary
    computed_at: datetime = Field(
        description="§9.5 — returned so a client can display data freshness."
    )


__all__ = [
    "DESCRIPTION_MAX_LENGTH",
    "NAME_MAX_LENGTH",
    "SEARCH_MAX_LENGTH",
    "SEARCH_MIN_LENGTH",
    "UNSET",
    "ActivitySummary",
    "ArchiveProjectRequest",
    "CreateProjectRequest",
    "DeleteProjectRequest",
    "FindingsSummary",
    "ProjectListResponse",
    "ProjectResponse",
    "ProjectSummaryResponse",
    "ReplaceProjectRequest",
    "RestoreProjectRequest",
    "SecuritySummary",
    "TrendSummary",
    "UpdateProjectRequest",
    "WebsiteCounts",
]
