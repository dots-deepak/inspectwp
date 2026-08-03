# Server Configuration Rule Pack

**Rule IDs:** SRV-002 – SRV-014 (SRV-001 deliberately not implemented)
**Category:** `RuleCategory.SERVER_CONFIGURATION`
**Status:** Production
**Implemented:** Step 18

Satisfies `SCANNER_CATALOG.md` §9's `README.md` requirement. Each rule's module
carries its detection reasoning in full; this file is the index and the rationale
that spans rules.

---

## 1. Mapping from the Step 18 brief

Fifteen checks were requested. Thirteen rules implement them, and two produce no new
rule because they duplicate something that already exists.

| Brief | Implemented as | Severity | New? |
|---|---|---|:---:|
| SRV-006 TRACE / TRACK / DEBUG | **SRV-002** TRACE Method Enabled | High | |
| SRV-007 OPTIONS disclosure | **SRV-003** OPTIONS Method Exposure | Low | |
| SRV-001 + SRV-012 directory listing | **SRV-004** Directory Browsing Enabled | Medium | |
| SRV-003 Default Apache page | **SRV-005** | Low | ✓ |
| SRV-004 Default nginx page | **SRV-006** | Low | ✓ |
| SRV-005 Default IIS page | **SRV-007** | Low | ✓ |
| SRV-002 Default error pages | **SRV-008** | Low | ✓ |
| SRV-008 Missing HTTPS redirect | **SRV-009** | Medium | ✓ |
| SRV-009 Mixed availability | **SRV-010** | Medium | ✓ |
| SRV-011 Improper redirects | **SRV-011** | Low | ✓ |
| SRV-013 Cache-Control | **SRV-012** | Low | ✓ |
| SRV-014 Compression | **SRV-013** | Low | ✓ |
| SRV-015 MIME type | **SRV-014** | Low | ✓ |

### Two requested checks produce no rule

**The brief lists directory listing twice** — `SRV-001 Directory Listing Enabled` and
`SRV-012 Open Directory Index` are the same check. One rule, SRV-004.

**`SRV-010 Server Banner Exposure` already exists as INF-001**, shipped in Step 17.
Documented `SRV-001 Server Information Disclosure` is the same check a third time. One
`Server` directive would have produced three findings, three severities and three
articles. `SRV-001` stays DRAFT in the catalog with that reason recorded in the seed —
`relationships.md` §15 keeps rules permanently, because a historical finding may
reference one.

`test_srv001_is_not_implemented` and `test_no_srv_rule_reads_the_server_header` pin
both decisions.

---

## 2. What this pack needed that did not exist

Six rules cannot be answered from the homepage response, so Step 18 added
[`collectors/server.py`](../../collectors/server.py) — six requests, each argued for
individually:

| Request | Buys |
|---|---|
| `OPTIONS /` | the advertised method list, for SRV-002 and SRV-003 |
| the **opposite** scheme | HTTPS enforcement, for SRV-009 and SRV-010 |
| `/robots.txt` | real paths, declared by the site |
| 3 × directory | a generated index, for SRV-004 |

### Directories are derived, never guessed

This is the decision that made SRV-004 possible at all. Step 17 left INF-004
unimplemented precisely because detecting a directory index needs a directory, and
requesting candidate names — `/backup/`, `/old/`, `/admin/` — is brute force, which
ADR-006 and every brief exclude.

A page's own markup contains real paths. An
`<img src="/wp-content/uploads/2024/03/hero.jpg">` proves that directory exists,
because the site just served a file from it. `robots.txt` names paths more explicitly
still. Following a published reference is not guessing, and **a path the site never
mentioned is never requested** — `test_no_directory_is_ever_guessed` asserts it.

Paths are ordered deepest-first: a deep asset directory is far likelier to be an
unconfigured autoindex than a shallow one, because shallow directories are the ones
people remember to configure.

`/wp-admin/`, `/wp-login.php` and similar are never probed even when referenced.
Requesting them puts scanner traffic in a customer's auth logs and can trip a
login-protection lockout — the scan causing an operational problem rather than
detecting one.

### TRACE is detected by reading, never by sending

`HTTPMethod` has only GET, HEAD and OPTIONS, so this is structural rather than a
policy. SRV-002 reads the `Allow` header.

**The cost is a known false negative:** a server that supports `TRACE` without
advertising it is missed. That is the correct trade — issuing the request would be
intrusive testing against a customer's server — and the rule's evidence says the
observation came from `Allow` rather than implying completeness. KB-SRV-002 gives the
`curl` command for confirming it manually.

---

## 3. The pack's characteristic false positive

A reverse proxy or CDN can produce **nine of the fifteen** requested findings on its
own: it answers `OPTIONS`, normalises `Cache-Control`, adds compression, and serves its
own error pages.

`ServerRule.edge_evidence()` annotates every such finding with the detected edge —
Cloudflare, CloudFront, Fastly, Akamai, Azure Front Door, or a generic proxy.

**It suppresses nothing.** A header rewritten at the edge is still what a visitor
receives, and telling a customer "this is fine because you use Cloudflare" would be
guessing about an origin configuration the scan cannot see. It points them at where to
look.

### Per-rule false positive controls

