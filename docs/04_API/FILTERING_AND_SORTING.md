# InspectWP - API Filtering & Sorting

**Project:** InspectWP  
**Document:** Filtering, Sorting & Search Contract  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how clients narrow, order, and search InspectWP collections.

Filtering is the primary tool users have for making sense of security data. A website with two years of history holds thousands of Finding Instances; the question a user actually asks is never "show me everything" but "show me the critical findings that are still open on this website". `../01_ARCHITECTURE/ARCHITECTURE.md` §18 lists filtering and indexing as core performance strategies, and `../03_DATABASE/finding_instances.md` §17 identifies filtering by severity, status, and website as the most frequently executed operations after dashboard requests.

Because cursor pagination cannot jump to an arbitrary page (`PAGINATION.md` §3.4), filtering is also how users reach specific data. That makes this contract load-bearing rather than convenient.

---

# 2. Scope

## In Scope

- The filter parameter grammar and comparison operators
- The complete filterable field set per resource
- Sort syntax and the sortable field set per resource
- Free-text search semantics
- How filters interact with pagination, ownership, and indexes
- Validation and error behaviour

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Cursor mechanics and page metadata | `PAGINATION.md` |
| Response envelope and field naming | `API_GUIDELINES.md` §7, §8 |
| Error object structure | `ERROR_HANDLING.md` |
| Which fields exist on each resource | The resource document, e.g. `findings.md` |
| Physical index definitions | `../03_DATABASE/*.md` Index Strategy sections |
| Knowledge Base full-text search (Phase 3) | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §14 |

---

# 3. Design Principles

## 3.1 Filterable Means Indexed

A field is filterable only if the database can filter it efficiently. Every filterable field in §5 maps to an index declared in the corresponding entity document. This is not a limitation imposed on clients arbitrarily — it is the mechanism by which the 300 ms collection budget in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 is kept true regardless of how a client composes filters.

Exposing an unindexed filter would let one client turn a 20 ms indexed lookup into a sequential scan of a customer's entire findings history. The allowlist prevents that by construction.

## 3.2 Allowlists, Never Passthrough

Filter and sort parameters are validated against an explicit allowlist per resource. No client-supplied string ever reaches a query builder as a column name, an operator, or a direction. This eliminates SQL injection through the filter surface entirely, satisfying the parameterized-query requirement in `../03_DATABASE/DATABASE_SCHEMA.md` §24.

## 3.3 One Grammar Everywhere

The same syntax applies to every resource. A developer who has filtered findings by severity can filter scans by status without consulting documentation. Only the field set changes.

## 3.4 Strict Rejection

An unknown filter, an unsupported operator, or an invalid value returns `422` rather than being ignored. Silently ignoring an unrecognized filter is dangerous in a security product: a client that believes it requested `severity=critical` and receives every finding may report a filtered view that is not filtered.

## 3.5 Filters Narrow, They Never Widen

Filters are applied *after* ownership predicates. No filter can expose a resource the caller could not otherwise see. `?user_id=` on a findings query is not a filter that reaches other tenants — it does not exist.

---

# 4. Filter Grammar

## 4.1 Equality

The simplest form is a bare query parameter:

```
GET /api/v1/findings?severity=critical
GET /api/v1/scans?scan_status=completed
GET /api/v1/websites?verification_status=verified
```

## 4.2 Membership

Comma-separated values mean "any of", translating to a SQL `IN` clause:

```
GET /api/v1/findings?severity=critical,high
GET /api/v1/scans?scan_status=queued,running
GET /api/v1/findings?status=detected,acknowledged,in_progress
```

Membership is the most common real query. A findings triage view asks for critical *and* high severity, and an in-progress view asks for three lifecycle states at once.

A maximum of 50 values may be supplied to a single membership filter. Exceeding it returns `422` with code `unsupported_filter`.

## 4.3 Comparison Operators

Operators are expressed as a bracketed suffix on the field name:

