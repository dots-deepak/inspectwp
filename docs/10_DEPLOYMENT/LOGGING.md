# InspectWP - Logging

**Project:** InspectWP  
**Document:** Logging Configuration  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Infrastructure  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/ARCHITECTURE.md` §15 specifies the application log fields. `../08_SECURITY/AUDIT_LOGGING.md` §3 draws the line between application logs and audit events. This document is the deployment: where logs go, how they are formatted, how they rotate, and how they are shipped.

Two constraints from `../08_SECURITY/` shape everything here, and both are about what logs must *not* contain.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §7.1 requires redaction **before a record is constructed** rather than filtering at emission, because a filter applied late fails the moment someone adds a handler or enables a debug sink. And `../08_SECURITY/OUTPUT_ENCODING.md` §9.1 requires structured fields rather than interpolation, because a value containing newlines can forge log entries — and `../08_SECURITY/XSS.md` §5.7 notes a log viewer is a rendering destination, so an unescaped field is an XSS in the operations tooling.

---

# 2. Scope

## In Scope

- Structured logging format
- Log levels and their use
- Per-service configuration
- Correlation identifiers
- Redaction at construction
- Rotation and retention
- Shipping and aggregation
- What is never logged
- Log volume management

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Audit events | `../08_SECURITY/AUDIT_LOGGING.md` |
| Field definitions | `../01_ARCHITECTURE/ARCHITECTURE.md` §15 |
| Metrics and tracing | `OBSERVABILITY.md` |
| Alerting | `MONITORING.md` |
| Nginx log format | `NGINX.md` §4 |

---

# 3. Two Streams

`../08_SECURITY/AUDIT_LOGGING.md` §3 defines the separation. Restated here because the deployment differs.

| Property | Application Logs | Audit Events |
|----------|-----------------|--------------|
| Purpose | Diagnosis | Accountability |
| Destination | stdout → aggregator | `audit_events` table |
| Mutability | Rotating, discarded | Append-only, hash-chained |
| Retention | 30 days | 7 years |
| Volume | Millions/day | Thousands |
| Backed up | No — `BACKUPS.md` §3.4 | Yes, within the database |
| May be sampled | Yes | **No** |
| Evidence | **No** | Yes |

## 3.1 Application Logs Are Not Evidence

`../08_SECURITY/AUDIT_LOGGING.md` §3.2. A log line may be sampled, truncated by a shipper, lost during an aggregator outage, and is deleted after thirty days.

An audit event is written in the same transaction as the action it describes, is never sampled, and its absence is itself a signal.

Conflating them produces two failures: relying on a log line that was dropped, and paying seven years of storage for diagnostic noise.

## 3.2 Both Carry `request_id`

The identifier that joins them. `../04_API/ERROR_HANDLING.md` §10.3 makes it the support entry point, and `../06_AI/AI_ARCHITECTURE.md` §14.1 propagates it into AI jobs.

`../08_SECURITY/INCIDENT_RESPONSE.md` §5.4 depends on the pivot: an audit event stating "a scan was started" expands into the full request trace that produced it.

---

# 4. Format

## 4.1 JSON to stdout

Every service writes structured JSON to stdout. Nothing writes to a file.

```json
{
  "timestamp": "2026-07-31T14:22:05.118Z",
  "level": "INFO",
  "service": "api",
  "logger": "backend.services.scan",
  "event": "scan.enqueued",
  "request_id": "req_01J8Z9K2M4N6P8Q0R2S4T6V8W0",
  "user_id": "8f14e45f-ceea-467a-9e0c-4f2a1b8d3c77",
  "scan_session_id": "3b2f7a91-4c8e-4d05-b1a7-9e6f0d2c5811",
  "website_id": "c7d9e1a3-5b04-4f92-8a6e-2d1c7b9f4e35",
  "queue": "scans",
  "duration_ms": 12
}
```

## 4.2 Writing to stdout Is Required by the Read-Only Filesystem

`DOCKER_COMPOSE.md` §5.3 sets `read_only: true` on application containers.

An application that wrote log files would need a writable path, which would give an attacker with code execution somewhere to write. Logging to stdout is what makes the read-only root possible — a security property and an operational convention reinforcing each other.

## 4.3 The `event` Field Is a Stable Identifier

`scan.enqueued`, not "Scan enqueued successfully for website".

| Benefit |
|---------|
| Queryable without full-text search |
| Stable across message wording changes |
| Aggregatable into a metric |
| Translatable to an alert condition |

`MONITORING.md` §5 alerts on event names, so a reworded message does not break an alert.

## 4.4 Values Are Fields, Never Interpolated

```python
# Correct
logger.info("scan.rule_failed", rule_id=rule.check_id,
            error_class=type(exc).__name__, duration_ms=elapsed)

