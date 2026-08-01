# InspectWP - JSON Report

**Project:** InspectWP  
**Document:** JSON Report Format  
**Format:** `json`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the JSON report format: the complete, machine-readable export of a scan.

`../03_DATABASE/reports.md` §6 lists JSON among the Phase 1 formats, and `../00_OVERVIEW/01_PRD.md` §7 names JSON export a functional requirement.

Its role is distinct from the other two. HTML and PDF are documents for a reader; JSON is data for a program. `../04_API/PAGINATION.md` §10.3 identifies it as the correct answer to bulk extraction — a consumer that needs a scan's complete findings should generate a JSON report rather than paginating the API, because a report is produced once by a worker and delivers the whole scan in one artifact.

The design principle that follows is self-containment: a JSON report must be usable without any further API call.

---

# 2. Scope

## In Scope

- Document structure
- Schema and its relationship to the API
- Metadata
- Findings with evidence and guidance
- Scan artifact inclusion
- AI summary
- Versioning
- Validation
- Type availability

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Generation pipeline | `REPORT_ENGINE.md` |
| HTML and PDF formats | `HTML_REPORT.md`, `PDF_REPORT.md` |
| Report contents per type | The type documents |
| API resource schemas | `../04_API/` resource documents |
| Storage and download | `STORAGE.md`, `EXPORTS.md` |

---

# 3. Availability

| Type | JSON |
|------|:----:|
| Technical | ✔ |
| Executive | ✖ |
| Verification | ✔ |

## 3.1 Executive JSON Does Not Exist

`../04_API/reports.md` §6.4 excludes it, and the reasoning is worth restating: an Executive report's value is in prose and layout, and a JSON serialization of it would be a strictly worse Technical JSON.

`EXECUTIVE_REPORT.md` §3 describes a reader who is deciding rather than fixing. There is no program in that role. A consumer wanting machine-readable output wants findings, evidence, and remediation — which is the Technical JSON.

Requesting it returns `422 report_format_unsupported`, and `../05_FRONTEND/REPORT_PAGE.md` §5.4 disables the combination in the interface so the error is not reached.

---

# 4. Structure

```json
{
  "report": { },
  "website": { },
  "scan": { },
  "score": { },
  "findings": [ ],
  "comparison": { },
  "artifact": { },
  "ai_summary": { }
}
```

| Key | Present In | Contents |
|-----|-----------|----------|
| `report` | All | Report metadata and versions |
| `website` | All | Website identity and detected infrastructure |
| `scan` | All | Scan Session metadata and statistics |
| `score` | All | Score, grade, category breakdown |
| `findings` | Technical | Findings with evidence and guidance |
| `comparison` | Verification | The four comparison groups |
| `artifact` | Technical | The Scan Artifact |
| `ai_summary` | All, when available | Narrative |

## 4.1 No Template

`REPORT_ENGINE.md` §7.5 notes that JSON has no template: the content model is serialized directly.

A template producing JSON would be a serializer written in a templating language, with escaping bugs a serializer does not have.

## 4.2 Serialization Rules

| Rule | Reason |
|------|--------|
| UTF-8, no BOM | Standard |
| 2-space indentation | Human-inspectable |
| Stable key order | `REPORT_ENGINE.md` §9.3 determinism |
| Timestamps RFC 3339 UTC with `Z` | Matches `../04_API/API_GUIDELINES.md` §3 |
| `null` for absent values, not omitted | See §4.3 |
| Numbers as numbers | A quoted `"9.1"` invites string handling |
| Enums as documented wire values | Matches `../04_API/API_GUIDELINES.md` §8.3 |

## 4.3 `null` Is Present, Unlike in AI Context

`../06_AI/CONTEXT_ENGINE.md` §8.2 omits `null` fields from AI context to save tokens.

The JSON report does the opposite. A consumer parsing the export needs a stable shape, and `../04_API/API_GUIDELINES.md` §8.2 distinguishes absent from `null` — a `security_score` of `null` means never scored, which is information. Omitting the key would force every consumer to distinguish "not present in this export" from "not applicable".

