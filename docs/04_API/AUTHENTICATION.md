# InspectWP - API Authentication

**Project:** InspectWP  
**Document:** Authentication & Authorization  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how a request to the InspectWP API acquires an identity, how that identity is proven on every subsequent call, and how the platform decides what that identity is permitted to do.

Authentication is the foundation of every ownership rule in the platform. The Data Model states that ownership flows `User → Project → Website → Scan Session → Finding Instance` (`../01_ARCHITECTURE/DATA_MODEL.md` §17). None of that hierarchy means anything unless the API can reliably establish which user is calling. This document specifies that mechanism.

`ADR-017` fixes the approach: JWT authentication, with passwords stored only as secure hashes. This document expands that decision into an implementable contract — token formats, lifetimes, rotation, revocation, storage, and the exact behaviour of each authentication endpoint.

---

# 2. Scope

## In Scope

- The token model: access tokens and refresh tokens
- The complete `/auth` endpoint surface
- Registration, email verification, login, logout, and password reset flows
- Token refresh and rotation, including reuse detection
- Session and device management
- The role model and how authorization is enforced
- Phase 2 authentication mechanisms: API keys, MFA, SSO

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Account resource representation and profile fields | `users.md`, `profile.md` |
| Error object structure and code registry | `ERROR_HANDLING.md` |
| Rate limits applied to authentication endpoints | `RATE_LIMITING.md` §6 |
| Password hashing parameters and secret management | `../08_SECURITY/` |
| Login screens and client-side token handling | `../05_FRONTEND/` |

---

# 3. Design Decisions

Five decisions shape this contract. Each is recorded here because reviewers will otherwise re-litigate them.

## 3.1 Stateless Access Tokens, Stateful Refresh Tokens

Access tokens are self-contained JWTs verified by signature alone — no database round trip. This keeps the authentication cost of a request near zero, which matters when the 150 ms single-resource budget in `API_GUIDELINES.md` §19 must accommodate authentication, authorization, and the actual query.

Refresh tokens are the opposite: opaque, stored server-side as hashes, and revocable. Revocation is the property that makes "log out everywhere" and credential-compromise response possible.

The trade-off is deliberate. A revoked user retains a valid access token for at most the access token lifetime. Fifteen minutes is short enough to bound the damage and long enough to avoid refresh storms.

## 3.2 Short Access Token Lifetime

| Token | Lifetime | Reason |
|-------|----------|--------|
| Access token | 15 minutes | Bounds the window in which a stolen token is useful |
| Refresh token | 30 days, sliding | Long enough that normal users never see a login prompt |
| Email verification token | 24 hours | Balances deliverability delays against exposure |
| Password reset token | 30 minutes | Reset links reach mailboxes that may be shared or archived |

## 3.3 Refresh Token Rotation with Reuse Detection

Every refresh consumes the presented token and issues a new one. Presenting an already-consumed refresh token is treated as evidence of theft: the entire token family is revoked and the user must authenticate again. This converts a silent, indefinite compromise into a single detectable event.

## 3.4 Refresh Tokens Live in Cookies, Access Tokens Do Not

The refresh token is delivered as an `HttpOnly`, `Secure`, `SameSite=Strict` cookie scoped to `/api/v1/auth`. JavaScript cannot read it, so cross-site scripting cannot exfiltrate long-lived credentials.

The access token is returned in the response body and held in memory by the frontend. It is deliberately not persisted to `localStorage` or `sessionStorage`, both of which are readable by any script on the origin.

Non-browser clients — the future WordPress plugin, CI integrations, CLI tooling — may treat the refresh token as a bearer credential in the response body when they authenticate with `client_type: "service"`. Those clients control their own storage and cannot rely on cookies.

## 3.5 Email Verification Gates Scanning, Not Login

An unverified user can log in and see the application, because locking them out produces support tickets rather than security. What they cannot do is create a Website or start a Scan Session. This follows `../03_DATABASE/users.md` §9, which requires verification before production usage, while keeping the onboarding path navigable.

---

# 4. Token Model

## 4.1 Access Token

