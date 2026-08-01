# InspectWP - Observability

**Project:** InspectWP  
**Document:** Metrics, Tracing, and Dashboards  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`MONITORING.md` is about what wakes someone up. This document is about what they look at once awake — and about the questions that are worth answering before anything goes wrong.

The division matters because conflating them produces both failures: alerting on every metric creates fatigue, and having no metrics means an alert cannot be explained. `MONITORING.md` §3.1 puts it as alerting on symptoms rather than causes; the metrics here are the causes, and they exist to explain a symptom rather than to generate an alert.

One constraint from `../08_SECURITY/` applies throughout and shapes what can be measured. `../08_SECURITY/SECRETS_MANAGEMENT.md` §9.3 requires metric labels to be cardinality-bounded and drawn from a fixed set, and `../08_SECURITY/PRIVACY.md` §7.3 forbids behavioural analytics at an individual level. So there is no per-user metric, no per-domain metric, and no metric label derived from customer input — §4.4 explains what that costs and why it is accepted.

---

# 2. Scope

## In Scope

- The three pillars and their boundaries
- Metric taxonomy and naming
- Cardinality constraints
- Application, scanner, AI, and report metrics
- Business metrics
- Distributed tracing
- Dashboards
- Retention
- What is deliberately not measured

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Alerting and escalation | `MONITORING.md` |
| Log format and shipping | `LOGGING.md` |
| Audit events | `../08_SECURITY/AUDIT_LOGGING.md` |
| Performance targets | `../09_TESTING/PERFORMANCE_TESTING.md` |
| Capacity decisions | `SCALING.md` |

---

# 3. The Three Pillars

```
┌──────────────────────────────────────────────────────────────┐
│ METRICS — aggregated, numeric, cheap, low cardinality          │
│ Question: how much, how fast, how often?                      │
│ Retention: 15 months                                          │
│ Cannot answer: what happened to THIS request                  │
├──────────────────────────────────────────────────────────────┤
│ LOGS — discrete events, high volume, searchable                │
│ Question: what happened, and in what order?                   │
│ Retention: 30 days · LOGGING.md §8.3                          │
│ Cannot answer: how does this compare to last month            │
├──────────────────────────────────────────────────────────────┤
│ TRACES — causally linked spans across services                 │
│ Question: where did the time go, and which call failed?       │
│ Retention: 7 days, sampled                                    │
│ Cannot answer: aggregate behaviour                            │
└──────────────────────────────────────────────────────────────┘
```

## 3.1 The Boundary Rule

`LOGGING.md` §10.4 states it: **a value you want to aggregate belongs in a metric, and a value you want to read belongs in a log.**

Per-rule scan timing is the canonical case. Forty rules per scan would produce a large number of log lines that nobody reads individually, and `../09_TESTING/PERFORMANCE_TESTING.md` §8.2's per-rule budgets need aggregation.

So rule timing is a metric with the rule family as a label, and a rule *failure* is a log line — because a failure is read individually.

## 3.2 Traces Are the Only Pillar That Answers "Why Was This Slow"

A metric shows p95 latency rose. A log shows a request completed in 800 ms. Neither shows that 600 ms of it was a single database query.

`../09_TESTING/PERFORMANCE_TESTING.md` §5.3 records query plans alongside timing for the same reason — the aggregate figure identifies a problem and the detail identifies its cause.

## 3.3 All Three Share `request_id`

`LOGGING.md` §3.2. A trace carries it, every log line in the request carries it, and `../04_API/ERROR_HANDLING.md` §10.3 makes it the support entry point.

That is what makes pivoting between pillars possible: a slow trace leads to its logs, and a customer's error report leads to both.

---

# 4. Metrics

## 4.1 Naming

```
inspectwp_<subsystem>_<name>_<unit>
```

| Metric | Type |
|--------|------|
| `inspectwp_http_requests_total` | Counter |
| `inspectwp_http_request_duration_seconds` | Histogram |
| `inspectwp_scan_duration_seconds` | Histogram |
| `inspectwp_queue_depth` | Gauge |
| `inspectwp_ai_tokens_total` | Counter |

## 4.2 Counters, Gauges, Histograms

| Type | Use | Never Use For |
|------|-----|---------------|
| Counter | Monotonic totals | A value that decreases |
| Gauge | A current value | A rate |
| Histogram | A distribution | A single value |

