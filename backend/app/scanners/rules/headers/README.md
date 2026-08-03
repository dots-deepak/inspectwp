# HTTP Security Headers Rule Pack

**Rule IDs:** HDR-001 – HDR-016
**Category:** `RuleCategory.HTTP_SECURITY_HEADERS`
**Scanner module:** `security_header_scanner`
**Status:** Production
**Implemented:** Step 13

This document satisfies `SCANNER_CATALOG.md` §9's `README.md` requirement for the
pack. Each rule's own module carries its detection reasoning in full; this file is
the index and the design rationale that spans rules.

---

## 1. What this pack does

Sixteen rules judge the security-relevant headers on the response a scan already
fetched. No rule in this pack issues a request, opens a socket, or touches the
database — `tests/test_rules_headers.py` asserts both structurally.

That constraint is what makes the pack cheap: its entire cost is sixteen string
inspections over a response the HTTP client already read, so it adds nothing to a
scan's HTTP load. `SCANNER_CATALOG.md` §14 asks rules to "minimize HTTP requests"
and "reuse shared scan context"; here the number of requests is zero.

---

## 2. Rule index

| ID | Name | Severity | CVSS | Confidence | KB | Header |
|----|------|----------|------|------------|----|--------|
| HDR-001 | Missing HSTS Header | High | 6.5 | High | KB-HDR-001 | `Strict-Transport-Security` |
| HDR-002 | Missing CSP Header | High | 6.1 | High | KB-HDR-002 | `Content-Security-Policy` |
| HDR-003 | Missing X-Frame-Options | Medium | 4.3 | High | KB-HDR-003 | `X-Frame-Options` |
| HDR-004 | Missing X-Content-Type-Options | Medium | 4.3 | High | KB-HDR-004 | `X-Content-Type-Options` |
| HDR-005 | Missing Referrer-Policy | Low | 3.1 | High | KB-HDR-005 | `Referrer-Policy` |
| HDR-006 | Missing Permissions-Policy | Low | 3.1 | High | KB-HDR-006 | `Permissions-Policy` |
| HDR-007 | Weak CSP Configuration | Medium | 5.4 | **Medium** | KB-HDR-007 | `Content-Security-Policy` |
| HDR-008 | Insecure CORS Configuration | High | 7.5 | High | KB-HDR-008 | `Access-Control-Allow-*` |
| HDR-009 | Weak HSTS Configuration | Low | 3.1 | High | KB-HDR-009 | `Strict-Transport-Security` |
| HDR-010 | Weak X-Frame-Options | Medium | 4.3 | High | KB-HDR-010 | `X-Frame-Options` |
| HDR-011 | Weak Referrer-Policy | Low | 3.1 | High | KB-HDR-011 | `Referrer-Policy` |
| HDR-012 | Weak Permissions-Policy | Low | 3.1 | High | KB-HDR-012 | `Permissions-Policy` |
| HDR-013 | Missing Cross-Origin-Opener-Policy | Low | 3.1 | High | KB-HDR-013 | `Cross-Origin-Opener-Policy` |
| HDR-014 | Missing Cross-Origin-Embedder-Policy | Info | — | High | KB-HDR-014 | `Cross-Origin-Embedder-Policy` |
| HDR-015 | Missing Cross-Origin-Resource-Policy | Info | — | High | KB-HDR-015 | `Cross-Origin-Resource-Policy` |
| HDR-016 | Deprecated Security Headers | Low | — | High | KB-HDR-016 | four legacy headers |

**HDR-001 – HDR-008 are `SCANNER_CATALOG.md` §7's documented rules**, with the
documented names and severities. **HDR-009 – HDR-016 are new**, numbered above the
documented range so no existing ID changes meaning — a `finding_instances.rule_id`
stored by an earlier release still means what it meant. Recorded in `ROADMAP.md`
as a catalog amendment.

### Severity conflict on HDR-001

`SCANNER_CATALOG.md` §7 says **High**. `SECURITY_KNOWLEDGE_BASE.md` §18 and
`TRACEABILITY_MATRIX.md` §7 both say **Medium**, CVSS 5.3, for the same check.

The catalog is followed, because §7 is labelled the authoritative rule catalog and
is what `security_checks` is seeded from. Recorded in `ROADMAP.md`.

### Confidence

Every rule reports **High** except HDR-007. `RULE_ENGINE.md` §16 reserves High for
a directly observed fact, and the absence of a header is directly observed —
§16 names "Missing HTTP Header" as its High example.

