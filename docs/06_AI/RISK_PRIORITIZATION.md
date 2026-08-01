# InspectWP - Risk Prioritization

**Project:** InspectWP  
**Document:** Risk Prioritization  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security & AI Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP orders findings by the urgency with which a user should act on them, and what role the AI plays in that ordering.

The answer to the second question is the important one: **the AI explains the order; it does not decide it.**

`../00_OVERVIEW/02_ROADMAP.md` places "AI Prioritization" in Phase 2, and this document defines what that means when it arrives — AI-assisted *presentation* of a deterministic ranking, not a model deciding which finding matters most. Prioritization is a security judgement with consequences: a user with limited time fixes what the product tells them to fix first, and if that ordering came from a language model it would be unexplainable, irreproducible, and inconsistent between two scans of the same website.

The ranking is therefore computed by a versioned algorithm from recorded values, and the AI writes the sentence that explains why.

---

# 2. Scope

## In Scope

- The deterministic priority algorithm
- Severity weighting
- Business impact weighting
- Exposure and exploitability factors
- Recurrence and confidence adjustments
- Recommendation ranking
- The AI's explanatory role
- Trend calculation
- Versioning

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| The security score algorithm | `../04_API/scans.md` §12.5, `../07_REPORTS/` |
| Severity assignment per rule | `../02_SCANNER/SCANNER_CATALOG.md` |
| Confidence assignment | `../02_SCANNER/RULE_ENGINE.md` §16 |
| Default findings sort order | `../04_API/PAGINATION.md` §8.1 |
| AI output schemas | `AI_SUMMARIES.md` |
| Validation | `HALLUCINATION_PREVENTION.md` |

---

# 3. Prioritization Versus Sorting

## 3.1 Two Related but Distinct Things

| Concern | Mechanism | Where |
|---------|-----------|-------|
| Default list order | `severity,-detected_at` | `../04_API/PAGINATION.md` §8.1 |
| Remediation priority | The algorithm in §5 | This document |

The findings list sorts by severity then recency, which is simple, index-backed, and correct for browsing. `../04_API/FILTERING_AND_SORTING.md` §7.4 makes severity ordering native to the database.

Remediation priority is a richer computation that additionally accounts for exploitability, recurrence, confidence, and remediation effort. It produces the `recommended_priorities` list in `../04_API/scans.md` §12.3 and the recommendation ordering in reports.

## 3.2 Why Both Exist

A findings table must sort on an indexed column so that `../04_API/FILTERING_AND_SORTING.md` §3.1's performance guarantees hold. A priority score computed from six inputs cannot be an index.

So the table sorts by severity, and the priority ranking is computed once per scan and surfaced as an ordered recommendation list. The two agree at the top — a critical finding is both the most severe and almost always the highest priority — and diverge in the middle, where a medium finding that is trivially exploitable outranks a high finding that requires unusual conditions.

---

# 4. Inputs

All inputs are recorded values. None is inferred at prioritization time.

| Input | Source | Range |
|-------|--------|-------|
| Severity | `finding_instances.severity` | critical … info |
| CVSS base score | `finding_instances.cvss_score` | 0.0–10.0 |
| Confidence | `finding_instances.confidence` | high, medium, low |
| Category | `security_checks.category` | enumerated |
| Occurrence count | `finding_instances.occurrence_count` | ≥ 1 |
| First occurrence flag | `finding_instances.is_first_occurrence` | boolean |
| Exploitability class | `security_checks` metadata | see §6 |
| Remediation difficulty | `knowledge_base.remediation.difficulty` | easy … expert |
| Estimated fix time | `knowledge_base.remediation.estimated_fix_time` | minutes |

Severity, CVSS, and confidence are snapshots taken at detection, per `../03_DATABASE/finding_instances.md` §11. Difficulty and fix time come from the Knowledge Base article at its pinned version, per `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §7 and §8.

---

# 5. The Algorithm

## 5.1 Formula

```
priority_score =
      severity_weight
    × confidence_factor
    × exploitability_factor
    × recurrence_factor
    + effort_bonus
