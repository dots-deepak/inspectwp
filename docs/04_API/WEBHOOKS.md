# InspectWP - Webhooks

**Project:** InspectWP  
**Document:** Webhook Delivery Contract  
**Version:** 1.0  
**Status:** Approved — Phase 2 Capability  
**Owner:** Backend & Integrations Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies InspectWP's outbound webhook contract: how the platform notifies external systems that something happened, rather than waiting to be asked.

Webhooks are a **Phase 2** capability. `../00_OVERVIEW/02_ROADMAP.md` lists Webhooks under Phase 2 Notifications and again under the Phase 2 Public API. They are specified now, in Phase 1, for a specific architectural reason: the events webhooks deliver are the Domain Events already identified in `../01_ARCHITECTURE/DATA_MODEL.md` §22. Those events are emitted by Phase 1 services regardless of whether anyone is listening. Designing the delivery contract while the emission points are being built is far cheaper than retrofitting event emission into services that were never structured to produce it.

Nothing in this document requires Phase 1 implementation work beyond ensuring services emit the documented domain events. The delivery infrastructure — subscription management, signing, retry queues — is Phase 2.

---

# 2. Scope

## In Scope

- The event catalog and its relationship to the Domain Events in the Data Model
- The delivery payload envelope
- HMAC request signing and verification
- Retry, backoff, and failure handling
- Subscription management endpoints
- Delivery log and replay
- Consumer implementation requirements

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Inbound API endpoints | `API_GUIDELINES.md` and the resource documents |
| Email, Slack, and Teams notifications | `../00_OVERVIEW/02_ROADMAP.md` Phase 2; a separate notifications specification |
| Polling for scan completion, the Phase 1 mechanism | `API_GUIDELINES.md` §12 |
| Domain event definitions and business meaning | `../01_ARCHITECTURE/DATA_MODEL.md` §22 |
| Signing secret storage and rotation infrastructure | `../08_SECURITY/` |

---

# 3. Why Webhooks Exist

Phase 1 clients discover scan completion by polling `GET /scans/{scan_id}/status`. That is correct for a browser: a user is watching a progress indicator, and a two-second poll is cheap and simple.

It is wrong for a server-side consumer. A CI pipeline that blocks a deployment on a security scan, an agency's client-reporting system, or a Slack integration all share three properties that make polling unsuitable:

**They have no user waiting.** Nobody benefits from sub-second latency, so the poll frequency is pure overhead.

**They may be many.** A hundred integrations polling every two seconds is 180,000 requests per hour to learn about a handful of scans.

**They care about events, not state.** A CI system needs to know that a scan finished and whether it introduced a critical finding. Reconstructing "a critical finding appeared" from repeated state snapshots requires the consumer to maintain its own diffing logic — logic that InspectWP already has, because Verification Scans compare scans natively.

Webhooks invert the flow: InspectWP pushes the event once, when it happens, with the relevant data attached.

## 3.1 Webhooks Complement Polling, They Do Not Replace It

Polling remains supported indefinitely. Browser clients cannot receive webhooks, and a consumer that misses deliveries during an outage must be able to reconcile by reading current state. Every webhook payload therefore includes resource identifiers so a consumer can always fall back to the API as the authoritative source.

The webhook is a notification, not a substitute for the resource.

---

# 4. Event Catalog

## 4.1 Relationship to Domain Events

`../01_ARCHITECTURE/DATA_MODEL.md` §22 identifies seven important domain events. Each maps to a webhook event type, with additions where the roadmap requires finer granularity.

| Domain Event | Webhook Event Type | Phase |
|--------------|--------------------|-------|
| User Registered | — (not exposed; internal only) | — |
| Website Added | `website.created` | 2 |
| — | `website.verified` | 2 |
| Scan Started | `scan.started` | 2 |
| Scan Completed | `scan.completed` | 2 |
| — | `scan.failed` | 2 |
| Finding Detected | `finding.detected` | 2 |
| — | `finding.resolved` | 2 |
| — | `finding.reappeared` | 2 |
| Report Generated | `report.generated` | 2 |
| Verification Completed | `verification.completed` | 2 |
| — | `security_score.changed` | 2 |

