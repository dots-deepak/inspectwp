# InspectWP - API Guidelines

**Project:** InspectWP  
**Document:** API Design Guidelines  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the conventions that every InspectWP endpoint must follow.

It exists so that resource documents such as `scans.md` and `findings.md` can specify *what* an endpoint does without restating *how* requests are shaped, how responses are enveloped, which status codes apply, or how headers behave. Those answers live here, once.

The guidelines are binding. An endpoint that deviates from them is not "a different style" — it is a defect, because it forces every client to special-case it. Consistency is the primary value this document protects, as required by `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §19.

---

# 2. Scope

These guidelines apply to:

- All endpoints under `/api/v1`
- The future Public API (Phase 2), which is the same surface with API-key authentication
- Internal endpoints consumed by Celery workers and administrative tooling

They do not apply to:

- Webhook payloads delivered *outbound* by InspectWP — see `WEBHOOKS.md`
- The health and readiness probes under `/api/v1/system`, which intentionally return minimal, unenveloped payloads for load balancer consumption

---

# 3. Protocol Baseline

| Property | Value | Rationale |
|----------|-------|-----------|
| Transport | HTTPS only | Plaintext transport would leak Bearer tokens and scan results |
| HTTP version | HTTP/1.1 minimum, HTTP/2 preferred | Nginx terminates TLS and negotiates the version |
| Content type | `application/json; charset=utf-8` | Single representation keeps clients and schemas simple |
| Character encoding | UTF-8 | Website names, project names, and evidence may contain non-ASCII text |
| Compression | `gzip`, `br` when the client advertises support | Findings collections and Scan Artifacts are highly compressible |
| Date and time | RFC 3339, UTC, `Z` suffix | Matches the timestamp rules in `../03_DATABASE/DATABASE_SCHEMA.md` §10 |
| Identifiers | UUID version 4, lowercase, hyphenated | Required by `ADR-005` |

Plaintext HTTP requests are answered with `301 Moved Permanently` to the HTTPS equivalent at the reverse proxy. The application itself never serves API traffic over HTTP.

Binary responses are the single documented exception to the JSON rule: `GET /reports/{report_id}/download` streams `application/pdf`, `text/html`, or `application/json` depending on the report format. That endpoint is specified in `reports.md` §9.

---

# 4. Base URL and Path Structure

## 4.1 Base URL

```
Production      https://api.inspectwp.com/api/v1
Staging         https://api.staging.inspectwp.com/api/v1
Development     http://localhost:8000/api/v1
```

The `/api` prefix separates API traffic from any future non-API routes served by the same host. The `/v1` segment is the major version and is mandatory — there is no unversioned alias. `VERSIONING.md` explains why.

## 4.2 Path Grammar

```
/api/v1/{collection}
/api/v1/{collection}/{resource_id}
/api/v1/{collection}/{resource_id}/{sub-collection}
/api/v1/{collection}/{resource_id}/{action}
```

Rules:

| Rule | Correct | Incorrect |
|------|---------|-----------|
| Collections are plural nouns | `/projects` | `/project` |
| Path segments use kebab-case | `/knowledge-base`, `/security-checks` | `/knowledge_base`, `/knowledgeBase` |
| Identifiers are UUIDs in a path parameter | `/websites/{website_id}` | `/websites?id=...` |
| No verbs in collection names | `/scans` | `/run-scan`, `/getScans` |
| No file extensions | `/reports/{report_id}` | `/reports/{report_id}.json` |
| Maximum nesting depth is two collections | `/websites/{id}/scans` | `/projects/{id}/websites/{id}/scans/{id}/findings` |

The nesting limit matters. Deeply nested paths encode ownership into URLs, which then breaks when ownership rules change. InspectWP nests one level only where the parent meaningfully scopes the child (`/websites/{id}/scans`), and otherwise exposes flat collections with filters (`/findings?website_id=...`). Both forms are documented per resource.

## 4.3 Singleton Resources

`/profile` is a singleton: it always resolves to the authenticated user's profile and takes no identifier. Singletons are used only where exactly one instance can exist per principal, which per `../03_DATABASE/profiles.md` §3 is true of the Profile entity.

---

# 5. HTTP Methods

| Method | Semantics | Idempotent | Request Body | Success Status |
|--------|-----------|------------|--------------|----------------|
| `GET` | Retrieve a resource or collection | Yes | No | `200 OK` |
| `POST` | Create a resource, or invoke a state transition | No | Yes | `201 Created`, `202 Accepted`, or `200 OK` |
| `PATCH` | Partially update a resource | No | Yes | `200 OK` |
| `PUT` | Fully replace a resource | Yes | Yes | `200 OK` |
| `DELETE` | Delete or soft-delete a resource | Yes | No | `204 No Content` |
| `HEAD` | Metadata only, no body | Yes | No | `200 OK` |
| `OPTIONS` | CORS preflight | Yes | No | `204 No Content` |

## 5.1 PATCH versus PUT

`PATCH` is the canonical update method for InspectWP. Clients send only the fields they intend to change, and omitted fields are left untouched. This suits the platform because most resources — a Project, a Website, a Profile — have many independently editable attributes and multiple UI surfaces editing them.

`PUT` is also supported on `/projects/{project_id}` and `/websites/{website_id}`, as specified in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §19. `PUT` performs full replacement: any omitted optional field is reset to its default. Clients that cannot compute a complete representation must use `PATCH`.

Explicitly sending `null` differs from omitting a field:

```json
PATCH /api/v1/projects/{project_id}

