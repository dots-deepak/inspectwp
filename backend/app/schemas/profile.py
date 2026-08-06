"""Profile request and response schemas — `docs/04_API/profile.md`.

PURPOSE
    The wire contract for `/profile`. Six named groups, every field always
    present on read, field-level merge on write.

RESPONSIBILITIES
    Shape and validation only. Nothing here reads a session, applies a default
    to a stored row, or decides what a reset means — `ProfileService` does that.

ARCHITECTURE DECISIONS

    SIX GROUPS, NOT A FLAT OBJECT. §5.2 nests the thirty-odd preferences under
    `identity`, `localization`, `dashboard`, `notifications`, `appearance` and
    `accessibility`. The grouping is what makes field-level PATCH expressible:
    "change my appearance" is one object, and §6.2's merge rule — an omitted
    group changes nothing — needs a group to omit.

    EVERY UPDATE FIELD IS TRIPLE-STATE, AND THAT IS THE WHOLE DESIGN.
    §6.2 distinguishes three client intents per field: absent (leave it),
    `null` (clear it), and a value (set it). A plain `str | None = None` collapses
    the first two, so a request that omits `first_name` would clear it. Every
    updatable field is therefore `X | None = UNSET`, and the service asks
    `model_fields_set` which keys the client actually sent rather than reading
    the values.

    THE API NAMES ARE NOT ALL THE COLUMN NAMES, AND THE API NAMES WIN HERE.
    `profile.md` §3.2 names four fields differently from the columns that store
    them — `email_enabled`/`email_notifications`,
    `scan_completion`/`scan_completion_alerts`,
    `security_alerts`/`security_alert_notifications`,
    `high_contrast`/`high_contrast_mode`. The documented API name is what a
    client codes against and what the OpenAPI schema publishes, so it is used
    here; `ProfileService` owns the mapping. Renaming the columns to match was
    the alternative and is forbidden — a rename is a two-phase migration with a
    window where both names must work, in exchange for nothing a client can see.

    `font_scale` IS VALIDATED AGAINST §201'S SIX STEPS, NOT A RANGE.
    "0.875–1.5, in steps of 0.125" is six legal values, and three of them are not
    whole percentages. The column was an `Integer` percent and silently rewrote
    them — 0.875 stored as 88, read back as 0.88, a value this schema would then
    refuse. Migration `b7d4e8a15c32` made the column `Numeric(4, 3)` so the stored
    value IS the published value and there is no conversion left to get wrong.

    `accent_color` IS A NAME, NOT A HEX TRIPLE. §187 enumerates five names where
    the column was documented for `#RRGGBB`. The names all fit `String(7)`, so the
    documented value is stored verbatim; `ProfileService._from_column` reads an
    unrecognised stored value back as §191's `neutral` default.

SECURITY CONSIDERATIONS
    * `avatar_url` must be HTTPS (§124). A `javascript:` or `data:` URL rendered
      into an `<img src>` or an `<a href>` is stored XSS with a helpful storage
      layer, and `http:` in an HTTPS page is a mixed-content warning on every
      screen that shows the avatar.
    * Identity fields reject `<` and `>` (§121). `../08_SECURITY/OUTPUT_ENCODING.md`
      §7 makes escaping the consumer's job and this rejection does not replace it
      — it is defence in depth for the one field that reaches a PDF, an email
      subject and an HTML page through three different encoders.
    * `timezone` is validated against the IANA database, not a regex. §140:
      an offset "cannot represent daylight-saving transitions and would produce
      wrong timestamps twice a year".
    * Read-only fields are rejected rather than ignored (§205). Silently
      discarding `user_id` from a PATCH body would let a client believe it had
      moved a profile between accounts.
"""

from __future__ import annotations

import zoneinfo
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ── Vocabularies, each from profile.md §3.2 ────────────────────────────────
# Literal rather than StrEnum: these are wire vocabularies, not domain
# concepts with behaviour, and a Literal publishes the allowed values into the
# OpenAPI schema without adding an importable name that invites use elsewhere.

Language = Literal["en"]
DateFormat = Literal["dd/MM/yyyy", "MM/dd/yyyy", "yyyy-MM-dd"]
TimeFormat = Literal["12h", "24h"]
FirstDayOfWeek = Literal["monday", "sunday"]
DefaultDashboard = Literal["overview", "projects", "websites", "findings"]
PreferredScanView = Literal["grouped_by_severity", "grouped_by_category", "chronological"]
ReportFormatValue = Literal["pdf", "html", "json"]
ReportTypeValue = Literal["technical", "executive"]
ThemeValue = Literal["system", "light", "dark"]
AccentColor = Literal["neutral", "blue", "violet", "emerald", "amber"]
TableDensity = Literal["compact", "comfortable", "spacious"]

