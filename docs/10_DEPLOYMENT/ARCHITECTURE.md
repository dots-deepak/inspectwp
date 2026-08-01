# InspectWP - Deployment Architecture

**Project:** InspectWP  
**Document:** Deployment Architecture  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/ARCHITECTURE.md` defines six logical layers. `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §18 sketches the Compose topology. This document specifies the deployed reality: which containers exist, which networks they sit on, what each can reach, and what each deliberately cannot.

The organizing idea is **segmentation as a security control rather than as tidiness**. Four networks exist because `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.1 identifies network isolation as the control that contains SSRF when application validation is bypassed — and `README.md` §3.2 notes that an integration test asserts this configuration directly, so a wrong topology fails a test rather than silently removing a defence.

---

# 2. Scope

## In Scope

- Container inventory
- Network segmentation and reachability
- Request flow, inbound and outbound
- Service communication and discovery
- Production topology
- High availability strategy and its honest limits
- Environment-specific topology
- Resource allocation

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Image construction | `DOCKER.md` |
| Service definitions | `DOCKER_COMPOSE.md` |
| Per-service configuration | `DATABASE.md`, `REDIS.md`, `CELERY.md`, `NGINX.md` |
| TLS specifics | `HTTPS.md` |
| Scaling procedure | `SCALING.md` |
| Logical architecture | `../01_ARCHITECTURE/ARCHITECTURE.md` |

---

# 3. Container Inventory

| Container | Image Base | Network(s) | Replicas |
|-----------|-----------|-----------|---------:|
| `nginx` | `nginx:1.26-alpine` | edge, app | 1 |
| `frontend` | Node 22 slim, multi-stage | app | 1–2 |
| `api` | Python 3.12 slim, multi-stage | app, data | 2–4 |
| `worker-scan` | Python 3.12 slim | worker, data | 2–4 |
| `worker-report` | Python 3.12 slim + Chromium | worker-report, data | 1–2 |
| `worker-beat` | Python 3.12 slim | worker, data | **1** |
| `postgres` | `postgres:16-alpine` | data | 1 |
| `redis` | `redis:7-alpine` | data | 1 |
| `certbot` | `certbot/certbot` | edge | On demand |

## 3.1 Three Worker Types, Not One

The separation matters and `CELERY.md` §4 develops it.

| Worker | Profile | Why Separate |
|--------|---------|--------------|
| `worker-scan` | I/O-bound; ~90% network wait | High concurrency is safe |
| `worker-report` | CPU-bound; Chromium at ~5 s per render | Would starve scans in a shared pool |
| `worker-beat` | Scheduler | **Must be a single instance** |

`../09_TESTING/LOAD_TESTING.md` §8.5 asserts the separation is effective rather than nominal: a burst of report requests must not stop scanning.

## 3.2 `worker-beat` Is Singular by Necessity

Two beat schedulers produce duplicate scheduled scans. Every scheduled scan would run twice, doubling outbound traffic to customer websites — a **T5** amplification introduced by a scaling mistake.

`CELERY.md` §7.3 covers it. This is the one container that must never be replicated, and `SCALING.md` §6.4 records it as a scaling constraint rather than leaving it to be discovered.

## 3.3 The API Reaches the Data Network; Workers Reach It Too

Both need PostgreSQL and Redis. The distinction is what else each can reach — §4.

## 3.4 Report Workers Sit on Their Own Network

`worker-report` is on `worker-report`, not on `worker`. The difference is egress: `worker` permits outbound 80 and 443 for scanning; `worker-report` permits nothing.

`../07_REPORTS/PDF_REPORT.md` §4.3 disables networking inside Chromium. This is the second layer, per `README.md` §3.3.

---

# 4. Networks

## 4.1 The Four Networks

```
┌─────────────────────────────────────────────────────────────────┐
│ edge                                    external: yes            │
│   nginx · certbot                                                │
│   Reaches: app                                                   │
│   Cannot reach: data, worker, worker-report                      │
├─────────────────────────────────────────────────────────────────┤
│ app                                     external: no             │
│   nginx · frontend · api                                         │
│   Reaches: data (api only)                                       │
│   Cannot reach: the internet directly                            │
├─────────────────────────────────────────────────────────────────┤
│ data                                    external: NO             │
│   postgres · redis · api · workers                               │
│   Reaches: nothing outbound                                      │
│   Cannot reach: the internet, at all                             │
├─────────────────────────────────────────────────────────────────┤
│ worker                                  external: 80/443 only    │
│   worker-scan · worker-beat                                      │
│   Reaches: data · the public internet on 80 and 443              │
│   Cannot reach: app, edge, internal services by name             │
├─────────────────────────────────────────────────────────────────┤
│ worker-report                           external: NO             │
│   worker-report                                                  │
│   Reaches: data · object storage via an explicit egress rule      │
│   Cannot reach: anything else                                    │
└─────────────────────────────────────────────────────────────────┘
```

## 4.2 The Reachability Matrix

| From ↓ To → | nginx | frontend | api | postgres | redis | Internet |
|-------------|:-----:|:--------:|:---:|:--------:|:-----:|:--------:|
| nginx | — | ✔ | ✔ | ✘ | ✘ | ✔ ACME |
| frontend | ✘ | — | ✔ | ✘ | ✘ | ✘ |
| api | ✘ | ✘ | — | ✔ | ✔ | ✘ |
| worker-scan | ✘ | ✘ | ✘ | ✔ | ✔ | ✔ 80/443 |
| worker-report | ✘ | ✘ | ✘ | ✔ | ✔ | ✘ except storage |
| worker-beat | ✘ | ✘ | ✘ | ✔ | ✔ | ✘ |
| postgres | ✘ | ✘ | ✘ | — | ✘ | ✘ |
| redis | ✘ | ✘ | ✘ | ✘ | — | ✘ |

## 4.3 The Cell That Matters Most

**worker-scan → postgres by name: reachable. worker-scan → an arbitrary internal host: not reachable.**

Those are not in tension. A worker reaches PostgreSQL through the `data` network using its configured connection string. It cannot reach an arbitrary internal address it was handed by DNS resolution during a scan, because scan traffic egresses through the `worker` network's restricted route and the `data` network has no route from public addresses.

`../08_SECURITY/INPUT_VALIDATION.md` §6.6: this is the compensating control for the DNS rebinding race. If an attacker wins the race and the worker connects to `10.0.0.5`, the connection egresses via the restricted route and is refused — it does not traverse the `data` network.

`../09_TESTING/INTEGRATION_TESTING.md` §8.6 asserts a worker cannot connect to `postgres:5432` *from the scan egress path*, which is the property that actually matters.

## 4.4 The API Has No Direct Internet Access

Deliberate, and it is the structural form of a rule stated in `../08_SECURITY/SECURITY_ARCHITECTURE.md` §8: the API cannot call an AI provider synchronously.

`../06_AI/AI_ARCHITECTURE.md` §5 places provider clients in the worker layer. Removing the API's egress means a well-intentioned synchronous provider call fails at connection time in development rather than shipping as a latency problem — and it forecloses the whole class of API-initiated outbound request.

The API sends email and writes to object storage through explicit egress rules, not through general internet access.

## 4.5 The Data Network Has No Internet Route

PostgreSQL and Redis cannot reach outward, and nothing from outside can reach them.

An exfiltration path from a compromised database — a `COPY TO PROGRAM` attempt, an extension loading a remote resource — has nowhere to go. `../08_SECURITY/SQL_INJECTION.md` §10.2's role restrictions prevent those operations; this is the layer beneath.

## 4.6 Nginx Reaches the Internet Only for ACME

Certificate renewal needs outbound HTTP. Nothing else does, so the egress rule is scoped to the ACME endpoints rather than granted generally.

`HTTPS.md` §5 covers renewal.

---

# 5. Request Flow

## 5.1 An Authenticated API Request

```
Browser
   │  TLS 1.3 · HTTP/2
   ▼
