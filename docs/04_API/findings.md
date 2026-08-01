# InspectWP - Findings API

**Project:** InspectWP  
**Document:** Findings Resource  
**Database Table:** `finding_instances`  
**Entity Document:** `../03_DATABASE/finding_instances.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Finding Instance entity — the evidence repository of InspectWP.

`../03_DATABASE/finding_instances.md` §1 defines a Finding Instance as an immutable record of what the scanner observed at a particular point in time, containing the detection result, evidence, confidence, severity snapshot, resolution status, and a Knowledge Base reference. Critically, it states that a finding does **not** contain the security explanation itself.

That separation is the defining characteristic of this API and the reason it is shaped the way it is. `ADR-008` and `ADR-009` keep detection separate from documentation: findings reference versioned Knowledge Base entries rather than duplicating their prose. Every design decision in this document follows from that, including the ones that look inconvenient — such as requiring a second call, or an explicit `expand`, to obtain remediation guidance.

---

# 2. Scope

## In Scope

- The Finding Instance resource representation
- Finding retrieval, filtering, and evidence access
- The guidance endpoint that resolves Knowledge Base content
- Lifecycle status transitions
- False positive handling
- Verification requests

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Scan execution and scan comparison | `scans.md` |
| Knowledge Base article content and versioning | `knowledge_base.md` |
| Security Check rule definitions | `knowledge_base.md` §10 |
| Report generation | `reports.md` |
| Detection logic and evidence collection | `../02_SCANNER/RULE_ENGINE.md` |
| Rule catalog and severities | `../02_SCANNER/SCANNER_CATALOG.md` |
| Entity semantics, index strategy, audit events | `../03_DATABASE/finding_instances.md` |

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Mutable | Description |
|-------|------|:--------:|:-------:|-------------|
| `finding_id` | uuid | No | No | Primary identifier |
| `scan_session_id` | uuid | No | No | Producing scan |
| `website_id` | uuid | No | No | Scanned website |
| `project_id` | uuid | No | No | Owning project, denormalized for filtering |
| `rule_id` | string | No | No | Security Check identifier, e.g. `HDR-001` |
| `rule_version` | string | No | No | Rule version at detection time |
| `knowledge_base_id` | string | No | No | Knowledge Base identifier, e.g. `KB-HDR-001` |
| `knowledge_base_version` | string | No | No | Article version at detection time |
| `title` | string | No | No | Finding title, denormalized — see §3.4 |
| `category` | enum | No | No | Rule category |
| `severity` | enum | No | No | Severity snapshot at detection |
| `confidence` | enum | No | No | `high`, `medium`, `low` |
| `cvss_score` | number | Yes | No | CVSS base score snapshot |
| `owasp_category` | string | Yes | No | OWASP mapping |
| `cwe_id` | string | Yes | No | CWE mapping |
| `status` | enum | No | **Yes** | Lifecycle status |
| `detected_value` | string | Yes | No | Concise observed value |
| `evidence_summary` | string | Yes | No | One-line human-readable evidence |
| `has_evidence` | boolean | No | No | Whether a full evidence object exists |
| `is_first_occurrence` | boolean | No | No | Whether this rule first fired on this website in this scan |
| `occurrence_count` | integer | No | No | Consecutive scans in which this rule has fired |
| `first_detected_at` | timestamp | No | No | First detection of this rule on this website |
| `detected_at` | timestamp | No | No | Detection time in this scan |
| `acknowledged_at` | timestamp | Yes | No | When acknowledged |
| `resolved_at` | timestamp | Yes | No | When resolved |
| `verified_at` | timestamp | Yes | No | When last verified by a Verification Scan |
| `verified_by_scan_id` | uuid | Yes | No | Scan that verified it |
| `status_note` | string | Yes | **Yes** | User note attached to the current status |
| `created_at` | timestamp | No | No | Record creation |
| `updated_at` | timestamp | No | No | Last lifecycle change |

`status` and `status_note` are the only mutable fields. Everything else is frozen at detection, per `../03_DATABASE/finding_instances.md` §5.

## 3.2 Example

```json
{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "rule_id": "FIL-006",
  "rule_version": "1.0.0",
  "knowledge_base_id": "KB-FIL-006",
  "knowledge_base_version": "1.0.0",
  "title": "Environment File Exposure",
  "category": "files_and_directories",
  "severity": "critical",
  "confidence": "high",
  "cvss_score": 9.1,
  "owasp_category": "A05",
  "cwe_id": "CWE-538",
  "status": "detected",
  "detected_value": "https://example.com/.env returned HTTP 200",
  "evidence_summary": "Environment file publicly accessible, 412 bytes returned",
  "has_evidence": true,
  "is_first_occurrence": true,
  "occurrence_count": 1,
  "first_detected_at": "2026-07-31T11:42:31Z",
  "detected_at": "2026-07-31T11:42:31Z",
  "acknowledged_at": null,
  "resolved_at": null,
  "verified_at": null,
  "verified_by_scan_id": null,
  "status_note": null,
  "created_at": "2026-07-31T11:42:31Z",
  "updated_at": "2026-07-31T11:42:31Z"
}
```

## 3.3 What the Representation Deliberately Omits

The payload contains no description, no impact narrative, no remediation instructions, and no references.

`../03_DATABASE/finding_instances.md` §2 states that this entity is not responsible for vulnerability descriptions or remediation instructions, and `../01_ARCHITECTURE/DATA_MODEL.md` §9 instructs plainly: never store description or recommendation on a finding, because those belong to the Knowledge Base.

The reason is historical accuracy. A finding stores `knowledge_base_version`, so a finding detected in July 2026 always resolves the guidance the user actually read — even after the article reaches version 2.0.0. If the prose were copied onto the finding, updating an article would require rewriting every historical finding, which `ADR-010` forbids; and not rewriting them would leave thousands of stale copies drifting from the canonical text.

Guidance is obtained through `GET /findings/{finding_id}/guidance` (§7) or `?expand=knowledge_base` (§3.5).

## 3.4 Why `title` Is the One Exception

`title` is denormalized onto the finding, which appears to contradict §3.3. It does not, for three reasons.

A title is **identifying metadata**, not guidance. It labels the finding; it does not explain or instruct.

A findings list is **unusable without it.** Rendering `FIL-006` instead of "Environment File Exposure" would force every client to resolve fifty Knowledge Base articles to draw one page, which is precisely the N+1 problem that the guidance endpoint and expansion exist to avoid.

Titles are **stable across article versions.** `../03_DATABASE/knowledge_base.md` §7 assigns minor versions to wording and reference improvements and major versions to substantive documentation or remediation changes. A title change large enough to matter is itself a major version, and the finding still points at the version it was detected under.

The same reasoning governs the webhook payload in `WEBHOOKS.md` §5.4, where `title` is likewise the only Knowledge Base text included.

## 3.5 Expansions

| `expand` Value | Inlines |
|----------------|---------|
| `knowledge_base` | The full Knowledge Base article at the finding's recorded version |
| `security_check` | The Security Check rule definition |
| `evidence` | The complete evidence object from §6 |
| `scan` | The producing Scan Session |
| `website` | The scanned Website |

```http
GET /api/v1/findings/{finding_id}?expand=knowledge_base,evidence
```

Expansion is capped at `limit=25` on collections when `knowledge_base` is requested, per `PAGINATION.md` §5.1. A full article is substantially larger than a finding.

Expansion never denormalizes anything into storage. It resolves and inlines at response time, and it always resolves the *recorded version*, never the current one — which is what preserves the guarantee in §3.3.

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/findings` | List findings |
| `GET` | `/findings/{finding_id}` | Retrieve one finding |
| `GET` | `/findings/{finding_id}/evidence` | Full evidence object |
| `GET` | `/findings/{finding_id}/guidance` | Knowledge Base guidance at the recorded version |
| `POST` | `/findings/{finding_id}/status` | Transition lifecycle status |
| `POST` | `/findings/{finding_id}/false-positive` | Mark as a false positive |
| `POST` | `/findings/{finding_id}/verify` | Request a verification scan for this finding |

