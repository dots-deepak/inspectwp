# InspectWP - Environment Variables

**Project:** InspectWP  
**Document:** Environment Variables and Configuration  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 requires all configuration to come from the environment. This document specifies the complete variable set, the naming rules, the validation performed at startup, and the separation between configuration and secrets.

The governing principle is `README.md` §8.1's: **fail visibly**. A service that starts successfully while misconfigured is the worst available outcome, because everything appears to work. So every required variable is validated at startup and a failure exits rather than warning — `../08_SECURITY/SECRETS_MANAGEMENT.md` §13.2 makes the same argument for secrets specifically, and §8 here extends it to all configuration.

The second principle is that the *shape* of configuration lives in version control while the *values* do not. `.env.example` is tracked; `.env` is not.

---

# 2. Scope

## In Scope

- The configuration strategy
- Naming conventions
- Secret versus configuration separation
- The complete required and optional variable sets
- Startup validation
- Frontend variable handling
- Local versus production differences
- The `.env.example` template

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Secret storage and rotation | `../08_SECURITY/SECRETS_MANAGEMENT.md` |
| Container secret delivery | `DOCKER.md` §8 |
| Service tuning parameters | `DATABASE.md`, `REDIS.md`, `CELERY.md` |
| TLS configuration | `HTTPS.md` |

---

# 3. Strategy

## 3.1 One Source, Read Once

```
Host environment file · 0600 · root-owned
      │
      ▼
Docker Compose env_file
      │
      ▼
Container environment
      │
      ▼
One configuration module — pydantic-settings
      │  parsed · typed · validated ONCE at startup
      ▼
Application code reads typed attributes
```

## 3.2 No Call Site Reads the Environment Directly

`os.environ` and `process.env` appear in exactly one module per service.

| Reason |
|--------|
| A typo in a variable name fails at startup, not at first use |
| Types are parsed once rather than per read |
| Validation happens in one place |
| The complete variable set is enumerable from one file |
| `../08_SECURITY/SECRETS_MANAGEMENT.md` §14.2's secret manager migration touches one module |

The last is the practical payoff. Phase 3 replaces the source without touching a single call site.

## 3.3 Configuration Is Typed

```python
class Settings(BaseSettings):
    DATABASE_URL: PostgresDsn
    JWT_SECRET_KEY: SecretStr = Field(min_length=32)
    ACCESS_TOKEN_MINUTES: int = Field(default=15, ge=1, le=60)
    ARGON2_MEMORY_COST: int = Field(default=65536, ge=32768)
    AI_ENABLED: bool = False
    CORS_ALLOWED_ORIGINS: list[AnyHttpUrl]
```

An untyped string read at first use produces a failure hours after startup, in a code path nobody expected. Typed parsing produces it at startup, naming the variable.

## 3.4 `SecretStr` Prevents Accidental Logging

A `SecretStr` renders as `**********` in a repr, a log line, or a traceback.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §7.1 requires redaction before a record is constructed. This is a type-level version of the same defence — an exception whose traceback includes the settings object does not leak the key.

Every secret in §6 is declared as `SecretStr`. That is a rule rather than a convenience, and `PRODUCTION_CHECKLIST.md` §9 verifies it.

---

# 4. Naming

| Rule | Example |
|------|---------|
| `UPPER_SNAKE_CASE` | `DATABASE_URL` |
| Prefixed by subsystem where a group exists | `ARGON2_MEMORY_COST` |
| Suffixed by unit where a quantity is ambiguous | `ACCESS_TOKEN_MINUTES` |
| `_URL` for a connection string | `REDIS_URL` |
| `_KEY` or `_SECRET` for secrets | `JWT_SECRET_KEY` |
| `_ENABLED` for booleans | `AI_ENABLED` |
| `NEXT_PUBLIC_` for client-visible frontend values | `NEXT_PUBLIC_API_URL` |
| No environment name in the variable | `DATABASE_URL`, never `PROD_DATABASE_URL` |

## 4.1 Units in Names, Not in Comments

