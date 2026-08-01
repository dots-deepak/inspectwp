# InspectWP - Security Architecture

**Project:** InspectWP  
**Document:** Security Architecture  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document establishes the security frame every other document in this folder references: the trust boundaries, the threat model, the layered controls, and the structural enforcement points.

`../01_ARCHITECTURE/ARCHITECTURE.md` §16 lists eight security principles — never trust user input, always validate URLs, never expose stack traces, encrypt sensitive data, store secrets securely, use JWT securely, hash passwords, protect against rate abuse. This document explains what each defends against and where the defence lives.

The threat identifiers **T1** through **T10** defined in §6 are used throughout `08_SECURITY`. A control described anywhere in this folder names the threat it answers.

---

# 2. Scope

## In Scope

- Trust boundaries
- The threat model
- Security layers
- Identity flow
- Data flow with security annotations
- Encryption strategy
- Structural enforcement
- Logging and monitoring
- Defence-in-depth mapping

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Control implementation detail | The topic documents in this folder |
| System architecture | `../01_ARCHITECTURE/ARCHITECTURE.md` |
| Data flow without security framing | `../01_ARCHITECTURE/SYSTEM_DESIGN.md` |
| Infrastructure topology | `../10_DEPLOYMENT/` |
| Verification | `VERIFICATION.md` |

---

# 3. Assets

What an attacker would want, ranked by consequence.

| Asset | Why It Matters | Where It Lives |
|-------|---------------|----------------|
| **Finding evidence** | Contains third-party secrets and a working exploit path | `finding_instances.evidence` |
| **Findings across tenants** | A prioritized target list of exploitable websites | `finding_instances` |
| **Report artifacts** | Complete remediation-grade weakness maps | Object storage |
| **Refresh tokens** | Long-lived account access | `auth_sessions`, hashed |
| **Password hashes** | Offline cracking, credential reuse | `users.password_hash` |
| **AI provider keys** | Billable third-party access | Configuration |
| **Database credentials** | Everything above | Configuration |
| **Signing keys** | Token forgery | Configuration |
| **Scan capability itself** | Directing traffic at third parties | The platform |
| **Audit log** | Concealing the above | `audit_events` |

## 3.1 The Top Three Are Customer Data About Third Parties

Finding evidence, cross-tenant findings, and report artifacts describe *other people's* websites. A breach discloses weaknesses belonging to a customer's customer, who never had a relationship with InspectWP and cannot assess the risk.

That asymmetry raises the bar on `PRIVACY.md` §6 redaction and `ENCRYPTION.md` §5 at-rest encryption beyond what a conventional customer-record breach would justify.

## 3.2 Scan Capability Is an Asset

Unusual, and it belongs on the list. An attacker who cannot read anything can still use the platform to generate traffic against a target — `T5` in §6.5.

---

# 4. Trust Boundaries

```
┌───────────────────────────────────────────────────────────────────────┐
│                            UNTRUSTED                                   │
│  Internet · browsers · scanned websites · AI providers · recipients     │
└───────────────────────────────────────────────────────────────────────┘
        │                    ▲                  ▲                ▲
   ① inbound            ④ outbound         ⑤ outbound       ⑦ outbound
        ▼                    │                  │                │
┌───────────────────────────────────────────────────────────────────────┐
│ TB1 · Edge — Nginx                                                     │
│ TLS termination · request size caps · IP-layer rate limiting            │
│ Trusts: nothing.  Establishes: transport integrity                      │
└───────────────────────────────────────────────────────────────────────┘
        │ ② 
        ▼
┌───────────────────────────────────────────────────────────────────────┐
│ TB2 · Application — FastAPI                                            │
│ Authentication · authorization · validation · encoding                  │
│ Trusts: the edge for TLS only.  Establishes: identity and permission    │
└───────────────────────────────────────────────────────────────────────┘
        │ ③                          │                    │
        ▼                            ▼                    ▼
┌──────────────────────┐  ┌──────────────────────┐  ┌──────────────────┐
│ TB3 · Data           │  │ TB4 · Workers        │  │ TB5 · Render     │
│ PostgreSQL · Redis   │  │ Celery               │  │ Chromium         │
│ Role-scoped access   │  │ Outbound egress      │  │ No network       │
│ Trusts: app identity │  │ Trusts: nothing      │  │ Trusts: nothing  │
└──────────────────────┘  └──────────────────────┘  └──────────────────┘
                                    │  ④ ⑤
                                    ▼
                          scanned websites
                          AI providers
```

