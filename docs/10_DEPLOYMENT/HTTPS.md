# InspectWP - HTTPS

**Project:** InspectWP  
**Document:** TLS and Certificate Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../08_SECURITY/ENCRYPTION.md` §10 specifies the TLS configuration. `../08_SECURITY/HEADERS.md` §4.1 specifies HSTS. This document is the deployment: how certificates are obtained, renewed, monitored, and what happens when any of that fails.

This is the document where the platform's own standard is most externally visible. `../08_SECURITY/ENCRYPTION.md` §10.4 states it: InspectWP's scanner flags weak protocols, weak ciphers, missing forward secrecy, and invalid certificates as `SSL-` findings, and `../08_SECURITY/VERIFICATION.md` §4 makes an open `SSL-` finding against InspectWP's own domains a release blocker.

Anyone can measure this from outside. That makes it the least forgiving configuration on the platform, and it is why §6's monitoring is independent of §5's renewal.

---

# 2. Scope

## In Scope

- Certificate acquisition and renewal
- The certificate inventory
- TLS protocol and cipher configuration
- HSTS and preloading
- Redirect strategy
- Certificate monitoring
- OCSP stapling
- Renewal failure handling
- Internal TLS and its deferral

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Cipher rationale | `../08_SECURITY/ENCRYPTION.md` §10 |
| Header rationale | `../08_SECURITY/HEADERS.md` §4 |
| Nginx structure | `NGINX.md` |
| Outbound TLS validation | `../08_SECURITY/ENCRYPTION.md` §4 |
| Key management | `../08_SECURITY/ENCRYPTION.md` §8 |

---

# 3. Certificates

## 3.1 Inventory

| Domain | Purpose | Type |
|--------|---------|------|
| `inspectwp.com` | Marketing, redirects to `app` | ECDSA P-256 |
| `app.inspectwp.com` | Application | ECDSA P-256 |
| `api.inspectwp.com` | API | ECDSA P-256 |
| `docs.inspectwp.com` | Documentation | ECDSA P-256 |

## 3.2 Let's Encrypt via ACME

| Property | Value |
|----------|-------|
| Authority | Let's Encrypt |
| Challenge | HTTP-01 |
| Client | Certbot |
| Validity | 90 days |
| Renewal trigger | 30 days remaining |
| Key type | ECDSA P-256, RSA 2048 fallback |

## 3.3 Separate Certificates, Not One Multi-Domain Certificate

Four certificates rather than one with four SANs.

| Consideration | Separate | Combined |
|--------------|----------|----------|
| A renewal failure on one domain | Affects one | Affects all four |
| Rate limit consumption | Four issuances | One |
| Certificate transparency disclosure | Per domain | All domains together |
| Operational independence | Yes | No |

The first row decides it. A combined certificate means a validation failure on `docs` takes down `api`, and `docs` is the domain most likely to have a transient problem.

## 3.4 ECDSA With an RSA Fallback

ECDSA P-256 keys are smaller and faster to verify. Every client that matters supports them.

RSA 2048 certificates are also issued and served to clients that do not advertise ECDSA support in their handshake. Nginx selects based on the client's signature algorithms — so modern clients get ECDSA and the small remainder get RSA, without a configuration branch.

## 3.5 HTTP-01 Rather Than DNS-01

HTTP-01 requires serving a file at a well-known path — `NGINX.md` §7.1 keeps that location on port 80.

| Consideration | HTTP-01 | DNS-01 |
|--------------|---------|--------|
| Requires port 80 open | Yes | No |
| Requires DNS API credentials | No | Yes |
| Supports wildcards | No | Yes |
| A secret to hold and rotate | No | Yes |

No wildcard certificate is needed, and DNS-01 would introduce a DNS provider credential into the secret inventory in `../08_SECURITY/SECRETS_MANAGEMENT.md` §4 for no benefit.

`SCALING.md` §11 notes DNS-01 becomes necessary if wildcard certificates are ever required — for per-customer subdomains, for instance.

---

# 4. TLS Configuration

```nginx
# snippets/tls.conf
ssl_certificate         /etc/letsencrypt/live/$domain/fullchain.pem;
ssl_certificate_key     /etc/letsencrypt/live/$domain/privkey.pem;
ssl_trusted_certificate /etc/letsencrypt/live/$domain/chain.pem;