## 4.3 Latency Is Always a Histogram

`../09_TESTING/PERFORMANCE_TESTING.md` §3.1: means are never used, because a p95 of 800 ms alongside a 120 ms mean describes a surface where one request in twenty is unacceptable while the average says all is well.

A gauge holding "current latency" cannot produce a percentile. A histogram can, and it is the only representation from which a p95 alert is derivable.

## 4.4 Cardinality Is Bounded and Labels Come From Fixed Sets

`../08_SECURITY/SECRETS_MANAGEMENT.md` §9.3.

| Permitted Label | Values |
|-----------------|-------:|
| `route` | ~40 route patterns, never a URL with identifiers |
| `method` | 5 |
| `status_class` | 5 — `2xx`, `3xx`, `4xx`, `5xx` |
| `error_code` | ~60, from `../04_API/ERROR_HANDLING.md` §8 |
| `rule_family` | 8 — `HDR`, `COK`, `SSL`, `WP`, `INF`, `FIL`, `DNS`, `SRV` |
| `severity` | 5 |
| `queue` | 3 |
| `provider` | 5 |
| `report_type` | 3 |
| `report_format` | 3 |

## 4.5 Forbidden Labels

| Forbidden | Reason |
|-----------|--------|
| `user_id` | Unbounded; a per-user behavioural record |
| `website_id` | Unbounded |
| `domain` | Unbounded; customer data |
| `scan_session_id` | Unbounded |
| `check_id` | ~40 now, and grows with every rule |
| Full URL path | Unbounded |
| IP address | Unbounded; personal data |
| Any user-supplied string | Unbounded by definition |

## 4.6 Unbounded Cardinality Is Both a Cost and a Disclosure Problem

Each unique label combination is a separate time series. A `user_id` label with five thousand users multiplies every metric by five thousand.

The disclosure side matters equally: `../08_SECURITY/PRIVACY.md` §7.3 forbids individual behavioural analytics, and a per-user request-rate metric retained for fifteen months *is* a behavioural profile — one requiring its own lawful basis, its own retention policy, and its own place in a subject access response.

## 4.7 `rule_family` Rather Than `check_id`

Eight values instead of forty-plus, growing.

`../09_TESTING/PERFORMANCE_TESTING.md` §8.2 sets budgets per rule family, so the family is the granularity a budget alert needs. A per-check breakdown lives in the benchmark suite, which runs against fixtures rather than in production.

## 4.8 The Cost of These Constraints, Stated

| Question That Cannot Be Answered From Metrics | Where It Is Answered |
|-----------------------------------------------|---------------------|
| Which user is generating the most load? | Audit events, on investigation |
| Which domain is scanned most? | A database query |
| Which specific rule is slowest? | The benchmark suite |
| What did this user do? | Audit events — `../08_SECURITY/AUDIT_LOGGING.md` §11 |

Each is answerable, and none from metrics. That is the accepted trade — metrics answer aggregate questions, and per-entity questions go to a store designed for them with the access controls that come with it.

---

# 5. Application Metrics

## 5.1 HTTP

| Metric | Labels |
|--------|--------|
| `inspectwp_http_requests_total` | `route`, `method`, `status_class` |
| `inspectwp_http_request_duration_seconds` | `route`, `method` |
| `inspectwp_http_request_size_bytes` | `route` |
| `inspectwp_http_response_size_bytes` | `route` |
| `inspectwp_http_errors_total` | `route`, `error_code` |

## 5.2 `status_class` Rather Than `status`

Five values instead of roughly thirty.

The distinction that matters operationally is `4xx` versus `5xx` — client error versus server error. `error_code` on the errors counter provides the detail, drawn from the fixed catalogue in `../04_API/ERROR_HANDLING.md` §8.

## 5.3 Authentication

| Metric | Labels |
|--------|--------|
| `inspectwp_auth_attempts_total` | `outcome` |
| `inspectwp_auth_token_refresh_total` | `outcome` |
| `inspectwp_auth_password_verify_duration_seconds` | — |
| `inspectwp_auth_active_sessions` | — |

## 5.4 Password Verification Duration Is Monitored for Being Slow Enough

`../09_TESTING/PERFORMANCE_TESTING.md` §7.1 asserts both bounds in CI. This is the production equivalent.