#: §201 — `0.875–1.5, in steps of 0.125`. The steps are validated rather than
#: rounded: silently snapping 1.3 to 1.25 would leave a client believing it set a
#: value the server does not hold, and the next read would contradict it.
FONT_SCALE_STEPS: tuple[float, ...] = (0.875, 1.0, 1.125, 1.25, 1.375, 1.5)

#: The groups `POST /profile/reset` accepts. §423: `identity` is deliberately
#: absent — a reset is for preferences, and clearing someone's name because they
#: wanted default colours back is not a recoverable mistake.
ResettableGroup = Literal[
    "localization", "dashboard", "notifications", "appearance", "accessibility"
]


def _reject_html(value: str | None) -> str | None:
    """Reject angle brackets in a free-text identity field — §121.

    NOT AN ESCAPING FUNCTION. `../08_SECURITY/OUTPUT_ENCODING.md` §7 puts
    escaping at the point of output, because the correct encoding depends on the
    context and this layer does not know whether the value will land in HTML, a
    PDF text run, or an email header. This only enforces the documented input
    constraint.
    """
    if value is not None and ("<" in value or ">" in value):
        raise ValueError("HTML is not permitted in this field.")
    return value


def _validate_timezone(value: str | None) -> str | None:
    """Require a real IANA identifier — §140, and `../03_DATABASE/profiles.md` §6.

    `zoneinfo` consults the system tz database, so this accepts exactly what the
    platform can later resolve. A regex would accept `Mars/Olympus` and fail at
    render time, in a report, months later.
    """
    if value is None:
        return None
    try:
        zoneinfo.ZoneInfo(value)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Must be a valid IANA time zone, for example Asia/Kolkata.") from exc
    return value


# ── Read model ─────────────────────────────────────────────────────────────


class IdentityGroup(BaseModel):
    """§117. Every field nullable — a profile is created at registration empty."""

    display_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    avatar_url: str | None = None
    job_title: str | None = None
    company_name: str | None = None


class LocalizationGroup(BaseModel):
    """§130. A presentation preference set — §142: it never changes what the API returns."""

    timezone: str
    language: Language
    date_format: DateFormat
    time_format: TimeFormat
    first_day_of_week: FirstDayOfWeek


class DashboardGroup(BaseModel):
    """§146. The two ids are nullable and unvalidated on read — see §159."""

    default_dashboard: DefaultDashboard
    default_project_id: UUID | None = None
    default_website_id: UUID | None = None
    preferred_scan_view: PreferredScanView
    default_report_format: ReportFormatValue
    default_report_type: ReportTypeValue


class NotificationsGroup(BaseModel):
    """§161. `email_enabled` is the master switch — §174."""

    email_enabled: bool
    scan_completion: bool
    scan_failure: bool
    critical_findings: bool
    security_alerts: bool
    weekly_summary: bool
    monthly_summary: bool
    product_updates: bool


class AppearanceGroup(BaseModel):
    """§182. `accent_color` defaults to `neutral` — §191, so it never competes with severity."""

    theme: ThemeValue
    accent_color: AccentColor
    table_density: TableDensity
    sidebar_collapsed: bool


class AccessibilityGroup(BaseModel):
    """§195. Server-persisted so the preference follows the account across devices — §203."""

    high_contrast: bool
    reduced_motion: bool
    font_scale: float


class ProfileResponse(BaseModel):
    """§5.2's payload.

    EVERY GROUP IS REQUIRED, NOT OPTIONAL. §269: "Every group and every field is
    always present, populated with the stored value or its default. A client can
    rely on a stable shape and never has to test for the existence of a
    preference — which is what allows the frontend to bind directly to the
    response." Declaring a group optional here would make that promise
    unenforceable, and the frontend's `profile.appearance.theme` would need a
    guard at every use.
    """

    model_config = ConfigDict(from_attributes=True)

    profile_id: UUID
    user_id: UUID
    identity: IdentityGroup
    localization: LocalizationGroup
    dashboard: DashboardGroup
    notifications: NotificationsGroup
    appearance: AppearanceGroup
    accessibility: AccessibilityGroup
    created_at: datetime
    updated_at: datetime


# ── Write model ────────────────────────────────────────────────────────────
#
# Every field below is `| None = None` AND the service reads `model_fields_set`
# rather than the values. See the module docstring: absent and explicit-null are
# different intents (§6.2) and only `model_fields_set` distinguishes them.


class _StrictGroup(BaseModel):
    """A PATCH group that rejects unknown keys.

    §205 requires `422 immutable_field` when a client tries to set a read-only
    field, and §6.5 lists `validation_failed` for anything unrecognised. Pydantic's
    default is to DISCARD unknown keys, which would accept
    `{"appearance": {"theme_color": "dark"}}` with a `200` and change nothing —
    the client's typo becomes a silent no-op it has no way to detect.
    """

    model_config = ConfigDict(extra="forbid")


