# InspectWP - OpenAPI Specification

**Project:** InspectWP  
**Document:** OpenAPI Generation, Publication & Contract Validation  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how the InspectWP API contract becomes a machine-readable OpenAPI 3.1 document, how that document is published, and how it is used to prevent unintended breaking changes.

`ADR-002` selects FastAPI partly for its automatic OpenAPI generation. That is a starting point, not a finished contract. FastAPI produces a valid document from route signatures and Pydantic models, but a generated document is only as good as the annotations behind it — default output has no examples, no error responses, no tags, and machine-generated schema names. A consumer reading it learns the shape of a successful response and nothing about how the API behaves.

This document specifies what must be added so the generated artifact is a genuine contract. It also defines the mechanism that makes the whole `04_API` folder enforceable rather than aspirational: a committed schema baseline, diffed on every build, that fails CI when a breaking change appears.

---

# 2. Scope

## In Scope

- OpenAPI version and document structure
- Tag organization and operation identifiers
- Schema naming and reuse conventions
- Required documentation per operation
- Documenting shared behaviour: errors, pagination, filtering, rate limits
- Publication surfaces and access control
- Contract validation in CI
- SDK generation

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| What each endpoint does | The resource documents |
| Conventions the schemas encode | `API_GUIDELINES.md` |
| Error semantics | `ERROR_HANDLING.md` |
| Versioning policy | `VERSIONING.md` |
| CI pipeline configuration | `../10_DEPLOYMENT/` |
| Test strategy beyond contract validation | `../09_TESTING/` |

---

# 3. The Relationship Between These Documents and the Schema

The markdown in `04_API` and the OpenAPI document are not competing sources of truth. They serve different readers and stand in a fixed relationship.

```
        04_API markdown documents
                    │
                    │  human-authoritative
                    │  intent · rationale · constraints · why
                    ▼
        FastAPI routes + Pydantic models
                    │
                    │  implementation
                    ▼
          openapi.json (generated)
                    │
                    │  machine-authoritative
                    │  shapes · types · status codes
                    ▼
        SDKs · mocks · contract tests · docs UI
```

| Question | Authoritative Source |
|----------|---------------------|
| Why does this endpoint exist? | The resource document |
| Why is a finding resolvable only by a Verification Scan? | `findings.md` §8.5 |
| Exactly which fields does a Scan carry? | `openapi.json` |
| Which status codes can this operation return? | `openapi.json` |
| Did this change break a client? | The schema diff (§9) |

The rule is that the schema must never contradict the markdown. When they disagree, one of them is a defect: either the implementation drifted from the agreed contract, or the documentation was not updated when the contract legitimately changed. §9 makes that disagreement visible instead of leaving it to be discovered by a consumer.

---

# 4. Document Structure

## 4.1 Version

OpenAPI **3.1.0**, which aligns with JSON Schema 2020-12.

3.1 rather than 3.0 for two reasons that matter to this API. Nullable fields are expressed as `type: ["integer", "null"]` rather than the non-standard `nullable: true` extension, and InspectWP relies heavily on the distinction between `null` and absent (`API_GUIDELINES.md` §8.2) — a queued scan returns `"security_score": null`, and that must be expressible correctly. It also supports full JSON Schema, which the polymorphic evidence shapes in `findings.md` §6.4 need.

## 4.2 Top-Level Metadata

```yaml
openapi: 3.1.0

info:
  title: InspectWP API
  version: "1.0.0"
  summary: Passive WordPress security auditing platform API
  description: |
    The InspectWP API provides programmatic access to passive WordPress
    security auditing: organizing websites into projects, executing
    passive security scans, retrieving evidence-based findings, and
    generating security reports.

    InspectWP performs passive security analysis only. It never exploits
    vulnerabilities, performs credential attacks, or modifies a scanned
    website.

    Conventions common to every endpoint - authentication, errors,
    pagination, filtering, rate limiting, and versioning - are documented
    at https://docs.inspectwp.com/api.
  termsOfService: https://inspectwp.com/terms
  contact:
    name: InspectWP API Support
    url: https://docs.inspectwp.com/api
    email: api-support@inspectwp.com
  license:
    name: Proprietary
    url: https://inspectwp.com/terms

servers:
  - url: https://api.inspectwp.com/api/v1
    description: Production
  - url: https://api.staging.inspectwp.com/api/v1
    description: Staging
  - url: http://localhost:8000/api/v1
    description: Local development

externalDocs:
  description: InspectWP API documentation
  url: https://docs.inspectwp.com/api
```

