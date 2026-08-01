# InspectWP - Users API

**Project:** InspectWP  
**Document:** Users Resource  
**Database Table:** `users`  
**Entity Document:** `../03_DATABASE/users.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the User entity — the ownership root of InspectWP.

`../03_DATABASE/users.md` §1 establishes that a user owns projects, websites, scan history, reports, and preferences, and that this entity is the root of ownership throughout the application. The Users API exposes that root: reading the authenticated account, changing credentials, closing the account, and — for administrators — managing accounts across the platform.

The resource is deliberately narrow. A User carries identity, authentication state, and account status. Preferences live on the Profile (`profile.md`), and everything the user *owns* lives under `/projects`, `/websites`, `/scans`, `/findings`, and `/reports`. Keeping the User resource small is what allows authentication to stay lightweight while preferences evolve independently, as `../03_DATABASE/profiles.md` §1 requires.

---

# 2. Scope

## In Scope

- The User resource representation
- Reading and updating the authenticated account
- Password change
- Quota introspection
- Account closure
- Administrator user management endpoints

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Registration, login, tokens, sessions, password reset, email verification | `AUTHENTICATION.md` |
| Preferences, localization, appearance, notification settings | `profile.md` |
| Plan limits and quota values | `RATE_LIMITING.md` §7 |
| Entity semantics, business rules, index strategy | `../03_DATABASE/users.md` |

The division with `AUTHENTICATION.md` is worth stating precisely: that document owns every endpoint under `/auth`, which are about *credentials and sessions*. This document owns `/users`, which is about *the account record*. Changing a password appears here because it modifies the account; resetting a forgotten password appears there because it is a credential recovery flow reachable without a session.

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Mutable | Description |
|-------|------|:--------:|:-------:|-------------|
| `user_id` | uuid | No | No | Primary identifier |
| `email` | string | No | Yes | Login identity, lowercase, unique |
| `display_name` | string | Yes | Yes | Short name shown in the interface |
| `avatar_url` | string | Yes | Yes | Avatar image URL |
| `role` | enum | No | Admin only | `free_user`, `premium_user`, `administrator` |
| `status` | enum | No | Admin only | `pending_verification`, `active`, `suspended`, `archived` |
| `email_verified` | boolean | No | No | Whether the email address is confirmed |
| `email_verified_at` | timestamp | Yes | No | When verification completed |
| `last_login_at` | timestamp | Yes | No | Most recent successful authentication |
| `login_count` | integer | No | No | Cumulative successful logins |
| `created_at` | timestamp | No | No | Account creation |
| `updated_at` | timestamp | No | No | Last modification |

Fields derived from the entity attributes in `../03_DATABASE/users.md` §4. The `password_hash` column is never exposed by any endpoint, in any role, in any representation.

## 3.2 Example

```json
{
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "email": "priya@agency.example",
  "display_name": "Priya",
  "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679.png",
  "role": "premium_user",
  "status": "active",
  "email_verified": true,
  "email_verified_at": "2026-07-14T09:20:11Z",
  "last_login_at": "2026-07-31T11:40:22Z",
  "login_count": 148,
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-28T16:03:10Z"
}
```

## 3.3 Expansions

| `expand` Value | Inlines |
|----------------|---------|
| `profile` | The full Profile resource from `profile.md` §3 |
| `quotas` | The quota array from §8 |

```http
GET /api/v1/users/me?expand=profile,quotas
```

Expansion exists so the frontend can load an authenticated shell in one request. Without it, rendering the application header requires three round trips.

---

# 4. Endpoint Summary

| Method | Path | Purpose | Role |
|--------|------|---------|------|
| `GET` | `/users/me` | Read the authenticated account | Any authenticated |
| `PATCH` | `/users/me` | Update display name, avatar, or email | Owner |
| `POST` | `/users/me/password` | Change the password | Owner |
| `GET` | `/users/me/quotas` | Read current quota consumption | Owner |
| `DELETE` | `/users/me` | Close the account | Owner |
| `GET` | `/admin/users` | List all accounts | Administrator |
| `GET` | `/admin/users/{user_id}` | Read one account | Administrator |
| `PATCH` | `/admin/users/{user_id}` | Change role or status | Administrator |
| `POST` | `/admin/users/{user_id}/suspend` | Suspend an account | Administrator |
| `POST` | `/admin/users/{user_id}/reinstate` | Reinstate a suspended account | Administrator |

There is no `GET /users/{user_id}` for ordinary users, and no user-facing user search. A user can read exactly one account: their own. Phase 1 has no collaboration features (`../03_DATABASE/projects.md` §8 states ownership cannot be shared), so there is no legitimate reason for one user to look up another. Adding the endpoint "for later" would create a user-enumeration surface with no current purpose.

---

# 5. Read the Authenticated Account

## 5.1 Request

```http
GET /api/v1/users/me
Authorization: Bearer <access_token>
```

## 5.2 Response

```http
200 OK
Cache-Control: no-store
ETag: "W/\"a7f3c9e1\""

