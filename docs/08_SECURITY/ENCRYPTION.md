# InspectWP - Encryption

**Project:** InspectWP  
**Document:** Encryption and Key Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/ARCHITECTURE.md` §16 lists "encrypt sensitive data" among its security principles, and `../07_REPORTS/STORAGE.md` §3.6 deferred key management to this document, recorded in `README.md` §6.2.

This document specifies what is encrypted, what is hashed, what is deliberately neither, the TLS configuration on every channel, and the key hierarchy with its rotation procedures.

The organizing idea is that **encryption, hashing, and plaintext are three different answers to three different questions**, and most cryptographic mistakes come from applying one where another belongs. §3 makes the distinction explicit before anything else, because the rest of the document depends on it.

Threats: **T3** and **T6**, with **T9** contributing.

---

# 2. Scope

## In Scope

- The encryption, hashing, and plaintext decision framework
- Encryption in transit on every channel
- TLS configuration and cipher selection
- Encryption at rest
- Password hashing versus token hashing
- The key hierarchy
- Key generation, storage, rotation, and destruction
- Certificate management

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Password policy and Argon2 parameters | `PASSWORD_POLICY.md` §4 |
| Secret storage and rotation logistics | `SECRETS_MANAGEMENT.md` |
| JWT signing key rotation mechanics | `JWT.md` §8 |
| TLS deployment configuration | `../10_DEPLOYMENT/HTTPS.md` |
| Certificate renewal automation | `../10_DEPLOYMENT/HTTPS.md` |
| Backup mechanics | `../10_DEPLOYMENT/BACKUPS.md` |

---

# 3. The Decision Framework

## 3.1 Three Questions

| Question | Answer | Primitive |
|----------|--------|-----------|
| Do we need to recover the original value? | Yes | **Encryption** |
| Do we only need to verify a presented value? | Yes | **Hashing** |
| Do we need to read, index, search, or display it? | Yes | **Plaintext**, protected by access control |

## 3.2 Applied

| Data | Recover? | Verify? | Answer |
|------|:--------:|:-------:|--------|
| Password | No | Yes | Argon2id hash |
| Refresh token | No | Yes | SHA-256 hash |
| Share token | No | Yes | SHA-256 hash |
| Verification token | No | Yes | SHA-256 hash |
| Webhook secret | No | Yes | SHA-256 hash |
| Report artifact | Yes | No | AES-256 at rest |
| Finding evidence | Yes | No | Plaintext, access-controlled |
| Email address | Yes | No | Plaintext, access-controlled |
| Website domain | Yes | No | Plaintext, access-controlled |

## 3.3 Why Evidence Is Not Encrypted at the Column Level

The decision most likely to be questioned, so the reasoning is recorded.

Evidence must be searched, filtered, aggregated into scores, rendered into reports, and fed to the AI context builder. Column-level encryption would mean decrypting on every read, which is every read — the application would hold the key in memory and use it constantly.

| Threat | Column encryption helps? |
|--------|:------------------------:|
| Stolen disk or volume snapshot | **No** — volume encryption already covers it |
| Stolen backup file | **No** — backup encryption already covers it |
| SQL injection | **No** — the application decrypts for the attacker |
| Compromised application | **No** — the key is in the process |
| A database administrator reading rows directly | **Yes** — the only real gain |

The last row is a genuine benefit and it is addressed differently: `SQL_INJECTION.md` §10 restricts roles so no human uses the application role, and `AUDIT_LOGGING.md` §5 records administrative data access.

Column encryption would add substantial complexity, prevent indexing, break the filtering surface in `../04_API/FILTERING_AND_SORTING.md`, and defend against one threat that role separation addresses better. `PRIVACY.md` §6 handles the actual evidence risk — **T6** — through redaction at capture, which removes the secret rather than encrypting it.

## 3.4 The General Rule

**Encrypt what must be recovered and would be dangerous at rest. Hash what only needs verifying. Leave the rest plaintext and control access to it.**

Encrypting something that must be read constantly is complexity that protects against a threat the layer below already covers.

---

# 4. Encryption in Transit

## 4.1 Every Channel

| Channel | Protection | Certificate Validation |
|---------|-----------|:----------------------:|
| Browser → Nginx | TLS 1.3, 1.2 minimum | N/A — we present |
| Nginx → FastAPI | Container network, internal | Optional; segmentation is the control |
| Nginx → Next.js | Container network, internal | Optional |
| App → PostgreSQL | TLS required | **Verified** |
| App → Redis | TLS in production | **Verified** |
| Worker → AI provider | TLS 1.2+ | **Verified** |
| Worker → scanned website | TLS as offered | Verified, **and failures are findings** |
| Platform → webhook endpoint | TLS required, `https` only | **Verified** |
| Platform → SMTP | STARTTLS required | **Verified** |
| Platform → object storage | TLS required | **Verified** |

## 4.2 Internal Hops Are Not TLS-Terminated in Phase 1

Nginx to FastAPI runs over the Docker bridge network without TLS.

| Consideration | Assessment |
|--------------|-----------|
| Traffic leaves the host | No — `../10_DEPLOYMENT/ARCHITECTURE.md` |
| An attacker on the bridge network | Requires container compromise already |
| Operational cost of internal mTLS | Certificate distribution and rotation |
| Value added | Marginal at single-host scale |

**When this changes**: a multi-host deployment where traffic crosses a network boundary requires TLS on internal hops. `../10_DEPLOYMENT/SCALING.md` records it as a prerequisite for that topology rather than a later improvement — because the moment traffic leaves the host, the reasoning above stops applying.

## 4.3 Database and Redis Connections Verify Certificates

`sslmode=verify-full` for PostgreSQL, not `require`.

The difference matters: `require` encrypts and accepts any certificate, which stops passive interception and not an active one. `verify-full` checks the certificate chain and the hostname, which is what makes the connection authenticated as well as confidential.

`ENCRYPTION` on Redis connections in production, with certificate verification. Redis holds session state and the token denylist — `JWT.md` §9.6 makes it an authentication dependency, so an attacker who can manipulate Redis traffic can un-revoke a session.

## 4.4 Scanned Website TLS Is a Special Case

The only channel where a validation failure is expected output rather than an error.

| Situation | Handling |
|-----------|----------|
| Valid certificate | Recorded; no finding |
| Expired certificate | **Finding** — `SSL-` family |
| Self-signed | **Finding** |
| Hostname mismatch | **Finding** |
| Weak protocol or cipher | **Finding** |
| Handshake failure | `tls_handshake_failed` scanner outcome |

`../02_SCANNER/SCANNER_CATALOG.md` §7 defines the `SSL-` rules. The scanner records the validation result rather than aborting, because the result *is* the product.

**Validation is never disabled for the platform's own outbound calls.** There is no configuration flag for it — `API_SECURITY.md` §4.4 and `SECRETS_MANAGEMENT.md` §11 both make the argument that a flag like that gets enabled for a debugging session and left on.

## 4.5 Webhooks Require `https`

`../04_API/WEBHOOKS.md` §9.4 rejects `http` endpoints outright.

A webhook payload contains customer data — scan results, finding counts, website identifiers. Delivering it over cleartext at the customer's request would export their data unprotected because they misconfigured a field, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4's trust commitment does not permit that.

---

# 5. Encryption at Rest

## 5.1 What Is Encrypted

| Data | Mechanism | Key |
|------|-----------|-----|
| Database volume | Host or cloud volume encryption | Infrastructure-managed |
| Report artifacts | Server-side AES-256-GCM | `STORAGE_ENCRYPTION_KEY`, enveloped |
| Database backups | Encrypted, mandatory | Backup key, held externally |
| Configuration backups | Encrypted, mandatory | Backup key, held externally |
| Redis persistence | Volume encryption | Infrastructure-managed |
| Log files | Volume encryption | Infrastructure-managed |

## 5.2 Report Artifacts Get Application-Level Encryption

The only data with encryption above the volume layer, and `../07_REPORTS/STORAGE.md` §3 explains why.

A report is the most complete disclosure object on the platform: a prioritized, evidence-backed weakness map for a website, in a single file. Volume encryption protects it against physical disk theft. Application-level encryption additionally protects it against a storage misconfiguration — a bucket policy change, a credential leak, a provider-side access error.

Since artifacts are written once and read occasionally, the cost is negligible. That is the inverse of evidence in §3.3, which is read constantly.

## 5.3 AES-256-GCM

Authenticated encryption. Both confidentiality and integrity, so a modified ciphertext fails to decrypt rather than producing altered plaintext.

`../04_API/reports.md` §9.4 also records a SHA-256 checksum of each artifact, which is a separate integrity guarantee at the content level rather than the ciphertext level — it detects a re-generated or substituted artifact, not just a corrupted one.

## 5.4 Backups Are Encrypted Without Exception

A database backup contains password hashes and every hashed token. A configuration backup contains every secret.

| Rule |
|------|
| Encryption is mandatory, with no unencrypted option |
| The backup key is not stored with the backups |
| The backup key is not the storage encryption key |
| Restore is tested quarterly into an isolated environment |
| Retention per `PRIVACY.md` §8 |

**Storing the key alongside the backups is the failure that makes backup encryption decorative**, and it is common — a key in the same bucket, the same host, or the same configuration file that the backup script reads. `../10_DEPLOYMENT/BACKUPS.md` requires separation.

## 5.5 Volume Encryption Is Necessary and Not Sufficient

It protects a stolen disk. It protects nothing against an attacker with access to a running system, because the volume is mounted and decrypted.

Stating this because volume encryption is often cited as "data is encrypted at rest" in a way that implies more protection than it provides. It defends one threat — physical media disclosure — and `SQL_INJECTION.md` §10 and `AUTHORIZATION.md` §5 defend the rest.

---

# 6. Password Hashing

`PASSWORD_POLICY.md` §4 is authoritative. Summarized here because §7 contrasts against it.

| Property | Value |
|----------|-------|
| Algorithm | Argon2id |
| Memory | 64 MiB |
| Time | 3 iterations |
| Parallelism | 4 |
| Salt | 16 bytes, per password, CSPRNG |
| Output | 32 bytes |
| Target | 100–150 ms verification |

## 6.1 Deliberately Slow

Every property is chosen to make verification expensive. That is the opposite of every other performance decision in the platform, and it is correct because the attacker's cost scales with ours while our cost is paid once per login and theirs is paid per candidate.

---

# 7. Token Hashing

## 7.1 SHA-256, Unsalted

| Token | Entropy | Storage |
|-------|---------|---------|
| Refresh token | 256 bits | SHA-256 |
| Share token | 160 bits | SHA-256 |
| Verification token | 256 bits | SHA-256 |
| Reset token | 256 bits | SHA-256 |
| Recovery code | 128 bits | SHA-256 |
| API key (Phase 2) | 256 bits | SHA-256 |

## 7.2 Why Fast Hashing Is Correct Here

The contrast that makes §6 comprehensible.

| Property | Password | Token |
|----------|----------|-------|
| Entropy | Low — human-chosen | 128–256 bits, CSPRNG |
| Guessable | Yes, from a dictionary | No |
| Reused elsewhere | Frequently | Never |
| Attacker's approach | Iterate candidates | None available |
| Correct hash | Slow — Argon2id | Fast — SHA-256 |

Argon2id exists to make iterating a small candidate space expensive. A 256-bit random token has no candidate space to iterate, so slowing the hash protects against nothing while making every request slower.

Using Argon2id for refresh tokens would add 100 ms to every token refresh in exchange for no security gain — a change that looks more secure and is strictly worse.

## 7.3 Why No Salt

A salt prevents precomputation and cross-account comparison, both of which require a guessable input. There is no rainbow table for 256-bit random values and never will be.

Unsalted also permits the lookup that makes verification work: hash the presented token and query by hash. A per-record salt would require reading every candidate row first, which is not a lookup.

## 7.4 Short Lifetimes Are Part of the Design

| Token | Lifetime |
|-------|----------|
| Refresh | 30 days sliding, 180 absolute |
| Reset | 1 hour |
| Verification | 24 hours |
| Share | Configurable, expiry mandatory |

Even a stolen hash is worthless within a bounded window, which is a second reason the fast-hash choice is safe.

---

# 8. Key Management

This section discharges the deferral from `../07_REPORTS/STORAGE.md` §3.6.

## 8.1 The Hierarchy

```
Infrastructure-managed keys
      │  volume encryption · provider-managed · outside our control
      ▼
