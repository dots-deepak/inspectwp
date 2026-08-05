# Security Score Engine

**Package:** `app/scanners/scoring/`
**Implemented:** Step 21 (the brief's Step 22)
**Algorithm version:** `1.0.0`
**Tables:** `scan_sessions`, `websites` — no schema change

Converts persisted findings into an overall score, category scores, a letter grade, a
risk level, a trend and a ranked recommendation list. **Deterministic, and no AI** —
both asserted against the source rather than reviewed.

---

## 1. The pipeline

```
FindingInstance rows
    │
    ▼  engine.py        status filtering, deduplication, two lookups
    │
    ▼  categories.py    grouped by category; which categories were ASSESSED
    │
    ▼  weights.py       severity penalties and category weights, versioned
    │
    ▼  calculator.py    category scores, then the weighted overall score
    │
    ▼  grading.py       letter grade and risk level
    │
    ▼  calculator.py    the priority ranking behind the recommendations
    │
    ▼  engine.py        columns + the stored breakdown
```

`history.py` and `trend.py` are the time dimension. `serializer.py` turns a stored
score into an API payload. `exceptions.py` holds the two configuration failures.

---

## 2. The scoring formula

Per category, over the findings that count:

```
penalty        = Σ severity_penalty[finding.severity]
category_score = max(0, 100 - penalty)
```

Overall, over the categories the scan **assessed**:

```
overall = round_half_up( Σ (category_score × weight) / Σ weight )
```

| Severity | Penalty |
|---|---:|
| Critical | 100 |
| High | 40 |
| Medium | 15 |
| Low | 5 |
| Info | **0** |

`01_PRD.md` §11 requires exactly two properties and both fall out: *"categories
contribute weighted scores"*, and *"critical issues reduce the score more than medium
or low issues"*.

**Subtraction, not a curve.** It is a formula a customer can check by hand from the
numbers the API returns — which the live run does, reproducing 53 from the returned
category rows. The consequence is deliberate saturation: three Highs, or seven
Mediums, take a category to zero, so `finding_count` travels beside every category
score. A future `1.1.0` may introduce diminishing returns; it will be a new version,
not an edit.

**Info weighs zero.** A rule that reports a fact must not cost a customer a point, or
honest reporting becomes a liability and the next rule author reaches for Low instead.

---

## 3. The decision that matters most

### An unassessed category is excluded, not scored 100

Four of the nine categories have no rules yet — SSL/TLS, Cookies, WordPress and
Security Best Practices — and SSL/TLS alone carries a documented weight of **0.25**.

If a category with no rules scored 100 for having no findings, a site InspectWP has
never checked for a single TLS weakness would receive a quarter of its score for
transport security, and the four unbuilt packs together would hand every site **65% of
a perfect score for nothing**.

`00_PROJECT_VISION.md` §4 forbids exaggeration and `HALLUCINATION_PREVENTION.md` §4.5
forbids asserting that a site is secure. Scoring an unchecked category full marks *is*
that assertion, written as arithmetic.

So a category counts only when at least one of its rules **passed or failed**, and the
weights are renormalised over those that did. A skipped rule evaluated nothing — the
same reasoning the DNS pack uses when it refuses to read `SERVFAIL` as absence, and the
Findings Engine uses when it refuses to resolve findings for skipped rules.

Live, on `example.com`:

| Category | Score | Weight | Effective | Findings |
|---|---:|---:|---:|---:|
| `http_security_headers` | 0 | 0.25 | 38.5% | 8 |
| `server_configuration` | 65 | 0.15 | 23.1% | 4 |
| `dns` | 95 | 0.10 | 15.4% | 1 |
| `information_disclosure` | 100 | 0.10 | 15.4% | 2 |
| `files_and_directories` | 100 | 0.05 | 7.7% | 0 |
| | | | **53 (D)** | |

The four unbuilt categories appear with `assessed: false` and `effective_weight: 0` —
reported, not silently omitted. A category that vanished would read as a category with
nothing wrong in it.

---

## 4. Category weights

The six documented in `scans.md` §12.5 are **verbatim**; three had no documented weight
at all, and 25 of the 56 shipped rules live in two of them. Confirmed with the user.

| Category | Weight | |
|---|---:|---|
| `http_security_headers` | 0.25 | documented |
| `ssl_tls` | 0.25 | documented |
| `wordpress` | 0.20 | documented |
| `cookies` | 0.15 | documented |
| `server_configuration` | **0.15** | new — exposes the application directly; §6.3 classes this shape of issue `trivial` |
| `information_disclosure` | 0.10 | documented |
| `dns` | **0.10** | new — mail authentication and registry hygiene; §6.3 classes `DNS-001` `theoretical` |
| `files_and_directories` | 0.05 | documented |
| `security_best_practices` | **0.05** | new — the absence of an improvement, not the presence of a defect |

**The raw total is 1.30, not 1.00, and that is fine.** Renormalisation over assessed
categories means only the *ratios* matter — which is exactly what let the six
documented figures stay untouched. Forcing the sum to 1.00 would have meant rescaling
numbers that `scans.md`, `CONTEXT_ENGINE.md` and `AI_SUMMARIES.md` all quote.

---

## 5. Grade and risk level

Eight bands, from the brief. `EXECUTIVE_REPORT.md` §7 prints a five-band scale and
disagrees below C — a score of 62 grades C here and D there.

The brief's scale is used for a reason in the schema rather than in either document:
`scan_sessions.grade` is **`String(2)`**, and a five-band scale of single letters needs
`String(1)`. The column was sized for plus grades before either scale was written down.
`EXECUTIVE_REPORT.md` §7's printed scale needs amending; recorded in `ROADMAP.md`.

| Grade | Range | | Grade | Range |
|---|---|---|---|---|
| A+ | 95–100 | | C+ | 70–79 |
| A | 90–94 | | C | 60–69 |
| B+ | 85–89 | | D | 40–59 |
| B | 80–84 | | F | 0–39 |

The scale is returned **with** the grade, so no client hardcodes it —
`EXECUTIVE_REPORT.md` §7.1: *"A grade without its scale is uninterpretable to a
first-time reader."*

`risk_level` comes from the score, using `scan_sessions.md` §8's own pairings (95
Excellent, 82 Good, 61 Needs Improvement, 34 High Risk). `RiskLevel.PASSED` is
unreachable without a **clean** scan: a site scoring 100 with four informational
findings is `EXCELLENT`; a site with no findings is `PASSED`.