```

## 5.2 Severity Weight

| Severity | Weight |
|----------|-------:|
| `critical` | 100 |
| `high` | 60 |
| `medium` | 30 |
| `low` | 10 |
| `info` | 0 |

Non-linear, and deliberately so. A critical finding is not three times a medium one in practical terms — it is the thing that must be fixed today while the medium one can wait for the next maintenance window. The gaps encode that.

`info` weights zero, so informational findings never appear in a priority list. `../02_SCANNER/SCANNER_CATALOG.md` §5 describes info as an informational finding, and `WP-001 WordPress Detected` requires no action.

## 5.3 Confidence Factor

| Confidence | Factor |
|------------|-------:|
| `high` | 1.00 |
| `medium` | 0.85 |
| `low` | 0.65 |

A low-confidence critical finding still outranks a high-confidence medium one — 100 × 0.65 = 65 against 30 × 1.00 = 30 — which is correct. `../02_SCANNER/RULE_ENGINE.md` §16 describes confidence as reliability, and a possible critical exposure warrants investigation before a certain minor one.

The factor is a modest discount rather than a heavy one for exactly that reason. `HALLUCINATION_PREVENTION.md` §8.2 keeps confidence a presentational property in narrative; here it is a small numerical adjustment.

## 5.4 Exploitability Factor

| Class | Factor | Meaning |
|-------|-------:|---------|
| `trivial` | 1.30 | Requires only a browser request |
| `low_effort` | 1.15 | Requires common tooling |
| `conditional` | 1.00 | Requires specific circumstances |
| `theoretical` | 0.80 | Requires unusual conditions |

Exploitability is rule metadata, assigned when a rule is authored, not derived per finding. §6 explains the classification.

## 5.5 Recurrence Factor

| Condition | Factor |
|-----------|-------:|
| First occurrence | 1.00 |
| Open across 2–3 scans | 1.10 |
| Open across 4+ scans | 1.20 |
| Reappeared after resolution | 1.25 |

A finding open across four scans has been reported four times and not addressed. Raising its priority surfaces it rather than letting it sit permanently mid-list.

Reappearance carries the highest factor. `../04_API/scans.md` §11.4 distinguishes it from a new finding because a regression means a fix was undone — usually a deployment or process problem — and that deserves attention beyond the finding itself.

## 5.6 Effort Bonus

| Difficulty | Fix Time | Bonus |
|------------|----------|------:|
| `easy` | ≤ 10 minutes | +8 |
| `easy` | ≤ 30 minutes | +5 |
| `medium` | ≤ 30 minutes | +3 |
| Otherwise | — | 0 |

An additive bonus rather than a multiplier, capped small.

The intent is to break ties in favour of quick wins: two medium findings of equal weight, one fixable in five minutes and one requiring an afternoon, should be presented with the five-minute one first. `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §7 records estimated fix time for precisely this kind of use.

It is additive and small so it can never promote a low finding above a high one. A five-minute low finding scores 10 + 8 = 18 against a high finding's 60. Effort adjusts order within a severity band; it does not reorder bands.

## 5.7 Worked Example

| Finding | Severity | Conf. | Exploit. | Recur. | Effort | Score |
|---------|----------|-------|----------|--------|-------:|------:|
| Environment file exposed | critical 100 | high 1.00 | trivial 1.30 | 1st 1.00 | 0 | **130.0** |
| Missing CSP | high 60 | high 1.00 | conditional 1.00 | 4+ 1.20 | 0 | **72.0** |
| TRACE enabled | high 60 | high 1.00 | low_effort 1.15 | 1st 1.00 | +5 | **74.0** |
| Missing HSTS | high 60 | high 1.00 | conditional 1.00 | 1st 1.00 | +8 | **68.0** |
| Cookie SameSite | medium 30 | high 1.00 | conditional 1.00 | 2–3 1.10 | +8 | **41.0** |
| Server banner | low 10 | medium 0.85 | theoretical 0.80 | 1st 1.00 | +8 | **14.8** |

Resulting order:

```
1. Environment file exposed      130.0
2. TRACE method enabled           74.0
3. Missing CSP header             72.0
4. Missing HSTS header            68.0
5. Cookie SameSite attribute      41.0
6. Server banner disclosure       14.8
```