A signed JWT presented on every authenticated request.

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOi...
```

Header:

```json
{
  "alg": "HS256",
  "typ": "JWT",
  "kid": "2026-07-a"
}
```

Payload:

```json
{
  "sub": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "iss": "https://api.inspectwp.com",
  "aud": "inspectwp-api",
  "iat": 1785497400,
  "exp": 1785498300,
  "jti": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  "typ": "access",
  "role": "premium_user",
  "email_verified": true,
  "sid": "f0e9d8c7-b6a5-4938-8271-6a5b4c3d2e1f"
}
```

| Claim | Meaning |
|-------|---------|
| `sub` | User UUID — the authenticated principal |
| `iss` | Issuer, validated on every request |
| `aud` | Audience, validated on every request |
| `iat` | Issued-at, Unix epoch seconds |
| `exp` | Expiry, Unix epoch seconds |
| `jti` | Unique token identifier, used for denylisting |
| `typ` | Always `access`; prevents refresh tokens being replayed as access tokens |
| `role` | `free_user`, `premium_user`, or `administrator` |
| `email_verified` | Cached verification state, used for fast gating |
| `sid` | Session identifier linking this token to a refresh token family |

The `kid` header identifies the signing key, enabling key rotation without invalidating outstanding tokens. Signing uses HS256 with a secret supplied through configuration (`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11). Phase 3 SSO work will introduce RS256 and a published JWKS endpoint; the `kid` header exists now so that migration is additive.

## 4.2 What the Access Token Does Not Carry

The token carries no project list, no website list, and no permission set. Every ownership check re-reads current state, as required by `API_GUIDELINES.md` §14. A token minted before a Project was archived must not keep granting access to it, and embedding resource lists in a 15-minute credential would guarantee exactly that failure.

## 4.3 Refresh Token

An opaque, cryptographically random 256-bit value, base64url-encoded:

```
rt_9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928
```

Only a SHA-256 hash is stored server-side. A database disclosure therefore does not yield usable refresh tokens.

Persisted attributes:

| Attribute | Purpose |
|-----------|---------|
| `token_hash` | SHA-256 of the presented value |
| `user_id` | Owning user |
| `session_id` | Family identifier shared by all rotations of one login |
| `issued_at`, `expires_at` | Lifetime bounds |
| `consumed_at` | Set on rotation; a second use triggers family revocation |
| `revoked_at`, `revocation_reason` | Explicit invalidation |
| `client_type` | `browser` or `service` |
| `user_agent`, `ip_address` | Shown in session management, used for anomaly detection |

## 4.4 Token Verification Order

Verification is ordered so that cheap checks reject bad tokens first.

```
Extract Bearer token
        │
        ▼
Well-formed JWT?  ──── no ──►  401 invalid_token
        │
        ▼
Signature valid (by kid)?  ──── no ──►  401 invalid_token
        │
        ▼
iss and aud match?  ──── no ──►  401 invalid_token
        │
        ▼
typ == "access"?  ──── no ──►  401 invalid_token
        │
        ▼
exp in the future?  ──── no ──►  401 token_expired
        │
        ▼
jti or sid denylisted in Redis?  ──── yes ──►  401 token_revoked
        │
        ▼
User active and not archived?  ──── no ──►  401 account_inactive
        │
        ▼
       Authenticated
```

The Redis denylist holds only tokens revoked before natural expiry, keyed by `jti` and `sid` with a TTL equal to the remaining lifetime. It stays small — bounded by logouts and revocations within any 15-minute window — so the lookup does not compromise the stateless design.

`401 token_expired` is distinct from `401 invalid_token` on purpose: it tells the client to refresh silently rather than redirect to the login screen.

---

# 5. Authentication Endpoints

All endpoints are rooted at `/api/v1/auth` and are unauthenticated except where noted. Rate limits are specified in `RATE_LIMITING.md` §6 and are materially stricter than the general read limit, because these endpoints are the primary target of credential-stuffing traffic.

