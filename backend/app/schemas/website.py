"""Website request and response schemas — docs/04_API/websites.md §3, §5, §9.

PURPOSE
    Define the wire contract for `/api/v1/websites`, matching the documented
    representation field for field.

RESPONSIBILITIES
    Shape and validate input; shape output. URL normalization and SSRF
    validation live in `app/utils/url.py` and are invoked by the service —
    they need a resolver and a network, which a schema must not have.

ARCHITECTURE DECISIONS
    * WIRE NAMES DIFFER FROM COLUMN NAMES, as with projects. The API says
      `website_id`, `website_name`, `ip_address`; the model says `id`, `name`,
      `last_known_ip`. This module is the single translation point.
    * `primary_url` is accepted on CREATE and rejected on UPDATE. §9.4 makes
      it immutable, and the response says why: "Register the new URL as a
      separate website to keep scan history accurate."
    * The sentinel pattern from `schemas/project.py` distinguishes an omitted
      PATCH field from an explicit null.

VALIDATION RULES
    `website_name` 1-255, HTML rejected (§5.1). `primary_url` validated by
    `app/utils/url.py` against §6.3. `project_id` must be an owned,
    non-archived project — checked by the service, which can query.

SECURITY CONSIDERATIONS
    * `extra="forbid"`, so a client cannot smuggle `verification_status` or a
      score field and have it silently ignored.
    * Detection and score fields are RESPONSE-ONLY. §9.2 marks them
      "Maintained by the scanner" — accepting them would let a user declare
      their own security score.
    * Responses are built explicitly from named fields, so a column added
      later cannot leak by default.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    ScanType,
    VerificationMethod,
    VerificationStatus,
    WebsiteStatus,
)
from app.models.website import Website

#: §5.1 — "1-255 characters, HTML rejected".
NAME_MIN_LENGTH = 1
NAME_MAX_LENGTH = 255

#: FILTERING_AND_SORTING.md §8.3.
SEARCH_MIN_LENGTH = 2
SEARCH_MAX_LENGTH = 128


class _Undefined(StrEnum):
    """Sentinel distinguishing an omitted field from an explicit null.

    Same mechanism as `schemas/project.py`. Without it, PATCH cannot honour
    API_GUIDELINES.md §5.1: omitting a field leaves it unchanged, sending
    `null` clears it.
    """

    UNSET = "__unset__"


UNSET = _Undefined.UNSET


def _reject_html(value: str | None, field: str) -> str | None:
    """§5.1 — HTML rejected in the website name.

    Defence in depth: OUTPUT_ENCODING.md governs safe rendering, and rejecting
    angle brackets at input costs a website name nothing real.
    """
    if value and ("<" in value or ">" in value):
        raise ValueError(f"{field} must not contain HTML.")
    return value


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ── Create ────────────────────────────────────────────────────────────


class CreateWebsiteRequest(_Request):
    """`POST /websites` — §5.1."""

    project_id: UUID = Field(description="Must be an owned, non-archived project.")
    website_name: str = Field(
        min_length=NAME_MIN_LENGTH,
        max_length=NAME_MAX_LENGTH,
        description="1-255 characters. HTML rejected.",
    )
    primary_url: str = Field(
        max_length=2048,
        description="Normalized server-side. See §6 for accepted and rejected forms.",
    )
    default_scan_type: ScanType = Field(default=ScanType.FULL_SCAN)
    auto_scan_enabled: bool = Field(
        default=False,
        description="Stored in Phase 1, effective in Phase 2 scheduling — §9.2.",
    )

    @field_validator("website_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Website name is required.")
        _reject_html(stripped, "Website name")
        return stripped

    @field_validator("primary_url")
    @classmethod
    def _require_url(cls, value: str) -> str:
        """Presence only. The real validation is in `app/utils/url.py`.

        DELIBERATELY NOT VALIDATED HERE. §6.4 requires DNS resolution, which is
        IO — a Pydantic validator is synchronous and would block the event
        loop on a hostile nameserver. It also needs to produce the documented
        FIELD CODES (`blocked_url_target`, `invalid_url_scheme`), which a
        generic `ValueError` cannot carry.
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("A URL is required.")
        return stripped


# ── Update ────────────────────────────────────────────────────────────


