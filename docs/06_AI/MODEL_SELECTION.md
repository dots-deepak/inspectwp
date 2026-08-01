# InspectWP - Model Selection

**Project:** InspectWP  
**Document:** Model Selection & Routing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies which model runs which capability, and why.

`PROVIDERS.md` establishes the abstraction over providers; this document specifies the routing decision made through it. The two are separate because the choice of *provider* is an operational preference expressed in a failover chain, while the choice of *model* is a per-capability engineering decision balancing quality, latency, cost, and context window.

The decision matters most for the highest-volume capability. `AI_SUMMARIES.md` §4.6 notes that finding explanation is called once per distinct finding per scan, and routing it to a frontier model would multiply the cost of the most frequent operation in the system for output that a small model produces adequately — because the task is restatement of supplied text, not reasoning.

---

# 2. Scope

## In Scope

- Model classes and their characteristics
- Capability-to-model-class mapping
- Routing inputs and algorithm
- Latency, cost, and accuracy trade-offs
- Offline and self-hosted models
- Model changes and evaluation
- Deployment profiles

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Provider interface and failover | `PROVIDERS.md` |
| Token counting and budgets | `TOKEN_MANAGEMENT.md` |
| Cost reduction strategy | `COST_OPTIMIZATION.md` |
| Prompt evaluation methodology | `PROMPTS.md` §12 |
| Grounding thresholds | `HALLUCINATION_PREVENTION.md` §11 |
| Privacy tiers | `PRIVACY.md` §8 |

---

# 3. Model Classes

## 3.1 Why Classes Rather Than Named Models

Routing rules reference a **class**, not a specific model name.

Specific models change: providers deprecate them, release successors, and adjust pricing. A routing table naming particular models would need editing on every provider release, and `../04_API/VERSIONING.md`'s reasoning about stable contracts applies here too — the routing decision is "this capability needs a small model", and which small model is a configuration detail.

## 3.2 The Three Classes

| Class | Characteristics | Suitable For |
|-------|-----------------|--------------|
| `small` | Fast, inexpensive, 8k–32k window, competent at restatement | Finding explanation, grouping |
| `standard` | Balanced, 32k–128k window, competent at synthesis across items | Scan summary, report narrative |
| `large` | Highest quality, largest window, slowest, most expensive | Not used in Phase 1 |

## 3.3 Class Definition Is Behavioural, Not Parametric

A model belongs to a class based on its measured performance on the evaluation corpus in `PROMPTS.md` §12.2, not on its parameter count or its vendor's positioning.

| Class Requirement | `small` | `standard` |
|-------------------|:-------:|:----------:|
| Grounding pass rate on the corpus | 100% | 100% |
| Schema conformance | 100% | 100% |
| Restatement quality (human review) | Acceptable | Good |
| Synthesis across 25 items | Not required | Required |
| Minimum context window | 8,000 | 32,000 |
| p95 latency at target context | < 6s | < 12s |

The 100% grounding requirement applies to both classes. `HALLUCINATION_PREVENTION.md` §11.1 makes it a hard gate, and a model that fabricates on any corpus case is not usable at any class.

## 3.4 No `large` Class in Phase 1

No Phase 1 capability needs it.

The largest context is a technical report narrative at 4,000 tokens (`CONTEXT_ENGINE.md` §11.1), which fits comfortably in a `standard` window. And the tasks are restatement and summarization of supplied content rather than reasoning, where `large` models earn their cost.

The class exists in the taxonomy because `FUTURE_AGENTS.md` §4 anticipates portfolio summaries and Phase 5 conversational capabilities that will need it.

---

# 4. Capability Routing

## 4.1 The Table

| Capability | Class | Target Context | Output Cap | Latency Budget |
|------------|-------|---------------:|-----------:|---------------:|
| `finding_explanation` | `small` | 1,200 | 500 | 6s |
| `finding_grouping` | `small` | 1,500 | 600 | 6s |
| `scan_summary` | `standard` | 3,500 | 900 | 12s |
| `report_narrative` — technical | `standard` | 4,000 | 900 | 15s |
| `report_narrative` — executive | `standard` | 2,500 | 700 | 12s |
| `report_narrative` — verification | `standard` | 2,000 | 600 | 12s |