`../08_SECURITY/PASSWORD_POLICY.md` §4.4 targets 100–150 ms, and the **lower** bound is the security-relevant one: verification that became fast means Argon2 parameters were effectively lowered, which weakens offline cracking resistance.

`MONITORING.md` would alert on a p50 below 80 ms — the only metric in this document where a decrease is the concern.

## 5.5 Authorization

| Metric | Labels |
|--------|--------|
| `inspectwp_authz_denials_total` | `stage`, `reason` |
| `inspectwp_ownership_violations_total` | — |

`stage` is one of the six gate stages in `../08_SECURITY/AUTHORIZATION.md` §6.1, which makes it possible to see whether denials cluster at role, verification, ownership, plan, or state.

`inspectwp_ownership_violations_total` is the cross-tenant probing signal — `../08_SECURITY/SECURITY_ARCHITECTURE.md` §11.4 preserves the distinction internally even though the client receives `404`.

## 5.6 Rate Limiting

| Metric | Labels |
|--------|--------|
| `inspectwp_ratelimit_denials_total` | `bucket` |
| `inspectwp_ratelimit_fail_open_total` | — |
| `inspectwp_ratelimit_script_duration_seconds` | — |
| `inspectwp_quota_denials_total` | `plan` |

## 5.7 `fail_open_total` Is a Counter, Not a Gauge

`../08_SECURITY/RATE_LIMITING.md` §9.2: a silent fail-open is indistinguishable from having no rate limiting.

A counter records that it happened even after Redis recovers. A gauge would return to zero and the event would vanish from the metric — visible only in logs, and `LOGGING.md` §9.4 permits `INFO` sampling while this is `ERROR` and never sampled.

`MONITORING.md` §8.2 alerts on any increment.

## 5.8 Database

| Metric | Labels |
|--------|--------|
| `inspectwp_db_pool_connections` | `state` |
| `inspectwp_db_query_duration_seconds` | `operation` |
| `inspectwp_db_transaction_duration_seconds` | — |
| `inspectwp_db_lock_wait_duration_seconds` | — |

## 5.9 Lock Wait Duration Measures a Deliberate Bottleneck

`../04_API/RATE_LIMITING.md` §7.4's row lock on quota counters is intentional contention.

`../09_TESTING/LOAD_TESTING.md` §9.2 measures whether it stays bounded, and the production concern is the same: a correct lock that serializes a hundred concurrent requests into a hundred sequential ones is correct and unusable.

`DATABASE.md` §8.5 enables `log_lock_waits` for the detail; this is the aggregate.

---

# 6. Scanner Metrics

| Metric | Labels |
|--------|--------|
| `inspectwp_scans_total` | `outcome` |
| `inspectwp_scan_duration_seconds` | — |
| `inspectwp_scan_requests_total` | — |
| `inspectwp_rule_duration_seconds` | `rule_family` |
| `inspectwp_rule_failures_total` | `rule_family` |
| `inspectwp_findings_total` | `severity` |
| `inspectwp_scan_target_errors_total` | `error_type` |
| `inspectwp_blocked_url_targets_total` | `reason` |
| `inspectwp_target_now_private_total` | — |

## 6.1 `scan_requests_total` Counts Outbound Requests

Not scans — the HTTP requests InspectWP makes to scanned websites.

`../04_API/scans.md` §10.4 bounds a scan to roughly fourteen requests, and `../00_OVERVIEW/00_PROJECT_VISION.md` §13 commits the platform to respecting website availability.

This metric is how that commitment is measured rather than merely asserted. A rise in requests per scan means the scanner became more intrusive, which is a product concern before it is a performance one.

## 6.2 `target_now_private_total` Is a Security Metric

`../08_SECURITY/INPUT_VALIDATION.md` §6.6. A target that validated at registration resolved into private space at scan time.

`MONITORING.md` §8.3 alerts on any occurrence, so the metric exists for trend rather than for detection — a sustained low rate suggests a pattern of probing that individual alerts would not reveal as a pattern.

## 6.3 `rule_failures_total` Distinguishes a Broken Rule From a Broken Scan

`../02_SCANNER/RULE_ENGINE.md` §17 isolates rule failures so one exception does not abort a scan.

A rising rate for one family means that family's rules are encountering input they do not handle — most plausibly from a hostile or unusual target, per `../08_SECURITY/XSS.md` §4.3. The scan still completes, so no error rate would show it.