Nginx :443
   │  ① terminate TLS
   │  ② enforce body and header size limits
   │  ③ edge rate limit by IP
   │  ④ reject TRACE and TRACK
   │  ⑤ set X-Forwarded-For, X-Forwarded-Proto, X-Request-ID
   │  ⑥ add HSTS — present even on a proxy-generated 502
   ▼
api (round-robin across replicas)
   │  ⑦ resolve the client IP via the trusted-proxy walk
   │  ⑧ authenticate — signature, claims, denylist, account state
   │  ⑨ authorize — six stages
   │  ⑩ validate
   │  ⑪ apply security headers
   ▼
postgres / redis
   │
   ▼
Response · JSON · no-store on authenticated responses
   │
   ▼
Nginx · gzip or brotli · Nginx-owned headers
   │
   ▼
Browser
```

## 5.2 Step ⑤ and Step ⑦ Are a Pair

Nginx *appends* to `X-Forwarded-For`; the application walks the chain to find the leftmost untrusted entry.

`../08_SECURITY/API_SECURITY.md` §12.2: taking the leftmost value unconditionally hands the client the ability to choose its own rate-limit identity. `../09_TESTING/API_TESTING.md` §10.2 asserts a spoofed header does not change the bucket.

`NGINX.md` §6 and the application's trusted-proxy configuration must agree, and §11.5 lists the fingerprint check that catches disagreement.

## 5.3 Step ⑥ Is Set at Both Layers

HSTS is added by Nginx *and* by the application.

`../08_SECURITY/HEADERS.md` §9.1: when the application returns `502`, Nginx generates the response and application headers are absent. A browser that learns the HSTS policy only from successful responses has a gap during an outage.

`../09_TESTING/SECURITY_TESTING.md` asserts HSTS on a proxy-generated `502` specifically.

## 5.4 A Scan, End to End Across the Topology

```
POST /scans  →  api  →  validate · authorize · quota · per-domain check
                  │
                  ▼  enqueue AFTER commit
               redis (broker, logical DB 0)
                  │
                  ▼
            worker-scan picks up the task
                  │  re-resolve DNS · re-validate the target
                  ▼
      ═══ egress via the worker network, 80/443 only ═══
                  │
                  ▼
            the scanned website
                  │
                  ▼
            findings written to postgres via the data network
                  │
                  ▼
            AI narrative (optional) → provider, via worker egress
                  │
                  ▼
            report task → worker-report
                  │
                  ▼
            Chromium renders · NO network, two layers
                  │
                  ▼
            artifact → object storage, explicit egress rule
