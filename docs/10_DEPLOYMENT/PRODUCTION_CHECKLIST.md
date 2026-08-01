# InspectWP - Production Readiness Checklist

**Project:** InspectWP  
**Document:** Production Readiness Checklist  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This is the last document in the reading order because it references every document before it.

Its function is narrow and specific: many controls specified across `docs/` depend on an infrastructure property that **produces no error when it is absent**. A missing firewall rule, a `TRUSTED_PROXIES` set that does not match Nginx, a Redis eviction policy that reaches the token denylist, a certificate renewed but never reloaded — each leaves a fully working platform with a control silently removed.

`../08_SECURITY/VERIFICATION.md` §12.8 makes the argument that stating a limit is itself a control. This checklist is the operational form: enumerating the properties whose absence is invisible, so the absence cannot be quiet.

## 1.1 How to Use It

| Column | Meaning |
|--------|---------|
| **Item** | The property to verify |
| **How** | The verification method |
| **Ref** | Where it is specified |
| **Cadence** | When it is checked |

| Cadence | Meaning |
|---------|---------|
| **Once** | Before first production launch |
| **Deploy** | Every production deployment |
| **Q** | Quarterly |
| **A** | Annually |
| **Cont** | Continuously monitored |

## 1.2 Blocking Items Are Marked

Items marked **BLOCKING** prevent a production launch or a deployment. Everything else is tracked and remediated on a schedule.

## 1.3 The Items That Cannot Be Automated Are Marked

`../09_TESTING/TEST_STRATEGY.md` §12 lists thirteen procedures nobody automates. Items marked **MANUAL** have a named owner and a cadence, because a manual procedure without both is an intention.

---

# 2. Infrastructure

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 2.1 | Ubuntu LTS, patched within 30 days | `unattended-upgrade --dry-run` | `README.md` §4 | Cont |
| 2.2 | Docker Engine 27+, patched | `docker version` | `README.md` §4 | Cont |
| 2.3 | Four networks exist with correct drivers | `docker network inspect` | `ARCHITECTURE.md` §4.1 | Deploy |
| 2.4 | `data` network is `internal: true` | `docker network inspect` | `ARCHITECTURE.md` §4.5 | **BLOCKING** Deploy |
| 2.5 | `worker-report` network is `internal: true` | `docker network inspect` | `ARCHITECTURE.md` §4.3 | **BLOCKING** Deploy |
| 2.6 | Bridges are explicitly named | `docker network inspect` | `DOCKER_COMPOSE.md` §4.5 | **BLOCKING** Deploy |
| 2.7 | Service network attachments match the matrix | `docker inspect` per service | `DOCKER_COMPOSE.md` §4.6 | **BLOCKING** Deploy |
| 2.8 | Only Nginx publishes ports | `docker compose ps` | `DOCKER_COMPOSE.md` §6.2 | **BLOCKING** Deploy |
| 2.9 | No port `5432` or `6379` bound on the host | `ss -tlnp` | `DATABASE.md` §3.2 | **BLOCKING** Deploy |
| 2.10 | Host firewall permits only 22, 80, 443 inbound | `iptables -L` | `ARCHITECTURE.md` §7 | **BLOCKING** Once |
| 2.11 | SSH is key-only, root login disabled | `sshd_config` | — | **BLOCKING** Once |
| 2.12 | Volume encryption is enabled | Provider console | `../08_SECURITY/ENCRYPTION.md` §5.1 | **BLOCKING** Once |
| 2.13 | NTP is synchronized | `timedatectl` | `../08_SECURITY/JWT.md` §5.5 | Cont |
| 2.14 | `TZ=UTC` on the host and in every container | `date`; container env | `../09_TESTING/TEST_DATA.md` §11.1 | Deploy |
| 2.15 | Resource reservations sum below host capacity | Compose config review | `DOCKER_COMPOSE.md` §9.2 | Deploy |

## 2.1 Item 2.13 Is Load-Bearing for Authentication

`../08_SECURITY/JWT.md` §5.5 permits only thirty seconds of clock leeway on `exp` and `iat`.

A host with drifting time either rejects valid tokens or accepts expired ones. Thirty seconds is tight specifically because NTP is required — without it the tolerance would have to be large enough to silently extend every token's lifetime.

---

# 3. Egress Restrictions

Separated from Infrastructure because these are the items whose absence is most consequential and least visible.

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 3.1 | Worker egress DROPs RFC 1918 destinations | Connection attempt from a worker | `ARCHITECTURE.md` §7.2 | **BLOCKING** Deploy |
| 3.2 | Worker egress DROPs loopback | Same | `ARCHITECTURE.md` §7.2 | **BLOCKING** Deploy |
| 3.3 | Worker egress DROPs link-local, including `169.254.169.254` | Same | `ARCHITECTURE.md` §7.2 | **BLOCKING** Deploy |
| 3.4 | Worker egress DROPs CGNAT `100.64.0.0/10` | Same | `ARCHITECTURE.md` §7.2 | **BLOCKING** Deploy |
| 3.5 | Worker egress permits only TCP 80 and 443 | Port attempt from a worker | `ARCHITECTURE.md` §7.3 | **BLOCKING** Deploy |
| 3.6 | A worker cannot reach `postgres` via the egress path | `../09_TESTING/INTEGRATION_TESTING.md` §8.6 | `ARCHITECTURE.md` §4.3 | **BLOCKING** Deploy |
| 3.7 | `worker-report` has no egress except object storage | Connection attempts | `ARCHITECTURE.md` §7.4 | **BLOCKING** Deploy |
| 3.8 | The `app` network has no general internet egress | Connection attempt from `api` | `ARCHITECTURE.md` §4.4 | **BLOCKING** Deploy |
| 3.9 | Firewall rules reference the named bridge, not a generated name | `iptables -L -v` | `DOCKER_COMPOSE.md` §4.5 | **BLOCKING** Deploy |
| 3.10 | Rules survive a `docker compose down && up` | Recreate, then re-verify | `DOCKER_COMPOSE.md` §4.5 | Q **MANUAL** |

## 3.1 Why This Section Is Its Own

`../08_SECURITY/INPUT_VALIDATION.md` §6.6 states that the DNS rebinding window cannot be closed in application code, and that **network segmentation is the control that contains it**.

`BACKUPS.md` §10.3 and `CI_CD.md` §8.3 both note the failure mode: a rebuilt host or a rule removed during troubleshooting produces a fully working platform with no SSRF containment. Nothing errors.

Item 3.6 is the one that matters most, because it tests the property rather than the configuration — a worker reaching `postgres` through the `data` network is correct, and reaching an arbitrary internal address through the scan egress path is not.

## 3.2 Item 3.9 Explains Item 3.10

A default Compose bridge is named from the network ID and changes when the network is recreated. A firewall rule referencing a generated name silently stops applying after a `down && up`.

`DOCKER_COMPOSE.md` §4.1's named bridges prevent it, and 3.10 verifies the prevention rather than trusting it.

---

# 4. Containers

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 4.1 | Every image is pinned by digest | Compose config | `DOCKER.md` §3.4 | **BLOCKING** Deploy |
| 4.2 | No `latest` tag anywhere | Image scan | `DOCKER.md` §9.4 | **BLOCKING** Deploy |
| 4.3 | `IMAGE_TAG` is a commit SHA | Compose config | `CI_CD.md` §4.3 | **BLOCKING** Deploy |
| 4.4 | Every container runs as UID 10001 | `docker inspect` | `DOCKER.md` §7.1 | **BLOCKING** Deploy |
| 4.5 | `no-new-privileges` on every service | `docker inspect` | `DOCKER_COMPOSE.md` §5.2 | **BLOCKING** Deploy |
| 4.6 | All capabilities dropped except where documented | `docker inspect` | `DOCKER_COMPOSE.md` §5.1 | **BLOCKING** Deploy |
| 4.7 | Read-only root except PostgreSQL, Redis, `worker-report` | `docker inspect` | `DOCKER_COMPOSE.md` §5.3 | Deploy |
| 4.8 | `tmpfs` mounts carry `noexec` and `nosuid` | `docker inspect` | `DOCKER_COMPOSE.md` §5.1 | Deploy |
| 4.9 | `worker-report` seccomp profile is loaded | `docker inspect` | `DOCKER_COMPOSE.md` §5.5 | **BLOCKING** Deploy |
| 4.10 | Chromium is not run with `--no-sandbox` | Process inspection | `DOCKER.md` §6.4 | **BLOCKING** Deploy |
| 4.11 | No secret in any image layer | Image scan | `DOCKER.md` §8.1 | **BLOCKING** Deploy |
| 4.12 | `.dockerignore` excludes `.env` and `.git` | File review | `DOCKER.md` §8.3 | Once |
| 4.13 | No Critical/High image vulnerability without exception | Image scan | `../09_TESTING/SECURITY_TESTING.md` §9 | **BLOCKING** Deploy |
| 4.14 | Every service declares a health check | Compose config | `DOCKER.md` §10.1 | Deploy |
| 4.15 | `stop_grace_period` exceeds each internal timeout | Compose config | `DOCKER_COMPOSE.md` §6.6 | Deploy |
| 4.16 | Exec form on every `ENTRYPOINT` and `CMD` | Dockerfile review | `DOCKER.md` §7.5 | Once |

