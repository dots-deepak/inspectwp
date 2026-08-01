# InspectWP - Projects API

**Project:** InspectWP  
**Document:** Projects Resource  
**Database Table:** `projects`  
**Entity Document:** `../03_DATABASE/projects.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Project entity — the organizational layer between a User and the Websites they monitor.

`../03_DATABASE/projects.md` §1 describes a Project as a logical container allowing users to group websites by client, business unit, environment, or personal category without affecting scan functionality. That last clause is the important one: a Project changes nothing about how scanning works. It exists so that an agency managing forty client sites can navigate them, and so that dashboards and reports have a meaningful grouping above the individual website.

The Project is also the ownership boundary. Every Website belongs to exactly one Project, every Project belongs to exactly one User, and the entire ownership chain that `AUTHENTICATION.md` §13.1 resolves on every request passes through this entity.

---

# 2. Scope

## In Scope

- The Project resource representation
- Project creation, retrieval, update, archival, restoration, and deletion
- Slug generation and uniqueness rules
- Project-level summary and statistics endpoints
- The nested websites collection

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Website registration and verification | `websites.md` |
| Scan execution | `scans.md` |
| Finding retrieval | `findings.md` |
| Project count limits per plan | `RATE_LIMITING.md` §7 |
| Entity semantics, business rules, index strategy | `../03_DATABASE/projects.md` |
| Team-shared projects | `../00_OVERVIEW/02_ROADMAP.md` Phase 2 |

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Mutable | Description |
|-------|------|:--------:|:-------:|-------------|
| `project_id` | uuid | No | No | Primary identifier |
| `project_name` | string | No | Yes | Display name, unique per user |
| `slug` | string | No | No | URL-safe identifier, unique per user |
| `description` | string | Yes | Yes | Plain-text description |
| `status` | enum | No | Transitions only | `active`, `archived` |
| `website_count` | integer | No | No | Non-archived websites in this project |
| `created_at` | timestamp | No | No | Creation time |
| `updated_at` | timestamp | No | No | Last modification |
| `archived_at` | timestamp | Yes | No | When archived, `null` when active |

## 3.2 Example

```json
{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "project_name": "Client A",
  "slug": "client-a",
  "description": "Marketing and e-commerce properties for Client A",
  "status": "active",
  "website_count": 3,
  "created_at": "2026-07-14T09:20:00Z",
  "updated_at": "2026-07-28T16:03:10Z",
  "archived_at": null
}
```

## 3.3 What the Representation Deliberately Omits

`../03_DATABASE/projects.md` §4 lists five statistics as project attributes: website count, total scan count, open findings, last scan date, and average security score. It then states in §17 that projects should avoid storing derived values permanently, and that such metrics should be calculated through optimized queries or refreshed by background jobs.

The default representation therefore carries only `website_count` — a single indexed count that is cheap enough to compute on every read. The four expensive aggregates are served by the dedicated `/summary` and `/statistics` endpoints in §9 and §10.

The reason is direct: a user with twenty projects listing them at 25 per page would otherwise trigger eighty aggregate queries over full scan history to render a list. Putting aggregates behind explicit endpoints keeps `GET /projects` inside the 300 ms collection budget in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21, and lets the client fetch summaries only for the projects actually visible.

## 3.4 Expansions

| `expand` Value | Inlines |
|----------------|---------|
| `summary` | The summary object from §9 |
| `websites` | The first 10 websites, in the representation from `websites.md` §3 |

```http
GET /api/v1/projects/8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f?expand=summary,websites
```

`expand=websites` returns at most 10 websites and includes a `websites_truncated` boolean. It is a convenience for a project detail view, not a substitute for the paginated collection in §11 — a project with fifty websites still requires proper pagination.

`expand=summary` is limited to `limit=25` on collection requests, per the resource-specific maxima in `PAGINATION.md` §5.1.

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/projects` | List the user's projects |
| `POST` | `/projects` | Create a project |
| `GET` | `/projects/{project_id}` | Retrieve one project |
| `PATCH` | `/projects/{project_id}` | Partially update a project |
| `PUT` | `/projects/{project_id}` | Fully replace a project |
| `DELETE` | `/projects/{project_id}` | Soft-delete a project |
| `POST` | `/projects/{project_id}/archive` | Archive a project |
| `POST` | `/projects/{project_id}/restore` | Restore an archived project |
| `GET` | `/projects/{project_id}/websites` | List websites in the project |
| `GET` | `/projects/{project_id}/summary` | Security summary |
| `GET` | `/projects/{project_id}/statistics` | Detailed statistics |