## 4.2 Finding Explanation Uses `small` Deliberately

It is the highest-volume capability and the simplest task: restate a supplied Knowledge Base explanation for a developer audience, in two to four sentences.

`AI_SUMMARIES.md` §4.6 and `CONTEXT_ENGINE.md` §11.2 both note the consequence — the smallest context budget and the smallest capable model — and `COST_OPTIMIZATION.md` §4 quantifies it. Routing this capability to `standard` would increase per-scan AI cost by roughly a factor of four for output that evaluation shows `small` handles adequately.

## 4.3 Scan Summary Uses `standard` Because It Synthesizes

A scan summary reads up to 25 findings with their categories, severities, and business impacts, plus six weighted category scores, and produces a coherent narrative that orders and relates them.

That is synthesis rather than restatement, and evaluation shows `small` models produce summaries that list findings rather than relating them — technically grounded and much less useful. `AI_SUMMARIES.md` §5.3 requires the risk narrative to explain *why* each item matters, which is precisely the capability that distinguishes the classes.

## 4.4 Grouping Uses `small` Despite Involving Judgement

`AI_SUMMARIES.md` §6 asks the model to assign findings to groups and name them, which sounds like it needs more capability.

It does not, because `CONTEXT_ENGINE.md` §7.3 supplies `related_checks` from the Knowledge Base. The model is not discovering relationships; it is naming groups over relationships it was given. Evaluation confirms `small` handles it, and its temperature is the lowest in the system at 0.1 (`PROMPTS.md` §8.5) because the task is nearly deterministic.

---

# 5. Routing Algorithm

## 5.1 Steps

```
Capability
      │
      ▼
1. Required class from §4.1
      │
      ▼
2. Candidate models of that class across configured providers
      │
      ▼
3. Filter: privacy tier ≤ AI_MAX_PRIVACY_TIER
      │
      ▼
4. Filter: circuit closed                    PROVIDERS.md §9.2
      │
      ▼
5. Filter: context window ≥ counted context   TOKEN_MANAGEMENT.md §5
      │
      ▼
6. Order by AI_PROVIDER_CHAIN                 PROVIDERS.md §7.3
      │
      ▼
7. Apply plan uplift if applicable            §6
      │
      ▼
First candidate  ·  or none → abort
```

## 5.2 Configuration

```
AI_MODEL_SMALL=anthropic:claude-small,openai:gpt-small,ollama:llama3.1:8b
AI_MODEL_STANDARD=anthropic:claude-standard,openai:gpt-standard,ollama:llama3.1:70b
AI_MODEL_LARGE=

AI_PROVIDER_CHAIN=anthropic,openai,ollama
AI_MAX_PRIVACY_TIER=3
```

Model names are illustrative. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §11 requires configuration from environment, and specific names are deployment detail.

## 5.3 Filter Order Matters

Privacy tier is filtered before circuit state and before window size.

A tier 1 deployment with a healthy commercial provider and a degraded Ollama instance must still route to Ollama or abort. Filtering by health first would produce a candidate list containing a commercial model, and the tier filter would then reject it — leaving nothing, correctly, but only because the tier filter ran at all. Ordering it first makes the constraint structural rather than incidental.

`PRIVACY.md` §8 records this as a compliance guarantee.

## 5.4 No Candidates Aborts

```json
{
  "available": false,
  "ai_status": "no_eligible_model"
}
```

Recorded distinctly from a provider failure. It means the deployment's configuration cannot serve this capability — a tier ceiling with no eligible model, or a context exceeding every available window — which is actionable in a way a transient outage is not.

---

# 6. Plan-Based Routing

## 6.1 Premium May Receive an Uplift

`../00_OVERVIEW/01_PRD.md` §6 gives Premium users advanced reporting, and `../04_API/RATE_LIMITING.md` §9.2 gives them four times the AI generation limit.

