# InspectWP - Knowledge Base API

**Project:** InspectWP  
**Document:** Knowledge Base & Security Checks Resources  
**Database Tables:** `knowledge_base`, `security_checks`  
**Entity Documents:** `../03_DATABASE/knowledge_base.md`, `../03_DATABASE/security_checks.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the two entities that together define what InspectWP can detect and what it knows about each issue: the Security Check catalog and the versioned Knowledge Base.

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §1 calls the Knowledge Base the intelligence layer of InspectWP and the single source of truth for every security finding. `../03_DATABASE/knowledge_base.md` §19 calls it the documentation foundation of the platform. Both state the same division of labour, which this API preserves exactly:

```
Security Check   defines what is detected
Knowledge Base   explains what it means and how to fix it
Finding          records that it was detected here, at this version
```

Two properties make these resources unlike everything else in the API. They are **platform-global** — not owned by any tenant, identical for every customer. And they are **versioned content**, where an old version is as important as the current one, because historical findings and reports depend on it.

---

# 2. Scope

## In Scope

- The Security Check resource and catalog endpoints
- The Knowledge Base article resource and retrieval endpoints
- Version listing and version-pinned retrieval
- Administrator authoring and publishing endpoints
- Caching behaviour for global content

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Finding representation and the guidance endpoint | `findings.md` §7 |
| Scan execution and rule invocation | `scans.md` |
| Rule implementation, manifests, detectors | `../02_SCANNER/RULE_ENGINE.md` |
| The authoritative rule inventory | `../02_SCANNER/SCANNER_CATALOG.md` |
| Article content standards and authoring guidance | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` |
| AI use of Knowledge Base content | `../06_AI/` |
| Entity semantics, index strategy, audit events | `../03_DATABASE/knowledge_base.md`, `../03_DATABASE/security_checks.md` |

---

# 3. Design Decisions

## 3.1 These Resources Are Public

`GET /security-checks` and `GET /knowledge-base` accept unauthenticated requests, per `AUTHENTICATION.md` §14.

The rule catalog is published capability documentation: a prospective customer evaluating InspectWP should be able to see exactly which checks it performs. The Knowledge Base is general security guidance, not customer data — "what HSTS is and how to enable it on Nginx" belongs to the industry, not to one tenant.

Nothing tenant-specific is reachable. Neither resource contains a finding, a website, or a score. Public access is safe because these resources have no ownership dimension at all.

## 3.2 Only Published Content Is Visible

`../03_DATABASE/knowledge_base.md` §8 states that only Published entries are available to reports and dashboards. Non-administrator callers therefore see published articles only, regardless of any `status` filter they supply.

Draft security guidance is unreviewed. Publishing it early would put unverified remediation advice in front of users, which is a correctness risk in a product whose value depends on the accuracy of its recommendations.

## 3.3 Versions Are First-Class

Article versions are addressable resources, not history metadata.

`../03_DATABASE/knowledge_base.md` §5 requires historical findings to keep referencing the version used when they were detected, and `../03_DATABASE/DATABASE_SCHEMA.md` §17 stores both `knowledge_base_id` and `knowledge_base_version` on every finding for that purpose. An API that could only return the current version would break every historical report the moment an article was revised.

## 3.4 Two Resources, Not One

Security Checks and Knowledge Base articles are separate collections even though `../03_DATABASE/relationships.md` §11 makes them one-to-one.

They serve different questions. "What can InspectWP detect?" is answered by the catalog: rule identifiers, categories, severities, execution status, standards mappings. "What does this issue mean and how do I fix it?" is answered by the article: explanation, impact, remediation, hosting guides, references.

Merging them would produce a resource where half the fields are irrelevant to any given caller, and would blur the separation that `ADR-008` exists to maintain.

---

# 4. Endpoint Summary

## 4.1 Security Checks

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| `GET` | `/security-checks` | List the rule catalog | Public |
| `GET` | `/security-checks/{rule_id}` | Retrieve one rule | Public |
| `GET` | `/security-checks/categories` | List categories with counts | Public |
| `PATCH` | `/admin/security-checks/{rule_id}` | Enable, disable, or change status | Administrator |

## 4.2 Knowledge Base

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| `GET` | `/knowledge-base` | List articles | Public |
| `GET` | `/knowledge-base/{kb_id}` | Retrieve the current version | Public |
| `GET` | `/knowledge-base/{kb_id}/versions` | List all versions | Public |
| `GET` | `/knowledge-base/{kb_id}/versions/{version}` | Retrieve a specific version | Public |
| `POST` | `/admin/knowledge-base` | Create a draft article | Administrator |
| `PATCH` | `/admin/knowledge-base/{kb_id}` | Update a draft | Administrator |
| `POST` | `/admin/knowledge-base/{kb_id}/publish` | Publish a draft version | Administrator |
| `POST` | `/admin/knowledge-base/{kb_id}/deprecate` | Deprecate a version | Administrator |