| Method | Path | Purpose | Auth Required |
|--------|------|---------|---------------|
| `POST` | `/auth/register` | Create an account | No |
| `POST` | `/auth/login` | Exchange credentials for tokens | No |
| `POST` | `/auth/refresh` | Rotate the refresh token, mint a new access token | Refresh token |
| `POST` | `/auth/logout` | Revoke the current session | Access token |
| `POST` | `/auth/logout-all` | Revoke every session for the user | Access token |
| `POST` | `/auth/password/forgot` | Request a password reset email | No |
| `POST` | `/auth/password/reset` | Complete a password reset | Reset token |
| `POST` | `/auth/email/verify` | Confirm an email address | Verification token |
| `POST` | `/auth/email/resend` | Resend the verification email | No |
| `GET` | `/auth/sessions` | List active sessions | Access token |
| `DELETE` | `/auth/sessions/{session_id}` | Revoke one session | Access token |

---

# 6. Registration

## 6.1 Request

```http
POST /api/v1/auth/register
Content-Type: application/json

{
  "email": "priya@agency.example",
  "password": "correct-horse-battery-staple-7",
  "display_name": "Priya",
  "accepted_terms": true
}
```

| Field | Type | Required | Validation |
|-------|------|----------|------------|
| `email` | string | Yes | RFC 5322, normalized to lowercase, maximum 254 characters, must be unique |
| `password` | string | Yes | See §6.2 |
| `display_name` | string | No | 1–100 characters, HTML rejected |
| `accepted_terms` | boolean | Yes | Must be `true` |

## 6.2 Password Policy

Per `../03_DATABASE/users.md` §6, passwords must satisfy a strong policy. The policy prioritizes length over composition rules, which is current guidance and produces passwords users can actually remember.

| Rule | Value |
|------|-------|
| Minimum length | 12 characters |
| Maximum length | 128 characters |
| Character requirements | None mandated |
| Breach check | Rejected if present in a known-breached password list |
| Similarity check | Must not contain the email local part or the display name |
| Normalization | Unicode NFKC, applied before hashing |

The maximum exists because unbounded input to a password hash is a denial-of-service vector. Hashing parameters are specified in `../08_SECURITY/`.

## 6.3 Response

```http
201 Created
Location: /api/v1/users/me

{
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "email": "priya@agency.example",
  "display_name": "Priya",
  "role": "free_user",
  "status": "pending_verification",
  "email_verified": false,
  "created_at": "2026-07-31T11:42:07Z"
}
```

Registration returns no tokens. The client is expected to call `/auth/login`. Separating the two keeps one code path for session creation and prevents a partially initialized session existing during the transaction.

## 6.4 Side Effects

Registration is transactional per `../03_DATABASE/DATABASE_SCHEMA.md` §19. Within one transaction:

```
Create users row              status = pending_verification
Create profiles row           defaults per profiles.md §11
Emit UserRegistered event     DATA_MODEL.md §22
Queue verification email      Celery
Write audit event             users.md §12
```

If any step fails, the whole transaction rolls back. A user without a Profile would violate the invariant in `../03_DATABASE/profiles.md` §5 that every user has exactly one profile.

## 6.5 Email Enumeration

A registration attempt with an already-registered email returns `409 Conflict` with code `email_already_registered`.

This is a considered trade-off. Returning `201` and silently sending a "someone tried to register with your address" email hides existence but makes the sign-up form unusable — the user cannot tell whether they now have an account. Because InspectWP is a paid B2B product where email addresses are not secret, and because `/auth/register` is rate limited per IP, honest failure is the better choice. The same reasoning does *not* extend to password reset, where §9 uses a non-disclosing response.

---

# 7. Login

## 7.1 Request

```http
POST /api/v1/auth/login
Content-Type: application/json

{
  "email": "priya@agency.example",
  "password": "correct-horse-battery-staple-7",
  "client_type": "browser"
}
```

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `email` | string | Yes | Case-insensitive |
| `password` | string | Yes | Never logged |
| `client_type` | enum | No | `browser` (default) or `service` |

## 7.2 Response — Browser Client

```http
200 OK
Set-Cookie: inspectwp_refresh=rt_9f8e...; HttpOnly; Secure; SameSite=Strict;
            Path=/api/v1/auth; Max-Age=2592000
Cache-Control: no-store

{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 900,
  "user": {
    "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "email": "priya@agency.example",
    "display_name": "Priya",
    "role": "free_user",
    "status": "active",
    "email_verified": true
  }
}
```

