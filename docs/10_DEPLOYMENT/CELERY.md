# InspectWP - Celery Deployment

**Project:** InspectWP  
**Document:** Worker Deployment and Task Execution  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../09_TESTING/LOAD_TESTING.md` §3.1 establishes the fact that shapes this document: InspectWP's load is not request throughput. The API responds in milliseconds; the work is asynchronous and heavy, and a scan occupies a worker for tens of seconds while mostly waiting on a third-party website.

So the worker tier is where capacity, cost, and — critically — the platform's outbound behaviour toward scanned websites all live. Three properties specified elsewhere become configuration here:

- **`worker-beat` must be exactly one instance.** Two schedulers produce duplicate scheduled scans, doubling outbound traffic to customer websites. `ARCHITECTURE.md` §3.2 names it; §7.3 here is where it is enforced.
- **Scan and report workers must not share a pool.** `../09_TESTING/LOAD_TESTING.md` §8.5 asserts the separation is effective rather than nominal, because a burst of PDF renders would otherwise stop scanning entirely.
- **Workers drain rather than terminate.** `ADR-010`'s immutability means a duplicate finding cannot be cleaned up afterwards, so preventing the duplicate is the only option.

---

# 2. Scope

## In Scope

- Worker topology
- Queue definitions and routing
- Concurrency configuration and its derivation
- Prefetch and acknowledgement
- Retry strategy
- Scheduled tasks
- Graceful shutdown and draining
- Failure recovery
- Monitoring
- Queue priorities

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Broker deployment | `REDIS.md` |
| Container definitions | `DOCKER_COMPOSE.md` §6.10 |
| Scanner execution logic | `../02_SCANNER/RULE_ENGINE.md` |
| Report generation | `../07_REPORTS/REPORT_ENGINE.md` |
| Capacity planning | `SCALING.md` §6 |

---

# 3. Topology

## 3.1 Three Worker Types

```
┌──────────────────────────────────────────────────────────────┐
│ worker-scan          ×2 · concurrency 16 · queues: scans,     │
│                                                     default    │
│ Profile: I/O-bound · ~90% network wait                        │
│ Network: data + worker (egress 80/443, public only)           │
├──────────────────────────────────────────────────────────────┤
│ worker-report        ×1 · concurrency 3 · queue: reports       │
│ Profile: CPU-bound · Chromium ~5 s per render                 │
│ Network: data + worker-report (NO egress except storage)      │
├──────────────────────────────────────────────────────────────┤
│ worker-beat          ×1 ── MUST REMAIN 1 ──                    │
│ Profile: scheduler only · dispatches, executes nothing        │
│ Network: data + worker                                        │
└──────────────────────────────────────────────────────────────┘
```

## 3.2 Separation Is Not Optional

| Consequence of a Shared Pool |
|------------------------------|
| A burst of report requests occupies every worker; scanning stops |
| A slow scan target delays report generation |
| Concurrency cannot be tuned for two different profiles |
| A Chromium memory leak affects scan capacity |
| A report worker's `SYS_ADMIN` capability would extend to scanning |

The last is the security consequence. `DOCKER_COMPOSE.md` §5.4 grants `worker-report` a capability that scan workers do not need, and a shared image and pool would extend it to the container that processes the most hostile input.

## 3.3 Beat Dispatches and Never Executes

`worker-beat` runs with no queues consumed. It only publishes scheduled task messages.

That keeps the scheduler responsive regardless of worker load, and it means a scheduling delay is never caused by task execution — which makes the two failure modes distinguishable in `MONITORING.md` §9.

---

# 4. Queues

## 4.1 Definitions

| Queue | Consumed By | Task Types |
|-------|-------------|-----------|
| `scans` | `worker-scan` | Scan execution, verification checks |
| `reports` | `worker-report` | Report rendering |
| `default` | `worker-scan` | Email, AI narrative, webhooks, maintenance |
| `beat` | — | Publish-only |

## 4.2 Routing Is Explicit Per Task

```python
task_routes = {
    "backend.tasks.scan.*":         {"queue": "scans"},
    "backend.tasks.verification.*": {"queue": "scans"},
    "backend.tasks.report.*":       {"queue": "reports"},
    "backend.tasks.ai.*":           {"queue": "default"},
    "backend.tasks.email.*":        {"queue": "default"},
    "backend.tasks.webhook.*":      {"queue": "default"},
    "backend.tasks.maintenance.*":  {"queue": "default"},
}
task_default_queue = "default"
```

## 4.3 An Unrouted Task Is a Configuration Error, Not a Default

`task_default_queue` exists as a safety net and a task landing there is logged at `WARNING`.

A new report-rendering task that fell through to `default` would run on a scan worker without Chromium — failing at import time, which is loud. A new scan-adjacent task falling through would run on a scan worker and work correctly while being invisible to queue-depth monitoring for `scans`.

The second is the dangerous case, so the warning exists to catch it.

## 4.4 AI Narrative Runs on `default`, Not `scans`

An AI call takes up to 60 seconds — `ENVIRONMENT_VARIABLES.md` §6.10 — and is pure network wait.

Placing it on `scans` would let AI latency consume scan slots. On `default` it shares capacity with email and webhooks, all of which are short and I/O-bound.

`../06_AI/AI_ARCHITECTURE.md` §5 places provider clients in the worker layer, and this is which worker.

## 4.5 Verification Checks Share the `scans` Queue

`../04_API/websites.md` §8 verification makes outbound HTTP requests to a customer's website — the same profile as a scan, and subject to the same egress restrictions.

Sharing the queue means both are counted by the same per-domain accounting in `../08_SECURITY/RATE_LIMITING.md` §7, which is correct: a verification check is outbound traffic to a third party too.

---

# 5. Concurrency

## 5.1 Values

| Worker | Concurrency | Pool | Derivation |
|--------|------------:|------|------------|
| `worker-scan` | 16 | prefork | Measured — §5.2 |
| `worker-report` | 3 | prefork | Memory-bound — §5.4 |
| `worker-beat` | 1 | — | Scheduler |

## 5.2 Sixteen Comes From Measurement, Not Arithmetic

`../09_TESTING/LOAD_TESTING.md` §8.1:

| Concurrency | Scan p95 | CPU | Verdict |
|------------:|---------:|----:|---------|
| 8 | 27 s | 45% | Under-utilized |
| 16 | 29 s | 75% | **Operating point** |
| 24 | 38 s | 92% | Degrading |
| 32 | 61 s | 99% | Saturated |

The thirty-second target in `../09_TESTING/PERFORMANCE_TESTING.md` §4 is met at 16 and missed at 24.

## 5.3 Degradation Comes From the CPU Phase

`../09_TESTING/LOAD_TESTING.md` §8.2. A scan is roughly 90% network wait and 10% rule evaluation and parsing, and the 10% phases contend for cores.

At 32 concurrent scans, thirty-two rule-evaluation phases compete for available cores, and each takes proportionally longer. The waiting phase does not care; the CPU phase does.

**So the correct figure depends on the wait-to-compute ratio, not on core count.** If a rule family becomes more expensive, the ratio shifts and 16 may no longer be right — which is why `../09_TESTING/PERFORMANCE_TESTING.md` §8.2's per-rule budgets exist and why this figure is re-measured when they change.

## 5.4 Report Concurrency Is Memory-Bound

Three, because each Chromium process consumes substantial memory and the container limit is 4 GB — `ARCHITECTURE.md` §8.5.

`../09_TESTING/PERFORMANCE_TESTING.md` §10.5 measures a PDF render at 5 seconds p95, so three concurrent renders produce roughly 36 reports per minute of capacity. `../09_TESTING/LOAD_TESTING.md` §11.1 measures the same figure independently.

## 5.5 The Prefork Pool, Not gevent or eventlet

An event-loop pool would allow far higher concurrency for I/O-bound work.

| Consideration | prefork | gevent |
|--------------|---------|--------|
| Concurrency ceiling | Process-bound | Very high |
| Monkey-patching required | No | Yes |
| CPU phase isolation | Per process | Shared loop |
| Chromium compatibility | Yes | Problematic |
| Debugging | Straightforward | Harder |

Prefork is chosen because the CPU phase in §5.3 is real: a shared event loop would let one rule's parsing block every other scan on that worker. Process isolation means the contention is scheduled by the kernel rather than by cooperative yielding — and a rule that blocks does not stall fifteen siblings.

`SCALING.md` §6.3 records gevent as an option if the ratio shifts further toward pure I/O.

## 5.6 `--max-tasks-per-child` Bounds Memory Growth

| Worker | Value |
|--------|------:|
| `worker-scan` | 200 |
| `worker-report` | 50 |

A child process is recycled after that many tasks.

`DOCKER.md` §6.3: a renderer processing hostile content is a plausible source of a memory leak, and `../09_TESTING/LOAD_TESTING.md` §4.2's four-hour soak test is how one is found. Recycling bounds the consequence without requiring the leak to be located first.

Stated as a mitigation rather than a fix.

---

# 6. Prefetch and Acknowledgement

## 6.1 Settings

```python
worker_prefetch_multiplier = 1
task_acks_late = True
task_reject_on_worker_lost = True
task_track_started = True
broker_connection_retry_on_startup = True
result_expires = 3600
```

## 6.2 `prefetch_multiplier = 1` Is Required for Long Tasks

Celery's default prefetch reserves several messages per worker process.

For tasks lasting tens of seconds that is actively harmful:

| Consequence of Prefetching |
|---------------------------|
| A worker holds tasks it has not started, blocking a free worker |
| A worker restart re-queues all reserved tasks, not just the running one |
| Queue depth understates true backlog |
| Per-domain accounting sees a scan as queued when a worker has already claimed it |

The last matters most. `../08_SECURITY/RATE_LIMITING.md` §7's per-domain ceiling is checked at scheduling, and a prefetched-but-unstarted task confuses the accounting between "queued" and "running".

## 6.3 `acks_late` Means a Task Is Acknowledged on Completion

By default Celery acknowledges on receipt. With `acks_late`, acknowledgement happens after the task returns.

So a worker killed mid-task leaves the message unacknowledged, and the broker redelivers it. Without this, a killed worker loses the task silently.

## 6.4 `acks_late` Requires Idempotent Tasks

The trade `acks_late` creates: a task that completed its work but crashed before acknowledging will be redelivered and run again.

`../09_TESTING/LOAD_TESTING.md` §10.3 asserts that a worker killed mid-scan produces no duplicate findings, and `ADR-010`'s immutability is why that assertion matters — there is no update or delete path to clean up a duplicate.

Tasks achieve this by checking current state before writing: a scan task that finds its session already `completed` exits without rewriting findings.

## 6.5 `reject_on_worker_lost` Completes the Guarantee

Without it, a message whose worker died is acknowledged as failed rather than redelivered.

With `acks_late` alone, a `SIGKILL` mid-task can still lose the message depending on broker state. Both settings together mean an interrupted task is retried.

## 6.6 Task Arguments Are Identifiers Only

`../09_TESTING/INTEGRATION_TESTING.md` §7.3 asserts it over every registered task.

```python
# Correct
scan_website.delay(website_id=str(website.id))