## 4.1 Boundary Register

| ID | Boundary | Direction | Crossing Control |
|----|----------|-----------|------------------|
| ① | Internet → Edge | Inbound | TLS, size caps, IP rate limit |
| ② | Edge → Application | Inbound | Trusted proxy allowlist for `X-Forwarded-For` |
| ③ | Application → Data | Internal | Role-scoped credentials, TLS, parameterized queries |
| ④ | Worker → Scanned website | **Outbound** | URL validation, DNS re-check, per-domain limits |
| ⑤ | Worker → AI provider | **Outbound** | Redaction, privacy tier ceiling |
| ⑥ | Worker → Chromium | Internal | No network, filesystem restricted, memory capped |
| ⑦ | Platform → Report recipient | **Outbound** | Expiring hashed tokens, access logging |

## 4.2 The Outbound Boundaries Are the Distinctive Ones

Most web applications have one boundary worth modelling: ①. InspectWP has four crossings that leave the platform, and three of them carry customer data or customer-directed traffic.

`④` is the SSRF surface and the amplification surface at once. `⑤` sends findings to a third party. `⑦` sends a complete weakness map to someone with no account.

## 4.3 The Application Trusts the Edge for Exactly One Thing

TB2 trusts TB1 to have terminated TLS. It does not trust it for identity, for rate limiting, or for header integrity.

`../04_API/RATE_LIMITING.md` §4 takes the client IP from the leftmost *trusted* entry in `X-Forwarded-For`, with the trusted proxy set in configuration — because accepting a client-supplied value would let any caller bypass every IP-based limit by fabricating the header.

## 4.4 Middleware Is Not a Boundary

`../05_FRONTEND/ROUTING.md` §7.3 is explicit: Next.js middleware checks for the *presence* of a refresh cookie and cannot read the access token, so it is a navigation optimization rather than an authorization control.

The authorization boundary is TB2 and only TB2. A forged cookie reaches a shell whose every request returns `401`.

---

# 5. Data Flow With Security Annotations

## 5.1 A Scan, End to End

```
User submits a URL
      │  ① validated: scheme, host, port, credentials, length
      │     T1 — SSRF
      ▼
DNS resolution at registration
      │     rejects public hostnames resolving into private space
      │     T1
      ▼
Website stored · status = pending_verification
      │     T5 — cannot be scanned until ownership is proven
      ▼
Ownership verification
      │     redirects followed only within the same registrable domain
      │     T5 — prevents verifying a site you do not control
      ▼
Scan requested
      │  ② six authorization stages · quota · concurrency · per-domain
      │     T4, T5
      ▼
Enqueued to Celery
      │     enqueue after commit, never inside the transaction
      ▼
Worker re-validates DNS
      │  ④ T1 — DNS may have changed since registration
      ▼
Passive HTTP requests to the target
      │     bounded: 14 requests typical, no exploitation, ADR-006
      │     T5
      ▼
Evidence collected
      │     secret-shaped values redacted at capture
      │     T6 — third-party secret disclosure
      ▼
Findings written · immutable
      │     ADR-010
      ▼
AI narrative
      │  ⑤ redaction: domain, identifiers, secrets stripped
      │     T6, and prompt injection from scanned content
      ▼
Report generated
      │     scanned content escaped; Chromium has no network
      │  ⑥ T2 — stored XSS, T1 — SSRF via render
      ▼
Artifact stored
      │     opaque key, encrypted at rest, no List permission
      │     T6
      ▼
Download
      │  ⑦ authenticated, ownership re-resolved, counted, audited
      │     T4
```

## 5.2 Every Stage Has a Named Threat

The annotation is the point. A stage without a threat identifier is a stage nobody has reasoned about, and `README.md` §10.2 requires new threats to be added before their controls.

## 5.3 The Redaction Points Are Sequential and Independent

