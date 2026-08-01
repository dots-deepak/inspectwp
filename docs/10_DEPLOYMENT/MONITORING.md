# InspectWP - Monitoring

**Project:** InspectWP  
**Document:** Monitoring and Alerting  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`README.md` §2.4 places monitoring before scaling in the reading order, because a capacity decision made without measurement is a guess.

This document specifies health checks, uptime monitoring, the alert catalogue, escalation, and SLA measurement. `OBSERVABILITY.md` covers metrics, tracing, and dashboards — the distinction being that this document is about **what wakes someone up**, and that one is about what they look at once awake.

Three signals here are unusual for a SaaS platform and matter more than the conventional ones:

- **Redis unavailability is an authentication outage**, not a cache degradation — `ARCHITECTURE.md` §9.4. It pages at database severity.
- **The Celery beat heartbeat** is silent when it fails. Scheduled scans simply stop, nothing errors, and a customer discovers it themselves.
- **Many accounts registering one domain** is the earliest warning of coordinated targeting, and it appears *before* any scan runs — `../08_SECURITY/RATE_LIMITING.md` §11.2.

---

# 2. Scope

## In Scope

- Health check endpoints
- Uptime and external monitoring
- The alert catalogue
- Alert severity and escalation
- Infrastructure monitoring
- Queue and worker monitoring
- Database and Redis monitoring
- Security signal monitoring
- SLA measurement
- Silent failure detection

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Metrics, tracing, dashboards | `OBSERVABILITY.md` |
| Log format and shipping | `LOGGING.md` |
| Audit event definitions | `../08_SECURITY/AUDIT_LOGGING.md` |
| Incident procedure | `../08_SECURITY/INCIDENT_RESPONSE.md` |
| Capacity decisions | `SCALING.md` |

---

# 3. Principles

## 3.1 Alert on Symptoms, Not on Causes

An alert should describe something a user experiences or something that will shortly affect them.

| Alert on | Rather than |
|----------|-------------|
| API error rate above 1% | CPU above 80% |
| Scan queue head older than 30 min | Worker count changed |
| Certificate expires in 7 days | Renewal job exited non-zero |

High CPU with acceptable latency is not a problem. Acceptable CPU with unacceptable latency is. `OBSERVABILITY.md` §4's metrics exist to explain a symptom once alerted, not to generate alerts themselves.

## 3.2 Every Alert Must Be Actionable

An alert nobody can act on trains people to ignore alerts.

Each entry in §5 has a documented response — a runbook step, an investigation path, or an escalation. Anything without one is a dashboard metric, not an alert.

## 3.3 Monitor Observable State, Not Process Success

The pattern `HTTPS.md` §6.1 establishes and this document generalizes.

| Monitor | Rather than |
|---------|-------------|
| The served certificate's expiry | The renewal job's exit code |
| Log lines arriving at the aggregator | The shipping agent's process |
| The beat heartbeat | Beat's container status |
| WAL segments in the archive | The archive command's return value |

Each pair has a case where the process succeeds and the outcome does not. §11 collects them, because those are the failures that produce no error anywhere.

## 3.4 Some Correct Behaviour Looks Like a Problem

`../08_SECURITY/RATE_LIMITING.md` §7.5 queues scans exceeding the per-domain ceiling, so a deep `scans` queue may be the platform working exactly as designed under coordinated targeting.

`../09_TESTING/LOAD_TESTING.md` §11.2's distinction: queue depth alone is insufficient, and oldest-message age is what separates correct queueing from a genuine backlog. §7.2 applies it.

## 3.5 A Missing Signal Is a Signal

An alert that stops firing is indistinguishable from nothing going wrong.

§11.3 monitors the monitoring: heartbeats from the collection pipeline, and an absence check on signals that should appear regularly.

---

# 4. Health Checks

## 4.1 Two Kinds

| Kind | Purpose | Consequence of Failure |
|------|---------|-----------------------|
| **Liveness** | Is the process responsive? | Container restart |
| **Readiness** | Can it serve traffic? | Removed from load balancing |