# Wrong
scan_website.delay(website=website)
```

A serialized ORM object is a snapshot taken before the transaction committed. Passing an identifier means the worker re-reads current state — which is also what makes §6.4's idempotency check possible.

## 6.7 Enqueue Happens After Commit

`ARCHITECTURE.md` §5.5 and `../09_TESTING/INTEGRATION_TESTING.md` §5.8, which asserts it by simulating a transaction failure.

Enqueueing inside the transaction lets a worker pick up a task referring to a rolled-back row. The worker then fails on a missing record, and the cause is invisible from the worker's logs — a rare, non-deterministic, near-undiagnosable defect.

---

# 7. Scheduled Tasks

## 7.1 The Schedule

| Task | Frequency | Purpose |
|------|-----------|---------|
| `scan.run_scheduled` | Every 15 min | Dispatch due monitoring scans |
| `maintenance.expire_share_links` | Hourly | Mark expired share links |
| `maintenance.prune_idempotency` | Hourly | Remove expired records |
| `maintenance.verify_audit_chain` | Hourly | Recent-window chain check |
| `maintenance.verify_audit_chain_full` | Daily 03:00 | Full chain verification |
| `maintenance.record_audit_chain_head` | Daily 03:30 | External head record |
| `maintenance.truncate_full_ips` | Daily 04:00 | 90-day IP truncation |
| `maintenance.retention_deletion` | Daily 04:30 | Retention-based deletion |
| `maintenance.complete_pending_deletions` | Daily 05:00 | Grace period expiry |
| `maintenance.notify_dormant_accounts` | Weekly | 24-month notification |
| `maintenance.certificate_expiry_check` | Daily | Independent of renewal |
| `maintenance.vacuum_analyze_hint` | Weekly | Statistics refresh |

## 7.2 Four Tasks Implement Security Controls

| Task | Control |
|------|---------|
| `verify_audit_chain` | `../08_SECURITY/AUDIT_LOGGING.md` §8.4 |
| `record_audit_chain_head` | `../08_SECURITY/AUDIT_LOGGING.md` §8.5 |
| `truncate_full_ips` | `../08_SECURITY/AUDIT_LOGGING.md` §7.3 |
| `certificate_expiry_check` | `../08_SECURITY/ENCRYPTION.md` §9.2 |

`record_audit_chain_head` is the one whose absence would be least noticed and most consequential: without an externally recorded head, an attacker with database control could rewrite every audit record and recompute a consistent chain, and hourly verification would find nothing wrong.

## 7.3 `worker-beat` Must Be Exactly One Instance

`ARCHITECTURE.md` §3.2, `DOCKER_COMPOSE.md` §6.11, `SCALING.md` §6.4.

Two beat schedulers each dispatch `scan.run_scheduled` every fifteen minutes. Every scheduled scan runs twice, which doubles outbound requests to customer websites.

That is a **T5** amplification — `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.5 — introduced by a scaling action rather than by an attacker. The per-domain ceiling in `../08_SECURITY/RATE_LIMITING.md` §7 would absorb it, which means the platform would not obviously break; it would just do twice the work and queue the excess.