`ACCESS_TOKEN_MINUTES=15` rather than `ACCESS_TOKEN_EXPIRY=15` with a comment.

A bare number invites a wrong unit, and the mistake is silent: fifteen seconds and fifteen minutes both parse. `../08_SECURITY/AUTHENTICATION.md` §5.2's fifteen-minute lifetime is a security parameter, and a unit error there is a security defect.

## 4.2 No Environment Names in Variables

A variable named `PROD_DATABASE_URL` invites a configuration file containing all environments' values, which means the production credential exists on every host that reads that file.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §11.1's absolute environment separation requires that a staging host never holds a production value. Identical variable names with different values per environment is what makes that possible.

## 4.3 `NEXT_PUBLIC_` Is a Disclosure Marker

Next.js inlines `NEXT_PUBLIC_`-prefixed values into the client bundle. The prefix is therefore a declaration that the value is public.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §9.4 restricts client-visible configuration to two variables, and `../09_TESTING/CI_PIPELINE.md` scans the built bundle for anything else — §9.3.

---

# 5. Configuration Versus Secrets

## 5.1 The Distinction

| Kind | Treatment |
|------|-----------|
| **Secret** | Never in source control; `SecretStr`; rotated; never logged |
| **Configuration** | A default in source control; logged freely; not rotated |
| **Environment-specific** | Configuration whose value differs per environment |

## 5.2 Keeping the Secret Set Small Is the Point

`../08_SECURITY/SECRETS_MANAGEMENT.md` §5.2's argument: treating configuration as secret produces an environment file of sixty values where eight matter, indistinguishable from the rest — which makes rotation error-prone and accidental-commit review noisy.

Fifteen secrets. Everything else is configuration.

## 5.3 Argon2 Parameters Are Configuration, Not Secrets

They travel in the PHC string alongside every stored hash — `../08_SECURITY/PASSWORD_POLICY.md` §4.1 — so they are already visible to anyone holding a hash.

Their secrecy contributes nothing. Their *correctness* contributes everything, which is why §8.4 enforces a floor rather than protecting the value.

## 5.4 The CORS Allowlist Is Configuration

`../08_SECURITY/SECRETS_MANAGEMENT.md` §5.4: knowing which origins are permitted tells an attacker something they could determine by observation.

Concealing it would provide no protection and would make a misconfiguration harder to diagnose.

---

# 6. Required Variables

## 6.1 Secrets — Fifteen

| Variable | Type | Constraint |
|----------|------|-----------|
| `DATABASE_URL` | `SecretStr` | Valid PostgreSQL DSN with `sslmode=verify-full` |
| `REDIS_URL` | `SecretStr` | Valid Redis URL; `rediss://` in production |
| `JWT_SECRET_KEY` | `SecretStr` | ≥32 bytes |
| `SECRET_KEY` | `SecretStr` | ≥32 bytes; **distinct from `JWT_SECRET_KEY`** |
| `STORAGE_ACCESS_KEY` | `SecretStr` | — |
| `STORAGE_SECRET_KEY` | `SecretStr` | — |
| `STORAGE_ENCRYPTION_KEY` | `SecretStr` | 32 bytes, base64 |
| `BACKUP_ENCRYPTION_KEY` | `SecretStr` | 32 bytes, base64; not held on the backup host |
| `SMTP_PASSWORD` | `SecretStr` | — |
| `OPENAI_API_KEY` | `SecretStr` | Required if the provider is configured |
| `ANTHROPIC_API_KEY` | `SecretStr` | Same |
| `AZURE_OPENAI_KEY` | `SecretStr` | Same |
| `GOOGLE_AI_KEY` | `SecretStr` | Same |
| `WEBHOOK_SIGNING_KEY` | `SecretStr` | ≥32 bytes; Phase 2 |
| `SENTRY_DSN` | `SecretStr` | Optional |

## 6.2 Key Reuse Is Rejected at Startup

`SECRET_KEY` must differ from `JWT_SECRET_KEY`.

