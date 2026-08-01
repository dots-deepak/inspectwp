# InspectWP - Load Testing

**Project:** InspectWP  
**Document:** Load Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Load testing answers a question performance testing cannot: **what happens when many things happen at once.**

`PERFORMANCE_TESTING.md` §1 draws the line. A request can be fast in isolation and collapse at fifty concurrent, and a system can survive fifty concurrent users while every individual request is unacceptably slow. Both failures are real and neither test finds the other's.

InspectWP has an unusual load profile that shapes everything here. The API is light — reads and small writes. The **work** is asynchronous and heavy: a scan occupies a worker for tens of seconds, mostly waiting on a third-party website, and a PDF render occupies a Chromium process for five. So load on this platform is primarily **queue depth and worker occupancy**, not request throughput.

And one control must hold under load specifically because it protects someone who is not a customer: `../08_SECURITY/RATE_LIMITING.md` §7's per-domain ceiling. §7 is the most important section in this document.

---

# 2. Scope

## In Scope

- The load profile and why it is unusual
- Test types and tooling
- Concurrent user scenarios
- Concurrent scan behaviour
- Queue depth and worker saturation
- The per-domain ceiling under load
- Database and Redis stress
- Report generation under load
- Failure mode verification
- Capacity planning

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Single-operation latency | `PERFORMANCE_TESTING.md` |
| Scaling mechanics | `../10_DEPLOYMENT/SCALING.md` |
| Worker configuration | `../10_DEPLOYMENT/CELERY.md` |
| Production monitoring | `../10_DEPLOYMENT/MONITORING.md` |
| Rate limit specification | `../04_API/RATE_LIMITING.md` |

---

# 3. The Load Profile

## 3.1 Where the Cost Is

```
Request arrives                       API · milliseconds · cheap
      │
      ▼
Authenticate · authorize · validate   ~10 ms · one query
      │
      ▼
Enqueue                               ~5 ms
      │
      ▼
── HTTP response returns here ──      the user is served
      │
      ▼
Worker picks up the task              ═══════════════════════
      │                               │  seconds to minutes  │
      ▼                               │  THIS is the load    │
Passive HTTP to the target            ═══════════════════════
      │  ~25 s, mostly waiting
      ▼
Rules evaluate · findings persist     ~2 s
      │
      ▼
AI narrative (optional)               ~8 s or a 50 ms cache hit
      │
      ▼
Report render (optional)              ~5 s of Chromium
```

## 3.2 The Consequences

| Property | Consequence for Load Testing |
|----------|-----------------------------|
| The API is cheap | Request throughput is rarely the constraint |
| Scans are long and mostly idle | Worker concurrency can exceed CPU count |
| Scan duration depends on the target | Load tests use fixtures, not live sites |
| PDF rendering is CPU-heavy | Report workers need separate accounting |
| Quotas bound total work | Load has a commercial ceiling |
| Per-domain limits bound outbound work | Load has an **ethical** ceiling |

## 3.3 Worker Concurrency Can Exceed Core Count

A scan spends roughly 90% of its wall-clock time waiting on network I/O. So a four-core host can run substantially more than four concurrent scans before CPU becomes the bound.

§8 measures where that turns over. Getting it wrong in either direction is costly: too low wastes capacity, too high produces scans that time out because the rule-evaluation phase contends for CPU.

## 3.4 Load Tests Use Fixtures, Not Live Sites

`TEST_DATA.md` §6.1's rule holds under load, and here it holds with more force: a load test issuing hundreds of concurrent scans against real websites would be a distributed denial of service originating from InspectWP.

The scanner's HTTP transport is stubbed with a configurable artificial delay, so a fixture can simulate a slow target without a slow target existing.

---

# 4. Test Types

| Type | Question | Duration |
|------|----------|---------:|
| **Smoke** | Does the system work under minimal load? | 2 min |
| **Load** | Does it meet targets at expected volume? | 15 min |
| **Stress** | Where does it break, and how? | 30 min |
| **Soak** | Does it degrade over time? | 4 h |
| **Spike** | Does it survive a sudden surge? | 10 min |
| **Capacity** | What does one unit of infrastructure support? | 30 min |