## 4.1 Item 4.9 Fails Silently

`DOCKER_COMPOSE.md` §5.5: a missing seccomp profile file causes Docker to fall back to the default rather than to fail.

Chromium's sandbox then may not function, and item 4.10's verification would pass while the sandbox is degraded. Both are checked.

---

# 5. Configuration and Secrets

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 5.1 | Every required variable is set | Startup succeeds | `ENVIRONMENT_VARIABLES.md` §6 | **BLOCKING** Deploy |
| 5.2 | No placeholder value remains | Startup validation | `ENVIRONMENT_VARIABLES.md` §8.3 | **BLOCKING** Deploy |
| 5.3 | Every secret meets its minimum length | Startup validation | `ENVIRONMENT_VARIABLES.md` §8.1 | **BLOCKING** Deploy |
| 5.4 | `SECRET_KEY` differs from `JWT_SECRET_KEY` | Startup validation | `ENVIRONMENT_VARIABLES.md` §6.2 | **BLOCKING** Deploy |
| 5.5 | Argon2 parameters at or above the floor | Startup validation | `../08_SECURITY/PASSWORD_POLICY.md` §4.5 | **BLOCKING** Deploy |
| 5.6 | `DEBUG=false` with `ENVIRONMENT=production` | Startup validation | `../08_SECURITY/SECRETS_MANAGEMENT.md` §8.2 | **BLOCKING** Deploy |
| 5.7 | `TRUSTED_PROXIES` is non-empty | Startup validation | `../08_SECURITY/API_SECURITY.md` §12.4 | **BLOCKING** Deploy |
| 5.8 | CORS origins contain no wildcard | Startup validation | `../08_SECURITY/API_SECURITY.md` §5.2 | **BLOCKING** Deploy |
| 5.9 | `DATABASE_URL` uses `sslmode=verify-full` | Startup validation | `../08_SECURITY/ENCRYPTION.md` §4.3 | **BLOCKING** Deploy |
| 5.10 | `REDIS_URL` uses `rediss://` | Config review | `REDIS.md` §3.1 | **BLOCKING** Deploy |
| 5.11 | AI fallback tier does not exceed `AI_PRIVACY_TIER` | Startup validation | `ENVIRONMENT_VARIABLES.md` §6.12 | **BLOCKING** Deploy |
| 5.12 | `JWT_ACTIVE_KID` exists in the key map | Startup validation | `ENVIRONMENT_VARIABLES.md` §8.1 | **BLOCKING** Deploy |
| 5.13 | **Staging and production secret fingerprints differ** | Startup log comparison | `../08_SECURITY/SECRETS_MANAGEMENT.md` §11.4 | **BLOCKING** Deploy **MANUAL** |
| 5.14 | Environment file is `0600`, root-owned | `stat` | `../08_SECURITY/SECRETS_MANAGEMENT.md` §10.1 | Deploy |
| 5.15 | Secret scan clean, tree and full history | CI | `../08_SECURITY/SECRETS_MANAGEMENT.md` §6.3 | **BLOCKING** Deploy |
| 5.16 | Every secret is declared `SecretStr` | Code introspection | `ENVIRONMENT_VARIABLES.md` §3.4 | Deploy |
| 5.17 | Per-domain limits have no environment variable | Config search | `ENVIRONMENT_VARIABLES.md` §6.7 | **BLOCKING** Once |
| 5.18 | Signing key rotation performed | Procedure | `../08_SECURITY/JWT.md` §8 | Q **MANUAL** |
| 5.19 | Database and Redis credential rotation performed | Procedure | `../08_SECURITY/SECRETS_MANAGEMENT.md` §12.3 | Q **MANUAL** |
| 5.20 | Storage encryption key rotation performed | Envelope rewrap | `../08_SECURITY/ENCRYPTION.md` §8.5 | A **MANUAL** |
| 5.21 | Production access review | Roster comparison | `../08_SECURITY/VERIFICATION.md` §11.3 | Q **MANUAL** |

## 5.1 Item 5.13 Catches an Environment Mix-Up

`../08_SECURITY/SECRETS_MANAGEMENT.md` §13.4: each service logs a truncated hash of its critical secrets at startup.

Identical fingerprints between staging and production mean environment separation has failed, and a staging token would authenticate against production. `CI_CD.md` §7.3 runs the comparison before deploying rather than after, because the alternative is discovering it when a staging token works.

## 5.2 Item 5.17 Verifies an Absence

`ENVIRONMENT_VARIABLES.md` §6.7 and `../08_SECURITY/RATE_LIMITING.md` §7.2: the per-domain scan limits are constants in code with no variable, because a variable would eventually be raised for a large customer.

Checked once at launch and whenever the configuration surface changes. `../09_TESTING/LOAD_TESTING.md` §7.4 asserts under load that no plan raises them.

## 5.3 Items 5.18 to 5.20 Are Practised, Not Only Scheduled

`../08_SECURITY/SECRETS_MANAGEMENT.md` §12.2 and `../08_SECURITY/JWT.md` §8.5: a 256-bit key does not weaken in three months.

Quarterly rotation exists to exercise the procedure while nothing is wrong. An emergency rotation performed for the first time during an incident is untested.

---

# 6. Database

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 6.1 | PostgreSQL 16, patched within 30 days | `SELECT version()` | `DATABASE.md` §10.6 | Cont |
| 6.2 | `--data-checksums` enabled | `SHOW data_checksums` | `DOCKER_COMPOSE.md` §6.15 | **BLOCKING** Once |
| 6.3 | Four roles exist with correct privileges | Role inspection | `DATABASE.md` §4.1 | **BLOCKING** Deploy |
| 6.4 | Application role has no DDL | `pg_has_role`, attempt | `DATABASE.md` §4.5 | **BLOCKING** Deploy |
| 6.5 | Application role is not a superuser | `pg_roles` | `DATABASE.md` §4.5 | **BLOCKING** Deploy |
| 6.6 | **`UPDATE`/`DELETE` on `audit_events` revoked** | Attempt as app role | `DATABASE.md` §4.3 | **BLOCKING** Deploy |
| 6.7 | Default privileges cover future tables | `pg_default_acl` | `DATABASE.md` §4.4 | Deploy |
| 6.8 | New audit tables have explicit revocations | Migration review | `DATABASE.md` §4.4 | Deploy |
| 6.9 | Read-only role excludes users, sessions, evidence | Attempt | `DATABASE.md` §4.6 | Deploy |
| 6.10 | Migrations applied to head | `alembic current` | `DATABASE.md` §5 | **BLOCKING** Deploy |
| 6.11 | Model and migration parity | `compare_metadata` | `../09_TESTING/INTEGRATION_TESTING.md` §5.5 | **BLOCKING** Deploy |
| 6.12 | No invalid indexes | `pg_index` query | `DATABASE.md` §9.4 | **BLOCKING** Deploy |
| 6.13 | Total pool connections below `max_connections` | Arithmetic + `pg_stat_activity` | `DATABASE.md` §6.2 | Deploy |
| 6.14 | `random_page_cost` set for SSD | `SHOW random_page_cost` | `DATABASE.md` §8.3 | **BLOCKING** Once |
| 6.15 | `pg_stat_statements` enabled | `SHOW shared_preload_libraries` | `DATABASE.md` §8.6 | Once |
| 6.16 | `log_parameter_max_length = 0` | `SHOW` | `LOGGING.md` §7.7 | **BLOCKING** Deploy |
| 6.17 | `statement_timeout` on the application role only | Role settings | `DATABASE.md` §9.6 | Deploy |
| 6.18 | Autovacuum tuned for append-heavy tables | `SHOW` | `DATABASE.md` §9.1 | Once |
| 6.19 | Transaction ID age below 1e9 | `age(datfrozenxid)` | `DATABASE.md` §9.3 | Cont |
| 6.20 | Index bloat reviewed | `pgstattuple` | `DATABASE.md` §9.5 | Q **MANUAL** |
| 6.21 | Argon2 parameter review against hardware | Benchmark | `../08_SECURITY/PASSWORD_POLICY.md` §5.4 | A **MANUAL** |

## 6.1 Item 6.6 Is the Highest-Value Single Grant Decision

`../08_SECURITY/SQL_INJECTION.md` §10.2 and `../08_SECURITY/AUDIT_LOGGING.md` §8.2.

