# InspectWP - Rate Limiting Security

**Project:** InspectWP  
**Document:** Rate Limiting and Abuse Prevention  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

Rate limiting in most products protects the product. In InspectWP it protects two parties, and the second one has no account and never agreed to anything: the websites the platform scans.

`../04_API/RATE_LIMITING.md` is the authoritative **contract** — buckets, limits, headers, response codes, the Redis algorithm. This document specifies the abuse threat model, why each limiting dimension exists, and which control discharges the ethical commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13.

Threats: **T5** — attack amplification — primarily, and **T3** contributing.

---

# 2. Scope

## In Scope

- The abuse threat model
- The three limiting dimensions and why each is insufficient alone
- Authentication-specific limiting
- The per-domain outbound control
- Fail-open and fail-closed reasoning
- Abuse detection signals
- Response information discipline

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Bucket definitions, limits, headers | `../04_API/RATE_LIMITING.md` |
| Login threat model | `AUTHENTICATION.md` §4 |
| Password throttling policy | `PASSWORD_POLICY.md` §7 |
| Quota as a commercial construct | `../04_API/RATE_LIMITING.md` §7 |
| Edge-layer limiting | `../10_DEPLOYMENT/NGINX.md` |
| Scan execution bounds | `../02_SCANNER/RULE_ENGINE.md` §20 |

---

# 3. Threat Model

| # | Attack | Threat | Section |
|---|--------|--------|---------|
| E1 | Brute-force one account's password | T3 | §6 |
| E2 | Credential-stuff many accounts | T3 | §6.3 |
| E3 | Enumerate resources by high-volume probing | T7 | §5.4 |
| E4 | Exhaust platform capacity with expensive requests | Availability | §5.3 |
| E5 | Direct sustained scan traffic at one third-party domain | **T5** | §7 |
| E6 | Coordinate many accounts against one domain | **T5** | §7.3 |
| E7 | Consume AI budget through repeated generation | Cost | §8 |
| E8 | Exhaust worker capacity, delaying other tenants | Availability | §8.2 |
| E9 | Evade per-IP limits by rotating source addresses | T5, T3 | §5.5 |
| E10 | Spoof `X-Forwarded-For` to evade per-IP limits | T5, T3 | `API_SECURITY.md` §12 |
| E11 | Exceed a quota by racing concurrent requests | T8 | §9.3 |
| E12 | Exploit a Redis outage to act unlimited | All | §9 |

---

# 4. The Three Dimensions

```
┌─────────────────────────────────────────────────────────────┐
│ Dimension 1 · Per Identity                                   │
│ Who is asking?  IP for anonymous, user for authenticated      │
│ Protects: the platform                                        │
│ Insufficient alone: E6, E9                                    │
├─────────────────────────────────────────────────────────────┤
│ Dimension 2 · Per Resource                                   │
│ What is being acted on?  website, domain                      │
│ Protects: third parties                                       │
│ The only control that addresses E6                            │
├─────────────────────────────────────────────────────────────┤
│ Dimension 3 · Per Capacity                                   │
│ What does the platform have available?  workers, AI budget    │
│ Protects: tenant fairness                                     │
│ Insufficient alone: E5 against a single domain                │
└─────────────────────────────────────────────────────────────┘
```

## 4.1 Why Three Dimensions Rather Than One

A single per-user limit is the conventional design and it fails against InspectWP's distinctive threat.

`../03_DATABASE/websites.md` §5 permits different users to monitor the same public website — which is correct, since two agencies may legitimately both audit a client's site. So twenty accounts each scanning `example.com` once satisfies every per-user limit while directing twenty simultaneous scans at one server.

Only a per-resource dimension sees that. §7 is where it lives.

## 4.2 The Dimensions Are Independently Sufficient to Deny

A request must satisfy all applicable limits. Satisfying two and failing one is a denial.

This matters because the dimensions have different owners and different reasoning. A generous per-user limit does not weaken the per-domain ceiling, which means commercial decisions about plan generosity cannot erode the third-party protection.

---

# 5. Identity-Dimension Limiting

## 5.1 Bucketing

| Caller | Bucket Key |
|--------|-----------|
| Anonymous | Resolved client IP |
| Authenticated | `user_id` |
| Phase 2 API key | `api_key_id` |

`../04_API/RATE_LIMITING.md` §4 specifies resolution. `API_SECURITY.md` §12 covers the trusted-proxy walk that makes the IP trustworthy — E10.

## 5.2 Authenticated Callers Are Bucketed by User, Not IP

Otherwise everyone behind one corporate NAT shares a bucket, and a large customer's employees deny each other service.

