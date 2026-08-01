# InspectWP - Profile API

**Project:** InspectWP  
**Document:** Profile Resource  
**Database Table:** `profiles`  
**Entity Document:** `../03_DATABASE/profiles.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Profile entity — the authenticated user's preferences.

`../03_DATABASE/profiles.md` §1 establishes why the Profile exists separately from the User: keeping authentication lightweight while allowing preferences to evolve independently. The Profile holds personalization, localization, dashboard defaults, notification preferences, appearance, and accessibility settings. It holds no credentials and no authorization state.

The Profile is a **singleton resource**. It always resolves to the authenticated user's profile and takes no identifier, because `../03_DATABASE/profiles.md` §3 guarantees exactly one profile per user and forbids a profile existing without a user. A collection endpoint would imply a cardinality the entity does not have.

---

# 2. Scope

## In Scope

- The Profile resource representation and every preference group
- Reading and updating the authenticated user's profile
- Resetting preferences to defaults
- Default values and validation rules
- How preferences influence other API behaviour

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Account identity, email, password, role, status | `users.md` |
| Authentication and sessions | `AUTHENTICATION.md` |
| How the frontend applies theme, density, and motion preferences | `../05_FRONTEND/` |
| How report defaults affect rendering | `../07_REPORTS/` |
| Notification delivery mechanics | `../00_OVERVIEW/02_ROADMAP.md` Phase 2 |
| Entity semantics, privacy rules, index strategy | `../03_DATABASE/profiles.md` |

The boundary with `users.md` follows the entity split precisely. `display_name` appears on both resources because `../03_DATABASE/users.md` §4 lists it under User identity while `../03_DATABASE/profiles.md` §4 lists it under Profile identity. §3.4 below explains how that overlap is resolved without ambiguity.

---

# 3. Resource Representation

## 3.1 Structure

The Profile is a nested object grouped by concern rather than a flat field list. Grouping matters here: the resource has roughly thirty preferences, and a flat structure would make partial updates ambiguous and the schema unreadable.

```json
{
  "profile_id": "2e4c6a80-1b3d-4f5a-8c7e-9d0f1a2b3c4d",
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",

  "identity": {
    "display_name": "Priya Sharma",
    "first_name": "Priya",
    "last_name": "Sharma",
    "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679.png",
    "job_title": "Lead Developer",
    "company_name": "Sharma Digital"
  },

  "localization": {
    "timezone": "Asia/Kolkata",
    "language": "en",
    "date_format": "dd/MM/yyyy",
    "time_format": "24h",
    "first_day_of_week": "monday"
  },

  "dashboard": {
    "default_dashboard": "overview",
    "default_project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
    "default_website_id": null,
    "preferred_scan_view": "grouped_by_severity",
    "default_report_format": "pdf",
    "default_report_type": "technical"
  },

  "notifications": {
    "email_enabled": true,
    "scan_completion": true,
    "scan_failure": true,
    "critical_findings": true,
    "security_alerts": true,
    "weekly_summary": true,
    "monthly_summary": false,
    "product_updates": false
  },

  "appearance": {
    "theme": "system",
    "accent_color": "neutral",
    "table_density": "comfortable",
    "sidebar_collapsed": false
  },

  "accessibility": {
    "high_contrast": false,
    "reduced_motion": false,
    "font_scale": 1.0
  },

  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-28T16:03:10Z"
}
```

## 3.2 Field Reference

### Identity

| Field | Type | Nullable | Validation |
|-------|------|:--------:|-----------|
| `display_name` | string | Yes | 1–100 characters, HTML rejected |
| `first_name` | string | Yes | 1–100 characters, HTML rejected |
| `last_name` | string | Yes | 1–100 characters, HTML rejected |
| `avatar_url` | string | Yes | HTTPS URL, maximum 2048 characters |
| `job_title` | string | Yes | 1–100 characters, HTML rejected |
| `company_name` | string | Yes | 1–200 characters, HTML rejected |

`job_title` and `company_name` exist because reports carry a "prepared by" attribution, and because Phase 2 white-label reporting (`../00_OVERVIEW/02_ROADMAP.md`) will need them. Collecting them at the profile level avoids asking for them at every report generation.

### Localization

| Field | Type | Allowed Values | Default |
|-------|------|----------------|---------|
| `timezone` | string | Valid IANA time zone | `UTC` |
| `language` | enum | `en` (Phase 1) | `en` |
| `date_format` | enum | `dd/MM/yyyy`, `MM/dd/yyyy`, `yyyy-MM-dd` | `yyyy-MM-dd` |
| `time_format` | enum | `12h`, `24h` | `24h` |
| `first_day_of_week` | enum | `monday`, `sunday` | `monday` |

`timezone` must be a valid IANA identifier per `../03_DATABASE/profiles.md` §6, for example `Asia/Kolkata`. Offsets such as `+05:30` are rejected with field code `invalid_timezone`, because an offset cannot represent daylight-saving transitions and would produce wrong timestamps twice a year.

The API always returns timestamps in UTC with a `Z` suffix, per `API_GUIDELINES.md` §3. `timezone` is a *presentation* preference applied by the frontend and by report generation. It never changes what the API returns, which keeps every stored timestamp unambiguous.

`language` accepts only `en` in Phase 1. Multi-language support is Phase 3 for the Knowledge Base (`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §13), and the field exists now so no schema change is needed when additional languages arrive — adding an enum member is non-breaking under `VERSIONING.md` §4.