A failure that does not announce itself is why this is stated in four documents.

## 7.4 The Schedule Is Persisted

Beat stores its last-run state in the database rather than in a local file.

A beat restart otherwise either re-dispatches recently-run tasks or skips a window, depending on the scheduler's default. Persisted state means a restart resumes correctly.

## 7.5 Scheduled Scans Respect Every Limit

`scan.run_scheduled` dispatches through the same path as a user-initiated scan.

| Check Applied |
|---------------|
| Quota — `../04_API/RATE_LIMITING.md` §7 |
| Per-user concurrency |
| **Per-domain concurrency and rate** |
| Website verification status |
| Account state |

A scheduled scan bypassing the per-domain ceiling would make monitoring the mechanism by which the ethical commitment breaks — which is why dispatch goes through the scheduling service rather than enqueueing directly.

## 7.6 Maintenance Tasks Log Their Effect

Each records what it did: how many share links expired, how many records were deleted, how many IPs truncated.

`../08_SECURITY/AUDIT_LOGGING.md` §9.2 requires retention deletion to be audited, because otherwise the audit stream's own boundary is unexplained — an investigator finding no records before a date cannot distinguish retention from deletion.

---

# 8. Retry Strategy

## 8.1 Per Task Class

| Task | Retries | Backoff | Jitter |
|------|--------:|---------|:------:|
| Scan execution | 2 | 60 s, 300 s | Yes |
| Verification check | 3 | 30 s, 120 s, 600 s | Yes |
| AI narrative | 3 | 5 s, 20 s, 60 s | Yes |
| Report render | 2 | 30 s, 120 s | Yes |
| Storage upload | 5 | 2 s exponential | Yes |
| Email | 5 | 60 s exponential | Yes |
| Webhook delivery | 5 | Exponential to 6 h | Yes |
| Maintenance | 1 | 300 s | Yes |

