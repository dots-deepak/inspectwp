# InspectWP - Websites API

**Project:** InspectWP  
**Document:** Websites Resource  
**Database Table:** `websites`  
**Entity Document:** `../03_DATABASE/websites.md`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTTP interface to the Website entity — the primary security asset in InspectWP.

`../03_DATABASE/websites.md` §1 establishes that every security scan, finding, report, and security score originates from a website. The Websites API is therefore the point at which a user brings an asset under management, proves they are entitled to scan it, and reads its current security posture.

Two responsibilities in this document carry more weight than anything else in the API:

**URL normalization**, because a website's identity must be stable. If `https://example.com`, `https://example.com/`, and `https://www.example.com` are three different records, scan history fragments and the same site is scanned three times.

**Ownership verification and URL validation**, because InspectWP makes outbound requests to whatever a client registers. Getting this wrong turns a passive security scanner into a server-side request forgery proxy and an unwitting load generator — the two failure modes that would most directly violate the ethical commitments in `../00_OVERVIEW/00_PROJECT_VISION.md` §13.

---

# 2. Scope

## In Scope

- The Website resource representation
- Website registration, retrieval, update, archival, restoration, deletion
- URL normalization and validation rules
- Ownership verification: methods, token issuance, verification checks
- The website security overview endpoint
- Nested scans, findings, and reports collections

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Project containment and grouping | `projects.md` |
| Scan execution and scan history semantics | `scans.md` |
| Finding retrieval and lifecycle | `findings.md` |
| Report generation | `reports.md` |
| Website count limits per plan | `RATE_LIMITING.md` §7 |
| Per-domain scan concurrency | `RATE_LIMITING.md` §8.3 |
| Entity semantics, index strategy, audit events | `../03_DATABASE/websites.md` |
| Technology detection logic | `../02_SCANNER/SCANNER_MODULES.md` §10, §11 |

---

# 3. Resource Representation

## 3.1 Fields

| Field | Type | Nullable | Mutable | Description |
|-------|------|:--------:|:-------:|-------------|
| `website_id` | uuid | No | No | Primary identifier |
| `project_id` | uuid | No | Yes | Owning project |
| `website_name` | string | No | Yes | Display name |
| `primary_url` | string | No | No | Normalized canonical URL |
| `display_url` | string | No | No | URL as the user entered it |
| `normalized_domain` | string | No | No | Registrable domain plus subdomain, lowercase |
| `slug` | string | No | No | URL-safe identifier, unique within the project |
| `status` | enum | No | Transitions only | `pending_verification`, `verified`, `active`, `archived` |
| `verification_status` | enum | No | No | `unverified`, `pending`, `verified`, `failed` |
| `verification_method` | enum | Yes | No | `html_meta_tag`, `verification_file` |
| `verification_date` | timestamp | Yes | No | When verification succeeded |
| `platform` | enum | Yes | No | Detected platform, `wordpress` or `other` |
| `cms_version_detected` | boolean | No | No | Whether a CMS version was exposed |
| `hosting_provider` | string | Yes | No | Detected hosting provider |
| `ip_address` | string | Yes | No | Most recently observed address |
| `country_code` | string | Yes | No | Detected ISO 3166-1 alpha-2 country |
| `auto_scan_enabled` | boolean | No | Yes | Reserved for Phase 2 scheduling |
| `default_scan_type` | enum | No | Yes | `full_scan` or `verification_scan` |
| `latest_security_score` | integer | Yes | No | Score from the latest completed scan |
| `latest_grade` | enum | Yes | No | Letter grade from the latest completed scan |
| `latest_scan_id` | uuid | Yes | No | Latest completed scan |
| `latest_scan_at` | timestamp | Yes | No | Completion time of the latest scan |
| `open_finding_count` | integer | No | No | Open findings on the latest scan |
| `critical_count` | integer | No | No | Open critical findings |
| `high_count` | integer | No | No | Open high findings |
| `medium_count` | integer | No | No | Open medium findings |
| `low_count` | integer | No | No | Open low findings |
| `info_count` | integer | No | No | Open informational findings |
| `total_scan_count` | integer | No | No | Lifetime scan count |
| `created_at` | timestamp | No | No | Registration time |
| `updated_at` | timestamp | No | No | Last modification |
| `archived_at` | timestamp | Yes | No | When archived |

## 3.2 Example

```json
{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "website_name": "Client A - Marketing Site",
  "primary_url": "https://example.com",
  "display_url": "https://example.com/",
  "normalized_domain": "example.com",
  "slug": "example-com",
  "status": "active",
  "verification_status": "verified",
  "verification_method": "html_meta_tag",
  "verification_date": "2026-07-14T09:31:20Z",
  "platform": "wordpress",
  "cms_version_detected": true,
  "hosting_provider": "Kinsta",
  "ip_address": "203.0.113.10",
  "country_code": "DE",
  "auto_scan_enabled": false,
  "default_scan_type": "full_scan",
  "latest_security_score": 82,
  "latest_grade": "B",
  "latest_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "latest_scan_at": "2026-07-31T11:42:38Z",
  "open_finding_count": 14,
  "critical_count": 1,
  "high_count": 3,
  "medium_count": 6,
  "low_count": 4,
  "info_count": 0,
  "total_scan_count": 26,
  "created_at": "2026-07-14T09:28:02Z",
  "updated_at": "2026-07-31T11:42:38Z",
  "archived_at": null
}
```

## 3.3 Why Security Counts Are on the Resource

Unlike Projects, where `projects.md` §3.3 keeps aggregates behind dedicated endpoints, the Website resource carries its score and severity breakdown inline.