# Wrong
logger.info(f"Rule {rule.check_id} failed: {exc}")
```

`../08_SECURITY/OUTPUT_ENCODING.md` §9.1. The interpolated form permits a value containing newlines to create additional apparent log lines — a forged `INJECTED: admin login succeeded` entry.

Scanned-site content reaches log fields, per `../08_SECURITY/XSS.md` §5.7, so this is not hypothetical: a `Server:` banner containing CRLF would forge entries.

`../09_TESTING/SECURITY_TESTING.md` asserts that a value containing CRLF produces one log line, not two.

## 4.5 Scanned Content in a Field Is Bounded

256 characters, and never used as the `event` value.

`../08_SECURITY/AUDIT_LOGGING.md` §6.5. The `event` field is the one most likely to be rendered unescaped in a log viewer's UI, so attacker-influenced content never occupies it.

## 4.6 Timestamps Are UTC With Millisecond Precision

`../09_TESTING/TEST_DATA.md` §11.1 sets `TZ=UTC` in every environment.

Millisecond precision matters for ordering within a request: a sequence of log lines from one request must be orderable, and second precision loses that for anything fast.

---

# 5. Levels

| Level | Use | Volume |
|-------|-----|--------|
| `DEBUG` | Local development only | High |
| `INFO` | Normal operations, state transitions | Moderate |
| `WARNING` | Recoverable problems, degraded paths | Low |
| `ERROR` | Failures requiring attention | Very low |
| `CRITICAL` | Failures requiring immediate attention | Rare |

## 5.1 Production Runs at `INFO`

`ENVIRONMENT_VARIABLES.md` §6.3. `DEBUG` in production would produce unusable volume and, more seriously, would risk logging values that `DEBUG`-level statements are less careful about.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §8.2 additionally makes `DEBUG=true` with `ENVIRONMENT=production` a startup failure — that is FastAPI's debug mode rather than the log level, and both are refused.

## 5.2 Level Assignment for Specific Events

| Event | Level | Reasoning |
|-------|-------|-----------|
| Request completed | `INFO` | Normal |
| Scan completed | `INFO` | Normal |
| Rule failed within a scan | `WARNING` | Recoverable — `../02_SCANNER/RULE_ENGINE.md` §17 |
| Scan failed | `WARNING` | Expected outcome, not a platform fault |
| Validation rejected a request | `INFO` | Normal client behaviour |
| Authentication failed | `INFO` | Normal; the audit event carries the weight |
| Rate limit denied | `INFO` | Working as designed |
| **Rate limiter failed open** | **`ERROR`** | §5.3 |
| Ownership violation | `WARNING` | `../08_SECURITY/SECURITY_ARCHITECTURE.md` §11.4 |
| Blocked URL target | `WARNING` | SSRF probing signal |
| **Target now private** | **`ERROR`** | §5.4 |
| AI grounding rejected | `WARNING` | Routine individually |
| AI safety gate triggered | `ERROR` | Prompt injection signal |
| Unhandled exception | `ERROR` | — |
| Audit chain broken | `CRITICAL` | `../08_SECURITY/AUDIT_LOGGING.md` §8.7 |
| Database unreachable | `CRITICAL` | — |

## 5.3 A Rate Limiter Fail-Open Is `ERROR`, Not `WARNING`

`../08_SECURITY/RATE_LIMITING.md` §9.2: a silent fail-open is indistinguishable from having no rate limiting.

`WARNING` would be filtered into noise. `ERROR` reaches an alert, and `../09_TESTING/LOAD_TESTING.md` §10.2 additionally requires the alert to fire under load and be deduplicated per window — an alerting path that works in a quiet test can be swamped when thousands of requests each trigger the same event.

## 5.4 `target_now_private` Is `ERROR` Despite Being a Scan Failure

Other scan failures are `WARNING`. This one is not.

`../08_SECURITY/INPUT_VALIDATION.md` §6.6: it means a target that validated at registration resolved into private space at scan time — either a legitimate infrastructure change or an active DNS rebinding attempt, indistinguishable at detection.

`../08_SECURITY/AUDIT_LOGGING.md` §10.2 alerts on any occurrence, and the level is what routes it there.

## 5.5 Authentication Failures Are `INFO`

Counter-intuitive, and correct.

A failed login is normal user behaviour — a mistyped password. Logging it at `WARNING` would make the level meaningless through volume.

The security weight lives in the audit stream: `../08_SECURITY/AUDIT_LOGGING.md` §5.1's `auth.login_failed` events, aggregated and alerted per §10.2 of that document. The application log line exists for diagnosis, not for detection.

## 5.6 Levels Are Not a Substitute for Alert Conditions

A level indicates severity to a human reading logs. `MONITORING.md` §5 defines what pages.

Some `INFO` events matter in aggregate — authentication failures across many IPs — and some `WARNING` events matter individually. Conflating the two produces either alert fatigue or missed signals.

---

# 6. Redaction

## 6.1 At Construction, Not at Emission

`../08_SECURITY/SECRETS_MANAGEMENT.md` §7.1 and `../08_SECURITY/AUDIT_LOGGING.md` §6.1.

```python
# Correct — the value never enters the record
logger.info("ai.request_sent", provider=provider.name,
            model=model.id, token_estimate=count)

