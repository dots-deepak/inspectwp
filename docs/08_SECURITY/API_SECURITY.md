# InspectWP - API Security

**Project:** InspectWP  
**Document:** API Security  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

The API is the only interface through which any client — the web application, a Phase 2 API consumer, or an attacker — reaches InspectWP's data.

`../04_API/` specifies the contract in full. This document specifies the security properties of the interface itself: transport, cross-origin policy, method and content controls, request bounds, idempotency, and the information discipline of error responses.

Threats: primarily **T3**, **T4**, **T7**, and **T9**.

---

# 2. Scope

## In Scope

- Transport requirements
- CORS policy and its reasoning
- Method, content type, and size controls
- Request bounds and resource-exhaustion limits
- Idempotency as a security property
- Error response information discipline
- Security headers on API responses
- Trusted proxy handling
- Phase 2 API key security

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Endpoint definitions | `../04_API/` |
| Authentication mechanics | `AUTHENTICATION.md`, `JWT.md` |
| Authorization model | `AUTHORIZATION.md` |
| Rate limiting | `RATE_LIMITING.md` |
| Validation | `INPUT_VALIDATION.md` |
| Full header specification | `HEADERS.md` |
| CSRF analysis | `CSRF.md` |

---

# 3. Threat Model

| # | Attack | Threat | Section |
|---|--------|--------|---------|
| D1 | Intercept traffic in cleartext | T3 | §4 |
| D2 | Read API responses from a hostile origin | T4 | §5 |
| D3 | Bypass a control by changing the HTTP method | T4 | §6 |
| D4 | Exploit content-type confusion to bypass validation or CSRF defences | T4 | §7 |
| D5 | Exhaust resources with a large or deeply nested body | Availability | §8 |
| D6 | Duplicate a costly operation by retrying | T5, availability | §9 |
| D7 | Learn internals from an error response | T9, T7 | §10 |
| D8 | Learn the stack from response headers | T9 | §11 |
| D9 | Spoof the client IP to evade rate limits | T5, T3 | §12 |
| D10 | Read a cached authenticated response | T4 | §11.4 |
| D11 | Escalate a Phase 2 API key beyond its grant | T8 | §13 |

---

# 4. Transport — D1

## 4.1 HTTPS Only

| Requirement | Value |
|-------------|-------|
| Minimum protocol | TLS 1.2; TLS 1.3 preferred |
| HTTP requests | `301` to HTTPS on the marketing domain; **rejected** on the API domain |
| HSTS | `max-age=63072000; includeSubDomains; preload` |
| Certificate validation | Enforced on every outbound call the platform makes |

## 4.2 The API Domain Does Not Redirect

The one non-obvious choice. `api.inspectwp.com` returns `426 Upgrade Required` for a cleartext request rather than a redirect.

A redirect is helpful for a browser typing a URL and harmful for an API client: by the time the redirect is issued, the client has already transmitted the `Authorization` header in cleartext. Redirecting makes the leak succeed and then papers over it.

Rejecting outright means a misconfigured client fails loudly at development time, which is when the mistake should be found. `HEADERS.md` §4 covers the header set on both domains.

## 4.3 HSTS Preload Is a Commitment

Preloading means browsers refuse cleartext to the domain before the first request, closing the initial-request window that HSTS alone leaves open.

It is also effectively irreversible on a useful timescale — removal from the preload list takes months. `../10_DEPLOYMENT/HTTPS.md` records that as an accepted commitment rather than a setting, because a domain that might need to serve cleartext should not be preloaded.

## 4.4 Outbound TLS Has Two Different Policies

| Destination | Certificate Validation | Rationale |
|-------------|:----------------------:|-----------|
| AI providers | **Enforced** | Findings in transit |
| Webhook endpoints | **Enforced** | Customer data in transit |
| Scanned websites | Enforced, **and failures are findings** | The failure is the product |

The third case is the unusual one. A scanned site with an expired certificate produces a finding rather than an error — `../02_SCANNER/SCANNER_CATALOG.md` §7. The scanner records the validation result rather than aborting, and `../04_API/ERROR_HANDLING.md` §8.7 keeps `tls_handshake_failed` as a distinct scanner outcome.

Validation is never disabled for the platform's own outbound calls. There is no configuration flag for it — `SECRETS_MANAGEMENT.md` §11 explains why a flag like that is the one that gets left on.

---

# 5. CORS — D2

## 5.1 Policy