Bucketing by user also removes IP rotation as an evasion for authenticated abuse — E9 — because the identity is established by a credential rather than inferred from the network.

## 5.3 Cost-Weighted Buckets — E4

`../04_API/RATE_LIMITING.md` §5 assigns request cost by operation rather than counting requests uniformly.

A findings listing with evidence is not comparable to a health check. Uniform counting either sets the limit low enough to protect against expensive requests — throttling cheap ones needlessly — or high enough for cheap requests, leaving expensive ones unbounded.

## 5.4 High-Volume Probing — E3

Enumeration needs many requests. `AUTHORIZATION.md` §8 makes each individual probe uninformative through UUIDs and uniform `404`s; rate limiting makes volume unavailable.

Neither alone is sufficient: uniform responses without volume limits permit patient scanning, and volume limits without uniform responses leak on every permitted request.

## 5.5 IP Rotation — E9

An attacker with a botnet or a proxy pool defeats per-IP limiting for anonymous traffic. This is an honest limit rather than a solved problem.

What remains:

| Control | Effect |
|---------|--------|
| Most abuse requires an account | Authentication bucketing applies |
| Per-email login limits | Independent of source address, `AUTHENTICATION.md` §4.2 |
| Per-domain limits | Independent of caller entirely — §7 |
| Aggregate denial alerting | Detects distributed patterns |
| Edge-layer limiting | Coarse but broad |

The per-domain limit is the one that holds regardless of how the attacker distributes their source addresses or their accounts, which is why it carries the most weight in this document.

---

# 6. Authentication Limiting — E1, E2

## 6.1 Three Counters

`../04_API/RATE_LIMITING.md` §6.1:

| Counter | Window | Limit | Defeats |
|---------|--------|-------|---------|
| Per IP | 15 min | 10 | Single-source brute force |
| Per email | 15 min | 5 | Distributed targeting of one account |
| Per email sustained | 24 h | 20 | Slow, patient guessing |

## 6.2 Why Per-Email Counters Are Necessary

Per-IP limiting alone is defeated by distribution. An attacker with a hundred addresses gets a thousand attempts per fifteen minutes against one account.

The per-email counter caps that at five regardless of source count, which converts a distributed attack from cheap to useless.

## 6.3 Credential Stuffing Is Different — E2

The attacker holds valid pairs and needs one attempt per account. Per-email counters barely engage — one attempt is well inside the limit.

| Control | Effect |
|---------|--------|
| Per-IP counter | Forces wide distribution |
| Aggregate denial alerting | Detects the pattern |
| Breached-password rejection | `PASSWORD_POLICY.md` §6 — the pairs are not valid here |
| MFA, Phase 3 | The definitive control |

**Honest limit, restated because it matters**: a distributed stuffing campaign against valid credentials is detectable and not preventable until MFA ships. `INCIDENT_RESPONSE.md` §7.2 is the playbook.

## 6.4 Progressive Delay, Not Lockout

`../04_API/RATE_LIMITING.md` §6.2 slows the response as failures accumulate.

`PASSWORD_POLICY.md` §7.2 explains why lockout is rejected: it hands an attacker a denial-of-service primitive against any user whose email address they know. Progressive delay degrades automation and expires on its own.

## 6.5 Successful Login Resets the Counters

Otherwise a user who mistyped their password four times and then succeeded remains one failure from a fifteen-minute block for no reason.

The counters exist to bound guessing. A success is evidence that this is not guessing.

---

# 7. The Per-Domain Control — E5, E6

The most important section in this document. This is the control that makes `../00_OVERVIEW/00_PROJECT_VISION.md` §13 enforced rather than promised.

## 7.1 The Limits

`../04_API/RATE_LIMITING.md` §8.3:

| Limit | Value | Scope |
|-------|-------|-------|
| Concurrent scans per registrable domain | **2** | Platform-wide |
| Scans per domain per hour | **10** | Platform-wide |
| Concurrent scans per website | **1** | Platform-wide |

## 7.2 No Plan Can Raise Them

Not premium, not enterprise, not by administrative override, not by a support exception, not by a configuration flag.

The limits exist to protect a third party who is not InspectWP's customer and has no voice in the matter. A limit a paying customer can raise is a limit that protects revenue rather than the third party — and the first time it is raised for a large account, the commitment stops being true.

There is no code path that reads a plan when evaluating a per-domain limit. `AUTHORIZATION.md` §7.4 keeps plan-driven capability separate from these ceilings for exactly this reason.

## 7.3 Coordination Across Accounts — E6

The threat the per-domain limit exists for, and the one no per-user control can see.

