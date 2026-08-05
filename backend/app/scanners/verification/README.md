# Verification Scan Engine

**Package:** `app/scanners/verification/`
**Implemented:** Step 22 (the brief's Step 24)
**Documented spec:** `docs/04_API/scans.md` §11
**Tables:** none written — a comparison is computed, never stored

Compares two scan sessions and answers the question behind the remediation loop: *did my
fix work?*

---

## 1. The pipeline

```
baseline scan          current scan
      │                      │
      └──────────┬───────────┘
                 │
  matcher.py     pair them by FINGERPRINT
                 │
  history.py     what this website has seen before
                 │
  diff.py        resolved / introduced / persisting / reappeared
                 │  + severity, evidence and article changes
                 │
  statistics.py  score delta, severity delta, category deltas
                 │
  comparator.py  one ComparisonResult
                 │
  serializer.py  the documented payload
```

`timeline.py` is the history the comparison sits inside; `engine.py` loads the scans and
enforces §11.5's constraints.

---

## 2. Matching — a documented divergence

`scans.md` §11.4 says: *"Comparison is by `rule_id`, not by `finding_id`. Finding
Instances are per-scan and immutable, so the same issue produces a different `finding_id`
on every scan; the rule is what identifies the issue across time."*

That sentence's argument is against `finding_id`, and it is correct. It was written before
the fingerprint existed.

**Matching is by fingerprint** — `(website, rule_id, detail_code, location, evidence
identity)`, which Step 20 built for exactly this. It is strictly finer than `rule_id`, and
the two agree for every rule shipped today because each produces at most one finding per
scan. They diverge the moment a rule reports per object:

```
baseline   HDR-002 missing on /a   and   HDR-002 missing on /b
current    HDR-002 missing on /b

by rule_id      →  "persisting". The fix on /a is INVISIBLE.
by fingerprint  →  /a resolved, /b persisting. Which is what happened.
```

A verification scan exists to show a customer their fix worked. A matching key that can
hide a fix defeats the feature. `test_a_fix_on_one_path_is_visible_when_the_rule_still_fails_elsewhere`
pins it.

**The reported shape is unchanged.** §11.3's entries are rule-keyed and carry no location,
so entries are grouped by rule for the payload and `location`, `locations` and `instances`
are added beside the documented fields. A client written against §11.3 reads exactly what
it expects.

**Observed values are not compared for identity.** If they were, a `Server` header moving
from `nginx/1.24.0` to `1.24.1` would report the finding as resolved and a new one
introduced on a site where nothing happened. Evidence *change* is detected separately and
reported as a change to a persisting finding.

---

## 3. An absent rule is not a fix

§11.5: *"a rule may be absent because it was removed rather than because the issue was
fixed... Silently reporting a removed rule as a fix would tell the user they solved a
problem they never touched."*

**This is the normal case, not an edge one.** A verification scan runs ONE rule
(`RULE_ENGINE.md` §18), so every other baseline finding is absent from it. Without the
guard, verifying one header fix reports every other finding on the site as fixed.

Which rules ran is read from the scan's **own** execution record —
`rule_execution_summary.modules[].results`, written by the scan that produced it. So a
comparison uses what *that* scan did, not what the current release would do. Outcomes
`passed` and `failed` mean the rule evaluated the target; `skipped` and `error` mean it did
not.

A scan with no such record yields `None`, treated as "everything ran" — the only safe
default, because reading silence as "nothing ran" would report every finding as
unavailable and hide every genuine fix.

Live, against `example.com`: a verification scan for `HDR-001` resolved **one** finding and
reported **14** in `rules_no_longer_available`.

---

## 4. §11.4's four categories

| Category | Definition |
|---|---|
| `resolved` | Open in the baseline, absent now |
| `introduced` | Absent in the baseline, present now, **never seen before** on this website |
| `persisting` | Present in both |
| `reappeared` | Present now, absent in the baseline, but seen before on this website |

`introduced` and `reappeared` are **indistinguishable from the pair alone** — both are
"present now, absent then". Only the website's earlier scans tell them apart, which is why
`history.py` exists and why `classify` takes `previously_seen` rather than deriving it.
§11.4: a regression *"means a fix was undone, which usually indicates a deployment or
configuration process problem rather than an unknown weakness."*

Two more groups the constraints require:

- **`rules_no_longer_available`** — see §3.
- **`excluded`** — a baseline finding the customer disputed, or one already resolved.
  Reporting a false positive as fixed would claim credit for a remediation that never
  happened; reporting an already-resolved finding again would credit the same fix twice.

Three kinds of **change** are detected on a persisting finding, and none of them makes it
resolved — a customer whose finding got *more severe* must not see it leave "remaining
issues":

| Kind | Meaning |
|---|---|
| `severity` | The snapshot differs. Usually our assessment changed, not the finding |
| `evidence` | The observed values differ while the identity holds |
| `knowledge_base` | The pinned article version differs, so the guidance has changed |

---

## 5. The bug the live run found

Two scans of an **unchanged** site reported `changed_count: 1`.

The cause was `INF-010`, which reports Cloudflare's `CF-Ray` — a **per-request trace
identifier**. Its value changes on every request by design, so every comparison of any
CDN-fronted site would have reported an evidence change **forever**. A signal that fires on
every scan is a signal nobody reads.

The fix is per-rule and explicit, the same shape as `Exploitability`:
`BaseRule.volatile_evidence`, default `False`, set `True` on `INF-010`. The judgement sits
with the author who knows what the value is.

The finding is still **paired** correctly — the fingerprint excludes observed values — and
the header is still **reported**. What is suppressed is a *change notice* about a value
that was never stable. `test_only_one_rule_declares_volatile_evidence` guards the flag from
becoming a way to silence inconvenient changes.

No unit test would have found this. It needed two real scans of a real site behind a real
CDN.

---

## 6. The score and category deltas

Both read the **stored** snapshots. Recomputing either under today's algorithm would
compare a historical scan against a number it never reported —
`finding_instances.md` §11 forbids it.

`score.direction` uses §11.3's vocabulary — `improved` / `declined` / `unchanged` /
`unknown`, past tense, describing one transition. The trend's `improving` / `declining`
(continuing state) is a different field in a different document, and both are followed
where each is documented.

**The ±2 stable band is not applied here.** `RISK_PRIORITIZATION.md` §8.3's band belongs to
a *trend*, which smooths benign movement. A comparison answers "what changed between these
two", and a three-point change reported as `unchanged` would contradict the `change: 3`
printed beside it. §11.3's own example calls −3 `declined`, with no band.

A comparison across **score algorithm versions** sets `algorithm_changed`. The delta is
real — it is what the customer was told — but part of it may be the algorithm rather than
the site, the same warning §11.5 gives for `rule_set_changed`.

A category present in one scan and absent from the other reports `null` on the missing
side. A zero would read as "scored catastrophically"; omission would hide that the SSL pack
shipped between the two scans, which is the most interesting thing such a comparison can
say.

---

## 7. Timeline — unlimited history, bounded response

Every scan is retained permanently: `relationships.md` §15 forbids cascading deletes and
`ADR-010` makes a completed scan immutable. So the history is unlimited in the sense that
matters — nothing is discarded.

What one response returns is capped at `TIMELINE_LIMIT` (50), and `total_scans` reports the
true figure so a client can tell "this is everything" from "this is the recent window".
`PAGINATION.md` §9.2 makes the same argument for `total_count`: a truncated list that does
not say it is truncated reads as complete.

Full scans only, for the same reason the score history filters them: a verification scan's
score describes one rule, and plotting it would show a site that verified a single header
fix as having collapsed and then recovered.

Each entry carries its own delta from the entry before it, so a client cannot compute a
different number than the comparison endpoint does.

---

## 8. The API

| Route | |
|---|---|
| `GET /scans/{id}/comparison?against={other}` | **Documented** (§11.2), published |
| `GET /scans/{id}/verification` | The brief's path, hidden alias |
| `GET /scans/{old}/compare/{new}` | The brief's path, hidden alias |

All three call one service method, because §11.1's whole argument for computing comparison
server-side is that *"one implementation guarantees the dashboard and the report agree"* —
and three implementations of one comparison would be exactly the disagreement it warns
about. Same resolution as Step 8's `/verification/token` and Step 9's `/retry`.

**`/compare/{new}` reads old-then-new**, so its path prefix is the *baseline* and its suffix
the *current* scan — the opposite of §11.2, where the path scan is current. They are
swapped in the handler, because reversing them would report every fix as a regression.

`GET` only. A comparison is a pure function of two immutable scans, so there is nothing to
create, update or delete — and that is also why §11.3's `private, max-age=300` is safe: a
cached comparison can never be stale-but-wrong.

§11.5's constraints:

| Constraint | Response |
|---|---|
| Either scan not completed | `409 scan_not_completed`, naming which one |
| Different websites | `422 source_scan_invalid` |
| A scan compared with itself | `422 validation_failed` |
| Different rule set versions | Permitted, `rule_set_changed: true` |
| Current scan is a verification scan | Permitted, narrowed to the rules that ran |

---

## 9. Live results

Against `example.com`, through the real Celery task body, then the real API — the whole
remediation loop:

| Step | Result |
|---|---|
| Two identical scans | 0 resolved, 0 introduced, **15 persisting**, score unchanged, `verified: false` |
| One finding removed | **1 resolved**, `net_change: -1`, `verified: true`, real article title |
| Verification scan of one rule | **1 resolved, 14 unavailable**, `partial_scan: true` |
| The finding returns | **1 reappeared, 0 introduced**, `verified: false` |
| Scan compared with itself | 422 |
| Unknown scan | 404 |

The `compare` alias returned the identical summary to the documented route, and did not
invert the direction.

---

## 10. Performance

Per comparison, everything index-backed:

| Work | Cost |
|---|---|
| Scans | two lookups by primary key with an ownership join |
| Findings | two queries by `scan_session_id` (`idx_finding_instances_scan_session_id`) |
| Reappearance history | one bounded query, scoped to the rules the current scan found |
| Timeline | one bounded query (`idx_scan_sessions_website_id`) |
| Titles | one `IN` lookup for every rule mentioned |

Matching is O(baseline + current) — two dictionaries and one pass. Fingerprints are
recomputed rather than read from a column (see `deduplicator.py` for why that is stronger),
costing one SHA-256 per finding over a handful of short strings.

`list_for_scan_all` is deliberately **not paginated**, and it is the only collection query
here that is not: a page would silently classify the findings beyond it as absent, which
reports them as **fixed**. That is the one error direction this product must never make.

---

## 11. Layout

```
verification/
├── README.md        this file
├── __init__.py      the pipeline, and the three decisions
├── matcher.py       the matching key and the pairing
├── history.py       what this website has seen before
├── diff.py          §11.4's categories, and change detection
├── statistics.py    score, severity and category deltas
├── timeline.py      the scan history a comparison sits inside
├── comparator.py    one ComparisonResult
├── engine.py        loading and §11.5's constraints
└── serializer.py    the documented payload
```

Outside the package: `app/services/scan_comparison.py`, `app/schemas/comparison.py`,
`app/api/v1/comparison.py`, `ScanSessionRepository.previous_completed`,
`FindingRepository.list_for_scan_all`, `ScanNotCompletedError`, and
`BaseRule.volatile_evidence`.

**No migration, and nothing stored.** A comparison is derived from two immutable scans.

The package is `verification/` and the service is `scan_comparison.py` deliberately: Step
8's `services/verification.py` is website *ownership* verification, a different thing that
shares a word. Keeping the names apart is what stops the next contributor importing the
wrong one.

---

## 12. Tests

`backend/tests/test_scan_comparison.py` — 78 tests:

- **Matching** — pairing, a changed observed value still pairing, location and detail-code
  discrimination, and `test_the_pairing_is_exhaustive_and_disjoint` (a finding that fell
  out of every group would silently vanish, and the likeliest one to vanish is the one just
  fixed)
- **Resolved** — the brief's VERIFY FIX example, the per-path fix, disputed and
  already-resolved findings excluded, and
  **`test_a_verification_scan_does_not_report_every_other_finding_as_fixed`**
- **Introduced and reappeared** — told apart by history, `net_change` sign convention
- **Change detection** — severity, evidence and article changes, a fixed ordering, and the
  volatile-evidence suppression §5 describes
- **Score** — §11.3's documented example, a zero baseline yielding no percentage, an
  algorithm change flagged, no ±2 smoothing
- **Categories** — improvements, a category absent from one side reporting `null`,
  worst-change-first ordering
- **Timeline** — deltas, defensive sorting, unlimited-in-data and bounded-in-response
- **Constraints** — every §11.5 row
- **API** — the documented shape field by field, both aliases agreeing, the `compare` alias
  not inverting direction, ownership isolation, and no write method

Verified additionally **outside pytest** — see §9.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 5 August 2026 | Initial Verification Scan Engine |