An application with no `UPDATE` or `DELETE` on `audit_events` cannot modify an audit record through any bug, any injection, or any refactor — the capability does not exist in the credential it holds. That is stronger than the hash chaining, which detects rather than prevents.

Item 6.8 is its continuation: default privileges grant `UPDATE` and `DELETE`, so a future audit table inherits them and needs an explicit revocation in its migration.

## 6.2 Item 6.14 Is the Most Likely Cause of a Production-Only Slowdown

`DATABASE.md` §8.3. The default `random_page_cost` of 4.0 assumes spinning disks and makes the planner over-estimate index scan cost.

`../09_TESTING/INTEGRATION_TESTING.md` §5.4's index assertions would pass on a small test dataset and fail in production where the table is large enough for the planner to reconsider.

## 6.3 Item 6.16 Prevents Evidence in Slow Query Logs

`LOGGING.md` §7.7. A slow query over `finding_instances` would otherwise log bound parameters containing evidence content or a search term.

The statement text alone is sufficient for diagnosis, since parameterization means the statement is fixed and only values vary.

---

# 7. Redis

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 7.1 | Redis 7, patched | `INFO server` | `REDIS.md` §3.1 | Cont |
| 7.2 | Configuration is a mounted file | Compose config | `REDIS.md` §3.2 | Deploy |
| 7.3 | `requirepass` set | Attempt without auth | `REDIS.md` §3.4 | **BLOCKING** Deploy |
| 7.4 | TLS with certificate verification | Connection test | `REDIS.md` §3.1 | **BLOCKING** Deploy |
| 7.5 | `FLUSHALL`, `FLUSHDB`, `CONFIG` renamed away | Attempt | `REDIS.md` §3.5 | **BLOCKING** Deploy |
| 7.6 | Two logical databases in use | `INFO keyspace` | `REDIS.md` §4.1 | Deploy |
| 7.7 | `maxmemory-policy` is `volatile-lru` | `CONFIG GET` equivalent | `REDIS.md` §6.1 | **BLOCKING** Deploy |
| 7.8 | **`maxmemory` below the container limit** | Config comparison | `REDIS.md` §7.2 | **BLOCKING** Deploy |
| 7.9 | AOF enabled, `appendfsync everysec` | `INFO persistence` | `REDIS.md` §5.1 | **BLOCKING** Deploy |
| 7.10 | Per-domain counters have no TTL | Key inspection | `REDIS.md` §4.5 | Deploy |
| 7.11 | Denylist entries carry a TTL | Key inspection | `../08_SECURITY/JWT.md` §9.5 | Deploy |
| 7.12 | Memory below 70% of `maxmemory` | `INFO memory` | `MONITORING.md` §6.4 | Cont |
| 7.13 | `evicted_keys` is zero | `INFO stats` | `MONITORING.md` §6.4 | Cont |
| 7.14 | Memory pressure does not evict denylist entries | `../09_TESTING/LOAD_TESTING.md` §9.4 | `REDIS.md` §6.4 | Q **MANUAL** |

## 7.1 Item 7.8 Determines What Happens Under Memory Pressure

`DOCKER_COMPOSE.md` §6.17 and `REDIS.md` §7.2.

If `maxmemory` exceeded the container limit, the kernel would OOM-kill the container rather than Redis applying its policy — which takes down the token denylist entirely rather than rejecting a cache write.

`ARCHITECTURE.md` §9.4: that is an authentication outage rather than a cache degradation.

## 7.2 Items 7.12 and 7.13 Are Deliberately Early

`REDIS.md` §6.4. Seventy percent rather than the conventional ninety, and **any** eviction rather than a rate.

Denylist entries carry a TTL by design — which keeps the denylist proportional to recently-revoked sessions — making them eviction-eligible under `volatile-lru`. The mitigation is reserved headroom, so a single evicted cache key means the mitigation has stopped holding.

---

# 8. Workers and Queues

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 8.1 | **`worker-beat` replica count is exactly 1** | `docker compose ps` | `CELERY.md` §7.3 | **BLOCKING** Deploy |
| 8.2 | Scan and report workers use separate pools | Compose config | `CELERY.md` §3.2 | **BLOCKING** Deploy |
| 8.3 | `prefetch_multiplier` is 1 | Worker config | `CELERY.md` §6.2 | Deploy |
| 8.4 | `acks_late` and `reject_on_worker_lost` set | Worker config | `CELERY.md` §6.3 | **BLOCKING** Deploy |
| 8.5 | Task signatures accept identifiers only | Introspection | `CELERY.md` §6.6 | Deploy |
| 8.6 | Scan worker concurrency matches the measured figure | Worker config | `CELERY.md` §5.2 | Deploy |
| 8.7 | `max-tasks-per-child` set on both worker types | Worker config | `CELERY.md` §5.6 | Deploy |
| 8.8 | Task routing is explicit for every task | Introspection | `CELERY.md` §4.2 | Deploy |
| 8.9 | Beat schedule state is persisted | Config | `CELERY.md` §7.4 | Deploy |
| 8.10 | Scheduled scans pass through the full scheduling path | Code path review | `CELERY.md` §7.5 | **BLOCKING** Once |
| 8.11 | Soft time limit precedes the hard limit | Worker config | `CELERY.md` §10.6 | Deploy |
| 8.12 | Beat heartbeat present | Monitoring | `MONITORING.md` §7.3 | Cont |
| 8.13 | Prefetched-but-unstarted count is zero | Monitoring | `MONITORING.md` §7.5 | Cont |

## 8.1 Item 8.1 Is Stated in Five Documents

`ARCHITECTURE.md` §3.2, `DOCKER_COMPOSE.md` §6.11, `CELERY.md` §7.3, `SCALING.md` §6.4, and here.

Two beat schedulers dispatch every scheduled scan twice, doubling outbound requests to customer websites. The per-domain ceiling absorbs the excess, so the platform does not obviously break — it does twice the work and queues the remainder.

A failure that does not announce itself is why the constraint is repeated.

## 8.2 Item 8.10 Prevents a Bypass

`CELERY.md` §7.5. A scheduled scan that enqueued directly rather than through the scheduling service would bypass quota, per-user concurrency, and — critically — the per-domain ceiling.

Monitoring would be the mechanism by which the ethical commitment breaks.

---

# 9. Web Layer

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 9.1 | `server_tokens off` and `Server` cleared | Response headers | `NGINX.md` §4.1 | **BLOCKING** Deploy |
| 9.2 | Body, header, and buffer bounds set | Config | `NGINX.md` §4.2 | Deploy |
| 9.3 | Access log truncates the client IP | Log inspection | `NGINX.md` §4.5 | **BLOCKING** Deploy |
| 9.4 | Access log reduces the user agent | Log inspection | `NGINX.md` §4.6 | Deploy |
| 9.5 | Nginx **appends** to `X-Forwarded-For` | Config | `NGINX.md` §6.2 | **BLOCKING** Deploy |
| 9.6 | **A spoofed `X-Forwarded-For` does not change the bucket** | Synthetic request | `../08_SECURITY/API_SECURITY.md` §12.4 | **BLOCKING** Deploy |
| 9.7 | `TRACE` and `TRACK` rejected | Request attempt | `NGINX.md` §7.10 | **BLOCKING** Deploy |
| 9.8 | The API domain returns `426` for cleartext | Request attempt | `NGINX.md` §7.2 | **BLOCKING** Deploy |
| 9.9 | Every `add_header` uses `always` | Config review | `NGINX.md` §8.1 | **BLOCKING** Deploy |
| 9.10 | HSTS present on a proxy-generated `502` | Stop the app, request | `NGINX.md` §8.1 | **BLOCKING** Deploy |
| 9.11 | Static asset locations re-include security headers | Response headers | `NGINX.md` §8.4 | **BLOCKING** Deploy |
| 9.12 | `proxy_cache off` on the API block | Config | `NGINX.md` §7.9 | **BLOCKING** Deploy |
| 9.13 | Report downloads stream without buffering | Config | `NGINX.md` §7.8 | Deploy |
| 9.14 | Error pages are static and carry headers | Response inspection | `NGINX.md` §11.2 | Deploy |
| 9.15 | `nginx -t` passes | Command | `NGINX.md` §12.2 | **BLOCKING** Deploy |

## 9.1 Item 9.6 Is the Silent Failure of This Section

`../08_SECURITY/API_SECURITY.md` §12.4: a misconfigured trusted set produces no error and no symptom. Either every user shares one bucket keyed by Nginx's address — immediate false positives — or attacker-supplied values are trusted.

`MONITORING.md` §11.5 verifies it continuously with a synthetic request carrying a fabricated header.

## 9.2 Item 9.11 Is the Most Common Nginx Security Misconfiguration

