# InspectWP - Frontend API Client

**Project:** InspectWP  
**Document:** API Client Layer  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the single layer through which the InspectWP web application communicates with the backend.

Every request the application makes passes through one fetch wrapper. That wrapper attaches the access token, serializes query parameters in the grammar the API expects, maps failures into typed errors, coordinates token refresh across concurrent requests, and enforces the retry rules the API declares.

Centralizing this is not stylistic. `../04_API/AUTHENTICATION.md` §16.1 defines exactly one correct reaction to `401 token_expired` — refresh once, retry once, then sign out. If that logic lives in three places it will be wrong in two of them, and the failure mode is either an infinite refresh loop or a user signed out mid-task. Similarly, `../04_API/ERROR_HANDLING.md` §7 declares each error code's retryability, and a component that retries a `422` will fail identically while consuming rate limit budget.

One wrapper, one implementation of each contract rule.

---

# 2. Scope

## In Scope

- The client layer structure
- The fetch wrapper and its request pipeline
- Query parameter serialization matching the API filter grammar
- Token attachment and the refresh coordinator
- The typed error model
- Retry strategy
- Request and response interception
- Generated types and end-to-end type safety

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Query caching, keys, invalidation | `STATE_MANAGEMENT.md` |
| Session lifecycle and route protection | `AUTH_FLOW.md` |
| Error presentation | `ERROR_BOUNDARIES.md` |
| Form-level error mapping | `FORMS.md` §6 |
| The HTTP contract itself | `../04_API/` |

---

# 3. Layer Structure

```
services/api/
├── client.ts              the fetch wrapper
├── config.ts              base URL, timeouts, constants
├── errors.ts              ApiError and classification helpers
├── refresh.ts             refresh coordinator
├── serialize.ts           query parameter serialization
├── queryKeys.ts           TanStack Query keys
└── endpoints/
    ├── auth.ts
    ├── users.ts
    ├── profile.ts
    ├── projects.ts
    ├── websites.ts
    ├── scans.ts
    ├── findings.ts
    ├── reports.ts
    └── knowledgeBase.ts

services/generated/
└── schema.ts              generated from openapi.json
```

## 3.1 Layer Contract

```
Feature query hook              features/*/api/queries.ts
        │  React · caching · keys
        ▼
Endpoint function               services/api/endpoints/*.ts
        │  typed · React-free · one function per operation
        ▼
API client                      services/api/client.ts
        │  token · serialization · errors · retry · refresh
        ▼
fetch
```

| Layer | Owns | Must Not |
|-------|------|----------|
| Query hooks | Cache keys, stale times, invalidation | Call `fetch` or `apiClient` directly |
| Endpoint functions | Path construction, request and response types | Contain React, caching, or error presentation |
| API client | Transport concerns | Know about specific resources |

Endpoint modules map one-to-one onto the resource documents in `../04_API/`, preserving the naming chain established in `../04_API/README.md` §8.

## 3.2 Components Never Reach Past Hooks

A component that imports from `services/api/endpoints/` bypasses the query cache, its keys, and its invalidation — reintroducing the second source of truth that `STATE_MANAGEMENT.md` §3.2 exists to prevent. This is enforced by lint rule.

---

# 4. Configuration

```ts
// services/api/config.ts
export const API_CONFIG = {
  baseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1',
  timeout: 15_000,
  downloadTimeout: 120_000,
  maxRetries: 3,
  retryBaseDelayMs: 1000,
  retryMaxDelayMs: 8000,
} as const
```

| Setting | Value | Reasoning |
|---------|------:|-----------|
| `timeout` | 15s | Well above the 300 ms p95 budget in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21, tight enough to fail before a user reloads |
| `downloadTimeout` | 120s | Report downloads stream multi-megabyte artifacts (`../04_API/reports.md` §9.3) |
| `maxRetries` | 3 | Matches the client guidance in `../04_API/ERROR_HANDLING.md` §7.1 |

