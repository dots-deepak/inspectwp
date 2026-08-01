# InspectWP - Reports API

**Project:** InspectWP  
**Document:** Reports Resource  
**Database Table:** `reports`  
**Entity Document:** `../03_DATABASE/reports.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Report entity — the presentation layer of InspectWP.

`../03_DATABASE/reports.md` §1 defines a Report as a generated security document for a completed scan session, transforming raw scan data into structured output suitable for website owners, developers, security teams, managers, and executives. Every report is generated from an immutable scan and preserves the state of the findings at the time it was created.

Reports are where InspectWP's output leaves the platform. A PDF handed to a client, an HTML page shared with a developer, or a JSON export feeding a pipeline are all things that persist outside InspectWP's control. That gives this resource two properties the rest of the API does not have: generation is expensive and must be asynchronous, and output is immutable in a stronger sense than a database row, because copies already exist elsewhere.

---

# 2. Scope

## In Scope

- The Report resource representation
- Report generation and status polling
- Report types, formats, and their contents
- Download and streaming
- Regeneration semantics
- Metadata deletion
- Report sharing (Phase 2)

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Scan execution | `scans.md` |
| Finding representation | `findings.md` |
| Knowledge Base content | `knowledge_base.md` |
| Report templates, layout, typography, rendering | `../07_REPORTS/` |
| AI narrative generation | `../06_AI/` |
| Storage backends and object storage configuration | `../10_DEPLOYMENT/` |
| Report generation limits | `RATE_LIMITING.md` §9.1 |
| Entity semantics, index strategy, audit events | `../03_DATABASE/reports.md` |

This document specifies the *contract*: how a report is requested, tracked, and retrieved. What a report looks like on the page belongs to `../07_REPORTS/`.

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Description |
|-------|------|:--------:|-------------|
| `report_id` | uuid | No | Primary identifier |
| `scan_session_id` | uuid | No | Originating scan |
| `website_id` | uuid | No | Scanned website, denormalized for filtering |
| `project_id` | uuid | No | Owning project, denormalized for filtering |
| `report_name` | string | No | Generated display name |
| `report_type` | enum | No | `technical`, `executive`, `verification` |
| `report_format` | enum | No | `html`, `pdf`, `json` |
| `status` | enum | No | `generating`, `completed`, `failed`, `archived` |
| `report_version` | string | No | Report definition version |
| `generator_version` | string | No | Generator build that produced it |
| `file_size_bytes` | integer | Yes | Size of the stored artifact |
| `checksum` | string | Yes | SHA-256 of the artifact |
| `page_count` | integer | Yes | PDF only |
| `security_score` | integer | Yes | Score snapshot at generation |
| `grade` | enum | Yes | Grade snapshot |
| `risk_level` | enum | Yes | Risk level snapshot |
| `finding_count` | integer | Yes | Findings included |
| `includes_ai_summary` | boolean | No | Whether an AI narrative is present |
| `includes_evidence` | boolean | No | Whether evidence detail is included |
| `comparison_scan_id` | uuid | Yes | Baseline scan, verification reports only |
| `requested_at` | timestamp | No | When generation was requested |
| `generated_at` | timestamp | Yes | When generation completed |
| `generation_duration_ms` | integer | Yes | Generation time |
| `expires_at` | timestamp | Yes | When the stored artifact expires |
| `download_count` | integer | No | Times downloaded |
| `last_downloaded_at` | timestamp | Yes | Most recent download |
| `failure` | object | Yes | Failure detail; `null` unless failed |
| `created_at` | timestamp | No | Record creation |
| `updated_at` | timestamp | No | Last modification |

The API never exposes a storage path. `../03_DATABASE/reports.md` §13 keeps artifacts outside the database with only metadata persisted, and exposing the path would leak the storage layout and permit direct access that bypasses authorization. Retrieval is exclusively through §9.

## 3.2 Example

```json
{
  "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
  "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "report_name": "example.com - Technical Security Report - Scan 26",
  "report_type": "technical",
  "report_format": "pdf",
  "status": "completed",
  "report_version": "1.0",
  "generator_version": "1.0.3",
  "file_size_bytes": 1847293,
  "checksum": "sha256:9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a0d2f4b",
  "page_count": 18,
  "security_score": 82,
  "grade": "B",
  "risk_level": "medium",
  "finding_count": 14,
  "includes_ai_summary": true,
  "includes_evidence": true,
  "comparison_scan_id": null,
  "requested_at": "2026-07-31T11:43:02Z",
  "generated_at": "2026-07-31T11:43:11Z",
  "generation_duration_ms": 8940,
  "expires_at": null,
  "download_count": 3,
  "last_downloaded_at": "2026-07-31T14:22:07Z",
  "failure": null,
  "created_at": "2026-07-31T11:43:02Z",
  "updated_at": "2026-07-31T14:22:07Z"
}
```

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/reports` | List reports |
| `GET` | `/reports/{report_id}` | Retrieve report metadata |
| `GET` | `/reports/{report_id}/download` | Download the artifact |
| `POST` | `/reports/{report_id}/regenerate` | Regenerate as a new report |
| `DELETE` | `/reports/{report_id}` | Delete report metadata and artifact |
| `GET` | `/scans/{scan_id}/reports` | Reports for one scan |
| `POST` | `/scans/{scan_id}/reports` | Generate a report for a scan |
| `GET` | `/websites/{website_id}/reports` | Reports for one website |