{
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "email": "priya@agency.example",
  "display_name": "Priya",
  "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679.png",
  "role": "premium_user",
  "status": "active",
  "email_verified": true,
  "email_verified_at": "2026-07-14T09:20:11Z",
  "last_login_at": "2026-07-31T11:40:22Z",
  "login_count": 148,
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-28T16:03:10Z"
}
```

`/users/me` resolves from the `sub` claim of the access token rather than from a path parameter. There is no way to request another account through this route, which removes an entire category of authorization bug.

## 5.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `unauthenticated` | No credentials |
| 401 | `token_expired` | Access token expired |
| 401 | `account_inactive` | Account archived |

---

# 6. Update the Authenticated Account

## 6.1 Request

```http
PATCH /api/v1/users/me
Authorization: Bearer <access_token>
Content-Type: application/json
If-Match: "W/\"a7f3c9e1\""

{
  "display_name": "Priya Sharma",
  "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679-v2.png"
}
```

## 6.2 Updatable Fields

| Field | Validation |
|-------|-----------|
| `display_name` | 1–100 characters, HTML rejected, trimmed |
| `avatar_url` | HTTPS URL, maximum 2048 characters, or `null` to clear |
| `email` | RFC 5322, lowercase, unique — triggers re-verification, see §6.4 |

`role`, `status`, `email_verified`, `login_count`, and every timestamp are read-only. Attempting to set one returns `422` with field code `immutable_field` rather than being silently ignored, so a client bug surfaces immediately.

## 6.3 Response

```http
200 OK
ETag: "W/\"b8e4d1f2\""

{
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "email": "priya@agency.example",
  "display_name": "Priya Sharma",
  "avatar_url": "https://cdn.inspectwp.com/avatars/7c9e6679-v2.png",
  "role": "premium_user",
  "status": "active",
  "email_verified": true,
  "email_verified_at": "2026-07-14T09:20:11Z",
  "last_login_at": "2026-07-31T11:40:22Z",
  "login_count": 148,
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-31T11:45:02Z"
}
```

## 6.4 Changing the Email Address

An email change is a security-sensitive operation and is not applied immediately.

```http
PATCH /api/v1/users/me

{
  "email": "priya@newagency.example"
}
```

```http
202 Accepted

{
  "message": "A confirmation link has been sent to priya@newagency.example. The address will change once confirmed.",
  "pending_email": "priya@newagency.example",
  "expires_at": "2026-08-01T11:45:02Z"
}
```

Behaviour:

```
PATCH with a new email
        │
        ▼
Verify the current password (required in the same request)
        │
        ▼
Store as pending_email · issue a 24-hour confirmation token
        │
        ▼
Send confirmation to the NEW address
Send a security notice to the OLD address
        │
        ▼
User confirms  →  email replaced, sessions preserved
Token expires  →  pending change discarded
```

Three properties make this safe. The current password is required in the same request, so a stolen access token alone cannot redirect account recovery. The old address is notified, so the legitimate owner learns of an unauthorized attempt. And the new address is not written until it is proven reachable, so a typo cannot lock the user out of their own account.

Requesting an email change without `current_password` returns `422` with field code `required`.

## 6.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `invalid_credentials` | `current_password` incorrect on an email change |
| 409 | `email_already_registered` | The new address belongs to another account |
| 412 | `precondition_failed` | `If-Match` did not match |
| 422 | `validation_failed` | Field validation failure, including `immutable_field` |

---

# 7. Change Password

## 7.1 Request

```http
POST /api/v1/users/me/password
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "current_password": "correct-horse-battery-staple-7",
  "new_password": "another-long-passphrase-42",
  "revoke_other_sessions": true
}
```

| Field | Required | Notes |
|-------|:--------:|-------|
| `current_password` | Yes | Must match; never logged |
| `new_password` | Yes | Policy per `AUTHENTICATION.md` §6.2 |
| `revoke_other_sessions` | No | Defaults to `true` |

## 7.2 Response

```http
200 OK
Set-Cookie: inspectwp_refresh=rt_1a2b3c...; HttpOnly; Secure; SameSite=Strict;
            Path=/api/v1/auth; Max-Age=2592000

