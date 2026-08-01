# InspectWP - API Rate Limiting

**Project:** InspectWP  
**Document:** Rate Limiting & Quotas  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how InspectWP limits request volume and enforces plan quotas.

Rate limiting protects four things at once, and the design must serve all four rather than treating limiting as generic throttling.

**The platform.** A modular monolith shares one FastAPI process pool, one PostgreSQL instance, and one Celery cluster (`../01_ARCHITECTURE/ARCHITECTURE.md` §1). One abusive client can degrade every tenant.

**Scanned websites.** Every Full Scan issues outbound HTTP requests against a customer's website. `../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits InspectWP to respecting website availability, avoiding denial-of-service behaviour, and respecting rate limits. An unthrottled scan API would make InspectWP an amplification tool pointed at the very sites it protects — the most serious ethical failure this product could commit.

**Authentication.** `/auth/login` is the primary target of credential-stuffing traffic. Rate limiting is the main control that makes it uneconomic.

**The business model.** `../00_OVERVIEW/01_PRD.md` §6 defines a Free User with a monthly scan limit and a Premium User with unlimited scans and a priority queue. Quotas are the mechanism that makes those tiers real.

---

# 2. Scope

## In Scope

- Rate limit buckets, algorithm, and identity resolution
- Response headers and the `429` contract
- Authentication endpoint protection and lockout
- Scan concurrency limits and monthly scan quotas
- Report generation and AI limits
- API key limits (Phase 2)
- Client backoff guidance

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Error object structure | `ERROR_HANDLING.md` |
| Authentication flows and token lifetimes | `AUTHENTICATION.md` |
| Outbound HTTP politeness *inside* a running scan | `../02_SCANNER/RULE_ENGINE.md` |
| Nginx and infrastructure-level protection | `../10_DEPLOYMENT/` |
| Web application firewall and DDoS mitigation | `../08_SECURITY/` |
| Pricing and plan definitions | `../00_OVERVIEW/01_PRD.md` |

---

# 3. Design Decisions

## 3.1 Layered Protection

Rate limiting operates at three layers, each catching what the layer below cannot see.

```
                     Internet
                        │
                        ▼
        ┌───────────────────────────────┐
        │  Layer 1 — Nginx / Edge       │
        │  Per-IP connection and        │
        │  request ceilings             │
        │  Blind to user identity       │
        └───────────────────────────────┘
                        │
                        ▼
        ┌───────────────────────────────┐
        │  Layer 2 — API Rate Limits    │
        │  Per user, per bucket         │
        │  Redis-backed, this document  │
        └───────────────────────────────┘
                        │
                        ▼
        ┌───────────────────────────────┐
        │  Layer 3 — Business Quotas    │
        │  Monthly scans, concurrency,  │
        │  plan limits                  │
        │  PostgreSQL-backed            │
        └───────────────────────────────┘
                        │
                        ▼
                  Service Layer
```

Layer 1 stops volumetric floods before they consume application workers. Layer 2 enforces fairness between authenticated tenants. Layer 3 enforces the commercial contract. A request must pass all three.

The distinction between layers 2 and 3 matters: exceeding a rate limit is transient and resolves by waiting seconds, while exceeding a monthly quota resolves only by waiting for the period to reset or upgrading. Both return `429`, but with different codes and radically different `Retry-After` values.

## 3.2 Sliding Window Counters

InspectWP uses a sliding window counter in Redis rather than a fixed window or a token bucket.

A fixed window permits a burst of double the limit across a boundary — 60 requests at 11:59:59 and 60 more at 12:00:01 against a 60-per-minute limit. A sliding window prevents that while remaining cheap: two counters and a weighted sum, versus the per-request timestamp set that a precise sliding log would require.

A token bucket was considered and rejected for read endpoints because burst allowance is exactly what a shared database does not want. It *is* used for the scan bucket, where a small burst is legitimate — a user adding five websites and scanning each — and where the real protection is concurrency, not request rate.

## 3.3 Buckets by Cost, Not by Route

Endpoints are grouped into buckets by the resource they consume. A findings query and a projects query both cost one indexed database read and share the read bucket. Starting a scan costs a worker, outbound bandwidth, and a third party's server capacity, so it gets its own bucket with a limit three orders of magnitude lower.

