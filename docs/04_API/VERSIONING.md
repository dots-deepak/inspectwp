# InspectWP - API Versioning

**Project:** InspectWP  
**Document:** API Versioning & Deprecation Policy  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how the InspectWP API changes over time without breaking the clients that depend on it.

`../00_OVERVIEW/02_ROADMAP.md` commits the platform to five development phases, each adding substantial capability: Team Workspaces and a Public API in Phase 2, multi-tenant organizations in Phase 3, deep scanning in Phase 4, an AI security assistant in Phase 5. Every one of those phases will want to change the API surface.

At the same time, the Release Principles in `../00_OVERVIEW/02_ROADMAP.md` require every release to maintain backward compatibility where applicable and to preserve historical scan data. Those two pressures — continuous capability growth and stability for existing consumers — are what a versioning policy has to reconcile.

The policy is stricter than a first-party frontend strictly requires. That is deliberate. Once the Phase 2 Public API ships, consumers will include customers' CI pipelines and third-party integrations that cannot be updated on InspectWP's schedule. Building the discipline before there are external consumers is far cheaper than retrofitting it afterwards.

---

# 2. Scope

## In Scope

- The version identifier and where it appears
- What constitutes a breaking versus a non-breaking change
- Rules for evolving fields, enumerations, and endpoints
- The deprecation and sunset process, including signalling headers
- Support windows and migration expectations
- Versioning of scanner rules, Knowledge Base articles, and report generators as they surface through the API
- The changelog contract

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Endpoint conventions | `API_GUIDELINES.md` |
| Error codes emitted during deprecation | `ERROR_HANDLING.md` |
| OpenAPI document generation and publication | `openapi.md` |
| Database schema migrations | `../03_DATABASE/DATABASE_SCHEMA.md` §25 |
| Knowledge Base content versioning rules | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §12 |
| Scanner rule versioning rules | `../03_DATABASE/security_checks.md` §9 |
| Product release phases | `../00_OVERVIEW/02_ROADMAP.md` |

---

# 3. Version Identifier

## 3.1 URI Path Versioning

The major version is a mandatory path segment:

```
https://api.inspectwp.com/api/v1/scans
                              ▲
                              └── major version
```

There is no unversioned alias. `https://api.inspectwp.com/api/scans` returns `404 Not Found`. An unversioned alias inevitably becomes an implicit "latest", which is the least stable contract a client can depend on while looking like the most convenient one.

## 3.2 Why the Path

Four mechanisms were considered.

| Mechanism | Example | Assessment |
|-----------|---------|------------|
| URI path | `/api/v1/scans` | **Selected** |
| Custom header | `X-API-Version: 1` | Rejected |
| Accept header | `Accept: application/vnd.inspectwp.v1+json` | Rejected |
| Query parameter | `/api/scans?version=1` | Rejected |

The path was selected because:

- **It is visible.** A version in a log line, a bug report, or a `curl` command is unambiguous. A version hidden in a header is invisible in exactly the situations where it matters most.
- **It is unavoidable.** A client cannot forget to send it, so there is no default-version behaviour to define and no client that silently drifts onto a new version.
- **It is cacheable.** Different versions are different URLs, so intermediaries need no `Vary` configuration to avoid serving a v1 response to a v2 request.
- **It matches the codebase.** The backend already organizes routers as `backend/app/api/v1/`, so the URL structure mirrors the module structure.

Accept-header versioning is more theoretically correct in REST terms and is genuinely harder to use. Query-parameter versioning interacts badly with the strict unknown-parameter rejection in `API_GUIDELINES.md` §6.3.

## 3.3 Single Number, Not Semantic Versioning

The path carries one integer. There is no `/api/v1.2/`.

Minor and patch versions of an API are meaningless to a client that must handle any of them anyway. What a client needs to know is whether its assumptions still hold — a binary question, answered by the major version. Additive changes ship continuously inside `v1` without a version change, because by definition they do not invalidate any assumption a conforming client makes.