## 6.4 `findings_total` by Severity Is Also a Product Metric

A sudden change in the severity distribution across all scans suggests a rule change altered what the platform reports — which `../09_TESTING/REGRESSION_TESTING.md` §5 pins in CI.

Production is the second line: a rule change that passed CI baselines and shifted real-world distribution is worth investigating, because `../00_OVERVIEW/00_PROJECT_VISION.md` §4's commitment not to exaggerate applies to aggregate reporting too.

---

# 7. AI Metrics

| Metric | Labels |
|--------|--------|
| `inspectwp_ai_requests_total` | `provider`, `outcome` |
| `inspectwp_ai_duration_seconds` | `provider` |
| `inspectwp_ai_tokens_total` | `provider`, `direction` |
| `inspectwp_ai_cost_usd_total` | `provider` |
| `inspectwp_ai_cache_hits_total` | — |
| `inspectwp_ai_cache_misses_total` | — |
| `inspectwp_ai_validation_failures_total` | `gate` |
| `inspectwp_ai_grounding_failures_total` | — |
| `inspectwp_ai_safety_gate_triggers_total` | — |
| `inspectwp_ai_budget_remaining_usd` | — |
| `inspectwp_ai_failovers_total` | `from_provider`, `to_provider` |

## 7.1 No Prompt or Response Content

`../06_AI/PRIVACY.md` §9 and `../08_SECURITY/PRIVACY.md` §7.5: token counts, latency, model identifier, outcome, and cost. Never bodies, never domains, never identifiers.

Enough to operate and bill the AI layer; nothing that would reconstruct what a customer's findings were.

## 7.2 Cache Hit Ratio Is a Cost Metric and a Correctness Signal

`../06_AI/CACHING.md` §6.2 keys AI output by content, tenant-independently, so identical inputs across tenants share an entry.

A hit ratio *rise* toward 100% would be suspicious rather than good: it could mean cache keys stopped varying, which `../09_TESTING/PERFORMANCE_TESTING.md` §11.3 identifies as the class of defect where a benchmark improves because work stopped happening.

`../09_TESTING/INTEGRATION_TESTING.md` §6.5 asserts the keys are content-derived and contain no customer data.

## 7.3 `safety_gate_triggers_total` Is the Prompt Injection Signal

`../08_SECURITY/SECURITY_ARCHITECTURE.md` §11.3 and `../06_AI/AI_ARCHITECTURE.md` §12.

Attacker-controlled content from a scanned website reached a prompt and produced output the safety gate rejected. `MONITORING.md` §5.5 alerts on any occurrence.

The metric provides the trend, which matters because `../08_SECURITY/OUTPUT_ENCODING.md` §12.4 notes that prompt-level delimiting is best-effort — a rising rate means the injection surface is being probed.

## 7.4 `grounding_failures_total` Rising Is Ambiguous

`../06_AI/HALLUCINATION_PREVENTION.md` §11. An individual failure is routine — the validator discarding ungrounded output is the control working.

A rising *rate* means either a prompt regression, a provider model change, or a systematic mismatch between context and expectation. `../09_TESTING/REGRESSION_TESTING.md` §11.4 declines to pin accuracy because a provider updating a model is not a regression in InspectWP — so this metric is tracked as a trend and investigated rather than alerted at a threshold.

## 7.5 `failovers_total` With Tier Labels

`../06_AI/PROVIDERS.md` §8: failover never escalates to a higher privacy tier than configured.

The `from_provider` and `to_provider` labels make a tier escalation visible in the metric. `../09_TESTING/INTEGRATION_TESTING.md` §9.3 asserts it cannot happen; this would show it if the assertion were ever bypassed by configuration.

## 7.6 `budget_remaining_usd` Is a Gauge With a Degradation Consequence

`../06_AI/COST_OPTIMIZATION.md` §9 and `../08_SECURITY/RATE_LIMITING.md` §8.3: exhausting the AI budget degrades reports to non-narrative rather than blocking them.

So a depleted budget is a product-quality signal rather than an availability one, and `MONITORING.md` §10.4 excludes it from downtime.

---

# 8. Report Metrics