ssl_protocols TLSv1.2 TLSv1.3;

ssl_ciphers ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
ssl_prefer_server_ciphers on;

ssl_ecdh_curve X25519:secp384r1:prime256v1;

# Session resumption WITHOUT tickets — §4.4
ssl_session_cache shared:SSL:20m;
ssl_session_timeout 10m;
ssl_session_tickets off;

# OCSP stapling
ssl_stapling on;
ssl_stapling_verify on;
resolver 127.0.0.11 valid=300s;
resolver_timeout 5s;

ssl_buffer_size 4k;
```

## 4.1 TLS 1.2 Minimum, 1.3 Preferred

`../08_SECURITY/ENCRYPTION.md` §10.1. TLS 1.1 and below are disabled, as are SSL 2 and 3.

TLS 1.2 remains enabled because a meaningful share of API clients and older corporate proxies do not support 1.3. Dropping it would break integrations for a security gain that the cipher restrictions in §4.2 already capture.

## 4.2 Every Cipher Provides Forward Secrecy

`../08_SECURITY/ENCRYPTION.md` §10.2. ECDHE key exchange throughout, so a later compromise of the server's private key does not decrypt previously captured traffic.

Static RSA key exchange is excluded for exactly that reason. CBC-mode suites are excluded despite wide support, because of their history of padding-oracle vulnerabilities and because AEAD suites are universally available among clients that matter.

TLS 1.3's suites are fixed by the specification and are not configurable — Nginx uses them automatically.

## 4.3 `ssl_prefer_server_ciphers on` Applies Only to 1.2

TLS 1.3 clients select correctly from a fixed suite list, so server preference is irrelevant there.

For 1.2 it matters: without it, a client could select AES-128 over AES-256 or a less preferred construction. `../08_SECURITY/ENCRYPTION.md` §10.3 records the setting.

## 4.4 Session Tickets Are Disabled Deliberately

The line most likely to be reverted by someone optimizing handshake performance.

A session ticket encrypts session state with a ticket key. An attacker who obtains that key can decrypt **any session that used a ticket** — which undoes the forward secrecy that ECDHE provides in §4.2.

`../08_SECURITY/ENCRYPTION.md` §10.3 records the trade. Session resumption still works via the shared session cache, which keeps state server-side and is not extractable from a single key.

The cost is that the cache is per-instance, so resumption does not survive an Nginx restart. That is a small, bounded cost against a control that protects every past session.

## 4.5 OCSP Stapling Removes a Client Round Trip

Without stapling, a client checking revocation contacts the CA directly — which is slow and discloses to the CA which sites a user visits.

`ssl_stapling_verify on` verifies the stapled response before serving it, which requires `ssl_trusted_certificate` to be present. Omitting the trusted certificate causes stapling to silently fail and log a warning rather than erroring.

## 4.6 The Resolver Is Docker's Internal DNS

`127.0.0.11` — Compose's embedded resolver.

Stapling needs to resolve the OCSP responder's hostname. Without a `resolver` directive, Nginx cannot, and stapling silently does not work. That is a common misconfiguration, and it is invisible without §6.4's verification.

## 4.7 `ssl_buffer_size 4k`

The default of 16 KiB delays the first byte until a full record is assembled.

Four kilobytes reduces time-to-first-byte, which matters for `../09_TESTING/PERFORMANCE_TESTING.md` §9.1's TTFB target and therefore for LCP.

---

# 5. Renewal

## 5.1 The Procedure

```
Daily, at a randomized time
      │
      ▼
certbot renew --webroot -w /var/www/acme
      │
      ├── nothing due ──► exit 0, no action
      │
      ▼ a certificate is within 30 days
Request a new certificate via HTTP-01
      │
      ├── fail ──► retry with backoff · alert after 3 consecutive failures
      │
      ▼ success
Write the new certificate to /etc/letsencrypt/live/
      │
      ▼
Deploy hook: nginx -t
      │
      ├── fail ──► ALERT · do not reload · the old certificate keeps serving
      │
      ▼
nginx -s reload
      │
      ▼
Verify the SERVED certificate matches the new one     §5.4
      │
      ├── mismatch ──► ALERT
      │
      ▼