| Capability | Free | Premium |
|------------|------|---------|
| `finding_explanation` | `small` | `small` |
| `finding_grouping` | `small` | `small` |
| `scan_summary` | `standard` | `standard` |
| `report_narrative` — executive | `standard` | `standard` |

## 6.2 Phase 1 Has No Uplift

The table is identical. Premium gets higher *limits*, not better models.

Two reasons. The Phase 1 capabilities are restatement and summarization, where `standard` already produces good output and `large` would add cost without a quality difference a user would notice. And a two-tier quality split would mean two customers with identical findings receive materially different explanations, which undermines the consistency argument in `RISK_PRIORITIZATION.md` §9.4 and would make the cache keying in `CACHING.md` §4 tenant-dependent — destroying the cross-tenant reuse that makes the cost model work.

## 6.3 Where an Uplift Would Be Justified

`FUTURE_AGENTS.md` §4's portfolio summaries and §6's conversational assistant are genuinely capability-bound rather than cost-bound, and a plan-based split there would reflect a real difference in what the feature can do.

The uplift mechanism exists in the routing algorithm so it can be enabled without restructuring, and is deliberately unused in Phase 1.

---

# 7. Latency

## 7.1 Budgets

| Capability | p95 Target | Timeout |
|------------|-----------:|--------:|
| `finding_explanation` | 6s | 20s |
| `finding_grouping` | 6s | 20s |
| `scan_summary` | 12s | 30s |
| `report_narrative` | 15s | 45s |

Timeouts from `AI_ARCHITECTURE.md` §10.4.

## 7.2 Latency Is Not Interactive Latency

No user waits on any of these. `AI_ARCHITECTURE.md` §5.1 runs them in Celery workers at the lowest queue priority, after the scan is already complete and readable.

The budgets exist for two other reasons. Worker occupancy: a 45-second call holds a slot, and the AI queue competes with report generation. And user-visible delay in one specific case — a report requested immediately after a scan completes, before the summary has been generated, waits on it.

## 7.3 Report Generation Usually Does Not Wait

`REPORT_GENERATION.md` §4.3 notes that scan summaries are generated at scan completion, so by report time they are usually cached.

Only report-type-specific narrative is generated on request, and its budget is why report generation targets 5–15 seconds overall (`../04_API/reports.md` §7.5).

## 7.4 Self-Hosted Latency Is Higher

A `standard`-class self-hosted model on modest hardware may take 20–30 seconds where a commercial `standard` takes 8.

Tier 1 deployments therefore run with relaxed latency expectations and reduced concurrency (§9). `PROVIDERS.md` §5.2 records that this is a supported production mode rather than a degraded one — the output is the same, and nobody is waiting.

---

# 8. Accuracy and Filter Behaviour

## 8.1 Grounding Is a Hard Gate

`HALLUCINATION_PREVENTION.md` §11.1 requires 100% on every automated corpus criterion. A model failing any of them on any case is not eligible for any class.

This is the primary accuracy criterion, and it is binary. Quality differences between eligible models are secondary — a model that fabricates is not "lower quality", it is unusable.

## 8.2 Restatement Quality Is Reviewed, Not Scored

Beyond grounding, `PROMPTS.md` §12.3 uses human review for readability and for whether the output duplicates remediation steps.

These resist automation. A summary can be perfectly grounded, schema-conformant, and within length bounds while being a flat list of findings rather than an explanation of them — which is exactly the `small` versus `standard` distinction in §4.3.

## 8.3 Safety Filter Behaviour Is a Selection Criterion

`PROVIDERS.md` §3.5 identifies `content_filtered` as a real failure mode: prompts describing exposed credentials pattern-match against categories some commercial filters treat as sensitive.

A model whose filter refuses a material share of the evaluation corpus is not suitable regardless of its quality. The corpus includes the full range of `../02_SCANNER/SCANNER_CATALOG.md` §7 rule categories, and refusal rate is measured as part of model qualification.

`PROMPTS.md` §6.4's defensive framing is the primary mitigation; model choice is the secondary one.

## 8.4 Evaluation Runs per Routed Model