The base URL includes `/api/v1`. `../04_API/VERSIONING.md` §3.1 makes the version a mandatory path segment with no unversioned alias, so it belongs in configuration rather than being assembled per request. Migrating to `v2` changes one environment variable, not two hundred call sites.

All configuration comes from environment variables, per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11.

---

# 5. The Fetch Wrapper

## 5.1 Request Pipeline

```
apiClient.get('/findings', { params })
        │
        ▼
1. Build URL          base + path + serialized params
        │
        ▼
2. Attach headers     Authorization · Content-Type · X-Request-ID
        │             Idempotency-Key · If-Match
        ▼
3. Apply timeout      AbortController
        │
        ▼
4. fetch
        │
        ▼
5. Inspect status
        │
   ┌────┴──────────────────────────────┐
   │                                   │
  2xx                                4xx / 5xx
   │                                   │
   ▼                                   ▼
6. Parse body                    7. Parse error envelope
   204 → undefined                   → ApiError
   binary → Blob                        │
   otherwise → JSON              ┌──────┴───────┐
   │                             │              │
   ▼                       token_expired    other
7. Return typed                  │              │
                                 ▼              ▼
                          8. Refresh       9. Retryable?
                             once             yes → backoff, retry
                             retry once       no  → throw
                             │
                             fail → sign out
```

## 5.2 Implementation

```ts
// services/api/client.ts
import { API_CONFIG } from './config'
import { ApiError, isRetryableError, parseErrorResponse } from './errors'
import { serializeParams } from './serialize'
import { getAccessToken, refreshAccessToken, clearSession } from './refresh'

interface RequestOptions {
  params?: Record<string, unknown>
  body?: unknown
  headers?: Record<string, string>
  idempotencyKey?: string
  ifMatch?: string
  timeout?: number
  signal?: AbortSignal
  responseType?: 'json' | 'blob'
  skipAuth?: boolean
  _isRetry?: boolean
}

async function request<T>(
  method: string,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const url = buildUrl(path, options.params)
  const requestId = crypto.randomUUID()

  const headers: Record<string, string> = {
    'X-Request-ID': requestId,
    ...options.headers,
  }

  if (!options.skipAuth) {
    const token = getAccessToken()
    if (token) headers.Authorization = `Bearer ${token}`
  }

  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
  if (options.ifMatch) headers['If-Match'] = options.ifMatch

  const controller = new AbortController()
  const timeoutId = setTimeout(
    () => controller.abort(),
    options.timeout ?? API_CONFIG.timeout,
  )

  try {
    const response = await fetch(url, {
      method,
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      credentials: 'include',
      signal: options.signal ?? controller.signal,
    })

    if (!response.ok) {
      const error = await parseErrorResponse(response, requestId)

      if (error.code === 'token_expired' && !options._isRetry && !options.skipAuth) {
        const refreshed = await refreshAccessToken()
        if (refreshed) {
          return request<T>(method, path, { ...options, _isRetry: true })
        }
        await clearSession()
        throw error
      }

      throw error
    }

    if (response.status === 204) return undefined as T
    if (options.responseType === 'blob') return (await response.blob()) as T
    return (await response.json()) as T
  } catch (cause) {
    if (cause instanceof ApiError) throw cause
    if (cause instanceof DOMException && cause.name === 'AbortError') {
      throw ApiError.timeout(requestId)
    }
    throw ApiError.network(requestId, cause)
  } finally {
    clearTimeout(timeoutId)
  }
}

export const apiClient = {
  get:    <T>(p: string, o?: RequestOptions) => request<T>('GET', p, o),
  post:   <T>(p: string, o?: RequestOptions) => request<T>('POST', p, o),
  patch:  <T>(p: string, o?: RequestOptions) => request<T>('PATCH', p, o),
  put:    <T>(p: string, o?: RequestOptions) => request<T>('PUT', p, o),
  delete: <T>(p: string, o?: RequestOptions) => request<T>('DELETE', p, o),
}
```

## 5.3 Details That Matter