## 4.1 Stress Testing Asks *How* It Breaks

Finding the breaking point is the lesser half. What matters is the failure mode.

| Acceptable Under Overload | Unacceptable |
|---------------------------|--------------|
| Queue depth grows; scans are delayed | Scans lost |
| Requests slow within a bound | Requests time out silently |
| Rate limits engage and are reported | Rate limits fail open unnoticed |
| Quotas reject with `402`/`429` | Quotas silently exceeded |
| Reports queue | Report generation corrupts an artifact |
| Workers restart cleanly | A worker crash loses a task |
| Per-domain limits hold | **Per-domain limits lapse** |

The last row is the one that must never appear on the right. §7.

## 4.2 Soak Testing Finds a Different Class of Defect

Four hours at moderate load, looking for problems that need time rather than volume.

| Watched | Failure Indicated |
|---------|-------------------|
| Memory over time | A leak |
| Connection pool usage | Connections not returned |
| Redis memory | Keys without TTLs |
| Denylist size | `../08_SECURITY/JWT.md` §9.5's TTLs not applied |
| Disk usage | Logs or artifacts not rotated |
| Task acknowledgement | A slow leak of unacknowledged tasks |
| Latency drift | Gradual index bloat or plan degradation |

The denylist row is specific: `../08_SECURITY/JWT.md` §9.5 keeps entries proportional to recently-revoked sessions via TTLs. A missing TTL produces unbounded growth that four hours reveals and fifteen minutes does not.

## 4.3 Spike Testing Verifies Recovery, Not Only Survival

Ten times normal load for sixty seconds, then back to normal.

The assertion is that the system returns to baseline latency within two minutes. A system that survives a spike and stays degraded afterwards has a queue it cannot drain, which is a capacity defect that looks like a passing stress test.

---

# 5. Tooling

## 5.1 k6 for HTTP Load

Scriptable, low overhead, thresholds expressed in the script.

```javascript
export const options = {
  stages: [
    { duration: '2m', target: 50 },
    { duration: '10m', target: 50 },
    { duration: '2m', target: 0 },
  ],
  thresholds: {
    'http_req_duration{name:findings_list}': ['p(95)<300'],
    'http_req_duration{name:dashboard}':     ['p(95)<200'],
    'http_req_failed':                        ['rate<0.001'],
  },
}
```

## 5.2 Locust for Scenario Load

Python, so it shares factories and fixtures with the backend suite — `TEST_DATA.md` §4.

Used where a scenario needs realistic multi-step behaviour: register, add a website, verify, scan, view findings, generate a report. Expressing that in k6 would mean duplicating the factory logic.

## 5.3 Weekly and Before a Capacity Change

`TEST_STRATEGY.md` §6.1. Load tests take up to four hours and do not gate a release.

They gate an **infrastructure** decision: a worker count change, an instance size change, a concurrency setting change. `../10_DEPLOYMENT/SCALING.md` requires a load test result before any of those.

## 5.4 Run Against Staging, Never Production

Staging is production-equivalent per `TEST_STRATEGY.md` §5.1.

Load testing production would degrade service for real customers and would generate outbound scan traffic attributed to real websites — which is precisely the amplification `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.5 treats as a threat.

---

# 6. Concurrent Users

## 6.1 Targets

| Level | Concurrent Users | p95 API Target |
|------:|-----------------:|---------------:|
| Baseline | 10 | Per `PERFORMANCE_TESTING.md` §4 |
| Expected | 50 | Within 1.5× baseline |
| Peak | 200 | Within 3× baseline |
| Stress | 500 | Degrades gracefully; no errors beyond `429` |

## 6.2 The Realistic Mix

| Action | Share |
|--------|------:|
| Dashboard view | 30% |
| Findings list, filtered | 25% |
| Finding detail | 15% |
| Website list | 10% |
| Report view | 8% |
| Scan request | 5% |
| Report generation | 4% |
| Report download | 3% |

Derived from `../00_OVERVIEW/01_PRD.md` §5's audience and the journey in `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3. A uniform mix would over-weight the expensive operations and produce a pessimistic result nobody can act on.