The rule the export inherits from the API is the one that matters: `null` and `0` are never interchangeable.

---

# 5. Schema Reuse

## 5.1 The Same Schemas as the REST API

`../04_API/reports.md` §6.5 makes the JSON report a self-contained export reusing the same schemas as the REST API, so a consumer already parsing `../04_API/scans.md` §12.3 needs no new types.

| Export Object | API Schema |
|---------------|-----------|
| `website` | `Website` |
| `scan` | `Scan` |
| `score` | Scan summary score and `category_scores` |
| `findings[]` | `Finding` |
| `findings[].evidence` | `FindingEvidence` |
| `findings[].knowledge_base` | `KnowledgeBaseArticle` |
| `comparison` | Scan comparison |
| `artifact` | `ScanArtifact` |
| `ai_summary` | Scan `ai_summary` |

## 5.2 Reuse Is a Deliberate Constraint

It is easy to design a bespoke export schema that is tidier than the API's. It would be a mistake.

A consumer building an integration parses the API for live data and the export for bulk data. Two schemas mean two parsers, two type definitions, and a class of bug where a field means one thing in one and something else in the other.

`../04_API/openapi.md` §11 generates types from the OpenAPI schema, and a consumer using those types can parse a JSON report with them.

## 5.3 The Export Adds Nothing Not in the API

Every field in a JSON report appears in some API response. The export is an aggregation, not an enrichment.

`README.md` §2.4 states the principle for reports generally: nothing appears that is not in the scan data.

---

# 6. Report Metadata

```json
{
  "report": {
    "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
    "report_type": "technical",
    "report_format": "json",
    "schema_version": "1.0",
    "report_version": "1.0",
    "generator_version": "1.0.3",
    "generated_at": "2026-07-31T11:43:11Z",
    "generated_by": {
      "display_name": "Priya Sharma",
      "company_name": "Sharma Digital"
    },
    "includes_evidence": true,
    "includes_artifact": true,
    "includes_ai_summary": true,
    "checksum": "sha256:9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a0d2f4b"
  }
}
```

## 6.1 `schema_version` Is Distinct From `report_version`

| Field | Governs |
|-------|---------|
| `schema_version` | The structure of this JSON document |
| `report_version` | The report definition — which sections exist |
| `generator_version` | The rendering implementation |

`REPORT_ENGINE.md` §10.1 defines the second and third. `schema_version` is specific to this format, and it exists because a JSON consumer needs to know whether its parser applies.

An HTML consumer is a human who adapts to a layout change. A JSON consumer is a program that breaks.

## 6.2 `schema_version` Follows the API's Versioning Discipline

`../04_API/VERSIONING.md` §4 permits additive change within a major version and requires a new major version for removals, renames, and type changes.

`schema_version` behaves identically:

| Change | Version |
|--------|---------|
| New optional key added | 1.1 |
| New enum member | 1.1 |
| Key removed | 2.0 |
| Key renamed | 2.0 |
| Type changed | 2.0 |

`JSON_REPORT.md` consumers carry the same obligations as API consumers: ignore unknown keys, tolerate unknown enum members.

## 6.3 The Checksum Is Inside the Document

`../04_API/reports.md` §9.4 returns it as a header and on the resource.

Including it inside the JSON is a small oddity — the checksum of a document cannot be computed over a document containing it. It is the checksum of the *stored artifact*, computed after serialization with a placeholder, then written in. `STORAGE.md` §6 specifies the mechanism.

Its value is that a consumer holding only the file can verify it against the API record.

## 6.4 `generated_by` Is Attribution, Not Identity

`display_name` and `company_name` from `../04_API/profile.md` §3.2.

No `user_id`, no email address. A JSON report is frequently the artifact that leaves an organization, and `../06_AI/PRIVACY.md` §4.2's classification of identifying data applies: the export attributes the assessment without exposing an account.

---

# 7. Website and Scan