### Dashboard

| Field | Type | Allowed Values | Default |
|-------|------|----------------|---------|
| `default_dashboard` | enum | `overview`, `projects`, `websites`, `findings` | `overview` |
| `default_project_id` | uuid | An owned, non-archived project | `null` |
| `default_website_id` | uuid | An owned, non-archived website | `null` |
| `preferred_scan_view` | enum | `grouped_by_severity`, `grouped_by_category`, `chronological` | `grouped_by_severity` |
| `default_report_format` | enum | `pdf`, `html`, `json` | `pdf` |
| `default_report_type` | enum | `technical`, `executive` | `technical` |

`default_project_id` and `default_website_id` are validated for ownership on write. Setting a project belonging to another user returns `422` with field code `invalid_uuid` — deliberately the same code as a malformed identifier, so the response cannot be used to determine whether another tenant's project exists.

If a referenced project or website is later archived or deleted, the field is set to `null` by the same transaction rather than left dangling. A default pointing at an archived resource would produce an empty dashboard with no explanation.

### Notifications

| Field | Type | Default | Phase |
|-------|------|:-------:|:-----:|
| `email_enabled` | boolean | `true` | 1 |
| `scan_completion` | boolean | `true` | 1 |
| `scan_failure` | boolean | `true` | 1 |
| `critical_findings` | boolean | `true` | 1 |
| `security_alerts` | boolean | `true` | 1 |
| `weekly_summary` | boolean | `true` | 2 |
| `monthly_summary` | boolean | `false` | 2 |
| `product_updates` | boolean | `false` | 1 |

`email_enabled` is a master switch. When `false`, no preference below it produces email, regardless of its value. The individual flags retain their values so that re-enabling restores the user's prior configuration rather than resetting to defaults.

Phase 2 preferences are accepted and stored in Phase 1 but produce no delivery until the notification subsystem ships. Storing them early means a user's choices are honoured from the moment the feature arrives, rather than defaulting to on for everyone.

Certain messages are not governed by these preferences and are always delivered: email verification, password reset, password change confirmation, email change confirmation and notice, session reuse detection, and account suspension. These are security and account-integrity notices, not product notifications, and `../03_DATABASE/profiles.md` §2 correctly excludes authentication concerns from the Profile's responsibilities. §7 lists them explicitly.

`product_updates` defaults to `false`. Marketing email is opt-in.

### Appearance

| Field | Type | Allowed Values | Default |
|-------|------|----------------|---------|
| `theme` | enum | `system`, `light`, `dark` | `system` |
| `accent_color` | enum | `neutral`, `blue`, `violet`, `emerald`, `amber` | `neutral` |
| `table_density` | enum | `compact`, `comfortable`, `spacious` | `comfortable` |
| `sidebar_collapsed` | boolean | — | `false` |

`accent_color` defaults to `neutral` because `../00_OVERVIEW/00_PROJECT_VISION.md` §9 states that the default visual identity remains monochrome and that colour should only communicate severity. The other values are available for users who want them, but the product's own palette does not compete with severity signalling.

`theme` allowed values match `../03_DATABASE/profiles.md` §6 exactly.

### Accessibility