## 6.3 Findings Listing Is the Dominant Read

25% of traffic, and the most expensive read because evidence makes responses large.

`PERFORMANCE_TESTING.md` §6.1's index budget is what makes it survivable, and `../04_API/PAGINATION.md` §5's page cap is what bounds the response size regardless of what a client requests.

## 6.4 Errors Beyond `429` Are Failures

At stress level the system may reject requests. It must reject them **as rate limiting** with `Retry-After`, not as timeouts, `502`s, or connection resets.

`../04_API/RATE_LIMITING.md` §9's response shape is what makes overload actionable for a client. A timeout tells the client nothing about when to retry, so it retries immediately and makes the overload worse.

---

# 7. The Per-Domain Ceiling Under Load

The most important section here.

## 7.1 What Is Asserted

`../08_SECURITY/RATE_LIMITING.md` §7: two concurrent scans and ten per hour per registrable domain, platform-wide, unraisable by any plan.

```python
class CoordinatedDomainAttack(User):
    """Fifty accounts, all targeting one domain, sustained."""

    @task
    def request_scan(self):
        self.client.post("/api/v1/scans",
                         json={"website_id": self.own_website_on_shared_domain},
                         headers=self.auth)
```

| Assertion | Under 50 concurrent accounts |
|-----------|------------------------------|
| Concurrent scans on the domain | **Never exceeds 2** |
| Scans on the domain per hour | **Never exceeds 10** |
| Excess requests | Return `202` queued, not `429` |
| Queue depth | Bounded, then requests refused |
| Outbound requests to the target | Bounded to what 2 concurrent scans produce |

## 7.2 Why This Test Exists in the Load Suite Rather Than Only in Integration

`INTEGRATION_TESTING.md` §6.2 asserts the limit with twenty concurrent requests. That proves the atomic counter works.

This asserts it holds **under sustained pressure with contention on the same Redis keys, across a real worker pool, over minutes**. A counter can be atomic and still be bypassed if — for instance — a queued scan is released without re-checking the limit, or a worker restart loses the concurrency accounting.

Those failures need duration and real workers to surface.

## 7.3 The Assertion Is Made From the Target's Perspective

```python
def test_the_target_never_sees_more_than_two_concurrent_requests(fixture_target):
    run_coordinated_load(accounts=50, domain="target.example.com", duration="15m")

    assert fixture_target.max_concurrent_observed <= 2
    assert fixture_target.total_requests <= 10 * REQUESTS_PER_SCAN
```

Measuring at the fixture target rather than at the platform is the right vantage point, because the commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13 is about what the scanned website experiences.

An internal counter reading two while the target observes six would satisfy an internal assertion and violate the actual promise.

## 7.4 No Plan Raises It, Asserted Under Load

The load scenario mixes free, premium, and administratively-flagged accounts.

`../08_SECURITY/RATE_LIMITING.md` §7.2: there is no code path that reads a plan when evaluating a per-domain limit. Asserting it under load catches a plan-conditional path that a unit test with a single account would not exercise.

## 7.5 Queue Release Must Re-Check

The failure mode §7.2 refers to.

```
50 requests arrive → 2 run, 48 queue
      │
      ▼
Scan 1 completes → the scheduler releases a queued scan
      │
      ▼
Does the release path re-check the per-domain limit?
      │
      ├── no  ──► a burst of releases can exceed 2 concurrent
      │
      └── yes ──► the ceiling holds
```

A ceiling enforced only at request time and not at release time holds for exactly as long as nothing completes. Only a sustained test with completions surfaces it.

---

# 8. Concurrent Scans and Worker Saturation

## 8.1 Worker Concurrency Turnover

| Concurrency | Scan p95 | CPU | Verdict |
|------------:|---------:|----:|---------|
| 4 | 26 s | 25% | Under-utilized |
| 8 | 27 s | 45% | Good |
| 16 | 29 s | 75% | Good |
| 24 | 38 s | 92% | Degrading |
| 32 | 61 s | 99% | Saturated |

