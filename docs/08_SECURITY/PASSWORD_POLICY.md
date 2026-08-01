# InspectWP - Password Policy

**Project:** InspectWP  
**Document:** Password Policy and Credential Storage  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document is the authoritative specification for password requirements, hashing parameters, reset flow security, throttling behaviour, and MFA readiness.

`../04_API/AUTHENTICATION.md` §6.2 and §15 deliberately deferred the hashing parameters here. `README.md` §6.2 records the deferral. This document discharges it: the algorithm, its cost parameters, the reasoning behind each figure, and the upgrade path.

Primary threat: **T3** — credential theft, in both its online form (guessing) and its offline form (cracking a stolen hash).

---

# 2. Scope

## In Scope

- Password requirements and their justification
- Argon2id parameters and the bcrypt fallback
- Rehashing and parameter upgrade
- Breached password rejection
- Password reset security
- Throttling instead of lockout
- MFA readiness
- Credential storage rules

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Login endpoint contract | `../04_API/AUTHENTICATION.md` |
| Login threat model | `AUTHENTICATION.md` §4 |
| Rate limit bucket mechanics | `../04_API/RATE_LIMITING.md` §6 |
| Client-side form validation | `../05_FRONTEND/FORMS.md` |
| Token hashing | `ENCRYPTION.md` §7 |

---

# 3. Password Requirements

## 3.1 The Policy

| Requirement | Value |
|-------------|-------|
| Minimum length | 12 characters |
| Maximum length | 128 characters |
| Character class requirements | **None** |
| Breached password check | Required |
| Similarity to email or name | Rejected |
| Whitespace | Permitted, including leading and trailing |
| Unicode | Permitted, NFKC-normalized |
| Reuse of the current password | Rejected on change |

## 3.2 Length Over Composition

No requirement for an uppercase letter, a digit, or a symbol. This is deliberate and follows NIST SP 800-63B.

Composition rules produce predictable transformations. Requiring a capital, a digit, and a symbol yields `Password1!` — which satisfies every rule and appears near the top of every cracking dictionary. The rule taught the user a pattern the attacker already knows.

Twelve characters of anything is a larger effective keyspace than eight characters of forced variety, and it is easier to remember, which means it is less likely to be written down or reused.

## 3.3 Why Twelve

Eight is the common minimum and is no longer defensible against commodity GPU cracking of fast hashes. Sixteen is more secure and generates enough friction that users adopt patterns to cope.

Twelve, combined with Argon2id's cost in §4 and breached-password rejection in §6, puts offline cracking of a stolen hash out of reach of an opportunistic attacker. The three controls are multiplicative rather than alternatives.

## 3.4 Why a Maximum of 128

A maximum exists to bound the work an unauthenticated request can impose. Argon2id's cost is dominated by its memory and time parameters rather than by input length, but an unbounded input still means unbounded hashing input and unbounded request size.

128 is far above any real password and far below anything that matters. `../04_API/API_GUIDELINES.md` §11 caps request bodies independently.

**The interaction worth naming.** bcrypt silently truncates input at 72 bytes, which means a 128-character maximum under bcrypt is a lie — characters beyond 72 have no effect, and two different long passwords can be equivalent. Argon2id has no such limit, so the stated maximum is the real maximum. This is one of the reasons §4.2 selects Argon2id rather than the more familiar bcrypt.

## 3.5 Unicode Normalization

Passwords are NFKC-normalized before hashing, at registration, at change, and at verification.

Without it, a password containing a composed character hashes differently depending on the client's input method, and a user who set their password on one platform cannot log in from another. Normalizing at all three points is required — normalizing at registration only produces a stored hash that verification can never match.

## 3.6 Similarity Rejection

A password containing the local part of the user's email address, or their name, is rejected.

This closes the most productive single guess an attacker makes against a known target. It is a narrow control and it is cheap.

---

# 4. Hashing

## 4.1 Parameters

**Argon2id**, the specification's own recommendation for password storage — it combines Argon2i's side-channel resistance with Argon2d's resistance to time-memory trade-offs.

