# InspectWP - JWT Security

**Project:** InspectWP  
**Document:** JWT Structure, Signing, and Revocation  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

JWT is a format with a poor security reputation, earned almost entirely through implementation error rather than design flaw. The recurring failures are well known: accepting `alg: none`, allowing the token to select its own algorithm, omitting audience validation, treating an unverified payload as trustworthy, and assuming a stateless token cannot be revoked.

This document specifies how InspectWP uses JWT, which of those failures each control closes, and why the token deliberately carries less information than it could.

`../04_API/AUTHENTICATION.md` §4 specifies the token as a contract. This document specifies its security properties.

Primary threat: **T3**.

---

# 2. Scope

## In Scope

- Token structure and every claim's purpose
- Algorithm selection and the confusion attacks it prevents
- Signing key management and rotation via `kid`
- Verification requirements
- The revocation model
- What the token deliberately omits

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Login and refresh flows | `AUTHENTICATION.md` |
| Endpoint contract | `../04_API/AUTHENTICATION.md` |
| Permission evaluation | `AUTHORIZATION.md` |
| Client-side handling | `../05_FRONTEND/AUTH_FLOW.md` |
| Key storage | `SECRETS_MANAGEMENT.md` §7 |

---

# 3. Threat Model

| # | Attack | Section |
|---|--------|---------|
| C1 | Present a token with `alg: none` | §4.3 |
| C2 | Confuse an RS256 verifier into HMAC with the public key | §4.4 |
| C3 | Forge a signature by brute-forcing a weak secret | §6.2 |
| C4 | Replay a token issued by another system | §5.2 |
| C5 | Present a refresh or challenge token as an access token | §5.4 |
| C6 | Use a token after logout or revocation | §9 |
| C7 | Modify claims and rely on the payload being read before verification | §7.3 |
| C8 | Use an expired token by exploiting clock skew | §5.5 |
| C9 | Extract information from the token payload | §10 |
| C10 | Continue using a token signed with a retired key | §8.4 |
| C11 | Cause a denial of service with an enormous token | §7.6 |

---

# 4. Algorithm

## 4.1 HS256 in Phase 1

| Property | Value |
|----------|-------|
| Algorithm | HS256 — HMAC-SHA256 |
| Key length | 256 bits minimum, from a CSPRNG |
| Key source | `JWT_SECRET_KEY` in configuration |
| Header | `alg`, `typ`, `kid` |

## 4.2 Why Symmetric Is Correct Here

Asymmetric signing exists to let a party verify without being able to sign. In Phase 1 there is exactly one issuer and one verifier, and they are the same application.

| Consideration | HS256 | RS256 |
|--------------|-------|-------|
| Issuer and verifier are the same service | Correct | No benefit |
| Third-party verification needed | No | Would be required |
| Verification cost | Very low | Higher |
| Key material to protect | One secret | Private key plus distribution |
| Public key confusion risk | N/A | Present — C2 |

RS256 with a JWKS endpoint arrives with SSO in Phase 3, per `../00_OVERVIEW/02_ROADMAP.md`, because an external identity provider genuinely needs to verify without signing. Adopting it earlier would add key distribution and the algorithm-confusion surface to buy nothing.

## 4.3 The Accepted Algorithm Is Fixed — C1

The single most important rule in this document.

```python
claims = jwt.decode(
    token,
    key=_key_for_kid(_unverified_kid(token)),
    algorithms=["HS256"],          # a fixed list, never derived from the token
    issuer=settings.JWT_ISSUER,
    audience=settings.JWT_AUDIENCE,
    options={"require": ["exp", "iat", "sub", "jti", "typ", "iss", "aud"]},
)
```

`algorithms` is a constant. It is never read from the token's own header, which is the mistake behind both `alg: none` acceptance and algorithm confusion. A token asserting `alg: none` fails verification because `none` is not in the list, not because the header was inspected and rejected.

## 4.4 Algorithm Confusion — C2

