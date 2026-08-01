# InspectWP - Audit Logging

**Project:** InspectWP  
**Document:** Audit Logging  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`ADR-010` makes completed scans, findings, and reports immutable. An immutable record of *what the system found* is undermined if the record of *who did what to it* can be altered — so `README.md` §3.2 treats immutable audit logs as load-bearing rather than as a compliance formality.

This document specifies the audit event catalogue, the separation between audit events and application logs, tamper resistance, redaction, retention, and the alerting signals derived from the stream.

It also discharges the IP address truncation specification deferred from `../04_API/AUTHENTICATION.md` §11.3, recorded in `README.md` §6.2.

Threats: **T10** audit tampering primarily; the stream is the detection layer for all ten, and `SECURITY_ARCHITECTURE.md` §7.1 shows it is the only layer covering every threat.

---

# 2. Scope

## In Scope

- The distinction between audit events and application logs
- The complete audit event catalogue
- The event record structure
- Redaction rules
- IP address truncation
- Append-only storage and hash chaining
- Retention
- Alerting signals
- Access to the audit stream

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Application log fields and levels | `../01_ARCHITECTURE/ARCHITECTURE.md` §15 |
| Log shipping and rotation | `../10_DEPLOYMENT/LOGGING.md` |
| Metrics and tracing | `../10_DEPLOYMENT/OBSERVABILITY.md` |
| Data retention as a privacy obligation | `PRIVACY.md` §8 |
| Incident procedures | `INCIDENT_RESPONSE.md` |

---

# 3. Two Streams, Two Purposes

```
┌────────────────────────────────────────────────────────────────┐
│ Application logs                                                │
│ Purpose:    diagnosis — why did this request behave this way?    │
│ Audience:   engineers, during and after an incident             │
│ Mutability: rotating files, shipped, eventually discarded        │
│ Retention:  30 days                                             │
│ Volume:     high — every request, many per request               │
│ Store:      files → aggregator                                   │
│ Owner:      ../01_ARCHITECTURE/ARCHITECTURE.md §15               │
├────────────────────────────────────────────────────────────────┤
│ Audit events                                                    │
│ Purpose:    accountability — who did what, when, to what?       │
│ Audience:   the affected user, an investigator, an auditor      │
│ Mutability: append-only, hash-chained, never modified            │
│ Retention:  7 years                                             │
│ Volume:     low — security-significant actions only              │
│ Store:      the audit_events table                              │
│ Owner:      this document                                        │
└────────────────────────────────────────────────────────────────┘
```

## 3.1 Why They Are Separate

The temptation is one stream with a severity field. It fails on four axes at once.

| Axis | Application Logs | Audit Events |
|------|-----------------|--------------|
| Mutability | Must rotate, or disks fill | Must never change |
| Retention | 30 days is generous | 7 years is required |
| Volume | Millions per day | Thousands |
| Query pattern | Time-ranged full-text | Indexed by actor and resource |

A single store either retains high-volume diagnostic logs for seven years — expensive and unnecessary — or discards audit records after thirty days, which defeats the purpose. And a rotating file cannot be hash-chained meaningfully, because rotation is a permitted deletion.

## 3.2 Application Logs Are Not Evidence

Worth stating so the distinction is not blurred in practice. An application log line is a diagnostic aid: it may be sampled, may be truncated by a shipper, may be lost during an aggregator outage, and is deleted after thirty days.

An audit event is a record. It is written in the same transaction as the action it describes, it is never sampled, and its absence is itself a signal.

## 3.3 Both Carry `request_id`

`../01_ARCHITECTURE/ARCHITECTURE.md` §15 puts it on every log line, and `../04_API/ERROR_HANDLING.md` §10.3 makes it the support entry point. Audit events carry it too.

One identifier joins the two streams, so an audit event stating "a scan was started" can be expanded into the full request trace that produced it — and `INCIDENT_RESPONSE.md` §5 relies on exactly that pivot for scoping.

---

# 4. Event Structure