This matches the endpoint list in `../03_DATABASE/projects.md` §12, with archive and restore added as explicit transitions per the lifecycle in §10 of that document and the transition-endpoint convention in `API_GUIDELINES.md` §5.2.

---

# 5. List Projects

## 5.1 Request

```http
GET /api/v1/projects?status=active&sort=project_name&limit=25
Authorization: Bearer <access_token>
```

## 5.2 Response

```json
200 OK

{
  "data": [
    {
      "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
      "project_name": "Client A",
      "slug": "client-a",
      "description": "Marketing and e-commerce properties for Client A",
      "status": "active",
      "website_count": 3,
      "created_at": "2026-07-14T09:20:00Z",
      "updated_at": "2026-07-28T16:03:10Z",
      "archived_at": null
    },
    {
      "project_id": "9a25f56a-fb2b-4c3d-8e4f-8b7c6d5e4f3a",
      "project_name": "Internal Sites",
      "slug": "internal-sites",
      "description": null,
      "status": "active",
      "website_count": 1,
      "created_at": "2026-07-20T14:02:33Z",
      "updated_at": "2026-07-20T14:02:33Z",
      "archived_at": null
    }
  ],
  "pagination": {
    "limit": 25,
    "has_more": false,
    "next_cursor": null,
    "prev_cursor": null,
    "total_count": null
  }
}
```

## 5.3 Filtering, Sorting, Search

Per `FILTERING_AND_SORTING.md` §5.1 and §7.3.

| Capability | Values |
|------------|--------|
| Filterable | `status`, `slug`, `created_at`, `updated_at` |
| Sortable | `created_at`, `updated_at`, `project_name`, `slug` |
| Default sort | `-created_at` |
| Searchable via `q` | `project_name`, `description` |

Archived projects are included in results. A client that wants only active projects sends `status=active` explicitly. Hiding archived projects by default would make them undiscoverable — a user who archived a project and wants it back would have no way to find it through the API.

---

# 6. Create a Project

## 6.1 Request

```http
POST /api/v1/projects
Authorization: Bearer <access_token>
Content-Type: application/json
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c

{
  "project_name": "Client B",
  "description": "Client B corporate site and blog"
}
```

| Field | Type | Required | Validation |
|-------|------|:--------:|-----------|
| `project_name` | string | Yes | 1–255 characters, trimmed, unique per user, HTML rejected |
| `description` | string | No | Maximum 2000 characters, plain text, HTML rejected |

`slug` is not accepted. It is derived server-side (§7). Allowing a client to supply a slug would create a second uniqueness dimension to reconcile and would let a client construct slugs that collide with future reserved paths.

## 6.2 Response

```http
201 Created
Location: /api/v1/projects/1b3c5d7e-9f0a-4b1c-8d2e-3f4a5b6c7d8e
ETag: "W/\"f1a2b3c4\""

{
  "project_id": "1b3c5d7e-9f0a-4b1c-8d2e-3f4a5b6c7d8e",
  "project_name": "Client B",
  "slug": "client-b",
  "description": "Client B corporate site and blog",
  "status": "active",
  "website_count": 0,
  "created_at": "2026-07-31T11:50:14Z",
  "updated_at": "2026-07-31T11:50:14Z",
  "archived_at": null
}
```

A project is created empty. `../03_DATABASE/projects.md` §5 permits a project to exist without websites, which matters because the natural workflow is to create the container before adding assets to it.

## 6.3 Validation Rules

Per `../03_DATABASE/projects.md` §6:

