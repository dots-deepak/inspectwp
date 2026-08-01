# InspectWP - API Error Handling

**Project:** InspectWP  
**Document:** Error Handling & Error Code Registry  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how InspectWP communicates failure.

Errors are treated as a first-class part of the API contract, not as an afterthought. A client integrating with InspectWP must be able to distinguish "your input was wrong" from "you lack permission" from "the scanner is temporarily unavailable" — and must be able to do so programmatically, without parsing English prose.

`../01_ARCHITECTURE/ARCHITECTURE.md` §14 establishes that every error carries a code, a message, context, a timestamp, and a correlation identifier. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §14 adds that scan errors also carry a scan identifier and rule identifier, and that stack traces are never exposed to clients. This document turns those requirements into a concrete wire format and an exhaustive registry of codes.

---

# 2. Scope

## In Scope

- The uniform error object returned by every failing endpoint
- The error category taxonomy and its mapping to HTTP status codes
- Field-level validation error reporting
- The complete Phase 1 error code registry
- Retry semantics and client guidance per class of error
- How internal exceptions are translated into API errors
- Logging, correlation, and support workflow

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| HTTP status code selection rules | `API_GUIDELINES.md` §13 |
| Authentication-specific error semantics | `AUTHENTICATION.md` §16 |
| Rate limit headers and quota behaviour | `RATE_LIMITING.md` |
| Scanner-internal rule failures that do not surface as API errors | `../02_SCANNER/RULE_ENGINE.md` §17 |
| Frontend error presentation and toast behaviour | `../05_FRONTEND/` |

---

# 3. Design Principles

## 3.1 One Shape for Every Failure

Every non-2xx response body has the same top-level structure. A client writes one error parser and reuses it everywhere, including for errors introduced after the client shipped.

## 3.2 Codes Are the Contract, Messages Are Not

The `code` field is stable, machine-readable, and versioned. Client logic branches on it. The `message` field is human-readable, may be reworded at any time, and may eventually be localized. Client logic must never branch on message text.

## 3.3 Errors Explain, They Do Not Leak

An error tells the client what went wrong and what to do about it. It never reveals SQL, ORM internals, file paths, library versions, stack frames, internal hostnames, or the existence of another tenant's data. This is a security control, not a style preference — `../01_ARCHITECTURE/ARCHITECTURE.md` §16 forbids exposing stack traces.

## 3.4 Every Error Is Traceable

Every error carries a `request_id` that appears in server logs. When a customer reports a failure, that single value locates the request across the API, the Celery worker, and the database. No error is untraceable, including `500`.

## 3.5 Errors Are Categorized by Cause, Not by Status

HTTP status codes are coarse. `409 Conflict` can mean a duplicate project name or an illegal scan transition. The `category` field carries the architectural classification from `../01_ARCHITECTURE/ARCHITECTURE.md` §14, which is what monitoring and alerting need in order to distinguish a client-integration problem from an infrastructure incident.

## 3.6 Retryability Is Stated, Not Guessed

Each code declares whether retrying could succeed. Clients that guess either give up on transient failures or hammer permanent ones. §7 makes the answer explicit.

---

# 4. The Error Object

## 4.1 Structure

```json
{
  "error": {
    "code": "website_not_verified",
    "message": "This website must be verified before it can be scanned.",
    "category": "business",
    "details": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "verification_status": "pending_verification"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/website_not_verified"
  }
}
```

## 4.2 Fields

| Field | Type | Always Present | Description |
|-------|------|:--------------:|-------------|
| `code` | string | Yes | Stable machine-readable identifier, lowercase `snake_case` |
| `message` | string | Yes | Human-readable description, one or two sentences, no trailing newline |
| `category` | enum | Yes | Architectural error category — see §5 |
| `details` | object | No | Structured, code-specific context |
| `request_id` | string (UUID) | Yes | Correlation identifier, also returned as the `X-Request-ID` header |
| `timestamp` | string (RFC 3339) | Yes | Server time at which the error was generated, UTC |
| `documentation_url` | string (URL) | Yes | Canonical documentation for this code |
| `retry_after` | integer | No | Seconds to wait before retrying; mirrors the `Retry-After` header |
| `scan_id` | string (UUID) | No | Present on scan-scoped errors, per `DEVELOPMENT_BLUEPRINT.md` §14 |
| `rule_id` | string | No | Present on rule-scoped errors, per `DEVELOPMENT_BLUEPRINT.md` §14 |

