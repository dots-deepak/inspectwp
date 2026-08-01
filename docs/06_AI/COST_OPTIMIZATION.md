# InspectWP - Cost Optimization

**Project:** InspectWP  
**Document:** AI Cost Optimization  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP keeps AI cost proportionate to revenue.

The concern is structural rather than incidental. InspectWP generates explanations for every finding on every scan, and `../00_OVERVIEW/01_PRD.md` §6 gives Free Users a monthly scan allowance — so a customer paying nothing consumes AI tokens. `../04_API/RATE_LIMITING.md` §7.1 allows a Free User 25 full scans and 100 verification scans per month, and if each of those generated fresh narrative at frontier-model prices the free tier would be a liability rather than a funnel.

The techniques below are ordered by impact. The first one accounts for most of the saving, and everything else is refinement.

---

# 2. Scope

## In Scope

- The cost model
- Caching as the primary control
- Model routing as the secondary control
- Context reduction
- Batching
- Deduplication
- Plan-aware behaviour
- Monitoring and alerting
- Self-hosted economics

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Cache mechanics | `CACHING.md` |
| Model classes and routing | `MODEL_SELECTION.md` |
| Token counting and budgets | `TOKEN_MANAGEMENT.md` |
| Rate limits and quotas | `../04_API/RATE_LIMITING.md` |
| Pricing plans | `../00_OVERVIEW/01_PRD.md` |

---

# 3. The Cost Model

## 3.1 Where Cost Comes From

```
cost = input_tokens  × input_rate
     + output_tokens × output_rate
```

Per generation, per model. `PROVIDERS.md` §3.1 requires every provider to implement `estimate_cost`, returning zero for self-hosted.

## 3.2 Per-Scan Token Volume Without Caching

From `TOKEN_MANAGEMENT.md` §4.4, a typical scan with 14 findings:

| Capability | Calls | Input | Output | Total |
|------------|------:|------:|-------:|------:|
| Finding explanation | 14 | 16,800 | 3,500 | 20,300 |
| Scan summary | 1 | 3,500 | 900 | 4,400 |
| Finding grouping | 1 | 1,500 | 600 | 2,100 |
| **Total** | **16** | **21,800** | **5,000** | **26,800** |

## 3.3 Per-Scan Token Volume With Caching

| Capability | Calls | Input | Output | Total |
|------------|------:|------:|-------:|------:|
| Finding explanation | ~2 | 2,400 | 500 | 2,900 |
| Scan summary | 1 | 3,500 | 900 | 4,400 |
| Finding grouping | ~0.3 | 450 | 180 | 630 |
| **Total** | **~3.3** | **6,350** | **1,580** | **7,930** |

A 70% reduction, and the composition shifts entirely: the scan summary becomes the dominant cost where finding explanations were.

## 3.4 The Free Tier Envelope

| Plan | Scans / month | Tokens / month (cached) |
|------|--------------:|------------------------:|
| Free | 25 full + 100 verification | ~250,000 |
| Premium | Unlimited, typical 300 | ~2,400,000 |

Verification scans contribute little: they run one rule (`../02_SCANNER/RULE_ENGINE.md` §18), produce one or two findings, and those explanations are almost always cached from the source scan.

`../04_API/RATE_LIMITING.md` §7.1 charges verification scans separately and generously precisely because they are cheap — and that is true of AI cost as well as scan cost.

---

# 4. Control 1 — Caching

## 4.1 It Accounts for Most of the Saving

`CACHING.md` §6.1 makes AI output reusable across tenants because keys are content-derived rather than tenant-derived, and the cached value contains no customer data.

## 4.2 Why the Hit Rate Is High

Findings are not uniformly distributed. A small number of rules account for most findings across all customers, because the underlying misconfigurations are common:

| Rule | Prevalence |
|------|------------|
| `HDR-002` Missing CSP | Very high |
| `HDR-001` Missing HSTS | High |
| `COK-003` Missing SameSite | High |
| `WP-003` XML-RPC enabled | High |
| `INF-001` Server banner | High |
| `FIL-006` Environment file exposure | Low |

The explanation for `HDR-002` at a given Knowledge Base version is generated once and serves every subsequent occurrence. `CACHING.md` §11.1 targets an 85% hit rate on finding explanations.

## 4.3 The Marginal Cost of a New Customer Approaches Zero

A new customer's first scan produces findings that overwhelmingly match cached explanations. Their AI cost is essentially one scan summary per scan.

This is the property that makes the free tier viable, and it is worth stating plainly: adding customers does not multiply AI cost proportionally, because the expensive part — explaining what a class of security issue means — is a fixed cost paid once per rule version.

## 4.4 Knowledge Base Projections Cache Indefinitely

