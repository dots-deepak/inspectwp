"""Administrator schemas — `users.md` §10, `knowledge_base.md` §10.

PURPOSE
    The wire contract for the ten administrator endpoints: account lifecycle, rule
    administration, and Knowledge Base authoring.

ARCHITECTURE DECISIONS

    `note` IS REQUIRED ON EVERY MUTATION, NOT OPTIONAL.
    `users.md` §10.3 requires it when granting `administrator`, and
    `knowledge_base.md` §10.1 requires it on every rule change. Both are made
    unconditional here. The reason is what an audit trail is FOR: a row saying
    "role changed to administrator at 02:14" answers nothing six months later, and
    the moment to capture why is while the person still knows.

    THE ADMINISTRATOR VIEW OF A USER CARRIES COUNTS, NOT CONTENTS.
    §10.1 adds `project_count` and `website_count` and nothing else. §494 is
    explicit that administrator capability "does not include reading a customer's
    projects, websites, findings, or reports" — so there is no field here that
    could carry one, and adding one later would be a visible change to this file
    rather than an accident in a query.

    `reviewed_by` IS A REQUIRED FIELD ON PUBLISH.
    §717: it "must differ from the publishing administrator. Security guidance is
    exactly the kind of content where a second reader catches an error that would
    otherwise reach every customer." Making it required in the schema means the
    request cannot be malformed into skipping it; the service enforces the
    difference, because only it knows who is calling.

SECURITY CONSIDERATIONS
    * No schema here accepts a `password_hash`, a token, or any tenant identifier.
      An administrator changes roles and statuses, not credentials and not data.
    * `AdminUserSummary` deliberately omits `password_changed_at`-style fields and
      anything that would help an administrator impersonate a user.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# ── Accounts — users.md §10 ───────────────────────────────────────────


class AdminUserSummary(BaseModel):
    """§10.1's row, and §10.2's whole payload.

    ONE SHAPE FOR THE LIST AND THE DETAIL, because §10.2 says "Returns the
    administrator representation for one account" — the same representation. A
    richer detail payload would be a second place for a field to leak from.
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    email: str
    display_name: str | None = None
    role: str
    status: str
    email_verified: bool
    last_login_at: datetime | None = None
    login_count: int
    project_count: int
    website_count: int
    created_at: datetime


class AdminUserPatch(BaseModel):
    """§10.3's body.

    BOTH `role` AND `status` ARE OPTIONAL, AND AT LEAST ONE IS REQUIRED — the
    service enforces the second half. A `PATCH` carrying only a note is a request
    to change nothing, and answering it with 200 would record an audit entry for an
    event that did not happen.

    `status` ADMITS ONLY `active` AND `suspended`. §10.3's table stops there:
    `pending_verification` is reached by registering and left by verifying, and
    `deleted` belongs to account closure. Letting an administrator set either by
    hand would put an account into a state no flow can reason about.
    """

    model_config = ConfigDict(extra="forbid")

    role: Literal["free_user", "premium_user", "administrator"] | None = None
    status: Literal["active", "suspended"] | None = None
    note: str = Field(
        min_length=1,
        max_length=500,
        description="Recorded in the audit event. Required — §10.3.",
    )


class SuspendRequest(BaseModel):
    """§10.4's body.

    `notify_user` DEFAULTS TO `True` AND CURRENTLY DOES NOTHING, which is stated
    rather than hidden: email delivery is not implemented, so the intent is
    recorded in the audit log and the message is not sent. A default of `False`
    would quietly make silent suspension the norm.
    """

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        min_length=1,
        max_length=100,
        description="Short machine-ish reason, e.g. `terms_violation`.",
    )
    note: str = Field(min_length=1, max_length=500, description="Recorded in the audit event.")
    notify_user: bool = True


class ReinstateRequest(BaseModel):
    """§10.4 — reinstatement restores `status` to `active`.

    A NOTE IS REQUIRED HERE TOO, though §10.4 does not spell it out. Reversing a
    suspension is exactly as consequential as applying one, and an audit trail that
    explains why an account was suspended but not why it was allowed back is
    half a record.
    """

    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=500, description="Recorded in the audit event.")


# ── Rules — knowledge_base.md §10.1 ───────────────────────────────────


