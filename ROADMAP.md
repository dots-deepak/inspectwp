# InspectWP — Implementation Roadmap

**Status tracker for the phased build.**
Updated as each step completes. `✅` means implemented, tested, and verified
against the documentation; `🚧` means in progress; `⬜` means not started.

This file tracks IMPLEMENTATION PROGRESS only. The authoritative specification
is `docs/` — where this file and a document disagree, the document is right.

---

## Completion

**17 of 29 steps complete — 59%.** As of Step 20, 4 August 2026.

| Area | Complete | Total | Status |
|---|:---:|:---:|---|
| Foundation (1–4) | 4 | 4 | ✅ Config, logging, error envelope, models, migrations, repositories, pagination, seeds |
| Accounts and assets (5–8) | 4 | 4 | ✅ Auth, projects, websites, ownership verification |
| Scanning infrastructure (9, 10, 12, 14) | 4 | 4 | ✅ Queue, HTTP client, rule engine, pipeline and collectors |
| Rule packs (11, 13, 15–19, 19a, 19b) | 4 | 9 | 🚧 Headers, disclosure, server and DNS ship; cookies, SSL, WordPress, hardening and technology detection do not |
| Security data model (20) | 1 | 1 | ✅ Findings Engine — the step just completed |
| Product surface (21–25) | 0 | 5 | ⬜ Score, knowledge base API, dashboard, reports, AI |
| Operations (26, 27) | 0 | 2 | ⬜ Verification re-scan, production deployment |

### Why a step count is the weakest of the three measures here

It is reported because it is the number that is asked for, and it is placed above the two
that carry more information, because a reader should meet all three together.

A step is not a unit of work. Step 12 built a rule engine; Step 19b is deferred pending
three other packs. Counting them as equal makes 59% mean less than it appears to.

The two measures that mean something:

| Measure | Where | Now |
|---|---|---|
| **Detection coverage** | Scanner Coverage, below | **56 of 82 catalog rules**, every one with a published article |
| **Whether a finding can reach a user** | The gap that matters most, below | Findings are written and queryable; **no score, no dashboard, no report, no frontend** |

The second is the honest summary of where the product stands. The backend can scan a
website, produce evidence-backed findings, and serve them over an authenticated API. It
cannot yet tell the user how bad the result is, show it to them, or put it in a document.

**The frontend is not tracked in this file at all.** `docs/05_FRONTEND/` specifies it and
no step in the table builds it, so none of the percentages above describe it. Adding
frontend rows would lower every figure here and should happen when its briefs arrive.

---

## Progress