{
  "message": "Password updated.",
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 900,
  "sessions_revoked": 3
}
```

## 7.3 Behaviour

The current password is required even though the caller holds a valid access token. An access token proves possession of a session; it does not prove knowledge of the password. Without this requirement, a fifteen-minute token stolen from a browser could be escalated into permanent account takeover.

`revoke_other_sessions` defaults to `true` because the usual reason to change a password is suspected compromise. The current session is deliberately preserved and reissued, so the user is not logged out of the tab they just used — a small detail that avoids the most common support complaint about this flow.

The new password is rejected if it matches the current one, with field code `weak_password` and `constraint.rule` set to `reuse`.

A confirmation email is sent, including the timestamp and source IP, so an unauthorized change is visible to the owner.

## 7.4 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `invalid_credentials` | `current_password` incorrect |
| 422 | `validation_failed` | `new_password` fails policy, including reuse |
| 429 | `too_many_attempts` | Repeated incorrect `current_password` |

Incorrect `current_password` attempts are counted by the same mechanism as failed logins (`RATE_LIMITING.md` §6.1), because this endpoint is otherwise an unthrottled password oracle for a caller holding a stolen token.

---

# 8. Quota Introspection

## 8.1 Request

```http
GET /api/v1/users/me/quotas
Authorization: Bearer <access_token>
```

## 8.2 Response

```json
200 OK

{
  "plan": "premium_user",
  "period_start": "2026-07-01T00:00:00Z",
  "period_end": "2026-08-01T00:00:00Z",
  "quotas": [
    {
      "quota": "full_scans_per_month",
      "limit": null,
      "used": 312,
      "remaining": null,
      "unlimited": true,
      "resets_at": "2026-08-01T00:00:00Z"
    },
    {
      "quota": "verification_scans_per_month",
      "limit": null,
      "used": 88,
      "remaining": null,
      "unlimited": true,
      "resets_at": "2026-08-01T00:00:00Z"
    },
    {
      "quota": "concurrent_scans",
      "limit": 5,
      "used": 2,
      "remaining": 3,
      "unlimited": false,
      "resets_at": null
    },
    {
      "quota": "websites",
      "limit": 50,
      "used": 31,
      "remaining": 19,
      "unlimited": false,
      "resets_at": null
    },
    {
      "quota": "projects",
      "limit": 20,
      "used": 6,
      "remaining": 14,
      "unlimited": false,
      "resets_at": null
    },
    {
      "quota": "report_generations_per_month",
      "limit": null,
      "used": 47,
      "remaining": null,
      "unlimited": true,
      "resets_at": "2026-08-01T00:00:00Z"
    }
  ]
}
```

`unlimited: true` sets `limit` and `remaining` to `null` rather than to a sentinel integer. A magic value such as `-1` or `999999` invites arithmetic that produces nonsense, and a client that does not recognize the sentinel will render it.

`used` is still reported for unlimited quotas, because consumption is useful information even where it is not constrained.

Quota values and their rationale are specified in `RATE_LIMITING.md` §7. This endpoint reports state; it does not define policy.

---

# 9. Close the Account

## 9.1 Request

```http
DELETE /api/v1/users/me
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "current_password": "correct-horse-battery-staple-7",
  "confirmation": "DELETE MY ACCOUNT",
  "reason": "no_longer_needed"
}
```

| Field | Required | Notes |
|-------|:--------:|-------|
| `current_password` | Yes | Prevents closure with a stolen token alone |
| `confirmation` | Yes | Must be exactly `DELETE MY ACCOUNT` |
| `reason` | No | Optional feedback: `no_longer_needed`, `switching_product`, `too_expensive`, `missing_features`, `other` |

## 9.2 Response

```http
204 No Content
Set-Cookie: inspectwp_refresh=; HttpOnly; Secure; SameSite=Strict;
            Path=/api/v1/auth; Max-Age=0
```

## 9.3 What Closure Does

Closure is a soft delete followed by an archival cascade. It does not destroy security history.

```
DELETE /users/me
      │
      ▼
users.status  →  archived
      │
      ▼
Soft delete Profile
      │
      ▼
Soft delete Projects
      │
      ▼
Archive Websites
      │
      ▼
Scan Sessions   PRESERVED
Finding Instances PRESERVED
Reports         PRESERVED
      │
      ▼
Revoke all sessions · deny-list all access tokens
      │
      ▼
