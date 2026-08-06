"""ProfileService — read, merge and reset user preferences.

PURPOSE
    The whole of `docs/04_API/profile.md` §5–§7, plus the translation between the
    documented wire contract and the columns that store it.

RESPONSIBILITIES
    Fetch the caller's profile, apply a field-level merge, reset groups to
    documented defaults, and validate that a default project or website is
    actually the caller's. It does not authenticate, does not send email, and
    never touches a session or a token.

CLEAN ARCHITECTURE
    Service layer. `ProfileRepository` owns row access; this owns the meaning of
    a PATCH and the shape of the response.

ARCHITECTURE DECISIONS

    THE WIRE CONTRACT AND THE COLUMNS DISAGREE IN FOUR NAMES, AND THIS MODULE IS
    THE ONLY PLACE THAT KNOWS.
    `FIELD_MAP` is the complete list. Every other layer sees one vocabulary: the
    API layer sees documented names, the repository sees columns. Scattering
    `getattr(profile, "high_contrast_mode")` through an endpoint is how the two
    vocabularies leak into each other and how the third one gets invented.

    A MISSING PROFILE IS A 500, NOT A 404, AND NOT A SILENT CREATE.
    §278 is explicit: "Every authenticated user has a profile by construction. If
    a profile were genuinely missing, the registration transaction that
    guarantees it has failed, and the correct response is 500 internal_error
    rather than 404 — because a missing profile is a platform data defect, not an
    absent resource." `get_or_create` exists on the repository and is deliberately
    NOT used here: creating one on read would repair the symptom, leave the broken
    registration in place, and destroy the evidence that it ever happened.

    RESET WRITES DOCUMENTED DEFAULTS, NOT COLUMN DEFAULTS.
    `GROUP_DEFAULTS` restates §3.2's defaults, and reset goes through the same
    merge path as PATCH. Reading `server_default` off the columns would have been
    less code and wrong: `default_report_format` is `html` in the column and `pdf`
    in §154, and `date_format` is `YYYY-MM-DD` in the column against §136's
    `yyyy-MM-dd`.

    OWNERSHIP OF A DEFAULT PROJECT IS CHECKED, AND FAILS AS `invalid_uuid`.
    §157: setting a project belonging to another user returns 422 with field code
    `invalid_uuid` — "deliberately the same code as a malformed identifier, so the
    response cannot be used to determine whether another tenant's project exists."
    A distinct `not_yours` code would turn this endpoint into a cross-tenant
    existence oracle.

SECURITY CONSIDERATIONS
    * Every read and write is scoped to `user_id` from the access token. No
      endpoint accepts a profile id, so there is no object-reference to tamper
      with.
    * §6.4 / `../03_DATABASE/profiles.md` §5: nothing here revokes a token,
      rotates a refresh token or clears a cookie. Preferences carry no
      authorization weight, so there is nothing for a session change to protect —
      and a theme change that logged the user out would be a bug report.
    * The ownership check runs before the write and rejects the whole request, so
      a PATCH naming another tenant's project changes nothing at all — not even
      the valid fields sent alongside it.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.base import ValidationFailedError
from app.models.profile import Profile
from app.repositories.profile import ProfileRepository
from app.repositories.project import ProjectRepository
from app.repositories.website import WebsiteRepository
from app.schemas.profile import (
    AccessibilityGroup,
    AppearanceGroup,
    DashboardGroup,
    IdentityGroup,
    LocalizationGroup,
    NotificationsGroup,
    ProfileResponse,
    ProfileUpdateRequest,
)

logger = get_logger(__name__)


class ProfileDataDefect(Exception):
    """An authenticated user has no profile row.

    NOT AN `AppError`. Every `AppError` subclass carries a client-facing status
    and message, and this must not have one — §278 requires a `500`, which is
    what an unhandled exception already produces through the generic handler.
    Giving it a 4xx status would tell the client to fix a request that is
    correct.
    """


#: Documented API field name → column name, per group. Identity is omitted
#: because all six of its fields already match their columns.
#:
#: FOUR ENTRIES DIFFER, AND EACH IS A RENAME THIS CODE REFUSES TO MAKE.
#: `profile.md` §3.2 publishes the left-hand name; `../03_DATABASE/profiles.md`
#: named the column on the right first. Renaming the columns would be a
#: two-phase migration with a window where both names must work, bought for
#: nothing a client can observe.
FIELD_MAP: dict[str, dict[str, str]] = {
    "identity": {
        "display_name": "display_name",
        "first_name": "first_name",
        "last_name": "last_name",
        "avatar_url": "avatar_url",
        "job_title": "job_title",
        "company_name": "company_name",
    },
    "localization": {
        "timezone": "timezone",
        "language": "language",
        "date_format": "date_format",
        "time_format": "time_format",
        "first_day_of_week": "first_day_of_week",
    },
    "dashboard": {
        "default_dashboard": "default_dashboard",
        "default_project_id": "default_project_id",
        "default_website_id": "default_website_id",
        "preferred_scan_view": "preferred_scan_view",
        "default_report_format": "default_report_format",
        "default_report_type": "default_report_type",
    },
    "notifications": {
        "email_enabled": "email_notifications",
        "scan_completion": "scan_completion_alerts",
        "scan_failure": "scan_failure",
        "critical_findings": "critical_findings",
        "security_alerts": "security_alert_notifications",
        "weekly_summary": "weekly_summary",
        "monthly_summary": "monthly_summary",
        "product_updates": "product_updates",
    },
    "appearance": {
        "theme": "theme",
        "accent_color": "accent_color",
        "table_density": "table_density",
        "sidebar_collapsed": "sidebar_collapsed",
    },
    "accessibility": {
        "high_contrast": "high_contrast_mode",
        "reduced_motion": "reduced_motion",
        "font_scale": "font_scale",
    },
}

#: §3.2's defaults, in WIRE units — see the module docstring on why these are not
#: read from the columns. `identity` is absent because it is not resettable (§423).
GROUP_DEFAULTS: dict[str, dict[str, Any]] = {
    "localization": {
        "timezone": "UTC",
        "language": "en",
        "date_format": "yyyy-MM-dd",
        "time_format": "24h",
        "first_day_of_week": "monday",
    },
    "dashboard": {
        "default_dashboard": "overview",
        "default_project_id": None,
        "default_website_id": None,
        "preferred_scan_view": "grouped_by_severity",
        # §154 says `pdf`; the column's server_default is `html`. The documented
        # default is what a reset must produce, because the client reads §154.
        "default_report_format": "pdf",
        "default_report_type": "technical",
    },
    "notifications": {
        "email_enabled": True,
        "scan_completion": True,
        "scan_failure": True,
        "critical_findings": True,
        "security_alerts": True,
        "weekly_summary": True,
        "monthly_summary": False,
        "product_updates": False,
    },
    "appearance": {
        "theme": "system",
        "accent_color": "neutral",
        "table_density": "comfortable",
        "sidebar_collapsed": False,
    },
    "accessibility": {
        "high_contrast": False,
        "reduced_motion": False,
        "font_scale": 1.0,
    },
}

#: `date_format` was stored uppercase before the API document fixed the
#: vocabulary at §136's three lowercase values. Read-time coercion rather than a
#: data migration: the set is closed, the mapping is total, and an UPDATE over
#: every profile row to change letter case is a migration that can only fail.
_DATE_FORMAT_ALIASES = {
    "YYYY-MM-DD": "yyyy-MM-dd",
    "DD/MM/YYYY": "dd/MM/yyyy",
    "MM/DD/YYYY": "MM/dd/yyyy",
}

#: §187's five names. The column was documented for `#RRGGBB` and is `String(7)`,
#: which happens to fit the longest name (`emerald`), so the documented value is
#: stored verbatim and no migration is needed. A stored hex value from before
#: this endpoint existed reads back as `neutral` — §191's default, and the only
#: safe answer, since the interface has no way to render an arbitrary hex accent.
_ACCENT_COLORS = frozenset({"neutral", "blue", "violet", "emerald", "amber"})


class ProfileService:
    """`/profile` — read, merge, reset."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.profiles = ProfileRepository(session)
        self.projects = ProjectRepository(session)
        self.websites = WebsiteRepository(session)

    # ── Read ───────────────────────────────────────────────────────────

    async def get(self, user_id: UUID) -> Profile:
        """The caller's profile row.

        Returns the MODEL, not the response schema, because the API layer needs
        `updated_at` to compute an ETag and the row to serialize. Two callers,
        one query.
        """
        profile = await self.profiles.get_by_user_id(user_id)
        if profile is None:
            # §278 — a platform data defect, not an absent resource.
            logger.error("profile.missing", user_id=str(user_id))
            raise ProfileDataDefect(
                f"User {user_id} has no profile row; registration did not complete."
            )
        return profile

    # ── Write ──────────────────────────────────────────────────────────

    async def update(self, user_id: UUID, request: ProfileUpdateRequest) -> Profile:
        """Apply §6.2's field-level merge.

        ONLY THE KEYS THE CLIENT ACTUALLY SENT ARE CONSIDERED. `model_fields_set`
        is the whole mechanism: it distinguishes "field absent" from "field sent
        as null", which §6.2 treats as leave-alone and clear-to-null
        respectively. Reading the values instead would make an omitted
        `first_name` indistinguishable from a deliberate clear, and a client
        changing its theme would erase its own name.
        """
        profile = await self.get(user_id)

        changes: dict[str, Any] = {}
        for group_name in request.model_fields_set:
            group = getattr(request, group_name)
            if group is None:
                # An explicitly-null group. See ProfileUpdateRequest's docstring:
                # no meaning, so no change — the reading that cannot lose data.
                continue
            columns = FIELD_MAP[group_name]
            for api_field in group.model_fields_set:
                value = getattr(group, api_field)
                changes[columns[api_field]] = self._to_column(api_field, value)

        if not changes:
            # A PATCH with an empty body is valid and does nothing. Writing
            # anyway would bump `updated_at`, invalidate every client's ETag, and
            # report a modification that did not happen.
            return profile

        # VALIDATED BEFORE THE TRANSACTION OPENS, NOT INSIDE IT. Raising from
        # within `transaction(...)` triggers its rollback path and leaves the
        # session deassociated from the connection, which surfaces as a
        # `SAWarning` and, under a shared-transaction test fixture, as a teardown
        # error. The ownership check is a read, so it does not need the write
        # transaction — and doing it first means a rejected request performs no
        # write at all.
        await self._assert_owned_defaults(user_id, changes)

        async with transaction(self.session):
            for column, value in changes.items():
                setattr(profile, column, value)
            await self.session.flush()

        await self.session.refresh(profile)
        logger.info(
            "profile.updated",
            user_id=str(user_id),
            fields=sorted(changes),
        )
        return profile

    async def reset(self, user_id: UUID, groups: list[str] | None) -> Profile:
        """§7 — restore documented defaults for whole groups.

        `groups` OMITTED RESETS EVERY GROUP EXCEPT `identity` (§423). Expressed as
        "all keys of GROUP_DEFAULTS" rather than a second literal list, so a group
        added later cannot be silently left out of a reset-everything request.
        """
        profile = await self.get(user_id)
        targets = list(GROUP_DEFAULTS) if groups is None else groups

        changes: dict[str, Any] = {}
        for group_name in targets:
            columns = FIELD_MAP[group_name]
            for api_field, default in GROUP_DEFAULTS[group_name].items():
                changes[columns[api_field]] = self._to_column(api_field, default)

        async with transaction(self.session):
            for column, value in changes.items():
                setattr(profile, column, value)
            await self.session.flush()

        await self.session.refresh(profile)
        logger.info("profile.reset", user_id=str(user_id), groups=sorted(targets))
        return profile

    # ── Ownership ──────────────────────────────────────────────────────

    async def _assert_owned_defaults(self, user_id: UUID, changes: dict[str, Any]) -> None:
        """§157 — a default must point at something the caller owns.

        FAILS AS `invalid_uuid`, THE SAME CODE AS A MALFORMED IDENTIFIER. That is
        §157's explicit requirement, and the reason is that any distinguishable
        response — `not_found` versus `forbidden`, or a different message — turns
        this field into a way to enumerate other tenants' project ids.
        """
        for column, repository, label in (
            ("default_project_id", self.projects, "dashboard.default_project_id"),
            ("default_website_id", self.websites, "dashboard.default_website_id"),
        ):
            if column not in changes:
                continue
            value = changes[column]
            if value is None:
                # Clearing a default needs no ownership check — §159 has the
                # system itself do exactly this when a project is archived.
                continue
            owned = await repository.get_owned(value, user_id)
            if owned is None:
                raise ValidationFailedError(
                    message="The request contains 1 invalid field.",
                    details={
                        "fields": [
                            {
                                "field": label,
                                "code": "invalid_uuid",
                                "message": "Must be the identifier of a resource you own.",
                            }
                        ]
                    },
                )

    # ── Unit conversion ────────────────────────────────────────────────

    @staticmethod
    def _to_column(api_field: str, value: Any) -> Any:
        """Wire value → stored value.

        `font_scale` IS NOT SCALED HERE, AND THAT IS THE POINT. It was, against an
        integer-percent column, and the arithmetic lost three of §201's six legal
        steps — 0.875 became 88 and read back as 0.88. Migration `b7d4e8a15c32`
        changed the column to `Numeric(4, 3)` so the stored value IS the wire
        value; `Decimal(str(...))` rather than `Decimal(float)` because the latter
        carries the binary-floating-point error into an exact type.
        """
        if api_field == "font_scale" and value is not None:
            return Decimal(str(value))
        return value

    @staticmethod
    def _from_column(api_field: str, value: Any) -> Any:
        """Stored value → wire value."""
        if api_field == "font_scale":
            # `float` for JSON. Exact for every documented step: each is a sum of
            # negative powers of two (0.875 = 1/2 + 1/4 + 1/8), so no step is a
            # repeating binary fraction and none of them rounds on the way out.
            return float(value)
        if api_field == "date_format":
            return _DATE_FORMAT_ALIASES.get(str(value), str(value))
        if api_field == "accent_color":
            # A hex value stored before this endpoint existed, or NULL, both read
            # back as §191's default. The interface renders one of five named
            # accents and has nothing to do with an arbitrary colour.
            return value if value in _ACCENT_COLORS else "neutral"
        return value

    # ── Serialization ──────────────────────────────────────────────────

    @classmethod
    def serialize(cls, profile: Profile) -> ProfileResponse:
        """Build §5.2's payload.

        DRIVEN BY `FIELD_MAP`, so a field cannot be added to the schema and
        forgotten here — the group would raise on construction instead of
        returning a response that quietly omits it, which is what §269's
        always-present guarantee needs.
        """

        def group(name: str) -> dict[str, Any]:
            return {
                api_field: cls._from_column(api_field, getattr(profile, column))
                for api_field, column in FIELD_MAP[name].items()
            }

        return ProfileResponse(
            profile_id=profile.id,
            user_id=profile.user_id,
            identity=IdentityGroup(**group("identity")),
            localization=LocalizationGroup(**group("localization")),
            dashboard=DashboardGroup(**group("dashboard")),
            notifications=NotificationsGroup(**group("notifications")),
            appearance=AppearanceGroup(**group("appearance")),
            accessibility=AccessibilityGroup(**group("accessibility")),
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )


__all__ = ["FIELD_MAP", "GROUP_DEFAULTS", "ProfileDataDefect", "ProfileService"]