| Rule | Behaviour |
|------|-----------|
| Name required | Missing or empty after trimming returns `required` |
| Leading and trailing whitespace | Trimmed before validation and storage |
| Name unique per user | Duplicate returns `409 project_name_taken` |
| Same name across users | Permitted; uniqueness is scoped to the owner |
| HTML in name or description | Returns `html_not_allowed` |
| Description format | Plain text or sanitized markdown; HTML is not permitted |

## 6.4 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `email_not_verified` | Verification required before creating projects — see §6.5 |
| 403 | `plan_limit_exceeded` | Project count limit reached |
| 409 | `project_name_taken` | Name already used by this user |
| 422 | `validation_failed` | Field validation failure |

```json
409 Conflict

{
  "error": {
    "code": "project_name_taken",
    "message": "You already have a project named 'Client B'.",
    "category": "business",
    "details": {
      "project_name": "Client B",
      "existing_project_id": "1b3c5d7e-9f0a-4b1c-8d2e-3f4a5b6c7d8e"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:50:14Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/project_name_taken"
  }
}
```

Naming the existing project lets the frontend offer to open it instead of leaving the user to search.

## 6.5 Email Verification

`AUTHENTICATION.md` §10.3 permits an unverified user to create a Project but not a Website or a Scan Session. Project creation is therefore *not* gated in the general case.

The `email_not_verified` row above applies only when a deployment enables strict onboarding through configuration. The default is permissive, because a user should be able to organize before they can scan.

## 6.6 Plan Limits

```json
403 Forbidden

{
  "error": {
    "code": "plan_limit_exceeded",
    "message": "Your plan includes 1 project. Archive a project or upgrade to add more.",
    "category": "authorization",
    "details": {
      "quota": "projects",
      "limit": 1,
      "used": 1,
      "upgrade_url": "https://app.inspectwp.com/billing"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:50:14Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/plan_limit_exceeded"
  }
}
```

Archived projects do not count toward the limit. A user at their limit can archive an unused project to make room without losing its scan history.

---

# 7. Slug Generation

`slug` is derived from `project_name` at creation and is immutable thereafter.

## 7.1 Derivation

```
project_name        "Client A — Marketing & E-Commerce"
        │
        ▼
Unicode NFKD normalize, strip diacritics
        │
        ▼
Lowercase           "client a — marketing & e-commerce"
        │
        ▼
Replace non-alphanumeric runs with a hyphen
                    "client-a-marketing-e-commerce"
        │
        ▼
Trim leading and trailing hyphens
        │
        ▼
Truncate to 100 characters at a hyphen boundary
        │
        ▼
Uniqueness check per user
        │
        ▼
Append -2, -3, … on collision
        │
        ▼
slug                "client-a-marketing-e-commerce"
```

## 7.2 Reserved Slugs

The following are reserved and receive a numeric suffix if generated: `new`, `edit`, `delete`, `archive`, `restore`, `summary`, `statistics`, `websites`, `scans`, `findings`, `reports`, `settings`, `admin`, `api`.

Reservation protects future path segments. If `/projects/settings` ever becomes a route, a project whose slug is `settings` would make it ambiguous.

## 7.3 Immutability

Renaming a project changes `project_name` but not `slug`.

This is a deliberate trade-off. A mutable slug would break any bookmark, shared link, or external reference built from it — and slugs appear in frontend URLs. Keeping the slug stable means a link keeps working after a rename, at the cost of a slug that may not match the current name. Since the slug is an identifier rather than a label, and the name is displayed everywhere the user actually reads, stability is worth more than cosmetic agreement.

Attempting to set `slug` returns `422` with field code `immutable_field`.

---

# 8. Retrieve, Update, Replace

## 8.1 Retrieve

```http
GET /api/v1/projects/{project_id}
Authorization: Bearer <access_token>
```

Returns the representation from §3.2 with an `ETag`. A project belonging to another user returns `404 resource_not_found`, per the enumeration rule in `API_GUIDELINES.md` §13.4.

## 8.2 Partial Update

```http
PATCH /api/v1/projects/{project_id}
Authorization: Bearer <access_token>
If-Match: "W/\"f1a2b3c4\""

{
  "description": "Client B corporate site, blog, and store"
}
```