| Metric | Labels |
|--------|--------|
| `inspectwp_reports_generated_total` | `report_type`, `report_format`, `outcome` |
| `inspectwp_report_generation_duration_seconds` | `report_format` |
| `inspectwp_report_size_bytes` | `report_format` |
| `inspectwp_report_downloads_total` | `report_format` |
| `inspectwp_share_link_accesses_total` | — |
| `inspectwp_chromium_renders_total` | `outcome` |
| `inspectwp_chromium_render_duration_seconds` | — |
| `inspectwp_chromium_process_recycles_total` | — |

## 8.1 `chromium_process_recycles_total` Detects a Memory Leak

`CELERY.md` §5.6 recycles a report worker child after fifty tasks, and `DOCKER.md` §6.3 calls that a mitigation rather than a fix.

A recycle rate *above* one per fifty tasks means processes are dying early — most plausibly from memory exhaustion. `../09_TESTING/LOAD_TESTING.md` §4.2's four-hour soak test looks for the same thing pre-production; this is the continuous version.

## 8.2 `share_link_accesses_total` Is Aggregate Only

Per-link access patterns are a security signal — `../08_SECURITY/AUDIT_LOGGING.md` §10.4 alerts when one link is accessed from many distinct network prefixes, suggesting it was forwarded or posted publicly.

That analysis needs per-link data, which is unbounded cardinality and lives in the audit stream. The metric provides only platform-wide volume, and §4.8's trade applies.

## 8.3 Report Size Is Monitored for Growth

`../07_REPORTS/EXPORTS.md`'s artifacts are stored and downloaded through the API — `../08_SECURITY/AUTHORIZATION.md` §10.1 — so size affects bandwidth and storage cost directly.

A growth trend also suggests evidence excerpts are growing, which `../08_SECURITY/INPUT_VALIDATION.md` §8.2 bounds at 4 KiB per finding. A rise would mean either more findings per scan or a bound not being applied.

---

# 9. Business Metrics

| Metric | Purpose |
|--------|---------|
| `inspectwp_accounts_total` by `plan` | Growth |
| `inspectwp_accounts_active_30d` | Engagement |
| `inspectwp_websites_monitored_total` | Scale |
| `inspectwp_scans_completed_daily` | Usage |
| `inspectwp_reports_generated_daily` | Feature adoption |
| `inspectwp_quota_exhaustion_total` by `plan` | Plan fit |
| `inspectwp_verification_success_rate` | Onboarding friction |
| `inspectwp_score_distribution` | Product insight |

## 9.1 All Aggregate, None Per-User

`../08_SECURITY/PRIVACY.md` §7.3 forbids individual behavioural tracking:

| Collected | Not Collected |
|-----------|--------------|
| Aggregate scan and report counts | Per-user page-view sequences |
| Feature adoption as a total | Per-user feature usage |
| Active accounts in a window | Session recordings |

`../05_FRONTEND/PERFORMANCE.md` §12 measures Core Web Vitals in aggregate for the same reason.

## 9.2 `verification_success_rate` Is the Most Actionable

`../04_API/websites.md` §8 gates production scanning on ownership verification, which makes it the first real friction a user encounters.

A falling rate means the flow is confusing, the instructions are unclear, or a verification method is broken. Users who cannot verify cannot scan, so this is where onboarding fails silently.

It is also a security-relevant metric: `../08_SECURITY/RATE_LIMITING.md` §11.3 notes that repeated verification failures across many domains from one account indicate an attempt to scan unowned sites.

## 9.3 `score_distribution` Must Exclude `null`

`../09_TESTING/UNIT_TESTING.md` §6.3 and `../08_SECURITY/OUTPUT_ENCODING.md` §5.4: a failed or partial scan scores `null`, never `0`.

A distribution treating `null` as `0` would show a large population of zero-scoring sites, which is false. The histogram excludes `null` and a separate counter records unscored scans.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4's no-exaggeration commitment applied to the platform's own aggregate reporting.

## 9.4 Business Metrics Are Retained Longest

Fifteen months, against seven days for traces.

Year-over-year comparison requires more than twelve months. §12.2 covers the retention tiers.

---

# 10. Tracing

## 10.1 Instrumented Boundaries

| Span | Attributes |
|------|-----------|
| HTTP request | `route`, `method`, `status_class` |
| Database query | `operation`, table |
| Redis operation | Command class |
| Celery task publish | `queue`, task name |
| Celery task execution | Task name, `outcome` |
| Outbound HTTP to a scan target | **No URL** — §10.3 |
| AI provider call | `provider`, token counts |
| Chromium render | Duration, `outcome` |
| Object storage operation | Operation |