audit: security.certificate_renewed
```

## 5.2 Renewal Runs Daily at a Randomized Time

Certbot only acts when a certificate is within thirty days of expiry, so a daily run is cheap.

Randomizing the time spreads load on Let's Encrypt's infrastructure, which their guidance requests. It also means a failure is not correlated with a specific hour, which makes an environmental cause easier to distinguish from a systematic one.

## 5.3 Thirty Days of Margin

A 90-day certificate renewed at 30 days remaining leaves sixty days of successful operation and thirty days to resolve a failure.

That margin is why §6's alerting starts at 21 days: by then, at least nine daily renewal attempts have already failed, and the condition is systematic rather than transient.

## 5.4 The Served Certificate Is Verified, Not the File

The step that catches the failure mode this whole section exists for.

`NGINX.md` §12.3: Nginx reads certificates at startup. A renewal that wrote a new certificate while Nginx never reloaded produces an **expired certificate served from a valid file on disk**.

```bash
# Verify what is actually served, not what is on disk
echo | openssl s_client -connect api.inspectwp.com:443 -servername api.inspectwp.com 2>/dev/null \
  | openssl x509 -noout -enddate
```

`../08_SECURITY/ENCRYPTION.md` §9.2 requires monitoring the certificate rather than the renewal job, and this is the deployment form of it.

## 5.5 A Failed Configuration Test Does Not Reload

If `nginx -t` fails after a certificate is written, the reload is skipped and the previous certificate continues to serve.

A reload with a broken configuration would take the platform down. Serving a certificate that is valid for another thirty days is strictly better than that, and the alert brings a human in with time to spare.

## 5.6 Renewal Failures Alert After Three Consecutive Days

Not on the first. A single failure is frequently a transient network or CA issue and self-resolves.

Three consecutive failures with thirty days of margin remaining means the condition is systematic and there is still ample time. `MONITORING.md` §10 holds the escalation.

## 5.7 Certificates Are Backed Up

`DOCKER_COMPOSE.md` §7.4. Not because they cannot be reissued — ACME reissues in seconds — but because **Let's Encrypt rate-limits issuance per registered domain**.

A rebuild that reissues four subdomains' certificates can approach that limit, turning a fast recovery into a delayed one. `BACKUPS.md` §4 includes the `certs` volume in the configuration backup for this reason.

## 5.8 The ACME Challenge Path Must Stay Reachable Over Cleartext

`NGINX.md` §7.1 keeps `/.well-known/acme-challenge/` on port 80, for every domain including `api`.

`api.inspectwp.com` returns `426` for all other cleartext requests — `../08_SECURITY/API_SECURITY.md` §4.2 — and this one location is the exception, because HTTP-01 validation reaches it over plain HTTP by specification.

Blocking it would make renewal impossible, and the failure would appear thirty days later as an expiring certificate with no obvious cause.

---

# 6. Monitoring

## 6.1 Independent of Renewal

The central principle. `../08_SECURITY/ENCRYPTION.md` §9.2: a renewal job that fails silently is the most common cause of an expired production certificate.

Monitoring the *certificate* rather than the *job* detects failure regardless of why it failed — including the case where the job reports success and the certificate was never loaded.

## 6.2 Alert Schedule

| Days Remaining | Severity |
|---------------:|----------|
| 21 | Warning |
| 14 | Warning, escalated |
| 7 | **High** |
| 3 | **Critical, page** |
| Expired | **Severity 2 incident** |

## 6.3 An Expired Certificate Is a Severity 2 Incident

`../08_SECURITY/INCIDENT_RESPONSE.md` §4.1 and `../08_SECURITY/ENCRYPTION.md` §9.3.

The reason it is not merely a degraded experience: HSTS preload means browsers **will not offer to proceed**. There is no click-through. The platform is unreachable, and the outage is caused by a security mechanism working exactly as designed.

It is also the finding InspectWP reports on customer sites, which makes it a credibility failure as well as an availability one.

## 6.4 Monitored Properties

| Property | Alert |
|----------|-------|
| Days until expiry, per domain | §6.2 |
| The served certificate matches the file on disk | Any mismatch |
| The certificate chain is complete | Incomplete |
| The negotiated protocol is 1.2 or 1.3 | Anything lower |
| The negotiated cipher provides forward secrecy | Any that does not |
| OCSP stapling is present and valid | Absent |
| HSTS header present with the required directives | Absent or altered |
| HSTS present on a proxy-generated `502` | Absent |
| Session tickets are not issued | Issued |
| No `SSL-` finding from the platform's own scanner | Any |

## 6.5 Stapling Absence Is Monitored Because It Fails Silently

§4.6's resolver dependency. If the resolver is unreachable or misconfigured, stapling stops working and Nginx logs a warning that nobody reads.

Clients then perform their own revocation check, which is slower and discloses browsing to the CA. Nothing breaks, so it goes unnoticed indefinitely.

## 6.6 Session Ticket Issuance Is Monitored

§4.4's deliberate disablement is the kind of setting that gets reverted during a performance investigation.

Monitoring for issued tickets means a reversion is detected rather than persisting silently — and the forward secrecy property it protects is not visible in any other measurement.

## 6.7 The Self-Scan Is the Final Check

`../08_SECURITY/VERIFICATION.md` §4 runs InspectWP's own scanner against staging before every release, and an `SSL-` finding blocks it.

That is stronger than the individual checks above because it applies the same rules and the same severity model the product applies to customers. `../09_TESTING/TEST_STRATEGY.md` §5.1's requirement that staging use a real certificate exists precisely so this gate is meaningful rather than noisy.

---

# 7. HSTS

## 7.1 The Header

```
Strict-Transport-Security: max-age=63072000; includeSubDomains; preload
```

`../08_SECURITY/HEADERS.md` §4.1. Set by Nginx **and** by the application — `NGINX.md` §8.2.

## 7.2 `includeSubDomains` Covers Subdomains That Do Not Exist Yet

The directive requiring the most thought.

It commits every present and future subdomain to HTTPS. A subdomain later needing to serve cleartext will not be able to.

Accepted deliberately: without it, an attacker who can induce a request to a non-existent subdomain over cleartext has a cookie-injection path. `../08_SECURITY/AUTHENTICATION.md` §6.2's `Domain`-less cookie scoping is a separate defence rather than a substitute.

## 7.3 Preloading Is Effectively Irreversible

`../08_SECURITY/HEADERS.md` §4.1 and `README.md` §2.5.

Removal from the preload list takes months to propagate through browser releases. So preloading is a commitment rather than a setting, and a domain that might need to serve cleartext should not be preloaded.

InspectWP's domains will never serve cleartext, which is what makes the commitment safe to make.

## 7.4 Preloading Closes the First-Request Window

HSTS alone protects only after a browser has seen the header once. The first request to a domain can be cleartext, and that request can be intercepted.

Preloading embeds the policy in the browser, so there is no first request over cleartext. That is the entire value, and it is why the irreversibility is worth accepting.

## 7.5 Two Years Rather Than One

`max-age=63072000`. Long enough that a user returning on a device they use infrequently is still protected.

A short `max-age` means the policy lapses for infrequent visitors, reintroducing the window §7.4 closes.

## 7.6 HSTS Must Be Present on Error Responses

`NGINX.md` §8.1's `always` requirement, asserted by `../09_TESTING/SECURITY_TESTING.md` §9.3 against a proxy-generated `502`.

A browser that only ever saw an outage would not learn the policy. Preloading makes this less critical and does not remove it — a browser without the preload list still needs the header, and the header must arrive even from an error.

---

# 8. Redirect Strategy

## 8.1 Per Domain

| Domain | Cleartext Behaviour |
|--------|---------------------|
| `inspectwp.com` | `301` to `https://app.inspectwp.com` |
| `app.inspectwp.com` | `301` to HTTPS |
| `docs.inspectwp.com` | `301` to HTTPS |
| `api.inspectwp.com` | **`426 Upgrade Required`** |