## 4.2 Endpoints

| Endpoint | Checks | Authenticated |
|----------|--------|:-------------:|
| `GET /health` | Process, database, Redis | No |
| `GET /health/live` | Process only | No |
| `GET /health/ready` | Dependencies | No |
| `GET /api/health` (frontend) | Process, API reachability | No |

## 4.3 The Distinction Prevents Restart Loops

`GET /health/live` checks only that the process responds. `GET /health/ready` checks dependencies.

If the container health check verified dependencies, a database outage would restart every API container repeatedly — turning a recoverable dependency failure into a cascading one. `DOCKER.md` §10.3 uses `/health` for the container check with a start period; §4.4 explains why that is acceptable here.

## 4.4 The Container Check Verifies Dependencies Deliberately

`DOCKER.md` §10.3. A container that is running but cannot reach PostgreSQL is not healthy, and Nginx should route around it.

The restart-loop risk is bounded by `--start-period` and by the fact that PostgreSQL and Redis are `depends_on` conditions — `DOCKER_COMPOSE.md` §8.1 — so the API does not start until they are healthy.

A prolonged database outage does restart API containers. That is noisy and it is not harmful, because they restart into a state that immediately fails readiness rather than serving errors.

## 4.5 Health Responses Report Presence, Never Values

`../08_SECURITY/SECRETS_MANAGEMENT.md` §9.1:

```json
{
  "status": "healthy",
  "version": "a3f7b91",
  "database": { "status": "up", "latency_ms": 3 },
  "redis": { "status": "up", "latency_ms": 1 },
  "ai_provider": { "status": "up", "provider": "ollama", "configured": true }
}
```

`"configured": true` answers whether a key is set. The key never appears, and neither does its length or a prefix — the endpoint is unauthenticated and frequently scraped, which makes it a plausible disclosure surface.

## 4.6 Health Checks Do Not Exercise Business Work

`DOCKER.md` §10.6. No scan, no report generation, no AI call.

A health check that did would make dependency latency a restart trigger: an AI provider timing out would cycle every API container. Deep functional verification is §5.7's synthetic monitoring, which has no restart consequence.

## 4.7 The Version Field Enables Deployment Verification

`a3f7b91` — the commit SHA from `DOCKER.md` §9.2.

After a deployment, querying `/health` across replicas confirms every one is running the intended image. `CI_CD.md` §7 uses it, and a replica still reporting the previous SHA means the rolling restart did not complete.

---

# 5. Alert Catalogue

## 5.1 Severity Definitions

| Severity | Response | Channel |
|----------|----------|---------|
| **P1** | Immediate, 24/7 | Page |
| **P2** | Within 30 min during hours; page overnight if customer-affecting | Page or priority channel |
| **P3** | Same business day | Channel |
| **P4** | Next business day | Ticket |

## 5.2 Availability

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| Site unreachable externally | 2 consecutive probe failures | **P1** |
| API error rate | >1% over 5 min | **P1** |
| API p95 latency | >3× baseline over 10 min | P2 |
| Any container down | Not running >2 min | P2 |
| All API replicas unhealthy | Immediate | **P1** |
| Frontend unreachable | 2 probe failures | **P1** |
| Nginx down | Immediate | **P1** |

## 5.3 Data Services

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| PostgreSQL unreachable | Immediate | **P1** |
| **Redis unreachable** | Immediate | **P1** — §6.3 |
| Connection pool utilization | >80% over 5 min | P2 |
| Longest transaction | >5 min | P2 |
| Cache hit ratio | <95% over 30 min | P3 |
| Transaction ID age | >1e9 | P2 |
| Invalid index present | Any | P2 |
| Disk usage, data volume | >80% | P2 |
| Disk usage, data volume | >90% | **P1** |
| **Redis memory** | **>70% of `maxmemory`** | P2 — §6.4 |
| **Redis evicted keys** | **Any** | P2 — §6.4 |
| Redis unexplained restart | Any | P2 — §6.5 |

