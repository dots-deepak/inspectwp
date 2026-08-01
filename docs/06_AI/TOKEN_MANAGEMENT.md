# InspectWP - Token Management

**Project:** InspectWP  
**Document:** Token Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP counts, budgets, and constrains tokens.

Tokens are the unit in which AI cost and capability are both measured. A commercial provider charges per token; a model's context window is expressed in tokens; and a prompt that exceeds the window fails. Managing them is therefore simultaneously a cost concern, a reliability concern, and a grounding concern.

The grounding dimension is the one specific to this product. `CONTEXT_ENGINE.md` §10.2 establishes that the Knowledge Base narrative and the finding's core fields are never reduced to fit a window — if they cannot fit, the job aborts. Token management here is not "make it fit" but "make it fit *without* removing what makes the output truthful", and failing is a legitimate outcome.

---

# 2. Scope

## In Scope

- Token counting
- Budgets per capability
- The budgeting algorithm
- Compression techniques
- Truncation and its recording
- Output token limits
- Large-context handling
- Cost awareness

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| What is in a context | `CONTEXT_ENGINE.md` |
| Model windows and routing | `MODEL_SELECTION.md` |
| Provider counting methods | `PROVIDERS.md` §10 |
| Cost reduction strategy | `COST_OPTIMIZATION.md` |
| Caching | `CACHING.md` |
| Grounding validation | `HALLUCINATION_PREVENTION.md` |

---

# 3. Counting

## 3.1 Counting Is Model-Specific

`PROVIDERS.md` §10.1 assigns each provider a counting method, because tokenizers differ. The same context can count 1,180 tokens on one model and 1,340 on another.

## 3.2 Counting Happens After Provisional Routing

```
Context assembled
      │
      ▼
Router selects a provisional model      MODEL_SELECTION.md §5
      │
      ▼
Count with that model's tokenizer
      │
      ▼
Budget check
      │
   ┌──┴───────────┐
   │              │
 fits         does not fit
   │              │
   ▼              ▼
Proceed     Compress, then re-count
                  │
              ┌───┴────────┐
              │            │
            fits      still too large
              │            │
              ▼            ▼
          Proceed    Larger-window model,
                     or abort
```

`PROVIDERS.md` §10.2 notes the interaction: budgeting cannot precede routing because the count depends on the tokenizer, and failover to a different model triggers a re-count.

## 3.3 Estimation Rules

| Situation | Method |
|-----------|--------|
| Provider exposes a local tokenizer | Exact count |
| Provider exposes a counting endpoint | Exact count, cached by content hash |
| Neither available | Character-based estimate plus a 10% margin |

`PROVIDERS.md` §10.3 explains the asymmetry: over-estimating triggers compression earlier than strictly necessary, which wastes a little context headroom. Under-estimating produces `context_too_long` after the request has been paid for.

Erring high is always correct.

## 3.4 Counts Are Cached

Remote counting endpoints cost a round trip, and the same context is frequently counted more than once across a retry or a failover. Counts are cached in Redis keyed by content hash and model.

---

# 4. Budgets

## 4.1 Input Budgets per Capability

From `CONTEXT_ENGINE.md` §11.1:

| Capability | Target | Ceiling |
|------------|-------:|--------:|
| Finding explanation | 1,200 | 3,000 |
| Scan summary | 3,500 | 8,000 |
| Report narrative — technical | 4,000 | 10,000 |
| Report narrative — executive | 2,500 | 6,000 |
| Report narrative — verification | 2,000 | 5,000 |
| Finding grouping | 1,500 | 4,000 |

## 4.2 Output Budgets

| Capability | `max_output_tokens` |
|------------|--------------------:|
| Finding explanation | 500 |
| Scan summary | 900 |
| Report narrative — technical | 900 |
| Report narrative — executive | 700 |
| Report narrative — verification | 600 |
| Finding grouping | 600 |

Derived from the schema length bounds in `PROMPTS.md` §8.3 with headroom. A `finding_explanation` bounded at 600 plus 300 characters cannot exceed roughly 250 tokens of content; 500 allows for JSON structure and a margin.