```json
{
  "id": "01J8Z9K2M4N6P8Q0R2S4T6V8W0",
  "sequence": 4817293,
  "event_type": "auth.refresh_reuse_detected",
  "severity": "high",
  "occurred_at": "2026-07-31T14:22:05.118Z",
  "actor": {
    "type": "user",
    "id": "8f14e45f-ceea-467a-9e0c-4f2a1b8d3c77",
    "role": "premium_user",
    "session_id": "c7d9e1a3-5b04-4f92-8a6e-2d1c7b9f4e35"
  },
  "target": {
    "type": "auth_session",
    "id": "c7d9e1a3-5b04-4f92-8a6e-2d1c7b9f4e35"
  },
  "context": {
    "ip_prefix": "198.51.100.0/24",
    "user_agent_family": "Chrome",
    "request_id": "req_01J8Z9K2M4N6P8Q0R2S4T6V8W0"
  },
  "detail": {
    "revoked_session_count": 1,
    "reason": "consumed_token_presented"
  },
  "previous_hash": "3f7a2b91c8e4d05b1a79e6f0d2c5811a4b6c8d0e2f4a6b8c0d2e4f6a8b0c2d4e",
  "hash": "9e1a3c7d5b04f9288a6e2d1c7b9f4e35a1b2c3d4e5f60718293a4b5c6d7e8f90"
}
```

## 4.1 Field Purposes

| Field | Purpose |
|-------|---------|
| `id` | ULID — sortable, unique |
| `sequence` | Monotonic; a gap indicates deletion — §8.4 |
| `event_type` | Dotted namespace; the catalogue in §5 |
| `severity` | `info`, `warning`, `high`, `critical` |
| `occurred_at` | Server time, UTC, millisecond precision |
| `actor` | Who; `type` may be `user`, `system`, `anonymous`, `share_recipient` |
| `target` | What was acted on |
| `context` | Request-scoped, privacy-treated |
| `detail` | Event-specific, redacted |
| `previous_hash` | The prior record's hash — §8.3 |
| `hash` | This record's hash |

## 4.2 The Actor Type Matters

Four actor types, and the last two are the ones a simpler model would omit.

`system` covers scheduled scans, retention deletions, and automatic session revocations. Without it, those actions appear to have no actor, which reads as a gap.

`share_recipient` covers access via a share link — `../07_REPORTS/SHARING.md`. An unauthenticated party reading a report is precisely the access an owner most wants recorded, and it has no user identity to attribute.

## 4.3 `sequence` Is Separate From `id`

A ULID sorts by time and does not prove completeness. A monotonic integer does: record 4817292 followed by 4817294 means 4817293 is missing.

§8.4 covers detection. The two fields serve different purposes and both are needed.

---

# 5. Event Catalogue

## 5.1 Authentication

| Event | Severity |
|-------|----------|
| `auth.registered` | info |
| `auth.email_verified` | info |
| `auth.login_succeeded` | info |
| `auth.login_failed` | info |
| `auth.login_blocked` | warning |
| `auth.logout` | info |
| `auth.token_refreshed` | info |
| `auth.refresh_reuse_detected` | **high** |
| `auth.session_revoked` | info |
| `auth.all_sessions_revoked` | warning |
| `auth.password_changed` | warning |
| `auth.password_reset_requested` | info |
| `auth.password_reset_completed` | warning |
| `auth.password_rehashed` | info |
| `auth.email_change_requested` | warning |
| `auth.email_change_completed` | **high** |

`auth.email_change_completed` is `high` because the email address is the account recovery channel. Changing it changes who can recover the account, which is the most consequential single account modification available.

## 5.2 Authorization

| Event | Severity |
|-------|----------|
| `authz.ownership_violation` | warning |
| `authz.role_denied` | warning |
| `authz.plan_denied` | info |
| `authz.unverified_denied` | info |

`authz.ownership_violation` is recorded even though the client receives `404`. `../04_API/ERROR_HANDLING.md` §9.1 preserves the distinction internally, and `SECURITY_ARCHITECTURE.md` §11.4 explains why: collapsing both to `404` in the log would make cross-tenant probing invisible.

## 5.3 Resources

| Event | Severity |
|-------|----------|
| `project.created` / `updated` / `archived` / `deleted` | info |
| `website.registered` | info |
| `website.verification_requested` | info |
| `website.verification_succeeded` | info |
| `website.verification_failed` | info |
| `website.deleted` | info |
| `website.blocked_url_target` | **warning** |
| `scan.requested` | info |
| `scan.started` / `completed` | info |
| `scan.failed` | info |
| `scan.target_now_private` | **high** |
| `report.generated` | info |
| `report.downloaded` | info |
| `report.deleted` | info |
| `report.share_created` | warning |
| `report.share_accessed` | info |
| `report.share_revoked` | info |
| `export.requested` | info |