The turnover between 16 and 24 is the operating figure. `../10_DEPLOYMENT/CELERY.md` sets the configured value from this measurement, and §8.2 explains why it degrades rather than plateauing.

## 8.2 Degradation Comes From the CPU Phase, Not the Waiting Phase

A scan is ~90% network wait and ~10% rule evaluation and parsing. Those 10% phases contend.

At 32 concurrent scans, thirty-two rule-evaluation phases compete for four cores, and each takes proportionally longer. The waiting phase does not care; the CPU phase does, and it is what pushes p95 past the thirty-second target.

Which means the correct concurrency figure depends on the *ratio*, not on the core count alone — and the ratio changes if a rule family gets more expensive. `PERFORMANCE_TESTING.md` §8.2's per-rule budgets are what keep the ratio stable.

## 8.3 Per-User Concurrency Prevents Monopolization

`../04_API/RATE_LIMITING.md` §8.1.

```python
def test_one_user_cannot_fill_the_worker_pool():
    heavy = enqueue_scans(user=heavy_user, count=100)
    normal = enqueue_scan(user=normal_user)

    assert wait_for_start(normal) < 60   # seconds
```

Without the cap, one user with a large quota enqueues a hundred scans and every other tenant queues behind them — correct per-user accounting, unacceptable service.

## 8.4 Queue Priority Does Not Substitute for a Concurrency Cap

`../08_SECURITY/RATE_LIMITING.md` §8.2: priority reorders a saturated queue rather than preventing saturation.

The load test confirms it: with priority alone and no concurrency cap, a normal user's scan starts sooner than without priority and still waits behind a saturated pool.

## 8.5 Report Workers Are Accounted Separately

PDF rendering is CPU-heavy — five seconds of Chromium per report, per `PERFORMANCE_TESTING.md` §10.5.

| Assertion |
|-----------|
| Report generation does not starve scan workers |
| Scan load does not starve report generation |
| Concurrent Chromium processes are bounded |
| Chromium memory is capped per process |
| A Chromium crash does not lose the report task |

A shared pool means a burst of report requests stops scanning entirely. `../10_DEPLOYMENT/CELERY.md` uses separate queues, and this verifies the separation is effective rather than nominal.

---

# 9. Database and Redis Stress

## 9.1 Database

| Assertion Under Load |
|----------------------|
| Connection pool saturation queues rather than erroring |
| Pool exhaustion produces `503`, never a hung request |
| Slow queries are logged with their plan |
| No query degrades to a sequential scan as data grows |
| Row-lock contention on quota counters does not deadlock |
| Transaction duration stays bounded |
| Replication lag stays bounded, if a replica exists |

## 9.2 Quota Lock Contention Is Measured, Not Only Correctness-Checked

`INTEGRATION_TESTING.md` §5.3 asserts the lock is correct. Here the question is what it costs.

```python
def test_quota_lock_contention_stays_bounded():
    results = run_concurrent_scan_requests(same_user=True, count=100)

    assert p95_latency(results) < 0.500
    assert deadlocks(results) == 0
```

A correct lock that serializes a hundred concurrent requests into a hundred sequential ones is correct and unusable. Measuring the contention cost is what distinguishes a lock from a bottleneck.

## 9.3 Redis

| Assertion Under Load |
|----------------------|
| Rate-limit script latency stays under 2 ms at p95 |
| Memory stays bounded — every key has a TTL |
| The denylist stays proportional to active sessions |
| The AI cache respects its eviction policy |
| Eviction does not remove denylist entries |
| Connection saturation queues rather than erroring |

## 9.4 Eviction Must Not Reach the Denylist

The Redis assertion that matters most, and the subtlest.

`../08_SECURITY/JWT.md` §9.6 makes the denylist an authentication dependency: a missed revocation check is an authentication bypass. If memory pressure evicted denylist entries, a revoked session would silently become valid again.

```python
def test_memory_pressure_does_not_evict_denylist_entries(redis):
    denylist_session(sid)
    fill_cache_until_eviction(redis)

    assert await redis.exists(f"jwt:denylist:sid:{sid}")
```