The passive-only statement appears in `info.description` deliberately. `ADR-006` and `../00_OVERVIEW/00_PROJECT_VISION.md` §13 make it a defining product constraint, and a developer reading the schema — possibly the only InspectWP documentation they ever read — should encounter it immediately.

## 4.3 Tags

Tags group operations in the documentation UI and determine SDK module structure, so they follow the resource documents exactly.

```yaml
tags:
  - name: Authentication
    description: Registration, login, tokens, sessions, and password management.
    externalDocs: { url: https://docs.inspectwp.com/api/authentication }

  - name: Users
    description: The authenticated account, credentials, and quota introspection.
    externalDocs: { url: https://docs.inspectwp.com/api/users }

  - name: Profile
    description: User preferences, localization, appearance, and notifications.

  - name: Projects
    description: Organizational containers grouping websites.

  - name: Websites
    description: Monitored security assets, including ownership verification.

  - name: Scans
    description: Scan Session creation, status, history, and comparison.

  - name: Findings
    description: Evidence-based security findings and their remediation lifecycle.

  - name: Reports
    description: Report generation, download, and regeneration.

  - name: Security Checks
    description: The catalog of security rules InspectWP can detect.

  - name: Knowledge Base
    description: Versioned security guidance and remediation articles.

  - name: Webhooks
    description: Outbound event subscriptions (Phase 2).

  - name: Administration
    description: Administrator-only account, rule, and Knowledge Base management.

  - name: System
    description: Health, readiness, and version endpoints.
```

Each tag maps to exactly one resource document. An operation carries exactly one tag: multiple tags duplicate operations across SDK modules and make the documentation UI confusing.

## 4.4 Operation Identifiers

`operationId` becomes the method name in every generated SDK, so it is authored rather than inferred.

Pattern: `{verb}{Resource}[{Qualifier}]`

| Path | Method | `operationId` |
|------|--------|---------------|
| `/scans` | GET | `listScans` |
| `/scans` | POST | `createScan` |
| `/scans/{scan_id}` | GET | `getScan` |
| `/scans/{scan_id}/status` | GET | `getScanStatus` |
| `/scans/{scan_id}/cancel` | POST | `cancelScan` |
| `/scans/{scan_id}/artifact` | GET | `getScanArtifact` |
| `/scans/{scan_id}/comparison` | GET | `getScanComparison` |
| `/findings/{finding_id}/status` | POST | `updateFindingStatus` |
| `/findings/{finding_id}/false-positive` | POST | `markFindingFalsePositive` |
| `/findings/{finding_id}/verify` | POST | `verifyFinding` |
| `/websites/{website_id}/verification/check` | POST | `checkWebsiteVerification` |
| `/knowledge-base/{kb_id}/versions/{version}` | GET | `getKnowledgeBaseVersion` |
| `/profile` | GET | `getProfile` |
| `/profile` | PATCH | `updateProfile` |

Verbs: `list`, `get`, `create`, `update`, `replace`, `delete`, plus the specific action verb for transition endpoints. FastAPI's default identifiers — `read_scan_api_v1_scans__scan_id__get` — produce unusable SDK methods, so every operation declares one explicitly.

`operationId` values are stable. Changing one is a breaking change for SDK consumers even though the HTTP contract is unchanged.

---

# 5. Schema Conventions

## 5.1 Naming

| Schema Purpose | Pattern | Example |
|----------------|---------|---------|
| Resource representation | `{Resource}` | `Scan`, `Finding`, `Project` |
| Creation request | `{Resource}CreateRequest` | `ScanCreateRequest` |
| Partial update request | `{Resource}UpdateRequest` | `ProjectUpdateRequest` |
| Full replacement request | `{Resource}ReplaceRequest` | `ProjectReplaceRequest` |
| Collection response | `{Resource}ListResponse` | `FindingListResponse` |
| Transition request | `{Resource}{Action}Request` | `FindingStatusRequest` |
| Sub-resource | `{Resource}{SubResource}` | `ScanArtifact`, `FindingEvidence` |
| Enumeration | `{Concept}` | `Severity`, `ScanStatus`, `FindingStatus` |
| Shared object | Descriptive noun | `ErrorResponse`, `PaginationMeta` |

FastAPI derives schema names from Pydantic class names, so the Pydantic classes are named to produce these directly. Suffixes such as `-Input` and `-Output` are avoided; they describe the framework's perspective rather than the API's.

## 5.2 Enumerations Are Shared

Every enumeration is a named, reusable schema, never an inline `enum` on a field.