## 5.4 Queues and Workers

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| **Beat heartbeat missing** | **>20 min** | **P1** — §7.3 |
| Scan queue head age | >30 min | P2 |
| Report queue head age | >30 min | P2 |
| Queue depth, `scans` | >100 over 15 min | P3 |
| Active worker count | Below expected >5 min | P2 |
| Task failure rate | >5% over 15 min | P2 |
| Worker memory per process | >80% of limit | P3 |
| Prefetched-but-unstarted | >0 sustained | P3 — §7.5 |
| Poison-pill detected | Any | P3 |

## 5.5 Security Signals

`../08_SECURITY/AUDIT_LOGGING.md` §10 defines the events.

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| **Audit chain broken** | Any | **P1** |
| **Rate limiter failed open** | Any | **P1** — §8.2 |
| Administrative user deletion | Any | **P1** |
| Administrative data deletion | Any | **P1** |
| Refresh token reuse detected | Any | P2 |
| `target_now_private` | Any | P2 — §8.3 |
| AI safety gate triggered | Any | P2 |
| Authentication failures, distributed | Rate-based | P2 — §8.4 |
| Per-email lockouts concentrated | 3 in 1 h | P2 |
| `ownership_violation` | 10 per user per hour | P3 |
| `blocked_url_target` | 5 per user per hour | P3 |
| **Many accounts, one domain** | **3 in 1 h** | P2 — §8.5 |
| Verification failures across domains | 10 per user per day | P3 |
| Share link accessed from many prefixes | Per link | P3 |
| CSP violation spike | Above baseline | P3 |
| AI grounding failure rate rising | Above baseline | P3 |

## 5.6 Certificates and TLS

`HTTPS.md` §6.2.

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| Certificate expiry | 21 days | P3 |
| Certificate expiry | 14 days | P2 |
| Certificate expiry | 7 days | P2, escalated |
| Certificate expiry | 3 days | **P1** |
| Certificate expired | Any | **P1** — Severity 2 incident |
| Served certificate ≠ file on disk | Any | **P1** — §11.2 |
| Renewal failed 3 consecutive days | Any | P2 |
| OCSP stapling absent | Any | P3 |
| Session tickets issued | Any | P3 — §11.4 |

## 5.7 Synthetic Monitoring

| Check | Interval | Severity on Failure |
|-------|---------:|:-------------------:|
| Homepage loads | 1 min | **P1** |
| Login flow completes | 5 min | **P1** |
| Authenticated dashboard loads | 5 min | P2 |
| A scan completes end to end | 30 min | P2 |
| A report generates | 1 h | P3 |
| A share link resolves | 1 h | P3 |

## 5.8 Synthetic Scans Use a Dedicated Internal Target

The scan check runs against an InspectWP-controlled fixture site, never a customer's.

`../00_OVERVIEW/00_PROJECT_VISION.md` §13's ethical constraint applies to monitoring as much as to testing — `../09_TESTING/TEST_DATA.md` §6.1 refuses live targets in CI for the same reason. A synthetic check every thirty minutes against a real customer site would be unrequested traffic, and it would consume that domain's per-domain allowance.

## 5.9 Backups and Recovery

`BACKUPS.md` §9.

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| **WAL archive lag** | **>5 min** | P2 — §9.2 |
| WAL archive lag | >30 min | **P1** |
| Base backup missing | >26 h since last | P2 |
| Base backup verification failed | Any | P2 |
| Backup decryption check failed | Any | P2 |
| Cross-region copy lag | >2 h | P3 |

## 5.10 Infrastructure

| Alert | Condition | Severity |
|-------|-----------|:--------:|
| Host CPU | >90% over 15 min | P3 |
| Host memory | >90% | P2 |
| Host disk, any volume | >80% | P2 |
| Host disk, any volume | >90% | **P1** |
| Log volume rate of change | 2× baseline | P3 — §10.3 |
| Container restart count | >3 in 1 h | P2 |
| **Log shipping stopped** | **>10 min** | P2 — §11.3 |

---

# 6. Data Service Monitoring

## 6.1 PostgreSQL Signals