The response body never contains more than one top-level key. There is no partial-success response: an operation either succeeded or it did not.

## 4.3 The `details` Object

`details` is a structured object whose keys depend on the code. It is documented per code in §8 and exists so clients can act without string parsing.

Two shapes recur often enough to be standardized.

**Validation failures** use a `fields` array:

```json
{
  "error": {
    "code": "validation_failed",
    "message": "The request contains invalid fields.",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "primary_url",
          "code": "invalid_url_scheme",
          "message": "Only http and https URLs are accepted.",
          "value": "ftp://example.com"
        },
        {
          "field": "website_name",
          "code": "too_long",
          "message": "Must be 255 characters or fewer.",
          "constraint": { "max_length": 255 }
        }
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/validation_failed"
  }
}
```

**Conflicts** name the blocking resource:

```json
{
  "error": {
    "code": "scan_already_running",
    "message": "A scan is already running for this website.",
    "category": "business",
    "details": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "running_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "running_scan_status": "running"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/scan_already_running"
  }
}
```

Naming the blocking `running_scan_id` lets the frontend link the user directly to the scan that is in the way, rather than telling them to go find it.

## 4.4 Value Redaction in `details`

The `value` field in validation errors echoes the offending input so the frontend can highlight it. It is redacted whenever the field is sensitive:

```json
{
  "field": "password",
  "code": "weak_password",
  "message": "Password must be at least 12 characters.",
  "value": "[redacted]"
}
```

Redacted fields: `password`, `new_password`, `current_password`, `token`, `refresh_token`, `access_token`, `api_key`, `signing_secret`. Values longer than 200 characters are truncated with an ellipsis.

---

# 5. Error Categories

The `category` field uses the taxonomy from `../01_ARCHITECTURE/ARCHITECTURE.md` §14. Categories are stable and drive both monitoring and client behaviour.

| Category | Meaning | Typical Status | Who Must Act |
|----------|---------|----------------|--------------|
| `validation` | The request is structurally or semantically invalid | 400, 404, 405, 413, 415, 422 | The client |
| `authentication` | Identity could not be established | 401 | The client, by re-authenticating |
| `authorization` | Identity is established but not permitted | 403 | The account owner or an administrator |
| `business` | A business rule or state machine forbids the operation | 409, 412, 429 | The client, by changing state or waiting |
| `scanner` | Scan execution failed | Reported on the resource, or 503 | InspectWP, or the target website owner |
| `ai` | The AI provider failed or was unavailable | 503 | InspectWP; the operation degrades gracefully |
| `database` | Persistence failed | 500, 503 | InspectWP |
| `infrastructure` | The platform itself failed | 500, 503 | InspectWP |
| `external_service` | An upstream dependency failed | 502, 504 | InspectWP or the dependency |

## 5.1 Why Categories Exist Alongside Status Codes

Status codes serve HTTP intermediaries. Categories serve two audiences that status codes cannot:

**Monitoring.** A spike in `validation` means a client shipped a bug. A spike in `infrastructure` means InspectWP is on fire. Both may present as elevated error rates; only the category distinguishes them, which is what makes alert routing possible.

**Clients.** A category tells a client how to *frame* a failure to the user without knowing every code. `validation` becomes an inline form message. `infrastructure` becomes "something went wrong on our side, we've been notified."

## 5.2 The Scanner Category Is Special

A scan that fails is not an HTTP error. Per `API_GUIDELINES.md` §12, `GET /scans/{scan_id}` for a failed scan returns `200 OK` — the read succeeded — with the failure described on the resource:

```json
{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "scan_status": "failed",
  "completed_at": "2026-07-31T11:43:19Z",
  "failure": {
    "code": "target_unreachable",
    "message": "The website did not respond within the connection timeout.",
    "category": "scanner",
    "failed_at": "2026-07-31T11:43:19Z",
    "retryable": true,
    "details": {
      "target_url": "https://example.com",
      "attempts": 3,
      "last_error": "connection_timeout"
    }
  }
}
```

Scanner error codes are registered in §8.7 and use this embedded shape. The `error` envelope is reserved for failures of the HTTP request itself.

Rule-level failures are different again. Per `../02_SCANNER/RULE_ENGINE.md` §17, a single rule failure never terminates a scan: it is logged, the rule is marked failed, and the scan continues. Those failures appear in the `rules_failed` statistic and the Scan Artifact's execution log — never as an API error.

---

# 6. Validation Errors

Validation is the most common failure class, and the one where response quality most directly affects developer experience.

## 6.1 Status Code Selection

| Condition | Status | Code |
|-----------|--------|------|
| Body is not parseable JSON | `400` | `malformed_request` |
| `Content-Type` is not `application/json` | `415` | `unsupported_media_type` |
| Body exceeds 256 KB | `413` | `payload_too_large` |
| Body parsed but fails schema validation | `422` | `validation_failed` |
| Unknown field in body or query string | `422` | `validation_failed` |
| Path parameter is not a valid UUID | `422` | `validation_failed` |
| Semantic rule across fields violated | `422` | `validation_failed` |

`400` is reserved for bodies the parser could not read. Everything that parsed but failed validation is `422`, so a client can rely on `422` always carrying a `details.fields` array.

## 6.2 Field Error Codes

Each entry in `details.fields` carries its own code, drawn from a fixed vocabulary. Fixed codes let the frontend render a localized message without depending on server prose.

| Field Code | Meaning | Additional `constraint` Keys |
|------------|---------|------------------------------|
| `required` | Field is missing or `null` where a value is required | — |
| `invalid_type` | Wrong JSON type | `expected_type` |
| `invalid_format` | Correct type, wrong format | `expected_format` |
| `invalid_enum_value` | Not a member of the enumeration | `allowed_values` |
| `too_short` | String or array below minimum length | `min_length` |
| `too_long` | String or array above maximum length | `max_length` |
| `too_small` | Number below minimum | `minimum` |
| `too_large` | Number above maximum | `maximum` |
| `not_unique` | Value already exists within its uniqueness scope | `scope` |
| `unknown_field` | Field is not part of the schema | `allowed_fields` |
| `invalid_uuid` | Not a valid UUID | — |
| `invalid_url` | Not a parseable URL | — |
| `invalid_url_scheme` | Scheme is not `http` or `https` | `allowed_schemes` |
| `blocked_url_target` | Host resolves to private, loopback, or link-local address space | — |
| `invalid_timezone` | Not a valid IANA time zone | — |
| `invalid_email` | Not a valid email address | — |
| `html_not_allowed` | Field contains HTML markup | — |
| `weak_password` | Password policy violation | `min_length`, `rule` |
| `inconsistent_fields` | Cross-field rule violated | `related_fields` |
| `immutable_field` | Field cannot be modified after creation | — |

## 6.3 Multiple Errors Are Reported Together

Validation collects all failures before responding. A form with three bad fields produces one response listing three errors, not three round trips.

```json
422 Unprocessable Entity

{
  "error": {
    "code": "validation_failed",
    "message": "The request contains 3 invalid fields.",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "email",
          "code": "invalid_email",
          "message": "Enter a valid email address.",
          "value": "priya@@agency.example"
        },
        {
          "field": "password",
          "code": "weak_password",
          "message": "Password must be at least 12 characters.",
          "value": "[redacted]",
          "constraint": { "min_length": 12, "rule": "length" }
        },
        {
          "field": "accepted_terms",
          "code": "required",
          "message": "You must accept the terms of service."
        }
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/validation_failed"
  }
}
```