## 10.2 Traces Cross the Task Boundary

`../06_AI/AI_ARCHITECTURE.md` §14.1 propagates `request_id` into AI jobs, and trace context propagates the same way.

A user's scan request and the worker execution minutes later appear in one trace. Without that, the API span ends at enqueue and the worker's work is a separate unlinked trace — which makes "why did this scan take four minutes" unanswerable.

## 10.3 Scan Target URLs Are Not Trace Attributes

The domain being scanned is customer data. `../06_AI/PRIVACY.md` §5 removes it from AI context for the same reason.

A trace records that an outbound request occurred, its duration, and its status class. Not the URL. `../08_SECURITY/PRIVACY.md` §4.2 treats the customer's website portfolio as commercially sensitive, and a trace store is not access-controlled the way the database is.

## 10.4 Sampling

| Category | Rate |
|----------|-----:|
| Errors and `5xx` | 100% |
| Requests over p95 latency | 100% |
| Scan executions | 10% |
| Report generations | 10% |
| Normal requests | 1% |
| Health checks | 0% |

## 10.5 Tail-Based Sampling for the Interesting Cases

Head-based sampling decides at the start of a request, before it is known whether the request was slow or failed.

Tail-based sampling buffers spans and decides at completion, which is what makes "100% of errors and slow requests" possible. Its cost is buffering memory in the collector, which is acceptable at this volume.

## 10.6 Health Checks Are Not Traced

At one-second intervals across replicas, health checks would dominate trace volume and contain nothing.

`DOCKER.md` §10.1's intervals plus `MONITORING.md` §5.7's synthetic checks generate substantial traffic that has no diagnostic value in a trace.

## 10.7 Traces Contain No Secrets or Evidence

Span attributes are drawn from a fixed set, exactly as metric labels are.

| Never a Span Attribute |
|------------------------|
| Any token or credential |
| A full request or response body |
| A database query's bound parameters |
| Evidence content |
| A prompt or completion body |
| A scan target URL |
| An IP address |

`../08_SECURITY/SECRETS_MANAGEMENT.md` §8.3 excludes the same categories from error reports, and the reasoning is identical — a trace store is a third-party system holding whatever was attached.

## 10.8 Query Parameters Are Excluded

`DATABASE.md` §7.7 sets `log_parameter_max_length = 0` in PostgreSQL for the same reason.

A query span records the statement shape, not its values. `../08_SECURITY/SQL_INJECTION.md` §4.2 means the statement is fixed and only parameters vary — so the shape is sufficient for diagnosis and the values would carry evidence content or a search term.

---

# 11. Dashboards

## 11.1 The Set

| Dashboard | Audience | Answers |
|-----------|----------|---------|
| **Service health** | On-call | Is anything broken right now? |
| **API performance** | Engineering | Which routes are slow, and why? |
| **Scanner** | Engineering | Are scans completing correctly and within budget? |
| **Queues and workers** | On-call | Is work flowing? |
| **Data services** | Infrastructure | Are PostgreSQL and Redis healthy? |
| **Security signals** | Security | What is being probed? |
| **AI operations** | Engineering | Cost, latency, validation outcomes |
| **Reports** | Engineering | Generation throughput and failures |
| **Business** | Product | Growth, adoption, friction |
| **Capacity** | Infrastructure | What binds first? |

## 11.2 The Service Health Dashboard Is the Incident Entry Point

`../08_SECURITY/INCIDENT_RESPONSE.md` §5.2's triage step needs one view answering whether something is broken.

| Panel |
|-------|
| External uptime, per domain |
| API error rate and p95 latency |
| Container status |
| Database and Redis availability |
| Queue head age |
| Beat heartbeat age |
| Certificate days remaining |
| Active alerts |

## 11.3 The Security Dashboard Draws From the Audit Stream

`../08_SECURITY/AUDIT_LOGGING.md` §10 and `MONITORING.md` §8.1: security signals come from audit events rather than from sampled logs.

| Panel |
|-------|
| Authentication failure rate, and distribution across IPs |
| Refresh reuse detections |
| Ownership violations |
| Blocked URL targets and `target_now_private` |
| Verification failures per account |
| **Accounts registering the same domain** |
| AI safety gate triggers |
| Rate limiter fail-open events |
| Audit chain verification status |