The difference is that these are not computed aggregates. `../03_DATABASE/websites.md` §4 lists them as attributes of the entity, and §18 requires them to be cached or maintained by background workers rather than recalculated on every dashboard request. They are denormalized columns updated once per scan completion, so returning them costs nothing beyond the row read.

This is also what makes the whole dashboard architecture work. A website card needs a name, a domain, a score, a last-scan time, and a critical count (`../03_DATABASE/websites.md` §14). Serving that from one indexed row read is why the 500 ms dashboard budget is achievable.

## 3.4 Expansions

| `expand` Value | Inlines |
|----------------|---------|
| `project` | The owning Project resource |
| `latest_scan` | The latest completed Scan Session |
| `overview` | The overview object from §11 |

```http
GET /api/v1/websites/{website_id}?expand=project,latest_scan
```

---

# 4. Endpoint Summary

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/websites` | List websites |
| `POST` | `/websites` | Register a website |
| `GET` | `/websites/{website_id}` | Retrieve one website |
| `PATCH` | `/websites/{website_id}` | Partially update |
| `PUT` | `/websites/{website_id}` | Fully replace |
| `DELETE` | `/websites/{website_id}` | Soft-delete |
| `POST` | `/websites/{website_id}/archive` | Archive |
| `POST` | `/websites/{website_id}/restore` | Restore |
| `GET` | `/websites/{website_id}/verification` | Read verification instructions and state |
| `POST` | `/websites/{website_id}/verification` | Choose a method and issue a token |
| `POST` | `/websites/{website_id}/verification/check` | Attempt verification |
| `GET` | `/websites/{website_id}/overview` | Security overview |
| `GET` | `/websites/{website_id}/scans` | Scan history |
| `GET` | `/websites/{website_id}/findings` | Findings across scans |
| `GET` | `/websites/{website_id}/reports` | Reports for this website |

`../03_DATABASE/websites.md` §13 lists `POST /websites/{id}/scan` and `POST /websites/{id}/verify-scan` as additional endpoints. Those operations are served by `POST /api/v1/scans` with a `website_id` and a `scan_type`, for the reasons given in §14.

---

# 5. Register a Website

## 5.1 Request

```http
POST /api/v1/websites
Authorization: Bearer <access_token>
Content-Type: application/json
Idempotency-Key: 4c9a1e77-2b3d-4f5a-8c6b-7d8e9f0a1b2c

{
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "website_name": "Client A - Marketing Site",
  "primary_url": "https://example.com/",
  "default_scan_type": "full_scan"
}
```

| Field | Type | Required | Validation |
|-------|------|:--------:|-----------|
| `project_id` | uuid | Yes | Must be an owned, non-archived project |
| `website_name` | string | Yes | 1–255 characters, HTML rejected |
| `primary_url` | string | Yes | See §6 |
| `default_scan_type` | enum | No | Defaults to `full_scan` |
| `auto_scan_enabled` | boolean | No | Defaults to `false` |

## 5.2 Response

```http
201 Created
Location: /api/v1/websites/3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
  "website_name": "Client A - Marketing Site",
  "primary_url": "https://example.com",
  "display_url": "https://example.com/",
  "normalized_domain": "example.com",
  "slug": "example-com",
  "status": "pending_verification",
  "verification_status": "unverified",
  "verification_method": null,
  "verification_date": null,
  "platform": null,
  "cms_version_detected": false,
  "hosting_provider": null,
  "ip_address": null,
  "country_code": null,
  "auto_scan_enabled": false,
  "default_scan_type": "full_scan",
  "latest_security_score": null,
  "latest_grade": null,
  "latest_scan_id": null,
  "latest_scan_at": null,
  "open_finding_count": 0,
  "critical_count": 0,
  "high_count": 0,
  "medium_count": 0,
  "low_count": 0,
  "info_count": 0,
  "total_scan_count": 0,
  "created_at": "2026-07-14T09:28:02Z",
  "updated_at": "2026-07-14T09:28:02Z",
  "archived_at": null
}
```

A newly registered website is `pending_verification` and cannot be scanned. `platform`, `hosting_provider`, `ip_address`, and `country_code` are `null` because they are detection outputs, populated by the first completed scan — registration performs no outbound request beyond DNS validation.

## 5.3 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `email_not_verified` | Website creation requires a verified email address |
| 403 | `website_limit_reached` | Plan website limit reached |
| 404 | `resource_not_found` | Unknown project, or not owned by the caller |
| 409 | `project_archived` | The target project is archived |
| 409 | `website_url_taken` | This user already monitors this domain |
| 422 | `validation_failed` | Field validation failure, including `blocked_url_target` |

## 5.4 Duplicate Detection

Uniqueness is enforced on `(project_id, normalized_domain)`, matching the composite index in `../03_DATABASE/websites.md` §12, with an additional check across the user's other projects to prevent accidental duplication.

```json
409 Conflict