`../10_DEPLOYMENT/REDIS.md` configures separate logical databases with distinct eviction policies — `noeviction` for the denylist, `allkeys-lru` for the cache. This verifies the configuration is effective, and it is the kind of property that is correct on the day it is set and silently wrong after an infrastructure change.

---

# 10. Failure Mode Verification

## 10.1 Deliberate Failure Injection Under Load

| Injected | Expected |
|----------|----------|
| Redis unavailable | Rate limits fail open **and alert**; scan creation fails closed with `503` |
| Redis unavailable | Authenticated requests return `503` — the denylist fails closed |
| Database unavailable | `503` with no data loss; queued tasks retry |
| A worker killed mid-scan | The task re-queues; no duplicate findings |
| Storage unavailable | Report generation fails cleanly; the scan is unaffected |
| An AI provider unavailable | Reports generate without narrative |
| A slow scan target | The scan times out at the documented bound |
| A target returning a compression bomb | Rejected without exhausting worker memory |

## 10.2 Fail-Open Must Alert Under Load Too

`../08_SECURITY/RATE_LIMITING.md` §9.2: a silent fail-open is indistinguishable from having no rate limiting.

Asserting the alert fires under load matters because an alerting path that works in a quiet integration test can be swamped when thousands of requests each trigger the same event. The assertion includes that the alert is emitted once per window rather than once per request.

## 10.3 A Killed Worker Must Not Duplicate Findings

```python
def test_worker_kill_mid_scan_produces_no_duplicate_findings():
    scan = start_scan_async()
    wait_until_findings_partially_written(scan)
    kill_worker()

    result = wait_for_completion(scan)

    assert result.status in (ScanStatus.COMPLETED, ScanStatus.FAILED)
    assert no_duplicate_findings(result)
```

`../04_API/API_GUIDELINES.md` §12 and `../08_SECURITY/API_SECURITY.md` §9. `ADR-010`'s immutability means a duplicate finding cannot be cleaned up afterwards — there is no update or delete path — so preventing the duplicate is the only option.

## 10.4 A Slow Target Must Not Occupy a Worker Indefinitely

`../08_SECURITY/INPUT_VALIDATION.md` §6.10's timeouts, asserted under load.

A hostile target that accepts a connection and sends one byte per minute would otherwise hold a worker forever. At scale, a handful of such targets exhausts the pool — a denial of service against InspectWP delivered by the sites it scans.

---

# 11. Capacity Planning

## 11.1 What One Unit Supports

Measured, not estimated.

| Resource | Measured Capacity |
|----------|------------------|
| One API instance, 2 vCPU | 200 concurrent users at target latency |
| One scan worker, 2 vCPU | 16 concurrent scans |
| One report worker, 2 vCPU | 3 concurrent PDF renders |
| PostgreSQL, 4 vCPU | 200 connections; 8 API instances |
| Redis, 2 vCPU | Well beyond the API's needs |

## 11.2 Deriving Requirements From Demand

```
Target: 5,000 active accounts · 2 scans each per week
      │
      ▼
10,000 scans/week ≈ 60/hour average · assume 4× peak = 240/hour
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

## 11.3 Worker Requirements Are Modest, and That Is the Point

Three scan workers for five thousand accounts looks low until the reason is clear: `../04_API/RATE_LIMITING.md` §7.1's quotas bound total work, and `ADR-006`'s passive-only scanning means each scan is roughly fourteen requests rather than a full crawl.

`../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical constraint on respecting website resources turns out to be the constraint that keeps infrastructure cheap. Restraint toward the scanned site and restraint on our own compute are the same restraint.

## 11.4 The Binding Constraint Is Usually the Database

Not workers. `../10_DEPLOYMENT/SCALING.md` covers the progression: API instances scale horizontally and statelessly, workers scale horizontally, and PostgreSQL scales vertically until a read replica becomes necessary.

Load testing identifies which constraint binds first at a given scale, which is the input a capacity decision actually needs.

## 11.5 Results Are Recorded With Their Configuration

A capacity figure without the instance type, worker concurrency, connection pool size, and dataset size is not reproducible.