class UpdateWebsiteRequest(_Request):
    """`PATCH /websites/{id}` — §9.2.

    MUTABLE: `website_name`, `project_id`, `default_scan_type`,
    `auto_scan_enabled`.

    `primary_url` and `slug` are declared so that sending them yields the
    documented `immutable_field` error rather than the generic "extra fields
    not permitted" — §9.4 specifies the exact code and message.
    """

    website_name: (
        Annotated[str, Field(min_length=NAME_MIN_LENGTH, max_length=NAME_MAX_LENGTH)] | _Undefined
    ) = UNSET
    project_id: UUID | _Undefined = UNSET
    default_scan_type: ScanType | _Undefined = UNSET
    auto_scan_enabled: bool | _Undefined = UNSET
    primary_url: Any | _Undefined = UNSET
    slug: Any | _Undefined = UNSET

    @field_validator("website_name")
    @classmethod
    def _validate_name(cls, value: str | _Undefined) -> str | _Undefined:
        if isinstance(value, _Undefined):
            return value
        stripped = value.strip()
        if not stripped:
            raise ValueError("Website name is required.")
        _reject_html(stripped, "Website name")
        return stripped

    @field_validator("primary_url")
    @classmethod
    def _reject_url_change(cls, value: Any) -> Any:
        """§9.4 — `primary_url` is immutable.

        "Changing a website's URL would invalidate every scan and finding
        attached to it. ADR-010 makes those records immutable, and they carry
        an implicit assertion about which host was examined. A record whose URL
        changed would attribute July's findings for old.example.com to
        new.example.com, which is a correctness failure rather than an
        inconvenience."

        The message names the remedy, "so a user migrating domains knows to
        register the new one and archive the old".
        """
        if not isinstance(value, _Undefined):
            raise ValueError(
                "A website URL cannot be changed. Register the new URL as a "
                "separate website to keep scan history accurate."
            )
        return value

    @field_validator("slug")
    @classmethod
    def _reject_slug(cls, value: Any) -> Any:
        if not isinstance(value, _Undefined):
            raise ValueError("slug is immutable and cannot be updated.")
        return value

    def changes(self) -> dict[str, Any]:
        """The fields the client actually sent, sentinel values removed."""
        return {
            column: value
            for column, value in (
                ("name", self.website_name),
                ("project_id", self.project_id),
                ("default_scan_type", self.default_scan_type),
                ("auto_scan_enabled", self.auto_scan_enabled),
            )
            if not isinstance(value, _Undefined)
        }


class DeleteWebsiteRequest(_Request):
    """`DELETE /websites/{id}` — §10.3.

    "`confirmation` must equal `normalized_domain`." The same friction rule
    projects.md §12.3 applies: typing an identifier makes deleting the wrong
    asset substantially harder than a confirmation dialogue does.
    """

    confirmation: str = Field(description="Must equal the website's normalized_domain.")


# ── Responses ─────────────────────────────────────────────────────────


class WebsiteResponse(BaseModel):
    """The website representation — §3.1, §3.2.

    CARRIES SCORES AND SEVERITY COUNTS INLINE, unlike the Project resource.
    §3.3 explains the difference: "these are not computed aggregates... They
    are denormalized columns updated once per scan completion, so returning
    them costs nothing beyond the row read."
    """

    model_config = ConfigDict(extra="forbid")

    website_id: UUID
    project_id: UUID
    website_name: str
    primary_url: str
    display_url: str | None
    normalized_domain: str
    slug: str
    status: WebsiteStatus
    verification_status: VerificationStatus
    verification_method: VerificationMethod | None
    verification_date: datetime | None

    # Detection outputs — null until the first scan. §5.2: "populated by the
    # first completed scan — registration performs no outbound request beyond
    # DNS validation."
    platform: str | None
    cms_version_detected: bool
    hosting_provider: str | None
    ip_address: str | None
    country_code: str | None

    auto_scan_enabled: bool
    default_scan_type: ScanType

    # Null vs 0 is load-bearing — §11.4.
    latest_security_score: int | None
    latest_grade: str | None
    latest_scan_id: UUID | None
    latest_scan_at: datetime | None

    open_finding_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    info_count: int
    total_scan_count: int

    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None

    @classmethod
    def from_model(cls, website: Website) -> WebsiteResponse:
        """Build from an ORM object, mapping column names to wire names.

        EXPLICIT FIELD-BY-FIELD rather than `model_validate(website)`. The
        model carries `verification_token`, `deleted_at`, and `deleted_by_id`,
        none of which belong in a response — attribute-based validation with a
        future column would leak whatever was added next.

        `verification_token` in particular is a secret: publishing it would let
        anyone who can read the API place the token and verify a domain they do
        not own.
        """
        return cls(
            website_id=website.id,
            project_id=website.project_id,
            website_name=website.name,
            primary_url=website.primary_url,
            display_url=website.display_url,
            normalized_domain=website.normalized_domain,
            slug=website.slug,
            status=website.status,
            verification_status=website.verification_status,
            verification_method=website.verification_method,
            verification_date=website.verified_at,
            platform=website.platform,
            cms_version_detected=website.cms_version_detected,
            hosting_provider=website.hosting_provider,
            ip_address=website.last_known_ip,
            country_code=website.country_code,
            auto_scan_enabled=website.auto_scan_enabled,
            default_scan_type=website.default_scan_type,
            latest_security_score=website.latest_security_score,
            latest_grade=website.latest_grade,
            latest_scan_id=website.latest_scan_id,
            latest_scan_at=website.latest_scan_at,
            open_finding_count=website.open_finding_count,
            critical_count=website.critical_count,
            high_count=website.high_count,
            medium_count=website.medium_count,
            low_count=website.low_count,
            info_count=website.info_count,
            total_scan_count=website.total_scan_count,
            created_at=website.created_at,
            updated_at=website.updated_at,
            archived_at=website.archived_at,
        )