Anonymize display_name and avatar_url
Retain email hash for re-registration detection
```

This follows the cascade strategy in `../03_DATABASE/DATABASE_SCHEMA.md` §18 and the cascade rules in `../03_DATABASE/relationships.md` §15 exactly: deleting a user should never destroy historical scans immediately.

Two reasons drive the design. `ADR-010` makes completed scans and findings immutable, and immutability that a delete request can override is not immutability. And soft deletion supports the users, projects, and websites tables only — `../03_DATABASE/DATABASE_SCHEMA.md` §12 explicitly forbids it for scan sessions, findings, and reports.

An archived account cannot authenticate, per `../03_DATABASE/users.md` §5.

## 9.4 Hard Deletion

Permanent erasure — for a data subject request or a legal obligation — is an administrator operation performed outside the ordinary API, with an audit record and a documented retention decision. It is deliberately not a self-service endpoint, because it destroys immutable records that the platform's guarantees depend on.

Full data subject request handling belongs to `../08_SECURITY/`.

## 9.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 401 | `invalid_credentials` | `current_password` incorrect |
| 409 | `invalid_state_transition` | Account already archived |
| 422 | `validation_failed` | `confirmation` string does not match |

---

# 10. Administrator Endpoints

Administrator capability in Phase 1 covers account lifecycle only: role, status, suspension, and reinstatement. It does **not** include reading a customer's projects, websites, findings, or reports. `AUTHENTICATION.md` §13.1 states that administrators do not bypass ownership resolution for tenant data, and support access is a deliberate Phase 3 decision rather than an accidental default.

## 10.1 List Accounts

```http
GET /api/v1/admin/users?status=active&role=premium_user&limit=50&sort=-created_at
Authorization: Bearer <administrator_access_token>
```

```json
200 OK

{
  "data": [
    {
      "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
      "email": "priya@agency.example",
      "display_name": "Priya Sharma",
      "role": "premium_user",
      "status": "active",
      "email_verified": true,
      "last_login_at": "2026-07-31T11:40:22Z",
      "login_count": 148,
      "project_count": 6,
      "website_count": 31,
      "created_at": "2026-07-14T09:12:44Z"
    }
  ],
  "pagination": {
    "limit": 50,
    "has_more": true,
    "next_cursor": "eyJ2IjoxLCJzIjoiLWNyZWF0ZWRfYXQiLCJrIjpb...",
    "prev_cursor": null,
    "total_count": null
  }
}
```

The administrator representation adds `project_count` and `website_count`, which support the analytics and monitoring responsibilities in `../00_OVERVIEW/01_PRD.md` §6. Counts are aggregates; no project or website details are exposed.

### Filterable Fields

| Field | Operators |
|-------|-----------|
| `status` | `eq`, `in` |
| `role` | `eq`, `in` |
| `email_verified` | `eq` |
| `created_at` | `gt`, `gte`, `lt`, `lte` |
| `last_login_at` | `gt`, `gte`, `lt`, `lte`, `is_null` |

Searchable via `q` on `email` and `display_name`. Sortable on `created_at`, `last_login_at`, `login_count`, and `email`. Default sort `-created_at`.

## 10.2 Read One Account

```http
GET /api/v1/admin/users/{user_id}
Authorization: Bearer <administrator_access_token>
```

Returns the administrator representation for one account. An unknown `user_id` returns `404 resource_not_found`.

## 10.3 Update Role or Status

```http
PATCH /api/v1/admin/users/{user_id}
Authorization: Bearer <administrator_access_token>

{
  "role": "premium_user",
  "note": "Manual upgrade pending billing integration"
}
```

| Field | Allowed Values |
|-------|----------------|
| `role` | `free_user`, `premium_user`, `administrator` |
| `status` | `active`, `suspended` |
| `note` | Free text, recorded in the audit event, maximum 500 characters |

An administrator cannot change their own role, and cannot suspend their own account. Both return `409 invalid_state_transition`. This prevents the platform from being left with no administrator through a single mistaken request.

`note` is required when granting the `administrator` role, so every privilege escalation carries a recorded justification.

## 10.4 Suspend and Reinstate

```http
POST /api/v1/admin/users/{user_id}/suspend

{
  "reason": "terms_violation",
  "note": "Scanning domains without demonstrated ownership",
  "notify_user": true
}
```

Suspension:

- Sets `status` to `suspended`
- Revokes all refresh tokens and deny-lists all access tokens
- Cancels queued scans; running scans complete and are preserved
- Preserves every historical record
- Optionally emails the account owner

Reinstatement restores `status` to `active`. The user must sign in again, since all sessions were revoked.

```http
POST /api/v1/admin/users/{user_id}/reinstate