TRACE edges above CSP despite equal severity, because it is easier to exploit and quick to fix. CSP nonetheless ranks third rather than lower because it has been open across four scans. Both remain below the critical finding by a wide margin, which is the property the non-linear severity weights guarantee.

## 5.8 Ties

Broken by, in order: CVSS descending, first detection ascending (older first), then rule identifier ascending.

Deterministic tie-breaking matters more than it appears: `../04_API/reports.md` §10.4 promises that a regenerated report contains identical content, and a non-deterministic tie-break would produce a different recommendation order on regeneration.

---

# 6. Exploitability Classification

## 6.1 Rule Metadata, Not a Per-Finding Judgement

Exploitability is assigned when a rule is authored and stored on the Security Check, alongside the severity and confidence strategy in `../03_DATABASE/security_checks.md` §4.

## 6.2 Classification Criteria

| Class | Criteria |
|-------|----------|
| `trivial` | Exploitable by requesting a URL in a browser |
| `low_effort` | Requires common freely available tooling |
| `conditional` | Requires a specific circumstance — a user on a hostile network, a targeted victim |
| `theoretical` | Requires conditions unlikely to occur in practice |

## 6.3 Examples

| Rule | Class | Reasoning |
|------|-------|-----------|
| `FIL-006` Environment file exposure | `trivial` | One GET request returns credentials |
| `FIL-005` Git repository exposure | `trivial` | Same |
| `WP-009` wp-config backup | `trivial` | Same |
| `SRV-002` TRACE enabled | `low_effort` | Requires a crafted request |
| `WP-003` XML-RPC enabled | `low_effort` | Requires standard tooling |
| `HDR-001` Missing HSTS | `conditional` | Requires an attacker positioned on the network path |
| `HDR-002` Missing CSP | `conditional` | Requires an existing injection vector |
| `COK-003` Missing SameSite | `conditional` | Requires a cross-site request scenario |
| `INF-001` Server banner | `theoretical` | Aids reconnaissance; not directly exploitable |
| `DNS-001` DNSSEC absent | `theoretical` | Requires DNS-level interference |

## 6.4 Why This Is Not Derived From CVSS

CVSS already encodes attack complexity in its vector, and it would be reasonable to derive exploitability from it.

It is kept separate for two reasons. CVSS is a single base score in InspectWP (`../03_DATABASE/security_checks.md` §13), not a parsed vector, so the complexity component is not available. And CVSS attack complexity is a formal metric that does not always match practical exploitability — a `trivial` file exposure and a `conditional` missing header can carry similar base scores while differing entirely in whether someone will actually exploit them today.

Rule authors assign exploitability with practical judgement, and it is reviewed as part of the rule development checklist in `../02_SCANNER/RULE_ENGINE.md` §25.

---

# 7. Recommendation Ranking

## 7.1 From Priority Score to Recommendations

```
All findings for a scan
        │
        ▼
Exclude info severity and false positives
        │
        ▼
Compute priority_score per finding
        │
        ▼
Sort descending, ties per §5.8
        │
        ▼
Group by rule where several findings share one
        │
        ▼
Take the top 5
        │
        ▼
Supply as ordered context to the AI
        │
        ▼
AI phrases each as an action sentence
```

## 7.2 Grouping by Rule Precedes Truncation

A scan producing three findings from `HDR-002` across three paths yields one recommendation, not three.

Without grouping, a single recurring rule could fill all five recommendation slots and hide four other issues. `../05_FRONTEND/DASHBOARD.md` §11.2 applies the same reasoning to the most-common-issues widget: grouped by rule, one remediation fixes several instances.

## 7.3 Five Recommendations

`AI_SUMMARIES.md` §5.1 bounds `recommended_priorities` at five.

A list of fifteen prioritized actions is not a prioritization. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires actionable guidance, and five is the number a user can hold in mind and work through in a session. The full ordered list remains available in the findings view.

## 7.4 False Positives Are Excluded

Findings with `status: false_positive` do not appear.

`../04_API/findings.md` §9.5 excludes them from scoring, and recommending an action on a finding the user has explicitly disputed would be worse than unhelpful.

---

# 8. Trend Calculation

## 8.1 Deterministic

