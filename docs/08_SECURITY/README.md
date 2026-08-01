# InspectWP - Security Documentation

**Project:** InspectWP  
**Document:** Security Documentation Overview  
**Folder:** `docs/08_SECURITY`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines how InspectWP secures itself.

`../00_OVERVIEW/00_PROJECT_VISION.md` §8 states the obligation in one word — **Secure**: InspectWP must follow security best practices itself. `ADR-019` makes it a process requirement: every new feature undergoes a security review covering input validation, output encoding, secure secrets handling, authentication, authorization, and logging.

The obligation is heavier here than for a typical SaaS product, for two reasons that recur throughout this folder.

**The product's own data is other people's security intelligence.** A findings database is a catalogue of exploitable weaknesses across thousands of customer websites, and `../04_API/findings.md` §6.5 notes that evidence can contain credentials — an exposed `.env` file is a Critical finding *because* it discloses secrets. A breach of InspectWP would not merely leak customer records; it would hand an attacker a prioritized, evidence-backed target list.

**The product makes outbound requests to attacker-influenced targets and ingests the response.** Most web applications defend an inbound perimeter. InspectWP fetches URLs its users supply, parses what comes back, and feeds that content into prompts, reports, and a headless browser. `SECURITY_ARCHITECTURE.md` §5 treats those outbound boundaries as first-class, because they are where this product's distinctive risk lives.

---

# 2. Security Philosophy

## 2.1 A Security Product That Is Not Secure Has No Argument

InspectWP tells customers their website is missing a `Content-Security-Policy` header. If InspectWP is missing one, the recommendation is not credible.

This is not a rhetorical point. It sets a concrete standard: **InspectWP must pass its own scanner**. `VERIFICATION.md` §4 makes that a release gate — the platform's own domains are scanned by the platform, and an open Critical or High finding against InspectWP's own infrastructure blocks a release.

## 2.2 Security Is Cross-Cutting, Not a Layer

Security does not live in a module. It appears in:

| Surface | Where It Is Specified |
|---------|----------------------|
| Backend services | `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20 |
| API contract | `../04_API/API_GUIDELINES.md` §14, §15 |
| Frontend | `../05_FRONTEND/AUTH_FLOW.md` §3, §13 |
| Scanner | `ADR-006`, `../02_SCANNER/RULE_ENGINE.md` §2 |
| AI layer | `../06_AI/PRIVACY.md`, `../06_AI/HALLUCINATION_PREVENTION.md` |
| Reports | `../07_REPORTS/HTML_REPORT.md` §10, `../07_REPORTS/SHARING.md` |
| Database | `../03_DATABASE/DATABASE_SCHEMA.md` §24 |
| Deployment | `../10_DEPLOYMENT/` |

This folder is the security *view* across all of them. It does not relocate those controls; it states the threat each one answers and how the control is verified.

## 2.3 Defence in Depth, With Named Layers

No single control is trusted. Every significant threat in `SECURITY_ARCHITECTURE.md` §6 is answered by at least two independent controls, and for the three highest-consequence threats — SSRF, cross-tenant access, and credential theft — by at least three.

The discipline that makes this real rather than decorative: for each layer, the documentation states **what remains true if that layer fails**.

## 2.4 Controls That Do Not Depend on Correct Behaviour Are Preferred

A control enforced by a type the compiler checks is stronger than a code-review checklist. A control enforced by an absent database permission is stronger than a query convention.

`../06_AI/AI_ARCHITECTURE.md` §13.2 applies this to the AI layer: providers accept only a `RedactedPrompt` and persistence accepts only a `ValidatedResponse`, and neither type is constructible outside the stage that produces it. `SECURITY_ARCHITECTURE.md` §8 catalogues the structural controls across the platform.

## 2.5 Fail Securely, and Choose Which Way to Fail Deliberately

Failing closed is not universally correct. `../04_API/RATE_LIMITING.md` §3.5 fails *open* when Redis is unavailable — requests proceed — because losing the rate limiter should not take down the API, and edge-layer protection remains. The same document fails *closed* on quota checks, because a quota is a commercial commitment and unlimited scanning during an outage is an ethical risk to scanned websites.

Every fail-mode decision in this folder states which way it fails and why.

## 2.6 The Platform Must Not Become a Weapon

`../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits InspectWP to respecting website availability, avoiding destructive actions and exploitation, and respecting rate limits.

