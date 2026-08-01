# InspectWP - Secrets Management

**Project:** InspectWP  
**Document:** Secrets Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 requires all configuration to come from `.env`, and §20 makes "never log secrets" a standing rule. `../06_AI/PROVIDERS.md` deferred the storage and rotation infrastructure to this document, recorded in `README.md` §6.2.

This document specifies the full inventory of secrets, where each lives, how each rotates, and — most consequentially — the four paths by which secrets leak in practice and the controls on each.

Threat: **T9** — secret disclosure — which is the threat with the highest consequence per unit of attacker effort, because a leaked database credential or signing key is not a step toward compromise but the compromise itself.

---

# 2. Scope

## In Scope

- The complete secret inventory
- Storage strategy per environment
- The four leak paths and their controls
- Rotation procedures and cadence
- Startup validation
- Development and test secrets
- Phase 2 and 3 secret manager migration

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Cryptographic key hierarchy and derivation | `ENCRYPTION.md` §8 |
| JWT signing key rotation mechanics | `JWT.md` §8 |
| Password hashing | `PASSWORD_POLICY.md` §4 |
| Environment variable naming and the `.env` template | `../10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md` |
| Container secret delivery | `../10_DEPLOYMENT/DOCKER.md` |
| Audit event catalogue | `AUDIT_LOGGING.md` §5 |

---

# 3. Threat Model

| # | Attack | Section |
|---|--------|---------|
| J1 | Read a secret from source control | §6 |
| J2 | Read a secret from a log | §7 |
| J3 | Read a secret from an error response or stack trace | §8 |
| J4 | Read a secret from a health, debug, or metrics endpoint | §9 |
| J5 | Read a secret from a client bundle | §9.4 |
| J6 | Read a secret from a container image layer | §10.2 |
| J7 | Read a secret from a process listing or environment dump | §10.4 |
| J8 | Read a secret from an error-reporting service payload | §8.3 |
| J9 | Use a development secret against production | §11 |
| J10 | Use a secret indefinitely after exposure | §12 |
| J11 | Read a secret from a backup | §10.5 |
| J12 | Read a secret from an AI provider request | §7.5 |

---

# 4. Inventory

| Secret | Purpose | Rotation | Blast Radius If Leaked |
|--------|---------|----------|----------------------|
| `DATABASE_URL` | PostgreSQL credentials | Quarterly | **Total** — all tenant data |
| `REDIS_URL` | Redis credentials | Quarterly | Sessions, denylist, rate limits |
| `JWT_SECRET_KEY` | Access token signing | Quarterly | **Total** — token forgery for any user |
| `SECRET_KEY` | General application signing, cursors | Quarterly | Cursor forgery, signed value tampering |
| `STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY` | Report artifact storage | Quarterly | Every report artifact |
| `STORAGE_ENCRYPTION_KEY` | At-rest artifact encryption | Annually — §12.5 | Artifact confidentiality |
| `OPENAI_API_KEY` | AI provider | Quarterly | Billable use; prompt history at the provider |
| `ANTHROPIC_API_KEY` | AI provider | Quarterly | Same |
| `AZURE_OPENAI_KEY` | AI provider | Quarterly | Same |
| `GOOGLE_AI_KEY` | AI provider | Quarterly | Same |
| `SMTP_PASSWORD` | Transactional email | Quarterly | Email as InspectWP — phishing |
| `WEBHOOK_SIGNING_KEY` | Outbound HMAC (Phase 2) | Quarterly | Forged webhook deliveries |
| `SENTRY_DSN` | Error reporting | On exposure | Error stream injection |
| `ARGON2_*` | Hashing parameters | — | **Not secret** — §5.3 |
| `CORS_ALLOWED_ORIGINS` | CORS allowlist | — | **Not secret** |

## 4.1 Two Secrets Are Total-Compromise

`DATABASE_URL` and `JWT_SECRET_KEY`. Everything else is serious; these two are absolute.

A database credential grants every tenant's findings and evidence. A signing key permits forging a token for any user, including an administrator — and `AUTHORIZATION.md` §4.2 means even that does not reach tenant data, which is precisely why administrators are not a superset of users.

Both are quarterly-rotated and both are the first items in `INCIDENT_RESPONSE.md` §6.4's containment sequence.