## 6.4 Nested and Indexed Field Paths

Field paths use dotted notation for objects and bracketed indices for arrays, so a client can locate the exact input:

```
notification_preferences.weekly_summary
finding_ids[2]
scan_options.rule_categories[0]
```

---

# 7. Retry Semantics

Every code declares one of three retry behaviours. Clients that respect these declarations neither abandon transient failures nor retry permanent ones.

| Behaviour | Meaning | Client Guidance |
|-----------|---------|-----------------|
| `never` | The request will fail identically until the client changes something | Do not retry. Surface the error |
| `after_change` | Retry only after modifying the request or waiting for state to change | Do not retry automatically |
| `safe` | The failure is transient; the identical request may succeed later | Retry with exponential backoff and jitter |

## 7.1 Recommended Backoff

For `safe` errors on idempotent requests:

```
Attempt 1   immediate
Attempt 2   1s   ± jitter
Attempt 3   2s   ± jitter
Attempt 4   4s   ± jitter
Attempt 5   8s   ± jitter
Give up after 5 attempts
```

Jitter of ±20% prevents synchronized retry storms across clients. When `Retry-After` is present it overrides the schedule and must be respected — that is the server telling the client exactly when capacity returns.

## 7.2 Retrying Non-Idempotent Requests

`POST /scans` and `POST /scans/{scan_id}/reports` create resources that consume real work. Retrying them without an `Idempotency-Key` risks duplicate scans and duplicate reports. Clients that retry these operations must send an `Idempotency-Key` per `API_GUIDELINES.md` §9, in which case the retry is safe by construction.

---

# 8. Error Code Registry

This registry is exhaustive for Phase 1. New codes are added within a major version — a client encountering an unknown code must fall back to the `category` and status code, never fail closed.

## 8.1 Validation

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `malformed_request` | 400 | validation | never | Request body is not parseable JSON |
| `validation_failed` | 422 | validation | never | One or more fields failed validation; see `details.fields` |
| `unsupported_media_type` | 415 | validation | never | `Content-Type` is not `application/json` |
| `payload_too_large` | 413 | validation | never | Request body exceeds 256 KB |
| `resource_not_found` | 404 | validation | never | Resource does not exist or is not visible to this principal |
| `method_not_allowed` | 405 | validation | never | Path exists but does not support this method |
| `endpoint_removed` | 410 | validation | never | Endpoint passed its sunset date; see `VERSIONING.md` §6 |
| `unsupported_expand` | 422 | validation | never | `expand` value is not supported by this resource |
| `unsupported_sort_field` | 422 | validation | never | `sort` field is not sortable; see `FILTERING_AND_SORTING.md` §7 |
| `unsupported_filter` | 422 | validation | never | Filter parameter or operator is not supported |
| `invalid_cursor` | 422 | validation | never | Pagination cursor is malformed, expired, or from a different query |
| `limit_exceeded` | 422 | validation | never | `limit` exceeds the maximum page size |

## 8.2 Authentication

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `unauthenticated` | 401 | authentication | after_change | No credentials presented |
| `invalid_token` | 401 | authentication | never | Token malformed, wrong type, or unverifiable |
| `token_expired` | 401 | authentication | after_change | Access token past expiry; refresh and retry once |
| `token_revoked` | 401 | authentication | never | Token explicitly revoked |
| `token_reuse_detected` | 401 | authentication | never | Consumed refresh token replayed; session family revoked |
| `session_expired` | 401 | authentication | never | Absolute session lifetime reached |
| `invalid_credentials` | 401 | authentication | after_change | Email or password incorrect |
| `account_suspended` | 401 | authentication | never | Account suspended by an administrator |
| `account_inactive` | 401 | authentication | never | Account archived or deleted |
| `invalid_api_key` | 401 | authentication | never | API key unknown or revoked (Phase 2) |