```json
{
  "website": {
    "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
    "website_name": "Client A - Marketing Site",
    "primary_url": "https://example.com",
    "normalized_domain": "example.com",
    "platform": "wordpress",
    "server_software": "nginx",
    "hosting_provider": "Kinsta",
    "cdn": "Cloudflare",
    "waf_detected": true,
    "https_enabled": true,
    "tls_version": "TLS 1.3",
    "certificate_expires_at": "2026-10-12T00:00:00Z",
    "country_code": "DE"
  },

  "scan": {
    "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "scan_number": 26,
    "scan_type": "full_scan",
    "scan_status": "completed",
    "trigger_source": "manual",
    "source_scan_id": null,
    "started_at": "2026-07-31T11:42:10Z",
    "completed_at": "2026-07-31T11:42:38Z",
    "duration_seconds": 28.4,
    "scanner_version": "1.0.0",
    "rule_set_version": "2026.07.1",
    "score_algorithm_version": "1.0",
    "priority_algorithm_version": "1.0",
    "rules_total": 47,
    "rules_executed": 47,
    "rules_passed": 33,
    "rules_skipped": 0,
    "rules_failed": 0,
    "total_http_requests": 14,
    "retry_count": 0
  }
}
```

## 7.1 The Domain Is Present

`../06_AI/PRIVACY.md` §4.3 redacts the domain before anything reaches an AI provider. The JSON report does not redact it.

The difference is the recipient. An AI provider is a third party with no relationship to the customer; a JSON report is generated by the customer, for the customer, and identifies the asset it describes. A report that did not name the website would be useless.

## 7.2 Every Version Is Present

`../06_AI/REPORT_GENERATION.md` §11.2 requires every influencing version, and the JSON export is where a program can act on them.

A consumer comparing two exports needs to know whether a difference came from the website or from a rule set change. `../04_API/scans.md` §11.5 makes the same information available in the comparison for the same reason.

## 7.3 `total_http_requests` Is Included

`../04_API/scans.md` §10.4 records it as evidence of a light footprint, and `TECHNICAL_REPORT.md` §13.1 publishes it.

In the export it is machine-checkable: a consumer monitoring InspectWP's impact on their infrastructure can assert a bound.

---

# 8. Score

```json
{
  "score": {
    "security_score": 82,
    "grade": "B",
    "risk_level": "medium",
    "score_algorithm_version": "1.0",
    "finding_count": 14,
    "severity_counts": {
      "critical": 1, "high": 3, "medium": 6, "low": 4, "info": 0
    },
    "category_scores": [
      { "category": "ssl_tls", "score": 100, "weight": 0.25, "findings": 0 },
      { "category": "http_security_headers", "score": 62, "weight": 0.25, "findings": 5 },
      { "category": "wordpress", "score": 78, "weight": 0.20, "findings": 3 },
      { "category": "cookies", "score": 70, "weight": 0.15, "findings": 3 },
      { "category": "information_disclosure", "score": 85, "weight": 0.10, "findings": 2 },
      { "category": "files_and_directories", "score": 40, "weight": 0.05, "findings": 1 }
    ],
    "previous_scan": {
      "scan_id": "a1c3e5f7-9b2d-4e6a-8c1f-3d5b7a9c1e3f",
      "scan_number": 24,
      "security_score": 79,
      "grade": "C",
      "completed_at": "2026-07-30T09:14:09Z"
    }
  }
}
```

## 8.1 Weights Are Included

`../04_API/scans.md` §12.5 exposes them so the score is explainable, and `TECHNICAL_REPORT.md` §7.1 renders them.

In the export they make the score recomputable. A consumer can verify that the weighted category scores produce the stated total, which is a stronger form of the transparency `../00_OVERVIEW/00_PROJECT_VISION.md` §8 requires.

## 8.2 Category Order Is Weight Descending

Unlike `TECHNICAL_REPORT.md` §7.3, which sorts worst-score-first for a reader.

A machine-readable export sorts by a stable structural property rather than by a value, so two exports of different scans have the same category order and diffing them is meaningful.

