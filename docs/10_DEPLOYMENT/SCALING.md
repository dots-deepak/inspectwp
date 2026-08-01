# InspectWP - Scaling

**Project:** InspectWP  
**Document:** Scaling and Capacity Planning  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`README.md` §2.7 records the result that shapes this document: roughly **three scan workers support five thousand accounts**, because quotas bound total work and passive-only scanning means fourteen requests per scan rather than a full crawl.

The ethical restraint the platform applies toward scanned websites turns out to be the same restraint that keeps its infrastructure inexpensive. That is the central insight here, and it means scaling InspectWP is mostly a database problem rather than a worker problem.

Three constraints are non-negotiable and appear throughout:

- **`worker-beat` cannot be replicated.** `CELERY.md` §7.3 — two schedulers double outbound traffic to customer websites.
- **Per-domain limits do not scale with capacity.** `../08_SECURITY/RATE_LIMITING.md` §7.2 — they protect a third party, so adding workers must not increase what any single domain experiences.
- **Internal TLS becomes mandatory at the host boundary.** `../08_SECURITY/ENCRYPTION.md` §4.2 — a prerequisite for multi-host, not a later improvement.

---

# 2. Scope

## In Scope

- What scales horizontally and what does not
- Stateless service scaling
- Worker scaling and its ceiling
- Database vertical scaling and the read replica path
- Redis scaling
- Bottleneck analysis
- Capacity planning from measurement
- Scaling limits that must not be crossed
- The multi-host migration path

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Measured capacity figures | `../09_TESTING/LOAD_TESTING.md` §11 |
| Per-service configuration | `DATABASE.md`, `REDIS.md`, `CELERY.md` |
| Container definitions | `DOCKER_COMPOSE.md` |
| Monitoring signals | `MONITORING.md`, `OBSERVABILITY.md` |
| Cost optimization for AI | `../06_AI/COST_OPTIMIZATION.md` |

---

# 3. The Scaling Profile

## 3.1 Where Cost Lives

`../09_TESTING/LOAD_TESTING.md` §3.1:

```
Request arrives                    API · milliseconds · cheap
      │
Authenticate · authorize · enqueue ~15 ms · one query
      │
── response returns ──             the user is served
      │
Worker picks up the task           ═══════════════════════
      │                            │  seconds to minutes  │
Passive HTTP to the target         │  THIS is the work    │
      │  ~25 s, mostly waiting     ═══════════════════════
Rules evaluate · persist           ~2 s
      │
AI narrative (optional)            ~8 s, or a 50 ms cache hit
      │
Report render (optional)           ~5 s of Chromium
```

## 3.2 Consequences

| Property | Scaling Consequence |
|----------|--------------------|
| The API is cheap | Request throughput is rarely the constraint |
| Scans are long and mostly idle | Worker concurrency exceeds core count |
| Quotas bound total work | Load has a commercial ceiling |
| Per-domain limits bound outbound work | Load has an **ethical** ceiling |
| Reports are CPU-heavy | A separate pool with its own arithmetic |
| Everything reads and writes PostgreSQL | The database binds first |

## 3.3 The Ethical Ceiling Is Also an Economic One

`../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits the platform to respecting website availability, and `ADR-006` makes scanning passive.

A crawler-based scanner would issue hundreds of requests per scan and would need proportionally more workers, more bandwidth, and more parsing capacity. Fourteen requests per scan is a fraction of that.

`../08_SECURITY/RATE_LIMITING.md` §7's per-domain ceiling similarly caps the aggregate outbound rate regardless of how many customers scan the same domain. Restraint toward the target and restraint on compute are the same restraint.

---

# 4. Scaling Decisions Come From Measurement

## 4.1 Never From Arithmetic

`../09_TESTING/LOAD_TESTING.md` §11.1 measures per-unit capacity rather than deriving it:

| Resource | Measured Capacity |
|----------|------------------|
| One API instance, 2 vCPU | 200 concurrent users at target latency |
| One scan worker, 2 vCPU | 16 concurrent scans |
| One report worker, 2 vCPU | 3 concurrent PDF renders |
| PostgreSQL, 4 vCPU | 200 connections, 8 API instances |
| Redis, 2 vCPU | Well beyond the API's needs |

## 4.2 A Load Test Precedes Every Infrastructure Change

`../09_TESTING/LOAD_TESTING.md` §5.3 makes load tests gate an infrastructure decision rather than a release.

A worker count change, an instance size change, or a concurrency setting change requires a load test result. Changing a concurrency value because it "seems low" is how §5.4's degradation cliff gets crossed.

## 4.3 Capacity Figures Are Recorded With Their Configuration

`../09_TESTING/LOAD_TESTING.md` §11.5. Instance type, worker concurrency, pool size, and dataset size accompany every result.

A figure without its configuration is not reproducible, and a later comparison cannot distinguish a code regression from a configuration change.

## 4.4 Deriving Requirements From Demand

```
Target: 5,000 active accounts · 2 scans each per week
      │
      ▼