```

## 5.5 Enqueue Happens After Commit

`../09_TESTING/INTEGRATION_TESTING.md` §5.8 asserts it by simulating a transaction failure.

Enqueueing inside the transaction lets a worker pick up a task referring to a rolled-back row. The worker then fails on a missing record, and the cause is invisible from the worker's logs — a rare, non-deterministic, near-undiagnosable defect.

## 5.6 Two Redis Logical Databases

`REDIS.md` §4: logical DB 0 is the Celery broker and result backend; logical DB 1 holds rate limits, the token denylist, and the AI cache.

The separation exists for eviction policy, and it is a security requirement rather than a tidiness one — §5.7.

## 5.7 Eviction Policy Differs Per Database

`../09_TESTING/LOAD_TESTING.md` §9.4 is explicit: the token denylist must never be evicted, because `../08_SECURITY/JWT.md` §9.6 makes a missed revocation check an authentication bypass.

| Logical DB | Contents | Policy |
|-----------:|----------|--------|
| 0 | Broker, results | `noeviction` |
| 1 | Denylist, rate limits, AI cache | `noeviction` for denylist keys; cache keys carry TTLs |

`REDIS.md` §6 covers the configuration. A single database with `allkeys-lru` would let memory pressure silently un-revoke a session.

---

# 6. Service Communication

## 6.1 Discovery by Compose Service Name

`api` reaches `postgres` at `postgres:5432`. No service registry, no external DNS.

## 6.2 Internal Hops Are Not TLS-Terminated in Phase 1

`../08_SECURITY/ENCRYPTION.md` §4.2 records the decision and its condition.

| Consideration | Assessment |
|--------------|-----------|
| Traffic leaves the host | No — single host |
| An attacker on the bridge network | Requires container compromise already |
| Operational cost of internal mTLS | Certificate distribution and rotation |
| Value at single-host scale | Marginal |

**The condition is explicit**: the moment traffic crosses a host boundary, internal TLS becomes mandatory. `SCALING.md` §11 lists it as a prerequisite for multi-host deployment rather than a later improvement, because that is the moment the reasoning above stops applying.

## 6.3 Database and Redis Connections Verify Certificates

Even without internal mTLS between application containers, connections to PostgreSQL and Redis use TLS with verification.

`../08_SECURITY/ENCRYPTION.md` §4.3: `sslmode=verify-full`, not `require`. The difference is that `require` encrypts and accepts any certificate, which stops passive interception and not an active one.

## 6.4 Health Checks Are the Startup Contract

`DOCKER_COMPOSE.md` §6 gates startup on health rather than on sleeps.

| Service | Health Check |
|---------|-------------|
| `postgres` | `pg_isready` |
| `redis` | `redis-cli ping` |
| `api` | `GET /health` — checks its own dependencies |
| `frontend` | `GET /api/health` |
| `worker-*` | Celery inspect ping |
| `nginx` | Configuration test plus an upstream probe |

## 6.5 The API Health Check Reports Presence, Never Values

`../08_SECURITY/SECRETS_MANAGEMENT.md` §9.1:

```json
{ "status": "healthy",
  "database": { "status": "up", "latency_ms": 3 },
  "redis": { "status": "up", "latency_ms": 1 },
  "ai_provider": { "status": "up", "provider": "ollama", "configured": true } }