Per-route limits were rejected: they multiply configuration surface, and a client can exhaust the database by rotating across many cheap routes, which per-route limits do not prevent.

## 3.4 Limits Are Configuration

Every value in this document is supplied through configuration per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11. The documented numbers are the Phase 1 defaults. Plan limits in particular must be tunable without a deployment, because `../00_OVERVIEW/01_PRD.md` §19 lists pricing plans and API rate limits as open questions to be finalized commercially.

## 3.5 Fail Open on Limiter Failure, Fail Closed on Quota Failure

If Redis is unavailable, rate limiting fails open: requests proceed and the failure is logged at `ERROR`. Losing the limiter should not take down the API, and layer 1 still provides volumetric protection.

Quotas behave oppositely. If the quota check cannot be performed, scan creation is refused with `503 service_unavailable`. A quota is a commercial commitment, and permitting unlimited scans during an outage would be both a revenue leak and an ethical risk to scanned websites.

---

# 4. Identity Resolution

A limit applies to a principal, resolved in this order:

```
Request arrives
      │
      ▼
Valid access token?  ──── yes ──►  key = user:{user_id}
      │
      no
      │
      ▼
Valid API key?  ──── yes ──►  key = api_key:{key_id}   (Phase 2)
      │
      no
      │
      ▼
key = ip:{client_ip}
```

The client IP is taken from the leftmost trusted entry in `X-Forwarded-For`, with the trusted proxy set defined in configuration. Untrusted forwarded values are ignored; accepting a client-supplied `X-Forwarded-For` would let any caller bypass every IP-based limit by fabricating the header.

Authenticated requests are limited by user rather than by IP so that an agency behind one office NAT is not collectively throttled, and so a distributed attacker cannot evade limits by rotating addresses once authenticated.

Administrator accounts are subject to the same buckets. An administrator with unlimited request budget is an unlimited liability if the account is compromised.

---

# 5. Rate Limit Buckets

## 5.1 Bucket Definitions

| Bucket | Window | Authenticated Limit | Unauthenticated Limit | Applies To |
|--------|--------|--------------------:|----------------------:|------------|
| `read` | 1 minute | 300 | 60 | All `GET` endpoints except those below |
| `write` | 1 minute | 60 | — | `POST`, `PATCH`, `PUT`, `DELETE` except those below |
| `scan` | 1 hour | 30 | — | `POST /scans` |
| `status` | 1 minute | 600 | — | `GET /scans/{scan_id}/status` |
| `report` | 1 hour | 60 | — | `POST /scans/{scan_id}/reports`, `POST /reports/{report_id}/regenerate` |
| `download` | 1 minute | 30 | — | `GET /reports/{report_id}/download` |
| `auth` | 15 minutes | — | 20 | `/auth/login`, `/auth/register`, `/auth/refresh` |
| `auth_recovery` | 1 hour | — | 5 | `/auth/password/forgot`, `/auth/email/resend` |
| `knowledge_base` | 1 minute | 300 | 120 | `/knowledge-base`, `/security-checks` |
| `ai` | 1 hour | 100 | — | Endpoints that trigger AI generation |

## 5.2 Why the Status Bucket Is Generous

`API_GUIDELINES.md` §12 specifies a recommended two-second polling interval while a scan runs. A 30-second scan produces roughly 15 status requests; several concurrent scans and multiple browser tabs multiply that. At 600 per minute a user can poll ten concurrent scans from two tabs without approaching the limit.

The endpoint is cheap by design: progress state is read from Redis, not from PostgreSQL. Giving it a tight limit would push clients toward longer polling intervals and a worse experience, for no capacity benefit.

## 5.3 Why the Scan Bucket Is Hourly

A per-minute scan limit would prevent a legitimate burst — a user onboarding a project and scanning eight websites in two minutes. An hourly window permits that burst while capping sustained volume at 30 scans per hour, which is far above any human workflow and far below anything that could weaponize the platform.

Sustained scan volume is additionally bounded by monthly quotas (§7) and concurrency limits (§8), which are the controls that actually protect scanned websites.

## 5.4 Premium Multipliers

Premium accounts receive higher limits on the buckets where their workload is genuinely larger:

| Bucket | Free User | Premium User |
|--------|----------:|-------------:|
| `read` | 300/min | 600/min |
| `write` | 60/min | 120/min |
| `scan` | 30/hour | 120/hour |
| `status` | 600/min | 600/min |
| `report` | 60/hour | 200/hour |
| `download` | 30/min | 60/min |
| `ai` | 100/hour | 400/hour |

The `status` limit is not raised, because it is already well above any real need and raising it would only mask inefficient client polling.

---

# 6. Authentication Endpoint Protection

Authentication receives dedicated controls because generic rate limiting is insufficient against credential stuffing. An attacker distributing attempts across many IP addresses stays under any per-IP limit while still attacking one account.

## 6.1 Three Independent Counters

| Counter | Key | Threshold | Action |
|---------|-----|-----------|--------|
| Per IP | `auth:ip:{ip}` | 20 attempts / 15 min | `429 rate_limit_exceeded` |
| Per email | `auth:email:{email_hash}` | 10 failures / 15 min | `429 too_many_attempts`, 15 min lockout |
| Per email, sustained | `auth:email:day:{email_hash}` | 50 failures / 24 h | 24 h lockout, notify the account owner |

All three are evaluated. Passing the IP limit does not exempt a request from the per-email counters, which is precisely what defeats a distributed attack against one account.

Emails are hashed before use as Redis keys so that a Redis disclosure does not yield a list of registered addresses.

## 6.2 Progressive Delay

Between the fifth and tenth failure for one email, a deliberate delay is introduced before the response:

```
Failure   Delay
  1–4     none
  5       1s
  6       2s
  7       4s
  8       8s
  9       16s
  10      lockout for 15 minutes
```

The delay is applied to the *response*, not the credential comparison, so it cannot be used as a timing oracle for account existence. It also applies identically whether or not the email is registered, preserving the uniform-timing property required by `AUTHENTICATION.md` §7.4.

## 6.3 Lockout Response

```json
429 Too Many Requests
Retry-After: 847

{
  "error": {
    "code": "too_many_attempts",
    "message": "Too many failed sign-in attempts. Try again in 14 minutes.",
    "category": "business",
    "details": {
      "locked_until": "2026-07-31T11:56:14Z"
    },
    "retry_after": 847,
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/too_many_attempts"
  }
}
```

## 6.4 Counter Reset

A successful login clears the per-email failure counters immediately. A legitimate user who mistyped a password four times is not penalized once they succeed.

A completed password reset also clears them, because a locked-out user who resets their password has demonstrably proven mailbox control.

## 6.5 Recovery Endpoint Limits

`/auth/password/forgot` and `/auth/email/resend` are limited to five requests per hour per email address and five per hour per IP. These endpoints send email, so an unthrottled endpoint is both a mail-bombing vector against a user and a reputation risk for the platform's sending domain.

Both endpoints return `202 Accepted` with a non-disclosing message even when rate limited by email, so the response cannot be used to determine whether an address is registered.

---

# 7. Scan Quotas

Rate limits bound request rate. Quotas bound total consumption over a billing period, and they are what implement the plan tiers in `../00_OVERVIEW/01_PRD.md` §6.

## 7.1 Phase 1 Quotas

| Quota | Free User | Premium User | Reset |
|-------|----------:|-------------:|-------|
| Full Scans per month | 25 | unlimited | Calendar month, UTC |
| Verification Scans per month | 100 | unlimited | Calendar month, UTC |
| Concurrent running scans | 1 | 5 | Continuous |
| Websites | 3 | 50 | — |
| Projects | 1 | 20 | — |
| Report generations per month | 50 | unlimited | Calendar month, UTC |
| Scan history retention | 90 days visible | unlimited | — |

Two design notes.

**Verification Scans are metered separately and generously.** A Verification Scan runs only the rules associated with selected findings and completes in under ten seconds (`../02_SCANNER/RULE_ENGINE.md` §18). Charging it against the Full Scan quota would discourage the exact behaviour the product wants: fix an issue, verify the fix, repeat.