---

# 5. Security Check Resource

## 5.1 Fields

| Field | Type | Nullable | Description |
|-------|------|:--------:|-------------|
| `rule_id` | string | No | Canonical identifier, e.g. `HDR-001` |
| `slug` | string | No | Machine-friendly name, e.g. `missing_hsts` |
| `rule_name` | string | No | Human-readable name |
| `rule_version` | string | No | Current rule version |
| `category` | enum | No | Primary category |
| `scanner_module` | enum | No | Owning scanner module |
| `severity` | enum | No | Default severity |
| `confidence_strategy` | enum | No | `deterministic`, `heuristic`, `fingerprint` |
| `status` | enum | No | `draft`, `testing`, `production`, `deprecated`, `disabled` |
| `enabled` | boolean | No | Whether the rule executes in normal scans |
| `cvss_base_score` | number | Yes | Default CVSS base score |
| `cvss_vector` | string | Yes | CVSS vector string |
| `owasp_category` | string | Yes | OWASP mapping |
| `cwe_id` | string | Yes | CWE mapping |
| `cwe_name` | string | Yes | CWE title |
| `knowledge_base_id` | string | No | Associated article |
| `supports_verification` | boolean | No | Whether the rule can be verified independently |
| `evidence_type` | enum | No | Evidence shape produced — see `findings.md` §6.4 |
| `documentation_url` | string | Yes | Public documentation link |
| `introduced_in_version` | string | No | Rule set version that introduced it |
| `deprecated_in_version` | string | Yes | Rule set version that deprecated it |
| `created_at` | timestamp | No | Creation |
| `updated_at` | timestamp | No | Last modification |

## 5.2 Example

```json
{
  "rule_id": "HDR-001",
  "slug": "missing_hsts",
  "rule_name": "Missing HSTS Header",
  "rule_version": "1.0.0",
  "category": "http_security_headers",
  "scanner_module": "security_headers",
  "severity": "high",
  "confidence_strategy": "deterministic",
  "status": "production",
  "enabled": true,
  "cvss_base_score": 5.3,
  "cvss_vector": "CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:L/A:N",
  "owasp_category": "A05:2021 Security Misconfiguration",
  "cwe_id": "CWE-693",
  "cwe_name": "Protection Mechanism Failure",
  "knowledge_base_id": "KB-HDR-001",
  "supports_verification": true,
  "evidence_type": "http_header_absent",
  "documentation_url": "https://docs.inspectwp.com/checks/HDR-001",
  "introduced_in_version": "2026.07.1",
  "deprecated_in_version": null,
  "created_at": "2026-06-01T00:00:00Z",
  "updated_at": "2026-07-01T00:00:00Z"
}
```

## 5.3 `rule_id` Is the Path Identifier

Security Checks are addressed by `rule_id`, not by a UUID:

```
GET /api/v1/security-checks/HDR-001
```

This is a deliberate exception to the UUID convention in `ADR-005`. UUIDs exist to prevent enumeration of tenant data; a rule catalog is published documentation that is *meant* to be enumerable. `HDR-001` is the identifier used in `../02_SCANNER/SCANNER_CATALOG.md`, in rule manifests, in findings, and in customer conversations — using anything else in the URL would create a second identifier for the same concept.

The identifiers come from `../02_SCANNER/SCANNER_CATALOG.md` §7: `HDR-`, `SSL-`, `COK-`, `WP-`, `INF-`, `FIL-`, `DNS-`, `SRV-`.

## 5.4 Fields the API Adds

Two fields are not in the entity document and exist because clients need them:

**`supports_verification`** tells a client whether `POST /findings/{id}/verify` will work for findings from this rule. Without it, the frontend cannot decide whether to show a Verify button, and `findings.md` §10.5 would surface `finding_not_verifiable` as an avoidable error.

**`evidence_type`** tells a client which evidence shape to expect, so an evidence renderer can be selected before the evidence is fetched.

`internal_notes` from `../03_DATABASE/security_checks.md` §4 is never exposed. It exists for rule maintainers and may contain detection tuning detail or false-positive analysis that would help someone evade a check.

---

# 6. Browse the Catalog

## 6.1 Request

```http
GET /api/v1/security-checks?category=http_security_headers&enabled=true&sort=severity
```

## 6.2 Response