`DATABASE.md` §11 defines the queries. The three worth naming:

| Signal | Why It Matters |
|--------|----------------|
| Cache hit ratio <95% | The primary indicator that PostgreSQL needs more memory — `SCALING.md` §8 |
| Transaction ID age >1e9 | A slow-developing condition with an abrupt, severe consequence |
| Invalid index present | `DATABASE.md` §5.7 — the planner silently ignores it |

## 6.2 An Invalid Index Produces No Error

`DATABASE.md` §9.4. A `CREATE INDEX CONCURRENTLY` that failed leaves an index marked `INVALID`, which the planner ignores.

The query that depended on it reverts to a sequential scan. Nothing errors, latency degrades, and `../09_TESTING/INTEGRATION_TESTING.md` §5.4's index assertion would catch it in CI but not in production.

Checked after every deployment containing an index migration, and continuously.

## 6.3 Redis Unavailability Pages at Database Severity

The consequence most likely to be misjudged during an incident.

`ARCHITECTURE.md` §9.4 and `REDIS.md` §8.4: because the token denylist check fails closed, Redis being unavailable does not degrade the platform — it stops authenticated requests entirely.

Treating it as a cache outage would mean a P3 alert for a total authentication failure.

## 6.4 Redis Memory Alerts at 70%, and Any Eviction Alerts

`REDIS.md` §6.4 and §9.1. Both thresholds are deliberately earlier than convention.

Seventy percent rather than ninety, because the remedy — reducing the AI cache TTL per `REDIS.md` §7.3 — takes effect gradually and needs room.

**Any** eviction rather than a rate, because `REDIS.md` §6.3 explains that denylist entries carry a TTL and are therefore eviction-eligible under `volatile-lru`. A single evicted cache key means the reserved-headroom mitigation is no longer holding, and the next eviction could reach something that matters.

## 6.5 An Unexplained Redis Restart Is Security-Relevant

`DOCKER_COMPOSE.md` §7.3 and `REDIS.md` §8.5.

A restart narrows the denylist to whatever AOF preserved. Any gap un-revokes sessions whose access tokens have not yet expired — bounded at fifteen minutes, and still a security event rather than an operational note.

`../08_SECURITY/INCIDENT_RESPONSE.md` §5.1 lists monitoring as a detection source, and this is one of the signals it carries.

---

# 7. Queue and Worker Monitoring

## 7.1 Queue Depth Is Interpreted Alongside Head Age

`../09_TESTING/LOAD_TESTING.md` §11.2 and §3.4 above.

| Depth | Head Age | Interpretation |
|-------|----------|----------------|
| High | Low, draining | Per-domain limiting working — correct |
| High | High | Genuine backlog — capacity problem |
| Low | High | A stuck task |

Alerting on depth alone would page during a coordinated-targeting scenario where the platform is behaving exactly as intended.

## 7.2 Head Age Is the Primary Queue Alert

Thirty minutes. A user who requested a scan expects it to start.

Depth is a P3 informational alert; head age is P2 because it is what a user experiences.

## 7.3 The Beat Heartbeat Is the Highest-Value Alert in This Document

`CELERY.md` §11.1. A beat outage is completely silent: scheduled scans do not happen, and nothing errors anywhere.

Twenty minutes — slightly over one fifteen-minute dispatch interval, so a single delayed cycle does not page while a genuine outage does.

Without it, a customer whose monitoring scans stopped for a day discovers it themselves. That is the worst way for a monitoring product's own monitoring to fail.

`CELERY.md` §3.3 keeps beat consuming no queues, so a missing heartbeat is unambiguously a scheduler problem rather than a worker-load problem.

## 7.4 Worker Count Below Expected Is Distinct From Queue Depth

A worker that crashed and did not restart reduces capacity without necessarily producing a backlog immediately.

Alerting on count catches it before the queue builds, which is earlier than the symptom-based signal would.

## 7.5 Prefetched-But-Unstarted Should Be Zero

`CELERY.md` §11.4. With `prefetch_multiplier = 1` a worker holds at most one unstarted message per process, briefly.

