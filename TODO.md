# InspectWP — Remaining Work

A tracking checklist for everything between the current state and a production launch.

Written 6 August 2026. It records what is **verified true today**, not what was planned — every
item below was checked against the running system, the schema, or the filesystem rather than
recalled. Where a previous note in `ROADMAP.md` disagrees, this file is the correction.

---

## 1. Where things actually stand

| | Verified |
|---|---|
| API endpoints | **71**, all reachable |
| Backend tests | **1,888 passing**, 2 skipped |
| Frontend | **compiles, builds, runs** — 23 routes, `tsc` clean, `next build` clean |
| Frontend calls to missing endpoints | **0** |
| Security rules that actually execute | **71 of 82 catalogued** (11 have no detector — §3) |
| Knowledge Base articles | 71 published |

**The product works end to end.** A user can register, create a project, add a website, verify
ownership, run a scan, read findings with real remediation guidance, and compare two scans. What
follows is what stands between that and something you can charge for.

---

## 2. Blockers — do not launch without these

### 2.1 Rate limiting — ✅ DONE (6 Aug 2026)

- [x] Sliding-window limiter in Redis (`core/rate_limit.py`) — §3.2
- [x] All ten buckets from §5.1, with §5.4's premium multipliers
- [x] Middleware applying them to every route by construction (`middleware/rate_limit.py`)
- [x] §10.1's four headers on every limited response, exposed through CORS
- [x] §6's three credential counters and progressive delay (`core/login_attempts.py`)
- [x] §6.5's per-email recovery limit, which returns 202 rather than 429
- [x] 28 tests · full suite **1,769 passing** · live run against real Redis

**Two things worth knowing about what shipped.**