| Parameter | Value | Purpose |
|-----------|-------|---------|
| Variant | Argon2id | Resists both side-channel and GPU attacks |
| Memory cost `m` | 65536 KiB (64 MiB) | The dominant defence against parallel hardware |
| Time cost `t` | 3 | Iterations over the memory block |
| Parallelism `p` | 4 | Lanes |
| Salt length | 16 bytes, per password, from a CSPRNG | Defeats rainbow tables and cross-account comparison |
| Output length | 32 bytes | 256 bits |
| Target verification time | 100–150 ms on production hardware | §4.4 |
| Encoding | PHC string format | Parameters travel with the hash |

```
$argon2id$v=19$m=65536,t=3,p=4$<base64 salt>$<base64 hash>
```

## 4.2 Why Argon2id and Not bcrypt

| Property | bcrypt | Argon2id |
|----------|--------|----------|
| Memory hardness | ~4 KiB, fixed | Configurable, 64 MiB here |
| GPU resistance | Moderate | Strong |
| ASIC resistance | Weak | Strong |
| Input length limit | **72 bytes, silently truncated** | None |
| Parameter flexibility | Cost only | Memory, time, parallelism |
| Standing | Long-proven | Password Hashing Competition winner, 2015 |

**Memory hardness is the decisive property.** bcrypt's ~4 KiB working set fits in on-chip memory, so an attacker can run thousands of instances in parallel on a GPU. Argon2id at 64 MiB means each parallel instance needs 64 MiB of bandwidth-limited memory, which collapses the attacker's parallelism advantage — the constraint stops being compute and becomes memory bandwidth, which does not scale the way compute does.

The 72-byte truncation is the second reason, per §3.4: it would make the documented 128-character maximum untrue.

## 4.3 The bcrypt Fallback

bcrypt with cost 12 is permitted only where an Argon2id implementation is genuinely unavailable. If used:

| Requirement | Value |
|-------------|-------|
| Cost | 12 minimum |
| Maximum password length | **72 bytes**, and the policy maximum must be lowered to match |
| Pre-hashing to evade truncation | **Forbidden** |
| Migration | Rehash to Argon2id on next successful login |

**Pre-hashing is forbidden** even though it appears to solve the truncation problem. Feeding SHA-256 output into bcrypt introduces null-byte handling hazards and a password-shucking attack in which an attacker who obtains the intermediate hash from an unrelated breach can attack the bcrypt layer with a known plaintext. Lower the maximum instead; do not compose primitives to work around one's limits.

## 4.4 Why 100–150 Milliseconds

The parameters are chosen to hit a target verification time, not the reverse — hardware changes and the parameters must follow it.

| Consideration | Effect |
|--------------|--------|
| User-perceptible delay | 150 ms is invisible inside a network round trip |
| Online guessing rate | ~7–10 attempts per second per worker, before rate limits |
| Offline cracking cost | Each candidate costs the attacker 64 MiB and ~100 ms of memory-bound work |
| Login throughput | A worker handling logins spends 100 ms of CPU per attempt |

**The throughput consequence must be designed for, not discovered.** A login endpoint that occupies a worker for 100 ms of CPU is a self-inflicted denial-of-service surface if unbounded. Two things prevent that: `../04_API/RATE_LIMITING.md` §6.1 caps attempts per IP and per email, and hashing runs in a thread pool so the async event loop is not blocked. Without the second, one concurrent burst of logins stalls every unrelated request on the same worker.

## 4.5 Parameters Are Configuration