## 4.2 SMTP Deserves More Weight Than It Usually Gets

An SMTP credential lets an attacker send mail as InspectWP — from the domain customers expect security notifications from.

`PASSWORD_POLICY.md` §8.6 sends a confirmation email after every password reset, which is a detection control the user relies on. An attacker with SMTP access can suppress nothing, but they can send a convincing "your account was compromised, reset here" message to every customer.

The blast radius is reputational and phishing-based rather than data disclosure, and it is not smaller for that.

## 4.3 AI Provider Keys Have a Non-Obvious Consequence

Billable misuse is the visible cost. The larger one is that an attacker with the key can query the provider under InspectWP's account — and depending on the provider's policies, may be able to see usage metadata.

`../06_AI/PRIVACY.md` §4 already establishes that Tier 3 public-API providers require a data-processing agreement and that findings are redacted before transmission. A leaked key does not expose past prompts, because InspectWP does not use provider-side storage features.

---

# 5. What Is and Is Not a Secret

## 5.1 The Distinction

| Kind | Example | Treatment |
|------|---------|-----------|
| Secret | `JWT_SECRET_KEY` | Never in source, never logged, rotated |
| Configuration | `ARGON2_MEMORY_COST` | In source control as a default, logged freely |
| Environment-specific | `CORS_ALLOWED_ORIGINS` | Configuration, not secret |

## 5.2 Why the Distinction Matters

Treating configuration as secret is not harmless. It means `.env` contains sixty values of which eight matter, and the eight are indistinguishable from the rest.

Rotating an environment file with sixty entries is error-prone, and reviewing it for accidental commits is noisy. Keeping the secret set small keeps it reviewable.

## 5.3 Hashing Parameters Are Not Secret

`PASSWORD_POLICY.md` §4.1 stores them in the PHC string alongside every hash, so they are already visible to anyone holding the hash.

Their secrecy contributes nothing. Their correctness contributes everything, which is why §13.2 validates them at startup rather than protecting them.

## 5.4 The CORS Allowlist Is Not Secret

`API_SECURITY.md` §5.3 matches origins exactly against a configured list. Knowing the list tells an attacker which origins are permitted, which they could determine by observation anyway.

Concealing it would provide no protection and would make a misconfiguration harder to diagnose.

---

# 6. Source Control — J1

## 6.1 Rules

| Rule |
|------|
| No secret in any tracked file, ever |
| `.env` is git-ignored; `.env.example` is tracked with placeholders |
| Placeholders are obviously invalid — `CHANGE_ME`, never a plausible value |
| Pre-commit secret scanning |
| CI secret scanning on every push, including full history |
| Test fixtures use obviously-fake values |
| No secret in a Dockerfile, a compose file, a CI workflow, or a comment |

## 6.2 Placeholders Must Be Obviously Invalid

`.env.example` contains `JWT_SECRET_KEY=CHANGE_ME_GENERATE_A_256_BIT_KEY`, not a randomly generated example value.

A plausible-looking example gets copied into production by someone in a hurry, and then production runs on a key published in a public repository. §13.3 makes the application refuse to start on any known placeholder, which converts that mistake from silent to loud.

## 6.3 History Scanning Is Not Optional

A secret committed and then removed in a later commit is still in the repository's history and still retrievable.

CI scans full history, not just the diff. A hit means the secret must be rotated — removing the commit is insufficient, because anyone who cloned the repository has it.

## 6.4 Rotation Is the Only Remedy

The instinct on discovering a committed secret is to rewrite history. That is worth doing and it is not the remedy.

The secret must be treated as public from the moment it was pushed. `INCIDENT_RESPONSE.md` §6.4's emergency rotation applies, and §12.4 covers it.

---

# 7. Logs — J2

## 7.1 Redaction Happens Before the Record Exists

The architectural point that determines whether this control holds.

```python
# Correct — the value never enters the record
logger.info("ai.request_sent", provider=provider.name,
            model=model.id, token_estimate=count)

# Wrong — redaction as a post-filter
logger.info("ai.request_sent", config=provider.config)   # contains the key
```