## 8.2 The API Domain Rejects Rather Than Redirects

`../08_SECURITY/API_SECURITY.md` §4.2 and `NGINX.md` §7.2.

A redirect is helpful for a browser typing a URL and harmful for an API client: by the time the redirect is issued, the client has already transmitted its `Authorization` header in cleartext. Redirecting makes the leak succeed and then papers over it.

Rejecting means a misconfigured client fails loudly at development time, which is when the mistake should be found.

## 8.3 `301` Rather Than `302`

A permanent redirect is cached by the browser, so a returning user goes directly to HTTPS without a cleartext request.

A `302` is re-requested every time, which means every visit begins with a cleartext request that could be intercepted.

## 8.4 The Redirect Preserves the Path and Query

`return 301 https://$host$request_uri`. A user following a link to a deep path lands there rather than on a home page.

Beyond usability, this matters for `../08_SECURITY/CSRF.md` §5.4's `SameSite=Strict` interaction: a user arriving from an external link already has one navigation without the refresh cookie, and adding a path loss on top would compound the friction.

---

# 9. Internal TLS

## 9.1 Not Used in Phase 1

`../08_SECURITY/ENCRYPTION.md` §4.2 and `ARCHITECTURE.md` §6.2.

| Consideration | Assessment |
|--------------|-----------|
| Traffic leaves the host | No — single host |
| An attacker on the bridge network | Requires container compromise already |
| Operational cost of internal mTLS | Certificate distribution and rotation |
| Value at single-host scale | Marginal |