`PROMPTS.md` §12.5 requires the corpus to run against every model a capability may route to.

A prompt that grounds reliably on a frontier `standard` model may not on a self-hosted one, and `PROVIDERS.md` §5.2 makes tier 1 a supported production mode. A capability whose prompt fails on its tier 1 model is either fixed or excluded from tier 1 routing — the alternative is shipping a configuration that produces ungrounded output for the customers who chose the strictest privacy posture.

---

# 9. Offline and Self-Hosted Models

## 9.1 Tier 1 Is a Complete Deployment Mode

`PROVIDERS.md` §5.2 and `PRIVACY.md` §7 both make it explicit: a deployment configured for `AI_MAX_PRIVACY_TIER=1` has every Phase 1 capability working, with no customer data leaving the deployment.

## 9.2 Model Recommendations

| Class | Ollama Model | Requirement |
|-------|--------------|-------------|
| `small` | An 8B-parameter instruction model | ~8 GB VRAM or CPU with adequate RAM |
| `standard` | A 70B-parameter instruction model, quantized | ~40 GB VRAM |

Specific models are configuration. What matters is that each candidate passes the corpus per §8.4.

## 9.3 Concurrency Is Lower Than the Rate Limit Allows

`../04_API/RATE_LIMITING.md` §9.2 permits 2 concurrent AI generations for Free and 5 for Premium.

```
OLLAMA_MAX_CONCURRENCY=2
```

`PROVIDERS.md` §5.2 explains why the platform limit is not the binding constraint: Ollama has no rate limit but finite concurrency, and an overloaded instance produces timeouts rather than a queue. Setting the provider concurrency below the platform allowance means excess jobs queue in Celery — where they wait harmlessly — rather than timing out at the provider and consuming three retries each.

## 9.4 A Tier 1 Deployment May Degrade to `small` Only

A deployment without hardware for a 70B model can configure only a `small` model:

```
AI_MODEL_SMALL=ollama:llama3.1:8b
AI_MODEL_STANDARD=
```

Capabilities requiring `standard` then return `no_eligible_model` and degrade per `AI_ARCHITECTURE.md` §10.2. Finding explanations work; scan summaries and report narrative do not.

This is a legitimate configuration. The alternative — silently routing `scan_summary` to a `small` model that produces a flat list rather than a synthesis — would ship worse output while appearing to work, and §4.3 rejects exactly that substitution.

`AI_ENABLED=false` remains available for a deployment that wants no AI at all.

---

# 10. Model Changes

## 10.1 A Model Change Requires Evaluation

```
Candidate model
      │
      ▼
Run the corpus for every capability that would route to it
      │
      ▼
Every automated gate at 100%?     no → reject
      │
      ▼
Human review of restatement quality
      │
      ▼
Refusal rate acceptable?          no → reject
      │
      ▼
Latency within class budget?      no → reclassify or reject
      │
      ▼
Cost recorded in COST_OPTIMIZATION.md
      │
      ▼
Add to the class configuration
```

## 10.2 A Provider Changing Its Default Is a Model Change

Some providers route an unversioned model alias to a newer model over time.

That is a model change without a deployment, and it can silently alter grounding behaviour. Configuration therefore pins specific versioned model identifiers rather than aliases, and `HALLUCINATION_PREVENTION.md` §11.2 alerts on a grounding failure rate increase — which is the signal that would catch an unpinned alias having moved.

## 10.3 Model Is Recorded on Every Output

`../04_API/scans.md` §12.4 returns `provider` and `model`, and `AI_ARCHITECTURE.md` §14.1 records them in telemetry.

So a quality change can be attributed. `PROMPTS.md` §4.5 includes `prompt_version` in the cache key for the same reason — a difference in output has two possible causes, and both are recorded.

---

# 11. Deployment Profiles

## 11.1 Three Profiles

| Profile | Tier Ceiling | Chain | Suits |
|---------|-------------:|-------|-------|
| Development | 1 | `ollama` | Local work; `ADR-015` default |
| Standard production | 3 | `anthropic,openai,ollama` | Most customers |
| Privacy-strict production | 1 | `ollama` | Customers rejecting third-party inference |
| Enterprise regional | 2 | `azure_openai,ollama` | Data-residency requirements |