The user object is embedded so the frontend can render an authenticated shell without a second request.

## 7.3 Response — Service Client

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "rt_9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928",
  "token_type": "Bearer",
  "expires_in": 900,
  "refresh_expires_in": 2592000
}
```

No cookie is set. The client stores the refresh token in its own secret store.

## 7.4 Failure Behaviour

| Condition | Status | Code |
|-----------|--------|------|
| Unknown email or wrong password | `401` | `invalid_credentials` |
| Account suspended | `401` | `account_suspended` |
| Account archived | `401` | `account_inactive` |
| Too many attempts | `429` | `too_many_attempts` |

Unknown email and wrong password return an identical response with identical timing. The verification path executes a dummy hash comparison when no user is found, so response time does not reveal whether the address exists.

Failed attempts are counted per email and per source IP. Ten consecutive failures for one email trigger a 15-minute lockout with `429 too_many_attempts`; a successful login clears the counter. Full parameters are in `RATE_LIMITING.md` §6.

## 7.5 Recorded State

A successful login updates `last_login` and increments `login_count` (`../03_DATABASE/users.md` §4), creates a refresh token record, and writes an audit event capturing user, timestamp, IP address, and user agent.

---

# 8. Token Refresh

## 8.1 Request

Browser clients present the cookie automatically:

```http
POST /api/v1/auth/refresh
Cookie: inspectwp_refresh=rt_9f8e7d6c5b4a...
```

Service clients present the token in the body:

```json
{
  "refresh_token": "rt_9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a3928"
}
```

## 8.2 Rotation Flow

```
Refresh token presented
          │
          ▼
Hash and look up
          │
   ┌──────┴───────┐
   │              │
 found        not found  ──►  401 invalid_token
   │
   ▼
revoked_at set?  ──── yes ──►  401 token_revoked
   │
   ▼
expires_at passed?  ──── yes ──►  401 token_expired
   │
   ▼
consumed_at set?
   │
   ├── yes ──►  REUSE DETECTED
   │            revoke entire session family
   │            deny-list all access tokens with this sid
   │            write security audit event
   │            notify the account owner by email
   │            401 token_reuse_detected
   │
   └── no
        │
        ▼
   User still active?  ──── no ──►  401 account_inactive
        │
        ▼
   Mark presented token consumed
   Issue new refresh token in the same session family
   Issue new access token
        │
        ▼
      200 OK
```

## 8.3 Response

Identical in shape to the login response, minus the `user` object. A new refresh cookie replaces the old one for browser clients.

```http
200 OK
Set-Cookie: inspectwp_refresh=rt_1a2b3c...; HttpOnly; Secure; SameSite=Strict;
            Path=/api/v1/auth; Max-Age=2592000

{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "Bearer",
  "expires_in": 900
}
```

## 8.4 Sliding Expiry

Each rotation issues a refresh token expiring 30 days from issuance, so an actively used session never expires. An absolute ceiling of 180 days from the original login forces periodic re-authentication regardless of activity; reaching it returns `401 session_expired`.

## 8.5 Concurrency

Two tabs refreshing simultaneously would race, with one presenting a token the other just consumed — indistinguishable from theft. Two mitigations apply:

- A 10-second grace window after `consumed_at` during which the immediately-succeeding token is returned instead of triggering reuse detection. The window is short enough that a genuine attacker cannot rely on it.
- The frontend serializes refresh calls through a single shared promise, as specified in `../05_FRONTEND/`.

---

# 9. Password Reset

## 9.1 Request Reset

```http
POST /api/v1/auth/password/forgot

{
  "email": "priya@agency.example"
}
```

Response is always the same, regardless of whether the address exists:

```http
202 Accepted

{
  "message": "If an account exists for that address, a reset link has been sent."
}
```

Unlike registration (§6.5), password reset does not disclose existence. Registration requires an honest answer to be usable; reset does not, and an unauthenticated existence oracle here would let an attacker validate a harvested address list.

## 9.2 Complete Reset

```http
POST /api/v1/auth/password/reset