A sustained non-zero count means the setting is not applied — which `CELERY.md` §6.2 explains would understate queue depth and confuse the per-domain accounting between "queued" and "running".

A configuration regression with no direct symptom, detectable only by measuring the thing the configuration controls.

---

# 8. Security Signal Monitoring

## 8.1 Signals Come From the Audit Stream

`../08_SECURITY/AUDIT_LOGGING.md` §10. Audit events are the authoritative source; application logs are supplementary.

`LOGGING.md` §3.1: application logs may be sampled and may be lost during an aggregator outage. A security alert built on a sampled stream is a security alert that sometimes does not fire.

## 8.2 A Rate Limiter Fail-Open Is P1

`../08_SECURITY/RATE_LIMITING.md` §9.2: a silent fail-open is indistinguishable from having no rate limiting.

Layer 2 protection is gone. Edge limiting in `NGINX.md` §9 remains and is coarse, which is why this pages rather than waiting for business hours.

`../09_TESTING/LOAD_TESTING.md` §10.2 requires the alert to fire under load and be deduplicated per window — an alerting path that works in a quiet test can be swamped when thousands of requests each trigger the same event.

## 8.3 `target_now_private` Alerts on Any Occurrence

`../08_SECURITY/INPUT_VALIDATION.md` §6.6. A target that validated at registration resolved into private space at scan time.

Either a legitimate infrastructure change or an active DNS rebinding attempt, indistinguishable at detection — so it alerts rather than being logged and reviewed later.

`CELERY.md` §8.3 makes it non-retryable, so it appears once per scan rather than three times, which keeps the alert meaningful.

## 8.4 Distributed Authentication Failures Need Aggregate Detection

`../08_SECURITY/AUTHENTICATION.md` §4.3 and `../08_SECURITY/RATE_LIMITING.md` §6.3.

Credential stuffing uses one attempt per account across many accounts and many source addresses. Per-email counters barely engage, and per-IP counters see one failure each.

The signal is the *aggregate* rate across many IPs and many emails, which no individual counter produces. `../08_SECURITY/VERIFICATION.md` §12.3 states the honest limit: until MFA ships in Phase 3, a distributed campaign is detectable and not preventable.

Detection is what this alert provides, and `../08_SECURITY/INCIDENT_RESPONSE.md` §7.2 is the playbook.

## 8.5 Many Accounts Registering One Domain Is the Earliest Warning

`../08_SECURITY/RATE_LIMITING.md` §11.2 and `CELERY.md`'s per-domain accounting.

Three or more accounts registering the same registrable domain within an hour is the observable precursor to coordinated targeting — and it appears **before any scan runs**.

It is actionable only because `../04_API/websites.md` §8.1 gates production scanning on ownership verification. Without that gate the attack would already be underway by the time the signal appeared, and `../08_SECURITY/INCIDENT_RESPONSE.md` §7.3's response — manual review before verification — would have nothing to intervene in.

This is the alert that most directly protects a third party rather than the platform.

## 8.6 Share Link Access From Many Prefixes Suggests a Leak

`../07_REPORTS/SHARING.md` logs every access, and `../08_SECURITY/AUDIT_LOGGING.md` §10.4 notes the pattern.

A link created for one recipient being read from many distinct network prefixes means it has been forwarded or posted publicly. The owner is notified — detection performed for the person best placed to decide whether it matters.

---

# 9. Backup Monitoring

## 9.1 The Backup Signals Are Not Database Signals

`DATABASE.md` §11.2 and `BACKUPS.md` §9.3.

The database keeps working normally while WAL archive lag grows. The fifteen-minute recovery point objective silently becomes whatever the lag is, and nothing announces it.

## 9.2 Archive Lag Alerts at Five Minutes and Pages at Thirty

Five minutes is early because the remedy takes time: investigating why `archive_command` is failing, and `BACKUPS.md` §4.4 notes that a persistently failing archive command eventually fills the disk and stops the database.