The classic break: a verifier accepting both RS256 and HS256 can be handed a token signed with HMAC using the RSA *public* key as the HMAC secret. The public key is public, so the attacker can sign.

A fixed single-algorithm list makes this impossible. The rule is recorded now, before RS256 exists, because it is the moment RS256 is introduced that the mistake becomes available — and by then the reasoning is easy to lose. When Phase 3 adds RS256, access tokens must be verified with `["RS256"]` only, and the `kid` must determine the key without the algorithm ever being negotiable.

---

# 5. Claims

## 5.1 Access Token

```json
{
  "sub": "8f14e45f-ceea-467a-9e0c-4f2a1b8d3c77",
  "iss": "https://api.inspectwp.com",
  "aud": "inspectwp-api",
  "iat": 1753963200,
  "exp": 1753964100,
  "jti": "3b2f7a91-4c8e-4d05-b1a7-9e6f0d2c5811",
  "typ": "access",
  "role": "premium_user",
  "email_verified": true,
  "sid": "c7d9e1a3-5b04-4f92-8a6e-2d1c7b9f4e35"
}
```

Header:

```json
{ "alg": "HS256", "typ": "JWT", "kid": "2026-07" }
```

## 5.2 Every Claim Has a Security Purpose

| Claim | Purpose | Attack Without It |
|-------|---------|-------------------|
| `sub` | Subject identity | — |
| `iss` | Issuer | C4 — a token from another system with a shared secret |
| `aud` | Audience | C4 — a token minted for a different service |
| `iat` | Issued at | Rejects future-dated tokens |
| `exp` | Expiry | Unbounded lifetime |
| `jti` | Unique identifier | C6 — nothing to revoke |
| `typ` | Token class | C5 — cross-class replay |
| `role` | Coarse route gating | Extra query per request |
| `email_verified` | Write gating | Extra query per request |
| `sid` | Session identifier | C6 — no session-level revocation |

**`iss` and `aud` matter more than they appear to.** They are what prevents a token valid somewhere else from being valid here. If InspectWP ever runs a second service, or shares infrastructure, or a secret is reused by mistake, these two claims are the boundary. Validating them costs nothing and their absence is only noticed after it has been exploited.

## 5.3 All Required Claims Are Enforced

`options={"require": [...]}` rejects a token missing any required claim, rather than treating absence as a default.

A library that treats a missing `exp` as "no expiry" turns an omission into an eternal token. Requiring the claim converts a silent bypass into a hard rejection.

## 5.4 `typ` Is a Permanent Invariant — C5

The middleware in `AUTHENTICATION.md` §7.1 step ③ rejects any token whose `typ` is not exactly `access`.

Today this is close to redundant: refresh tokens are opaque random strings and fail at parsing. It is retained for two reasons.

Phase 3 introduces `typ=mfa_challenge`, per `PASSWORD_POLICY.md` §9.3 — a token issued after correct credentials but before the second factor. If `typ` were unvalidated, that token would be a complete authentication bypass: submit a password, receive a challenge token, use it as an access token, skip MFA entirely.

And a future change might make refresh tokens structured. A check that is spare today and load-bearing tomorrow should not be removed on the grounds that it is currently spare — which is exactly why the reasoning is written down here rather than left to be rediscovered.

## 5.5 Clock Skew — C8

Thirty seconds of leeway on `exp` and `iat`, no more.

Some tolerance is necessary because distributed clocks drift. Large tolerance extends every token's real lifetime — five minutes of leeway makes a fifteen-minute token a twenty-minute token, silently.

Thirty seconds absorbs NTP-synchronized drift and nothing else. `../10_DEPLOYMENT/` requires NTP on all hosts, which is what makes a tolerance this tight safe.

---

# 6. Signing Keys

## 6.1 Requirements