`AUDIT_LOGGING.md` §6.3 requires redaction at construction rather than at emission. A filter that runs during emission fails the moment someone adds a handler ahead of it, changes the formatter, or enables a debug sink — and each of those is a routine change nobody would flag as security-relevant.

## 7.2 Never-Logged Values

| Category | Examples |
|----------|----------|
| Credentials | Passwords, hashes, connection strings |
| Tokens | Access, refresh, reset, verification, share, API keys |
| Keys | Signing, encryption, provider |
| Bodies | Full request bodies, full response bodies |
| Headers | `Authorization`, `Cookie`, `Set-Cookie` |
| Evidence | Finding evidence content — **T6** |
| Prompts | AI prompt and response bodies |

## 7.3 Structured Logging Makes This Enforceable

`../01_ARCHITECTURE/ARCHITECTURE.md` §15 specifies structured logging with named fields.

A field-based logger has a finite, reviewable set of field names. An f-string logger can interpolate anything, and auditing it requires reading every call site. `OUTPUT_ENCODING.md` §9.1 covers the injection reason for the same rule; this is the disclosure reason.

## 7.4 Connection Strings Are the Common Slip

`DATABASE_URL` contains a password inline. Any code path that logs a connection string — a startup message, a connection error, a pool exhaustion warning — logs the credential.

The rule: connection strings are logged with the credential portion removed, or the host and database name are logged instead. Library-generated messages are the risk, so `VERIFICATION.md` §16.1 asserts against a full startup and connection-failure log capture rather than only against application code.

## 7.5 AI Provider Requests Do Not Carry Secrets — J12

`../06_AI/PRIVACY.md` §3.2 forbids sending a secret to any provider, self-hosted included, and the `RedactedPrompt` type in `../06_AI/AI_ARCHITECTURE.md` §13.2 makes it structural rather than procedural.

Two different concerns share a rule here: platform secrets must not reach a provider, and third-party secrets from evidence must not either — **T6**. The redaction pass covers both because it operates on patterns rather than on provenance.

---

# 8. Error Responses and Reports — J3, J8

## 8.1 A `500` Returns a Fixed Body

`../04_API/ERROR_HANDLING.md` §9.2 and `API_SECURITY.md` §10.2. No exception message, no stack frame, no query, no configuration value.

An unhandled exception from a database driver frequently contains the connection string. An exception from an HTTP client frequently contains the request headers, including `Authorization`. Returning either to a client is a full credential disclosure through a code path nobody wrote deliberately.

## 8.2 Debug Mode Cannot Be Enabled in Production

`DEBUG=true` in FastAPI produces stack traces in responses. The application refuses to start with `DEBUG=true` when the environment is production.

Not a warning. A warning gets missed during an incident, which is exactly when someone enables debug mode to diagnose something.

## 8.3 Error Reporting Excludes Sensitive Context — J8

`../05_FRONTEND/ERROR_BOUNDARIES.md` §9.3 already excludes findings, evidence, and tokens from client error reports.

The backend requirement is the same and broader:

| Excluded From Error Reports |
|----------------------------|
| Environment variables |
| Local variables in stack frames |
| Request bodies |
| Request headers |
| Database queries with bound values |
| Evidence content |
| Prompt bodies |

**Local variables in stack frames are the entry most often overlooked.** Many error reporters capture them by default, and a stack frame inside a connection routine has the connection string in scope. That is an opt-out, not an opt-in, in most SDKs.

---

# 9. Endpoints and Bundles — J4, J5

## 9.1 Health Endpoints Report Presence, Never Value

`../06_AI/PROVIDERS.md` §6.3 establishes the pattern:

```json
{
  "status": "healthy",
  "database": { "status": "up", "latency_ms": 3 },
  "redis": { "status": "up", "latency_ms": 1 },
  "ai_provider": { "status": "up", "provider": "ollama", "configured": true }
}
```

`"configured": true` is the answer to "is a key set". The key itself never appears, and neither does its length, its prefix, or its last four characters.

## 9.2 No Configuration Endpoint Exists

There is no `/config`, no `/debug/env`, no `/admin/settings` returning configuration values.

A configuration endpoint that redacts secrets is one refactor away from not redacting one, and the operational need it serves — confirming what a deployment is running — is met by the version and feature flags in `../04_API/openapi.md`.