| Setting | Value |
|---------|-------|
| Allowed origins | An explicit list from configuration |
| Wildcard | **Never** |
| `Allow-Credentials` | `true` |
| Allowed methods | `GET, POST, PATCH, DELETE, OPTIONS` |
| Allowed headers | `Authorization, Content-Type, Idempotency-Key, X-Request-ID` |
| Exposed headers | `X-Request-ID, X-RateLimit-*, Retry-After` |
| `Max-Age` | 600 |

## 5.2 Wildcard Is Impossible Here, Not Merely Forbidden

`Access-Control-Allow-Origin: *` cannot be combined with `Allow-Credentials: true` — browsers reject the combination. Since the refresh cookie requires credentialed requests, the wildcard is structurally unavailable.

Recording this because it means the strong policy is enforced by the specification rather than by our configuration discipline.

## 5.3 Origins Are Matched Exactly

No prefix matching, no suffix matching, no regular expressions.

Suffix matching on `inspectwp.com` matches `evil-inspectwp.com`. Prefix matching on `https://app.inspectwp.com` matches `https://app.inspectwp.com.attacker.net`. Both mistakes are common and both are eliminated by exact string comparison against a configured list.

## 5.4 The Origin Is Reflected, Never Echoed Unconditionally

When a request's `Origin` matches the allowlist, that exact value is returned. When it does not, no CORS header is sent at all — and the request still executes if it is a simple request, because CORS constrains what the *browser* exposes to script, not what the server does.

That last point is the one that leads to real mistakes. CORS is not an access control. It does not stop a request from arriving; it stops a hostile page from reading the response. Authorization is what stops the request from succeeding, and `AUTHORIZATION.md` §6 is where that lives.

## 5.5 CORS Is Not CSRF Defence

Related and routinely conflated. `CSRF.md` §4 covers the distinction: CORS governs reading responses cross-origin, while CSRF concerns a request being *sent* with the victim's credentials.

InspectWP's CSRF exposure is minimal because the API takes credentials from an `Authorization` header rather than a cookie — a header a hostile page cannot cause the browser to attach.

---

# 6. Methods — D3

## 6.1 Explicit Method Sets

Every route declares its methods. Anything else returns `405 method_not_allowed` with an `Allow` header.

## 6.2 Immutability Is Enforced by Absence

| Resource | Permitted | Absent |
|----------|-----------|--------|
| Scan sessions | `GET`, `POST` | `PATCH`, `PUT`, `DELETE` |
| Finding instances | `GET` | `PATCH`, `PUT`, `DELETE`, `POST` |
| Reports | `GET`, `POST`, `DELETE` | `PATCH`, `PUT` |
| Knowledge base | `GET` | Everything else, for non-administrators |

`ADR-010` and `AUTHORIZATION.md` §7.3: these endpoints do not exist. No permission grant can reach them, and no configuration enables them.

## 6.3 `TRACE` and `TRACK` Are Rejected at the Edge

Both echo the request, including headers. `TRACE` has been used to read an `Authorization` header from a context that could send but not read a request.

Rejected at Nginx, per `../10_DEPLOYMENT/NGINX.md`, before the application sees them.

## 6.4 `HEAD` Mirrors `GET` Exactly

Same authentication, same authorization, same headers, empty body.

If `HEAD` skipped authorization, response headers — including `Content-Length` — would disclose whether a resource exists. That is **T7** by side channel.

## 6.5 `OPTIONS` Discloses Nothing Sensitive

Preflight responses are computed from the route table and the CORS configuration. They do not reveal whether a specific resource exists, because a preflight is answered for a path pattern rather than for a resource.

---

# 7. Content Type — D4

## 7.1 Requirements

| Direction | Requirement |
|-----------|-------------|
| Request bodies | `application/json` required; anything else → `415` |
| Charset | UTF-8 assumed; an explicit non-UTF-8 charset is rejected |
| Responses | `application/json` for data, `application/problem+json` never used |
| Downloads | The artifact's own type with `X-Content-Type-Options: nosniff` |
| Multipart | **Not accepted anywhere in Phase 1** |

## 7.2 Rejecting Non-JSON Closes a CSRF Path

A cross-origin `fetch` sending `application/json` triggers a CORS preflight. A form submission cannot send JSON — it is limited to `application/x-www-form-urlencoded`, `multipart/form-data`, and `text/plain`, none of which preflight.

Requiring JSON therefore means every state-changing request from a browser must preflight, and the preflight is subject to the exact-match origin policy in §5.3. `CSRF.md` §6 counts this as one of the layers.

## 7.3 No File Uploads