`NGINX.md` §8.4: `add_header` in a `location` block **replaces** rather than merges inherited headers.

A static asset location that adds `Cache-Control` without re-including the security header set silently drops `nosniff` on every asset — which `../08_SECURITY/API_SECURITY.md` §7.4 identifies as a stored-XSS vector wherever a response contains scanned-site content.

## 9.3 Item 9.10 Covers the Outage Case

`../08_SECURITY/HEADERS.md` §9.1. When the application returns `502`, Nginx generates the response and application headers are absent.

A browser that learns the HSTS policy only from successful responses has a gap during an outage.

---

# 10. TLS and Certificates

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 10.1 | TLS 1.2 minimum, 1.3 preferred | `openssl s_client` | `HTTPS.md` §4.1 | **BLOCKING** Deploy |
| 10.2 | TLS 1.1 and below refused | Handshake attempt | `HTTPS.md` §4.1 | **BLOCKING** Deploy |
| 10.3 | Every cipher provides forward secrecy | Cipher enumeration | `HTTPS.md` §4.2 | **BLOCKING** Deploy |
| 10.4 | CBC-mode suites refused | Handshake attempt | `HTTPS.md` §4.2 | **BLOCKING** Deploy |
| 10.5 | **Session tickets not issued** | Handshake inspection | `HTTPS.md` §4.4 | **BLOCKING** Deploy |
| 10.6 | Compression not negotiated | Handshake inspection | `../08_SECURITY/ENCRYPTION.md` §10.3 | Deploy |
| 10.7 | OCSP stapling present and valid | `openssl s_client -status` | `HTTPS.md` §4.5 | Deploy |
| 10.8 | Resolver configured for stapling | Config | `HTTPS.md` §4.6 | Deploy |
| 10.9 | Certificates valid for all four domains | External check | `HTTPS.md` §3.1 | **BLOCKING** Deploy |
| 10.10 | **The served certificate matches the file on disk** | External vs file | `HTTPS.md` §5.4 | **BLOCKING** Deploy |
| 10.11 | Certificate chain complete | `openssl verify` | `HTTPS.md` §6.4 | Deploy |
| 10.12 | HSTS with `includeSubDomains` and `preload` | Response header | `HTTPS.md` §7.1 | **BLOCKING** Deploy |
| 10.13 | HSTS `max-age` is two years | Response header | `HTTPS.md` §7.5 | Deploy |
| 10.14 | ACME challenge path reachable on port 80 | Request | `HTTPS.md` §5.8 | **BLOCKING** Deploy |
| 10.15 | Renewal has run successfully within 30 days | Log review | `HTTPS.md` §5.2 | Cont |
| 10.16 | More than 21 days until expiry | External check | `HTTPS.md` §6.2 | Cont |
| 10.17 | Certificates included in the configuration backup | Backup inventory | `HTTPS.md` §5.7 | Deploy |
| 10.18 | Database and Redis connections verify certificates | Connection test | `HTTPS.md` §9.2 | **BLOCKING** Deploy |

## 10.1 Item 10.10 Catches the Failure This Section Exists For

`HTTPS.md` §5.4 and §6.1. Nginx reads certificates at startup, so a renewal that wrote a valid certificate while Nginx never reloaded serves an expired certificate from a perfectly good file.

The renewal log shows success. Nothing errors. `../08_SECURITY/ENCRYPTION.md` §9.2's principle — monitor the certificate, not the job — is why this item compares external observation against the file.

## 10.2 Item 10.5 Is the Setting Most Likely to Be Reverted

`HTTPS.md` §4.4. Session tickets are disabled because a ticket key compromise decrypts every session that used a ticket, undoing the forward secrecy that ECDHE provides.

It costs handshake performance, which makes it a tempting revert during an optimization effort — and the property it protects is invisible in every other measurement.

## 10.3 Item 10.14 Is Required Even on the API Domain

`HTTPS.md` §5.8. `api.inspectwp.com` returns `426` for all other cleartext requests, and this one location is the exception because HTTP-01 validation reaches it over plain HTTP by specification.

Blocking it makes renewal impossible, and the failure appears thirty days later as an expiring certificate with no obvious cause.

---

# 11. Application and API

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 11.1 | Every replica reports the deployed SHA | `/health` per replica | `CI_CD.md` §5.7 | **BLOCKING** Deploy |
| 11.2 | Health endpoints return `200` | Request | `MONITORING.md` §4.2 | **BLOCKING** Deploy |
| 11.3 | Health responses report presence, never values | Response inspection | `../08_SECURITY/SECRETS_MANAGEMENT.md` §9.1 | **BLOCKING** Deploy |
| 11.4 | No configuration or debug endpoint exists | Route sweep | `../08_SECURITY/SECRETS_MANAGEMENT.md` §9.2 | **BLOCKING** Deploy |
| 11.5 | An induced `500` returns the fixed body | Test request | `../08_SECURITY/API_SECURITY.md` §10.2 | **BLOCKING** Deploy |
| 11.6 | `Cache-Control: no-store` on authenticated responses | Response headers | `../08_SECURITY/HEADERS.md` §6.3 | **BLOCKING** Deploy |
| 11.7 | The full security header set on both surfaces | Response headers | `../08_SECURITY/HEADERS.md` §4, §6 | **BLOCKING** Deploy |
| 11.8 | The CSP nonce differs between requests | Two requests | `../08_SECURITY/HEADERS.md` §5.9 | **BLOCKING** Deploy |
| 11.9 | `script-src` contains no `'unsafe-inline'` or `'unsafe-eval'` | Header inspection | `../08_SECURITY/HEADERS.md` §5.3 | **BLOCKING** Deploy |
| 11.10 | `connect-src` contains no wildcard | Header inspection | `../08_SECURITY/HEADERS.md` §5.6 | **BLOCKING** Deploy |
| 11.11 | Multipart rejected on every endpoint | Route sweep | `../08_SECURITY/CSRF.md` §6.1 | **BLOCKING** Deploy |
| 11.12 | Mutation endpoints on immutable resources return `405` | Route sweep | `../08_SECURITY/AUTHORIZATION.md` §7.3 | **BLOCKING** Deploy |
| 11.13 | Cross-tenant sweep passes on every route | Generated suite | `../08_SECURITY/AUTHORIZATION.md` §15.1 | **BLOCKING** Deploy |
| 11.14 | No unclassified route exists | Route classification | `../09_TESTING/API_TESTING.md` §11.2 | **BLOCKING** Deploy |
| 11.15 | OpenAPI document matches the route table | Contract check | `../09_TESTING/API_TESTING.md` §12.3 | **BLOCKING** Deploy |
| 11.16 | No unapproved breaking contract change | Contract diff | `../04_API/VERSIONING.md` §7 | **BLOCKING** Deploy |
| 11.17 | The refresh cookie carries all four attributes | Response header | `../08_SECURITY/AUTHENTICATION.md` §6.2 | **BLOCKING** Deploy |
| 11.18 | The refresh cookie has no `Domain` attribute | Response header | `../08_SECURITY/AUTHENTICATION.md` §6.2 | **BLOCKING** Deploy |
| 11.19 | The refresh cookie is absent from data-endpoint requests | Browser test | `../08_SECURITY/AUTHENTICATION.md` §6.2 | Deploy |
| 11.20 | Only `NEXT_PUBLIC_` values in the client bundle | Bundle scan | `../08_SECURITY/SECRETS_MANAGEMENT.md` §9.4 | **BLOCKING** Deploy |
| 11.21 | No third-party origin in the client bundle | Bundle scan | `../08_SECURITY/PRIVACY.md` §7.4 | **BLOCKING** Deploy |
| 11.22 | The report artifact is not embedded in the application | Component test | `../08_SECURITY/XSS.md` §5.5 | **BLOCKING** Deploy |

## 11.1 Item 11.14 Forces a Decision

`../09_TESTING/API_TESTING.md` §11.2. A route the classification cannot categorize as tenant-scoped, public, administrative, or authentication fails the build.

An unclassifiable route is one nobody has decided about, and forcing the decision at authoring time is what keeps item 11.13's generated sweep meaningful as the surface grows.

## 11.2 Item 11.22 Closes a Chain

`../08_SECURITY/XSS.md` §5.5 and `../05_FRONTEND/REPORT_PAGE.md` §6.2: the report view renders from API data rather than from the generated artifact.

Embedding the artifact would execute scanned-site content in the application's origin with access to the DOM and the in-memory access token. Item 11.9's CSP `frame-src 'none'` is the browser-level enforcement; this is the component-level verification.

---