{
  "error": {
    "code": "website_url_taken",
    "message": "You already monitor example.com in the project 'Client A'.",
    "category": "business",
    "details": {
      "normalized_domain": "example.com",
      "existing_website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "existing_project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
      "existing_project_name": "Client A"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-14T09:28:02Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/website_url_taken"
  }
}
```

Per `../03_DATABASE/websites.md` §5, different users may monitor the same public website, so uniqueness is scoped per user. Two agencies auditing the same client site is a legitimate and expected scenario.

Naming the existing project is what makes the error actionable: the user's next move is almost always to open the existing record rather than to create a new one.

---

# 6. URL Normalization and Validation

## 6.1 Normalization Pipeline

```
User input           "  HTTPS://WWW.Example.COM:443/index.php?utm_source=x#top  "
        │
        ▼
Trim whitespace
        │
        ▼
Lowercase scheme and host
                     "https://www.example.com:443/index.php?utm_source=x#top"
        │
        ▼
Punycode IDN host    xn-- form for internationalized domains
        │
        ▼
Drop default port    443 for https, 80 for http
        │
        ▼
Drop fragment        fragments are client-side only
        │
        ▼
Drop query string    not part of a site's identity
        │
        ▼
Drop default document index.php, index.html, default.aspx
        │
        ▼
Strip trailing slash on the root path
        │
        ▼
primary_url          "https://www.example.com"
normalized_domain    "www.example.com"
display_url          original input, trimmed
```

## 6.2 Normalization Decisions

**`www` is preserved.** `example.com` and `www.example.com` remain distinct records. They can legitimately serve different content, present different certificates, and carry different security headers — collapsing them would produce findings attributed to a host that was never scanned. Instead, the first scan follows the redirect chain and records the canonical host in the Scan Artifact, and the redirect analysis appears as a finding when configuration is inconsistent (`../02_SCANNER/SCANNER_MODULES.md` §18).

**The query string is dropped.** A query string identifies a page, not a site. Retaining tracking parameters would create separate website records for the same asset.

**Scheme is preserved, not forced to HTTPS.** A site registered as `http://` is stored as `http://`, because `SSL-001 HTTPS Not Enabled` is a Critical finding in `../02_SCANNER/SCANNER_CATALOG.md` §7. Silently upgrading the scheme at registration would suppress the single most important finding the scanner produces.

**`display_url` is retained.** Users recognize what they typed. Showing a normalized form they never entered causes them to doubt they registered the right site.

## 6.3 Validation Rules

Per `../03_DATABASE/websites.md` §6 and §10, and `API_GUIDELINES.md` §15.1.

### Accepted

```
https://example.com
https://www.example.com
http://example.com
https://blog.example.com
https://example.co.uk
https://münchen.example         → punycode xn--mnchen-3ya.example
https://example.com/subsite     → path-scoped sites are permitted
```

### Rejected

| Input Class | Examples | Field Code |
|-------------|----------|------------|
| Unsupported scheme | `ftp://`, `file://`, `data:`, `javascript:`, `gopher://` | `invalid_url_scheme` |
| Loopback | `localhost`, `127.0.0.1`, `[::1]`, `*.localhost` | `blocked_url_target` |
| Private IPv4 | `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` | `blocked_url_target` |
| Link-local | `169.254.0.0/16`, `fe80::/10` | `blocked_url_target` |
| Unique local IPv6 | `fc00::/7` | `blocked_url_target` |
| Cloud metadata | `169.254.169.254`, `metadata.google.internal` | `blocked_url_target` |
| Non-standard port | `:8080`, `:3000` | `invalid_url` |
| Embedded credentials | `https://user:pass@example.com` | `invalid_url` |
| Bare IP address | `https://203.0.113.10` | `invalid_url` |
| Reserved TLD | `.local`, `.internal`, `.test`, `.invalid`, `.example` | `blocked_url_target` |
| Malformed | missing host, invalid characters | `invalid_url` |
| Over-length | above 2048 characters | `too_long` |

## 6.4 DNS Resolution Check

Validation is not purely syntactic. Registration resolves the hostname and rejects it if any resolved address falls in disallowed space:

```
Hostname
    │
    ▼
Resolve A and AAAA records
    │
    ├── no records ────────────►  422 validation_failed · dns_resolution_failed
    │
    ▼
Any address in blocked space?
    │
    ├── yes ──────────────────►  422 validation_failed · blocked_url_target
    │
    ▼
Accept
```

Syntactic validation alone is insufficient. A hostname such as `internal.attacker.example` can resolve to `10.0.0.5`, passing every string check while pointing at private infrastructure. This is the standard DNS-rebinding path into SSRF, and blocking it requires resolving the name.

## 6.5 Re-Validation at Scan Time

The check is repeated by the worker immediately before each scan, because DNS can change after registration. A hostname that resolved publicly in July may resolve to `192.168.1.1` in August.

A scan whose target resolves into blocked space at execution time fails with the scanner code `target_now_private` (`ERROR_HANDLING.md` §8.7) and is marked non-retryable.

This is defence in depth: registration-time validation stops the obvious case, and scan-time validation stops the case that changes underneath it. Neither alone is sufficient, which is why both exist. The full threat model belongs to `../08_SECURITY/`.

## 6.6 Validation Error Example

```json
422 Unprocessable Entity

{
  "error": {
    "code": "validation_failed",
    "message": "The request contains 1 invalid field.",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "primary_url",
          "code": "blocked_url_target",
          "message": "This host resolves to a private network address and cannot be scanned. InspectWP only scans publicly accessible websites.",
          "value": "https://internal.example.test"
        }
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-14T09:28:02Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/blocked_url_target"
  }
}
```

The message explains the constraint rather than merely refusing, because a user registering a staging site on a private network needs to understand that no configuration will make it scannable — passive URL-based scanning requires public reachability.

---

# 7. Slug Generation

`slug` derives from `normalized_domain` and is unique within the project.

```
normalized_domain    "blog.example.co.uk"
        │
        ▼
Replace dots with hyphens
        │
        ▼
slug                 "blog-example-co-uk"
```

On collision within the project, a numeric suffix is appended. Slugs are immutable, for the same reasons given in `projects.md` §7.3: they appear in frontend URLs that users bookmark and share.

Reserved slugs: `new`, `verify`, `verification`, `scan`, `scans`, `findings`, `reports`, `overview`, `archive`, `restore`, `settings`.

---

# 8. Ownership Verification

## 8.1 Why Verification Exists

`../03_DATABASE/websites.md` §5 states that only verified websites may be scanned in production.

Verification is not a licensing formality. Without it, InspectWP would scan any URL on request, which means:

- Anyone could direct scan traffic at a website they have no relationship with
- The platform could be used to fingerprint third-party infrastructure at scale
- `../00_OVERVIEW/00_PROJECT_VISION.md` §13's commitment to operating within ethical and legal boundaries would be unenforceable

Verification establishes that the requester controls the target. Combined with the per-domain concurrency limit in `RATE_LIMITING.md` §8.3, it is what keeps a passive scanner from being a directed traffic tool.

## 8.2 Supported Methods

Per `../03_DATABASE/websites.md` §7:

| Method | Value | Phase | Mechanism |
|--------|-------|:-----:|-----------|
| HTML meta tag | `html_meta_tag` | 1 | A `<meta>` tag in the homepage `<head>` |
| Verification file | `verification_file` | 1 | A file at a well-known path |
| DNS TXT record | `dns_txt` | 2 | A TXT record on the domain |
| WordPress plugin | `wordpress_plugin` | 2 | Authenticated plugin handshake |
| Authenticated API | `authenticated_api` | 2 | Signed request from the site |

Requesting a Phase 2 method returns `422 verification_method_unsupported`, naming the methods currently available.

## 8.3 Read Verification State

```http
GET /api/v1/websites/{website_id}/verification
Authorization: Bearer <access_token>
```

```json
200 OK

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "verification_status": "pending",
  "verification_method": "html_meta_tag",
  "verification_token": "inspectwp-verify-7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e",
  "issued_at": "2026-07-14T09:29:10Z",
  "expires_at": "2026-07-21T09:29:10Z",
  "last_check_at": null,
  "last_check_result": null,
  "attempts": 0,
  "max_attempts": 20,
  "available_methods": ["html_meta_tag", "verification_file"],
  "instructions": {
    "method": "html_meta_tag",
    "summary": "Add the following tag inside the <head> of your homepage.",
    "snippet": "<meta name=\"inspectwp-site-verification\" content=\"7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e\" />",
    "check_url": "https://example.com",
    "notes": [
      "The tag must appear in the HTML source of the homepage.",
      "Caching plugins and CDNs may delay visibility. Purge your cache before checking.",
      "The tag may be removed once verification succeeds."
    ]
  }
}
```

Returning instructions from the API rather than hardcoding them in the frontend means the WordPress plugin, the CLI, and the web application all present identical guidance, and a change to the verification mechanism does not require a frontend release.

## 8.4 Choose a Method

```http
POST /api/v1/websites/{website_id}/verification
Authorization: Bearer <access_token>

{
  "verification_method": "verification_file"
}
```

```json
200 OK

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "verification_status": "pending",
  "verification_method": "verification_file",
  "verification_token": "inspectwp-verify-9c1e3f5a7b9d1f3a5c7e9b1d3f5a7c9e",
  "issued_at": "2026-07-14T09:31:02Z",
  "expires_at": "2026-07-21T09:31:02Z",
  "instructions": {
    "method": "verification_file",
    "summary": "Upload a file to your website root.",
    "file_path": "/.well-known/inspectwp-verification.txt",
    "file_content": "9c1e3f5a7b9d1f3a5c7e9b1d3f5a7c9e",
    "check_url": "https://example.com/.well-known/inspectwp-verification.txt",
    "notes": [
      "The file must return HTTP 200 with the exact content shown.",
      "Content-Type is not checked; a plain text file is recommended.",
      "The file may be removed once verification succeeds."
    ]
  }
}
```

Switching methods issues a new token and invalidates the previous one, so a token left in place from an abandoned attempt cannot be reused.

Tokens are valid seven days. `/.well-known/` is used because it is the standardized location for this class of file and is unlikely to collide with site content.

## 8.5 Perform a Check

```http
POST /api/v1/websites/{website_id}/verification/check
Authorization: Bearer <access_token>
```

### Success

```json
200 OK

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "verification_status": "verified",
  "verification_method": "html_meta_tag",
  "verification_date": "2026-07-14T09:31:20Z",
  "status": "verified",
  "checked_at": "2026-07-14T09:31:20Z",
  "attempts": 2
}
```

The website transitions `pending_verification → verified`, matching the lifecycle in `../03_DATABASE/websites.md` §8, and becomes scannable.

### Failure

```json
422 Unprocessable Entity

{
  "error": {
    "code": "verification_failed",
    "message": "The verification tag was not found on https://example.com.",
    "category": "validation",
    "details": {
      "method": "html_meta_tag",
      "check_url": "https://example.com",
      "http_status": 200,
      "reason": "token_not_found",
      "attempts": 3,
      "max_attempts": 20,
      "hint": "If you use a caching plugin or CDN, purge the cache and try again."
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-14T09:33:44Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/verification_failed"
  }
}
```

### Failure Reasons

| `reason` | Meaning | Actionable Hint |
|----------|---------|-----------------|
| `token_not_found` | Page or file fetched, token absent | Purge cache, confirm placement |
| `file_not_found` | HTTP 404 at the check URL | Confirm path and file name |
| `token_mismatch` | Different token present | An old token is in place; use the current one |
| `unreachable` | Connection failed or timed out | Confirm the site is publicly reachable |
| `dns_resolution_failed` | Hostname did not resolve | Check DNS configuration |
| `tls_error` | TLS handshake failed | Certificate or protocol problem |
| `blocked_by_waf` | 403 or a challenge page | Allowlist the InspectWP verification agent |
| `redirect_loop` | Excessive redirects | Fix the redirect configuration |
| `unexpected_status` | Non-200 response | Shown with the observed status |

Every reason maps to something the user can act on. A verification failure that says only "failed" generates a support ticket; one that says "purge your cache" resolves itself.

## 8.6 Verification Constraints

| Constraint | Value | Reason |
|------------|-------|--------|
| Token lifetime | 7 days | Long enough for a developer handover, short enough to expire abandoned attempts |
| Maximum attempts | 20 per token | Prevents using the check endpoint as a request-generation tool |
| Minimum interval | 10 seconds | Rate limited independently of the `write` bucket |
| Request timeout | 10 seconds | Bounded worker time |
| Redirects followed | Up to 3, same registrable domain only | Prevents verification of a site that merely redirects to one you control |
| Response read limit | 512 KB | Only the `<head>` is needed |
| User agent | `InspectWP-Verification/1.0` | Identifiable and allowlistable |

The same-domain redirect restriction closes a real bypass. Without it, a user could register `victim.example`, point a redirect from a domain they control, and verify ownership of a site they do not own.

## 8.7 Verification Is Not Revoked by Token Removal

Once verified, removing the meta tag or file does not un-verify the website. Verification is a point-in-time proof of control, and users legitimately clean up verification artifacts after onboarding — the instructions explicitly permit it.

Re-verification may be required in Phase 2 for websites idle beyond a configured period, which is when domain ownership is most likely to have changed. That is a scheduling capability rather than an API change.

---

# 9. Retrieve, Update, Replace

## 9.1 List Websites

```http
GET /api/v1/websites?project_id=8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f&status=active&sort=latest_security_score&limit=25
Authorization: Bearer <access_token>
```

Per `FILTERING_AND_SORTING.md` §5.2 and §7.3:

| Capability | Values |
|------------|--------|
| Filterable | `project_id`, `status`, `verification_status`, `normalized_domain`, `platform`, `auto_scan_enabled`, `latest_security_score`, `latest_scan_date`, `created_at` |
| Sortable | `created_at`, `website_name`, `normalized_domain`, `latest_security_score`, `latest_scan_date` |
| Default sort | `-created_at` |
| Searchable via `q` | `website_name`, `normalized_domain`, `primary_url` |

Sorting ascending by `latest_security_score` produces a worst-first list, which is the most useful default for an agency triaging a portfolio.

## 9.2 Update

```http
PATCH /api/v1/websites/{website_id}
Authorization: Bearer <access_token>
If-Match: "W/\"a1b2c3d4\""

{
  "website_name": "Client A - Main Site",
  "default_scan_type": "full_scan"
}
```

| Field | Mutable | Notes |
|-------|:-------:|-------|
| `website_name` | Yes | 1–255 characters, HTML rejected |
| `project_id` | Yes | Move between owned projects; see §9.3 |
| `default_scan_type` | Yes | `full_scan` or `verification_scan` |
| `auto_scan_enabled` | Yes | Stored in Phase 1, effective in Phase 2 |
| `primary_url` | **No** | See §9.4 |
| `slug` | No | Immutable |
| Detection and score fields | No | Maintained by the scanner |

## 9.3 Moving Between Projects

A website may be moved to another project owned by the same user:

```json
{
  "project_id": "9a25f56a-fb2b-4c3d-8e4f-8b7c6d5e4f3a"
}
```

Rules:

- The target project must be owned by the caller and not archived
- Scan history, findings, and reports move with the website — they belong to the website, not the project
- The slug is re-checked for uniqueness in the target project and suffixed on collision
- A move is recorded as `website.moved` in the audit log

`../03_DATABASE/websites.md` §9 states that a website cannot be reassigned directly between users. Moving between projects of the same user does not cross an ownership boundary, so it is permitted; the target project's ownership is validated on write.

## 9.4 Why `primary_url` Is Immutable

Changing a website's URL would invalidate every scan and finding attached to it. `ADR-010` makes those records immutable, and they carry an implicit assertion about which host was examined. A record whose URL changed would attribute July's findings for `old.example.com` to `new.example.com`, which is a correctness failure rather than an inconvenience.

Attempting to set `primary_url` returns:

```json
422 Unprocessable Entity

{
  "error": {
    "code": "validation_failed",
    "message": "The request contains 1 invalid field.",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "primary_url",
          "code": "immutable_field",
          "message": "A website URL cannot be changed. Register the new URL as a separate website to keep scan history accurate."
        }
      ]
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:58:12Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/validation_failed"
  }
}
```

The message states the remedy, so a user migrating domains knows to register the new one and archive the old.

## 9.5 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 403 | `resource_archived` | Website is archived |
| 404 | `resource_not_found` | Unknown website or target project |
| 409 | `project_archived` | Target project is archived |
| 412 | `precondition_failed` | `If-Match` did not match |
| 422 | `validation_failed` | Field validation failure |

---

# 10. Archive, Restore, Delete

The lifecycle mirrors `projects.md` §12 and follows `../03_DATABASE/websites.md` §11.

```
   Pending Verification
            │
            ▼
        Verified
            │
            ▼
         Active  ◄──── POST /restore ────┐
            │                            │
            │  POST /archive             │
            ▼                            │
        Archived  ───────────────────────┘
            │
            │  DELETE
            ▼
       Soft Deleted
```

## 10.1 Archive

```http
POST /api/v1/websites/{website_id}/archive
Authorization: Bearer <access_token>
```

Archiving:

- Sets `status` to `archived` and stamps `archived_at`
- Cancels queued scans; running scans complete
- Blocks new scans with `409 website_archived`
- Preserves every Scan Session, Finding Instance, and Report
- Excludes the website from plan limit counts
- Keeps scan history readable

`../03_DATABASE/websites.md` §8 requires archived websites to retain all historical security information, and §5 requires historical scans to remain available even when a website is archived. Archival hides an asset from active management without touching its history.

## 10.2 Restore

```http
POST /api/v1/websites/{website_id}/restore
Authorization: Bearer <access_token>
```

Restores `status` to `active`, or to `pending_verification` if verification expired while archived. Restoration re-counts the website against plan limits and fails with `403 website_limit_reached` if the user is at their limit.

Restoring a website whose project is archived returns `409 project_archived`. The project must be restored first, since a website cannot be active inside an inactive container.

## 10.3 Delete

```http
DELETE /api/v1/websites/{website_id}
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "confirmation": "example.com"
}
```

`confirmation` must equal `normalized_domain`.

```http
204 No Content
```

Soft delete only, per `../03_DATABASE/DATABASE_SCHEMA.md` §12. Scan Sessions, Finding Instances, and Reports are preserved; the website returns `404` on every subsequent request.

`../03_DATABASE/relationships.md` §15 states plainly that deleting a website should never remove scan sessions, findings, or reports — the website becomes archived. This endpoint implements exactly that.

## 10.4 Errors

| Status | Code | Condition |
|--------|------|-----------|
| 404 | `resource_not_found` | Unknown website or not owned |
| 409 | `invalid_state_transition` | Already in the target state |
| 409 | `project_archived` | Restoring into an archived project |
| 403 | `website_limit_reached` | Restoration would exceed the plan limit |
| 422 | `validation_failed` | `confirmation` does not match the domain |

---

# 11. Security Overview

## 11.1 Purpose

The overview is the single-request payload behind a website detail page. It expands the inline counts on the resource with trend, category breakdown, top findings, and infrastructure detail.

## 11.2 Request

```http
GET /api/v1/websites/{website_id}/overview
Authorization: Bearer <access_token>
```

## 11.3 Response

```json
200 OK
Cache-Control: private, max-age=60

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "website_name": "Client A - Marketing Site",
  "primary_url": "https://example.com",
  "normalized_domain": "example.com",
  "status": "active",
  "verification_status": "verified",

  "current": {
    "security_score": 82,
    "grade": "B",
    "risk_level": "medium",
    "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "scan_number": 26,
    "scanned_at": "2026-07-31T11:42:38Z",
    "scanner_version": "1.0.0",
    "rule_set_version": "2026.07.1"
  },

  "findings": {
    "open_total": 14,
    "critical": 1,
    "high": 3,
    "medium": 6,
    "low": 4,
    "info": 0,
    "resolved_total": 31,
    "false_positive_total": 2
  },

  "category_breakdown": [
    { "category": "http_security_headers",  "open_findings": 5, "worst_severity": "high" },
    { "category": "cookies",                "open_findings": 3, "worst_severity": "medium" },
    { "category": "wordpress",              "open_findings": 3, "worst_severity": "medium" },
    { "category": "files_and_directories",  "open_findings": 1, "worst_severity": "critical" },
    { "category": "information_disclosure", "open_findings": 2, "worst_severity": "low" }
  ],

  "top_findings": [
    {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "rule_id": "FIL-006",
      "knowledge_base_id": "KB-FIL-006",
      "title": "Environment File Exposure",
      "severity": "critical",
      "confidence": "high",
      "cvss_score": 9.1,
      "status": "detected"
    },
    {
      "finding_id": "d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f",
      "rule_id": "HDR-002",
      "knowledge_base_id": "KB-HDR-002",
      "title": "Missing Content-Security-Policy Header",
      "severity": "high",
      "confidence": "high",
      "cvss_score": 6.1,
      "status": "acknowledged"
    }
  ],

  "infrastructure": {
    "platform": "wordpress",
    "cms_version_detected": true,
    "hosting_provider": "Kinsta",
    "cdn_detected": "Cloudflare",
    "waf_detected": true,
    "server_software": "nginx",
    "ip_address": "203.0.113.10",
    "country_code": "DE",
    "https_enabled": true,
    "tls_version": "TLS 1.3",
    "certificate_expires_at": "2026-10-12T00:00:00Z"
  },

  "trend": {
    "previous_score": 79,
    "score_change": 3,
    "direction": "improving",
    "scans_last_30_days": 4,
    "new_findings_last_scan": 1,
    "resolved_findings_last_scan": 3
  },

  "activity": {
    "total_scan_count": 26,
    "first_scan_at": "2026-07-14T09:35:11Z",
    "last_scan_at": "2026-07-31T11:42:38Z",
    "running_scan_id": null,
    "next_scheduled_scan_at": null
  },

  "computed_at": "2026-07-31T12:00:00Z"
}
```

## 11.4 Design Notes

**All values derive from the latest *completed* scan.** A running scan does not affect the overview, so the page does not flicker between partial states while a scan is in progress. The in-flight scan is reported as `activity.running_scan_id`.

**`top_findings` returns at most 5,** ordered by the default findings sort of severity then recency. It is a summary for a detail page, not a substitute for `GET /websites/{id}/findings`.

**`infrastructure` is detection output, not configuration.** Every value comes from passive analysis performed by the scanner modules in `../02_SCANNER/SCANNER_MODULES.md` §10 and §11. Fields are `null` when detection was inconclusive rather than guessed — `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that findings never be exaggerated, and an invented hosting provider is a small version of the same failure.

**`certificate_expires_at` is included** because SSL expiry monitoring is a Phase 3 capability and the value is already collected by the SSL/TLS scanner. Surfacing it now costs nothing and gives the interface something genuinely useful to show.

**A never-scanned website returns nulls, not zeros:**

```json
{
  "website_id": "4a8d3b02-6c7e-4f9a-b2c3-d4e5f6a7b8c9",
  "current": {
    "security_score": null,
    "grade": null,
    "risk_level": null,
    "scan_id": null,
    "scanned_at": null
  },
  "findings": {
    "open_total": 0, "critical": 0, "high": 0,
    "medium": 0, "low": 0, "info": 0,
    "resolved_total": 0, "false_positive_total": 0
  },
  "category_breakdown": [],
  "top_findings": [],
  "infrastructure": { "platform": null, "https_enabled": null },
  "trend": { "previous_score": null, "score_change": null, "direction": "unknown" },
  "activity": { "total_scan_count": 0, "first_scan_at": null, "last_scan_at": null },
  "computed_at": "2026-07-31T12:00:00Z"
}
```

A score of `0` means "scanned and catastrophic". A score of `null` means "not yet scanned". Conflating them would show a newly onboarded site as the least secure asset in the portfolio.

---

# 12. Nested Collections

## 12.1 Scan History

```http
GET /api/v1/websites/{website_id}/scans?scan_status=completed&sort=-started_at&limit=25
```

Returns the paginated Scan Session collection scoped to this website, using the representation and filters in `scans.md`. Equivalent to `GET /scans?website_id={website_id}`.

## 12.2 Findings

```http
GET /api/v1/websites/{website_id}/findings?is_open=true&severity[gte]=high&limit=50
```

Returns findings across all of this website's scans, using the representation and filters in `findings.md`.

By default this returns findings from the **latest completed scan only**, because that is what "the current state of this website" means. Findings from the full history require `include_history=true`:

```http
GET /api/v1/websites/{website_id}/findings?include_history=true
```

The default matters. A website scanned 26 times has produced hundreds of Finding Instances, most of which are historical records of issues already resolved. Defaulting to the full history would make the findings page show long-fixed problems as though they were current — the single most misleading thing this API could do.

## 12.3 Reports

```http
GET /api/v1/websites/{website_id}/reports?report_type=technical&sort=-generated_at
```

Returns reports across this website's scans, using the representation in `reports.md`.

---

# 13. Authorization and Rate Limits

## 13.1 Authorization

| Endpoint | Guest | Free User | Premium User | Administrator |
|----------|:-----:|:---------:|:------------:|:-------------:|
| `GET /websites` | — | own | own | own |
| `POST /websites` | — | ✔ verified email, limit | ✔ limit | ✔ |
| `GET /websites/{id}` | — | own | own | own |
| `PATCH` / `PUT` | — | own | own | own |
| `DELETE` | — | own | own | own |
| `POST /archive` / `/restore` | — | own | own | own |
| `GET` / `POST /verification` | — | own | own | own |
| `POST /verification/check` | — | own | own | own |
| `GET /overview` | — | own | own | own |
| `GET /scans` / `/findings` / `/reports` | — | own | own | own |

Ownership resolves as `websites → projects.user_id = current_user`, per `AUTHENTICATION.md` §13.1. Ownership is inherited from the project, as `../03_DATABASE/websites.md` §9 requires.

Website creation requires a verified email address, per `AUTHENTICATION.md` §10.3. This is where verification gating begins, because creating a website is the first step toward making outbound requests to a third party.

## 13.2 Rate Limits

| Endpoint | Bucket | Limit |
|----------|--------|-------|
| `GET /websites` | `read` | 300/min |
| `POST /websites` | `write` | 60/min |
| `GET /websites/{id}` | `read` | 300/min |
| `PATCH` / `PUT` / `DELETE` | `write` | 60/min |
| `POST /archive` / `/restore` | `write` | 60/min |
| `GET` / `POST /verification` | `write` | 60/min |
| `POST /verification/check` | dedicated | 6/min, 20 per token |
| `GET /overview` | `read` | 300/min |

`POST /verification/check` has its own limit because it makes an outbound HTTP request to a customer-supplied URL. Without a dedicated limit it would be a general-purpose request-generation endpoint — the same concern that governs scan creation, at a smaller scale.

---

# 14. Relationship to Scan Creation

`../03_DATABASE/websites.md` §13 lists `POST /websites/{id}/scan` and `POST /websites/{id}/verify-scan`. Those operations are served by:

```
POST /api/v1/scans
{ "website_id": "...", "scan_type": "full_scan" }

POST /api/v1/scans
{ "website_id": "...", "scan_type": "verification_scan", "source_scan_id": "..." }
```

Three reasons for consolidating on the Scan resource:

**A scan is a resource, not a website action.** It has its own identifier, lifecycle, status, and immutable record. Creating it under `/scans` follows the resource orientation in `API_GUIDELINES.md` §6.1, and returns a `Location` header pointing at the resource the client will poll.

**One creation path means one set of rules.** Quota, concurrency, per-domain limits, verification gating, and idempotency are enforced in exactly one place. Two entry points would eventually enforce them differently.

**Verification scans need a source scan.** `ADR-012` and `../02_SCANNER/RULE_ENGINE.md` §18 require a verification scan to reference the findings being re-checked. That parameter belongs in a request body, not in a path.

Both forms remain readable: `GET /websites/{website_id}/scans` and `GET /scans?website_id=...` are equivalent, so the nested reading path in the entity document is fully preserved. Only the creation verb is consolidated.

---

# 15. Audit Events

Per `../03_DATABASE/websites.md` §15, each event records user ID, project ID, website ID, timestamp, action, and metadata.

| Event | Trigger |
|-------|---------|
| `website.created` | `POST /websites` |
| `website.updated` | `PATCH` or `PUT` |
| `website.moved` | `project_id` changed |
| `website.verification_requested` | A method was chosen and a token issued |
| `website.verification_attempted` | A check ran, successful or not |
| `website.verified` | Verification succeeded |
| `website.archived` | `POST /archive` |
| `website.restored` | `POST /restore` |
| `website.deleted` | `DELETE` |

`website.verification_attempted` records the outcome reason and the observed HTTP status. This is the audit trail that distinguishes a user struggling with a caching plugin from someone repeatedly probing a domain they do not control.

Scan lifecycle events belong to `scans.md` §17.

---

# 16. Future Extensions

Aligned with `../03_DATABASE/websites.md` §16.

## Phase 2

| Addition | API Impact |
|----------|-----------|
| Scheduled scans | New `/websites/{id}/schedules`; `auto_scan_enabled` becomes effective |
| DNS TXT verification | New `dns_txt` member in `verification_method` |
| WordPress plugin verification | New `wordpress_plugin` member; plugin handshake endpoints |
| Website tags and labels | New `tags` array |
| Team access | Ownership resolution gains a membership stage; no path changes |

## Phase 3

| Addition | API Impact |
|----------|-----------|
| Production and staging relationships | New `environment` field and `related_website_ids` |
| Website groups | New `group_id` field |
| SSL expiry monitoring | New alert configuration; `certificate_expires_at` already present |
| DNS monitoring | New monitoring sub-resource |

## Phase 4

| Addition | API Impact |
|----------|-----------|
| Authenticated scanning | New `credentials` sub-resource, encrypted at rest |
| Plugin and theme inventory | New `/websites/{id}/inventory` |
| Configuration synchronization | New agent endpoints |

Every addition is additive. The reason the entity absorbs them without redesign is that identity (`primary_url`, `normalized_domain`) is immutable and ownership is resolved by query — so new capabilities attach as fields and sub-resources rather than forcing changes to the ones that already exist.

---

# 17. Testing Requirements

| Test | Assertion |
|------|-----------|
| Normalization idempotency | Normalizing a normalized URL is a no-op |
| Normalization cases | Uppercase, default port, trailing slash, fragment, query, and default document are handled |
| IDN handling | `münchen.example` is stored as punycode |
| `www` distinction | `example.com` and `www.example.com` are separate records |
| Scheme preserved | `http://` is not silently upgraded |
| Every rejected class | Each row of §6.3 returns the documented field code |
| DNS-based blocking | A public hostname resolving to `10.0.0.5` is rejected |
| Scan-time revalidation | A hostname that becomes private fails the scan with `target_now_private` |
| Duplicate detection | Same domain for one user returns `website_url_taken` |
| Cross-user duplication | Two users may register the same domain |
| URL immutability | Setting `primary_url` returns `immutable_field` |
| Slug generation and collision | Dots become hyphens; collisions are suffixed |
| Verification success | A placed token transitions the website to `verified` |
| Verification failure reasons | Each `reason` in §8.5 is reachable and correctly reported |
| Redirect restriction | An off-domain redirect does not verify |
| Attempt cap | The twenty-first check on one token is refused |
| Token rotation | Switching methods invalidates the previous token |
| Unverified scan block | Scan creation returns `website_not_verified` |
| Archived scan block | Scan creation returns `website_archived` |
| Archive preserves history | Scans, findings, and reports remain readable |
| Restore into archived project | Returns `project_archived` |
| Delete confirmation | A wrong domain returns `validation_failed` |
| Move between projects | History follows the website; slug uniqueness re-checked |
| Move to another user's project | Returns `404` |
| Overview null semantics | A never-scanned website returns `null` scores, not `0` |
| Overview excludes running scans | An in-flight scan does not change `current` |
| Findings default scope | Latest scan only unless `include_history=true` |
| Counts agree | Resource counts equal the filtered findings count |
| Ownership isolation | Another user's website returns `404`, not `403` |

The DNS-based blocking and scan-time revalidation tests are the two most important in this document. They are the automated evidence that InspectWP cannot be used as an SSRF proxy, and they must fail the build if broken.

---

# 18. Summary

The Websites API brings a security asset under management. It is where a URL becomes a stable identity, where a user proves they are entitled to scan a target, and where the current security posture of that target is read.

URL normalization produces a canonical identity while preserving what the user typed, keeping scheme intact so that a missing HTTPS configuration is reported rather than silently corrected, and keeping `www` distinct because the two hosts can genuinely differ. The URL is immutable after registration, because scan history carries an implicit assertion about which host was examined, and a mutable URL would misattribute immutable findings.

Validation is a security control rather than input hygiene. Syntactic rules reject unsupported schemes, private ranges, and cloud metadata endpoints; DNS resolution rejects public hostnames that resolve into private space; and the whole check is repeated by the worker immediately before each scan, because DNS changes underneath a registration. Together these are what prevent a passive scanner from becoming a server-side request forgery proxy.

Ownership verification exists for the same reason. Without it InspectWP would scan any URL on request, which no amount of rate limiting makes acceptable. Verification instructions and failure reasons are served by the API rather than hardcoded in a client, so every consumer presents identical, actionable guidance — and so a user blocked by a caching plugin is told to purge their cache instead of filing a ticket.

The resource carries its score and severity breakdown inline because those are denormalized columns maintained by workers, not aggregates computed per request. That is what makes the dashboard budget achievable. Throughout, `null` and `0` are kept strictly distinct: an unscanned website has no score, and reporting it as zero would present a newly onboarded asset as the least secure one in the portfolio.

---

# 19. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `projects.md`
- `scans.md`
- `findings.md`
- `reports.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/websites.md`
- `../03_DATABASE/projects.md`
- `../03_DATABASE/relationships.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../08_SECURITY/`

---

# 20. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Websites API specification |