| Property | Value |
|----------|-------|
| Length | 256 bits minimum |
| Generation | CSPRNG |
| Storage | Environment configuration |
| In source control | Never |
| Distinct per environment | Required |
| Distinct from every other secret | Required |
| Rotation | Quarterly, and immediately on suspected exposure |

## 6.2 Weak Secrets Are the Real Break — C3

HS256 is cryptographically sound. Almost every real HS256 forgery came from a guessable secret — a dictionary word, a project name, a default left in place.

A 256-bit random key is not brute-forceable. The controls that ensure it is one:

| Control | Enforcement |
|---------|-------------|
| Length validated at startup | The application refuses to start below 32 bytes |
| Known weak values rejected | `secret`, `changeme`, `password`, and the shipped example values |
| Absent in production | Startup failure — no default, no generated fallback |
| Distinct across environments | Deployment checklist, `../10_DEPLOYMENT/PRODUCTION_CHECKLIST.md` |

**There is no generated-at-startup fallback.** A convenient default that generates a key when none is configured means every restart invalidates every token, and — worse — a multi-worker deployment issues tokens each worker cannot verify. Failing to start is louder and safer.

## 6.3 Environment Separation

A staging key that also verifies in production means a staging token authenticates against production. The `iss` and `aud` claims would catch it if they differ per environment, which they do — but relying on a claim check when key separation is free is the wrong order of defences.

---

# 7. Verification

## 7.1 The Required Sequence

```
① Parse structure                    malformed → 401 invalid_token
② Read kid — unverified              unknown kid → 401 invalid_token
③ Verify the signature with that key mismatch → 401 invalid_token
④ Validate iss and aud               mismatch → 401 invalid_token
⑤ Validate required claims present   missing → 401 invalid_token
⑥ Validate typ == "access"           mismatch → 401 invalid_token
⑦ Validate exp and iat with 30s leeway expired → 401 token_expired
⑧ Check the denylist for jti and sid revoked → 401 token_revoked
⑨ Check account state                inactive → 401 / 403
```

## 7.2 Reading `kid` Before Verification Is Safe; Nothing Else Is

Step ② reads an unverified header value, which looks like it violates §7.3. It does not, because `kid` is used only to select a key from a **closed set**.

An attacker-supplied `kid` either matches a configured key identifier or it does not. If it matches, verification proceeds with a key the attacker does not know. If it does not, the token is rejected. At no point does the value reach a filesystem path, a URL, a database query, or a key-derivation function.

`kid` handling is where several real JWT breaks have occurred — implementations that treated it as a file path or a URL and fetched attacker-controlled key material. The rule is explicit: **`kid` is a lookup into a static map, never an instruction.**

## 7.3 The Payload Is Untrusted Until Step ③ — C7

No claim is used for any purpose before the signature is verified. Not for logging, not for metrics, not for routing, not for an early-exit optimization.

The failure mode is subtle and common: code that logs `sub` from an unverified token, or increments a per-user metric, or looks up a tenant to choose a database. Each turns an unauthenticated caller into someone who can influence server behaviour by editing a base64 string.

## 7.4 Failures Are Indistinguishable

Steps ① through ⑥ all return `401 invalid_token`. A caller cannot tell a bad signature from a wrong audience from a wrong type.

That denies an attacker the feedback loop needed to iterate toward a valid token. `token_expired` and `token_revoked` are distinguished because the client needs to act differently — refresh versus re-authenticate — and neither fact is secret.

## 7.5 Order Is Cost-Ascending

Local arithmetic, then a Redis round trip, then a database query. `AUTHENTICATION.md` §7.2 covers it: an attacker sending random strings should not be able to impose a Redis lookup per request.

## 7.6 Token Size Is Bounded — C11

Tokens over 8 KiB are rejected before parsing.

A legitimate access token is a few hundred bytes. An arbitrarily large header value would otherwise impose parsing and base64-decoding cost per request. The edge layer also caps total header size, per `../10_DEPLOYMENT/NGINX.md`, so this is defence in depth rather than the only limit.