| Point | Removes | Owner |
|-------|---------|-------|
| Evidence capture | Secret-shaped values | `../04_API/findings.md` §6.5 |
| AI context assembly | Domain, identifiers, secrets again | `../06_AI/PRIVACY.md` §5 |
| Report rendering | Nothing — escapes instead | `../07_REPORTS/HTML_REPORT.md` §10 |
| Log emission | Secrets, tokens, full bodies | `AUDIT_LOGGING.md` §6 |
| Error responses | Stack traces, internals | `../04_API/ERROR_HANDLING.md` §9.2 |
| Telemetry | Prompt bodies, domains | `../06_AI/PRIVACY.md` §9 |

`../06_AI/PRIVACY.md` §5.2 re-checks secret patterns rather than assuming the capture-time pass was complete, because a rule producing evidence in an unanticipated shape would otherwise pass a credential straight through.

---

# 6. Threat Model

Ten threats. Each is referenced by identifier throughout this folder.

## 6.1 T1 — Server-Side Request Forgery

**The platform is induced to make requests to targets the attacker chooses.**

| Vector | Entry Point |
|--------|-------------|
| Website registration | `POST /websites` |
| Verification check | `POST /websites/{id}/verification/check` |
| Webhook endpoint registration | `POST /webhook-subscriptions` (Phase 2) |
| Report rendering | Chromium fetching a resource |
| Avatar URL | `PATCH /profile` |

| Control | Layer | Source |
|---------|-------|--------|
| Scheme, host, port, credential validation | Validation | `../04_API/websites.md` §6.3 |
| DNS resolution rejecting private space | Validation | `../04_API/websites.md` §6.4 |
| Re-validation at scan time | Execution | `../04_API/websites.md` §6.5 |
| Redirects not followed off-domain | Execution | `../04_API/websites.md` §8.6 |
| Chromium with no network access | Render | `../07_REPORTS/PDF_REPORT.md` §4.3 |
| Image optimizer host allowlist | Frontend | `../05_FRONTEND/PERFORMANCE.md` §8.2 |
| Webhook endpoint allowlist, re-checked at delivery | Delivery | `../04_API/WEBHOOKS.md` §9.4 |

**If validation fails**, scan-time re-validation still blocks. **If both fail**, worker egress is network-restricted at the infrastructure layer per `../10_DEPLOYMENT/`.

`INPUT_VALIDATION.md` §6 is the full model.

## 6.2 T2 — Injection of Scanned-Site Content

**Content harvested from a scanned website is executed or interpreted downstream.**

| Destination | Consequence | Control |
|-------------|-------------|---------|
| AI prompt | Narrative corruption | `../06_AI/PROMPTS.md` §7 — four layers |
| Report HTML | Stored XSS in a distributed artifact | `../07_REPORTS/HTML_REPORT.md` §10 — three layers |
| Application viewer | Stored XSS with session context | `../05_FRONTEND/REPORT_PAGE.md` §6.2 |
| Log line | Log injection, forged entries | `AUDIT_LOGGING.md` §6 |
| Download filename | Header injection | `../07_REPORTS/EXPORTS.md` §5.5 |
| PDF render | SSRF via Chromium | `../07_REPORTS/PDF_REPORT.md` §4.3 |

**The bounded consequence matters.** The AI cannot alter findings, severities, or scores — `../06_AI/AI_ARCHITECTURE.md` §13 makes those structurally unwritable — so a successful prompt injection corrupts narrative, not detection. `../06_AI/PROMPTS.md` §7.2 states it precisely.

`XSS.md` §5 traces the stored-XSS chain.

## 6.3 T3 — Credential and Session Theft

**An attacker obtains a token, a password, or a session.**

| Vector | Control |
|--------|---------|
| XSS exfiltrating an access token | Token in memory only, never `localStorage`; `../05_FRONTEND/AUTH_FLOW.md` §3.2 |
| XSS exfiltrating a refresh token | `HttpOnly` cookie, unreadable by script |
| Refresh token replay | Rotation with reuse detection revoking the family; `../04_API/AUTHENTICATION.md` §8.2 |
| Credential stuffing | Per-IP, per-email, and sustained counters; `../04_API/RATE_LIMITING.md` §6.1 |
| Offline hash cracking | Argon2id; `PASSWORD_POLICY.md` §4 |
| Token forgery | HS256 with a 256-bit key from configuration; `JWT.md` §6 |
| Session fixation | Tokens issued only on successful authentication |
| Stolen token escalated to takeover | Password change requires the current password; `../04_API/users.md` §7.3 |