```
GET /api/v1/scans?started_at[gte]=2026-07-01T00:00:00Z
GET /api/v1/scans?security_score[lt]=60
GET /api/v1/findings?detected_at[gte]=2026-07-01T00:00:00Z&detected_at[lt]=2026-08-01T00:00:00Z
```

| Operator | Meaning | Applicable Types |
|----------|---------|------------------|
| `eq` | Equal to | all |
| `ne` | Not equal to | all |
| `gt` | Greater than | number, timestamp |
| `gte` | Greater than or equal to | number, timestamp |
| `lt` | Less than | number, timestamp |
| `lte` | Less than or equal to | number, timestamp |
| `in` | Member of a comma-separated set | string, enum, uuid |
| `nin` | Not a member of a comma-separated set | string, enum, uuid |
| `contains` | Case-insensitive substring | string |
| `starts_with` | Case-insensitive prefix | string |
| `is_null` | Field is `null` (`true`) or not `null` (`false`) | nullable fields |

The bracketed form is chosen over alternatives such as `filter[severity][eq]=critical` or an RSQL expression string because it is directly expressible in every HTTP client, readable in access logs, and parseable without a grammar. It also maps one-to-one onto FastAPI query parameter declarations, so operator support is visible in the generated OpenAPI document.

## 4.4 Range Filters

A range is two operators on the same field, combined with `AND`:

```
GET /api/v1/scans
    ?started_at[gte]=2026-07-01T00:00:00Z
    &started_at[lte]=2026-07-31T23:59:59Z
```

Both bounds are optional. An inverted range — where the lower bound exceeds the upper — returns `422` with field code `inconsistent_fields` rather than an empty result, because an inverted range is almost always a client bug.

## 4.5 Combining Filters

Multiple different filters combine with `AND`. Multiple values for one filter combine with `OR`.

```
GET /api/v1/findings
    ?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
    &severity=critical,high
    &status=detected,acknowledged
    &detected_at[gte]=2026-07-01T00:00:00Z
```

Reads as:

```
website_id = '3f7c...'
AND severity IN ('critical', 'high')
AND status   IN ('detected', 'acknowledged')
AND detected_at >= '2026-07-01T00:00:00Z'
```

`OR` across *different* fields is not supported. There is no way to express "critical severity OR detected in the last day". Arbitrary boolean composition would make it impossible to guarantee index coverage, and no InspectWP interface needs it. Where a genuine cross-field disjunction is required, the client issues two requests and merges client-side.

## 4.6 Null Filtering

```
GET /api/v1/scans?completed_at[is_null]=true
GET /api/v1/websites?verification_date[is_null]=false
```

Useful for finding scans that never finished, or websites that were never verified.

## 4.7 Boolean Filtering

Boolean fields accept `true` and `false` only. `1`, `0`, `yes`, and `on` are rejected with field code `invalid_type`, because permissive boolean parsing hides client bugs.

```
GET /api/v1/websites?auto_scan_enabled=true
```

---

# 5. Filterable Fields

Only the fields listed here may be filtered. Every entry is index-backed.

## 5.1 `GET /projects`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `status` | enum | `eq`, `in` | `projects.md` §11 |
| `slug` | string | `eq`, `starts_with` | `projects.md` §11 |
| `created_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `projects.md` §11 |
| `updated_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `projects.md` §11 |