## 11.4 The Domain-Registration Panel Is the Most Product-Specific

`../08_SECURITY/RATE_LIMITING.md` §11.2 and `MONITORING.md` §8.5.

Many accounts registering one domain is the earliest warning of coordinated targeting, visible before any scan runs. It is the panel that protects a third party rather than the platform, and it exists nowhere else in the observability stack.

## 11.5 The Capacity Dashboard Feeds Scaling Decisions

`SCALING.md` §4 derives capacity from measurement, and `../09_TESTING/LOAD_TESTING.md` §11 measures per-unit figures.

| Panel |
|-------|
| Worker utilization against measured concurrency turnover |
| Queue depth trend over 30 days |
| Database connection utilization |
| **Database cache hit ratio** — the primary vertical scaling indicator |
| Redis memory against `maxmemory` |
| Disk growth trend |
| Scans per day trend |

`DATABASE.md` §11.1 identifies cache hit ratio as the signal that PostgreSQL needs more memory, and `SCALING.md` §8 makes it the first vertical step.

## 11.6 Dashboards Are Version-Controlled

Definitions live in the repository and are deployed like any other configuration.

`README.md` §2.1's reproducibility requirement: a dashboard built by hand in a UI is lost when the monitoring stack is rebuilt, and it is the artifact people rely on most during an incident.

## 11.7 Every Dashboard Answers a Named Question

The table in §11.1 states each one's question.

A dashboard without a question accumulates panels nobody reads and becomes slower to load than useful. The question is what determines whether a proposed panel belongs.

---

# 12. Retention

## 12.1 Tiers

| Pillar | Resolution | Retention |
|--------|-----------|----------:|
| Metrics, raw | 15 s | 7 days |
| Metrics, 1 min | 1 min | 30 days |
| Metrics, 5 min | 5 min | 90 days |
| Metrics, 1 h | 1 h | **15 months** |
| Traces | Full | 7 days |
| Logs | Full | 30 days |
| Audit events | Full | 7 years |

## 12.2 Downsampling Preserves Long-Term Trends Affordably

Full-resolution metrics for fifteen months would be expensive and would answer no question that hourly resolution does not.

Fifteen months rather than twelve is what makes year-over-year comparison possible — comparing this July to last July requires more than twelve months of data.

## 12.3 Traces Are the Shortest-Lived and That Is Correct

Seven days. A trace answers "why was this request slow", which is a question asked while the problem is current.

`../09_TESTING/PERFORMANCE_TESTING.md` §11.5's benchmark results are retained a year for trend analysis; traces are for immediate diagnosis, and the aggregate trend lives in metrics.

## 12.4 Retention Contains No Personal Data at Any Tier

Metrics have no user, IP, or domain labels — §4.5. Traces have no URLs or identifiers — §10.7.

So `../08_SECURITY/PRIVACY.md` §8's data minimization is satisfied by the *content* constraint rather than by the duration, which is why fifteen months is acceptable here while thirty days is the limit for logs.

`../08_SECURITY/AUDIT_LOGGING.md` §9.1 uses the same resolution: minimize content, not duration, where the retention serves a real purpose.

---

# 13. What Is Deliberately Not Measured