Updatable fields: `project_name`, `description`. Sending `"description": null` clears it; omitting the field leaves it unchanged, per `API_GUIDELINES.md` §5.1.

## 8.3 Full Replacement

```http
PUT /api/v1/projects/{project_id}
Authorization: Bearer <access_token>
If-Match: "W/\"f1a2b3c4\""

{
  "project_name": "Client B",
  "description": "Client B corporate site, blog, and store"
}
```

`PUT` is supported as specified in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §19. It replaces the mutable fields: `project_name` is required, and an omitted `description` is set to `null`.

Clients that cannot compute a complete representation must use `PATCH`. `PUT` is offered for contract completeness, and `PATCH` is the recommended method.

## 8.4 Update Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `resource_archived` | Project is archived; restore it before editing |
| 404 | `resource_not_found` | Unknown project, or not owned by the caller |
| 409 | `project_name_taken` | New name collides with another project of this user |
| 412 | `precondition_failed` | `If-Match` did not match |
| 422 | `validation_failed` | Field validation failure, including `immutable_field` |

An archived project rejects edits with `403 resource_archived` rather than accepting them silently. `../03_DATABASE/projects.md` §5 states that archived projects cannot accept new websites until restored, and extending that to edits keeps archival a meaningful state rather than a display flag.

---

# 9. Project Summary

## 9.1 Purpose

The summary is the dashboard payload for one project. It answers "how secure is this client's portfolio?" in a single request, serving the dashboard usage described in `../03_DATABASE/projects.md` §13.

## 9.2 Request

```http
GET /api/v1/projects/{project_id}/summary
Authorization: Bearer <access_token>
```

## 9.3 Response

```json
200 OK
Cache-Control: private, max-age=60

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "project_name": "Client A",

  "websites": {
    "total": 3,
    "active": 3,
    "archived": 0,
    "pending_verification": 0,
    "never_scanned": 0
  },

  "security": {
    "average_security_score": 78,
    "lowest_security_score": 64,
    "highest_security_score": 91,
    "average_grade": "C",
    "risk_level": "medium"
  },

  "findings": {
    "open_total": 27,
    "critical": 1,
    "high": 5,
    "medium": 12,
    "low": 9,
    "info": 0,
    "resolved_last_30_days": 8,
    "false_positive": 2
  },

  "activity": {
    "total_scans": 46,
    "last_scan_at": "2026-07-31T11:42:38Z",
    "last_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "scans_last_30_days": 12,
    "running_scans": 0
  },

  "trend": {
    "score_change_30_days": 4,
    "direction": "improving",
    "new_findings_30_days": 6,
    "resolved_findings_30_days": 8
  },

  "computed_at": "2026-07-31T11:52:00Z"
}
```

## 9.4 Data Sources

Every value derives from the latest completed Scan Session of each website in the project, using the denormalized overview columns maintained per `../03_DATABASE/websites.md` §18. No aggregate scans full scan history.

| Group | Source |
|-------|--------|
| `websites` | Indexed counts on `websites.status` and `verification_status` |
| `security` | Aggregate over `websites.latest_security_score` |
| `findings` | Aggregate over per-website severity counts |
| `activity` | Aggregate over `websites.latest_scan_date` plus an indexed scan count |
| `trend` | Comparison against a 30-day-old snapshot |

## 9.5 Design Notes

**`average_security_score` is unweighted.** Each website contributes equally. Weighting by traffic or importance would require data InspectWP does not have, and an invented weighting would misrepresent risk. Users who need per-website detail read the websites collection.

**Websites never scanned are excluded from score aggregates** and reported separately as `never_scanned`. Including them as zero would show a portfolio as critically insecure when it is merely incompletely onboarded — a false alarm that erodes trust in the score, which `../00_OVERVIEW/00_PROJECT_VISION.md` §4 explicitly warns against.

**`computed_at` is returned** so a client can display data freshness, and because the response is cached for 60 seconds.