## 8.2 Scan Retries Are Deliberately Few

Two, with long backoff.

A retry means additional outbound requests to a website InspectWP does not own. `../00_OVERVIEW/00_PROJECT_VISION.md` §13's commitment to respecting website availability means an aggressive retry policy would be the platform behaving badly toward a target that is already struggling.

If a site is unreachable twice with five minutes between attempts, the correct outcome is a failed scan with a clear reason — not a third attempt.

## 8.3 Not Every Failure Retries

```python
NON_RETRYABLE = (
    WebsiteNotVerified,      # will not become verified by retrying
    TargetNowPrivate,        # a security decision, not a transient fault
    BlockedUrlTarget,        # same
    QuotaExceeded,           # a business state
    ScanAlreadyRunning,      # a concurrency state
)
```

`TargetNowPrivate` is the important entry. `../08_SECURITY/INPUT_VALIDATION.md` §6.6's scan-time re-validation rejects a target that resolved into private space.

Retrying would mean re-attempting a connection the SSRF defence just refused — and under DNS rebinding, a retry is precisely the second attempt an attacker wants. So it fails permanently and emits the `scan.target_now_private` audit event that `../08_SECURITY/AUDIT_LOGGING.md` §10.2 alerts on for any occurrence.

## 8.4 Jitter Prevents Synchronized Retries