**`credentials: 'include'` on every request.** The refresh token is an `HttpOnly` cookie scoped to `/api/v1/auth` (`../04_API/AUTHENTICATION.md` §3.4). Without this, the browser omits it and refresh fails.

**`X-Request-ID` is generated per request.** `../04_API/API_GUIDELINES.md` §6.1 accepts a client-supplied correlation identifier and echoes it. Generating it client-side means the frontend can log the value alongside its own diagnostics before the response arrives — including for a request that times out and therefore has no response to read it from.

**Access token from memory.** `getAccessToken()` reads an in-memory variable, never `localStorage`. `../04_API/AUTHENTICATION.md` §3.4 keeps it out of persistent storage so cross-site scripting cannot exfiltrate it.

**`_isRetry` prevents an infinite loop.** A refreshed request that still returns `token_expired` must not refresh again. `../04_API/AUTHENTICATION.md` §16.1 warns that retrying more than once after a single refresh risks an infinite loop.

**`204` returns `undefined`.** Parsing an empty body as JSON throws. `DELETE` operations across the API return `204 No Content`.

**Aborts become typed errors.** A timeout produces a real `ApiError` rather than a raw `DOMException`, so error handling has one shape.

---

# 6. Query Parameter Serialization

## 6.1 The Grammar to Match

`../04_API/FILTERING_AND_SORTING.md` defines the filter grammar exactly, and the client must produce it verbatim.

| Form | Produced |
|------|----------|
| Equality | `?severity=critical` |
| Membership | `?severity=critical,high` |
| Comparison | `?started_at[gte]=2026-07-01T00:00:00Z` |
| Boolean | `?is_open=true` |
| Sort | `?sort=severity,-detected_at` |
| Pagination | `?limit=50&cursor=eyJ2...` |

## 6.2 Implementation

```ts
// services/api/serialize.ts
export function serializeParams(params: Record<string, unknown>): string {
  const search = new URLSearchParams()

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue

    if (Array.isArray(value)) {
      if (value.length === 0) continue
      search.set(key, value.join(','))          // membership
      continue
    }

    if (typeof value === 'object') {
      for (const [op, operand] of Object.entries(value as Record<string, unknown>)) {
        if (operand === undefined || operand === null) continue
        search.set(`${key}[${op}]`, String(operand))   // comparison
      }
      continue
    }

    if (value instanceof Date) {
      search.set(key, value.toISOString())
      continue
    }

    search.set(key, String(value))
  }

  return search.toString()
}
```

```ts
serializeParams({
  website_id: '3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8',
  severity: ['critical', 'high'],
  is_open: true,
  detected_at: { gte: '2026-07-01T00:00:00Z' },
  sort: 'severity,-detected_at',
  limit: 50,
  cursor: undefined,
})

// website_id=3f7c2a91-...&severity=critical%2Chigh&is_open=true
// &detected_at%5Bgte%5D=2026-07-01T00%3A00%3A00Z
// &sort=severity%2C-detected_at&limit=50
```

## 6.3 Three Rules

**Empty values are omitted, never sent empty.** `../04_API/API_GUIDELINES.md` §6.3 rejects unrecognized parameters with `422`, and `?severity=` is an invalid filter value. Omitting is the only correct behaviour.

**Arrays become comma-separated, not repeated keys.** The API expects `?severity=critical,high`, not `?severity=critical&severity=high`. Repeated keys would be parsed as a single value containing a comma at best, and rejected at worst.

**Booleans are `true` and `false` only.** `../04_API/FILTERING_AND_SORTING.md` §4.7 rejects `1`, `0`, `yes`, and `on` with `invalid_type`, because permissive boolean parsing hides client bugs.

---

# 7. The Typed Error Model

## 7.1 `ApiError`