`../08_SECURITY/ENCRYPTION.md` §8.2: no key serves two purposes, because rotating one function's key would break the other and a weakness found in one usage would compromise both.

Startup compares them and exits on a match. Convenient reuse during a hurried deployment is exactly how this happens.

## 6.3 Core Configuration

| Variable | Default | Notes |
|----------|---------|-------|
| `ENVIRONMENT` | — | `local`, `ci`, `staging`, `production` |
| `DEBUG` | `false` | **Must be `false` when production** — §8.5 |
| `LOG_LEVEL` | `INFO` | — |
| `API_BASE_URL` | — | Used in emails and error `documentation_url` |
| `APP_BASE_URL` | — | Frontend origin |
| `CORS_ALLOWED_ORIGINS` | — | Exact-match list; no wildcard |
| `TRUSTED_PROXIES` | — | CIDR list; **required** — §8.6 |

## 6.4 Authentication

| Variable | Default | Constraint |
|----------|--------:|-----------|
| `ACCESS_TOKEN_MINUTES` | 15 | 1–60 |
| `REFRESH_TOKEN_DAYS` | 30 | 1–90 |
| `REFRESH_TOKEN_ABSOLUTE_DAYS` | 180 | ≥`REFRESH_TOKEN_DAYS` |
| `JWT_ISSUER` | — | Must match `API_BASE_URL` |
| `JWT_AUDIENCE` | `inspectwp-api` | — |
| `JWT_ACTIVE_KID` | — | Must exist in the key map |
| `PASSWORD_RESET_TOKEN_MINUTES` | 60 | 15–1440 |
| `EMAIL_VERIFICATION_TOKEN_HOURS` | 24 | — |

## 6.5 Password Hashing

| Variable | Default | Floor |
|----------|--------:|------:|
| `ARGON2_MEMORY_COST` | 65536 | **32768** |
| `ARGON2_TIME_COST` | 3 | **2** |
| `ARGON2_PARALLELISM` | 4 | **1** |
| `ARGON2_HASH_LENGTH` | 32 | 32 |
| `ARGON2_SALT_LENGTH` | 16 | 16 |

`../08_SECURITY/PASSWORD_POLICY.md` §4.1 and §4.5. Values below the floor cause a startup failure.

## 6.6 Rate Limiting and Quotas

| Variable | Default |
|----------|--------:|
| `RATE_LIMIT_ANONYMOUS_PER_MINUTE` | 30 |
| `RATE_LIMIT_AUTHENTICATED_PER_MINUTE` | 300 |
| `LOGIN_ATTEMPTS_PER_IP_15M` | 10 |
| `LOGIN_ATTEMPTS_PER_EMAIL_15M` | 5 |
| `LOGIN_ATTEMPTS_PER_EMAIL_24H` | 20 |
| `SCAN_QUOTA_FREE_MONTHLY` | 10 |
| `SCAN_QUOTA_PREMIUM_MONTHLY` | 500 |
| `SCAN_CONCURRENCY_PER_USER` | 3 |

## 6.7 The Per-Domain Limits Are Not Configurable

Deliberately absent from §6.6.

`../08_SECURITY/RATE_LIMITING.md` §7.2: per-domain concurrency of 2 and 10 scans per hour cannot be raised by any plan, by an administrative override, or by a configuration flag.

They are constants in code. A variable would eventually be raised for a large customer, and the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 would stop being true. `../09_TESTING/LOAD_TESTING.md` §7.4 asserts no plan raises them, and the absence of a variable is what makes that assertion structural rather than procedural.

## 6.8 Scanner

| Variable | Default |
|----------|--------:|
| `SCAN_TIMEOUT_SECONDS` | 120 |
| `SCAN_CONNECT_TIMEOUT_SECONDS` | 10 |
| `SCAN_READ_TIMEOUT_SECONDS` | 30 |
| `SCAN_MAX_RESPONSE_BYTES` | 5242880 |
| `SCAN_MAX_REDIRECTS` | 5 |
| `SCAN_MAX_DECOMPRESSION_RATIO` | 100 |
| `SCAN_USER_AGENT` | `InspectWP/1.0 (+https://inspectwp.com/scanner)` |