class WebsiteListResponse(BaseModel):
    """A paginated websites collection — API_GUIDELINES.md §7."""

    model_config = ConfigDict(extra="forbid")

    data: list[WebsiteResponse]
    pagination: Any = Field(description="Cursor pagination metadata — PAGINATION.md §6.2.")


# ── Overview (dashboard) ──────────────────────────────────────────────


class CurrentScanState(BaseModel):
    """§11.3's `current` block — the latest COMPLETED scan.

    §11.4: "All values derive from the latest *completed* scan. A running scan
    does not affect the overview, so the page does not flicker between partial
    states while a scan is in progress."
    """

    model_config = ConfigDict(extra="forbid")

    security_score: int | None = None
    grade: str | None = None
    risk_level: str | None = None
    scan_id: UUID | None = None
    scan_number: int | None = None
    scanned_at: datetime | None = None
    scanner_version: str | None = None
    rule_set_version: str | None = None


class OverviewFindings(BaseModel):
    """§11.3's `findings` block. Counts, so zero is meaningful."""

    model_config = ConfigDict(extra="forbid")

    open_total: int = 0
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    info: int = 0
    resolved_total: int = 0
    false_positive_total: int = 0


class Infrastructure(BaseModel):
    """§11.3's `infrastructure` block — detection output, not configuration.

    §11.4: "Fields are `null` when detection was inconclusive rather than
    guessed — PROJECT_VISION.md §4 requires that findings never be exaggerated,
    and an invented hosting provider is a small version of the same failure."
    """

    model_config = ConfigDict(extra="forbid")

    platform: str | None = None
    cms_version_detected: bool | None = None
    hosting_provider: str | None = None
    cdn_detected: str | None = None
    waf_detected: bool | None = None
    server_software: str | None = None
    ip_address: str | None = None
    country_code: str | None = None
    https_enabled: bool | None = None
    tls_version: str | None = None
    certificate_expires_at: datetime | None = None


class OverviewTrend(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_score: int | None = None
    score_change: int | None = None
    direction: Literal["improving", "declining", "stable", "unknown"] = "unknown"
    scans_last_30_days: int = 0
    new_findings_last_scan: int = 0
    resolved_findings_last_scan: int = 0


class OverviewActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_scan_count: int = 0
    first_scan_at: datetime | None = None
    last_scan_at: datetime | None = None
    running_scan_id: UUID | None = None
    next_scheduled_scan_at: datetime | None = None


class WebsiteOverviewResponse(BaseModel):
    """`GET /websites/{id}/overview` — §11.3.

    THE SHAPE IS COMPLETE; SOME VALUES ARE PLACEHOLDERS IN STEP 7, which the
    brief anticipates by asking for placeholder score, latest scan, scan count,
    open findings, and critical findings.

    What is REAL: everything backed by a denormalized column on `websites` —
    score, grade, scan reference, severity counts, total scan count, and the
    infrastructure detection fields. They are null or zero now because no scan
    has run, which is exactly what §11.4 requires them to be.

    What is a PLACEHOLDER: `category_breakdown`, `top_findings`,
    `resolved_total`, `false_positive_total`, and `trend` — each needs Finding
    Instances, which arrive with the Findings Engine.

    §11.4 is emphatic about the distinction that matters: "A score of `0` means
    'scanned and catastrophic'. A score of `null` means 'not yet scanned'.
    Conflating them would show a newly onboarded site as the least secure asset
    in the portfolio."
    """

    model_config = ConfigDict(extra="forbid")

    website_id: UUID
    website_name: str
    primary_url: str
    normalized_domain: str
    status: WebsiteStatus
    verification_status: VerificationStatus

    current: CurrentScanState
    findings: OverviewFindings
    category_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    top_findings: list[dict[str, Any]] = Field(default_factory=list)
    infrastructure: Infrastructure
    trend: OverviewTrend
    activity: OverviewActivity
    computed_at: datetime


__all__ = [
    "NAME_MAX_LENGTH",
    "SEARCH_MAX_LENGTH",
    "SEARCH_MIN_LENGTH",
    "UNSET",
    "CreateWebsiteRequest",
    "CurrentScanState",
    "DeleteWebsiteRequest",
    "Infrastructure",
    "OverviewActivity",
    "OverviewFindings",
    "OverviewTrend",
    "UpdateWebsiteRequest",
    "WebsiteListResponse",
    "WebsiteOverviewResponse",
    "WebsiteResponse",
]