| Field | Type | Allowed Values | Default |
|-------|------|----------------|---------|
| `high_contrast` | boolean | — | `false` |
| `reduced_motion` | boolean | — | `false` |
| `font_scale` | number | 0.875–1.5, in steps of 0.125 | `1.0` |

Accessibility is a stated non-functional requirement in `../00_OVERVIEW/01_PRD.md` §12. These preferences are server-persisted rather than browser-local so they follow a user across devices — a user who needs larger text needs it on every machine, not only the one where they set it.

## 3.3 Read-Only Fields

`profile_id`, `user_id`, `created_at`, and `updated_at` are read-only. Attempting to set one returns `422` with field code `immutable_field`.

## 3.4 The `display_name` Overlap

`display_name` and `avatar_url` appear on both the User and Profile resources, because both entity documents list them. The overlap is resolved as follows:

| Property | Behaviour |
|----------|-----------|
| Storage | Canonical on `profiles` |
| `GET /users/me` | Returns the value from the Profile |
| `PATCH /users/me` | Writes through to the Profile |
| `PATCH /profile` | Writes directly to the Profile |
| Consistency | Both routes read and write one column; they can never diverge |

There is one value with two write paths, not two values. `PATCH /users/me` exists for the common case where a client is editing account basics; `PATCH /profile` exists for the settings screen editing preferences in bulk. Duplicating the column would guarantee eventual divergence, which is exactly the failure a single source of truth prevents.

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/profile` | Read the authenticated user's profile |
| `PATCH` | `/profile` | Update one or more preference groups |
| `POST` | `/profile/reset` | Reset all or some groups to defaults |

There is no `POST /profile` and no `DELETE /profile`. `../03_DATABASE/profiles.md` §5 requires that a profile is created automatically during user registration and removed with the user, so neither creation nor deletion is a client operation. Exposing them would allow a user to reach a state the entity forbids: an account without a profile.

There is no `PUT /profile`. Full replacement of a thirty-field nested resource is a footgun — a client that omits a group would silently reset every preference in it. `PATCH` with group-level merge semantics is the only update method.

---

# 5. Read the Profile

## 5.1 Request

```http
GET /api/v1/profile
Authorization: Bearer <access_token>
```

## 5.2 Response

```http
200 OK
Cache-Control: no-store
ETag: "W/\"c3d5e7f9\""

{
  "profile_id": "2e4c6a80-1b3d-4f5a-8c7e-9d0f1a2b3c4d",
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "identity": { "...": "..." },
  "localization": { "...": "..." },
  "dashboard": { "...": "..." },
  "notifications": { "...": "..." },
  "appearance": { "...": "..." },
  "accessibility": { "...": "..." },
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-28T16:03:10Z"
}
```

Every group and every field is always present, populated with the stored value or its default. A client can rely on a stable shape and never has to test for the existence of a preference — which is what allows the frontend to bind directly to the response.

## 5.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `unauthenticated` | No credentials |
| 401 | `token_expired` | Access token expired |

There is no `404`. Every authenticated user has a profile by construction. If a profile were genuinely missing, the registration transaction that guarantees it has failed, and the correct response is `500 internal_error` rather than `404` — because a missing profile is a platform data defect, not an absent resource.

---

# 6. Update the Profile

## 6.1 Request

```http
PATCH /api/v1/profile
Authorization: Bearer <access_token>
Content-Type: application/json
If-Match: "W/\"c3d5e7f9\""

{
  "localization": {
    "timezone": "Europe/Berlin",
    "date_format": "dd/MM/yyyy"
  },
  "appearance": {
    "theme": "dark"
  }
}
```

## 6.2 Merge Semantics

`PATCH` merges at the field level within each supplied group.

| Client Sends | Effect |
|--------------|--------|
| A group with some fields | Only those fields change; the rest of the group is untouched |
| A group omitted entirely | Nothing in that group changes |
| A field with `null` | The field is cleared to `null`, where nullable |
| A field with a value | The field is set |

The example above changes `timezone`, `date_format`, and `theme`. It leaves `language`, `time_format`, `first_day_of_week`, `accent_color`, `table_density`, and `sidebar_collapsed` untouched, along with every other group.

This is why `PATCH` is the only update method. Under `PUT` semantics, the same request would reset `language` to `en`, `accent_color` to `neutral`, and clear every identity field — a destructive outcome from a request that looks entirely reasonable.

Sending `null` for a non-nullable field returns `422` with field code `required`. Clearing `theme` is not meaningful; the way to return it to `system` is to set it, or to use `/profile/reset`.

## 6.3 Response

The complete updated Profile, with a new `ETag`:

```http
200 OK
ETag: "W/\"d4e6f8a0\""