## 6.9 The User Agent Identifies the Scanner Honestly

Including a URL explaining what it is.

`../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical framing: a scanner that disguises itself as a browser is behaving deceptively toward a site owner who has every right to know who is requesting their pages, and who may want to block it.

There is no configuration option to change it to a browser string.

## 6.10 AI

| Variable | Default |
|----------|---------|
| `AI_ENABLED` | `false` |
| `AI_PRIVACY_TIER` | `1` |
| `AI_PROVIDER` | `ollama` |
| `AI_FALLBACK_PROVIDER` | — |
| `AI_MODEL` | Per provider |
| `AI_MAX_TOKENS_PER_REQUEST` | 4096 |
| `AI_BUDGET_DAILY_USD` | 50 |
| `AI_BUDGET_PER_USER_MONTHLY_USD` | 5 |
| `AI_CACHE_TTL_DAYS` | 30 |
| `AI_REQUEST_TIMEOUT_SECONDS` | 60 |

## 6.11 `AI_ENABLED` Defaults to `false`

Secure by default. `../08_SECURITY/README.md` §3's principle, and `../08_SECURITY/PRIVACY.md` §11.4 requires the platform to work fully without AI.

A deployment that has not made a deliberate decision about third-party inference does not send data to one.

## 6.12 The Fallback Provider Cannot Exceed the Tier

`../06_AI/PROVIDERS.md` §8 and `../09_TESTING/INTEGRATION_TESTING.md` §9.3.

Startup validates that `AI_FALLBACK_PROVIDER`'s tier does not exceed `AI_PRIVACY_TIER`. A Tier 1 deployment configured with an OpenAI fallback is a misconfiguration that would silently send findings to a public API during a local outage — so it fails at startup instead.

## 6.13 Storage, Email, and Reports

| Variable | Default |
|----------|---------|
| `STORAGE_ENDPOINT` | — |
| `STORAGE_BUCKET` | — |
| `STORAGE_REGION` | — |
| `SMTP_HOST` | — |
| `SMTP_PORT` | 587 |
| `SMTP_USERNAME` | — |
| `SMTP_FROM_ADDRESS` | — |
| `SMTP_USE_STARTTLS` | `true` |
| `REPORT_MAX_CONCURRENT_RENDERS` | 3 |
| `REPORT_RENDER_TIMEOUT_SECONDS` | 60 |
| `SHARE_LINK_MAX_EXPIRY_DAYS` | 90 |

## 6.14 Retention

| Variable | Default | Source |
|----------|--------:|--------|
| `APPLICATION_LOG_RETENTION_DAYS` | 30 | `../08_SECURITY/AUDIT_LOGGING.md` §9 |
| `AUDIT_EVENT_RETENTION_DAYS` | 2555 | 7 years |
| `FULL_IP_RETENTION_DAYS` | 90 | `../08_SECURITY/AUDIT_LOGGING.md` §7.3 |
| `SESSION_RECORD_RETENTION_DAYS` | 90 | — |
| `DELETION_GRACE_PERIOD_DAYS` | 30 | `../08_SECURITY/PRIVACY.md` §8.2 |
| `DORMANT_ACCOUNT_NOTIFY_MONTHS` | 24 | `../08_SECURITY/PRIVACY.md` §8.4 |
| `DORMANT_ACCOUNT_DELETE_MONTHS` | 27 | — |
| `BACKUP_RETENTION_DAYS` | 35 | `BACKUPS.md` §6 |

## 6.15 Frontend

| Variable | Client-Visible |
|----------|:--------------:|
| `NEXT_PUBLIC_API_URL` | **Yes** |
| `NEXT_PUBLIC_APP_ENV` | **Yes** |
| `NODE_ENV` | No |
| `NEXT_TELEMETRY_DISABLED` | No |

Two client-visible variables, both public by definition. `../08_SECURITY/SECRETS_MANAGEMENT.md` §9.4.

## 6.16 Telemetry Is Disabled

`NEXT_TELEMETRY_DISABLED=1`.

`../08_SECURITY/PRIVACY.md` §7.4's no-third-party-trackers rule applies to build tooling as well as to the runtime. A framework phoning home with build metadata is a small disclosure with no benefit.

---

# 7. Optional Variables

| Variable | Effect if Unset |
|----------|-----------------|
| `SENTRY_DSN` | Error reporting disabled |
| `AI_FALLBACK_PROVIDER` | No failover |
| `WEBHOOK_SIGNING_KEY` | Webhooks unavailable — Phase 2 |
| `METRICS_ENABLED` | Metrics endpoint disabled |
| `BREACHED_PASSWORD_CHECK_URL` | Breach checking skipped; logged and alerted |

## 7.1 An Unset Optional Variable Disables a Feature Loudly

Startup logs which optional features are disabled and why.

`BREACHED_PASSWORD_CHECK_URL` is the case that matters: `../08_SECURITY/PASSWORD_POLICY.md` §6.2 fails open when the check is unavailable, so an unset variable silently removes a control. Logging it at `WARNING` and alerting means the absence is visible.

---

# 8. Startup Validation

## 8.1 The Sequence

```
Load the environment
      │
      ▼