HDR-007 is Medium because part of what it reports is a judgement about
completeness rather than an observation: a policy without `base-uri` may be
entirely adequate for a site that emits no `<base>` tag. The rule reports what it
sees; it does not claim certainty it lacks.

---

## 3. Why "missing" and "weak" are separate rules

Four headers have two rules each:

| Header | Missing | Weak |
|--------|---------|------|
| `Strict-Transport-Security` | HDR-001 | HDR-009 |
| `X-Frame-Options` | HDR-003 | HDR-010 |
| `Referrer-Policy` | HDR-005 | HDR-011 |
| `Permissions-Policy` | HDR-006 | HDR-012 |

The alternative is one rule per header with a variable severity. It is worse, for
a reason that only appears later:

A finding is immutable and its lifecycle is tracked per rule (ADR-010). A site
that fixes a missing header by adding a weak value has **resolved** one problem
and **introduced** another. With one rule, that reads as a finding that never went
away — the customer did work and the report did not acknowledge it. With two, the
history records what actually happened.

Each pair is also mutually exclusive by construction: the "missing" rule returns
`None` when a value is present, and the "weak" rule returns `None` when it is
absent. A site never receives both for one header.

Execution order places each pair adjacently, so a report reads in the order a
customer would fix things. `tests/test_rules_headers.py` asserts the adjacency.

---

## 4. False positive prevention

The naive version of several of these rules is wrong. A missed finding is a gap; a
false positive is worse, because a customer told to fix something already correct
stops believing the next finding too.

| Case | Naive result | What the pack does |
|------|--------------|--------------------|
| CSP `frame-ancestors` present, no `X-Frame-Options` | HDR-003 fires | Passes — `frame-ancestors` supersedes it, and the naive advice pushes config backwards |
| CSP `'unsafe-inline'` alongside a nonce | HDR-007 fires | Passes — CSP L2+ browsers ignore it; it is kept for old ones |
| CSP delivered by `<meta http-equiv>` | HDR-002 fires | Passes — a valid delivery mechanism WordPress plugins use |
| Referrer policy delivered by `<meta name="referrer">` | HDR-005 fires | Passes |
| `Feature-Policy` present, no `Permissions-Policy` | HDR-006 fires | Passes; HDR-016 reports the migration instead |
| `COOP: same-origin-allow-popups` | HDR-013 fires | Passes — required by OAuth and payment popups |
| `X-XSS-Protection: 0` | HDR-016 fires | Passes — `0` is the *recommended* setting |
| `CORP: cross-origin` | HDR-015 fires | Passes — correct for a CDN or public asset |
| CORS `*` without credentials | HDR-008 fires at High | Reported at **Low** with CVSS 3.7 — common and usually correct |
| No COEP on an ordinary site | HDR-014 fires | Passes — see below |
| `'unsafe-inline'` in `style-src` | HDR-007 fires | Passes — CSS exfiltration, not script execution; nearly every site needs it |
| `default-src *` with `script-src 'self'` | HDR-007 fires | Passes — `script-src` overrides, so `default-src` is irrelevant to scripts |
| `nosniff, nosniff` from duplicated middleware | HDR-004 fires | Passes — the browser reads the first token |

Each row has a test asserting the rule does **not** fire.

### HDR-014 deserves its own paragraph

`COEP: require-corp` refuses **every** cross-origin resource that has not opted in
— fonts, embedded video, analytics, ad tags. On a typical WordPress site,
recommending it unconditionally would visibly break the site.

So HDR-014 fires only when `COOP: same-origin` is **already set**, meaning the
operator has chosen cross-origin isolation and it is silently inactive without
COEP. That is a specific, actionable finding. A site with no isolation at all is
not told to adopt it, because adopting it is an architectural decision rather than
a security fix.

A scanner whose advice breaks sites will not be followed twice. That constraint
shaped this rule more than any specification did.

---

## 5. Evidence

`SCANNER_CATALOG.md` §11 wants evidence "sufficient for users to verify the
finding". `base.HeaderRule.header_evidence` builds it once for the whole pack, so
every finding carries the same shape:

| Field | Value | Why |
|-------|-------|-----|
| `subject` | header name **as the server cased it** | A finding quoting `strict-transport-security` when the server sent `Strict-Transport-Security` is quoting something the server did not send |
| `observed` | the value, or `None` | `None` means genuinely absent — §15's "Not Found" case. Never a placeholder string, or a report cannot distinguish absence from a literal value |
| `expected` | what would have been acceptable | `X-Frame-Options: ALLOWALL` means nothing without knowing what it should have been |
| `location` | the **final** URL | Headers came from the response actually served. Naming the registered URL sends a customer to the wrong server after a redirect |
| `raw` | the reconstructed header line | What a customer compares against `curl -I` output |
| `method` | `response_header` | How it was observed |

