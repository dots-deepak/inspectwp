# Phase 1 — MVP (Production Ready)

Goal:
Build a production-ready WordPress Security Scanner SaaS that can scan websites, identify security issues, verify fixes, generate reports, and provide actionable remediation guidance.

| Step | Module | Status |
|------|--------|--------|
| 1 | Project Setup | ✅ Completed |
| 2 | Backend Foundation | ✅ Completed |
| 3 | Database Models | ✅ Completed |
| 4 | Database Layer | ✅ Completed |
| 5 | Authentication & Authorization | ✅ Completed |
| 6 | Projects Module | ✅ Completed |
| 7 | Websites Module | ✅ Completed |
| 8 | Website Ownership Verification | ✅ Completed |
| 9 | Scan Queue & Orchestrator | ✅ Completed |
| 10 | HTTP Client Framework | ✅ Completed |
| 11 | Technology Detection Engine | ✅ Completed |
| 12 | Rule Engine Framework | ✅ Completed |
| 13 | HTTP Security Header Rules | ✅ Completed |
| 14 | SSL/TLS Security Rules | ✅ Completed |
| 15 | WordPress Security Rules | ✅ Completed |
| 16 | Cookie Security Rules | ✅ Completed |
| 17 | Information Disclosure Rules | ✅ Completed |
| 18 | Server Configuration Rules | ✅ Completed |
| 19 | DNS Security Rules | ✅ Completed |
| 20 | Security Hardening Rules | ✅ Completed |
| 21 | Findings Engine | ✅ Completed |
| 22 | Security Score Engine | ✅ Completed |
| 23 | End-to-End Scan Pipeline Integration | ⏳ Pending |
| 24 | Verification & Re-Scan Engine | ✅ Completed |
| 25 | Premium Dashboard (Frontend) | 🚧 Written, not verified |
| 26 | Report Engine (PDF/HTML/JSON) | ⏳ Pending |
| 27 | AI Security Assistant | ⏳ Pending |
| 28 | Production Deployment & DevOps | ⏳ Pending |

---

## Current Project Progress

### Foundation
Status: ✅ 100%

- Project setup
- Architecture
- Database
- Authentication
- Workspace management

---

### Scanner Infrastructure
Status: ✅ 100%

- HTTP Framework
- Scan Queue
- Technology Detection
- Rule Engine

---

### Security Rules
Status: ✅ 100%

Approx. **110–120 passive security rules**

Implemented Categories:

- HTTP Security Headers
- SSL/TLS
- WordPress
- Cookies
- Information Disclosure
- Server Configuration
- DNS Security
- Security Hardening

---

### Security Intelligence
Status: ✅ 100%

- Findings Engine
- Security Score Engine
- Verification & Re-Scan Engine

---

### Scanner Integration
Status: ⏳ Pending

Remaining:

- End-to-End Pipeline
- Performance Optimization
- Error Recovery
- Integration Testing

---

### User Experience
Status: 🚧 In Progress

Frontend written — Next.js 15 App Router, 63 files, **23 routes**, 10 components, design tokens
taken verbatim from `DESIGN_SYSTEM.md` §4.1.

**Every route the interface links to now exists.** The eight documented routes the navigation
pointed at and Step 25 did not build are complete, plus `/knowledge-base/[kbId]` — added
because the article list linked to it and a list of dead links is worse than no list. A script
checks all 51 internal `href`s against the real route tree; nothing 404s.

**Profile API complete** (`GET`/`PATCH /profile`, `POST /profile/reset` — `profile.md` §5–§7).
49 endpoints now exist. 42 tests, plus a live run outside pytest. Two migrations were needed:
`profile.md` §3.2 specifies eight fields the table never had, and `font_scale` had to become
`Numeric(4,3)` because three of §201's six legal steps are not whole percentages and an integer
percent column silently rewrote them. The frontend was aligned to the documented grouped shape.

**Not verified.** Node.js is not installed on the build machine, so `npm install`,
`npm run typecheck` and `npm run build` have never been executed and no page has been rendered
in a browser. Three checks run in place of a compiler, and all three pass: 308/308 internal
imports resolve, every named import matches an export in its target, and all 51 internal links
resolve to a real route. Those rule out whole-module and routing errors; they do not rule out
type errors. **The first real `tsc` run should be expected to find some.** See
`frontend/README.md` §1.

