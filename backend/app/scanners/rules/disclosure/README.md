# Information Disclosure & File Exposure Rule Pack

**Rule IDs:** INF-001, 002, 003, 005, 006–011 · FIL-003, 005, 006, 007, 008
**Categories:** `INFORMATION_DISCLOSURE`, `FILES_AND_DIRECTORIES`
**Status:** Production
**Implemented:** Step 17

Satisfies `SCANNER_CATALOG.md` §9's `README.md` requirement. Each rule's module
carries its detection reasoning in full; this file is the index and the rationale
that spans rules.

---

## 1. Mapping from the Step 17 brief

The brief numbered fifteen checks `DISC-001` – `DISC-015`. Documented IDs keep
documented meanings; new checks are numbered above the documented range.

| Brief | Implemented as | Category | Severity | New? |
|---|---|---|---|:---:|
| DISC-001 Server header | **INF-001** Server Banner Disclosure | Info Disclosure | Low | |
| DISC-002 X-Powered-By | **INF-003** X-Powered-By Header | Info Disclosure | Low | |
| DISC-003 X-AspNet-Version | **INF-006** ASP.NET Version Exposed | Info Disclosure | Low | ✓ |
| DISC-004 X-AspNetMvc-Version | **INF-007** ASP.NET MVC Version Exposed | Info Disclosure | Low | ✓ |
| DISC-005 PHP version | **INF-002** PHP Version Disclosure | Info Disclosure | Medium | |
| DISC-006 Verbose error page | **INF-008** Verbose Error Page | Info Disclosure | Medium | ✓ |
| DISC-007 Stack trace | **INF-009** Stack Trace Exposed | Info Disclosure | High | ✓ |
| DISC-008 Git repository | **FIL-005** Git Repository Exposure | Files & Dirs | Critical | |
| DISC-009 Environment file | **FIL-006** Environment File Exposure | Files & Dirs | Critical | |
| DISC-010 Composer files | **FIL-007** Composer Files Accessible | Files & Dirs | Medium | ✓ |
| DISC-011 Package manifests | **FIL-008** Package Manifest Accessible | Files & Dirs | Low | ✓ |
| DISC-012 Backup files | **FIL-003** Public Backup Files | Files & Dirs | High | |
| DISC-013 Configuration files | **INF-005** Sensitive File Exposure | Info Disclosure | High | |
| DISC-014 Sensitive headers | **INF-010** Sensitive HTTP Headers Exposed | Info Disclosure | Low | ✓ |
| DISC-015 Technology versions | **INF-011** Technology Version Leakage | Info Disclosure | Low | ✓ |

The `.git`, `.env` and backup checks stay in **Files & Directories** with their
documented IDs rather than moving to Information Disclosure. Category drives §12's
execution order and how a report groups findings, and `KB-FIL-006` was already
published against `FIL-006`. Confirmed with the user; recorded in `ROADMAP.md`.

Two documented rules in these categories remain **DRAFT**, with the reason
recorded in `seed_data/security_checks.py`:

- **INF-004 Directory Index Exposure** — needs a directory to request, and
  requesting candidate directory names is brute force.
- **FIL-004 Public Log Files** — a log path is not deterministic; covering
  `wp-content/debug.log` needs a WordPress-aware collector.

---

## 2. Two kinds of rule

**Ten read the response the scan already fetched** — headers and body. Cost:
string inspection, no requests.

**Five read artifacts a collector fetched**, because `.env` cannot be judged from
the homepage: INF-005, FIL-003, FIL-005, FIL-006, FIL-007, FIL-008.

No rule fetches anything. `BaseRule` has no client and `RuleContext` carries none,
so ADR-006's passive-only constraint holds structurally —
`tests/test_rules_disclosure.py::test_no_rule_can_issue_a_request` asserts it
against the source with prose stripped.

---

## 3. Why one leak produces one finding

The overlaps here are the easiest place to double-report, so each boundary is
deliberate and tested:

| Boundary | Rule |
|---|---|
| `Server` | INF-001 only. INF-010 and INF-011 do not read it |
| `X-Powered-By` | INF-003 reports the header; INF-002 reports the PHP version in it |
| `X-AspNet*` | INF-006 / INF-007 only |
| `X-Generator`, `X-Drupal-*` | INF-011 only |
| A full stack trace | INF-009. INF-008 returns `None` when one is present |
| Internal hostnames, debug tokens | INF-010 only — topology, not versions |