```
Twenty accounts, each scanning example.com once
      │
      ▼
Every per-user limit satisfied — one scan each
Every quota satisfied — one scan each
      │
      ▼
Per-domain concurrency: 2
      │
      ▼
Two scans run · eighteen queue
      │
      ▼
Per-domain hourly rate: 10
      │
      ▼
Ten proceed within the hour · eight wait
      │
      ▼
Alert: coordinated domain targeting
```

The target sees at most two concurrent scans and at most ten per hour — indistinguishable from ordinary monitoring — instead of twenty simultaneous crawls.

## 7.4 Scoping Is by Registrable Domain

`example.com`, `www.example.com`, `blog.example.com`, and `shop.example.com` share one bucket, resolved via the Public Suffix List.

Per-hostname scoping would be trivially evaded: register many subdomains, each gets its own allowance, and they all resolve to the same server. The server is what the limit protects, and subdomains usually share it.

**The accepted cost**: a customer legitimately monitoring forty subdomains of their own domain queues behind one bucket. That is slower for them and correct for the shared infrastructure, and `../04_API/scans.md` §7 makes the queue position visible so the wait is explained rather than mysterious.

## 7.5 Queueing Rather Than Rejecting

A scan exceeding a per-domain limit is queued, not refused.

Rejection would push a client into retry loops, which produces *more* requests against the platform and — through repeated DNS resolution during validation — against the target. Queueing means the work happens later, once, at a rate the target can absorb.

`../04_API/RATE_LIMITING.md` §8.4 covers the queue depth cap, beyond which requests are refused, because an unbounded queue is its own denial of service.

## 7.6 The Limits Are Unnecessary for a Single Honest User

Worth stating plainly: no legitimate user encounters the per-domain limit. A customer monitoring their own site scans it daily or weekly, not ten times an hour.

The limit is invisible in normal operation and decisive under abuse. That is the correct shape for a control of this kind — and it is why setting it generously "just in case" would be the wrong instinct.

---

# 8. Capacity-Dimension Limiting — E7, E8

## 8.1 Worker Concurrency

`../04_API/RATE_LIMITING.md` §8.1 caps concurrent scans per user, which prevents one tenant from filling the worker pool.

Without it, a user with a large quota could enqueue hundreds of scans and every other tenant's scans queue behind them. Correct per-user accounting, unacceptable service.

## 8.2 Queue Priority Does Not Rescue Fairness

`../02_SCANNER/SCANNER_MODULES.md` §4 defines execution priority within a scan. Priority between tenants is not a substitute for concurrency limits — it reorders a saturated queue rather than preventing saturation.

The concurrency cap is what keeps the queue from saturating in the first place.

## 8.3 AI Budget — E7

`../06_AI/COST_OPTIMIZATION.md` §7 caps AI spend per user per period and platform-wide per day.

| Control | Effect |
|---------|--------|
| Per-user AI budget | One tenant cannot exhaust the platform's budget |
| Platform daily ceiling | Bounds total exposure |
| Content-derived caching | Repeated identical requests cost nothing |
| Degradation to non-AI output | Reports still generate; `../06_AI/COST_OPTIMIZATION.md` §9 |

**The degradation path is the security-relevant part.** Exhausting the AI budget must not make reports unavailable, because that would turn a cost control into a denial-of-service vector against report generation. `../07_REPORTS/REPORT_ENGINE.md` §11 keeps AI narrative optional in every report type.

## 8.4 Caching Absorbs Repetition

`../06_AI/CACHING.md` §6.2 keys AI output by content, tenant-independently.

A user repeatedly requesting generation over identical findings hits the cache and consumes no budget. `AUTHORIZATION.md` §12 explains why the cross-tenant sharing is safe — the cached value contains no customer data.

---

# 9. Failure Modes — E11, E12

## 9.1 The Asymmetry

| Check | Fail Mode | Reasoning |
|-------|-----------|-----------|
| Rate limit | **Open** | Losing the limiter should not take down the API |
| Quota | **Closed** | A commercial commitment; unlimited scanning is an ethical risk |
| Per-domain limit | **Closed** | Protects a third party; must not lapse |
| Token denylist | **Closed** | `JWT.md` §9.6 — a missed check is an auth bypass |

## 9.2 Why Rate Limiting Fails Open

`../04_API/RATE_LIMITING.md` §3.5. During a Redis outage, requests proceed unlimited.

The alternative — rejecting every request when the limiter is unavailable — converts a Redis outage into a full platform outage. Edge-layer limiting in `../10_DEPLOYMENT/NGINX.md` remains, and it is coarse but real.

**Every fail-open event is logged at `ERROR` and alerted.** A silent fail-open is indistinguishable from having no rate limiting, and the gap is invisible until someone exploits it — E12.