## 4.3 Output Caps Serve Two Purposes

Cost, and a defence against padding.

A model that pads produces a response the schema will reject, but only after the tokens have been billed. Capping output at roughly twice the schema maximum means a padding failure costs a bounded amount rather than the model's full generation limit.

`finish_reason: length` on a response is treated as a schema failure and gets one repair attempt per `AI_ARCHITECTURE.md` §9.3.

## 4.4 Total Budget per Scan

| Scan Profile | Findings | Input | Output | Total |
|--------------|---------:|------:|-------:|------:|
| Clean | 0 | 2,000 | 400 | 2,400 |
| Typical | 14 | 4,500 | 1,100 | 5,600 |
| Poor | 40 | 7,500 | 1,400 | 8,900 |
| Very poor | 80 | 8,000 | 1,400 | 9,400 |

These assume the cache behaviour in `CACHING.md` §6: finding explanations are mostly cache hits, so per-scan token spend is dominated by the scan summary rather than by per-finding generation.

`COST_OPTIMIZATION.md` §4 converts these to cost.

## 4.5 The Very Poor Case Barely Costs More

An 80-finding scan spends only slightly more than a 40-finding one, because `CONTEXT_ENGINE.md` §5.5 caps the findings list at 25 with an omission record.

That cap is a cost control as much as a context control. Without it, a scan of a badly configured site would cost several times a normal one — and badly configured sites are exactly the ones a customer scans repeatedly while fixing them.

---

# 5. The Budgeting Algorithm

## 5.1 Steps

```
1. Count the rendered prompt
      │
      ▼
2. Within target?  ──── yes ──►  proceed
      │ no
      ▼
3. Compress in reverse priority order
   CONTEXT_ENGINE.md §10.1
      │
      ▼
4. Re-count
      │
      ▼
5. Within ceiling?  ──── yes ──►  proceed, record truncation
      │ no
      ▼
6. A larger-window model available within the tier ceiling?
      │
   ┌──┴────────┐
   │           │
  yes         no
   │           │
   ▼           ▼
Re-route,   ABORT
re-count    record ai_status
```

## 5.2 Target Versus Ceiling

Exceeding the target is acceptable and triggers compression. Exceeding the ceiling after compression aborts or escalates the model.

The distinction exists because targets keep the cheap-model routing in `MODEL_SELECTION.md` §5 viable. A capability that routinely exceeded its target would keep escalating to larger models and quietly multiply its cost.

## 5.3 Escalation Is Bounded by the Privacy Tier

Step 6 selects a larger-window model only within the deployment's configured tier ceiling, per `PROVIDERS.md` §8.3.

A tier 1 deployment whose self-hosted model has an 8,000-token window and whose context needs 10,000 aborts. It does not escalate to a commercial provider with a larger window, because `PRIVACY.md` §8 makes tier escalation a violation of the deployment's data-handling commitment — and a context that is too large is not a reason to send customer data somewhere the deployment excluded.

## 5.4 Aborting Is a Normal Outcome

```json
{
  "available": false,
  "ai_status": "context_budget_exceeded"
}
```

Recorded distinctly from a provider failure, because the remedy differs: a provider failure is transient, while a budget failure means the context is genuinely too large for the routed model and will recur.

A rising `context_budget_exceeded` rate points at either context growth or a routing change, both actionable.

---

# 6. Compression

## 6.1 Priority Order

From `CONTEXT_ENGINE.md` §10.1:

```
Priority 1  Knowledge Base narrative      never reduced
Priority 2  Finding core fields           never reduced
Priority 3  Category scores               reduced last
Priority 4  Findings list                 capped
Priority 5  Previous scan                 dropped
Priority 6  Website infrastructure        dropped first
```

## 6.2 Techniques

| Technique | Applies To | Savings |
|-----------|-----------|--------:|
| Drop website infrastructure | All capabilities | ~60 tokens |
| Drop previous scan | Scan summary, reports | ~50 tokens |
| Reduce findings list from 25 to 15 | Scan summary, reports | ~400 tokens |
| Reduce findings list to 10 | Same | ~600 tokens |
| Drop per-finding business impact | Scan summary | ~30 tokens per finding |
| Reduce category scores to top 3 | Scan summary, reports | ~90 tokens |
| Truncate `technical_explanation` at a sentence boundary | All | variable |
| Omit `common_causes` | All | ~60 tokens |

