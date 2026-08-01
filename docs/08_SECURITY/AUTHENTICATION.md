# InspectWP - Authentication Security

**Project:** InspectWP  
**Document:** Authentication Security  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the threat model and controls around establishing identity.

`../04_API/AUTHENTICATION.md` is the authoritative **contract**: endpoints, request and response shapes, token lifetimes, error codes. `../05_FRONTEND/AUTH_FLOW.md` is the authoritative **client behaviour**. This document does not restate either. It answers three questions those documents deliberately leave open:

- What would an attacker try at each stage of the flow?
- Which control stops it, and what remains true if that control fails?
- How is the control verified?

Threat identifiers are from `SECURITY_ARCHITECTURE.md` §6. Authentication is primarily concerned with **T3** — credential and session theft — and contributes to **T7** enumeration and **T8** privilege escalation.

---

# 2. Scope

## In Scope

- Login threat model and controls
- Token issuance and verification controls
- Refresh token rotation and reuse detection
- Session management and revocation
- Logout semantics
- The authentication middleware and its ordering
- Authentication event logging

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Endpoint contract | `../04_API/AUTHENTICATION.md` |
| Token structure and claims | `JWT.md` |
| Password hashing parameters | `PASSWORD_POLICY.md` |
| Permission evaluation after identity | `AUTHORIZATION.md` |
| Login rate limiting mechanics | `../04_API/RATE_LIMITING.md` §6 |
| Client-side token handling | `../05_FRONTEND/AUTH_FLOW.md` |
| MFA | `PASSWORD_POLICY.md` §9 — Phase 3 |

---

# 3. Threat Model

## 3.1 What an Attacker Wants

A working session as another user. Everything below is a route to that.

| # | Attack | Threat | Section |
|---|--------|--------|---------|
| A1 | Guess a password | T3 | §4.2 |
| A2 | Reuse a breached credential pair | T3 | §4.3 |
| A3 | Enumerate valid email addresses | T7 | §4.5 |
| A4 | Time the login response to learn whether an account exists | T7 | §4.4 |
| A5 | Steal an access token via XSS | T3 | §5.3 |
| A6 | Steal a refresh token | T3 | §6.4 |
| A7 | Replay a rotated refresh token | T3 | §6.5 |
| A8 | Present a refresh token as an access token | T3 | §7.4 |
| A9 | Forge a token | T3 | `JWT.md` §6 |
| A10 | Use a token after logout | T3 | §8.3 |
| A11 | Use a token after the account is suspended | T3, T8 | §7.6 |
| A12 | Escalate a stolen token to permanent takeover | T3 | §9 |
| A13 | Fix a session on a victim | T3 | §5.5 |
| A14 | Deny service by triggering another user's lockout | T3 | §4.6 |

## 3.2 The Two-Token Design Answers a Single Question

Why not one long-lived token? Because a bearer credential presented to every endpoint is exposed to every endpoint's failure modes — a logging misconfiguration, a proxy that records headers, an error report that captures request context.

The split confines that exposure. The credential sent everywhere lives fifteen minutes and cannot be renewed on its own; the credential that grants renewal is sent to exactly one path prefix and is unreadable by JavaScript.

Each half is weak in a different way, and neither weakness is the other's.

---

# 4. Login

## 4.1 Flow With Controls

```
POST /auth/login
      │
      ▼
① IP rate limit                      T3 · fails open, alerted
      │
      ▼
② Email rate limit                   T3 · fails open, alerted
      │
      ▼
③ Payload validation                 length caps before hashing
      │
      ▼
④ Account lookup
      │
      ├── not found ──► verify against a dummy hash    A4
      │                        │
      └── found ──────► verify against the stored hash
                               │
      ┌────────────────────────┴────────────────────────┐
      ▼                                                 ▼
   mismatch                                          match
      │                                                 │
      ▼                                                 ▼
⑤ increment counters                            ⑥ account state check
   uniform 401                                    suspended → 403
   invalid_credentials                            deleted → uniform 401
      │                                                 │
      ▼                                                 ▼
   audit: auth.login_failed                      ⑦ reset counters
                                                        │
                                                        ▼
                                                 ⑧ issue tokens
                                                        │
                                                        ▼
                                                 audit: auth.login_succeeded
```

## 4.2 Password Guessing — A1

Three independent counters, specified in `../04_API/RATE_LIMITING.md` §6.1:

| Counter | Window | Limit | Defeats |
|---------|--------|-------|---------|
| Per IP | 15 min | 10 | Single-source brute force |
| Per email | 15 min | 5 | Targeted attack from many IPs |
| Per email sustained | 24 h | 20 | Slow, patient guessing |

Progressive delay is applied on top, per `../04_API/RATE_LIMITING.md` §6.2 — the response is deliberately slowed as failures accumulate, which degrades automated guessing without locking a real user out.

**If the counters fail open** during a Redis outage, Argon2id's ~100 ms verification cost is the remaining control. That is a weak but non-zero limit: roughly ten attempts per second per worker, against a keyspace that `PASSWORD_POLICY.md` §3 requires to be large. This is why §11.4 alerts on every fail-open event.

## 4.3 Credential Stuffing — A2

Distinct from guessing: the attacker has valid pairs from another breach and needs one attempt each across many accounts. Per-email counters barely engage.

| Control | Effect |
|---------|--------|
| Per-IP counter | Forces distribution across many source addresses |
| Aggregate denial alerting | `SECURITY_ARCHITECTURE.md` §11.3 detects the pattern |
| Breached-password rejection | `PASSWORD_POLICY.md` §6 — the pair is never valid here |
| MFA | Phase 3, `PASSWORD_POLICY.md` §9 — the definitive control |

**Honest limit.** Until MFA ships, a widely distributed stuffing campaign against valid credentials is detectable but not preventable. Breached-password rejection at registration and at change narrows the input set; it does not close it. `INCIDENT_RESPONSE.md` §7.2 is the playbook for a detected campaign.

## 4.4 Timing Disclosure — A4

An unknown email that returns in 2 ms while a known one takes 100 ms discloses account existence regardless of how uniform the response body is.

The control: verification always runs. On an unknown email, the submitted password is verified against a **dummy Argon2id hash** generated at startup with the production parameters. The comparison always fails; the cost profile matches the real path.

```python
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))

async def authenticate(email: str, password: str) -> User | None:
    user = await repo.get_by_email(email)
    if user is None:
        _verify(password, _DUMMY_HASH)   # discard result; equalize timing
        return None
    if not _verify(password, user.password_hash):
        return None
    return user
```

**A second-order leak that must be closed with it.** Argon2id's cost depends on the parameters recorded in the stored hash. If parameters are ever raised per `PASSWORD_POLICY.md` §5, the dummy hash must be regenerated with the new parameters in the same change — otherwise the known and unknown paths diverge in cost again. `VERIFICATION.md` §7.2 asserts the dummy hash's parameters equal the current configuration.

## 4.5 Enumeration — A3

| Endpoint | Response | Discloses |
|----------|----------|-----------|
| Login | Uniform `401 invalid_credentials` | No |
| Password reset request | Uniform `202` | No |
| Resend verification | Uniform `202` | No |
| Registration | `409 email_already_registered` | **Yes** |

The registration exception is deliberate and recorded in `../04_API/AUTHENTICATION.md` §6.5. Restating the trade because it is the folder's clearest example of a defensible disclosure: a sign-up form that cannot say "this address is already registered" produces users who cannot tell whether they have an account, the endpoint is IP rate-limited, and email addresses are not secret in a paid B2B product. Reset disclosure would buy nothing comparable, so it is not permitted.

## 4.6 Lockout as Denial of Service — A14

If failed attempts locked an account, an attacker could lock any user by submitting bad passwords against their address.

InspectWP does not lock accounts on failed logins. It applies rate limits and progressive delay, both of which expire on their own. `PASSWORD_POLICY.md` §7 explains the choice: a self-expiring throttle bounds the attacker's rate without handing them a denial-of-service primitive against arbitrary users.

Administrative suspension exists, is deliberate, and is audited — `../04_API/users.md` §10 — but it is never triggered by failed authentication.

---

# 5. Access Tokens

## 5.1 Properties

| Property | Value | Rationale |
|----------|-------|-----------|
| Lifetime | 15 minutes | Bounds the value of theft; §5.2 |
| Algorithm | HS256 with `kid` | `JWT.md` §6 |
| Transport | `Authorization: Bearer` | Not a cookie; removes CSRF exposure, `CSRF.md` §4 |
| Client storage | Module-level variable | Never `localStorage`; §5.3 |
| Contents | Identity and role only | Never ownership; §5.4 |
| Revocation | Redis denylist by `jti` and `sid` | `JWT.md` §9 |

## 5.2 Why Fifteen Minutes