① Parse and type-check every variable       ── fail ──► exit, name the variable
      │
      ▼
② All required variables present?           ── fail ──► exit, name them
      │
      ▼
③ Every secret meets its length constraint  ── fail ──► exit
      │
      ▼
④ No secret matches a known placeholder     ── fail ──► exit
      │
      ▼
⑤ SECRET_KEY ≠ JWT_SECRET_KEY               ── fail ──► exit
      │
      ▼
⑥ Argon2 parameters at or above the floor   ── fail ──► exit
      │
      ▼
⑦ DEBUG is false when ENVIRONMENT=production ── fail ──► exit
      │
      ▼
⑧ TRUSTED_PROXIES is non-empty in staging and production ── fail ──► exit
      │
      ▼
⑨ CORS origins contain no wildcard          ── fail ──► exit
      │
      ▼
⑩ AI fallback tier ≤ AI_PRIVACY_TIER        ── fail ──► exit
      │
      ▼
⑪ JWT_ACTIVE_KID exists in the key map      ── fail ──► exit
      │
      ▼
⑫ Database URL uses sslmode=verify-full in production ── fail ──► exit
      │
      ▼
⑬ Log secret fingerprints — never values
      │
      ▼
⑭ Log which optional features are disabled
      │
      ▼
Start
```

## 8.2 Every Failure Exits; None Warns

`README.md` §8.1 and `../08_SECURITY/SECRETS_MANAGEMENT.md` §13.2.

A warning about a weak signing key is a warning nobody reads: the service starts, works, and is insecure for however long it takes someone to notice. A hard exit is discovered in seconds by the person deploying — who is the person best placed to fix it.

## 8.3 Failures Name the Variable, Never the Value

```
FATAL: JWT_SECRET_KEY is shorter than the required 32 bytes.
FATAL: Required variables not set: DATABASE_URL, STORAGE_BUCKET
FATAL: SECRET_KEY must differ from JWT_SECRET_KEY.
```

Startup output frequently reaches a CI log or a deployment console. Echoing a value would leak a secret into whichever of those is least protected.

## 8.4 The Argon2 Floor Is Enforced, Not the Value Protected

§5.3: the parameters are not secret. A value below the floor weakens offline cracking resistance, and `../09_TESTING/PERFORMANCE_TESTING.md` §7.1 additionally asserts the resulting verification cost falls in the intended window.

Two independent checks, because a parameter within the floor can still produce a collapsed effective cost for another reason.

## 8.5 `DEBUG` in Production Is a Hard Failure

`../08_SECURITY/SECRETS_MANAGEMENT.md` §8.2. `DEBUG=true` in FastAPI produces stack traces in responses, and a stack trace from a database driver frequently contains the connection string.

Not a warning, because debug mode is exactly what someone enables mid-incident to diagnose something — which is the worst possible moment for it to succeed.

## 8.6 `TRUSTED_PROXIES` Is Required Because Its Absence Is Silent

`../08_SECURITY/API_SECURITY.md` §12.4: a misconfigured trusted set produces no error and no symptom. Either every user shares one bucket keyed by the proxy's address, or attacker-supplied header values are trusted.

An empty set in staging or production therefore fails at startup, and `../09_TESTING/API_TESTING.md` §10.2 asserts the resolution behaviour against a synthetic chain.

## 8.7 Fingerprints Confirm Environment Separation

```
config.loaded environment=production
  jwt_secret_key=sha256:3f7a2b91
  database_url=sha256:9e1a3c7d
  storage_encryption_key=sha256:c8e4d05b