`User Registered` is deliberately not exposed. It carries no resource a subscriber owns, and account lifecycle notifications belong to email rather than to an integration channel.

## 4.2 Event Types

| Event Type | Fires When | Typical Consumer |
|------------|-----------|------------------|
| `website.created` | A Website is registered | Asset inventory synchronization |
| `website.verified` | Ownership verification succeeds | Onboarding automation |
| `scan.started` | A Scan Session transitions to `running` | Progress dashboards |
| `scan.completed` | A Scan Session transitions to `completed` | CI gates, reporting pipelines |
| `scan.failed` | A Scan Session reaches `failed` or `timed_out` | Alerting, operational monitoring |
| `finding.detected` | A new Finding Instance is created | Issue trackers, security alerting |
| `finding.resolved` | A Finding transitions to `resolved` | Remediation tracking, SLA closure |
| `finding.reappeared` | A previously resolved finding is detected again | Regression alerting |
| `report.generated` | A Report reaches `completed` | Document delivery, client portals |
| `verification.completed` | A Verification Scan completes | Remediation workflow automation |
| `security_score.changed` | A completed scan changes the score beyond a threshold | Trend monitoring, executive alerting |

## 4.3 Event Granularity Decisions

**`finding.detected` fires per finding, not per scan.** A scan producing fourteen findings delivers fourteen events. This lets an issue-tracker integration create one ticket per finding without parsing an array, which is the dominant use case. Consumers that prefer a single event subscribe to `scan.completed`, whose payload carries the severity breakdown.

To bound volume, `finding.detected` supports a severity floor at subscription time. A consumer can subscribe to critical and high findings only, which is what most alerting integrations want.

**`finding.reappeared` is distinct from `finding.detected`.** `../03_DATABASE/finding_instances.md` §9 identifies "Reappeared" as a distinct verification outcome. A regression — an issue that was fixed and has returned — deserves different handling from a first detection, and forcing consumers to derive the distinction would duplicate logic the platform already has.

**`security_score.changed` carries a configurable threshold.** Every scan changes the score slightly. Firing on a one-point movement would produce noise, so the subscription specifies a minimum delta, default 5 points.

---

# 5. Delivery Payload

## 5.1 Envelope

Every delivery uses one envelope, so a consumer writes one parser.

```json
{
  "event_id": "evt_9f2c1b7e4d3a4f8eb1c25a6d7e8f9a0b",
  "event_type": "scan.completed",
  "api_version": "v1",
  "created_at": "2026-11-14T09:22:41Z",
  "subscription_id": "whs_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8",
  "delivery_attempt": 1,
  "data": {
    "scan": {
      "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "project_id": "8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f",
      "scan_number": 26,
      "scan_type": "full_scan",
      "scan_status": "completed",
      "security_score": 82,
      "grade": "B",
      "risk_level": "medium",
      "started_at": "2026-11-14T09:22:10Z",
      "completed_at": "2026-11-14T09:22:38Z",
      "duration_seconds": 28,
      "finding_count": 14,
      "critical_count": 1,
      "high_count": 3,
      "medium_count": 6,
      "low_count": 4,
      "info_count": 0,
      "rules_executed": 47,
      "rules_passed": 33,
      "rules_failed": 0,
      "scanner_version": "1.0.0",
      "rule_set_version": "2026.11.1"
    },
    "website": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "website_name": "Client A - Marketing Site",
      "primary_url": "https://example.com",
      "normalized_domain": "example.com"
    },
    "previous_scan": {
      "scan_id": "a1c3e5f7-9b2d-4e6a-8c1f-3d5b7a9c1e3f",
      "security_score": 79,
      "completed_at": "2026-11-07T09:14:09Z"
    }
  },
  "links": {
    "scan": "https://api.inspectwp.com/api/v1/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
    "findings": "https://api.inspectwp.com/api/v1/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e/findings",
    "dashboard": "https://app.inspectwp.com/websites/3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8/scans/b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e"
  }
}
```

## 5.2 Envelope Fields