`scans.md` §12.3's example shows `"risk_level": "medium"`, which is not a `RiskLevel`
member. The enum is followed — it is the database contract and it matches §8's
vocabulary. Recorded in `ROADMAP.md`.

---

## 6. Recommendations are deterministic, and specified elsewhere

`docs/06_AI/RISK_PRIORITIZATION.md` is the authority, and §2 puts the score algorithm
explicitly *out* of its own scope. Its formula is implemented exactly:

```
priority = severity_weight × confidence × exploitability × recurrence + effort_bonus
```

`test_matches_the_documented_worked_example` reproduces **all six rows and the
resulting order** of §5.7 — the strongest test in the suite, because the expected
values were written before the code and by someone else:

```
1. env file exposed  130.0     4. Missing HSTS       68.0
2. TRACE enabled      74.0     5. Cookie SameSite    41.0
3. Missing CSP        72.0     6. Server banner      14.8
```

### Two severity tables exist, deliberately

| Table | Purpose | Critical | High | Medium | Low |
|---|---|---:|---:|---:|---:|
| `SEVERITY_PENALTY` | how much a finding **subtracts** | 100 | 40 | 15 | 5 |
| `PRIORITY_SEVERITY` | how a finding **ranks** (§5.2) | 100 | 60 | 30 | 10 |

