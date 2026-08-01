# InspectWP - Scans API

**Project:** InspectWP  
**Document:** Scans Resource  
**Database Table:** `scan_sessions`  
**Entity Document:** `../03_DATABASE/scan_sessions.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Scan Session entity — the central execution record of InspectWP.

`../03_DATABASE/scan_sessions.md` §1 defines a Scan Session as an immutable record capturing a complete security assessment performed at a specific point in time. Every security score, finding, report, and AI summary in the platform traces back to one.

Three properties of this resource shape its entire interface, and each one exists to protect a decision recorded elsewhere:

**Scans are asynchronous.** A Full Scan targets 30 seconds and a Verification Scan 10 seconds (`../02_SCANNER/RULE_ENGINE.md` §20), both far beyond the interactive API budget. Creation returns `202 Accepted` and the client polls, per `API_GUIDELINES.md` §12.

**Scans are immutable once completed.** `ADR-010` forbids modifying historical scans. There is no update endpoint, and the API surface reflects that absence deliberately.

**Scan creation consumes someone else's resources.** Every Full Scan issues outbound requests to a customer's website. Creation is therefore the most heavily gated operation in the API: verification, quota, concurrency, and per-domain limits all apply before a scan is enqueued.

---

# 2. Scope

## In Scope

- The Scan Session resource representation
- Scan creation for both scan types
- Status polling and progress reporting
- Cancellation
- Scan history, comparison, and the Scan Artifact
- Nested findings and reports collections
- Failure reporting

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Website registration and verification | `websites.md` |
| Finding representation and lifecycle | `findings.md` |
| Report generation | `reports.md` |
| Scan quotas, concurrency, and per-domain limits | `RATE_LIMITING.md` §7, §8 |
| Rule execution, evidence collection, confidence | `../02_SCANNER/RULE_ENGINE.md` |
| Which rules exist and what they detect | `../02_SCANNER/SCANNER_CATALOG.md` |
| Score algorithm internals | `../02_SCANNER/RULE_ENGINE.md`, `../07_REPORTS/` |
| Entity semantics, index strategy, audit events | `../03_DATABASE/scan_sessions.md` |

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Description |
|-------|------|:--------:|-------------|
| `scan_id` | uuid | No | Primary identifier |
| `website_id` | uuid | No | Scanned website |
| `project_id` | uuid | No | Owning project, denormalized for filtering |
| `scan_number` | integer | No | Sequential number within the website, starting at 1 |
| `scan_type` | enum | No | `full_scan` or `verification_scan` |
| `scan_status` | enum | No | `pending`, `queued`, `running`, `completed`, `failed`, `cancelled`, `timed_out` |
| `trigger_source` | enum | No | `manual` in Phase 1 |
| `source_scan_id` | uuid | Yes | Source scan for a verification scan |
| `scanner_version` | string | No | Engine version that executed the scan |
| `rule_set_version` | string | No | Rule set version applied |
| `score_algorithm_version` | string | No | Scoring algorithm version |
| `created_at` | timestamp | No | Creation |
| `queued_at` | timestamp | Yes | Enqueued |
| `started_at` | timestamp | Yes | Execution began |
| `completed_at` | timestamp | Yes | Reached a terminal state |
| `duration_seconds` | number | Yes | Execution duration |
| `security_score` | integer | Yes | 0–100 |
| `grade` | enum | Yes | `A`, `B`, `C`, `D`, `F` |
| `risk_level` | enum | Yes | `low`, `medium`, `high`, `critical` |
| `finding_count` | integer | Yes | Total findings |
| `critical_count` | integer | Yes | Critical findings |
| `high_count` | integer | Yes | High findings |
| `medium_count` | integer | Yes | Medium findings |
| `low_count` | integer | Yes | Low findings |
| `info_count` | integer | Yes | Informational findings |
| `rules_total` | integer | Yes | Rules available |
| `rules_executed` | integer | Yes | Rules executed |
| `rules_passed` | integer | Yes | Rules that found no issue |
| `rules_skipped` | integer | Yes | Rules skipped as not applicable |
| `rules_failed` | integer | Yes | Rules that errored |
| `retry_count` | integer | No | Execution retries |
| `has_artifact` | boolean | No | Whether a Scan Artifact exists |
| `ai_summary_available` | boolean | No | Whether an AI summary exists |
| `failure` | object | Yes | Failure detail; `null` unless failed |

## 3.2 Example — Completed Scan

```json
{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "scan_number": 26,
  "scan_type": "full_scan",
  "scan_status": "completed",
  "trigger_source": "manual",
  "source_scan_id": null,
  "scanner_version": "1.0.0",
  "rule_set_version": "2026.07.1",
  "score_algorithm_version": "1.0",
  "created_at": "2026-07-31T11:42:07Z",
  "queued_at": "2026-07-31T11:42:07Z",
  "started_at": "2026-07-31T11:42:10Z",
  "completed_at": "2026-07-31T11:42:38Z",
  "duration_seconds": 28.4,
  "security_score": 82,
  "grade": "B",
  "risk_level": "medium",
  "finding_count": 14,
  "critical_count": 1,
  "high_count": 3,
  "medium_count": 6,
  "low_count": 4,
  "info_count": 0,
  "rules_total": 47,
  "rules_executed": 47,
  "rules_passed": 33,
  "rules_skipped": 0,
  "rules_failed": 0,
  "retry_count": 0,
  "has_artifact": true,
  "ai_summary_available": true,
  "failure": null
}
```

## 3.3 Example — Queued Scan

```json
{
  "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "scan_number": 27,
  "scan_type": "full_scan",
  "scan_status": "queued",
  "trigger_source": "manual",
  "source_scan_id": null,
  "scanner_version": "1.0.0",
  "rule_set_version": "2026.07.1",
  "score_algorithm_version": "1.0",
  "created_at": "2026-07-31T12:05:11Z",
  "queued_at": "2026-07-31T12:05:11Z",
  "started_at": null,
  "completed_at": null,
  "duration_seconds": null,
  "security_score": null,
  "grade": null,
  "risk_level": null,
  "finding_count": null,
  "critical_count": null,
  "high_count": null,
  "medium_count": null,
  "low_count": null,
  "info_count": null,
  "rules_total": 47,
  "rules_executed": null,
  "rules_passed": null,
  "rules_skipped": null,
  "rules_failed": null,
  "retry_count": 0,
  "has_artifact": false,
  "ai_summary_available": false,
  "failure": null
}
```

Every field is present with `null` where a value does not yet exist, per `API_GUIDELINES.md` §8.2. The shape never changes between states, so a client binds once.

`finding_count` is `null` rather than `0` on an incomplete scan. `0` would mean "scanned and clean" — the most favourable possible result — and reporting that for a scan which has not run would be actively misleading in a security product.

## 3.4 Expansions

| `expand` Value | Inlines |
|----------------|---------|
| `website` | The Website resource |
| `findings` | The first 25 findings |
| `ai_summary` | The AI summary object from §12 |

`expand=artifact` is not offered. The Scan Artifact can be large, and it has a dedicated endpoint (§10) with its own page-size limit.

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/scans` | List scans |
| `POST` | `/scans` | Create a scan |
| `GET` | `/scans/{scan_id}` | Retrieve one scan |
| `GET` | `/scans/{scan_id}/status` | Lightweight status and progress |
| `POST` | `/scans/{scan_id}/cancel` | Cancel a pending or queued scan |
| `GET` | `/scans/{scan_id}/findings` | Findings from this scan |
| `GET` | `/scans/{scan_id}/artifact` | The Scan Artifact |
| `GET` | `/scans/{scan_id}/summary` | Scan summary with AI narrative |
| `GET` | `/scans/{scan_id}/comparison` | Comparison with a previous scan |
| `GET` | `/scans/{scan_id}/reports` | Reports for this scan |
| `POST` | `/scans/{scan_id}/reports` | Generate a report |