| Field | Type | Description |
|-------|------|-------------|
| `event_id` | string | Unique delivery-independent event identifier, prefixed `evt_` |
| `event_type` | string | Event type from §4.2 |
| `api_version` | string | API version whose schemas the `data` object follows |
| `created_at` | timestamp | When the event occurred, not when it was delivered |
| `subscription_id` | string | Subscription that produced this delivery |
| `delivery_attempt` | integer | 1 on first attempt, incrementing on retry |
| `data` | object | Event-specific payload, keyed by resource type |
| `links` | object | Absolute URLs for follow-up API calls and for the dashboard |

## 5.3 Payload Design Decisions

**`api_version` is included.** The `data` object uses the same resource schemas as the REST API. A consumer that has pinned to `v1` needs to know that a delivered payload follows `v1` shapes. When `v2` exists, subscriptions declare their version and receive payloads accordingly, so a webhook consumer is never force-migrated by a platform release.

**`data` is keyed by resource type, not flattened.** A `scan.completed` payload contains `scan`, `website`, and `previous_scan` objects rather than prefixed fields. This keeps every resource representation identical to its REST equivalent, which means one type definition serves both.

**Related context is included, not just the primary resource.** `scan.completed` carries the website and the previous scan because every realistic consumer needs them. Requiring two follow-up API calls to render a useful notification would defeat the purpose.

**`previous_scan` enables regression detection without state.** A consumer can compare scores without storing history, which is exactly what a stateless CI gate needs.

**`links` are absolute.** A consumer should never have to construct a URL, and the dashboard link makes notifications actionable for humans reading them in Slack.

**Evidence is never included.** `finding.detected` carries identifiers, severity, and confidence, but not the evidence object. Evidence can contain response bodies and cookie values, and pushing it to an arbitrary HTTPS endpoint expands the disclosure surface unnecessarily. Consumers that need evidence fetch the finding through the authenticated API.

**Knowledge Base prose is never included.** Per `ADR-009`, findings reference Knowledge Base entries rather than duplicating their content. A `finding.detected` payload carries `knowledge_base_id` and `knowledge_base_version`; the article is retrieved from `/knowledge-base` if needed. Inlining it would both bloat payloads and break the historical-accuracy guarantee that versioned references provide.

## 5.4 Finding Event Payload

```json
{
  "event_id": "evt_7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d",
  "event_type": "finding.detected",
  "api_version": "v1",
  "created_at": "2026-11-14T09:22:31Z",
  "subscription_id": "whs_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8",
  "delivery_attempt": 1,
  "data": {
    "finding": {
      "finding_id": "c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
      "scan_session_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "rule_id": "FIL-006",
      "rule_version": "1.0.0",
      "knowledge_base_id": "KB-FIL-006",
      "knowledge_base_version": "1.0.0",
      "title": "Environment File Exposure",
      "category": "files_and_directories",
      "severity": "critical",
      "confidence": "high",
      "cvss_score": 9.1,
      "owasp_category": "A05",
      "cwe_id": "CWE-538",
      "status": "detected",
      "is_first_occurrence": true,
      "detected_at": "2026-11-14T09:22:31Z"
    },
    "website": {
      "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
      "website_name": "Client A - Marketing Site",
      "normalized_domain": "example.com"
    }
  },
  "links": {
    "finding": "https://api.inspectwp.com/api/v1/findings/c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e",
    "guidance": "https://api.inspectwp.com/api/v1/knowledge-base/KB-FIL-006/versions/1.0.0",
    "dashboard": "https://app.inspectwp.com/findings/c4e6a8b0-2d4f-4a6b-8c0e-1f3a5b7c9d1e"
  }
}
```

The `title` field is the one place a webhook payload carries text from the Knowledge Base. It is included because a notification with no human-readable label is unusable in Slack or an issue tracker, and a title is stable metadata rather than remediation guidance. The distinction matters: titles identify, guidance instructs, and only guidance is subject to the versioned-reference rule.

`is_first_occurrence` distinguishes a genuinely new issue from one seen on this website before, letting consumers suppress noise on recurring findings.

---

# 6. Delivery Mechanics

## 6.1 Request Format