Not a contradiction to reconcile — two documented scales for two documented purposes.
One table cannot do both: a priority list must order a High above three Mediums
(60 > 30), while a score must let three Mediums cost more than one High (45 > 40).

### Exploitability

§6.1 says it is *"stored on the Security Check"*, but `security_checks.md` §4 does not
list it and no column exists. It lives as a `BaseRule` class attribute — where every
other piece of rule metadata lives — read from the registry at ranking time. §6.3's ten
classifications are set; `conditional` is the default, factor 1.00, so an unclassified
rule contributes no adjustment rather than a guessed one.

### Grouping precedes truncation

§7.2: *"A scan producing three findings from `HDR-002` across three paths yields one
recommendation, not three. Without grouping, a single recurring rule could fill all
five recommendation slots and hide four other issues."*

The ranking is **frozen with the scan** so a regenerated report matches (§5.8), and the
API **filters** it by current status rather than re-ranking — which honours §7.4's
exclusion of disputed findings without reintroducing instability.

---

## 7. Score versioning

The brief's bonus, and `scan_sessions.md` §8 requires it independently.

**The whole configuration is versioned as one object.** A version has to cover every
input together: if severity weights were versioned but category weights were not, a
scan stamped `1.0.0` could not be re-explained after someone adjusted a category — the
number would be reproducible from the wrong inputs, which is worse than not
reproducible, because it looks right.

`SCORING_VERSIONS` is **append-only**. `config_for()` refuses an unregistered version
rather than falling back to the current one: silently upgrading would rewrite a
historical score, which `finding_instances.md` §11 forbids.

**Configurable, but by a new version rather than by an environment variable.** An
env-tunable weight would mean two deployments produce different scores for the same
findings, and a score stamped `1.0.0` would no longer identify what produced it —
defeating the versioning in the same breath as satisfying the configurability.

The score, grade, risk level and version go to **columns**; the category breakdown and
the ranked recommendations go to `rule_execution_summary.score`. The API never
recomputes: recomputing a breakdown under a newer algorithm would produce category rows
that do not combine to the stored overall score beside them.

---

## 8. Trend

`websites.md` §11.3's documented field names are unchanged and the brief's four
additions sit beside them.

| Documented | Added by the brief |
|---|---|
| `previous_score`, `score_change`, `direction`, `scans_last_30_days` | `current_score`, `best_score`, `worst_score`, `weekly_change`, `monthly_change`, `history` |

**The ±2 stable band is documented**, not invented — `RISK_PRIORITIZATION.md` §8.3:
*"Scores move slightly between scans for benign reasons... Reporting a one-point
movement as 'improving' would overstate."* A one-point improvement reports as `stable`
with `score_change: 1`: the direction is the claim, the delta is the observation.

**`now` is a parameter, never `datetime.now()`.** A function that reads the clock is not
deterministic, and a report regenerated next month would differ from the one the
customer read.

**The history is the scan sessions**, filtered to completed **full** scans with a
non-null score. A verification scan runs one rule, so plotting it would show a website
that verified a single header fix as having collapsed and then recovered. A null score
means "not measured" and would be coerced to a catastrophic decline.

---

## 9. The bug the live run found that 1471 tests did not

An edit to the transaction block in `app/workers/tasks/scan.py` **removed the
`_record` call from the success path.** The full suite passed: every test called the
Findings Engine or the Score Engine directly, and none drove `_execute` — the task that
wires them to the scan record.

The symptom only appeared live: a scan left at `running` forever, which blocks the
website's per-domain concurrency gate, with a score that had been correctly computed
(`scoring.calculated score=53 grade=D`) and thrown away.

`TestTheWorkerTaskItself` now drives `_execute` with a stubbed orchestrator and asserts
the scan reaches a terminal state with its score, grade, risk level, version and stored
breakdown. The class exists because the integration seam between three working
components was the one thing nothing tested.

---

## 10. Live results

Two real sites, through the real Celery task body, scored twice each:

| | `example.com` | `www.gov.uk` |
|---|---|---|
| Score | **53 (D)** | **89 (B+)** |
| Risk level | `needs_improvement` | `good` |
| Categories assessed | 5 of 9 | 5 of 9 |
| Findings scored | 15 | 9 |
| Two scans agree | ✓ | ✓ |

Verified additionally, on both: the category rows **combine by hand** to the stored
overall score; effective weights sum to 1.0 over assessed categories; the grade matches
the score; the denormalised `websites.latest_security_score` and `latest_grade` are
maintained; and all three endpoints return the stored snapshot.

The second scan also exercised recurrence for real — `HDR-001` rose from 65 to 71
because the finding persisted, exactly as §5.5's 1.10 factor requires.

---

## 11. Performance

| Work | Cost |
|---|---|
| Categories | one `security_checks` query, `IN`-filtered on the rules that appear |
| Fix effort | one `knowledge_base` query, keyed on the findings' **pinned** article ids |
| Recurrence | one bounded prior-findings query, reusing the Findings Engine's window |
| Everything else | arithmetic over tens of rows |

Reading a score is one indexed row plus, at most, two small lookups for recommendation
titles and statuses. A website score adds one bounded history query. A project score is
**one** query over the denormalised `websites` columns — `projects.md` §9.4: *"No
aggregate scans full scan history."*

`ScanService._refresh_website_overview` is what keeps those columns current. Without it
the project score reports an empty portfolio for websites that have been scanned, and
`FILTERING_AND_SORTING.md` §5.2's `latest_security_score` filter returns nothing.

---

## 12. Layout

```
scoring/
├── README.md          this file
├── __init__.py        the pipeline, and the three decisions
├── exceptions.py      the two configuration failures
├── weights.py         every number, versioned as one object
├── categories.py      grouping, and which categories were ASSESSED
├── calculator.py      the arithmetic — pure functions, no I/O
├── grading.py         eight bands, and the risk level
├── history.py         the score series
├── trend.py           direction, deltas and windows
├── engine.py          orchestration and the two lookups
└── serializer.py      the stored snapshot becomes a payload
```

Outside the package: `app/services/score.py`, `app/schemas/score.py`,
`app/api/v1/scores.py`, `ScanSessionRepository.score_history`,
`ScanService._refresh_website_overview`, and the wiring in
`app/workers/tasks/scan.py`.

**No migration.** `scan_sessions.security_score`, `grade`, `risk_level` and
`score_algorithm_version` were declared in Step 3 and are filled for the first time.

---

## 13. Tests

`backend/tests/test_scoring.py` — 122 tests across the brief's seven areas, plus:

- **Determinism** — no AI, no clock and no randomness, all asserted against the
  source; the same findings scored twenty times; half-up rounding
- **Empty findings** — an assessed category with none scores 100; a scan that assessed
  nothing scores `None`; a clean scan is `PASSED`, not `EXCELLENT`
- **Critical findings** — one Critical zeroes a category; every penalty in the brief's
  table; Info never costs a point
- **Category scores** — every `RuleCategory` has a weight; the six documented ones are
  verbatim; **`test_an_unassessed_category_does_not_inflate_the_score`**; effective
  weights sum to 1
- **Duplicates** — one fingerprint counted once; a finding whose fingerprint cannot be
  computed is kept rather than dropped
- **Status filtering** — resolved and disputed excluded, every open status counted, both
  configurable
- **Weight changes** — a different table changes the score; negative, missing and
  all-zero weights refused
- **Versioning** — the current version registered, an unknown one refused, the version
  fits `String(20)`, a config is frozen
- **Priority** — §5.7's worked example, the confidence and effort properties §5.3 and
  §5.6 state, the recurrence and effort tables, deterministic ties
- **Trend** — the documented example, the ±2 band, best/worst, windows with no basis
  returning `None`, a version change flagged
- **The worker task** — see §9

Verified additionally **outside pytest** against two real sites — see §10.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 5 August 2026 | Initial Security Score Engine — the first scores the product has produced |