**Findings counts are open findings only,** using the `is_open` definition in `FILTERING_AND_SORTING.md` §5.4.2. Counting resolved findings in a current-risk figure would overstate risk.

## 9.6 Empty Project

```json
200 OK

{
  "project_id": "1b3c5d7e-9f0a-4b1c-8d2e-3f4a5b6c7d8e",
  "project_name": "Client B",
  "websites": {
    "total": 0, "active": 0, "archived": 0,
    "pending_verification": 0, "never_scanned": 0
  },
  "security": {
    "average_security_score": null,
    "lowest_security_score": null,
    "highest_security_score": null,
    "average_grade": null,
    "risk_level": null
  },
  "findings": {
    "open_total": 0, "critical": 0, "high": 0,
    "medium": 0, "low": 0, "info": 0,
    "resolved_last_30_days": 0, "false_positive": 0
  },
  "activity": {
    "total_scans": 0, "last_scan_at": null, "last_scan_id": null,
    "scans_last_30_days": 0, "running_scans": 0
  },
  "trend": {
    "score_change_30_days": null,
    "direction": "unknown",
    "new_findings_30_days": 0,
    "resolved_findings_30_days": 0
  },
  "computed_at": "2026-07-31T11:52:00Z"
}
```

Scores are `null`, not `0`. A project with no data has no score, and `0` would render as a catastrophic security posture.

---

# 10. Project Statistics

## 10.1 Purpose

Statistics provide the breakdowns a summary cannot: distribution across severities and categories, per-website comparison, and a score timeline. This is the analytical view behind a project dashboard.

## 10.2 Request

```http
GET /api/v1/projects/{project_id}/statistics?period=90d
Authorization: Bearer <access_token>
```

| Parameter | Type | Default | Allowed |
|-----------|------|---------|---------|
| `period` | enum | `30d` | `7d`, `30d`, `90d`, `12m`, `all` |

## 10.3 Response

```json
200 OK
Cache-Control: private, max-age=300

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "period": "90d",
  "period_start": "2026-05-02T00:00:00Z",
  "period_end": "2026-07-31T11:52:00Z",

  "severity_distribution": {
    "critical": 1,
    "high": 5,
    "medium": 12,
    "low": 9,
    "info": 0
  },

  "category_distribution": [
    { "category": "http_security_headers", "open_findings": 9, "websites_affected": 3 },
    { "category": "wordpress",             "open_findings": 7, "websites_affected": 2 },
    { "category": "cookies",               "open_findings": 5, "websites_affected": 3 },
    { "category": "ssl_tls",               "open_findings": 3, "websites_affected": 1 },
    { "category": "information_disclosure","open_findings": 2, "websites_affected": 2 },
    { "category": "files_and_directories", "open_findings": 1, "websites_affected": 1 }
  ],

  "top_rules": [
    { "rule_id": "HDR-002", "knowledge_base_id": "KB-HDR-002", "occurrences": 3, "severity": "high" },
    { "rule_id": "COK-003", "knowledge_base_id": "KB-COK-003", "occurrences": 3, "severity": "medium" },
    { "rule_id": "WP-003",  "knowledge_base_id": "KB-WP-003",  "occurrences": 2, "severity": "medium" }
  ],

  "website_comparison": [
    {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "website_name": "Client A - Marketing Site",
      "normalized_domain": "example.com",
      "security_score": 82,
      "grade": "B",
      "open_findings": 14,
      "critical": 1,
      "last_scan_at": "2026-07-31T11:42:38Z"
    },
    {
      "website_id": "4a8d3b02-6c7e-4f9a-b2c3-d4e5f6a7b8c9",
      "website_name": "Client A - Store",
      "normalized_domain": "store.example.com",
      "security_score": 64,
      "grade": "D",
      "open_findings": 9,
      "critical": 0,
      "last_scan_at": "2026-07-30T18:11:02Z"
    }
  ],

  "score_timeline": [
    { "date": "2026-05-04", "average_score": 71, "scan_count": 3 },
    { "date": "2026-05-11", "average_score": 73, "scan_count": 3 },
    { "date": "2026-07-27", "average_score": 76, "scan_count": 3 },
    { "date": "2026-07-31", "average_score": 78, "scan_count": 3 }
  ],

  "remediation": {
    "resolved_in_period": 14,
    "reappeared_in_period": 2,
    "median_time_to_resolve_days": 6.5,
    "false_positive_rate": 0.04
  },

  "computed_at": "2026-07-31T11:52:00Z"
}
```