## 9.3 Why Per-Domain Limits Fail Closed

The per-domain limit exists to protect someone with no relationship to InspectWP. Failing open during an outage means the platform may direct unlimited traffic at a third party during precisely the period nobody is watching.

Refusing to start scans during a Redis outage is acceptable — scans are asynchronous and a delay is tolerable. `../04_API/scans.md` §6.4 returns `503 service_temporarily_unavailable`, and the client retries later.

The distinction: rate limiting protects InspectWP, so InspectWP may accept the risk. Per-domain limits protect someone else, so InspectWP may not.

## 9.4 Quota Races — E11

`../04_API/RATE_LIMITING.md` §7.4 evaluates quota inside the creation transaction with a row lock.

Without the lock, concurrent requests each read a count below the limit and each proceed. A check-then-act quota is not a quota, and the race is trivially exploitable by anyone who sends five requests at once.

The per-domain concurrency check uses an atomic Redis operation for the same reason — a read-then-increment sequence permits the same race.

---

# 10. Response Discipline

## 10.1 The `429`

`../04_API/RATE_LIMITING.md` §9:

```
HTTP/1.1 429 Too Many Requests
Retry-After: 42
X-RateLimit-Limit: 300
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1753964520
```

## 10.2 Limits Are Disclosed Deliberately

Headers state the limit, the remaining allowance, and the reset time on every response — not only on denial.

An attacker learns the limit. A legitimate client learns how to pace itself. Publishing the limit is more valuable than concealing it, because concealment produces clients that discover limits by hitting them, generating exactly the traffic the limit exists to prevent. `../05_FRONTEND/API_CLIENT.md` §11 uses the headers to back off before denial.

## 10.3 Authentication Denials Do Not Disclose Which Counter Fired

The one exception. `429` on a login attempt does not indicate whether the per-IP, per-email, or sustained counter triggered.

Disclosing it would tell an attacker whether the address they are targeting is being defended per-email — which is to say, whether it exists and is being attacked. `AUTHENTICATION.md` §4.5 keeps login responses uniform, and this extends the same discipline to denials.

## 10.4 Per-Domain Queueing Is Not a `429`

A scan queued behind a per-domain limit returns `202 Accepted` with the scan in a `queued` state and an estimated start, per `../04_API/scans.md` §7.

The request succeeded — the work is scheduled. Returning `429` would be inaccurate and would invite a retry, which is what §7.5 exists to avoid.

---

# 11. Abuse Detection

## 11.1 Signals

| Signal | Threat | Response |
|--------|--------|----------|
| Authentication denials across many IPs for many emails | E2 | Credential stuffing playbook |
| Authentication denials concentrated on one email | E1 | Notify the account owner |
| Per-domain queueing sustained on one domain | **E5, E6** | Investigate; possible suspension |
| Many accounts registering the same domain in a short window | **E6** | Manual review before verification |
| `blocked_url_target` rejections from one account | T1 | SSRF probing; investigate |
| `ownership_violation` at volume | E3 | Enumeration; investigate |
| Registrations from one IP at volume | Abuse setup | Registration throttle |
| Verification failures at volume from one account | T5 | Attempting to scan unowned sites |
| AI budget consumed unusually fast | E7 | Investigate |
| Rate limiter fail-open | E12 | Page — layer 2 is down |

## 11.2 The Domain-Registration Signal Is the Early Warning

Many accounts registering the same domain within a short window is the observable precursor to E6, and it appears *before* any scan runs.

Per-domain scan limits contain the attack. This signal lets the platform see it forming, and `INCIDENT_RESPONSE.md` §7.3 makes manual review before verification the response — which is possible only because verification gates production scanning, per `../04_API/websites.md` §8.1.

## 11.3 Verification Failures at Volume

An account repeatedly failing ownership verification across many domains is attempting to scan websites it does not control.

That is the clearest single indicator of intent to use the platform against a third party, and it is available before any harm occurs.

---

# 12. Rules