## 6.3 Truncating Knowledge Base Prose Is the Last Resort

Priority 1 is "never reduced", and truncating `technical_explanation` appears to contradict it.

It is the final step before aborting, applied only to that one field, only at a sentence boundary, and only after every priority 3 through 6 reduction is exhausted. `summary`, `business_impact`, `technical_impact`, and `remediation_summary` are never truncated.

The reasoning is that `technical_explanation` is the longest Knowledge Base field and often the most redundant with `summary`. Losing its final paragraph degrades the explanation's depth; losing `business_impact` entirely would remove the grounding for the impact claim.

## 6.4 Compression Is Never Lossy About Counts

Where items are dropped, counts replace them:

```json
{
  "findings": [ "… 15 entries …" ],
  "findings_omitted": {
    "count": 25,
    "severity_counts": { "medium": 10, "low": 12, "info": 3 }
  }
}
```

`CONTEXT_ENGINE.md` §5.5 and `HALLUCINATION_PREVENTION.md` §6.9 depend on this. A summary must be able to be accurate about scope — "68 findings were identified; the most significant are summarized below" — and that requires knowing what was omitted.

## 6.5 Every Reduction Is Recorded

```python
Context(
    sections={...},
    truncated_sections=frozenset({"findings", "website", "knowledge_base.technical_explanation"}),
)
```

`CONTEXT_ENGINE.md` §10.4 carries this forward so `HALLUCINATION_PREVENTION.md` §6.9 can reject generalizations over an incomplete context.

Without the record, the validator could not distinguish a model overreaching from a model correctly describing everything it was given.

---

# 7. Large-Context Handling

## 7.1 When It Arises

| Case | Frequency |
|------|-----------|
| Scan with more than 60 findings | Uncommon |
| Portfolio summary across many websites | Phase 2 |
| Knowledge Base article with an unusually long explanation | Rare |
| Technical report narrative for a poor-scoring site | Occasional |

## 7.2 Chunking Is Not Used

InspectWP does not split a context across multiple calls and merge the results.

Three reasons. Grounding validation in `HALLUCINATION_PREVENTION.md` §6 operates on a complete response against a complete context, and a merged result cannot be validated that way. Merging introduces a synthesis step that is itself ungrounded — something must decide how two partial summaries combine. And the cost of N calls plus a merge exceeds a single call to a larger-window model.

## 7.3 Capping Is Used Instead

`CONTEXT_ENGINE.md` §5.5 caps the findings list at 25 with an omission record, and the summary is honest about scope.

A summary of the 25 most significant findings out of 68, explicitly stating that 68 were found, is more useful than a merged synthesis of three partial summaries — and it is verifiable.

## 7.4 Phase 2 Portfolio Summaries Need a Different Approach

`AI_SUMMARIES.md` §10.3 defers portfolio summaries to Phase 2 partly on token grounds: a summary across forty websites cannot fit any current window as raw findings.

The intended approach is hierarchical rather than chunked — per-website summaries already exist and are cached, so a portfolio summary takes those as input rather than the underlying findings. That keeps each call grounded in a complete input and avoids a merge step.

`FUTURE_AGENTS.md` §4 records the design.

---

# 8. Cost Awareness

## 8.1 Tokens Are Recorded per Generation

`AI_ARCHITECTURE.md` §14.1 records `input_tokens`, `output_tokens`, and `estimated_cost` on every generation.

## 8.2 Cost Attribution

| Dimension | Purpose |
|-----------|---------|
| Capability | Which feature consumes the budget |
| Model | Which model, for routing decisions |
| Provider | Which provider, for billing reconciliation |
| Cache hit | How much is avoided |
| Tenant plan | Whether Premium routing is proportionate |

Website domains and customer identifiers are excluded from cost telemetry, per `PRIVACY.md` §9.