**If a token is stolen**, it expires in fifteen minutes and ownership is still re-resolved per request. **If a refresh token is stolen and used**, the legitimate user's next refresh triggers reuse detection and revokes the family.

## 6.4 T4 — Cross-Tenant Access

**A user reads or modifies another tenant's data.**

| Control | Source |
|---------|--------|
| Ownership re-derived from the database per request | `../04_API/AUTHENTICATION.md` §13.1 |
| Ownership applied as a query predicate, before pagination | `../04_API/PAGINATION.md` §11 |
| `404` rather than `403` for unowned resources | `../04_API/API_GUIDELINES.md` §13.4 |
| UUID primary keys | `ADR-005` |
| Cache keys content-derived, never tenant-derived, and containing no tenant data | `../06_AI/CACHING.md` §6.2 |
| Filters cannot widen visibility | `../04_API/FILTERING_AND_SORTING.md` §3.5 |
| Administrators do not reach tenant data | `../04_API/AUTHENTICATION.md` §13.1 |
| Storage keys disclose nothing | `../07_REPORTS/STORAGE.md` §4.3 |

**The subtlety.** `../06_AI/CACHING.md` §6.2 shares AI output across tenants deliberately, and it is safe only because the cached value contains no customer data — no domain, no identifier. That is why `../06_AI/MODEL_SELECTION.md` §6.2 refuses plan-based model uplift: tenant-dependent output would split the cache and, worse, make cross-tenant reuse unsafe.

`AUTHORIZATION.md` §7 is the full model.

## 6.5 T5 — The Platform as an Attack Amplifier

**InspectWP is used to direct traffic at a website the user does not own.**

| Control | Source |
|---------|--------|
| Ownership verification before production scanning | `../04_API/websites.md` §8.1 |
| Per-domain concurrency: 2 platform-wide, unraisable | `../04_API/RATE_LIMITING.md` §8.3 |
| Per-domain rate: 10 scans per hour, unraisable | Same |
| Per-website serialization | `../04_API/RATE_LIMITING.md` §8.2 |
| Monthly scan quotas | `../04_API/RATE_LIMITING.md` §7.1 |
| Passive-only execution | `ADR-006` |
| No client-tunable scan intensity | `../04_API/scans.md` §5.1 |
| Bounded request count per scan | `../04_API/scans.md` §10.4 — 14 typical |
| Verification check attempt cap | `../04_API/websites.md` §8.6 — 20 per token |

**Why per-user limits are insufficient.** Twenty accounts each scanning `example.com` once satisfies every per-user rule while directing twenty simultaneous scans at one server — and `../03_DATABASE/websites.md` §5 permits different users to monitor the same public website, so this is realistic rather than hypothetical.

The per-domain limit is the only control that addresses it, and `../04_API/RATE_LIMITING.md` §16 names it as the control that discharges the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13.

## 6.6 T6 — Disclosure of Third-Party Secrets Held in Evidence

**Credentials captured as evidence leak from InspectWP.**

| Path | Control |
|------|---------|
| Evidence stored | Redacted at capture; `../04_API/findings.md` §6.5 |
| Evidence to an AI provider | Never sent; `../06_AI/PRIVACY.md` §3.2 |
| Evidence in a log | Never logged; `AUDIT_LOGGING.md` §6 |
| Evidence in a report | Redacted, with the redaction explained |
| Evidence in an error report | Excluded; `../05_FRONTEND/ERROR_BOUNDARIES.md` §9.3 |
| Evidence in a webhook payload | Excluded; `../04_API/WEBHOOKS.md` §5.3 |
| Evidence in telemetry | Excluded; `../06_AI/PRIVACY.md` §9 |
| Artifact at rest | Encrypted; `ENCRYPTION.md` §5 |

**The rule that makes this tractable**: key names are preserved and values are redacted. `DB_PASSWORD=[redacted]` proves the file contained a database credential without InspectWP retaining it — the finding is that the file is reachable, not what it says.

## 6.7 T7 — Enumeration

**An attacker learns what exists.**

| Target | Control |
|--------|---------|
| Users | `404` on cross-tenant; no user lookup endpoint; `../04_API/users.md` §4 |
| Websites, scans, findings, reports | UUID keys; `404` not `403` |
| Report artifacts | Opaque storage keys; no `List` permission |
| Share links | 160-bit tokens, hashed |
| Registered emails | Uniform login, reset, and resend responses |