{
  "description": null
}
```

clears the description. Omitting `description` leaves it unchanged. This distinction is honoured by every `PATCH` endpoint.

## 5.2 POST for State Transitions

Some operations are neither creations nor updates: cancelling a scan, archiving a project, marking a finding as a false positive. Modelling these as `PATCH` on a status field would permit illegal transitions and hide business rules inside a generic writer.

InspectWP therefore exposes explicit transition endpoints:

```
POST /api/v1/scans/{scan_id}/cancel
POST /api/v1/projects/{project_id}/archive
POST /api/v1/findings/{finding_id}/false-positive
```

Each transition endpoint validates the current state, applies exactly one documented transition from the lifecycle diagrams in `../01_ARCHITECTURE/DATA_MODEL.md` §16, and returns the updated resource. An illegal transition returns `409 Conflict` with the error code `invalid_state_transition`.

## 5.3 Methods That Do Not Exist

There is no `PATCH /scans/{scan_id}` and no `PATCH /findings/{finding_id}` that alters detection results. Completed Scan Sessions, Finding Instance evidence, severity snapshots, and Reports are immutable under `ADR-010`. The absence of these routes is a design feature and must not be "fixed".

---

# 6. Request Format

## 6.1 Request Headers

| Header | Requirement | Purpose |
|--------|-------------|---------|
| `Authorization` | Required except on public endpoints | `Bearer <access_token>` — see `AUTHENTICATION.md` |
| `Content-Type` | Required on `POST`, `PATCH`, `PUT` | Must be `application/json` |
| `Accept` | Optional | Defaults to `application/json` |
| `X-Request-ID` | Optional | Client-supplied correlation identifier; echoed in the response |
| `Idempotency-Key` | Optional, recommended on `POST` | See §9 |
| `Accept-Encoding` | Optional | Enables `gzip` or `br` response compression |
| `User-Agent` | Recommended | Aids support and abuse investigation |

An unsupported `Content-Type` on a body-bearing request returns `415 Unsupported Media Type`.

## 6.2 Request Body

Bodies are JSON objects. Field names use `snake_case`, matching the column convention in `../03_DATABASE/DATABASE_SCHEMA.md` §8 and the Python naming standard in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §13. A single naming convention across database, backend, and API removes an entire class of mapping bugs.

```json
POST /api/v1/websites
Content-Type: application/json
Authorization: Bearer <access_token>

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "website_name": "Client A - Marketing Site",
  "primary_url": "https://example.com",
  "default_scan_type": "full_scan"
}
```

Rules:

- Unknown fields are rejected with `422 Unprocessable Entity` and the error code `validation_failed`. Silently ignoring unknown fields hides client typos until they cause data loss.
- Empty request bodies on `POST` transition endpoints are permitted; send `{}` or omit the body entirely.
- Maximum request body size is 256 KB. Only administrative Knowledge Base authoring endpoints approach this limit.

## 6.3 Query Parameters

Query parameters are `snake_case` and used for three purposes only:

| Purpose | Parameters | Specification |
|---------|-----------|---------------|
| Pagination | `limit`, `cursor`, `include_total` | `PAGINATION.md` |
| Filtering, sorting, search | `sort`, `q`, resource-specific filters | `FILTERING_AND_SORTING.md` |
| Representation control | `expand`, `fields` | §8.4 |

Query parameters are never used to authenticate a request. Tokens in URLs end up in access logs, browser history, and referrer headers.

An unrecognized query parameter returns `422 Unprocessable Entity`. As with request bodies, strictness surfaces client mistakes early.

---

# 7. Response Format

## 7.1 Single Resource

A single resource is returned as a bare JSON object. There is no wrapper, because a wrapper adds a level of indirection without adding information.

```json
200 OK
Content-Type: application/json
X-Request-ID: 9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "project_name": "Client A",
  "slug": "client-a",
  "description": "Marketing and e-commerce properties",
  "status": "active",
  "website_count": 3,
  "created_at": "2026-07-14T09:12:44Z",
  "updated_at": "2026-07-28T16:03:10Z"
}
```

## 7.2 Collection

A collection is returned as an object with a `data` array and a `pagination` object. The envelope exists because a collection genuinely carries information beyond its items — where the page ends and how to continue.

```json
200 OK