Generation is rooted at the scan, not at `/reports`. A report cannot exist without a completed scan (`../03_DATABASE/reports.md` §7), so the scan is the natural parent for creation. `POST /reports` with a `scan_session_id` in the body would express the same thing while making the dependency optional-looking.

There is no `PATCH` or `PUT`. Reports are immutable under `../03_DATABASE/reports.md` §7, and a report already downloaded cannot be retroactively changed anyway — copies exist outside the platform.

---

# 5. Generate a Report

## 5.1 Request

```http
POST /api/v1/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e/reports
Authorization: Bearer <access_token>
Content-Type: application/json
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c

{
  "report_type": "technical",
  "report_format": "pdf",
  "include_evidence": true,
  "include_ai_summary": true
}
```

| Field | Type | Required | Default | Notes |
|-------|------|:--------:|---------|-------|
| `report_type` | enum | No | Profile `default_report_type` | `technical`, `executive`, `verification` |
| `report_format` | enum | No | Profile `default_report_format` | `html`, `pdf`, `json` |
| `include_evidence` | boolean | No | `true` for technical, `false` for executive | Whether to include evidence detail |
| `include_ai_summary` | boolean | No | `true` | Whether to include the AI narrative |
| `comparison_scan_id` | uuid | Conditional | Previous completed scan | Required semantics for `verification` |

Defaults come from the Profile, per `profile.md` §9. A client sending explicit values is unaffected; a client omitting them gets what the user configured.

## 5.2 Response

```http
202 Accepted
Location: /api/v1/reports/f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f

{
  "report_id": "f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f",
  "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "report_name": "example.com - Technical Security Report - Scan 26",
  "report_type": "technical",
  "report_format": "pdf",
  "status": "generating",
  "report_version": "1.0",
  "generator_version": "1.0.3",
  "estimated_duration_seconds": 10,
  "requested_at": "2026-07-31T12:30:14Z",
  "generated_at": null,
  "file_size_bytes": null,
  "checksum": null,
  "failure": null
}
```

`202 Accepted` because generation is asynchronous. `../03_DATABASE/reports.md` §18 requires reports to be generated by background workers and states that PDF generation must not block scan execution.

## 5.3 Reuse of an Existing Report

If a completed report already exists for the same scan, type, format, and options, it is returned instead of generating a duplicate:

```http
200 OK
Location: /api/v1/reports/e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e

{
  "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
  "status": "completed",
  "reused": true,
  "generated_at": "2026-07-31T11:43:11Z",
  "...": "..."
}
```

`200` rather than `202`, because nothing was accepted for processing — an existing resource was returned.

`../03_DATABASE/reports.md` §18 requires that previously generated reports be reused whenever possible. The reason is that a report generated from an immutable scan with identical options is byte-for-byte reproducible, so regenerating it is pure waste. Reuse does not consume generation quota, per `RATE_LIMITING.md` §9.1.