---

# 8. Key Rotation

## 8.1 `kid` Makes Rotation Non-Disruptive

Without `kid`, rotating the signing key invalidates every outstanding token instantly — every user is logged out, and every in-flight request fails. That cost is why keys go unrotated for years.

With `kid`, multiple keys are valid for verification while only one is used for signing.

## 8.2 Procedure

```
① Generate a new key with a new kid — e.g. "2026-10"
② Deploy it as a verification key alongside the current one
        both kids verify; the old kid still signs
③ Confirm every instance has the new key
④ Promote the new kid to signing
        new tokens carry kid=2026-10
⑤ Wait for the longest access token lifetime plus margin — 30 minutes
⑥ Remove the old key from the verification set
⑦ audit: security.signing_key_rotated
```

Step ③ is the one that must not be skipped. Promoting the signing key before every instance can verify it produces tokens that fail on some instances and succeed on others — an intermittent authentication failure that is difficult to diagnose and looks like a load-balancer problem.

## 8.3 Refresh Tokens Are Unaffected

Refresh tokens are opaque and are not signed. A rotation therefore does not disturb sessions: users holding a token signed with the retiring key get a new one at their next refresh, transparently.

This is a practical benefit of the opaque-refresh-token choice in `AUTHENTICATION.md` §6.1 that is easy to overlook.

## 8.4 Retired Keys Are Removed, Not Retained — C10

Step ⑥ deletes the old key. A retired key left in the verification set means a token signed with a possibly-exposed key remains valid indefinitely.

If rotation was triggered by suspected exposure, the emergency variant applies instead: remove the old key immediately, accept that all outstanding access tokens fail, and let clients refresh. `INCIDENT_RESPONSE.md` §6.4 covers it.

## 8.5 Cadence

| Trigger | Action |
|---------|--------|
| Quarterly | Scheduled rotation |
| Suspected exposure | Immediate emergency rotation |
| Departure of anyone with production configuration access | Rotation within 24 hours |
| Any incident touching configuration | Rotation as part of eradication |

Quarterly rotation is not primarily about the key becoming weak — a 256-bit key does not weaken. It is about exercising the procedure. An emergency rotation performed for the first time during an incident is a procedure nobody has tested, and `INCIDENT_RESPONSE.md` §11 makes practised containment steps a requirement rather than an aspiration.

---

# 9. Revocation

## 9.1 Stateless Tokens Are Not Unrevocable

The common claim that JWTs cannot be revoked is a design choice mistaken for a property. A denylist makes them revocable at the cost of one lookup — and InspectWP already performs a lookup per request for ownership, so the marginal cost is negligible.

## 9.2 The Denylist

| Property | Value |
|----------|-------|
| Store | Redis |
| Keys | `jwt:denylist:jti:{jti}`, `jwt:denylist:sid:{sid}` |
| Value | Revocation reason |
| TTL | Remaining lifetime of the longest affected token |
| Checked | Every authenticated request, step ⑧ |

## 9.3 Entries and Their Triggers

| Trigger | Entry | Effect |
|---------|-------|--------|
| Logout | `sid` | The session's outstanding access tokens die |
| Logout everywhere | `sid` per session | All sessions die |
| Refresh reuse detected | `sid` | The compromised family dies |
| Password change | `sid` per session | Every session dies |
| Password reset | `sid` per session | Every session dies |
| Account suspended | `sid` per session | Access ends immediately |
| Account deleted | `sid` per session | Access ends immediately |
| Role changed | `sid` per session | The stale `role` claim cannot be used |

## 9.4 Session-Level Rather Than Token-Level

Almost every entry is by `sid`, not `jti`.

The reason: a single logout must invalidate the current access token *and* any sibling token issued under the same session — for instance in another browser tab that refreshed independently. Denylisting only the presented `jti` would leave siblings working, which makes logout appear to succeed while access continues.

`jti` revocation exists for the narrow case of invalidating one specific token without ending the session.