## 9.3 Metrics Contain No Secrets

Metric labels are cardinality-bounded and drawn from a fixed set. A metrics endpoint scraped by monitoring is a text document, and a secret in a label is a secret in every scrape and every retained time series.

## 9.4 Client Bundles — J5

No secret reaches the frontend. `../05_FRONTEND/ARCHITECTURE.md` §11 restricts client-visible configuration to `NEXT_PUBLIC_`-prefixed values, and every one is reviewed as public by definition.

| Client-Visible | Value |
|---------------|-------|
| `NEXT_PUBLIC_API_URL` | The API origin |
| `NEXT_PUBLIC_APP_ENV` | The environment name |

**The AI provider is called only from the backend.** `../06_AI/AI_ARCHITECTURE.md` §5 places provider clients in the worker layer, and `SECURITY_ARCHITECTURE.md` §8 notes they are absent from the API dependency graph. A browser-side AI call would require shipping a provider key to the client, which is why the architecture forecloses it rather than trusting a review to catch it.

---

# 10. Storage and Delivery

## 10.1 Environment Variables in Phase 1

| Environment | Mechanism |
|-------------|-----------|
| Local | `.env`, git-ignored |
| CI | GitHub Actions encrypted secrets |
| Staging | Host environment file, `0600`, root-owned |
| Production | Host environment file, `0600`, root-owned |

`../10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md` specifies the mechanics.

## 10.2 Never Baked Into an Image — J6

A secret in a Dockerfile `ENV` or `ARG` persists in the image layer history and is readable by anyone who can pull the image — including after a later layer appears to remove it.

| Rule |
|------|
| No `ENV` with a secret value |
| No `ARG` carrying a secret at build time |
| No `.env` copied into an image |
| Secrets injected at runtime only |
| `.dockerignore` excludes `.env` |

`../10_DEPLOYMENT/DOCKER.md` covers the build configuration.

## 10.3 Docker Secrets Where Available

Docker Compose secrets mount a value as a file rather than an environment variable, which is preferable for two reasons: file permissions can restrict it further, and it does not appear in a process environment dump.

Phase 1 uses environment variables for simplicity, with file-based reading supported via a `_FILE` suffix convention so a migration does not require code changes.

## 10.4 Process Environment Exposure — J7

An environment variable is visible in `/proc/<pid>/environ` to a process with sufficient privilege, and in a container's inspect output.

| Mitigation |
|-----------|
| Containers run as non-root; `../10_DEPLOYMENT/DOCKER.md` |
| Container inspect access is restricted to operators |
| No shell access in production images |
| The `_FILE` convention supports migrating off environment variables |

This is a real limitation of environment-variable secrets and the reason §14 plans a secret manager.

## 10.5 Backups — J11

Configuration backups contain secrets by definition. `../10_DEPLOYMENT/BACKUPS.md`:

| Rule |
|------|
| Configuration backups are encrypted at rest |
| Encrypted with a key not stored alongside them |
| Access restricted to operators and audited |
| Retention shorter than database backups |
| Restore tested quarterly, into an isolated environment |

Database backups also contain password hashes and hashed tokens, so `ENCRYPTION.md` §5.4 requires them encrypted regardless.

---

# 11. Development and Test Secrets — J9

## 11.1 Environment Separation Is Absolute

| Rule | Reason |
|------|--------|
| No production secret is ever used outside production | A leak anywhere becomes a leak everywhere |
| No production secret appears on a developer machine | Laptops are not production hosts |
| Every secret differs per environment | A staging token must not authenticate to production |
| Production data is never copied to a lower environment | `PRIVACY.md` §9 |

## 11.2 Test Secrets Are Obviously Fake

```python
TEST_JWT_SECRET = "test-only-not-a-real-key-" + "0" * 40
```

Long enough to satisfy the length validation in `JWT.md` §6.2, and unmistakably not a real key. A randomly generated test secret is indistinguishable from a production one in a diff, which is how a real key ends up committed as a "test fixture".

## 11.3 Local Development Is Secret-Light by Design

`../06_AI/PROVIDERS.md` §4 makes Ollama the development provider, requiring no API key.

That is a security property as much as a cost one: a developer working on AI features locally needs no production provider credential, so there is no reason for one to be on a laptop.