Short enough that a token captured in a log, a proxy record, or an error report is usually worthless by the time it is found. Long enough that refresh traffic is a small fraction of requests.

The figure is only defensible **because ownership is not in the token**. If it were, a fifteen-minute window would be a fifteen-minute window of stale permissions — a token minted before a project was archived would keep granting access to it. `../04_API/AUTHENTICATION.md` §4.2 states the constraint; §5.4 below is the consequence.

## 5.3 Token Exfiltration via XSS — A5

`../05_FRONTEND/AUTH_FLOW.md` §3.2 stores the access token in a module-level variable, never in `localStorage` or `sessionStorage`.

The distinction is real but bounded, and stating it honestly matters:

| Storage | Script-readable | Survives reload | Consequence of XSS |
|---------|:--------------:|:---------------:|--------------------|
| `localStorage` | Yes, trivially | Yes | Token stolen; persists across sessions |
| Module variable | Only during that page's lifetime | No | Token stolen; expires in ≤15 min |

Script execution in the origin is compromise either way. The module variable removes the *durable* theft — an injection that fires once cannot harvest a credential left behind for later — and it removes the class of attack where a shared or public browser retains a token in persistent storage.

The refresh token, being `HttpOnly`, is not readable by injected script at all. So a successful XSS yields at most fifteen minutes of access and no ability to renew, which is a materially different incident from indefinite account access. `XSS.md` is the primary defence; this is the containment.

## 5.4 Ownership Is Not in the Token — A11 Partially

Stage 4 of the authorization gate queries the database on every request. `AUTHORIZATION.md` §5 covers it.

The security consequence: revoking access to a resource takes effect on the next request rather than on the next token issuance. Archiving a project, deleting a website, or suspending an account is immediately effective.

## 5.5 Session Fixation — A13

Tokens are issued only in response to a successful credential verification. There is no endpoint that accepts a caller-supplied session identifier, and no pre-authentication session that is later elevated.

An attacker cannot plant a session identifier and wait for a victim to authenticate into it, because authentication creates a new `sid` rather than adopting an existing one.

---

# 6. Refresh Tokens

## 6.1 Properties

| Property | Value | Rationale |
|----------|-------|-----------|
| Format | 256-bit opaque random | Not a JWT — nothing to read, nothing to forge |
| Storage at rest | SHA-256 hash in `auth_sessions` | §6.3 |
| Sliding lifetime | 30 days | Balances convenience against exposure |
| Absolute ceiling | 180 days | §6.6 |
| Rotation | Every use | §6.5 |
| Reuse | Revokes the entire family | §6.5 |
| Transport | `HttpOnly` cookie, `Path=/api/v1/auth` | §6.2 |

## 6.2 The Cookie Attributes Each Answer a Named Attack

| Attribute | Removes |
|-----------|---------|
| `HttpOnly` | Script-based theft — A6 via XSS |
| `Secure` | Interception over cleartext |
| `SameSite=Strict` | Cross-site invocation of refresh — the CSRF concern, `CSRF.md` §5 |
| `Path=/api/v1/auth` | Exposure of the long-lived credential to data endpoints |
| No `Domain` | Sharing with sibling subdomains |

**`Path` is the least appreciated and does real work.** Requests to `/api/v1/findings` never carry the refresh token. A logging change, a request-capturing middleware, or an error reporter attached to a data route cannot record it, because the browser does not send it there. That is scope reduction enforced by the client rather than by our discipline.

## 6.3 Hashed, Not Encrypted — A6

The server never needs the plaintext. It needs to check whether a presented value matches a stored record.

SHA-256 is correct here and would be unacceptable for a password. The difference is entropy: a 256-bit random token has no guessable structure, so there is nothing for an offline attacker to iterate over. Password hashing needs a slow function precisely because passwords are low-entropy. `ENCRYPTION.md` §7 develops this.

A database disclosure therefore yields no usable refresh tokens.

## 6.4 Theft — A6

| Vector | Control |
|--------|---------|
| XSS | `HttpOnly` — script cannot read it |
| Network interception | `Secure`, TLS, HSTS |
| Cross-site request | `SameSite=Strict` |
| Database disclosure | Stored hashed |
| Log capture | Never on data-endpoint paths; never logged |
| Post-theft use | Rotation with reuse detection, §6.5 |

## 6.5 Rotation and Reuse Detection — A7

The critical control, specified in `../04_API/AUTHENTICATION.md` §8.2.

Every refresh consumes the presented token and issues a new one. Tokens descending from one login form a **family** sharing a `sid`.