---

# 9. Findings

```json
{
  "findings": [
    {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "rule_id": "FIL-006",
      "rule_version": "1.0.0",
      "knowledge_base_id": "KB-FIL-006",
      "knowledge_base_version": "1.0.0",
      "title": "Environment File Exposure",
      "category": "files_and_directories",
      "severity": "critical",
      "confidence": "high",
      "cvss_score": 9.1,
      "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
      "owasp_category": "A05:2021 Security Misconfiguration",
      "cwe_id": "CWE-538",
      "status": "detected",
      "detected_value": "https://example.com/.env returned HTTP 200",
      "evidence_summary": "Environment file publicly accessible, 412 bytes returned",
      "is_first_occurrence": true,
      "occurrence_count": 1,
      "first_detected_at": "2026-07-31T11:42:31Z",
      "detected_at": "2026-07-31T11:42:31Z",
      "priority_rank": 1,
      "priority_score": 130.0,

      "evidence": {
        "type": "http_response",
        "collected_at": "2026-07-31T11:42:31Z",
        "detection_method": "direct_request",
        "request": {
          "method": "GET",
          "url": "https://example.com/.env",
          "user_agent": "InspectWP-Scanner/1.0"
        },
        "response": {
          "status_code": 200,
          "content_type": "application/octet-stream",
          "content_length": 412
        },
        "observation": {
          "matched_pattern": "DB_PASSWORD=",
          "match_count": 1,
          "excerpt_redacted": true,
          "excerpt": "DB_HOST=localhost\nDB_USER=[redacted]\nDB_PASSWORD=[redacted]"
        },
        "verification_steps": [
          "Open https://example.com/.env in a browser or with curl.",
          "Confirm the server returns HTTP 200 with file contents rather than 403 or 404.",
          "After remediation, run a Verification Scan to confirm the file is no longer reachable."
        ],
        "reproducible": true
      },

      "knowledge_base": {
        "knowledge_base_id": "KB-FIL-006",
        "version": "1.0.0",
        "title": "Environment File Exposure",
        "summary": "…",
        "technical_explanation": "…",
        "common_causes": ["…"],
        "business_impact": "…",
        "technical_impact": "…",
        "severity": "critical",
        "cvss_score": 9.1,
        "owasp_category": "A05:2021 Security Misconfiguration",
        "cwe_id": "CWE-538",
        "remediation": {
          "summary": "…",
          "estimated_fix_time": "30 Minutes",
          "difficulty": "Medium",
          "required_skills": ["Hosting Panel", "SSH"],
          "steps": ["…"],
          "hosting_guides": [
            { "environment": "Nginx", "instructions": "…", "example": "location ~ /\\. {\n    deny all;\n    return 404;\n}" }
          ],
          "common_mistakes": ["…"]
        },
        "verification": { "summary": "…", "steps": ["…"] },
        "references": [
          { "title": "OWASP A05:2021", "url": "https://owasp.org/Top10/A05_2021-Security_Misconfiguration/", "source": "OWASP" }
        ]
      },

      "ai_explanation": {
        "available": true,
        "provider": "ollama",
        "model": "llama3.1:8b",
        "prompt_version": 1,
        "generated_at": "2026-07-31T11:42:55Z",
        "plain_language": "…",
        "priority_rationale": "…"
      }
    }
  ]
}
```

## 9.1 Findings Are Fully Expanded

Evidence and the Knowledge Base article are inlined, not referenced.

`../04_API/reports.md` §6.5 makes this the defining property of the export: findings are fully expanded with evidence and pinned Knowledge Base content, because an export that required follow-up API calls to be readable would not be an export.

## 9.2 The Knowledge Base Article Is at Its Pinned Version

`REPORT_ENGINE.md` §5.2 retrieves by `knowledge_base_version`, never current.

The export therefore carries a permanent record of the guidance issued for this finding. A consumer archiving JSON reports has a reproducible remediation history without depending on InspectWP retaining the article — which `../03_DATABASE/DATABASE_SCHEMA.md` §22 does, but an archive should not have to assume.