{
  "token": "prt_4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c",
  "new_password": "another-long-passphrase-42"
}
```

Reset tokens are single-use, valid 30 minutes, stored as hashes, and bound to the user's current password hash — so a token becomes void if the password changes by any other route.

```http
200 OK

{
  "message": "Password updated. Please sign in again."
}
```

## 9.3 Side Effects

Completing a reset revokes every refresh token for the user and deny-lists every outstanding access token. A password reset is the standard response to suspected compromise, so it must terminate all existing access. The user receives a confirmation email including the request timestamp and source IP.

---

# 10. Email Verification

## 10.1 Verify

```http
POST /api/v1/auth/email/verify

{
  "token": "evt_7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d"
}
```

```http
200 OK

{
  "user_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "email": "priya@agency.example",
  "email_verified": true,
  "status": "active",
  "verified_at": "2026-07-31T12:05:33Z"
}
```

The user transitions `pending_verification → active`, matching the lifecycle in `../03_DATABASE/users.md` §7. Tokens are single-use and valid 24 hours.

## 10.2 Resend

```http
POST /api/v1/auth/email/resend

{
  "email": "priya@agency.example"
}
```

Returns `202 Accepted` with a non-disclosing message. Limited to three requests per address per hour. Issuing a new token invalidates any previous one.

## 10.3 What Verification Gates

| Capability | Unverified | Verified |
|------------|-----------|----------|
| Log in, view the dashboard | Allowed | Allowed |
| Read and update Profile | Allowed | Allowed |
| Create a Project | Allowed | Allowed |
| Create a Website | Blocked | Allowed |
| Start a Scan Session | Blocked | Allowed |
| Generate or download a Report | Blocked | Allowed |

Blocked operations return `403 Forbidden` with code `email_not_verified`. The message names the remedy so the frontend can present a resend action.

---

# 11. Logout and Session Management

## 11.1 Logout

```http
POST /api/v1/auth/logout
Authorization: Bearer <access_token>
```

```http
204 No Content
Set-Cookie: inspectwp_refresh=; HttpOnly; Secure; SameSite=Strict;
            Path=/api/v1/auth; Max-Age=0