Phase 1 accepts no uploads. `../00_OVERVIEW/00_PROJECT_VISION.md` §13 excludes file upload testing from the product, and the platform correspondingly accepts none.

That removes an entire vulnerability class: type confusion, path traversal in filenames, decompression bombs, malware storage, and image-parser exploitation. When Phase 2 adds white-label logo upload, `../07_REPORTS/BRANDING.md` §7 already constrains it — declared types verified by content inspection, dimension and size caps, re-encoding rather than storing the original, and serving from a path that cannot execute.

## 7.4 `nosniff` on Every Response

Without it, a browser may infer a type from content and render as HTML something served as JSON or as a download. That is a stored-XSS vector wherever a response contains scanned-site content.

`HEADERS.md` §6 sets it globally.

---

# 8. Request Bounds — D5

| Bound | Limit | Enforced At |
|-------|-------|-------------|
| Total body size | 256 KiB | Nginx and the application |
| JSON nesting depth | 32 | Parser configuration |
| Array elements per field | 1000 | Schema |
| Object keys per level | 256 | Parser |
| String field length | Per field, always bounded | Pydantic |
| URL length | 2048 | Validation |
| Header total size | 16 KiB | Nginx |
| Single header size | 8 KiB | Nginx |
| Query string length | 4 KiB | Nginx |
| Query parameter count | 64 | Application |
| Page size | 100 | `../04_API/PAGINATION.md` §5 |

## 8.1 Bounds Exist at Two Layers

Nginx rejects an oversized body before the application allocates for it. The application enforces the same bound because a deployment without the proxy — a local test, a future topology change — must not become unbounded.

## 8.2 Nesting Depth Is the Non-Obvious One

A 40 KiB body can contain thousands of nesting levels. A recursive parser or validator on that input consumes stack proportional to depth, and the classic failure is a crash rather than a slow response.

A depth limit of 32 is far above any legitimate request against `../04_API/`'s schemas and far below anything dangerous.

## 8.3 Every String Field Is Bounded

Pydantic models declare `max_length` on every string. An unbounded string field within a bounded body still permits a single 256 KiB value reaching validation, regular expressions, normalization, and the database.

`INPUT_VALIDATION.md` §5.3 makes an unbounded string a review failure.

## 8.4 Page Size Is a Resource Control

`../04_API/PAGINATION.md` §5 caps page size at 100 and clamps rather than rejecting larger values.

Findings carry evidence, so a page of 10,000 findings is a multi-megabyte response and a large database read. The cap is what keeps a listing endpoint's cost bounded regardless of what the client asks for.

---

# 9. Idempotency — D6

## 9.1 Where It Applies

`../04_API/API_GUIDELINES.md` §12 defines the mechanism. Security-relevant applications:

| Operation | Why Duplication Matters |
|-----------|------------------------|
| Start a scan | Duplicate outbound traffic to a third party — **T5** |
| Generate a report | Duplicate AI cost and worker time |
| Register a website | Duplicate DNS lookups against a target |

## 9.2 Duplication Is an Outward-Facing Risk

For most APIs a duplicate is a billing or consistency annoyance. Here, a duplicated scan means additional requests to a website InspectWP does not own.

A client that retries on timeout — which is correct client behaviour — would otherwise multiply outbound traffic against a target. `../00_OVERVIEW/00_PROJECT_VISION.md` §13's commitment to respecting website availability makes idempotency a control for **T5** rather than a convenience.

## 9.3 Keys Are Scoped to the User

The idempotency record is keyed by `(user_id, key)`.

Unscoped, one user could observe another's response by guessing a key, or deny a legitimate request by claiming a key first. `../04_API/API_GUIDELINES.md` §12.3 keeps the scope and a 24-hour retention.

## 9.4 A Reused Key With a Different Body Is a Conflict

`409 idempotency_key_reuse`, not silent acceptance.

Same key with a different payload means either a client bug or an attempt to have one key authorize two different operations. Failing loudly is correct in both cases.

## 9.5 Natural Idempotency Where Available

Beyond the header mechanism, two structural controls prevent duplicate scans regardless of client behaviour:

`../04_API/RATE_LIMITING.md` §8.2 serializes scans per website — a second request while one runs returns `409 scan_already_running`. And §8.3 caps per-domain concurrency platform-wide, which no key scoped to a single user could achieve.

---

# 10. Error Responses — D7

## 10.1 The Envelope

`../04_API/ERROR_HANDLING.md` §4.1 defines it:

```json
{
  "error": {
    "code": "website_not_verified",
    "message": "This website must be verified before scanning.",
    "category": "business",
    "details": { "verification_method": "dns_txt" },
    "request_id": "req_01J8Z9K2M4N6P8Q0R2S4T6V8W0",
    "timestamp": "2026-07-31T14:22:05Z",
    "documentation_url": "https://docs.inspectwp.com/errors/website_not_verified",
    "retry_after": null
  }
}
```

## 10.2 A `500` Never Describes Itself

```json
{
  "error": {
    "code": "internal_error",
    "message": "An unexpected error occurred. Please contact support with the request ID.",
    "category": "system",
    "details": {},
    "request_id": "req_01J8Z9K2M4N6P8Q0R2S4T6V8W0",
    "timestamp": "2026-07-31T14:22:05Z",
    "documentation_url": "https://docs.inspectwp.com/errors/internal_error",
    "retry_after": null
  }
}
```

Fixed body. No exception type, no message, no stack frame, no query, no table name, no file path.

`../01_ARCHITECTURE/ARCHITECTURE.md` §16 makes "never expose stack traces" a standing principle. The full detail is logged against `request_id`, and `../04_API/ERROR_HANDLING.md` §10.3 makes that identifier the support entry point — which is what makes the opacity workable rather than merely obstructive.

## 10.3 Validation Errors Name Fields, Not Internals

```json
{
  "error": {
    "code": "validation_failed",
    "message": "The request contains invalid fields.",
    "category": "validation",
    "details": {
      "fields": [
        { "field": "url", "code": "invalid_scheme",
          "message": "Only http and https URLs are supported." }
      ]
    }
  }
}
```

Field name, machine code, human message. Never the regular expression that failed, the ORM constraint name, or the raw submitted value echoed back — the last of which is a reflected-XSS vector if a client renders it, per `XSS.md` §4.3.

## 10.4 The Uniformity Requirements

| Situation | Response | Reason |
|-----------|----------|--------|
| Resource exists but is unowned | `404 resource_not_found` | T7, `AUTHORIZATION.md` §8.2 |
| Resource does not exist | `404 resource_not_found` | Identical by construction |
| Bad credentials | `401 invalid_credentials` | T7 |
| Structural token failure | `401 invalid_token` | T3, `JWT.md` §7.4 |
| Unknown, expired, or consumed reset token | `400 invalid_token` | T7 |
| Unknown or revoked share token | `404` | T7 |

## 10.5 SSRF Rejections Say What Was Wrong, Not What Was Found

`../04_API/websites.md` §6.3 returns `blocked_url_target` for a URL that resolves into private space.

The message states that the target is not permitted. It does **not** state the resolved address. Returning it would turn website registration into an internal DNS resolver — the caller submits hostnames and reads back internal addresses, which is reconnaissance delivered by the error handler.

## 10.6 Every Error Carries `request_id`

Including `500`. `../01_ARCHITECTURE/ARCHITECTURE.md` §15 puts it on every log line, and `../06_AI/AI_ARCHITECTURE.md` §14.1 propagates it into AI jobs.

One identifier traverses API, worker, AI, report, and database logs, which is what makes `INCIDENT_RESPONSE.md` §5 scoping possible.

---

# 11. Response Headers — D8, D10

`HEADERS.md` is authoritative. The API-specific requirements:

| Header | Value | Purpose |
|--------|-------|---------|
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains; preload` | D1 |
| `X-Content-Type-Options` | `nosniff` | D4 |
| `Cache-Control` | `no-store` on authenticated responses | D10 |
| `Content-Security-Policy` | `default-src 'none'` | Defence in depth |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Leakage |
| `X-Frame-Options` | `DENY` | Defence in depth |
| `Server` | Suppressed | D8 |
| `X-Powered-By` | Never sent | D8 |

## 11.1 `default-src 'none'` on JSON Responses

A CSP on a JSON response looks pointless. It is defence in depth: if a JSON response were ever rendered as a document — through a sniffing failure, a browser bug, or a `Content-Type` mistake — the policy denies script execution.

Cheap, and it costs nothing on a response nobody renders.

## 11.2 `no-store` Rather Than `no-cache` — D10

`no-cache` permits storage with revalidation. `no-store` forbids storage.

An authenticated response containing findings must not persist in a shared proxy or on disk. `AUTHORIZATION.md` §12 makes this the HTTP counterpart of the application-cache rule: nothing authorized for one caller is retained where another might reach it.

## 11.3 Version Information Is Suppressed

`Server` and `X-Powered-By` are removed. Suppression is not a security control on its own — a determined attacker fingerprints the stack from behaviour — but it removes the trivial reconnaissance step and costs nothing.

InspectWP's own scanner flags version disclosure as a finding, per `../02_SCANNER/SCANNER_CATALOG.md` §7. `README.md` §2.1 requires the platform to pass its own scanner, so this is not optional here.

---

# 12. Trusted Proxies — D9

## 12.1 The Rule

The client IP is taken from the leftmost entry in `X-Forwarded-For` that was **not** added by a trusted proxy. The trusted set is configuration.

## 12.2 Why Naïve Handling Fails Completely

```
Attacker sends:  X-Forwarded-For: 203.0.113.9
Nginx appends:   X-Forwarded-For: 203.0.113.9, 198.51.100.4
```

Taking the leftmost value unconditionally yields `203.0.113.9` — a value the attacker chose. Rotating it per request defeats every per-IP control at once: login limiting, general rate limiting, and abuse detection.

`../04_API/RATE_LIMITING.md` §4 specifies the trusted-proxy walk that gives `198.51.100.4`, the address Nginx actually observed.

## 12.3 The Application Trusts the Edge for TLS and Nothing Else

`SECURITY_ARCHITECTURE.md` §4.3 states the boundary. Header integrity is not inherited from being behind a proxy — it is established by knowing which proxies to trust.

## 12.4 A Misconfigured Trusted Set Is Silent

If the trusted set is empty or wrong, per-IP limits either apply to the proxy's address for everyone — one shared bucket, immediate false positives — or to attacker-controlled values.

Neither raises an error. `VERIFICATION.md` §9.4 asserts the resolved client IP against a synthetic proxy chain, because this is a control whose failure produces no symptom until it is exploited.

---

# 13. Phase 2 API Keys — D11

`../00_OVERVIEW/02_ROADMAP.md` places programmatic access in Phase 2. The constraints are recorded now.

| Requirement | Reason |
|-------------|--------|
| 256-bit random, prefixed for identification | Recognisable in a leak scan |
| Stored as SHA-256 | A database disclosure yields nothing |
| Displayed once at creation | No standing retrieval path |
| Scoped to a subset of read and write capabilities | Least privilege |
| Never granted administrative capability | T8 |
| Never granted broader access than the creating user | T8 |
| Independently revocable | Containment |
| Optional expiry, encouraged | Bounded exposure |
| Last-used timestamp recorded | Dormant-key detection |
| Own rate limit bucket | T5 |
| Creation and revocation audited | Accountability |
| Cannot create another API key | No self-propagation |

## 13.1 A Key Cannot Exceed Its Creator

If a premium user creates a key and the account is later downgraded, the key's capability follows the account rather than remaining at the level it was created with.

Otherwise a key becomes a snapshot of permissions that outlives them — the same staleness problem `AUTHORIZATION.md` §5.3 rejects for tokens, appearing in a longer-lived credential where it matters more.

## 13.2 A Key Cannot Mint a Key

Without this, one leaked key becomes an unbounded family of credentials, and revoking the original accomplishes nothing.

## 13.3 The Prefix Is a Detection Control

A recognisable prefix — `iwp_live_` — lets secret-scanning tools and code-hosting platforms identify a leaked key and alert. It slightly aids an attacker who already has the string, and substantially aids detection, which is the better trade.

---

# 14. Rules

| Rule | Attack |
|------|--------|
| HTTPS only; the API domain rejects rather than redirects cleartext | D1 |
| HSTS with `includeSubDomains` and preload | D1 |
| Certificate validation is never disabled for platform outbound calls | D1 |
| CORS origins are an exact-match configured list; no wildcard, no patterns | D2 |
| CORS is not treated as an access control | D2 |
| Every route declares its methods; others return `405` | D3 |
| Mutation endpoints for immutable resources do not exist | D3 |
| `TRACE` and `TRACK` are rejected at the edge | D3 |
| `HEAD` mirrors `GET` authorization exactly | D3, T7 |
| Request bodies must be `application/json` | D4 |
| No endpoint accepts multipart or file uploads in Phase 1 | D4 |
| `X-Content-Type-Options: nosniff` on every response | D4 |
| Body size, nesting depth, array length, and every string are bounded | D5 |
| Bounds are enforced at the edge and in the application | D5 |
| Page size is capped at 100 and clamped | D5 |
| Costly and outbound-traffic operations accept an idempotency key | D6 |
| Idempotency keys are scoped per user | D6, T4 |
| A reused key with a different body is a `409` | D6 |
| `500` returns a fixed body with no internal detail | D7 |
| Validation errors name fields, never internals or raw values | D7 |
| SSRF rejections never disclose the resolved address | D7, T1 |
| Every error carries `request_id` | Operability |
| `Cache-Control: no-store` on authenticated responses | D10 |
| `Server` and `X-Powered-By` are suppressed | D8 |
| Client IP comes from the trusted-proxy walk, never the raw header | D9 |
| Phase 2 keys are scoped, hashed, revocable, and cannot mint keys | D11 |

---

# 15. Verification

| Assertion | Type |
|-----------|------|
| A cleartext request to the API domain returns `426`, not a redirect | Automated |
| HSTS is present with the required directives | Automated |
| A request from an unlisted origin receives no CORS header | Automated |
| `https://app.inspectwp.com.attacker.net` is not accepted as an origin | Automated |
| A wildcard origin is never emitted | Automated |
| `PATCH` on a finding returns `405` with `Allow` | Automated |
| `TRACE` is rejected before the application | Automated |
| `HEAD` on a foreign resource returns `404` with no `Content-Length` disclosure | Automated |
| A `text/plain` body returns `415` | Automated |
| A `multipart/form-data` body returns `415` on every endpoint | Automated |
| A 257 KiB body is rejected | Automated |
| A 40-level nested body is rejected | Automated |
| No Pydantic string field lacks `max_length` | Automated, schema introspection |
| `page_size=10000` returns 100 items | Automated |
| A repeated idempotency key returns the original response | Automated |
| A repeated key with a changed body returns `409` | Automated |
| Another user's idempotency key is not visible | Automated |
| An induced `500` returns the fixed body with no internals | Automated |
| No error response contains a file path, table name, or exception class | Automated, corpus scan |
| A blocked URL response contains no IP address | Automated |
| Every response carries `request_id` | Automated |
| Authenticated responses carry `no-store` | Automated |
| No response carries `Server` or `X-Powered-By` | Automated |
| A spoofed `X-Forwarded-For` does not change the resolved client IP | Automated |
| Per-IP limits apply per real client, not per proxy | Automated |