## 9.3 The Article Carries More Than the Report Renders

`hosting_guides`, `references`, and full `steps` all appear, including guides for environments the scan did not detect.

`TECHNICAL_REPORT.md` §10.6 orders hosting guidance by detection and renders the matching one first for a reader. The export includes all of them, because a consumer may be applying the fix in a different environment — a staging server on Apache where production runs Nginx.

## 9.4 `priority_rank` and `priority_score` Are Included

From `../06_AI/RISK_PRIORITIZATION.md` §5.

Their presence lets a consumer sort by the platform's ordering without reimplementing the algorithm, and `priority_algorithm_version` in `scan` records which version produced them. `../06_AI/RISK_PRIORITIZATION.md` §9.4 makes explainability a requirement, and an exported score with its version is the machine-readable form of it.

## 9.5 Evidence Redaction Is Marked

`excerpt_redacted: true` and `[redacted]` placeholders.

`../04_API/findings.md` §6.5 redacts secret-shaped values, and the flag tells a consumer that the excerpt is not the complete file contents. Without it, a program comparing byte counts would find a discrepancy and treat it as corruption.

## 9.6 Findings Are Ordered by Priority

`priority_rank` ascending, matching the ordering the reports use.

`../04_API/PAGINATION.md` §8.1 sorts the API's findings list by severity then recency. The export uses priority order because a consumer processing findings sequentially should encounter them in the order the platform recommends acting on them.

The `priority_rank` field makes the order explicit rather than implicit, so a consumer that re-sorts does not lose it.

## 9.7 Informational Findings Are Included

`WP-001 WordPress Detected` appears, with `priority_score: 0`.

`../06_AI/RISK_PRIORITIZATION.md` §5.2 weights info at zero so it never appears in a recommendation list, and `TECHNICAL_REPORT.md` §8.3 includes it in the count so the total matches the application. The export does both.

---

# 10. Comparison

Verification reports only.

```json
{
  "comparison": {
    "baseline_scan": {
      "scan_id": "a1c3e5f7-9b2d-4e6a-8c1f-3d5b7a9c1e3f",
      "scan_number": 24,
      "scan_type": "full_scan",
      "security_score": 79,
      "grade": "C",
      "completed_at": "2026-07-30T09:14:09Z"
    },
    "current_scan": {
      "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "scan_number": 26,
      "scan_type": "verification_scan",
      "security_score": 82,
      "grade": "B",
      "completed_at": "2026-07-31T11:42:38Z"
    },
    "score_change": 3,
    "direction": "improving",
    "grade_changed": true,
    "severity_delta": {
      "critical": { "before": 1, "after": 1, "change": 0 },
      "high":     { "before": 3, "after": 4, "change": 1 },
      "medium":   { "before": 6, "after": 6, "change": 0 },
      "low":      { "before": 5, "after": 4, "change": -1 },
      "info":     { "before": 0, "after": 0, "change": 0 }
    },
    "resolved": [
      { "rule_id": "COK-001", "knowledge_base_id": "KB-COK-001", "title": "Missing Secure Flag", "severity": "high",
        "first_detected_at": "2026-07-24T10:12:00Z", "occurrences_before_resolution": 3,
        "confirmed_resolved_by_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e" }
    ],
    "introduced": [
      { "rule_id": "HDR-008", "knowledge_base_id": "KB-HDR-008", "title": "Insecure CORS Configuration",
        "severity": "high", "first_detected_at": "2026-07-31T11:42:24Z", "new_in_rule_set": false }
    ],
    "reappeared": [],
    "persisting": [
      { "rule_id": "FIL-006", "knowledge_base_id": "KB-FIL-006", "title": "Environment File Exposure",
        "severity": "critical", "first_detected_at": "2026-07-24T10:12:00Z", "occurrences": 4,
        "retested_in_current_scan": true }
    ],
    "rule_set_changed": false,
    "rules_no_longer_available": [],
    "rules_new_in_current_set": [],
    "verification_scope": {
      "is_targeted": true,
      "rules_retested": ["FIL-006", "HDR-002", "COK-001"],
      "rules_carried_forward": 11
    }
  }
}
```