```

`../08_SECURITY/SECRETS_MANAGEMENT.md` §13.4. Enough to confirm which secret is loaded and which environment it belongs to; useless to anyone reading the log.

`PRODUCTION_CHECKLIST.md` §9 compares staging and production fingerprints per deployment. Identical fingerprints mean a staging token would authenticate against production.

Fingerprints also confirm a rotation reached every instance, which `../08_SECURITY/JWT.md` §8.2 requires before promoting a new signing key.

---

# 9. Local Versus Production

| Variable | Local | Production |
|----------|-------|-----------|
| `ENVIRONMENT` | `local` | `production` |
| `DEBUG` | `true` | `false` — enforced |
| `LOG_LEVEL` | `DEBUG` | `INFO` |
| `DATABASE_URL` | Local Postgres, no TLS | TLS, `verify-full` |
| `REDIS_URL` | `redis://` | `rediss://` |
| `AI_PROVIDER` | `ollama` | Configured |
| `AI_ENABLED` | `true` | Deliberate |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:3000` | The real origin |
| `TRUSTED_PROXIES` | Optional | **Required** |
| `SMTP_HOST` | A local capture server | Real |
| `STORAGE_ENDPOINT` | MinIO | Real |
| Argon2 parameters | Reduced, still above the floor | Full |

## 9.1 Argon2 Parameters Are Reduced Locally, Never Below the Floor

Full parameters make a local test suite noticeably slower, since every login test pays 100 ms.

Reducing them to the floor is acceptable; below it is not, and startup enforces that in local too. A developer machine that permits weaker-than-floor hashing would let a floor regression pass local testing.

## 9.2 Local Email Is Captured, Not Sent

A local SMTP capture server. `../09_TESTING/INTEGRATION_TESTING.md` §11.2 asserts message content.

A misconfigured local environment must not be able to send mail to a real address — particularly since `../08_SECURITY/PASSWORD_POLICY.md` §8.6's confirmation emails are triggered by test flows.

## 9.3 Egress Restrictions Apply Locally

Not a variable, and it belongs in this comparison because it is the difference most likely to be assumed away.

`ARCHITECTURE.md` §11.3: worker egress restrictions are part of the Compose network definition, so they apply wherever Compose runs. A developer machine permitting internal reachability would let an SSRF defence be removed from application code and still pass local testing.

---

# 10. The `.env.example` Template

```bash
# ─────────────────────────────────────────────────────────────
# InspectWP configuration template
#
# Copy to .env and replace every CHANGE_ME value.
# .env is git-ignored. Never commit real values.
#
# The application will REFUSE TO START if any CHANGE_ME
# placeholder remains, or if any secret is below its minimum
# length. That is deliberate — see ENVIRONMENT_VARIABLES.md §8.
# ─────────────────────────────────────────────────────────────

ENVIRONMENT=local
DEBUG=true
LOG_LEVEL=DEBUG

API_BASE_URL=http://localhost:8000
APP_BASE_URL=http://localhost:3000
CORS_ALLOWED_ORIGINS=http://localhost:3000
TRUSTED_PROXIES=