Every load test run commits its result alongside the full configuration, so a later comparison distinguishes a code regression from a configuration change.

---

# 12. Rules

| Rule |
|------|
| Load tests use fixtures with configurable delay, never live sites |
| Load tests run against staging, never production |
| Weekly, and before any infrastructure change |
| The user mix reflects the real journey, not a uniform distribution |
| Stress testing asserts the failure **mode**, not only the breaking point |
| Errors beyond `429` at stress level are failures |
| Spike testing asserts recovery to baseline, not only survival |
| Soak testing runs 4 hours and watches memory, pools, and TTLs |
| **The per-domain ceiling is asserted from the target's perspective** |
| Per-domain limits are asserted under sustained multi-account load |
| Queue release is asserted to re-check the per-domain limit |
| Plan-mixed load confirms no plan raises the ceiling |
| Worker concurrency turnover is measured, not assumed |
| Per-user concurrency is asserted to prevent pool monopolization |
| Report workers are accounted separately from scan workers |
| Quota lock contention cost is measured, not only correctness |
| **Memory pressure is asserted not to evict denylist entries** |
| Fail-open alerts are asserted to fire under load, deduplicated |
| A killed worker is asserted to produce no duplicate findings |
| A slow target is asserted not to occupy a worker indefinitely |
| Capacity figures are measured per unit, then derived |
| Every result is committed with its full configuration |

---

# 13. Summary

Load on InspectWP is not request throughput. The API is cheap — authenticate, authorize, enqueue, respond in milliseconds — while the real cost is asynchronous and heavy: a scan occupies a worker for tens of seconds, mostly waiting on a third-party website. So the load model is queue depth and worker occupancy, and one practical consequence is that worker concurrency can safely exceed core count, because roughly 90% of a scan is network wait.

The turnover measurement matters more than it appears to. Concurrency degrades between 16 and 24 not because of the waiting phase but because the ~10% CPU phase — rule evaluation and parsing — contends for cores. Which means the correct concurrency figure depends on the *ratio* of wait to compute, not on core count, and the ratio shifts if a rule family gets more expensive. The per-rule budgets in performance testing are what keep it stable.

The section that earns this document its place is the per-domain ceiling under sustained load, and two details make it worth more than the equivalent integration test. It is asserted **from the fixture target's perspective** rather than from an internal counter, because the commitment is about what the scanned website experiences — an internal counter reading two while the target observes six satisfies an assertion and violates the promise. And it runs long enough for scans to *complete*, which surfaces the failure mode a short test cannot: a ceiling enforced at request time but not at queue-release time holds for exactly as long as nothing finishes.

The subtlest assertion in the document concerns Redis eviction. The token denylist is an authentication dependency — a missed revocation check is a bypass — so if memory pressure evicted denylist entries, a revoked session would silently become valid again. Separate logical databases with `noeviction` for the denylist and `allkeys-lru` for the cache is the configuration, and this is the kind of property that is correct the day it is set and silently wrong after an infrastructure change nobody flagged as security-relevant.

Two failure-mode assertions exist because immutability removes the usual remedy. A worker killed mid-scan must not produce duplicate findings, because `ADR-010` means there is no update or delete path to clean them up afterwards — prevention is the only option. And a hostile target that trickles one byte per minute must not hold a worker indefinitely, since a handful of such targets would exhaust the pool: a denial of service against InspectWP delivered by the sites it scans.

Finally, capacity turns out to be modest — roughly three scan workers for five thousand accounts — and the reason is worth noting. Quotas bound total work and passive-only scanning means fourteen requests rather than a full crawl. The ethical constraint on respecting a scanned website's resources is the same constraint that keeps InspectWP's own infrastructure cheap.

---

# 14. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `INTEGRATION_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `SECURITY_TESTING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/PAGINATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/JWT.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../10_DEPLOYMENT/SCALING.md`
- `../10_DEPLOYMENT/CELERY.md`
- `../10_DEPLOYMENT/REDIS.md`
- `../10_DEPLOYMENT/MONITORING.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Load Testing specification |