A client that genuinely wants a fresh artifact — for example after a generator upgrade — uses `POST /reports/{report_id}/regenerate` (§10).

## 5.4 Generation Gates

```
POST /scans/{scan_id}/reports
        │
        ▼
1. Scan owned and exists?          404 resource_not_found
        │
        ▼
2. Scan completed?                 409 scan_not_completed
        │
        ▼
3. Report type on this plan?       403 report_type_unavailable
        │
        ▼
4. Format valid for type?          422 report_format_unsupported
        │
        ▼
5. Existing report?                200 with reused: true
        │
        ▼
6. Generation quota available?      429 rate_limit_exceeded
        │
        ▼
7. Concurrency available?           429 rate_limit_exceeded
        │
        ▼
Create record · enqueue · 202 Accepted
```

Gate 2 is absolute. `../03_DATABASE/reports.md` §12 states that a report cannot be generated for failed, cancelled, or incomplete scans. A report from a partial scan would present an incomplete audit as a complete one, which is a correctness failure rather than a limitation.

## 5.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `report_type_unavailable` | Report type not available on this plan |
| 404 | `resource_not_found` | Unknown scan, or not owned |
| 409 | `scan_not_completed` | Scan is not `completed` |
| 422 | `report_format_unsupported` | Format invalid for this report type |
| 422 | `validation_failed` | Invalid field, or `verification` type on a scan with no baseline |
| 429 | `rate_limit_exceeded` | Generation rate or concurrency limit reached |

```json
409 Conflict

{
  "error": {
    "code": "scan_not_completed",
    "message": "Reports can only be generated from completed scans. This scan failed.",
    "category": "business",
    "details": {
      "scan_id": "e5a7b9c1-4f6a-4d8b-9e1f-3a5b7c9d1e3f",
      "scan_status": "failed",
      "failure_code": "target_unreachable"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T12:30:14Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/scan_not_completed"
  }
}
```

---

# 6. Report Types

Per `../03_DATABASE/reports.md` §5.

## 6.1 Technical Report

For developers and security engineers. Contents follow §9 of the entity document.

| Section | Included |
|---------|:--------:|
| Scan overview and metadata | ✔ |
| Website information and detected infrastructure | ✔ |
| Security score with category breakdown | ✔ |
| Executive summary | ✔ |
| Scan statistics and rule execution summary | ✔ |
| Findings, grouped by severity | ✔ |
| Evidence per finding | Optional, default on |
| Risk breakdown | ✔ |
| Knowledge Base guidance per finding | ✔ |
| Remediation steps with hosting-specific guidance | ✔ |
| Verification steps | ✔ |
| References — OWASP, CWE, CVSS | ✔ |
| AI narrative | Optional, default on |

Available to all plans, in all three formats.

## 6.2 Executive Report

For business stakeholders. Contents follow §9 of the entity document.

| Section | Included |
|---------|:--------:|
| Overall risk statement | ✔ |
| Security grade | ✔ |
| High-level findings by severity | ✔ |
| Business impact narrative | ✔ |
| Recommended priorities | ✔ |
| Security trend summary | ✔ |
| Technical evidence | ✖ |
| Per-finding remediation detail | ✖ |

Deliberately excludes evidence and per-finding remediation. An executive report that runs to forty pages of HTTP headers is not an executive report. This is `../00_OVERVIEW/00_PROJECT_VISION.md` §4's simplicity principle applied to output: reports should be understandable by both developers and non-technical users, which means producing different documents rather than one compromise.

Premium capability, per `AUTHENTICATION.md` §12.1.

## 6.3 Verification Report

Shows what changed between two scans. Contents follow §9 of the entity document.

| Section | Included |
|---------|:--------:|
| Previous scan summary | ✔ |
| Current scan summary | ✔ |
| Fixed issues | ✔ |
| Remaining issues | ✔ |
| Newly introduced issues | ✔ |
| Reappeared issues | ✔ |
| Security score comparison | ✔ |

Built from the same server-side comparison logic as `GET /scans/{scan_id}/comparison` (`scans.md` §11). One implementation guarantees the report and the dashboard agree — if they disagreed, one of them would be wrong and the user would have no way to tell which.