```ts
// services/api/errors.ts
export type ErrorCategory =
  | 'validation' | 'authentication' | 'authorization' | 'business'
  | 'scanner' | 'ai' | 'database' | 'infrastructure' | 'external_service'
  | 'network' | 'timeout'

export interface FieldError {
  field: string
  code: string
  message: string
  value?: unknown
  constraint?: Record<string, unknown>
}

export class ApiError extends Error {
  readonly code: string
  readonly category: ErrorCategory
  readonly status: number
  readonly requestId: string
  readonly timestamp: string
  readonly details?: Record<string, unknown>
  readonly retryAfter?: number
  readonly documentationUrl?: string

  get fieldErrors(): FieldError[] {
    return (this.details?.fields as FieldError[]) ?? []
  }

  static network(requestId: string, cause: unknown) { /* ... */ }
  static timeout(requestId: string) { /* ... */ }
}
```

The shape mirrors the error object in `../04_API/ERROR_HANDLING.md` §4.1 exactly, with two additions. `network` and `timeout` are client-side categories for failures where no response was received, so every failure path produces an `ApiError` and no component needs a second branch for transport problems.

## 7.2 Parsing

```ts
export async function parseErrorResponse(
  response: Response,
  requestId: string,
): Promise<ApiError> {
  try {
    const body = await response.json()
    if (body?.error) {
      return new ApiError({
        code: body.error.code,
        message: body.error.message,
        category: body.error.category,
        status: response.status,
        requestId: body.error.request_id ?? requestId,
        timestamp: body.error.timestamp,
        details: body.error.details,
        retryAfter: body.error.retry_after
          ?? parseRetryAfter(response.headers.get('Retry-After')),
        documentationUrl: body.error.documentation_url,
      })
    }
  } catch {
    // fall through
  }

  return new ApiError({
    code: 'unexpected_response',
    message: 'The server returned an unexpected response.',
    category: statusToCategory(response.status),
    status: response.status,
    requestId,
    timestamp: new Date().toISOString(),
  })
}
```

The fallback matters. A proxy error page, a gateway timeout, or an infrastructure failure may return HTML rather than the documented envelope. Without a fallback the client would throw a JSON parse error and lose the status code entirely.

## 7.3 Branch on `code`, Never on `message`

`../04_API/ERROR_HANDLING.md` §3.2 makes `code` the contract and `message` editorial:

```tsx
// ✅
if (error.code === 'website_not_verified') return <VerifyPrompt />

// ❌ breaks on any wording change
if (error.message.includes('must be verified')) return <VerifyPrompt />
```

## 7.4 Unknown Codes Fall Back to Category

```ts
export function errorPresentation(error: ApiError) {
  switch (error.code) {
    case 'website_not_verified':  return { kind: 'verify' }
    case 'scan_quota_exceeded':   return { kind: 'quota' }
    case 'plan_limit_exceeded':   return { kind: 'upgrade' }
    case 'resource_not_found':    return { kind: 'not-found' }
    case 'email_not_verified':    return { kind: 'verify-email' }
  }

  switch (error.category) {
    case 'validation':     return { kind: 'invalid' }
    case 'authorization':  return { kind: 'no-access' }
    case 'business':       return { kind: 'conflict' }
    case 'ai':             return { kind: 'silent' }
    case 'network':
    case 'timeout':
    case 'infrastructure': return { kind: 'retry' }
    default:               return { kind: 'generic' }
  }
}
```

The category fallback is what makes new error codes non-breaking, as `../04_API/VERSIONING.md` §4.1 requires. A client that failed closed on an unrecognized code would break on any additive release.

---

# 8. Retry Strategy

## 8.1 Retryability Comes From the Contract