## 10.4 Design Notes

**`website_comparison` is capped at 50 entries,** ordered by ascending security score so the weakest sites appear first. Projects with more websites include `website_comparison_truncated: true`; the full list is available through the paginated websites collection.

**`score_timeline` granularity adapts to the period:** daily for `7d`, weekly for `30d` and `90d`, monthly for `12m` and `all`. This bounds the array to roughly 12–30 points regardless of period, which is what a chart can actually render.

**`false_positive_rate`** is findings marked false positive divided by total findings in the period. It is surfaced because minimizing false positives is a stated product commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §4 and a tracked success metric in `../00_OVERVIEW/01_PRD.md` §18. A user seeing a high rate should be able to see it.

**`median_time_to_resolve_days`** uses the median rather than the mean, because a single finding left open for a year would make a mean meaningless.

This endpoint is materially more expensive than the summary and carries a 300-second cache with a stricter rate limit (§13). It is designed for a dashboard load, not for polling.

---

# 11. Websites in a Project

## 11.1 Request

```http
GET /api/v1/projects/{project_id}/websites?status=active&sort=latest_security_score&limit=25
Authorization: Bearer <access_token>
```

## 11.2 Behaviour

Returns the paginated websites collection scoped to this project, using the representation, filters, and sorts defined in `websites.md`. It is equivalent to `GET /websites?project_id={project_id}` and exists because the nested form reads more naturally from a project view.

Both forms are supported per the nesting policy in `API_GUIDELINES.md` §4.2, and both apply identical ownership resolution.

## 11.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown project, or not owned by the caller |
| 422 | `unsupported_filter` | Filter not supported on websites |

---

# 12. Archive, Restore, Delete

`../03_DATABASE/projects.md` §10 defines a three-stage lifecycle. The API exposes each stage as a distinct operation, so a client can never conflate "hide this" with "remove this".

```
     Active
       │
       │  POST /archive
       ▼
   Archived  ──── POST /restore ────►  Active
       │
       │  DELETE
       ▼
  Soft Deleted
       │
       │  administrator action only
       ▼
  Permanently Removed
```

## 12.1 Archive

```http
POST /api/v1/projects/{project_id}/archive
Authorization: Bearer <access_token>

{
  "archive_websites": true
}
```

| Field | Default | Effect |
|-------|---------|--------|
| `archive_websites` | `true` | Also archive the websites in this project |

```json
200 OK

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "project_name": "Client A",
  "slug": "client-a",
  "description": "Marketing and e-commerce properties for Client A",
  "status": "archived",
  "website_count": 0,
  "created_at": "2026-07-14T09:20:00Z",
  "updated_at": "2026-07-31T11:55:41Z",
  "archived_at": "2026-07-31T11:55:41Z"
}
```

Archiving:

- Sets `status` to `archived` and stamps `archived_at`
- Archives the project's websites when `archive_websites` is `true`
- Cancels queued scans for those websites; running scans complete
- Blocks new website creation in the project
- Blocks new scans on the project's websites
- Preserves every Scan Session, Finding Instance, and Report
- Excludes the project from plan limit counts

`website_count` becomes `0` because it counts non-archived websites. The websites are still present and reachable with `status=archived`.

## 12.2 Restore

```http
POST /api/v1/projects/{project_id}/restore
Authorization: Bearer <access_token>

{
  "restore_websites": true
}
```

Restores `status` to `active` and clears `archived_at`. When `restore_websites` is `true`, websites archived by the project archival are restored; websites archived individually beforehand remain archived, so restoration does not resurrect something the user removed deliberately.

Restoration re-counts the project against plan limits and fails with `403 plan_limit_exceeded` if the user is already at their limit.

## 12.3 Delete