10,000 scans/week ≈ 60/hour average · 4× peak = 240/hour
      │
      ▼
240 × 30 s = 2 worker-hours/hour ÷ 16 concurrency
      │
      ▼
≈ 1 scan worker for throughput
      │
      ▼
+1 for peak headroom · +1 for failure tolerance = 3
```

## 4.5 Two of Three Workers Exist for Resilience, Not Throughput

Worth stating because the arithmetic looks over-provisioned.

One worker handles the throughput. The second absorbs peaks without queueing. The third means a worker failure does not halve capacity — `ARCHITECTURE.md` §9.1 lists workers as redundant precisely because there is more than one.

---

# 5. Stateless Services

## 5.1 What Scales by Replica Count

| Service | Stateless | Current | Practical Ceiling |
|---------|:---------:|--------:|------------------:|
| `api` | Yes | 3 | 8 — §5.3 |
| `frontend` | Yes | 2 | 6 |
| `worker-scan` | Yes | 2 | §6 |
| `worker-report` | Yes | 1 | §6.5 |
| `nginx` | Yes | 1 | §5.5 |
| `worker-beat` | **No** | 1 | **1** |

## 5.2 Statelessness Is Enforced by the Read-Only Filesystem

`DOCKER_COMPOSE.md` §5.3 and §7.1: application containers have no named volumes and a read-only root.

A service that could write local state would eventually depend on it, and then adding a replica would produce inconsistent behaviour depending on which replica served a request. The filesystem constraint makes statelessness structural rather than a convention.

## 5.3 The API Ceiling Is Database Connections

`DATABASE.md` §6.2 budgets 78 of 100 connections across three API replicas, two scan workers, one report worker, and transient jobs.

Each additional API replica consumes fifteen connections at `pool_size + max_overflow`. Eight replicas would exceed `max_connections`, and exceeding it produces connection refusals that appear as application errors with no obvious cause — during peak load, when every pool reaches `max_overflow` simultaneously.

§8.3's connection pooler is what raises this ceiling.

## 5.4 Frontend Replicas Scale With Rendering Load

Server-side rendering is CPU work. `../05_FRONTEND/PERFORMANCE.md` §9's targets are per-request, and concurrent rendering contends.

Two replicas is generous for current load because most requests are cached static assets served by Nginx — `NGINX.md` §7.4 caches `/_next/static/` for a year with `immutable`, which removes revalidation entirely.

## 5.5 Nginx Cannot Be Replicated on a Single Host

Both replicas would bind port 443. `ARCHITECTURE.md` §9.1 lists it as a single point of failure.

Replicating Nginx requires either a load balancer in front — which becomes the new single point — or multi-host with DNS or anycast distribution. §11 covers it.

Nginx is also the least likely component to be the bottleneck: `../09_TESTING/LOAD_TESTING.md` §6.1's targets are met with substantial headroom, since TLS termination and proxying are cheap relative to application work.

---

# 6. Worker Scaling

## 6.1 Two Dimensions

| Dimension | Effect | Constraint |
|-----------|--------|-----------|
| Replica count | More parallel workers | Database connections |
| Concurrency per worker | More tasks per worker | Measured turnover — §6.2 |

## 6.2 Concurrency Has a Measured Cliff

`../09_TESTING/LOAD_TESTING.md` §8.1 and `CELERY.md` §5.2:

| Concurrency | Scan p95 | CPU | Verdict |
|------------:|---------:|----:|---------|
| 8 | 27 s | 45% | Under-utilized |
| 16 | 29 s | 75% | **Operating point** |
| 24 | 38 s | 92% | Degrading |
| 32 | 61 s | 99% | Saturated |

The thirty-second target in `../09_TESTING/PERFORMANCE_TESTING.md` §4 is met at 16 and missed at 24.

## 6.3 The Cliff Depends on the Wait-to-Compute Ratio

`../09_TESTING/LOAD_TESTING.md` §8.2 and `CELERY.md` §5.3.

A scan is roughly 90% network wait and 10% rule evaluation. At high concurrency the CPU phases contend, and each takes proportionally longer. The waiting phase does not care; the CPU phase does.

**So 16 is not a property of the worker — it is a property of the ratio.** If a rule family becomes more expensive, the ratio shifts and 16 may no longer be correct.

`../09_TESTING/PERFORMANCE_TESTING.md` §8.2's per-rule budgets exist to keep the ratio stable, and the concurrency figure is re-measured when they change.

## 6.4 `worker-beat` Cannot Be Replicated

`ARCHITECTURE.md` §3.2, `DOCKER_COMPOSE.md` §6.11, `CELERY.md` §7.3.

Two beat schedulers each dispatch `scan.run_scheduled` every fifteen minutes. Every scheduled scan runs twice, doubling outbound requests to customer websites — a **T5** amplification introduced by a scaling action rather than by an attacker.

The per-domain ceiling would absorb it, which means the platform would not obviously break. It would do twice the work and queue the excess.

A failure that does not announce itself is why this constraint is stated in four documents and repeated here as a scaling rule.

## 6.5 Report Workers Scale by Memory, Not by CPU

`CELERY.md` §5.4 and `ARCHITECTURE.md` §8.5: three concurrent Chromium processes against a 4 GB limit.

| To Increase Report Capacity | Effect |
|----------------------------|--------|
| Raise concurrency | Requires more memory per worker |
| Add a replica | Requires 4 GB per replica |
| Reduce render time | Not available — §6.6 |

## 6.6 Render Time Cannot Be Reduced Without Weakening Isolation

`../07_REPORTS/PDF_REPORT.md` §4.3 launches Chromium with no network access, and `DOCKER_COMPOSE.md` §5.4 preserves its sandbox rather than using `--no-sandbox`.

A persistent browser instance reused across renders would remove the ~2 s startup cost. It would also mean a compromised renderer persists between reports — and the renderer processes content harvested from attacker-influenced websites, per `../08_SECURITY/XSS.md` §4.

`../09_TESTING/PERFORMANCE_TESTING.md` §10.5 accepts the 5 s figure as the price of that isolation. Scaling report capacity means more memory, not a faster render.

## 6.7 Worker Replicas Also Consume Database Connections

`DATABASE.md` §6.2 budgets eight connections per scan worker.

Adding scan workers competes with adding API replicas for the same connection budget, which is why §8's database scaling is a prerequisite for meaningful horizontal growth in either.

---

# 7. What Must Not Scale

The section that distinguishes this document from a generic scaling guide.

## 7.1 Per-Domain Limits Are Fixed Regardless of Capacity

`../08_SECURITY/RATE_LIMITING.md` §7.1 and §7.2: two concurrent scans and ten per hour per registrable domain, platform-wide.

| Adding | Changes the per-domain limit |
|--------|:----------------------------:|
| Workers | **No** |
| API replicas | **No** |
| Database capacity | **No** |
| Customers | **No** |
| A premium plan | **No** |

## 7.2 Why Capacity Must Not Raise Them

The limits protect a third party who is not InspectWP's customer and has no voice in the matter.

If they scaled with capacity, then growing the platform would mean scanned websites experience more load — and a customer's server would be affected by InspectWP's commercial success. `../00_OVERVIEW/00_PROJECT_VISION.md` §13's commitment would erode gradually with every capacity increase, invisibly.

`ENVIRONMENT_VARIABLES.md` §6.7 keeps them as constants in code with no variable at all, and `../09_TESTING/LOAD_TESTING.md` §7.4 asserts under load that no plan raises them.

## 7.3 A Consequence: More Capacity Means More Queueing on Popular Domains

Worth stating plainly.

Ten thousand customers monitoring `example.com` still produce two concurrent scans and ten per hour against it. The remainder queue.

`../04_API/scans.md` §7 makes queue position visible so the wait is explained rather than mysterious, and `MONITORING.md` §7.1 interprets a deep queue alongside head age precisely because per-domain queueing is correct behaviour rather than a capacity failure.

## 7.4 The Scanner Does Not Become More Intrusive With Scale

`ADR-006`'s passive-only constraint and `../04_API/scans.md` §10.4's fourteen-request bound do not change with capacity.

`OBSERVABILITY.md` §6.1 measures outbound requests per scan for this reason: a rise means the scanner became more intrusive, which is a product regression rather than an operational one.

## 7.5 Quotas Are a Commercial Ceiling, Not a Capacity One

`../04_API/RATE_LIMITING.md` §7.1's monthly scan quotas bound total work.

Raising them is a commercial decision that increases infrastructure demand, so §4.4's arithmetic must be redone. Adding capacity does not raise quotas, and raising quotas requires adding capacity — the dependency runs in one direction only.

---

# 8. Database Scaling

## 8.1 PostgreSQL Binds First

`ARCHITECTURE.md` §9.1 and `DATABASE.md` §1: it is the component that scales vertically and the one that binds before workers.

## 8.2 The Vertical Path

| Step | Trigger | Effect |
|------|---------|--------|
| 1 | Cache hit ratio <95% | More memory; raise `shared_buffers` |
| 2 | CPU sustained >70% | More vCPU |
| 3 | Disk I/O saturated | Faster storage |
| 4 | Connections >80% | §8.3 |
| 5 | Read load dominant | §8.4 |

## 8.3 Cache Hit Ratio Is the First Signal

`DATABASE.md` §11.1 and `MONITORING.md` §6.1.

Below 95% means either `shared_buffers` is too small or the working set has outgrown memory — the same signal with the same remedy. `DATABASE.md` §8.1 derives `shared_buffers` and `effective_cache_size` from the allocation, so more memory translates directly.

This is the cheapest and most effective scaling step available, and it is the one most often skipped in favour of adding replicas that then exhaust the connection budget.

## 8.4 A Connection Pooler Raises the Replica Ceiling

`DATABASE.md` §6.5 defers PgBouncer deliberately.

| Consideration | Assessment |
|--------------|-----------|
| Current utilization | 78 of 100 — adequate |
| Benefit | Many more application replicas per connection |
| Cost | A component in the request path |
| Risk | Transaction-mode pooling interacts with row locks |

The risk is specific: `../04_API/RATE_LIMITING.md` §7.4's quota row lock and `DATABASE.md` §6.5's note both apply. Transaction-mode pooling can break session-scoped state, and a lock held across a pooled transaction boundary behaves differently than a developer would expect.

So PgBouncer is introduced when connections genuinely bind, with a load test verifying the lock behaviour — `../09_TESTING/LOAD_TESTING.md` §9.2 measures contention, and that measurement must be repeated after the pooler is added.

## 8.5 A Read Replica Comes After Pooling

`OBSERVABILITY.md` §11.5's capacity dashboard shows the read-write ratio.

Read-heavy queries suitable for a replica:

| Suitable | Not Suitable |
|----------|-------------|
| Findings listings | Quota checks — need the lock |
| Scan history | Scan creation |
| Dashboard aggregates | Audit writes |
| Knowledge base reads | Ownership checks — §8.6 |
| Report content assembly | Session validation |

## 8.6 Ownership Checks Must Not Read From a Replica

The constraint that makes replica adoption non-trivial.

`../08_SECURITY/AUTHORIZATION.md` §5.3 re-derives ownership from the database on every request, and §5.4 applies it as a query predicate rather than a post-filter.

Replication lag means a replica may not yet reflect a revoked access — a project archived, a website deleted, an account suspended. `../08_SECURITY/AUTHENTICATION.md` §7.6 depends on account state being checked per request and taking effect immediately.

So authorization queries always go to the primary. That is what makes the fifteen-minute token lifetime a real bound rather than a window of stale permissions.

## 8.7 Replication Lag Becomes a Monitored Security Signal

Once a replica exists, `DATABASE.md` §11's lag metric stops being purely operational.

A listing served from a lagging replica could show a finding from a scan that was subsequently deleted, or omit one just created. `MONITORING.md` would alert above thirty seconds — and the alert exists because the consequence is a correctness issue in what a customer is shown, not merely a delay.

## 8.8 Audit Writes Always Go to the Primary

`../08_SECURITY/AUDIT_LOGGING.md` §8.1's append-only guarantee and the hash chaining in §8.3 require ordered, immediate writes.

A replica cannot accept writes, and reading the chain head from a replica during verification would produce a false mismatch — which `../08_SECURITY/INCIDENT_RESPONSE.md` §6.10 treats as evidence of tampering.

Chain verification reads from the primary.

---

# 9. Redis Scaling

## 9.1 Redis Is Not a Capacity Constraint

`../09_TESTING/LOAD_TESTING.md` §11.1: Redis capacity is well beyond the API's needs at current scale, holding under 700 MB against a 1.5 GB `maxmemory`.

`REDIS.md` §7.1's breakdown shows the AI cache dominating and being the only namespace that grows meaningfully.

## 9.2 The Two-Instance Split Comes Before High Availability

`REDIS.md` §6.5 and §10.4 order them deliberately.

| Change | Removes |
|--------|---------|
| Two instances — `noeviction` + `allkeys-lru` | A real, mitigated risk |
| Sentinel | A brief outage that AOF already narrows to seconds |

`REDIS.md` §6.3's difficulty: denylist entries carry a TTL by design — which keeps the denylist proportional to recently-revoked sessions — making them eviction-eligible under `volatile-lru`. The mitigation is reserved headroom plus alerting at 70%.

Splitting into a `noeviction` instance for the denylist and per-domain counters, and an `allkeys-lru` instance for the cache, makes it structural. That is worth more than removing a seconds-long outage.

## 9.3 The Split Is Triggered by Memory Pressure

Not by a schedule. `MONITORING.md` §6.4 alerts at 70% of `maxmemory`, and `REDIS.md` §7.3's first intervention is reducing the AI cache TTL.

If that intervention becomes routine, the split is due.

## 9.4 Sentinel Requires Client-Side Awareness

Three nodes and failover logic in every client — the application, the workers, and the Celery broker connection.

`REDIS.md` §10.2 defers it until the availability target rises above 99.5%. At that point `ARCHITECTURE.md` §9.4's authentication-outage consequence becomes unacceptable rather than merely undesirable.

## 9.5 Clustering Is Not Needed and Would Complicate the Lua Script

`../04_API/RATE_LIMITING.md` §3 implements sliding-window rate limiting as a Lua script operating on a single key.

Redis Cluster requires all keys touched by a script to be in the same hash slot. The per-domain counters and the rate-limit windows would need hash tags to co-locate, which is achievable and is added complexity for a data volume that does not require sharding.

---

# 10. Bottleneck Analysis

## 10.1 The Order in Which Things Bind

```
1.  PostgreSQL memory              cache hit ratio <95%
        │