## 11.4 Environment Separation Is Verified at Startup

The application logs a fingerprint — a truncated hash, never the value — of each critical secret at startup.

If a staging deployment shows the same fingerprint as production, the separation has failed and it is visible immediately rather than after a token from one environment works in the other.

---

# 12. Rotation — J10

## 12.1 Cadence

| Trigger | Timeline |
|---------|----------|
| Scheduled | Quarterly |
| Suspected exposure | Immediately |
| Confirmed exposure | Immediately, plus incident response |
| Departure of anyone with production access | Within 24 hours |
| Any incident touching configuration | Part of eradication |
| A secret found in source control | Immediately, regardless of history rewrite |

## 12.2 Rotation Is Practised, Not Just Scheduled

A 256-bit key does not weaken over three months. Quarterly rotation exists to exercise the procedure while nothing is wrong.

`JWT.md` §8.5 makes the same argument: an emergency rotation performed for the first time during an incident is a procedure nobody has tested, and `INCIDENT_RESPONSE.md` §11 requires containment steps to be practised.

## 12.3 Procedures Vary by Secret

| Secret | Procedure | Downtime |
|--------|-----------|----------|
| `JWT_SECRET_KEY` | Dual-key via `kid`; `JWT.md` §8.2 | None |
| `DATABASE_URL` | Create a new role, deploy, drop the old role | None |
| `REDIS_URL` | New credential, deploy, revoke | None — sessions survive |
| AI provider keys | Create a new key, deploy, revoke; `../06_AI/PROVIDERS.md` §7 | None |
| `STORAGE_ACCESS_KEY` | New credential pair, deploy, revoke | None |
| `STORAGE_ENCRYPTION_KEY` | Envelope re-encryption; `ENCRYPTION.md` §8.5 | None |
| `SECRET_KEY` | Dual-key verification window | Cursors invalidated after the window |
| `SMTP_PASSWORD` | New credential, deploy, revoke | None |
| `WEBHOOK_SIGNING_KEY` | Dual-key, subscribers notified | None |

## 12.4 A Committed Secret Is Public

Restating §6.4 because it is the rule most often resisted. Rewriting history does not un-publish a value that was pushed. Anyone who cloned, forked, or received a webhook notification has it.

The secret is rotated. The history rewrite is hygiene.

## 12.5 The Storage Encryption Key Rotates Annually, Not Quarterly

The one exception to the quarterly cadence, and `ENCRYPTION.md` §8.5 explains it: rotating a data-encryption key requires re-encrypting the data it protects.

The envelope scheme means only the wrapped data keys are re-encrypted rather than the artifacts themselves, which makes rotation feasible — and still expensive enough that annual is the right interval for a key with no exposure indicator.

---

# 13. Startup Validation

## 13.1 The Application Refuses to Start

Not a warning. A missing or invalid secret is a hard failure.

```
Required secrets present?
      │ no ──► exit, naming the missing variable (not its value)
      ▼
Each meets its length and format requirement?
      │ no ──► exit, naming the variable
      ▼
Any matches a known placeholder or weak value?
      │ yes ─► exit
      ▼
Argon2 parameters at or above the documented floor?
      │ no ──► exit
      ▼
DEBUG false when environment is production?
      │ no ──► exit
      ▼
Log the fingerprint of each critical secret — never the value
      ▼
Start
```

## 13.2 Why Failing Loudly Is Correct

A warning about a weak signing key is a warning nobody reads. The service starts, works, and is insecure for however long it takes someone to notice.

`PASSWORD_POLICY.md` §4.5 and `JWT.md` §6.2 both take this position for the same reason. A hard failure is discovered in seconds by the person deploying, who is the person best placed to fix it.

## 13.3 Placeholder Rejection Closes the Copy-Paste Path

`CHANGE_ME`, `changeme`, `secret`, `password`, `test`, and every value shipped in `.env.example` are rejected.

§6.2 makes placeholders obviously invalid; this makes them unusable. Together they mean the `.env.example`-copied-to-production mistake cannot survive a deployment.

## 13.4 Fingerprints, Never Values

`sha256(secret)[:8]` logged at startup. Enough to confirm which secret is loaded and which environment it belongs to; useless to an attacker who reads the log.

