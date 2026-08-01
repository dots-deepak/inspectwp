# InspectWP - API Documentation

**Project:** InspectWP  
**Document:** API Documentation Overview  
**Folder:** `docs/04_API`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines the complete HTTP contract of InspectWP.

The API is the only interface through which the Next.js frontend, future WordPress plugin, future Public API consumers, and internal tooling interact with the platform. Every capability described in `01_PRD.md` — registering an account, organizing websites into projects, executing passive security scans, reading findings, downloading reports, consuming Knowledge Base guidance — is reachable exclusively through the endpoints documented here.

The API documentation exists because InspectWP follows Documentation-First Development (`ADR-018`). The contract is designed, reviewed, and agreed before a single FastAPI route is implemented. This ordering prevents three recurring failures in SaaS products:

1. Endpoints that leak internal database structure to clients.
2. Inconsistent conventions across resources, forcing every frontend feature to relearn the API.
3. Breaking changes shipped accidentally, because nobody wrote down what the contract promised.

This folder is the authoritative answer to *what the API promises*. The generated OpenAPI document (see `openapi.md`) is the machine-readable projection of these promises, not a replacement for them.

---

# 2. Scope

## In Scope

This folder documents:

- The REST conventions every endpoint must obey
- Authentication, token lifecycle, and authorization rules
- The uniform error model and complete error code registry
- Pagination, filtering, sorting, and search semantics
- Rate limiting tiers, headers, and quota behaviour
- API versioning, deprecation, and sunset policy
- Webhook delivery, signing, and retry semantics (Phase 2)
- Endpoint-by-endpoint specifications for every Phase 1 resource
- The OpenAPI generation, publication, and validation workflow

## Out of Scope

This folder deliberately does **not** document:

| Concern | Authoritative Document |
|---------|------------------------|
| Business entities and their lifecycle | `../01_ARCHITECTURE/DATA_MODEL.md` |
| Physical tables, columns, and indexes | `../03_DATABASE/DATABASE_SCHEMA.md` |
| How security checks detect issues | `../02_SCANNER/RULE_ENGINE.md` |
| What a security issue means and how to fix it | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` |
| Frontend components and screens | `../05_FRONTEND/` |
| AI prompt construction and provider selection | `../06_AI/` |
| Report rendering and templating | `../07_REPORTS/` |
| Deployment topology and Nginx configuration | `../10_DEPLOYMENT/` |

The API layer *exposes* these subsystems. It never redefines them.

---

# 3. Position in the Architecture

The API is the second of the six layers defined in `../01_ARCHITECTURE/ARCHITECTURE.md` §4. It sits between the Presentation Layer and the Business Layer and owns no business rules of its own.

```
                        Client
        (Next.js · WordPress Plugin · Public API · CLI)
                           │
                           │  HTTPS · JSON · Bearer JWT
                           ▼
              ┌─────────────────────────────┐
              │        API Layer            │
              │                             │
              │  Routing                    │
              │  Request Validation         │
              │  Authentication             │
              │  Authorization              │
              │  Serialization              │
              │  Pagination / Filtering     │
              │  Rate Limiting              │
              │  Error Translation          │
              └─────────────────────────────┘
                           │
                           ▼
                     Service Layer
                           │
                           ▼
                   Repository Layer
                           │
                           ▼
                  PostgreSQL · Redis
```

The dependency rules from `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §10 apply without exception:

```
Allowed

API  →  Service  →  Repository  →  Database


Forbidden

API  →  Database

API  →  Scanner

Scanner  →  API
```

An API route handler contains no SQL, no business rules, and no scanner invocation. It validates a request, delegates to exactly one service method, and serializes the result. Everything in this folder is written on that assumption.

---

# 4. Folder Structure

```
docs/04_API/

├── README.md                    ← this document
│
│   ── Cross-cutting contracts ──
├── API_GUIDELINES.md
├── AUTHENTICATION.md
├── ERROR_HANDLING.md
├── PAGINATION.md
├── FILTERING_AND_SORTING.md
├── RATE_LIMITING.md
├── VERSIONING.md
├── WEBHOOKS.md
│
│   ── Resource specifications ──
├── users.md
├── profile.md
├── projects.md
├── websites.md
├── scans.md
├── findings.md
├── reports.md
├── knowledge_base.md
│
│   ── Machine-readable contract ──
└── openapi.md
```

The folder is split into three tiers on purpose.

**Cross-cutting contracts** describe behaviour that every endpoint inherits. They are written once so that resource documents never restate them. When `findings.md` says a collection is paginated, it means exactly what `PAGINATION.md` defines — no more, no less.

**Resource specifications** describe one domain resource each, mirroring the entity documents in `../03_DATABASE/`. Each resource document owns its representation, its endpoints, its authorization rules, and its resource-specific error codes.