# ── Secrets ──────────────────────────────────────────────────
# Generate each with:  openssl rand -base64 32
# Each MUST be distinct. Reusing one for two purposes is
# rejected at startup — see §6.2.

DATABASE_URL=postgresql+psycopg://inspectwp:CHANGE_ME@postgres:5432/inspectwp
REDIS_URL=redis://redis:6379/0
JWT_SECRET_KEY=CHANGE_ME_GENERATE_32_BYTES_MINIMUM
SECRET_KEY=CHANGE_ME_MUST_DIFFER_FROM_JWT_SECRET_KEY
STORAGE_ACCESS_KEY=CHANGE_ME
STORAGE_SECRET_KEY=CHANGE_ME
STORAGE_ENCRYPTION_KEY=CHANGE_ME_GENERATE_32_BYTES_BASE64
BACKUP_ENCRYPTION_KEY=CHANGE_ME_GENERATE_32_BYTES_BASE64
SMTP_PASSWORD=CHANGE_ME

# ── Authentication ───────────────────────────────────────────
ACCESS_TOKEN_MINUTES=15
REFRESH_TOKEN_DAYS=30
REFRESH_TOKEN_ABSOLUTE_DAYS=180
JWT_ISSUER=http://localhost:8000
JWT_AUDIENCE=inspectwp-api
JWT_ACTIVE_KID=2026-07

# ── Password hashing ─────────────────────────────────────────
# Floors are enforced at startup. Lower values are refused.
ARGON2_MEMORY_COST=65536
ARGON2_TIME_COST=3
ARGON2_PARALLELISM=4

# ── Rate limiting ────────────────────────────────────────────
# NOTE: per-domain scan limits are NOT configurable. They are
# constants in code and cannot be raised. See §6.7.
RATE_LIMIT_AUTHENTICATED_PER_MINUTE=300
LOGIN_ATTEMPTS_PER_IP_15M=10
LOGIN_ATTEMPTS_PER_EMAIL_15M=5

# ── Scanner ──────────────────────────────────────────────────
SCAN_TIMEOUT_SECONDS=120
SCAN_MAX_RESPONSE_BYTES=5242880
SCAN_MAX_DECOMPRESSION_RATIO=100
# The user agent identifies the scanner honestly and is not
# configurable to a browser string. See §6.9.

# ── AI ───────────────────────────────────────────────────────
# Defaults to disabled. Enabling sends data to an inference
# provider — decide deliberately. See §6.11.
AI_ENABLED=false
AI_PRIVACY_TIER=1
AI_PROVIDER=ollama
# A fallback whose tier exceeds AI_PRIVACY_TIER is refused
# at startup. See §6.12.
AI_FALLBACK_PROVIDER=

# ── Storage and email ────────────────────────────────────────
STORAGE_ENDPOINT=http://minio:9000
STORAGE_BUCKET=inspectwp-reports
SMTP_HOST=mailhog
SMTP_PORT=1025
SMTP_FROM_ADDRESS=noreply@localhost