§11.4 uses this for environment separation. It is also how a rotation is confirmed to have taken effect on every instance — which `JWT.md` §8.2 step ③ requires before promoting a new signing key.

---

# 14. Phase 2 and 3 Migration

`../00_OVERVIEW/02_ROADMAP.md` places compliance work in Phase 3, where a dedicated secret manager becomes justified.

## 14.1 Why Phase 1 Uses Environment Variables

| Consideration | Environment Variables | Secret Manager |
|--------------|----------------------|----------------|
| Operational complexity | Low | Higher |
| Additional infrastructure | None | A dependency in the auth path |
| Automated rotation | Manual | Supported |
| Audit trail of secret access | None | Provided |
| Process environment exposure | Present — J7 | Removed |
| Dynamic credentials | No | Supported |

Environment variables are adequate for a single-region deployment with a small operator set. They stop being adequate when access needs auditing, which is a Phase 3 compliance requirement rather than a Phase 1 gap.

## 14.2 Preparation Already in Place

| Preparation | Benefit |
|------------|---------|
| All secrets read through one configuration module | One place changes |
| The `_FILE` suffix convention is supported | File-based delivery needs no code change |
| Secrets are never referenced directly by call sites | No scattered reads to migrate |
| Rotation procedures are documented per secret | Automation has a specification to follow |
| Startup validation is centralized | Extends to a new source unchanged |

## 14.3 What a Secret Manager Adds That Matters Most

Not rotation automation — the procedures in §12.3 already work manually. The valuable addition is an **audit trail of secret access**, which is the one control environment variables cannot provide at all.

Knowing which process read which secret and when is what turns "a secret may have leaked" into a bounded investigation, and `INCIDENT_RESPONSE.md` §5 currently has to reason without it.

---

# 15. Rules

| Rule | Threat |
|------|--------|
| No secret is ever committed to source control | J1 |
| `.env.example` placeholders are obviously invalid | J1, J9 |
| Secret scanning runs pre-commit and in CI over full history | J1 |
| A committed secret is rotated, not merely removed | J1, J10 |
| Redaction happens before a log record is constructed | J2 |
| Connection strings are logged without credentials | J2 |
| Structured logging is used throughout | J2 |
| No secret reaches an AI provider, self-hosted included | J12 |
| A `500` returns a fixed body with no internals | J3 |
| The application refuses to start with `DEBUG=true` in production | J3 |
| Error reports exclude environment, locals, bodies, and headers | J8 |
| Health endpoints report presence, never value | J4 |
| No configuration endpoint exists | J4 |
| Metric labels contain no secrets | J4 |
| Only `NEXT_PUBLIC_` values reach the client | J5 |
| AI providers are called only from the backend | J5 |
| No secret is baked into a container image | J6 |
| Containers run as non-root with no shell in production | J7 |
| The `_FILE` convention is supported for file-based delivery | J7 |
| Configuration backups are encrypted with an externally held key | J11 |
| Every secret differs per environment | J9 |
| No production secret appears outside production | J9 |
| Test secrets are obviously fake and long enough to validate | J9 |
| Secret fingerprints are logged at startup; values never are | J9 |
| Secrets rotate quarterly, and immediately on suspected exposure | J10 |
| Rotation is practised on schedule, not only in emergencies | J10 |
| The storage encryption key rotates annually via envelope re-encryption | J10 |
| Startup validation fails hard; it never warns | All |
| Known placeholders and weak values are rejected at startup | J1, J9 |

---

# 16. Verification