There is no `PATCH`, `PUT`, or `DELETE` on a scan. Completed scans are immutable under `ADR-010`, and `../03_DATABASE/DATABASE_SCHEMA.md` §12 forbids soft deletion for `scan_sessions`. Their absence is a contract guarantee, not an omission to be filled in later.

---

# 5. Create a Scan

## 5.1 Full Scan

```http
POST /api/v1/scans
Authorization: Bearer <access_token>
Content-Type: application/json
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_type": "full_scan"
}
```

| Field | Type | Required | Notes |
|-------|------|:--------:|-------|
| `website_id` | uuid | Yes | Must be owned, verified, and not archived |
| `scan_type` | enum | No | Defaults to the website's `default_scan_type` |
| `source_scan_id` | uuid | Conditional | Required for `verification_scan` |
| `finding_ids` | array | No | Restricts a verification scan to specific findings |

There is no parameter controlling scan depth, aggressiveness, request rate, or rule selection for a Full Scan. `ADR-006` restricts InspectWP to passive analysis, and exposing intensity as a client-tunable dimension would be the first step away from that. A Full Scan runs every enabled production rule, always.

## 5.2 Response

```http
202 Accepted
Location: /api/v1/scans/c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e
X-Quota-Limit: 25
X-Quota-Remaining: 6
X-Quota-Reset: 1786060800
X-Quota-Name: full_scans_per_month

{
  "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_number": 27,
  "scan_type": "full_scan",
  "scan_status": "queued",
  "queue_position": 1,
  "estimated_start_at": "2026-07-31T12:05:14Z",
  "estimated_duration_seconds": 30,
  "created_at": "2026-07-31T12:05:11Z",
  "queued_at": "2026-07-31T12:05:11Z",
  "started_at": null,
  "completed_at": null,
  "security_score": null,
  "failure": null
}
```

`202` rather than `201`, because the resource exists but the work it represents has not been performed. `queue_position` and `estimated_start_at` let the interface set an expectation instead of showing an indefinite spinner.

Quota headers are returned on creation so the frontend can update its remaining-scans indicator without a second request to `/users/me/quotas`.

## 5.3 Verification Scan

```http
POST /api/v1/scans
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_type": "verification_scan",
  "source_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "finding_ids": [
    "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
    "d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f"
  ]
}
```

Per `ADR-012` and `../02_SCANNER/RULE_ENGINE.md` §18, a Verification Scan runs only the rules associated with the selected findings. Omitting `finding_ids` verifies every open finding on the source scan.

```json
202 Accepted

{
  "scan_id": "d4f6a8b0-3e5a-4c7b-9d1e-2f4a6b8c0d2e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_number": 28,
  "scan_type": "verification_scan",
  "scan_status": "queued",
  "source_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "verifying_finding_count": 2,
  "verifying_rules": ["FIL-006", "HDR-002"],
  "estimated_duration_seconds": 8,
  "created_at": "2026-07-31T12:07:44Z",
  "queued_at": "2026-07-31T12:07:44Z",
  "security_score": null,
  "failure": null
}
```

`verifying_rules` is returned so the user can see exactly what will be re-checked. This makes the remediation loop in `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6 concrete: fix the issue, verify only that issue, get an answer in seconds.

A Verification Scan produces a Scan Session with its own findings, and updates the lifecycle of the source findings where appropriate. It never modifies the source scan, per `../03_DATABASE/finding_instances.md` §9.

## 5.4 Creation Gate Sequence

Creation passes six gates in order. Each returns a distinct code so the client can respond correctly.

```
POST /scans
     │
     ▼
1. Website owned and exists?           404 resource_not_found
     │
     ▼
2. Email verified?                     403 email_not_verified
     │
     ▼