```http
POST /webhooks/inspectwp HTTP/1.1
Host: consumer.example.com
Content-Type: application/json; charset=utf-8
User-Agent: InspectWP-Webhooks/1.0
X-InspectWP-Event-Id: evt_9f2c1b7e4d3a4f8eb1c25a6d7e8f9a0b
X-InspectWP-Event-Type: scan.completed
X-InspectWP-Signature: t=1794734561,v1=5257a869e7ecebeda32affa62cdca3fa51cad7e77a0e56ff536d0ce8e108d8bd
X-InspectWP-Delivery-Attempt: 1
X-InspectWP-Subscription-Id: whs_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8
Content-Length: 1847

{ "event_id": "evt_9f2c...", "...": "..." }
```

## 6.2 Delivery Requirements

| Property | Value |
|----------|-------|
| Method | `POST` |
| Endpoint scheme | HTTPS only; HTTP endpoints are rejected at subscription time |
| TLS validation | Certificates are validated; self-signed endpoints are rejected |
| Connection timeout | 5 seconds |
| Response timeout | 10 seconds |
| Maximum payload | 128 KB |
| Success criterion | Any `2xx` status |
| Redirects | Not followed |

Redirects are not followed because a redirect target is outside the URL the subscriber registered and validated. An endpoint that has moved must update its subscription.

## 6.3 Response Handling

| Consumer Response | Interpretation | Action |
|-------------------|----------------|--------|
| `2xx` | Delivered | Mark succeeded |
| `410 Gone` | Endpoint permanently retired | Disable the subscription, notify the owner |
| `4xx` other than `410`, `429` | Consumer misconfiguration | Retry per §7; count toward auto-disable |
| `429` | Consumer rate limited | Retry, honouring `Retry-After` |
| `5xx` | Consumer temporarily unavailable | Retry per §7 |
| Timeout or connection failure | Unreachable | Retry per §7 |

Consumers must respond quickly and process asynchronously. A consumer that performs slow work before responding will exceed the 10-second timeout and receive duplicate deliveries. The correct pattern is to verify the signature, enqueue the payload, and return `200` immediately.

---

# 7. Retry Policy

## 7.1 Schedule

Failed deliveries are retried with exponential backoff and jitter:

```
Attempt 1     immediately
Attempt 2     +30 seconds
Attempt 3     +2 minutes
Attempt 4     +10 minutes
Attempt 5     +1 hour
Attempt 6     +6 hours
Attempt 7     +24 hours
              │
              ▼
        Give up · mark failed · notify subscription owner
```

Total retry window is approximately 31 hours across seven attempts. This survives an overnight consumer outage without indefinite queueing.

Each delay carries ±20% jitter so that a consumer recovering from an outage does not receive every queued retry simultaneously.

## 7.2 Ordering

Delivery is **not** ordered. A consumer may receive `scan.completed` before a `finding.detected` from the same scan, because each delivery retries independently.

Ordered delivery would require blocking the queue on a single failing event, which turns one slow consumer into a platform-wide backlog. Consumers order events using `created_at` and the resource identifiers, which is why both are always present.

## 7.3 At-Least-Once Delivery

A consumer may receive the same `event_id` more than once — a delivery that succeeded but whose response was lost will be retried.

Consumers must be idempotent, keyed on `event_id`:

```
Receive delivery
      │
      ▼
Verify signature  ──── invalid ──►  return 401, do not process
      │
      ▼
event_id already processed?  ──── yes ──►  return 200, do nothing
      │
      no
      │
      ▼
Record event_id · enqueue work · return 200
```

At-least-once was chosen over at-most-once because a missed security finding is worse than a duplicate notification. In a security product that asymmetry is not close.

## 7.4 Automatic Disabling

A subscription is disabled automatically when:

| Condition | Threshold |
|-----------|-----------|
| Consecutive failed deliveries | 50 |
| Sustained failure duration | 7 days with no success |
| Explicit `410 Gone` | Immediate |

Disabling emails the subscription owner and sets `status` to `disabled`. Events are not queued for a disabled subscription — a consumer restored after a week would otherwise receive a flood of stale notifications. Missed events are recoverable from the delivery log (§9) and from the API.

---

# 8. Signing and Verification

