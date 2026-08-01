# InspectWP - Redis Deployment

**Project:** InspectWP  
**Document:** Redis Deployment and Operations  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Redis is not a cache here. It is an **authentication dependency**.

`../08_SECURITY/JWT.md` §9.6 makes the token denylist check fail closed: a request whose revocation status cannot be determined is rejected with `503`. So Redis being unavailable does not degrade InspectWP — it stops authenticated requests entirely. `ARCHITECTURE.md` §9.4 records the consequence, and `MONITORING.md` §6.3 escalates Redis unavailability at the same severity as database unavailability.

That reframing drives every decision in this document. The eviction policy in §6 exists so memory pressure cannot silently un-revoke a session. The persistence configuration in §5 exists to narrow the window in which a restart does the same thing. And the logical database separation in §4 exists because a single database with one eviction policy would make both impossible.

---

# 2. Scope

## In Scope

- Deployment configuration
- Logical database separation
- Key namespaces and their owners
- Persistence
- Eviction policy
- Memory management
- Expiration
- Failure behaviour
- Monitoring
- High availability considerations

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Rate limit algorithm | `../04_API/RATE_LIMITING.md` |
| Denylist semantics | `../08_SECURITY/JWT.md` §9 |
| AI cache keying | `../06_AI/CACHING.md` |
| Celery broker behaviour | `CELERY.md` |
| Service composition | `DOCKER_COMPOSE.md` §6.14 |

---

# 3. Deployment

## 3.1 Configuration

| Property | Value |
|----------|-------|
| Version | Redis 7 |
| Image | `redis:7-alpine`, pinned by digest |
| Configuration | A mounted file, version-controlled |
| Network | `data` only, `internal: true` |
| Published ports | **None** in production |
| Persistence | AOF, `everysec` |
| Memory limit, container | 2 GB |
| `maxmemory` | 1.5 GB — §7.2 |
| TLS | Required in production |
| Authentication | Required |

## 3.2 Configuration Is a File, Not Flags

`DOCKER_COMPOSE.md` §6.16. The per-namespace eviction behaviour in §6 cannot be expressed as command-line flags, and a flag-based tuning change is invisible in a code review.

## 3.3 Not Reachable Outside the Data Network

No published port in production, and the `data` network has no external route.

Redis has historically been a favoured target precisely because unauthenticated instances were routinely exposed. `../08_SECURITY/ENCRYPTION.md` §4.3 additionally requires TLS with certificate verification, because an attacker who can manipulate Redis traffic can un-revoke a session — which is the same consequence as §6's eviction concern arriving by a different route.

## 3.4 Authentication Is Required Even Inside the Network

`requirepass` set from `REDIS_URL`'s credential.

Defence in depth: if a container on the `data` network were compromised, it should not gain Redis access for free. The `data` network already restricts reachability, and this restricts use.

## 3.5 Dangerous Commands Are Renamed

```
rename-command FLUSHALL ""
rename-command FLUSHDB ""
rename-command CONFIG ""
rename-command DEBUG ""
rename-command SHUTDOWN ""
```

`FLUSHALL` clears everything, which would flush the token denylist and the Celery queue in one command. Disabling it means an accidental or malicious invocation fails rather than succeeding instantly.

Administrative operations that genuinely need `CONFIG` are performed by restarting with an updated configuration file — which is also the immutable-infrastructure position from `README.md` §8.2.

---

# 4. Logical Databases

## 4.1 Two, With Different Requirements

```
┌──────────────────────────────────────────────────────────────┐
│ DB 0 · Celery                                                 │
│   Broker queues · task results                                │
│   Requirement: NOTHING may be evicted                         │
│   Loss on restart: queued tasks — CELERY.md §10               │
├──────────────────────────────────────────────────────────────┤
│ DB 1 · Application                                            │
│   jwt:denylist:*     ── NOTHING may be evicted ──             │
│   ratelimit:*        ── evictable, self-correcting ──         │
│   ai:cache:*         ── evictable, regenerable at cost ──     │
│   idempotency:*      ── evictable with consequence ──         │
└──────────────────────────────────────────────────────────────┘
```