```ts
const NEVER_RETRY = new Set([
  'validation_failed', 'malformed_request', 'unsupported_media_type',
  'payload_too_large', 'resource_not_found', 'method_not_allowed',
  'permission_denied', 'insufficient_scope', 'invalid_token',
  'token_revoked', 'token_reuse_detected', 'session_expired',
  'invalid_credentials', 'account_suspended', 'account_inactive',
  'finding_immutable', 'finding_already_resolved', 'scan_not_cancellable',
  'source_scan_required', 'blocked_target', 'endpoint_removed',
  'invalid_cursor', 'limit_exceeded', 'unsupported_filter',
  'unsupported_sort_field', 'idempotency_key_reuse',
])

const RETRY_CATEGORIES = new Set<ErrorCategory>([
  'infrastructure', 'database', 'external_service', 'network', 'timeout',
])

export function isRetryableError(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  if (NEVER_RETRY.has(error.code)) return false
  if (error.code === 'rate_limit_exceeded') return true
  if (error.code === 'scan_already_running') return true
  if (error.code === 'report_not_ready') return true
  return RETRY_CATEGORIES.has(error.category)
}
```

This set is derived directly from the `Retry` column in `../04_API/ERROR_HANDLING.md` §8. Retrying a `never` code fails identically while consuming rate limit budget.

## 8.2 Backoff

```ts
export function retryDelay(attempt: number, error: ApiError): number {
  if (error.retryAfter !== undefined) return error.retryAfter * 1000
  const base = Math.min(
    API_CONFIG.retryBaseDelayMs * 2 ** attempt,
    API_CONFIG.retryMaxDelayMs,
  )
  return Math.round(base * (0.8 + Math.random() * 0.4))
}
```

`Retry-After` overrides the schedule entirely. `../04_API/RATE_LIMITING.md` §10.2 makes it authoritative — it reflects real server capacity, and a client that respects it will never be limited twice in a row.

Jitter of ±20% prevents synchronized retries across tabs.

## 8.3 Mutations Never Retry Automatically

```ts
mutations: { retry: false }
```

`../04_API/API_GUIDELINES.md` §9 makes duplicate creation a real hazard: a repeated `POST /scans` without an idempotency key creates a second scan, consumes additional quota, and issues a second round of requests to the customer's website.

A user who wants to retry clicks the button again. That is an explicit action with the same idempotency key, which is safe by construction.

## 8.4 Idempotency Keys on Creation

```ts
// services/api/endpoints/scans.ts
export async function createScan(input: ScanCreateInput): Promise<Scan> {
  return apiClient.post('/scans', {
    body: input,
    idempotencyKey: crypto.randomUUID(),
  })
}
```

The key is generated once per user intent and reused if the same mutation is retried, so a network failure followed by a retry cannot produce two scans. `../04_API/API_GUIDELINES.md` §9 defines the server behaviour: a replayed key returns the original response with `Idempotency-Replayed: true`.

---

# 9. Token Refresh Coordination

## 9.1 The Concurrency Problem

Six widgets mount simultaneously on the dashboard. The access token has just expired. All six receive `401 token_expired` and all six attempt to refresh.

`../04_API/AUTHENTICATION.md` §8.2 treats a consumed refresh token as evidence of theft: the first refresh consumes the token, and the remaining five present a consumed token, which revokes the entire session family and signs the user out.

A 10-second grace window exists server-side (`../04_API/AUTHENTICATION.md` §8.5), but relying on it is wrong. The document is explicit that the frontend must serialize refresh calls through a single shared promise.

## 9.2 The Coordinator