---

# 16. Summary

The API is the whole attack surface, and most of its security comes from what it refuses rather than what it checks. It accepts one content type, so a browser form cannot reach a state-changing endpoint without a preflight. It accepts no uploads in Phase 1, which removes type confusion, path traversal, decompression bombs, and image-parser exploitation in a single stroke. It declares methods explicitly, so the endpoints that would mutate an immutable finding do not exist and cannot be granted.

Two choices are deliberately unhelpful to clients and correct anyway. The API domain rejects cleartext with `426` rather than redirecting, because a redirect arrives after the client has already transmitted its `Authorization` header in the clear — the redirect makes the leak succeed and then hides it. And a `500` returns a fixed body with no exception, no query, and no path, with the detail available only through `request_id`; that is workable because the request identifier is the documented support entry point and traverses API, worker, AI, and report logs alike.

Idempotency is a security control here rather than a convenience, because duplication in InspectWP means additional outbound requests to a website the platform does not own. A client that retries on timeout is behaving correctly, and without idempotency that correct behaviour multiplies traffic against a third party — which is why the per-website serialization and per-domain concurrency ceiling back it up structurally, independent of whether any client sends a key.

The control most likely to be silently wrong is trusted-proxy handling. Taking the leftmost `X-Forwarded-For` value unconditionally hands the client the ability to choose its own rate-limit identity, and rotating it defeats login throttling, general limiting, and abuse detection at once. A misconfigured trusted set produces no error and no symptom — it either buckets every user together or trusts attacker-supplied values — so it is asserted against a synthetic proxy chain rather than assumed.

Finally, CORS is not an access control, and treating it as one is the most common mistake in this area. It governs what a browser lets script read, not what the server does; a request from a hostile origin still arrives and still executes. Authorization is what makes it fail.

---

# 17. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `JWT.md`
- `RATE_LIMITING.md`
- `INPUT_VALIDATION.md`
- `OUTPUT_ENCODING.md`
- `XSS.md`
- `CSRF.md`
- `HEADERS.md`
- `SECRETS_MANAGEMENT.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/PAGINATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/websites.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../07_REPORTS/BRANDING.md`
- `../10_DEPLOYMENT/NGINX.md`
- `../10_DEPLOYMENT/HTTPS.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial API Security specification |