The current version is reported for diagnostics:

```http
GET /api/v1/system/version
```

```json
200 OK

{
  "api_version": "v1",
  "release": "1.4.2",
  "released_at": "2026-07-24T00:00:00Z",
  "scanner_version": "1.0.0",
  "rule_set_version": "2026.07.1",
  "report_generator_version": "1.1",
  "deprecations": []
}
```

`release` identifies the deployed build for support purposes. Clients must not branch on it — it changes with every deployment, and depending on it recreates the drift problem the single major version exists to prevent.

---

# 4. Non-Breaking Changes

These changes ship inside the current major version, at any time, without notice. A conforming client tolerates all of them.

| Change | Example |
|--------|---------|
| Adding an endpoint | `GET /scans/{scan_id}/comparison` |
| Adding an optional request field | `scan_options` on `POST /scans` |
| Adding a response field | `rule_set_version` on a Scan Session |
| Adding an enum member | `timed_out` added to `scan_status` |
| Adding an error code | `target_now_private` added to the scanner registry |
| Adding an optional query parameter | `include_total` on collections |
| Adding an `expand` target | `expand=security_check` on findings |
| Adding a response header | `X-RateLimit-Bucket` |
| Relaxing a validation rule | Raising a maximum length |
| Increasing a rate limit or quota | Premium multipliers |
| Making a required request field optional | Defaulting `scan_type` to `full_scan` |
| Adding a new report type or format | `markdown` added to `report_format` |
| Improving an error `message` | Rewording for clarity |
| Adding a webhook event type | `finding.reappeared` |

## 4.1 The Client Contract

Non-breaking evolution only works if clients behave correctly. Three obligations, which `openapi.md` §10 restates for generated SDKs:

**Ignore unknown fields.** A client that rejects a response containing a field it does not recognize will break on the next additive release.

**Tolerate unknown enum members.** New members are added within a major version. A client that throws on an unrecognized `scan_status` will break when `timed_out` appears. Frontend code renders unknown values through a neutral fallback; backend consumers treat them as "unrecognized" rather than as an error.

**Tolerate unknown error codes.** Fall back to the `category` and HTTP status, per `ERROR_HANDLING.md` §11.2.

A client that violates these obligations is non-conforming, and breakage under an additive change is not a platform defect. Stating this explicitly is what makes additive evolution possible at all — otherwise every added field is a potential breaking change and the API freezes.

## 4.2 Enum Growth in Practice

Adding an enum member is safe for *response* fields and requires care for *request* fields.

Adding `timed_out` to `scan_status` is safe: clients receive it and display it. Removing a member from a request enum is breaking, because a client sending the removed value would begin failing validation. Adding one to a request enum is safe.

This asymmetry is why `API_GUIDELINES.md` §8.3 instructs clients to treat enumerations as open sets on read and closed sets on write.

---

# 5. Breaking Changes

These require a new major version. There is no exception for "nobody is using that field".

| Change | Why It Breaks |
|--------|---------------|
| Removing an endpoint | Requests begin failing |
| Removing a response field | Clients reading it receive `undefined` |
| Renaming any field | Equivalent to removal plus addition |
| Changing a field's type | `security_score` from integer to object breaks parsing |
| Changing a field's semantics | `duration_seconds` becoming milliseconds silently corrupts every display |
| Removing an enum member | Clients sending it start failing validation |
| Adding a required request field | Existing requests become invalid |
| Tightening validation | Previously accepted input is rejected |
| Changing a success status code | `201` to `202` breaks clients branching on status |
| Changing an error code for the same condition | Client error handling stops matching |
| Changing default sort order | Silently reorders every list |
| Changing pagination mechanics | Existing traversals break |
| Changing authentication requirements | Previously public endpoints start returning `401` |
| Restructuring the response envelope | Every client parser breaks |