```ts
// services/api/refresh.ts
let accessToken: string | null = null
let refreshPromise: Promise<boolean> | null = null

export function getAccessToken(): string | null {
  return accessToken
}

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export async function refreshAccessToken(): Promise<boolean> {
  if (refreshPromise) return refreshPromise

  refreshPromise = (async () => {
    try {
      const response = await fetch(`${API_CONFIG.baseUrl}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'X-Request-ID': crypto.randomUUID() },
      })

      if (!response.ok) {
        accessToken = null
        return false
      }

      const data = await response.json()
      accessToken = data.access_token
      scheduleProactiveRefresh(data.expires_in)
      return true
    } catch {
      accessToken = null
      return false
    } finally {
      refreshPromise = null
    }
  })()

  return refreshPromise
}
```

Concurrent callers receive the same promise. One network call, one token rotation, one outcome.

## 9.3 Proactive Refresh

```ts
function scheduleProactiveRefresh(expiresIn: number): void {
  clearTimeout(refreshTimer)
  const delayMs = Math.max((expiresIn - 60) * 1000, 5_000)
  refreshTimer = setTimeout(() => { void refreshAccessToken() }, delayMs)
}
```

Refreshing 60 seconds before expiry means the reactive path in §5.2 is a safety net rather than the normal case. Users never experience a request failing and being retried, which matters most for long-lived sessions — an agency dashboard left open all afternoon refreshes silently.

## 9.4 The Refresh Request Bypasses the Wrapper

`/auth/refresh` uses raw `fetch` rather than `apiClient`. Routing it through the wrapper would mean a failed refresh triggers the wrapper's `token_expired` handling, which calls refresh — a recursive loop.

It also needs no `Authorization` header, since it authenticates with the cookie alone.

## 9.5 The Token Lives Only in Memory

`accessToken` is a module-level variable. It is never written to `localStorage`, `sessionStorage`, a cookie, or the query cache.

`../04_API/AUTHENTICATION.md` §3.4 chose this deliberately: `localStorage` is readable by any script on the origin, so a single cross-site scripting flaw would leak the credential. Keeping it in memory means the cost of a page reload is one silent refresh, and the cost of a script injection is not a stolen session.

`AUTH_FLOW.md` §4 covers session bootstrap on load.

---

# 10. Request and Response Interception

Interception is expressed as explicit stages in the pipeline rather than as a registry of pluggable handlers. A registry makes request behaviour depend on module import order, which is untestable and produces bugs that reproduce only in production builds.

## 10.1 Request Stages

| Stage | Applied To | Effect |
|-------|-----------|--------|
| Correlation | Every request | Generates and attaches `X-Request-ID` |
| Authentication | Unless `skipAuth` | Attaches `Authorization: Bearer` |
| Content type | Body-bearing requests | Sets `application/json` |
| Idempotency | Creation mutations | Attaches `Idempotency-Key` |
| Concurrency | Guarded updates | Attaches `If-Match` |
| Serialization | Requests with params | Applies the filter grammar |
| Timeout | Every request | Attaches an `AbortController` signal |

## 10.2 Response Stages

| Stage | Condition | Effect |
|-------|-----------|--------|
| Success parse | `2xx` | JSON, Blob, or `undefined` for `204` |
| Error parse | `4xx`, `5xx` | Builds `ApiError` from the envelope |
| Refresh | `401 token_expired`, first attempt | Refreshes and retries once |
| Session clear | Refresh failed | Clears session and redirects |
| Rate limit capture | `X-RateLimit-*` present | Records remaining budget |
| Deprecation capture | `Deprecation` header present | Logs a development warning |

## 10.3 Rate Limit Awareness

```ts
function captureRateLimit(response: Response): void {
  const remaining = response.headers.get('X-RateLimit-Remaining')
  const limit = response.headers.get('X-RateLimit-Limit')
  const bucket = response.headers.get('X-RateLimit-Bucket')
  if (!remaining || !limit) return

  rateLimitStore.set(bucket ?? 'default', {
    remaining: Number(remaining),
    limit: Number(limit),
    resetAt: Number(response.headers.get('X-RateLimit-Reset')) * 1000,
  })
}
```

`../04_API/RATE_LIMITING.md` §11.2 recommends slowing down below 10% remaining. The client uses this to lengthen polling intervals under pressure rather than continuing at full rate until it receives a `429`. `X-RateLimit-Bucket` is what makes this actionable — without it, a client cannot tell which of several limits it is approaching.

## 10.4 Deprecation Warnings

```ts
if (process.env.NODE_ENV !== 'production') {
  const deprecation = response.headers.get('Deprecation')
  if (deprecation) {
    console.warn(
      `[InspectWP API] Deprecated endpoint: ${method} ${path}\n` +
      `  ${deprecation}\n` +
      `  Sunset: ${response.headers.get('Sunset')}\n` +
      `  Migration: ${parseLinkHeader(response.headers.get('Link'))}`,
    )
  }
}
```

`../04_API/VERSIONING.md` §6.2 emits `Deprecation`, `Sunset`, and `Link` headers throughout the deprecation window, and §6.5 notes that response headers reach the developer actually calling the endpoint — who is rarely the person subscribed to the changelog. Surfacing them in the development console is how that signal lands.

Suppressed in production, where the warning has no audience.

---

# 11. Type Safety

## 11.1 Generation Pipeline

```
API repository
      │
      ▼