| # | Step | Status | Notes |
|---|------|:------:|-------|
| 1 | Project Setup | ✅ | Structure, `.env.example`, layer docstrings |
| 2 | Backend Foundation | ✅ | Config, logging, middleware, error envelope, health |
| 3 | Database Models | ✅ | 9 models, 19 enums, mixins |
| 4 | Database Layer | ✅ | Alembic, repositories, cursor pagination, seeds |
| 5 | Authentication | ✅ | Argon2id, JWT, refresh rotation, reuse detection |
| 6 | Projects Module | ✅ | CRUD, slugs, archive/restore/soft delete, summary |
| 7 | Website Management | ✅ | CRUD, URL normalization, SSRF validation, overview |
| 8 | Website Ownership Verification | ✅ | Meta tag + file methods, token lifecycle, SSRF-safe fetch |
| 9 | Scan Queue (Celery) | ✅ | Orchestrator, ScanContext, Celery task on `scans`, six gates, per-domain ceiling, Redis progress |
| 10 | HTTP Client Framework | ✅ | Bounded SSRF-checked client, per-hop revalidation, PSL redirects, retry, cookies |
| 11 | Technology Detection | ⬜ | Platform, CMS, hosting, server fingerprint |
| 12 | Rule Engine Framework | ✅ | Registry, executor, base rule, context, result; no rules |
| 13 | HTTP Security Headers Rule Pack | ✅ | HDR-001 – HDR-016, 16 KB articles, startup registration |
| 14 | Scan Pipeline + Collector Layer | ✅ | Rule engine wired to the orchestrator; request budget, artifacts, probes |
| 15 | Cookie Security Rule Pack | ⬜ | COK-001 – COK-004 plus extensions |
| 16 | SSL/TLS Rule Pack | ⬜ | SSL-001 – SSL-007 plus extensions; needs an SSL collector |
| 17 | Information Disclosure Rule Pack | ✅ | INF-001/002/003/005/006–011 + FIL-003/005/006/007/008 |
| 18 | Server Configuration Rule Pack | ✅ | SRV-002 – SRV-014, server probe collector, 13 KB articles |
| 19 | DNS Security Rule Pack | ✅ | DNS-001 – DNS-012, DNS collector (dnspython), 12 KB articles |
| 19a | WordPress Rule Pack | ⬜ | WP-001 – WP-010; needs a WordPress collector |
| 19b | Security Hardening Rule Pack | ⬜ | HARD-*; a summary layer, so it belongs after the packs it summarises |
| 20 | Findings Engine | ✅ | `RuleResult` → `FindingInstance`; fingerprint, dedup, lifecycle, evidence, KB pinning, `/api/v1/findings` |
| 21 | Security Score Engine | ⬜ | Scoring algorithm, grade, risk level |
| 22 | Knowledge Base Integration | ⬜ | Article authoring, version pinning — 58 articles already seeded |
| 23 | Dashboard | ⬜ | Aggregates across projects and websites |
| 24 | Reports | ⬜ | Technical and executive, HTML and PDF |
| 25 | AI Assistant | ⬜ | Provider abstraction, redaction, validation |
| 26 | Verification (Re-scan) | ⬜ | Verification scans against prior findings |
| 27 | Production Deployment | ⬜ | Compose build, migrations, monitoring, checklist |

### Where the numbering diverged from the briefs

Steps 12, 13, 17, 18 and 19 are as issued. Three rows do not match a brief:

* **Step 14** became the scan pipeline and collector layer rather than the SSL pack.
  Step 17's file-probe rules could not exist without it, and the orchestrator's module
  registry had been empty since Step 9 — so scans ran, succeeded, and reported zero
  findings from rules that were registered and unreachable.
* **Steps 20 onward shifted** to make room for Steps 18 and 19 as issued.
* **Step 20's hardening pack became 19b and was deferred.** Seven of its fifteen checks
  duplicate rules already shipped, five require cross-rule aggregation that
  `RULE_ENGINE.md` §2 forbids ("Rules must never depend on other rules"), and three need
  packs that do not exist. It is a summary layer, so it belongs after the packs it
  summarises. Confirmed with the user.

Rows 15, 16, 19a and 19b carry the remaining pack titles and are PROVISIONAL; the brief
for each is authoritative when it arrives.

### What the remaining packs need

| Pack | Needs |
|---|---|
| **15 Cookies** | Nothing new. `RuleContext.cookies` is populated and `http/cookies.py` has `Cookie`, `SameSite`, `is_session_cookie`, `to_evidence()` |
| **16 SSL/TLS** | A TLS collector. `RuleContext.ssl_certificate` is declared and empty; certificate inspection needs a handshake, not an HTTP request |
| **19a WordPress** | A WordPress collector — ~14 endpoints. 19 of the 40-request HTTP budget remain |
| **19b Hardening** | The packs above, plus a decision on where a scan-wide summary lives — a rule cannot see other rules' verdicts |

### The gap that matters most — closed in Step 20

Findings are now written. A scan of `example.com` produces **14 `finding_instances`
rows**, each with a resolved `security_check_id`, a `knowledge_base_id` pinned to the
published article version, a typed and redacted evidence payload, and a recomputable
fingerprint. `GET /api/v1/findings` returns them highest-risk first, and the scan
session's five severity columns are computed from the rows rather than from the rule
results, so the two can never disagree.

**What remains:** `security_score`, `grade` and `risk_level` are still null on every
scan. Step 21 fills them, and it reads the persisted rows rather than the `RuleResult`
list — so a score and the findings behind it cannot diverge.

---

## Carried Forward

Items deferred from a completed step, recorded so they are not lost. Each names
the step that owns it.