```json
200 OK
Cache-Control: public, max-age=3600, stale-while-revalidate=86400
ETag: "W/\"catalog-2026.07.1\""

{
  "data": [
    {
      "rule_id": "HDR-002",
      "slug": "missing_csp",
      "rule_name": "Missing Content-Security-Policy Header",
      "category": "http_security_headers",
      "severity": "high",
      "status": "production",
      "enabled": true,
      "cvss_base_score": 6.1,
      "owasp_category": "A05:2021 Security Misconfiguration",
      "cwe_id": "CWE-693",
      "knowledge_base_id": "KB-HDR-002",
      "supports_verification": true
    },
    {
      "rule_id": "HDR-001",
      "slug": "missing_hsts",
      "rule_name": "Missing HSTS Header",
      "category": "http_security_headers",
      "severity": "high",
      "status": "production",
      "enabled": true,
      "cvss_base_score": 5.3,
      "owasp_category": "A05:2021 Security Misconfiguration",
      "cwe_id": "CWE-693",
      "knowledge_base_id": "KB-HDR-001",
      "supports_verification": true
    }
  ],
  "pagination": {
    "limit": 25,
    "has_more": true,
    "next_cursor": "eyJ2IjoxLCJzIjoic2V2ZXJpdHkiLCJrIjpb...",
    "prev_cursor": null,
    "total_count": null
  }
}
```

## 6.3 Filtering and Sorting

Per `FILTERING_AND_SORTING.md` §5.6 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `category`, `severity`, `status`, `enabled`, `scanner_module`, `owasp_category`, `cwe_id`, `rule_id` |
| Sortable | `rule_id`, `severity`, `category`, `rule_name` |
| Default sort | `rule_id` |
| Searchable via `q` | `rule_id`, `rule_name`, `slug` |

`rule_id[starts_with]=HDR` returns every header rule, which is how the frontend groups the catalog by prefix.

`GET /security-checks?owasp_category=A05` is the compliance query: every rule mapping to one OWASP category. This is only possible because standards mappings live on the rule rather than being duplicated onto findings — the arrangement `ADR-008` prescribes.

## 6.4 Visibility by Role

| Caller | Sees |
|--------|------|
| Public and authenticated users | `status` in `production` or `deprecated` |
| Administrator | All statuses, including `draft`, `testing`, `disabled` |

Draft and testing rules are hidden from users because their detection behaviour is not yet validated. Deprecated rules remain visible, because historical findings reference them and `../03_DATABASE/security_checks.md` §8 requires historical findings to keep referencing deprecated rules.

## 6.5 Categories

```http
GET /api/v1/security-checks/categories
```

```json
200 OK
Cache-Control: public, max-age=3600

{
  "data": [
    {
      "category": "http_security_headers",
      "display_name": "HTTP Security Headers",
      "description": "Analyzes missing or weak HTTP security headers.",
      "scanner_module": "security_headers",
      "rule_count": 8,
      "enabled_rule_count": 8,
      "severity_breakdown": { "critical": 0, "high": 3, "medium": 3, "low": 2, "info": 0 }
    },
    {
      "category": "ssl_tls",
      "display_name": "SSL / TLS",
      "description": "Certificate validity and HTTPS configuration.",
      "scanner_module": "ssl_tls",
      "rule_count": 7,
      "enabled_rule_count": 7,
      "severity_breakdown": { "critical": 1, "high": 3, "medium": 3, "low": 0, "info": 0 }
    }
  ]
}
```

Categories and descriptions come from `../02_SCANNER/SCANNER_CATALOG.md` §3. This endpoint is what lets a marketing page or an onboarding screen state exactly what InspectWP checks, generated from the catalog rather than maintained by hand.

---

# 7. Knowledge Base Article Resource

## 7.1 Fields

| Field | Type | Nullable | Description |
|-------|------|:--------:|-------------|
| `knowledge_base_id` | string | No | Identifier, e.g. `KB-HDR-001` |
| `rule_id` | string | No | Associated Security Check |
| `version` | string | No | Semantic version of this article |
| `slug` | string | No | URL-safe name |
| `status` | enum | No | `draft`, `review`, `published`, `deprecated`, `archived` |
| `title` | string | No | Article title |
| `short_description` | string | No | One-line description |
| `summary` | string | No | Paragraph summary |
| `technical_explanation` | string | No | Detailed explanation |
| `detection_logic_summary` | string | Yes | How the scanner detects this |
| `common_causes` | array | Yes | Typical root causes |
| `business_impact` | string | No | Business consequences |
| `technical_impact` | string | No | Technical consequences |
| `user_impact` | string | Yes | Effect on site visitors |
| `compliance_impact` | string | Yes | Compliance consequences |
| `severity` | enum | No | Severity per this article |
| `cvss_score` | number | Yes | CVSS base score |
| `cvss_vector` | string | Yes | CVSS vector |
| `owasp_category` | string | Yes | OWASP mapping |
| `cwe_id` | string | Yes | CWE mapping |
| `compliance_mappings` | array | Yes | PCI DSS, ISO 27001, NIST |
| `remediation` | object | No | Remediation guidance — see §7.3 |
| `verification` | object | No | Verification guidance |
| `references` | array | No | Authoritative sources |
| `related_checks` | array | Yes | Related rule identifiers |
| `tags` | array | Yes | Search and grouping tags |
| `is_current_version` | boolean | No | Whether this is the newest published version |
| `current_version` | string | No | The newest published version |
| `published_at` | timestamp | Yes | Publication time |
| `deprecated_at` | timestamp | Yes | Deprecation time |
| `created_at` | timestamp | No | Creation |
| `updated_at` | timestamp | No | Last modification |