```yaml
components:
  schemas:
    Severity:
      type: string
      enum: [critical, high, medium, low, info]
      description: |
        Finding severity, ordered by risk. Comparison operators such as
        `severity[gte]=high` use this order rather than alphabetical order.

        Clients must treat this as an open set: new members may be added
        within a major version.
      x-order: [critical, high, medium, low, info]

    ScanStatus:
      type: string
      enum: [pending, queued, running, completed, failed, cancelled, timed_out]
      description: |
        Scan Session lifecycle status. Terminal states are `completed`,
        `failed`, `cancelled`, and `timed_out`; prefer the `is_terminal`
        field over enumerating them client-side.

    FindingStatus:
      type: string
      enum: [detected, acknowledged, in_progress, verification, resolved, closed, false_positive]
      description: |
        Finding remediation lifecycle status. `resolved` is reachable only
        through a Verification Scan and cannot be set directly.
```

Sharing them means one definition per concept across every operation, one SDK type, and one place to add a member. Inline enums produce a distinct generated type per field, so an SDK ends up with `ScanSeverity`, `FindingSeverity`, and `CheckSeverity` for one concept.

The `x-order` extension records risk ordering, which `enum` alone cannot express and which `FILTERING_AND_SORTING.md` §5.4.1 depends on.

The open-set warning is in the description because `VERSIONING.md` §4.1 makes enum tolerance a client obligation, and a generated SDK is where that obligation is most often violated.

## 5.3 Nullability

```yaml
Scan:
  type: object
  required:
    - scan_id
    - website_id
    - scan_type
    - scan_status
    - created_at
  properties:
    scan_id:
      type: string
      format: uuid
    security_score:
      type: ["integer", "null"]
      minimum: 0
      maximum: 100
      description: |
        Security score from 0 to 100. `null` until the scan completes.
        A `null` score means "not yet scored" and must not be rendered
        as zero.
    finding_count:
      type: ["integer", "null"]
      minimum: 0
      description: |
        Total findings. `null` until the scan completes. `null` is not
        equivalent to `0`, which would indicate a completed clean scan.
```

Nullable fields are `required` and typed as a union. Every applicable field is always present, per `API_GUIDELINES.md` §8.2, so a client relies on a stable shape.

The descriptions warning against rendering `null` as `0` are there because it is the single most likely client-side mistake with this API, and the consequence — a newly created scan displaying a score of zero — is a false security alarm.

## 5.4 Shared Components

Defined once in `components` and referenced everywhere.

```yaml
components:
  schemas:
    ErrorResponse:
      type: object
      required: [error]
      properties:
        error:
          type: object
          required: [code, message, category, request_id, timestamp, documentation_url]
          properties:
            code:
              type: string
              description: Stable machine-readable code. Branch on this, never on `message`.
            message:
              type: string
              description: Human-readable description. May change at any time.
            category:
              $ref: '#/components/schemas/ErrorCategory'
            details:
              type: object
              additionalProperties: true
            request_id:
              type: string
              format: uuid
            timestamp:
              type: string
              format: date-time
            documentation_url:
              type: string
              format: uri
            retry_after:
              type: ["integer", "null"]

    ErrorCategory:
      type: string
      enum:
        - validation
        - authentication
        - authorization
        - business
        - scanner
        - ai
        - database
        - infrastructure
        - external_service

    PaginationMeta:
      type: object
      required: [limit, has_more, next_cursor, prev_cursor, total_count]
      properties:
        limit:
          type: integer
          minimum: 1
          maximum: 100
        has_more:
          type: boolean
          description: Exact, not estimated.
        next_cursor:
          type: ["string", "null"]
          description: Opaque. Never decode, construct, or persist beyond one traversal.
        prev_cursor:
          type: ["string", "null"]
        total_count:
          type: ["integer", "null"]
          description: Populated only when `include_total=true`. Capped at 10000.
        total_count_is_capped:
          type: boolean
          default: false

  parameters:
    Limit:
      name: limit
      in: query
      required: false
      schema: { type: integer, minimum: 1, maximum: 100, default: 25 }
    Cursor:
      name: cursor
      in: query
      required: false
      schema: { type: string }
      description: Cursor from a previous page. Bound to the sort and filters that produced it.
    IncludeTotal:
      name: include_total
      in: query
      required: false
      schema: { type: boolean, default: false }
    Sort:
      name: sort
      in: query
      required: false
      schema: { type: string }
      description: Comma-separated fields; `-` prefix for descending. Maximum 3 fields.
    IdempotencyKey:
      name: Idempotency-Key
      in: header
      required: false
      schema: { type: string, minLength: 16, maxLength: 128 }
    IfMatch:
      name: If-Match
      in: header
      required: false
      schema: { type: string }

  responses:
    BadRequest:        { description: Malformed request body., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    Unauthorized:      { description: Missing, invalid, or expired credentials., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    Forbidden:         { description: Authenticated but not permitted., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    NotFound:          { description: Resource does not exist or is not visible to this principal., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    Conflict:          { description: Business rule or state machine conflict., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    UnprocessableEntity: { description: Validation failure. See `details.fields`., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    TooManyRequests:   { description: Rate limit or quota exceeded. Honour `Retry-After`., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }
    InternalError:     { description: Unexpected server error. Report with `request_id`., content: { application/json: { schema: { $ref: '#/components/schemas/ErrorResponse' } } } }

  securitySchemes:
    BearerAuth:
      type: http
      scheme: bearer
      bearerFormat: JWT
      description: |
        JWT access token from `POST /auth/login` or `POST /auth/refresh`.
        Access tokens expire after 15 minutes.
    ApiKeyAuth:
      type: http
      scheme: bearer
      description: API key for server-to-server access (Phase 2).

security:
  - BearerAuth: []
```