## 9.5 TTLs Keep the Denylist Bounded

An entry needs to outlive the tokens it suppresses and no longer, since after `exp` the token fails on step ⑦ anyway.

Entries therefore expire in at most fifteen minutes, and the denylist stays proportional to recently-revoked sessions rather than growing forever. This is what makes the design operationally sustainable.

## 9.6 If Redis Is Unavailable

**The denylist check fails closed.** A request whose revocation status cannot be determined is rejected with `503`.

This is the opposite of the rate limiter's fail-open in `../04_API/RATE_LIMITING.md` §3.5, and the asymmetry is deliberate. A missed rate limit permits excess traffic; a missed revocation check permits a logged-out or compromised session to continue. The first is a capacity problem, the second is an authentication bypass — and a Redis outage that also removes revocation is precisely the window an attacker holding a revoked token would want.

Redis availability is therefore an authentication dependency, and `../10_DEPLOYMENT/MONITORING.md` treats it as such.

## 9.7 Role Changes Revoke Sessions

`role` is in the token, so a demotion does not take effect until the token expires — up to fifteen minutes of stale elevated privilege.

Fifteen minutes is unacceptable for a privilege reduction, so `../04_API/users.md` §10.4 revokes all sessions on any role change. The user re-authenticates and receives a token with the correct role.

**This is the price of putting `role` in the token**, and it is worth paying: the claim saves a query on every request, and role changes are rare. The same trade would not work for ownership, which changes constantly — hence `AUTHORIZATION.md` §5.3.

---

# 10. What the Token Deliberately Omits — C9

A JWT payload is base64, not encrypted. Anyone holding the token can read every claim. What is in it is therefore a disclosure decision.

| Omitted | Why |
|---------|-----|
| Email address | Personal data; not needed for a decision |
| Name | Personal data |
| Plan tier | Derivable from `role`; would need revocation on plan change |
| Project, website, or scan identifiers | Ownership is re-derived; `AUTHORIZATION.md` §5.3 |
| Permission lists | Derived, not enumerated; `AUTHORIZATION.md` §7.1 |
| Quota counters | Live state; a token snapshot would be wrong immediately |
| Anything secret | The payload is readable |

## 10.1 The Token Answers One Question

*Who is this, coarsely, and is this credential still valid?*

Everything else is resolved from the database at request time. That keeps the token small, keeps its disclosure surface minimal, and — most importantly — means no authorization decision depends on state captured up to fifteen minutes ago.

## 10.2 `role` and `email_verified` Are the Two Exceptions

Both are in the token because they gate cheaply at stages ② and ③ of the authorization gate, before the expensive ownership query.

Both are re-checked against the database at stage ⑥ for account state. The claim is an optimization for early rejection, not the authority — and §9.7 handles the staleness window that the optimization creates.

---

# 11. Rules

| Rule | Attack |
|------|--------|
| `algorithms` is a fixed list, never read from the token | C1, C2 |
| HS256 in Phase 1; RS256 arrives only with SSO | C2 |
| The signing key is ≥256 bits from a CSPRNG | C3 |
| The application refuses to start without a valid key | C3 |
| There is no generated-at-startup key fallback | C3 |
| Keys are distinct per environment | C4 |
| `iss` and `aud` are validated on every token | C4 |
| Every required claim is enforced as present | C1 |
| `typ` is validated as exactly `access` | C5 |
| `kid` is a lookup into a static map, never an instruction | C2 |
| No claim is used before the signature is verified | C7 |
| Clock leeway is 30 seconds | C8 |
| Structural failures return an indistinguishable error | C3 |
| Tokens over 8 KiB are rejected before parsing | C11 |
| Verification proceeds in cost-ascending order | Availability |
| Revocation is by `sid` for every session-ending event | C6 |
| Denylist entries carry a TTL equal to remaining token lifetime | Sustainability |
| The denylist check fails **closed** | C6 |
| Role changes revoke all sessions | C6, T8 |
| Keys rotate quarterly and immediately on suspected exposure | C10 |
| Retired keys are removed from the verification set | C10 |
| The token carries no personal data and no secret | C9 |
| The token carries no ownership or permission data | T4 |