**The machine-readable contract** describes how the human documentation becomes an OpenAPI 3.1 document, and what guarantees that generated document carries.

---

# 5. Document Index

| Document | Defines | Primary Audience |
|----------|---------|------------------|
| `API_GUIDELINES.md` | REST conventions, request/response envelope, headers, idempotency, HTTP status usage | All engineers |
| `AUTHENTICATION.md` | Registration, login, JWT access and refresh tokens, session lifecycle, role model, authorization enforcement | Backend, Frontend, Security |
| `ERROR_HANDLING.md` | Uniform error object, error categories, complete error code registry, retry guidance | All engineers |
| `PAGINATION.md` | Cursor pagination contract, cursor encoding, page metadata, limits | Backend, Frontend |
| `FILTERING_AND_SORTING.md` | Filter grammar, comparison operators, sortable fields, free-text search | Backend, Frontend |
| `RATE_LIMITING.md` | Rate limit buckets, headers, scan quotas, abuse protection | Backend, Security, SRE |
| `VERSIONING.md` | Version scheme, additive-change policy, deprecation and sunset process | All engineers, API consumers |
| `WEBHOOKS.md` | Event catalog, payload envelope, HMAC signing, retry and replay (Phase 2) | Backend, Integrations |
| `users.md` | Account lifecycle, credentials, email verification, administrator user management | Backend, Frontend |
| `profile.md` | The `/profile` singleton: preferences, localization, appearance, notifications | Backend, Frontend |
| `projects.md` | Project CRUD, archival, project-level summary and statistics | Backend, Frontend |
| `websites.md` | Website registration, URL normalization, ownership verification, website security overview | Backend, Frontend |
| `scans.md` | Scan Session creation, status polling, cancellation, history, comparison, verification scans | Backend, Frontend |
| `findings.md` | Finding Instance retrieval, evidence, lifecycle transitions, false-positive handling | Backend, Frontend |
| `reports.md` | Report generation, status, download, sharing | Backend, Frontend |
| `knowledge_base.md` | Security Check catalog and versioned Knowledge Base article retrieval | Backend, Frontend, Content |
| `openapi.md` | OpenAPI 3.1 generation, tagging, schema naming, publication, CI contract validation | Backend, QA, DX |

---

# 6. Design Principles

Every endpoint in InspectWP is designed against nine principles. These are not stylistic preferences; each one exists to protect a decision recorded elsewhere in the architecture.

## 6.1 Resource-Oriented

The API exposes nouns from `../01_ARCHITECTURE/DATA_MODEL.md`, not verbs from the codebase. A client creates a Scan Session; it does not "run the scanner". This keeps the HTTP surface stable while the Scanner Layer evolves behind it.

## 6.2 Predictable Before Clever

Identical problems receive identical solutions across resources. Pagination looks the same on `/findings` as on `/scans`. Filtering uses one grammar everywhere. A developer who learns one resource has learned all of them.

## 6.3 Immutability Is Visible in the Contract

`ADR-010` makes completed Scan Sessions and Finding Instances immutable. The API enforces this at the HTTP layer: there is no `PATCH /scans/{scan_id}` that alters results, and no endpoint that rewrites evidence. The only mutable aspect of a finding is its remediation lifecycle status, and that is expressed as an explicit transition endpoint rather than a general-purpose update.

## 6.4 Detection and Explanation Stay Separate

Per `ADR-008` and `ADR-009`, a Finding Instance carries evidence and a Knowledge Base reference — never the description or the remediation text. Clients that need explanations resolve them through `knowledge_base.md`. The API never denormalizes Knowledge Base prose into finding payloads, because doing so would silently break historical accuracy when articles are revised.

## 6.5 Passive by Contract

`ADR-006` restricts InspectWP to passive analysis. The API exposes no parameter, flag, or endpoint that could initiate exploitation, credential testing, brute force, or destructive probing. There is deliberately no "aggressive mode". Scan intensity is not a client-tunable dimension.

## 6.6 Ownership Is Enforced, Not Assumed

Ownership flows `User → Project → Website → Scan Session → Finding Instance`. Every endpoint that accepts an identifier re-derives ownership from the authenticated principal on every request. UUID primary keys (`ADR-005`) make identifiers unguessable, but unguessable is not a permission model. Cross-tenant access attempts return `404 Not Found` rather than `403 Forbidden`, so the API never confirms the existence of another tenant's resources.

## 6.7 Errors Are Part of the Product

An error response is a documented, versioned part of the contract with a stable machine-readable code, a human-readable message, and a correlation identifier. Stack traces never reach clients (`../01_ARCHITECTURE/ARCHITECTURE.md` §16).

## 6.8 Every Response Is Bounded

No endpoint returns an unbounded collection. Pagination is mandatory, limits are capped, and expensive aggregations are either precomputed or explicitly opted into. This is what makes the performance targets in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 achievable.