**One deliberate disclosure.** `../04_API/AUTHENTICATION.md` §6.5 returns `409 email_already_registered` on registration, which confirms existence. The trade is recorded there: a sign-up form that hides existence is unusable, the endpoint is IP rate-limited, and email addresses are not secret in a paid B2B product. Password reset does *not* disclose, because there the honest answer buys nothing.

## 6.8 T8 — Privilege Escalation

**A user gains capability they were not granted.**

| Vector | Control |
|--------|---------|
| Role claim tampering | Role read from a signed token, re-checked against the database |
| Self-promotion | Administrators cannot change their own role; `../04_API/users.md` §10.3 |
| Plan bypass | Quotas enforced in the creation transaction under a row lock |
| Reaching `/admin` | Router-level role dependency; `../04_API/AUTHENTICATION.md` §12.2 |
| Verification bypass | Gated server-side, not by interface state |
| Sharing bypass | Share creation resolves ownership |

## 6.9 T9 — Secret Disclosure

**Platform secrets leak.**

| Path | Control |
|------|---------|
| Source control | Configuration only; `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 |
| Logs | Redacted before the record is constructed; `AUDIT_LOGGING.md` §6.3 |
| Error responses | Fixed body for `500`; `../04_API/ERROR_HANDLING.md` §9.2 |
| Health endpoints | Presence reported, never the value; `../06_AI/PROVIDERS.md` §6.3 |
| Client bundles | No secret reaches the frontend |
| Error aggregator | Excluded; `../05_FRONTEND/ERROR_BOUNDARIES.md` §9.3 |

`SECRETS_MANAGEMENT.md` is the full model.

## 6.10 T10 — Audit Tampering

**An attacker conceals activity.**

| Control | Source |
|---------|--------|
| Append-only audit storage | `AUDIT_LOGGING.md` §8 |
| Hash chaining | `AUDIT_LOGGING.md` §8.3 |
| Application role lacking `UPDATE`/`DELETE` on audit tables | `AUDIT_LOGGING.md` §8.2 |
| Scans, findings, and reports immutable | `ADR-010` |
| Report checksums | `../04_API/reports.md` §9.4 |

## 6.11 Threat Summary

| ID | Threat | Consequence | Controls | Structural |
|----|--------|-------------|---------:|:----------:|
| T1 | SSRF | Internal network access | 7 | Partial |
| T2 | Scanned-content injection | Narrative and artifact compromise | 6 | Partial |
| T3 | Credential theft | Account takeover | 8 | Yes |
| T4 | Cross-tenant access | Mass data disclosure | 8 | Yes |
| T5 | Attack amplification | Third-party harm, reputational | 9 | Yes |
| T6 | Evidence secret disclosure | Third-party credential leak | 8 | Yes |
| T7 | Enumeration | Reconnaissance | 5 | Yes |
| T8 | Privilege escalation | Administrative capability | 6 | Yes |
| T9 | Secret disclosure | Full compromise | 6 | Partial |
| T10 | Audit tampering | Concealment | 5 | Yes |

---

# 7. Security Layers

```
Layer 7 · Verification        tests, scans, reviews          VERIFICATION.md
Layer 6 · Detection           audit, monitoring, alerting    AUDIT_LOGGING.md
Layer 5 · Data                encryption, roles, immutability ENCRYPTION.md
Layer 4 · Application         authz, validation, encoding    AUTHORIZATION.md
Layer 3 · Identity            authentication, sessions       AUTHENTICATION.md
Layer 2 · Interface           headers, CORS, rate limits     HEADERS.md
Layer 1 · Transport           TLS, edge limits               ENCRYPTION.md §4
Layer 0 · Infrastructure      network, containers            ../10_DEPLOYMENT/
```

## 7.1 Layer Coverage per Threat

| Threat | L0 | L1 | L2 | L3 | L4 | L5 | L6 | L7 |
|--------|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|
| T1 SSRF | ✔ | | | | ✔ | | ✔ | ✔ |
| T2 Injection | | | ✔ | | ✔ | | ✔ | ✔ |
| T3 Credentials | | ✔ | ✔ | ✔ | | ✔ | ✔ | ✔ |
| T4 Cross-tenant | | | | ✔ | ✔ | ✔ | ✔ | ✔ |
| T5 Amplification | ✔ | | ✔ | ✔ | ✔ | | ✔ | ✔ |
| T6 Evidence | | ✔ | | | ✔ | ✔ | ✔ | ✔ |
| T7 Enumeration | | | ✔ | ✔ | ✔ | ✔ | | ✔ |
| T8 Escalation | | | | ✔ | ✔ | ✔ | ✔ | ✔ |
| T9 Secrets | ✔ | | | | ✔ | ✔ | ✔ | ✔ |
| T10 Audit | ✔ | | | | | ✔ | ✔ | ✔ |

Every threat is covered at three or more layers. No threat relies on a single layer.

## 7.2 Layer 6 Appears in Every Row

Detection is the only layer that covers all ten threats, and it is the one that survives when a preventive control fails.

`AUDIT_LOGGING.md` §10 specifies the signals. `INCIDENT_RESPONSE.md` §4 depends entirely on them: an incident nobody detects is an incident nobody responds to.

---

# 8. Structural Enforcement

Controls that do not depend on anyone behaving correctly. `README.md` §2.4 explains the preference.

| Control | Mechanism | Threat |
|---------|-----------|--------|
| Unredacted data cannot reach an AI provider | `RedactedPrompt` constructible only by the Redactor | T6 |
| Unvalidated AI output cannot be stored | `ValidatedResponse` constructible only by the Validator | T2 |
| AI cannot write findings, severity, or scores | Fields absent from every AI output schema | T2 |
| Context builders cannot read credential tables | Declared `SOURCES`, statically checked | T6 |
| The API cannot call a provider synchronously | Provider clients absent from the API dependency graph | T1 |
| Filters cannot reach unindexed or unowned columns | Explicit allowlists per resource | T4, T7 |
| Storage cannot be enumerated | `List` permission not granted | T7 |
| Audit records cannot be modified | `UPDATE`/`DELETE` not granted to the application role | T10 |
| Completed scans cannot be modified | No endpoint exists; soft delete forbidden | T10 |
| Chromium cannot reach the network | Launched with networking disabled | T1 |
| Reports cannot be retrieved without authorization | No presigned URLs, and no option to enable them | T4 |
| Tenant data cannot be cached with a tenant key | Cache keys are content-derived by construction | T4 |

## 8.1 Absence Is the Strongest Control

Six entries above are enforced by something *not existing*: a permission not granted, an endpoint not defined, a field not present in a schema, a configuration option not offered.

`../07_REPORTS/EXPORTS.md` §4.4 states the reasoning for one of them — there is no configuration to enable presigned URLs, because an option like that gets switched on for a performance investigation and left on.

## 8.2 The Type-Level Controls Have a Known Limit

`../06_AI/AI_ARCHITECTURE.md` §13.3 says it plainly: `ValidatedResponse` proves validation *ran*, not that the output is true.

Types prevent skipping a check. Only measurement tells you whether the check is good enough, which is why `../06_AI/HALLUCINATION_PREVENTION.md` §11 specifies an ongoing evaluation suite and `VERIFICATION.md` §6 extends the same logic across this folder.

---

# 9. Identity Flow

```
Credentials
      │  Argon2id verification · constant-time · dummy hash on unknown email
      ▼