class IdentityUpdate(_StrictGroup):
    display_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    first_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    last_name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    avatar_url: Annotated[str, Field(max_length=2048)] | None = None
    job_title: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    company_name: Annotated[str, Field(min_length=1, max_length=200)] | None = None

    @field_validator("display_name", "first_name", "last_name", "job_title", "company_name")
    @classmethod
    def _no_html(cls, value: str | None) -> str | None:
        return _reject_html(value)

    @field_validator("avatar_url")
    @classmethod
    def _https_only(cls, value: str | None) -> str | None:
        """§124 — HTTPS only.

        The scheme check is the security control, not the length. A `javascript:`
        URL here is stored XSS the moment an avatar is rendered into an `<img>`
        or an `<a>`, and `http:` triggers a mixed-content warning on every page
        that shows it.
        """
        if value is None:
            return None
        if not value.lower().startswith("https://"):
            raise ValueError("Must be an HTTPS URL.")
        return value


class LocalizationUpdate(_StrictGroup):
    timezone: str | None = None
    language: Language | None = None
    date_format: DateFormat | None = None
    time_format: TimeFormat | None = None
    first_day_of_week: FirstDayOfWeek | None = None

    @field_validator("timezone")
    @classmethod
    def _iana(cls, value: str | None) -> str | None:
        return _validate_timezone(value)


class DashboardUpdate(_StrictGroup):
    default_dashboard: DefaultDashboard | None = None
    default_project_id: UUID | None = None
    default_website_id: UUID | None = None
    preferred_scan_view: PreferredScanView | None = None
    default_report_format: ReportFormatValue | None = None
    default_report_type: ReportTypeValue | None = None


class NotificationsUpdate(_StrictGroup):
    email_enabled: bool | None = None
    scan_completion: bool | None = None
    scan_failure: bool | None = None
    critical_findings: bool | None = None
    security_alerts: bool | None = None
    weekly_summary: bool | None = None
    monthly_summary: bool | None = None
    product_updates: bool | None = None


class AppearanceUpdate(_StrictGroup):
    theme: ThemeValue | None = None
    accent_color: AccentColor | None = None
    table_density: TableDensity | None = None
    sidebar_collapsed: bool | None = None


class AccessibilityUpdate(_StrictGroup):
    high_contrast: bool | None = None
    reduced_motion: bool | None = None
    font_scale: float | None = None

    @field_validator("font_scale")
    @classmethod
    def _stepped(cls, value: float | None) -> float | None:
        """§201 — `0.875–1.5, in steps of 0.125`.

        The step is enforced, not rounded. Accepting 1.3 and storing 1.25 leaves
        the client holding a value the server does not have, and the next `GET`
        contradicts the `200` it just received.
        """
        if value is None:
            return None
        if value not in FONT_SCALE_STEPS:
            allowed = ", ".join(str(step) for step in FONT_SCALE_STEPS)
            raise ValueError(f"Must be one of {allowed}.")
        return value


class ProfileUpdateRequest(_StrictGroup):
    """§6.1's body.

    A GROUP SET TO `null` IS NOT THE SAME AS AN OMITTED GROUP, AND BOTH ARE
    ACCEPTED AS "NO CHANGE". §6.2 defines omission as no-change and says nothing
    about a null group, because clearing an entire group has no meaning — there
    is no state in which every appearance preference is absent. Treating it as
    no-change is the reading that cannot destroy data.
    """

    identity: IdentityUpdate | None = None
    localization: LocalizationUpdate | None = None
    dashboard: DashboardUpdate | None = None
    notifications: NotificationsUpdate | None = None
    appearance: AppearanceUpdate | None = None
    accessibility: AccessibilityUpdate | None = None


class ProfileResetRequest(BaseModel):
    """§7.1's body.

    `groups` OMITTED MEANS EVERY GROUP EXCEPT `identity` — §423. `identity` is
    not resettable at all, which is why it is absent from `ResettableGroup`
    rather than merely excluded from the default: a user asking for default
    colours back has not asked to have their name deleted.
    """

    model_config = ConfigDict(extra="forbid")

    groups: list[ResettableGroup] | None = None


__all__ = [
    "FONT_SCALE_STEPS",
    "AccessibilityGroup",
    "AccessibilityUpdate",
    "AppearanceGroup",
    "AppearanceUpdate",
    "DashboardGroup",
    "DashboardUpdate",
    "IdentityGroup",
    "IdentityUpdate",
    "LocalizationGroup",
    "LocalizationUpdate",
    "NotificationsGroup",
    "NotificationsUpdate",
    "ProfileResetRequest",
    "ProfileResponse",
    "ProfileUpdateRequest",
    "ResettableGroup",
]