## 10.1 The Four Groups Are Exported As Computed

`REPORT_ENGINE.md` §5.3 loads them from `GET /scans/{id}/comparison` rather than deriving them, and `../04_API/reports.md` §6.3 explains why: one implementation means the report and the dashboard agree.

The export inherits that guarantee.

## 10.2 `verification_scope` Is the Export's Version of the Scope Qualification

`VERIFICATION_REPORT.md` §10 renders a prominent notice when the current scan was a verification scan, because a reader would otherwise conclude that carried-forward findings had been re-confirmed.

The export makes the same distinction machine-readable: `is_targeted`, the list of retested rules, and a count of carried-forward findings, plus `retested_in_current_scan` per persisting finding.

`VERIFICATION_REPORT.md` §10.3 calls this the most important qualification in the document, and a consumer building a remediation dashboard needs it as much as a reader does.

## 10.3 `new_in_rule_set` Distinguishes New Rules From New Findings

`VERIFICATION_REPORT.md` §11.3 notes that a finding from a rule introduced in the current rule set is newly *reported* rather than newly *introduced*.

The flag lets a consumer avoid counting it as a regression.

## 10.4 `occurrences_before_resolution` Records Remediation Latency

How many scans an issue was open before being confirmed resolved.

`VERIFICATION_REPORT.md` §9.1.2 renders it for a reader as the measure of remediation responsiveness. In the export it is the field an agency's reporting pipeline would aggregate to report mean time to remediation across a portfolio.

---

# 11. Scan Artifact

Technical reports only, when `include_artifact` is true.

```json
{
  "artifact": {
    "artifact_version": "1.0",
    "captured_at": "2026-07-31T11:42:38Z",
    "target": { "requested_url": "…", "final_url": "…", "redirect_chain": [ ], "resolved_ip": "203.0.113.10" },
    "http": { "status_code": 200, "http_version": "HTTP/2", "headers": { "strict-transport-security": null } },
    "tls": { "tls_version": "TLS 1.3", "certificate": { } },
    "dns": { "a": [ ], "spf_present": true, "dmarc_present": false },
    "cookies": [ ],
    "technology": { "platform": "wordpress", "wordpress_version": "6.5.2" },
    "wordpress": { "detected": true, "xmlrpc_accessible": true },
    "files": { "robots_txt": { "present": true } },
    "execution": { "rules_executed": 47, "total_http_requests": 14, "rule_log": [ ] }
  }
}
```

## 11.1 The Artifact Is the Reproducibility Record

`ADR-011` makes it the canonical snapshot, and `../03_DATABASE/scan_sessions.md` §22 requires every assessment to be reproducible from it.

Including it in the export means a consumer holding a JSON report holds everything needed to verify every finding independently — the raw observations, not only the conclusions drawn from them.

## 11.2 Absent Headers Are `null`, Not Omitted

`../04_API/scans.md` §10.4 notes that `"strict-transport-security": null` records that the header was *absent*, which is the evidence for a missing-header finding.

Omitting absent headers would discard the evidence for every finding of that class, and `TECHNICAL_REPORT.md` §10.5 renders the same information for a reader.

## 11.3 The Rule Log Is Included

`../04_API/scans.md` §10.4 records per-rule timing and outcome.

For a consumer it is the record of which checks ran, which passed, and which failed — the machine-readable form of `TECHNICAL_REPORT.md` §13.2's disclosure that a partial audit must not read as complete.

## 11.4 It Can Be Excluded

`include_artifact: false` omits the key entirely, which reduces a large export substantially. §13 covers size.

---

# 12. AI Summary