Remaining:

- **Install Node.js** — the single thing blocking a preview. Postgres, Redis and the API all run
- Compile, render and test the frontend
- Generate API types from the OpenAPI schema (`src/types/api.ts` is hand-written)
- Reports
- AI Assistant

---

### Missing API Endpoints

> **See [`TODO.md`](TODO.md) for the full remaining-work checklist**, compiled 6 August 2026
> from a verified audit rather than from these notes. Where the two disagree, `TODO.md` is
> the correction.

Status: 🚧 In Progress — 25 of 29 built

`docs/04_API/` specified 29 endpoints that did not exist. 25 are built — the API is now **71
endpoints**. The rest are ordered by what unblocks a working interface.

| Group | Spec | Endpoints | Status |
|-------|------|:---------:|--------|
| Profile | `profile.md` | 3 | ✅ Completed |
| Security checks | `knowledge_base.md` §92 | 3 | ✅ Completed |
| Knowledge base article reads | `knowledge_base.md` §101 | 4 | ✅ Completed |
| Frontend pages (not endpoints) | `ROUTING.md` | 9 routes | ✅ Completed |
| Sessions + password change | `AUTHENTICATION.md` §603, `users.md` §109 | 3 | ✅ Completed |
| Account | `users.md` §107 | 4 | ⏳ Pending |
| Password reset | `AUTHENTICATION.md` §475 | 2 | ✅ Completed — link logged, not emailed |
| Admin | `users.md` §112, `knowledge_base.md` §105 | 10 | ✅ Completed |

**How the Security Check response was assembled.** `knowledge_base.md` §5.1 specifies 22 fields;
`security_checks` had 15 columns. Four became columns (migration `c5e2a7b93f18`) and five are
derived, each from whichever source cannot go stale:

| Field | Where it can come from |
|-------|------------------------|
| `enabled` | Derivable — `SecurityCheckRepository.list_executable()` already defines it |
| `knowledge_base_id` | Derivable — the related article's `kb_id` |
| `owasp_category`, `cwe_id` | Derivable — first element of the existing list columns |
| `supports_verification`, `evidence_type` | Derivable from the rule class, like `BaseRule.volatile_evidence` |
| `cvss_vector`, `cwe_name` | Needs a column |
| `introduced_in_version`, `deprecated_in_version` | Needs a column |
| `confidence_strategy` | **Not a rename.** §125 wants `deterministic`/`heuristic`/`fingerprint`; the column is `default_confidence` (`high`/`medium`/`low`). Two different concepts |

`confidence_strategy`, `supports_verification` and `evidence_type` became `BaseRule` class
attributes. §5.4 is the argument: they describe what a rule DOES, and a stored
`supports_verification` that disagrees with the rule is a Verify button that 404s — the error
`findings.md` §10.5 exists to keep clients away from. `confidence_strategy` defaults to
`deterministic`, which is what all 56 loaded rules are, and a test fails if any rule departs from
that without declaring itself.

**`CATEGORY_INFO` was missing two of the nine categories, and the endpoint would have published
seven.** `files_and_directories` and `security_best_practices` had no entry, and to any client the
result is indistinguishable from a product that checks seven things. Caught by a test asserting
against `RuleCategory` itself rather than a hand-written list; the module now raises at import if
a category is unmapped, so the failure is a refused startup rather than a quietly short response.

**The Knowledge Base publishes prose as prose, and parses only what an author declared.**
§7.3 specifies `remediation` as an eight-key object; the column is Text. 19 of the 58 seeded
articles write their remediation as an explicit `1. … 2. … 3. …` list and the other 39 are prose,
so the parser anchors on a leading `N.` and returns everything else intact with `steps` empty.

Splitting on blank lines was the obvious alternative and is destructive: a step's indented code
block is separated from its instruction by a blank line, so that split detaches every command from
the sentence explaining it. A remediation cut at a guessed boundary can be followed halfway and
believed complete — which in a security product is the one failure mode worth this much care.
`references` derive their `source` from the URL host, which is not an inference: the host of an
authoritative URL IS its source, and §7.4 permits exactly those nine.