There is no `POST /findings`, no `PATCH /findings/{finding_id}`, and no `DELETE`.

Findings are created exclusively by the scanner. A client-created finding would be an assertion with no evidence, which contradicts the evidence-driven principle in `../02_SCANNER/RULE_ENGINE.md` §2. And a generic `PATCH` would permit arbitrary writes to severity, evidence, or rule references — the exact mutations `../03_DATABASE/finding_instances.md` §12 forbids. Lifecycle change is exposed as an explicit transition endpoint instead, per `API_GUIDELINES.md` §5.2.

---

# 5. List Findings

## 5.1 Request

```http
GET /api/v1/findings
    ?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
    &severity[gte]=high
    &is_open=true
    &sort=severity,-detected_at
    &limit=50
Authorization: Bearer <access_token>
```

## 5.2 Response

```json
200 OK

{
  "data": [
    {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "rule_id": "FIL-006",
      "knowledge_base_id": "KB-FIL-006",
      "knowledge_base_version": "1.0.0",
      "title": "Environment File Exposure",
      "category": "files_and_directories",
      "severity": "critical",
      "confidence": "high",
      "cvss_score": 9.1,
      "status": "detected",
      "evidence_summary": "Environment file publicly accessible, 412 bytes returned",
      "occurrence_count": 1,
      "detected_at": "2026-07-31T11:42:31Z"
    },
    {
      "finding_id": "d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "rule_id": "HDR-002",
      "knowledge_base_id": "KB-HDR-002",
      "knowledge_base_version": "1.1.0",
      "title": "Missing Content-Security-Policy Header",
      "category": "http_security_headers",
      "severity": "high",
      "confidence": "high",
      "cvss_score": 6.1,
      "status": "acknowledged",
      "evidence_summary": "Content-Security-Policy header not present in response",
      "occurrence_count": 4,
      "detected_at": "2026-07-31T11:42:19Z"
    }
  ],
  "pagination": {
    "limit": 50,
    "has_more": false,
    "next_cursor": null,
    "prev_cursor": null,
    "total_count": null
  }
}
```

## 5.3 Filtering and Sorting

Per `FILTERING_AND_SORTING.md` §5.4 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `scan_session_id`, `website_id`, `project_id`, `rule_id`, `severity`, `status`, `confidence`, `category`, `knowledge_base_id`, `cvss_score`, `owasp_category`, `cwe_id`, `detected_at`, `is_open` |
| Sortable | `severity`, `detected_at`, `confidence`, `cvss_score`, `rule_id`, `status` |
| Default sort | `severity,-detected_at` |
| Searchable via `q` | `rule_id`, `knowledge_base_id` (prefix) |

## 5.4 Two Filters That Encode Product Meaning