2.  Database connections           >80% utilization
        │
3.  Scan worker capacity           queue head age >30 min
        │
4.  PostgreSQL CPU                 sustained >70%
        │
5.  Report worker memory           Chromium recycles above expected
        │
6.  Redis memory                   >70% of maxmemory
        │
7.  Host memory                    >90%
        │
8.  API instances                  p95 latency degrading
        │
9.  Nginx                          unlikely — §5.5
```

## 10.2 The Order Is Measured, Not Assumed

`../09_TESTING/LOAD_TESTING.md` §11.4 identifies which constraint binds first at a given scale, which is the input a capacity decision actually needs.

Assuming workers bind first — the intuitive answer for a scanning platform — would produce worker additions that exhaust the connection budget and make the database bind sooner.

## 10.3 Diagnosing Rather Than Guessing

| Symptom | Check First | Not |
|---------|-------------|-----|
| API latency rising | Database query duration | API replica count |
| Scans queueing | Queue head age, then per-domain limits | Worker count |
| Reports queueing | Chromium recycle rate | Report worker count |
| Errors under load | Connection pool utilization | Host CPU |
| Everything slow | Cache hit ratio, disk I/O | Anything else |

## 10.4 Scans Queueing Is Frequently Correct

`MONITORING.md` §7.1 and §7.3 above.

The first check is whether the queue is draining and whether the depth is concentrated on one domain. A deep queue draining steadily under per-domain limiting is the platform working as designed, and adding workers would not change it — the limit is not a capacity limit.

## 10.5 A Bottleneck Can Be a Product Signal

`OBSERVABILITY.md` §6.1's outbound request count per scan, and §6.3's rule failure rate.

If scans take longer and CPU is not saturated, a rule may have become more expensive — which shifts §6.3's ratio and invalidates the concurrency figure. The remedy is fixing the rule rather than adding workers.

`../09_TESTING/PERFORMANCE_TESTING.md` §8.2's per-rule budgets are what surface it before it reaches production.

---

# 11. The Multi-Host Path

## 11.1 When Compose Stops Being Correct

`README.md` §4.1 records why Compose is right at this scale. The triggers for moving:

| Trigger |
|---------|
| The availability target rises above 99.5% |
| A single host cannot supply the required resources |
| Geographic distribution is required |
| Nginx's single point of failure becomes unacceptable |
| PostgreSQL requires a hot standby |

## 11.2 Prerequisites, Not Later Improvements

The distinction that matters. These must be in place **before** traffic crosses a host boundary, because that is the moment the reasoning behind their absence stops applying.

| Prerequisite | Reason |
|--------------|--------|
| **Internal TLS between services** | `../08_SECURITY/ENCRYPTION.md` §4.2 |
| An internal CA with short-lived certificates | `HTTPS.md` §9.4 |
| Worker egress restrictions per host | `DOCKER_COMPOSE.md` §4.4 |
| A connection pooler | §8.3 |
| Redis high availability | §9.4 |
| Distributed tracing across hosts | `OBSERVABILITY.md` §10.2 |
| Shared object storage rather than local volumes | Already the case |

## 11.3 Internal TLS Is the Prerequisite Most Likely to Be Deferred

`../08_SECURITY/ENCRYPTION.md` §4.2 and `ARCHITECTURE.md` §6.2 both state the condition explicitly: internal hops are unencrypted only because traffic does not leave the host.

Moving to multi-host without internal TLS would leave database credentials, session tokens, and finding evidence traversing a network in cleartext — and it would do so silently, because nothing breaks.

`HTTPS.md` §9.3 records it as a prerequisite rather than a later improvement for exactly this reason. Let's Encrypt cannot issue for internal service names, so an internal CA is required, and that infrastructure takes time to build.

## 11.4 Worker Egress Restrictions Must Be Replicated Per Host

`DOCKER_COMPOSE.md` §4.4's firewall rules are host-level, keyed on a named bridge interface.

A second host running scan workers needs the identical rules. `BACKUPS.md` §10.3 notes that a host without them is a fully working platform with **no SSRF containment** — the compensating control for DNS rebinding in `../08_SECURITY/INPUT_VALIDATION.md` §6.6 is simply absent, and nothing errors.

`MONITORING.md` §11.6's verification must run per host.

## 11.5 `worker-beat` Remains Singular Across the Cluster

Not one per host. `CELERY.md` §7.3's constraint becomes harder to enforce with multiple hosts, because the natural instinct is one scheduler per host.

That would multiply scheduled scans by the host count. A distributed lock or a single designated host is required, and it is the constraint most likely to be violated during a migration.

## 11.6 What Does Not Change

| Unchanged |
|-----------|
| Per-domain scan limits — §7.1 |
| Quotas as a commercial ceiling |
| Passive-only scanning |
| The fourteen-request bound per scan |
| Network segmentation topology |
| The report renderer's zero-egress isolation |
| Immutability of scans and findings |

Multi-host changes how the platform is deployed. It changes nothing about what the platform does to the websites it scans.

---

# 12. Rules

| Rule |
|------|
| Capacity comes from measurement, never from arithmetic |
| A load test precedes every infrastructure change |
| Capacity figures are recorded with their full configuration |
| Statelessness is enforced by the read-only filesystem |
| The API replica ceiling is database connections |
| Worker concurrency has a measured cliff, dependent on the wait-to-compute ratio |
| The concurrency figure is re-measured when rule costs change |
| **`worker-beat` is never replicated, on any host** |
| Report capacity scales by memory; render time is not reducible |
| A persistent browser instance is not used, for isolation reasons |
| **Per-domain limits never scale with capacity** |
| More capacity means more queueing on popular domains, and that is correct |
| The scanner does not become more intrusive with scale |
| Quotas require capacity; capacity does not raise quotas |
| Cache hit ratio is the first database scaling signal |
| A connection pooler precedes a read replica |
| Pooler adoption requires re-measuring row lock contention |
| **Ownership and account-state queries always read the primary** |
| Audit writes and chain verification always use the primary |
| Replication lag becomes a monitored correctness signal |
| The Redis two-instance split precedes Sentinel |
| The split is triggered by memory pressure, not by schedule |
| Bottleneck order is measured, not assumed |
| A queue is checked for drain rate and domain concentration before adding workers |
| A performance bottleneck may be a product regression |
| Internal TLS is a multi-host **prerequisite** |
| Worker egress restrictions are replicated and verified per host |
| Multi-host changes deployment, never outbound behaviour |

---

# 13. Summary

Scaling InspectWP is mostly a database problem rather than a worker problem, and the reason is the platform's own restraint. Quotas bound total work and passive-only scanning means fourteen requests per scan rather than a full crawl — so roughly three scan workers support five thousand accounts, and two of those three exist for peak headroom and failure tolerance rather than throughput. The ethical constraint toward scanned websites turns out to be the constraint that keeps infrastructure inexpensive.

The section that distinguishes this from a generic scaling document is §7: **what must not scale**. Per-domain limits are fixed at two concurrent scans and ten per hour regardless of workers, replicas, customers, or plan — because they protect a third party with no voice in the matter. If they scaled with capacity, growing the platform would mean scanned websites experience more load, and the commitment would erode invisibly with every capacity increase. The consequence is stated plainly: ten thousand customers monitoring one domain still produce two concurrent scans against it, and the rest queue. That queueing is correct behaviour, not a capacity failure, which is why monitoring interprets queue depth alongside head age.

Two constraints are the ones most likely to be violated during a scaling exercise. **`worker-beat` cannot be replicated** — two schedulers double outbound traffic to customer websites, the per-domain ceiling absorbs it so nothing obviously breaks, and the platform quietly does twice the work. And **worker concurrency of 16 is a property of the wait-to-compute ratio rather than of the worker**: a scan is 90% network wait, and if a rule family becomes more expensive the ratio shifts and 16 stops being correct.

Database scaling has one non-negotiable exclusion. A read replica is viable for listings, history, and aggregates — but **ownership and account-state queries always read the primary**, because replication lag would mean a replica has not yet reflected a revoked access. That is what makes the fifteen-minute token lifetime a real bound rather than a window of stale permissions, and it is why replica adoption is less straightforward than the read-write ratio suggests. Once a replica exists, replication lag becomes a correctness signal rather than an operational one.

The bottleneck order is measured rather than assumed, and the intuitive answer is wrong. Workers do not bind first — PostgreSQL memory does, followed by connections. Assuming workers bind first produces worker additions that exhaust the connection budget and make the database bind sooner.

Finally, the multi-host prerequisites are prerequisites rather than improvements. Internal TLS between services is absent today only because traffic does not leave the host, so moving to multi-host without it would silently put database credentials, session tokens, and finding evidence on a network in cleartext. And worker egress firewall rules must be replicated per host, because a host without them is a fully working platform with no SSRF containment at all.

---

# 14. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Scaling specification |