## 8.3 Authorization

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `permission_denied` | 403 | authorization | never | Role does not permit this operation |
| `email_not_verified` | 403 | authorization | after_change | Operation requires a verified email address |
| `plan_limit_exceeded` | 403 | authorization | after_change | Subscription plan limit reached |
| `insufficient_scope` | 403 | authorization | never | API key lacks the required scope (Phase 2) |
| `resource_archived` | 403 | authorization | after_change | Resource is archived and accepts no changes |

## 8.4 Business Rules — General

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `duplicate_resource` | 409 | business | after_change | Uniqueness constraint violated |
| `invalid_state_transition` | 409 | business | after_change | Current state does not permit the requested transition |
| `precondition_failed` | 412 | business | after_change | `If-Match` did not match the current `ETag` |
| `idempotency_key_reuse` | 422 | business | after_change | Key reused with a different request payload |
| `rate_limit_exceeded` | 429 | business | safe | Rate limit bucket exhausted; honour `Retry-After` |
| `too_many_attempts` | 429 | business | safe | Authentication attempt lockout active |
| `concurrent_modification` | 409 | business | safe | Another request modified the resource; re-read and retry |

## 8.5 Projects and Websites

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `project_name_taken` | 409 | business | after_change | Project name already used by this user |
| `project_archived` | 409 | business | after_change | Archived project cannot accept new websites |
| `project_not_empty` | 409 | business | after_change | Project still contains active websites |
| `website_url_taken` | 409 | business | after_change | This user already monitors this normalized domain |
| `website_limit_reached` | 403 | authorization | after_change | Plan website limit reached |
| `website_not_verified` | 403 | authorization | after_change | Website must be verified before scanning |
| `website_archived` | 409 | business | after_change | Archived website cannot be scanned |
| `verification_pending` | 409 | business | safe | A verification check is already in progress |
| `verification_failed` | 422 | validation | after_change | Verification token or file was not found on the target |
| `verification_method_unsupported` | 422 | validation | never | Requested verification method is not available in this phase |
| `blocked_target` | 422 | validation | never | URL resolves to private, loopback, or otherwise disallowed address space |

## 8.6 Scans

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `scan_already_running` | 409 | business | safe | A scan is already running for this website |
| `scan_quota_exceeded` | 429 | business | after_change | Monthly scan quota exhausted for this plan |
| `scan_not_completed` | 409 | business | safe | Operation requires a completed scan |
| `scan_not_cancellable` | 409 | business | never | Scan already reached a terminal state |
| `source_scan_required` | 422 | validation | never | A verification scan requires `source_scan_id` |
| `source_scan_invalid` | 422 | validation | after_change | `source_scan_id` does not belong to this website or did not complete |
| `no_findings_to_verify` | 409 | business | after_change | Verification scan requested but the source scan has no open findings |
| `scan_queue_unavailable` | 503 | infrastructure | safe | Scan queue cannot accept work; honour `Retry-After` |

## 8.7 Scanner Execution

These codes appear in the embedded `failure` object described in §5.2, not in the `error` envelope.

| Code | Retry | Meaning |
|------|-------|---------|
| `target_unreachable` | safe | The website did not respond within the connection timeout |
| `dns_resolution_failed` | safe | The hostname could not be resolved |
| `tls_handshake_failed` | after_change | The TLS handshake failed and HTTPS analysis could not proceed |
| `target_blocked_request` | after_change | The target returned `403` or a WAF challenge to the scanner |
| `too_many_redirects` | after_change | The redirect chain exceeded the configured maximum |
| `target_returned_error` | safe | The website returned a persistent 5xx response |
| `content_too_large` | never | A response exceeded the maximum retrievable size |
| `scan_timeout` | safe | Overall scan execution exceeded its time budget |
| `worker_crashed` | safe | The worker terminated unexpectedly; the scan will be retried |
| `target_now_private` | never | The hostname resolved to disallowed address space at scan time |
| `internal_scanner_error` | safe | An unexpected engine error occurred; investigated by InspectWP |