Every delivery is signed so a consumer can prove the request came from InspectWP and was not modified. Without signing, a webhook endpoint is an unauthenticated write surface that any party who learns the URL can post to.

## 8.1 Signature Header

```
X-InspectWP-Signature: t=1794734561,v1=5257a869e7ecebeda32affa62cdca3fa51cad7e77a0e56ff536d0ce8e108d8bd
```

| Component | Meaning |
|-----------|---------|
| `t` | Unix epoch seconds at which the signature was generated |
| `v1` | HMAC-SHA256, hex-encoded, of the signed payload |

The scheme version prefix allows a future `v2` signature to be delivered alongside `v1` during a migration, so the algorithm can be changed without breaking consumers.

## 8.2 Signed Payload

```
signed_payload = t + "." + raw_request_body
signature      = HMAC_SHA256(signing_secret, signed_payload)
```

The timestamp is inside the signed material. Without it, a captured request could be replayed indefinitely and remain valid.

The **raw** body is signed. A consumer must compute the HMAC over the exact received bytes, before any JSON parsing. Re-serializing parsed JSON changes whitespace and key order and produces a different signature — this is the single most common webhook verification bug.

## 8.3 Verification Procedure

```
1. Extract t and v1 from X-InspectWP-Signature
2. Reject if |now - t| > 300 seconds          (replay protection)
3. signed_payload = t + "." + raw_body
4. expected = HMAC_SHA256(secret, signed_payload)
5. Compare expected with v1 in constant time
6. Reject if they differ
7. Check event_id against processed events    (idempotency)
8. Process
```

Steps 2 and 5 are both mandatory. Skipping the timestamp check permits replay; using a non-constant-time comparison permits a timing attack against the signature.

## 8.4 Reference Implementation

```python
import hashlib
import hmac
import time

TOLERANCE_SECONDS = 300


def verify_webhook(raw_body: bytes, signature_header: str, secret: str) -> bool:
    """Verify an InspectWP webhook signature.

    raw_body must be the exact bytes received, before JSON parsing.
    """
    parts = dict(
        piece.split("=", 1)
        for piece in signature_header.split(",")
        if "=" in piece
    )

    timestamp = parts.get("t")
    provided = parts.get("v1")
    if not timestamp or not provided:
        return False

    try:
        issued_at = int(timestamp)
    except ValueError:
        return False

    if abs(time.time() - issued_at) > TOLERANCE_SECONDS:
        return False

    signed_payload = timestamp.encode() + b"." + raw_body
    expected = hmac.new(
        secret.encode(), signed_payload, hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected, provided)
```

## 8.5 Secret Management

| Property | Value |
|----------|-------|
| Format | `whsec_` followed by 32 random bytes, base64url-encoded |
| Generation | Server-side at subscription creation |
| Visibility | Shown once, at creation; never retrievable afterwards |
| Storage | Hashed server-side; the plaintext is not recoverable |
| Rotation | Supported with an overlap window; two secrets are valid simultaneously |
| Per-subscription | Each subscription has its own secret |

During rotation, deliveries carry two signatures and a consumer that validates either one succeeds:

```
X-InspectWP-Signature: t=1794734561,v1=5257a869...,v1=9b3f1e7c...
```

Per-subscription secrets mean a compromised integration does not compromise the others.

---

# 9. Subscription Management

## 9.1 Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/v1/webhook-subscriptions` | List subscriptions |
| `POST` | `/api/v1/webhook-subscriptions` | Create a subscription |
| `GET` | `/api/v1/webhook-subscriptions/{subscription_id}` | Retrieve a subscription |
| `PATCH` | `/api/v1/webhook-subscriptions/{subscription_id}` | Update endpoint, events, or filters |
| `DELETE` | `/api/v1/webhook-subscriptions/{subscription_id}` | Delete a subscription |
| `POST` | `/api/v1/webhook-subscriptions/{subscription_id}/rotate-secret` | Begin secret rotation |
| `POST` | `/api/v1/webhook-subscriptions/{subscription_id}/test` | Send a test delivery |
| `POST` | `/api/v1/webhook-subscriptions/{subscription_id}/enable` | Re-enable after auto-disable |
| `GET` | `/api/v1/webhook-subscriptions/{subscription_id}/deliveries` | Delivery log |
| `POST` | `/api/v1/webhook-deliveries/{delivery_id}/replay` | Replay one delivery |