`website.blocked_url_target` and `scan.target_now_private` are the SSRF signals from `INPUT_VALIDATION.md` §6. The second is `high` because it means a target that validated at registration resolved into private space at scan time — which is either a legitimate infrastructure change or an active DNS rebinding attempt, and the two are indistinguishable at the moment of detection.

## 5.4 Administrative

| Event | Severity |
|-------|----------|
| `admin.user_listed` | warning |
| `admin.user_viewed` | warning |
| `admin.user_suspended` | **high** |
| `admin.user_reinstated` | **high** |
| `admin.user_role_changed` | **high** |
| `admin.user_deleted` | **critical** |
| `admin.kb_entry_created` / `updated` / `published` | warning |
| `admin.kb_version_released` | warning |
| `admin.data_export_generated` | **high** |
| `admin.data_deletion_executed` | **critical** |

Every administrative action is `warning` or above, including reads. `AUTHORIZATION.md` §11.2 requires it, and the reason is that administrative reads are the actions with no other check on them — an administrator listing users is legitimate and also what reconnaissance looks like.

## 5.5 Security Operations

| Event | Severity |
|-------|----------|
| `security.signing_key_rotated` | **high** |
| `security.storage_key_rotated` | **high** |
| `security.secret_rotated` | **high** |
| `security.rate_limit_fail_open` | **high** |
| `security.audit_chain_verified` | info |
| `security.audit_chain_broken` | **critical** |
| `security.csp_violation_spike` | warning |
| `security.incident_declared` | **critical** |
| `security.incident_resolved` | warning |

## 5.6 Privacy

| Event | Severity |
|-------|----------|
| `privacy.data_export_requested` | warning |
| `privacy.data_export_delivered` | **high** |
| `privacy.deletion_requested` | warning |
| `privacy.deletion_completed` | **high** |
| `privacy.retention_deletion_executed` | info |
| `privacy.consent_changed` | info |

`PRIVACY.md` §10 covers data subject requests. These events are what demonstrate the obligation was met, which is the practical form of GDPR accountability.

## 5.7 AI

| Event | Severity |
|-------|----------|
| `ai.generation_requested` | info |
| `ai.generation_completed` | info |
| `ai.generation_failed` | info |
| `ai.grounding_rejected` | warning |
| `ai.safety_gate_triggered` | **high** |
| `ai.provider_failover` | warning |
| `ai.budget_exhausted` | warning |

`ai.safety_gate_triggered` is `high` because it is the prompt-injection signal — `SECURITY_ARCHITECTURE.md` §11.3. `ai.grounding_rejected` at `warning` because a single rejection is routine and a rising rate is not, per `../06_AI/HALLUCINATION_PREVENTION.md` §11.

---

# 6. Redaction

## 6.1 Redaction Happens Before the Record Is Constructed

The same architectural rule as `SECRETS_MANAGEMENT.md` §7.1, restated because it applies to both streams and is the point on which the whole control depends.

```python
# Correct — the value never enters the record
emit_audit("auth.password_changed", actor=user,
           detail={"revoked_session_count": n})

# Wrong — filtering at write time
emit_audit("auth.password_changed", actor=user,
           detail={"request": request.json()})   # contains the password
```

A filter applied at write time fails the moment someone adds a handler, changes a serializer, or enables a debug sink. Constructing the record from named, reviewed fields means there is nothing to filter.

## 6.2 Never Recorded

| Category | Examples |
|----------|----------|
| Credentials | Passwords, password hashes |
| Tokens | Access, refresh, reset, verification, share, API keys, and their hashes |
| Keys | Signing, encryption, provider |
| Headers | `Authorization`, `Cookie`, `Set-Cookie` |
| Bodies | Full request or response bodies |
| Evidence | Finding evidence content — **T6** |
| Prompts | AI prompt or response bodies |
| Secrets | Any configuration value |

## 6.3 Evidence Is Never in an Audit Record

`SECURITY_ARCHITECTURE.md` §6.6 lists log capture as a **T6** disclosure path.