```

Revokes the refresh token for the current session, deny-lists access tokens carrying that `sid`, and clears the cookie. Logout is idempotent — calling it without a valid session still returns `204`.

## 11.2 Logout Everywhere

```http
POST /api/v1/auth/logout-all
Authorization: Bearer <access_token>
```

Revokes every refresh token and deny-lists every access token for the user across all devices.

## 11.3 List Sessions

```http
GET /api/v1/auth/sessions
Authorization: Bearer <access_token>
```

```json
{
  "data": [
    {
      "session_id": "f0e9d8c7-b6a5-4938-8271-6a5b4c3d2e1f",
      "client_type": "browser",
      "user_agent": "Mozilla/5.0 (Windows NT 11.0; Win64; x64)",
      "ip_address": "203.0.113.42",
      "created_at": "2026-07-29T08:14:00Z",
      "last_used_at": "2026-07-31T11:40:22Z",
      "expires_at": "2026-08-28T08:14:00Z",
      "is_current": true
    }
  ],
  "pagination": {
    "limit": 25,
    "has_more": false,
    "next_cursor": null
  }
}
```

IP addresses are shown to the account owner only, and are truncated in application logs per the privacy rules in `../08_SECURITY/`.

## 11.4 Revoke One Session

```http
DELETE /api/v1/auth/sessions/{session_id}
Authorization: Bearer <access_token>
```

Returns `204 No Content`. A user may revoke only their own sessions; a `session_id` belonging to another user returns `404 Not Found`, per the enumeration rule in `API_GUIDELINES.md` §13.4.

---

# 12. Role Model

Roles come from `../00_OVERVIEW/01_PRD.md` §6. Phase 1 recognizes three authenticated roles; Guest is simply an unauthenticated request.

| Role | Value | Description |
|------|-------|-------------|
| Guest | — | Unauthenticated. May reach public endpoints and the Knowledge Base only |
| Free User | `free_user` | Full product access within plan limits |
| Premium User | `premium_user` | Higher limits, priority scan queue, advanced reporting |
| Administrator | `administrator` | Platform operations: users, rules, Knowledge Base, system settings |

## 12.1 Capability Matrix

| Capability | Guest | Free User | Premium User | Administrator |
|------------|:-----:|:---------:|:------------:|:-------------:|
| Read Knowledge Base articles | ✔ | ✔ | ✔ | ✔ |
| Read Security Check catalog | ✔ | ✔ | ✔ | ✔ |
| Register, log in | ✔ | — | — | — |
| Manage own Profile | — | ✔ | ✔ | ✔ |
| Create Projects | — | ✔ (limit) | ✔ | ✔ |
| Create Websites | — | ✔ (limit) | ✔ | ✔ |
| Start Full Scan | — | ✔ (quota) | ✔ | ✔ |
| Start Verification Scan | — | ✔ | ✔ | ✔ |
| Read own Findings | — | ✔ | ✔ | ✔ |
| Update Finding lifecycle | — | ✔ | ✔ | ✔ |
| Generate Technical Report | — | ✔ | ✔ | ✔ |
| Generate Executive Report | — | — | ✔ | ✔ |
| Priority scan queue | — | — | ✔ | ✔ |
| Manage any user | — | — | — | ✔ |
| Enable or disable Security Checks | — | — | — | ✔ |
| Author Knowledge Base articles | — | — | — | ✔ |
| Read system metrics and job state | — | — | — | ✔ |

Plan limits are enforced as quotas rather than roles, so pricing can change without a code change. Values are configuration, documented in `RATE_LIMITING.md` §7.

## 12.2 Administrator Endpoints

Administrator-only routes are namespaced:

```
/api/v1/admin/users
/api/v1/admin/security-checks
/api/v1/admin/knowledge-base
/api/v1/admin/system
```

A non-administrator calling these receives `403 Forbidden` with code `permission_denied`. The namespace is explicit so that authorization can be asserted by a single router-level dependency, and so a missing check is visible in review rather than hidden in a handler.

Administrator actions are always audited with actor, target, action, and timestamp.

---

# 13. Authorization Enforcement

Authorization runs as FastAPI dependencies, in a fixed order, before any handler executes. Ordering is functional: cheap checks reject first, and each stage may assume its predecessors passed.

```
                    Request
                       │
                       ▼
        ┌──────────────────────────────┐
        │ 1. Authenticate              │
        │    verify token per §4.4     │
        └──────────────────────────────┘
                       │  401 on failure
                       ▼
        ┌──────────────────────────────┐
        │ 2. Require role              │
        │    endpoint role allowlist   │
        └──────────────────────────────┘
                       │  403 permission_denied
                       ▼
        ┌──────────────────────────────┐
        │ 3. Require verified email    │
        │    only on gated operations  │
        └──────────────────────────────┘
                       │  403 email_not_verified
                       ▼
        ┌──────────────────────────────┐
        │ 4. Resolve ownership         │
        │    walk the ownership chain  │
        └──────────────────────────────┘
                       │  404 resource_not_found
                       ▼
        ┌──────────────────────────────┐
        │ 5. Check plan and quota      │
        └──────────────────────────────┘
                       │  403 plan_limit_exceeded
                       │  429 scan_quota_exceeded
                       ▼
        ┌──────────────────────────────┐
        │ 6. Check resource state      │
        └──────────────────────────────┘
                       │  409 invalid_state_transition
                       ▼
                 Service Layer