| Item | Deferred From | Owner |
|------|:-------------:|-------|
| Breach-password check (`is_breached()` is a no-op) | 5 | 5 revisit |
| Password reset endpoints (`/auth/password/*`) | 5 | later |
| EMAIL verification (`/auth/email/*`) — blocks the `POST /websites` gate | 5 | later |
| Session management endpoints (`/auth/sessions`) | 5 | later |
| `logout-all` cannot deny-list other sessions' access tokens | 5 | later |
| Plan limits (`plan_limit_exceeded` defined, not enforced) | 6, 7 | 21 |
| `Idempotency-Key` handling | 6, 7 | later |
| Scan quota + per-user concurrency gates (4 and 5) | 9 | 21 |
| Row lock on quota gates (RATE_LIMITING.md §13) | 9 | 21 |
| Stranded-scan sweeper (row committed, enqueue failed) | 9 | 25 |
| `GET /projects/{id}/statistics` | 6 | 21 |
| Project summary aggregates (scores, findings, activity) | 6 | 19 |
| Website overview aggregates beyond the denormalized columns | 7 | 19 |
| `pytest` testing stack: `testcontainers`, `factory-boy` | 4 | 25 |
| ~~Finding Builder (`RuleResult` → `FindingInstance`)~~ — **closed in Step 20** | 12 | done |
| Rule catalog endpoint over `RuleRegistry.manifest()` | 12 | 23 |
| `Numeric` columns are annotated `Mapped[float]` but return `Decimal` at runtime (`security_checks.cvss_base_score`, `finding_instances.cvss_score`) — worked around in the seeder, not fixed at the model | 13 | later |
| KB articles for the 26 catalog rows still without detectors | 13, 17, 18, 19 | per implementing step |
| ~~**Finding rows are still not written**~~ — **closed in Step 20**. 14 rows on a real scan of `example.com`, foreign keys resolved, article versions pinned | 12, 17, 18, 19 | done |
| `security_score`, `grade`, `risk_level` remain null on every scan | 17, 18, 19 | 21 |
| INF-004 Directory Index Exposure — needs a directory reachable from a sitemap or a link, not a guessed name | 17 | later |
| FIL-004 Public Log Files — `wp-content/debug.log` needs a WordPress-aware collector | 17 | 19a |
| Scan artifact storage (`scan_artifact_path`) — `rule_execution_summary` covers the per-rule record for now | 9 | 24 |
| SRV-001 Server Information Disclosure — left DRAFT permanently; INF-001 owns the `Server` header | 18 | never |
| Nested SPF `include:` chains are not resolved, so DNS-005's lookup count is an upper bound on directly visible mechanisms only. Resolving them costs a query per include | 19 | later |
| DKIM selectors beyond the eight documented defaults are not discoverable; DNS-004 reports at MEDIUM confidence and says so | 19 | never |
| DNS-012 cannot confirm recursion is open to the internet without the abuse test the brief forbids; reported as an observation | 19 | never |
| Seven HARD-* checks duplicate shipped SRV rules; no rule built, mapping recorded | 19b | never |
| `robots.txt` is fetched and stored but no rule judges it — FIL-001 `robots.txt Found` and FIL-002 `sitemap.xml Found` remain DRAFT | 18 | later |
| A directory index found via `robots.txt` is reported by SRV-004, but the sensitive-entry analysis the WP brief asked for is not | 18 | 19a |
| `GET /findings/{id}/guidance` (`findings.md` §7) — resolves the pinned article and its `is_current_version` flag | 20 | 22 |
| `POST /findings/{id}/verify` (`findings.md` §10) — a wrapper over `POST /scans` with `scan_type=verification_scan` | 20 | 26 |
| `expand=knowledge_base`, `security_check`, `scan`, `website` (`findings.md` §3.5) — only `expand=evidence` is implemented | 20 | 22 |
| False-positive SUPPRESSION (`findings.md` §9.6) — needs storage; the API reports `suppression_status: not_supported` rather than promising it. §9.6 requires the rule to keep EXECUTING, so a half-implementation would create the blind spot it warns about | 20 | later |
| Per-finding severity override — FORBIDDEN by `findings.md` §3.1 and `finding_instances.md` §6. The override surface is `security_checks.severity`, §19's audited administrator action | 20 | never |
| Lifecycle audit events go to structlog, not a table (`finding_instances.md` §16). The per-row transition SEQUENCE is therefore not queryable — a row carries its CURRENT status only | 20 | later |
| Renaming an evidence `subject` changes a fingerprint, so the next scan resolves the old series and starts a new one. An evidence subject is part of a rule's contract; a rename warrants a `rule_version` bump | 20 | never |
| A stored, indexed `fingerprint` column would let PostgreSQL do series matching. Recomputation is used instead because a stored value can drift from its algorithm — revisit only if one website's history makes the per-rule load expensive | 20 | later |