An audit event about a finding records the finding identifier, the check identifier, and the severity. It does not record what the evidence contained — because evidence may contain a third party's credential, and an audit record retained for seven years is the last place that should live.

## 6.4 Log Injection Is Prevented Structurally

Values are structured fields, never interpolated into a message. `OUTPUT_ENCODING.md` §9.1 covers the mechanics.

An interpolated value containing newlines can create additional apparent log lines — a forged `admin login succeeded` entry. In an audit stream that forgery would be worse than in a diagnostic log, because the audit stream is what an investigator trusts.

## 6.5 Scanned Content in Audit Records Is Bounded

Where an event must reference scanned content — a blocked URL, a failing check — the value is a structured field truncated to 256 characters.

It is never the event type and never a message string, because those are the fields most likely to be rendered unescaped in whatever tool an operator uses. `XSS.md` §5.7 covers the log-viewer XSS concern.

---

# 7. IP Address Truncation

This section discharges the deferral from `../04_API/AUTHENTICATION.md` §11.3.

## 7.1 The Rule

| Context | Treatment |
|---------|-----------|
| Application logs | Truncated — IPv4 to /24, IPv6 to /48 |
| Session metadata | Truncated |
| Audit events, general | Truncated |
| Audit events, security-significant | **Full address**, shorter retention — §7.3 |
| Rate limiting | Full address in Redis, TTL-bounded, never persisted |
| Error reports | Truncated |
| Metrics | Never present |

```
203.0.113.47              →  203.0.113.0/24
2001:db8:85a3:8d3::1319   →  2001:db8:85a3::/48
```

## 7.2 Why Truncate

An IP address is personal data under GDPR. `PRIVACY.md` §5 requires data minimization, and full-precision addresses across every log line for thirty days is more precision than diagnosis needs.

A /24 prefix retains what matters operationally: geographic region, network operator, and enough identity to correlate a pattern across requests. It removes the ability to attribute a specific request to a specific household connection.

## 7.3 Two Event Classes Retain the Full Address

| Event | Reason |
|-------|--------|
| `auth.refresh_reuse_detected` | Probable token theft; the source is the investigation |
| `security.incident_declared` and events linked to it | An incident requires precise attribution |

For these, the full address is retained for **90 days** and then truncated in place — the only permitted modification to an audit record, and it is a defined, audited, chain-preserving transformation rather than an edit. §8.6 covers how the chain accommodates it.

**The trade.** Truncating everything would make theft investigation substantially harder; retaining everything at full precision for seven years is disproportionate. Two named exceptions with a short window is the narrowest form of the exception that still serves the purpose.

## 7.4 Rate Limiting Needs Full Precision and Does Not Persist

`../04_API/RATE_LIMITING.md` §4 buckets by full client IP, because a /24 bucket would group unrelated users behind one operator and produce false denials.

Those values live only in Redis, expire with the rate limit window, and are never written to an audit record or a log line. Precision where it is functionally required, no retention.

## 7.5 User Agent Is Reduced to a Family

The full string is a fingerprinting surface. `Chrome`, `Firefox`, `Safari`, `Edge`, `Other` is enough for a user to recognise a session in the listing that `AUTHENTICATION.md` §10.3 provides, without retaining a device fingerprint.

---

# 8. Tamper Resistance

## 8.1 Append-Only by Construction

| Control | Mechanism |
|---------|-----------|
| No update path | No service method, no endpoint modifies an audit record |
| No delete path | Except retention, which is `system`-actor and audited |
| Database permission | The application role lacks `UPDATE` and `DELETE` on `audit_events` |
| No soft delete | `../03_DATABASE/DATABASE_SCHEMA.md` §12 excludes audit tables |

## 8.2 The Database Permission Is the Real Control

`SQL_INJECTION.md` §10.2 names it as the most valuable single grant decision on the platform.

An application with no `UPDATE` or `DELETE` on `audit_events` cannot modify an audit record through any bug, any injection, or any well-intentioned refactor. The capability does not exist in the credential the application holds.

**This is why it matters more than hash chaining.** Chaining *detects* tampering; the permission *prevents* it. Detection is what remains if the database itself is compromised, which is the case chaining exists for.

## 8.3 Hash Chaining

Each record's hash covers its own content and the previous record's hash:

```
hash(n) = SHA-256( canonical_json(record_n_without_hash) || hash(n-1) )
```