# Wrong — redaction as a post-filter
logger.info("ai.request_sent", config=provider.config)   # contains the key
```

A filter applied during emission fails the moment someone adds a handler ahead of it, changes the formatter, or enables a debug sink. Each of those is a routine change nobody would flag as security-relevant.

## 6.2 Never Logged

| Category | Examples |
|----------|----------|
| Credentials | Passwords, password hashes |
| Tokens | Access, refresh, reset, verification, share, API keys, and their hashes |
| Keys | Signing, encryption, provider |
| Headers | `Authorization`, `Cookie`, `Set-Cookie` |
| Bodies | Full request or response bodies |
| Evidence | Finding evidence content |
| Prompts | AI prompt and response bodies |
| Secrets | Any configuration value |
| Connection strings | With credentials — §6.4 |

## 6.3 Evidence Content Is Never Logged

`../08_SECURITY/SECURITY_ARCHITECTURE.md` §6.6 lists log capture as a **T6** disclosure path.

A log line about a finding records the finding identifier, the check identifier, and the severity. It does not record what the evidence contained — because evidence may contain a third party's credential.

## 6.4 Connection Strings Are the Common Slip

`../08_SECURITY/SECRETS_MANAGEMENT.md` §7.4. `DATABASE_URL` contains a password inline.

Any code path that logs a connection string — a startup message, a connection error, a pool exhaustion warning — logs the credential. The dangerous cases are **library-generated**, which no review of our own call sites would catch.

`../08_SECURITY/SECRETS_MANAGEMENT.md` §16.1 asserts against a full lifecycle capture including a connection failure, precisely because the leak comes from code we did not write.

## 6.5 A Safety Net Filter Exists and Is Not the Control

A pattern-based filter runs at emission, matching high-entropy strings, `Bearer` prefixes, and known key formats.

It catches a value that reached a record despite §6.1. It is a safety net rather than the control — a filter that runs late is exactly what §6.1 argues against relying on, and treating it as the primary defence would invite the failure it is designed to catch.

Any match is itself logged at `ERROR` with the field name, so the underlying construction bug is fixed rather than silently masked.

## 6.6 IP Addresses Are Truncated

`../08_SECURITY/AUDIT_LOGGING.md` §7. IPv4 to /24, IPv6 to /48, in application logs and session metadata.

`NGINX.md` §4.5 and §6.4 apply the same truncation at the edge, because Nginx's access log is a log — emitting full addresses there while truncating in the application would make the truncation decorative.

## 6.7 User Agents Are Reduced to a Family

`../08_SECURITY/PRIVACY.md` §7.2. A full string is a fingerprinting surface; `Chrome` is enough for diagnosis.

Applied in Nginx via a map — `NGINX.md` §6.4 — and in the application.

---

# 7. Per-Service Configuration

## 7.1 Backend

```python
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,   # request_id, user_id
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact_sensitive_fields,                    # §6.5 safety net
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(LOG_LEVEL),
    cache_logger_on_first_use=True,
)
```

## 7.2 `contextvars` Propagates the Request Identifier

Set once by middleware, available to every log call in the request without threading it through function signatures.

Without it, `request_id` would need to be a parameter on every function that logs — which means it is omitted somewhere, and that log line becomes uncorrelatable at exactly the moment correlation is needed.

## 7.3 Gunicorn and Uvicorn Access Logs Are Disabled

Nginx already logs every request — `NGINX.md` §4.

Duplicating it triples volume with no additional information, and the Nginx version has the truncated IP and reduced user agent that §6.6 and §6.7 require.

Application-level request logging is a single structured `request.completed` event emitted by middleware, which carries what Nginx cannot know: the resolved user, the route name, and the database time.

## 7.4 Celery

```python
worker_hijack_root_logger = False
worker_redirect_stdouts = False
```

Both disabled so Celery does not replace the structured configuration with its own format.

`worker_redirect_stdouts = False` is the important one: with it enabled, a `print()` in task code becomes a log line at `WARNING` with no structure, which pollutes the stream and is a plausible route for an unredacted value to appear.

## 7.5 Frontend

Server-side Next.js logs to stdout in the same JSON shape.

Client-side logging is deliberately minimal: `../05_FRONTEND/ERROR_BOUNDARIES.md` §9.3 excludes findings, evidence, and tokens from error reports, and `../08_SECURITY/SECRETS_MANAGEMENT.md` §8.3 extends the exclusion to environment variables and stack-frame locals — which most error-reporting SDKs capture by default.

## 7.6 PostgreSQL and Redis

| Service | Configuration |
|---------|--------------|
| PostgreSQL | `log_min_duration_statement = 500ms`, `log_lock_waits = on`, `log_checkpoints = on` |
| Redis | `loglevel notice` |

`DATABASE.md` §8.4 explains the 500 ms threshold: the slowest database target is 50 ms p95, so anything over 500 ms is an outlier worth seeing, and logging every statement would be unusable volume.

## 7.7 PostgreSQL Statement Logging Can Contain Data

A slow query log includes the statement text and, depending on configuration, bound parameter values.

Parameters are **not** logged: `log_parameter_max_length = 0`. A slow query over `finding_instances` would otherwise log evidence content or a search term, which §6.3 forbids.

The statement text alone is sufficient for diagnosis, since `../08_SECURITY/SQL_INJECTION.md` §4.2 means the statement is fixed and only the parameters vary.

---

# 8. Rotation and Retention

## 8.1 Container Log Rotation

`DOCKER_COMPOSE.md` §12.4:

```yaml
logging:
  driver: json-file
  options:
    max-size: "50m"
    max-file: "5"
    compress: "true"