**`severity[gte]=high`** uses risk order, not alphabetical order, returning critical and high findings. `FILTERING_AND_SORTING.md` §5.4.1 explains why: "at least this serious" is how triage actually works, and alphabetical comparison would place `critical` after `high` and produce nonsense.

**`is_open=true`** expands to the four unresolved lifecycle states — `detected`, `acknowledged`, `in_progress`, `verification`. Defining it once server-side keeps every client, dashboard, and report agreeing on what "open" means. A client hardcoding four status values would silently break the day a fifth open state is added.

## 5.5 Default Sort Reflects Product Philosophy

The default `severity,-detected_at` presents findings in the order the user should act on them, which is what `../00_OVERVIEW/00_PROJECT_VISION.md` §8 means by actionable and what `../00_OVERVIEW/01_PRD.md` §9's risk levels are for. Sorting by recency alone would bury a critical exposure beneath five informational notes detected a second later.

## 5.6 Scope Defaults on Nested Collections

| Collection | Default Scope |
|------------|---------------|
| `GET /findings?website_id=...` | Latest completed scan only |
| `GET /websites/{id}/findings` | Latest completed scan only |
| `GET /scans/{id}/findings` | That scan only, inherently |
| `GET /findings?project_id=...` | Latest completed scan of each website |

Website- and project-scoped queries default to the latest scan because that is what "the current state" means. A website scanned 26 times has produced hundreds of Finding Instances, most of them historical records of resolved issues. Returning all of them by default would present long-fixed problems as current — the single most misleading thing this API could do.

Historical findings require an explicit parameter:

```http
GET /api/v1/findings?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8&include_history=true
```

Scan-scoped queries need no such parameter: a scan is one immutable point in time.

---

# 6. Evidence

## 6.1 Purpose

Evidence is what makes a finding trustworthy rather than an assertion. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires every issue to be backed by actual evidence collected during the scan, and `../03_DATABASE/finding_instances.md` §10 requires evidence sufficient for independent verification.

## 6.2 Request

```http
GET /api/v1/findings/{finding_id}/evidence
Authorization: Bearer <access_token>
```

## 6.3 Response

```json
200 OK
Cache-Control: private, max-age=300, must-revalidate

{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "rule_id": "FIL-006",
  "rule_version": "1.0.0",
  "collected_at": "2026-07-31T11:42:31Z",
  "confidence": "high",
  "detection_method": "direct_request",

  "evidence": {
    "type": "http_response",
    "request": {
      "method": "GET",
      "url": "https://example.com/.env",
      "user_agent": "InspectWP-Scanner/1.0"
    },
    "response": {
      "status_code": 200,
      "content_type": "application/octet-stream",
      "content_length": 412,
      "headers": {
        "server": "nginx",
        "content-disposition": null
      }
    },
    "observation": {
      "matched_pattern": "DB_PASSWORD=",
      "match_count": 1,
      "excerpt_redacted": true,
      "excerpt": "DB_HOST=localhost\nDB_USER=[redacted]\nDB_PASSWORD=[redacted]"
    }
  },

  "verification_steps": [
    "Open https://example.com/.env in a browser or with curl.",
    "Confirm the server returns HTTP 200 with file contents rather than 403 or 404.",
    "After remediation, run a Verification Scan to confirm the file is no longer reachable."
  ],

  "reproducible": true
}
```

## 6.4 Evidence Types

Evidence shape depends on what the rule observed. `type` identifies it so a client can render appropriately.

| `type` | Produced By | Contains |
|--------|-------------|----------|
| `http_header_absent` | Header rules | Header name, response headers observed |
| `http_header_value` | Header rules | Header name, observed value, expected pattern |
| `http_response` | File and directory rules | Request, response metadata, matched pattern |
| `cookie_attributes` | Cookie rules | Cookie name, attribute values observed |
| `tls_configuration` | SSL/TLS rules | Protocol version, cipher, certificate detail |
| `dns_record` | DNS rules | Record type, values observed, expected pattern |
| `html_content` | WordPress and disclosure rules | Selector or pattern, extracted value |
| `redirect_chain` | Redirect rules | Full redirect chain with statuses |
| `server_banner` | Fingerprinting rules | Header or banner value observed |

Every type is a JSON object under `evidence`, which is why `../03_DATABASE/DATABASE_SCHEMA.md` §15 permits JSONB for evidence and why `FILTERING_AND_SORTING.md` §6.1 makes evidence non-filterable: no index can serve arbitrary predicates across nine heterogeneous shapes.

## 6.5 Redaction

Evidence can contain credentials. An exposed `.env` file is a Critical finding precisely because it discloses secrets, and storing those secrets in InspectWP would move the exposure rather than report it.

| Rule | Behaviour |
|------|-----------|
| Secret-shaped values | Replaced with `[redacted]`; `excerpt_redacted` set to `true` |
| Redaction targets | Passwords, API keys, tokens, private keys, connection strings, session identifiers |
| Excerpt length | Maximum 512 characters |
| Response bodies | Never stored in full |
| Key names | Preserved — `DB_PASSWORD=` is the evidence; its value is not |

Preserving the key name while redacting the value keeps the finding verifiable: the user can confirm the file is exposed, and can see which secrets it contains, without InspectWP retaining them. This is the same principle applied to the Scan Artifact in `scans.md` §10.4.

## 6.6 Absent Values Are Evidence

For missing-header findings, the evidence is an absence:

```json
{
  "evidence": {
    "type": "http_header_absent",
    "header_name": "Content-Security-Policy",
    "observed_headers": [
      "server", "content-type", "x-frame-options",
      "x-content-type-options", "referrer-policy"
    ],
    "observation": {
      "header_present": false,
      "checked_url": "https://example.com/",
      "checked_status": 200
    }
  }
}
```

Listing the headers that *were* present proves the response was examined and the header genuinely absent, rather than the check having silently failed. This mirrors the `null`-valued headers retained in the Scan Artifact.

## 6.7 Verification Steps

`verification_steps` lets a user confirm the finding independently, satisfying the transparency principle in `../00_OVERVIEW/00_PROJECT_VISION.md` §8 and the verification requirement in `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6.

The steps are instance-specific: they contain the actual URL, header, or cookie observed, not a generic template. Generic steps are what make security reports feel like form letters.

## 6.8 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown finding, or not owned |

A finding with `has_evidence: false` returns `200` with `evidence: null`. `../03_DATABASE/finding_instances.md` §14 permits empty evidence only where a rule explicitly allows it — typically informational findings such as `WP-001 WordPress Detected`, where the detection itself is the observation.

---

# 7. Guidance

## 7.1 Purpose

Guidance is where the Knowledge Base separation becomes visible to clients. This endpoint resolves the article at the finding's **recorded version** and returns it alongside instance-specific context.

## 7.2 Request

```http
GET /api/v1/findings/{finding_id}/guidance
Authorization: Bearer <access_token>
```

## 7.3 Response

```json
200 OK
Cache-Control: private, max-age=3600

{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "rule_id": "FIL-006",
  "rule_version": "1.0.0",

  "knowledge_base": {
    "knowledge_base_id": "KB-FIL-006",
    "version": "1.0.0",
    "is_current_version": true,
    "current_version": "1.0.0",
    "title": "Environment File Exposure",
    "slug": "environment-file-exposure",
    "summary": "A .env configuration file is publicly accessible and may expose database credentials, API keys, and application secrets.",
    "technical_explanation": "Environment files store configuration values including database credentials and third-party API keys. When such a file is served by the web server rather than kept outside the document root or blocked by configuration, anyone can retrieve its contents over HTTP.",
    "common_causes": [
      "Deploying the application root as the web server document root",
      "Copying a .env file into a publicly served directory",
      "Web server configuration that does not deny dotfiles"
    ],
    "business_impact": "Disclosed database credentials can allow an attacker to read, modify, or destroy application data. Disclosed API keys may permit fraudulent use of paid third-party services billed to the site owner.",
    "technical_impact": "Full disclosure of application configuration, frequently including database credentials, mail credentials, and signing secrets.",
    "severity": "critical",
    "cvss_score": 9.1,
    "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N",
    "owasp_category": "A05:2021 Security Misconfiguration",
    "cwe_id": "CWE-538",
    "cwe_name": "Insertion of Sensitive Information into Externally-Accessible File or Directory",

    "remediation": {
      "summary": "Block public access to the file and rotate every credential it contained.",
      "estimated_fix_time": "30 Minutes",
      "difficulty": "Medium",
      "required_skills": ["Hosting Panel", "SSH"],
      "steps": [
        "Immediately deny public access to the file, or move it outside the document root.",
        "Rotate every credential and key the file contained. Assume all of them are compromised.",
        "Review application and database logs for unauthorized access.",
        "Configure the web server to deny requests for all dotfiles."
      ],
      "hosting_guides": [
        {
          "environment": "Apache",
          "instructions": "Add a FilesMatch directive denying access to files beginning with a dot, in .htaccess or the virtual host configuration.",
          "example": "<FilesMatch \"^\\.\">\n    Require all denied\n</FilesMatch>"
        },
        {
          "environment": "Nginx",
          "instructions": "Add a location block denying dotfiles in the server configuration.",
          "example": "location ~ /\\. {\n    deny all;\n    return 404;\n}"
        },
        {
          "environment": "Cloudflare",
          "instructions": "Create a WAF custom rule blocking requests whose path begins with a dot. Treat this as a stopgap; the origin must also be fixed."
        }
      ],
      "common_mistakes": [
        "Blocking only /.env while leaving other dotfiles reachable",
        "Fixing access without rotating the exposed credentials",
        "Relying on a CDN rule while the origin remains directly reachable"
      ]
    },

    "verification": {
      "summary": "Confirm the file is no longer served, then run a Verification Scan.",
      "steps": [
        "Request https://example.com/.env and confirm a 403 or 404 response.",
        "Confirm other dotfiles are also denied.",
        "Run a Verification Scan for this finding."
      ]
    },

    "references": [
      { "title": "OWASP A05:2021 Security Misconfiguration", "url": "https://owasp.org/Top10/A05_2021-Security_Misconfiguration/", "source": "OWASP" },
      { "title": "CWE-538", "url": "https://cwe.mitre.org/data/definitions/538.html", "source": "MITRE" }
    ],

    "related_checks": ["FIL-005", "FIL-003", "WP-009"],
    "tags": ["configuration", "information-disclosure", "credentials"],
    "published_at": "2026-06-01T00:00:00Z",
    "updated_at": "2026-06-01T00:00:00Z"
  },

  "instance_context": {
    "detected_value": "https://example.com/.env returned HTTP 200",
    "severity_at_detection": "critical",
    "cvss_at_detection": 9.1,
    "confidence": "high",
    "detected_at": "2026-07-31T11:42:31Z",
    "occurrence_count": 1,
    "status": "detected"
  },

  "ai_explanation": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "generated_at": "2026-07-31T11:42:55Z",
    "plain_language": "A configuration file on your website is readable by anyone on the internet. This file usually holds your database password and other secrets, so treat it as though those passwords are already known and change them.",
    "priority_rationale": "This is the most urgent item in this scan because it can lead directly to full database access, and it requires no skill to exploit once discovered."
  }
}
```

## 7.4 Version Pinning

The endpoint returns the article at `knowledge_base_version`, not the current version.

| Field | Meaning |
|-------|---------|
| `version` | The version this finding was detected under |
| `is_current_version` | Whether that is still the newest version |
| `current_version` | The newest published version |

When `is_current_version` is `false`, the client can offer to show the newer guidance. The default remains the pinned version, because that is what the user read when the finding was reported and what any report generated at the time contains.

This is the mechanism behind `../03_DATABASE/knowledge_base.md` §5's requirement that Knowledge Base updates must never modify historical reports, and behind `../03_DATABASE/DATABASE_SCHEMA.md` §17's storage of both `knowledge_base_id` and `knowledge_base_version` on every finding.

## 7.5 Hosting-Specific Guidance

`hosting_guides` implements the environment-specific fixes in `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §5, which lists Apache, Nginx, LiteSpeed, IIS, Cloudflare, WP Engine, Kinsta, Hostinger, SiteGround, cPanel, and Plesk.