```http
DELETE /api/v1/projects/{project_id}
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "confirmation": "client-a"
}
```

`confirmation` must equal the project's `slug`. Requiring the user to type an identifier makes accidental deletion of the wrong project substantially harder — a plain confirmation dialogue does not.

```http
204 No Content
```

Deletion is a soft delete, per `../03_DATABASE/DATABASE_SCHEMA.md` §12, which permits soft deletion for projects and forbids it for scan sessions, findings, and reports.

```
DELETE /projects/{project_id}
        │
        ▼
projects.deleted_at set
        │
        ▼
Websites archived
        │
        ▼
Scan Sessions      PRESERVED
Finding Instances  PRESERVED
Reports            PRESERVED
        │
        ▼
Project no longer appears in any collection
```

A soft-deleted project returns `404 resource_not_found` on every subsequent request, including by its former owner. It is gone from the user's perspective while the immutable security history it contained remains intact, exactly as `../03_DATABASE/relationships.md` §15 requires.

## 12.4 Why Deletion Preserves Scans

`../03_DATABASE/projects.md` §5 states that deleting a project must not immediately delete historical scan data.

The reason is that `ADR-010` makes completed scans immutable, and immutability that any delete request can override is not immutability. It also protects the user: a project deleted in error can be recovered by an administrator with its history intact, whereas a cascading hard delete would be unrecoverable.

Permanent removal is an administrator operation with an audit record and a documented retention decision, not a self-service endpoint.

## 12.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown project, or not owned by the caller |
| 409 | `invalid_state_transition` | Archiving an archived project, or restoring an active one |
| 403 | `plan_limit_exceeded` | Restoration would exceed the project limit |
| 422 | `validation_failed` | `confirmation` does not match the slug |

There is no `project_not_empty` failure on delete. A project containing websites can be deleted, because deletion archives rather than destroys. The error code is registered in `ERROR_HANDLING.md` §8.5 for a Phase 2 hard-delete flow that will require an empty project.

---

# 13. Authorization and Rate Limits

## 13.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /projects` | — | own | own | own |
| `POST /projects` | — | ✔ (limit) | ✔ (limit) | ✔ |
| `GET /projects/{id}` | — | own | own | own |
| `PATCH` / `PUT /projects/{id}` | — | own | own | own |
| `DELETE /projects/{id}` | — | own | own | own |
| `POST /projects/{id}/archive` | — | own | own | own |
| `POST /projects/{id}/restore` | — | own | own | own |
| `GET /projects/{id}/websites` | — | own | own | own |
| `GET /projects/{id}/summary` | — | own | own | own |
| `GET /projects/{id}/statistics` | — | own | own | own |

Ownership resolves as `projects.user_id = current_user`. Per `../03_DATABASE/projects.md` §8, ownership cannot be shared in Phase 1, and only the owner may edit, archive, delete, or manage websites. Administrators have no access to another user's projects, consistent with `users.md` §10.

## 13.2 Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /projects` | `read` | 300/min |
| `POST /projects` | `write` | 60/min |
| `GET /projects/{id}` | `read` | 300/min |
| `PATCH` / `PUT` / `DELETE` | `write` | 60/min |
| `POST /archive` / `POST /restore` | `write` | 60/min |
| `GET /projects/{id}/websites` | `read` | 300/min |
| `GET /projects/{id}/summary` | `read` | 300/min |
| `GET /projects/{id}/statistics` | `read` | 60/min |

`/statistics` carries a reduced limit because it performs the heaviest aggregation in this document. Its 300-second cache means a dashboard reload rarely reaches the database.

---

# 14. Audit Events

Per `../03_DATABASE/projects.md` §14, each event records user ID, project ID, timestamp, action, and changed fields.

| Event | Trigger |
|-------|---------|
| `project.created` | `POST /projects` |
| `project.updated` | `PATCH` or `PUT` |
| `project.archived` | `POST /archive` |
| `project.restored` | `POST /restore` |
| `project.deleted` | `DELETE` |
| `project.website_added` | A website is created in this project |
| `project.website_removed` | A website is archived or moved out |