```

`"configured": true` answers whether a key is set. The key never appears, and neither does its length or a prefix.

---

# 7. Egress Rules

The security-critical configuration in this document.

## 7.1 Per-Network Egress

| Network | Egress |
|---------|--------|
| edge | ACME endpoints only |
| app | None — except the API's explicit SMTP and storage rules |
| data | **None** |
| worker | TCP 80 and 443 to public addresses only |
| worker-report | Object storage endpoint only |

## 7.2 Worker Egress Excludes Private Address Space

The rule that contains what application validation misses.

```
worker-scan attempts an outbound connection
      │
      ▼
Destination in RFC 1918, loopback, link-local, or CGNAT space?
      │
      ├── yes ──► DROPPED at the network layer
      │
      └── no  ──► permitted on 80 and 443
```

`../08_SECURITY/INPUT_VALIDATION.md` §6.11's stage ⑦, and the only stage that does not depend on application code being correct.

**Including link-local**, which covers `169.254.169.254` — the cloud metadata endpoint that `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.4 names as the single highest-value SSRF target in a cloud deployment.

## 7.3 Ports Are Restricted, Not Only Addresses

TCP 80 and 443 only. A scan has no legitimate reason to reach port 22, 3306, 5432, or 6379 on any host.

`../08_SECURITY/INPUT_VALIDATION.md` §6.3's port allowlist is the application-layer control; this is the network-layer one. Together they mean a validation bypass that produced `http://target.example:6379/` would still fail to connect.

## 7.4 The Report Worker's Single Exception

Object storage, by endpoint, for artifact upload.

`../07_REPORTS/STORAGE.md` §9.3's credentials lack `List`, so even that narrow egress cannot enumerate the bucket. Two constraints on one path.

## 7.5 Egress Rules Are Asserted, Not Assumed

`../09_TESTING/INTEGRATION_TESTING.md` §8.6 and `PRODUCTION_CHECKLIST.md` §4.

A firewall rule that was correct at provisioning and removed during a later troubleshooting session is the classic failure. Asserting it means the removal fails a test.

---

# 8. Production Topology

## 8.1 Single Host, Phase 1

```
┌──────────────────────────────────────────────────────────────┐
│ Ubuntu 24.04 LTS · 8 vCPU · 32 GB RAM · 500 GB SSD            │
│                                                               │
│  nginx ×1                                    0.5 vCPU  512 MB │
│  frontend ×2                                 1.0 vCPU  2 GB   │
│  api ×3                                      2.0 vCPU  3 GB   │
│  worker-scan ×2 (concurrency 16 each)        2.0 vCPU  4 GB   │
│  worker-report ×1 (concurrency 3)            1.5 vCPU  4 GB   │
│  worker-beat ×1                              0.2 vCPU  256 MB │
│  postgres ×1                                 2.0 vCPU  8 GB   │
│  redis ×1                                    0.5 vCPU  2 GB   │
│                                              ─────────────────│
│                                              9.7 vCPU  23.8 GB│
└──────────────────────────────────────────────────────────────┘
```

## 8.2 vCPU Allocation Exceeds Physical Cores Deliberately

9.7 allocated on 8 physical. Compose limits are ceilings rather than reservations, and the workload's peaks do not coincide: scan workers are network-idle most of the time, and report rendering is bursty.

`../09_TESTING/LOAD_TESTING.md` §8.1's turnover measurement is what makes this safe rather than optimistic — the concurrency figures come from measurement, not from arithmetic.