Requires `comparison_scan_id`, or defaults to the previous completed scan of the same website.

## 6.4 Format Availability

| Type | HTML | PDF | JSON |
|------|:----:|:---:|:----:|
| Technical | ✔ | ✔ | ✔ |
| Executive | ✔ | ✔ | ✖ |
| Verification | ✔ | ✔ | ✔ |

Executive JSON is not offered. An executive report is a narrative document; its value is in prose and layout, and a JSON serialization of it would be a strictly worse technical report. A consumer wanting machine-readable output wants the technical JSON.

## 6.5 JSON Format

The JSON format is the machine-readable export referenced in `../00_OVERVIEW/01_PRD.md` §7 and satisfies the bounded-export guidance in `PAGINATION.md` §10.3. It contains the complete scan in one artifact:

```json
{
  "report": {
    "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
    "report_type": "technical",
    "report_version": "1.0",
    "generator_version": "1.0.3",
    "generated_at": "2026-07-31T11:43:11Z"
  },
  "website": { "...": "Website resource fields" },
  "scan": { "...": "Scan Session resource fields" },
  "score": { "...": "score and category_scores from scans.md §12" },
  "findings": [
    {
      "...": "Finding resource fields",
      "evidence": { "...": "evidence object from findings.md §6" },
      "knowledge_base": { "...": "article at the recorded version" }
    }
  ],
  "artifact": { "...": "Scan Artifact from scans.md §10" },
  "ai_summary": { "...": "AI narrative" }
}
```

Every object reuses the same schemas as the corresponding REST resources, so a consumer that already parses the API needs no new type definitions. Findings are fully expanded with evidence and pinned Knowledge Base content, because an export must be self-contained — a JSON report that required follow-up API calls to be readable would not be an export.

---

# 7. Generation Status

## 7.1 Polling

```http
GET /api/v1/reports/{report_id}
Authorization: Bearer <access_token>
```

Reports use the resource itself for polling rather than a separate status sub-resource, unlike scans. The representation is small, generation takes seconds rather than tens of seconds, and there is no meaningful stage progression to report — so the additional endpoint would carry no information.

## 7.2 Generating

```json
200 OK
Cache-Control: no-store

{
  "report_id": "f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f",
  "status": "generating",
  "requested_at": "2026-07-31T12:30:14Z",
  "generated_at": null,
  "file_size_bytes": null,
  "checksum": null,
  "is_terminal": false,
  "failure": null
}
```

## 7.3 Completed

```json
200 OK
Cache-Control: private, max-age=300, must-revalidate

{
  "report_id": "f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f",
  "status": "completed",
  "requested_at": "2026-07-31T12:30:14Z",
  "generated_at": "2026-07-31T12:30:23Z",
  "generation_duration_ms": 9120,
  "file_size_bytes": 1847293,
  "checksum": "sha256:9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a0d2f4b",
  "page_count": 18,
  "is_terminal": true,
  "download_url": "/api/v1/reports/f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f/download",
  "failure": null
}
```

## 7.4 Failed

Consistent with scan failure reporting in `scans.md` §8, a failed report returns `200 OK` — the read succeeded.

```json
200 OK

{
  "report_id": "f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f",
  "status": "failed",
  "requested_at": "2026-07-31T12:30:14Z",
  "generated_at": null,
  "is_terminal": true,
  "failure": {
    "code": "report_generation_failed",
    "message": "PDF rendering exceeded the memory limit for this report.",
    "category": "infrastructure",
    "failed_at": "2026-07-31T12:30:41Z",
    "retryable": true,
    "details": {
      "stage": "pdf_render",
      "finding_count": 214
    },
    "guidance": "Try generating an HTML report, or a technical report without evidence, to reduce document size."
  }
}
```

`guidance` offers a path forward, because a failure the user can work around should say so.

## 7.5 Recommended Polling

| Property | Value |
|----------|-------|
| Interval | 2 seconds |
| Termination | `is_terminal == true` |
| Typical duration | HTML under 2s, PDF 5–15s, JSON under 3s |
| Timeout | 120 seconds, after which the report is marked failed |

---

# 8. List Reports

```http
GET /api/v1/reports?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8&report_type=technical&sort=-generated_at&limit=25
Authorization: Bearer <access_token>
```