That is a security requirement pointed outward. `SECURITY_ARCHITECTURE.md` §6.5 treats "InspectWP used as an attack amplifier" as a first-class threat, and the per-domain concurrency limit in `../04_API/RATE_LIMITING.md` §8.3 — which no plan can raise — is its principal control.

---

# 3. Security Principles

The twelve principles the documentation is written against, each with the concrete decision that expresses it.

| Principle | Concrete Expression |
|-----------|--------------------|
| **Least Privilege** | Database roles per component; storage credentials without `List`; `../07_REPORTS/STORAGE.md` §9.3 |
| **Zero Trust** | Ownership re-derived from the database on every request; never cached in a token; `../04_API/AUTHENTICATION.md` §13.1 |
| **Secure by Default** | `AI_ENABLED=false` supported; sharing requires expiry; scans require verification |
| **Defence in Depth** | SSRF blocked at validation, at DNS resolution, and again at scan time |
| **Fail Securely** | Quota checks fail closed; rate limits fail open; both documented |
| **Explicit Access** | No implicit inheritance; administrators do not reach tenant data |
| **Immutable Audit Logs** | Append-only, hash-chained; `AUDIT_LOGGING.md` §8 |
| **Encryption Everywhere** | TLS in transit, AES-256 at rest, Argon2id for passwords |
| **Input Validation** | Pydantic at the boundary, Zod at the client, allowlists for filters and URLs |
| **Output Encoding** | Context-appropriate encoding; autoescaping never bypassed on scan data |
| **Secure Session Management** | 15-minute access tokens in memory; rotating refresh tokens with reuse detection |
| **Secure Secret Storage** | Configuration only; never in source, logs, or error responses |

## 3.1 Zero Trust Applies Inside the Perimeter

The most misapplied principle in the list. Zero Trust here does not mean mutual TLS between every container; it means **no request is trusted because of where it came from or what it presented earlier**.

Concretely: a valid access token does not imply access to a resource, because `../04_API/AUTHENTICATION.md` §13.1 re-resolves ownership from the database on every request. A token minted before a project was archived does not continue to grant access to it, and that property is what makes the fifteen-minute token lifetime acceptable rather than alarming.

## 3.2 Immutable Audit Logs Are Load-Bearing

`ADR-010` makes completed scans immutable. If the audit trail describing who did what to them were mutable, the immutability guarantee would be undermined from the side.

`AUDIT_LOGGING.md` §8 specifies append-only storage with hash chaining, and §9 specifies what happens when the chain breaks.

---

# 4. Folder Structure

```
docs/08_SECURITY/

├── README.md                      ← this document
│
│   ── Architecture ──
├── SECURITY_ARCHITECTURE.md
│
│   ── Identity ──
├── AUTHENTICATION.md
├── AUTHORIZATION.md
├── PASSWORD_POLICY.md
├── JWT.md
│
│   ── Interface ──
├── API_SECURITY.md
├── RATE_LIMITING.md
├── HEADERS.md
├── CSRF.md
│
│   ── Data Handling ──
├── INPUT_VALIDATION.md
├── OUTPUT_ENCODING.md
├── SQL_INJECTION.md
├── XSS.md
│
│   ── Cryptography and Secrets ──
├── SECRETS_MANAGEMENT.md
├── ENCRYPTION.md
│
│   ── Accountability ──
├── AUDIT_LOGGING.md
├── PRIVACY.md
│
│   ── Operations ──
├── VERIFICATION.md
└── INCIDENT_RESPONSE.md
```

`VERIFICATION.md` is not in the original file list. It is added because `ADR-019` requires a security review per feature and several documents in this folder specify controls whose value depends entirely on being tested — a threat model with no verification plan is an aspiration. §6 records the addition.

---

# 5. Document Index