No rule carries remediation text. `RULE_ENGINE.md` §14: "No descriptions are
stored here. Descriptions come from the Knowledge Base." Each rule cites exactly
one article, per §12's `HDR-001 → KB-HDR-001` mapping, and all sixteen articles
are seeded and published.

---

## 6. Layout

```
headers/
├── README.md      this file
├── __init__.py    imports every rule, which is what registers them
├── base.py        HeaderRule — category, preconditions, evidence shape
├── constants.py   every literal the rules compare against, with its reasoning
├── parsers.py     HSTS / CSP / Permissions-Policy parsing — pure and total
└── hdr_0NN_*.py   one module per rule
```

### Deviations from `SCANNER_CATALOG.md` §9

§9 specifies one **directory** per rule containing `manifest.yaml`,
`detector.py`, `tests.py` and `README.md`. This pack uses one **module** per rule,
a pack-level README, and consolidated tests. Recorded in `ROADMAP.md`; the
reasoning:

- **`manifest.yaml` → class attributes.** A manifest is a second place for a
  rule's severity to live, and two places for one fact can disagree. A rule whose
  manifest said Medium while its detector emitted High would pass every test that
  runs the rule, because the manifest is not on that path. `BaseRule.to_manifest()`
  emits the exact §7 document, so the manifest is generated rather than
  maintained.
- **`tests.py` inside the application package** would not be collected by the
  configured pytest paths, and would ship test code in the deployed image.
- **A directory per rule** with a single 60-line detector is ceremony that makes
  the pack harder to read than a flat list of sixteen named modules.

### Shared parsers do not couple rules

`RULE_ENGINE.md` §2: "Rules must never depend on other rules." HDR-002 and HDR-007
both call `parse_csp`, and neither can observe or affect the other — a shared pure
function is not a dependency. What §2 forbids is one rule needing another's
*verdict*, which nothing here provides.

---

## 7. Thresholds

Every threshold in `constants.py` is a judgement with its reasoning recorded beside
it. The two that most affect findings:

- **`HSTS_RECOMMENDED_MAX_AGE = 31536000`** (one year). `hstspreload.org` refuses
  submissions below this, so it is the industry floor rather than an InspectWP
  opinion.
- **`HSTS_MINIMUM_MAX_AGE = 86400`** (one day). Below this, the browser's memory of
  HSTS expires between an ordinary visitor's visits, so the header is present and
  doing nothing. Used as a *floor* rather than a target because a site midway
  through the gradual rollout KB-HDR-001 recommends is deliberately at 300 or
  3600, and flagging that at High would punish correct process.

`PERMISSIONS_SENSITIVE_FEATURES` is deliberately three items — camera, microphone,
geolocation. A longer list produces a longer finding without making the site
safer, and HDR-012 is Low precisely because the header is defence in depth.

---

## 8. Tests

`backend/tests/test_rules_headers.py`, covering `SCANNER_CATALOG.md` §13's four
required kinds for all sixteen rules, plus:

- **`test_well_configured_site_produces_no_finding`** — all sixteen rules against
  one correctly configured response. Any rule that fires here is a false positive
  reaching every well-configured customer.
- **`test_absence_rules_fire_on_a_bare_response`** — the mirror. A rule that
  cannot fire is a check that silently does nothing.
- **`test_value_rules_stay_silent_on_a_bare_response`** — enforces the
  missing/weak split, so one missing header never produces two findings.
- **`test_no_rule_errors_on_malformed_headers`** — header values are
  attacker-controlled. A rule that raised would become an ERROR result, silently
  disabling the check for that site while the scan reported success.
- **`test_catalog_parity`** — binds every rule to its `security_checks` row on
  severity, name, category, OWASP, CWE, CVSS, confidence and version. This is what
  makes two copies of that metadata safe to keep.
- **`test_every_rule_has_a_published_article`** — §12's one-article mapping.
- **`test_no_rule_can_issue_a_request`** / **`test_no_rule_touches_the_database`** —
  ADR-006 and ADR-010, asserted against the code with prose stripped.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 3 August 2026 | Initial pack — HDR-001 to HDR-016 |