## 8.3 Worker Concurrency of 16 Comes From Measurement

`../09_TESTING/LOAD_TESTING.md` §8.1: 16 concurrent scans per worker sits at 75% CPU with scan p95 at 29 seconds, inside the 30-second target. At 24 it degrades.

`../09_TESTING/LOAD_TESTING.md` §8.2 explains why: a scan is ~90% network wait, and the ~10% CPU phase contends. The correct figure depends on that ratio, so it is re-measured when rule costs change.

## 8.4 PostgreSQL Gets the Largest Memory Share

Eight gigabytes, because it is the component that scales vertically and the one that binds first — `SCALING.md` §8.

`DATABASE.md` §8 covers `shared_buffers` and `effective_cache_size` derivation from that allocation.

## 8.5 Report Workers Get Disproportionate Memory

Four gigabytes for one worker at concurrency 3, because each Chromium process is memory-hungry.

`CELERY.md` §6.3 caps per-process memory and recycles workers after a set number of tasks, because a renderer processing hostile content is a plausible source of a memory leak — and `../09_TESTING/LOAD_TESTING.md` §4.2's soak test watches for exactly that.

---

# 9. High Availability

## 9.1 What Is Redundant

| Component | Redundant | Failure Impact |
|-----------|:---------:|----------------|
| `api` | Yes, 3 replicas | None — Nginx routes around |
| `frontend` | Yes, 2 replicas | None |
| `worker-scan` | Yes, 2 workers | Reduced throughput; tasks re-queue |
| `worker-report` | Partially, 1–2 | Report generation delayed |
| `nginx` | **No** | **Total outage** |
| `postgres` | **No** | **Total outage** |
| `redis` | **No** | **Authentication outage** — §9.4 |
| `worker-beat` | **No, by design** | Scheduled scans delayed |

## 9.2 Phase 1 Has Single Points of Failure, Stated Plainly

Nginx, PostgreSQL, and Redis are single instances on a single host. That is an accepted Phase 1 position, not an oversight.

| Consideration | Assessment |
|--------------|-----------|
| Availability target | 99.5% — `../00_OVERVIEW/01_PRD.md` §12 |
| Cost of full HA | Multi-host, replication, failover orchestration |
| Recovery time from backup | Under 1 hour — `BACKUPS.md` §7 |
| Data loss on host failure | Up to the last backup or WAL segment |

Claiming high availability while running single instances would be the kind of overstatement `../00_OVERVIEW/00_PROJECT_VISION.md` §4 rules out — applied to the platform's own description of itself.

`SCALING.md` §11 specifies the multi-host path when the target rises.

## 9.3 A Host Failure Is a Recovery Scenario, Not a Failover

`BACKUPS.md` §7's objectives: RTO under one hour, RPO under fifteen minutes with WAL archiving.

`README.md` §2.1's uncomfortable test applies — the host is rebuilt from the repository, the secret store, and the backups. Quarterly verification per `BACKUPS.md` §9 is what makes that a procedure rather than a hope.

## 9.4 Redis Failure Is an Authentication Outage

The consequence most likely to be misjudged.

`../08_SECURITY/JWT.md` §9.6 makes the denylist check fail closed: a request whose revocation status cannot be determined is rejected with `503`.

So Redis being down does not degrade the platform — it stops authenticated requests entirely. `MONITORING.md` §6.3 escalates Redis unavailability at the same severity as database unavailability, which is not how a cache would normally be treated.

The asymmetry is deliberate and worth restating: a missed rate limit is a capacity problem, and a missed revocation check is an authentication bypass.

## 9.5 Graceful Degradation Where It Exists

| Failure | Degradation |
|---------|-------------|
| AI provider unavailable | Reports generate without narrative |
| AI budget exhausted | Same |
| Object storage unavailable | Report generation fails; scans unaffected |
| A scan target unreachable | The scan fails with a reason; other scans unaffected |
| One rule raises | The scan completes with a rule failure recorded |
| `worker-report` down | Reports queue; scanning continues |
| Rate limiter unavailable | Fails open, and **alerts** |

## 9.6 The AI Degradation Path Is Load-Bearing

`../06_AI/COST_OPTIMIZATION.md` §9 and `../07_REPORTS/REPORT_ENGINE.md` §11.