A customer who fixes one thing should see one finding resolve. Two rules reporting
the same header means fixing it resolves one and leaves the other.

---

## 4. False positive prevention

The file rules carry the highest risk in the whole product: a Critical finding on a
site that has no `.env` would be the most damaging output InspectWP could produce.

### Three gates before a file is confirmed

Applied by the collector, so all five file rules inherit them:

1. **A success status.** Necessary, nowhere near sufficient.
2. **Not the site's own error page.** Compared against the soft-404 baseline the
   error probe established.
3. **A content signature match.** `.git/HEAD` must contain a ref or a SHA anchored
   at the start; `.env` must contain `KEY=value`; an archive must begin with archive
   magic bytes; `composer.json` must *parse* as JSON with a recognised key.

Any one alone produces false positives. Together, a confirmed artifact is something
a customer can verify with one `curl`.

Gate 2 and gate 3 fail in **opposite directions**, which is what makes the pair
reliable — and why gate 2 can afford to be strict. See §6.

### Header and body rules

| Case | Naive result | What the pack does |
|---|---|---|
| `Server: cloudflare` | Reported as a version leak | Info — no version present, no suppression list needed |
| `Server: nginx/1.18.0` | — | Low, version reported |
| A custom styled 404 | INF-008 fires | Passes — signature-based, not status-based |
| A Cloudflare error page | INF-008 fires | Passes — no framework diagnostics |
| Prose describing a stack trace | INF-009 fires | Passes — patterns require a frame's structural form |
| `X-Cache: HIT`, `CF-Ray` | INF-010 fires at Low | **Info** — normal on every CDN-fronted site |
| `<meta name="generator">` in page content | INF-011 fires | Passes — `<head>` only. Otherwise any commenter could create a finding |
| `PHPSESSID` cookie | INF-002 infers a version | Passes — §16 forbids inference at High confidence |
| `X-AspNet-Version: hidden` | INF-006 fires | Passes — a rewritten placeholder is not a build |
| `registry.npmjs.org` in a manifest | FIL-008 escalates | Stays Low — a public registry is normal |

### An unprobed path skips, never passes

`FileExposureRule.applies_to` returns False when none of a rule's paths was
reached — an unreachable target, an exhausted budget. The rule then **skips**, and
`rules_skipped` says so honestly.

This is the most consequential guard in the layer. Passing would convert an
unspent request budget into a clean bill of health.

---

## 5. Credential containment

`redact()` runs before any snippet reaches evidence, and evidence flows into a
finding, an HTML report, a PDF, and the AI layer's context. Redacted forms:

- `KEY=value` / `KEY: value` / `"key": "value"` where the key names something
  sensitive
- **`define('DB_PASSWORD', '...')`** — PHP configuration uses a function call, not
  an assignment. This was missed at first, and it is the single most common way a
  live database password reaches this layer, via `wp-config.php.bak`
- URIs with inline credentials — `mysql://user:pass@host`
- PEM private key blocks, refused outright rather than masked

Public response headers are **not** redacted wholesale, and the boundary is
deliberate: a `Server` header's value is already sent to every visitor, so quoting
it is not a disclosure the scanner created, and refusing to quote it would make the
evidence unverifiable. The URI-credential form is still stripped from `Via` and
`X-Backend-Server`, because proxy configurations have been seen carrying one.

`test_no_rule_leaks_a_secret` drives **every** rule with credential-laden inputs
and asserts the token appears in no evidence field. A runtime test, not a source
scan — a rule may legitimately read a raw snippet to classify it (FIL-008 does, to
tell a private registry from a public one); what matters is what comes out.

---

## 6. Bugs this pack's tests found

Recorded because each was invisible to review and each would have shipped.

**`SoftErrorBaseline.matches()` dismissed real files.** A length-based fallback
treated any response within one 512-byte bucket of the error page, with the same
status, as the error page. A `.env` is ~80 bytes; a styled 404 is ~200; both return
200 on a soft-404 site. A genuine credential exposure was discarded. The fallback
is gone — strictness is safe because gate 3 still has to confirm content.