{
  "data": [
    { "finding_id": "...", "severity": "critical", "...": "..." },
    { "finding_id": "...", "severity": "high", "...": "..." }
  ],
  "pagination": {
    "limit": 50,
    "has_more": true,
    "next_cursor": "eyJkIjoiMjAyNi0wNy0zMFQxMTo0MjowMFoiLCJpIjoiM2Y..."
  }
}
```

Returning a bare JSON array is prohibited. Arrays cannot be extended with metadata without a breaking change, and top-level arrays have historically been an XSS vector in browser clients.

## 7.3 Error

Errors return a single top-level `error` object. The complete model, category taxonomy, and code registry are specified in `ERROR_HANDLING.md`.

```json
409 Conflict

{
  "error": {
    "code": "scan_already_running",
    "message": "A scan is already running for this website.",
    "category": "business",
    "details": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "running_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/scan_already_running"
  }
}
```

## 7.4 Asynchronous Acceptance

Operations executed by Celery workers — scan execution and report generation — return `202 Accepted` with the created resource in its initial state. The client then polls the resource, as described in §12.

```json
202 Accepted
Location: /api/v1/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e

{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_type": "full_scan",
  "scan_status": "queued",
  "queued_at": "2026-07-31T11:42:07Z",
  "started_at": null,
  "completed_at": null,
  "security_score": null
}
```

## 7.5 Response Headers

| Header | Present On | Meaning |
|--------|-----------|---------|
| `X-Request-ID` | Every response | Correlation identifier, echoed from the request or generated |
| `X-RateLimit-Limit` | Rate-limited endpoints | Bucket ceiling — see `RATE_LIMITING.md` |
| `X-RateLimit-Remaining` | Rate-limited endpoints | Requests left in the current window |
| `X-RateLimit-Reset` | Rate-limited endpoints | Unix epoch seconds when the window resets |
| `Retry-After` | `429`, `503` | Seconds to wait before retrying |
| `Location` | `201`, `202` | Canonical path of the created or accepted resource |
| `ETag` | Cacheable `GET` responses | Entity version for conditional requests — see §11 |
| `Cache-Control` | Every response | `no-store` by default; relaxed on Knowledge Base reads |
| `Deprecation` / `Sunset` | Deprecated endpoints | Lifecycle signalling — see `VERSIONING.md` §6 |

---

# 8. Field Conventions

## 8.1 Naming

| Element | Convention | Example |
|---------|-----------|---------|
| Field names | `snake_case` | `security_score`, `detected_at` |
| Identifier fields | `{entity}_id` | `scan_id`, `website_id`, `knowledge_base_id` |
| Timestamp fields | `{verb}_at` | `created_at`, `completed_at`, `verified_at` |
| Boolean fields | `is_`, `has_`, or `{adjective}_enabled` | `is_verified`, `has_more`, `auto_scan_enabled` |
| Count fields | `{noun}_count` | `finding_count`, `critical_count` |
| Duration fields | `{noun}_seconds` or `{noun}_ms` | `duration_seconds`, `generation_duration_ms` |
| Enumerations | lowercase `snake_case` strings | `critical`, `full_scan`, `pending_verification` |

Identifier fields never appear as a bare `id`. A payload containing `"id"` is ambiguous the moment it is embedded in another payload; `"scan_id"` is not.

## 8.2 Nullability

A field that is absent and a field that is `null` mean different things and are used deliberately:

| Form | Meaning |
|------|---------|
| Field present with a value | The value is known |
| Field present with `null` | The field is applicable but has no value yet, or was explicitly cleared |
| Field absent | The field was not requested (see `fields` in §8.4) or does not apply to this variant |

Response schemas always include every applicable field, using `null` where a value does not yet exist. A queued Scan Session therefore returns `"security_score": null` rather than omitting the key, so clients can rely on a stable shape.

## 8.3 Enumerations

Enumerated values are lowercase `snake_case` strings that mirror the PostgreSQL ENUM values defined in `../03_DATABASE/DATABASE_SCHEMA.md` §14. Integers are never used for enumerations, because integer codes are unreadable in logs and impossible to extend safely.

Canonical Phase 1 enumerations:

```
severity              critical · high · medium · low · info