```

## 8.2 Rotation Prevents a Disk-Full Outage

Without it, a container's JSON log file grows until the disk fills.

A full disk stops PostgreSQL — which is a total outage caused by a logging default. `MONITORING.md` §7 alerts on disk usage independently, because rotation limits per-container growth and does not bound total growth across many containers.

## 8.3 Retention Is Thirty Days

`ENVIRONMENT_VARIABLES.md` §6.14 and `../08_SECURITY/AUDIT_LOGGING.md` §9.

Local container files hold roughly 250 MB per service — enough for a few days. The aggregator holds thirty days.

## 8.4 Thirty Days Is a Deliberate Limit, Not a Storage Constraint

`../08_SECURITY/PRIVACY.md` §8 requires data minimization, and application logs contain truncated IP addresses, which are personal data.

`../08_SECURITY/AUDIT_LOGGING.md` §9.1 resolves the tension by minimizing audit content rather than duration, and by keeping diagnostic logs short-lived. Retaining them for a year would extend a personal-data record for no diagnostic benefit — thirty days spans any incident investigation.

## 8.5 Logs Are Not Backed Up

`BACKUPS.md` §3.4. Retention is the policy; a backup would extend it past the intended limit.

---

# 9. Shipping

## 9.1 Collection

```
Container stdout
      │
      ▼