`ARGON2_MEMORY_COST`, `ARGON2_TIME_COST`, `ARGON2_PARALLELISM`, all from environment configuration per `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11.

They are calibrated per deployment: the correct value is whatever hits the target time on that hardware, so a fixed constant would be wrong on half of them.

**A configured floor is enforced at startup.** Values below the documented minimums cause the application to refuse to start rather than to log a warning. A warning about weak password hashing is a warning nobody reads, and the failure is silent for years.

## 4.6 Verification Is Constant-Time

Comparison uses the library's constant-time verification. A byte-by-byte comparison that returns early leaks the length of the matching prefix, which is exploitable given enough samples.

`AUTHENTICATION.md` §4.4 covers the separate timing concern — equalizing the known and unknown account paths with a dummy hash.

---

# 5. Rehashing and Parameter Upgrade

## 5.1 Transparent Upgrade on Login

Because parameters travel in the PHC string, a stored hash can be compared against current configuration.

```
Successful verification
      │
      ▼
Stored parameters == configured parameters?
      │
      ├── yes ──► done
      │
      └── no  ──► rehash the plaintext at current parameters
                      │
                      ▼
                  update users.password_hash
                      │
                      ▼
                  audit: auth.password_rehashed
```

The plaintext is available at exactly this moment and at no other, so this is the only opportunity to upgrade without forcing a reset.

## 5.2 Users Who Never Log In Keep Old Hashes

An honest limit. A dormant account retains whatever parameters were current when it was last used.

That is acceptable because the old parameters were adequate when set, and it is bounded by `PRIVACY.md` §8, which deletes accounts dormant beyond the retention period. A forced reset for everyone is the alternative and it is worse: it generates mass password-reset email, which is indistinguishable from a phishing campaign.

## 5.3 The Dummy Hash Follows the Parameters

`AUTHENTICATION.md` §4.4 verifies unknown emails against a dummy hash to equalize timing. If parameters are raised, the dummy hash must be regenerated in the same change.

It is generated at application startup using current configuration, so this is automatic rather than a step someone must remember. `VERIFICATION.md` §7.2 asserts it.

## 5.4 Review Cadence

Parameters are reviewed annually and on any hardware change. `INCIDENT_RESPONSE.md` §9 additionally triggers a review after any incident involving credential exposure.

---

# 6. Breached Password Rejection

## 6.1 The Control

At registration, at password change, and at password reset, the candidate is checked against a corpus of known-breached passwords.

A match is rejected with `422 password_breached` and a message explaining that the password appears in a public breach corpus — not that it is weak, which would be untrue and unhelpful.

## 6.2 The Check Must Not Disclose the Password

Two acceptable implementations:

| Approach | Mechanism | Trade |
|----------|-----------|-------|
| Local corpus | Downloaded hash set, checked offline | No third-party dependency; storage and refresh cost |
| Range query | SHA-1 prefix sent, suffixes returned, matched locally | No corpus to maintain; a third-party call |

The range approach — sending only the first five hexadecimal characters of the SHA-1 hash and matching returned suffixes locally — never transmits the password or its full hash. Either is acceptable; the plaintext leaving the process is not.

**If the check is unavailable**, registration proceeds. Failing closed here would make the platform unusable during a third-party outage, and the password still satisfies every other requirement. The event is logged and alerted, because a permanently failing check is a silently removed control.

## 6.3 Why This Matters More Than Composition Rules

`AUTHENTICATION.md` §4.3 identifies credential stuffing as the attack that per-email throttling barely touches. Rejecting breached passwords means the specific pairs an attacker holds are not valid on this platform.

It does not stop stuffing — a user may reuse a password that has not yet appeared in a corpus — but it removes the largest and most-attacked slice of the input space, which no composition rule does.

---

# 7. Throttling, Not Lockout

## 7.1 The Decision

Failed logins never lock an account.

## 7.2 Why

| Approach | Bounds guessing | DoS primitive |
|----------|:---------------:|:-------------:|
| Account lockout after N failures | Yes | **Yes** — any user can be locked by anyone |
| Rate limiting plus progressive delay | Yes | No |

Lockout hands an attacker the ability to deny service to any user whose email address they know, at zero cost. `AUTHENTICATION.md` §4.6 records this as attack A14.

Rate limiting achieves the same bound on guessing rate and expires on its own, so a legitimate user regains access by waiting rather than by contacting support.

## 7.3 The Layers

| Layer | Effect |
|-------|--------|
| Per-IP limit, 10 per 15 min | Single-source brute force |
| Per-email limit, 5 per 15 min | Targeted attack across many IPs |
| Sustained per-email, 20 per 24 h | Slow guessing |
| Progressive delay | Degrades automation without denying access |
| Argon2id cost | ~100 ms floor per attempt even if limits fail open |

## 7.4 Suspension Is Not Lockout

Administrative suspension exists, per `../04_API/users.md` §10, is deliberate, is audited at high severity, and is reversible by an administrator.

It is never triggered by failed authentication. That separation is what keeps §7.2 true.

---

# 8. Password Reset

## 8.1 Flow

```
POST /auth/password-reset/request
      │  IP and email rate limited
      ▼
