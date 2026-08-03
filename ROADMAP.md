# InspectWP — Implementation Roadmap

**Status tracker for the phased build.**
Updated as each step completes. `✅` means implemented, tested, and verified
against the documentation; `🚧` means in progress; `⬜` means not started.

This file tracks IMPLEMENTATION PROGRESS only. The authoritative specification
is `docs/` — where this file and a document disagree, the document is right.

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
| 20 | Findings Engine | ⬜ | **Finding rows are still not written** — the blocker for the whole product surface |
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

### The gap that matters most

**No `finding_instances` row has ever been written.** 56 production rules execute on
every scan and their results are persisted only as counters and
`rule_execution_summary` JSONB. `GET /scans/{id}` reports "16 findings, 3 critical";
`GET /scans/{id}/findings` would return nothing, because Step 19's Findings Engine has
not run. `security_score`, `grade` and `risk_level` are null on every scan.

That is now the single largest gap between what the scanner detects and what the product
can show.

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
| Scan artifact storage (`scan_artifact_path`) | 9 | 18 |
| `GET /projects/{id}/statistics` | 6 | 21 |
| Project summary aggregates (scores, findings, activity) | 6 | 19 |
| Website overview aggregates beyond the denormalized columns | 7 | 19 |
| `pytest` testing stack: `testcontainers`, `factory-boy` | 4 | 25 |
| Finding Builder (`RuleResult` → `FindingInstance`) — needs FK resolution for `security_check_id` and `knowledge_base_id`, and a session the engine must not hold | 12 | 18 |
| Rule catalog endpoint over `RuleRegistry.manifest()` | 12 | 23 |
| `Numeric` columns are annotated `Mapped[float]` but return `Decimal` at runtime (`security_checks.cvss_base_score`, `finding_instances.cvss_score`) — worked around in the seeder, not fixed at the model | 13 | later |
| KB articles for the 26 catalog rows still without detectors | 13, 17, 18, 19 | per implementing step |
| **Finding rows are still not written.** The pipeline produces `RuleResult` objects and persists the COUNTERS and `rule_execution_summary`; `finding_instances` rows need FK resolution for `security_check_id` and `knowledge_base_id` | 12, 17, 18, 19 | 20 |
| `security_score`, `grade`, `risk_level` remain null on every scan | 17, 18, 19 | 21 |
| INF-004 Directory Index Exposure — needs a directory reachable from a sitemap or a link, not a guessed name | 17 | later |
| FIL-004 Public Log Files — `wp-content/debug.log` needs a WordPress-aware collector | 17 | 19a |
| Scan artifact storage (`scan_artifact_path`) — `rule_execution_summary` covers the per-rule record for now | 9 | 20 |
| SRV-001 Server Information Disclosure — left DRAFT permanently; INF-001 owns the `Server` header | 18 | never |
| Nested SPF `include:` chains are not resolved, so DNS-005's lookup count is an upper bound on directly visible mechanisms only. Resolving them costs a query per include | 19 | later |
| DKIM selectors beyond the eight documented defaults are not discoverable; DNS-004 reports at MEDIUM confidence and says so | 19 | never |
| DNS-012 cannot confirm recursion is open to the internet without the abuse test the brief forbids; reported as an observation | 19 | never |
| Seven HARD-* checks duplicate shipped SRV rules; no rule built, mapping recorded | 19b | never |
| `robots.txt` is fetched and stored but no rule judges it — FIL-001 `robots.txt Found` and FIL-002 `sitemap.xml Found` remain DRAFT | 18 | later |
| A directory index found via `robots.txt` is reported by SRV-004, but the sensitive-entry analysis the WP brief asked for is not | 18 | 19a |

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

---

## Scanner Coverage

Where the 82 catalog rows stand as of Step 19.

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

**Test suite:** 1236 passing.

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