```
login ──► RT1
             │ refresh
             ▼
          RT2  (RT1 now consumed)
             │ refresh
             ▼
          RT3  (RT2 now consumed)
```

Presenting RT1 again means one of two things: an attacker stole RT1 and is using it after the legitimate client moved on, or the legitimate client is retrying after a response was lost in transit. Both are indistinguishable from the server's position.

The response is to **revoke the whole family**:

```
RT1 presented after consumption
      │
      ▼
Revoke sid — every descendant invalidated
      │
      ▼
Denylist the sid — outstanding access tokens die
      │
      ▼
audit: auth.refresh_reuse_detected · severity high
      │
      ▼
Both parties are logged out; the legitimate user re-authenticates
```

**Why the aggressive response is correct.** The alternative — invalidate only the replayed token — leaves the thief's descendant chain alive if they refreshed first. Revoking the family guarantees that a theft costs the attacker their access, at the price of occasionally logging out a user whose network dropped a response.

`../05_FRONTEND/API_CLIENT.md` §9 minimizes the false-positive case by serializing all refreshes through one shared promise, so a burst of concurrent 401s produces exactly one refresh rather than several racing attempts that would look like reuse.

## 6.6 The Absolute Ceiling — A12

A sliding thirty-day window renewed indefinitely is an unbounded credential. The 180-day ceiling means every session terminates and requires fresh credential verification, regardless of activity.

That bounds the lifetime of an undetected theft to at most 180 days even in the worst case where the attacker refreshes on schedule and the legitimate user never triggers reuse detection.

---

# 7. Authentication Middleware

## 7.1 Verification Order

```
Authorization header present?
      │ no ──► 401 authentication_required
      ▼
Scheme is Bearer, token is well-formed?
      │ no ──► 401 invalid_token
      ▼
① Signature valid for the kid?              cheapest rejection
      │ no ──► 401 invalid_token
      ▼
② iss and aud match?
      │ no ──► 401 invalid_token
      ▼
③ typ == "access"?                          A8
      │ no ──► 401 invalid_token
      ▼
④ exp in the future, iat not in the future?
      │ no ──► 401 token_expired
      ▼
⑤ jti or sid denylisted?                    one Redis lookup
      │ yes ──► 401 token_revoked
      ▼
⑥ Account active, not deleted?              one query
      │ no ──► 401 or 403
      ▼
Identity established
```

## 7.2 Order Is Cost-Ascending

Signature verification is local arithmetic. The denylist is a network round trip. The account check is a database query.

Rejecting a garbage token at step ① costs microseconds. If the denylist were checked first, an attacker could impose a Redis lookup per request with random strings.

## 7.3 Every Failure Returns the Same Shape

`401` with `invalid_token` for all structural failures — bad signature, wrong issuer, wrong audience, wrong type. A caller cannot distinguish "your signature was wrong" from "your audience claim was wrong", which denies an attacker the feedback needed to iterate on a forgery.

`token_expired` is distinguished, because the client must know to refresh rather than to re-authenticate, and expiry is not secret.

## 7.4 Type Confusion — A8

Step ③ is the entire defence against presenting a refresh token where an access token is expected.

InspectWP's refresh tokens are opaque rather than JWTs, so today the attack fails at parsing. Step ③ is retained because it must hold if refresh tokens ever become structured, and because `JWT.md` §5.4 treats `typ` as a permanent invariant rather than a defence that happens to be redundant.

## 7.5 Denylist Checks Both `jti` and `sid`

`jti` revokes one token. `sid` revokes a session and therefore every access token issued under it.

Logout needs the second: a single logout must invalidate the outstanding access token *and* prevent any sibling token from continuing to work. `JWT.md` §9.3 covers the entries.

## 7.6 Account State Is Checked per Request — A11

Step ⑥ costs a query and buys immediate effect. Suspending an account terminates access within the current request cycle rather than within fifteen minutes.

For an active incident, that difference is the difference between containment and waiting. `INCIDENT_RESPONSE.md` §6.3 relies on it.

---

# 8. Logout

## 8.1 What Must Happen

| Action | Purpose |
|--------|---------|
| Consume the refresh token | The session cannot be renewed |
| Revoke the `sid` | Descendants invalidated |
| Denylist the `sid` until the longest possible `exp` | Outstanding access tokens die |
| Clear the cookie | The browser stops presenting it |
| Discard the in-memory access token | The client stops presenting it |
| Audit `auth.logout` | Accountability |