3. Website verified and not archived?   403 website_not_verified
                                        409 website_archived
     │
     ▼
4. Monthly quota available?             429 scan_quota_exceeded
     │
     ▼
5. Concurrency available?
   per user                             429 scan_concurrency_exceeded
   per website                          409 scan_already_running
     │
     ▼
6. Per-domain capacity?                 202 queued with queue_reason
     │
     ▼
Create Scan Session · enqueue · 202 Accepted
```

Gates 4 and 5 execute inside the creation transaction under a row lock on the user, per `RATE_LIMITING.md` §13. A check-then-insert would let two concurrent requests both observe the last remaining quota unit and both proceed.

Gate 6 queues rather than rejecting. Exceeding the platform-wide per-domain limit is not the caller's fault, so the scan is accepted with `queue_reason: "domain_concurrency"`.

## 5.5 Creation Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `email_not_verified` | Email address not confirmed |
| 403 | `website_not_verified` | Ownership not verified |
| 404 | `resource_not_found` | Unknown website, or not owned |
| 409 | `website_archived` | Website is archived |
| 409 | `scan_already_running` | A scan is already running for this website |
| 422 | `source_scan_required` | Verification scan without `source_scan_id` |
| 422 | `source_scan_invalid` | Source scan does not belong to this website or did not complete |
| 409 | `no_findings_to_verify` | Source scan has no open findings |
| 429 | `scan_quota_exceeded` | Monthly quota exhausted |
| 429 | `scan_concurrency_exceeded` | Per-user concurrency limit reached |
| 503 | `scan_queue_unavailable` | Redis or the broker is unavailable |

```json
403 Forbidden

{
  "error": {
    "code": "website_not_verified",
    "message": "This website must be verified before it can be scanned.",
    "category": "authorization",
    "details": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "verification_status": "unverified",
      "verification_url": "/api/v1/websites/3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8/verification"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T12:05:11Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/website_not_verified"
  }
}
```

The error names the endpoint that resolves it, so the frontend can route the user directly to verification.

---

# 6. Status and Progress

## 6.1 Request

```http
GET /api/v1/scans/{scan_id}/status
Authorization: Bearer <access_token>
```

## 6.2 Response — Running

```json
200 OK
Cache-Control: no-store

{
  "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
  "scan_status": "running",
  "progress_percent": 62,
  "current_stage": "wordpress_security",
  "stages_completed": 8,
  "stages_total": 11,
  "rules_executed": 29,
  "rules_total": 47,
  "findings_so_far": 9,
  "started_at": "2026-07-31T12:05:14Z",
  "elapsed_seconds": 18.2,
  "estimated_remaining_seconds": 11,
  "is_terminal": false
}
```

## 6.3 Response — Completed

```json
200 OK

{
  "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
  "scan_status": "completed",
  "progress_percent": 100,
  "current_stage": null,
  "stages_completed": 11,
  "stages_total": 11,
  "rules_executed": 47,
  "rules_total": 47,
  "findings_so_far": 14,
  "started_at": "2026-07-31T12:05:14Z",
  "completed_at": "2026-07-31T12:05:43Z",
  "elapsed_seconds": 29.1,
  "estimated_remaining_seconds": 0,
  "is_terminal": true,
  "security_score": 79,
  "grade": "C"
}
```

## 6.4 Design Notes

**Why a separate endpoint.** The full scan resource is roughly forty fields; polling it every two seconds transfers all of them to learn one. The status sub-resource is small and served from Redis progress state rather than PostgreSQL, which is why it carries a 600-per-minute limit in `RATE_LIMITING.md` §5.2.

**`is_terminal` exists so clients do not have to hardcode the terminal set.** A client that enumerates `completed`, `failed`, `cancelled`, `timed_out` will poll forever when a new terminal state is added. Adding an enum member is non-breaking under `VERSIONING.md` §4, so the server must provide the derived answer.

**`current_stage` maps to scanner module execution order** from `../02_SCANNER/SCANNER_MODULES.md` §4, giving the interface something meaningful to display: "Checking WordPress security" rather than an unlabelled bar.

**`findings_so_far` is provisional** and may increase until the scan completes. It is shown to make progress feel real; the authoritative count is on the completed resource.

**`estimated_remaining_seconds` is an estimate** derived from historical durations for this website and rule set. It is not a guarantee and may adjust upward.

## 6.5 Polling Contract

```
POST /scans → 202
      │
      ▼
GET /scans/{id}/status   every 2 seconds
      │
      ▼
is_terminal == true?
      │
  ┌───┴────┐
  no      yes
  │        │
  └─loop   ▼
       GET /scans/{id}   full result, once
```

Clients poll the status endpoint, not the scan resource, and stop immediately on `is_terminal`. Continuing to poll a terminal scan is the single most common source of wasted API budget (`RATE_LIMITING.md` §11.3).

Phase 2 replaces polling with `scan.completed` webhook delivery for server-side consumers (`WEBHOOKS.md` §4.2). Polling remains supported for browsers indefinitely.

---

# 7. Retrieve a Scan

```http
GET /api/v1/scans/{scan_id}
Authorization: Bearer <access_token>
```

Returns the representation in §3.2.

| Scan State | `Cache-Control` |
|------------|-----------------|
| `pending`, `queued`, `running` | `no-store` |
| `completed`, `failed`, `cancelled`, `timed_out` | `private, max-age=300, must-revalidate` |

Terminal scans are cacheable because they are immutable — a cached copy can never be stale-but-wrong, per `API_GUIDELINES.md` §11.

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown scan, or not owned |

---

# 8. Failure Reporting

## 8.1 A Failed Scan Is a Successful Read

Per `API_GUIDELINES.md` §12 and `ERROR_HANDLING.md` §5.2, reading a failed scan returns `200 OK`. The HTTP request succeeded; the scan did not.

```json
200 OK