## 5.2 `GET /websites`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `project_id` | uuid | `eq`, `in` | `websites.md` §12 |
| `status` | enum | `eq`, `in` | `websites.md` §12 |
| `verification_status` | enum | `eq`, `in` | `websites.md` §12 |
| `normalized_domain` | string | `eq`, `contains`, `starts_with` | `websites.md` §12 |
| `platform` | enum | `eq`, `in` | `websites.md` §12 |
| `auto_scan_enabled` | boolean | `eq` | — |
| `latest_security_score` | integer | `gt`, `gte`, `lt`, `lte`, `is_null` | denormalized column |
| `latest_scan_date` | timestamp | `gt`, `gte`, `lt`, `lte`, `is_null` | denormalized column |
| `created_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `websites.md` §12 |

`latest_security_score` and `latest_scan_date` are filterable because they are maintained as denormalized columns per `../03_DATABASE/websites.md` §18, not computed at request time. Filtering "show me every website scoring below 60" is therefore an indexed range scan rather than an aggregate over scan history.

## 5.3 `GET /scans` and `GET /websites/{website_id}/scans`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `website_id` | uuid | `eq`, `in` | `scan_sessions.md` §17 |
| `project_id` | uuid | `eq`, `in` | join on `websites` |
| `scan_status` | enum | `eq`, `in`, `ne` | `scan_sessions.md` §17 |
| `scan_type` | enum | `eq`, `in` | `scan_sessions.md` §17 |
| `trigger_source` | enum | `eq`, `in` | `scan_sessions.md` §10 |
| `security_score` | integer | `gt`, `gte`, `lt`, `lte`, `is_null` | `scan_sessions.md` §17 |
| `grade` | enum | `eq`, `in` | derived, indexed |
| `risk_level` | enum | `eq`, `in` | derived, indexed |
| `started_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `scan_sessions.md` §17 |
| `completed_at` | timestamp | `gt`, `gte`, `lt`, `lte`, `is_null` | `scan_sessions.md` §17 |
| `scanner_version` | string | `eq`, `in` | `scan_sessions.md` §4 |
| `rule_set_version` | string | `eq`, `in` | `scan_sessions.md` §4 |

Filtering by `scanner_version` supports a real operational need: after a scanner release changes detection behaviour, engineering must be able to isolate scans executed by a specific engine version.

## 5.4 `GET /findings`, `GET /scans/{scan_id}/findings`, `GET /websites/{website_id}/findings`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `scan_session_id` | uuid | `eq`, `in` | `finding_instances.md` §15 |
| `website_id` | uuid | `eq`, `in` | `finding_instances.md` §15 |
| `project_id` | uuid | `eq`, `in` | join on `websites` |
| `rule_id` | string | `eq`, `in` | `finding_instances.md` §15 |
| `severity` | enum | `eq`, `in`, `ne`, `gte`, `lte` | `finding_instances.md` §15 |
| `status` | enum | `eq`, `in`, `ne` | `finding_instances.md` §15 |
| `confidence` | enum | `eq`, `in`, `gte` | `finding_instances.md` §15 |
| `category` | enum | `eq`, `in` | join on `security_checks` |
| `knowledge_base_id` | string | `eq`, `in` | `finding_instances.md` §15 |
| `cvss_score` | number | `gt`, `gte`, `lt`, `lte` | derived, indexed |
| `owasp_category` | string | `eq`, `in` | join on `security_checks` |
| `cwe_id` | string | `eq`, `in` | join on `security_checks` |
| `detected_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `finding_instances.md` §15 |
| `is_open` | boolean | `eq` | derived — see §5.4.2 |

### 5.4.1 Ordered Comparison on Severity and Confidence

`severity` and `confidence` support `gte` and `lte` using their intrinsic risk order, not alphabetical order:

```
severity     critical > high > medium > low > info
confidence   high > medium > low
```

So `?severity[gte]=high` returns critical and high findings, and `?confidence[gte]=medium` returns high and medium confidence findings. This is far more useful than an equality list, because "at least this serious" is how security triage actually works. The mapping is implemented as an ordinal on the PostgreSQL ENUM, so the comparison remains index-backed.

### 5.4.2 The `is_open` Convenience Filter

`is_open=true` is shorthand for the lifecycle states that represent unresolved work:

```
is_open=true   →  status IN ('detected', 'acknowledged', 'in_progress', 'verification')
is_open=false  →  status IN ('resolved', 'closed', 'false_positive')
```

It exists because "open findings" is the single most frequently requested view — it appears in the dashboard, the website overview, and every report — and because defining it once on the server prevents each client from inventing its own definition. A client that hardcoded four status values would silently break when a fifth open state is introduced.

`is_open` and `status` are mutually exclusive. Supplying both returns `422` with field code `inconsistent_fields`.

## 5.5 `GET /reports` and `GET /scans/{scan_id}/reports`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `scan_session_id` | uuid | `eq`, `in` | `reports.md` §16 |
| `website_id` | uuid | `eq`, `in` | `reports.md` §16 |
| `report_type` | enum | `eq`, `in` | `reports.md` §16 |
| `report_format` | enum | `eq`, `in` | `reports.md` §16 |
| `status` | enum | `eq`, `in` | `reports.md` §16 |
| `generated_at` | timestamp | `gt`, `gte`, `lt`, `lte` | `reports.md` §16 |

## 5.6 `GET /security-checks`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `category` | enum | `eq`, `in` | `security_checks.md` §18 |
| `severity` | enum | `eq`, `in`, `gte`, `lte` | `security_checks.md` §18 |
| `status` | enum | `eq`, `in` | `security_checks.md` §18 |
| `enabled` | boolean | `eq` | `security_checks.md` §18 |
| `scanner_module` | enum | `eq`, `in` | `security_checks.md` §18 |
| `owasp_category` | string | `eq`, `in` | `security_checks.md` §11 |
| `cwe_id` | string | `eq`, `in` | `security_checks.md` §12 |
| `rule_id` | string | `eq`, `in`, `starts_with` | `security_checks.md` §18 |

`rule_id[starts_with]=HDR` returns every HTTP security header rule, which is how the frontend groups the catalog by prefix.

## 5.7 `GET /knowledge-base`

| Field | Type | Operators | Index Source |
|-------|------|-----------|--------------|
| `rule_id` | string | `eq`, `in`, `starts_with` | `knowledge_base.md` §13 |
| `status` | enum | `eq`, `in` | `knowledge_base.md` §13 |
| `category` | enum | `eq`, `in` | join on `security_checks` |
| `severity` | enum | `eq`, `in`, `gte` | join on `security_checks` |
| `version` | string | `eq` | `knowledge_base.md` §13 |
| `owasp_category` | string | `eq`, `in` | `knowledge_base.md` §10 |
| `cwe_id` | string | `eq`, `in` | `knowledge_base.md` §10 |
| `slug` | string | `eq` | `knowledge_base.md` §13 |

Non-administrator callers see only `status=published` articles regardless of any `status` filter supplied, per `../03_DATABASE/knowledge_base.md` §8. Draft security guidance must not leak before review.

---

# 6. Unsupported Filters

A filter that is not in §5 returns `422`:

```json
422 Unprocessable Entity