```
record 1 ──hash₁──┐
                  ▼
record 2 (previous_hash = hash₁) ──hash₂──┐
                                          ▼
record 3 (previous_hash = hash₂) ──hash₃──┐
                                          ▼
                                       record 4 …
```

Altering record 2 changes `hash₂`, which invalidates record 3's `previous_hash`, and every record after it. There is no way to alter one record without recomputing the entire subsequent chain — and recomputing it requires `UPDATE`, which §8.2 denies.

## 8.4 Verification and Gap Detection

| Check | Cadence |
|-------|---------|
| Chain verification over the most recent day | Hourly |
| Full chain verification | Daily |
| `sequence` continuity | With every verification |
| Chain-head hash recorded externally | Daily |

A gap in `sequence` means a record was deleted. Chaining alone would not catch a deletion at the tail, because the remaining chain stays internally consistent — which is precisely why §4.3 keeps `sequence` as a separate field.

## 8.5 The Chain Head Is Recorded Externally

Daily, the current head hash is written to a location the application cannot modify — an append-only external log or a monitoring system.

Without this, an attacker with full database control could rewrite every record and recompute the whole chain, producing a consistent but false history. An externally recorded head from before the rewrite proves the current chain does not match.

This is the control that makes chaining meaningful against a total database compromise rather than only against partial tampering.

## 8.6 The Truncation Transformation Preserves the Chain

§7.3's 90-day IP truncation modifies a record, which §8.1 forbids.

It is handled as a defined exception: the transformation writes a new `privacy.retention_truncation_applied` audit event naming the affected record, and the original record's hash is retained alongside the truncated content. The chain continues to verify against the original hash, and the transformation is itself auditable.

A modification that breaks the chain silently would be worse than retaining the address. Making the exception explicit and self-documenting is what keeps §8.4's verification meaningful.

## 8.7 If the Chain Breaks

`security.audit_chain_broken` at `critical`, paging immediately.

`INCIDENT_RESPONSE.md` §7.6 treats it as a suspected compromise until proven otherwise. The benign explanations — a migration bug, storage corruption — are established by investigation, not assumed.

---

# 9. Retention

| Stream | Retention | Basis |
|--------|-----------|-------|
| Application logs | 30 days | Diagnostic usefulness |
| Audit events | 7 years | Accountability and compliance readiness |
| Full IP in the two exception events | 90 days, then truncated | §7.3 |
| Rate limit counters | Window TTL | Functional |
| CSP reports, aggregated | 90 days | Trend analysis |

## 9.1 Seven Years

Longer than most retention periods, and chosen because the audit stream is the only record of who accessed what.

`PRIVACY.md` §8 records the tension with data minimization and resolves it: the audit stream is minimized in *content* — truncated addresses, no evidence, no bodies — rather than in duration. A record of an access is not the accessed data, and the accountability purpose requires it to outlive the data it describes.

## 9.2 Retention Deletion Is Itself Audited

`privacy.retention_deletion_executed` with an actor of `system`, recording the count and the criteria.

Otherwise the audit stream's own boundary is unexplained — an investigator finding no records before a date cannot distinguish retention from deletion.

## 9.3 Deletion Requests Do Not Erase Audit Records

`PRIVACY.md` §10.5 covers the reasoning. A user's right to erasure removes their personal data; it does not remove the record that an administrator suspended an account or that a report was accessed.

The audit record is retained with the user identifier replaced by a stable pseudonym, so the sequence of events remains reconstructible while the personal data is gone. GDPR Article 17(3)(b) supports retention where processing is necessary for compliance with a legal obligation, and the accountability requirement in Article 5(2) is that obligation.

---

# 10. Alerting

## 10.1 Immediate Page

| Event | Threat |
|-------|--------|
| `security.audit_chain_broken` | T10 |
| `admin.user_deleted` | T8 |
| `admin.data_deletion_executed` | T8 |
| `security.incident_declared` | — |
| `security.rate_limit_fail_open` | All |

## 10.2 Threshold Alerts