`target_blocked_request` deserves note. A WAF blocking the scanner is not an InspectWP defect and not a website vulnerability. It is reported as a scan failure with remediation guidance directing the owner to allowlist the scanner, because misreporting it as a finding would violate the accuracy commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §4.

## 8.8 Findings

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `finding_immutable` | 409 | business | never | Evidence, severity, and rule references cannot be modified |
| `invalid_finding_transition` | 409 | business | after_change | Requested lifecycle transition is not permitted from the current status |
| `finding_already_resolved` | 409 | business | never | Finding is already resolved or closed |
| `finding_not_verifiable` | 409 | business | after_change | Associated rule does not support verification scanning |
| `finding_status_conflict` | 409 | business | safe | Status changed concurrently; re-read and retry |

## 8.9 Reports

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `report_not_ready` | 409 | business | safe | Report is still generating |
| `report_generation_failed` | 409 | business | safe | Generation failed; regenerate to retry |
| `report_type_unavailable` | 403 | authorization | after_change | Report type is not available on this plan |
| `report_format_unsupported` | 422 | validation | never | Requested format is not supported for this report type |
| `report_already_exists` | 409 | business | after_change | A report of this type and format already exists for this scan |
| `report_file_missing` | 500 | infrastructure | safe | Metadata exists but the stored artifact could not be read |
| `report_expired` | 410 | validation | never | Shared report link has expired (Phase 2) |

## 8.10 Knowledge Base and Security Checks

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `knowledge_base_not_found` | 404 | validation | never | Knowledge Base article does not exist |
| `knowledge_base_version_not_found` | 404 | validation | never | Requested article version does not exist |
| `knowledge_base_not_published` | 404 | validation | never | Article exists but is not published; hidden from non-administrators |
| `security_check_not_found` | 404 | validation | never | Rule identifier is unknown |
| `security_check_disabled` | 409 | business | after_change | Rule is disabled and cannot be executed |
| `knowledge_base_mapping_missing` | 500 | infrastructure | never | Rule has no Knowledge Base entry; a platform data defect |

`knowledge_base_mapping_missing` should never occur in production. `../02_SCANNER/SCANNER_MODULES.md` §23 requires every rule to map to exactly one Knowledge Base entry, and this code exists so the violation is loud rather than silent.

## 8.11 AI

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `ai_provider_unavailable` | 503 | ai | safe | The configured AI provider could not be reached |
| `ai_generation_failed` | 503 | ai | safe | The provider returned an unusable response |
| `ai_timeout` | 503 | ai | safe | The provider exceeded its timeout |
| `ai_content_unavailable` | 404 | validation | safe | AI content has not been generated for this resource yet |
| `ai_disabled` | 403 | authorization | never | AI features are disabled for this deployment or plan |

AI failures never block a scan or a report. Per `../01_ARCHITECTURE/ARCHITECTURE.md` §4, AI only explains verified findings, so its absence degrades presentation rather than correctness. A report generated while the provider is down omits the AI narrative and remains valid.

## 8.12 Platform

| Code | Status | Category | Retry | Meaning |
|------|--------|----------|-------|---------|
| `internal_error` | 500 | infrastructure | safe | Unhandled server error; logged with `request_id` |
| `service_unavailable` | 503 | infrastructure | safe | Platform is temporarily unavailable; honour `Retry-After` |
| `database_unavailable` | 503 | database | safe | Database connection could not be established |
| `database_error` | 500 | database | safe | Query failed unexpectedly |
| `queue_unavailable` | 503 | infrastructure | safe | Redis or the Celery broker is unavailable |
| `storage_unavailable` | 503 | infrastructure | safe | Report storage backend is unavailable |
| `upstream_error` | 502 | external_service | safe | An upstream dependency returned an invalid response |
| `upstream_timeout` | 504 | external_service | safe | An upstream dependency exceeded its timeout |
| `maintenance_mode` | 503 | infrastructure | safe | Planned maintenance in progress |

---

# 9. Internal Exception Translation

