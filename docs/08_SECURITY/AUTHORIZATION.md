# InspectWP - Authorization Security

**Project:** InspectWP  
**Document:** Authorization Security  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Authentication answers *who is calling*. Authorization answers *what they may do*, and it is where multi-tenant platforms fail most often and most expensively.

`../04_API/AUTHENTICATION.md` §12 and §13 specify the six-stage gate as a contract. This document specifies the model behind it: what ownership means, why it is re-derived rather than cached, why unowned resources return `404` rather than `403`, and why administrators cannot read tenant data.

Primary threats: **T4** cross-tenant access, **T7** enumeration, **T8** privilege escalation.

---

# 2. Scope

## In Scope

- The role model and its boundaries
- Resource ownership and the ownership chain
- The permission model and the six-stage gate
- API authorization mechanics
- Project and website ownership
- Enumeration resistance
- Administrative capability limits
- Phase 2 team roles and their forward constraints

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Establishing identity | `AUTHENTICATION.md` |
| Token claims | `JWT.md` |
| Per-endpoint permission tables | `../04_API/` resource documents |
| Interface gating | `../05_FRONTEND/ROUTING.md` |
| Quota enforcement mechanics | `../04_API/RATE_LIMITING.md` §7 |

---

# 3. Threat Model

| # | Attack | Threat | Section |
|---|--------|--------|---------|
| B1 | Request another tenant's resource by identifier | T4 | §5 |
| B2 | Guess identifiers to find resources that exist | T7 | §8 |
| B3 | Learn that a resource exists from a `403` | T7 | §8.2 |
| B4 | Reach a resource through a nested route without ownership | T4 | §6.3 |
| B5 | Widen a filter to include other tenants' rows | T4 | §9 |
| B6 | Retrieve another tenant's rows through pagination | T4 | §9.3 |
| B7 | Read a report artifact by guessing a storage key | T4, T7 | §10 |
| B8 | Use a premium capability on a free plan | T8 | §7.4 |
| B9 | Change own role | T8 | §11.3 |
| B10 | Reach an administrative route | T8 | §11 |
| B11 | Act on a resource in a state that forbids the action | Integrity | §7.5 |
| B12 | Read tenant data as an administrator | T4, privacy | §11.4 |
| B13 | Obtain another tenant's data from a shared cache | T4 | §12 |

---

# 4. The Role Model

`../00_OVERVIEW/01_PRD.md` §6 defines four roles.

| Role | Scope | Grants |
|------|-------|--------|
| **Guest** | Unauthenticated | Public knowledge base, marketing pages, demo scan |
| **Free User** | Own resources | Full product at free plan limits |
| **Premium User** | Own resources | Full product at premium plan limits |
| **Administrator** | Platform operations | User administration, knowledge base authoring, platform metrics |

## 4.1 Roles Are Coarse; Ownership Is Fine

The role model is intentionally small, because in InspectWP the role almost never decides access. Ownership does.

A Free User and a Premium User have identical *permissions*; they differ in *limits*. A premium user is not allowed to do things a free user cannot — they are allowed to do more of the same things. `../04_API/RATE_LIMITING.md` §7 handles that as quota, not as permission, which keeps the permission model from growing a plan dimension.

The one genuine permission difference in Phase 1: white-label report branding is premium-only, per `../07_REPORTS/BRANDING.md` §4.

## 4.2 Administrator Is Not a Superset — B12

This is the most consequential decision in the document, and the one most likely to be assumed away by a future contributor.

An administrator is **not** a user with more access to tenant data. They have a *different* set of permissions:

| Capability | Free/Premium | Administrator |
|------------|:------------:|:-------------:|
| Own projects, websites, scans, findings, reports | Yes | Yes — their own only |
| Another user's projects, websites, scans, findings | No | **No** |
| Another user's report artifacts | No | **No** |
| List and suspend user accounts | No | Yes |
| Read a user's email and plan | No | Yes |
| Author knowledge base entries | No | Yes |
| Platform-wide aggregate metrics | No | Yes |
| Read AI prompt or response bodies | No | **No** |

`../04_API/AUTHENTICATION.md` §13.1 states the rule: ownership checks apply to administrators exactly as they apply to everyone else.

**Why.** Findings are a catalogue of exploitable weaknesses in third-party websites, and evidence can contain third-party credentials — `SECURITY_ARCHITECTURE.md` §6.6. An administrative account that can read all of it is a single credential whose compromise discloses everything the platform holds. Denying that capability removes the highest-value target on the platform.