A live run caught an exemption bug a unit test had missed: health probes exist at BOTH the root
(`/health`, for `DOCKER.md` §10.1's container check) and under the API version
(`/api/v1/system/ready`, for `MONITORING.md` §4.2). The first version anchored on `^/health` and
therefore throttled the monitoring system while leaving the container check working — a failure
whose symptom is alerts firing rather than anything visibly broken.

The suite itself had to change. Every `TestClient` request resolves to one principal, so the
`auth` bucket's 20-per-15-minutes would have been exhausted by the twenty-first login anywhere in
1,769 tests, and everything after it would have failed with a 429 unrelated to what it was
testing. `conftest.py` now clears the counters between tests.

### 2.2 Email delivery — ✅ DONE (6 Aug 2026)

- [x] SMTP mailer (`core/mailer.py`) — STARTTLS with certificate verification, header-injection guard
- [x] Four templates (`services/email.py`) — text **and** HTML, each with its content rules stated
- [x] Celery task on a dedicated `emails` queue, with retry (`workers/tasks/email.py`)
- [x] Password reset link — **the plaintext-token log line is deleted**
- [x] Password change confirmation (`users.md` §7.3)
- [x] Reset completion confirmation (`AUTHENTICATION.md` §9.3)
- [x] Suspension notice (`users.md` §10.4, `notify_user`)
- [x] 24 tests · full suite **1,793 passing** · live run through a real SMTP server
- [ ] **Email verification** (`AUTHENTICATION.md` §10) — the endpoint does not exist yet, so
      there is nothing to send. Moved to §4
- [ ] Set `EMAIL_ENABLED=true` and real SMTP credentials in the deployment

**SMTP rather than a provider SDK.** `SECRETS_MANAGEMENT.md` §4.2 names `SMTP_PASSWORD` as the
transactional-email secret, so SMTP is the documented transport — and SES, SendGrid, Postmark and
Resend all speak it. The provider is now a configuration value rather than a dependency.

**Disabled by default, and that is not a placeholder.** With `EMAIL_ENABLED=false` a message is
logged and dropped, and `send()` returns `False` — distinct from a transport failure, which
raises. A half-configured mailer that raised on every password reset would look like an outage and
get rolled back; one that plainly is not sending looks like what it is.

**Three content rules are enforced by tests, because they are made of words rather than types.**
The reset email must not name the account (§9.1 spends the whole endpoint refusing to disclose
that); the confirmations must carry the timestamp and source IP (§7.3 — they exist to be noticed);
the suspension notice must not quote the administrator's internal note, which §10.3 records for
administrators and may name a complainant.

### 2.3 The rule catalog — ✅ DONE (6 Aug 2026), and I had the diagnosis wrong

- [x] 22 stale `draft` rows promoted — the catalog now reports **56 enabled of 82**
- [x] The catalog is now **authoritative over execution**, so the admin switch works
- [x] Drift guard: 8 tests asserting the catalog and the registry cannot diverge again
- [x] Full suite **1,801 passing** · live run confirming a disabled rule leaves the scan set

**THE ORIGINAL ITEM WAS WRONG.** It said "48 of 82 rules never run". They ran. The scanner read
`status` from the **rule class**, where `BaseRule.status` defaults to `PRODUCTION` — the database
column was never consulted. Real findings exist for HDR-001…006 and INF-001, all of which were
marked `draft`. So 56 rules executed while the catalog advertised 34, and the honest summary is
that **the catalog under-reported coverage** rather than the scanner under-delivering it.

**The seed was already correct.** `scripts/seed_data/security_checks.py` marks exactly 56 rules
production — an exact match for the 56 detectors — and states the rule it follows: "A rule is
promoted to PRODUCTION when its detector and its tests both exist." Only the development database
was stale, never re-seeded as each rule pack shipped.

**A real defect surfaced, and it was mine.** `knowledge_base.md` §10.1 promises "Disabling a rule
takes effect on subsequent scans." It did not. `PATCH /admin/security-checks/{rule_id}`, shipped in
Chunk 6, wrote to a column nothing read — an administrator disabling a rule with a false-positive
problem got `200 OK`, watched the catalog change, and the rule kept firing on every scan. An
administrative control that reports success and does nothing is worse than one that is missing.

The fix makes the catalog a **veto**: it can stop a rule the code provides, never enable one the
code lacks. A verification scan deliberately ignores the veto — a rule disabled since detection
must stay re-runnable, or a user who fixed the issue could never close the finding.

**The 26 rules still at `draft` are correct.** COK, SSL and WP have no detector at all; promoting
them would advertise checks that cannot run. They are §3's work, not a status change.

---

## 3. Scanner coverage — the biggest functional gap

Four rule packs and one engine are marked ✅ in `ROADMAP.md` and **have no code on disk**.
`app/scanners/rules/` contains four directories and 56 detectors: `headers` (16), `server` (13),
`dns` (12), `disclosure` (10), `files` (5). The 26 catalogued rules with no detector are exactly
the five packs below.

- [ ] **Technology Detection Engine** (Step 11) — no module exists
- [~] **SSL/TLS rules** (Step 14) — SSL-001 ✅ DONE 6 Aug 2026 (Critical, 11 tests).
      **SSL-002 to SSL-007 are BLOCKED on a decision — see below**
- [x] **WordPress rules** (Step 15) — ✅ DONE 6 Aug 2026: WP-001 to WP-010, 48 tests,
      10 Knowledge Base articles, 7 conditional probe paths. **70 of 82 rules now execute**
- [x] **Cookie rules** (Step 16) — ✅ DONE 6 Aug 2026: COK-001 to COK-004, 28 tests,
      4 Knowledge Base articles, live run end to end. **60 of 82 rules now execute**
- [ ] **Security Hardening rules** (Step 20) — no `rules/hardening/`
- [ ] Correct the ✅ marks in `ROADMAP.md` once the real state is settled

**The cookie pack is done and set the pattern.** Four rules, a shared base, 28 tests, four
Knowledge Base articles, and a live run proving a finding resolves to published guidance. Two
existing guard tests caught it on the way in — the determinism guard (COK-004 is the first
declared heuristic rule) and the evidence-method guard, which noticed I had invented
`cookie_inspection` when `cookie_attribute` already existed. Two names for one concept is exactly
what that guard is for.

The one property worth carrying into every later pack: **a cookie's value never reaches evidence.**
A session cookie's value IS the credential, so `raw` renders as
`name=<redacted>; Domain=…; Path=…` — recognisable enough to compare against a customer's own
configuration, useless as a token. There is a test asserting all four rules over a jar containing
a real-looking secret.

**Why the rest is still the biggest gap.** The product is a *WordPress* security scanner and has no
WordPress rules. The Score Engine handles it correctly — unassessed categories are excluded and the weights
renormalise, rather than being scored 100 — so scores are not inflated. But a customer scanning a
WordPress site gets header, DNS, disclosure and server findings and nothing about WordPress itself.

---

## 4. Backend — remaining endpoints

Four of the 29 documented-but-missing endpoints are still unbuilt.

- [ ] `GET /users/me` (`users.md` §5) — *lower priority: `/auth/me` already returns this payload*
- [ ] `PATCH /users/me` (§6) — display name, avatar
- [ ] `DELETE /users/me` (§9) — account closure, with §9.3's data handling
- [ ] `GET /users/me/quotas` (§8) — plan limits and consumption
- [ ] `POST /auth/email/verify` and `/auth/email/resend` (`AUTHENTICATION.md` §10)
      *The mailer is ready; these two endpoints are what it would send from.*

**Correction to earlier notes.** `GET /projects/{id}/summary` and `GET /websites/{id}/overview`
were recorded in `ROADMAP.md` as never built. **They exist.** The frontend was written against
`/score` instead on the assumption they did not, which is not wrong — `/score` returns what those
screens need in one payload — but the documented endpoints are available if a screen wants them.

---

## 5. Frontend — built endpoints with no interface

Ten working endpoints have no screen. Each is a feature the backend can already deliver.

- [ ] **Sessions screen** — `GET /auth/sessions`, `DELETE /auth/sessions/{id}`
      *`AUTHENTICATION.md` §795: session visibility exists so "users detect unfamiliar devices".
      The endpoint enumerates them and nothing shows them.*
- [ ] **Change password form** — `POST /users/me/password`
      *`/settings/profile` currently says password change "is not in this release". **That text is
      now false** — the endpoint shipped in Chunk 3.*
- [ ] **Reset-password landing page** — `/reset-password?token=…` → `POST /auth/password/reset`
      *The forgot-password form works; there is no page for the link it sends.*
- [ ] **Project and website management** — archive, restore, rename, delete
      *`PATCH`/`DELETE`/`archive`/`restore` all exist for both; the UI is read-only.*
- [ ] **Admin console** — all 10 `/admin` endpoints have no interface
      *Lowest priority: an operator can use the API directly, and it is not customer-facing.*

### Frontend quality

- [ ] Generate types from OpenAPI (`npm run types:generate`) and retire the hand-written
      `src/types/api.ts` — `README.md` §3.2 requires generation; a backend rename is currently
      `undefined` on a page rather than a compile error
- [ ] Add a test runner and write tests (`docs/09_TESTING/FRONTEND_TESTING.md` specifies the
      strategy; nothing is installed)
- [ ] Walk all 23 routes in a browser — the build passes, but only the dashboard, login and
      knowledge base have actually been *looked at*
- [ ] Check every screen at `sm` and `md` — `RESPONSIVE_DESIGN.md` §5's breakpoints are
      implemented and unverified
- [ ] Keyboard and screen-reader pass over the primary flows (`ACCESSIBILITY.md`)

---

## 6. Remaining roadmap steps

- [ ] **Step 23 — End-to-End Scan Pipeline Integration**
      *Two open questions from its brief, unresolved: it names Technology Detection (§3 above,
      not built), and `POST /scans/{id}/execute` would run a scan synchronously, which
      `CELERY.md` §6.7 and `scans.md` §8.4 deliberately prevent.*
- [ ] **Step 26 — Report Engine** (PDF/HTML/JSON)
      *Constraint on record: reports never modify scan sessions, findings, scores, evidence or the
      Knowledge Base.*
- [ ] **Step 27 — AI Security Assistant**
      *Constraint on record: AI never creates, modifies or deletes findings. It consumes structured
      data only.*
- [ ] **Step 28 — Production Deployment & DevOps** — Docker production, CI/CD, monitoring,
      backups, UAT

---

## 7. Carried-forward items

Smaller gaps recorded when the surrounding work was built.

- [ ] `GET /findings/{id}/guidance` — resolve a finding to its Knowledge Base article
      *Now cheap: the Knowledge Base API exists and `KnowledgeBaseService` already enforces
      published-only.*
- [ ] `POST /findings/{id}/verify` — trigger a verification scan for one finding
- [ ] False-positive **suppression storage** — `apply_to_future_scans` is accepted by the API and
      the dispute form; nothing yet persists a suppression that future scans consult
- [ ] `logout_all` still leaves other sessions' access tokens alive for up to 15 minutes
      *`/auth/sessions/{id}` and the password flows were fixed to deny-list by `sid`; this one
      was left because it is existing behaviour outside the chunk that found the bug*
- [ ] Project- and website-level scan comparison — `scans.md` §11 scopes comparison to two scans
      of one website
- [ ] `change_type` / `change_summary` are `null` for the 58 seeded articles
      *Deliberate: nobody wrote a summary for them, and inventing one would put fabricated
      provenance on published security guidance. Backfill only if the real history is known.*

---

## 8. Suggested order

| Order | Work | Why here |
|-------|------|----------|
| ~~1~~ | ~~Rate limiting (§2.1)~~ | ✅ Done 6 Aug 2026 |
| ~~2~~ | ~~Email delivery (§2.2)~~ | ✅ Done 6 Aug 2026 |
| ~~3~~ | ~~Promote or document the 48 draft rules (§2.3)~~ | ✅ Done 6 Aug 2026 |
| 4 | SSL/TLS §3 — **needs two decisions from you** | ~~Cookies~~, ~~WordPress~~, ~~SSL-001~~ done 6 Aug. SSL-002 to SSL-007 blocked |
| 5 | Sessions, change-password, reset-landing screens (§5) | Working endpoints, no UI, small work |
| 6 | Account endpoints (§4) | Completes the documented API surface |
| 7 | Frontend type generation and a browser pass (§5) | Quality, before more screens are added |
| 8 | Step 23 pipeline integration (§6) | Needs §3 decided first |
| 9 | Reports, AI, deployment (§6) | Feature work on a settled base |

---

## Summary

**No blockers left, one large functional gap, and a long tail.** Rate limiting, email delivery and
the rule catalog all closed on 6 August. What remains that materially affects the product is
scanner coverage: 71 rules run. The 11 still missing are six SSL/TLS rules — blocked on a policy
decision about verification-disabled handshakes — and five stragglers.

Everything else is additive. The foundation — authentication, tenancy, scanning, findings, scoring,
verification, the Knowledge Base, and a working interface over all of it — is built, tested, and
running.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 6 August 2026 | Initial checklist, compiled from a verified audit of the running system |
| 1.1.0 | 6 August 2026 | §2.1 rate limiting complete — 10 buckets, credential lockout, 28 tests |
| 1.2.0 | 6 August 2026 | §2.2 email delivery complete — SMTP, 4 templates, queued task, 24 tests |
| 1.3.0 | 6 August 2026 | §2.3 rule catalog reconciled — 56 enabled, catalog made authoritative, drift guard added. Original diagnosis corrected |
| 1.4.0 | 6 August 2026 | §3 cookie pack complete — COK-001 to COK-004, 28 tests, 4 KB articles. 60 of 82 rules execute |
| 1.5.0 | 6 August 2026 | §3 WordPress pack complete — WP-001 to WP-010, 48 tests, 10 KB articles, conditional probing. 70 of 82 rules execute |
| 1.6.0 | 6 August 2026 | §3 SSL-001 complete (11 tests). SSL-002 to SSL-007 blocked on two scanning-policy decisions |