{
  "profile_id": "2e4c6a80-1b3d-4f5a-8c7e-9d0f1a2b3c4d",
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "identity": { "...": "..." },
  "localization": {
    "timezone": "Europe/Berlin",
    "language": "en",
    "date_format": "dd/MM/yyyy",
    "time_format": "24h",
    "first_day_of_week": "monday"
  },
  "dashboard": { "...": "..." },
  "notifications": { "...": "..." },
  "appearance": {
    "theme": "dark",
    "accent_color": "neutral",
    "table_density": "comfortable",
    "sidebar_collapsed": false
  },
  "accessibility": { "...": "..." },
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-31T11:46:33Z"
}
```

The full resource is returned rather than only the changed fields, so a client can replace its local state without a follow-up read.

## 6.4 Sessions Are Never Affected

`../03_DATABASE/profiles.md` §5 requires that changing profile settings must never invalidate user sessions. No update through this endpoint revokes a token, rotates a refresh token, or clears the refresh cookie.

This distinguishes the Profile from the User resource, where a password change deliberately does revoke other sessions (`users.md` §7.3). Preferences carry no authorization weight, so there is nothing for a session change to protect.

## 6.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `unauthenticated` | No credentials |
| 412 | `precondition_failed` | `If-Match` did not match the current `ETag` |
| 422 | `validation_failed` | Field validation failure |

### Validation Example

```json
422 Unprocessable Entity

{
  "error": {
    "code": "validation_failed",
    "message": "The request contains 2 invalid fields.",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "localization.timezone",
          "code": "invalid_timezone",
          "message": "Must be a valid IANA time zone, for example Asia/Kolkata.",
          "value": "+05:30"
        },
        {
          "field": "accessibility.font_scale",
          "code": "too_large",
          "message": "Must be 1.5 or lower.",
          "value": 2.5,
          "constraint": { "minimum": 0.875, "maximum": 1.5 }
        }
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:46:33Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/validation_failed"
  }
}
```

Field paths use dotted notation per `ERROR_HANDLING.md` §6.4, so the frontend can bind each message to the exact input that produced it.

---

# 7. Reset to Defaults

## 7.1 Request

```http
POST /api/v1/profile/reset
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "groups": ["appearance", "accessibility"]
}
```

| Field | Required | Notes |
|-------|:--------:|-------|
| `groups` | No | Groups to reset. Omit to reset every group except `identity` |

Allowed group values: `localization`, `dashboard`, `notifications`, `appearance`, `accessibility`.

## 7.2 Why `identity` Cannot Be Reset

`identity` is excluded from reset, including from a full reset. Resetting it would erase the user's name, avatar, job title, and company — data the user supplied rather than a preference with a sensible default. A settings screen offering "reset to defaults" should not silently delete a person's name.

Requesting `identity` in `groups` returns `422` with field code `invalid_enum_value` and the allowed set enumerated.

## 7.3 Response

The complete Profile after reset:

```http
200 OK
ETag: "W/\"e5f7a9b1\""