---

## Documentation Reconciliations

Conflicts found between documents during implementation, resolved in code and
flagged for a documentation amendment.

| Conflict | Resolution |
|----------|-----------|
| `relationships.md` §16 says `projects.user_id`; `projects.md` §11 says `owner_id` | Used `owner_id` — the documented indexes cannot exist otherwise |
| `security_checks.md` §4 implies `knowledge_base_id` on the rule; `relationships.md` §16 puts `security_check_id` on the article | Followed relationships.md — the alternative is a circular FK |
| Step 5 brief said bcrypt; `PASSWORD_POLICY.md` §4.2 selects Argon2id | Argon2id, confirmed by the user |
| Step 5 brief said 8-char composition rules; `AUTHENTICATION.md` §6.2 says 12 chars, no composition | 12 chars, confirmed by the user |
| Step 6 brief listed a `deleted` filter; `projects.md` §12.3 makes deleted projects invisible | No `deleted` filter |
| `websites.md` §6.3 rejects non-default ports; `INPUT_VALIDATION.md` §6.3 permits 8000–9000 | Website registration uses the stricter resource rule |
| Step 3 omitted website overview columns for a Redis cache; `websites.md` §3.3 requires denormalized columns | Columns added — a Redis cache cannot serve the documented sort |
| Step 7 brief listed a `deleted` filter; `websites.md` §10.3 makes deleted websites invisible | No `deleted` filter |
| Step 8 brief proposed meta name `inspectwp-verification`; §8.3 specifies `inspectwp-site-verification` | Documented name used |
| Step 8 brief proposed a root-level per-token filename; §8.4 specifies `/.well-known/inspectwp-verification.txt` | Documented well-known path used |
| Step 8 brief proposed `/verification/token` and `/verification/reset`; §4 defines `POST /verification` for both | Documented path is canonical; both brief paths registered as hidden aliases |
| Step 9 brief listed a `starting` scan state; `scans.md` §3.1 defines seven states without it | Seven documented states; `is_terminal` derived server-side per §6.4 |
| Step 9 brief named the queue `scan_queue`; `CELERY.md` §4.1 names it `scans` | `scans`, matching the configured route |
| Step 9 brief asked for `POST /scans/{id}/retry`; §4 omits it and §8.4 makes retries automatic and invisible | Registered hidden; creates a NEW scan, never re-runs an immutable one |
| Step 10 brief listed `publicsuffix2`; `tldextract` bundles a PSL snapshot and needs no scan-time fetch | `tldextract` with network refresh disabled |
| Step 10 brief listed "User-Agent Rotation"; `docs/08_SECURITY/` puts detection evasion out of scope | Framework built; pool contains only self-identifying variants |
| This table listed Step 12 as "HTTP / HTTPS Scanner" and Step 15 as "Rule Engine Framework"; the briefs issued make 12 the Rule Engine Framework and 13 the HDR rule pack | Table renumbered to the briefs; 14 – 17 marked provisional |
| `RULE_ENGINE.md` §6/§7 put each rule's metadata in a `manifest.yaml` beside its detector | Metadata declared as class attributes on the rule, validated at import; `to_manifest()` emits the exact §7 document. A manifest is a second place for a rule's severity to live, and the mismatch it permits is invisible to any test that runs the rule |
| `RULE_ENGINE.md` §9 names the rule interface `detect(context)`; the Step 12 brief names it `execute()` | Both: `detect()` is the abstract method a rule author implements per §9, `execute()` is the concrete engine-called wrapper that applies preconditions, timing, and §9's None-means-pass |
| §12's execution order names ten phases; only nine `RuleCategory` values exist, and "HTTP" and "Redirects" are client observations rather than rule categories | Mapped in `registry._CATEGORY_ORDER`, with the correspondence documented there |
| Step 12 brief lists a Finding Builder; `FindingInstance` requires resolved `security_check_id` and `knowledge_base_id` FKs, which needs a database session the engine must not hold | Deferred to Step 18's Findings Engine; `RuleResult.to_evidence_payload()` supplies the JSONB half now |
| Step 14 and 15 briefs renumber the documented SSL and WordPress catalogs — the same ID means a different check (documented WP-001 "WordPress Detected" vs brief WP-001 "Version Exposed"; documented SSL-002 "Invalid Certificate" vs brief SSL-002 "Certificate Expired") | Documented IDs keep documented meanings; additional checks numbered above the documented range. Confirmed by the user. Applied to HDR-001–008 unchanged plus new HDR-009–016 |
| `SCANNER_CATALOG.md` §7 gives HDR-001 severity High; `SECURITY_KNOWLEDGE_BASE.md` §18 and `TRACEABILITY_MATRIX.md` §7 give the same check Medium with CVSS 5.3 | §7 followed — it is labelled the authoritative catalog and is what `security_checks` is seeded from |
| `SECURITY_KNOWLEDGE_BASE.md` §18 and `TRACEABILITY_MATRIX.md` §8 number articles `KB-0001`; `SCANNER_CATALOG.md` §12 maps `HDR-001 → KB-HDR-001` | §12's scheme, already chosen and seeded in Step 4 — it survives rule additions without renumbering |
| `SCANNER_CATALOG.md` §9 requires one directory per rule with `manifest.yaml`, `detector.py`, `tests.py`, `README.md` | One module per rule, one pack `README.md`, tests in `backend/tests/`. `manifest.yaml` is generated by `BaseRule.to_manifest()`; `tests.py` inside the app package would not be collected and would ship in the image |
| `SCANNER_CATALOG.md` §8 requires OWASP, CWE and author on every rule; `SECURITY_KNOWLEDGE_BASE.md` §4 adds CVSS — all four also live on `security_checks` | Declared on the rule class AND seeded; `tests/test_rules_headers.py::test_catalog_parity` asserts they agree. The seed cannot be derived from the registry — it holds rows for rules without detectors |
| `SCANNER_CATALOG.md` §8 requires an OWASP mapping on every rule; the Top 10 categorises weaknesses, and HDR-014/HDR-015 are informational notes about unused optional features | `BaseRule.validate()` requires OWASP except for `Severity.INFO`. Inventing a classification would be worse than recording none |
| Step 17 brief numbers fifteen checks `DISC-001`–`DISC-015`; the documented catalog uses `INF-` for Information Disclosure, and three of the requested checks already exist as `FIL-003`, `FIL-005`, `FIL-006` in Files & Directories | Documented IDs and categories kept; ten checks map onto `INF-*` (four documented, six new above the range) and five onto `FIL-*`. Confirmed by the user — category drives §12 ordering and report grouping, and `KB-FIL-006` was already published |
| Step 17 brief asks for `scanner/rules/information_disclosure/`; the pack spans two categories | One package `rules/disclosure/`, category declared per rule. Splitting it would duplicate `patterns.py`, `base.py` and `known.py` across two packages |
| `SCANNER_CATALOG.md` §7 lists INF-004 Directory Index Exposure and FIL-004 Public Log Files in these categories | Left DRAFT with the reason recorded in the seed: INF-004 needs a directory path that is not a guess, FIL-004 needs a WordPress-aware collector. Implementing them by guessing names would be brute force, which ADR-006 excludes |
| Step 19 brief numbers twelve checks `DNS-001`–`DNS-012`; four of those ids exist in `SCANNER_CATALOG.md` §7 with different meanings | Documented ids keep documented meanings (DNS-001 DNSSEC, DNS-002 SPF, DNS-003 DMARC, DNS-004 DKIM); the brief's weak-policy checks become DNS-005 and DNS-006. Six ids map one-to-one by coincidence |
| Step 19 brief lists DKIM detection; DNS offers no way to enumerate names under `_domainkey` | Eight documented provider selectors are checked, and DNS-004 reports at MEDIUM confidence stating that a custom selector would not be found. §16 reserves High for a directly observed fact |
| Step 19 brief asks for open-resolver detection and forbids abuse testing | DNS-012 reads the `RA` flag from a `SOA` query for the domain's OWN zone with `RD` cleared. It reports the flag and names what it cannot establish — confirming openness needs the forbidden test |
| Step 19 brief lists DNS records to collect; `ANY` would collect them in one query | `ALLOWED_TYPES` omits `ANY` — it is the amplification primitive, and its efficiency is exactly why it is refused. Twelve concrete types instead |
| `MAX_DNS_QUERIES_PER_SCAN` was 30, from an arithmetic sketch that counted 25 | Raised to 35 after a live run against `paypal.com` spent 29 — the sketch omitted the second lookup per MX target and the address lookup per nameserver. The worst case is now counted in full by a test |
| Step 20 brief's HARD-* pack has no catalog prefix and no §7 rows; `SECURITY_BEST_PRACTICES` exists in §11 with no documented rules | Deferred to 19b as a summary layer. Seven checks duplicate shipped SRV rules, five need cross-rule aggregation §2 forbids, three need unbuilt packs. Confirmed with the user |
| Step 18 brief numbers fifteen checks `SRV-001`–`SRV-015`; four of those ids exist in `SCANNER_CATALOG.md` §7 with different meanings, the brief lists directory listing twice (SRV-001 and SRV-012), and its SRV-010 duplicates INF-001 which shipped in Step 17 | Documented ids keep documented meanings (SRV-002/003/004); ten new checks numbered SRV-005–SRV-014. Thirteen rules cover all fifteen requests |
| Documented `SRV-001 Server Information Disclosure` is the `Server` header, which INF-001 already reports | SRV-001 left DRAFT permanently with the reason in the seed. One directive must not produce three findings, three severities and three articles. `relationships.md` §15 keeps the row rather than deleting it |
| Step 18 brief asks for directory-listing detection; Step 17 left INF-004 unimplemented because requesting candidate directory names is brute force | Directories are DERIVED from the page's own asset references and from `robots.txt`. A path the site never mentioned is never requested, and `/wp-admin/` and `/wp-login.php` are excluded even when referenced |
| Step 18 brief lists TRACE/TRACK/DEBUG detection; `HTTPMethod` has only GET, HEAD and OPTIONS by ADR-006 | Detected by reading the `Allow` header from `OPTIONS`. Accepts a known false negative — a server supporting TRACE without advertising it — rather than issuing an intrusive request. KB-SRV-002 gives the manual `curl` check |
| `MAX_PROBE_REQUESTS_PER_SCAN` was 25, argued for in Step 17; Step 18 needs 6 more and a WordPress pack needs ~14 | Raised to 40 with the arithmetic recorded in `budget.py`. Raised because the argue-for-your-paths mechanism worked, not because a pack overran it — 21 of 40 now spent |
| `ScanOrchestrator`'s docstring said "THE MODULE REGISTRY IS EMPTY IN STEP 9… Steps 11 to 17 register theirs" — and nothing ever did, so 16 production rules were unreachable and every scan reported zero findings | Step 14 built `app/scanners/modules/` with `EvidenceScanModule`, registered at startup in both the FastAPI lifespan and `worker_process_init` |
| `scan_sessions.rules_executed` and `rules_failed` held the number of scanner MODULES, so a whole scan reported `rules_executed=1` | Now genuine rule counts, with `rules_total`, `rules_passed`, `rules_skipped`, `findings_count`, the five severity columns and `rule_execution_summary` all populated |
| Step 21 brief asks for `PATCH /api/v1/findings/{id}`; `findings.md` §4 states there is no `PATCH` on this resource and §14 tests that it returns 405, because "a generic PATCH would permit arbitrary writes to severity, evidence, or rule references" | Both honoured. `POST /findings/{id}/status` is canonical; `PATCH` is a HIDDEN alias accepting only `status` and `note`, with `extra="forbid"` rejecting every other field. Same resolution as Step 8's `/verification/token` and Step 9's `/scans/{id}/retry` |
| Step 21 brief names eight lifecycle states (New, Open, Verified, Resolved, Reopened, Ignored, Risk Accepted, Archived); `FindingStatus` has seven different ones | All eight mapped onto what exists — `LIFECYCLE_ALIASES` records it. No `ALTER TYPE`: a new member would contradict §8.2's state machine, §5.4.2's `is_open`, and §13, which places risk acceptance in Phase 3. Risk Accepted is `false_positive` + reason `accepted_risk`, which §9.3 already defines |
| Step 21 brief asks for manual severity overrides; `findings.md` §3.1 marks severity NOT mutable and `finding_instances.md` §6 forbids changing a historical severity | The override surface is the CATALOG ROW — `security_checks.severity`, §19's audited administrator action. `normalise_severity` applies it when a rule reported its own default, and defers to the rule when it made a per-observation judgement. Severity and CVSS always come from the same source |
| Step 21 brief requires a fingerprint for re-scan, history and trend analysis; `finding_instances.md` §4 lists no such attribute and the brief forbids redesigning the schema | A pure function, RECOMPUTED from the row (`website_id`, `rule_id`, `affected_url`, and `detail_code` + item subjects inside the evidence JSONB). Stronger than storing it: a stored value can drift from its algorithm, and the symptom is every finding resolving and reappearing at once |
| Step 21 brief's dedup rule says "update existing finding instead of creating duplicates"; `relationships.md` §8 makes findings 1:N from the scan session and `finding_instances.md` §1 makes them immutable | Two scopes. WITHIN one scan, two results sharing a fingerprint produce one row. ACROSS scans, a new row plus a LIFECYCLE change on the earlier one — which is exactly what §9 authorises |
| Step 21 brief: "if finding disappears → mark Resolved"; `findings.md` §8.2 lists only `verification → resolved` | The SCANNER may resolve from all four open states; a USER still cannot resolve from any. §8.5's guarantee is that a user cannot self-declare a fix, and a scan that no longer observes the issue is the evidence §8.5 demands. §8.2's own `resolved → closed` row already contemplates "a subsequent clean scan" |
| `findings.md` §8.2 lists `resolved → detected` as how reappearance is recorded | The reappearance is the NEW scan's row plus §12's `finding.reappeared` event. The historical resolved row is NOT edited — it records that the issue was absent at that scan, which was true, and `finding_instances.md` §20 forbids making an immutable record assert otherwise |
| `findings.md` §5.6's table scopes website- and project-scoped collections to the latest completed scan and says nothing about a bare `GET /findings` | Scoped too. Found by a LIVE run: an unfiltered query returned every finding from every scan, presenting resolved findings from three scans ago as current. §5.6's sentence is the rule, not its table, and §5.2's own example shows both findings sharing one `scan_session_id` |
| `findings.md` §5.6 says "latest completed scan" without distinguishing scan type | Latest completed FULL scan. Found by a live run: after a verification scan of `HDR-001`, a website with fourteen findings reported ZERO, because the newest completed scan had only ever looked for one rule. A verification scan's result reaches the user through the LIFECYCLE of the findings it confirms, not as a new snapshot |
| `scan_sessions` severity columns were computed from `RuleResult.severity`; an administrator's catalog edit can change what a finding is STORED with | Computed from the persisted rows (`FindingsReport.severity_counts`). Otherwise `GET /scans/{id}` and `GET /findings?severity=critical` could report different numbers for one scan with no way to tell which was wrong |
| A rule that fires but has no catalog row or no PUBLISHED article cannot be stored — `findings.md` §7.7 says the equivalent codes "should never occur" | Recorded per candidate in `FindingsReport.unmapped_rule_ids`, logged at ERROR, and the scan's other findings are persisted. Aborting would trade fifty real findings for a seeding defect a log line reports just as well. A DRAFT article is never pinned: the pin is immutable, so a draft pinned today is cited forever |
| `ModuleResult` carried only `findings` (the failures) | Gained `results` — EVERY rule result. Resolution requires knowing which rules actually OBSERVED the target; a skipped rule observed nothing, and reading its silence as absence would resolve findings nobody checked. Still `list[object]`, so the orchestrator keeps no dependency on the rule engine |