| Rule | Threat |
|------|--------|
| Limiting applies across identity, resource, and capacity dimensions | All |
| All applicable limits must be satisfied; any one denies | All |
| Authenticated callers are bucketed by user, not IP | E9 |
| Request cost is weighted by operation | E4 |
| The client IP comes from the trusted-proxy walk | E10 |
| Login is limited per IP, per email, and per email sustained | E1, E2 |
| Failed logins never lock an account | E1, availability |
| A successful login resets the failure counters | Usability |
| Per-domain concurrency is 2 and cannot be raised by any plan | **E5, E6** |
| Per-domain rate is 10 per hour and cannot be raised by any plan | **E5, E6** |
| Per-domain scoping is by registrable domain, not hostname | E6 |
| Per-domain excess is queued, not rejected | E5 |
| The queue depth is capped | Availability |
| Per-user scan concurrency prevents worker monopolization | E8 |
| AI budget exhaustion degrades output; it never blocks reports | E7 |
| Rate limiting fails open, and every event is alerted | E12 |
| Quota, per-domain, and denylist checks fail closed | E11, E12 |
| Quota is evaluated under a row lock inside the transaction | E11 |
| Per-domain counters use atomic operations | E11 |
| Limit headers are present on every response | Usability |
| Authentication denials do not disclose which counter fired | T7 |
| Queued scans return `202`, never `429` | Correctness |

---

# 13. Verification

| Assertion | Type |
|-----------|------|
| Two concurrent scans on one domain run; a third queues | Automated |
| Eleven scans on one domain within an hour queue the eleventh | Automated |
| A premium account is subject to identical per-domain limits | Automated |
| No code path reads a plan when evaluating a per-domain limit | Automated, static |
| Subdomains of one registrable domain share the bucket | Automated |
| Twenty accounts targeting one domain produce at most two concurrent scans | Automated, concurrency test |
| Per-user limits bucket by user, not by IP | Automated |
| A spoofed `X-Forwarded-For` does not change the bucket | Automated |
| Six failed logins for one email are denied regardless of source IP | Automated |
| A successful login resets the counters | Automated |
| Twenty failed logins do not prevent a later correct one | Automated |
| A login `429` does not indicate which counter fired | Automated |
| Concurrent requests at the quota boundary never exceed it | Automated, concurrency test |
| With Redis unavailable, general requests proceed | Automated |
| With Redis unavailable, a fail-open event is logged at `ERROR` | Automated |
| With Redis unavailable, scan creation returns `503` | Automated |
| With Redis unavailable, authenticated requests still verify revocation, returning `503` | Automated |
| AI budget exhaustion still produces a report without narrative | Automated |
| Limit headers appear on successful responses | Automated |
| A queued scan returns `202` with a queue position | Automated |

---

# 14. Summary

Rate limiting here protects two parties, and the second one is the reason this document exists. A conventional per-user limit protects the platform and is blind to InspectWP's distinctive abuse: twenty accounts each scanning one domain once satisfies every per-user rule and every quota, while directing twenty simultaneous crawls at a server whose owner never agreed to anything. Since two agencies may legitimately both audit the same client site, that pattern is realistic rather than contrived — and only a per-resource dimension can see it.

The per-domain ceiling is therefore the control that carries the most weight: two concurrent scans and ten per hour, platform-wide, scoped by registrable domain so subdomains cannot be used to multiply the allowance. **No plan can raise it** — not premium, not enterprise, not by administrative override, and there is no code path that reads a plan when evaluating it. That absence is the point. A limit a paying customer can raise protects revenue rather than the third party, and it stops being true the first time it is raised for a large account.

The fail-mode asymmetry follows from the same reasoning. General rate limiting fails **open**, because losing the limiter should not take down the API and InspectWP is entitled to accept risk on its own behalf. Per-domain limits, quotas, and the token denylist fail **closed**, because they protect someone else, a commercial commitment, or authentication itself. Stated as a rule: InspectWP may accept a risk it bears, and may not accept one that lands on a third party during an outage nobody is watching. Every fail-open event is alerted, because a silent one is indistinguishable from having no rate limiting.

Two smaller choices are worth carrying forward. Limits are **published** in headers on every response, not concealed — concealment produces clients that discover limits by hitting them, which generates exactly the traffic the limit exists to prevent. And per-domain excess is **queued** rather than rejected, because rejection pushes clients into retry loops that increase load on both the platform and the target. The single exception to disclosure is authentication: a login `429` never says which counter fired, since that would tell an attacker whether the address they are probing is being defended per-email.

Finally, the most useful detection signal arrives before any harm does. Many accounts registering the same domain in a short window is the observable precursor to coordinated targeting, and it is visible while the websites are still unverified — which is only actionable because verification gates production scanning in the first place.

---

# 15. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `JWT.md`
- `API_SECURITY.md`
- `AUDIT_LOGGING.md`
- `VERIFICATION.md`
- `INCIDENT_RESPONSE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../03_DATABASE/websites.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../04_API/websites.md`
- `../05_FRONTEND/API_CLIENT.md`
- `../06_AI/CACHING.md`
- `../06_AI/COST_OPTIMIZATION.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../10_DEPLOYMENT/NGINX.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Rate Limiting Security specification |