## 4.2 Separation Exists for Eviction, Not Tidiness

A single database with one `maxmemory-policy` cannot express "never evict denylist keys, freely evict cache keys".

`allkeys-lru` on a combined database would let AI cache growth evict denylist entries — silently restoring revoked sessions. `noeviction` on a combined database would make the AI cache fill memory and then reject writes, which breaks report generation.

Two databases with distinct policies is the only configuration that satisfies both.

## 4.3 Key Namespaces

| Namespace | Owner | TTL | Evictable |
|-----------|-------|-----|:---------:|
| `celery:*` | Celery | None | **No** |
| `jwt:denylist:jti:*` | Auth | ≤15 min | **No** |
| `jwt:denylist:sid:*` | Auth | ≤15 min | **No** |
| `ratelimit:ip:*` | Rate limiter | Window | Yes |
| `ratelimit:user:*` | Rate limiter | Window | Yes |
| `ratelimit:email:*` | Auth | 15 min / 24 h | Yes |
| `ratelimit:domain:*` | Scan scheduler | 1 h | **No** — §4.5 |
| `concurrency:domain:*` | Scan scheduler | None, refcounted | **No** — §4.5 |
| `ai:cache:*` | AI layer | 30 days | Yes |
| `idempotency:*` | API | 24 h | Yes, with consequence |

## 4.4 Every Key Has a TTL, With Two Exceptions

`../09_TESTING/LOAD_TESTING.md` §9.3 asserts memory stays bounded because every key expires.

The exceptions are Celery's queues, which are drained rather than expired, and the per-domain concurrency counters, which are reference-counted as scans start and finish.

## 4.5 Per-Domain Keys Are Not Evictable

Not obvious, and it matters.

`../08_SECURITY/RATE_LIMITING.md` §7 caps concurrent scans per registrable domain at two, platform-wide, and §9.3 makes that check **fail closed** — because the limit protects a third party who is not InspectWP's customer.

If a concurrency counter were evicted, the platform would forget that two scans are already running on a domain and permit more. That is not a rate-limit lapse; it is the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 quietly breaking under memory pressure.

So per-domain keys share the denylist's protection: never evicted.

## 4.6 Idempotency Key Eviction Has a Consequence

`../04_API/API_GUIDELINES.md` §12 and `../08_SECURITY/API_SECURITY.md` §9.2.

An evicted idempotency record means a retried request executes again — which for a scan means additional outbound requests to a website InspectWP does not own.

The per-website serialization and per-domain ceiling in `../04_API/RATE_LIMITING.md` §8 are the structural backstop, so this is bounded rather than unbounded. Idempotency keys are nonetheless the last namespace evicted, and §7.4 covers the ordering.

---

# 5. Persistence

## 5.1 AOF, `appendfsync everysec`

| Setting | Value |
|---------|-------|
| `appendonly` | `yes` |
| `appendfsync` | `everysec` |
| `auto-aof-rewrite-percentage` | `100` |
| `auto-aof-rewrite-min-size` | `64mb` |
| `aof-use-rdb-preamble` | `yes` |
| `save` | `900 1` `300 10` — RDB as a secondary snapshot |

## 5.2 Persistence Exists for the Denylist, Not for the Cache

The reason this section is not "persistence is optional for a cache".

`DOCKER_COMPOSE.md` §7.3 states the exposure: a Redis restart without persistence un-revokes every session whose access token has not yet expired — up to fifteen minutes of restored access for sessions that were deliberately terminated.

Fifteen minutes is a bounded and small exposure. It is also entirely avoidable, and AOF avoids it.

## 5.3 `everysec` Rather Than `always`

`always` fsyncs on every write, which costs substantial throughput on a service handling every rate-limit check.

`everysec` risks losing up to one second of writes. For the denylist that means a revocation issued in the final second before a crash might not survive — a one-second window against `always`'s throughput cost across every request.

The trade is recorded because it is a real, if small, residual exposure.

## 5.4 Redis Persistence Is Not Backed Up

`DOCKER_COMPOSE.md` §7.2. Everything Redis holds is reconstructible, acceptably lost, or bounded by a TTL.