If AI unavailability blocked report generation, an AI outage or an exhausted budget would become a denial of service against a core feature — and `../08_SECURITY/RATE_LIMITING.md` §8.3 notes that would turn a cost control into an availability vector.

`../09_TESTING/INTEGRATION_TESTING.md` §9.6 asserts a report still generates.

---

# 10. Deployment Flow

```
CI green on main                     ../09_TESTING/CI_PIPELINE.md §11.1
      │
      ▼
Build and push images tagged by commit SHA
      │
      ▼
Deploy to staging
      │
      ├── run migrations                          DATABASE.md §5
      ├── rolling restart of api replicas         §10.2
      ├── rolling restart of frontend
      └── drain and restart workers               CELERY.md §9
      │
      ▼
Staging health checks pass
      │
      ▼
Release gates: benchmarks · migrations · SELF-SCAN
      │
      ▼
Human approval                       RELEASE_PROCESS.md §6
      │
      ▼
Deploy to production, same sequence
      │
      ▼
Post-deployment verification         PRODUCTION_CHECKLIST.md §20
      │
      ▼
Elevated monitoring for 1 hour
```

## 10.1 Migrations Run Before the Application Restarts

`DATABASE.md` §5.3. Additive migrations are backward-compatible, so the previous version continues working against the new schema during the rolling restart.

Destructive migrations require the two-phase sequence in `DATABASE.md` §7, because a column dropped while old replicas still reference it produces errors on a fraction of requests.

## 10.2 Rolling Restart Requires Health-Gated Replacement

One replica at a time: stop accepting new connections, drain in-flight requests, stop, start the new image, wait for health, then proceed.

Replacing all replicas simultaneously is a brief outage regardless of how fast startup is.

## 10.3 Workers Drain Rather Than Terminate

`CELERY.md` §9. A worker receiving a shutdown signal stops accepting tasks and finishes what it holds.

Killing a worker mid-scan re-queues the task, and `../09_TESTING/LOAD_TESTING.md` §10.3 asserts that produces no duplicate findings — but draining avoids the situation, and `ADR-010`'s immutability means a duplicate finding cannot be cleaned up afterwards.

## 10.4 Rollback Is a Redeployment of the Previous Image

`CI_CD.md` §8. Images are tagged by commit SHA and retained, so rollback is deploying a known tag rather than reverting code and rebuilding.

Migration rollback is the constraint: `RELEASE_PROCESS.md` §8 requires an additive-only migration in any release that might be rolled back, because a rollback across a destructive migration is a data-loss event.

---

# 11. Environments

## 11.1 Comparison

| Property | Local | CI | Staging | Production |
|----------|-------|----|---------|-----------|
| Host | Developer machine | Runner | 4 vCPU / 16 GB | 8 vCPU / 32 GB |
| `api` replicas | 1 | 1 | 2 | 3 |
| `worker-scan` | 1, concurrency 4 | 1, concurrency 2 | 1, concurrency 8 | 2, concurrency 16 |
| `worker-report` | 1 | 1 | 1 | 1 |
| TLS | Self-signed or none | None | **Real certificate** | Real certificate |
| Networks | All four | All four | All four | All four |
| Egress restrictions | **Enforced** | Enforced | Enforced | Enforced |
| AI provider | Ollama | Recorded stub | Ollama or Tier 2 | Configured tier |
| Log level | `DEBUG` | `INFO` | `INFO` | `INFO` |
| Monitoring | None | None | Full | Full |
| Backups | None | None | Weekly | Continuous |

## 11.2 Staging Uses a Real Certificate

`../09_TESTING/TEST_STRATEGY.md` §5.1 and `../08_SECURITY/VERIFICATION.md` §4.3.

The release gate scans staging with InspectWP's own scanner, which checks TLS via the `SSL-` rule family. A self-signed certificate produces `SSL-` findings unrelated to the release candidate, the gate fails for irrelevant reasons, and the gate gets disabled.

## 11.3 Egress Restrictions Apply in Every Environment

Including local development.

If a developer's machine permitted a worker to reach internal addresses, an SSRF defence removed in application code would pass local testing. The restriction is part of the Compose definition rather than a production-only firewall rule, so it applies wherever Compose runs.

## 11.4 Network Segmentation Is Identical Everywhere

Four networks in every environment. A topology that differs between local and production means local testing verifies a system that does not exist.