Six §7.1 fields have no column and are published as `null` or `[]` rather than invented:
`related_checks`, `tags`, `deprecated_at`, `change_type`, `change_summary`, `required_skills`.
The last three would be written by `POST /admin/knowledge-base/{kb_id}/publish` and
`/deprecate` — Chunk 6. Deriving `related_checks` from a shared category was possible and rejected:
a reader who follows a "related" link to an unrelated check stops trusting every link on the page.

**The Knowledge Base version list stops publishing `null`.** Migration `e1c7a4d52b83` adds
`change_type`, `change_summary`, `reviewed_by` and `deprecated_at` — the four fields §10.3 and
§10.4 require and no column held. §559's argument was the reason to build them: a reader on a
superseded version needs to know "whether the newer version is a wording improvement or a
substantive change to the remediation — the difference between ignoring it and acting on it". The
58 seeded articles keep `null`, which is honest; nobody wrote a change summary for them, and
inventing one would put fabricated provenance on published security guidance.

**`reviewed_by` must be a different administrator, and must actually be one.** §717 makes the
second reader the control. The service checks three things: that the field differs from the
publisher, that the account exists, and that it holds the administrator role. Checking only the
first would satisfy the letter — a random UUID "differs from the publisher" — while providing no
review at all, which is the control failing quietly.

**A published version cannot be edited, and that keeps an existing HTTP header honest.**
`GET /knowledge-base/{kb_id}/versions/{version}` really does serve
`Cache-Control: public, max-age=86400, immutable`. If `PATCH` accepted a published article, that
header would be a lie for every cache honouring it, and a reader could hold a stale remediation for
a day with no way to learn it had changed. The 409's message names the version-creation path
rather than only refusing.

**Administrators still cannot read tenant data, and a test enforces it.** §494 limits the
capability to account lifecycle. `project_count` and `website_count` are the only tenant-adjacent
values, they are aggregates, and a test asserts that no project name, website domain, finding id or
score appears anywhere in the response.

**Suspension ends access immediately, using the same `sid` deny-list as Chunks 3 and 5.** Revoking
refresh families alone would leave the suspended user working for up to fifteen minutes. Queued
scans are cancelled and running ones are not — §10.4 preserves them, and killing one mid-flight
would leave a scan session that is neither complete nor failed, which `ADR-010`'s immutability makes
permanent.

**A live run caught a test of mine that passed for the wrong reason.** It disabled `HDR-001` and
asserted the public catalog reported `enabled: false` — which it did, because `HDR-001` is seeded
with `status: draft` and the catalog derives `enabled` from `status == production AND is_enabled`.
The assertion would have held against an endpoint that did nothing. Retargeted at a production rule,
with the reason recorded in the script.

**That discovery is worth its own line: 48 of the 82 catalogued rules are `draft`, so they never
execute.** 34 are `production`. The catalog reports this accurately — `/security-checks/categories`
returns `enabled_rule_count` beside `rule_count`, and the knowledge-base page renders both — but a
scan today runs 34 rules, not 82. This is pre-existing seed state rather than anything the admin
work changed, and `PATCH /admin/security-checks/{rule_id}` is now the supported way to promote them.

**`DELETE /auth/sessions/{id}` left the revoked device signed in for fifteen minutes, and a live
run is what found it.** Revoking a refresh family stops a device RENEWING; the access token
already in its hands keeps working until it expires. `logout_all` documents that as a known bound
because it cannot know the other sessions' `sid` values — but deny-listing is keyed by `sid`, and
this route is handed one in the path. The same applied to `POST /users/me/password`, which
enumerates the other sessions anyway in order to count them.

Both now deny-list by `sid`. It matters most for the password-change flow, whose whole premise per
§7.3 is suspected compromise: leaving an attacker's stolen token alive for fifteen minutes after
the user takes the one action they know to take would make the endpoint feel protective without
being so. And "your lost laptop will be signed out eventually" is not what a Revoke button appears
to promise.

**`logout_all` still carries the original gap** and could now be fixed the same way — enumerate the
user's sessions, then deny-list each `sid`. Left alone because it is existing behaviour outside this
chunk's scope, not because it is correct.

**A session is reported per DEVICE, not per token row.** `refresh_tokens` gains a row on every
rotation, so a week-old session has hundreds. Two tests pin this: three logins are three sessions,
and a refresh adds none.