Where the Scan Artifact detected the hosting provider or server software, the matching guide is returned first. A site on Nginx behind Cloudflare gets Nginx guidance at the top rather than a generic list — which is the difference between advice and instructions.

## 7.6 AI Explanation Boundaries

`ai_explanation` is a separate object, and every constraint from `../03_DATABASE/finding_instances.md` §12 applies: AI output is supplemental and must never modify evidence, severity, rule identifier, or Knowledge Base reference.

`../03_DATABASE/knowledge_base.md` §9 adds that AI must not invent remediation contradicting the Knowledge Base. The AI is given the article as context and asked to restate it plainly — never to determine what is wrong or how to fix it.

When AI is unavailable, the object degrades and the rest of the response is unaffected:

```json
"ai_explanation": {
  "available": false,
  "status": "provider_unavailable",
  "message": "The plain-language explanation is unavailable. The guidance above is complete without it."
}
```

The Knowledge Base is authoritative; the AI is a reading aid. That ordering is what `ADR-008` protects.

## 7.7 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown finding, or not owned |
| 404 | `knowledge_base_version_not_found` | Recorded version is missing — a platform data defect |
| 500 | `knowledge_base_mapping_missing` | Rule has no Knowledge Base entry |

The last two should never occur. `../02_SCANNER/SCANNER_MODULES.md` §23 requires every rule to map to exactly one Knowledge Base entry, and versions are retained permanently under `../03_DATABASE/DATABASE_SCHEMA.md` §22. The codes exist so the violation is loud rather than silent.

---

# 8. Lifecycle Transitions

## 8.1 State Machine

From `ADR-013`, `../03_DATABASE/finding_instances.md` §8, and `../01_ARCHITECTURE/DATA_MODEL.md` §16:

```
        Detected
            │
            ├──────────────────────────► False Positive
            │
            ▼
       Acknowledged
            │
            ▼
       In Progress
            │
            ▼
       Verification  ◄──── verification scan requested
            │
      ┌─────┴──────┐
      │            │
   resolved    still present
      │            │
      ▼            └──► back to In Progress
   Resolved
      │
      ▼
    Closed
```

## 8.2 Permitted Transitions

| From | To | Trigger |
|------|----|---------|
| `detected` | `acknowledged` | User |
| `detected` | `in_progress` | User |
| `detected` | `false_positive` | User |
| `acknowledged` | `in_progress` | User |
| `acknowledged` | `false_positive` | User |
| `in_progress` | `verification` | Verification scan requested |
| `in_progress` | `acknowledged` | User reverts |
| `in_progress` | `false_positive` | User |
| `verification` | `resolved` | Verification scan confirmed the fix |
| `verification` | `in_progress` | Verification scan found it still present |
| `resolved` | `closed` | User, or automatically after a subsequent clean scan |
| `resolved` | `detected` | A later scan detected it again — reappearance |
| `false_positive` | `detected` | User reverts |

Any other transition returns `409 invalid_finding_transition`.

Two transitions are worth noting. `resolved → detected` is how reappearance is recorded, matching the "Reappeared" outcome in `../03_DATABASE/finding_instances.md` §9. And `verification → resolved` is reachable **only** by a Verification Scan, never by a user — §8.5 explains why.

## 8.3 Request

```http
POST /api/v1/findings/{finding_id}/status
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "status": "in_progress",
  "note": "Deploying an Nginx dotfile deny rule this afternoon."
}
```

| Field | Required | Notes |
|-------|:--------:|-------|
| `status` | Yes | Target status; must be a permitted transition |
| `note` | No | Maximum 1000 characters, plain text, HTML rejected |

## 8.4 Response