All endpoints follow the conventions in `API_GUIDELINES.md` and the pagination contract in `PAGINATION.md`.

## 9.2 Create a Subscription

```http
POST /api/v1/webhook-subscriptions
Authorization: Bearer <access_token>
Content-Type: application/json

{
  "endpoint_url": "https://consumer.example.com/webhooks/inspectwp",
  "description": "CI security gate",
  "event_types": [
    "scan.completed",
    "scan.failed",
    "finding.detected"
  ],
  "filters": {
    "project_ids": ["8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f"],
    "minimum_severity": "high",
    "minimum_score_delta": 5
  },
  "api_version": "v1"
}
```

```http
201 Created
Location: /api/v1/webhook-subscriptions/whs_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8

{
  "subscription_id": "whs_3f7c2a915b6d4e8fa1b2c3d4e5f6a7b8",
  "endpoint_url": "https://consumer.example.com/webhooks/inspectwp",
  "description": "CI security gate",
  "event_types": ["scan.completed", "scan.failed", "finding.detected"],
  "filters": {
    "project_ids": ["8f14e45f-ea1a-4b2c-9d3e-7a6b5c4d3e2f"],
    "minimum_severity": "high",
    "minimum_score_delta": 5
  },
  "api_version": "v1",
  "status": "active",
  "signing_secret": "whsec_dGhpcyBpcyBhIHNhbXBsZSBzZWNyZXQgdmFsdWU",
  "created_at": "2026-11-14T08:00:00Z",
  "last_delivery_at": null,
  "consecutive_failures": 0
}
```

`signing_secret` appears in this response only. It is never returned again by any endpoint. A lost secret is replaced through rotation, not recovered.

## 9.3 Filters

Filters bound delivery volume and are evaluated before a delivery is queued.

| Filter | Applies To | Effect |
|--------|-----------|--------|
| `project_ids` | All events | Deliver only for these projects |
| `website_ids` | All events | Deliver only for these websites |
| `minimum_severity` | `finding.*` | Deliver only at or above this severity, using the risk order in `FILTERING_AND_SORTING.md` §5.4.1 |
| `minimum_score_delta` | `security_score.changed` | Deliver only when the absolute change is at least this many points |
| `scan_types` | `scan.*` | Deliver only for these scan types |

Filtering at the source rather than in the consumer means a Slack integration interested in critical findings receives three deliveries per scan instead of forty.

## 9.4 Endpoint Validation

At subscription time the endpoint URL is validated with the same rules that protect the scanner, per `API_GUIDELINES.md` §15.1:

```
Rejected    http:// (non-TLS)
            localhost, *.local
            127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12,
            192.168.0.0/16, 169.254.0.0/16, ::1, fc00::/7
            ports other than 443
            credentials embedded in the URL
```

This is server-side request forgery prevention. A webhook subscription is an instruction to make an outbound request to a client-supplied URL, which is the textbook SSRF primitive. The same allowlist that prevents the scanner from probing internal infrastructure applies here, and it is re-checked at delivery time because DNS can change after registration.

## 9.5 Test Delivery

```http
POST /api/v1/webhook-subscriptions/{subscription_id}/test
```

Sends a synthetic `webhook.test` event with a valid signature and returns the consumer's actual response, so a developer can verify their handler before relying on real events:

```json
200 OK

{
  "delivery_id": "whd_5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f",
  "delivered_at": "2026-11-14T08:01:12Z",
  "response_status": 200,
  "response_time_ms": 143,
  "success": true
}
```

## 9.6 Delivery Log

```http
GET /api/v1/webhook-subscriptions/{subscription_id}/deliveries?limit=25
```