{
  "scan_id": "e5a7b9c1-4f6a-4d8b-9e1f-3a5b7c9d1e3f",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_number": 29,
  "scan_type": "full_scan",
  "scan_status": "failed",
  "created_at": "2026-07-31T12:10:00Z",
  "queued_at": "2026-07-31T12:10:00Z",
  "started_at": "2026-07-31T12:10:03Z",
  "completed_at": "2026-07-31T12:10:48Z",
  "duration_seconds": 45.2,
  "security_score": null,
  "grade": null,
  "risk_level": null,
  "finding_count": null,
  "rules_executed": 6,
  "rules_total": 47,
  "rules_failed": 0,
  "retry_count": 3,
  "has_artifact": true,
  "ai_summary_available": false,
  "failure": {
    "code": "target_unreachable",
    "message": "The website did not respond within the connection timeout.",
    "category": "scanner",
    "failed_at": "2026-07-31T12:10:48Z",
    "failed_stage": "http",
    "retryable": true,
    "retry_count": 3,
    "details": {
      "target_url": "https://example.com",
      "attempts": 3,
      "last_error": "connection_timeout",
      "timeout_seconds": 15
    },
    "guidance": "Confirm the website is publicly reachable and not blocking automated requests. If a firewall or WAF is in place, allowlist the InspectWP scanner."
  }
}
```

## 8.2 Failure Fields

| Field | Description |
|-------|-------------|
| `code` | Scanner error code from `ERROR_HANDLING.md` §8.7 |
| `message` | Human-readable description |
| `category` | Always `scanner` |
| `failed_at` | When the failure was recorded |
| `failed_stage` | Scanner module that was executing |
| `retryable` | Whether a new scan could succeed |
| `retry_count` | Automatic retries already attempted |
| `details` | Code-specific context |
| `guidance` | Actionable remediation text |

`guidance` is included because a scan failure is often something the *user* must fix — a WAF blocking the scanner, an unreachable host, a TLS misconfiguration. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that users are never left wondering how to resolve an issue, and that applies to scan failures as much as to findings.

## 8.3 Failed Scans Are Preserved

`../03_DATABASE/scan_sessions.md` §7 requires failed scans to retain execution logs. A failed scan keeps its Scan Artifact containing whatever was collected before the failure, and remains in scan history permanently.

Failed scans consume quota. The scan was attempted, and the target's resources were consumed by the attempt. Not counting it would let a misconfigured site be scanned without limit.

## 8.4 Automatic Retry

Transient failures are retried by the worker up to three times with backoff before the scan is marked failed. `retry_count` reports how many occurred. Non-retryable failures — `target_now_private`, `content_too_large` — fail immediately.

Retries are invisible to the client: the scan stays `running` throughout and reaches `failed` only after retries are exhausted.

---

# 9. Cancellation

```http
POST /api/v1/scans/{scan_id}/cancel
Authorization: Bearer <access_token>
```

```json
200 OK

{
  "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
  "scan_status": "cancelled",
  "cancelled_at": "2026-07-31T12:06:02Z",
  "completed_at": "2026-07-31T12:06:02Z",
  "quota_refunded": true
}
```

## 9.1 What Can Be Cancelled

| Current State | Cancellable | Result |
|---------------|:-----------:|--------|
| `pending` | Yes | `cancelled`, quota refunded |
| `queued` | Yes | `cancelled`, quota refunded |
| `running` | No | `409 scan_not_cancellable` |
| Terminal states | No | `409 scan_not_cancellable` |

## 9.2 Why Running Scans Cannot Be Cancelled

A running scan has already issued requests to the target website. Killing it mid-execution would consume the target's resources while producing no usable record — the worst of both outcomes.

A Full Scan completes within 30 seconds, so the wait is short, and the resulting immutable Scan Session at least justifies the cost already imposed on the target. This is the same reasoning that lets running scans finish during account suspension (`users.md` §10.4).

Queued scans have consumed nothing, so cancelling them is free and refunds quota.

## 9.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown scan, or not owned |
| 409 | `scan_not_cancellable` | Scan is running or already terminal |

---

# 10. Scan Artifact

## 10.1 Purpose

`ADR-011` requires every completed scan to generate a Scan Artifact — the canonical raw snapshot of what the scanner observed. `../02_SCANNER/RULE_ENGINE.md` §19 makes it the single source of truth for reporting.

The Artifact is what makes a scan reproducible. `../03_DATABASE/scan_sessions.md` §22 requires that every security assessment be reproducible from its Artifact, and this endpoint is how that promise is honoured externally.

## 10.2 Request

```http
GET /api/v1/scans/{scan_id}/artifact
Authorization: Bearer <access_token>
```

## 10.3 Response

```json
200 OK
Cache-Control: private, max-age=300, must-revalidate