```json
200 OK

{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "status": "in_progress",
  "previous_status": "detected",
  "status_note": "Deploying an Nginx dotfile deny rule this afternoon.",
  "acknowledged_at": "2026-07-31T12:20:14Z",
  "resolved_at": null,
  "updated_at": "2026-07-31T12:20:14Z",
  "transitioned_by": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "next_actions": [
    {
      "action": "verify",
      "endpoint": "/api/v1/findings/c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e/verify",
      "description": "Run a verification scan once the fix is deployed."
    }
  ]
}
```

`next_actions` guides the client through the remediation loop, which is what turns the lifecycle from a status field into a workflow.

## 8.5 Why Users Cannot Mark a Finding Resolved

`resolved` is reachable only through a Verification Scan.

This is the most consequential rule in this document. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 commits InspectWP to trust: every issue must be backed by actual evidence, and a finding that cannot be verified should not be reported as confirmed. The converse holds equally — a finding cannot be reported as *fixed* without evidence that it was fixed.

If a user could self-declare resolution, the security score, the dashboard, and every report would reflect claims rather than observations. `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6 defines the intended loop precisely: add the fix, save, click verify, the scanner re-checks only that rule, and the issue becomes resolved. The API enforces exactly that.

A user who believes the finding is wrong has an honest alternative: mark it a false positive (§9), which is recorded as a disputed detection rather than as a fix.

## 8.6 Lifecycle Changes Do Not Violate Immutability

`../03_DATABASE/finding_instances.md` §5 permits lifecycle fields to change while requiring that captured evidence never be modified, and §8 states that lifecycle changes do not alter the original evidence.

The distinction is that lifecycle status is *metadata about remediation*, not part of the detection result. A finding's evidence records what the scanner saw; its status records what the organization did about it. Freezing the first while tracking the second is what makes remediation workflow possible without compromising the historical record.

## 8.7 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown finding, or not owned |
| 409 | `invalid_finding_transition` | Transition not permitted from the current status |
| 409 | `finding_already_resolved` | Finding is already `resolved` or `closed` |
| 409 | `finding_status_conflict` | Concurrent modification; re-read and retry |
| 422 | `validation_failed` | Invalid status value or over-length note |

```json
409 Conflict

{
  "error": {
    "code": "invalid_finding_transition",
    "message": "A finding cannot be marked resolved directly. Run a verification scan to confirm the fix.",
    "category": "business",
    "details": {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "current_status": "in_progress",
      "requested_status": "resolved",
      "allowed_transitions": ["verification", "acknowledged", "false_positive"],
      "verify_endpoint": "/api/v1/findings/c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e/verify"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T12:22:03Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/invalid_finding_transition"
  }
}
```

The error enumerates the permitted transitions and names the endpoint that achieves the intended outcome, so a developer can correct the call without reading this document.

---

# 9. False Positives

## 9.1 Purpose

`../00_OVERVIEW/01_PRD.md` §18 tracks false positive rate as a technical success metric, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that false positives be minimized. Neither is achievable without a mechanism for users to report them.

## 9.2 Request

```http
POST /api/v1/findings/{finding_id}/false-positive
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "reason": "compensating_control",
  "note": "The header is set by our CDN edge worker, which the scanner does not observe from this origin.",
  "apply_to_future_scans": true
}
```

| Field | Required | Notes |
|-------|:--------:|-------|
| `reason` | Yes | See §9.3 |
| `note` | Yes | 10–1000 characters explaining the assessment |
| `apply_to_future_scans` | No | Defaults to `false`; suppresses this rule on this website |

## 9.3 Reason Codes

| `reason` | Meaning |
|----------|---------|
| `not_applicable` | The check does not apply to this site's architecture |
| `compensating_control` | Mitigated by a control the scanner cannot observe |
| `accepted_risk` | Understood and consciously accepted |
| `incorrect_detection` | The scanner is wrong about what it observed |
| `test_environment` | The finding relates to a non-production surface |
| `other` | Explained in `note` |

`note` is mandatory. A false positive without an explanation is unreviewable, and `incorrect_detection` in particular is a signal that should reach rule maintenance rather than disappearing into a status field.

## 9.4 Response

```json
200 OK

{
  "finding_id": "d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f",
  "status": "false_positive",
  "previous_status": "detected",
  "false_positive": {
    "reason": "compensating_control",
    "note": "The header is set by our CDN edge worker, which the scanner does not observe from this origin.",
    "marked_at": "2026-07-31T12:24:41Z",
    "marked_by": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "apply_to_future_scans": true,
    "suppression": {
      "rule_id": "HDR-002",
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "expires_at": "2027-07-31T12:24:41Z"
    }
  },
  "score_impact": {
    "excluded_from_score": true,
    "recalculated_score": null,
    "note": "The security score of the originating scan is immutable. Future scans will exclude this rule while suppression is active."
  },
  "updated_at": "2026-07-31T12:24:41Z"
}
```

## 9.5 The Score Is Not Recalculated

Marking a finding a false positive does **not** change the security score of the scan that produced it.

`ADR-010` makes completed scans immutable, and `../03_DATABASE/scan_sessions.md` §7 confirms it. Recalculating a historical score would break every report already generated from that scan and would make the score timeline non-reproducible.

Future scans honour the suppression, so the score improves on the next scan rather than retroactively. `score_impact.note` states this explicitly, because a user who marks a false positive and sees no score change will otherwise assume the feature is broken.

## 9.6 Suppression

`apply_to_future_scans: true` suppresses the rule for that website only.

| Property | Value |
|----------|-------|
| Scope | One rule, one website |
| Duration | 12 months, then expires |
| Effect | The rule still executes; findings are created with `status: false_positive` and excluded from the score |
| Visibility | Suppressed findings are returned when filtering `status=false_positive` |
| Reversal | `POST /findings/{id}/status` with `status: detected` |

The rule continues to execute rather than being skipped. This matters: if the underlying condition changes — the CDN worker is removed, and the header genuinely disappears from the origin — the evidence is still collected and visible. Skipping the rule would create a permanent blind spot, which is how suppression features become security incidents.

Expiry after 12 months forces periodic re-examination. A compensating control that existed last year may not exist now.

## 9.7 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown finding, or not owned |
| 409 | `invalid_finding_transition` | Finding is `resolved` or `closed` |
| 422 | `validation_failed` | Missing or too-short `note`, or invalid `reason` |

---

# 10. Request Verification

## 10.1 Purpose

This endpoint closes the remediation loop: the user has applied a fix and wants the scanner to check that specific issue.

## 10.2 Request

```http
POST /api/v1/findings/{finding_id}/verify
Authorization: Bearer <access_token>
```

## 10.3 Response

```http
202 Accepted
Location: /api/v1/scans/d4f6a8b0-3e5a-4c7b-9d1e-2f4a6b8c0d2e