So archive lag is simultaneously a recovery signal and a leading indicator of an availability failure — which is why it escalates to P1 rather than remaining a backup concern.

## 9.3 A Missing Base Backup Alerts at 26 Hours

Two hours of margin on a daily schedule, which absorbs a delayed job without paging.

Beyond that, the recovery starting point is aging, and every additional hour extends the WAL replay a restore would require.

---

# 10. SLA Measurement

## 10.1 The Target

`../00_OVERVIEW/01_PRD.md` §12: 99.5% availability, roughly 3.6 hours of downtime per month.

## 10.2 Measured Externally, From Multiple Locations

An internal check cannot detect a DNS failure, a certificate problem, or a network path issue between users and the platform.

External probes from at least three geographic locations, with two consecutive failures required before an alert — a single probe failure is frequently the probe's own network.

## 10.3 What Counts as Downtime

| Counts | Does Not Count |
|--------|----------------|
| The site unreachable | A single slow request |
| Login failing for all users | Rate-limited requests |
| API returning `5xx` broadly | A scan failing due to an unreachable target |
| Certificate expired | Report generation delayed |
| Authenticated requests failing | AI narrative unavailable |

## 10.4 Graceful Degradation Does Not Count as Downtime

`ARCHITECTURE.md` §9.5. AI unavailable, reports queued, or a single scan failing are degraded states in which the platform still serves its core function.

`../07_REPORTS/REPORT_ENGINE.md` §11 keeps AI narrative optional in every report type precisely so an AI outage is degradation rather than downtime — and `../08_SECURITY/RATE_LIMITING.md` §8.3 notes that if AI unavailability blocked reports, a cost control would become an availability vector.

## 10.5 Authenticated Requests Failing Does Count

Which is why §6.3 escalates Redis at database severity.

A Redis outage produces `503` on every authenticated request. That is downtime by §10.3's definition even though every container is running and every health check on the process itself would pass.

## 10.6 Downtime Is Reconciled Monthly Against Incidents

Probe-detected downtime is compared with declared incidents from `../08_SECURITY/INCIDENT_RESPONSE.md`.

A discrepancy in either direction is worth investigating: probe downtime without an incident means something failed unnoticed, and an incident without probe downtime means the probes do not cover the affected path.

---

# 11. Silent Failure Detection

The failures that produce no error anywhere. §3.3's principle, collected.

## 11.1 The Catalogue

| Silent Failure | Detected By |
|----------------|-------------|
| Renewal succeeded, reload did not | §11.2 |
| Log shipping stopped | §11.3 |
| Session tickets re-enabled | §11.4 |
| OCSP stapling stopped working | `HTTPS.md` §6.5 |
| Beat stopped dispatching | §7.3 |
| An invalid index is being ignored | §6.2 |
| WAL archiving stopped | §9.2 |
| Trusted proxy misconfiguration | §11.5 |
| Worker egress rules removed | §11.6 |
| Prefetch setting not applied | §7.5 |
| Redis eviction reaching the denylist | §6.4 |
| An alert stopped firing | §11.7 |

## 11.2 The Served Certificate Is Compared With the File

`HTTPS.md` §5.4. Nginx reads certificates at startup, so a renewal that wrote a new certificate while Nginx never reloaded serves an expired certificate from a valid file.

The check connects externally and reads the served certificate's expiry, comparing it with the file. A mismatch is P1.

## 11.3 Log Shipping Stopping Would Disable Many Alerts

`LOGGING.md` §9.5. An agent that stops forwarding produces a silent gap: the platform works, logs accumulate locally, and nothing reaches the aggregator.

Every alert in §5.5 that depends on log or audit events would stop firing — which is indistinguishable from nothing going wrong.

Detected by a heartbeat event emitted every minute and alerted if absent for ten.

## 11.4 Session Ticket Issuance Is Monitored

`HTTPS.md` §4.4 and §6.6. Disabling tickets is the setting most likely to be reverted by someone optimizing handshake performance.

The forward secrecy property it protects is invisible in every other measurement, so a reversion would persist indefinitely. The check performs a handshake and asserts no ticket was issued.