## 6.9 Additive Evolution

New optional fields, new endpoints, and new enum members are shipped inside the current major version. Removals and semantic changes require a new major version and the deprecation process in `VERSIONING.md`. Clients are entitled to ignore fields they do not recognize.

---

# 7. API Surface Overview

The complete Phase 1 surface, rooted at `/api/v1`:

```
/api/v1

├── /auth
│   ├── POST   /register
│   ├── POST   /login
│   ├── POST   /refresh
│   ├── POST   /logout
│   ├── POST   /password/forgot
│   ├── POST   /password/reset
│   ├── POST   /email/verify
│   └── POST   /email/resend
│
├── /users
│   ├── GET    /me
│   ├── PATCH  /me
│   ├── POST   /me/password
│   └── DELETE /me
│
├── /profile
│   ├── GET    /
│   ├── PATCH  /
│   └── POST   /reset
│
├── /projects
│   ├── GET    /
│   ├── POST   /
│   ├── GET    /{project_id}
│   ├── PATCH  /{project_id}
│   ├── PUT    /{project_id}
│   ├── DELETE /{project_id}
│   ├── POST   /{project_id}/archive
│   ├── POST   /{project_id}/restore
│   ├── GET    /{project_id}/websites
│   ├── GET    /{project_id}/summary
│   └── GET    /{project_id}/statistics
│
├── /websites
│   ├── GET    /
│   ├── POST   /
│   ├── GET    /{website_id}
│   ├── PATCH  /{website_id}
│   ├── PUT    /{website_id}
│   ├── DELETE /{website_id}
│   ├── POST   /{website_id}/archive
│   ├── POST   /{website_id}/restore
│   ├── GET    /{website_id}/verification
│   ├── POST   /{website_id}/verification
│   ├── POST   /{website_id}/verification/check
│   ├── GET    /{website_id}/overview
│   ├── GET    /{website_id}/scans
│   ├── GET    /{website_id}/findings
│   └── GET    /{website_id}/reports
│
├── /scans
│   ├── GET    /
│   ├── POST   /
│   ├── GET    /{scan_id}
│   ├── GET    /{scan_id}/status
│   ├── POST   /{scan_id}/cancel
│   ├── GET    /{scan_id}/findings
│   ├── GET    /{scan_id}/artifact
│   ├── GET    /{scan_id}/summary
│   ├── GET    /{scan_id}/reports
│   ├── POST   /{scan_id}/reports
│   └── GET    /{scan_id}/comparison
│
├── /findings
│   ├── GET    /
│   ├── GET    /{finding_id}
│   ├── GET    /{finding_id}/evidence
│   ├── GET    /{finding_id}/guidance
│   ├── POST   /{finding_id}/status
│   ├── POST   /{finding_id}/false-positive
│   └── POST   /{finding_id}/verify
│
├── /reports
│   ├── GET    /
│   ├── GET    /{report_id}
│   ├── GET    /{report_id}/download
│   ├── POST   /{report_id}/regenerate
│   └── DELETE /{report_id}
│
├── /security-checks
│   ├── GET    /
│   └── GET    /{rule_id}
│
├── /knowledge-base
│   ├── GET    /
│   ├── GET    /{kb_id}
│   ├── GET    /{kb_id}/versions
│   └── GET    /{kb_id}/versions/{version}
│
└── /system
    ├── GET    /health
    ├── GET    /ready
    └── GET    /version
```

Administrator-only endpoints are namespaced under `/api/v1/admin` and documented within the resource document they administer.

---

# 8. Canonical Terminology

The API reuses the vocabulary of the Data Model exactly. This table is the mapping every resource document assumes.

| Domain Entity | API Resource | Path Segment | Database Table |
|---------------|--------------|--------------|----------------|
| User | User | `/users` | `users` |
| Profile | Profile (singleton) | `/profile` | `profiles` |
| Project | Project | `/projects` | `projects` |
| Website | Website | `/websites` | `websites` |
| Scan Session | Scan | `/scans` | `scan_sessions` |
| Finding | Finding | `/findings` | `finding_instances` |
| Security Check | Security Check | `/security-checks` | `security_checks` |
| Knowledge Base Entry | Knowledge Base Article | `/knowledge-base` | `knowledge_base` |
| Scan Artifact | Scan Artifact (sub-resource) | `/scans/{id}/artifact` | JSONB on `scan_sessions` |
| Report | Report | `/reports` | `reports` |

Two naming notes deserve explanation, because a reader comparing documents will notice them.

**`/scans` rather than `/scan-sessions`.** The path is shortened for ergonomics; the resource is unambiguously the Scan Session entity, the payload field is `scan_id`, and the persisted table remains `scan_sessions`. Nothing about the entity is renamed.