`security` is declared globally so authentication is the default. Public operations override it with `security: []`, which makes public access an explicit, reviewable choice rather than an omission.

## 5.5 Polymorphic Evidence

Evidence has nine shapes (`findings.md` §6.4), discriminated by `type`:

```yaml
FindingEvidence:
  oneOf:
    - $ref: '#/components/schemas/HttpHeaderAbsentEvidence'
    - $ref: '#/components/schemas/HttpHeaderValueEvidence'
    - $ref: '#/components/schemas/HttpResponseEvidence'
    - $ref: '#/components/schemas/CookieAttributesEvidence'
    - $ref: '#/components/schemas/TlsConfigurationEvidence'
    - $ref: '#/components/schemas/DnsRecordEvidence'
    - $ref: '#/components/schemas/HtmlContentEvidence'
    - $ref: '#/components/schemas/RedirectChainEvidence'
    - $ref: '#/components/schemas/ServerBannerEvidence'
  discriminator:
    propertyName: type
    mapping:
      http_header_absent: '#/components/schemas/HttpHeaderAbsentEvidence'
      http_header_value: '#/components/schemas/HttpHeaderValueEvidence'
      http_response: '#/components/schemas/HttpResponseEvidence'
      cookie_attributes: '#/components/schemas/CookieAttributesEvidence'
      tls_configuration: '#/components/schemas/TlsConfigurationEvidence'
      dns_record: '#/components/schemas/DnsRecordEvidence'
      html_content: '#/components/schemas/HtmlContentEvidence'
      redirect_chain: '#/components/schemas/RedirectChainEvidence'
      server_banner: '#/components/schemas/ServerBannerEvidence'
```

A discriminated union rather than a free-form object, because generated SDKs can then produce a tagged type and clients get compile-time exhaustiveness. Typing evidence as `object` would push the entire burden onto every consumer.

New evidence types are added as new `oneOf` members — additive under `VERSIONING.md` §4, provided clients handle an unrecognized discriminator by falling back to the raw object.

---

# 6. Per-Operation Requirements

Every operation must declare all of the following. FastAPI supplies some automatically; the rest is authored.

```
☐ operationId              per §4.4
☐ summary                  one line, imperative
☐ description              behaviour, constraints, and side effects
☐ tags                     exactly one, per §4.3
☐ security                 inherited, or [] for public operations
☐ parameters               every path, query, and header parameter
☐ requestBody              schema with at least one example
☐ responses                every status code the operation can return
☐ response examples        at least one per success status
☐ error responses          every applicable shared error response
☐ response headers         rate limit, ETag, Location as applicable
☐ deprecated               true when deprecated, per VERSIONING.md §6
```

## 6.1 Worked Example