## 9.2 Database and Redis Connections Are Still TLS

The exception, and an important one.

`../08_SECURITY/ENCRYPTION.md` §4.3 requires `sslmode=verify-full` for PostgreSQL and TLS with verification for Redis — even though those connections do not leave the host.

The reason is asymmetric consequence: an attacker who can manipulate Redis traffic can un-revoke a session, per `REDIS.md` §3.3. That is a higher-consequence interception than reading an internal HTTP request, and the cost of enabling it is a configuration line rather than a certificate infrastructure.

## 9.3 The Condition for Internal TLS Is Explicit

The moment traffic crosses a host boundary, internal TLS becomes mandatory.

`SCALING.md` §11 lists it as a **prerequisite** for multi-host deployment rather than a later improvement, because that is the moment §9.1's reasoning stops applying. Recording it as a prerequisite means it is designed rather than retrofitted.

## 9.4 An Internal CA Would Be Required

Not Let's Encrypt — internal service names are not publicly resolvable, so ACME cannot validate them.

A private CA with short-lived certificates and automated rotation. `../08_SECURITY/ENCRYPTION.md` §9.4 records the requirement, and the operational cost of that infrastructure is exactly why §9.1 defers it while single-host.

---

# 10. Failure Handling

## 10.1 Failure Modes

| Failure | Consequence | Response |
|---------|-------------|----------|
| Renewal fails once | None — 30 days margin | Retry next day |
| Renewal fails 3 days running | None yet | Alert, investigate |
| Renewal fails for 21 days | 9 days remaining | High severity |
| `nginx -t` fails after renewal | Old certificate keeps serving | Alert, do not reload |
| Renewal succeeds, reload does not | **Expired certificate served** | §5.4 detects it |
| Port 80 blocked | Renewal impossible | §5.8; detected by §6 |
| Rate limit reached | Reissuance delayed | §5.7's backup avoids it |
| Certificate expires | **Platform unreachable** | Severity 2 incident |
| Stapling fails | Slower handshakes; CA sees clients | §6.5 detects it |
| Session tickets re-enabled | Forward secrecy weakened | §6.6 detects it |

## 10.2 The Silent Failures Are the Ones Monitored Most Closely

Four entries above produce no error and no user-visible symptom: a reload that did not happen, stapling that stopped working, tickets that got re-enabled, and port 80 becoming blocked.

Each is detected by monitoring the *observable state* rather than the *process*. That is the pattern `../08_SECURITY/ENCRYPTION.md` §9.2 establishes and it generalizes: monitor what is served, not what was configured.

## 10.3 An Expired Certificate Cannot Be Worked Around by Users

HSTS preload removes the browser's click-through. There is no "proceed anyway".

So recovery is issuing a certificate, not communicating a workaround. `../08_SECURITY/INCIDENT_RESPONSE.md` §6.2's status page update is the only available mitigation while the certificate is reissued — and the status page is on a separate domain for exactly this reason.

## 10.4 Emergency Issuance

```
Certificate expired or expiring within hours
      │
      ▼
Attempt normal renewal
      │
      ├── succeeds ──► reload · verify served · done
      │
      ▼ fails
Check port 80 reachability and the ACME challenge path
      │
      ▼
Check Let's Encrypt rate limit status
      │
      ├── rate-limited ──► restore certificates from backup   §5.7
      │
      ▼
Issue from the staging ACME endpoint to validate the flow
      │
      ▼
Retry production issuance
      │
      ▼  (if still failing)
Deploy a temporary certificate from an alternative CA
```