{
  "profile_id": "2e4c6a80-1b3d-4f5a-8c7e-9d0f1a2b3c4d",
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "identity": {
    "display_name": "Priya Sharma",
    "first_name": "Priya",
    "last_name": "Sharma",
    "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679.png",
    "job_title": "Lead Developer",
    "company_name": "Sharma Digital"
  },
  "localization": { "...": "unchanged" },
  "dashboard": { "...": "unchanged" },
  "notifications": { "...": "unchanged" },
  "appearance": {
    "theme": "system",
    "accent_color": "neutral",
    "table_density": "comfortable",
    "sidebar_collapsed": false
  },
  "accessibility": {
    "high_contrast": false,
    "reduced_motion": false,
    "font_scale": 1.0
  },
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-31T11:48:02Z"
}
```

## 7.4 Notification Reset Caveat

Resetting `notifications` restores the defaults in §3.2, which enable `email_enabled`, `scan_completion`, `scan_failure`, `critical_findings`, `security_alerts`, and `weekly_summary`.

A user who has deliberately disabled email will find it re-enabled by a reset. The frontend must therefore confirm before resetting the notifications group, and the API records a `profile.notifications_reset` audit event so an unexpected re-enablement is traceable. `product_updates` remains `false` after reset, because marketing consent is not something a reset should grant.

---

# 8. Always-Delivered Messages

These messages ignore every notification preference, including `email_enabled: false`. They are account-integrity and security notices rather than product notifications.

| Message | Trigger |
|---------|---------|
| Email verification | Registration, resend request |
| Password reset link | Reset request |
| Password change confirmation | Password changed |
| Email change confirmation | Sent to the new address |
| Email change security notice | Sent to the old address |
| Session reuse detected | Refresh token replay, per `AUTHENTICATION.md` §8.2 |
| Account suspended | Administrator suspension |
| Account closure confirmation | Self-service closure |
| Webhook subscription disabled | Repeated delivery failure (Phase 2) |

A user cannot opt out of being told that their password changed. Doing so would make silent account takeover possible, which no preference should be able to enable.

---

# 9. How Preferences Affect Other Endpoints

The Profile is read by several subsystems. Documenting the effects here prevents each consumer from inventing its own interpretation.

| Preference | Effect | Consumer |
|------------|--------|----------|
| `timezone` | Timestamp rendering; report footer dates; scheduled scan windows (Phase 2) | Frontend, `../07_REPORTS/` |
| `date_format`, `time_format` | Timestamp rendering | Frontend, reports |
| `language` | Knowledge Base article language when multiple exist (Phase 3) | `knowledge_base.md` |
| `default_report_type`, `default_report_format` | Defaults applied when `POST /scans/{scan_id}/reports` omits them | `reports.md` §5 |
| `default_project_id`, `default_website_id` | Initial dashboard selection | Frontend |
| `preferred_scan_view` | Default grouping of findings in the interface | Frontend |
| `theme`, `accent_color`, `table_density` | Interface appearance | Frontend |
| `high_contrast`, `reduced_motion`, `font_scale` | Accessibility rendering | Frontend |
| `notifications.*` | Whether an email is sent for an event | Notification service (Phase 2) |
| `identity.company_name`, `identity.job_title` | Report attribution; white-label branding (Phase 2) | `../07_REPORTS/` |

One rule governs all of these: **a preference never changes API data, only its presentation.** The API returns UTC timestamps regardless of `timezone`, returns findings in the documented default sort regardless of `preferred_scan_view`, and returns identical resource shapes regardless of `language`. Presentation preferences that altered API payloads would make responses non-reproducible and would break the report-reproducibility guarantee in `../03_DATABASE/reports.md` §21.

The single exception is `default_report_type` and `default_report_format`, which supply *defaults for omitted request fields* rather than transforming a response. A client that sends explicit values is unaffected.

---

# 10. Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /profile` | — | own | own | own |
| `PATCH /profile` | — | own | own | own |
| `POST /profile/reset` | — | own | own | own |

Ownership resolution is `profiles.user_id = current_user`, per `AUTHENTICATION.md` §13.1. Because the endpoint is a singleton with no identifier, there is no path through which another user's profile can be addressed.

Per `../03_DATABASE/profiles.md` §8, a profile cannot be transferred and cannot be shared. Administrators have no endpoint to read or modify another user's profile in Phase 1 — profile data is personal data under §9 of that document, and administrator capability is confined to account lifecycle (`users.md` §10).

Email verification is not required. A user must be able to set their time zone and theme before verifying their address.

---

# 11. Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /profile` | `read` | 300/min |
| `PATCH /profile` | `write` | 60/min |
| `POST /profile/reset` | `write` | 60/min |

`PATCH /profile` shares the standard write bucket. Preference updates are cheap single-row writes, and interactive controls such as a sidebar toggle can produce several per minute — 60 is comfortable for real interaction while still bounding abuse.

Clients should debounce rapid interface toggles rather than issuing one request per keystroke or click.

---

# 12. Audit Events

Recorded per `../03_DATABASE/profiles.md` §14, which requires audit entries for display name, language, theme, notification preferences, and time zone changes.

| Event | Trigger | Recorded |
|-------|---------|----------|
| `profile.updated` | Any `PATCH` | User ID, timestamp, changed field paths |
| `profile.notifications_changed` | Any notification field changed | Previous and new values |
| `profile.notifications_reset` | Notifications group reset | Previous values |
| `profile.reset` | Any group reset | Groups reset |
| `profile.localization_changed` | Time zone or language changed | Previous and new values |