Uniform 202 regardless of whether the account exists     T7
      │
      ▼
Account exists?
      ├── no ──► stop silently, no email sent
      └── yes ─►
                Generate a 256-bit token
                Store SHA-256(token) with a 1-hour expiry
                Invalidate any outstanding reset token
                Email a link containing the plaintext token
                audit: auth.password_reset_requested
      │
      ▼
POST /auth/password-reset/confirm
      │  rate limited by token and by IP
      ▼
Hash the presented token, look up, check expiry and single-use flag
      │  invalid ──► 400 invalid_token · uniform for unknown and expired
      ▼
Validate the new password against the full policy
      │
      ▼
Rehash at current parameters
Mark the reset token consumed
Revoke every session for the user            §8.5
Send a confirmation email to the address     §8.6
audit: auth.password_reset_completed
```

## 8.2 Reset Tokens Are Credentials

| Property | Value | Reason |
|----------|-------|--------|
| Entropy | 256 bits from a CSPRNG | Unguessable |
| Storage | SHA-256 hash | A database disclosure yields nothing usable |
| Lifetime | 1 hour | Bounds exposure in a mailbox |
| Uses | One | Replay after use is impossible |
| Scope | One user, password change only | Cannot be repurposed |
| Outstanding tokens | One at a time | A new request invalidates the previous |
| Transport | Email only | Never logged, never in a response body |

## 8.3 Uniform Responses — T7

The request endpoint returns `202` whether or not the account exists. `AUTHENTICATION.md` §4.5 explains why reset must not disclose existence even though registration does: here the disclosure buys the user nothing, so there is no trade to make.

The confirm endpoint returns the same `400 invalid_token` for an unknown token, an expired token, and a consumed token. Distinguishing them would tell an attacker holding a stale token that it was once valid.

## 8.4 One Outstanding Token

A new request invalidates the previous token. This prevents accumulation of live credentials in a mailbox and means an attacker who triggers many resets does not multiply their chances — they replace one token with another.

## 8.5 Reset Revokes Every Session

The critical step, and the one most often omitted.

A user resetting their password may be responding to a compromise. If the attacker holds a live session, leaving it active means the reset accomplished nothing. Revoking all sessions — including the requesting one — makes the reset an actual eviction.

`../04_API/users.md` §7.3 applies the same rule to a voluntary password change.

## 8.6 Confirmation Email

Sent after a completed reset, to the account address, and it cannot be suppressed.

If an attacker completes a reset, the legitimate owner learns immediately. That is detection performed by the person best placed to act, and it is the only signal available to a user whose account was taken over through a compromised mailbox.

## 8.7 Reset Cannot Change the Email Address

The reset flow touches the password and nothing else.

Otherwise a single stolen reset link becomes permanent account ownership. Email changes require the current password and verification sent to the **old** address, per `../04_API/users.md` §8.

---

# 9. MFA Readiness

`../00_OVERVIEW/02_ROADMAP.md` places MFA in Phase 3. Phase 1 must not foreclose it, and the constraints are recorded now.

## 9.1 Anticipated Factors

| Factor | Priority | Notes |
|--------|----------|-------|
| TOTP | First | Standard, offline, no delivery dependency |
| Recovery codes | With TOTP | Single-use, hashed at rest |
| WebAuthn | Second | Phishing-resistant; the eventual goal |
| SMS | **Not planned** | SIM-swap exposure exceeds the convenience gain |

## 9.2 Phase 1 Constraints That Keep MFA Feasible

| Constraint | Why |
|------------|-----|
| Login is a discrete endpoint returning tokens on success | A challenge step can be inserted before issuance |
| Tokens are issued only after full authentication | No partially-authenticated session to elevate |
| `sid` identifies a session | An MFA-satisfied claim attaches naturally |
| Sessions are enumerable and revocable | Enabling MFA can revoke pre-MFA sessions |
| Password change requires the current password | The pattern extends to requiring a second factor |
| `auth_sessions` carries per-session metadata | An `mfa_satisfied` column is additive |

## 9.3 The Anticipated Flow

```
Credentials verified
      │
      ▼