---

## Scanner Coverage

Where the 82 catalog rows stand as of Step 20.

| Category | Implemented | Catalog rows | Notes |
|---|:---:|:---:|---|
| HTTP Security Headers | **16** | 16 | HDR-001 – HDR-016 |
| Information Disclosure | **10** | 11 | INF-004 needs a non-guessed directory path |
| Files & Directories | **5** | 8 | FIL-001/002 informational, FIL-004 needs a WP collector |
| Server Configuration | **13** | 14 | SRV-001 superseded by INF-001 |
| DNS | **12** | 12 | DNS-001 – DNS-012 |
| **Total production** | **56** | 82 | every one with a published KB article |
| SSL/TLS | 0 | 7 | needs a TLS collector (Step 16) |
| Cookies | 0 | 4 | needs nothing new (Step 15) |
| WordPress | 0 | 10 | needs a WP collector (Step 19a) |
| Security Best Practices | 0 | 0 | the HARD-* pack (Step 19b), no §7 rows |

**Per-scan cost:** 1 homepage fetch + up to 21 HTTP probes (ceiling 40, paced at 150 ms,
8 KB reads) + up to 29 DNS queries (ceiling 35, 5 s each, 20 s phase). Both ceilings are
constants no setting raises, and they are **separate** — HTTP hits the customer's web
server, DNS hits a resolver.