{
  "note": "Ownership verified with the customer"
}
```

Running scans are allowed to complete rather than being killed, because a partially executed scan that is discarded still consumed the target website's resources. Letting it finish produces a usable, immutable record for that cost.

## 10.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `permission_denied` | Caller is not an administrator |
| 404 | `resource_not_found` | Unknown `user_id` |
| 409 | `invalid_state_transition` | Self-modification, or the account is already in the target state |
| 422 | `validation_failed` | Invalid role, status, or missing `note` on escalation |

---

# 11. Authorization Summary

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /users/me` | — | own | own | own |
| `PATCH /users/me` | — | own | own | own |
| `POST /users/me/password` | — | own | own | own |
| `GET /users/me/quotas` | — | own | own | own |
| `DELETE /users/me` | — | own | own | own |
| `GET /admin/users` | — | — | — | ✔ |
| `GET /admin/users/{id}` | — | — | — | ✔ |
| `PATCH /admin/users/{id}` | — | — | — | ✔ |
| `POST /admin/users/{id}/suspend` | — | — | — | ✔ |
| `POST /admin/users/{id}/reinstate` | — | — | — | ✔ |

Email verification is not required for any endpoint in this document. A user must be able to read their account, correct a mistyped email address, and change their password before verification completes — locking those behind verification would create an unrecoverable state.

---

# 12. Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /users/me` | `read` | 300/min |
| `PATCH /users/me` | `write` | 60/min |
| `POST /users/me/password` | `auth` | 20 / 15 min |
| `GET /users/me/quotas` | `read` | 300/min |
| `DELETE /users/me` | `write` | 60/min |
| `/admin/users*` | `read` or `write` | Standard buckets |

`POST /users/me/password` uses the `auth` bucket rather than `write` because it verifies a password and must be protected against brute force at the same strength as login.

---

# 13. Audit Events

Recorded per `../03_DATABASE/users.md` §12, each with actor, target, timestamp, IP address, and user agent.

| Event | Trigger |
|-------|---------|
| `user.updated` | Display name or avatar changed |
| `user.email_change_requested` | Email change initiated |
| `user.email_changed` | Email change confirmed |
| `user.password_changed` | Password changed through `/users/me/password` |
| `user.account_closed` | Self-service closure |
| `user.role_changed` | Administrator changed a role |
| `user.status_changed` | Administrator changed a status |
| `user.suspended` | Administrator suspended an account |
| `user.reinstated` | Administrator reinstated an account |

Administrator events additionally record the acting administrator's `user_id` and the supplied `note`, so every privileged action has an accountable author.

Events emitted by `/auth` endpoints — registration, login, failed login, logout, password reset, email verification — are documented in `AUTHENTICATION.md` §15.

---

# 14. Future Extensions

Aligned with `../03_DATABASE/users.md` §13 and `../00_OVERVIEW/02_ROADMAP.md`.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| API key management | New sub-collection `/users/me/api-keys` |
| Team membership | New `memberships` array on the User resource |
| Subscription details | New `subscription` object; quotas gain billing context |
| Notification channels | Extends `profile.md` rather than this resource |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| MFA enrolment | New sub-collection `/users/me/mfa-methods` |
| SSO identity linking | New `identities` array |
| Organization membership | New `organization_id` field |
| Support access with consent | New audited administrator flow |

Every addition is additive under `VERSIONING.md` §4 and requires no new major version.

---

# 15. Summary

The Users API exposes the ownership root of InspectWP through a deliberately narrow surface: one account, readable and editable only by its owner, plus a small set of administrator lifecycle operations.

The resource carries identity, authentication state, and account status. Preferences belong to the Profile, and owned resources belong to their own collections — a separation that keeps authentication lightweight while allowing preferences to evolve independently. There is no user lookup or search for ordinary users, because Phase 1 has no collaboration features and adding one would create a user-enumeration surface with no purpose.

Two operations are hardened beyond ordinary updates. Password change requires the current password even though the caller already holds a valid token, because a session proves possession, not knowledge, and without that requirement a stolen fifteen-minute token becomes permanent account takeover. Email change requires the current password, notifies the old address, and does not apply until the new address is proven reachable, so account recovery cannot be silently redirected.

Account closure is a soft delete with an archival cascade that preserves every Scan Session, Finding Instance, and Report. That is not a limitation but the direct consequence of `ADR-010`: immutability that a delete request can override is not immutability. Administrator capability in Phase 1 is confined to account lifecycle and never reaches tenant security data, leaving support access as a deliberate Phase 3 decision rather than an accidental default.

---

# 16. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `RATE_LIMITING.md`
- `FILTERING_AND_SORTING.md`
- `profile.md`
- `projects.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/users.md`
- `../03_DATABASE/profiles.md`
- `../03_DATABASE/relationships.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../08_SECURITY/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Users API specification |