Backing it up would mean restoring stale rate-limit counters and stale queue state, which is worse than starting clean. `BACKUPS.md` §4 excludes it deliberately.

## 5.5 AOF Rewrite Is Bounded

`auto-aof-rewrite-percentage 100` rewrites when the AOF doubles in size, with a 64 MB floor.

A rewrite forks the process and briefly doubles memory. §7.2's `maxmemory` headroom below the container limit is what makes that safe rather than an OOM kill.

---

# 6. Eviction Policy

## 6.1 Per-Database Policy

```
# DB 0 — Celery
maxmemory-policy noeviction

# DB 1 — application
# Redis applies maxmemory-policy globally, so DB 1 uses
# volatile-lru: only keys WITH a TTL are eligible.
maxmemory-policy volatile-lru
```

## 6.2 `volatile-lru` Protects Keys Without a TTL

The mechanism that makes §4.5 and the denylist safe.

`volatile-lru` evicts only keys that have an expiry set. Keys without one are never evicted — Redis returns an out-of-memory error on write instead.

| Key | TTL | Eviction Eligible |
|-----|-----|:-----------------:|
| `ai:cache:*` | 30 days | **Yes** |
| `ratelimit:ip:*` | Window | **Yes** |
| `idempotency:*` | 24 h | **Yes** |
| `concurrency:domain:*` | **None** | No |
| `celery:*` | None | No |

## 6.3 The Denylist Has a TTL and Must Not Be Evicted

The complication `volatile-lru` alone does not solve.

`../08_SECURITY/JWT.md` §9.5 gives denylist entries a TTL equal to the remaining access token lifetime — which is what keeps the denylist proportional to recently-revoked sessions rather than growing without bound.

So denylist keys are eviction-eligible under `volatile-lru`. That is unacceptable.

## 6.4 The Resolution: Reserved Memory Plus Monitoring

```
maxmemory 1500mb                    # container limit is 2 GB
maxmemory-policy volatile-lru
```

Three layers:

| Layer | Effect |
|-------|--------|
| `maxmemory` well below actual need | Eviction is not reached in normal operation |
| AI cache TTL of 30 days, keys bounded | The largest namespace is self-limiting |
| Alerting at 70% of `maxmemory` | Intervention before eviction begins |

`MONITORING.md` §8 alerts at 70% rather than at 90%, specifically because eviction is the condition to avoid rather than to observe.

**This is a mitigation rather than a guarantee, and it is stated as one.** `../09_TESTING/LOAD_TESTING.md` §9.4 asserts under load that memory pressure does not evict denylist entries — which tests the mitigation's adequacy rather than assuming it.

## 6.5 A Cleaner Solution Exists and Is Deferred

Two Redis instances — one `noeviction` for the denylist and per-domain counters, one `allkeys-lru` for the cache — would make this structural rather than operational.

| Consideration | Assessment |
|--------------|-----------|
| Removes the eviction concern entirely | Yes |
| A second service to operate and monitor | Cost |
| Current memory headroom | Substantial |
| Load test result | Mitigation holds |

`SCALING.md` §9 introduces the split when memory pressure becomes real. Recording it now means it arrives as a planned change rather than as an incident response — and `../08_SECURITY/INCIDENT_RESPONSE.md` §9.5 would otherwise require the threat model to be extended after the fact.

## 6.6 Out-of-Memory on Write Is the Correct Failure

If `maxmemory` is reached and no evictable key exists, Redis rejects writes.

The consequences, in order of severity:

| Rejected Write | Consequence |
|----------------|-------------|
| A new denylist entry | **A logout does not take effect** |
| A per-domain counter increment | A scan is refused — fail closed, correct |
| A rate-limit counter | Fails open, alerted |
| A cache write | Regenerated at cost |

The first is severe, which is why §6.4 alerts at 70%. It is also *visible* — the logout endpoint returns an error rather than silently succeeding — which is better than eviction, where the logout appears to succeed and the session silently continues.

That comparison is the reason for choosing `volatile-lru` with headroom over `allkeys-lru`: a loud failure beats a silent one.

---

# 7. Memory Management

## 7.1 Expected Usage