Docker json-file driver           local buffer, rotated
      │
      ▼
Log shipping agent                tails, parses, forwards
      │
      ▼
Aggregator                        indexed, queryable, 30-day retention
      │
      ▼
Alerting                          MONITORING.md §5
```

## 9.2 Local Files Are the Buffer

The shipping agent tails the rotated files rather than intercepting stdout directly.

If the aggregator is unavailable, logs accumulate locally and are forwarded when it recovers. Intercepting stdout would lose them, and an aggregator outage would silently create a gap.

## 9.3 The Agent Runs With Read-Only Access

It needs to read log files and nothing else. No write access, no Docker socket.

Mounting the Docker socket into a log agent is common and grants effective root on the host — a log shipper with container-control capability is a substantial privilege for a component whose job is reading text files.

## 9.4 Sampling Is Permitted for `INFO`, Never for `WARNING` and Above

Under extreme volume, `INFO` events may be sampled.

`../08_SECURITY/AUDIT_LOGGING.md` §3.2 permits it precisely because application logs are not evidence. Anything at `WARNING` or above is never sampled — those are the levels §5.2 assigns to security signals.

The audit stream is never sampled at all.

## 9.5 A Shipping Failure Is Monitored

`MONITORING.md` §7. An agent that stops forwarding produces a silent gap: the platform works, logs are written locally, and nothing reaches the aggregator or the alerts built on it.

Every alert in `MONITORING.md` §5 that depends on log events would stop firing — which is indistinguishable from nothing going wrong.

## 9.6 The Aggregator Is a Rendering Destination

`../08_SECURITY/XSS.md` §5.7. Its web interface renders log fields, and a field containing markup is an XSS in the operations tooling, executing in whatever session an engineer is using.

InspectWP does not control the third-party viewer, so the control is at emission: structured fields, bounded length, and no attacker-influenced content in the `event` field — §4.4 and §4.5.

`../08_SECURITY/HEADERS.md` §8.2 makes the equivalent point about the CSP report viewer.

---

# 10. Volume

## 10.1 Expected

| Source | Per Day |
|--------|--------:|
| Nginx access | 500 MB |
| API | 300 MB |
| Frontend | 50 MB |
| Workers | 200 MB |
| PostgreSQL | 20 MB |
| Redis | 5 MB |
| **Total** | **~1.1 GB** |

Roughly 33 GB at thirty days.

## 10.2 Nginx Dominates

One line per request, and requests include every static asset.

`NGINX.md` §7.4 caches `/_next/static/` for a year with `immutable`, which removes revalidation requests and therefore log lines. The caching is a performance decision with a logging benefit.

## 10.3 Volume Growth Is Monitored, Not Only Disk Usage

A sudden increase usually means an error loop — a retry storm, a failing health check, a task crashing repeatedly.

`MONITORING.md` §7 alerts on the rate of change rather than only on the absolute figure, because a doubling is a signal well before the disk is threatened.

## 10.4 A Log Line Per Rule Would Be Too Much

Fourteen requests per scan across roughly forty rules produces a large number of potential log lines.

`../02_SCANNER/RULE_ENGINE.md` §22's logging is per scan, not per rule — a rule logs only on failure. `../09_TESTING/PERFORMANCE_TESTING.md` §8.2's per-rule timing lives in metrics rather than logs, which is `OBSERVABILITY.md` §5's distinction: a value you want to aggregate belongs in a metric, and a value you want to read belongs in a log.

---

# 11. Rules

| Rule |
|------|
| Application logs and audit events are separate streams |
| Application logs are not evidence and may be sampled |
| Every service writes structured JSON to stdout, never to a file |
| The `event` field is a stable identifier, not a message |
| Values are structured fields, never interpolated |
| Scanned content in a field is bounded to 256 characters |
| Scanned content never occupies the `event` field |
| Timestamps are UTC with millisecond precision |
| Production runs at `INFO` |
| A rate limiter fail-open is `ERROR` |
| `target_now_private` is `ERROR` |
| Authentication failures are `INFO`; the audit stream carries the weight |
| Levels are not alert conditions |
| **Redaction happens at record construction, not at emission** |
| The emission-time filter is a safety net and logs its own matches |
| Evidence content is never logged |
| Connection strings are logged without credentials |
| IP addresses are truncated in Nginx and in the application |
| User agents are reduced to a family in both |
| `request_id` propagates via `contextvars` |
| Gunicorn and Uvicorn access logs are disabled |
| Celery does not hijack the root logger or redirect stdout |
| PostgreSQL bound parameters are not logged |
| Container logs rotate at 50 MB across 5 files, compressed |
| Retention is 30 days, as a minimization limit |
| Logs are not backed up |
| Local files are the shipping buffer |
| The shipping agent has read-only access and no Docker socket |
| Sampling applies to `INFO` only, never `WARNING` and above |
| A shipping failure is monitored |
| Volume rate of change is monitored |
| Aggregatable values belong in metrics, not logs |

---

# 12. Summary

Logging is two streams that must not be conflated. Application logs are diagnostic, may be sampled, may be lost during an aggregator outage, and are deleted after thirty days — so they are explicitly **not evidence**. Audit events are written in the same transaction as the action they describe, are never sampled, and their absence is itself a signal. Conflating them produces both failures at once: relying on a log line that was dropped, and paying seven years of storage for diagnostic noise.

The redaction decision is the one that determines whether any of this is safe. Redaction happens **at record construction** rather than as a filter at emission, because a late filter fails the moment someone adds a handler, changes a formatter, or enables a debug sink — each a routine change nobody flags as security-relevant. An emission-time pattern filter does exist as a safety net, and it logs its own matches at `ERROR` so the underlying construction bug gets fixed rather than silently masked. Treating that net as the primary control would invite exactly the failure it exists to catch.

The leak most likely to actually occur comes from code we did not write. Connection strings contain a password inline, and a startup message, a connection error, or a pool exhaustion warning from a library logs it. That is why the assertion runs against a full lifecycle capture including an induced connection failure rather than against our own call sites.

Two level assignments look wrong and are deliberate. Authentication failures are `INFO`, because a mistyped password is normal behaviour and logging it at `WARNING` would make the level meaningless through volume — the security weight lives in the audit stream's aggregated alerting. Conversely, `target_now_private` is `ERROR` while other scan failures are `WARNING`, because it means a target that validated at registration resolved into private space at scan time: either an infrastructure change or an active DNS rebinding attempt, indistinguishable at detection.

Writing to stdout is not merely conventional here — it is what makes the read-only container filesystem possible. An application that wrote log files would need a writable path, which is somewhere an attacker with code execution could write. The security property and the operational convention reinforce each other.

Finally, the log aggregator is a rendering destination. Its web interface displays log fields, so a field containing markup is an XSS in the operations tooling, executing in an engineer's session. Since the third-party viewer is outside our control, the defence is at emission: structured fields, bounded length, and never allowing attacker-influenced content into the `event` field.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ENVIRONMENT_VARIABLES.md`
- `DOCKER_COMPOSE.md`
- `DATABASE.md`
- `NGINX.md`
- `BACKUPS.md`
- `MONITORING.md`
- `OBSERVABILITY.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/ERROR_HANDLING.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/AUDIT_LOGGING.md`
- `../08_SECURITY/SECRETS_MANAGEMENT.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/RATE_LIMITING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/SQL_INJECTION.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/INCIDENT_RESPONSE.md`
- `../09_TESTING/TEST_DATA.md`
- `../09_TESTING/SECURITY_TESTING.md`
- `../09_TESTING/PERFORMANCE_TESTING.md`
- `../09_TESTING/LOAD_TESTING.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Logging specification |