```

## 13.1 Ownership Resolution

Ownership is resolved by joining upward to the authenticated user in a single query. The API never accepts a client assertion about ownership, and never trusts URL nesting as proof.

| Requested Resource | Resolution Path |
|--------------------|-----------------|
| Project | `projects.user_id = current_user` |
| Website | `websites → projects.user_id = current_user` |
| Scan Session | `scan_sessions → websites → projects.user_id = current_user` |
| Finding Instance | `finding_instances → scan_sessions → websites → projects.user_id = current_user` |
| Report | `reports → scan_sessions → websites → projects.user_id = current_user` |
| Profile | `profiles.user_id = current_user` |

Security Checks and Knowledge Base articles are platform-global and have no ownership dimension; they are readable by any authenticated principal and writable only by administrators.

Administrators do not bypass ownership resolution for tenant data. Reading a customer's findings requires an explicit support-access flow, which is Phase 3 work under `../00_OVERVIEW/02_ROADMAP.md`. Until then, administrator capability is limited to platform configuration, so support access is a deliberate future decision rather than an accidental default.

---

# 14. Public Endpoints

The following endpoints accept unauthenticated requests. Every other endpoint requires a valid access token.

| Endpoint | Reason |
|----------|--------|
| `POST /auth/register` | Account creation |
| `POST /auth/login` | Session creation |
| `POST /auth/refresh` | Session renewal |
| `POST /auth/password/forgot` | Recovery when locked out |
| `POST /auth/password/reset` | Recovery when locked out |
| `POST /auth/email/verify` | Verification links arrive in email clients |
| `POST /auth/email/resend` | Verification recovery |
| `GET /knowledge-base` and children | Security guidance is public content |
| `GET /security-checks` and children | The rule catalog is published capability documentation |
| `GET /system/health`, `/system/ready`, `/system/version` | Load balancer and monitoring probes |

Every public endpoint is rate limited by IP address. The Knowledge Base endpoints are additionally cacheable per `API_GUIDELINES.md` §11, so ordinary traffic never reaches the application.

---

# 15. Security Controls

| Control | Implementation |
|---------|----------------|
| Password storage | Salted, memory-hard hash; parameters in `../08_SECURITY/` |
| Password verification timing | Constant-time comparison; dummy hash on unknown email |
| Token signing secret | Configuration only, never in source control (`DEVELOPMENT_BLUEPRINT.md` §11) |
| Signing key rotation | `kid` header supports overlapping keys |
| Refresh token storage | SHA-256 hash only |
| Refresh token transport | `HttpOnly`, `Secure`, `SameSite=Strict` cookie scoped to `/api/v1/auth` |
| Access token storage | Frontend memory only; never `localStorage` |
| Reuse detection | Consumed refresh token revokes the session family |
| Brute-force protection | Per-email and per-IP counters, exponential backoff, lockout |
| Enumeration resistance | Uniform responses on login, reset, and resend |
| Cross-tenant probing | `404` rather than `403` for unowned resources |
| Session visibility | `GET /auth/sessions` lets users detect unfamiliar devices |
| Audit trail | Registration, login, failed login, logout, password reset, email verification, reuse detection |
| Sensitive data in logs | Tokens, passwords, and hashes never logged (`DEVELOPMENT_BLUEPRINT.md` §20) |
| Transport | HTTPS only |
| CSRF | Refresh cookie is `SameSite=Strict` and scoped; all state change requires a Bearer header, which cross-site forms cannot set |

---

# 16. Error Reference

Codes are registered in `ERROR_HANDLING.md` §8; their authentication semantics are defined here.

| Code | Status | Meaning | Client Action |
|------|--------|---------|---------------|
| `unauthenticated` | 401 | No credentials presented | Redirect to login |
| `invalid_token` | 401 | Malformed, wrong type, or unverifiable | Discard tokens, redirect to login |
| `token_expired` | 401 | Access token past `exp` | Call `/auth/refresh`, retry once |
| `token_revoked` | 401 | Explicitly revoked | Redirect to login |
| `token_reuse_detected` | 401 | Consumed refresh token replayed | Redirect to login; show security notice |
| `session_expired` | 401 | Absolute session ceiling reached | Redirect to login |
| `invalid_credentials` | 401 | Email or password incorrect | Show a generic failure message |
| `account_suspended` | 401 | Administrator suspended the account | Show support contact |
| `account_inactive` | 401 | Account archived or deleted | Show support contact |
| `too_many_attempts` | 429 | Login lockout active | Show `Retry-After` countdown |
| `email_already_registered` | 409 | Address in use | Offer sign-in or reset |
| `email_not_verified` | 403 | Operation requires verification | Offer resend action |
| `permission_denied` | 403 | Role does not permit the operation | Hide or disable the control |
| `plan_limit_exceeded` | 403 | Plan limit reached | Offer upgrade |
| `weak_password` | 422 | Password policy failure | Show the specific rule violated |
| `invalid_reset_token` | 422 | Reset token invalid, used, or expired | Offer a new reset request |
| `invalid_verification_token` | 422 | Verification token invalid or expired | Offer resend action |

## 16.1 Client Refresh Pattern

The only correct reaction to `token_expired`:

```
API call returns 401 token_expired
            │
            ▼