```json
{
  "ai_summary": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "prompt_version": 1,
    "generated_at": "2026-07-31T11:42:52Z",
    "executive_summary": "…",
    "risk_narrative": "…",
    "recommended_priorities": [ "…", "…", "…" ],
    "finding_groups": [
      { "name": "Browser protection headers", "rationale": "…", "rule_ids": ["HDR-001", "HDR-002", "HDR-003"] }
    ]
  }
}
```

## 12.1 Provider, Model, and Prompt Version Are All Recorded

`../06_AI/REPORT_GENERATION.md` §9.2 requires `prompt_version` in the export, and explains why: a downstream consumer comparing narrative across scans needs to know whether a difference came from the data or from a prompt change.

## 12.2 Unavailable Renders as an Explicit Object

```json
{
  "ai_summary": {
    "available": false,
    "status": "provider_unavailable",
    "provider": null,
    "model": null,
    "prompt_version": null,
    "executive_summary": null,
    "risk_narrative": null,
    "recommended_priorities": [],
    "finding_groups": []
  }
}
```

The key is present with `available: false` rather than omitted.

`HTML_REPORT.md` and `PDF_REPORT.md` omit AI sections when unavailable, because a reader encountering an empty heading reads a defect. A program is the opposite: a missing key forces it to distinguish "this export has no AI" from "this schema version has no AI field".

`../04_API/API_GUIDELINES.md` §8.2's rule about stable shapes applies to the export as much as to the API.

## 12.3 No Markdown

`../06_AI/PROMPTS.md` §8.4 forbids markdown in AI output. `../06_AI/REPORT_GENERATION.md` §9.3 notes that a `**bold**` marker renders as literal asterisks in a PDF.

In JSON it would be worse: a consumer rendering the narrative in its own interface would either display the markers or have to strip them. Structure is carried by the schema — `recommended_priorities` is an array — rather than by markup.

---

# 13. Size

| Report | Findings | Artifact | Size |
|--------|---------:|:--------:|-----:|
| Technical | 14 | ✔ | 280–450 KB |
| Technical | 14 | ✖ | 180–300 KB |
| Technical without evidence | 14 | ✖ | 90–160 KB |
| Technical | 60 | ✔ | 900 KB–1.6 MB |
| Technical | 200 | ✔ | 3–5 MB |
| Verification | — | ✖ | 40–90 KB |

## 13.1 The Knowledge Base Dominates

An expanded article with full remediation, hosting guides for eleven environments, and references is roughly 6–12 KB. Fourteen findings across nine distinct rules is around 80 KB of article content.

## 13.2 Articles Are Not Deduplicated

Three findings from `HDR-002` each carry the full article.

Deduplicating into a top-level `knowledge_base` map with references from findings would reduce size meaningfully. It is not done, because §9.1's self-containment property means a consumer can process `findings[]` as a stream of independent records — and a reference-based structure would require resolving a map, which is the follow-up lookup the export exists to avoid.

Compression handles the redundancy: `EXPORTS.md` §6 gzips downloads, and repeated article text compresses well.

## 13.3 No Page or Size Limit

`PDF_REPORT.md` §10.3 caps evidence above 150 findings, because a 150-page render is memory-intensive.

JSON has no equivalent limit. Serialization is linear and cheap, and `../04_API/reports.md` §7.4's guidance for a PDF size failure directs the user to JSON precisely because it has no ceiling.

A 200-finding export is 5 MB, which is unremarkable for a data file and unworkable for a document.

---

# 14. Validation

## 14.1 Generated Exports Are Validated

```
Serialize
      │
      ▼
Validate against the JSON Schema for schema_version
      │
   ┌──┴──────┐
   │         │
 valid    invalid
   │         │
   ▼         ▼
Store    Fail the report · log
```

`REPORT_ENGINE.md` §12.5 never stores a partial artifact, and an export failing its own schema is not stored either.

## 14.2 A Published JSON Schema

A JSON Schema document is published for each `schema_version`, generated from the same type definitions the API uses per `../04_API/openapi.md` §5.

A consumer can validate an export before processing it, which is the difference between a documented format and a format described in prose.

## 14.3 CI Asserts Schema Agreement