{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "status": "verification",
  "previous_status": "in_progress",
  "verification_scan": {
    "scan_id": "d4f6a8b0-3e5a-4c7b-9d1e-2f4a6b8c0d2e",
    "scan_type": "verification_scan",
    "scan_status": "queued",
    "source_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "verifying_rules": ["FIL-006"],
    "estimated_duration_seconds": 5
  },
  "updated_at": "2026-07-31T12:26:18Z"
}
```

## 10.4 Behaviour

```
POST /findings/{id}/verify
        │
        ▼
Finding status → verification
        │
        ▼
Create Verification Scan · only this finding's rule
        │
        ▼
202 Accepted with the scan resource
        │
        ▼
Client polls GET /scans/{scan_id}/status
        │
        ▼
Scan completes
        │
   ┌────┴─────┐
   │          │
 absent    present
   │          │
   ▼          ▼
resolved   in_progress
```

The endpoint is a convenience wrapper over `POST /scans` with `scan_type: verification_scan` and a single-element `finding_ids`. It exists because verifying one finding is the single most common action in the remediation workflow, and requiring the client to assemble a scan request for it adds friction to the exact loop the product is built around.

Verification Scans complete in under 10 seconds per `../02_SCANNER/RULE_ENGINE.md` §20, because they run one rule instead of forty-seven.

## 10.5 Constraints

| Constraint | Behaviour |
|------------|-----------|
| Quota | Counts against the Verification Scan quota, which is deliberately generous (`RATE_LIMITING.md` §7.1) |
| Concurrency | Subject to per-website serialization |
| Rule support | A rule that cannot be independently verified returns `409 finding_not_verifiable` |
| Already resolved | Returns `409 finding_already_resolved` |
| Website state | Must be verified and not archived |

`finding_not_verifiable` applies to informational detections such as `WP-001 WordPress Detected`, where there is nothing to fix and therefore nothing to verify.

## 10.6 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `website_not_verified` | Website ownership not verified |
| 404 | `resource_not_found` | Unknown finding, or not owned |
| 409 | `finding_already_resolved` | Already resolved or closed |
| 409 | `finding_not_verifiable` | Rule does not support verification |
| 409 | `scan_already_running` | A scan is already running for this website |
| 409 | `website_archived` | Website is archived |
| 429 | `scan_quota_exceeded` | Verification scan quota exhausted |

---

# 11. Authorization and Rate Limits

## 11.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /findings` | — | own | own | own |
| `GET /findings/{id}` | — | own | own | own |
| `GET /findings/{id}/evidence` | — | own | own | own |
| `GET /findings/{id}/guidance` | — | own | own | own |
| `POST /findings/{id}/status` | — | own | own | own |
| `POST /findings/{id}/false-positive` | — | own | own | own |
| `POST /findings/{id}/verify` | — | own | own | own |

Ownership resolves as `finding_instances → scan_sessions → websites → projects.user_id = current_user` — the deepest chain in the platform, and one reason `project_id` and `website_id` are denormalized onto the finding: filtering by project must not require a four-table join on every request.

Administrators have no access to another user's findings, consistent with `AUTHENTICATION.md` §13.1.

## 11.2 Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /findings` | `read` | 300/min |
| `GET /findings/{id}` | `read` | 300/min |
| `GET /findings/{id}/evidence` | `read` | 300/min |
| `GET /findings/{id}/guidance` | `read` | 300/min |
| `POST /findings/{id}/status` | `write` | 60/min |
| `POST /findings/{id}/false-positive` | `write` | 60/min |
| `POST /findings/{id}/verify` | `scan` | 30/hour |

`POST /verify` uses the scan bucket because it creates a scan, which makes outbound requests to a customer website. Routing it through a cheaper bucket would create a way around the scan limit.

---

# 12. Audit Events

Per `../03_DATABASE/finding_instances.md` §16, each event records finding ID, user ID, timestamp, previous status, and new status.