{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "artifact_version": "1.0",
  "captured_at": "2026-07-31T11:42:38Z",

  "target": {
    "requested_url": "https://example.com",
    "final_url": "https://example.com/",
    "redirect_chain": [
      { "url": "http://example.com", "status": 301, "location": "https://example.com/" },
      { "url": "https://example.com/", "status": 200, "location": null }
    ],
    "resolved_ip": "203.0.113.10",
    "ip_version": "ipv4",
    "country_code": "DE"
  },

  "http": {
    "status_code": 200,
    "http_version": "HTTP/2",
    "response_time_ms": 184,
    "content_type": "text/html; charset=UTF-8",
    "content_length": 48213,
    "compression": "br",
    "headers": {
      "server": "nginx",
      "x-powered-by": "PHP/8.2.14",
      "strict-transport-security": null,
      "content-security-policy": null,
      "x-frame-options": "SAMEORIGIN",
      "x-content-type-options": "nosniff",
      "referrer-policy": "strict-origin-when-cross-origin",
      "cache-control": "no-cache, must-revalidate"
    },
    "methods_allowed": ["GET", "POST", "HEAD", "OPTIONS"]
  },

  "tls": {
    "https_enabled": true,
    "tls_version": "TLS 1.3",
    "cipher_suite": "TLS_AES_256_GCM_SHA384",
    "certificate": {
      "subject": "example.com",
      "issuer": "Let's Encrypt R3",
      "valid_from": "2026-07-14T00:00:00Z",
      "valid_to": "2026-10-12T00:00:00Z",
      "days_until_expiry": 73,
      "self_signed": false,
      "chain_valid": true,
      "san": ["example.com", "www.example.com"]
    },
    "hsts_present": false
  },

  "dns": {
    "a": ["203.0.113.10"],
    "aaaa": ["2001:db8::10"],
    "mx": ["10 mail.example.com"],
    "ns": ["ns1.example-dns.net", "ns2.example-dns.net"],
    "txt": ["v=spf1 include:_spf.example.com ~all"],
    "spf_present": true,
    "dmarc_present": false,
    "dkim_present": false,
    "dnssec_enabled": false
  },

  "cookies": [
    {
      "name": "PHPSESSID",
      "secure": false,
      "http_only": true,
      "same_site": null,
      "expires": null,
      "path": "/"
    }
  ],

  "technology": {
    "platform": "wordpress",
    "wordpress_version": "6.5.2",
    "wordpress_version_source": "generator_meta_tag",
    "theme": "twentytwentyfour",
    "server_software": "nginx",
    "php_version": "8.2.14",
    "cdn": "Cloudflare",
    "waf_detected": true,
    "hosting_provider": "Kinsta",
    "cache_layer": "Varnish"
  },

  "wordpress": {
    "detected": true,
    "detection_confidence": "high",
    "login_url": "https://example.com/wp-login.php",
    "xmlrpc_accessible": true,
    "rest_api_accessible": true,
    "rest_api_users_exposed": false,
    "readme_accessible": false,
    "directory_listing_uploads": false
  },

  "files": {
    "robots_txt": { "present": true, "sitemap_declared": true },
    "sitemap_xml": { "present": true, "url_count": 148 },
    "security_txt": { "present": false }
  },

  "execution": {
    "scanner_version": "1.0.0",
    "rule_set_version": "2026.07.1",
    "rules_executed": 47,
    "rules_passed": 33,
    "rules_skipped": 0,
    "rules_failed": 0,
    "total_http_requests": 14,
    "duration_seconds": 28.4,
    "rule_log": [
      { "rule_id": "HDR-001", "duration_ms": 2,  "result": "finding" },
      { "rule_id": "HDR-003", "duration_ms": 1,  "result": "passed" },
      { "rule_id": "SSL-004", "duration_ms": 41, "result": "passed" },
      { "rule_id": "WP-003", "duration_ms": 210, "result": "finding" }
    ]
  }
}
```

## 10.4 Design Notes

**Headers with `null` values are meaningful.** `"strict-transport-security": null` records that the header was *absent*, which is what `HDR-001 Missing HSTS Header` detected. Omitting absent headers would discard the evidence for every missing-header finding.

**No response bodies are included.** The Artifact records metadata, headers, and extracted values, not full HTML. Page bodies would make the Artifact enormous, and could contain personal data that has no business being stored indefinitely.

**`rule_log` provides per-rule timing and outcome,** satisfying the logging requirement in `../02_SCANNER/RULE_ENGINE.md` §22 and making scanner performance regressions diagnosable from production data.

**`total_http_requests` is recorded** so the platform can demonstrate how light its footprint on a target is — 14 requests for a full 47-rule audit. That number is the practical evidence behind the passive-scanning commitment.

**The Artifact is immutable,** listed among immutable records in `../03_DATABASE/DATABASE_SCHEMA.md` §16.

## 10.5 Page Size Limit

Requesting `artifact` fields on a scans collection is limited to `limit=10` per `PAGINATION.md` §5.1. Artifacts are the largest payload in the API.

## 10.6 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown scan, or not owned |
| 409 | `scan_not_completed` | Scan has not reached a terminal state |

A failed scan does have an Artifact containing partial data, so `scan_not_completed` applies only to `pending`, `queued`, and `running`.

---

# 11. Scan Comparison

## 11.1 Purpose

Comparison answers "what changed?" — the question behind the user journey in `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3, where a user fixes issues, rescans, and compares results.

Doing this server-side rather than in the client matters because the comparison logic must match what Verification Reports contain (`../03_DATABASE/reports.md` §9). One implementation guarantees the dashboard and the report agree.

## 11.2 Request

```http
GET /api/v1/scans/{scan_id}/comparison?against=b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e
Authorization: Bearer <access_token>
```

| Parameter | Required | Default |
|-----------|:--------:|---------|
| `against` | No | The previous completed scan of the same website |

## 11.3 Response