```yaml
/scans:
  post:
    operationId: createScan
    summary: Create a scan
    description: |
      Creates a Scan Session and queues it for background execution.

      Returns `202 Accepted` with the scan in `queued` status. Poll
      `GET /scans/{scan_id}/status` until `is_terminal` is `true`, then
      read the full result from `GET /scans/{scan_id}`.

      The website must be verified and not archived. Scan creation is
      subject to monthly quota, per-user concurrency, per-website
      serialization, and a platform-wide per-domain concurrency limit
      that no plan can raise.

      A `verification_scan` requires `source_scan_id` and re-runs only
      the rules associated with the referenced findings.

      Scan depth and intensity are not configurable. InspectWP performs
      passive analysis only.

      Send an `Idempotency-Key` if you may retry this request. Without
      one, a retry creates a second scan and consumes additional quota.
    tags: [Scans]
    parameters:
      - $ref: '#/components/parameters/IdempotencyKey'
    requestBody:
      required: true
      content:
        application/json:
          schema:
            $ref: '#/components/schemas/ScanCreateRequest'
          examples:
            fullScan:
              summary: Full scan
              value:
                website_id: 3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
                scan_type: full_scan
            verificationScan:
              summary: Verification scan for two findings
              value:
                website_id: 3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
                scan_type: verification_scan
                source_scan_id: b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e
                finding_ids:
                  - c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e
                  - d5f7b9c1-3e5a-4b7c-9d1f-2a4b6c8d0e2f
    responses:
      '202':
        description: Scan created and queued.
        headers:
          Location:
            schema: { type: string }
            description: Canonical path of the created scan.
          X-Quota-Remaining:
            schema: { type: integer }
            description: Scans remaining in the current period.
          X-RateLimit-Remaining:
            schema: { type: integer }
        content:
          application/json:
            schema: { $ref: '#/components/schemas/Scan' }
            examples:
              queued:
                summary: Queued full scan
                value:
                  scan_id: c3e5a7b9-2d4f-4b6a-8c1e-1f3a5b7c9d1e
                  website_id: 3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8
                  scan_number: 27
                  scan_type: full_scan
                  scan_status: queued
                  queue_position: 1
                  security_score: null
                  finding_count: null
                  failure: null
      '401': { $ref: '#/components/responses/Unauthorized' }
      '403':
        description: |
          Email not verified (`email_not_verified`), or website ownership
          not verified (`website_not_verified`).
        content:
          application/json:
            schema: { $ref: '#/components/schemas/ErrorResponse' }
      '404': { $ref: '#/components/responses/NotFound' }
      '409':
        description: |
          Website archived (`website_archived`), or a scan is already
          running for this website (`scan_already_running`).
        content:
          application/json:
            schema: { $ref: '#/components/schemas/ErrorResponse' }
      '422': { $ref: '#/components/responses/UnprocessableEntity' }
      '429':
        description: |
          Monthly quota exhausted (`scan_quota_exceeded`), concurrency
          limit reached (`scan_concurrency_exceeded`), or rate limit
          exceeded (`rate_limit_exceeded`).
        headers:
          Retry-After:
            schema: { type: integer }
        content:
          application/json:
            schema: { $ref: '#/components/schemas/ErrorResponse' }
      '503': { $ref: '#/components/responses/InternalError' }
```

Two aspects of this example are the standard rather than decoration.

**Error descriptions name their codes.** A `409` on this operation can mean two different things, and a developer reading the schema needs to know which codes to expect without opening `ERROR_HANDLING.md`.

**The description states the constraints that produce errors.** Verification gating, quota, concurrency, and the absence of intensity tuning are all things a developer will otherwise discover by receiving a `403` or `429` they did not anticipate.

## 6.2 Examples Are Mandatory

Every request and response schema carries at least one example, and examples must be realistic: real-looking UUIDs, plausible domains, coherent field combinations.

Examples do more work than descriptions. They populate the "Try it" panel in the documentation UI, they seed mock servers, and they are what a developer copies. `"string"` and `"3fa85f64-5717-4562-b3fc-2c963f66afa6"` — FastAPI's defaults — teach nothing and produce broken first requests.

Examples are validated against their schemas in CI (§9.4). An example that does not validate is worse than none, because a developer will copy it and fail.

## 6.3 Documenting Filters

Filter parameters are declared individually rather than as a catch-all, so they appear in the schema and in generated SDKs:

```yaml
/findings:
  get:
    operationId: listFindings
    parameters:
      - name: website_id
        in: query
        schema: { type: string, format: uuid }
      - name: severity
        in: query
        schema:
          type: array
          items: { $ref: '#/components/schemas/Severity' }
        style: form
        explode: false
        description: Comma-separated. Multiple values are OR-combined.
      - name: "severity[gte]"
        in: query
        schema: { $ref: '#/components/schemas/Severity' }
        description: |
          At or above this severity, using risk order
          (critical > high > medium > low > info), not alphabetical order.
      - name: is_open
        in: query
        schema: { type: boolean }
        description: |
          Shorthand for the four unresolved statuses: `detected`,
          `acknowledged`, `in_progress`, `verification`. Mutually
          exclusive with `status`.
      - name: include_history
        in: query
        schema: { type: boolean, default: false }
        description: |
          By default only findings from the latest completed scan are
          returned. Set `true` to include all historical scans.
      - $ref: '#/components/parameters/Sort'
      - $ref: '#/components/parameters/Limit'
      - $ref: '#/components/parameters/Cursor'
      - $ref: '#/components/parameters/IncludeTotal'
```