**The operational cost, stated honestly.** Support cannot look at a customer's findings to diagnose a complaint. That is a real cost. It is paid deliberately, and mitigated in two ways: `../04_API/ERROR_HANDLING.md` §10.3 makes `request_id` the support entry point, so a diagnosis proceeds from logs rather than from data; and a customer can share a report via `../07_REPORTS/SHARING.md` if they want support to see it. Consent-based access rather than standing access.

**Phase 3 will need break-glass access**, and the constraint is recorded now so it is designed rather than retrofitted: it must require a second administrator's approval, be time-boxed, be audited as a high-severity event, and notify the affected user. Standing read access must never be the answer.

---

# 5. Ownership

## 5.1 The Chain

```
User
  └── Project              owner_id → users.id
        └── Website        project_id → projects.id
              └── Scan Session       website_id → websites.id
                    ├── Finding Instance   scan_session_id → scan_sessions.id
                    └── Report             scan_session_id → scan_sessions.id
                          └── Share Link   report_id → reports.id
```

Every tenant-scoped resource resolves to exactly one user by walking upward. `../03_DATABASE/relationships.md` is the authoritative model.

## 5.2 Ownership Is Derived, Never Stored Redundantly

A finding does not carry an `owner_id`. Its owner is whoever owns the project above it.

Denormalizing ownership onto every table would be faster and is rejected, because a denormalized copy can drift from the authoritative value. Two sources of truth for an authorization decision means eventually two answers, and the wrong one wins somewhere.

Where the join cost matters, the index supports it — `../03_DATABASE/DATABASE_SCHEMA.md` §14 covers the composite indexes. A correctness property is not traded for a query plan.

## 5.3 Ownership Is Re-Derived per Request — B1

Never cached in a token, never carried in a session, never memoized across requests.

`../04_API/AUTHENTICATION.md` §4.2 gives the reason: a token minted before a project was archived must not keep granting access to it. The cost is one query per request; the benefit is that every revocation is immediately effective, which is what makes the fifteen-minute token lifetime in `AUTHENTICATION.md` §5.2 a defensible bound rather than a fifteen-minute window of stale permissions.

## 5.4 Ownership Is a Query Predicate, Not a Post-Filter

The distinction that determines whether B5 and B6 are possible.

```python
# Correct — ownership constrains the query
stmt = (
    select(FindingInstance)
    .join(ScanSession).join(Website).join(Project)
    .where(Project.owner_id == current_user.id)
    .where(FindingInstance.scan_session_id == scan_session_id)
)

# Wrong — ownership filters the result
rows = await session.scalars(select(FindingInstance).where(...))
rows = [r for r in rows if await owns(current_user, r)]   # never do this
```

The wrong form fails three ways. Rows are loaded before the check, so a logging or serialization step could touch them. Pagination counts and cursors are computed over unowned rows, so page sizes become inconsistent and a cursor can encode a foreign row's position — B6. And the check is easy to omit on one code path among many.

`../04_API/PAGINATION.md` §11 requires the predicate form for every listing endpoint.

---

# 6. The Six-Stage Gate

## 6.1 Order

```
① Authenticate                  401 authentication_required
       │                         AUTHENTICATION.md §7
       ▼
② Role                          403 insufficient_permissions
       │                         coarse: is this route in this role's set?
       ▼
③ Email verified                403 email_not_verified
       │                         write operations only
       ▼
④ Ownership                     404 resource_not_found
       │                         B1 · the substantive check
       ▼
⑤ Plan and quota                402 / 429
       │                         business capability and limits
       ▼
⑥ Resource state                409 conflict
       │                         B11 · is this action legal now?
       ▼
Handler
```

## 6.2 Why This Order

Each stage is cheaper than the one after it, and each stage's failure discloses less than the next would.

Stage ② rejects a non-administrator hitting `/admin` without a database lookup. Stage ④ is the expensive one and runs only once cheaper stages pass. Stage ⑥ runs last because "is this scan already running" is meaningless before establishing that the caller may see the scan at all.

**The ordering is also an information-disclosure decision.** If stage ⑥ ran before stage ④, a `409 scan_already_running` would confirm that a scan exists on a website the caller does not own. Ownership must be settled before any state-dependent response is possible.

