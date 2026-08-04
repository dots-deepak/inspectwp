# Findings Engine

**Package:** `app/scanners/findings/`
**Implemented:** Step 20
**Table:** `finding_instances` — no schema change
**API:** `docs/04_API/findings.md`

Converts `RuleResult` objects into persistent `FindingInstance` rows. Before this step
no finding row had ever been written: 56 production rules executed on every scan and
their results were persisted only as counters and `rule_execution_summary` JSONB.

---

## 1. The pipeline

The order the Step 21 brief specifies, with the file that owns each stage:

```
RuleResult
    │
    ▼  builder.py        one candidate per FAILED result
    │
    ▼  deduplicator.py   one row per fingerprint
    │
    ▼  evidence.py       the typed JSONB payload, redacted and bounded
    │
    ▼  mapper.py         security_check_id + the PINNED article version
    │
    ▼  builder.py        severity, risk level and CVSS normalised
    │
    ▼  engine.py         one INSERT for the whole scan
    │
    ▼  lifecycle.py      earlier findings resolved or reappearance recorded
```

`serializer.py` is the read half: a stored row plus its derived history becomes
`findings.md` §3.1's payload. `exceptions.py` classifies the three ways a candidate can
be refused.

---

## 2. The three decisions everything else follows from

### A re-scan creates a new row; it does not update an old one

`relationships.md` §8 makes findings 1:N from the scan session, and
`finding_instances.md` §1 calls a finding *"an immutable record of what the scanner
observed at a particular point in time"*. So the brief's *"update existing finding
instead of creating duplicates"* cannot mean writing to a previous scan's row.

It means two different things at two different scopes:

| Scope | Behaviour |
|---|---|
| **Within** one scan | two results sharing a fingerprint produce **one** row |
| **Across** scans | a **new** row, and the earlier row's **lifecycle** moves |

`finding_instances.md` §9 authorises exactly the second: *"Verification creates a new
scan session and updates the lifecycle of related findings where appropriate."*

### History is derived, never stored

`findings.md` §3.1 defines `occurrence_count` as *"consecutive scans in which this rule
has fired"* and `first_detected_at` as *"first detection of this rule on this website"* —
properties of a **series** of immutable rows, not of any one row.

A stored counter would be a second copy of a fact the rows already carry, and the two
would eventually disagree: a re-scan that failed halfway, a retried Celery task, a
backfill. When a counter and its rows disagree, which one is the history? Deriving
removes the question. `idx_finding_instances_website_rule` is the composite
`finding_instances.md` §15 documents for exactly this query.

### Only the scanner may resolve a finding

`findings.md` §8.5 calls this *"the most consequential rule in this document"*: a product
that lets users self-declare fixes reports claims rather than observations.

`lifecycle.py` holds **two** transition tables. `USER_TRANSITIONS` has no edge to
`RESOLVED` from any state, so there is no argument a caller can pass to reach it —
the guarantee is in the data rather than in a conditional a refactor can lose.
`test_no_user_transition_reaches_resolved` walks every row of the table.

---

## 3. The fingerprint

```
sha256( "iwp-fp-v1" | website_id | rule_id | detail_code | location |
        sorted (subject, location) of every evidence item )
```

**Observed values are deliberately excluded**, and this is the most consequential
decision in the package.

`INF-001` reports the `Server` header. On Monday it observes `nginx/1.24.0`; on Tuesday
the host patches to `nginx/1.24.1`. Nothing about the finding has changed — the same
header on the same site still discloses the same software. But a value-sensitive
fingerprint changes, so Monday's finding is marked **resolved** and Tuesday's is reported
as **new**. The customer sees a fix they did not make and a problem they did not
introduce, and `occurrence_count` resets to 1.

Every rule that reports an observed value has that failure mode, and most do. So the
fingerprint covers what a finding is **about**, not what it **says**: `subject` and
`location` name the thing observed; `observed` and `raw` are the proof, and proof may
change while the problem stays the same.

`detail_code` carries the discrimination that dropping the values loses:
`header_absent` and `max_age_too_short` are genuinely different findings about one
header.

### Why it is not a column