| Namespace | Estimate at 5,000 accounts |
|-----------|---------------------------:|
| `celery:*` | 5–50 MB, load-dependent |
| `jwt:denylist:*` | <1 MB |
| `ratelimit:*` | 10–30 MB |
| `ratelimit:domain:*`, `concurrency:*` | <1 MB |
| `ai:cache:*` | 200–600 MB |
| `idempotency:*` | 5–20 MB |
| **Total** | **~250–700 MB** |

Against a `maxmemory` of 1.5 GB. The AI cache dominates and is the only namespace that grows meaningfully.

## 7.2 `maxmemory` Sits Below the Container Limit

1.5 GB against a 2 GB container limit. `DOCKER_COMPOSE.md` §6.17 explains why the ordering matters.

If `maxmemory` exceeded the container limit, the container would be OOM-killed by the kernel rather than Redis applying its policy — which takes down the denylist entirely rather than rejecting a cache write. `ARCHITECTURE.md` §9.4: that is an authentication outage.

The 500 MB gap also covers the AOF rewrite fork in §5.5, which briefly doubles memory.

## 7.3 The AI Cache Is the Growth Lever

`../06_AI/CACHING.md` §6.2 keys AI output by content, tenant-independently. A thirty-day TTL bounds it.

If memory pressure develops, reducing `AI_CACHE_TTL_DAYS` — `ENVIRONMENT_VARIABLES.md` §6.10 — reclaims memory at the cost of cache hit rate, which `../09_TESTING/PERFORMANCE_TESTING.md` §10.3 measures.

That is the correct first intervention: it trades a measurable performance property for headroom, rather than risking the denylist.

## 7.4 Eviction Order Is Effectively Cache First

Under `volatile-lru`, the least-recently-used TTL-bearing key is evicted. In practice that is an AI cache entry, because cache entries are read rarely relative to rate-limit counters.

Idempotency records are also candidates, and §4.6 notes the consequence. It is bounded by the structural per-website serialization rather than by Redis.

## 7.5 `maxmemory-samples`

```
maxmemory-samples 10
```

Redis's LRU is approximate, sampling candidates rather than tracking exact access order. Ten samples rather than the default five gives a closer approximation at negligible cost.

More accurate LRU means the AI cache loses genuinely cold entries rather than randomly selected ones — which preserves hit rate for a given memory budget.

---

# 8. Failure Behaviour

## 8.1 The Asymmetry

`../08_SECURITY/RATE_LIMITING.md` §9.1, asserted in both directions by `../09_TESTING/INTEGRATION_TESTING.md` §6.4.

| Check | On Redis Unavailability |
|-------|------------------------|
| Token denylist | **Fail closed** — `503` |
| Per-domain scan limit | **Fail closed** — `503` |
| Quota | **Fail closed** |
| General rate limit | **Fail open** — proceed, and alert |
| AI cache | Miss — regenerate |
| Celery broker | Tasks cannot be enqueued — `503` |
| Idempotency | Cannot be checked — the request proceeds |

## 8.2 The Rule Behind the Asymmetry

InspectWP may accept a risk it bears, and may not accept one that lands on a third party during an outage nobody is watching.

A missed rate limit is a capacity problem InspectWP absorbs. A missed revocation check is an authentication bypass. A missed per-domain check directs traffic at someone else's server.

## 8.3 Every Fail-Open Event Is Alerted

`../08_SECURITY/RATE_LIMITING.md` §9.2: a silent fail-open is indistinguishable from having no rate limiting.

`../09_TESTING/LOAD_TESTING.md` §10.2 additionally asserts the alert fires under load and is deduplicated per window — an alerting path that works in a quiet test can be swamped when thousands of requests each trigger the same event.

## 8.4 Redis Unavailability Is an Authentication Outage

Stated plainly because it is the consequence most likely to be misjudged during an incident.

The platform does not degrade. Authenticated requests return `503`. `MONITORING.md` §6.3 escalates it at database severity, which is not how a cache is normally treated.

## 8.5 An Unexplained Restart Is Security-Relevant

`DOCKER_COMPOSE.md` §7.3. A restart narrows to whatever AOF preserved, and any gap un-revokes sessions within the token lifetime.