## 5.1 The Silent Breakage Rule

The most dangerous breaking changes are the ones that do not produce an error. A field whose units change from seconds to milliseconds keeps parsing and starts lying — every duration in every dashboard becomes wrong by a factor of a thousand, and nothing fails loudly.

Any change that alters the *meaning* of an existing field is therefore treated as breaking even when the type is unchanged. When a semantic change is genuinely needed, the correct approach is to add a new field with the new meaning and deprecate the old one:

```
Wrong    duration_seconds now holds milliseconds

Right    add duration_ms
         deprecate duration_seconds
         remove duration_seconds in v2
```

This costs one redundant field for one deprecation cycle and eliminates an entire class of undetectable data corruption.

## 5.2 Breaking Change Approval

A breaking change requires:

1. A documented justification recording why additive evolution is insufficient
2. An ADR appended to `../01_ARCHITECTURE/DECISIONS.md`, per the process in that document
3. Architecture review approval
4. A migration guide before implementation begins
5. Confirmed dual-version support capacity

The bar is high on purpose. Most proposed breaking changes are aesthetic — a field name someone dislikes, an envelope someone would shape differently. Those are not worth the cost to consumers.

---

# 6. Deprecation Process

Deprecation is how an endpoint or field is retired without surprising anyone.

## 6.1 Lifecycle

```
        Active
          │
          │  deprecation announced
          ▼
      Deprecated  ────────────────────────►  minimum 6 months
          │       Deprecation + Sunset + Link headers
          │       Still fully functional
          │       Changelog entry published
          ▼
        Sunset  ─────────────────────────►  minimum 3 months
          │     410 Gone with endpoint_removed
          │     Migration guide linked in the error
          ▼
       Removed
     Version retired
```

Total minimum notice from announcement to removal is nine months. A version that has external consumers receives twelve months of deprecated status rather than six.

## 6.2 Deprecation Headers

Deprecated endpoints carry standard signalling headers on every response while remaining fully functional:

```http
HTTP/1.1 200 OK
Deprecation: version="v1", date="2027-01-15"
Sunset: Wed, 15 Jul 2027 00:00:00 GMT
Link: <https://docs.inspectwp.com/api/migrations/v1-to-v2>; rel="deprecation"; type="text/html"
Warning: 299 - "This endpoint is deprecated and will be removed on 2027-07-15. See the migration guide."
```

| Header | Meaning |
|--------|---------|
| `Deprecation` | The version being deprecated and the date the deprecation began |
| `Sunset` | RFC 1123 date after which the endpoint returns `410 Gone` |
| `Link` with `rel="deprecation"` | Migration guide |
| `Warning` | Human-readable notice visible in `curl` output and browser dev tools |

All four are exposed through CORS per `API_GUIDELINES.md` §17, so browser clients can surface them.

## 6.3 Field-Level Deprecation

A deprecated field continues to be returned, correctly populated, throughout the deprecation window. It is marked in the OpenAPI document and listed on the version endpoint:

```json
GET /api/v1/system/version

{
  "api_version": "v1",
  "release": "1.8.0",
  "deprecations": [
    {
      "type": "field",
      "resource": "scan",
      "field": "duration_seconds",
      "replacement": "duration_ms",
      "deprecated_at": "2027-01-15T00:00:00Z",
      "sunset_at": "2027-07-15T00:00:00Z",
      "migration_url": "https://docs.inspectwp.com/api/migrations/scan-duration"
    }
  ]
}
```

A deprecated field is never silently emptied or filled with a placeholder. It works exactly as documented until it is removed. Half-removing a field is worse than either keeping it or removing it, because clients keep working while producing wrong output.

## 6.4 After Sunset