Fields correspond to `../03_DATABASE/knowledge_base.md` §4 and the check structure in `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §4.

`author` from the entity document is not exposed publicly. Attributing security guidance to a named individual invites contact outside support channels and adds no value for the reader.

## 7.2 Example

```json
{
  "knowledge_base_id": "KB-HDR-001",
  "rule_id": "HDR-001",
  "version": "1.2.0",
  "slug": "missing-hsts-header",
  "status": "published",
  "title": "Missing HSTS Header",
  "short_description": "The site does not send a Strict-Transport-Security header.",
  "summary": "Without HSTS, a browser may connect to the site over unencrypted HTTP before being redirected, leaving the first request vulnerable to interception and protocol downgrade attacks.",
  "technical_explanation": "The Strict-Transport-Security response header instructs browsers to use HTTPS exclusively for a domain for a specified period. When the header is absent, a browser visiting the site by typing the hostname will attempt HTTP first. That initial request can be intercepted and redirected before any encrypted connection is established, which is the basis of SSL-stripping attacks.",
  "detection_logic_summary": "The scanner examines the response headers of the site's HTTPS homepage for a Strict-Transport-Security header and records its absence.",
  "common_causes": [
    "HTTPS was enabled without adding the header",
    "The header is set on a CDN but not at the origin",
    "A caching layer strips response headers"
  ],
  "business_impact": "Visitors may have their traffic intercepted on public networks, which can expose login credentials and session cookies. Several compliance frameworks expect HSTS on sites handling personal data.",
  "technical_impact": "The initial request is exposed to man-in-the-middle interception and protocol downgrade, and session cookies may be transmitted over an unencrypted channel.",
  "user_impact": "Visitors on untrusted networks are at risk of session hijacking.",
  "compliance_impact": "May be flagged during PCI DSS assessment for sites processing card data.",
  "severity": "high",
  "cvss_score": 5.3,
  "cvss_vector": "CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:L/I:L/A:N",
  "owasp_category": "A05:2021 Security Misconfiguration",
  "cwe_id": "CWE-693",
  "compliance_mappings": [
    { "framework": "PCI DSS", "reference": "4.2.1" },
    { "framework": "ISO 27001", "reference": "A.8.24" },
    { "framework": "NIST CSF", "reference": "PR.DS-2" }
  ],

  "remediation": {
    "summary": "Send a Strict-Transport-Security header with a max-age of at least one year.",
    "estimated_fix_time": "10 Minutes",
    "difficulty": "Easy",
    "required_skills": ["Hosting Panel"],
    "steps": [
      "Confirm the site is fully reachable over HTTPS and that all internal links use HTTPS.",
      "Add a Strict-Transport-Security header with max-age=31536000.",
      "Add includeSubDomains only if every subdomain supports HTTPS.",
      "Consider preload once the configuration has been stable for some time."
    ],
    "best_practice": "Start with a short max-age, confirm nothing breaks, then increase to one year. HSTS is difficult to undo, because browsers honour a cached policy for its full duration.",
    "hosting_guides": [
      {
        "environment": "Apache",
        "instructions": "Add the header in .htaccess or the virtual host configuration.",
        "example": "Header always set Strict-Transport-Security \"max-age=31536000; includeSubDomains\""
      },
      {
        "environment": "Nginx",
        "instructions": "Add the header in the server block.",
        "example": "add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains\" always;"
      },
      {
        "environment": "Cloudflare",
        "instructions": "Enable HSTS under SSL/TLS, Edge Certificates, HTTP Strict Transport Security."
      },
      {
        "environment": "WP Engine",
        "instructions": "Enable HSTS in the WP Engine User Portal under the site's SSL settings."
      }
    ],
    "common_mistakes": [
      "Adding includeSubDomains while a subdomain is HTTP-only, which makes it unreachable",
      "Enabling preload before the configuration is stable",
      "Setting the header at the CDN while the origin remains directly reachable over HTTP"
    ]
  },

  "verification": {
    "summary": "Confirm the header is present, then run a Verification Scan.",
    "steps": [
      "Request the homepage over HTTPS and inspect the response headers.",
      "Confirm Strict-Transport-Security is present with the intended max-age.",
      "Run a Verification Scan for this finding."
    ]
  },

  "references": [
    { "title": "Strict-Transport-Security", "url": "https://developer.mozilla.org/docs/Web/HTTP/Headers/Strict-Transport-Security", "source": "MDN" },
    { "title": "RFC 6797 — HTTP Strict Transport Security", "url": "https://www.rfc-editor.org/rfc/rfc6797", "source": "IETF" },
    { "title": "OWASP A05:2021", "url": "https://owasp.org/Top10/A05_2021-Security_Misconfiguration/", "source": "OWASP" },
    { "title": "CWE-693", "url": "https://cwe.mitre.org/data/definitions/693.html", "source": "MITRE" }
  ],

  "related_checks": ["HDR-002", "HDR-003", "SSL-001"],
  "tags": ["headers", "https", "transport-security"],
  "is_current_version": true,
  "current_version": "1.2.0",
  "published_at": "2026-07-01T00:00:00Z",
  "deprecated_at": null,
  "created_at": "2026-06-01T00:00:00Z",
  "updated_at": "2026-07-01T00:00:00Z"
}
```

## 7.3 Remediation Structure

The `remediation` object implements `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §4 through §9 in full: summary, detailed steps, best practice, hosting-specific guides, estimated fix time, difficulty, required skills, and common mistakes.