```json
200 OK
Cache-Control: private, max-age=300

{
  "current_scan": {
    "scan_id": "c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e",
    "scan_number": 27,
    "scan_type": "full_scan",
    "completed_at": "2026-07-31T12:05:43Z",
    "security_score": 79,
    "grade": "C"
  },
  "baseline_scan": {
    "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "scan_number": 26,
    "scan_type": "full_scan",
    "completed_at": "2026-07-31T11:42:38Z",
    "security_score": 82,
    "grade": "B"
  },

  "score": {
    "change": -3,
    "direction": "declined",
    "grade_changed": true
  },

  "severity_delta": {
    "critical": { "before": 1, "after": 1, "change": 0 },
    "high":     { "before": 3, "after": 4, "change": 1 },
    "medium":   { "before": 6, "after": 6, "change": 0 },
    "low":      { "before": 4, "after": 4, "change": 0 },
    "info":     { "before": 0, "after": 0, "change": 0 }
  },

  "resolved": [
    {
      "rule_id": "COK-001",
      "knowledge_base_id": "KB-COK-001",
      "title": "Missing Secure Flag",
      "severity": "high",
      "baseline_finding_id": "f6a8b0c2-5a7b-4e9c-8d1f-4a6b8c0d2e4f"
    }
  ],

  "introduced": [
    {
      "rule_id": "HDR-008",
      "knowledge_base_id": "KB-HDR-008",
      "title": "Insecure CORS Configuration",
      "severity": "high",
      "current_finding_id": "a7b9c1d3-6b8c-4f0d-9e2a-5b7c9d1e3f5a"
    },
    {
      "rule_id": "SRV-002",
      "knowledge_base_id": "KB-SRV-002",
      "title": "TRACE Method Enabled",
      "severity": "high",
      "current_finding_id": "b8c0d2e4-7c9d-4a1e-8f3b-6c8d0e2f4a6b"
    }
  ],

  "persisting": [
    {
      "rule_id": "FIL-006",
      "knowledge_base_id": "KB-FIL-006",
      "title": "Environment File Exposure",
      "severity": "critical",
      "baseline_finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "current_finding_id": "d9e1f3a5-8d0e-4b2f-9a4c-7d9e1f3a5b7c",
      "first_detected_at": "2026-07-24T10:12:00Z",
      "occurrences": 4
    }
  ],

  "reappeared": [],

  "summary": {
    "resolved_count": 1,
    "introduced_count": 2,
    "persisting_count": 12,
    "reappeared_count": 0,
    "net_change": 1
  },

  "computed_at": "2026-07-31T12:12:00Z"
}
```

## 11.4 Classification Rules

Comparison is by `rule_id`, not by `finding_id`. Finding Instances are per-scan and immutable, so the same issue produces a different `finding_id` on every scan; the rule is what identifies the issue across time.

| Category | Definition |
|----------|-----------|
| `resolved` | Open in the baseline, absent in the current scan |
| `introduced` | Absent in the baseline, present in the current scan, never seen before on this website |
| `persisting` | Present in both |
| `reappeared` | Present in the current scan, absent in the baseline, but previously resolved on this website |

The distinction between `introduced` and `reappeared` matters. `../03_DATABASE/finding_instances.md` §9 identifies "Reappeared" as a distinct verification outcome, and a regression deserves different attention from a first-time detection: it means a fix was undone, which usually indicates a deployment or configuration process problem rather than an unknown weakness.

`persisting` entries carry `first_detected_at` and `occurrences`, so an issue open across four scans is visibly stale rather than looking newly reported.

## 11.5 Comparison Constraints

| Constraint | Behaviour |
|------------|-----------|
| Both scans must be `completed` | Otherwise `409 scan_not_completed` |
| Both must belong to the same website | Otherwise `422 source_scan_invalid` |
| Different rule set versions | Permitted; `rule_set_changed: true` is added |
| Comparing a Verification Scan | Permitted; only verified rules are compared |
| Comparing a scan with itself | `422 validation_failed` |

When rule set versions differ, a rule may be absent because it was removed rather than because the issue was fixed. The flag warns the client, and such rules are reported in a `rules_no_longer_available` array rather than counted as resolved. Silently reporting a removed rule as a fix would tell the user they solved a problem they never touched.

---

# 12. Scan Summary

## 12.1 Purpose

The summary combines scan results with the AI narrative for the scan detail page and for report headers.

## 12.2 Request

```http
GET /api/v1/scans/{scan_id}/summary
Authorization: Bearer <access_token>
```

## 12.3 Response

```json
200 OK
Cache-Control: private, max-age=300

{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "scan_number": 26,
  "completed_at": "2026-07-31T11:42:38Z",

  "score": {
    "security_score": 82,
    "grade": "B",
    "risk_level": "medium",
    "algorithm_version": "1.0"
  },

  "category_scores": [
    { "category": "http_security_headers",  "score": 62,  "weight": 0.25, "findings": 5 },
    { "category": "ssl_tls",                "score": 100, "weight": 0.25, "findings": 0 },
    { "category": "cookies",                "score": 70,  "weight": 0.15, "findings": 3 },
    { "category": "wordpress",              "score": 78,  "weight": 0.20, "findings": 3 },
    { "category": "information_disclosure", "score": 85,  "weight": 0.10, "findings": 2 },
    { "category": "files_and_directories",  "score": 40,  "weight": 0.05, "findings": 1 }
  ],

  "findings": {
    "total": 14,
    "critical": 1,
    "high": 3,
    "medium": 6,
    "low": 4,
    "info": 0
  },

  "execution": {
    "rules_total": 47,
    "rules_executed": 47,
    "rules_passed": 33,
    "rules_skipped": 0,
    "rules_failed": 0,
    "duration_seconds": 28.4,
    "total_http_requests": 14
  },

  "ai_summary": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "generated_at": "2026-07-31T11:42:52Z",
    "executive_summary": "This website has strong transport security but is missing several browser protection headers. One critical issue requires immediate attention: an environment configuration file is publicly accessible and may expose database credentials.",
    "risk_narrative": "The exposed environment file is the most urgent problem, as it can disclose credentials that grant direct access to the site's database. The missing Content-Security-Policy header increases exposure to cross-site scripting, and cookies lacking the Secure attribute may be transmitted over unencrypted connections.",
    "recommended_priorities": [
      "Remove or block public access to the exposed environment file",
      "Add a Content-Security-Policy header",
      "Set the Secure and SameSite attributes on session cookies"
    ]
  },

  "computed_at": "2026-07-31T12:14:00Z"
}
```

## 12.4 AI Content Rules

`../01_ARCHITECTURE/ARCHITECTURE.md` §4 and `ADR-015` state that AI never performs detection and only explains verified findings. Three consequences appear in this payload:

**AI content is a separate object.** It never merges into score or finding fields, so no client can mistake generated prose for detection output.