## 6.3 Nested Routes Verify the Full Chain — B4

`GET /scans/{scan_id}/findings/{finding_id}` must confirm that the finding belongs to the scan **and** that the scan belongs to the caller.

Checking only the outer resource permits a caller who owns scan A to request a finding belonging to scan B by passing B's finding identifier. `../04_API/findings.md` §4.2 requires the finding lookup to be constrained by both identifiers in a single predicate, so a mismatch is indistinguishable from a non-existent finding.

## 6.4 Stage ③ Applies to Writes Only

An unverified user may read what they created during sign-up. They may not create websites, start scans, or generate reports.

`../04_API/AUTHENTICATION.md` §12.3 explains the asymmetry: the verification requirement exists to prevent unverified accounts from consuming resources or directing outbound traffic — a **T5** concern — and blocking reads would serve no security purpose while making the product appear broken.

## 6.5 Stage ⑤ Is Enforced Server-Side Under a Lock

`../04_API/RATE_LIMITING.md` §7.4 evaluates quota inside the creation transaction with a row lock on the counter.

Without the lock, concurrent requests each read a count below the limit and each proceed — B8 by race. A check-then-act quota is not a quota.

---

# 7. Permission Model

## 7.1 Permissions Are Derived, Not Enumerated

There is no permission table. A caller's access to a resource is a function of the role, the ownership chain, the plan, and the resource state.

An explicit permission matrix per resource per role would need every row correct forever, and the failure mode is a missing row that defaults to allow. A derived model has one evaluation path, and its failure mode is that the path is wrong everywhere at once — which is far more likely to be caught by a single test.

## 7.2 Permission Categories

| Category | Determined By | Failure Response |
|----------|--------------|------------------|
| Route access | Role | `403 insufficient_permissions` |
| Resource access | Ownership | `404 resource_not_found` |
| Capability | Plan | `402 plan_upgrade_required` |
| Volume | Quota | `429 quota_exceeded` |
| Legality | Resource state | `409` with a specific code |
| Existence | The contract | `405 method_not_allowed` |

## 7.3 The Sixth Category Is the Immutability Boundary

`ADR-010` makes completed scans and findings immutable. That is enforced by the **absence of endpoints**, not by a permission check.

There is no `PATCH /findings/{id}`. No role can call it, no plan enables it, and no future permission grant can reach it. `../04_API/findings.md` §3 records the consequence carried through the product: the frontend has no "Mark as resolved" control, because `../05_FRONTEND/COMPONENT_GUIDELINES.md` §11.2 forbids an interface control for an action the contract does not support.

An action that cannot be expressed cannot be authorized incorrectly.

## 7.4 Plan Capability Versus Plan Volume — B8

| Kind | Example | Response |
|------|---------|----------|
| Capability | White-label branding | `402 plan_upgrade_required` |
| Volume | Monthly scan count | `429 quota_exceeded` |

Distinguished because the remedies differ: one is an upgrade, the other is waiting or upgrading. `../04_API/ERROR_HANDLING.md` §7 keeps the codes separate so the interface can say the right thing.

## 7.5 Resource State Is an Authorization Input — B11

| Resource | State | Forbidden |
|----------|-------|-----------|
| Website | `pending_verification` | Production scan |
| Website | `unreachable` | Scan until re-checked |
| Scan | `running` | A second scan on the same website |
| Scan | `queued`/`running` | Report generation |
| Scan | `failed` | Report generation |
| Report | `generating` | Download, sharing |
| Share link | `expired`/`revoked` | Access |
| Account | `suspended` | Everything but read and export |

Every one of these is enforced server-side. `../05_FRONTEND/COMPONENT_GUIDELINES.md` §11.2 disables the corresponding controls, and that is presentation — the interface reflects the rule and does not implement it.

---

# 8. Enumeration Resistance

## 8.1 UUID Primary Keys — B2

`ADR-005` chooses UUIDs, and anti-enumeration is one of the stated reasons.

Sequential integers disclose volume and adjacency: `/scans/1041` implies `/scans/1040` exists, and the identifier itself leaks how many scans the platform has run. A UUIDv4 has no neighbours and no ordinal meaning.

**What UUIDs do not do.** They are not an access control. They make guessing infeasible, which reduces the enumeration surface; the ownership check is what denies access. A UUID discovered through a shared link, a browser history, or a support ticket must still fail authorization, and it does.