`hosting_guides` covers the environments listed in §5 of that document — Apache, Nginx, LiteSpeed, IIS, Cloudflare, WP Engine, Kinsta, Hostinger, SiteGround, cPanel, Plesk. When accessed through `GET /findings/{id}/guidance`, the guide matching the detected hosting provider is returned first (`findings.md` §7.5).

`common_mistakes` exists because the HSTS example above illustrates a real hazard: a fix applied incorrectly can make subdomains unreachable, and a warning is more valuable than the instruction it accompanies.

## 7.4 References Are Authoritative Only

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §10 instructs: never rely on unofficial blogs when an official reference exists. Every reference carries a `source` field, and permitted sources are OWASP, MITRE, IETF, MDN, W3C, WordPress.org, NIST, PCI SSC, and vendor documentation.

The constraint protects trust. A remediation citing a blog post that later disappears leaves the user unable to verify the advice.

---

# 8. Retrieve an Article

## 8.1 Current Version

```http
GET /api/v1/knowledge-base/KB-HDR-001
```

```http
200 OK
Cache-Control: public, max-age=3600, stale-while-revalidate=86400
ETag: "W/\"kb-hdr-001-1.2.0\""
```

Returns the current published version.

## 8.2 Specific Version

```http
GET /api/v1/knowledge-base/KB-HDR-001/versions/1.0.0
```

```json
200 OK
Cache-Control: public, max-age=86400, immutable

{
  "knowledge_base_id": "KB-HDR-001",
  "version": "1.0.0",
  "status": "deprecated",
  "title": "Missing HSTS Header",
  "is_current_version": false,
  "current_version": "1.2.0",
  "superseded_by": "1.1.0",
  "deprecated_at": "2026-06-15T00:00:00Z",
  "...": "full article content at version 1.0.0"
}
```

A specific version is `immutable` in its cache directive, because a published version never changes. Only a new version is created.

This endpoint is what `findings.md` §7.4 uses to resolve pinned guidance. A finding detected under version 1.0.0 resolves 1.0.0, even though 1.2.0 exists.

## 8.3 Version List

```http
GET /api/v1/knowledge-base/KB-HDR-001/versions
```

```json
200 OK
Cache-Control: public, max-age=3600

{
  "knowledge_base_id": "KB-HDR-001",
  "rule_id": "HDR-001",
  "current_version": "1.2.0",
  "data": [
    {
      "version": "1.2.0",
      "status": "published",
      "change_type": "minor",
      "change_summary": "Added WP Engine hosting guidance and an RFC 6797 reference.",
      "published_at": "2026-07-01T00:00:00Z",
      "is_current_version": true
    },
    {
      "version": "1.1.0",
      "status": "deprecated",
      "change_type": "minor",
      "change_summary": "Clarified includeSubDomains guidance and added a common mistake.",
      "published_at": "2026-06-15T00:00:00Z",
      "is_current_version": false
    },
    {
      "version": "1.0.0",
      "status": "deprecated",
      "change_type": "initial",
      "change_summary": "Initial article.",
      "published_at": "2026-06-01T00:00:00Z",
      "is_current_version": false
    }
  ]
}
```

`change_summary` matters more than it appears. When a user viewing a finding sees `is_current_version: false`, the summary tells them whether the newer version is a wording improvement or a substantive change to the remediation — which is the difference between ignoring it and acting on it.

## 8.4 Versioning Semantics