Bracketed operator parameters are quoted parameter names, which OpenAPI permits. The alternative — a single `filter` parameter accepting an expression string — would be invisible to SDK generators and untypeable.

The `is_open` and `include_history` descriptions carry semantics that a client cannot infer from types, and both are cases where a wrong assumption produces a misleading interface rather than an error.

---

# 7. Documenting Shared Behaviour

Behaviour that applies to every operation is documented once and referenced, not repeated across two hundred operations.

| Behaviour | How It Appears in the Schema |
|-----------|------------------------------|
| Authentication | Global `security` with a described `securityScheme` |
| Error object | `ErrorResponse` schema, referenced by every error response |
| Error codes | Enumerated in per-operation error descriptions; full registry linked from `info.description` |
| Pagination | Shared `Limit`, `Cursor`, `IncludeTotal` parameters and `PaginationMeta` schema |
| Sorting | Shared `Sort` parameter; sortable fields in the operation description |
| Rate limiting | Documented response headers on rate-limited operations |
| Idempotency | Shared `IdempotencyKey` parameter |
| Concurrency control | Shared `IfMatch` parameter; `ETag` response header |
| Versioning | Encoded in the server URL; policy linked from `info.description` |
| Deprecation | `deprecated: true` plus `Deprecation` and `Sunset` response headers |

## 7.1 What Cannot Be Expressed in a Schema

OpenAPI describes shape and status codes. It cannot describe intent. These constraints exist only in the markdown, and `info.description` links to it for that reason:

- Why cross-tenant access returns `404` rather than `403`
- Why `resolved` is unreachable without a Verification Scan
- Why marking a false positive does not recalculate the score
- Why scan intensity is not configurable
- Why HTML reports are served as attachments
- Why `null` must never be rendered as `0`

A consumer working only from the schema will build something that functions and will not understand why it behaves as it does. That is the reason the markdown is human-authoritative and the schema is a projection of it, rather than the other way round.

---

# 8. Publication

## 8.1 Surfaces

| Surface | Path | Environments | Access |
|---------|------|--------------|--------|
| Raw JSON | `/api/v1/openapi.json` | All | Public |
| Swagger UI | `/api/v1/docs` | Dev, staging | Public in dev, authenticated in staging |
| ReDoc | `/api/v1/redoc` | All | Public |
| Static documentation | `docs.inspectwp.com/api` | Production | Public |

## 8.2 Production Configuration

| Surface | Production Behaviour |
|---------|---------------------|
| `/openapi.json` | Served, cached, unauthenticated |
| `/redoc` | Served — read-only reference |
| `/docs` | **Disabled** |

Swagger UI is disabled in production because it is an interactive request console. In a security product, a page that lets a visitor compose authenticated requests against production is an unnecessary attack surface, and it invites confusion between exploration and real operations against real customer data.

ReDoc is a static renderer with no request capability, so it remains available.

## 8.3 Administrator Operations Are Documented but Marked

`/admin` operations appear in the schema. Hiding them would be security through obscurity, and their existence is not sensitive — their authorization is what matters.

They carry an explicit marker:

```yaml
/admin/users:
  get:
    operationId: listUsersAdmin
    tags: [Administration]
    summary: List all accounts
    description: |
      Administrator only. Returns every account on the platform.

      Administrator access does not extend to tenant security data.
      Projects, websites, scans, findings, and reports remain accessible
      only to their owner.
    x-required-role: administrator
```

The second paragraph is a scope statement worth publishing. `AUTHENTICATION.md` §13.1 confines administrator capability to platform configuration, and stating that in the public schema is a meaningful assurance to customers evaluating the platform.

## 8.4 Caching

```http
GET /api/v1/openapi.json

200 OK
Content-Type: application/json
Cache-Control: public, max-age=3600
ETag: "W/\"openapi-1.4.2\""
```

The `ETag` incorporates the release identifier, so a consumer can detect a contract change with a conditional request rather than diffing the document.

---

# 9. Contract Validation

This is the mechanism that makes the API contract enforceable. Everything else in this folder describes what the contract should be; this section is how a violation is caught before it reaches a consumer.

## 9.1 The Committed Baseline