`CACHING.md` §7.2 gives article projections no TTL, because `../04_API/knowledge_base.md` §10.3 makes published versions immutable.

The saving here is database reads and serialization rather than tokens, but it is what keeps a full-fingerprint miss cheap: nine article reads avoided even when inference is needed.

---

# 5. Control 2 — Model Routing

## 5.1 Class Routing Is the Second-Largest Control

`MODEL_SELECTION.md` §4.2 routes finding explanation and grouping to `small`, and scan summary and report narrative to `standard`.

## 5.2 The Difference

Commercial `small` and `standard` models typically differ by roughly an order of magnitude in per-token price. Routing finding explanation to `standard` would raise per-scan cost substantially even at an 85% cache hit rate, because the residual misses would each cost ten times more.

`MODEL_SELECTION.md` §4.2 records the reasoning: the task is restatement of supplied Knowledge Base text, and evaluation shows `small` handles it adequately.

## 5.3 Scan Summary Is the Dominant Cost, and Justifiably

`CACHING.md` §6.4 notes that scan summaries barely benefit from cross-tenant reuse — their fingerprints include the specific finding set, scores, and category breakdown.

So the one capability that runs at `standard` also runs uncached. It is roughly 55% of per-scan cost after caching.

That is the right allocation. `AI_SUMMARIES.md` §5 makes the scan summary the most-read AI output in the product — it appears on the scan detail page, in all three report types, and in the dashboard — and `MODEL_SELECTION.md` §4.3 shows that `small` models produce a list rather than a synthesis. Paying `standard` prices for the most-read output while paying `small` prices for the most-frequent one is the correct trade.

## 5.4 No Plan-Based Uplift

`MODEL_SELECTION.md` §6.2 keeps Free and Premium on the same models.

Beyond the consistency argument, a Premium-only model would make output tenant-dependent, split the cache per `CACHING.md` §6.3, and lose the cross-tenant reuse that Control 1 depends on. The cost model and the routing decision are coupled through the cache key.

---

# 6. Control 3 — Context Reduction

## 6.1 Input Tokens Dominate

Input is roughly 80% of token volume across every capability, so context size drives cost more than output length.

## 6.2 What Is Excluded, and What It Saves

From `CONTEXT_ENGINE.md` §4.3 and §5.2:

| Exclusion | Saving per Call |
|-----------|----------------:|
| Full evidence object, using `evidence_summary` | ~300 tokens |
| `remediation_steps` | ~250 tokens |
| `hosting_guides` | ~500 tokens |
| `references` | ~120 tokens |
| Findings reduced to six fields | ~60 tokens per finding |
| `null` fields omitted | ~40 tokens |

The three largest exclusions were made for correctness reasons — `CONTEXT_ENGINE.md` §4.4 excludes remediation steps to prevent restating them, and §5.3 of that document excludes hosting guides because the interface renders them directly. The cost saving is a consequence rather than the motive, which is the ideal arrangement.

## 6.3 The Findings Cap Is a Cost Control

`CONTEXT_ENGINE.md` §5.5 caps the findings list at 25.

`TOKEN_MANAGEMENT.md` §4.5 notes the effect: an 80-finding scan costs barely more than a 40-finding one. Without the cap, a badly configured site would cost several times a normal scan — and those are precisely the sites a customer scans repeatedly while remediating, so the uncapped cost would concentrate on the highest-engagement customers.

## 6.4 Output Caps Bound Padding Failures

`TOKEN_MANAGEMENT.md` §4.3 caps output at roughly twice the schema maximum.

A model that pads produces a response the schema rejects, but only after billing. Capping means a padding failure costs a bounded amount rather than the model's full generation limit.

---

# 7. Control 4 — Batching and Deduplication

## 7.1 Findings Are Deduplicated by Rule Before Generation

A scan producing three `HDR-002` findings across three paths generates one explanation.

`../04_API/findings.md` §3.1 gives each finding its own record, but the explanation depends on the rule, the versions, and the evidence type — which are identical across the three. `CACHING.md` §4.2 makes them share a fingerprint, so the second and third are cache hits within the same scan.

## 7.2 The Batched Job

`AI_ARCHITECTURE.md` §5.5 explains one job per scan rather than one per finding:

```
ai.explain_findings(scan_id)
      │
      ▼
Load findings
      │
      ▼
Group by fingerprint
      │
      ▼
Resolve cached fingerprints
      │
      ▼
Generate for the residual, bounded concurrency
      │
      ▼
Write all explanations
```

The saving is per-job overhead rather than tokens: fourteen jobs would mean fourteen context assemblies, fourteen cache round trips, and fourteen worker dispatches.

## 7.3 Concurrency Is Bounded