| Event | Trigger |
|-------|---------|
| `finding.created` | Scanner created the finding |
| `finding.acknowledged` | Transition to `acknowledged` |
| `finding.in_progress` | Transition to `in_progress` |
| `finding.verification_started` | `POST /verify` |
| `finding.verification_completed` | Verification Scan reached a conclusion |
| `finding.resolved` | Verification confirmed the fix |
| `finding.closed` | Transition to `closed` |
| `finding.reappeared` | A resolved finding was detected again |
| `finding.false_positive_marked` | `POST /false-positive` |
| `finding.false_positive_reverted` | Reverted from `false_positive` |
| `finding.suppression_created` | `apply_to_future_scans: true` |
| `finding.suppression_expired` | A 12-month suppression lapsed |

`finding.false_positive_marked` records the reason and note. Aggregated across the platform, these records are the primary input to reducing the false positive rate that `../00_OVERVIEW/01_PRD.md` §18 tracks — a `reason` of `incorrect_detection` on one rule across many websites is a rule defect, and this audit trail is how it becomes visible.

---

# 13. Future Extensions

Aligned with `../03_DATABASE/finding_instances.md` §18.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Finding assignment | New `assignee_id` field and `/findings/{id}/assign` |
| Comments | New `/findings/{id}/comments` sub-collection |
| Tags | New `tags` array |
| Remediation tracking | New `remediation` object with due dates |
| SLA tracking | New `sla` object |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Team ownership | Ownership resolution gains a membership stage |
| Approval workflow | New transition endpoints |
| Risk acceptance | New `accepted_risk` lifecycle state |
| Compliance mapping | New `compliance` array |

## Phase 4

| Addition | API Impact |
|----------|-----------|
| AI root cause analysis | New `ai_root_cause` object |
| Automated verification | New `trigger_source` values on verification scans |
| Related finding correlation | New `related_finding_ids` array |
| Threat intelligence correlation | New `threat_intel` object |

Every addition is additive under `VERSIONING.md` §4. The reason the entity absorbs them is that detection data is frozen and lifecycle data is separate, so new remediation capabilities attach to the mutable side without touching the immutable record.

---

# 14. Testing Requirements

| Test | Assertion |
|------|-----------|
| No creation endpoint | `POST /findings` returns `405` |
| No generic update | `PATCH /findings/{id}` returns `405` |
| No deletion | `DELETE /findings/{id}` returns `405` |
| Detection fields immutable | No endpoint can change severity, evidence, or rule references |
| No guidance prose in the resource | The finding payload contains no description or remediation |
| Version pinning | Guidance returns the recorded version, not the current one |
| Version drift flagged | An outdated version sets `is_current_version: false` |
| Ordered severity comparison | `severity[gte]=high` returns critical and high only |
| Severity sort order | `sort=severity` returns critical before high before medium |
| `is_open` mapping | Matches the four open statuses exactly |
| Default scan scope | Website queries return the latest scan only |
| History opt-in | `include_history=true` returns findings across scans |
| Every permitted transition | Each row of §8.2 succeeds |
| Every forbidden transition | Each returns `invalid_finding_transition` with allowed transitions listed |
| Direct resolve blocked | `status: resolved` from `in_progress` is refused and names `/verify` |
| Verification resolves | A Verification Scan finding the issue absent transitions to `resolved` |
| Verification retains | A Verification Scan finding it present transitions to `in_progress` |
| Reappearance | A resolved finding detected again transitions to `detected` and emits `finding.reappeared` |
| False positive requires note | A missing or short note returns `validation_failed` |
| Score not recalculated | Marking a false positive leaves the originating scan's score unchanged |
| Suppression still executes the rule | A suppressed rule creates a finding with `status: false_positive` |
| Suppression expiry | After 12 months, the rule reports normally again |
| Evidence redaction | Secret-shaped values return `[redacted]`; key names are preserved |
| Absence as evidence | Missing-header findings list the headers that were present |
| Verify uses the scan bucket | Rate limited as a scan, not as a write |
| Counts agree | Filtered counts equal the counts on the scan and website resources |
| Ownership isolation | Another user's finding returns `404`, not `403` |

The "no guidance prose in the resource" and "version pinning" tests are the automated enforcement of `ADR-008` and `ADR-009`. If either fails, the separation between detection and documentation has been broken in code regardless of what this document says.

---

# 15. Summary

The Findings API exposes the evidence repository of InspectWP. A Finding Instance records what the scanner observed, with what confidence, at what severity, backed by evidence sufficient for the user to verify it independently.

The resource carries no descriptions, no impact narratives, and no remediation instructions. That is the visible consequence of `ADR-008` and `ADR-009`: findings reference versioned Knowledge Base articles rather than duplicating them, so a finding detected in July 2026 always resolves the guidance the user actually read, even after the article is revised. `title` is the single exception, because it identifies rather than instructs and a findings list is unusable without it.

Only two fields are mutable: lifecycle `status` and `status_note`. Everything else is frozen at detection, and the absence of a creation, update, or delete endpoint is the contract expression of that. Lifecycle change is not a violation of immutability, because status is metadata about remediation rather than part of the detection result.

The most consequential rule in this document is that users cannot mark a finding resolved. Resolution is reachable only through a Verification Scan, because a security product that lets users self-declare fixes reports claims rather than observations — and the score, the dashboard, and every report would inherit that. A user who disputes a finding has an honest alternative in the false-positive path, which records disagreement without pretending the issue was fixed, leaves the originating scan's immutable score untouched, and keeps executing the rule so a genuine change in the underlying condition is never invisible.

---

# 16. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `WEBHOOKS.md`
- `scans.md`
- `websites.md`
- `knowledge_base.md`
- `reports.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Findings API specification |