confidence            high · medium · low

scan_type             full_scan · verification_scan

scan_status           pending · queued · running · completed
                      failed · cancelled · timed_out

finding_status        detected · acknowledged · in_progress
                      verification · resolved · closed · false_positive

website_status        pending_verification · verified · active · archived

project_status        active · archived

report_type           technical · executive · verification

report_format         html · pdf · json

report_status         generating · completed · failed · archived

check_status          draft · testing · production · deprecated · disabled

kb_status             draft · review · published · deprecated · archived

user_status           pending_verification · active · suspended · archived
```

Two mappings are worth stating explicitly, since the source documents use different casing:

- `../03_DATABASE/scan_sessions.md` §5 names the scan-type constants `FULL_SCAN` and `VERIFICATION_SCAN`. The API serializes them as `full_scan` and `verification_scan`, following the lowercase enum convention above. They are the same two scan types from `ADR-012`; only the wire representation is lowercased.
- `../00_OVERVIEW/01_PRD.md` §9 lists a `Passed` risk level. A passed check produces no Finding Instance, so `passed` is not a member of the `severity` enum. Passed-check counts are reported as the `rules_passed` statistic on a Scan Session.

Clients must treat enumerations as open sets. New members may be added within a major version (`VERSIONING.md` §4), so a client that crashes on an unrecognized value is non-conforming. Frontend code should render unknown values as a neutral fallback.

## 8.4 Representation Control

Two optional query parameters let clients shape responses without proliferating endpoints.

**`expand`** — inlines a related resource that would otherwise be a reference. Comma-separated, at most three values, at most one level deep.

```
GET /api/v1/findings/{finding_id}?expand=knowledge_base,security_check
```

Expansion is opt-in because the alternative — always embedding Knowledge Base prose in findings — would make every findings page significantly larger and would violate the separation established in `ADR-009`.

**`fields`** — restricts a response to the listed fields. Useful for dashboard widgets that need two columns from a large resource.

```
GET /api/v1/scans?fields=scan_id,scan_status,security_score,completed_at
```

Identifier fields are always returned regardless of `fields`, so a response can never be un-correlatable.

Supported `expand` values are enumerated per resource in the resource documents. Requesting an unsupported value returns `422 Unprocessable Entity`.

---

# 9. Idempotency

Network retries must never create duplicate Scan Sessions or duplicate Reports. Both consume real resources: a scan performs outbound HTTP requests against a customer website, and a report occupies worker time and storage.

Clients therefore send an `Idempotency-Key` on `POST` requests that create resources:

```
POST /api/v1/scans
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c
```

Server behaviour:

```
Request arrives with Idempotency-Key
            │
            ▼
Key found in Redis for this user?
            │
    ┌───────┴────────┐
    │                │
   Yes              No
    │                │
    ▼                ▼
Same request     Execute normally
fingerprint?     Store key → response
    │                │
┌───┴────┐           ▼
│        │       Return 201 / 202
Yes     No
│        │
▼        ▼
Replay  422
stored  idempotency_key_reuse
response
```

| Property | Value |
|----------|-------|
| Key format | Client-generated UUID v4 or opaque string, 16–128 characters |
| Scope | Per user, per endpoint |
| Retention | 24 hours in Redis |
| Replay response | The original status code and body, plus `Idempotency-Replayed: true` |
| Conflicting reuse | `422 Unprocessable Entity`, code `idempotency_key_reuse` |

`GET`, `PUT`, and `DELETE` are idempotent by definition and ignore the header. `PATCH` requests accept it but do not require it, since a repeated partial update converges to the same state.

---

# 10. Concurrency Control

Mutable resources — Projects, Websites, Profiles — are protected against lost updates using optimistic concurrency. Immutable resources need no protection.

Every mutable resource response includes an `ETag` derived from the resource's `updated_at` timestamp and a content hash:

```
200 OK
ETag: "W/\"a7f3c9e1\""
```

A client that intends to update based on what it read sends the value back:

```
PATCH /api/v1/projects/{project_id}
If-Match: "W/\"a7f3c9e1\""
```

| Condition | Response |
|-----------|----------|
| `ETag` matches | Update proceeds |
| `ETag` does not match | `412 Precondition Failed`, code `precondition_failed` |
| `If-Match` omitted | Update proceeds — last write wins |

`If-Match` is optional in Phase 1 because the frontend is a single-user editing surface. It becomes strongly recommended in Phase 2 when Team Workspaces (`../00_OVERVIEW/02_ROADMAP.md`, Phase 2) allow two people to edit the same Project concurrently. Documenting it now means clients can adopt it without an API change.

---

# 11. Caching

Security data is sensitive and changes frequently. The default posture is therefore conservative:

```
Cache-Control: no-store
```

Three categories of response relax this, because their content is either static or safely revalidatable:

| Category | Directive | Rationale |
|----------|-----------|-----------|
| Knowledge Base articles and Security Check definitions | `public, max-age=3600, stale-while-revalidate=86400` | Versioned, non-tenant-specific, and change rarely (`../03_DATABASE/knowledge_base.md` §15) |
| Completed Scan Sessions, Finding Instances, Reports | `private, max-age=300, must-revalidate` | Immutable under `ADR-010`, so a cached copy can never be stale-but-wrong |
| Running or queued Scan Sessions | `no-store` | The whole point of the request is to observe change |

Conditional `GET` is supported on all cacheable responses:

```
GET /api/v1/knowledge-base/KB-HDR-001
If-None-Match: "W/\"kb-1.2.0\""