─────────────────────────────────────────────────────────────
Application keys · from configuration · SECRETS_MANAGEMENT.md
      │
      ├── JWT_SECRET_KEY              token signing        quarterly
      ├── SECRET_KEY                  general signing      quarterly
      ├── STORAGE_ENCRYPTION_KEY      KEK for artifacts    annually
      ├── BACKUP_ENCRYPTION_KEY       backup encryption    annually
      └── WEBHOOK_SIGNING_KEY         outbound HMAC        quarterly
      │
      ▼
Derived keys · never stored
      │
      └── Per-artifact data keys      envelope · §8.4
```

## 8.2 Generation

| Requirement | Value |
|-------------|-------|
| Source | A cryptographic RNG — `secrets`, `/dev/urandom`, or a provider KMS |
| Minimum length | 256 bits |
| Encoding | base64 for configuration transport |
| Never derived from a password or a phrase | Required |
| Never reused across purposes | Required |
| Never reused across environments | Required |

**No key is derived from a passphrase.** A human-memorable input has far less entropy than the key length suggests, and a passphrase-derived key inherits that weakness while appearing to be 256 bits.

**No key serves two purposes.** Using `JWT_SECRET_KEY` for cursor signing would mean rotating one function's key breaks the other, and a weakness found in one usage compromises both.

## 8.3 Storage

Phase 1: configuration, per `SECRETS_MANAGEMENT.md` §10. Phase 3: a secret manager, per §14 of that document.

| Rule |
|------|
| Never in source control |
| Never in a container image layer |
| Never logged — fingerprints only |
| Never returned by any endpoint |
| Distinct per environment, verified by fingerprint |

## 8.4 Envelope Encryption for Artifacts

The scheme that makes rotation feasible.

```
STORAGE_ENCRYPTION_KEY  (KEK — the key-encrypting key)
      │
      │  a fresh 256-bit data key per artifact
      ▼