**`provider` and `model` are disclosed.** `ADR-015` mandates provider abstraction to avoid vendor lock-in, and the interface should be able to tell a user which model produced the narrative.

**AI absence is not a failure.** When generation has not run, is rate limited, or the provider is unavailable, the object degrades gracefully:

```json
"ai_summary": {
  "available": false,
  "status": "provider_unavailable",
  "message": "The AI summary could not be generated. Findings and score are unaffected."
}
```

The scan, its score, and its findings remain complete and correct. This is the practical meaning of AI being supplementary: the deterministic pipeline never depends on it.

## 12.5 Category Scores

`category_scores` exposes the weighted contribution described in `../00_OVERVIEW/01_PRD.md` §11, where categories contribute weighted scores and the algorithm remains configurable. Weights are returned alongside scores so the overall figure is explainable rather than opaque — which is what `../00_OVERVIEW/00_PROJECT_VISION.md` §8 means by transparency.

`algorithm_version` is recorded so a historical score remains interpretable after the algorithm changes. `../03_DATABASE/scan_sessions.md` §8 requires the scoring algorithm to be versioned for exactly this reason.

---

# 13. Nested Collections

## 13.1 Findings

```http
GET /api/v1/scans/{scan_id}/findings?severity[gte]=high&sort=severity&limit=50
```

Returns the findings produced by this scan, using the representation and filters in `findings.md`. Unlike `GET /websites/{id}/findings`, this collection is inherently scoped to one immutable scan, so there is no history parameter.

## 13.2 Reports

```http
GET /api/v1/scans/{scan_id}/reports
POST /api/v1/scans/{scan_id}/reports
```

Reports are specified in `reports.md`. Generation is asynchronous and returns `202 Accepted`.

---

# 14. List Scans

```http
GET /api/v1/scans?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8&scan_status=completed&sort=-started_at&limit=25
Authorization: Bearer <access_token>
```

Per `FILTERING_AND_SORTING.md` §5.3 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `website_id`, `project_id`, `scan_status`, `scan_type`, `trigger_source`, `security_score`, `grade`, `risk_level`, `started_at`, `completed_at`, `scanner_version`, `rule_set_version` |
| Sortable | `started_at`, `completed_at`, `security_score`, `scan_number`, `duration_seconds` |
| Default sort | `-started_at` |
| Searchable | Not searchable — see below |

Scans carry no free text. They are identified by website and time, both filterable and sortable, so a search parameter would have nothing meaningful to match.

Cursor pagination is mandatory here, and this collection is the clearest illustration of why `PAGINATION.md` §3.1 rejects offset pagination: scan sessions are append-only, new scans arrive at the front of the default ordering, and offset pagination would duplicate and skip rows mid-traversal.

---

# 15. Authorization and Rate Limits

## 15.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /scans` | — | own | own | own |
| `POST /scans` | — | ✔ gated | ✔ gated | ✔ gated |
| `GET /scans/{id}` | — | own | own | own |
| `GET /scans/{id}/status` | — | own | own | own |
| `POST /scans/{id}/cancel` | — | own | own | own |
| `GET /scans/{id}/findings` | — | own | own | own |
| `GET /scans/{id}/artifact` | — | own | own | own |
| `GET /scans/{id}/summary` | — | own | own | own |
| `GET /scans/{id}/comparison` | — | own | own | own |
| `GET` / `POST /scans/{id}/reports` | — | own | own | own |

Ownership resolves as `scan_sessions → websites → projects.user_id = current_user`.

Free Users see scan history within their retention window (`RATE_LIMITING.md` §7.1). Beyond it, scans return `403 plan_limit_exceeded` rather than `404` — the data exists and is preserved, it is simply not visible on the current plan. Returning `404` would imply the history had been destroyed, contradicting the permanence guarantee in `../03_DATABASE/scan_sessions.md` §18.

## 15.2 Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /scans` | `read` | 300/min |
| `POST /scans` | `scan` | 30/hour |
| `GET /scans/{id}` | `read` | 300/min |
| `GET /scans/{id}/status` | `status` | 600/min |
| `POST /scans/{id}/cancel` | `write` | 60/min |
| `GET /scans/{id}/findings` | `read` | 300/min |
| `GET /scans/{id}/artifact` | `read` | 300/min |
| `GET /scans/{id}/summary` | `read` | 300/min |
| `GET /scans/{id}/comparison` | `read` | 60/min |
| `POST /scans/{id}/reports` | `report` | 60/hour |

`POST /scans` is three orders of magnitude below the read limit because it is the only endpoint that causes InspectWP to make requests to a third party. `GET /scans/{id}/comparison` is reduced because it performs a set comparison across two findings collections.

---

# 16. Immutability Guarantees

The contract makes five promises about a completed scan. They are stated as guarantees because clients and reports depend on them.

| Guarantee | Consequence |
|-----------|-------------|
| Score, grade, and counts never change | A cached or exported scan can never disagree with the API |
| Findings and their evidence never change | Historical reports remain accurate and reproducible |
| `scanner_version` and `rule_set_version` are fixed | A historical result stays interpretable after engine changes |
| The Scan Artifact is never rewritten | The assessment can be reconstructed from raw observations |
| Knowledge Base references are versioned | Guidance revisions do not alter past reports |

Two things about a scan *can* change without violating immutability:

**Finding lifecycle status.** A user can acknowledge or resolve a finding. `../03_DATABASE/finding_instances.md` §5 permits lifecycle fields to change while requiring that evidence never be modified. Remediation tracking is metadata about a finding, not the detection itself.

**Derived AI content.** An AI summary can be generated after the fact or regenerated. It carries no detection weight, so adding it changes nothing about the assessment.

Everything else is frozen at completion. This is what allows a report generated in July 2026 to be regenerated in 2028 and produce the same findings, which is the reproducibility requirement in `../03_DATABASE/reports.md` §21.