`project.archived` and `project.deleted` additionally record the number of websites affected and whether scan history was preserved — which it always is. That record is what allows a recovery request to be answered with certainty.

---

# 15. Future Extensions

Aligned with `../03_DATABASE/projects.md` §15.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Team-shared projects | New `members` sub-collection; `user_id` becomes `owner_id` with a membership table |
| Project invitations | New `/projects/{id}/invitations` |
| Project roles | New `role` on membership records |
| White-label branding | New `branding` object |
| Project-level scan schedules | New `/projects/{id}/schedules` |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Organizations | New `organization_id` field |
| Departments | New `department_id` field |
| Client portals | New read-only external access tokens |
| Multi-tenant access control | Ownership resolution gains an organization stage |

The ownership model absorbs each of these without redesign because ownership is resolved by query rather than embedded in identifiers or tokens. Adding a membership stage to the resolution chain does not change any path, field, or representation in this document.

---

# 16. Testing Requirements

| Test | Assertion |
|------|-----------|
| Name uniqueness per user | Duplicate returns `project_name_taken` |
| Cross-user name reuse | Two users may hold the same project name |
| Slug generation | Diacritics, punctuation, and case are normalized correctly |
| Slug collision | A second `Client A` yields `client-a-2` |
| Reserved slug | A project named "Settings" does not receive slug `settings` |
| Slug immutability | Setting `slug` returns `immutable_field` |
| Empty project creation | Succeeds with `website_count: 0` |
| Archived project rejects edits | `PATCH` returns `resource_archived` |
| Archived project rejects websites | Website creation returns `project_archived` |
| Archive cascade | Websites are archived; scans, findings, and reports persist |
| Restore selectivity | Individually archived websites remain archived |
| Restore against a full plan | Returns `plan_limit_exceeded` |
| Delete confirmation | A wrong slug returns `validation_failed` |
| Delete preserves history | Scan Sessions and Findings remain queryable internally |
| Deleted project invisible | Every subsequent request returns `404` |
| Archived excluded from limits | A user at their limit can create after archiving |
| Empty summary | Scores are `null`, not `0` |
| Never-scanned exclusion | Unscanned websites do not depress the average score |
| Summary matches detail | Summary severity counts equal the filtered findings count |
| Statistics truncation | Over 50 websites sets `website_comparison_truncated` |
| Timeline granularity | Each period produces the documented bucket size |
| Ownership isolation | Another user's project returns `404`, not `403` |

The "summary matches detail" test is the one that protects user trust. If `/summary` reports 27 open findings and `GET /findings?project_id=...&is_open=true` returns a different count, the dashboard is lying — and in a security product a lying dashboard is worse than no dashboard.

---

# 17. Summary

The Projects API exposes the organizational layer between a User and their Websites. A Project groups websites for navigation, dashboards, and reporting, and it is the ownership boundary through which every downstream authorization check passes.

The default representation is deliberately thin, carrying only `website_count`. `../03_DATABASE/projects.md` §17 warns against storing derived values, and computing four aggregates per project would make listing twenty projects an eighty-query operation. Expensive metrics are served by dedicated `/summary` and `/statistics` endpoints with their own caching and rate limits, so a list stays inside its latency budget and a client fetches summaries only for what is visible.

Slugs are generated server-side, checked against reserved path segments, and immutable after creation — stability is worth more than cosmetic agreement with a renamed project, because slugs appear in URLs that people bookmark and share.

The lifecycle exposes archive, restore, and delete as three distinct operations so a client can never conflate hiding a project with removing it. All three preserve every Scan Session, Finding Instance, and Report. That is not a convenience: `ADR-010` makes completed scans immutable, and immutability that a delete request can override is not immutability. Deletion requires the user to type the project slug, because a plain confirmation dialogue is not enough friction for an operation that removes a client's entire portfolio from view.

---

# 18. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `users.md`
- `websites.md`
- `scans.md`
- `findings.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/projects.md`
- `../03_DATABASE/websites.md`
- `../03_DATABASE/relationships.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 19. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Projects API specification |