**Test suite:** 1352 passing.

**Findings:** a real scan of `example.com` writes **14 `finding_instances` rows** — every one with resolved foreign keys, a pinned article version, a typed and redacted evidence payload, and a recomputable fingerprint. The scan session's five severity columns are computed from those rows.

---

## Version History

| Date | Change |
|------|--------|
| 1 August 2026 | Created; Steps 1–6 complete, Step 7 in progress |
| 1 August 2026 | Steps 7 and 8 complete |
| 1 August 2026 | Step 9 complete |
| 1 August 2026 | Step 10 complete; Step 8's PSL carry-forward closed |
| 1 August 2026 | Step 12 (Rule Engine Framework) complete; Progress table renumbered to the issued briefs |
| 3 August 2026 | Step 13 (HTTP Security Headers Rule Pack) complete — 16 rules, 16 KB articles, catalog promoted to PRODUCTION, startup registration in both the API and the Celery worker |
| 3 August 2026 | Step 14 (Scan Pipeline + Collector Layer) complete — the rule engine is reachable from `POST /scans` for the first time; request budget, artifact model, error probe and known-file collector |
| 3 August 2026 | Step 17 (Information Disclosure Rule Pack) complete — 15 rules across two categories, 14 new KB articles, 31 production rules total. Verified end-to-end against real HTTP servers |
| 3 August 2026 | Step 18 (Server Configuration Rule Pack) complete — 13 rules, server probe collector, 13 new KB articles, **56 production rules**. Probe budget raised 25 → 40. Verified against four real servers (Apache, nginx, IIS, hardened) |
| 3 August 2026 | Step 19 (DNS Security Rule Pack) complete — 12 rules, DNS collector on dnspython, 12 new KB articles, **56 production rules**. Query ceiling raised 30 → 35 after a live run. Verified against four real domains |
| 3 August 2026 | Step 20's hardening pack deferred to 19b — seven checks duplicate shipped rules, five need aggregation §2 forbids, three need unbuilt packs |
| 4 August 2026 | Completion section added — 17 of 29 steps, with detection coverage and reachability recorded as the two measures that carry more information than a step count |
| 4 August 2026 | **Step 20 (Findings Engine) complete** — `RuleResult` → `FindingInstance`. Fingerprint, deduplication, evidence typing and redaction, knowledge base version pinning, two-table lifecycle, derived history, and `/api/v1/findings` with filtering, sorting, keyset pagination and search. **No migration.** The first finding rows the product has ever written; verified against two real sites and through the real Celery task body, which found two default-scope bugs the tests did not |