| Not Measured | Reason |
|--------------|--------|
| Per-user request rates | `../08_SECURITY/PRIVACY.md` §7.3 |
| Per-domain scan counts | Customer data |
| Individual page-view sequences | Behavioural profiling |
| Session recordings | Same |
| Per-user feature usage | Same |
| Prompt or completion content | `../06_AI/PRIVACY.md` §9 |
| Evidence content | `../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.6 |
| Scan target URLs in traces | §10.3 |
| Full IP addresses | `../08_SECURITY/AUDIT_LOGGING.md` §7 |
| Per-check rule timing in production | §4.7 |

## 13.1 The Absence Is a Design Decision, Not a Gap

`../08_SECURITY/VERIFICATION.md` §12.8's argument applies: stating a limit is itself a control.

A future contributor wanting per-user metrics for a capacity investigation should find the reasoning here rather than concluding the label was overlooked — and should find §4.8's pointer to where that question is answered instead.

## 13.2 Third-Party Analytics Are Absent Entirely

`../08_SECURITY/PRIVACY.md` §7.4: no analytics scripts, no advertising pixels, no social embeds, no external fonts.

`../08_SECURITY/HEADERS.md` §5.6 enforces it structurally — `connect-src` lists only our own origins, so a tracker added later would be blocked by the CSP rather than silently working.

Observability is entirely first-party, which is why §4 and §10's constraints are ours to enforce rather than a vendor's to honour.

---

# 14. Rules

| Rule |
|------|
| Metrics explain symptoms; they do not generate alerts |
| Aggregatable values are metrics; readable values are logs |
| All three pillars share `request_id` |
| Latency is always a histogram, never a gauge |
| Every metric label is drawn from a fixed, bounded set |
| No metric carries a user, website, domain, IP, or identifier label |
| `rule_family` rather than `check_id` |
| `status_class` rather than `status` |
| Password verification duration is monitored for a **decrease** |
| Fail-open events are counters, never gauges |
| Scanner outbound request count is measured as an ethical commitment |
| AI metrics exclude all prompt and response content |
| A rising AI cache hit ratio is investigated, not celebrated |
| Score distribution excludes `null` |
| Business metrics are aggregate only |
| Traces cross the task boundary |
| Scan target URLs are never trace attributes |
| Tail-based sampling; 100% of errors and slow requests |
| Health checks are not traced |
| Span attributes exclude secrets, bodies, parameters, and evidence |
| Query bound parameters are not traced |
| Every dashboard answers a named question |
| Dashboards are version-controlled |
| Metrics are downsampled and retained 15 months |
| Traces are retained 7 days |
| Retention contains no personal data at any tier |
| What is not measured is documented with its reasoning |
| Observability is entirely first-party |

---

# 15. Summary

Observability is separated from alerting deliberately: metrics here exist to explain a symptom rather than to generate one, because alerting on every metric produces fatigue while having no metrics leaves an alert unexplainable. The boundary between pillars follows one rule — a value you want to aggregate is a metric, and a value you want to read is a log. Per-rule scan timing is a metric with the rule family as a label; a rule *failure* is a log line, because a failure is read individually.

The constraint that shapes the whole document is cardinality, and it is enforced for two reasons rather than one. Unbounded labels multiply time series and cost money, which is the familiar argument. The less familiar one is that a per-user request-rate metric retained for fifteen months **is a behavioural profile** — requiring its own lawful basis, retention policy, and place in a subject access response. So there is no `user_id`, no `domain`, no IP, and no user-supplied string in any label, and §4.8 states plainly what that costs: which user generates the most load is answerable from audit events, not from metrics, and that is the accepted trade.

Three metrics are unusual in what they watch for. Password verification duration is monitored for a **decrease**, because verification that got fast means Argon2 parameters were effectively lowered — the only metric here where a smaller number is the concern. Outbound scan request count measures the ethical commitment to respecting website availability rather than a performance property; a rise means the scanner became more intrusive, which is a product concern before an operational one. And a *rising* AI cache hit ratio is investigated rather than welcomed, because it could mean cache keys stopped varying — the class of defect where a metric improves because work stopped happening.

Traces carry one non-obvious exclusion: the scan target URL. A trace records that an outbound request occurred, its duration, and its status, but not where it went — because the customer's website portfolio is commercially sensitive and a trace store is not access-controlled the way the database is. The same reasoning excludes query bound parameters, since the statement shape is sufficient for diagnosis while the values would carry evidence content.

Retention differs across pillars for a reason worth stating: fifteen months of metrics is acceptable while thirty days is the limit for logs, because metrics contain no personal data at any tier. Minimization is satisfied by content rather than by duration — the same resolution the audit documentation reaches for its seven-year retention.

Finally, §13 documents what is deliberately not measured. A future contributor wanting a per-user metric for a capacity investigation should find the reasoning and the alternative rather than concluding the label was an oversight.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DOCKER.md`
- `DATABASE.md`
- `REDIS.md`
- `CELERY.md`
- `LOGGING.md`
- `MONITORING.md`
- `SCALING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../04_API/websites.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/CACHING.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../06_AI/PROVIDERS.md`
- `../06_AI/PRIVACY.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/EXPORTS.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/PASSWORD_POLICY.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/VERIFICATION.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/UNIT_TESTING.md`
- `../09_TESTING/INTEGRATION_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`
- `../09_TESTING/REGRESSION_TESTING.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Observability specification |