## 8.2 `404` Rather Than `403` — B3

`../04_API/API_GUIDELINES.md` §13.4 requires `404 resource_not_found` when a resource exists but is not owned by the caller.

A `403` would confirm existence. The response for "no such scan" and "someone else's scan" is byte-identical, so a caller learns nothing about the platform's contents by probing.

**Internally, the distinction is preserved.** `../04_API/ERROR_HANDLING.md` §9.1 logs `ownership_violation` while returning `resource_not_found`. Collapsing both in the log would make cross-tenant probing invisible, and `SECURITY_ARCHITECTURE.md` §11.4 depends on that signal.

**The one place `403` is correct**: role-based route denial. `403 insufficient_permissions` on `/admin/users` discloses nothing — the route's existence is in the public OpenAPI document, and the caller learns only what they already knew, that they are not an administrator.

## 8.3 Uniformity Extends to Timing and Headers

A `404` that arrives in 80 ms for an owned-but-missing resource and 8 ms for an unowned one discloses by latency.

Both paths execute the same query — the ownership predicate is part of it — so a non-existent resource and an unowned resource are literally the same database result: zero rows. Uniformity here is structural rather than something that must be maintained.

---

# 9. Filtering, Sorting, Pagination

## 9.1 Filters Cannot Widen Visibility — B5

`../04_API/FILTERING_AND_SORTING.md` §3.5 states the invariant: a filter narrows a result set that ownership has already bounded. It can never add a row.

Implementation: the ownership predicate is applied first in query construction, and filters compose onto it with `AND`. There is no code path in which a user-supplied filter expression can reach the query's join or `WHERE` structure — only allowlisted columns with typed values, per `SQL_INJECTION.md` §6.

## 9.2 Filter Fields Are Allowlisted

Per resource, per field, with a declared type and operator set.

This serves three purposes at once: it prevents injection, prevents filtering on unindexed columns and the resulting table scans, and prevents filtering on columns that would disclose internal state. `../04_API/FILTERING_AND_SORTING.md` §4 holds the allowlists.

## 9.3 Cursor Pagination and Ownership — B6

`ADR-016` chooses keyset pagination, primarily for correctness over append-only data.

There is an authorization consequence. A cursor encodes a position in an ordered result set. If ownership were applied after the query, a cursor could encode a position derived from another tenant's row, and the next page would be computed relative to data the caller cannot see.

Because ownership is a predicate — §5.4 — the ordered set contains only the caller's rows, so a cursor cannot reference anything else. `../04_API/PAGINATION.md` §7.4 additionally makes cursors opaque and rejects tampered ones outright rather than attempting to interpret them.

---

# 10. Report Artifact Authorization — B7

Report files are the highest-value objects on the platform: a complete, prioritized, evidence-backed weakness map for a website.

| Control | Source |
|---------|--------|
| Every download passes through the API; no direct storage access | `../07_REPORTS/STORAGE.md` §9 |
| No presigned URLs, and no configuration to enable them | `../07_REPORTS/EXPORTS.md` §4.4 |
| Storage keys are opaque and disclose nothing | `../07_REPORTS/STORAGE.md` §4.3 |
| Storage credentials lack `List` | `../07_REPORTS/STORAGE.md` §9.3 |
| Ownership re-resolved on each download | `../04_API/reports.md` §8 |
| Downloads are counted and audited | `AUDIT_LOGGING.md` §5 |

## 10.1 Why No Presigned URLs

A presigned URL is a bearer credential in a string. It appears in browser history, in referrer headers if the page ever links onward, in proxy logs, and in whatever the recipient pastes it into. Once issued it cannot be revoked before expiry.

Routing every download through the API costs bandwidth and buys per-request authorization, immediate revocability, and a complete access record. `../07_REPORTS/EXPORTS.md` §4.4 also refuses to offer a flag for it — a flag like that gets switched on during a performance investigation and left on.

## 10.2 Share Links Are Authorization Without Authentication

`../07_REPORTS/SHARING.md` specifies the only path by which an unauthenticated party reaches tenant data. The controls are correspondingly tight: 160-bit tokens, stored hashed, mandatory expiry, revocable, optionally password-protected, access-logged, and never granting anything beyond the single report they name.

A share link cannot be escalated. It resolves to one report identifier and grants read on that artifact only — no listing, no sibling reports, no scan, no website.