**The fingerprint did not normalise echoed paths.** Many soft-404 pages interpolate
the requested path. Without stripping path-like text, the page returned for `/.env`
and the page returned for `/.git/HEAD` fingerprinted differently, so gate 2 quietly
did nothing on exactly the sites it exists for.

**`BaseRule.fail(cvss=None)` could not clear the score.** `None` was the default,
so it was indistinguishable from "not supplied" and the class default applied —
producing an INFO finding beside a Low CVSS, the exact contradiction `fail()`
documents that it prevents. Now a sentinel.

**The PHP warning pattern missed the default configuration.** PHP's `html_errors`
is **on by default**, so the real form is `<b>Warning</b>:  mysqli_connect()`, with
`</b>` between the word and the colon. `Warning\s*:` matched only the rarer
plaintext form.

---

## 7. Performance — `SCANNER_CATALOG.md` §14

The header and body rules cost string inspection only.

The five file rules cost **no requests of their own**. The collector probes
fourteen paths once and all five rules read the same artifact set — which is what
§14's "avoid duplicate network calls" and "reuse shared scan context" mean in
practice.

Per scan, beyond the pages a scan must fetch:

| | |
|---|---|
| Request ceiling | **25**, a constant no setting raises |
| Spent by Step 17 | 15 — one error probe plus fourteen paths |
| Left for later packs | 10 |
| Pacing | 150 ms between probes, serial not concurrent |
| Read cap per probe | 8 KB |

The read cap is a **correctness** control, not an optimisation: a probe for
`/backup.sql` may find a multi-gigabyte dump, and the scan needs a few hundred
bytes to identify it. Downloading the rest would make the scanner the largest
consumer of the exposure it is reporting.

---

## 8. Layout

```
disclosure/
├── README.md      this file
├── __init__.py    imports every rule, which is what registers them
├── base.py        DisclosureRule / FileExposureRule — evidence shapes
├── known.py       each rule's paths, DERIVED from the collector's list
├── patterns.py    version extraction and error signatures — pure and total
├── inf_0NN_*.py   ten header and body rules
└── fil_0NN_*.py   five file rules
```

`known.py` derives its path tuples from `collectors/known_files.py` rather than
retyping them. A rule looking up `/.env.backup` when the collector probes
`/.env.local` finds nothing, reports a pass, and nothing objects — a check that
appears to work and does not.
`test_file_rules_declare_paths_the_collector_actually_probes` pins it.

One package, two categories: the alternative would split `patterns.py`, `base.py`
and `known.py` across two packages or duplicate them. Category is declared per
rule, so §12's ordering and report grouping are unaffected by the packaging.

### Deviation from `SCANNER_CATALOG.md` §9

One **module** per rule rather than one directory with `manifest.yaml`,
`detector.py`, `tests.py`, `README.md`. Same reconciliation as Step 13, recorded in
`ROADMAP.md`: metadata lives on the class so it cannot disagree with the detector,
`to_manifest()` generates the §7 document, and `tests.py` inside the application
package would neither be collected by pytest nor belong in the deployed image.

---

## 9. Tests

`backend/tests/test_rules_disclosure.py` — 150 tests covering §13's four required
kinds for all fifteen rules, plus:

- **`test_clean_site_produces_no_finding`** — all fifteen against a response that
  discloses nothing and a site with no exposed files
- **`test_unprobed_paths_skip_never_pass`** — the unspent-budget guard
- **`test_no_rule_leaks_a_secret`** — runtime credential containment
- **`test_catalog_parity`** — binds every rule to its `security_checks` row
- **`test_every_rule_has_a_published_article`** — §12's one-article mapping

`backend/tests/test_collectors.py` — 43 tests on the budget, redaction, the three
artifact states, the soft-404 baseline and the three gates.

`backend/tests/test_scan_pipeline.py` — 20 tests on the join: one homepage fetch,
the error probe first, budget respected, unreachable targets still running rules,
and a soft-404 site producing no file findings.

Verified additionally **outside pytest** against three real local HTTP servers over
real sockets: an unhardened PHP site (18 findings, three Critical, no credential in
any payload), a soft-404 site (zero file findings), and a hardened site.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 3 August 2026 | Initial pack — 15 rules across two categories |