# ── Frontend ─────────────────────────────────────────────────
# NEXT_PUBLIC_ values are inlined into the client bundle.
# Never put a secret behind this prefix. See §4.3.
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_APP_ENV=local
NEXT_TELEMETRY_DISABLED=1
```

## 10.1 Placeholders Are Obviously Invalid

`CHANGE_ME_GENERATE_32_BYTES_MINIMUM`, never a plausible random value.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §6.2: a plausible example gets copied into production by someone in a hurry, and then production runs on a key published in a public repository. Step ④ of §8.1 rejects every placeholder, so the mistake cannot survive a deployment.

## 10.2 The Template Explains Refusals in Advance

The comments state that the application will refuse to start on a remaining placeholder or a short secret.

Someone hitting a startup failure has already been told why, which turns a confusing error into a confirmed expectation.

## 10.3 The Template Documents What Is Deliberately Absent

The per-domain limit note in the rate limiting section exists because the absence of a variable is invisible.

Someone looking for a way to raise the limit for a large customer finds the explanation rather than assuming it was overlooked — and `../08_SECURITY/RATE_LIMITING.md` §7.2 is the full reasoning.

---

# 11. Rules

| Rule |
|------|
| All configuration comes from the environment |
| One configuration module per service reads the environment |
| Every variable is typed and parsed once at startup |
| Every secret is declared `SecretStr` |
| Units appear in variable names, never only in comments |
| No variable name contains an environment name |
| `NEXT_PUBLIC_` marks a value as public by definition |
| The secret set is kept small; configuration is not treated as secret |
| Argon2 parameters and the CORS allowlist are configuration, not secrets |
| Per-domain scan limits have no variable and are constants in code |
| The scanner user agent is honest and not configurable |
| `AI_ENABLED` defaults to `false` |
| A fallback provider exceeding the privacy tier fails at startup |
| Every validation failure exits; none warns |
| Failures name the variable, never the value |
| `SECRET_KEY` must differ from `JWT_SECRET_KEY` |
| Argon2 parameters below the floor fail at startup |
| `DEBUG=true` with `ENVIRONMENT=production` fails at startup |
| `TRUSTED_PROXIES` is required in staging and production |
| A CORS wildcard fails at startup |
| Production requires `sslmode=verify-full` |
| Secret fingerprints are logged; values never are |
| Disabled optional features are logged |
| `.env.example` placeholders are obviously invalid |
| Placeholder values are rejected at startup |
| The template documents deliberate absences |
| Argon2 parameters may be reduced locally, never below the floor |
| Local email is captured, never sent |

---

# 12. Summary

Configuration comes entirely from the environment, is read by exactly one module per service, and is typed and validated once at startup. The single-module rule pays off three ways: a variable-name typo fails at startup rather than at first use, the complete variable set is enumerable from one file, and the Phase 3 migration to a secret manager touches one module rather than every call site.

The governing behaviour is that **every validation failure exits and none warns**. A warning about a weak signing key is a warning nobody reads — the service starts, works, and is insecure until someone notices. Fourteen checks run at startup, and three of them exist because their failure is otherwise completely silent: an empty `TRUSTED_PROXIES` either buckets every user together or trusts attacker-supplied headers with no error either way; a `SECRET_KEY` reused as `JWT_SECRET_KEY` works fine until a rotation breaks the other function; and `DEBUG=true` in production produces stack traces containing connection strings, which is exactly what someone enables mid-incident to diagnose something.

Two absences in this document are as deliberate as anything present. There is **no variable for the per-domain scan limits**, because a variable would eventually be raised for a large customer and the ethical commitment to scanned websites would stop being true — so the limits are constants in code, and the template says so, because the absence of a variable is otherwise invisible to someone looking for it. And there is no option to change the scanner's user agent to a browser string, because a scanner that disguises itself is behaving deceptively toward a site owner who has every right to know who is requesting their pages.

The secret set is kept deliberately small — fifteen — because treating configuration as secret produces an environment file where the values that matter are indistinguishable from the ones that do not, which makes rotation error-prone and commit review noisy. Argon2 parameters are configuration rather than secrets, since they travel in the PHC string alongside every hash anyway; what matters is the enforced floor, not their concealment.

Two defaults encode a decision rather than a preference. `AI_ENABLED=false` means a deployment that has not deliberately decided about third-party inference does not send data to one. And a fallback provider whose privacy tier exceeds the configured tier fails at startup, because otherwise a Tier 1 deployment would silently route findings to a public API during a local model outage.

Finally, `.env.example` uses obviously-invalid placeholders and explains the refusals in advance. A plausible-looking example value gets copied into production by someone in a hurry; placeholder rejection at startup means that mistake cannot survive a deployment, and the template's comments turn a confusing startup error into a confirmed expectation.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `HTTPS.md`
- `BACKUPS.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../06_AI/PROVIDERS.md`
- `../08_SECURITY/README.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/PASSWORD_POLICY.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/PRIVACY.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/API_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/CI_PIPELINE.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Environment Variables specification |