Without jitter, fifty tasks failing simultaneously — during a brief Redis outage, say — all retry at the same instant.

That produces a thundering herd against a service that has just recovered. Jitter spreads them.

## 8.5 Webhook Retries Extend to Six Hours

`../04_API/WEBHOOKS.md` §8. A subscriber's endpoint may be briefly down, and dropping a delivery after five minutes would be unhelpful.

Repeated failures disable the subscription — `../08_SECURITY/INPUT_VALIDATION.md` §9.2 — because an endpoint failing for six hours is misconfigured, and retrying forever makes InspectWP a retry amplifier pointed at someone's server.

## 8.6 Rule Failures Are Not Task Failures

`../02_SCANNER/RULE_ENGINE.md` §17. A rule raising an exception is recorded as a rule failure and the scan continues.

So a scan with one broken rule completes with `COMPLETED_WITH_ERRORS` rather than retrying the whole scan — which would repeat every successful rule's outbound requests to obtain one rule's result.

`../09_TESTING/UNIT_TESTING.md` §5.7 asserts the isolation at engine level.

---

# 9. Graceful Shutdown

## 9.1 The Sequence

```
SIGTERM received
      │
      ▼
Stop consuming new messages
      │
      ▼
Finish in-flight tasks
      │  worker-scan:   up to 180 s   DOCKER_COMPOSE.md §6.12
      │  worker-report: up to 120 s
      ▼
Acknowledge completed tasks
      │
      ▼
Close the broker connection
      │
      ▼
Exit 0
      │
      ▼  (if the grace period expires)
SIGKILL — unacknowledged tasks are redelivered
```

## 9.2 The Grace Period Exceeds the Task Timeout

Scan workers get 180 seconds against a 120-second scan timeout — `ENVIRONMENT_VARIABLES.md` §6.8.

If the grace period were shorter, a deployment would `SIGKILL` in-flight scans. `acks_late` means they would be redelivered, and §6.4's idempotency check would prevent duplicate findings — but draining avoids the situation entirely, and `ADR-010` means a duplicate could not be cleaned up if the check ever failed.

## 9.3 Worker Updates Are `stop-first`

`DOCKER_COMPOSE.md` §12.2. A draining worker finishes before its replacement starts.