Per `FILTERING_AND_SORTING.md` §5.5 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `scan_session_id`, `website_id`, `project_id`, `report_type`, `report_format`, `status`, `generated_at` |
| Sortable | `generated_at`, `report_type`, `file_size` |
| Default sort | `-generated_at` |
| Searchable | Not searchable |

Reports carry no meaningful free text: `report_name` is generated from the website and scan number, both of which are already filterable.

---

# 9. Download

## 9.1 Request

```http
GET /api/v1/reports/{report_id}/download
Authorization: Bearer <access_token>
```

## 9.2 Response

```http
200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="example.com-technical-security-report-scan-26.pdf"
Content-Length: 1847293
X-Checksum-SHA256: 9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a0d2f4b
Cache-Control: private, max-age=300, must-revalidate
ETag: "sha256-9b3f1e7c"

<binary PDF data>
```

This is the one endpoint that does not return JSON, as noted in `API_GUIDELINES.md` §3.

| Format | `Content-Type` |
|--------|----------------|
| `pdf` | `application/pdf` |
| `html` | `text/html; charset=utf-8` |
| `json` | `application/json; charset=utf-8` |

## 9.3 Streaming and Range Requests

Artifacts are streamed rather than buffered, per `../03_DATABASE/reports.md` §18. Range requests are supported so an interrupted download can resume:

```http
GET /api/v1/reports/{report_id}/download
Range: bytes=1048576-

206 Partial Content
Content-Range: bytes 1048576-1847292/1847293
```

## 9.4 Integrity Verification

`X-Checksum-SHA256` lets a client verify the artifact it received matches what was generated. The same value appears on the metadata resource as `checksum`.

This exists because a report is evidence. `../03_DATABASE/reports.md` §4 lists checksum as an output attribute, and a report presented to a client or an auditor should be verifiable as unmodified since generation.

## 9.5 HTML Reports Are Served as Downloads

HTML reports carry `Content-Disposition: attachment` rather than rendering inline.

An HTML report is a self-contained document containing scan output — including evidence excerpts and reflected values from the scanned site. Serving it inline from the API origin would render untrusted content in a security context, which is a stored cross-site scripting risk against InspectWP itself. `../01_ARCHITECTURE/ARCHITECTURE.md` §16's requirement to never trust user input applies to content harvested from a scanned website just as much as to form data.

The web application renders report views from API data instead. HTML reports exist for users who want a portable, self-contained file to archive or forward — the format is for distribution, not for in-app display.

## 9.6 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown report, or not owned |
| 409 | `report_not_ready` | Report is still generating |
| 409 | `report_generation_failed` | Generation failed; regenerate to retry |
| 410 | `report_expired` | Stored artifact expired |
| 500 | `report_file_missing` | Metadata exists but the artifact could not be read |

`report_file_missing` should never occur. It exists so that a storage inconsistency surfaces loudly rather than as a truncated download, and it is `retryable: safe` because a transient storage failure may resolve.

## 9.7 Download Accounting

Each download increments `download_count`, updates `last_downloaded_at`, and writes a `report.downloaded` audit event. This is a deliberate audit capability: knowing that a report containing security findings was retrieved, when, and by whom is relevant information for the account owner.

---

# 10. Regeneration

## 10.1 Request

```http
POST /api/v1/reports/{report_id}/regenerate
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "report_format": "html"
}
```

Optional fields override the original settings: `report_format`, `include_evidence`, `include_ai_summary`.

## 10.2 Response

```http
202 Accepted
Location: /api/v1/reports/a9c1b3d5-7f9a-4c1b-8d3e-5a7b9c1d3e5f

{
  "report_id": "a9c1b3d5-7f9a-4c1b-8d3e-5a7b9c1d3e5f",
  "regenerated_from_report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
  "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "report_type": "technical",
  "report_format": "html",
  "status": "generating",
  "generator_version": "1.1.0",
  "requested_at": "2026-07-31T12:35:02Z",
  "failure": null
}
```

## 10.3 Regeneration Creates a New Report

Regeneration never modifies the original. A new Report record is created with a new identifier, linked by `regenerated_from_report_id`.