304 Not Modified
```

Tenant-scoped responses always carry `private`, never `public`, so shared caches and CDNs cannot retain one customer's findings.

---

# 12. Asynchronous Operations

Two operations exceed the interactive response budget of 300 ms defined in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 and are executed by Celery workers per `ADR-016`: scan execution and report generation.

Both follow one pattern:

```
Client                          API                     Redis / Celery
  │                              │                            │
  │  POST /scans                 │                            │
  ├─────────────────────────────►│                            │
  │                              │  create Scan Session       │
  │                              │  status = queued           │
  │                              ├───────────────────────────►│
  │  202 Accepted                │                            │
  │  Location: /scans/{scan_id}  │                            │
  │◄─────────────────────────────┤                            │
  │                              │                            │
  │  GET /scans/{id}/status      │                            │
  ├─────────────────────────────►│                            │
  │  200 · running · 40%         │                            │
  │◄─────────────────────────────┤                            │
  │                              │                            │
  │  GET /scans/{id}/status      │                            │
  ├─────────────────────────────►│                            │
  │  200 · completed · 100%      │                            │
  │◄─────────────────────────────┤                            │
  │                              │                            │
  │  GET /scans/{id}             │                            │
  ├─────────────────────────────►│                            │
  │  200 · full result           │                            │
  │◄─────────────────────────────┤                            │
```

Rules for asynchronous operations:

- The creating request returns `202 Accepted` with a `Location` header and the resource in its initial state.
- A lightweight status sub-resource exists (`/scans/{scan_id}/status`) so progress polling does not transfer the full result payload on every tick.
- Recommended polling interval is 2 seconds, and the status endpoint has its own generous rate limit bucket (`RATE_LIMITING.md` §5).
- Terminal states are `completed`, `failed`, `cancelled`, and `timed_out`. A client that observes a terminal state stops polling.
- Failure is reported on the resource itself, not as an HTTP error. `GET /scans/{scan_id}` for a failed scan returns `200 OK` with `"scan_status": "failed"` and a populated `failure` object. The request to read the scan succeeded; the scan did not.

Phase 2 replaces polling with webhook delivery (`WEBHOOKS.md`) for server-side consumers. Polling remains supported indefinitely for browser clients.

---

# 13. HTTP Status Codes

The API uses a deliberately small set of status codes. Every code carries one meaning.

## 13.1 Success

| Code | Used When |
|------|-----------|
| `200 OK` | Successful `GET`, `PATCH`, `PUT`, or a `POST` transition that completed synchronously |
| `201 Created` | A resource was created synchronously; `Location` header present |
| `202 Accepted` | A resource was created and queued for background execution |
| `204 No Content` | Successful `DELETE`, or a `POST` with nothing meaningful to return |
| `304 Not Modified` | Conditional `GET` where the client's copy is current |

## 13.2 Client Error

| Code | Used When | Error Category |
|------|-----------|----------------|
| `400 Bad Request` | Malformed JSON, unparseable body | validation |
| `401 Unauthorized` | Missing, malformed, expired, or revoked credentials | authentication |
| `403 Forbidden` | Authenticated but the role or plan forbids the action | authorization |
| `404 Not Found` | Resource does not exist, or is not visible to this principal | validation |
| `405 Method Not Allowed` | Path exists, method does not | validation |
| `409 Conflict` | Uniqueness violation or illegal state transition | business |
| `410 Gone` | Endpoint removed after its sunset date | validation |
| `412 Precondition Failed` | `If-Match` did not match the current `ETag` | business |
| `413 Payload Too Large` | Body exceeds 256 KB | validation |
| `415 Unsupported Media Type` | `Content-Type` is not `application/json` | validation |
| `422 Unprocessable Entity` | Syntactically valid JSON that fails schema or semantic validation | validation |
| `429 Too Many Requests` | Rate limit or scan quota exceeded | business |

## 13.3 Server Error

| Code | Used When | Error Category |
|------|-----------|----------------|
| `500 Internal Server Error` | Unhandled exception; always logged with a request ID | infrastructure |
| `502 Bad Gateway` | An upstream dependency returned an invalid response | external_service |
| `503 Service Unavailable` | Database, Redis, or the AI provider is unavailable; `Retry-After` present | infrastructure |
| `504 Gateway Timeout` | An upstream dependency exceeded its timeout | external_service |

## 13.4 Two Rules That Prevent Ambiguity

**`404` over `403` for cross-tenant access.** If an authenticated user requests a Website belonging to someone else, the API returns `404 Not Found`. Returning `403 Forbidden` would confirm that the resource exists, turning UUIDs into an enumeration oracle. `403` is reserved for cases where the resource is genuinely visible to the principal but the action is not permitted — for example, a Free User requesting a scan beyond their monthly limit, or a non-administrator calling an `/admin` endpoint.

**`422` over `400` for validation.** `400` is reserved for bodies the parser could not read at all. Anything that parsed but failed validation returns `422` with a per-field `details` array, so clients can attach messages to form inputs. See `ERROR_HANDLING.md` §6.

---

# 14. Authorization Model at the API Layer

Authentication answers *who is calling*; that is specified in `AUTHENTICATION.md`. Authorization answers *what they may do*, and every endpoint enforces it in the same three stages.

```
Request with valid access token
            │
            ▼