| Metric | Computation |
|--------|-------------|
| Score change | Current score minus previous completed scan's score |
| Direction | `improving`, `declining`, `stable` within ±2 points, `unknown` with no prior |
| Findings resolved | From the comparison `resolved` group |
| Findings introduced | From `introduced` |
| Findings reappeared | From `reappeared` |
| Persistence | `occurrence_count` per finding |

All of these come from `../04_API/scans.md` §11.3's comparison, computed server-side.

## 8.2 The AI Narrates a Trend It Is Given

`CONTEXT_ENGINE.md` §5.4 supplies four previous-scan fields, and §6.3 supplies the comparison groups for verification narrative.

The model states the direction and its magnitude. It does not compute a delta, classify a finding as resolved, or judge whether a three-point change is significant — `../04_API/scans.md` §11.1 notes that comparison logic is computed server-side specifically so the report and the dashboard cannot disagree, and letting the model recompute would reintroduce exactly that risk.

## 8.3 The Stable Band Prevents Overstatement

A ±2 point change reports as `stable`.

Scores move slightly between scans for benign reasons — a rule set update, a transient response difference. Reporting a one-point movement as "improving" would overstate, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids exaggeration in both directions.

`../05_FRONTEND/WEBSITE_PAGE.md` §6.2 applies the same principle visually by fixing the score chart's Y axis at 0–100 rather than auto-scaling, so a three-point variation does not look dramatic.

---

# 9. The AI's Role

## 9.1 What the AI Does

| Does | Example |
|------|---------|
| Phrases a ranked action | "Remove or block public access to the exposed environment file, then rotate every credential it contained" |
| Explains why a finding ranks where it does | "This is the highest-priority item because it can lead directly to full database access and requires no technical skill to exploit" |
| Narrates a trend it is given | "The score improved from 79 to 82 and two issues were resolved" |
| Notes a regression it is given | "Two new high-severity issues appeared since the previous scan" |

## 9.2 What the AI Does Not Do

| Does Not | Enforced By |
|----------|-------------|
| Compute a priority score | Ranking supplied in context |
| Reorder the supplied list | `HALLUCINATION_PREVENTION.md` §6.5 checks order preservation |
| Assign or infer severity | Severity absent from output schemas |
| Judge exploitability | Rule metadata |
| Compute a trend | Comparison supplied |
| Classify a finding as resolved | Comparison supplied |

## 9.3 Order Preservation Is Validated

```python
def check_priority_order(output: list[str], context: Context) -> CheckResult:
    supplied = context.priority_rule_ids            # ordered
    mentioned = [r for r in extract_rule_references(output) if r in supplied]
    if mentioned != [r for r in supplied if r in mentioned]:
        return fail("priority_order_altered")
    return ok()
```

An output that reorders the recommendations fails validation and is discarded.

This matters because reordering is a plausible model behaviour — a model may lead with the item it finds most interesting to explain rather than the one that ranked highest. A user acting on a reordered list would fix the wrong thing first, and the reordering would be invisible to them.

## 9.4 Why Prioritization Must Stay Deterministic

Three properties would be lost.

**Explainability.** `../00_OVERVIEW/00_PROJECT_VISION.md` §8 requires transparency about how conclusions were reached. A priority score decomposes into six named factors; a model's ranking decomposes into nothing.

**Reproducibility.** `../04_API/reports.md` §10.4 promises a regenerated report contains identical content. A model-ranked list would differ between generations.

**Consistency.** Two websites with identical findings must receive identical recommendations. `AI_SUMMARIES.md` §4.6 relies on this for caching, and a user comparing two client sites would otherwise see different advice for identical issues.

## 9.5 What Phase 2 "AI Prioritization" Actually Means

`../00_OVERVIEW/02_ROADMAP.md` Phase 2 lists AI Prioritization, and it is worth stating what that will and will not be.

It will be: better *explanation* of the ranking, grouping of recommendations into a suggested work sequence, effort-aware phrasing ("these three can be done in one configuration change"), and business-context-aware framing where the customer has supplied context.

It will not be: the model producing the ranking. The algorithm in §5 remains authoritative, and `FUTURE_AGENTS.md` §5 keeps the boundary explicit.