`finding_instances.md` §4 lists no fingerprint among the entity's attributes, and the
brief says not to redesign the schema. It does not need to be one — every input is
either a column (`website_id`, `rule_id`, `affected_url`) or already inside the evidence
JSONB (`detail_code`, and each item's `subject` and `location`). `fingerprint_of_row`
recomputes it from the row.

That is **stronger** than storing it. A stored value can disagree with the algorithm
that produced it, and the symptom of that disagreement is every finding on a website
resolving and reappearing at once. Recomputation cannot drift, because both sides of
every comparison are computed by the same code at the same moment.

A copy *is* recorded in the payload under `fingerprint`, for export and support. Nothing
reads it back.

### What the trade-off costs

An evidence `subject` is a string in a rule's source. Rewording one changes the
fingerprint, so the next scan resolves the old series and starts a new one. That is
correct for a rule whose scope changed and merely noisy for a cosmetic rename, and there
is no way to tell the two apart from outside the rule. Recorded in `ROADMAP.md`: an
evidence subject is part of a rule's contract.

---

## 4. The Step 21 brief's eight lifecycle names

None needed a new enum member. Adding one would have contradicted §8.2's state machine,
§5.4.2's definition of `is_open`, and §13, which places risk acceptance in Phase 3.

| Brief | Represented as |
|---|---|
| New | `detected` with `is_first_occurrence` — the fingerprint has no earlier occurrence |
| Open | any of `OPEN_STATUSES` — §5.4.2's `is_open=true` |
| Verified | `verification` while a scan re-checks; `verified_at` / `verified_by_id` for a human review |
| Resolved | `resolved`, set only by the scanner observing absence |
| Reopened | a new `detected` row whose series has an earlier resolved occurrence; emits `finding.reappeared` |
| Ignored | `false_positive` with reason `not_applicable` or `incorrect_detection` (§9.3) |
| Risk Accepted | `false_positive` with reason `accepted_risk` (§9.3) |
| Archived | `closed` — §8.2's terminal state |

`LIFECYCLE_ALIASES` records this in code, because the question *"where did Reopened
go"* will be asked by someone reading this package.

### A historical row is never flipped back to `detected`

§8.2 lists `resolved -> detected` as how reappearance is recorded. The reappearance is
implemented **without** that edit: scan 12's row records that the issue was absent at
scan 12, which was true. Flipping it would make an immutable record assert something the
scan did not observe.

The reappearance is the new scan's row — `detected`, as a live finding — plus §12's
`finding.reappeared` event, plus `FindingHistory.reappeared`, which reads the series and
can see both facts. The customer-visible outcome is identical; the history stays true.

---

## 5. Where a manual severity override lives

The brief asks for manual overrides. `findings.md` §3.1 marks a finding's severity **not
mutable**, and `finding_instances.md` §6 says future rule updates must not change a
historical severity — so a per-finding override is not merely unimplemented, it is
**forbidden**: it would rewrite a snapshot that reports already cite.

The documented override surface is the **catalog row**. `security_checks.md` §6 calls
`security_checks.severity` the default risk level, and §19 lists *"Severity Updated"* as
an audited administrator action. `normalise_severity` is what makes that edit work:

| Precedence | Source |
|---|---|
| 1 | **the rule**, when it reported a severity differing from its own declared default — a per-observation judgement an operator's blanket default cannot make |
| 2 | **the catalog row**, otherwise — the manual override |
| 3 | the rule's report, when the rule is not registered in this process |
| 4 | `Severity.INFO` |

**Severity and CVSS always come from the same source.** Taking one from the catalog and
the other from the rule is how a report ends up showing a Medium finding with a 7.5
score, leaving the reader to decide which to believe.

A null CVSS is never filled in from the other source: `HDR-014`, `DNS-009` and `DNS-012`
publish no score deliberately, because giving an operational note a measured number
makes it look like a rated vulnerability.

---

## 6. Resolution is scoped to the rules that observed the target

The correctness question the whole reconciliation turns on.

A verification scan runs **one** rule (`RULE_ENGINE.md` §18). If absence were read as
resolution without asking which rules ran, verifying `FIL-006` would resolve every other
finding on the website — reported to the customer as forty fixes they never made.

| Outcome | May resolve? | Why |
|---|:---:|---|
| `PASSED` | ✅ | observed the target and found nothing |
| `FAILED` | ✅ | observed the target; a *different* fingerprint of the same rule is genuinely gone |
| `SKIPPED` | ❌ | evaluated nothing |
| `ERROR` | ❌ | evaluated nothing |

The last two are excluded for the same reason the DNS pack refuses to read `SERVFAIL` as
absence. It is the same mistake, one layer up.

`FAILED` being an observer matters: if `HDR-001` failed last scan with `header_absent`
and fails this scan with `max_age_too_short`, the first is gone and must resolve while
the second is new. Excluding failed rules would leave the old fingerprint open forever.

A **false positive is never resolved by absence** — resolving it would overwrite the
customer's assessment with ours and destroy the signal §9.3 exists to collect. And an
incomplete scan reconciles nothing at all: `reconcile=False` for a failed, timed-out or
cancelled scan, because a partial observation must not resolve findings nobody checked.

---

## 7. Two bugs the live run found that the tests did not

Both were invisible to review and to fixture-based testing, and both are about
`findings.md` §5.6's default scope.

**An unfiltered `GET /findings` returned every finding from every scan.** §5.6's table
names the website- and project-scoped collections, and the first implementation scoped
only those — so a bare `/findings` presented resolved findings from three scans ago
beside current ones. §5.6's sentence is the rule, not its table: *"Returning all of them
by default would present long-fixed problems as current — the single most misleading
thing this API could do."*

**A verification scan became the "current state", emptying the site.** The scope took the
latest completed scan of *any type*. After a verification scan of `HDR-001`, a website
with fourteen findings reported **zero**: the newest completed scan had produced none,
because it had only ever looked for one thing. Fixed to the latest completed **full**
scan — a verification scan's result reaches the user through the **lifecycle** of the
findings it confirms, not as a new snapshot.

The common thread is that both tests that would have caught them used two full scans of
one website, which is the shape a fixture naturally takes. Neither exercised the
sequence a real customer produces: scan, fix, verify. `test_a_verification_scan_does_not_become_the_current_state`
and `test_an_unfiltered_query_also_defaults_to_the_latest_scan` now do.

---

## 8. Live results

Two real sites, real HTTP and DNS, through the real pipeline and then the real Celery
task body:

| | `example.com` | `www.gov.uk` |
|---|---|---|
| Findings written | 14 | 5 |
| Rules that observed the target | 45 | 46 |
| Unmappable rules | 0 | 0 |
| Fingerprints stable across two scans | 14 / 14 | 5 / 5 |
| Verification scan resolved | only its own rule | only its own rule |

Every finding carried both foreign keys, a pinned article version, a typed evidence
payload, a fingerprint, and at least one verifiable item; no evidence field exceeded the
512-character ceiling; and the scan session's five severity columns matched the rows
exactly.

The worker check additionally confirmed `rules_executed=45` of `rules_total=56` — a rule
count, not a module count — and that `findings_engine` reached
`rule_execution_summary`.

---

## 9. Performance

Per scan, everything index-backed:

| Work | Cost |
|---|---|
| Catalog + article lookup | one pair per **distinct rule that fired**, memoised by the mapper |
| Insert | **one** flush for every finding (`bulk_create`) |
| Resolution input | one query for the website's open findings |
| Reappearance input | one query for recent prior findings of the rules that fired |

Indexes used: `security_checks.rule_id` (unique), `idx_knowledge_base_published`
(partial, `status = 'published'`), `idx_finding_instances_status`, and
`idx_finding_instances_website_rule`.

On the read side, `_load_contexts` resolves the four joined values a payload needs —
`project_id`, `title`, `category`, standards mappings — in **three queries per page**
regardless of page size. Resolved naively that is four queries per finding: 200 for a
page of 50, the N+1 that §3.5's expansion mechanism exists to avoid.

History is derived on the **detail** payload only. Deriving it per list row would
reintroduce that N+1, so the list omits the history fields rather than guessing them —
`is_first_occurrence: true` returned because nobody checked would make a client render
"new finding" for a three-year-old issue.

---

## 10. Layout

```
findings/
├── README.md          this file
├── __init__.py        the pipeline, and the three decisions
├── exceptions.py      the three ways a candidate is refused
├── evidence.py        EvidenceType, redaction, verification steps
├── deduplicator.py    the fingerprint, and within-scan merging
├── mapper.py          rule_id -> catalog row + pinned article
├── builder.py         CandidateFinding, severity normalisation
├── lifecycle.py       two transition tables, and the audit events
├── engine.py          the only place a row is written
└── serializer.py      the read half, and derived history
```

Outside the package: `app/repositories/finding.py` (`FindingQuery`, the filter surface,
the reconciliation queries), `app/services/finding.py`, `app/schemas/finding.py`,
`app/api/v1/findings.py`, `app/exceptions/finding.py`, and the wiring in
`app/workers/tasks/scan.py`.

**No migration.** `finding_instances` is used exactly as `finding_instances.md` §4
defines it.

---

## 11. Tests

`backend/tests/test_findings.py` — 116 tests covering the brief's seven areas plus the
API contract:

- **Fingerprint** — stability, the changed-observation case, detail-code and location
  discrimination, evidence-order independence, recomputation from a persisted row
- **Evidence** — the nine `type` values, `http_header_absent` vs `_value`, redaction
  before truncation, the 512-character ceiling, instance-specific verification steps,
  and `test_every_method_in_use_has_a_type`, which reads the actual rule source so a new
  pack cannot introduce an unclassified `method`
- **Severity** — the four precedence cases, that severity and score come from one
  source, that a null CVSS is never invented, and that `RiskLevel.PASSED` is unreachable
- **Lifecycle** — every permitted transition from §8.2, every forbidden one, that no user
  path reaches `resolved`, and that both layers' `OPEN_STATUSES` agree
- **Resolution** — a skipped rule resolves nothing, a verification scan resolves only its
  own rule, a still-present finding keeps its lifecycle, a false positive is never
  resolved, an incomplete scan reconciles nothing, a changed detail code resolves the old
  fingerprint
- **Reopening** — reappearance recorded, the historical row untouched, and a
  continuously-present finding not misread as a reappearance
- **API** — risk-ordered default sort, `severity[gte]`, `is_open`, mutual exclusions,
  inverted ranges, prefix search with escaped wildcards, cursor traversal and
  filter-bound cursors, ownership isolation, the 405s, and that `PATCH` refuses every
  field but `status` and `note`

Verified additionally **outside pytest** — see §8.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 4 August 2026 | Initial Findings Engine — the first `finding_instances` rows |