The generated document is committed to the repository:

```
docs/04_API/schema/
    openapi.v1.json          ← committed baseline
    openapi.v1.checksum      ← SHA-256 of the baseline
```

On every build, CI regenerates the document from the running application and diffs it against the baseline.

## 9.2 Diff Classification

| Diff | CI Result | Required Action |
|------|-----------|-----------------|
| Added operation | Pass | Changelog entry |
| Added optional request field | Pass | Changelog entry |
| Added response field | Pass | Changelog entry |
| Added enum member | Pass | Changelog entry |
| Added error response | Pass | Changelog entry |
| Description or example change | Pass | None |
| Removed operation | **Fail** | `VERSIONING.md` §5 |
| Removed response field | **Fail** | `VERSIONING.md` §5 |
| Renamed field | **Fail** | `VERSIONING.md` §5 |
| Changed field type | **Fail** | `VERSIONING.md` §5 |
| Removed enum member | **Fail** | `VERSIONING.md` §5 |
| New required request field | **Fail** | `VERSIONING.md` §5 |
| Tightened validation | **Fail** | `VERSIONING.md` §5 |
| Changed success status code | **Fail** | `VERSIONING.md` §5 |
| Changed `operationId` | **Fail** | SDK-breaking |
| Removed security requirement | **Fail** | Security review |
| Added security requirement | **Fail** | Breaks existing callers |

A failing diff is not overridden. It is either reverted, or it proceeds through the breaking-change process in `VERSIONING.md` §5.2, which requires an ADR and a migration guide. Updating the baseline is the last step of that process, never a way around it.

## 9.3 Why This Matters More Than Any Other Test

`VERSIONING.md` §5 defines breaking changes precisely, but definitions do not prevent anything. Most breaking changes are accidental: a Pydantic field renamed during a refactor, an `Optional` removed, a status code changed while fixing something adjacent. None of these look like a breaking change in a diff of the application code.

The schema diff is the only mechanism in this documentation set that catches them mechanically. It converts "did we break the API?" from a question a reviewer might think to ask into a build failure that cannot be missed.

## 9.4 Additional Validation

| Check | Tool | Failure Condition |
|-------|------|-------------------|
| Document validity | OpenAPI 3.1 validator | Document is invalid |
| Style conformance | Linter with project rules | Missing `operationId`, `summary`, examples, or error responses |
| Example validity | Schema validator | An example does not validate against its schema |
| Response conformance | Contract tests | A live response does not match its declared schema |
| Error code coverage | Custom check | An error code appears in a response but not in `ERROR_HANDLING.md` §8 |
| Documentation coverage | Custom check | An operation exists in the schema but not in a `04_API` document |
| Enum coverage | Custom check | An enum member exists in code but not in `API_GUIDELINES.md` §8.3 |
| Security declaration | Custom check | An operation has neither inherited nor explicit `security` |
| Catalog agreement | Custom check | The rule catalog disagrees with `../02_SCANNER/SCANNER_CATALOG.md` §7 |

The documentation coverage check is what enforces Documentation-First Development at the API boundary. `ADR-018` requires specifications before implementation, and this check makes an undocumented route a build failure rather than a review oversight — which is what `README.md` §11 means by "a route that exists in code but not in this folder is a defect".

## 9.5 Response Conformance Testing

Contract tests assert that live responses match the schema:

```
API test suite executes an operation
            │
            ▼
Capture the actual response
            │
            ▼
Validate against the declared schema for that status
            │
            ▼
Mismatch → fail
```

This catches the drift that a schema diff cannot: a schema that is correct but an implementation that does not honour it. A field declared non-nullable that returns `null`, or a documented `202` that actually returns `201`.

Both directions are needed. The diff protects consumers from unintended contract changes; conformance testing protects them from a contract that was never true.

---

# 10. SDK Generation

## 10.1 Planned Clients

| Language | Phase | Purpose |
|----------|:-----:|---------|
| TypeScript | 1 | Frontend API client, generated types |
| Python | 2 | Public API client, CI integrations |
| PHP | 2 | WordPress plugin |

## 10.2 Frontend Types Are Generated, Not Written

The Next.js frontend consumes TypeScript types generated from the schema. Hand-written types drift from the API, and the drift is discovered at runtime by a user.

Generation is part of the build, so a schema change surfaces as a compile error in the frontend rather than as a broken page.

## 10.3 Requirements for Generated Clients