{
  "error": {
    "code": "unsupported_filter",
    "message": "The field 'evidence' cannot be filtered on this resource.",
    "category": "validation",
    "details": {
      "field": "evidence",
      "filterable_fields": [
        "scan_session_id", "website_id", "project_id", "rule_id",
        "severity", "status", "confidence", "category",
        "knowledge_base_id", "cvss_score", "owasp_category",
        "cwe_id", "detected_at", "is_open"
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/unsupported_filter"
  }
}
```

The error enumerates the valid set, so a developer can correct the call without opening documentation.

## 6.1 Deliberately Non-Filterable Fields

Some omissions are choices rather than oversights.

| Field | Why It Is Not Filterable |
|-------|--------------------------|
| `evidence` | JSONB with rule-specific shape; no index can serve arbitrary predicates, and matching on evidence text would be unreliable |
| `scan_artifact` | Large JSONB snapshot; filtering it would require full document scans |
| `ai_summary` | Non-deterministic generated text; filtering it would produce unreproducible results |
| `verification_notes` | Free text with no index; also potentially sensitive |
| `password_hash`, `token_hash` | Never exposed and never queryable through the API |
| `user_id` on tenant collections | Ownership is enforced, not filtered — see §3.5 |

Clients needing to locate findings by evidence content should filter by `rule_id`, since the rule determines the evidence shape. This is both faster and semantically correct.

---

# 7. Sorting

## 7.1 Syntax

```
GET /api/v1/findings?sort=severity
GET /api/v1/scans?sort=-started_at
GET /api/v1/findings?sort=severity,-detected_at
```

A leading `-` means descending. Absence means ascending. Multiple fields are comma-separated and applied in order.

A maximum of three sort fields is accepted. Deeper multi-column sorts cannot be index-backed and are rejected with `unsupported_sort_field`.

## 7.2 Mandatory Tiebreaker

The resource identifier is always appended as a final descending tiebreaker, whether or not the client asked for it:

```
sort=-started_at            →  ORDER BY started_at DESC, id DESC
sort=severity,-detected_at  →  ORDER BY severity ASC, detected_at DESC, id DESC
```

This is required for pagination correctness. Without a unique final key the ordering is not total, and rows can be duplicated or skipped at page boundaries — see `PAGINATION.md` §8.2.

## 7.3 Sortable Fields

| Resource | Sortable Fields | Default |
|----------|-----------------|---------|
| `/projects` | `created_at`, `updated_at`, `project_name`, `slug` | `-created_at` |
| `/websites` | `created_at`, `website_name`, `normalized_domain`, `latest_security_score`, `latest_scan_date` | `-created_at` |
| `/scans` | `started_at`, `completed_at`, `security_score`, `scan_number`, `duration_seconds` | `-started_at` |
| `/findings` | `severity`, `detected_at`, `confidence`, `cvss_score`, `rule_id`, `status` | `severity,-detected_at` |
| `/reports` | `generated_at`, `report_type`, `file_size` | `-generated_at` |
| `/security-checks` | `rule_id`, `severity`, `category`, `rule_name` | `rule_id` |
| `/knowledge-base` | `kb_id`, `rule_id`, `title`, `updated_at` | `kb_id` |
| `/auth/sessions` | `last_used_at`, `created_at` | `-last_used_at` |

## 7.4 Enum Sort Order

`severity` and `confidence` sort by risk order, not alphabetically:

```
sort=severity        →  critical, high, medium, low, info
sort=-severity       →  info, low, medium, high, critical
sort=confidence      →  high, medium, low
```

Alphabetical ordering would place `critical` after `high` and produce a triage list in a meaningless order. The PostgreSQL ENUM declaration order defines the ordinal, so this ordering is native to the database and index-backed.

## 7.5 Null Handling

Nulls sort last in ascending order and first in descending order. A scan that never completed has `completed_at = null`; sorting by `completed_at` ascending places finished scans first, which is what a user reviewing history expects.

## 7.6 Unsupported Sort Fields

```json
422 Unprocessable Entity

{
  "error": {
    "code": "unsupported_sort_field",
    "message": "The field 'evidence' cannot be used for sorting on this resource.",
    "category": "validation",
    "details": {
      "field": "evidence",
      "sortable_fields": [
        "severity", "detected_at", "confidence",
        "cvss_score", "rule_id", "status"
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/unsupported_sort_field"
  }
}
```

---

# 8. Search

## 8.1 The `q` Parameter

Resources that declare searchable fields accept a free-text `q` parameter:

```
GET /api/v1/websites?q=example
GET /api/v1/projects?q=client
GET /api/v1/security-checks?q=hsts
GET /api/v1/knowledge-base?q=clickjacking
```

## 8.2 Searchable Fields

| Resource | Searched Fields | Method |
|----------|-----------------|--------|
| `/projects` | `project_name`, `description` | Case-insensitive substring |
| `/websites` | `website_name`, `normalized_domain`, `primary_url` | Case-insensitive substring |
| `/security-checks` | `rule_id`, `rule_name`, `slug` | Case-insensitive substring |
| `/knowledge-base` | `kb_id`, `title`, `slug`, `summary` | Case-insensitive substring |
| `/findings` | `rule_id`, `knowledge_base_id` | Case-insensitive prefix |

Scans and Reports are not searchable. Neither carries meaningful free text — a Scan Session is identified by its website and timestamp, both of which are filterable and sortable.

## 8.3 Semantics

| Property | Behaviour |
|----------|-----------|
| Matching | Substring, case-insensitive, accent-insensitive |
| Multiple fields | `OR` across the resource's searchable fields |
| Minimum length | 2 characters; shorter returns `422` with field code `too_short` |
| Maximum length | 128 characters |
| Combination | Combines with filters using `AND` |
| Wildcards | Not supported; `%` and `_` are escaped and treated literally |

```
GET /api/v1/websites?q=example&status=active&latest_security_score[lt]=70
```

Reads as: active websites whose name, domain, or URL contains "example" *and* whose latest score is below 70.

## 8.4 Why Substring Search Rather Than Full-Text

PostgreSQL full-text search offers stemming and ranking, neither of which helps the Phase 1 use cases. Users search for a domain fragment, a project name, or a rule slug — all identifier-like strings where stemming actively hurts (`hsts` must not stem) and ranking is irrelevant for small result sets.

Substring matching over trigram indexes is supported for these fields and stays well within the collection budget.

Knowledge Base search over article *body* content is a Phase 3 capability per `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §14 and will introduce a dedicated full-text endpoint at that point. It is not served by `q` on the collection, which matches metadata only.

---

# 9. Interaction With Pagination

Filters, sorting, and pagination compose in a fixed order.

```
Ownership predicate      ← always first, never client-controlled
        │
        ▼
Filter predicates        ← §5
        │
        ▼
Search predicate         ← §8
        │
        ▼
Sort specification       ← §7, with identifier tiebreaker appended
        │
        ▼
Cursor predicate         ← PAGINATION.md §7.4
        │
        ▼
LIMIT (limit + 1)
```

Two consequences follow, and both matter to clients.

**Ownership precedes everything.** No filter combination can widen visibility. This is why `user_id` is not a filterable field on any tenant-scoped collection.

**A cursor is bound to its filter set.** The cursor carries a hash of the normalized filters (`PAGINATION.md` §7.1). Changing any filter or the sort mid-traversal returns `422 invalid_cursor`, and the client must restart from the first page. This is the documented, safe behaviour — applying a stale cursor to a new query would return a page from the middle of a result set the client has never seen.

Filter normalization sorts parameters and their values before hashing, so `?severity=high,critical` and `?severity=critical,high` produce the same hash and are interchangeable within one traversal.

---

# 10. Worked Examples

## 10.1 Triage View — Highest Risk, Still Open

```http
GET /api/v1/findings
    ?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
    &severity[gte]=high
    &is_open=true
    &sort=severity,-detected_at
    &limit=50
Authorization: Bearer <access_token>
```

```json
200 OK

{
  "data": [
    {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "rule_id": "FIL-006",
      "knowledge_base_id": "KB-FIL-006",
      "severity": "critical",
      "confidence": "high",
      "status": "detected",
      "cvss_score": 9.1,
      "detected_at": "2026-07-31T11:42:22Z"
    },
    {
      "finding_id": "d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "rule_id": "HDR-001",
      "knowledge_base_id": "KB-HDR-001",
      "severity": "high",
      "confidence": "high",
      "status": "acknowledged",
      "cvss_score": 5.3,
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

## 10.2 Regression Check — Scans That Scored Poorly This Month

```http
GET /api/v1/scans
    ?scan_status=completed
    &security_score[lt]=60
    &started_at[gte]=2026-07-01T00:00:00Z
    &sort=security_score
    &include_total=true
```

Ascending score sort surfaces the worst results first, which is the point of the query.

## 10.3 Compliance Slice — OWASP A05 Findings Across a Portfolio

```http
GET /api/v1/findings
    ?project_id=8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f
    &owasp_category=A05
    &is_open=true
    &sort=-cvss_score
```

Filtering by `owasp_category` joins to `security_checks` per §5.4, keeping compliance mappings in the rule catalog rather than duplicated onto findings — consistent with `ADR-008`.

## 10.4 Catalog Browse — Enabled Header Rules

```http
GET /api/v1/security-checks
    ?rule_id[starts_with]=HDR
    &enabled=true
    &status=production
    &sort=severity
```

## 10.5 Failure Investigation — Scans That Never Completed

```http
GET /api/v1/scans
    ?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
    &completed_at[is_null]=true
    &sort=-started_at
```

Returns queued, running, failed, and cancelled scans in one view — the natural query when a user reports "my scan is stuck".

---

# 11. Implementation Requirements

| Requirement | Detail |
|-------------|--------|
| Allowlist per resource | Filterable and sortable fields declared as explicit constants, not derived from the ORM model |
| Operator allowlist per field type | An operator invalid for a field's type returns `unsupported_filter` |
| Parameterized values | Every filter value is a bound parameter; no interpolation into SQL text |
| Type coercion before query | Timestamps, UUIDs, integers, and enums parsed and validated in the API layer |
| Enum ordinal comparison | `severity` and `confidence` comparisons use ENUM ordinals, not string comparison |
| Search escaping | `%`, `_`, and `\` escaped in `LIKE` patterns |
| Ownership predicate first | Applied in the repository before any client-supplied predicate |
| Tiebreaker injection | Identifier appended to every `ORDER BY` by the query builder |
| Index verification | Each documented filter and sort combination has an `EXPLAIN` test asserting index usage |
| Normalized filter hash | Parameters and values sorted before hashing for the cursor |
| Join minimization | Filters requiring a join (`category`, `owasp_category`, `cwe_id`, `project_id`) use a single join, never a subquery per row |
| Cross-tenant safety | Filter values are never used to widen the ownership predicate |

---

# 12. Testing Requirements

| Test | Assertion |
|------|-----------|
| Every documented filter works | One test per field and operator combination in §5 |
| Every documented sort works | One test per field in §7.3, both directions |
| Unknown filter rejected | Returns `unsupported_filter` with the valid set enumerated |
| Unknown sort rejected | Returns `unsupported_sort_field` with the valid set enumerated |
| Invalid operator for type rejected | `contains` on an integer field returns `unsupported_filter` |
| Enum ordering correct | `sort=severity` returns critical before high before medium |
| Ordered comparison correct | `severity[gte]=high` returns critical and high only |
| `is_open` mapping correct | Matches the four open statuses exactly |
| `is_open` and `status` conflict | Supplying both returns `inconsistent_fields` |
| Inverted range rejected | `gte` greater than `lte` returns `inconsistent_fields` |
| Search escaping | `q=100%` matches the literal string, not a wildcard |
| Filter and cursor consistency | Changing a filter mid-traversal returns `invalid_cursor` |
| Normalization | Reordered membership values produce an interchangeable cursor |
| Ownership isolation | No filter combination returns another tenant's rows |
| Draft KB hidden | `status=draft` as a non-administrator returns no draft articles |
| Index usage | `EXPLAIN` shows an index scan for every documented combination |

---

# 13. Summary

InspectWP collections are narrowed with a single filter grammar: bare equality, comma-separated membership, and bracketed comparison operators such as `[gte]` and `[is_null]`. Filters combine with `AND` across fields and `OR` within one field; arbitrary boolean composition is deliberately unsupported because it cannot be guaranteed index-backed.

Filterable and sortable fields are explicit allowlists, and every entry maps to an index declared in the corresponding entity document. That constraint is what keeps collection responses inside their 300 ms budget no matter how a client composes a query, and it eliminates injection through the filter surface entirely. Unknown filters and sorts are rejected with the valid set enumerated, because silently ignoring a filter in a security product can turn an unfiltered list into a misleading report.

Two conveniences exist because they encode product meaning that would otherwise be reinvented by every client: ordered comparison on `severity` and `confidence` using risk order rather than alphabetical order, and the `is_open` filter that defines "unresolved" once on the server. Sorting always carries an identifier tiebreaker so pagination stays correct, and filters are always applied after ownership predicates so no filter can widen what a caller may see.

---

# 14. Related Documents

- `API_GUIDELINES.md`
- `PAGINATION.md`
- `ERROR_HANDLING.md`
- `findings.md`
- `scans.md`
- `knowledge_base.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/websites.md`
- `../02_SCANNER/SCANNER_CATALOG.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Filtering, Sorting & Search contract |