```json
{
  "data": [
    {
      "delivery_id": "whd_5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f",
      "event_id": "evt_9f2c1b7e4d3a4f8eb1c25a6d7e8f9a0b",
      "event_type": "scan.completed",
      "attempt": 1,
      "delivered_at": "2026-11-14T09:22:42Z",
      "response_status": 200,
      "response_time_ms": 143,
      "success": true,
      "next_retry_at": null
    },
    {
      "delivery_id": "whd_6d7e8f9a0b1c2d3e4f5a6b7c8d9e0f1a",
      "event_id": "evt_7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d",
      "event_type": "finding.detected",
      "attempt": 3,
      "delivered_at": "2026-11-14T09:25:11Z",
      "response_status": 503,
      "response_time_ms": 10000,
      "success": false,
      "error": "response_timeout",
      "next_retry_at": "2026-11-14T09:35:11Z"
    }
  ],
  "pagination": {
    "limit": 25,
    "has_more": true,
    "next_cursor": "eyJ2IjoxLCJzIjoiLWRlbGl2ZXJlZF9hdCIsImsiOls...",
    "prev_cursor": null,
    "total_count": null
  }
}
```

Delivery records are retained 30 days. Payloads are retained 7 days to support replay; response bodies are not stored, only status and timing.

## 9.7 Replay

```http
POST /api/v1/webhook-deliveries/{delivery_id}/replay
```

Re-sends a stored payload with a fresh signature and timestamp. Available for 7 days. The replayed delivery carries the original `event_id`, so an idempotent consumer that already processed it will correctly ignore it — which is the intended safety property.

---

# 10. Consumer Requirements

A conforming consumer must satisfy all of these. Each corresponds to a real failure mode.

| Requirement | Failure If Ignored |
|-------------|--------------------|
| Serve HTTPS with a valid certificate | Subscription rejected |
| Verify the signature on every request | Endpoint accepts forged events from anyone who learns the URL |
| Verify over the raw body, before parsing | Signature never matches |
| Enforce the 300-second timestamp tolerance | Captured requests replayable indefinitely |
| Compare signatures in constant time | Timing attack against the signature |
| Deduplicate on `event_id` | Duplicate tickets, duplicate alerts |
| Respond within 10 seconds | Timeouts and repeated redelivery |
| Process asynchronously after responding | Same as above |
| Return `2xx` only on successful acceptance | Lost events, because a `2xx` stops retries |
| Tolerate unknown event types | Breaks when new events are added |
| Tolerate unknown payload fields | Breaks under additive evolution, per `VERSIONING.md` §4.1 |
| Not assume ordering | Incorrect state derived from out-of-order events |
| Treat the API as authoritative | Divergence when deliveries are missed |
| Return `410 Gone` when retiring an endpoint | Retries continue for 31 hours per event |

---

# 11. Limits

| Limit | Free User | Premium User |
|-------|----------:|-------------:|
| Subscriptions | 0 | 10 |
| Event types per subscription | — | all |
| Deliveries per hour | — | 5,000 |
| Test deliveries per hour | — | 20 |
| Replays per hour | — | 100 |

Webhooks are a Premium capability, consistent with `../00_OVERVIEW/01_PRD.md` §6 placing API access and advanced integrations above the free tier.

Delivery volume counts against a per-account ceiling rather than per subscription, so ten subscriptions cannot multiply the outbound load tenfold.

---

# 12. Security Considerations

| Risk | Mitigation |
|------|------------|
| Forged events sent to a consumer endpoint | HMAC-SHA256 signature over the timestamped raw body |
| Replay of a captured delivery | Signed timestamp with a 300-second tolerance |
| Secret disclosure | Per-subscription secrets, shown once, stored hashed, rotatable with overlap |
| SSRF through subscription registration | Endpoint allowlist validated at creation and re-checked at delivery |
| Internal network probing through redirects | Redirects are not followed |
| Sensitive data leaving the platform | Evidence, Knowledge Base prose, tokens, and personal data are excluded from payloads |
| Delivery log as an information source | Response bodies are never stored |
| Amplification through many subscriptions | Per-account delivery ceiling |
| Cross-tenant leakage | Subscriptions are owned by a user and filtered through the same ownership chain as the REST API |
| Timing attack on verification | Constant-time comparison mandated and demonstrated in §8.4 |

The ownership point is worth stating plainly: a webhook subscription can never deliver an event for a resource its owner could not read through the API. Event fan-out resolves ownership using the same chain described in `AUTHENTICATION.md` §13.1, so the webhook channel introduces no new authorization path.