## 11.5 Environment Separation Is Verified by Secret Fingerprint

`../08_SECURITY/SECRETS_MANAGEMENT.md` §11.4: each service logs a truncated hash of its critical secrets at startup.

If staging and production show the same fingerprint, separation has failed and a staging token would authenticate against production. `PRODUCTION_CHECKLIST.md` §9 makes the comparison a per-deployment step.

---

# 12. Rules

| Rule |
|------|
| Four networks in every environment, with identical topology |
| The `data` network has no internet route |
| The `app` network has no general internet egress |
| `worker` egress is limited to TCP 80 and 443 to public addresses |
| Worker egress drops RFC 1918, loopback, link-local, and CGNAT destinations |
| `worker-report` has no egress except the object storage endpoint |
| Egress restrictions apply in local development too |
| Egress rules are asserted by test, not assumed |
| `worker-beat` runs as exactly one instance |
| Scan and report workers use separate pools |
| Internal TLS is mandatory once traffic crosses a host boundary |
| Database and Redis connections use `verify-full` |
| HSTS is set by Nginx and by the application |
| The client IP comes from the trusted-proxy walk |
| Startup ordering is health-gated, never sleep-based |
| Health checks report presence, never secret values |
| The token denylist is never subject to eviction |
| Redis unavailability is escalated as an authentication outage |
| Migrations run before the application restarts |
| Deployments roll one replica at a time, health-gated |
| Workers drain rather than terminate |
| Rollback redeploys a retained SHA-tagged image |
| A rollback-eligible release contains only additive migrations |
| Staging uses a real certificate and production-equivalent headers |
| Environment separation is verified by secret fingerprint |
| Single points of failure are stated, not implied away |

---

# 13. Summary

The deployment topology is four networks rather than one, and the segmentation is where several security claims made elsewhere become real. The `data` network has no internet route at all, so an exfiltration path from a compromised database has nowhere to go. The `app` network has no general egress, which is the structural form of the rule that the API cannot call an AI provider synchronously — a well-intentioned synchronous call fails at connection time in development rather than shipping as a latency problem. And the `worker` network permits only TCP 80 and 443 to public addresses, dropping RFC 1918, loopback, link-local, and CGNAT destinations.

That last rule is the compensating control for the one gap application-layer SSRF defence cannot close. The DNS rebinding window cannot be eliminated without breaking TLS SNI, so if an attacker wins the race and a worker connects to `10.0.0.5`, the connection egresses via the restricted route and is refused. It is also the only SSRF stage that does not depend on application code being correct — and it covers the cloud metadata endpoint, the highest-value SSRF target in a cloud deployment. Crucially, the same restrictions apply in local development, because a developer machine that permitted internal reachability would let an SSRF defence be removed from application code and still pass local testing.

Two containers are singular for reasons worth knowing before someone scales them. `worker-beat` must never be replicated: two schedulers produce duplicate scheduled scans, doubling outbound traffic to customer websites — an amplification introduced by a scaling mistake rather than by an attacker. And `worker-report` sits on its own zero-egress network, giving Chromium's disabled networking a second layer, because the renderer processes content harvested from attacker-influenced sites.

The failure consequence most likely to be misjudged is Redis. Because the token denylist fails closed, Redis being unavailable does not degrade the platform — it stops authenticated requests entirely. So it is escalated at the same severity as database unavailability, which is not how a cache is normally treated, and its eviction policy must never reach denylist keys or memory pressure would silently un-revoke sessions.

Phase 1 has three single points of failure — Nginx, PostgreSQL, and Redis — on a single host, and that is stated plainly rather than implied away. The availability target is 99.5%, recovery from backup is under an hour, and claiming high availability while running single instances would be the same overstatement the product refuses to make about customer findings, turned inward.

Finally, the resource allocation is derived from measurement rather than arithmetic: 9.7 allocated vCPU on 8 physical cores is safe because scan workers are network-idle roughly 90% of the time, and the concurrency figure of 16 comes from a load test that found degradation beginning at 24.

---

# 14. Related Documents

- `README.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `MONITORING.md`
- `SCALING.md`
- `CI_CD.md`
- `RELEASE_PROCESS.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../07_REPORTS/STORAGE.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/VERIFICATION.md`
- `../09_TESTING/TEST_STRATEGY.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/API_TESTING.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/CI_PIPELINE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Deployment Architecture |