**Retention limits visibility, never data.** `ADR-010` and `../03_DATABASE/scan_sessions.md` §18 make completed scans permanent and immutable. A Free User beyond 90 days does not lose scan history — it becomes inaccessible until the plan is upgraded. Deleting historical security data to enforce a pricing tier would violate the immutability guarantee the product is built on.

## 7.2 Quota Exhaustion

```json
429 Too Many Requests
Retry-After: 43200

{
  "error": {
    "code": "scan_quota_exceeded",
    "message": "You have used all 25 full scans included in your plan this month.",
    "category": "business",
    "details": {
      "quota": "full_scans_per_month",
      "limit": 25,
      "used": 25,
      "period_start": "2026-07-01T00:00:00Z",
      "period_end": "2026-08-01T00:00:00Z",
      "resets_at": "2026-08-01T00:00:00Z",
      "upgrade_url": "https://app.inspectwp.com/billing"
    },
    "retry_after": 43200,
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/scan_quota_exceeded"
  }
}
```

The `details` object is deliberately rich. The frontend can render an accurate message, an exact reset time, and an upgrade path without a second request.

## 7.3 Resource Limits Return 403

Website and project count limits are not rate limits — waiting does not help. They return `403 Forbidden`:

```json
403 Forbidden

{
  "error": {
    "code": "website_limit_reached",
    "message": "Your plan includes 3 websites. Remove a website or upgrade to add more.",
    "category": "authorization",
    "details": {
      "quota": "websites",
      "limit": 3,
      "used": 3,
      "upgrade_url": "https://app.inspectwp.com/billing"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/website_limit_reached"
  }
}
```

The status code distinction is meaningful: `429` means "come back later", `403` means "change something". A client should never schedule a retry for `403`.

## 7.4 Quota Introspection

Clients can read current consumption without triggering a failure:

```http
GET /api/v1/users/me/quotas
Authorization: Bearer <access_token>
```

```json
200 OK

{
  "plan": "free_user",
  "period_start": "2026-07-01T00:00:00Z",
  "period_end": "2026-08-01T00:00:00Z",
  "quotas": [
    {
      "quota": "full_scans_per_month",
      "limit": 25,
      "used": 18,
      "remaining": 7,
      "resets_at": "2026-08-01T00:00:00Z"
    },
    {
      "quota": "verification_scans_per_month",
      "limit": 100,
      "used": 34,
      "remaining": 66,
      "resets_at": "2026-08-01T00:00:00Z"
    },
    {
      "quota": "concurrent_scans",
      "limit": 1,
      "used": 0,
      "remaining": 1,
      "resets_at": null
    },
    {
      "quota": "websites",
      "limit": 3,
      "used": 2,
      "remaining": 1,
      "resets_at": null
    },
    {
      "quota": "projects",
      "limit": 1,
      "used": 1,
      "remaining": 0,
      "resets_at": null
    }
  ]
}
```

This endpoint is what lets the dashboard show "7 scans remaining this month" and disable the scan button before the user hits an error. Discovering a limit by failing is a poor experience in a paid product.

---

# 8. Scan Concurrency

Concurrency is the control that most directly protects scanned websites, and it is enforced independently of both rate limits and monthly quotas.

## 8.1 Per-User Concurrency

| Plan | Concurrent Running Scans |
|------|-------------------------:|
| Free User | 1 |
| Premium User | 5 |

Exceeding it returns `429` with code `scan_concurrency_exceeded` and names the blocking scans.

## 8.2 Per-Website Serialization

At most one scan may run against a single website at any time, on any plan. `../03_DATABASE/scan_sessions.md` §15 requires that a scan may only start if no conflicting scan is running.

```json
409 Conflict

{
  "error": {
    "code": "scan_already_running",
    "message": "A scan is already running for this website.",
    "category": "business",
    "details": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "running_scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "running_scan_status": "running",
      "started_at": "2026-07-31T11:41:52Z"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/scan_already_running"
  }
}
```

This returns `409` rather than `429` because it is a state conflict, not a rate problem. The remedy is to wait for a specific identified scan or cancel it — not to back off generically.

## 8.3 Per-Domain Global Limit

A limit that no plan can raise: **at most two concurrent scans against any single domain across the entire platform, and at most 10 scans per domain per hour.**