`../04_API/openapi.md` §9.4 runs a contract test asserting that live responses match the declared schema.

The export runs an equivalent check: every object in a generated JSON report validates against the corresponding API schema. §5.2 makes reuse a constraint, and this test is what keeps it true as both evolve.

---

# 15. JSON Report Rules

| Rule | Rationale |
|------|-----------|
| Executive JSON does not exist | It would be a worse Technical JSON |
| Serialized directly, no template | A template producing JSON is a mis-built serializer |
| Stable key order | Determinism |
| `null` present, not omitted | A program needs a stable shape |
| `null` and `0` never interchangeable | Inherited from the API |
| Same schemas as the REST API | One parser, one type set |
| The export adds nothing not in the API | Aggregation, not enrichment |
| `schema_version` separate from report and generator versions | A program breaks where a human adapts |
| `schema_version` follows the API's additive-change discipline | Consumers carry the same obligations |
| The checksum is inside the document | Verifiable from the file alone |
| `generated_by` is attribution without identity | The export leaves the organization |
| The domain is present, unlike in AI context | The recipient is the customer, not a third party |
| Findings fully expanded | An export requiring lookups is not an export |
| Articles at their pinned version | A permanent remediation record |
| All hosting guides included | The consumer may be in a different environment |
| `priority_rank` and `priority_score` included | Ordering without reimplementing the algorithm |
| Redaction is flagged | A byte-count discrepancy must not read as corruption |
| Findings ordered by priority, rank explicit | Sequential processing follows the recommendation |
| Informational findings included with score 0 | The total must match the application |
| `verification_scope` exported | The scope qualification must be machine-readable |
| `new_in_rule_set` flagged | A new rule is not a regression |
| Absent headers are `null`, not omitted | They are the evidence |
| The rule log is included | The record of what ran |
| `ai_summary` present with `available: false` | A missing key is ambiguous to a program |
| No markdown | A consumer would display or strip the markers |
| Articles not deduplicated | Self-containment beats size; compression handles it |
| No size or page ceiling | It is the documented remedy for a PDF size failure |
| Exports validated against a published schema | A documented format, not a described one |

---

# 16. Summary

The JSON report is the complete machine-readable export of a scan, and its organizing property is self-containment: findings arrive fully expanded with their evidence and their Knowledge Base article at the pinned version, so a consumer can process the file without a single follow-up API call. `../04_API/PAGINATION.md` §10.3 makes it the correct answer to bulk extraction for exactly that reason.

It reuses the REST API's schemas rather than defining a tidier bespoke structure, which is a deliberate constraint. A consumer parses the API for live data and the export for bulk data, and two schemas would mean two parsers and a class of bug where a field means one thing in one and something else in the other. A CI check asserts that every object in a generated export validates against its API schema, so the reuse survives both evolving.

Several conventions invert what the document formats do, because the reader is a program. `null` fields are present rather than omitted, and `ai_summary` appears with `available: false` rather than being dropped — a human seeing an empty heading reads a defect, while a program encountering a missing key cannot distinguish "no AI in this export" from "no AI field in this schema version". Findings are ordered by priority with the rank made explicit, so a consumer that re-sorts does not lose the platform's recommendation.

Two inclusions carry more weight than their size. The Scan Artifact means a consumer holds the raw observations rather than only the conclusions, which is what makes independent verification possible. And `verification_scope` makes machine-readable the qualification that `VERIFICATION_REPORT.md` §10.3 calls the most important in that report — that a targeted verification scan re-tested three rules and carried eleven findings forward untested. A remediation dashboard that missed that would report re-confirmed findings that were never re-checked.

---

# 17. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `STORAGE.md`
- `EXPORTS.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/profile.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/PAGINATION.md`
- `../04_API/VERSIONING.md`
- `../04_API/openapi.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/REPORT_GENERATION.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../06_AI/CONTEXT_ENGINE.md`
- `../06_AI/PRIVACY.md`
- `../06_AI/PROMPTS.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial JSON Report Format specification |