`../04_API/RATE_LIMITING.md` §9.2 allows 2 concurrent AI generations for Free and 5 for Premium, and `MODEL_SELECTION.md` §9.3 sets self-hosted concurrency lower still.

Bounded concurrency also bounds the cost of a runaway condition: a bug producing repeated generation cannot consume unbounded budget in the interval before it is noticed.

## 7.4 No Cross-Scan Batching

Explanations from different scans are not combined into one call.

It would save little — the input is dominated by per-finding context that does not share — and would couple unrelated scans' AI availability, so one oversized context could fail explanations for several customers.

---

# 8. Plan-Aware Behaviour

## 8.1 What Differs

| Aspect | Free | Premium |
|--------|------|---------|
| Model class | Same | Same |
| Generations per hour | 100 | 400 |
| Concurrent generations | 2 | 5 |
| Report narrative types | Technical, Verification | All, including Executive |
| Regeneration allowance | Standard | Higher |

From `../04_API/RATE_LIMITING.md` §9.2 and `../04_API/reports.md` §14.1.

## 8.2 Limits, Not Quality

The distinction is deliberate. A Free User receives the same explanation a Premium User does; they can simply generate less of it.

`MODEL_SELECTION.md` §6.2 gives the architectural reason — cache reuse — and there is a product reason too. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 makes actionability a core principle, and a free tier that produced deliberately worse security guidance would undermine the product's central claim in order to create an upgrade incentive.

## 8.3 Executive Reports Are the Premium AI Differentiator

`../04_API/reports.md` §14.1 makes Executive reports Premium-only, and `REPORT_GENERATION.md` §3.3 notes they depend on AI most.

That is a clean split: the paid feature is the one whose value is substantially AI-generated, while the free tier's AI content is the explanation layer that makes findings actionable at all.

## 8.4 AI Failure Never Blocks Anything

`../04_API/RATE_LIMITING.md` §9.2 requires that exceeding the AI limit never blocks a scan or a report.

So a Free User who exhausts their AI allowance still gets complete scans, complete findings, complete evidence, complete remediation guidance, and a complete Technical report — with `ai_summary: null`. The product remains fully functional, per `README.md` §2.5.

---

# 9. Monitoring

## 9.1 Metrics

| Metric | Target | Signal |
|--------|-------:|--------|
| Cost per scan | Stable | Rising means context growth or cache degradation |
| Cache hit rate — finding explanation | > 85% | The leading indicator |
| Input tokens per capability | Stable | Context growth |
| Output tokens versus cap | < 70% of cap | Approaching means padding or generous bounds |
| Cost per capability share | Summary ~55% | A shift indicates a routing or caching change |
| Failover rate | Low | Failover may route to a costlier provider |
| Regeneration rate | Low | High means users are dissatisfied with output |

## 9.2 Cost per Scan Is the Metric

`TOKEN_MANAGEMENT.md` §8.3 makes the point: total spend tracks customer count and is uninformative. Cost per scan is comparable across time.

## 9.3 The Cache Hit Rate Leads the Cost Metric

A hit-rate drop precedes a cost rise, because the cost effect appears only as scans accumulate at the lower rate.

`CACHING.md` §11.1 identifies the two causes: a recent prompt promotion — expected and temporary — or key fragmentation from a context field varying more than intended. The second is a real regression and is worth alerting on.

## 9.4 Alerts

| Condition | Response |
|-----------|----------|
| Cost per scan up more than 25% week over week | Investigate context and cache |
| Explanation hit rate below 80% for 24 hours | Check for fragmentation |
| Output tokens above 85% of cap on a capability | Review schema bounds |
| A single tenant exceeding 10× median cost per scan | Investigate scan and finding volume |
| Total daily spend above budget | Throttle non-essential capabilities |

## 9.5 Graceful Cost Throttling

If daily spend exceeds budget, capabilities degrade in reverse value order:

```
1. Finding grouping        disabled first — a convenience
2. Report narrative        cached only
3. Finding explanation     cached only
4. Scan summary            preserved longest — most-read output
```