---

# 12. Verification

| Assertion | Type |
|-----------|------|
| A token with `alg: none` is rejected | Automated |
| A token re-signed with HS256 using an RSA public key is rejected | Automated |
| A token signed with a wrong key is rejected | Automated |
| A token with a modified payload fails verification | Automated |
| A token with a wrong `iss` is rejected | Automated |
| A token with a wrong `aud` is rejected | Automated |
| A token missing `exp` is rejected, not treated as eternal | Automated |
| A token missing `jti`, `typ`, or `sub` is rejected | Automated |
| A token with `typ` altered is rejected | Automated |
| An unknown `kid` is rejected without a filesystem or network access | Automated |
| A `kid` containing a path traversal sequence is rejected | Automated |
| A token expired by 31 seconds is rejected | Automated |
| A token expired by 10 seconds is accepted | Automated |
| A 9 KiB token is rejected before parsing | Automated |
| The application refuses to start with a 16-byte key | Automated |
| The application refuses to start with a known weak key | Automated |
| A logged-out token is rejected before expiry | Automated |
| A revoked `sid` rejects sibling tokens | Automated |
| A role change rejects the previously issued token | Automated |
| With Redis unavailable, authenticated requests return `503` | Automated |
| Denylist entries expire within the access token lifetime | Automated |
| The token payload contains no email, name, or resource identifier | Automated |
| Both `kid` values verify during a simulated rotation window | Automated |
| No log line contains a full token | Automated |

---

# 13. Summary

JWT's poor reputation comes from implementation error, not from the format. Every control in this document maps to a specific historical break, and the two that matter most are almost trivially small: the accepted algorithm list is a constant rather than something read from the token, and `kid` is a lookup into a static map rather than an instruction that could reach a path or a URL. Those two lines of code are the difference between a sound token and the `alg: none` and algorithm-confusion classes of forgery.

HS256 is correct in Phase 1 because there is one issuer and one verifier and they are the same process — asymmetric signing exists to let a party verify without being able to sign, and nobody here needs that yet. RS256 arrives with SSO in Phase 3, and the confusion rule is recorded now precisely because introducing RS256 is the moment the mistake becomes available, by which point the reasoning is easy to lose.

The token deliberately carries as little as possible: identity, a role, a verification flag, and the identifiers needed for revocation. No email, no permissions, no ownership, no quota. Its payload is base64 and therefore public, so every claim is a disclosure decision — and more importantly, no authorization decision should rest on state captured up to fifteen minutes ago. `role` is the one accepted exception, and it is accepted only because role changes are rare and are made to take effect immediately by revoking every session. The same trade would be indefensible for ownership, which changes constantly.

Two asymmetries in this document are deliberate and worth carrying forward. Revocation is by session rather than by token, because a logout that leaves sibling tokens working looks like it succeeded while access continues. And the denylist check fails **closed** while the rate limiter fails open — a missed rate limit is a capacity problem, a missed revocation check is an authentication bypass, and a Redis outage that silently restores revoked sessions is exactly the window an attacker holding one would want. That makes Redis availability an authentication dependency rather than a performance concern.

Finally, quarterly key rotation is not about a 256-bit key weakening, because it does not. It is about exercising the procedure while nothing is wrong. An emergency rotation performed for the first time during an incident is a procedure nobody has tested.

---

# 14. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `API_SECURITY.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/users.md`
- `../05_FRONTEND/AUTH_FLOW.md`
- `../10_DEPLOYMENT/NGINX.md`
- `../10_DEPLOYMENT/MONITORING.md`
- `../10_DEPLOYMENT/PRODUCTION_CHECKLIST.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial JWT Security specification |