# 12. Scanner

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 12.1 | **Per-domain concurrency is 2, unraisable** | Load test | `../08_SECURITY/RATE_LIMITING.md` §7.1 | **BLOCKING** Deploy |
| 12.2 | **Per-domain rate is 10/hour, unraisable** | Load test | `../08_SECURITY/RATE_LIMITING.md` §7.1 | **BLOCKING** Deploy |
| 12.3 | No plan raises a per-domain limit | Static analysis | `../08_SECURITY/RATE_LIMITING.md` §7.2 | **BLOCKING** Deploy |
| 12.4 | Per-domain scoping is by registrable domain | Test | `../08_SECURITY/RATE_LIMITING.md` §7.4 | Deploy |
| 12.5 | Queue release re-checks the per-domain limit | Load test | `../09_TESTING/LOAD_TESTING.md` §7.5 | **BLOCKING** Q |
| 12.6 | An unverified website cannot be scanned | Test | `../04_API/websites.md` §8.1 | **BLOCKING** Deploy |
| 12.7 | Cross-domain redirects not followed during verification | Test | `../08_SECURITY/INPUT_VALIDATION.md` §6.7 | **BLOCKING** Deploy |
| 12.8 | Scan-time DNS re-validation active | Test | `../08_SECURITY/INPUT_VALIDATION.md` §6.6 | **BLOCKING** Deploy |
| 12.9 | The URL corpus is rejected at all four entry points | Test suite | `../08_SECURITY/INPUT_VALIDATION.md` §12.1 | **BLOCKING** Deploy |
| 12.10 | Response size, timeout, and decompression bounds set | Config | `../08_SECURITY/INPUT_VALIDATION.md` §6.10 | **BLOCKING** Deploy |
| 12.11 | The user agent identifies the scanner honestly | Config | `ENVIRONMENT_VARIABLES.md` §6.9 | Deploy |
| 12.12 | No client-tunable scan intensity exists | Route review | `../08_SECURITY/RATE_LIMITING.md` §7 | **BLOCKING** Once |
| 12.13 | Every rule maps to one knowledge base entry | Generated test | `../02_SCANNER/SCANNER_MODULES.md` §23 | **BLOCKING** Deploy |
| 12.14 | Every rule has positive, negative, and ambiguous fixtures | Test inventory | `../09_TESTING/UNIT_TESTING.md` §5.2 | **BLOCKING** Deploy |
| 12.15 | Scanner baselines match committed expected output | Regression suite | `../09_TESTING/REGRESSION_TESTING.md` §5.1 | **BLOCKING** Deploy |
| 12.16 | Rule failure isolation active | Test | `../02_SCANNER/RULE_ENGINE.md` §17 | Deploy |
| 12.17 | A failed scan scores `null`, never `0` | Test | `../09_TESTING/UNIT_TESTING.md` §6.3 | **BLOCKING** Deploy |
| 12.18 | Evidence redaction active at capture | Test | `../04_API/findings.md` §6.5 | **BLOCKING** Deploy |
| 12.19 | Outbound requests per scan within bound | Metric | `OBSERVABILITY.md` §6.1 | Cont |

## 12.1 Items 12.1 to 12.5 Protect Someone Who Is Not a Customer

`../08_SECURITY/RATE_LIMITING.md` §7 and `../00_OVERVIEW/00_PROJECT_VISION.md` §13.

Twenty accounts each scanning one domain satisfies every per-user limit while directing twenty simultaneous scans at one server. The per-domain ceiling is the only control that sees it, and `SCALING.md` §7.1 keeps it fixed regardless of capacity.

Item 12.5 is the subtlest: a ceiling enforced at request time but not at queue-release time holds only for as long as nothing completes. It needs a sustained load test with completions to surface, which is why it is quarterly rather than per-deployment.

## 12.2 Item 12.14 Enforces the False-Positive Control

`../09_TESTING/UNIT_TESTING.md` §5.3: the **ambiguous** fixture is the one that catches an over-confident rule, and it is routinely omitted.