---

# 11. Administrative Authorization

## 11.1 Enforced at the Router — B10

`../04_API/AUTHENTICATION.md` §12.2 attaches the role dependency to the administrative router rather than to individual endpoints.

Per-endpoint decoration means a new endpoint added to the router is unprotected until someone remembers the decorator. Router-level attachment means a new endpoint is protected by default, and the mistake required to expose one is removing something rather than forgetting something.

## 11.2 Administrative Actions Are Audited at Elevated Severity

Every administrative action produces an audit event at `warning` or above, including the target and the reason where one is supplied. `AUDIT_LOGGING.md` §5.4 holds the catalogue.

## 11.3 Self-Modification Is Blocked — B9

`../04_API/users.md` §10.3: an administrator cannot change their own role, suspend themselves, or delete their own account through the administrative endpoints.

This blocks the escalation chain where a compromised administrative session grants itself something further, and it prevents the operational failure where the last administrator removes their own access.

## 11.4 Administrators Cannot Read Tenant Data — B12

§4.2 states the rule and the cost. Restating the enforcement because it is the point most likely to erode: the ownership predicate in §5.4 has no role branch. There is no `if user.is_admin` anywhere in ownership resolution, which means the capability does not exist to be enabled by configuration or by a well-meaning change to a permission check.

`VERIFICATION.md` §8.3 asserts it directly: an administrator requesting another user's finding receives `404`.

---

# 12. Caching and Authorization — B13

`../06_AI/CACHING.md` §6.2 shares AI-generated content across tenants. That is deliberate and it is safe for one reason: the cached value contains no customer data.

| Property | Consequence |
|----------|-------------|
| Cache keys are content-derived | Two tenants with identical inputs share an entry |
| Keys contain no tenant identifier | Nothing to enumerate or target |
| Cached values contain no domain, URL, or identifier | Sharing discloses nothing |
| Redaction happens before the key is computed | An unredacted value cannot be cached |

**The dependency worth naming.** `../06_AI/MODEL_SELECTION.md` §6.2 refuses to give premium plans better models, and one of its reasons is exactly this: tenant-dependent output would split the cache and, more seriously, would make tenant-independent keys incorrect. A plan-based uplift would quietly turn a safe cache into a cross-tenant disclosure.

HTTP caching of API responses is separately forbidden. `HEADERS.md` §7 sets `Cache-Control: no-store` on all authenticated API responses, so no intermediary retains a response that was authorized for one caller.

---

# 13. Phase 2 Team Roles

`../00_OVERVIEW/02_ROADMAP.md` places team collaboration in Phase 2. The forward constraints are recorded now so Phase 1 does not foreclose them.

## 13.1 Anticipated Model

| Role | Scope |
|------|-------|
| Owner | Full control, billing, member management |
| Admin | Full resource control, no billing |
| Member | Create and read within assigned projects |
| Viewer | Read only |

## 13.2 Forward Constraints

| Constraint | Reason |
|------------|--------|
| Ownership resolves to a **team**, not a user | The chain gains a level; it must not gain a second source of truth |
| Team membership is re-derived per request | Same reason as §5.3 |
| Team identifiers never enter a token | A removed member must lose access on the next request |
| Cross-team access returns `404` | `T7` unchanged |
| Immutability is unaffected | No role can edit a finding, ever |
| Viewer cannot trigger a scan | Outbound traffic requires an explicit grant — `T5` |
| Evidence visibility may be role-restricted | Third-party secrets are not automatically team-wide — `T6` |

## 13.3 Why the Chain Extends Rather Than Branches

The migration adds `team_id` to `projects` and resolves ownership through team membership. It does **not** introduce an alternative path in which a project can be owned by either a user or a team.

Two ownership paths means two authorization code paths, and one of them will be missed. A personal account becomes a single-member team, which keeps exactly one resolution path.

---

# 14. Rules