Stage 1 — Role check
  Does this role have access to the endpoint?
  Roles: free_user · premium_user · administrator
            │
            ▼
Stage 2 — Ownership check
  Does the ownership chain resolve to this user?
  User → Project → Website → Scan Session → Finding
            │
            ▼
Stage 3 — Plan and state check
  Does the subscription plan permit this action?
  Is the resource in a state that allows it?
            │
            ▼
        Service Layer
```

Stage outcomes:

| Stage | Failure Response |
|-------|------------------|
| Role check | `403 Forbidden`, code `permission_denied` |
| Ownership check | `404 Not Found`, code `resource_not_found` |
| Plan check | `403 Forbidden`, code `plan_limit_exceeded` |
| Quota check | `429 Too Many Requests`, code `scan_quota_exceeded` |
| State check | `409 Conflict`, code `invalid_state_transition` |

Ownership is re-derived from the database on every request. It is never inferred from the URL structure, and never cached in the JWT, because a token issued before a Project was archived must not continue granting access to it.

The role model itself comes from `../00_OVERVIEW/01_PRD.md` §6. Phase 1 recognizes `free_user`, `premium_user`, and `administrator`; the Guest role is simply an unauthenticated request.

---

# 15. Validation

Validation happens in the API layer, before any service is invoked, using Pydantic schemas. This keeps the Service Layer free of defensive checks that belong at the boundary.

Three validation tiers apply, in order:

**Tier 1 — Structural.** Types, required fields, enum membership, string lengths, numeric ranges, UUID format. Failures return `422` with one `details` entry per offending field.

**Tier 2 — Semantic.** Cross-field rules that need no database access. Example: `completed_at` must be greater than `started_at`; a `verification_scan` request must include `source_scan_id`.

**Tier 3 — Contextual.** Rules that require state. Example: the referenced Project exists and belongs to the caller; the Website is verified; no scan is already running. These are executed by the Service Layer and surface as `404`, `409`, or `403`.

## 15.1 URL Validation

URL validation deserves special mention because it is a security control, not a convenience. Per `../03_DATABASE/websites.md` §10 and `../01_ARCHITECTURE/ARCHITECTURE.md` §16, the API rejects:

```
Rejected schemes           ftp:// · file:// · gopher:// · data:// · javascript:
Rejected hosts             localhost · *.localhost · *.local
Rejected addresses         127.0.0.0/8 · 10.0.0.0/8 · 172.16.0.0/12
                           192.168.0.0/16 · 169.254.0.0/16 · ::1 · fc00::/7