A rule that confidently reports a version when signals conflict passes every positive fixture and is wrong. `../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment to minimizing false positives is only testable through this class.

## 12.3 Item 12.17 Prevents a Formatting Default From Lying

`../08_SECURITY/OUTPUT_ENCODING.md` §5.4. A score of `0` means "we checked and it is terrible"; `null` means "we did not finish".

Rendering the second as the first tells a customer their site scored zero when it was never assessed.

---

# 13. AI

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 13.1 | `AI_PRIVACY_TIER` matches the deployment intent | Config review | `../06_AI/PROVIDERS.md` §8 | **BLOCKING** Deploy |
| 13.2 | Failover cannot exceed the configured tier | Test | `../09_TESTING/INTEGRATION_TESTING.md` §9.3 | **BLOCKING** Deploy |
| 13.3 | A data processing agreement exists for any Tier 3 provider | Contract review | `../06_AI/PRIVACY.md` §4 | **BLOCKING** Once |
| 13.4 | Provider-side retention and training features not used | Provider settings | `../08_SECURITY/PRIVACY.md` §11.3 | **BLOCKING** Once |
| 13.5 | No AI output schema contains a finding or severity field | Introspection | `../06_AI/AI_ARCHITECTURE.md` §13 | **BLOCKING** Deploy |
| 13.6 | An unredacted prompt cannot reach a provider | Type check | `../06_AI/AI_ARCHITECTURE.md` §13.2 | **BLOCKING** Deploy |
| 13.7 | An unvalidated response cannot be persisted | Type check | `../06_AI/AI_ARCHITECTURE.md` §13.2 | **BLOCKING** Deploy |
| 13.8 | Evidence is never sent to any provider | Test | `../06_AI/PRIVACY.md` §3.2 | **BLOCKING** Deploy |
| 13.9 | The domain is removed from AI context | Test | `../06_AI/PRIVACY.md` §5 | **BLOCKING** Deploy |
| 13.10 | Redaction runs twice, independently | Code path | `../08_SECURITY/PRIVACY.md` §6.2 | Deploy |
| 13.11 | The CVE grounding check is active | Test | `../06_AI/HALLUCINATION_PREVENTION.md` §6.3 | **BLOCKING** Deploy |
| 13.12 | Cache keys are content-derived and tenant-free | Test | `../06_AI/CACHING.md` §6.2 | **BLOCKING** Deploy |
| 13.13 | Reports generate with `AI_ENABLED=false` | Test | `../08_SECURITY/PRIVACY.md` §11.4 | **BLOCKING** Deploy |
| 13.14 | Budget exhaustion degrades rather than blocking | Test | `../06_AI/COST_OPTIMIZATION.md` §9 | **BLOCKING** Deploy |
| 13.15 | Prompt template checksums match baselines | Regression suite | `../09_TESTING/REGRESSION_TESTING.md` §11.2 | **BLOCKING** Deploy |
| 13.16 | AI telemetry contains no prompt or response content | Metric inspection | `../06_AI/PRIVACY.md` §9 | **BLOCKING** Deploy |
| 13.17 | Grounding failure rate within baseline | Metric | `OBSERVABILITY.md` §7.4 | Cont |

## 13.1 Item 13.5 Is the Containment for Prompt Injection

`../08_SECURITY/OUTPUT_ENCODING.md` §12.4: prompt-level delimiting is best-effort, because instructions and data share one channel and no scheme is proof against a sufficiently clever injection.

What holds is structural — findings, severities, and scores are absent from every AI output schema, so a fully successful injection produces misleading prose and cannot falsify a security finding.

Verified by asserting for **absence**, the same shape as item 11.12's `405` checks.

## 13.2 Item 13.14 Prevents a Cost Control Becoming an Availability Vector

`../08_SECURITY/RATE_LIMITING.md` §8.3. If AI budget exhaustion blocked report generation, an exhausted budget would be a denial of service against a core feature.

---

# 14. Reports

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 14.1 | Reports do not mutate scan data | Test | `../07_REPORTS/README.md` | **BLOCKING** Deploy |
| 14.2 | Regenerating a report produces equivalent content | Test | `../09_TESTING/REGRESSION_TESTING.md` §7.2 | **BLOCKING** Deploy |
| 14.3 | Report structure baselines match | Regression suite | `../09_TESTING/REGRESSION_TESTING.md` §7.1 | **BLOCKING** Deploy |
| 14.4 | **Chromium makes no network request during render** | Monitored render | `../07_REPORTS/PDF_REPORT.md` §4.3 | **BLOCKING** Deploy |
| 14.5 | The artifact `<meta>` CSP is present | Artifact inspection | `../08_SECURITY/HEADERS.md` §3.2 | **BLOCKING** Deploy |
| 14.6 | HTML reports download as `attachment` | Response header | `../08_SECURITY/HEADERS.md` §6.4 | **BLOCKING** Deploy |
| 14.7 | A hostile-evidence report executes nothing | Browser test | `../08_SECURITY/XSS.md` §14 | **BLOCKING** Deploy |
| 14.8 | A hostile-evidence report makes no outbound request | Browser test | `../08_SECURITY/XSS.md` §14 | **BLOCKING** Deploy |
| 14.9 | Storage credentials lack `List` | Attempt | `../07_REPORTS/STORAGE.md` §9.3 | **BLOCKING** Q **MANUAL** |
| 14.10 | Storage keys are opaque | Key inspection | `../07_REPORTS/STORAGE.md` §4.3 | Deploy |
| 14.11 | No presigned URL capability exists | Code review | `../07_REPORTS/EXPORTS.md` §4.4 | **BLOCKING** Once |
| 14.12 | Artifacts are encrypted at rest | Storage settings | `../08_SECURITY/ENCRYPTION.md` §5.2 | **BLOCKING** Deploy |
| 14.13 | Artifact checksums recorded | Database inspection | `../04_API/reports.md` §9.4 | Deploy |
| 14.14 | Share links require expiry | Test | `../07_REPORTS/SHARING.md` | **BLOCKING** Deploy |
| 14.15 | Share tokens stored hashed | Database inspection | `../08_SECURITY/ENCRYPTION.md` §7.1 | **BLOCKING** Deploy |
| 14.16 | A share link grants one report and nothing adjacent | Test | `../08_SECURITY/AUTHORIZATION.md` §10.2 | **BLOCKING** Deploy |
| 14.17 | Share link access is audited | Audit inspection | `../08_SECURITY/AUDIT_LOGGING.md` §5.3 | Deploy |
| 14.18 | CSV formula neutralization active | Test | `../08_SECURITY/OUTPUT_ENCODING.md` §11.2 | **BLOCKING** Deploy |
| 14.19 | Visual review of report output | Human inspection | `../09_TESTING/TEST_STRATEGY.md` §12 | Per change **MANUAL** |

## 14.1 Item 14.8 Matters as Much as 14.7

`../08_SECURITY/XSS.md` §14. A blocked exfiltration still means something tried, and catching the attempt is what proves `connect-src 'none'` is working rather than merely configured.

## 14.2 Item 14.18 Has No Backstop

`../08_SECURITY/OUTPUT_ENCODING.md` §13.1: CSV is the only output destination with no second layer, because no CSP equivalent exists for a spreadsheet application.

Findings contain content controlled by whoever owns the scanned website, so an attacker can place a formula in a file a customer will open in Excel. The neutralization is the single control.

---

# 15. Logging and Audit

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 15.1 | Every service logs structured JSON to stdout | Log inspection | `LOGGING.md` §4.1 | Deploy |
| 15.2 | No service writes log files | Filesystem inspection | `LOGGING.md` §4.2 | Deploy |
| 15.3 | **No log line contains a token, hash, or secret** | Lifecycle capture scan | `../08_SECURITY/SECRETS_MANAGEMENT.md` §16.1 | **BLOCKING** Deploy |
| 15.4 | A connection failure logs no credential | Induced failure | `../08_SECURITY/SECRETS_MANAGEMENT.md` §7.4 | **BLOCKING** Deploy |
| 15.5 | No log line contains evidence content | Capture scan | `../08_SECURITY/PRIVACY.md` §6.4 | **BLOCKING** Deploy |
| 15.6 | IP addresses truncated in application logs | Log inspection | `../08_SECURITY/AUDIT_LOGGING.md` §7 | **BLOCKING** Deploy |
| 15.7 | A CRLF value produces one log line | Test | `../08_SECURITY/OUTPUT_ENCODING.md` §9.1 | **BLOCKING** Deploy |
| 15.8 | Container log rotation configured | Compose config | `DOCKER_COMPOSE.md` §12.4 | Deploy |
| 15.9 | Log shipping active and forwarding | Heartbeat | `MONITORING.md` §11.3 | Cont |
| 15.10 | The shipping agent has no Docker socket | `docker inspect` | `LOGGING.md` §9.3 | **BLOCKING** Deploy |
| 15.11 | Audit events emit for every catalogued type | Test | `../08_SECURITY/AUDIT_LOGGING.md` §13.1 | Deploy |
| 15.12 | Audit chain verification passes | Scheduled task | `../08_SECURITY/AUDIT_LOGGING.md` §8.4 | Cont |
| 15.13 | **The external chain head matches** | Comparison | `../08_SECURITY/AUDIT_LOGGING.md` §8.5 | Cont |
| 15.14 | Audit sequence has no gaps | Query | `../08_SECURITY/AUDIT_LOGGING.md` §8.4 | Cont |
| 15.15 | Retention deletion is itself audited | Audit inspection | `../08_SECURITY/AUDIT_LOGGING.md` §9.2 | Deploy |
| 15.16 | Security engineering access to the stream is audited | Audit inspection | `../08_SECURITY/AUDIT_LOGGING.md` §11.4 | Deploy |

## 15.1 Item 15.4 Targets Library Output

`../08_SECURITY/SECRETS_MANAGEMENT.md` §7.4. `DATABASE_URL` contains a password inline, and the dangerous leaks are **library-generated** — a startup message, a connection error, a pool exhaustion warning.

No review of our own call sites would catch it, which is why the verification induces a real connection failure.

## 15.2 Item 15.13 Is What Makes Chaining Meaningful

`../08_SECURITY/AUDIT_LOGGING.md` §8.5. Without an externally recorded head, an attacker with full database control could rewrite every record and recompute a consistent chain — and item 15.12's verification would find nothing wrong.

---

# 16. Monitoring

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 16.1 | External uptime probes from ≥3 locations | Provider config | `MONITORING.md` §10.2 | Once |
| 16.2 | Every alert in the catalogue is configured | Alert inventory | `MONITORING.md` §5 | Deploy |
| 16.3 | Every alert has a documented response | Runbook review | `MONITORING.md` §3.2 | Q **MANUAL** |
| 16.4 | On-call rotation staffed | Schedule | `MONITORING.md` §12.1 | Cont |
| 16.5 | P1 escalation chain tested | Synthetic page | `MONITORING.md` §12.1 | Q **MANUAL** |
| 16.6 | Security alerts notify security engineering in parallel | Routing config | `MONITORING.md` §12.3 | Deploy |
| 16.7 | Dependency suppression configured | Alert config | `MONITORING.md` §12.4 | Deploy |
| 16.8 | Alert deduplication is per window | Alert config | `MONITORING.md` §12.5 | Deploy |
| 16.9 | **Alerts still fire — synthetic trigger** | Deliberate trigger | `MONITORING.md` §11.7 | Monthly **MANUAL** |
| 16.10 | Synthetic monitoring targets internal fixtures only | Config review | `MONITORING.md` §5.8 | **BLOCKING** Deploy |
| 16.11 | Dashboards are version-controlled | Repository | `OBSERVABILITY.md` §11.6 | Deploy |
| 16.12 | No metric label carries a user, domain, or IP | Metric inspection | `OBSERVABILITY.md` §4.5 | **BLOCKING** Deploy |
| 16.13 | No trace attribute carries a URL or identifier | Trace inspection | `OBSERVABILITY.md` §10.7 | **BLOCKING** Deploy |
| 16.14 | Password verification duration within window | Metric | `OBSERVABILITY.md` §5.4 | Cont |
| 16.15 | Beat heartbeat monitored | Alert config | `MONITORING.md` §7.3 | Deploy |

## 16.1 Item 16.9 Catches the Most Complete Monitoring Failure

`MONITORING.md` §11.7. An alert whose query silently stopped matching after a log format change is worse than no alert, because it creates confidence that is unfounded.

Monthly deliberate triggering for a rotating subset is the only verification that the path works end to end.

## 16.2 Item 16.10 Applies the Ethical Constraint to Monitoring

`MONITORING.md` §5.8. A synthetic scan every thirty minutes against a real customer site would be unrequested traffic and would consume that domain's per-domain allowance.

`../09_TESTING/TEST_DATA.md` §6.1 refuses live targets in CI for the same reason.

---

# 17. Backups and Disaster Recovery

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 17.1 | WAL archiving active | `pg_stat_archiver` | `BACKUPS.md` §4.2 | **BLOCKING** Deploy |
| 17.2 | `archive_timeout` is 60 s | `SHOW` | `BACKUPS.md` §4.3 | **BLOCKING** Deploy |
| 17.3 | Archive lag below 5 minutes | Monitoring | `BACKUPS.md` §9.3 | Cont |
| 17.4 | A base backup within 26 hours | Backup inventory | `BACKUPS.md` §9.1 | Cont |
| 17.5 | Base backup verification passes | `pg_verifybackup` | `BACKUPS.md` §4.6 | Cont |
| 17.6 | Backups are encrypted | Object inspection | `../08_SECURITY/ENCRYPTION.md` §5.4 | **BLOCKING** Deploy |
| 17.7 | **The backup key is absent from the backup host** | Filesystem search | `BACKUPS.md` §5.4 | **BLOCKING** Q **MANUAL** |
| 17.8 | The backup key is retrievable independently | Retrieval test | `BACKUPS.md` §8.2 | Q **MANUAL** |
| 17.9 | Cross-region copies current | Object inspection | `BACKUPS.md` §10.5 | Cont |
| 17.10 | Certificates included in the configuration backup | Inventory | `BACKUPS.md` §5.3 | Deploy |
| 17.11 | **A full restore into an isolated environment succeeds** | Procedure | `BACKUPS.md` §9.2 | **BLOCKING** Q **MANUAL** |
| 17.12 | Restore timing measured against the RTO | Timed procedure | `BACKUPS.md` §9.5 | Q **MANUAL** |
| 17.13 | The restore environment is destroyed afterwards | Confirmation | `BACKUPS.md` §9.6 | Q **MANUAL** |
| 17.14 | A configuration archive restore succeeds | Procedure | `BACKUPS.md` §8.7 | Q **MANUAL** |
| 17.15 | Pending deletions re-applied after any restore | Procedure step | `BACKUPS.md` §6.6 | Per restore |
| 17.16 | A full host rebuild exercised | Procedure | `BACKUPS.md` §10.7 | A **MANUAL** |
| 17.17 | Egress rules re-applied and verified after rebuild | §3 | `BACKUPS.md` §10.3 | Per rebuild |
| 17.18 | Recovery objectives documented and current | Review | `BACKUPS.md` §7.1 | A **MANUAL** |

## 17.1 Item 17.7 Is What Makes Backup Encryption Real

`../08_SECURITY/ENCRYPTION.md` §5.4 and `BACKUPS.md` §5.4. Storing the key in the backup bucket, on the backup host, or in the configuration file the backup script reads makes the encryption pointless.

There is also a recursive trap: the configuration archive *contains* the backup key, so restoring it requires the key it holds. Item 17.8 verifies independent retrievability.

## 17.2 Item 17.11 Is the Only Real Test

`README.md` §2.6 and `BACKUPS.md` §9.4. Everything else verifies that a backup *file* is well-formed. Only a restore verifies that a *platform* can be recovered.

The failures that break a recovery are rarely in the file: a missing key, an undocumented step, a tool no longer installed, a WAL series with a gap nobody noticed.

## 17.3 Item 17.15 Is Silent When Skipped

`BACKUPS.md` §6.6 and `../08_SECURITY/INCIDENT_RESPONSE.md` §7.5. A restore reintroduces data a customer asked to have erased, and nothing errors.

---

# 18. Privacy and Compliance

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 18.1 | Registration collects only the documented fields | Route review | `../08_SECURITY/PRIVACY.md` §5.2 | Deploy |
| 18.2 | Evidence excerpts bounded to 4 KiB | Test | `../08_SECURITY/INPUT_VALIDATION.md` §8.2 | Deploy |
| 18.3 | Secret redaction active at capture | Test | `../08_SECURITY/PRIVACY.md` §6.1 | **BLOCKING** Deploy |
| 18.4 | No third-party tracker in the client | Bundle scan | `../08_SECURITY/PRIVACY.md` §7.4 | **BLOCKING** Deploy |
| 18.5 | Fonts are self-hosted | Bundle and CSP | `../08_SECURITY/PRIVACY.md` §7.4 | Deploy |
| 18.6 | No behavioural analytics at individual level | Metric review | `../08_SECURITY/PRIVACY.md` §7.3 | Deploy |
| 18.7 | Data export is self-service and functional | Test | `../08_SECURITY/PRIVACY.md` §10.4 | **BLOCKING** Deploy |
| 18.8 | The export excludes password and token hashes | Test | `../08_SECURITY/PRIVACY.md` §10.4 | **BLOCKING** Deploy |
| 18.9 | Deletion is self-service with a grace period | Test | `../08_SECURITY/PRIVACY.md` §10.5 | **BLOCKING** Deploy |
| 18.10 | Deletion requires the current password | Test | `../08_SECURITY/PRIVACY.md` §10.5 | **BLOCKING** Deploy |
| 18.11 | Deletion sends a cancellable confirmation | Test | `../08_SECURITY/PRIVACY.md` §10.3 | **BLOCKING** Deploy |
| 18.12 | Audit events pseudonymize on erasure | Test | `../08_SECURITY/AUDIT_LOGGING.md` §9.3 | Deploy |
| 18.13 | Retention schedule implemented as scheduled tasks | Task inventory | `CELERY.md` §7.1 | Deploy |
| 18.14 | Dormant account notification functional | Time-shifted test | `../08_SECURITY/PRIVACY.md` §8.4 | Deploy |
| 18.15 | The privacy policy discloses the backup window | Policy review | `../08_SECURITY/PRIVACY.md` §8.3 | A **MANUAL** |
| 18.16 | No production data outside production | Environment audit | `../08_SECURITY/PRIVACY.md` §9 | Q **MANUAL** |
| 18.17 | The platform is described as GDPR-ready, not certified | Copy review | `../08_SECURITY/PRIVACY.md` §12.3 | A **MANUAL** |

## 18.1 Item 18.17 Applies the No-Exaggeration Rule Inward

`../08_SECURITY/PRIVACY.md` §12.3. The technical measures are in place; the formal documentation — Records of Processing Activities, a Data Protection Impact Assessment, a published sub-processor register — is Phase 3.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate applies to what InspectWP says about itself, not only to what it says about customer websites.

---

# 19. Testing and Verification

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 19.1 | All gating suites pass | CI | `../09_TESTING/CI_PIPELINE.md` §5 | **BLOCKING** Deploy |
| 19.2 | Coverage thresholds met per area | CI | `../09_TESTING/COVERAGE.md` §5 | **BLOCKING** Deploy |
| 19.3 | Diff coverage ≥90% | CI | `../09_TESTING/COVERAGE.md` §7.1 | **BLOCKING** Deploy |
| 19.4 | All eleven static analysis gates pass | CI | `../09_TESTING/SECURITY_TESTING.md` §8 | **BLOCKING** Deploy |
| 19.5 | No Critical/High dependency finding without exception | CI | `../09_TESTING/SECURITY_TESTING.md` §9 | **BLOCKING** Deploy |
| 19.6 | Dependency scan ran within 24 hours | Scan log | `../09_TESTING/SECURITY_TESTING.md` §9.1 | Cont |
| 19.7 | Migrations tested forward, backward, forward | Release gate | `CI_CD.md` §6.2 | **BLOCKING** Deploy |
| 19.8 | Migration lock duration under 1 s | Release gate | `CI_CD.md` §6.3 | **BLOCKING** Deploy |
| 19.9 | Benchmarks within tolerance | Release gate | `CI_CD.md` §6.6 | **BLOCKING** Deploy |
| 19.10 | **Self-scan: no Critical or High finding** | Release gate | `CI_CD.md` §6.8 | **BLOCKING** Deploy |
| 19.11 | Staging matches production for observable settings | Comparison | `../09_TESTING/TEST_STRATEGY.md` §5.1 | **BLOCKING** Deploy |
| 19.12 | Regression baselines match | CI | `../09_TESTING/REGRESSION_TESTING.md` §12.2 | **BLOCKING** Deploy |
| 19.13 | Flake rate below 0.5% | Test history | `../09_TESTING/TEST_STRATEGY.md` §8 | Cont |
| 19.14 | No quarantined test older than one week | Quarantine list | `../09_TESTING/CI_PIPELINE.md` §12.4 | Cont |
| 19.15 | Adversarial corpora current against published techniques | Review | `../08_SECURITY/VERIFICATION.md` §11 | Q **MANUAL** |
| 19.16 | Threat model reviewed | Review | `../08_SECURITY/VERIFICATION.md` §11 | Semi-A **MANUAL** |
| 19.17 | Load test run before any capacity change | Test result | `../09_TESTING/LOAD_TESTING.md` §5.3 | Per change |
| 19.18 | Exploratory testing performed on new features | Confirmation | `../09_TESTING/TEST_STRATEGY.md` §12.2 | Per feature **MANUAL** |
| 19.19 | Screen reader pass on new pages | Human test | `../09_TESTING/TEST_STRATEGY.md` §12.1 | Per page **MANUAL** |

## 19.1 Item 19.10 Is the Platform's Own Standard

`../08_SECURITY/README.md` §2.1 and `CI_CD.md` §6.9.

A product that reports a missing `Content-Security-Policy` on a customer's site while lacking one has no argument to make. Item 19.11 exists because of it: staging must match production for every observable setting, or the gate fails irrelevantly and gets disabled.

---

# 20. Incident Readiness and Operations

| # | Item | How | Ref | Cadence |
|---|------|-----|-----|---------|
| 20.1 | `security.txt` published with a contact | Request | `../08_SECURITY/INCIDENT_RESPONSE.md` §10.1 | **BLOCKING** Once |
| 20.2 | The security contact mailbox is monitored | Test message | `../08_SECURITY/INCIDENT_RESPONSE.md` §10.2 | Cont |
| 20.3 | The incident response document is current | Review | `../08_SECURITY/INCIDENT_RESPONSE.md` | Semi-A **MANUAL** |
| 20.4 | Containment playbooks are current | Review | `../08_SECURITY/INCIDENT_RESPONSE.md` §6 | Semi-A **MANUAL** |
| 20.5 | **Tabletop exercise conducted** | Exercise | `../08_SECURITY/INCIDENT_RESPONSE.md` §11 | Semi-A **MANUAL** |
| 20.6 | The status page is on a separate domain | DNS check | `HTTPS.md` §10.3 | **BLOCKING** Once |
| 20.7 | Emergency rotation procedures documented per secret | Review | `../08_SECURITY/SECRETS_MANAGEMENT.md` §12.3 | A **MANUAL** |
| 20.8 | The escalation roster is current | Review | `MONITORING.md` §12.1 | Q **MANUAL** |
| 20.9 | Regulatory notification contacts identified | Review | `../08_SECURITY/INCIDENT_RESPONSE.md` §8.6 | A **MANUAL** |
| 20.10 | Release approval is recorded | Deployment record | `RELEASE_PROCESS.md` §6.6 | Deploy |
| 20.11 | The rollback path is stated in the release record | Release record | `RELEASE_PROCESS.md` §8.6 | **BLOCKING** Deploy |
| 20.12 | A rollback-eligible release has only additive migrations | Migration review | `RELEASE_PROCESS.md` §8.2 | **BLOCKING** Deploy |
| 20.13 | The changelog is current | Repository | `RELEASE_PROCESS.md` §7.3 | Deploy |
| 20.14 | Version identifier increments verified | CI | `RELEASE_PROCESS.md` §5.4 | **BLOCKING** Deploy |
| 20.15 | Post-deployment verification completed | Checklist | `CI_CD.md` §8.1 | **BLOCKING** Deploy |
| 20.16 | Elevated monitoring window observed | Confirmation | `CI_CD.md` §8.5 | Deploy |
| 20.17 | Documentation updated for behaviour changes | Review | `../09_TESTING/TEST_STRATEGY.md` §9.3 | Deploy |
| 20.18 | Dependency exceptions reviewed | Review | `../09_TESTING/TEST_STRATEGY.md` §7.6 | Monthly **MANUAL** |
| 20.19 | Gate override history reviewed | Review | `../09_TESTING/CI_PIPELINE.md` §8.5 | Monthly **MANUAL** |

## 20.1 Item 20.5 Is the Only Test of the Human Path

`../08_SECURITY/VERIFICATION.md` §11.2 and `../08_SECURITY/INCIDENT_RESPONSE.md` §11.2.

Every automated item in this checklist tests a technical control. None tests whether the on-call engineer can find the runbook, whether the escalation contact answers, whether the Commander will actually disable an endpoint, or whether anyone remembers where the external audit chain head is recorded.

It is the procedure most likely to be skipped and the one whose absence is discovered at the worst moment.

## 20.2 Item 20.6 Matters Because of HSTS Preload

`HTTPS.md` §10.3. An expired certificate makes the platform unreachable with no browser click-through, so the status page must not share the affected domain.

## 20.3 Item 20.19 Detects an Eroding Gate

`../09_TESTING/CI_PIPELINE.md` §8.5. If the same gate is overridden three times in a quarter, either the gate is wrong or the codebase has a systemic problem.

An override is a recorded decision; a pattern of overrides is a gate that has stopped functioning.

---

# 21. First Launch Additional Items

Items relevant only before the first production launch.

| # | Item | Ref |
|---|------|-----|
| 21.1 | Domains registered with registrar lock | — |
| 21.2 | DNS records configured, TTLs appropriate | — |
| 21.3 | HSTS preload submission made | `HTTPS.md` §7.3 |
| 21.4 | The preload commitment is understood as irreversible | `HTTPS.md` §7.3 |
| 21.5 | Object storage bucket created, versioning enabled | `BACKUPS.md` §3 |
| 21.6 | Storage credentials scoped without `List` | `../07_REPORTS/STORAGE.md` §9.3 |
| 21.7 | The secret store is provisioned and access-controlled | `../08_SECURITY/SECRETS_MANAGEMENT.md` §10 |
| 21.8 | All fifteen secrets generated from a CSPRNG | `../08_SECURITY/ENCRYPTION.md` §8.2 |
| 21.9 | No secret shares a value with another or with another environment | `../08_SECURITY/ENCRYPTION.md` §8.2 |
| 21.10 | Knowledge base seeded and version recorded | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` |
| 21.11 | The rule catalogue matches documentation | `../02_SCANNER/SCANNER_CATALOG.md` |
| 21.12 | An administrator account created, with MFA when available | `../04_API/users.md` §10 |
| 21.13 | The privacy policy and terms are published | `../08_SECURITY/PRIVACY.md` §12 |
| 21.14 | Data processing agreements executed for sub-processors | `../08_SECURITY/PRIVACY.md` §11.3 |
| 21.15 | The on-call rotation is established | `MONITORING.md` §12.1 |
| 21.16 | The first tabletop exercise is conducted | `../08_SECURITY/INCIDENT_RESPONSE.md` §11 |
| 21.17 | The first full restore is verified | `BACKUPS.md` §9.2 |
| 21.18 | The first host rebuild is exercised | `BACKUPS.md` §10.7 |