So a Redis restart with no known cause is investigated rather than noted. `../08_SECURITY/INCIDENT_RESPONSE.md` §5.1 lists monitoring as a detection source, and this is one of the signals it carries.

---

# 9. Monitoring

| Signal | Source | Alert |
|--------|--------|-------|
| Availability | Ping | Immediate page |
| Memory used vs `maxmemory` | `INFO memory` | **>70%** |
| Evicted keys | `evicted_keys` | **Any** |
| Rejected writes | `rejected_connections`, OOM errors | Any |
| Denylist key count | `SCAN` count | Trend |
| Cache hit ratio | `keyspace_hits` / misses | <70% |
| Connected clients | `connected_clients` | >80% of `maxclients` |
| Blocked clients | `blocked_clients` | >0 sustained |
| AOF rewrite in progress | `aof_rewrite_in_progress` | Duration >60 s |
| AOF last write status | `aof_last_write_status` | Not `ok` |
| Latency, p99 | `LATENCY` | >5 ms |
| Rate-limit script latency | Application metric | >2 ms p95 |
| Keyspace size per DB | `INFO keyspace` | Trend |
| Unexplained restart | `uptime_in_seconds` reset | **Any** |

## 9.1 Any Eviction Is an Alert

Not a threshold. `evicted_keys` incrementing means memory pressure reached the eviction path, which §6.4 exists to prevent.

Even if the evicted key was an AI cache entry — the likely case — it means the reserved-headroom mitigation is no longer holding, and the next eviction could be closer to something that matters.

## 9.2 The 70% Threshold Is Deliberately Early

Most memory alerts fire at 85% or 90%. Seventy percent gives room to reduce the AI cache TTL — §7.3 — before eviction begins.

`MONITORING.md` §8 records the reasoning: the alert exists to enable an intervention, not to report a condition.

## 9.3 Rate-Limit Script Latency Is an Application Metric

`../04_API/RATE_LIMITING.md` §3 implements the sliding window as a Lua script, and `../09_TESTING/LOAD_TESTING.md` §9.3 targets under 2 ms at p95.

It is measured in the application rather than in Redis, because the figure that matters includes network round trip and connection acquisition — the part a user actually waits for.

## 9.4 Denylist Key Count Is a TTL Health Check

`../08_SECURITY/JWT.md` §9.5's TTLs keep the denylist proportional to recently-revoked sessions.

Unbounded growth means TTLs are not being applied — the exact condition `../09_TESTING/LOAD_TESTING.md` §4.2's soak test watches for over four hours. In production the count is the continuous version of that check.

---

# 10. High Availability Considerations

## 10.1 Single Instance in Phase 1

`ARCHITECTURE.md` §9.1 lists Redis among three single points of failure, and §9.4 explains why its failure is more consequential than a cache's would be.

## 10.2 Why Not Sentinel or Cluster Now

| Option | Consideration |
|--------|--------------|
| Single instance | Simple; a restart is a brief authentication outage |
| Sentinel | Automatic failover; three nodes; client complexity |
| Cluster | Sharding; unnecessary at this data volume |

Redis holds under 700 MB and restarts in seconds. AOF persistence means a restart preserves the denylist.

Sentinel would remove a brief outage at the cost of three nodes and failover logic in every client. `SCALING.md` §9 introduces it when the availability target rises above 99.5%.

## 10.3 A Restart Is Seconds, Not Minutes

The reason single-instance is tolerable. AOF replay for a 700 MB dataset with an RDB preamble completes in a few seconds.

`ARCHITECTURE.md` §9.3's RTO under one hour is dominated by PostgreSQL recovery, not Redis.

## 10.4 The Two-Instance Split Precedes HA

§6.5's split — a `noeviction` instance for the denylist and per-domain counters, an `allkeys-lru` instance for the cache — is the more valuable change, and it comes first.

It removes a real if mitigated risk. Sentinel removes a brief outage. `SCALING.md` §9 orders them accordingly.

## 10.5 What Redis Loss Costs