class RuleAdminPatch(BaseModel):
    """§10.1's body.

    THERE IS NO CREATE AND NO DELETE, and their absence is the point. §640:
    `manifest.yaml` is the source of truth for rule metadata and rules are
    registered by the Rule Registry at scanner initialization, so "a rule created
    through the API would have no detector". §643: rules are never physically
    deleted; `deprecated` or `disabled` is used instead — "The API offers no delete
    method, so that constraint cannot be violated."
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    status: Literal["draft", "testing", "production", "deprecated", "disabled"] | None = None
    note: str = Field(
        min_length=1,
        max_length=500,
        description="Required — §10.1. Recorded in the audit event.",
    )


# ── Knowledge Base authoring — knowledge_base.md §10.2–§10.4 ──────────


class ArticleCreate(BaseModel):
    """§10.2's body — creates a DRAFT.

    THE REQUIRED SET IS `../03_DATABASE/knowledge_base.md` §11's, and no more.
    Requiring the full §7.1 payload up front would make a draft impossible to
    start: an author writes the explanation before they have hosting guides for
    eleven environments, and a form that refuses a partial article is a form nobody
    drafts in.

    `status` IS NOT ACCEPTED. §10.2: "Creates the article in `draft` status." A
    caller who could post `status: published` would bypass the review §10.3 exists
    to enforce, so the field is absent rather than validated.
    """

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1, max_length=50)
    version: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=255)
    summary: str = Field(min_length=1)
    technical_explanation: str = Field(min_length=1)
    remediation: str = Field(min_length=1)

    # Optional at draft time — see the class docstring.
    slug: str | None = Field(default=None, max_length=255)
    short_description: str | None = None
    business_impact: str | None = None
    technical_impact: str | None = None
    user_impact: str | None = None
    compliance_impact: str | None = None
    common_causes: str | None = None
    best_practices: str | None = None
    verification_steps: str | None = None
    estimated_fix_minutes: int | None = Field(default=None, ge=0, le=10_000)
    fix_difficulty: str | None = Field(default=None, max_length=20)
    owasp_references: list[str] = []
    cwe_references: list[str] = []
    external_references: list[str] = []


class ArticlePatch(BaseModel):
    """§10.3's `PATCH` — a DRAFT only.

    EVERY FIELD IS OPTIONAL, INCLUDING THE ONES `ArticleCreate` REQUIRES. A patch
    that had to resend the whole article would make partial edits impossible and
    invite a client to send back a stale copy of a field it never touched.

    `rule_id` AND `version` ARE ABSENT. Changing either would make the draft a
    different article, which is a create, not an edit.
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = Field(default=None, min_length=1)
    technical_explanation: str | None = Field(default=None, min_length=1)
    remediation: str | None = Field(default=None, min_length=1)
    slug: str | None = Field(default=None, max_length=255)
    short_description: str | None = None
    business_impact: str | None = None
    technical_impact: str | None = None
    user_impact: str | None = None
    compliance_impact: str | None = None
    common_causes: str | None = None
    best_practices: str | None = None
    verification_steps: str | None = None
    estimated_fix_minutes: int | None = Field(default=None, ge=0, le=10_000)
    fix_difficulty: str | None = Field(default=None, max_length=20)
    owasp_references: list[str] | None = None
    cwe_references: list[str] | None = None
    external_references: list[str] | None = None


class PublishRequest(BaseModel):
    """§10.3's body.

    ALL THREE FIELDS ARE REQUIRED. `change_summary` because §559 makes it the thing
    a reader on an old version needs; `reviewed_by` because §717 makes a second
    reader the control; `change_type` because §8.4 ties the version increment to
    the kind of change, and recording the increment without the kind loses the
    reasoning.
    """

    model_config = ConfigDict(extra="forbid")

    change_type: Literal["initial", "minor", "major"]
    change_summary: str = Field(min_length=1, max_length=1000)
    reviewed_by: UUID = Field(
        description="A different administrator. Must not be the publisher — §10.3.",
    )


class DeprecateRequest(BaseModel):
    """§10.4's body."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=500)


class AdminActionResponse(BaseModel):
    """What an administrator action returns.

    IT ECHOES WHAT CHANGED RATHER THAN RETURNING 204. An administrator acting on an
    account they cannot otherwise read needs confirmation of the resulting state —
    a bare 204 leaves them to guess whether the role they sent is the role in force.
    """

    message: str
    resource_id: str
    status: str | None = None
    role: str | None = None


__all__ = [
    "AdminActionResponse",
    "AdminUserPatch",
    "AdminUserSummary",
    "ArticleCreate",
    "ArticlePatch",
    "DeprecateRequest",
    "PublishRequest",
    "ReinstateRequest",
    "RuleAdminPatch",
    "SuspendRequest",
]