Each degradation returns `available: false` with an `ai_status`, and `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 omits the section silently.

Scans, findings, evidence, remediation, and reports are unaffected throughout, because `README.md` §2.5 makes AI absence a degradation of readability rather than of correctness.

---

# 10. Self-Hosted Economics

## 10.1 Zero Marginal, Non-Zero Total

`PROVIDERS.md` §5.2 records zero marginal cost for Ollama, and `TOKEN_MANAGEMENT.md` §8.4 notes this is true per token and misleading overall.

| Cost | Commercial | Self-Hosted |
|------|------------|-------------|
| Per token | Metered | Zero |
| Compute | None | Continuous |
| Concurrency | Provider-scaled | Fixed by hardware |
| Scaling | Linear with usage | Step function on hardware |

## 10.2 The Crossover

Self-hosted becomes cheaper above a usage threshold that depends on hardware cost and commercial pricing, and it is the only option below a privacy threshold that has nothing to do with cost.

`PRIVACY.md` §7 treats tier 1 as a compliance mode rather than a cost mode, and that is the primary reason it exists. A customer who rejects third-party inference is not choosing it to save money.

## 10.3 The Hybrid Chain Is the Common Case

`MODEL_SELECTION.md` §11.2 makes the standard chain commercial-first with self-hosted last.

That yields commercial quality in normal operation and a floor that costs nothing during an outage. It is not a cost optimization — it is a reliability arrangement whose cost profile happens to be favourable.

## 10.4 Tier 1 Trades Cost for Throughput

`MODEL_SELECTION.md` §9.3 sets self-hosted concurrency below the platform's rate limit, because an overloaded Ollama instance times out rather than queueing.

So a tier 1 deployment's constraint is worker throughput rather than spend, and `TOKEN_MANAGEMENT.md` §8.4 notes that token management there serves latency instead of cost. Every technique in this document still applies — caching reduces load rather than spend, and context reduction reduces inference time rather than price.

---

# 11. Cost Optimization Rules

| Rule | Rationale |
|------|-----------|
| Caching is the primary control | Roughly 70% reduction; content-derived keys |
| Cache keys have no tenant component | Cross-tenant reuse is the whole mechanism |
| Marginal cost of a new customer approaches zero | Explaining a rule class is a fixed cost |
| Finding explanation routes to `small` | Highest volume, simplest task |
| Scan summary routes to `standard` and stays uncached | Most-read output; synthesis needs the class |
| No plan-based model uplift | Would split the cache and undermine Control 1 |
| Context exclusions are correctness-motivated | Cost saving is a consequence, not the motive |
| Findings capped at 25 | Uncapped cost would concentrate on engaged customers |
| Output capped at ~2× schema bound | Bounds a padding failure |
| Findings deduplicated by rule before generation | Same fingerprint, one call |
| One batched job per scan | Saves per-job overhead |
| No cross-scan batching | Little saving, couples unrelated availability |
| Concurrency bounded | Also bounds runaway cost |
| Plans differ in limits, never in quality | A worse free tier would undermine actionability |
| AI failure never blocks a scan or report | The product stays complete |
| Cost per scan is the metric | Total spend tracks customer count |
| Cache hit rate leads the cost metric | Fragmentation precedes a cost rise |
| Throttling degrades in reverse value order | Scan summary is preserved longest |
| Self-hosted is a privacy mode, not a cost mode | Customers choosing it are not saving money |

---

# 12. Summary

InspectWP's AI cost is controlled primarily by a cache whose keys contain no tenant component. Because the explanation for a class of security issue is identical for every website that has it, and because findings are heavily concentrated in a small number of common misconfigurations, the same content serves every customer — and the marginal AI cost of a new customer approaches zero. That is what makes a free tier with a monthly scan allowance viable rather than a liability.

The second control is class routing, and the allocation is deliberate. Finding explanation is the highest-volume capability and routes to `small`, because its task is restatement of supplied Knowledge Base text. Scan summary routes to `standard` and barely benefits from caching, since its fingerprint includes the specific finding set — so the one capability running at the higher price also runs uncached, accounting for roughly 55% of per-scan cost. That is the right trade: it is the most-read AI output in the product, appearing on the scan page, in all three report types, and in the dashboard.

Several cost savings are consequences of correctness decisions rather than optimizations. `CONTEXT_ENGINE.md` §4.4 excludes remediation steps to prevent the model restating them, and §6.2 of that document excludes evidence from executive context to enforce the report contract at the input — both save substantial tokens as a side effect. The findings cap at 25 is the clearest case: it exists so summaries do not falsely claim completeness, and it happens to prevent a badly configured site from costing several times a normal scan.

Plans differ in limits and never in quality. Beyond the cache-fragmentation argument, a free tier producing deliberately worse security guidance would undermine `../00_OVERVIEW/00_PROJECT_VISION.md` §4's actionability principle in order to manufacture an upgrade incentive — and the Premium AI differentiator is instead the Executive report, whose value is substantially AI-generated in the first place.

---

# 13. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `CACHING.md`
- `MODEL_SELECTION.md`
- `TOKEN_MANAGEMENT.md`
- `CONTEXT_ENGINE.md`
- `PROVIDERS.md`
- `AI_SUMMARIES.md`
- `REPORT_GENERATION.md`
- `PRIVACY.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/reports.md`
- `../04_API/findings.md`
- `../04_API/knowledge_base.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Cost Optimization |