## 8.2 Denylist Entries Expire Naturally

A denylist entry needs to outlive the tokens it suppresses and no longer. Entries are set with a TTL equal to the remaining access token lifetime, so the denylist stays proportional to active sessions rather than growing without bound.

## 8.3 Client-Side Clearing Alone Is Not Logout — A10

Discarding the token in the browser stops the browser from using it. It does nothing about a copy captured elsewhere.

Server-side revocation is what makes logout a security boundary. `../05_FRONTEND/AUTH_FLOW.md` §8 clears client state *after* the server call, and clears it even if the call fails — so a network error cannot leave a user believing they logged out while the client still holds a usable credential.

## 8.4 Logout Everywhere

Revoking all sessions for a user is available and is the correct response to suspected compromise. It is also performed automatically on password change, per `../04_API/users.md` §7.3 — the assumption being that a user changing their password may be responding to a compromise, so leaving other sessions alive would defeat the purpose.

---

# 9. Escalating a Stolen Token — A12

The question that determines the blast radius of theft: what can a fifteen-minute token be turned into?

| Attempted Escalation | Blocked By |
|---------------------|------------|
| Change the password | Current password required; `../04_API/users.md` §7.3 |
| Change the email | Current password required; verification sent to the old address |
| Create an API key | Phase 2; will require re-authentication |
| Read another tenant's data | `AUTHORIZATION.md` §7 |
| Change role | Administrator-only, and not self-applicable |
| Extend the session | Refresh requires the cookie, which the token holder does not have |

**The load-bearing control is requiring the current password for credential changes.** Without it, fifteen minutes of access converts into permanent account ownership, and every other bound in this document becomes decorative.

This is why the requirement lives in the API contract rather than in a UI flow: an interface that asks for the current password is a convention, while an endpoint that rejects the request without it is a control.

---

# 10. Session Model

## 10.1 A Session Is a Token Family

`sid` identifies it. `../03_DATABASE/DATABASE_SCHEMA.md` records it in `auth_sessions`, one row per family with the current token's hash, creation time, last-use time, absolute expiry, and revocation state.

## 10.2 Metadata Retained

| Field | Purpose | Privacy Treatment |
|-------|---------|-------------------|
| Created at | Session listing | — |
| Last used at | Idle detection | — |
| User agent | Recognition by the user | Truncated to 256 characters |
| IP address | Recognition and investigation | Truncated per `AUDIT_LOGGING.md` §7 |
| Revoked at, reason | Accountability | — |

## 10.3 Session Listing Is a Security Feature

A user who can see their active sessions can notice one they do not recognise and revoke it. That is detection performed by the person best placed to do it.

The metadata shown must be recognisable without being a tracking record — which is why the IP is truncated and the user agent is not parsed into a fingerprint.

---

# 11. Authentication Event Logging

## 11.1 Events

| Event | Severity | Emitted On |
|-------|----------|-----------|
| `auth.login_succeeded` | info | Successful login |
| `auth.login_failed` | info | Failed credential verification |
| `auth.login_blocked` | warning | Rate limit denial |
| `auth.logout` | info | Explicit logout |
| `auth.token_refreshed` | info | Successful refresh |
| `auth.refresh_reuse_detected` | **high** | A7 — probable theft |
| `auth.session_revoked` | info | Manual or automatic revocation |
| `auth.password_changed` | warning | Credential change |
| `auth.password_reset_requested` | info | Reset initiated |
| `auth.password_reset_completed` | warning | Reset applied |
| `auth.email_change_requested` | warning | Identity change initiated |
| `auth.account_suspended` | high | Administrative action |

## 11.2 What Is Never Logged

Passwords, password hashes, access tokens, refresh tokens, refresh token hashes, reset tokens, cookie values, `Authorization` header contents.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20 makes "never log JWT tokens" a standing rule. `AUDIT_LOGGING.md` §6.3 implements redaction before the log record is constructed, rather than filtering afterwards — a filter that runs late fails the moment someone adds a handler ahead of it.

## 11.3 IP Addresses Are Truncated

IPv4 to /24, IPv6 to /48, in application logs and session metadata.

That retains enough to correlate an attack pattern while reducing the precision of a personal-data record we do not need at full resolution. `AUDIT_LOGGING.md` §7 and `PRIVACY.md` §7 specify it, including the two audit event classes where the full address is retained under a shorter retention because an investigation genuinely requires it.

## 11.4 Fail-Open Is Alerted