| Case | Naive result | What the pack does |
|---|---|---|
| Plain `Allow: GET, HEAD, POST, OPTIONS` | SRV-003 fires | Passes — `OPTIONS` is documented HTTP and CORS needs it |
| A page *about* nginx | SRV-006 fires | Passes — two independent signals required |
| `Server: nginx/1.24.0` on a real site | default-page rule fires | Passes — the header is never used to confirm |
| A custom 404 with friendly copy | SRV-008 fires | Passes — signature-anchored to vendor markup |
| A Cloudflare error page | SRV-008 fires | Passes — not in the signature list |
| `http://` → `https://` 301 | SRV-009 fires | Passes — the **redirect chain** decides, not the status |
| A parked page over plaintext | SRV-010 fires | Passes — bodies must be the same document |
| One or two redirects | SRV-011 fires | Passes — three or more, and then only Low |
| `Cache-Control: public` alone | SRV-012 fires | Passes — only `public` **plus** a cookie |
| Compression alone | SRV-013 fires | Passes — only with a session cookie, at Low |
| An HTML fragment as `text/plain` | SRV-014 fires | Passes — a document needs a doctype or `<html>` |
| An article titled "An Index of Terms" | SRV-004 fires | Passes — anchored to `<title>Index of /` |

### A probe that did not happen is a SKIP

The pack's most dangerous failure mode, because it is silent in the permissive
direction: an `Allow` header nobody requested is not a server that allows nothing.

`ServerRule` turns `requires_probe`, `requires_options` and
`requires_opposite_scheme` into skips, so a rule cannot forget the guard.
`rules_skipped` then says "we did not check"; a pass would say "we checked and it is
fine".

---

## 4. Why one misconfiguration produces one finding

| Concern | Owning rule |
|---|---|
| `Server` header | **INF-001** only. No SRV rule reads it |
| `TRACE` / `TRACK` / `DEBUG` | **SRV-002**. SRV-003 excludes them explicitly |
| Diagnostic error output | **INF-008** / **INF-009**. SRV-008 defers when they match |
| Plaintext serving content | **SRV-009** (enforcement) vs **SRV-010** (a parallel copy) |
| No HTTPS at all | **SSL-001**'s finding. SRV-009 and SRV-010 skip |

SRV-014 carries one deliberate cross-reference: when the `Content-Type` is wrong and
`nosniff` is absent, the page **depends on sniffing to render**, so HDR-004's
remediation would break it. The finding says to fix the type first — an ordering
dependency neither rule could state alone.

---

## 5. Severity reasoning worth stating

Three rules are deliberately lower than a naive reading suggests, and the reasoning is
the substance of the rule:

**SRV-002 is High with CVSS 5.3.** The documented severity is followed, but every
current browser blocks `TRACE`, so the primary exploitation path is closed. The score
reflects what is actually reachable — a proxy or non-browser client in the path.
`DEBUG` escalates to Critical with 8.6, because attaching a debugger is code
execution rather than disclosure.

**SRV-013 is Low.** BREACH needs four preconditions and a passive scan can observe
exactly one. The finding says which three were not checked, and the article recommends
per-request CSRF tokens rather than disabling compression — which would cost every
visitor bandwidth to mitigate an attack needing thousands of requests.

**SRV-011's cross-domain case is Info and says the SCANNER stopped.** Presenting our
own redirect limit as the customer's misconfiguration would be the worst kind of false
positive: unfalsifiable from their side.

---

## 6. Performance — `SCANNER_CATALOG.md` §14

Seven rules cost string inspection only. Six share six requests made once by the
collector.

| | |
|---|---|
| Scan-wide ceiling | **40**, raised from 25 in Step 18 |
| Step 17 spends | 15 — error probe + 14 known files |
| Step 18 spends | 6 |
| Remaining for later packs | 19 |
| Pacing | 150 ms between probes, serial |
| Read cap per probe | 8 KB |

The ceiling was raised because the mechanism it exists for **worked** rather than
because a pack overran it: Step 18 came to the number with six justified requests, and
25 could not also carry a WordPress pack's fourteen endpoints. Raising it again to
accommodate a list nobody argued for is not acceptable — `budget.py` records that.

---

## 7. Layout

```
server/
├── README.md        this file
├── __init__.py      imports every rule, which is what registers them
├── base.py          ServerRule — probe preconditions, evidence, edge annotation
├── signatures.py    default-page and default-error-page patterns
└── srv_0NN_*.py     thirteen rules
```

Same §9 deviation as Steps 13 and 17 — one module per rule rather than a directory
with `manifest.yaml` — recorded in `ROADMAP.md`.

---

## 8. Tests

`backend/tests/test_rules_server.py` — 150 tests covering §13's four required kinds and
the brief's "Different Web Servers" case, plus:

- **`test_well_configured_server_produces_no_finding`** — all thirteen against a
  correctly configured server
- **`test_probe_rules_skip_when_nothing_was_probed`** — the permissive-direction guard
- **`test_a_page_about_the_server_is_not_a_default_page`** — the pack's highest-risk
  false positive, tested for all three servers
- **`test_no_directory_is_ever_guessed`** and the auth-path exclusion
- **`test_srv001_is_not_implemented`** / **`test_no_srv_rule_reads_the_server_header`**
- **`test_no_rule_can_issue_a_request`** — asserts `HTTPMethod` has exactly GET, HEAD
  and OPTIONS

Verified additionally **outside pytest** against four real local HTTP servers: a
misconfigured Apache (6 SRV findings including TRACE at High and a directory listing
with no filename quoted into evidence), a stock nginx install (SRV-006 only, Apache and
IIS rules silent), a stock IIS install (SRV-007 only), and a correctly configured server
(nothing above Info). 21 of 40 probe budget spent, none dropped.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 3 August 2026 | Initial pack — 13 rules |