`../03_DATABASE/reports.md` §7 states that generating a new report never modifies an existing report. The original remains downloadable with its original checksum — which matters because that checksum may already have been recorded by someone who received the document.

## 10.4 Findings Never Change on Regeneration

A report regenerated in 2028 from a scan performed in 2026 contains the **2026 findings, with the 2026 Knowledge Base guidance**.

Three mechanisms guarantee this:

| Mechanism | Source |
|-----------|--------|
| The scan is immutable | `ADR-010` |
| Findings store `knowledge_base_version` | `../03_DATABASE/DATABASE_SCHEMA.md` §17 |
| Reports regenerate from the Scan Artifact | `ADR-011`, `../02_SCANNER/RULE_ENGINE.md` §19 |

`../03_DATABASE/DATABASE_SCHEMA.md` §22 requires reports generated from historical scans to remain reproducible, and `../03_DATABASE/DATABASE_SCHEMA.md` §17 warns that reports must never regenerate historical findings using current Knowledge Base data.

What *can* differ is layout and prose polish, if the generator version changed. `generator_version` is recorded on every report so a difference between two artifacts from one scan is explainable rather than mysterious. The findings, evidence, score, and remediation guidance are identical.

## 10.5 Why Regeneration Exists

Three legitimate needs:

**A different format.** A user who generated HTML now needs a PDF for a client.

**Recovering an expired artifact.** Storage expiry may have removed the file while the metadata remains.

**Adding an AI summary.** A report generated during a provider outage has `includes_ai_summary: false`; regeneration can add the narrative, per `RATE_LIMITING.md` §9.2.

## 10.6 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown report, or not owned |
| 409 | `report_not_ready` | Original is still generating |
| 422 | `report_format_unsupported` | Requested format invalid for this type |
| 429 | `rate_limit_exceeded` | Generation rate or concurrency limit reached |

Regeneration consumes generation quota, because it performs real work.

---

# 11. Deletion

## 11.1 Request

```http
DELETE /api/v1/reports/{report_id}
Authorization: Bearer <access_token>
```

```http
204 No Content
```

## 11.2 What Deletion Removes

```
DELETE /reports/{report_id}
        │
        ▼
Stored artifact deleted from storage
        │
        ▼
Report record marked deleted
        │
        ▼
Scan Session      PRESERVED
Finding Instances PRESERVED
Scan Artifact     PRESERVED
        │
        ▼
Report can be regenerated from the scan at any time
```

`../03_DATABASE/reports.md` §14 states plainly that deleting a report must not delete the originating scan.

Report deletion is the one deletion in InspectWP that removes real data — the rendered artifact — and it is safe precisely because a report is derived. Everything needed to reproduce it byte-for-byte remains: the immutable scan, its findings, and its Artifact. `../03_DATABASE/DATABASE_SCHEMA.md` §12 lists `reports` among tables where soft delete is not allowed, because there is no historical information to preserve in a derived artifact that the source does not already contain.

This is also why deletion needs no typed confirmation, unlike project and website deletion. Nothing irrecoverable is lost.

## 11.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown report, or not owned |
| 409 | `report_not_ready` | Report is still generating |

---

# 12. Storage and Retention

## 12.1 Storage

Per `../03_DATABASE/reports.md` §13:

| Environment | Backend |
|-------------|---------|
| Development | Local file system |
| Production | Object storage |

The database holds metadata only: `report_id`, storage reference, `file_size_bytes`, `checksum`. Storage configuration belongs to `../10_DEPLOYMENT/`.

## 12.2 Retention

| Plan | Artifact Retention |
|------|--------------------|
| Free User | 90 days |
| Premium User | Indefinite |

When an artifact expires, the metadata record persists with `status: archived` and `expires_at` in the past. Download returns `410 report_expired`, and regeneration reproduces the artifact from the still-immutable scan.

This is the same principle as scan history retention in `RATE_LIMITING.md` §7.1: retention limits stored *artifacts*, never the underlying security record. A Free User beyond 90 days loses a cached PDF, not their scan history — and can recreate the PDF whenever they want.

---

# 13. Sharing — Phase 2

`../03_DATABASE/reports.md` §15 lists sharing as future support: public share links, expiring links, password protection, client portal sharing, and email delivery.