| Signal | Threshold | Threat |
|--------|-----------|--------|
| `auth.login_failed` across many IPs and emails | Rate-based | T3 stuffing |
| `auth.login_blocked` on one email | 3 in an hour | T3 targeted |
| `auth.refresh_reuse_detected` | Any occurrence | T3 theft |
| `authz.ownership_violation` | 10 per user per hour | T4, T7 |
| `website.blocked_url_target` | 5 per user per hour | T1 probing |
| `scan.target_now_private` | Any occurrence | T1 rebinding |
| `website.verification_failed` across domains | 10 per user per day | T5 |
| Many users registering one domain | 3 in an hour | **T5** |
| `ai.safety_gate_triggered` | Any occurrence | T2 |
| `ai.grounding_rejected` rate | Above baseline | T2 or regression |
| `admin.user_listed` | Volume anomaly | T8 |
| `report.share_accessed` from many distinct prefixes | Per share link | Link leaked |

## 10.3 The Domain-Registration Signal Is the Earliest Warning

`RATE_LIMITING.md` §11.2 explains why: many accounts registering one domain in a short window is the observable precursor to coordinated targeting, and it appears **before** any scan runs.

It is actionable only because verification gates production scanning, per `../04_API/websites.md` §8.1. Without that gate the attack would already be underway by the time the signal appeared.

## 10.4 Share-Link Access Patterns

A single share link accessed from many distinct network prefixes suggests the link has been forwarded or posted publicly.

`../07_REPORTS/SHARING.md` makes every access logged, and this is the value of that: the owner can be notified that a report they shared with one recipient is being read by many.

---

# 11. Access to the Audit Stream

## 11.1 Who Sees What

| Consumer | Access |
|----------|--------|
| The user | Their own security events — logins, sessions, credential changes, share access |
| Administrator | Platform-level and administrative events; **not** tenant resource events |
| Security engineering | Full, read-only, and their access is itself audited |
| Automated alerting | Full, read-only, non-interactive |

## 11.2 Administrators Do Not See Tenant Resource Events

`AUTHORIZATION.md` §4.2's rule applies to the audit stream.

An administrator cannot read a customer's findings, so they must not read the audit events describing that customer's scans and reports either — a stream of `scan.completed` events with website identifiers would reconstruct part of what the direct access rule denies.

Administrative and platform events are visible; tenant resource events are not.

## 11.3 Users Seeing Their Own Events Is a Security Feature

`AUTHENTICATION.md` §10.3 makes session listing a detection control performed by the person best placed to act.

The same applies here: a user who can see their own login history notices a login they did not make. That is the earliest available detection for an individual account compromise, and no monitoring system is better positioned to make the judgement.

## 11.4 Reading the Audit Stream Is Audited

Security engineering access produces its own audit event.

Without it, the one role with full visibility is the one role whose activity is invisible — and the audit stream's purpose is defeated for the actor with the most access.

---

# 12. Rules

| Rule | Threat |
|------|--------|
| Audit events and application logs are separate streams | T10 |
| Audit events are written in the same transaction as the action | Integrity |
| Every security-significant action produces an audit event | All |
| Every administrative action is `warning` or above, including reads | T8 |
| `authz.ownership_violation` is recorded despite the client seeing `404` | T4, T7 |
| Redaction happens before the record is constructed | T9 |
| Evidence content never appears in an audit record | T6 |
| Values are structured fields, never interpolated | T10 |
| Scanned content in a record is bounded and never the message | T2 |
| IP addresses are truncated to /24 and /48 | Privacy |
| Two named event classes retain the full IP for 90 days | Investigation |
| Rate limiting uses full precision and never persists it | Privacy |
| User agents are reduced to a family | Privacy |
| The application role lacks `UPDATE` and `DELETE` on audit tables | **T10** |
| Records are hash-chained | T10 |
| A monotonic sequence detects deletion | T10 |
| The chain head is recorded externally, daily | **T10** |
| The chain is verified hourly and fully daily | T10 |
| A chain break is `critical` and pages immediately | T10 |
| IP truncation is a defined, audited, chain-preserving transformation | T10 |
| Audit events are retained 7 years | Accountability |
| Retention deletion is itself audited | T10 |
| Erasure requests pseudonymize rather than delete audit records | Accountability |
| Administrators do not see tenant resource events | T4 |
| Users can see their own security events | Detection |
| Security engineering access to the stream is audited | T10 |

---

# 13. Verification