## 21.1 Item 21.4 Is a Decision, Not a Task

`HTTPS.md` §7.3. Removal from the HSTS preload list takes months to propagate through browser releases.

A domain that might ever need to serve cleartext should not be preloaded. InspectWP's domains never will, which is what makes the commitment safe — but it is a commitment rather than a setting, and it is made once.

---

# 22. Summary

This checklist exists for one reason: many controls specified across `docs/` depend on an infrastructure property whose absence produces **no error at all**. That is what distinguishes it from a generic readiness list.

Six items in particular describe a fully working platform with a control silently removed. **Worker egress rules** (§3) are the compensating control for the DNS rebinding window that application code cannot close — a rebuilt host or a rule dropped during troubleshooting leaves no SSRF containment and nothing to indicate it. **Trusted proxy resolution** (9.6) either buckets every user together or trusts attacker-supplied headers, with no error either way. **A certificate renewed but never reloaded** (10.10) shows success in the renewal log while serving an expired certificate from a valid file. **Redis `maxmemory` above the container limit** (7.8) turns memory pressure into an OOM kill of the token denylist rather than a cache eviction. **A missing seccomp profile** (4.9) causes a silent fallback that degrades Chromium's sandbox. And **`worker-beat` replicated** (8.1) doubles outbound traffic to customer websites while the per-domain ceiling absorbs the excess, so the platform looks healthy and does twice the work.