Access token issued          15 min · HS256 · jti · sid · typ=access
Refresh token issued         30 d sliding · 180 d ceiling · hashed at rest
      │
      ▼
Access token → browser memory only
Refresh token → HttpOnly · Secure · SameSite=Strict · Path=/api/v1/auth
      │
      ▼
Every request
      │  ① signature → ② iss/aud → ③ typ → ④ exp → ⑤ denylist → ⑥ account state
      ▼
Six authorization stages
      │  authenticate → role → email verified → ownership → plan → resource state
      ▼
Service layer
```

## 9.1 Verification Order Is Cost-Ordered

Signature before denylist, denylist before database. `../04_API/AUTHENTICATION.md` §4.4 rejects malformed tokens before spending a Redis lookup, and rejects revoked tokens before spending a query.

## 9.2 `typ` Validation Prevents Refresh-Token Replay

Step ③ rejects any token whose `typ` is not `access`.

Without it, a refresh token — which the browser sends automatically to `/api/v1/auth` — could be presented as an access token to a data endpoint. `JWT.md` §5.4 covers the claim's purpose.

## 9.3 Ownership Is Never in the Token

Stage ④ queries the database. `../04_API/AUTHENTICATION.md` §4.2 explains why: a token minted before a project was archived must not keep granting access to it, and embedding a resource list in a fifteen-minute credential would guarantee exactly that.

## 9.4 The Refresh Cookie Path Is Narrow

`Path=/api/v1/auth` means data endpoints never receive the long-lived credential. A logging misconfiguration on `/findings` cannot capture it, and `SameSite=Strict` means a cross-site request cannot trigger a refresh — which is what removes the need for a CSRF token, per `CSRF.md` §5.

---

# 10. Encryption Strategy

| Data | State | Protection |
|------|-------|------------|
| All client traffic | Transit | TLS 1.3, 1.2 minimum |
| Database connections | Transit | TLS required |
| Redis connections | Transit | TLS in production |
| AI provider calls | Transit | TLS, certificate validated |
| Scan target requests | Transit | TLS validated; failures are findings |
| Database at rest | Rest | Volume encryption |
| Report artifacts | Rest | Server-side AES-256 |
| Backups | Rest | Encrypted, mandatory |
| Passwords | Rest | Argon2id — not encryption |
| Refresh tokens | Rest | SHA-256 hash |
| Share tokens | Rest | SHA-256 hash |
| Verification tokens | Rest | SHA-256 hash |
| Webhook secrets | Rest | SHA-256 hash |

## 10.1 Tokens Are Hashed, Not Encrypted

Four token classes are stored as SHA-256 hashes. Encryption would be wrong: the platform never needs to recover the plaintext, only to verify a presented value.

Hashing means a database disclosure yields nothing usable. `ENCRYPTION.md` §7 covers why fast hashing is correct here and unacceptable for passwords.

## 10.2 Scan Target TLS Failures Are Findings, Not Errors

The one place where a TLS failure is expected output rather than a problem. `../04_API/ERROR_HANDLING.md` §8.7 records `tls_handshake_failed` as a scanner failure, and `../02_SCANNER/SCANNER_CATALOG.md` §7 makes weak TLS a finding.

Certificate validation is still enforced for the platform's own outbound calls to AI providers and webhook endpoints.

---

# 11. Logging and Monitoring

## 11.1 Two Streams

| Stream | Purpose | Mutability | Retention |
|--------|---------|------------|-----------|
| Application logs | Diagnosis | Rotating | 30 days |
| Audit events | Accountability | Append-only, hash-chained | 7 years |

`../01_ARCHITECTURE/ARCHITECTURE.md` §15 specifies application log fields. `AUDIT_LOGGING.md` specifies audit events.

## 11.2 Correlation

Every log line and audit record carries `request_id`, and `../04_API/ERROR_HANDLING.md` §10.3 makes it the entry point to the support workflow. AI jobs inherit it from the scan that triggered them, per `../06_AI/AI_ARCHITECTURE.md` §14.1.

One identifier traverses API, worker, AI, report, and database logs. `INCIDENT_RESPONSE.md` §5 depends on it for scoping.

## 11.3 Security Signals

| Signal | Threat | Alert |
|--------|--------|-------|
| Authentication bucket denials across many IPs | T3 | Credential stuffing |
| Per-email lockouts concentrated | T3 | Targeted attack |
| Refresh reuse detections | T3 | Token theft |
| `ownership_violation` log entries | T4, T7 | Cross-tenant probing |
| `blocked_url_target` rejections | T1 | SSRF probing |
| `target_now_private` scan failures | T1 | DNS rebinding attempt |
| Per-domain queueing on one domain | T5 | Coordinated targeting |
| Gate 4 AI safety hits | T2 | Prompt injection |
| Grounding failure rate rising | T2 | Model or prompt regression |
| Rate limiter fail-open events | All | Unprotected at layer 2 |
| Audit hash chain break | T10 | Tampering or corruption |
| `403` on `/admin` from a non-administrator | T8 | Escalation attempt |

## 11.4 `ownership_violation` Is Logged Even Though the Client Sees `404`

`../04_API/ERROR_HANDLING.md` §9.1 preserves the distinction internally: the client receives `resource_not_found`, and the log records `ownership_violation`.

Cross-tenant probing therefore remains detectable while revealing nothing externally. Collapsing both to `404` in logs would make T4 and T7 invisible.

## 11.5 Fail-Open Events Are Alerted

`../04_API/RATE_LIMITING.md` §3.5 fails open when Redis is unavailable. That is the right availability trade and it leaves layer 2 unprotected.

Every occurrence is logged at `ERROR` and alerted, because a silent fail-open is indistinguishable from having no rate limiting at all.

---

# 12. Architecture Rules

| Rule | Threat |
|------|--------|
| The application trusts the edge for TLS and nothing else | T3 |
| `X-Forwarded-For` is read only from trusted proxies | T5, T3 |
| Middleware is a navigation aid, never authorization | T4 |
| Ownership is re-derived per request, never cached in a token | T4 |
| Cross-tenant access returns `404`, and logs `ownership_violation` | T4, T7 |
| Outbound targets are validated at registration and again at execution | T1 |
| Worker egress is network-restricted at the infrastructure layer | T1 |
| Chromium renders with no network access | T1, T2 |
| Scanned content is escaped at every destination | T2 |
| Report HTML is never rendered inline in the application | T2 |
| Secrets are never sent to any AI provider, self-hosted included | T6 |
| Key names survive redaction; values do not | T6 |
| Per-domain scan limits cannot be raised by any plan | T5 |
| No client-tunable scan intensity exists | T5 |
| Cache keys are content-derived and contain no tenant data | T4 |
| Tokens are hashed at rest, never encrypted | T3 |
| Audit records are append-only and hash-chained | T10 |
| Rate limiting fails open; quota checks fail closed | All |
| Every fail-open event is alerted | All |
| Every threat is covered at three or more layers | All |
| A new threat is documented before its control is built | All |

---

# 13. Summary

This document frames InspectWP's security posture around seven trust boundaries, four of which leave the platform. That is the structural fact that distinguishes this product: a conventional web application models one inbound perimeter, while InspectWP fetches URLs its users supply, sends findings to third-party inference providers, renders attacker-influenced content in a browser, and distributes complete weakness maps to recipients with no account.

Ten threats are enumerated, and each is answered at three or more of the eight layers. The two most distinctive are not in a standard threat catalogue. **T5** treats the platform's own scanning capability as an asset an attacker would want — because twenty accounts each scanning one domain satisfies every per-user limit while directing twenty simultaneous scans at one server, which is why the per-domain concurrency limit no plan can raise is the control that makes the ethical commitment in the Project Vision enforceable rather than aspirational. **T6** treats third-party secrets held in evidence as a first-class asset, because a leak there discloses a customer's customer's credentials to an attacker, and those people never had a relationship with InspectWP.

The design preference is for controls that do not depend on correct behaviour, and six of the twelve structural controls in §8 are enforced by something *not existing* — a permission never granted, an endpoint never defined, a field absent from a schema, a configuration option never offered. `../07_REPORTS/EXPORTS.md` §4.4 gives the reasoning for the sharpest example: presigned URLs have no enabling flag, because a flag like that gets switched on for a performance investigation and left on.

Two honest limits are recorded rather than papered over. Type-level enforcement proves a check ran, not that the check is good enough — which is why measurement and an evaluation suite sit alongside it. And rate limiting deliberately fails open, leaving layer 2 unprotected during a Redis outage, so every fail-open event is alerted: a silent fail-open is indistinguishable from having no rate limiting at all.

---

# 14. Related Documents

- `README.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `JWT.md`
- `PASSWORD_POLICY.md`
- `API_SECURITY.md`
- `RATE_LIMITING.md`
- `INPUT_VALIDATION.md`
- `OUTPUT_ENCODING.md`
- `SQL_INJECTION.md`
- `XSS.md`
- `CSRF.md`
- `HEADERS.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/websites.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/websites.md`
- `../04_API/findings.md`
- `../04_API/WEBHOOKS.md`
- `../05_FRONTEND/AUTH_FLOW.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/PRIVACY.md`
- `../06_AI/PROMPTS.md`
- `../06_AI/CACHING.md`
- `../07_REPORTS/HTML_REPORT.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../07_REPORTS/STORAGE.md`
- `../07_REPORTS/EXPORTS.md`
- `../10_DEPLOYMENT/`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Architecture |