| Document | Defines |
|----------|---------|
| `SECURITY_ARCHITECTURE.md` | Trust boundaries, threat model, security layers, identity and data flow, structural controls, monitoring |
| `AUTHENTICATION.md` | The threats against identity establishment and the controls answering them |
| `AUTHORIZATION.md` | The ownership model, the six-stage gate, RBAC, and the enumeration-resistance rule |
| `PASSWORD_POLICY.md` | Argon2id parameters, policy, reset, lockout, MFA readiness |
| `JWT.md` | Token structure, claims, signing, key rotation, revocation, and the attacks each addresses |
| `API_SECURITY.md` | The API attack surface: transport, CORS, idempotency, error handling, method and content controls |
| `RATE_LIMITING.md` | Abuse threats, the three limiting layers, and the outward-facing per-domain control |
| `INPUT_VALIDATION.md` | Validation layers, URL and SSRF defence, filter allowlists, scanned-content sanitization |
| `OUTPUT_ENCODING.md` | Context-appropriate encoding across JSON, HTML, PDF, filenames, logs, and prompts |
| `SQL_INJECTION.md` | ORM discipline, parameterization, raw SQL policy, the filter surface, verification |
| `XSS.md` | Reflected, stored, and DOM XSS; the scanned-content stored-XSS chain; CSP |
| `CSRF.md` | The threat model given a Bearer-header API, cookie strategy, and why no token is used |
| `HEADERS.md` | The complete header set for application, API, and report surfaces, with the full CSP |
| `SECRETS_MANAGEMENT.md` | Secret inventory, storage, rotation, and the never-log rule |
| `ENCRYPTION.md` | Transit and rest encryption, TLS configuration, key hierarchy and management |
| `AUDIT_LOGGING.md` | The audit event catalogue, immutability, redaction, retention, tamper resistance |
| `PRIVACY.md` | Personal data inventory, minimization, redaction, retention, GDPR readiness, user rights |
| `VERIFICATION.md` | How every control in this folder is tested, and the release gates |
| `INCIDENT_RESPONSE.md` | Severity classification, lifecycle, containment playbooks, communication, postmortem |

---

# 6. Division of Ownership

Several topics here already have authoritative specifications elsewhere. This folder does not restate them.

| Topic | Contract Owner | Security Owner |
|-------|---------------|----------------|
| Authentication endpoints, token lifetimes | `../04_API/AUTHENTICATION.md` | `AUTHENTICATION.md`, `JWT.md` |
| Rate limit buckets and quotas | `../04_API/RATE_LIMITING.md` | `RATE_LIMITING.md` |
| Field validation rules | `../04_API/` resource documents | `INPUT_VALIDATION.md` |
| AI data handling | `../06_AI/PRIVACY.md` | `PRIVACY.md` |
| Report artifact protection | `../07_REPORTS/STORAGE.md` | `ENCRYPTION.md` |
| Error object shape | `../04_API/ERROR_HANDLING.md` | `API_SECURITY.md` |
| Client token storage | `../05_FRONTEND/AUTH_FLOW.md` | `AUTHENTICATION.md` |

## 6.1 The Split Is Contract Versus Threat

A contract document answers *what the system does*. A security document answers *what an attacker would try, which control stops it, and how we know the control works*.

`../04_API/AUTHENTICATION.md` §4.1 specifies a fifteen-minute HS256 access token. `JWT.md` explains why fifteen minutes, what an attacker gains from a stolen token during that window, why `typ` is validated to prevent refresh-token replay, and how key rotation works — none of which belongs in an endpoint contract.

## 6.2 Where This Folder Is Authoritative

Six specifics were deliberately deferred to this folder by earlier documents. They are specified here and nowhere else:

| Specification | Deferred From | Now In |
|--------------|---------------|--------|
| Password hashing parameters | `../04_API/AUTHENTICATION.md` §6.2, §15 | `PASSWORD_POLICY.md` §4 |
| The complete Content-Security-Policy | `../05_FRONTEND/ROUTING.md` §7.5 | `HEADERS.md` §5 |
| The full SSRF threat model | `../04_API/websites.md` §6.5 | `INPUT_VALIDATION.md` §6 |
| Data subject request handling | `../04_API/users.md` §9.4, `../06_AI/PRIVACY.md` §10.3 | `PRIVACY.md` §10 |
| Encryption key management | `../07_REPORTS/STORAGE.md` §3.6 | `ENCRYPTION.md` §8 |
| IP address truncation in logs | `../04_API/AUTHENTICATION.md` §11.3 | `AUDIT_LOGGING.md` §7 |

## 6.3 This Folder Adds No New Architecture

Every control described here already exists in the architecture or is a parameter of one that does.