## 11.2 The Standard Chain Ends in Self-Hosted

`PROVIDERS.md` §7.3 notes the pattern: commercial providers first for quality, self-hosted last as a floor that is always reachable.

A total commercial outage then degrades output quality rather than removing the capability — and because grounding is a hard gate at every class, degraded quality means a less fluent explanation, not a less truthful one.

## 11.3 Startup Validates the Profile

`PROVIDERS.md` §6.2 fails startup when the chain names a provider above the tier ceiling.

A chain of `anthropic,openai,ollama` under `AI_MAX_PRIVACY_TIER=1` is a configuration mistake with a data-disclosure consequence, and deployment is the right time to discover it.

---

# 12. Model Selection Rules

| Rule | Rationale |
|------|-----------|
| Routing references classes, not model names | Models change; the decision does not |
| Class membership is behavioural, not parametric | Measured on the corpus, not on parameter count |
| Grounding at 100% is required for every class | A fabricating model is unusable, not lower-quality |
| Finding explanation uses `small` | Highest volume, simplest task |
| Scan summary uses `standard` | Synthesis, not restatement |
| Grouping uses `small` with the lowest temperature | Relationships are supplied; the task is near-deterministic |
| No `large` class in Phase 1 | No capability needs it |
| Privacy tier is filtered first | Makes the constraint structural |
| No eligible model aborts | Distinguishable from a transient failure |
| No plan-based quality uplift in Phase 1 | Consistency and cross-tenant cache reuse |
| Self-hosted concurrency below the platform limit | Overload produces timeouts, not a queue |
| Tier 1 with only `small` is legitimate | Better than silently substituting a class |
| Evaluation runs per routed model | Tier 1 must not ship ungrounded output |
| Refusal rate is a selection criterion | Security prompts trip some filters |
| Model identifiers pinned, not aliases | An alias moving is an undeployed model change |
| Model recorded on every output | Attribution for quality changes |
| Startup fails on a tier violation | Discover it at deployment |

---

# 13. Summary

InspectWP routes capabilities to model *classes* rather than named models, because specific models are deprecated and superseded while the engineering decision — this capability needs a small model, that one needs synthesis — is stable. Class membership is behavioural, measured on the evaluation corpus in `PROMPTS.md` §12.2 rather than inferred from parameter counts.

Two routing decisions carry most of the cost impact. Finding explanation, the highest-volume capability, uses `small` because its task is restatement of supplied Knowledge Base text and evaluation shows a small model handles it adequately — routing it to `standard` would multiply per-scan cost roughly fourfold for no quality difference a user would notice. Scan summary uses `standard` because it genuinely synthesizes across 25 findings and six weighted category scores, and small models produce summaries that list findings rather than relating them: grounded, conformant, and much less useful.

Grounding is a hard gate at every class, which means quality differences between eligible models are secondary. A model that fabricates on any corpus case is not lower-quality but unusable, and that binary framing is what allows the standard failover chain to end in a self-hosted model — a commercial outage degrades fluency, never truthfulness.

Two constraints protect deployments that chose the strictest privacy posture. Privacy tier is filtered before health and window size, so a tier 1 deployment with a degraded local model aborts rather than reaching for a commercial one. And a tier 1 deployment lacking hardware for a `standard` model configures only `small`, letting summary capabilities return `no_eligible_model` — because silently substituting a small model for a synthesis task would ship worse output while appearing to work, and the customers who chose tier 1 are the least likely to be watching for it.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROVIDERS.md`
- `PROMPTS.md`
- `CONTEXT_ENGINE.md`
- `TOKEN_MANAGEMENT.md`
- `COST_OPTIMIZATION.md`
- `CACHING.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `AI_SUMMARIES.md`
- `RISK_PRIORITIZATION.md`
- `FUTURE_AGENTS.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../04_API/reports.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Model Selection & Routing |