Per `../03_DATABASE/knowledge_base.md` §7 and `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §12:

| Change | Version Increment | Examples |
|--------|-------------------|----------|
| Wording, references, formatting | Minor | Clarified explanation, added a reference or hosting guide |
| Documentation or remediation substance | Major | Changed recommended configuration, revised severity or impact |

Historical findings retain the version used during detection, whichever kind of change occurs. A major version bump never rewrites a past report.

## 8.5 Filtering and Search

Per `FILTERING_AND_SORTING.md` §5.7 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `rule_id`, `status`, `category`, `severity`, `version`, `owasp_category`, `cwe_id`, `slug` |
| Sortable | `kb_id`, `rule_id`, `title`, `updated_at` |
| Default sort | `kb_id` |
| Searchable via `q` | `kb_id`, `title`, `slug`, `summary` |

`q` matches metadata only. Full-text search over article bodies is a Phase 3 capability per `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §14 and `../03_DATABASE/knowledge_base.md` §16, and will arrive as a dedicated search endpoint rather than by overloading `q`.

## 8.6 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `knowledge_base_not_found` | Unknown identifier |
| 404 | `knowledge_base_version_not_found` | Unknown version |
| 404 | `knowledge_base_not_published` | Article exists but is not published; hidden from non-administrators |
| 404 | `security_check_not_found` | Unknown rule identifier |

`knowledge_base_not_published` returns `404` rather than `403`. A draft article's existence is not information a public caller should receive — publishing state is internal editorial workflow.

---

# 9. Caching

These are the only resources in the API with `public` cache directives, per `API_GUIDELINES.md` §11.

| Resource | Directive |
|----------|-----------|
| `/security-checks` collection | `public, max-age=3600, stale-while-revalidate=86400` |
| `/security-checks/{rule_id}` | `public, max-age=3600, stale-while-revalidate=86400` |
| `/security-checks/categories` | `public, max-age=3600` |
| `/knowledge-base` collection | `public, max-age=3600, stale-while-revalidate=86400` |
| `/knowledge-base/{kb_id}` | `public, max-age=3600, stale-while-revalidate=86400` |
| `/knowledge-base/{kb_id}/versions` | `public, max-age=3600` |
| `/knowledge-base/{kb_id}/versions/{version}` | `public, max-age=86400, immutable` |

`public` is safe here and nowhere else, because these resources contain no tenant data. Every other response in the API carries `private` so that shared caches cannot retain one customer's findings.

Conditional requests are supported:

```http
GET /api/v1/knowledge-base/KB-HDR-001
If-None-Match: "W/\"kb-hdr-001-1.2.0\""

304 Not Modified
```

`../03_DATABASE/knowledge_base.md` §15 notes that articles change infrequently, that frequently accessed entries should be cached, and that reports should avoid repeated queries for identical articles. Aggressive caching here is what makes report generation cheap: a report with fourteen findings resolves fourteen articles, nearly all served from cache.

---

# 10. Administrator Endpoints

`../00_OVERVIEW/01_PRD.md` §6 gives administrators responsibility for managing scan rules and the Knowledge Base. These endpoints are the interface.

## 10.1 Rule Administration

```http
PATCH /api/v1/admin/security-checks/HDR-001
Authorization: Bearer <administrator_access_token>

{
  "enabled": false,
  "note": "Elevated false positive rate on CDN-fronted sites; investigating."
}
```

| Field | Allowed Values |
|-------|----------------|
| `enabled` | `true`, `false` |
| `status` | `draft`, `testing`, `production`, `deprecated`, `disabled` |
| `note` | Required; recorded in the audit event |

Rules cannot be created or deleted through the API. `../03_DATABASE/security_checks.md` §14 makes `manifest.yaml` the source of truth for rule metadata, and rules are registered by the Rule Registry at scanner initialization (`../02_SCANNER/RULE_ENGINE.md` §8). A rule created through the API would have no detector.

`../03_DATABASE/relationships.md` §15 states that rules should never be physically deleted; `deprecated` or `disabled` is used instead. The API offers no delete method, so that constraint cannot be violated.

Disabling a rule takes effect on subsequent scans. It never alters historical findings, which continue to reference the rule and its version.

## 10.2 Article Authoring

```http
POST /api/v1/admin/knowledge-base
Authorization: Bearer <administrator_access_token>

{
  "rule_id": "HDR-009",
  "version": "1.0.0",
  "title": "Missing Cross-Origin-Opener-Policy Header",
  "short_description": "...",
  "summary": "...",
  "technical_explanation": "...",
  "business_impact": "...",
  "technical_impact": "...",
  "severity": "medium",
  "remediation": { "...": "..." },
  "verification": { "...": "..." },
  "references": [ "..." ]
}
```

Creates the article in `draft` status. Required fields follow `../03_DATABASE/knowledge_base.md` §11: identifier, rule identifier, version, title, summary, technical explanation, remediation, status.