Planned surface:

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/reports/{report_id}/share` | Create a share link |
| `GET` | `/reports/{report_id}/shares` | List active links |
| `DELETE` | `/reports/{report_id}/shares/{share_id}` | Revoke a link |
| `GET` | `/shared/{share_token}` | Public retrieval, unauthenticated |

Design constraints already fixed, so that Phase 2 requires no change to this document's contract:

| Constraint | Reason |
|------------|--------|
| Links carry a high-entropy token, never a report UUID | A UUID must not double as a bearer credential |
| Expiry is mandatory, default 30 days, maximum 1 year | A permanent public link to security findings is a liability |
| Optional password protection | For findings that should not be readable by anyone holding the URL |
| Access is logged with IP and timestamp | The owner must be able to see who retrieved it |
| Revocation is immediate | Withdrawing access must be effective at once |
| `noindex` headers on shared responses | Search engines must never index a customer's findings |
| Sharing permission inherits from the website owner | Per `../03_DATABASE/reports.md` §15 |

A shared report exposes a customer's security weaknesses to whoever holds the link. Mandatory expiry and immediate revocation are the minimum controls that make the feature responsible rather than merely convenient.

---

# 14. Authorization and Rate Limits

## 14.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /reports` | — | own | own | own |
| `GET /reports/{id}` | — | own | own | own |
| `GET /reports/{id}/download` | — | own | own | own |
| `POST /reports/{id}/regenerate` | — | own | own | own |
| `DELETE /reports/{id}` | — | own | own | own |
| `POST /scans/{id}/reports` — technical | — | ✔ | ✔ | ✔ |
| `POST /scans/{id}/reports` — executive | — | ✖ | ✔ | ✔ |
| `POST /scans/{id}/reports` — verification | — | ✔ | ✔ | ✔ |

Ownership resolves as `reports → scan_sessions → websites → projects.user_id = current_user`. `website_id` and `project_id` are denormalized onto the report so filtering does not require the full join chain.

Report generation requires a verified email address, consistent with `AUTHENTICATION.md` §10.3.

## 14.2 Rate Limits

Per `RATE_LIMITING.md` §9.1:

| Endpoint | Bucket | Free | Premium |
|----------|--------|-----:|--------:|
| `GET /reports` | `read` | 300/min | 600/min |
| `GET /reports/{id}` | `read` | 300/min | 600/min |
| `GET /reports/{id}/download` | `download` | 30/min | 60/min |
| `POST /scans/{id}/reports` | `report` | 60/hour | 200/hour |
| `POST /reports/{id}/regenerate` | `report` | 60/hour | 200/hour |
| `DELETE /reports/{id}` | `write` | 60/min | 120/min |

Concurrent generations are capped at 2 for Free and 10 for Premium. PDF rendering is memory-intensive, so concurrency is limited in addition to rate.

Downloads have their own bucket because they stream multi-megabyte artifacts and are bandwidth-bound rather than compute-bound.

---

# 15. Audit Events

Per `../03_DATABASE/reports.md` §17, each event records report ID, user ID, website ID, timestamp, and action.

| Event | Trigger |
|-------|---------|
| `report.requested` | Generation requested |
| `report.generated` | Generation completed |
| `report.generation_failed` | Generation failed |
| `report.downloaded` | Artifact downloaded |
| `report.regenerated` | Regeneration requested |
| `report.deleted` | Report deleted |
| `report.expired` | Artifact expired under retention |
| `report.shared` | Share link created (Phase 2) |
| `report.share_accessed` | Shared link retrieved (Phase 2) |
| `report.share_revoked` | Share link revoked (Phase 2) |

`report.downloaded` and `report.share_accessed` are the events that matter most. A report contains a complete map of a website's security weaknesses, and knowing when it left the platform — and to where — is exactly the kind of record an account owner needs.

---

# 16. Future Extensions

