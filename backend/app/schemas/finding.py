"""Finding request and response schemas — docs/04_API/findings.md §3, §6, §8, §9.

PURPOSE
    Define the wire contract for `/api/v1/findings`.

ARCHITECTURE DECISIONS

    THERE IS NO DESCRIPTION, IMPACT, REMEDIATION OR REFERENCES FIELD, ANYWHERE.
    §3.3 and `DATA_MODEL.md` §9 forbid guidance prose on a finding, and §14 tests for
    its absence: "If either fails, the separation between detection and documentation
    has been broken in code regardless of what this document says."

    `extra="forbid"` on the response models is what makes that enforcement rather than
    intention — a field added by convenience is rejected, not silently serialised.

    `title` IS THE ONE PIECE OF ARTICLE TEXT PRESENT, for §3.4's three reasons: it
    identifies rather than instructs, a findings list is unusable without it, and
    titles are stable across article versions.

    THE HISTORY FIELDS ARE OPTIONAL AND OMITTED RATHER THAN DEFAULTED.
    Deriving them costs a query per finding, so the list endpoint does not.
    `is_first_occurrence: true` returned because nobody checked would be worse than
    the field's absence — a client would render "new finding" for an issue three years
    old.

    THE ONLY MUTABLE FIELDS ARE `status` AND `status_note` (§3.1, §8.6). Neither
    request model accepts anything else, so severity, evidence and the rule and
    article references are unreachable from any endpoint.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Confidence, FindingStatus, RiskLevel, RuleCategory, Severity
from app.scanners.findings.lifecycle import FalsePositiveReason


class FindingResponse(BaseModel):
    """The finding representation — §3.1.

    Built from `serialize_finding`'s dict rather than from the ORM object, so a column
    added to `finding_instances` later cannot appear on the wire by default.
    """

    model_config = ConfigDict(extra="forbid")

    finding_id: UUID
    scan_session_id: UUID
    website_id: UUID
    project_id: UUID

    rule_id: str
    rule_version: str
    knowledge_base_id: str | None
    knowledge_base_version: str

    #: §3.4's single exception to the no-article-text rule.
    title: str
    category: RuleCategory

    severity: Severity
    confidence: Confidence
    cvss_score: float | None
    risk_level: RiskLevel | None
    owasp_category: str | None
    cwe_id: str | None

    status: FindingStatus
    #: Derived server-side — §5.4.2. A client must not compose it from four values.
    is_open: bool

    detected_value: str | None
    evidence_summary: str | None
    affected_url: str | None
    #: §6.8: a finding may legitimately carry no evidence object.
    has_evidence: bool

    detected_at: datetime
    resolved_at: datetime | None
    verified_at: datetime | None
    status_note: str | None
    created_at: datetime
    updated_at: datetime

    # ── History, present only on the detail payload — see the module docstring.
    is_first_occurrence: bool | None = None
    occurrence_count: int | None = None
    total_occurrences: int | None = None
    first_detected_at: datetime | None = None
    last_detected_at: datetime | None = None
    reappeared: bool | None = None
    severity_changes: list[dict[str, Any]] | None = None

    #: §3.5's `expand=evidence`.
    evidence: dict[str, Any] | None = None


class FindingListResponse(BaseModel):
    """`{"data": [...], "pagination": {...}}` — API_GUIDELINES.md §7."""

    model_config = ConfigDict(extra="forbid")

    data: list[FindingResponse]
    pagination: Any


class FindingStatusRequest(BaseModel):
    """`POST /findings/{id}/status` — §8.3.

    `resolved` IS ACCEPTED BY THE SCHEMA AND REFUSED BY THE SERVICE, deliberately.
    Rejecting it here would produce a `422 validation_failed` saying the value is not
    a valid status — which is untrue and unhelpful. §8.7 requires a `409
    invalid_finding_transition` whose body explains that resolution needs a
    verification scan and names the endpoint. That answer is only reachable if the
    value parses.
    """

    model_config = ConfigDict(extra="forbid")

    status: FindingStatus = Field(description="Target status; must be a permitted transition.")
    note: str | None = Field(
        default=None,
        max_length=1000,
        description="Plain text, maximum 1000 characters — §8.3.",
    )


class FindingPatchRequest(BaseModel):
    """`PATCH /findings/{id}` — the Step 21 brief's endpoint.

    LIFECYCLE ONLY. §4 states there is no generic `PATCH` on this resource, and gives
    the reason: "a generic PATCH would permit arbitrary writes to severity, evidence,
    or rule references — the exact mutations §12 forbids."

    So this model carries exactly the two mutable fields of §3.1 and `extra="forbid"`
    rejects every other key. A client attempting `{"severity": "low"}` receives a
    422 naming the field, rather than having it quietly ignored — which in a security
    product is the difference between a rejected write and a client that believes it
    changed a severity.

    The divergence from §4 is recorded in `ROADMAP.md`, and the route is hidden from
    the published OpenAPI document for the same reason `POST /scans/{id}/retry` is.
    """

    model_config = ConfigDict(extra="forbid")

    status: FindingStatus | None = Field(default=None, description="Target lifecycle status.")
    note: str | None = Field(default=None, max_length=1000, description="Status note.")


class FindingStatusResponse(BaseModel):
    """§8.4, including `next_actions`.

    `next_actions` "guides the client through the remediation loop, which is what
    turns the lifecycle from a status field into a workflow" (§8.4).
    """

    model_config = ConfigDict(extra="forbid")

    finding_id: UUID
    status: FindingStatus
    previous_status: FindingStatus
    status_note: str | None
    resolved_at: datetime | None
    verified_at: datetime | None
    updated_at: datetime
    transitioned_by: UUID
    next_actions: list[dict[str, str]] = Field(default_factory=list)


class FalsePositiveRequest(BaseModel):
    """`POST /findings/{id}/false-positive` — §9.2.

    THE NOTE IS MANDATORY AND HAS A MINIMUM LENGTH. §9.3: "A false positive without an
    explanation is unreviewable, and `incorrect_detection` in particular is a signal
    that should reach rule maintenance rather than disappearing into a status field."

    Ten characters is §9.2's floor. It is low enough not to obstruct and high enough
    to reject `"wrong"`, which is what an optional field collects in practice.
    """

    model_config = ConfigDict(extra="forbid")

    reason: FalsePositiveReason
    note: str = Field(min_length=10, max_length=1000)
    apply_to_future_scans: bool = Field(
        default=False,
        description=(
            "§9.6 — suppress this rule on this website for 12 months. DECLARED, NOT "
            "YET ENFORCED: suppression needs storage this schema does not have, and "
            "silently accepting it would promise something that does not happen."
        ),
    )


class FalsePositiveResponse(BaseModel):
    """§9.4.

    `score_impact` IS PART OF THE CONTRACT, not decoration. §9.5: the originating
    scan's score is immutable under `ADR-010`, and "a user who marks a false positive
    and sees no score change will otherwise assume the feature is broken."
    """

    model_config = ConfigDict(extra="forbid")

    finding_id: UUID
    status: FindingStatus
    previous_status: FindingStatus
    false_positive: dict[str, Any]
    score_impact: dict[str, Any]
    updated_at: datetime


class EvidenceResponse(BaseModel):
    """`GET /findings/{id}/evidence` — §6.3.

    A finding with no evidence returns 200 with `evidence: null` (§6.8), never 404:
    the finding exists and its lack of an evidence object is itself the answer.
    """

    model_config = ConfigDict(extra="forbid")

    finding_id: UUID
    rule_id: str
    rule_version: str
    collected_at: datetime
    confidence: Confidence
    detection_method: str | None
    evidence: dict[str, Any] | None
    verification_steps: list[str] = Field(default_factory=list)
    reproducible: bool = False


__all__ = [
    "EvidenceResponse",
    "FalsePositiveRequest",
    "FalsePositiveResponse",
    "FindingListResponse",
    "FindingPatchRequest",
    "FindingResponse",
    "FindingStatusRequest",
    "FindingStatusResponse",
]