Where this folder specifies something previously unstated — Argon2id parameters, the CSP directive list, key rotation intervals — it is filling a deliberate gap, not introducing a component. No document here changes a data model, an endpoint, a layer boundary, or an ADR.

---

# 7. Reading Order

```
1.  SECURITY_ARCHITECTURE.md     ← trust boundaries and the threat model
        │
2.  AUTHENTICATION.md
3.  JWT.md
4.  PASSWORD_POLICY.md
5.  AUTHORIZATION.md             ← who is calling, and what they may do
        │
6.  API_SECURITY.md
7.  HEADERS.md
8.  CSRF.md
9.  RATE_LIMITING.md             ← the interface
        │
10. INPUT_VALIDATION.md
11. SQL_INJECTION.md
12. XSS.md
13. OUTPUT_ENCODING.md           ← data in and data out
        │
14. SECRETS_MANAGEMENT.md
15. ENCRYPTION.md                ← cryptography
        │
16. AUDIT_LOGGING.md
17. PRIVACY.md                   ← accountability
        │
18. VERIFICATION.md
19. INCIDENT_RESPONSE.md         ← operations
```

`SECURITY_ARCHITECTURE.md` is first because every other document references its threat identifiers. Reading `XSS.md` before it presents controls without the threat they answer.

---

# 8. What Makes InspectWP's Security Model Unusual

Four properties distinguish this platform from a conventional SaaS product, and each is worth carrying into every document.

## 8.1 It Fetches Attacker-Supplied URLs by Design

A user registers a website and InspectWP fetches it. That is the core function, and it is also a textbook server-side request forgery primitive.

`../04_API/websites.md` §6.3 rejects unsupported schemes, private ranges, and cloud metadata endpoints; §6.4 resolves DNS and rejects public hostnames resolving into private space; §6.5 re-validates at scan time because DNS changes underneath a registration. `INPUT_VALIDATION.md` §6 is the full model.

The same primitive appears twice more: webhook endpoint registration in `../04_API/WEBHOOKS.md` §9.4, and report rendering in `../07_REPORTS/PDF_REPORT.md` §4.3 — where Chromium runs with no network access at all.

## 8.2 It Ingests Attacker-Controlled Content Into Its Own Pipeline

Evidence excerpts, header values, HTML extracts, and server banners all originate from a scanned website. Anyone who can put text on a site InspectWP scans can put text into:

| Destination | Threat | Control |
|-------------|--------|---------|
| An AI prompt | Prompt injection | `../06_AI/PROMPTS.md` §7 — four layers |
| A rendered report | Stored XSS | `../07_REPORTS/HTML_REPORT.md` §10 — three layers |
| The application viewer | Stored XSS | `../05_FRONTEND/REPORT_PAGE.md` §6.2 — render from API data, never the artifact |
| A log line | Log injection | `AUDIT_LOGGING.md` §6 |
| A download filename | Header injection | `../07_REPORTS/EXPORTS.md` §5.5 |

`XSS.md` §5 and `INPUT_VALIDATION.md` §8 trace the full chain.

## 8.3 Its Own Findings Contain Third-Party Secrets

An exposed configuration file is a Critical finding, and the evidence for it is the file's contents.

`../04_API/findings.md` §6.5 redacts secret-shaped values while preserving key names, because the key name is the evidence and the value is the secret. `../06_AI/PRIVACY.md` §3.2 forbids sending a secret to any AI provider under any configuration — including a self-hosted one — and `PRIVACY.md` §6 extends the rule across logs, reports, error responses, and telemetry.

The distinctive failure mode: a control that leaks evidence does not leak InspectWP's secrets, it leaks a customer's — and a customer's customer's.

## 8.4 It Can Be Used to Attack Third Parties

Every scan issues outbound requests to a website the platform does not own.

`../04_API/RATE_LIMITING.md` §8.3 caps concurrent scans per domain platform-wide at two, and per-domain scans at ten per hour, with no plan able to raise either. `../04_API/websites.md` §8.1 requires ownership verification before any production scan.

`SECURITY_ARCHITECTURE.md` §6.5 treats this as threat **T5**, and `RATE_LIMITING.md` §9 names the per-domain limit as the control that discharges the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 rather than merely stating it.

---

# 9. Related Documentation