| Assertion | Type |
|-----------|------|
| Every event type in the catalogue is emitted by at least one code path | Automated |
| Every emitted event type appears in the catalogue | Automated |
| An audit event and its action commit atomically | Automated |
| A failed action emits no success event | Automated |
| The application role cannot `UPDATE` an audit record | Automated, integration |
| The application role cannot `DELETE` an audit record | Automated, integration |
| Chain verification passes over a generated corpus | Automated |
| Altering one record's content fails verification | Automated |
| Deleting a record is detected by the sequence check | Automated |
| The externally recorded head matches the computed head | Automated, daily |
| IP addresses in audit records are prefixes, not full addresses | Automated |
| The two exception events retain the full address | Automated |
| An IP truncation transformation preserves chain verification | Automated |
| No audit record contains a token, hash, secret, or evidence content | Automated, corpus scan |
| A value containing CRLF produces one record, not two | Automated |
| An administrator cannot query tenant resource events | Automated |
| A user can query only their own events | Automated |
| Security engineering access emits an audit event | Automated |
| Retention deletion emits an audit event with a count | Automated |
| An erasure request pseudonymizes rather than deletes | Automated |

## 13.1 The Catalogue Is Asserted Bidirectionally

Both directions matter. An event type in the catalogue with no emitting code path is documentation describing something that does not happen. An emitted event type absent from the catalogue is an undocumented record that alerting will not recognise.

`VERIFICATION.md` §17.2 enforces both, which is what keeps the catalogue accurate as the platform grows rather than accurate on the day it was written.

---

# 14. Summary

Two streams, and the separation is not organizational tidiness. Application logs must rotate or disks fill, are useful for thirty days, arrive in millions per day, and are queried by time range. Audit events must never change, are required for seven years, arrive in thousands, and are queried by actor and resource. A single store with a severity field fails on all four axes at once — and a rotating file cannot be hash-chained meaningfully, because rotation is a permitted deletion.

Tamper resistance rests on a database permission rather than on cryptography, and the ordering is deliberate. The application role has no `UPDATE` or `DELETE` on `audit_events`, so no bug, no injection, and no well-intentioned refactor can modify a record — the capability does not exist in the credential the application holds. Hash chaining *detects* tampering; the missing grant *prevents* it, and prevention is the stronger control. Chaining earns its place for the case the permission cannot cover: a compromise of the database itself. Two details make it real rather than decorative — a monotonic sequence, because chaining alone cannot detect a deletion at the tail where the remaining chain stays internally consistent, and a daily externally-recorded chain head, because an attacker with full database control could otherwise rewrite everything and recompute a consistent but false history.

The IP truncation specification deferred from the API documentation resolves as truncation almost everywhere — /24 and /48, which retains network operator and region while removing attribution to a specific connection — with two named exceptions. Refresh-token reuse detection and events linked to a declared incident retain the full address for ninety days, because the source is the investigation. Truncating everything would make theft investigation substantially harder; retaining everything at full precision for seven years is disproportionate; two exceptions with a short window is the narrowest version that still works. Rate limiting is the separate case: it needs full precision to avoid grouping unrelated users behind one operator, and it satisfies privacy by never persisting the value beyond a Redis TTL.

The seven-year retention sits in genuine tension with data minimization, and it is resolved by minimizing *content* rather than duration. Truncated addresses, browser families instead of user-agent strings, no evidence, no bodies, no tokens. A record that an access occurred is not the accessed data, and the accountability purpose requires it to outlive what it describes — which is also why an erasure request pseudonymizes audit records rather than deleting them.

Finally, two access decisions follow from rules established elsewhere and are easy to get wrong here. Administrators see platform and administrative events but not tenant resource events, because a stream of `scan.completed` records with website identifiers would reconstruct part of what the direct-access denial exists to prevent. And security engineering's own reads produce audit events, because otherwise the one role with full visibility is the one role whose activity is invisible.

---

# 15. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `JWT.md`
- `RATE_LIMITING.md`
- `INPUT_VALIDATION.md`
- `OUTPUT_ENCODING.md`
- `SQL_INJECTION.md`
- `XSS.md`
- `SECRETS_MANAGEMENT.md`
- `ENCRYPTION.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/websites.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/SHARING.md`
- `../10_DEPLOYMENT/LOGGING.md`
- `../10_DEPLOYMENT/OBSERVABILITY.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Audit Logging specification; discharges IP truncation deferred from `../04_API/AUTHENTICATION.md` §11.3 |