The API layer is the only place where an exception becomes an HTTP response. Services and repositories raise typed domain exceptions and know nothing about status codes — a requirement of the layer responsibilities in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9.

```
Repository / Service raises a typed exception
                    │
                    ▼
        Exception Handler Middleware
                    │
        ┌───────────┼────────────┐
        ▼           ▼            ▼
   Map to code  Log with     Build error
   + status     context      object
        │           │            │
        └───────────┼────────────┘
                    ▼
            JSON error response
```

## 9.1 Exception Mapping

| Internal Exception | Code | Status |
|--------------------|------|--------|
| `ValidationError` (Pydantic) | `validation_failed` | 422 |
| `ResourceNotFoundError` | `resource_not_found` | 404 |
| `OwnershipError` | `resource_not_found` | 404 |
| `DuplicateResourceError` | `duplicate_resource` | 409 |
| `InvalidStateTransitionError` | `invalid_state_transition` | 409 |
| `PlanLimitError` | `plan_limit_exceeded` | 403 |
| `QuotaExceededError` | `scan_quota_exceeded` | 429 |
| `AuthenticationError` | code carried by the exception | 401 |
| `AuthorizationError` | `permission_denied` | 403 |
| `AIProviderError` | `ai_provider_unavailable` | 503 |
| `StorageError` | `storage_unavailable` | 503 |
| `OperationalError` (SQLAlchemy) | `database_unavailable` | 503 |
| `SQLAlchemyError` | `database_error` | 500 |
| Any other `Exception` | `internal_error` | 500 |

`OwnershipError` mapping to `404` rather than `403` is intentional and enforces the enumeration-resistance rule in `API_GUIDELINES.md` §13.4. The distinction is preserved in logs, where the recorded `error_code` is `ownership_violation` even though the client sees `resource_not_found` — so cross-tenant probing remains detectable internally while revealing nothing externally.

## 9.2 The Unhandled Exception Contract

An unmapped exception produces exactly this, and never more:

```json
500 Internal Server Error

{
  "error": {
    "code": "internal_error",
    "message": "An unexpected error occurred. Please contact support with the request ID if the problem persists.",
    "category": "infrastructure",
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/internal_error"
  }
}
```

No exception type, no message from the exception, no stack frame, no `details`. Everything needed for diagnosis is in the server log, correlated by `request_id`.

---

# 10. Logging and Correlation

Every error is logged once, at the boundary, with the fields required by `../01_ARCHITECTURE/ARCHITECTURE.md` §15.

| Field | Example |
|-------|---------|
| `request_id` | `9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b` |
| `user_id` | `7c9e6679-7425-40de-944b-e07fc1f90ae7` |
| `method`, `path`, `route_template` | `POST /api/v1/scans` |
| `status_code` | `409` |
| `error_code` | `scan_already_running` |
| `error_category` | `business` |
| `duration_ms` | `42` |
| `scan_id`, `rule_id` | when applicable |
| `exception_type`, `stack_trace` | 5xx only, internal only |

## 10.1 Log Level by Category

| Category | Level | Reason |
|----------|-------|--------|
| `validation` | `INFO` | Expected client behaviour; not actionable individually |
| `authentication` | `INFO`, `WARNING` on repeated failures | Volume matters more than individual events |
| `authorization` | `WARNING` | May indicate probing |
| `business` | `INFO` | Normal rule enforcement |
| `scanner` | `WARNING` | Investigated in aggregate |
| `ai` | `WARNING` | Degraded, not broken |
| `database`, `infrastructure`, `external_service` | `ERROR` | Always actionable |

Logging a single `422` at `ERROR` level is how error logs become unreadable. Levels are assigned by whether a human needs to act.

## 10.2 What Is Never Logged

Per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20: passwords, password hashes, access tokens, refresh tokens, verification and reset tokens, API keys, webhook signing secrets, and full request bodies from any `/auth` endpoint. Redaction happens before the log record is constructed, not in the log sink, so a misconfigured sink cannot leak.

## 10.3 Support Workflow