This exists because per-user limits cannot prevent a coordinated pattern. Twenty accounts each scanning `example.com` once would satisfy every per-user rule while directing twenty simultaneous scans at one server. Different users legitimately monitor the same public website (`../03_DATABASE/websites.md` §5), so this is a realistic scenario rather than a hypothetical one.

Requests exceeding the domain limit are queued rather than rejected, since the caller has done nothing wrong:

```json
202 Accepted

{
  "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
  "scan_status": "queued",
  "queue_position": 2,
  "estimated_start_at": "2026-07-31T11:44:30Z",
  "queue_reason": "domain_concurrency"
}
```

Of every control in this document, the per-domain limit is the one that most directly discharges the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13. Without it, a passive scanner is still capable of behaving like a distributed load generator.

## 8.4 Priority Queue

Premium scans are enqueued at higher priority, as promised in `../00_OVERVIEW/01_PRD.md` §6. Priority affects ordering only; it never bypasses per-website serialization or the per-domain limit.

```
Celery queue priorities

  premium_scan     priority 8
  free_scan        priority 5
  verification     priority 7
  report           priority 3
  ai               priority 2
```

Verification Scans sit above Free Full Scans regardless of plan. They are short, and they are the last step of a remediation loop — a user waiting to confirm a fix should not queue behind a full audit.

---

# 9. Report and AI Limits

## 9.1 Report Generation

| Limit | Free User | Premium User |
|-------|----------:|-------------:|
| Generations per hour | 60 | 200 |
| Generations per month | 50 | unlimited |
| Concurrent generations | 2 | 10 |
| Downloads per minute | 30 | 60 |

Reports are worker-executed and PDF rendering is memory-intensive, so concurrency is capped in addition to rate.

Requesting a report that already exists for the same scan, type, and format returns the existing report rather than generating a duplicate, per `../03_DATABASE/reports.md` §18. That reuse is not counted against the generation quota — returning a cached artifact costs nothing.

## 9.2 AI Generation

| Limit | Free User | Premium User |
|-------|----------:|-------------:|
| Generations per hour | 100 | 400 |
| Concurrent generations | 2 | 5 |

AI generation is metered because it has genuine per-call cost with commercial providers, and because a provider outage under load degrades the experience for everyone.

Exceeding the AI limit never blocks a scan or a report. AI output is supplementary under `../01_ARCHITECTURE/ARCHITECTURE.md` §4 — it explains verified findings and never determines them — so a report generated without an AI narrative is still complete and correct. The response carries `ai_summary: null` and an explanatory field rather than failing:

```json
{
  "report_id": "e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e",
  "status": "completed",
  "ai_summary": null,
  "ai_status": "rate_limited",
  "ai_message": "AI summary was not generated because the hourly limit was reached. Regenerate the report later to include it."
}
```

Degrading gracefully rather than failing is the correct behaviour for an optional enhancement, and it is what `ADR-015`'s provider abstraction is designed to make possible.

---

# 10. Response Headers

## 10.1 Headers on Every Rate-Limited Response

```http
HTTP/1.1 200 OK
X-RateLimit-Limit: 300
X-RateLimit-Remaining: 287
X-RateLimit-Reset: 1785499260
X-RateLimit-Bucket: read
```

| Header | Meaning |
|--------|---------|
| `X-RateLimit-Limit` | Bucket ceiling for the current window |
| `X-RateLimit-Remaining` | Requests remaining in the current window |
| `X-RateLimit-Reset` | Unix epoch seconds at which the window resets |
| `X-RateLimit-Bucket` | Which bucket was consumed |

`X-RateLimit-Bucket` is included because a client hitting a limit needs to know *which* limit. Without it, a developer seeing `429` on a page that issues several kinds of request cannot tell whether they exhausted reads, writes, or scans.

All four headers are exposed through CORS per `API_GUIDELINES.md` §17, so browser clients can read them.

## 10.2 Rate Limit Exceeded

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 34
X-RateLimit-Limit: 300
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1785499260
X-RateLimit-Bucket: read