| Lost | Consequence |
|------|-------------|
| Denylist, if AOF gapped | Revoked sessions valid for ≤15 min |
| Rate-limit counters | Reset — briefly permissive, self-correcting |
| Per-domain counters | Reset — **scans refused until re-established**, fail closed |
| AI cache | Regenerated at cost |
| Idempotency records | Retries may re-execute |
| Celery queues | Queued tasks lost — `CELERY.md` §10 |

## 10.6 Per-Domain Counter Loss Fails Safe

Worth noting because it is the pleasant case.

The counters are reference-counted as scans start and finish. On loss, the platform does not know how many scans are running on a domain — and because the check fails closed, it refuses new scans until the count is re-established from the database.

That is the correct direction: an outage makes the platform more conservative toward scanned websites rather than less.

---

# 11. Rules

| Rule |
|------|
| Redis is treated as an authentication dependency, not a cache |
| Configuration is a version-controlled mounted file |
| No published port in production; `data` network only |
| TLS with certificate verification in production |
| Authentication required even inside the network |
| `FLUSHALL`, `FLUSHDB`, `CONFIG`, `DEBUG`, `SHUTDOWN` are renamed away |
| Two logical databases with distinct eviction requirements |
| Every key has a TTL except Celery queues and per-domain counters |
| Per-domain counters are never evictable |
| AOF persistence with `everysec` |
| Redis persistence is not backed up |
| `maxmemory` sits below the container memory limit |
| `volatile-lru`, with reserved headroom protecting the denylist |
| Alerting at 70% of `maxmemory` |
| **Any eviction is an alert** |
| The AI cache TTL is the first intervention under memory pressure |
| The denylist, per-domain, and quota checks fail closed |
| General rate limiting fails open and alerts |
| Fail-open alerts are deduplicated per window |
| Redis unavailability is escalated at database severity |
| An unexplained restart is investigated as security-relevant |
| Denylist key count is monitored as a TTL health check |
| The two-instance split precedes Sentinel in the scaling order |

---

# 12. Summary

Redis is an authentication dependency rather than a cache, and that single reframing determines everything here. Because the token denylist check fails closed, Redis being unavailable does not degrade the platform — it stops authenticated requests entirely, which is why it is escalated at database severity rather than cache severity.

The eviction configuration is where that reframing does the most work, and it is genuinely difficult. Denylist entries carry a TTL by design — that is what keeps the denylist proportional to recently-revoked sessions rather than growing forever — which makes them eviction-eligible under `volatile-lru`. The resolution is three layers of mitigation rather than a structural guarantee: `maxmemory` set well below actual need, a self-limiting AI cache as the only namespace that grows, and alerting at 70% rather than the conventional 90% so intervention happens before eviction begins. **Any** eviction is an alert, not a threshold, because a single evicted cache key means the headroom mitigation is no longer holding.

The choice of `volatile-lru` with headroom over `allkeys-lru` comes down to failure visibility. If memory is exhausted and nothing evictable remains, Redis rejects the write — so a logout returns an error rather than silently appearing to succeed while the session continues. A loud failure beats a silent one, particularly when the silent one is a revoked session staying alive.

A cleaner solution exists and is deliberately deferred: two instances, one `noeviction` for the denylist and per-domain counters and one `allkeys-lru` for the cache. Recording it now means it arrives as a planned change rather than as incident response, and the scaling order puts it *before* Sentinel — because it removes a real if mitigated risk while Sentinel only removes a brief outage that AOF persistence already narrows to seconds.

One non-obvious protection is that per-domain scan counters are never evictable. If one were evicted, the platform would forget that two scans are already running on a domain and permit more — which is not a rate-limit lapse but the ethical commitment toward scanned websites quietly breaking under memory pressure. Their loss behaviour is the pleasant case in this document: because the check fails closed and the counters are reference-counted, losing them makes the platform *refuse* scans until the count is re-established from the database. An outage makes InspectWP more conservative toward third parties rather than less, which is the correct direction for a failure nobody is watching.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER_COMPOSE.md`
- `CELERY.md`
- `BACKUPS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/RATE_LIMITING.md`
- `../06_AI/CACHING.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Redis Deployment specification |