`start-first` would briefly double worker concurrency, which would exceed the measured turnover in §5.2 and could push scan p95 past target — and it would momentarily increase concurrent outbound requests, which the per-domain limits would then absorb.

The API uses `start-first` for the opposite reason: capacity must not dip.

## 9.4 A Drain Is Slower Than a Restart, Deliberately

Three minutes per scan worker replica. `ARCHITECTURE.md` §10.3 accepts it.

The alternative saves two minutes of deployment time and risks duplicate work against a customer's website.

---

# 10. Failure Recovery

## 10.1 Failure Modes

| Failure | Behaviour | Recovery |
|---------|-----------|----------|
| Task raises a retryable error | Retried with backoff | Automatic |
| Task raises a non-retryable error | Marked failed, reason recorded | None needed |
| Worker process crashes | Task redelivered — `acks_late` | Automatic |
| Worker container dies | Restarted; tasks redelivered | Automatic |
| Broker unavailable | Enqueue returns `503`; workers retry connection | Automatic |
| **Broker data lost** | **Queued tasks lost** | §10.3 |
| Beat down | Scheduled tasks not dispatched | Restart; §10.4 |
| Chromium crash | Report task retried | Automatic |
| A poison-pill task | Retries exhaust; marked failed | `MONITORING.md` §9 |

## 10.2 Broker Unavailability Fails Closed for Enqueue

`../08_SECURITY/RATE_LIMITING.md` §9.3. Scan creation returns `503 service_temporarily_unavailable` rather than proceeding without a queue.

Scans are asynchronous, so a delay is tolerable. Proceeding without the per-domain check — which lives in Redis — would direct unbounded traffic at a third party during an outage nobody is watching.

## 10.3 Lost Queued Tasks Are Reconciled From the Database

`REDIS.md` §7.2 does not back up Redis, so a broker data loss loses queued messages.

Recovery is reconciliation rather than replay:

```
Broker data lost
      │
      ▼
Find scan_sessions in state 'queued' with no running worker
      │
      ▼
Re-dispatch through the scheduling service
      │  quota · concurrency · PER-DOMAIN limits re-applied
      ▼
Findings that were partially written are handled by idempotency
```

The database is the authority on what should be running, which is why task arguments are identifiers — §6.6 — and why enqueue happens after commit — §6.7. Those two decisions are what make reconciliation possible.

## 10.4 Beat Downtime Delays Rather Than Loses

`scan.run_scheduled` dispatches scans whose next-run time has passed. A missed fifteen-minute window is caught up on the next run.

Beat does not attempt to run every missed occurrence — a four-hour outage would otherwise dispatch sixteen windows at once, producing a traffic burst against customer websites that the per-domain ceiling would have to absorb.

One catch-up dispatch, not sixteen.

## 10.5 A Poison-Pill Task Cannot Block a Queue Indefinitely

`../09_TESTING/INTEGRATION_TESTING.md` §7.4 asserts it.

A task that consistently crashes its worker would, with `acks_late` and redelivery, be picked up repeatedly. Retry limits bound it: after the configured retries the task is marked failed and not redelivered.

Without retry limits this is an availability defect delivered by a single malformed message.

## 10.6 A Slow Target Cannot Hold a Worker Indefinitely

`../09_TESTING/LOAD_TESTING.md` §10.4 and `../08_SECURITY/INPUT_VALIDATION.md` §6.10.

A hostile target accepting a connection and sending one byte per minute would otherwise hold a worker forever. At scale, a handful of such targets exhausts the pool — a denial of service against InspectWP delivered by the sites it scans.

Connect and read timeouts, plus a hard task time limit, bound it:

```python
task_time_limit = 180        # SIGKILL the child
task_soft_time_limit = 150   # raise SoftTimeLimitExceeded first
```

The soft limit lets the task record a failure reason before the hard limit terminates it, which is the difference between a scan that failed with `timeout` and one that vanished.

---

# 11. Monitoring