## 10.3 Publishing Workflow

Per `../03_DATABASE/knowledge_base.md` §12:

```
        Draft
          │  PATCH until ready
          ▼
        Review
          │  POST /publish
          ▼
      Published
          │  a newer version is published
          ▼
      Deprecated
          │
          ▼
       Archived
```

```http
POST /api/v1/admin/knowledge-base/KB-HDR-009/publish

{
  "change_type": "initial",
  "change_summary": "Initial article for the Cross-Origin-Opener-Policy check.",
  "reviewed_by": "5c6d7e8f-9a0b-4c1d-8e2f-3a4b5c6d7e8f"
}
```

Publishing:

- Transitions the version to `published`
- Deprecates the previous published version
- Makes it the `current_version`
- Makes it visible to public callers
- Never alters findings referencing earlier versions

`reviewed_by` is required and must differ from the publishing administrator. Security guidance is exactly the kind of content where a second reader catches an error that would otherwise reach every customer, and requiring a distinct reviewer enforces that rather than trusting it.

A published version can never be edited. `PATCH` on a published article returns `409 invalid_state_transition`, naming the version-creation path instead. This is what makes the `immutable` cache directive in §9 truthful, and what makes historical version references trustworthy.

## 10.4 Deprecation

```http
POST /api/v1/admin/knowledge-base/KB-HDR-001/deprecate

{
  "version": "1.0.0",
  "reason": "Superseded by 1.1.0 with corrected includeSubDomains guidance."
}
```

A deprecated version remains retrievable. Findings that reference it must continue to resolve, per `../03_DATABASE/relationships.md` §15, which requires older versions to remain available for historical findings.

## 10.5 Administrator Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `permission_denied` | Caller is not an administrator |
| 404 | `security_check_not_found` | Unknown rule |
| 404 | `knowledge_base_not_found` | Unknown article |
| 409 | `duplicate_resource` | Version already exists |
| 409 | `invalid_state_transition` | Editing a published version, or invalid workflow transition |
| 422 | `validation_failed` | Missing required content, or `reviewed_by` equals the publisher |

---

# 11. Authorization and Rate Limits

## 11.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /security-checks` | ✔ | ✔ | ✔ | ✔ all statuses |
| `GET /security-checks/{rule_id}` | ✔ | ✔ | ✔ | ✔ |
| `GET /security-checks/categories` | ✔ | ✔ | ✔ | ✔ |
| `GET /knowledge-base` | ✔ published | ✔ published | ✔ published | ✔ all |
| `GET /knowledge-base/{kb_id}` | ✔ published | ✔ published | ✔ published | ✔ all |
| `GET /knowledge-base/{kb_id}/versions` | ✔ | ✔ | ✔ | ✔ |
| `PATCH /admin/security-checks/{rule_id}` | — | — | — | ✔ |
| `POST` / `PATCH /admin/knowledge-base` | — | — | — | ✔ |
| `POST /admin/knowledge-base/{kb_id}/publish` | — | — | — | ✔ |
| `POST /admin/knowledge-base/{kb_id}/deprecate` | — | — | — | ✔ |

These are the only resources with no ownership dimension. There is no ownership chain to resolve, because there is no owner — which is what makes them safely public.

## 11.2 Rate Limits

Per `RATE_LIMITING.md` §5.1:

| Endpoint | Bucket | Authenticated | Unauthenticated |
|----------|--------|--------------:|----------------:|
| `GET /security-checks*` | `knowledge_base` | 300/min | 120/min |
| `GET /knowledge-base*` | `knowledge_base` | 300/min | 120/min |
| `/admin/*` | `write` | 60/min | — |

The unauthenticated limit is per IP. In practice these endpoints rarely reach the application at all, because the `public` cache directives in §9 allow intermediaries to serve most requests.

---

# 12. Audit Events

Per `../03_DATABASE/knowledge_base.md` §14 and `../03_DATABASE/security_checks.md` §19.

| Event | Trigger |
|-------|---------|
| `security_check.enabled` | Rule enabled |
| `security_check.disabled` | Rule disabled |
| `security_check.status_changed` | Rule status changed |
| `security_check.version_updated` | Rule version changed by deployment |
| `knowledge_base.created` | Draft created |
| `knowledge_base.updated` | Draft updated |
| `knowledge_base.published` | Version published |
| `knowledge_base.deprecated` | Version deprecated |
| `knowledge_base.archived` | Version archived |

Each event records the acting administrator, the identifier and version, the timestamp, and the supplied note or reason. Modified sections are recorded for article updates, per §14 of the entity document.

These events matter because a change here affects every customer simultaneously. Disabling a rule changes what the platform detects for everyone; publishing an article changes the advice everyone receives. That is a materially larger blast radius than any tenant-scoped action, and the audit trail needs to reflect it.