## 11.5 Trusted Proxy Resolution Is Verified Continuously

`../08_SECURITY/API_SECURITY.md` §12.4: a misconfigured trusted set produces no error and no symptom. Either every user shares one bucket keyed by Nginx's address, or attacker-supplied header values are trusted.

A synthetic request with a fabricated `X-Forwarded-For` confirms the resolved client IP is the probe's actual address rather than the fabricated one — the production version of `../09_TESTING/API_TESTING.md` §10.2's assertion.

## 11.6 Worker Egress Rules Are Verified After Every Deployment

`DOCKER_COMPOSE.md` §4.5 and `BACKUPS.md` §10.3.

The rules live in the host firewall keyed on a named bridge interface. A `docker compose down && up` recreates the network, and a rule referencing a generated name would stop applying — which the named bridges in `DOCKER_COMPOSE.md` §4.1 prevent.

But a rule removed during troubleshooting and not restored produces a fully working platform with **no SSRF containment**. `../08_SECURITY/INPUT_VALIDATION.md` §6.6's compensating control for DNS rebinding is simply absent.

The check attempts a connection from a scan worker to a private address and asserts it is refused. `PRODUCTION_CHECKLIST.md` §4 runs it after every deployment and after a rebuild.

## 11.7 Alerts Are Tested for Continued Firing

An alert that stops working — a query that no longer matches after a log format change, a metric that stopped being emitted — is the most complete monitoring failure available.

| Method |
|--------|
| Each alert query is asserted to return data for a known-true condition |
| A deliberate synthetic trigger for a subset, monthly |
| Alert definitions are version-controlled and reviewed with the code they observe |

The monthly synthetic trigger is what catches an alert whose query silently stopped matching. `../08_SECURITY/VERIFICATION.md` §11 lists comparable manual procedures, and this belongs in that category.

---

# 12. Escalation

## 12.1 Routing

```
Alert fires
      │
      ▼
Severity?
      │
      ├── P1 ──► page on-call · acknowledge within 5 min
      │            │
      │            └── no acknowledgement in 10 min ──► escalate to secondary
      │                     │
      │                     └── no acknowledgement in 20 min ──► escalate to lead
      │
      ├── P2 ──► priority channel · page overnight if customer-affecting
      │
      ├── P3 ──► channel · same business day
      │
      └── P4 ──► ticket
```

## 12.2 P1 Requires Acknowledgement, Not Resolution

Five minutes to acknowledge. Resolution has no fixed target because it depends on the cause.

Acknowledgement is what confirms a human is engaged, and the escalation chain exists for the case where nobody is.

## 12.3 Security Alerts Route to Security Engineering in Parallel

The P1 security alerts in §5.5 — audit chain broken, administrative deletion, rate limiter fail-open — page on-call **and** notify security engineering.

`../08_SECURITY/INCIDENT_RESPONSE.md` §5.3's role separation: for a SEV-1 or SEV-2, the Incident Commander must not also be the Technical Lead. Parallel notification is what makes that staffing possible from the first minute.

## 12.4 An Alert Storm Is Suppressed by Dependency

A PostgreSQL outage would otherwise fire connection pool, transaction age, API error rate, health check, and synthetic monitoring alerts simultaneously.

Dependency suppression: when a root-cause alert fires, dependent alerts are suppressed and listed as consequences rather than paged separately.

The root-cause set is small and explicit — host down, PostgreSQL down, Redis down, Nginx down — because an over-broad suppression rule hides a genuinely independent failure that happened to coincide.

## 12.5 Deduplication Is Per Window, Not Per Event

`../09_TESTING/LOAD_TESTING.md` §10.2. Thousands of requests each triggering a fail-open event must produce one alert.

Without deduplication the alerting channel is unusable during exactly the incident it exists for.

---

# 13. Rules