Audit records store *which fields* changed, not the full resource. Notification changes are the exception and record values, because a dispute about whether a user consented to email requires knowing what the setting was.

Personal identity values are not written to audit records beyond the field name, consistent with the privacy posture in `../03_DATABASE/profiles.md` §10.

---

# 13. Future Extensions

Aligned with `../03_DATABASE/profiles.md` §15.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Team preferences | New `team` group; profile remains user-scoped |
| White-label branding | New `branding` group with logo and colour fields |
| Custom dashboard layouts | New `dashboard.layout` object |
| Notification channels beyond email | `notifications` group gains `slack`, `teams`, `webhook` sub-objects |
| Scheduled scan preferences | New `scanning` group with preferred windows |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Additional languages | New `language` enum members |
| Advanced notification rules | New `notifications.rules` array |
| Cross-device preference sync | No API change; the resource is already server-persisted |
| Organization-level preference inheritance | New `inherited_from` metadata on groups |

Every addition is a new group or new field within an existing group, which is non-breaking under `VERSIONING.md` §4. The grouped structure is what makes this true: adding a `branding` group cannot collide with an existing field name, whereas adding `branding_logo_url` to a flat resource eventually would.

---

# 14. Testing Requirements

| Test | Assertion |
|------|-----------|
| Profile exists after registration | `GET /profile` returns `200` immediately after registration |
| Defaults applied | A new profile matches every default in §3.2 |
| Group merge | Updating one field in a group leaves the rest of the group unchanged |
| Group isolation | Updating one group leaves other groups unchanged |
| Null clearing | `null` on a nullable field clears it; on a non-nullable field returns `required` |
| Immutable fields | Setting `profile_id` or `user_id` returns `immutable_field` |
| Timezone validation | `+05:30` is rejected; `Asia/Kolkata` is accepted |
| Font scale bounds | `2.5` is rejected; `1.125` is accepted |
| Default reference ownership | A `default_project_id` from another user returns `invalid_uuid` |
| Dangling default cleanup | Archiving the default project sets the field to `null` |
| Sessions preserved | No `PATCH` revokes a token or clears the refresh cookie |
| `display_name` coherence | Writing through `/users/me` is visible on `/profile`, and vice versa |
| Reset scope | `identity` is never reset, including on a full reset |
| Reset rejection | `groups: ["identity"]` returns `invalid_enum_value` |
| Always-delivered messages | A password change email is sent with `email_enabled: false` |
| Presentation neutrality | Changing `timezone` does not change any API timestamp |
| `ETag` behaviour | A stale `If-Match` returns `precondition_failed` |

The presentation-neutrality test is the important one. It is the automated guarantee behind the rule in §9 that a preference never changes API data.

---

# 15. Summary

The Profile API exposes the authenticated user's preferences as a singleton resource at `/profile`, with no identifier, because exactly one profile exists per user and cannot exist without one.

Preferences are grouped into identity, localization, dashboard, notifications, appearance, and accessibility. Grouping is a deliberate structural choice: it makes partial updates unambiguous, keeps a thirty-field resource readable, and makes future additions non-breaking, since a new group cannot collide with an existing field name. `PATCH` with field-level merge inside supplied groups is the only update method — `PUT` would let a reasonable-looking request silently reset every preference the client omitted.

Two invariants distinguish the Profile from every other resource. No update ever affects a session, because preferences carry no authorization weight, and `../03_DATABASE/profiles.md` §5 requires it. And a preference never changes API data, only its presentation: the API returns UTC timestamps and documented default ordering regardless of what the Profile says, so responses stay reproducible and reports stay reconstructible.

Where preference and safety conflict, safety wins. Security and account-integrity messages are always delivered regardless of notification settings, because a user who could opt out of being told that their password changed could be silently taken over. And `identity` is excluded from reset, because a settings control offering "restore defaults" should never delete a person's name.

---

# 16. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `RATE_LIMITING.md`
- `users.md`
- `reports.md`
- `knowledge_base.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../03_DATABASE/profiles.md`
- `../03_DATABASE/users.md`
- `../05_FRONTEND/`
- `../07_REPORTS/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Profile API specification |