```
User reports a failure
        │
        ▼
Frontend displays the request_id with the error
        │
        ▼
Support searches logs by request_id
        │
        ▼
Full context: user, endpoint, payload shape,
error code, stack trace, worker correlation
        │
        ▼
Root cause
```

The frontend is required to display the `request_id` on every unrecoverable error. A support conversation that starts with an identifier instead of "it said something went wrong" is the difference between a five-minute diagnosis and an hour of guessing.

---

# 11. Client Handling Guidance

## 11.1 Decision Flow

```
Response status
      │
      ├── 2xx ──────────────────► success
      │
      ├── 401
      │     └── code == token_expired ──► refresh once, retry
      │     └── otherwise ──────────────► clear session, go to login
      │
      ├── 403
      │     └── email_not_verified ─────► prompt to verify
      │     └── plan_limit_exceeded ────► prompt to upgrade
      │     └── otherwise ──────────────► hide or disable the control
      │
      ├── 404 ──────────────────────────► show "not found", navigate up
      │
      ├── 409
      │     └── retry == safe ──────────► backoff, retry
      │     └── otherwise ──────────────► show the conflict, offer the fix
      │
      ├── 422
      │     └── details.fields ─────────► attach messages to inputs
      │
      ├── 429 ──────────────────────────► honour Retry-After, show countdown
      │
      └── 5xx ──────────────────────────► show generic failure + request_id,
                                          retry if idempotent
```

## 11.2 Rules for Clients

**Branch on `code`, never on `message`.** Messages are editorial and will change.

**Treat unknown codes as their category.** A client that fails closed on an unrecognized code breaks the additive-evolution guarantee in `VERSIONING.md` §4.

**Always surface `request_id` on 5xx.** It is the only thing that makes the failure diagnosable.

**Never retry a `never` code.** It will fail identically and consumes rate limit budget.

**Send `Idempotency-Key` if you intend to retry a `POST`.**

**Honour `Retry-After` exactly.** It reflects real server capacity, not a suggestion.

---

# 12. Testing Requirements

Error paths are tested with the same rigour as success paths, per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §22.

| Requirement | Verification |
|-------------|--------------|
| Every registered code is reachable | A test triggers each code and asserts status, code, and category |
| No unregistered code is returned | A test enumerates codes emitted by the suite and diffs against §8 |
| No 500 leaks internals | A fault-injection test asserts the exact §9.2 body |
| Validation reports every failure at once | A multi-field-invalid request returns all field errors |
| Sensitive values are redacted | Password and token fields return `[redacted]` |
| Ownership violations return 404 | Cross-tenant reads return `resource_not_found`, and log `ownership_violation` |
| `Retry-After` is present where documented | Asserted on 429 and 503 |
| Documented codes exist in OpenAPI | Contract test per `openapi.md` §9 |

---

# 13. Summary

InspectWP returns one error shape everywhere: a single `error` object carrying a stable machine-readable `code`, a human-readable `message`, an architectural `category`, optional structured `details`, and a `request_id` that correlates the failure across every log in the platform.

Codes are the contract and are exhaustively registered; messages are editorial and may change. Categories map failures to the taxonomy in `ARCHITECTURE.md` §14 so that monitoring can distinguish a client bug from an infrastructure incident, and so clients can frame unfamiliar failures correctly. Each code declares whether retrying can help, removing the guesswork that produces both abandoned transient failures and retry storms.

Two rules protect the platform rather than the developer experience: unhandled exceptions return a fixed body with no internal detail, and cross-tenant access returns `404` while logging the violation internally. Scan failures are reported on the Scan Session resource rather than as HTTP errors, because reading a failed scan is a successful read — a distinction that keeps the asynchronous contract in `API_GUIDELINES.md` §12 coherent.

---

# 14. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `RATE_LIMITING.md`
- `VERSIONING.md`
- `openapi.md`
- `scans.md`
- `findings.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../08_SECURITY/`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Error Handling specification and Phase 1 error code registry |