| Rule |
|------|
| Alert on symptoms, not on causes |
| Every alert has a documented response, or it is a dashboard metric |
| Monitor observable state, not process success |
| Queue depth is interpreted alongside head age |
| A missing signal is a signal |
| Liveness and readiness are distinct |
| Health responses report presence, never values |
| Health checks never exercise business work |
| The health response carries the commit SHA for deployment verification |
| Synthetic scans target an InspectWP-controlled fixture, never a customer site |
| **Redis unavailability pages at database severity** |
| Redis memory alerts at 70%; any eviction alerts |
| An unexplained Redis restart is treated as security-relevant |
| **The beat heartbeat alerts after 20 minutes** |
| Security alerts are built on the audit stream, not on sampled logs |
| A rate limiter fail-open is P1 |
| `target_now_private` alerts on any occurrence |
| Distributed authentication failures are detected in aggregate |
| **Many accounts registering one domain alerts at 3 in an hour** |
| WAL archive lag alerts at 5 minutes and pages at 30 |
| SLA is measured externally from at least three locations |
| Graceful degradation does not count as downtime |
| Authenticated requests failing does count as downtime |
| Downtime is reconciled monthly against declared incidents |
| Silent failures are catalogued and each has a detection method |
| The served certificate is compared with the file on disk |
| Worker egress rules are verified after every deployment |
| Alerts are tested for continued firing, monthly |
| P1 requires acknowledgement within 5 minutes, with escalation |
| Security P1 alerts notify security engineering in parallel |
| Dependency suppression prevents alert storms, with an explicit root-cause set |
| Deduplication is per window |

---

# 14. Summary

Monitoring here alerts on symptoms rather than causes — high CPU with acceptable latency is not a problem, while acceptable CPU with unacceptable latency is. The organizing pattern beneath that is to **monitor observable state rather than process success**, because the failures that matter most produce no error anywhere: a certificate renewal that succeeded while Nginx never reloaded, a log shipper that stopped forwarding, an index left invalid by a failed concurrent build, a firewall rule removed during troubleshooting.

Three signals are unusual for a SaaS platform. **Redis unavailability pages at database severity**, because the token denylist fails closed — so Redis being down does not degrade the platform, it stops authenticated requests entirely, and treating it as a cache outage would mean a low-priority alert for a total authentication failure. **The beat heartbeat** alerts after twenty minutes because a scheduler outage is completely silent: scheduled scans stop, nothing errors, and a customer would otherwise discover it themselves — the worst way for a monitoring product's own monitoring to fail. And **many accounts registering one domain** is the earliest warning of coordinated targeting, appearing before any scan runs, actionable only because verification gates production scanning. It is the alert that most directly protects a third party rather than the platform.

Two thresholds are deliberately earlier than convention, and both concern Redis. Memory alerts at 70% rather than 90%, because the remedy — reducing the AI cache TTL — takes effect gradually. And **any** eviction alerts rather than a rate, because denylist entries carry a TTL and are therefore eviction-eligible; a single evicted cache key means the headroom mitigation has stopped holding.

Queue depth is deliberately not a primary alert, because a deep scan queue may be the per-domain ceiling working exactly as designed under coordinated targeting. Head age is what distinguishes correct queueing from a genuine backlog, and alerting on depth alone would page during the platform's most correct behaviour.

The silent-failure catalogue in §11 is the section that would be missing from a conventional monitoring document. Twelve failures that produce no error, each with a specific detection method — including the one that catches the rest: a monthly synthetic trigger confirming alerts still fire, because an alert whose query silently stopped matching after a log format change is the most complete monitoring failure available.

Finally, SLA measurement excludes graceful degradation and includes authenticated request failure. AI unavailable or a report queued is degradation; `503` on every authenticated request is downtime even though every container is running and every process-level health check passes.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DOCKER.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `NGINX.md`
- `HTTPS.md`
- `BACKUPS.md`
- `LOGGING.md`
- `OBSERVABILITY.md`
- `SCALING.md`
- `CI_CD.md`
- `PRODUCTION_CHECKLIST.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../04_API/websites.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/SHARING.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/API_SECURITY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_DATA.md`
- `../09_TESTING/API_TESTING.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Monitoring specification |