**Plural collections.** `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §19 mandates plural REST collections. The API Coverage Matrix in `../02_SCANNER/TRACEABILITY_MATRIX.md` §9 was written earlier using singular shorthand (`POST /scan`, `GET /report/{id}`). Those entries refer to the same operations under their canonical plural paths:

| Traceability Matrix Shorthand | Canonical Path |
|-------------------------------|----------------|
| `POST /scan` | `POST /api/v1/scans` |
| `POST /scan/{id}/verify` | `POST /api/v1/scans` with `scan_type: verification_scan` |
| `GET /scans` | `GET /api/v1/scans` |
| `GET /findings` | `GET /api/v1/findings` |
| `GET /report/{id}` | `GET /api/v1/reports/{report_id}` |

The Security Traceability Matrix is a living document and should be updated to the canonical paths as endpoints reach implementation.

---

# 9. Reading Order

For an engineer joining the project, the documents are best read in dependency order rather than alphabetically.

```
1.  API_GUIDELINES.md        ← conventions everything else assumes
        │
2.  AUTHENTICATION.md        ← how a request acquires an identity
        │
3.  ERROR_HANDLING.md        ← how failure is expressed
        │
4.  PAGINATION.md
5.  FILTERING_AND_SORTING.md ← how collections are traversed
        │
6.  RATE_LIMITING.md
7.  VERSIONING.md            ← operational and lifecycle guarantees
        │
8.  Resource documents       ← users → profile → projects → websites
                                → scans → findings → reports
                                → knowledge_base
        │
9.  WEBHOOKS.md              ← Phase 2 outbound contract
        │
10. openapi.md               ← how all of the above is published
```

Resource documents are ordered by ownership depth. Reading `scans.md` before `websites.md` will leave questions about verification gating unanswered.

---

# 10. Related Documents

Outside this folder, the API contract is constrained by:

| Document | Constraint It Imposes |
|----------|-----------------------|
| `../00_OVERVIEW/01_PRD.md` | Functional requirements, user roles, risk levels, acceptance criteria |
| `../00_OVERVIEW/02_ROADMAP.md` | Which capabilities belong to Phase 1 versus later phases |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | Layer boundaries, error categories, logging fields, security principles |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | API flow, scan lifecycle, finding lifecycle, background job flow |
| `../01_ARCHITECTURE/DECISIONS.md` | ADR-005 UUID keys, ADR-006 passive scanning, ADR-008/009 Knowledge Base separation, ADR-010 immutability, ADR-012 scan types, ADR-013 finding lifecycle, ADR-015 AI abstraction, ADR-017 JWT |
| `../01_ARCHITECTURE/DATA_MODEL.md` | Entities, cardinality, ownership rules, business rules, domain events |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | Layer responsibilities, dependency rules, API standards, performance targets |
| `../03_DATABASE/*.md` | Field-level semantics, enum values, index strategy, audit events |
| `../02_SCANNER/RULE_ENGINE.md` | Scan types, confidence levels, evidence requirements, Scan Artifact contents |
| `../02_SCANNER/SCANNER_CATALOG.md` | Rule identifiers, categories, severity defaults |
| `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` | Knowledge Base article structure and versioning |
| `../02_SCANNER/TRACEABILITY_MATRIX.md` | Required API coverage per feature before release |

---

# 11. Change Management

The API contract changes through documentation, in this order:

```
Proposed change
      │
      ▼
Update the relevant 04_API document
      │
      ▼
Architecture review
      │
      ▼
Update TRACEABILITY_MATRIX.md API Coverage Matrix
      │
      ▼
Implement route · schema · service
      │
      ▼
Regenerate and validate OpenAPI (openapi.md)
      │
      ▼
Contract tests pass
      │
      ▼
Release
```

Three rules govern this process:

**Documentation precedes implementation.** A route that exists in code but not in this folder is a defect, not a feature.

**Breaking changes require a version decision.** If a change would break a conforming client, `VERSIONING.md` §5 applies before any code is written.

**Every document carries a Version History table.** Amendments append a row; they never silently rewrite history. This mirrors the ADR discipline in `../01_ARCHITECTURE/DECISIONS.md`.

---

# 12. Summary

The `04_API` folder is the HTTP contract of InspectWP.

It defines a resource-oriented, uniformly structured, cursor-paginated JSON API secured by JWT authentication, protected by tiered rate limiting, and evolved through additive, explicitly versioned change. Cross-cutting documents establish the conventions once; resource documents specify each endpoint against those conventions; `openapi.md` explains how the whole contract is published in machine-readable form.

The folder preserves the platform's core architectural commitments at the network boundary: passive-only scanning, immutable scan history, evidence separated from explanation, Knowledge Base separated from detection logic, and ownership enforced on every request. Any proposed endpoint that cannot satisfy those commitments is a design error rather than a documentation gap.

---

# 13. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Documentation Overview |