```json
410 Gone
Link: <https://docs.inspectwp.com/api/migrations/v1-to-v2>; rel="deprecation"

{
  "error": {
    "code": "endpoint_removed",
    "message": "This endpoint was removed on 2027-07-15. Use GET /api/v2/scans instead.",
    "category": "validation",
    "details": {
      "removed_at": "2027-07-15T00:00:00Z",
      "replacement": "GET /api/v2/scans",
      "migration_url": "https://docs.inspectwp.com/api/migrations/v1-to-v2"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2027-07-16T09:14:22Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/endpoint_removed"
  }
}
```

`410 Gone` rather than `404 Not Found` is meaningful: `404` suggests a wrong path, `410` states that the resource existed and was deliberately removed. The error names the replacement so a developer can fix the call from the response alone.

## 6.5 Communication

Deprecations are announced through five channels simultaneously:

| Channel | Timing |
|---------|--------|
| Response headers | Immediately, on every affected response |
| `/system/version` deprecations array | Immediately |
| OpenAPI `deprecated: true` | Immediately |
| Public changelog | On announcement |
| Email to API key owners | On announcement, and 30 days before sunset (Phase 2) |

Announcing only in a changelog is insufficient. The response headers reach the developer who is actually calling the endpoint, which is rarely the person subscribed to the changelog.

---

# 7. Version Support Policy

## 7.1 Concurrent Versions

At most two major versions are served simultaneously. Supporting three multiplies the test matrix and the maintenance burden past the point where correctness can be assured.

```
              v1                     v2
     ─────────────────────► │
                            │ v2 released
                            │
     v1 deprecated ─────────┼──────────────────────►
                            │
     v1 sunset ─────────────┼──── 410 Gone ────────►
                            │
     v1 removed             │  v2 is sole version
```

## 7.2 Support Windows

| Guarantee | Duration |
|-----------|----------|
| Minimum life of a major version | 24 months from release |
| Minimum deprecation notice, first-party clients only | 6 months |
| Minimum deprecation notice, external consumers exist | 12 months |
| Minimum sunset period returning `410` | 3 months |
| Security fixes to a deprecated version | Until removal |
| New features in a deprecated version | None |

A deprecated version continues to receive security fixes until it is removed. A customer who has not yet migrated must not be forced to choose between an old API and a patched one.

## 7.3 Emergency Exception

A change that would otherwise be breaking may be shipped without notice if it is required to remediate an active security vulnerability, and only when no compatible mitigation exists.

Such a change requires:

- Sign-off from the security and engineering owners
- A same-day changelog entry and direct notification to affected consumers
- A retrospective ADR in `../01_ARCHITECTURE/DECISIONS.md`
- The narrowest possible scope — the minimum change that closes the vulnerability

This exception is expected to be used approximately never. It exists so that the policy does not force a choice between honouring a deprecation window and leaving a vulnerability open.

---

# 8. Versioning Inside the Payload

Three things in InspectWP carry versions of their own and surface through the API. None of them affects the API's major version, and confusing them with it is a common source of misunderstanding.

## 8.1 Scanner and Rule Set Versions

Per `../03_DATABASE/security_checks.md` §9, every rule is versioned, and per `../03_DATABASE/scan_sessions.md` §4, every Scan Session records the scanner version and rule set version used.

```json
{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "scanner_version": "1.0.0",
  "rule_set_version": "2026.07.1"
}
```

A new rule set changes what is *detected*. It does not change the API contract — the response shape is identical. A client written against `v1` continues working across every scanner release.

Recording these versions on the scan is what makes historical results interpretable. When a rule's detection improves, older scans remain explicable by reference to the version that produced them, satisfying the reproducibility requirement in `../03_DATABASE/scan_sessions.md` §22.

## 8.2 Knowledge Base Versions

Per `../03_DATABASE/knowledge_base.md` §7, articles are versioned independently, and every Finding Instance stores the Knowledge Base version current at detection time:

```json
{
  "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
  "knowledge_base_id": "KB-HDR-001",
  "knowledge_base_version": "1.2.0"
}
```