---

# 10. Versioning

## 10.1 The Algorithm Is Versioned

```
priority_algorithm_version = "1.0"
```

Recorded on every scan alongside `score_algorithm_version`, which `../03_DATABASE/scan_sessions.md` §8 requires for the same reason: a historical result must remain interpretable after the algorithm changes.

## 10.2 Changes Require a Version

| Change | New Version |
|--------|:-----------:|
| Any weight or factor | ✔ |
| Formula structure | ✔ |
| Exploitability classes | ✔ |
| Tie-break order | ✔ |
| Effort bonus thresholds | ✔ |

## 10.3 Historical Recommendations Are Not Recomputed

A report generated under version 1.0 keeps its recommendation order forever.

`ADR-010` makes completed scans immutable, and `../04_API/reports.md` §10.4 promises reproducibility. Recomputing a historical ordering under a new algorithm would change a delivered report's content, which is precisely what that promise forbids.

---

# 11. Prioritization Rules

| Rule | Rationale |
|------|-----------|
| Priority is computed, never model-decided | Explainability, reproducibility, consistency |
| All inputs are recorded values | Nothing inferred at ranking time |
| Severity weights are non-linear | A critical finding is not three mediums |
| `info` weights zero | Informational findings need no action |
| Confidence is a modest discount | A possible critical outranks a certain minor |
| Exploitability is rule metadata | A per-finding judgement would be non-deterministic |
| Exploitability is not derived from CVSS | Formal complexity differs from practical likelihood |
| Effort is an additive capped bonus | Breaks ties without reordering severity bands |
| Recurrence raises priority | An issue reported four times must surface |
| Reappearance carries the highest factor | A regression indicates a process problem |
| Ties break deterministically | Regenerated reports must match |
| Recommendations grouped by rule before truncation | One rule must not fill all five slots |
| Five recommendations | Fifteen prioritized actions is not prioritization |
| False positives excluded | Recommending a disputed finding is worse than unhelpful |
| Trend computed server-side | The report must agree with the dashboard |
| ±2 points reports as stable | Overstating movement is exaggeration |
| AI order preservation is validated | A reordered list makes the user fix the wrong thing |
| Algorithm is versioned | Historical results must stay interpretable |
| Historical orderings never recomputed | `ADR-010` immutability |

---

# 12. Summary

InspectWP ranks findings by a versioned deterministic algorithm that multiplies a non-linear severity weight by confidence, exploitability, and recurrence factors, then adds a small capped bonus for quick wins. Every input is a recorded value — severity and confidence snapshotted at detection, exploitability assigned when the rule was authored, difficulty and fix time from the Knowledge Base article at its pinned version.

The AI's role is to phrase the result and explain it. It does not compute the ranking, reorder it, assign severity, judge exploitability, or calculate a trend — and order preservation is validated, because leading with the most interesting item rather than the highest-ranked one is a plausible model behaviour that would cause a user to fix the wrong thing first while remaining invisible to them.

Keeping the ranking deterministic protects three things. A priority score decomposes into six named factors, satisfying the transparency principle in `../00_OVERVIEW/00_PROJECT_VISION.md` §8; a model's ordering decomposes into nothing. A regenerated report contains identical recommendations, as `../04_API/reports.md` §10.4 promises. And two websites with identical findings receive identical advice, which a user comparing two client sites will notice if it is not true.

Two design details are worth calling out. The effort bonus is additive and small so it can promote a quick fix within a severity band but never above one — a five-minute low-severity finding scores 18 against a high finding's 60, so convenience never outranks risk. And a score change within ±2 points reports as stable, because scores move slightly for benign reasons and reporting a one-point movement as improvement would be the same exaggeration failure the product forbids, just in the flattering direction.

---

# 13. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `CONTEXT_ENGINE.md`
- `AI_SUMMARIES.md`
- `HALLUCINATION_PREVENTION.md`
- `REPORT_GENERATION.md`
- `FUTURE_AGENTS.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../05_FRONTEND/DASHBOARD.md`
- `../05_FRONTEND/WEBSITE_PAGE.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/security_checks.md`
- `../03_DATABASE/scan_sessions.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Risk Prioritization specification |