Aligned with `../03_DATABASE/reports.md` §19.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| White-label branding | New `branding` object on generation; profile branding fields |
| Scheduled report delivery | New `/reports/schedules` sub-resource |
| Email delivery | New `delivery` object on generation |
| Custom templates | New `template_id` field |
| Sharing | Endpoints in §13 |
| Additional formats | New `docx`, `csv`, `markdown` members in `report_format` |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Compliance reports | New `report_type` members |
| Risk trend reports | New `report_type` member with a period parameter |
| Multi-website reports | Generation rooted at a project rather than a scan |
| Executive dashboards | New aggregate endpoints |

## Phase 4

| Addition | API Impact |
|----------|-----------|
| AI interactive reports | New conversational sub-resource |
| Natural language queries | New query endpoint |
| Live reports | New streaming representation |
| BI integrations | New export targets |

Multi-website reports are the one addition that changes the creation root. They would be created at `POST /projects/{project_id}/reports`, which is additive — a new endpoint alongside the existing scan-rooted one, not a replacement for it.

---

# 17. Testing Requirements

| Test | Assertion |
|------|-----------|
| Generation returns 202 | With `Location` and `status: generating` |
| Idempotency | Repeated generation with one key returns the original report |
| Reuse | An identical request returns `200` with `reused: true` |
| Reuse does not consume quota | Generation quota is unchanged on reuse |
| Failed scan blocked | Report generation returns `scan_not_completed` |
| Running scan blocked | Same |
| Executive plan gating | A Free User receives `report_type_unavailable` |
| Format validation | Executive JSON returns `report_format_unsupported` |
| No mutation | `PATCH` and `PUT` on a report return `405` |
| Download before ready | Returns `report_not_ready` |
| Checksum accuracy | `X-Checksum-SHA256` matches the artifact and the metadata |
| Range requests | A partial download resumes correctly |
| HTML served as attachment | `Content-Disposition: attachment` is present |
| Download accounting | `download_count` increments and an audit event is written |
| Regeneration creates a new record | The original is unchanged, with its original checksum |
| Regeneration reproducibility | Findings and Knowledge Base versions are identical to the original |
| Generator version recorded | A version change is visible on the new report |
| Deletion preserves the scan | The scan, findings, and Artifact remain; the report can be regenerated |
| Expired artifact | Download returns `410`; regeneration succeeds |
| Verification report requires a baseline | Missing comparison data returns `validation_failed` |
| Verification report agrees with comparison | Report content matches `GET /scans/{id}/comparison` |
| AI degradation | Provider unavailability yields a complete report with `includes_ai_summary: false` |
| Concurrency cap | Exceeding concurrent generations returns `rate_limit_exceeded` |
| Ownership isolation | Another user's report returns `404`, not `403` |

The "regeneration reproducibility" and "verification report agrees with comparison" tests are the ones that protect the product's credibility. A report that changes when regenerated, or that disagrees with the dashboard it was generated from, makes every other report suspect.

---

# 18. Summary

The Reports API turns immutable scan data into documents that leave the platform. Generation is asynchronous and rooted at the scan, because a report cannot exist without a completed one, and because PDF rendering must never block scan execution.

Three report types serve genuinely different audiences rather than compromising on one: a Technical report with full evidence and remediation, an Executive report that deliberately omits both, and a Verification report built from the same server-side comparison logic that drives the dashboard — so the two can never disagree. The JSON format is the machine-readable export, fully self-contained with expanded evidence and pinned Knowledge Base content, which is the correct answer to bulk extraction rather than paginating a history through the API.

Reports are immutable and reproducible. Regeneration creates a new record and never touches the original, whose checksum may already have been recorded by whoever received the document. A report regenerated years later contains the original findings with the original guidance, because the scan is immutable, findings pin their Knowledge Base version, and generation reads from the Scan Artifact. Only layout may differ, and `generator_version` makes that difference explainable.

Deletion is the one operation in InspectWP that removes real data, and it is safe for exactly one reason: a report is derived. Everything needed to reproduce it byte-for-byte remains behind. Retention works the same way — expiry removes a cached artifact, never the security record it was rendered from, so a user beyond their window loses a file rather than their history.

---

# 19. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `WEBHOOKS.md`
- `scans.md`
- `findings.md`
- `knowledge_base.md`
- `profile.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../07_REPORTS/`
- `../06_AI/`
- `../10_DEPLOYMENT/`

---

# 20. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Reports API specification |