## 8.3 The Metric That Matters Is Cost per Scan

Total AI spend grows with customer count and is not itself informative. Cost per scan is comparable across time and reveals regressions.

| Signal | Indicates |
|--------|-----------|
| Cost per scan rising | Context growth, or cache degradation |
| Cache hit rate falling | A prompt version change, or fragmented keys |
| Input tokens per capability rising | Context growth |
| Output tokens near the cap | Padding, or a schema bound that is too generous |

`COST_OPTIMIZATION.md` §9 specifies monitoring.

## 8.4 Self-Hosted Cost Is Not Zero

`PROVIDERS.md` §5.2 records zero marginal cost for Ollama, which is true per token and misleading overall.

Self-hosted inference consumes compute continuously and has finite concurrency. `MODEL_SELECTION.md` §9 sets tier 1 concurrency lower than the AI limits in `../04_API/RATE_LIMITING.md` §9.2 would allow, because an overloaded Ollama instance produces timeouts rather than a queue.

For a tier 1 deployment the constraint is throughput rather than spend, and token management serves latency instead of cost.

---

# 9. Token Management Rules

| Rule | Rationale |
|------|-----------|
| Counting is model-specific | Tokenizers differ materially |
| Counting follows provisional routing | The count depends on the tokenizer |
| Over-estimate when exact counting is unavailable | Under-estimating wastes a paid request |
| Counts are cached | Remote counting costs a round trip |
| Targets keep cheap-model routing viable | Routine overage escalates cost silently |
| Grounding sections are never reduced | Truncated grounding produces ungrounded output |
| `technical_explanation` truncation is the last resort | Longest field, most redundant with `summary` |
| Reductions replace items with counts | The summary must be accurate about scope |
| Every reduction is recorded | The validator must know what was withheld |
| Escalation respects the privacy tier ceiling | A large context is not a reason to send data elsewhere |
| Aborting is a normal outcome | No output beats ungrounded output |
| No chunking | Merged results cannot be grounding-validated |
| Findings capped rather than chunked | An honest partial summary is verifiable |
| Output caps at roughly twice the schema bound | Bounds the cost of a padding failure |
| Cost per scan is the metric | Total spend tracks customer count |
| Self-hosted cost is throughput, not spend | Concurrency is the binding constraint |

---

# 10. Summary

Token management in InspectWP serves three purposes at once — cost, reliability, and grounding — and the third is what makes it unusual. The Knowledge Base narrative and a finding's core fields are never reduced to make a context fit, so when compression cannot reach the ceiling the job aborts rather than sending a prompt with its grounding removed. A model asked to explain a finding it was not told the details of produces fluent, plausible, unverifiable text, and no output is strictly better than that.

Compression follows a fixed priority order and replaces dropped items with counts rather than silently omitting them, because `HALLUCINATION_PREVENTION.md` §6.9 rejects generalizations over an incomplete context and a summary needs to be able to say "68 findings were identified; the most significant are summarized below". Every reduction is recorded so the validator can distinguish a model overreaching from a model accurately describing what it was given.

Chunking is deliberately not used. Splitting a context and merging partial results would defeat grounding validation, which operates on a complete response against a complete context, and would introduce a synthesis step that is itself ungrounded. Capping the findings list at 25 with an honest omission record produces a verifiable partial summary instead — and it doubles as a cost control, since without it a scan of a badly configured site would cost several times a normal one, and those are precisely the sites a customer scans repeatedly while fixing them.

The escalation rule is worth restating: a context too large for the routed model may escalate to a larger-window model only within the deployment's privacy tier ceiling. A tier 1 deployment aborts rather than reaching for a commercial provider with a bigger window, because a large context is not a reason to send customer security data somewhere the deployment deliberately excluded.

---

# 11. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `CONTEXT_ENGINE.md`
- `PROVIDERS.md`
- `MODEL_SELECTION.md`
- `COST_OPTIMIZATION.md`
- `CACHING.md`
- `PROMPTS.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `AI_SUMMARIES.md`
- `FUTURE_AGENTS.md`
- `../04_API/RATE_LIMITING.md`

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Token Management specification |