## 10.5 Restoring From Backup Is the Rate-Limit Remedy

The reason §5.7 backs up certificates at all.

If issuance is rate-limited, no amount of retrying helps within the limit window. A backed-up certificate with remaining validity restores service immediately, and renewal resumes when the window clears.

Without the backup, a rate limit during a recovery turns a minutes-long outage into an hours-long one.

---

# 11. Rules

| Rule |
|------|
| Separate certificates per domain, never one combined certificate |
| ECDSA P-256 primary, RSA 2048 fallback |
| HTTP-01 challenge; no DNS provider credential in the secret inventory |
| The ACME challenge path stays reachable over cleartext on every domain |
| TLS 1.2 minimum, 1.3 preferred; nothing lower |
| Every cipher provides forward secrecy |
| CBC-mode suites are excluded |
| **Session tickets are disabled** |
| Session resumption uses the server-side cache |
| OCSP stapling is enabled with verification and a configured resolver |
| Renewal runs daily at a randomized time, at 30 days remaining |
| A failed configuration test skips the reload and alerts |
| **The served certificate is verified, not the file on disk** |
| Renewal failures alert after three consecutive days |
| Certificates are backed up, because issuance is rate-limited |
| Monitoring is independent of the renewal job |
| Alerting begins at 21 days and pages at 3 |
| An expired certificate is a Severity 2 incident |
| Stapling absence and ticket issuance are both monitored |
| HSTS with `includeSubDomains` and `preload`, two-year `max-age` |
| HSTS is set by Nginx and by the application, on every response including errors |
| The API domain returns `426` for cleartext, never a redirect |
| Other domains use `301`, preserving path and query |
| Database and Redis connections use TLS with verification even internally |
| Internal TLS between application containers is a multi-host prerequisite |
| The platform's own scanner reports no `SSL-` finding before a release |

---

# 12. Summary

TLS is the most externally observable part of InspectWP's security posture, and the platform applies the same `SSL-` rules to itself that it applies to customers — an open finding against its own domains blocks a release. That makes this the least forgiving configuration on the platform.

The single most consequential operational detail is that monitoring verifies the **served** certificate rather than the file on disk. Nginx reads certificates at startup, so a renewal that wrote a valid certificate while Nginx never reloaded produces an expired certificate served from a perfectly good file — a failure with no error anywhere in the renewal log. That is the general pattern for everything in this document: monitor what is served, not what was configured. Four failure modes here produce no symptom at all — a reload that did not happen, stapling that stopped working, session tickets that got re-enabled, and port 80 becoming blocked — and each is caught only by observing external state.

Two configuration choices cost something and are made anyway. **Session tickets are disabled**, sacrificing some handshake performance, because a ticket key compromise decrypts every session that used a ticket and thereby undoes the forward secrecy that ECDHE provides across all six cipher suites. That setting is the one most likely to be reverted by someone optimizing handshakes, which is why ticket issuance is monitored — the property it protects is invisible in any other measurement. And **certificates are backed up** despite ACME reissuing in seconds, because Let's Encrypt rate-limits issuance per registered domain, and a rate limit hit during a recovery turns a minutes-long outage into an hours-long one.

Two decisions accept irreversibility for a real gain. HSTS `preload` cannot be practically undone, and it is worth it because it closes the first-request window that HSTS alone leaves open — without preloading, the very first request to a domain can be cleartext and can be intercepted. And `includeSubDomains` commits every future subdomain to HTTPS, which is accepted because the alternative leaves a cookie-injection path via a non-existent subdomain.

The API domain's `426` instead of a redirect deserves restating because it looks like a defect. A redirect arrives *after* the client has transmitted its `Authorization` header in the clear — the redirect makes the leak succeed and then hides it. Rejecting makes a misconfigured client fail at development time.

Finally, the expired-certificate case has no user-side workaround. HSTS preload removes the browser's click-through entirely, so the outage is total and the recovery is issuance rather than communication — which is why the status page lives on a separate domain.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DOCKER_COMPOSE.md`
- `NGINX.md`
- `BACKUPS.md`
- `MONITORING.md`
- `SCALING.md`
- `PRODUCTION_CHECKLIST.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/CSRF.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial HTTPS specification |