openapi.json                      ../04_API/openapi.md §8
      │
      ▼
Code generation                   build step
      │
      ▼
services/generated/schema.ts
      │
      ▼
types/api.ts                      curated re-exports
      │
      ▼
Endpoints · hooks · components
```

```json
{
  "scripts": {
    "generate:api": "openapi-typescript $API_SCHEMA_URL -o src/services/generated/schema.ts",
    "prebuild": "npm run generate:api",
    "typecheck": "tsc --noEmit"
  }
}
```

## 11.2 Curated Re-Exports

```ts
// types/api.ts
import type { components } from '@/services/generated/schema'

type S = components['schemas']

export type User = S['User']
export type Profile = S['Profile']
export type Project = S['Project']
export type Website = S['Website']
export type Scan = S['Scan']
export type ScanArtifact = S['ScanArtifact']
export type Finding = S['Finding']
export type FindingEvidence = S['FindingEvidence']
export type Report = S['Report']
export type KnowledgeBaseArticle = S['KnowledgeBaseArticle']
export type SecurityCheck = S['SecurityCheck']

export type Severity = S['Severity']
export type Confidence = S['Confidence']
export type ScanStatus = S['ScanStatus']
export type ScanType = S['ScanType']
export type FindingStatus = S['FindingStatus']
export type ReportType = S['ReportType']
export type ReportFormat = S['ReportFormat']
export type WebsiteStatus = S['WebsiteStatus']

export type PaginationMeta = S['PaginationMeta']
export interface ListResponse<T> { data: T[]; pagination: PaginationMeta }
```

Application code imports from `types/api.ts` only. The indirection absorbs a generator change or a schema reorganization in one file, and it gives the codebase names shorter than `components['schemas']['Finding']`.

## 11.3 Types Are Never Hand-Written

`../04_API/openapi.md` §10.2 makes generation a build step so that a contract change surfaces as a compile error rather than as a runtime `undefined`.

A hand-written `Finding` interface drifts the moment the API adds a field, and the drift is discovered by a user seeing a blank cell.

## 11.4 Runtime Tolerance Despite Static Types

Generated unions are exhaustive at build time. The runtime value may not be, because `../04_API/VERSIONING.md` §4 permits new enum members within a major version.

```ts
// lib/severity.ts
const SEVERITY_ORDER: Record<Severity, number> = {
  critical: 5, high: 4, medium: 3, low: 2, info: 1,
}

export function severityRank(severity: string): number {
  return SEVERITY_ORDER[severity as Severity] ?? 0
}