This is the mechanism that keeps historical reports accurate when guidance is revised. A finding detected in July 2026 continues to reference the guidance the user actually read, even after the article reaches version 2.0.0.

Requesting a specific version is a first-class operation:

```http
GET /api/v1/knowledge-base/KB-HDR-001/versions/1.2.0
```

Content versioning and API versioning are orthogonal. A Knowledge Base article reaching 3.0.0 has no bearing on whether the API is `v1`.

## 8.3 Report Generator Versions

Per `../03_DATABASE/reports.md` §11, every report records the generator version that produced it. A regenerated report may use a newer generator and therefore differ in layout, but the underlying findings are unchanged — they are immutable. The report resource exposes both:

```json
{
  "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
  "report_version": "1.1",
  "generator_version": "1.1.3"
}
```

## 8.4 Summary of Independent Version Axes

| Axis | Governs | Changes When | Affects API Version |
|------|---------|--------------|:-------------------:|
| API version | Request and response contract | Breaking contract change | — |
| Scanner version | Detection engine behaviour | Engine release | No |
| Rule set version | Which rules run and how | Rule release | No |
| Rule version | One rule's detection logic | Rule change | No |
| Knowledge Base version | Guidance content | Article revision | No |
| Report generator version | Report layout | Generator release | No |
| Cursor format version | Pagination cursor encoding | Cursor structure change | No |

Only the first column is `v1`. Everything else moves independently, which is what allows the scanner and the Knowledge Base to evolve continuously — as `ADR-007` and `ADR-008` intend — without ever forcing an API migration.

---

# 9. Introducing a New Major Version

## 9.1 Prerequisites

`v2` is introduced only when a genuine accumulation of breaking changes justifies it. A single breaking change waits and is batched, because each version transition costs every consumer real migration work.

Before `v2` is announced:

```
☐ Breaking changes enumerated with justification
☐ ADR recorded in DECISIONS.md
☐ Migration guide written, with before-and-after examples
☐ v2 documented in 04_API alongside v1
☐ OpenAPI documents published for both versions
☐ Dual-version test suites passing
☐ Deprecation schedule for v1 agreed
☐ Compatibility layer assessed
```

## 9.2 Implementation Approach

The two versions share one service layer. Only routers and schemas are duplicated:

```
backend/app/api/
    │
    ├── v1/
    │   ├── routers/
    │   └── schemas/
    │
    ├── v2/
    │   ├── routers/
    │   └── schemas/
    │
    └── deps/          ← shared dependencies

backend/app/services/  ← shared, version-agnostic
backend/app/repositories/
```

This is the only sustainable structure. Duplicating business logic per version guarantees the two versions diverge behaviourally — a bug fixed in `v2` and missed in `v1` becomes a support problem that is invisible in code review.

The consequence is a constraint: `v2` schemas must be expressible as transformations of the same service-layer results that `v1` uses. A proposed `v2` that requires different business behaviour is not a versioning problem but a new capability, and should be added additively to both versions instead.

## 9.3 Migration Guide Requirements

Every version transition ships a migration guide containing:

- A complete list of changes, categorized as breaking or additive
- Before-and-after request and response examples for each breaking change
- A field mapping table for renamed or restructured fields
- Behavioural differences that produce no error
- Recommended migration order for a multi-endpoint client
- Rollback guidance

The section on silent behavioural differences is the most important. Developers find the changes that produce errors on their own; the changes that quietly alter results are the ones a guide must call out.

---

# 10. Changelog

## 10.1 Contract

A public, dated changelog records every API change:

```markdown
## 2026-08-14 — Release 1.5.0

### Added
- `GET /api/v1/scans/{scan_id}/comparison` — compare a scan with a previous scan
- `rule_set_version` on the Scan resource
- `timed_out` added to the `scan_status` enum
- `X-RateLimit-Bucket` response header

### Changed
- `GET /api/v1/findings` default sort is now `severity,-detected_at`
  (previously `-detected_at`). Clients requiring the old order should send
  `sort=-detected_at` explicitly.

### Deprecated
- None

### Fixed
- `has_more` returned `true` on an exactly-full final page of
  `GET /api/v1/scans`
```

## 10.2 Rules

**Every change is recorded, including additive ones.** A developer debugging an unexpected field needs to find when it appeared.

**Behavioural changes are stated explicitly, with the workaround.** The default-sort change above is technically breaking under §5 and would normally require `v2`. Recorded here as an illustration of the standard: whenever a change alters observable behaviour, the changelog must state the client-side remedy, and if it cannot be made non-breaking it must go to a new major version.

**Fixes to documented behaviour are listed.** A client may have coded around the bug.

**Entries are never edited after publication.** Corrections are appended, mirroring the ADR discipline in `../01_ARCHITECTURE/DECISIONS.md`.

---

# 11. Testing Requirements

| Test | Assertion |
|------|-----------|
| Version prefix required | `/api/scans` returns `404` |
| Unknown version | `/api/v9/scans` returns `404` |
| Contract snapshot | The OpenAPI document is diffed against a committed baseline; breaking diffs fail CI |
| Additive tolerance | A client fixture ignoring unknown fields passes against the current schema |
| Enum tolerance | A response containing an unknown enum member does not break the reference client |
| Deprecation headers | Deprecated endpoints return `Deprecation`, `Sunset`, `Link`, and `Warning` |
| Sunset behaviour | A sunset endpoint returns `410` with `endpoint_removed` and a replacement |
| Version endpoint accuracy | `/system/version` lists every active deprecation |
| Dual-version isolation | `v1` and `v2` responses for the same resource match their own schemas |
| Shared service layer | A service-layer fix is observable through both versions |

## 11.1 The Contract Snapshot Test

The most valuable test in this document. The generated OpenAPI document is committed as a baseline; CI regenerates it on every build and compares.

| Diff Class | CI Result |
|------------|-----------|
| Added endpoint, optional field, enum member, error code | Pass, changelog entry required |
| Removed endpoint, removed field, type change, new required field | **Fail** |
| Description or example change | Pass |

This turns "did we accidentally break the API?" from a review judgement into a build failure. It is the only mechanism in this document that catches unintentional breaking changes, and unintentional ones are the overwhelming majority. `openapi.md` §9 specifies the implementation.

---

# 12. Summary

InspectWP versions its API with a single mandatory integer in the URI path. There is no unversioned alias, because an implicit "latest" is the least stable contract a client can depend on.

Additive changes — new endpoints, new optional fields, new enum members, new error codes — ship continuously inside the current major version and require no notice. This is only possible because clients carry three obligations: ignore unknown fields, tolerate unknown enum members, and fall back on error categories for unknown codes. A client that violates them will break under normal evolution, and that is documented as a client defect rather than a platform one.

Breaking changes require a new major version, an ADR, and a migration guide. The definition of breaking deliberately includes semantic changes that produce no error, because a field whose units change silently corrupts every downstream display — the worst failure mode available. Deprecation runs a minimum nine-month course from announcement to removal, signalled on every response through `Deprecation`, `Sunset`, `Link`, and `Warning` headers, and after sunset the endpoint returns `410 Gone` naming its replacement.

Scanner versions, rule versions, Knowledge Base versions, and report generator versions all move independently of the API version. That orthogonality is what lets detection logic and security guidance evolve continuously — exactly as `ADR-007` and `ADR-008` intend — without ever forcing consumers through an API migration.

---

# 13. Related Documents

- `API_GUIDELINES.md`
- `ERROR_HANDLING.md`
- `openapi.md`
- `knowledge_base.md`
- `scans.md`
- `reports.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/security_checks.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/reports.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Versioning & Deprecation policy |