---

# 13. Phase 1 Preparation

Although delivery is Phase 2, three things are built in Phase 1 so that Phase 2 requires no service-layer rework.

**Domain events are emitted.** Services publish the events in §4.1 as in-process events at the points where state changes. In Phase 1 the only subscriber is the audit log; in Phase 2 a webhook dispatcher subscribes to the same stream. Retrofitting emission into services later would mean touching every state transition in the platform.

**Event payload builders exist.** The serializers that produce webhook `data` objects are the same resource serializers used by the REST API. Phase 1 builds them once; Phase 2 reuses them, which is what keeps webhook payloads and API responses structurally identical by construction rather than by discipline.

**Event identifiers are assigned at emission.** Every domain event receives an `event_id` when it occurs, so `created_at` reflects the moment of the event rather than the moment of delivery — and so audit records and future webhook deliveries share one identifier.

---

# 14. Testing Requirements

| Test | Assertion |
|------|-----------|
| Signature correctness | The reference implementation in §8.4 validates a real delivery |
| Raw-body signing | A re-serialized payload fails verification, proving raw bytes are signed |
| Timestamp tolerance | A signature older than 300 seconds is rejected |
| Constant-time comparison | Verification uses `compare_digest` |
| Retry schedule | Failed deliveries retry at the documented intervals with jitter |
| Retry exhaustion | The seventh failure marks the delivery failed and notifies the owner |
| Auto-disable | 50 consecutive failures disable the subscription |
| `410` handling | A `410` response disables the subscription immediately |
| Redirects not followed | A `302` is treated as a failure |
| Idempotency | Replay delivers the original `event_id` |
| Filter enforcement | `minimum_severity: high` suppresses medium and low findings |
| Severity ordering | Filtering uses risk order, not alphabetical order |
| SSRF rejection | Private, loopback, and non-TLS endpoints are rejected at creation |
| Delivery-time revalidation | An endpoint that begins resolving to private space stops receiving deliveries |
| Ownership isolation | No subscription receives an event for another tenant's resource |
| Payload exclusions | No payload contains evidence, Knowledge Base prose, or credentials |
| Secret rotation overlap | Both signatures validate during the overlap window |
| Payload schema parity | Webhook `data` objects validate against the REST resource schemas |

---

# 15. Summary

InspectWP webhooks push domain events to consumer HTTPS endpoints so server-side integrations do not have to poll. They are a Phase 2 capability, specified in Phase 1 because the events they carry are the Domain Events already emitted by Phase 1 services, and because retrofitting event emission is far more expensive than designing it in.

Every delivery uses one envelope carrying an `event_id`, an `event_type`, the API version whose schemas the payload follows, the event data keyed by resource type, and absolute links for follow-up. Payloads deliberately exclude evidence and Knowledge Base prose: evidence expands the disclosure surface, and inlining guidance would break the versioned-reference guarantee that keeps historical findings accurate under `ADR-009`.

Deliveries are signed with HMAC-SHA256 over a timestamped raw body, giving consumers both authenticity and replay protection, with per-subscription secrets that are shown once and rotatable with an overlap window. Delivery is at-least-once and unordered, because a missed security finding is worse than a duplicate notification and because ordered delivery would let one slow consumer create a platform-wide backlog. Consumers are therefore required to deduplicate on `event_id` and to treat the REST API as authoritative.

Subscription endpoints are validated against the same private-address allowlist that protects the scanner, and re-validated at delivery time. A webhook subscription is an instruction to make outbound requests to a client-supplied URL, which is the classic server-side request forgery primitive — so the control that makes passive scanning safe is the same control that makes webhooks safe.

---

# 16. Related Documents

- `API_GUIDELINES.md`
- `AUTHENTICATION.md`
- `ERROR_HANDLING.md`
- `PAGINATION.md`
- `FILTERING_AND_SORTING.md`
- `RATE_LIMITING.md`
- `VERSIONING.md`
- `scans.md`
- `findings.md`
- `reports.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DATA_MODEL.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../08_SECURITY/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Webhook Delivery contract (Phase 2 capability) |