{
  "error": {
    "code": "rate_limit_exceeded",
    "message": "Rate limit exceeded for the read bucket. Retry in 34 seconds.",
    "category": "business",
    "details": {
      "bucket": "read",
      "limit": 300,
      "window_seconds": 60,
      "resets_at": "2026-07-31T11:43:20Z"
    },
    "retry_after": 34,
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:46Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/rate_limit_exceeded"
  }
}
```

`Retry-After` is always present on `429` and is authoritative. A client that respects it will never be limited twice in a row.

## 10.3 Quota Headers

Endpoints governed by a quota additionally return:

```http
X-Quota-Limit: 25
X-Quota-Remaining: 7
X-Quota-Reset: 1786060800
X-Quota-Name: full_scans_per_month
```

This lets the frontend keep its "scans remaining" indicator accurate after every scan creation without polling `/users/me/quotas`.

---

# 11. Client Guidance

## 11.1 Handling 429

```
Response is 429
      │
      ▼
Read Retry-After
      │
      ▼
code == rate_limit_exceeded?
      │
      ├── yes ──► wait Retry-After, retry (transient)
      │
      ├── too_many_attempts ──► show countdown, do not auto-retry
      │
      ├── scan_quota_exceeded ──► show quota state and upgrade path,
      │                           do not auto-retry
      │
      └── scan_concurrency_exceeded ──► poll the blocking scan,
                                        retry when it finishes