Three checks verify an **absence** rather than a presence, which is an unusual shape and the correct one. No environment variable for the per-domain limits (5.17), because a variable would eventually be raised for a large customer. No finding, severity, or score field in any AI output schema (13.5), because that structural exclusion is what bounds prompt injection to narrative corruption. And no presigned URL capability (14.11), because a flag for it gets switched on during a performance investigation and left on.

Two items protect people who are not InspectWP's customers. The per-domain ceiling (12.1–12.5) is the only control that sees twenty accounts each scanning one domain once, and item 12.5 is the subtlest of them — a ceiling enforced at request time but not at queue-release time holds only for as long as nothing completes. And synthetic monitoring targets internal fixtures only (16.10), because a scan every thirty minutes against a real customer site would be unrequested traffic consuming that domain's own allowance.

Twenty-nine items are marked **MANUAL** with a named owner and a cadence, because a manual procedure without both is an intention. Two of them are the ones whose absence is discovered at the worst possible moment: the quarterly restore into an isolated environment (17.11), because everything else verifies that a backup *file* is well-formed while only a restore verifies that a *platform* can be recovered — and the semi-annual tabletop exercise (20.5), the only test of whether the on-call engineer can find the runbook, whether the escalation contact answers, and whether anyone remembers where the external audit chain head is recorded.

---

# 23. Related Documents

Every document in `docs/` is referenced by an item above. The directly load-bearing ones:

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `LOGGING.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `CI_CD.md`
- `RELEASE_PROCESS.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/VERSIONING.md`
- `../04_API/websites.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../04_API/users.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/PRIVACY.md`
- `../06_AI/CACHING.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/README.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../07_REPORTS/STORAGE.md`
- `../07_REPORTS/SHARING.md`
- `../07_REPORTS/EXPORTS.md`
- `../08_SECURITY/` — all documents
- `../09_TESTING/` — all documents

---

# 24. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Production Readiness Checklist |