| Signal | Alert |
|--------|-------|
| Queue depth, `scans` | >100 sustained 15 min |
| Queue depth, `reports` | >50 sustained 15 min |
| Queue depth, `default` | >200 sustained 15 min |
| Oldest queued message age | >30 min |
| Active worker count | Below expected |
| **Beat heartbeat** | **Missing >20 min** |
| Task failure rate | >5% over 15 min |
| Retry rate | Above baseline |
| Task duration p95, per type | Above target |
| Worker memory per process | >80% of limit |
| Child process recycle rate | Above expected |
| Prefetched-but-unstarted count | >0 sustained |
| Non-retryable failure rate | Spike |
| `target_now_private` occurrences | **Any** |
| Poison-pill detections | Any |

## 11.1 Beat Heartbeat Is the Highest-Value Signal Here

A beat outage is silent. Scheduled scans simply do not happen, and nothing errors.

`MONITORING.md` §9 alerts on a missing heartbeat after twenty minutes — slightly over one dispatch interval. A customer whose monitoring scans stopped for a day would otherwise discover it themselves, which is the worst way for it to surface.

## 11.2 Queue Depth Alone Is Insufficient

`../08_SECURITY/RATE_LIMITING.md` §7.5 queues scans that exceed the per-domain ceiling, so a deep `scans` queue may be entirely correct — a coordinated-targeting scenario produces exactly that.

Oldest-message age distinguishes them. A deep queue draining steadily is per-domain limiting working; a deep queue with a thirty-minute-old head is a capacity problem.

## 11.3 `target_now_private` Alerts on Any Occurrence

`../08_SECURITY/AUDIT_LOGGING.md` §10.2. It means a target that validated at registration resolved into private space at scan time — either a legitimate infrastructure change or an active DNS rebinding attempt, indistinguishable at detection.

§8.3 makes it non-retryable, so it appears once per scan rather than three times.

## 11.4 Prefetched-But-Unstarted Should Be Zero

With `prefetch_multiplier = 1`, a worker holds at most one unstarted message per process, briefly.

A sustained non-zero count means the setting is not applied — which `§6.2` explains would understate queue depth and confuse per-domain accounting.

---

# 12. Queue Priorities

## 12.1 Priority Within a Queue, Not Between Queues

Redis supports priority via separate keys per level. Celery exposes it per queue.

| Task | Priority |
|------|---------:|
| Verification check | 9 |
| User-initiated scan | 7 |
| Scheduled scan | 5 |
| AI narrative | 5 |
| Report render | 5 |
| Email | 8 |
| Webhook delivery | 3 |
| Maintenance | 1 |

## 12.2 Verification Outranks Scanning

A user waiting on a verification check is blocked from doing anything — `../04_API/websites.md` §8.1 gates production scanning on verification.

A scan is asynchronous and the user expects to wait. Verification is a short request the user is watching, so it goes first.

## 12.3 User-Initiated Scans Outrank Scheduled Ones

A user who just clicked scan is waiting. A scheduled scan has no observer.

Both are subject to the same per-domain ceiling, so priority reorders within the allowance rather than expanding it.

## 12.4 Priority Does Not Substitute for a Concurrency Cap

`../08_SECURITY/RATE_LIMITING.md` §8.2 and `../09_TESTING/LOAD_TESTING.md` §8.4.

Priority reorders a saturated queue rather than preventing saturation. `../04_API/RATE_LIMITING.md` §8.1's per-user concurrency cap is what stops one tenant filling the pool; priority only decides the order of what is already waiting.

The load test confirms it: with priority alone and no concurrency cap, a normal user's scan starts sooner than without priority and still waits behind a saturated pool.

## 12.5 Maintenance Is Lowest and That Is Correct

Retention deletion, chain verification, and IP truncation are not urgent to the minute.

The exception is `record_audit_chain_head` — §7.2 notes its absence would be the least noticed and most consequential. It runs on a daily schedule with a large window, so low priority does not risk it being skipped, and `MONITORING.md` §9 alerts if it does not complete.