Data key  ──encrypts──►  artifact bytes  (AES-256-GCM)
      │
      │  the data key is itself encrypted with the KEK
      ▼
Wrapped data key stored in the artifact's metadata
```

| Property | Consequence |
|----------|-------------|
| One data key per artifact | A compromised data key exposes one report |
| The KEK never encrypts artifact bytes | Its exposure surface is small |
| Data keys are never stored unwrapped | The KEK is required to read anything |
| Rotation re-encrypts wrapped keys only | Artifacts are untouched — §8.5 |

## 8.5 Rotating the Storage Key

Without the envelope, rotating the artifact encryption key means downloading, decrypting, re-encrypting, and re-uploading every report — expensive enough that it would not happen.

With it:

```
① Generate a new KEK with a new identifier
② Deploy it alongside the current KEK
        both are available for unwrapping
③ For each artifact: unwrap the data key with the old KEK,
   rewrap with the new KEK, update the metadata
        the artifact bytes are never read or rewritten
④ Confirm every artifact carries the new KEK identifier
⑤ Promote the new KEK for new artifacts
⑥ Remove the old KEK
⑦ audit: security.storage_key_rotated
```

Only the wrapped keys — a few dozen bytes each — are processed. Annual rotation is therefore feasible rather than theoretical, and `SECRETS_MANAGEMENT.md` §12.5 explains why annual rather than quarterly is right for a key with no exposure indicator.

## 8.6 Rotating the Signing Key

`JWT.md` §8. The `kid` header permits multiple valid verification keys while one signs, so rotation causes no logouts.

Note the asymmetry with §8.5: signing key rotation needs no data migration at all, because past signatures do not need to remain verifiable once their tokens have expired. Encryption key rotation must preserve access to past data; signing key rotation does not.

## 8.7 Emergency Rotation

`INCIDENT_RESPONSE.md` §6.4. The scheduled procedures maintain availability by keeping both keys valid during a window; emergency rotation abandons that.

| Key | Emergency Effect |
|-----|-----------------|
| `JWT_SECRET_KEY` | Every access token fails; clients refresh; brief disruption |
| `DATABASE_URL` | Restart with new credentials; short outage |
| `STORAGE_ENCRYPTION_KEY` | The old KEK must be retained until rewrapping completes — §8.8 |
| `WEBHOOK_SIGNING_KEY` | Subscribers must be notified; deliveries fail meanwhile |

## 8.8 The Storage Key Cannot Be Discarded Immediately

The one case where emergency rotation cannot simply drop the old key.

Discarding the old KEK before every wrapped data key is rewrapped makes those artifacts permanently unreadable — a data-loss event caused by a security response.

So an exposed storage KEK is handled by: generating a new KEK, rewrapping immediately with elevated priority, and only then destroying the old one. During the rewrap window the exposed key is still valid, which is an accepted and documented risk. The alternative is destroying customer reports.

## 8.9 Destruction

| Situation | Action |
|-----------|--------|
| Scheduled rotation complete | Remove from configuration; delete from the store |
| Emergency rotation | Same, after any required migration |
| Environment decommissioned | Destroy all keys |
| A key ever committed to source control | Treat as public; rotate; the commit is not a remedy |

`SECRETS_MANAGEMENT.md` §12.4: a pushed secret is public. Destruction applies to our copy; it does not un-publish theirs.

---

# 9. Certificates

## 9.1 Public Certificates

| Property | Value |
|----------|-------|
| Authority | Let's Encrypt |
| Validation | Domain, via ACME |
| Renewal | Automatic at 30 days remaining |
| Key type | ECDSA P-256, RSA 2048 fallback |
| Coverage | Apex, `app.`, `api.`, `docs.` |

`../10_DEPLOYMENT/HTTPS.md` covers renewal automation.

## 9.2 Expiry Monitoring Is Independent of Renewal

Monitored separately from the renewal job, alerting at 21, 14, 7, and 3 days.

The reason: a renewal job that fails silently is the most common cause of an expired production certificate. Monitoring the *certificate* rather than the *job* detects failure regardless of why it failed — including the case where the job reports success and the new certificate was never loaded by Nginx.

## 9.3 An Expired Certificate Is an Incident

`INCIDENT_RESPONSE.md` §4 classifies it as Severity 2. It makes the platform unreachable — HSTS preload means browsers will not offer to proceed — and it is precisely the finding InspectWP reports on customer sites.

`README.md` §2.1's requirement that the platform pass its own scanner covers this: an `SSL-` finding against InspectWP's own domains is a release blocker under `VERIFICATION.md` §4.

## 9.4 Internal Certificates

Not used in Phase 1, per §4.2. When multi-host deployment arrives, an internal CA with short-lived certificates and automated rotation is required — `../10_DEPLOYMENT/SCALING.md` records it as a prerequisite for that topology.

---

# 10. TLS Configuration

## 10.1 Protocols

| Version | Status |
|---------|--------|
| TLS 1.3 | Preferred |
| TLS 1.2 | Minimum |
| TLS 1.1 and below | Disabled |
| SSL 2 and 3 | Disabled |

## 10.2 Cipher Suites

TLS 1.3 — the specification's suites only:

```
TLS_AES_256_GCM_SHA384
TLS_CHACHA20_POLY1305_SHA256
TLS_AES_128_GCM_SHA256
```

TLS 1.2 — forward secrecy and AEAD required:

```
ECDHE-ECDSA-AES256-GCM-SHA384
ECDHE-RSA-AES256-GCM-SHA384
ECDHE-ECDSA-CHACHA20-POLY1305
ECDHE-RSA-CHACHA20-POLY1305
ECDHE-ECDSA-AES128-GCM-SHA256
ECDHE-RSA-AES128-GCM-SHA256
```

**Every suite provides forward secrecy** — ECDHE key exchange means a later compromise of the server's private key does not decrypt previously captured traffic. Static RSA key exchange is excluded for exactly that reason.

CBC-mode suites are excluded despite being widely supported: they have a history of padding-oracle vulnerabilities, and AEAD suites are universally available among clients that matter.

## 10.3 Additional Settings

| Setting | Value | Purpose |
|---------|-------|---------|
| Session tickets | Disabled | A ticket key compromise breaks forward secrecy |
| Session cache | Shared, 10 minutes | Performance without tickets |
| OCSP stapling | Enabled | Revocation checking without a client-side round trip |
| Compression | Disabled | CRIME |
| Renegotiation | Disabled | DoS and injection |
| `ssl_prefer_server_ciphers` | Off for 1.3, on for 1.2 | 1.3 clients choose correctly |

**Session tickets are disabled deliberately**, which costs a little performance. A ticket key encrypts session state, so an attacker who obtains it can decrypt any session that used a ticket — which undoes the forward secrecy that ECDHE provides. `../10_DEPLOYMENT/HTTPS.md` records the trade.

## 10.4 The Platform Must Score Well on Its Own Rules

`../02_SCANNER/SCANNER_CATALOG.md` §7's `SSL-` family checks protocol versions, cipher strength, forward secrecy, certificate validity, and HSTS.

Every setting above is chosen so InspectWP passes its own checks. `README.md` §2.1's standard applies most visibly here, because TLS configuration is the most externally observable part of the platform's own security posture.

---

# 11. Rules

| Rule | Threat |
|------|--------|
| Encrypt what must be recovered; hash what must be verified; access-control the rest | All |
| Evidence is not column-encrypted; redaction and role separation address it instead | T6 |
| All client traffic is TLS 1.2 minimum, 1.3 preferred | T3 |
| Every cipher suite provides forward secrecy | T3 |
| CBC suites, compression, and renegotiation are disabled | T3 |
| Session tickets are disabled to preserve forward secrecy | T3 |
| Database connections use `verify-full`, not `require` | T3 |
| Redis connections are TLS with certificate verification in production | T3 |
| Certificate validation is never disabled for platform outbound calls | T3 |
| Scanned-site TLS failures are findings, not errors | Product |
| Webhook endpoints must be `https` | T6 |
| Report artifacts are AES-256-GCM encrypted above the volume layer | T6 |
| Backups are encrypted, with the key held separately | T3, T6 |
| Passwords use Argon2id; tokens use SHA-256 | T3 |
| No key is derived from a passphrase | T3 |
| No key serves two purposes | T3 |
| No key is shared across environments | T9 |
| Artifact encryption uses an envelope scheme | T6 |
| Signing keys rotate quarterly; encryption keys annually | T3 |
| An exposed storage KEK is retained until rewrapping completes | Availability |
| A key committed to source control is treated as public | T9 |
| Certificate expiry is monitored independently of the renewal job | Availability |
| An expired certificate is a Severity 2 incident | Availability |

---

# 12. Verification

| Assertion | Type |
|-----------|------|
| TLS 1.1 and below are refused | Automated |
| A non-forward-secret cipher is refused | Automated |
| A CBC-mode suite is refused | Automated |
| Compression is not negotiated | Automated |
| Session tickets are not issued | Automated |
| OCSP stapling is present | Automated |
| HSTS is present with the documented directives | Automated |
| A database connection with an invalid certificate fails | Automated |
| A Redis connection with an invalid certificate fails in production config | Automated |
| An AI provider call to a host with an invalid certificate fails | Automated |
| An `http` webhook endpoint is rejected at registration | Automated |
| A stored artifact's bytes are not readable without the KEK | Automated |
| A modified artifact ciphertext fails to decrypt | Automated |
| The artifact checksum detects substitution | Automated |
| A wrapped data key differs per artifact | Automated |
| KEK rotation rewraps every data key without reading artifact bytes | Automated |
| Every artifact carries a KEK identifier | Automated |
| A backup cannot be restored without the backup key | Manual, quarterly |
| The backup key is not present on the backup host | Manual, quarterly |
| A backup restore succeeds in an isolated environment | Manual, quarterly |
| Password hashes are Argon2id with configured parameters | Automated |
| Token hashes are SHA-256 and unsalted | Automated |
| No two keys share a value across environments | Manual, fingerprint comparison |
| The certificate has more than 21 days remaining | Automated, continuous |
| InspectWP's own scanner reports no `SSL-` finding against its domains | Automated, release gate |

---

# 13. Summary

The framework governing everything here is that encryption, hashing, and plaintext answer three different questions, and most cryptographic mistakes come from applying one where another belongs. Encrypt what must be recovered and would be dangerous at rest; hash what only needs verifying; leave the rest plaintext and control access to it.

That framework explains the two decisions most likely to be challenged. Finding evidence is **not** column-encrypted, because it must be searched, filtered, aggregated, and rendered — the application would hold the key and use it on every read, which defends against a stolen disk that volume encryption already covers, a stolen backup that backup encryption already covers, and a SQL injection where the application decrypts for the attacker. The only genuine gain is against a human reading rows directly, and role separation addresses that better. Meanwhile report artifacts *do* get application-level encryption above the volume layer, because a report is the most complete disclosure object on the platform, is written once and read rarely, and the additional protection against a storage misconfiguration is nearly free.

The password-versus-token contrast is the same framework applied to hashing. Argon2id at 64 MiB exists to make iterating a small, human-chosen candidate space expensive. A 256-bit random refresh token has no candidate space, so SHA-256 unsalted is correct — and using Argon2id there would add 100 ms to every refresh in exchange for nothing. A change that looks more secure and is strictly worse.

Key management centres on the envelope scheme, and its value is specifically that it makes rotation *happen*. Rotating an artifact encryption key without it means downloading, decrypting, re-encrypting, and re-uploading every report — expensive enough that it would be deferred indefinitely. With a per-artifact data key wrapped by a key-encrypting key, rotation processes a few dozen bytes per artifact and never touches the artifact bytes at all. The corollary is stated plainly: an exposed storage KEK cannot be discarded immediately, because destroying it before rewrapping completes would make customer reports permanently unreadable — a data-loss event caused by a security response. The exposed key stays valid during the rewrap window, and that is an accepted, documented risk rather than an oversight.

Two TLS choices cost something and are made anyway. Session tickets are disabled, sacrificing some handshake performance, because a ticket key compromise decrypts any session that used a ticket and thereby undoes the forward secrecy ECDHE provides. And certificate expiry is monitored independently of the renewal job, because a renewal that reports success while Nginx never loads the new certificate is the most common way a production certificate expires — monitoring the certificate rather than the job detects failure regardless of cause.

Finally, this is the document where the platform's own standard is most externally visible. TLS configuration is what anyone can measure from outside, and every setting is chosen so InspectWP passes the `SSL-` rules it applies to customers. An `SSL-` finding against the platform's own domains blocks a release.

---

# 14. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `SECRETS_MANAGEMENT.md`
- `PASSWORD_POLICY.md`
- `JWT.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `SQL_INJECTION.md`
- `API_SECURITY.md`
- `HEADERS.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/reports.md`
- `../04_API/WEBHOOKS.md`
- `../07_REPORTS/STORAGE.md`
- `../10_DEPLOYMENT/ARCHITECTURE.md`
- `../10_DEPLOYMENT/HTTPS.md`
- `../10_DEPLOYMENT/BACKUPS.md`
- `../10_DEPLOYMENT/SCALING.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Encryption specification; discharges key management deferred from `../07_REPORTS/STORAGE.md` §3.6 |