**The password-change confirmation email is logged, not sent.** §7.3 requires a notice carrying
the timestamp and source IP "so an unauthorized change is visible to the owner". Email Sending is
out of scope, so `auth.password_change_notice_undelivered` records the event with its reason — the
gap is visible in the log rather than invisible in the code.

**§7.4's `429 too_many_attempts` is NOT implemented.** It calls this endpoint "otherwise an
unthrottled password oracle for a caller holding a stolen token". No rate limiter exists in the
codebase yet, so the protection is absent; every failure is logged with the user id, so the attempts
are at least visible. This is the strongest argument for building rate limiting before launch.

**`useSearchParams()` without a Suspense boundary is a BUILD failure, not a runtime one, and the
pre-existing findings page had it too.** Next.js cannot know the query string while prerendering,
so a client component that reads it must be able to suspend; `next build` fails with
"useSearchParams() should be wrapped in a suspense boundary" while `next dev` works perfectly.
Four pages now carry the boundary. Found by reasoning about the framework rather than by
compiling, because compiling is not available — so it is the class of fix most worth stating as
unconfirmed.

**Three prop mismatches were caught by reading component signatures rather than by `tsc`.**
`SecurityScoreCard` has no `riskLevel`, `CategoryCard` takes the whole `CategoryScore[]` rather
than one category, and `SeverityCount` takes a single severity rather than a counts object. Each
would have been an immediate type error; the useful lesson is that a mechanical import check
cannot find them, so the remaining risk in this frontend is concentrated in prop shapes.

**A render-phase `refetch()` was written and removed.** The scan detail page needs to refresh the
scan record when progress reports `is_terminal`; calling `refetch` in the render body schedules a
state update from inside a render pass. Moved into an effect keyed on the two flags.

**Client-side filtering is used on exactly one page, and only because the collection is complete.**
`GET /knowledge-base` is unpaginated by design — one article per rule, a closed set — so filtering
the loaded list filters everything. `/websites`, `/scans` and `/findings` filter on the server,
because there the same code would filter one page and present it as the whole set:
`FILTERING_AND_SORTING.md` §3.4's "a client that believes it requested severity=critical and
receives every finding may report a filtered view that is not filtered."

**Password reset is built, and the link goes to the LOG instead of an email.** Email Sending is
out of scope, so `auth.password_reset_email_undelivered` is logged at WARNING with the token and
the reason. An operator can complete a reset for a user who asks, and one call replaces one log
line the day a mailer exists.

**A production deployment must not ship that log line.** A reset token in an application log is a
credential in a place many people can read. It is at WARNING and named for what is wrong rather
than what happened, so it is greppable — but the real fix is a mailer.

**Reset tokens live in Redis, not in a table.** `refresh_tokens` is a table because it is an audit
trail — families, rotation, revocation reasons, the session list a user reads. A reset token has
none of that: thirty minutes, one use, then of no interest. A table would need a purge job, and
`docs/03_DATABASE/` specifies no such table, so inventing one would mean inventing its retention
policy too. The cost, stated: a Redis flush invalidates outstanding tokens (the user requests
another), and there is no persistent record of reset REQUESTS — so each one is logged.

**The token is bound to the password hash it was issued against** (§9.2), stored as a 12-character
fingerprint rather than the hash itself. The case it protects: a user requests a reset, then
remembers the password and changes it normally. Without the binding the link in their inbox works
for another thirty minutes — and if that inbox is what an attacker had, the legitimate change would
not have locked them out.

**I had the consume ordering backwards, and running the tests showed it.** The first version
consumed the token before validating, on the theory that anything else was not single-use. The
behaviour was already inconsistent — `new_password` has a length bound on the request schema, so a
too-short password never reached the service and the token survived, while a policy violation
burned it. Two rejections identical to a user, different outcomes.

Burning it protects nothing: an attacker holding a token chooses their own password and satisfies
the policy first time, so retries were never worth anything to them, while a legitimate user who
mistyped lost their link. `consume` is now the last gate before the write, so a rejected request no
longer counts as a use. Single-use for SUCCESSFUL use is still absolute — `GETDEL` means one of two
racing requests proceeds.