---

# 13. Rules

| Rule |
|------|
| Three worker types with separate pools and networks |
| **`worker-beat` runs as exactly one instance** |
| Beat dispatches and consumes no queues |
| Task routing is explicit; an unrouted task logs a warning |
| AI narrative runs on `default`, not `scans` |
| Verification shares the `scans` queue and its per-domain accounting |
| Scan concurrency comes from measurement and is re-measured when rule costs change |
| The prefork pool is used, not an event-loop pool |
| Child processes recycle to bound memory growth |
| `prefetch_multiplier = 1` |
| `acks_late` and `reject_on_worker_lost` are both set |
| Tasks are idempotent; they check current state before writing |
| Task arguments are identifiers only |
| Enqueue happens after commit |
| Beat schedule state is persisted |
| Scheduled scans pass through the full scheduling path, including per-domain limits |
| Beat catch-up dispatches once, never every missed window |
| Maintenance tasks log their effect |
| Scan retries are few with long backoff |
| Security-decision failures are non-retryable |
| All retries use jitter |
| Rule failures do not fail the task |
| Grace periods exceed task timeouts |
| Worker updates are `stop-first` |
| Broker unavailability fails closed for enqueue |
| Lost queued tasks are reconciled from the database |
| Retry limits bound poison-pill tasks |
| Soft time limits precede hard limits so a reason is recorded |
| Beat heartbeat is monitored |
| Queue depth is interpreted alongside oldest-message age |
| Priority reorders; it never substitutes for a concurrency cap |

---

# 14. Summary

The worker tier is where InspectWP's real load lives, and three configuration facts carry disproportionate weight. **`worker-beat` must remain a single instance**, because two schedulers dispatch every scheduled scan twice — doubling outbound requests to customer websites. That failure does not announce itself: the per-domain ceiling absorbs the excess, so the platform appears healthy while doing twice the work, which is why the constraint is stated in four separate documents.

**Scan and report workers must not share a pool.** Beyond the obvious capacity argument, the report worker holds a `SYS_ADMIN` capability that Chromium's sandbox requires — and a shared pool would extend that capability to the container processing the most hostile input on the platform.

**Workers drain rather than terminate**, with a grace period exceeding the task timeout. `acks_late` plus `reject_on_worker_lost` means an interrupted task is redelivered, and tasks are idempotent so redelivery is safe. But draining avoids the situation, and immutability means a duplicate finding could never be cleaned up if the idempotency check ever failed.

Two settings are non-obvious and load-bearing. `prefetch_multiplier = 1` matters because a prefetched-but-unstarted task confuses the per-domain accounting between "queued" and "running" — beyond the usual arguments about queue depth and re-queueing. And the prefork pool is chosen over gevent specifically because a scan's 10% CPU phase is real: on a shared event loop, one rule's parsing would block every other scan on that worker, whereas process isolation lets the kernel schedule the contention.

The retry policy is shaped by outbound restraint rather than by reliability engineering. Scans retry twice with long backoff, because a retry means more requests to a site that is already struggling. And `TargetNowPrivate` is explicitly non-retryable — retrying would re-attempt a connection the SSRF defence just refused, and under DNS rebinding a retry is exactly the second attempt an attacker wants.

Two recovery behaviours depend on decisions made elsewhere. Lost queued tasks are reconciled from the database rather than replayed, which works only because task arguments are identifiers and enqueue happens after commit. And beat catch-up dispatches **once** rather than every missed window — a four-hour outage would otherwise release sixteen windows simultaneously, producing a traffic burst against customer websites for the per-domain ceiling to absorb.

Finally, queue depth alone is not a capacity signal here. A deep `scans` queue may be per-domain limiting working exactly as designed under coordinated targeting. Oldest-message age is what distinguishes correct queueing from a genuine backlog.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `REDIS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/websites.md`
- `../04_API/WEBHOOKS.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/ENCRYPTION.md`
- `../09_TESTING/UNIT_TESTING.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Celery Deployment specification |