export function isKnownSeverity(value: string): value is Severity {
  return value in SEVERITY_ORDER
}
```

Every enum-driven display uses a lookup with a fallback rather than an exhaustive `switch` that throws. A component that threw on an unrecognized `scan_status` would break the day `timed_out` was added.

## 11.5 Zod Validates Input, Not Output

Zod schemas validate **forms**, not API responses.

Validating every response at runtime would duplicate the OpenAPI contract in a second place that must be kept synchronized, and it would reject responses containing new fields — precisely the additive change `../04_API/VERSIONING.md` §4 permits and requires clients to tolerate.

Response correctness is enforced by the contract tests in `../04_API/openapi.md` §9.5, which assert that live responses match the declared schema. That check belongs in CI against the API, not in every user's browser.

`FORMS.md` §4 specifies Zod usage for input.

---

# 12. Downloads

```ts
// services/api/endpoints/reports.ts
export async function downloadReport(reportId: string): Promise<Blob> {
  return apiClient.get(`/reports/${reportId}/download`, {
    responseType: 'blob',
    timeout: API_CONFIG.downloadTimeout,
  })
}
```

```tsx
// features/reports/components/DownloadButton.tsx
async function handleDownload() {
  const blob = await downloadReport(report.report_id)
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = suggestedFilename(report)
  anchor.click()
  URL.revokeObjectURL(url)
}
```

The download must pass through the client rather than being a plain anchor `href`, because it requires the `Authorization` header. `../04_API/reports.md` §9 is the one endpoint that does not return JSON, and it is authenticated like every other.

`URL.revokeObjectURL` is called immediately after the click. Report blobs are multi-megabyte, and leaked object URLs accumulate for the lifetime of the document.

Integrity verification against `X-Checksum-SHA256` (`../04_API/reports.md` §9.4) is available for consumers that need it; `REPORT_PAGE.md` §7 covers the interface.

---

# 13. API Client Rules

| Rule | Rationale |
|------|-----------|
| One fetch wrapper for every request | Contract rules implemented once |
| Components never import endpoints | Bypasses cache, keys, invalidation |
| `credentials: 'include'` always | The refresh cookie is required |
| Access token in memory only | `localStorage` is XSS-readable |
| Refresh serialized through one promise | Concurrent refresh triggers reuse detection |
| Refresh bypasses the wrapper | Prevents recursion |
| Refresh proactively at expiry minus 60s | The reactive path becomes a safety net |
| One retry after one refresh | Prevents infinite loops |
| Branch on `code`, never `message` | Messages are editorial |
| Unknown codes fall back to `category` | New codes must be safe |
| Retryability from the contract, not a counter | `never` codes waste budget |
| `Retry-After` overrides backoff | It reflects real capacity |
| Mutations never auto-retry | Duplicate scans and reports |
| Idempotency keys on creation | Makes user-initiated retry safe |
| Empty parameters omitted, not sent empty | The API rejects invalid filter values |
| Arrays comma-joined, not repeated | Matches the documented grammar |
| Types generated, never written | Prevents silent drift |
| Enum lookups have fallbacks | Enums are open sets |
| Zod validates input, not responses | Would reject permitted additive changes |
| Object URLs revoked after download | Multi-megabyte leaks |

---

# 14. Summary

Every request the InspectWP frontend makes passes through one fetch wrapper that attaches the access token, serializes parameters in the API's documented filter grammar, maps failures into a single typed `ApiError`, and applies the retry rules the contract declares rather than a blanket counter.

Two pieces of coordination justify the centralization on their own. Token refresh is serialized through a single shared promise, because `../04_API/AUTHENTICATION.md` §8.2 treats a replayed refresh token as evidence of theft — six dashboard widgets refreshing concurrently would revoke the session family and sign the user out. And exactly one retry follows exactly one refresh, because the same document warns that any more risks an infinite loop.

The access token lives in a module-level variable and nowhere else. `localStorage` is readable by any script on the origin, so persisting it there would mean a single injection yields a stolen session; keeping it in memory means the cost of a reload is one silent refresh.

Types are generated from the OpenAPI schema so a contract change breaks the build rather than a page, but every enum-driven display still uses a lookup with a fallback — because the API is explicitly permitted to add enum members within a major version, and a component that throws on an unrecognized value is a client defect rather than an API one. Zod validates forms and not responses, since runtime response validation would duplicate the contract in a second place and reject exactly the additive changes clients are required to tolerate.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `STATE_MANAGEMENT.md`
- `AUTH_FLOW.md`
- `FORMS.md`
- `ERROR_BOUNDARIES.md`
- `REPORT_PAGE.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/PAGINATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/VERSIONING.md`
- `../04_API/openapi.md`
- `../04_API/reports.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Client Layer specification |