Rejected ports             anything other than 80 and 443
Rejected forms             credentials in the URL · fragments · malformed IDN
```

This is server-side request forgery prevention. A scanner that will fetch any URL a client supplies is an SSRF proxy, and rejecting private address space at the API boundary is the first of several defences. The same validation is re-applied at scan time after DNS resolution, because a hostname that resolves publicly at registration may resolve privately later. Full detail belongs to `../08_SECURITY/`.

---

# 16. Sorting, Filtering, and Pagination Summary

Every collection endpoint supports the same traversal contract. The details are specified separately; this is the summary that resource documents rely on.

| Concern | Default | Specification |
|---------|---------|---------------|
| Pagination | Cursor-based, `limit=25` | `PAGINATION.md` |
| Maximum page size | 100 | `PAGINATION.md` §5 |
| Sorting | `-created_at` unless the resource specifies otherwise | `FILTERING_AND_SORTING.md` §7 |
| Filtering | Exact match, `in`, and comparison operators | `FILTERING_AND_SORTING.md` §4 |
| Search | `q` parameter where the resource declares searchable fields | `FILTERING_AND_SORTING.md` §9 |

A collection endpoint that does not support pagination does not exist in InspectWP.

---

# 17. Cross-Origin Resource Sharing

The Next.js frontend and the FastAPI backend are separate origins in every environment, so CORS is a functional requirement rather than an afterthought.

| Setting | Value |
|---------|-------|
| `Access-Control-Allow-Origin` | Exact match against a configured allowlist; never `*` |
| `Access-Control-Allow-Credentials` | `true` — required for the refresh-token cookie |
| `Access-Control-Allow-Methods` | `GET, POST, PATCH, PUT, DELETE, OPTIONS` |
| `Access-Control-Allow-Headers` | `Authorization, Content-Type, X-Request-ID, Idempotency-Key, If-Match` |
| `Access-Control-Expose-Headers` | `X-Request-ID, X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset, Retry-After, ETag, Location, Deprecation, Sunset` |
| `Access-Control-Max-Age` | `600` |

The allowlist is supplied through configuration per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 and is never hardcoded. Wildcard origins are incompatible with `Allow-Credentials: true` and would expose the refresh cookie to any site.

---

# 18. Observability Contract

Every request participates in the logging strategy defined in `../01_ARCHITECTURE/ARCHITECTURE.md` §15. The API layer is responsible for establishing the correlation context that every downstream layer inherits.

Fields recorded per request:

| Field | Source |
|-------|--------|
| `request_id` | `X-Request-ID` header, or generated UUID |
| `user_id` | Authenticated principal, `null` when anonymous |
| `method`, `path`, `route_template` | Router |
| `status_code` | Response |
| `duration_ms` | Middleware timer |
| `scan_id` | Present on scan-scoped routes |
| `rule_id` | Present on finding-scoped routes |
| `error_code` | Present on error responses |
| `rate_limit_bucket` | Present on rate-limited routes |

The `request_id` is returned to the client on every response, including errors. When a customer reports a problem, that single value locates the request across API logs, worker logs, and database slow-query logs.

Never logged, per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20: access tokens, refresh tokens, password fields, password hashes, API keys, webhook signing secrets, or full request bodies from authentication endpoints.

---

# 19. Performance Budgets

The API inherits the targets from `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 and `../03_DATABASE/DATABASE_SCHEMA.md` §21. These are p95 budgets measured server-side, excluding network transit.

| Endpoint Class | Budget | Notes |
|----------------|--------|-------|
| Single resource `GET` | < 150 ms | Primary key lookup |
| Collection `GET` | < 300 ms | Indexed, cursor-paginated |
| Dashboard aggregate | < 500 ms | Uses precomputed website overview values |
| `POST /scans` | < 200 ms | Enqueue only; scan execution is asynchronous |
| `GET /scans/{id}/status` | < 100 ms | Served from Redis progress state |
| Report download | Streamed | First byte < 300 ms |
| Full scan execution | < 30 s | Worker-side, per `../02_SCANNER/RULE_ENGINE.md` §20 |
| Verification scan execution | < 10 s | Worker-side |

Three design rules keep these budgets reachable:

- Dashboard endpoints read denormalized overview values maintained by workers, rather than aggregating scan history at request time (`../03_DATABASE/websites.md` §18).
- Collection queries filter and sort only on indexed columns. `FILTERING_AND_SORTING.md` §5 lists which fields are filterable precisely because the index strategy defines the answer.
- No endpoint performs a synchronous outbound HTTP request, AI call, or PDF render. Those are worker responsibilities.

---

# 20. Anti-Patterns

These patterns are prohibited. Each has been observed to cause real damage in comparable products.