Every rate-limiter fail-open is logged at `ERROR` and alerted. §4.2 explains what protection is lost; an unobserved fail-open is indistinguishable from no rate limiting.

---

# 12. Rules

| Rule | Threat |
|------|--------|
| Login responses are uniform in body and in timing | T7 |
| The dummy hash uses the current production parameters | T7 |
| Failed logins never lock an account | T3, availability |
| Access tokens live 15 minutes and are never persisted by the client | T3 |
| Access tokens carry identity and role, never ownership | T3, T4 |
| Refresh tokens are opaque, hashed at rest, and rotated on every use | T3 |
| Refresh token reuse revokes the entire family and alerts | T3 |
| The refresh cookie is `HttpOnly`, `Secure`, `SameSite=Strict`, path-scoped | T3 |
| Sessions terminate absolutely at 180 days regardless of activity | T3 |
| Token verification proceeds in cost-ascending order | Availability |
| `typ` is validated on every access token | T3 |
| Structural token failures are indistinguishable to the caller | T3 |
| Account state is re-checked on every request | T3, T8 |
| Logout revokes server-side, not only client-side | T3 |
| Password change requires the current password and revokes all sessions | T3, T12 |
| Credentials, tokens, and hashes are never written to any log | T9 |
| IP addresses are truncated in application logs and session metadata | Privacy |

---

# 13. Verification

`VERIFICATION.md` §7 holds the suite. The assertions specific to authentication:

| Assertion | Type |
|-----------|------|
| Unknown and known email logins are statistically indistinguishable in latency | Automated |
| The dummy hash's parameters equal the configured parameters | Automated |
| Reset and resend responses are byte-identical regardless of existence | Automated |
| A consumed refresh token revokes the family and emits the audit event | Automated |
| A refresh token presented as a Bearer token is rejected | Automated |
| A token with `typ` altered to `access` fails signature verification | Automated |
| A token signed with a wrong key is rejected | Automated |
| A logged-out access token is rejected before expiry | Automated |
| A suspended account's outstanding token is rejected on the next request | Automated |
| Password change without the current password is rejected | Automated |
| Password change revokes every other session | Automated |
| No log line in a full authentication flow contains a token or hash | Automated |
| The refresh cookie carries all four required attributes | Automated |
| The refresh cookie is absent from requests to data endpoints | Automated |
| Sessions past 180 days cannot be refreshed | Automated |

---

# 14. Summary

Authentication in InspectWP is a two-credential design, and the reason is exposure asymmetry. A single long-lived bearer token is presented to every endpoint and therefore inherits every endpoint's failure modes — a logging change, a header-capturing proxy, an error report. Splitting it confines that: the credential sent everywhere expires in fifteen minutes and cannot renew itself, while the credential that grants renewal reaches exactly one path prefix and is invisible to JavaScript. Each half is weak in a way the other is not.

Three controls carry disproportionate weight. **Rotation with family revocation** means a stolen refresh token costs the attacker their access as soon as the legitimate client refreshes — an aggressive response justified because the alternative leaves the thief's chain alive if they refreshed first. **Requiring the current password for credential changes** is what prevents fifteen minutes of stolen access from becoming permanent account ownership; without it every other bound here is decorative, which is why it lives in the endpoint contract rather than in a UI flow. **Re-resolving ownership and account state per request** is what makes the short token lifetime defensible rather than merely short: a suspension takes effect on the next request, not on the next token issuance.

Two decisions are trades rather than wins, and both are recorded rather than hidden. Registration discloses whether an email is already known, because a sign-up form that cannot say so produces users who do not know whether they have an account — and email addresses are not secret in a paid B2B product. And accounts are never locked by failed logins, because a lockout is a denial-of-service primitive an attacker can aim at any user; self-expiring throttles bound the guessing rate without handing over that primitive.

One limit is genuine. Until MFA arrives in Phase 3, a widely distributed credential-stuffing campaign using valid breached pairs is detectable but not preventable. Breached-password rejection narrows the input set and aggregate alerting surfaces the pattern; neither closes it. Saying so is more useful than implying the controls are complete.

---

# 15. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `JWT.md`
- `PASSWORD_POLICY.md`
- `AUTHORIZATION.md`
- `RATE_LIMITING.md`
- `CSRF.md`
- `XSS.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `ENCRYPTION.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/users.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/users.md`
- `../04_API/ERROR_HANDLING.md`
- `../05_FRONTEND/AUTH_FLOW.md`
- `../05_FRONTEND/API_CLIENT.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Authentication Security specification |