| Rule | Threat |
|------|--------|
| Ownership is derived from the chain, never denormalized | T4 |
| Ownership is re-derived on every request | T4, T8 |
| Ownership is a query predicate, applied before filters and pagination | T4 |
| Nested routes verify the full chain, not the outer resource alone | T4 |
| Unowned resources return `404`, and log `ownership_violation` | T4, T7 |
| Role denial returns `403`; resource denial never does | T7 |
| Administrators are subject to ownership checks without exception | T4, T12 |
| Administrators cannot modify their own role or account | T8 |
| Administrative routes are gated at the router | T8 |
| Filters narrow; they can never widen a result set | T4 |
| Filterable and sortable fields are allowlisted per resource | T4, T7 |
| Quota is enforced inside the transaction under a row lock | T8 |
| Immutability is enforced by absent endpoints, not by permissions | Integrity |
| No interface control exists for an action the contract forbids | Integrity |
| Report downloads always pass through the API | T4 |
| Presigned URLs are not used and cannot be enabled | T4 |
| Cross-tenant cache entries contain no customer data | T4 |
| Authenticated API responses are `no-store` | T4 |
| Team ownership will extend the chain, never branch it | T4 |

---

# 15. Verification

| Assertion | Type |
|-----------|------|
| Every tenant-scoped endpoint returns `404` for a foreign resource | Automated, generated from the route table |
| An administrator receives `404` for a foreign finding | Automated |
| A nested route rejects a finding identifier from a foreign scan | Automated |
| No listing endpoint returns a foreign row under any filter combination | Automated, property-based |
| A cursor from one user's listing is rejected for another user | Automated |
| A tampered cursor is rejected rather than reinterpreted | Automated |
| Concurrent creation at the quota boundary never exceeds the limit | Automated, concurrency test |
| `PATCH`/`PUT`/`DELETE` on scans and findings return `405` | Automated |
| An administrator cannot change their own role | Automated |
| Every route on the administrative router requires the role | Automated, introspection |
| A non-allowlisted filter field is rejected | Automated |
| Authenticated API responses carry `Cache-Control: no-store` | Automated |
| A revoked share link returns `404` | Automated |
| Storage credentials cannot list the bucket | Manual, quarterly |

## 15.1 The Coverage Test Is Generated From the Route Table

Hand-written cross-tenant tests cover the endpoints someone thought of. `VERIFICATION.md` §8.2 enumerates every tenant-scoped route from the FastAPI application and asserts `404` for each with a foreign resource.

A new endpoint is therefore covered the moment it is registered, which is the only way this property stays true as the surface grows.

---

# 16. Summary

Authorization in InspectWP rests on ownership rather than on roles. The role model is deliberately small — four roles, and free versus premium differ in limits rather than permissions — because a coarse role model that never carries the real decision is easier to keep correct than a fine-grained matrix whose failure mode is a missing row that defaults to allow.

Three properties do the work. Ownership is **derived** from the project chain rather than denormalized onto each table, because two sources of truth for an authorization decision eventually give two answers and the wrong one wins somewhere. It is **re-derived per request**, which is what makes the fifteen-minute token lifetime a real bound rather than a window of stale permissions, and what makes every revocation immediately effective. And it is applied as a **query predicate** rather than a post-filter, which is the difference between a system where pagination and filtering are safe by construction and one where they are safe only if every code path remembers to check.

The most consequential decision is that administrators are not a superset of users. An administrator cannot read another tenant's findings, evidence, or reports — there is no role branch in ownership resolution, so the capability does not exist to be switched on. The cost is real: support cannot look at a customer's data to diagnose a complaint, and must work from `request_id` and logs or from a report the customer chooses to share. It is paid deliberately, because findings are a catalogue of exploitable weaknesses containing third-party credentials, and an account that can read all of them is the single highest-value target the platform could offer. Phase 3 break-glass access is constrained in advance — two-person approval, time-boxed, audited, user-notified — so it arrives designed rather than retrofitted.

Two enforcement patterns generalize beyond authorization. Immutability is enforced by endpoints that do not exist rather than by permissions that deny, so no future grant can reach a finding. And administrative gating attaches to the router rather than to each endpoint, so the mistake required to expose a new administrative route is removing something rather than forgetting something. Both replace vigilance with structure, which is the only form of correctness that survives a growing codebase.

---

# 17. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `JWT.md`
- `API_SECURITY.md`
- `SQL_INJECTION.md`
- `HEADERS.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/relationships.md`
- `../03_DATABASE/projects.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../04_API/users.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../06_AI/CACHING.md`
- `../06_AI/MODEL_SELECTION.md`
- `../07_REPORTS/STORAGE.md`
- `../07_REPORTS/SHARING.md`
- `../07_REPORTS/EXPORTS.md`
- `../07_REPORTS/BRANDING.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Authorization Security specification |