---

# 17. Audit Events

Per `../03_DATABASE/scan_sessions.md` §19, each event records scan ID, website ID, user ID, timestamp, status, and duration.

| Event | Trigger |
|-------|---------|
| `scan.created` | `POST /scans` |
| `scan.queued` | Enqueued to the broker |
| `scan.started` | Worker began execution |
| `scan.completed` | Reached `completed` |
| `scan.failed` | Reached `failed` or `timed_out` |
| `scan.cancelled` | `POST /cancel` |
| `scan.retried` | Worker retried after a transient failure |
| `scan.report_generated` | A report completed for this scan |

These are the same domain events that Phase 2 delivers as webhooks (`WEBHOOKS.md` §4.1). Emitting them in Phase 1 is what makes webhook delivery an additive change rather than a service-layer rewrite.

---

# 18. Future Extensions

Aligned with `../03_DATABASE/scan_sessions.md` §20.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Scheduled scans | New `scheduler` member in `trigger_source`; schedule sub-resources |
| Scan queue priorities | New `priority` field |
| Incremental scans | New `scan_type` member |
| Webhook triggers | New `webhook` and `api` members in `trigger_source` |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Multi-region scanning | New `region` field on creation and on the resource |
| Distributed workers | New `worker_pool` metadata |
| Enterprise scheduling | New scheduling sub-resources |

## Phase 4

| Addition | API Impact |
|----------|-----------|
| Authenticated scans | New `scan_type` member; credential reference |
| Plugin and theme enumeration | New Artifact sections |
| File integrity analysis | New Artifact sections and rule categories |

Every addition is a new enum member, field, or sub-resource — non-breaking under `VERSIONING.md` §4. The reason the resource absorbs them is that the Artifact is a versioned open structure and `scan_type` is an extensible enum, so new capabilities add sections rather than reshaping existing ones.

---

# 19. Testing Requirements

| Test | Assertion |
|------|-----------|
| Creation returns 202 | With `Location` and a queued resource |
| Idempotency | Repeated creation with one key returns the original scan |
| Gate order | Each gate in §5.4 returns its documented code |
| Verification gating | Unverified website returns `website_not_verified` |
| Archived gating | Archived website returns `website_archived` |
| Quota atomicity | Concurrent creations cannot exceed the monthly quota |
| Per-website serialization | Concurrent creations cannot both start on one website |
| Domain queueing | A third concurrent scan on one domain is queued, not rejected |
| Verification scan requires source | Missing `source_scan_id` returns `source_scan_required` |
| Cross-website source | A source scan from another website returns `source_scan_invalid` |
| Verification rule selection | Only rules for the selected findings execute |
| Null semantics | An incomplete scan returns `null` counts, never `0` |
| Terminal detection | `is_terminal` is `true` for all four terminal states |
| Failed scan read | Returns `200` with a populated `failure` object |
| Failed scan preserved | Remains in history with its partial Artifact |
| Failed scan consumes quota | Quota is not refunded on failure |
| Cancellation of queued | Succeeds and refunds quota |
| Cancellation of running | Returns `scan_not_cancellable` |
| No mutation endpoints | `PATCH`, `PUT`, `DELETE` on a scan return `405` |
| Immutability | A completed scan's score and counts never change across reads |
| Artifact absence records | Absent headers appear as `null`, not omitted |
| Comparison classification | Resolved, introduced, persisting, and reappeared are correctly separated |
| Reappearance detection | A previously resolved finding is `reappeared`, not `introduced` |
| Rule set change flagged | Differing rule sets set `rule_set_changed` and populate `rules_no_longer_available` |
| Self-comparison rejected | Returns `validation_failed` |
| AI degradation | Provider unavailability yields `available: false` with a complete scan |
| Counts agree | Resource counts equal the filtered findings count |
| Retention behaviour | Beyond-window scans return `403`, not `404` |
| Cursor correctness | A new scan mid-traversal neither duplicates nor skips rows |
| Ownership isolation | Another user's scan returns `404`, not `403` |

The "no mutation endpoints" and "immutability" tests are the automated enforcement of `ADR-010`. If either fails, the platform's core historical-accuracy guarantee is broken regardless of what the documentation says.

---

# 20. Summary

The Scans API exposes the central execution record of InspectWP. A Scan Session is created asynchronously, polled through a lightweight status sub-resource, and frozen the moment it reaches a terminal state.

Creation is the most heavily gated operation in the API, and deliberately so: it is the only one that causes InspectWP to make requests to someone else's server. Six ordered gates — ownership, email verification, website verification, monthly quota, concurrency, and per-domain capacity — are checked before a scan is enqueued, with quota and concurrency evaluated inside the creation transaction so concurrent requests cannot both consume the last unit. No parameter exposes scan depth or aggressiveness, because `ADR-006` restricts the platform to passive analysis and intensity is not a client-tunable dimension.

The resource has no update or delete method. That absence is the contract expression of `ADR-010`: score, grade, counts, findings, evidence, engine versions, and the Scan Artifact are all frozen at completion. Only finding lifecycle status and derived AI content may change afterwards, because neither is part of the detection result. This is what allows a report generated today to be regenerated years later and produce identical findings.

Failure is reported on the resource rather than as an HTTP error, with a scanner error code and actionable guidance, because a scan failure is frequently something the website owner must fix. Comparison is computed server-side and distinguishes newly introduced findings from reappearing ones, since a regression indicates an undone fix rather than an unknown weakness. And throughout, `null` and `0` are held strictly apart — an incomplete scan has no finding count, and reporting zero would advertise the most favourable possible result for work that never ran.

---

# 21. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `WEBHOOKS.md`
- `websites.md`
- `findings.md`
- `reports.md`
- `knowledge_base.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../07_REPORTS/`

---

# 22. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Scans API specification |