| Assertion | Type |
|-----------|------|
| Secret scanning finds nothing in the working tree | Automated, CI |
| Secret scanning finds nothing in full history | Automated, CI |
| `.env` is git-ignored | Automated |
| `.env.example` contains no plausible value | Automated |
| No log line from a full application lifecycle contains a secret | Automated, corpus scan |
| A database connection failure logs no credential | Automated |
| A startup log contains fingerprints, not values | Automated |
| An induced `500` returns the fixed body | Automated |
| The application exits with `DEBUG=true` and production environment | Automated |
| Error report payloads contain no environment variable or local | Automated |
| The health endpoint contains no key material | Automated |
| No route matches a configuration or environment path | Automated, route sweep |
| No metric label contains a high-entropy string | Automated |
| The built client bundle contains no non-`NEXT_PUBLIC_` value | Automated, bundle scan |
| No provider client is reachable from the API dependency graph | Automated, static |
| Container image layers contain no secret | Automated, image scan |
| Container images contain no shell | Automated, image scan |
| The application exits when a required secret is absent | Automated |
| The application exits on a short `JWT_SECRET_KEY` | Automated |
| The application exits on each known placeholder value | Automated |
| The application exits below the Argon2 parameter floor | Automated |
| Staging and production fingerprints differ | Manual, per deployment |
| Each rotation procedure completes without downtime | Manual, quarterly |
| A configuration backup restore succeeds in an isolated environment | Manual, quarterly |

## 16.1 Log Scanning Covers Library Output

The assertion runs against a full lifecycle capture — startup, a connection failure, an AI call, a scan, a report, an induced exception — not only against application log statements.

Most credential leaks into logs come from library-generated messages, which no review of our own call sites would catch.

---

# 17. Summary

Fifteen secrets, and two of them are total compromise: `DATABASE_URL` grants every tenant's findings and evidence, and `JWT_SECRET_KEY` permits forging a token for any user. Everything else is serious in a bounded way. `SMTP_PASSWORD` deserves more weight than it usually gets, since it lets an attacker send convincing security notices from the domain customers trust for exactly that purpose.

The document draws a line between secrets and configuration, and the line does real work. Argon2 parameters are not secret — they travel in the PHC string alongside every hash — and neither is the CORS allowlist. Treating configuration as secret is not harmless: it produces an environment file of sixty values where eight matter, indistinguishable from the rest, which makes rotation error-prone and accidental-commit review noisy.

Secrets leak through four paths, and each has a control whose *placement* is the point. Source control is covered by scanning full history rather than diffs, because a secret removed in a later commit is still retrievable — and the remedy is rotation, not a history rewrite, since anyone who cloned the repository already has it. Logs are covered by redacting **before** the record is constructed rather than filtering at emission, because a late filter fails the moment someone adds a handler or enables a debug sink. Error responses are covered by a fixed `500` body and by a hard startup failure on `DEBUG=true` in production, since debug mode is exactly what someone enables mid-incident. And error reporters are configured to exclude stack-frame locals, which most SDKs capture by default and which put a connection string in scope inside any connection routine.

Startup validation fails hard rather than warning, and that choice recurs across this folder. A warning about a weak signing key is a warning nobody reads — the service starts, works, and is insecure until someone notices. Combined with obviously-invalid placeholders in `.env.example` and outright rejection of every placeholder value, the copy-example-into-production mistake cannot survive a deployment. Startup also logs a truncated fingerprint of each critical secret, which is how environment separation is confirmed and how a rotation is verified to have reached every instance before a new signing key is promoted.

Quarterly rotation is not about a 256-bit key weakening, because it does not. It exists to exercise the procedure while nothing is wrong, since an emergency rotation performed for the first time during an incident is untested. The one exception is the storage encryption key at annual, because rotating it means re-encrypting — feasible only through the envelope scheme, and still expensive enough that a longer interval is right for a key with no exposure indicator.

Environment variables are adequate for Phase 1 and their limitation is honest: a variable is visible in a process environment dump, and there is no record of which process read which secret when. Phase 3 adds a secret manager, and the addition that matters most is not rotation automation — the manual procedures already work — but the **audit trail of secret access**, which is the one thing environment variables cannot provide and the thing that turns "a secret may have leaked" into a bounded investigation.

---

# 18. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `ENCRYPTION.md`
- `JWT.md`
- `PASSWORD_POLICY.md`
- `API_SECURITY.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/openapi.md`
- `../05_FRONTEND/ARCHITECTURE.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/PRIVACY.md`
- `../07_REPORTS/STORAGE.md`
- `../10_DEPLOYMENT/ENVIRONMENT_VARIABLES.md`
- `../10_DEPLOYMENT/DOCKER.md`
- `../10_DEPLOYMENT/BACKUPS.md`

---

# 19. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Secrets Management specification; discharges the secret storage and rotation infrastructure deferred from `../06_AI/PROVIDERS.md` |