| Document | Security Constraint It Imposes |
|----------|-------------------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | Secure-by-principle; ethical boundaries; no exaggeration |
| `../00_OVERVIEW/01_PRD.md` | Security NFRs; user roles; constraints |
| `../00_OVERVIEW/02_ROADMAP.md` | Which security capabilities belong to which phase |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | Error categories, logging fields, security principles |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | Data flow, deployment topology |
| `../01_ARCHITECTURE/DECISIONS.md` | `ADR-005`, `ADR-006`, `ADR-010`, `ADR-016`, `ADR-017`, `ADR-019` |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | §11 configuration, §14 errors, §15 logging, §20 security standards |
| `../02_SCANNER/RULE_ENGINE.md` | Passive-only execution; evidence requirements |
| `../03_DATABASE/DATABASE_SCHEMA.md` | §12 soft delete, §19 transactions, §23 backups, §24 security standards |
| `../04_API/` | The complete authenticated, authorized, rate-limited contract |
| `../05_FRONTEND/` | Client token handling, route protection, safe rendering |
| `../06_AI/` | AI data handling, grounding, provider privacy tiers |
| `../07_REPORTS/` | Artifact protection, sharing controls, escaping |
| `../09_TESTING/` | Test strategy that `VERIFICATION.md` extends |
| `../10_DEPLOYMENT/` | TLS termination, network segmentation, container hardening |

---

# 10. Change Management

```
Proposed change
      │
      ▼
Does it touch authentication, authorization, secrets,
crypto, or an outbound request path?
      │
      ├── yes ──►  Security review required · ADR-019
      │              │
      │              ▼
      │            Threat identified in SECURITY_ARCHITECTURE.md §6?
      │              │
      │              ├── no ──►  add the threat first
      │              │
      │              └── yes ──► identify the control
      │                            │
      │                            ▼
      │                          Two independent controls?
      │                            │
      │                            ├── no ──►  justify or add one
      │                            │
      │                            └── yes ──► proceed
      │
      └── no  ──►  standard review
      │
      ▼
Update the relevant 08_SECURITY document
      │
      ▼
Add or extend a test in VERIFICATION.md
      │
      ▼
Security review sign-off
      │
      ▼
Release
```

## 10.1 A Control Without a Test Is Not a Control

The step that most often gets skipped, and the one this folder insists on. `VERIFICATION.md` §3 requires every control in this folder to have a corresponding automated test or a documented manual procedure with an owner and a cadence.

`../05_FRONTEND/ACCESSIBILITY.md` §12.2 makes the same argument about contrast ratios: manual verification happens once and then decays. Security controls decay the same way, and more expensively.

## 10.2 New Threats Are Added Before Their Controls

A change that introduces a threat not in `SECURITY_ARCHITECTURE.md` §6 requires the threat model to be extended first.

Otherwise the control gets built, the threat is never written down, and a later refactor removes the control without anyone knowing what it was for.

---

# 11. Summary

This folder is the security view across an architecture that is already specified elsewhere. It adds no components and changes no decisions; it states the threat each existing control answers, fills six specifications that earlier documents deliberately deferred, and requires that every control be testable.

The standard InspectWP holds itself to is concrete rather than aspirational: the platform must pass its own scanner, and `VERIFICATION.md` §4 makes an open Critical or High finding against InspectWP's own domains a release blocker. A product that recommends a `Content-Security-Policy` while lacking one has no argument to make.

Four properties make this platform's risk profile unusual, and they recur in every document here. It fetches attacker-supplied URLs by design, which makes SSRF a core-function risk rather than an edge case. It ingests attacker-controlled content from scanned websites into its own prompts, reports, logs, and headless browser, which makes stored injection a pipeline-wide concern. Its own findings contain third parties' secrets, so a leak of evidence discloses a customer's customer's credentials rather than InspectWP's. And it can be used to direct traffic at websites it does not own, which is why the per-domain concurrency limit no plan can raise is the control that turns the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 into something enforced rather than promised.

The design preference throughout is for controls that do not depend on anyone behaving correctly. A type the compiler checks beats a review checklist; a database permission that was never granted beats a query convention. Where a control does depend on discipline, the documentation says so and `VERIFICATION.md` tests it — because the alternative is a security posture that was true on the day it was written.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Documentation Overview |