| Requirement | Reason |
|-------------|--------|
| Unknown response fields ignored | `VERSIONING.md` §4.1; a strict deserializer breaks on additive change |
| Unknown enum members preserved, not rejected | Same; enums are open sets |
| Unknown error codes fall back to `category` | `ERROR_HANDLING.md` §11.2 |
| Automatic refresh on `token_expired`, once | `AUTHENTICATION.md` §16.1 |
| `Retry-After` honoured exactly | `RATE_LIMITING.md` §11.1 |
| Retry only `safe` errors | `ERROR_HANDLING.md` §7 |
| `Idempotency-Key` generated for retried `POST` | `API_GUIDELINES.md` §9 |
| Cursor pagination exposed as an iterator | `PAGINATION.md` §10 |
| Cursors treated as opaque | `PAGINATION.md` §7.3 |
| `request_id` surfaced on every error | `ERROR_HANDLING.md` §10.3 |

The first two matter most. A generated client that throws on an unrecognized enum member will break the first time a new `scan_status` is added — a change `VERSIONING.md` §4 explicitly permits within a major version. Configuring the generator for tolerance is what makes additive evolution safe in practice rather than only in policy.

## 10.4 Mock Servers

The schema, with its examples, drives a mock server for frontend development and integration testing. This is a direct return on the mandatory-examples rule in §6.2: realistic examples produce a usable mock, and placeholder examples produce a mock that teaches nothing.

---

# 11. Maintenance

## 11.1 Change Sequence

```
Contract change proposed
        │
        ▼
Update the 04_API resource document
        │
        ▼
Architecture review
        │
        ▼
Update Pydantic schemas and routes
        │
        ▼
Regenerate the schema
        │
        ▼
CI diff against the baseline
        │
   ┌────┴─────┐
   │          │
additive   breaking
   │          │
   ▼          ▼
Update    VERSIONING.md §5
baseline  process: ADR,
+ changelog  migration guide,
   │       version decision
   ▼
Merge
```

## 11.2 Ownership

| Artifact | Owner |
|----------|-------|
| `04_API` markdown | Backend Engineering, architecture review |
| Pydantic schemas | Backend Engineering |
| Committed baseline | Backend Engineering, updated only through §11.1 |
| Linter rules | Backend Engineering |
| Changelog | Backend Engineering |
| Generated SDKs | Owning team per language |

## 11.3 Review Checklist

```
☐ operationId present, stable, and correctly patterned
☐ summary and description present and accurate
☐ Exactly one tag
☐ security inherited or explicitly []
☐ Every parameter declared and described
☐ Request body schema with at least one realistic example
☐ Every reachable status code declared
☐ Error responses name their error codes
☐ Response headers declared where applicable
☐ Shared components referenced, not duplicated
☐ Enumerations referenced, not inlined
☐ Nullable fields typed as unions and marked required
☐ Examples validate against their schemas
☐ Schema diff reviewed and classified
☐ Changelog entry written
☐ TRACEABILITY_MATRIX.md API Coverage Matrix updated
```

---

# 12. Summary

The OpenAPI document is the machine-readable projection of the contract specified in this folder. It is generated by FastAPI, but generation alone does not produce a contract: authored operation identifiers, mandatory realistic examples, complete error responses, shared enumerations, and discriminated unions for polymorphic payloads are all added deliberately.

The markdown and the schema stand in a fixed relationship. The markdown is human-authoritative and carries intent — why cross-tenant access returns `404`, why a finding cannot be self-declared resolved, why `null` must never render as `0`. The schema is machine-authoritative and carries shapes, types, and status codes. The schema must never contradict the markdown, and when it does, one of the two is a defect.

OpenAPI 3.1 is used specifically because `null` and absent must be distinguishable: a queued scan returns a `null` score, and a client that renders it as zero shows a false security alarm on a scan that never ran. That distinction runs through the whole API, and 3.0's `nullable` extension cannot express it correctly.

The most consequential section is contract validation. The generated document is committed as a baseline and diffed on every build, with additive changes passing and removals, renames, type changes, and tightened validation failing. Most breaking changes are accidental — a field renamed in a refactor, an `Optional` dropped — and none of them look like a breaking change in a code diff. The baseline diff is the only mechanism here that catches them mechanically, and paired with response conformance testing it protects consumers in both directions: from contract changes nobody intended, and from a contract that was never true.

---

# 13. Related Documents

- `README.md`
- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `VERSIONING.md`
- `WEBHOOKS.md`
- All resource documents in this folder
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/TRACEABILITY_MATRIX.md`
- `../09_TESTING/`
- `../10_DEPLOYMENT/`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial OpenAPI generation, publication & contract validation specification |