---

# 13. Future Extensions

Aligned with `../03_DATABASE/knowledge_base.md` §16 and `../03_DATABASE/security_checks.md` §21.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Rich markdown, images, diagrams | New `content_format` field; media references |
| Code highlighting metadata | New `language` field on examples |
| Rule groups | New `/security-checks/groups` |
| Custom rule sets | New `/rule-sets` collection |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Multiple languages | `Accept-Language` support; `language` query parameter |
| Full-text article search | New `/knowledge-base/search` endpoint |
| Article categories and tag browse | New `/knowledge-base/tags` |
| Marketplace and community rules | New `source` field on Security Checks |
| Rule dependencies | New `depends_on` array |

## Phase 4

| Addition | API Impact |
|----------|-----------|
| AI-assisted article drafting | New administrator draft-generation endpoint |
| Community contributions | New contribution workflow endpoints |
| Threat intelligence references | New `threat_intel` array |
| Dynamic rule updates | New rule set synchronization endpoints |

Multi-language support is the addition the versioning model most clearly anticipates. `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §13 requires that additional languages arrive without redesign, and because articles are already versioned and content-addressed, a language dimension attaches alongside the version rather than replacing it.

---

# 14. Testing Requirements

| Test | Assertion |
|------|-----------|
| Public access | Both collections are readable without credentials |
| Draft hidden | Non-administrators never receive `draft` or `review` articles |
| Draft rules hidden | Non-administrators never receive `draft` or `testing` rules |
| Deprecated visible | Deprecated rules and article versions remain retrievable |
| Version pinning | A specific version returns that version's content |
| Version immutability | `PATCH` on a published version returns `invalid_state_transition` |
| Version list ordering | Versions are returned newest first with change summaries |
| Current version flag | `is_current_version` is accurate on every version |
| Every rule has an article | No rule in the catalog lacks a `knowledge_base_id` |
| Every article has a rule | No article references a nonexistent rule |
| One-to-one mapping | Each rule maps to exactly one article |
| `rule_id` addressing | `/security-checks/HDR-001` resolves correctly |
| Prefix filtering | `rule_id[starts_with]=HDR` returns only header rules |
| OWASP filtering | `owasp_category=A05` returns every rule with that mapping |
| Severity ordering | `sort=severity` returns critical before high |
| Cache directives | Public directives are present; no `private` response is cacheable publicly |
| Conditional requests | A matching `If-None-Match` returns `304` |
| Reviewer distinctness | Publishing with `reviewed_by` equal to the publisher returns `validation_failed` |
| No rule creation | `POST /admin/security-checks` returns `405` |
| No rule deletion | `DELETE /admin/security-checks/{rule_id}` returns `405` |
| Disable does not alter history | Historical findings still reference the disabled rule |
| Reference sources | Every reference carries a permitted `source` |
| `internal_notes` hidden | No response contains rule internal notes |
| Catalog matches SCANNER_CATALOG | Every rule in `../02_SCANNER/SCANNER_CATALOG.md` §7 appears with matching severity |

The last test is the important one. `../02_SCANNER/SCANNER_CATALOG.md` is the authoritative inventory, and if the API catalog drifts from it, one of the two is lying about what the platform detects. Asserting agreement in CI keeps the documentation and the running system in step, which is the whole point of Documentation-First Development under `ADR-018`.

---

# 15. Summary

The Knowledge Base API exposes the two platform-global resources that define what InspectWP detects and what it knows: the Security Check catalog and the versioned Knowledge Base.

They are separate collections because they answer different questions — one is capability documentation, the other is security guidance — and merging them would blur exactly the separation `ADR-008` exists to protect. Both are public, because a rule catalog is published capability documentation and security guidance belongs to the industry rather than to one tenant. Neither has an ownership dimension, which is what makes public access safe and what makes them the only resources in the API with `public` cache directives.

Versions are first-class addressable resources rather than history metadata. A published version is immutable and cached as such; revisions create new versions and deprecate old ones without ever rewriting them. That is the mechanism behind every historical guarantee in the platform: a finding from July 2026 resolves the guidance the user actually read, and a report regenerated years later reproduces it exactly.

Administrator capability is deliberately narrow. Rules can be enabled, disabled, and re-staged but never created or deleted through the API, because `manifest.yaml` is the source of truth and a rule without a detector would be a catalog entry that detects nothing. Publishing an article requires a reviewer distinct from the publisher, because a change here reaches every customer at once — a materially larger blast radius than any tenant-scoped action, and one that warrants a second reader.

---

# 16. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `findings.md`
- `scans.md`
- `reports.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/TRACEABILITY_MATRIX.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/security_checks.md`
- `../03_DATABASE/relationships.md`
- `../06_AI/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Knowledge Base & Security Checks API specification |