POST /auth/refresh  (serialized across tabs)
            │
     ┌──────┴──────┐
     │             │
    200           401
     │             │
     ▼             ▼
Retry the      Clear session
original       Redirect to
request        login
(once only)
```

Retrying more than once after a single refresh risks an infinite loop. Any 401 other than `token_expired` must not trigger a refresh attempt.

---

# 17. Phase 2 and Phase 3 Extensions

These mechanisms are planned in `../00_OVERVIEW/02_ROADMAP.md`. They are described here so the Phase 1 contract does not have to change when they arrive.

## 17.1 API Keys (Phase 2)

The Public API introduces long-lived API keys for server-to-server use, where an interactive login is impossible.

```
Authorization: Bearer iwp_live_7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e
```

| Property | Value |
|----------|-------|
| Format | `iwp_{live\|test}_{32 hex characters}` |
| Storage | SHA-256 hash; the plaintext is shown once at creation |
| Scopes | `scans:read`, `scans:write`, `findings:read`, `findings:write`, `reports:read`, `reports:write`, `websites:read`, `websites:write`, `projects:read`, `projects:write` |
| Rotation | Overlapping keys supported; each key independently revocable |
| Rate limits | Separate buckets from user tokens (`RATE_LIMITING.md` §8) |
| Restrictions | Cannot call `/auth/*`, cannot manage users, cannot be used from a browser origin |

Keys authenticate as the owning user and inherit that user's ownership chain, so no new authorization model is required. Scopes narrow, never widen, what the owner can do.

## 17.2 Multi-Factor Authentication (Phase 3)

TOTP-based MFA adds a step between credential verification and token issuance. Login returns an intermediate challenge rather than tokens:

```json
200 OK

{
  "mfa_required": true,
  "mfa_token": "mfa_3c5e7b9d1f3a5c7e9b1d3f5a7c9e1b3d",
  "methods": ["totp"],
  "expires_in": 300
}
```

The client completes the challenge at `POST /auth/mfa/verify` and receives the standard token pair. Because the token model is unchanged, existing clients that never see `mfa_required` continue to work.

## 17.3 SSO and SAML (Phase 3)

Enterprise SSO adds `/auth/sso/{provider}/authorize` and `/auth/sso/{provider}/callback`, and issues the same access and refresh tokens on success. Signing moves to RS256 with a published JWKS document; the `kid` header in §4.1 exists to make that transition additive rather than breaking.

---

# 18. Summary

InspectWP authenticates requests with short-lived, stateless JWT access tokens and authorizes them against long-lived, revocable, rotating refresh tokens. Access tokens are verified by signature and expiry with a Redis denylist for early revocation; refresh tokens are stored only as hashes, rotate on every use, and treat replay as evidence of theft by revoking the entire session family.

Browser clients receive refresh tokens as `HttpOnly`, `SameSite=Strict` cookies and hold access tokens in memory, so neither long-lived credentials nor persistent storage are exposed to cross-site scripting. Service clients receive both tokens directly and manage their own storage.

Authorization runs as six ordered stages on every request — authenticate, role, verification, ownership, plan, state — with ownership always re-derived from the database rather than trusted from a token or a URL. Cross-tenant access is answered as `404` so UUID identifiers cannot be used for enumeration.

The model is deliberately extensible. API keys, MFA, and SSO each attach to the existing token and ownership machinery without altering the Phase 1 contract, which is what allows the roadmap to be delivered additively.

---

# 19. Related Documents

- `API_GUIDELINES.md`
- `ERROR_HANDLING.md`
- `RATE_LIMITING.md`
- `users.md`
- `profile.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../03_DATABASE/users.md`
- `../03_DATABASE/profiles.md`
- `../08_SECURITY/`

---

# 20. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Authentication & Authorization specification |