MFA enabled for this user?
      ├── no ──► issue tokens
      └── yes ─►
                Issue a short-lived challenge token · typ=mfa_challenge · 5 min
                No access token, no refresh token, no cookie
                      │
                      ▼
                POST /auth/mfa/verify with the challenge token and code
                      │  rate limited per challenge · 5 attempts
                      ▼
                Code valid?
                      ├── no ──► 401, increment, audit
                      └── yes ─► issue access and refresh tokens
```

The challenge token carries `typ=mfa_challenge`, which the middleware in `AUTHENTICATION.md` §7.1 step ③ already rejects for data endpoints. The `typ` validation that is arguably redundant today becomes load-bearing then — which is why `JWT.md` §5.4 treats it as a permanent invariant.

## 9.4 Recovery Codes

Ten single-use codes, generated once, displayed once, stored as individual SHA-256 hashes, invalidated on use, regenerable only with the current password and a satisfied second factor.

Displayed once rather than retrievable: a code list that can be fetched again is a standing bypass of the second factor.

---

# 10. Credential Storage Rules

| Rule | Threat |
|------|--------|
| Plaintext passwords are never stored | T3 |
| Plaintext passwords are never logged, at any level | T3, T9 |
| Plaintext passwords never appear in an error message or response | T3 |
| Passwords are not written to an error-reporting service | T3 |
| Password hashes are never returned by any endpoint | T3 |
| Password hashes are excluded from every serialization schema | T3 |
| Password hashes are excluded from data export | T3 |
| Password hashes are excluded from webhook payloads | T3 |
| Reset tokens are stored hashed | T3 |
| Recovery codes are stored hashed, individually | T3 |
| Backups containing hashes are encrypted | T3 |

## 10.1 Exclusion at the Schema Level

`password_hash` is absent from every Pydantic response model. It is not filtered out at serialization — the field does not exist in the output type.

`../04_API/API_GUIDELINES.md` §7 makes response models explicit rather than derived from ORM objects, so there is no path by which a new endpoint accidentally serializes the column. This is the same structural-over-procedural preference as `SECURITY_ARCHITECTURE.md` §8.

## 10.2 Data Export Excludes Hashes

`PRIVACY.md` §10.4 excludes `password_hash` from the GDPR export.

The hash is technically personal data. Including it would place an offline-crackable artifact in a file the user may store insecurely or forward, and it serves no purpose in a data-portability response.

---

# 11. Rules Summary

| Rule | Threat |
|------|--------|
| Minimum 12, maximum 128 characters, no composition requirements | T3 |
| NFKC normalization at registration, change, and verification | Correctness |
| Passwords similar to the email local part or name are rejected | T3 |
| Argon2id, m=64 MiB, t=3, p=4, 16-byte salt, 32-byte output | T3 |
| Parameters are configuration with an enforced floor at startup | T3 |
| Verification targets 100–150 ms and runs in a thread pool | T3, availability |
| Hashes are upgraded transparently on login | T3 |
| The dummy timing hash uses current parameters | T7 |
| bcrypt is a fallback only; pre-hashing is forbidden | T3 |
| Breached passwords are rejected; the check fails open and alerts | T3 |
| Failed logins never lock an account | T3, availability |
| Reset tokens are 256-bit, hashed, one-hour, single-use, one at a time | T3 |
| Reset responses are uniform for existence, expiry, and consumption | T7 |
| A completed reset revokes every session and emails the account | T3 |
| Reset cannot change the email address | T3 |
| Hashes are absent from response models, exports, and webhooks | T3 |

---

# 12. Verification

| Assertion | Type |
|-----------|------|
| Stored hashes are Argon2id with the configured parameters | Automated |
| The application refuses to start below the parameter floor | Automated |
| Verification time falls within 100–150 ms on CI hardware | Automated, tolerance-bounded |
| Hashing does not block the event loop under concurrent login | Automated |
| A hash stored with old parameters is upgraded on login | Automated |
| The dummy hash's parameters equal configuration | Automated |
| An 11-character password is rejected; 12 is accepted | Automated |
| A 129-character password is rejected | Automated |
| Composed and decomposed Unicode forms of one password both verify | Automated |
| A known-breached password is rejected | Automated |
| A breach-service outage does not block registration | Automated |
| Twenty failed logins do not prevent a correct one after the window | Automated |
| A consumed reset token is rejected with the same error as an unknown one | Automated |
| An expired reset token is rejected with the same error | Automated |
| A completed reset revokes all sessions | Automated |
| A new reset request invalidates the previous token | Automated |
| No response body in any endpoint contains `password_hash` | Automated, schema introspection |
| No log line in a full credential flow contains a plaintext password | Automated |
| The data export contains no hash | Automated |

---

# 13. Summary

This document discharges the hashing specification that `../04_API/AUTHENTICATION.md` deferred. The answer is Argon2id at 64 MiB, three iterations, four lanes, targeting 100–150 ms of verification — with the parameters held in configuration because the correct value is whatever hits that target on the deployment's hardware, and with a floor enforced at startup because a warning about weak password hashing is a warning nobody reads.

Memory hardness is the reason for the choice. bcrypt's four-kilobyte working set fits in on-chip memory, so an attacker parallelizes it across a GPU cheaply; Argon2id at 64 MiB makes each parallel candidate cost bandwidth-limited memory, and memory bandwidth does not scale the way compute does. The second reason is smaller but decisive for honesty: bcrypt silently truncates at 72 bytes, which would make the documented 128-character maximum untrue. Pre-hashing to work around that is forbidden rather than clever — it introduces password-shucking exposure, and composing primitives to evade one's limits is how subtle breaks get introduced.

The policy itself rejects composition rules in favour of length. Requiring a capital, a digit, and a symbol produces `Password1!`, which satisfies every rule and sits near the top of every cracking dictionary — the rule taught the user a pattern the attacker already knows. Twelve characters of anything, Argon2id's cost, and breached-password rejection are three multiplicative controls rather than three alternatives, and the third is the only one that touches credential stuffing at all.

Two decisions are about not handing the attacker a tool. Accounts are never locked by failed logins, because a lockout is a denial-of-service primitive aimed at any user whose email address is known; self-expiring throttles bound the guessing rate without that side effect. And the reset flow changes the password only — never the email address — because otherwise a single stolen reset link converts into permanent account ownership. The step most often skipped is the one that makes a reset meaningful: revoking every session, including the requesting one, since a user resetting a password may be evicting an intruder who currently holds a live session.

MFA is Phase 3, and the constraints that keep it feasible are recorded now. The `typ` claim validated on every access token is arguably redundant today, because refresh tokens are opaque and fail at parsing anyway. It becomes load-bearing the moment a `typ=mfa_challenge` token exists, which is why it is treated as a permanent invariant rather than a check that happens to be spare.

---

# 14. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `JWT.md`
- `AUTHORIZATION.md`
- `RATE_LIMITING.md`
- `ENCRYPTION.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../03_DATABASE/users.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/users.md`
- `../05_FRONTEND/FORMS.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Password Policy; discharges the hashing parameters deferred from `../04_API/AUTHENTICATION.md` §6.2 |