```

Only `rate_limit_exceeded` should be retried automatically. The others require a user decision, and automatic retries against them waste budget and produce confusing interfaces.

## 11.2 Proactive Avoidance

| Practice | Effect |
|----------|--------|
| Watch `X-RateLimit-Remaining` and slow down below 10% | Avoids `429` entirely |
| Poll `/scans/{id}/status` at 2s, not 200ms | Stays far inside the status bucket |
| Stop polling on a terminal status | Eliminates the most common source of wasted requests |
| Request `limit=100` instead of four pages of 25 | One quarter of the request count for the same data |
| Cache Knowledge Base responses per `API_GUIDELINES.md` §11 | Removes repeat traffic for content that changes rarely |
| Read `/users/me/quotas` on load, not per action | One request instead of one per interaction |
| Disable the scan button when the quota is exhausted | Turns an error into a clear affordance |

## 11.3 Anti-Patterns

| Anti-Pattern | Consequence |
|--------------|-------------|
| Ignoring `Retry-After` and retrying immediately | Sustained `429`, and possible edge-layer blocking |
| Retrying `403` limits | Never succeeds; the plan must change first |
| Polling status faster than 1s | Exhausts an otherwise generous bucket |
| Continuing to poll a completed scan | Pure waste; the value cannot change |
| Retrying `POST /scans` without `Idempotency-Key` | Duplicate scans, doubled quota consumption |
| Parsing `message` to detect limits | Use `code` and headers; messages change |

---

# 12. Phase 2 — API Key Limits

The Public API introduces API keys (`AUTHENTICATION.md` §17.1) with their own buckets, so a misbehaving integration cannot consume the interactive budget of the human who owns it.

| Bucket | Window | Limit |
|--------|--------|------:|
| `api_read` | 1 minute | 1,000 |
| `api_write` | 1 minute | 200 |
| `api_scan` | 1 hour | 200 |
| `api_report` | 1 hour | 300 |

API key limits are per key, so an account can grant one integration a large budget and another a small one. Scan quotas remain per account — a key cannot create scan capacity that the plan does not include, since the quota protects scanned websites rather than platform capacity.

Keys additionally support optional per-key overrides below the plan ceiling, so a CI integration can be given a deliberately small budget as a blast-radius control.

---

# 13. Implementation Requirements

| Requirement | Detail |
|-------------|--------|
| Storage | Redis, with keys namespaced `rl:{bucket}:{principal}:{window}` |
| Algorithm | Sliding window counter using two adjacent fixed windows and a weighted sum |
| Atomicity | Increment and evaluate in a single Lua script to avoid a race between check and increment |
| Key TTL | Twice the window length, so counters self-expire |
| Middleware order | Rate limiting runs after authentication and before authorization, so the principal is known but no expensive work has occurred |
| Header injection | Applied to every response, including errors, by the same middleware |
| Fail-open | Redis unavailability logs at `ERROR` and allows the request |
| Quota storage | PostgreSQL, counted from `scan_sessions` within the period; cached in Redis for 60 seconds |
| Quota atomicity | Concurrency and quota checks performed inside the scan-creation transaction with a row lock on the user, so two simultaneous requests cannot both pass a limit of one |
| Domain limiting | Keyed on the normalized domain from `websites.normalized_domain`, so `example.com` and `www.example.com` share a limit |
| Metrics | Per-bucket allow and deny counters exported for alerting |
| Configuration | All values read from environment configuration; no literals in code |

The quota atomicity requirement is the subtle one. A naive check-then-insert lets two concurrent `POST /scans` requests both observe `used = 24` against a limit of 25 and both proceed. The check must occur under the same lock as the insert.

---

# 14. Monitoring

| Signal | Alert Condition | Indicates |
|--------|-----------------|-----------|
| `auth` bucket denials | Sharp rise across many IPs | Credential-stuffing campaign |
| Per-email lockouts | Rise concentrated on few accounts | Targeted account attack |
| `scan` bucket denials | Sustained rise for one user | Misconfigured integration or abuse |
| Domain concurrency queueing | Repeated queueing for one domain | Possible coordinated scanning of one target |
| Limiter fail-open events | Any occurrence | Redis degradation; the platform is unprotected at layer 2 |
| Quota exhaustion rate | High proportion of Free Users exhausting monthly scans | Plan limits may be mispriced |
| `429` rate by client | One client dominating | Client-side retry defect |

The domain concurrency signal deserves standing attention. A spike there is the earliest indication that InspectWP is being used to direct traffic at a single target, which is the abuse scenario the product must never enable.

---

# 15. Testing Requirements

| Test | Assertion |
|------|-----------|
| Bucket enforcement | The limit-plus-one request returns `429` with correct headers |
| Window sliding | No burst of double the limit is possible across a window boundary |
| Header accuracy | `X-RateLimit-Remaining` decrements correctly and reaches zero exactly at the limit |
| `Retry-After` correctness | Waiting the stated duration allows the next request |
| Per-user isolation | Exhausting one user's bucket does not affect another |
| IP fallback | Unauthenticated requests are limited by IP, and forged `X-Forwarded-For` is ignored |
| Login lockout | Ten failures lock the account; a successful login clears the counters |
| Progressive delay | Delay applies identically for registered and unregistered emails |
| Quota atomicity | Concurrent scan creations cannot exceed the quota by one |
| Concurrency atomicity | Concurrent requests cannot both start a scan on one website |
| Domain limit | A third concurrent scan on one domain is queued, not rejected |
| Fail-open | With Redis unavailable, requests succeed and an `ERROR` is logged |
| Fail-closed | With the quota store unavailable, scan creation returns `503` |
| AI degradation | Exceeding the AI limit yields a complete report with `ai_status: rate_limited` |
| Report reuse | Requesting an existing report does not consume generation quota |
| Premium multipliers | Premium accounts receive the documented higher limits |

---

# 16. Summary

InspectWP applies rate limiting in three layers: volumetric protection at the edge, per-user sliding-window buckets in the application, and business quotas backed by PostgreSQL.

Buckets are grouped by cost rather than by route, so cheap reads share a generous limit while scan creation — which consumes a worker, outbound bandwidth, and a third party's server capacity — is limited three orders of magnitude lower. Authentication receives dedicated per-IP, per-email, and sustained counters with progressive delay, because generic limiting cannot stop an attack distributed across addresses against one account.

Quotas implement the commercial plan tiers, and they are introspectable at `/users/me/quotas` so clients can present remaining capacity instead of discovering limits by failing. Rate exhaustion returns `429` with an authoritative `Retry-After`; resource limits return `403`, because waiting will not help. Retention limits visibility rather than deleting data, preserving the immutability guarantee in `ADR-010`.

The control that matters most ethically is the per-domain concurrency limit, which no plan can raise. Per-user limits alone cannot prevent many accounts from converging on one target, and without a global per-domain ceiling a passive scanner still behaves like a distributed load generator. That limit is how the availability commitment in the Project Vision is actually enforced rather than merely stated.

---

# 17. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `scans.md`
- `reports.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/scan_sessions.md`
- `../08_SECURITY/`
- `../10_DEPLOYMENT/`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Rate Limiting & Quotas specification |