| Anti-Pattern | Why It Is Forbidden |
|--------------|---------------------|
| Verbs in paths (`POST /runScan`) | Breaks resource orientation and makes caching and authorization rules ad hoc |
| `200 OK` with `{"success": false}` | Defeats HTTP semantics, client error handling, monitoring, and retry logic |
| Bare top-level JSON arrays | Cannot be extended with metadata without breaking clients |
| Tokens or secrets in query strings | Leak into access logs, browser history, and referrer headers |
| Unbounded collection responses | Unpredictable latency and memory; violates §19 |
| Offset pagination over immutable scan history | Produces duplicate and skipped rows as new scans arrive; see `PAGINATION.md` §3 |
| Knowledge Base prose duplicated into findings | Violates `ADR-009` and silently breaks historical accuracy |
| Generic `PATCH` on status fields | Allows illegal lifecycle transitions; use explicit transition endpoints |
| `403` for cross-tenant resources | Confirms existence and enables enumeration |
| Stack traces or ORM messages in responses | Information disclosure; violates `../01_ARCHITECTURE/ARCHITECTURE.md` §16 |
| Client-supplied timestamps for server events | Untrustworthy audit trail; violates `DATABASE_SCHEMA.md` §10 |
| Client-tunable scan aggressiveness | Violates `ADR-006` passive-only scanning |
| Silently ignoring unknown request fields | Hides client bugs until they cause data loss |

---

# 21. Endpoint Definition Checklist

Every new endpoint must satisfy this checklist before implementation begins. It operationalizes the Definition of Done in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §27 for the API layer.

```
Contract
  ☐ Documented in the relevant 04_API resource document
  ☐ Path follows the grammar in §4.2
  ☐ Method matches the semantics in §5
  ☐ Request and response schemas defined with examples
  ☐ Every possible status code enumerated
  ☐ Error codes registered in ERROR_HANDLING.md

Behaviour
  ☐ Authentication requirement stated
  ☐ Role, ownership, plan, and state checks specified
  ☐ Pagination, filtering, and sorting declared for collections
  ☐ Rate limit bucket assigned in RATE_LIMITING.md
  ☐ Idempotency behaviour stated for POST
  ☐ Cache directive chosen per §11

Quality
  ☐ Performance budget assigned per §19
  ☐ Audit events identified from the entity document
  ☐ Log fields confirmed against §18
  ☐ No forbidden pattern from §20 present
  ☐ TRACEABILITY_MATRIX.md API Coverage Matrix updated
  ☐ OpenAPI schema and example verified per openapi.md
```

---

# 22. Worked Example

The following exchange demonstrates the conventions end to end: authenticated creation of an asynchronous resource, with idempotency, correlation, and rate limit signalling.

## Request

```http
POST /api/v1/scans HTTP/1.1
Host: api.inspectwp.com
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
Content-Type: application/json
X-Request-ID: 9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_type": "full_scan"
}
```

## Response

```http
HTTP/1.1 202 Accepted
Content-Type: application/json; charset=utf-8
Location: /api/v1/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e
X-Request-ID: 9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b
X-RateLimit-Limit: 10
X-RateLimit-Remaining: 9
X-RateLimit-Reset: 1785499200
Cache-Control: no-store

{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_number": 26,
  "scan_type": "full_scan",
  "scan_status": "queued",
  "trigger_source": "manual",
  "scanner_version": "1.0.0",
  "rule_set_version": "2026.07.1",
  "queued_at": "2026-07-31T11:42:07Z",
  "started_at": null,
  "completed_at": null,
  "duration_seconds": null,
  "security_score": null,
  "grade": null,
  "risk_level": null,
  "created_at": "2026-07-31T11:42:07Z"
}
```

Every convention in this document is visible: plural collection path, `snake_case` fields, `{entity}_id` identifiers, lowercase enum values, `null` for not-yet-known values, `202` with `Location` for asynchronous work, echoed correlation identifier, rate limit headers, and `no-store` caching.

---

# 23. Summary

These guidelines define one way to build an InspectWP endpoint.

Requests are JSON over HTTPS with Bearer authentication, `snake_case` fields, and strict validation. Single resources are returned bare; collections are returned with a `data` array and cursor `pagination`; errors are returned as a single `error` object with a stable code and a correlation identifier. Long-running work returns `202 Accepted` and is polled through a lightweight status sub-resource. Authorization is enforced in three stages on every request, with cross-tenant access answered as `404` so identifiers cannot be used for enumeration.

The conventions are chosen to protect decisions made elsewhere in the architecture: immutable scan history, evidence separated from explanation, passive-only scanning, and ownership that flows from User to Finding. Following them keeps every endpoint predictable, and predictability is what lets the frontend, the future WordPress plugin, and the future Public API share one contract without special cases.

---

# 24. Related Documents

- `README.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `VERSIONING.md`
- `openapi.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 25. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Design Guidelines |