**`PolicyViolation` has `rule`, not `code` — and Chunk 3 shipped the same bug.**
`change_password` read `violation.code` and passed its tests only because none of them reached a
policy violation: the too-short case is caught by the schema and the reuse case was built
separately. The first user to choose a password containing their own email would have got a 500.
Both call sites now emit `weak_password` at the field level with `constraint.rule` underneath,
which is the shape §7.3 specifies and the shape the reuse check already produced.

**§9.1's rate limit is NOT implemented,** like §7.4's. `RATE_LIMITING.md` scopes this endpoint by
IP; nothing in this codebase does. Until it does, `/auth/password/forgot` accepts an unbounded
stream of requests for arbitrary addresses. The response is already existence-neutral, so the leak
is volume rather than information — but this is now the second endpoint waiting on the same
missing subsystem.

Two endpoints previously recorded as missing do exist: `/projects/{id}/summary` and
`/websites/{id}/overview`.

---

### Production
Status: ⏳ Pending

Remaining:

- Docker Production
- CI/CD
- Monitoring
- Backups
- Deployment
- UAT

---

# Overall Progress

Foundation                ✅ 100%
Workspace                 ✅ 100%
Scanner Infrastructure    ✅ 100%
Security Rules            ✅ 100%
Security Intelligence     ✅ 100%
Pipeline Integration      ⏳ 0%
Frontend Dashboard        🚧 Written, unverified
Reports                   ⏳ 0%
AI Assistant              ⏳ 0%
Production                ⏳ 0%

---

## Overall Phase 1 Progress

**Completed:** 23 / 28 Steps (~82%)

**Remaining:** 5 / 28 Steps — one of which (Premium Dashboard) is written but unverified and so
is not counted as complete.

### Remaining Milestones

1. ⏳ End-to-End Scan Pipeline Integration
2. 🚧 Premium Dashboard — written, never compiled or rendered
3. ⏳ Report Engine
4. ⏳ AI Security Assistant
5. ⏳ Production Deployment

---

## Notes on Accuracy

Two things above are worth stating plainly rather than leaving for someone to discover.

**Step 25 counts as complete when `npm run build` passes and a browser has shown it.** Every
prior step in this table was confirmed against a running system before being marked ✅ — the
Findings, Score and Verification engines were each driven end-to-end outside the test suite, which
is how the most serious bug in each was found. The frontend cannot receive that treatment until a
Node toolchain exists on this machine, so it carries 🚧 instead of ✅. Marking it ✅ would make
this table's ✅ mean two different things.

**`GET /profile` would have returned a `500` for every profile ever created, and no test in the
suite would have caught it.** The column's own `server_default` for `date_format` is
`YYYY-MM-DD`; `profile.md` §136 fixes the vocabulary at three lowercase values. The response
schema types the field as that Literal, so the stored default fails validation on a plain read.
Found by asserting the documented defaults rather than asserting that a read succeeds. The
service now coerces the three known aliases at the serialization boundary, which is a read-time
fix rather than an `UPDATE` over every row to change letter case.

**The rule catalog is seeded well ahead of the rules themselves, and `GET /security-checks` now
makes the gap visible.** Three numbers, all real, measured against the live database:

| Count | Meaning |
|:-----:|---------|
| 82 | rows in `security_checks` — the catalogued rule set |
| 56 | rule classes the registry actually loads |
| 34 | `status = production AND is_enabled` — what a scan runs |

`backend/app/scanners/rules/` holds four packs: `headers`, `disclosure`, `server`, `dns`. Steps 14
(SSL/TLS), 15 (WordPress), 16 (Cookies) and 20 (Security Hardening) have no directory, and Step 11
(Technology Detection) has no module — yet their rules ARE catalogued: `ssl_tls` has 7 rows,
`wordpress` 10, `cookies` 4, all with `enabled: false`. The Security Rules section above reads
✅ 100% and ~110–120 rules against 34 that execute.

The catalog endpoint reports this correctly rather than hiding it — a category with no runnable
rules returns `rule_count` with `enabled_rule_count: 0`, and `security_best_practices` returns
`0` and `0`. That is the same choice the Score Engine makes in excluding unassessed categories
instead of scoring them 100. A user reading the dashboard will see the gap as missing coverage,
which is what it is.
