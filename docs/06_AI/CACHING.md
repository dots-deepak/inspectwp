# InspectWP - AI Caching

**Project:** InspectWP  
**Document:** AI Caching  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how InspectWP caches AI work.

Caching is not an optimization here; it is what makes the AI layer economically viable. Every scan produces findings, and most findings are instances of the same rules seen on thousands of other websites. The explanation for `HDR-001` at Knowledge Base version 1.2.0 with `http_header_absent` evidence is identical for every website that has it, and generating it once per website would be paying repeatedly for the same sentence.

The property that makes aggressive caching safe is immutability. `ADR-010` makes completed scans and finding evidence immutable, and `../04_API/knowledge_base.md` §10.3 makes a published Knowledge Base version immutable. AI output derived from immutable inputs under a pinned prompt is itself immutable, so a cached response can never be stale-but-wrong.

---

# 2. Scope

## In Scope

- Cache layers
- Key construction
- The two-tier lookup
- Cross-tenant reuse and why it is safe
- What is not cached
- Invalidation
- Expiry
- Metrics

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Query and HTTP caching in the frontend | `../05_FRONTEND/STATE_MANAGEMENT.md` §6 |
| API cache directives | `../04_API/API_GUIDELINES.md` §11 |
| Cost impact | `COST_OPTIMIZATION.md` |
| Context assembly | `CONTEXT_ENGINE.md` |
| Prompt versioning | `PROMPTS.md` §4 |

---

# 3. Layers

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1 — AI Response Cache                    Redis          │
│ Validated AI output, keyed on the input fingerprint            │
│ The layer that avoids inference                                │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Layer 2 — Knowledge Base Projection Cache      Redis          │
│ The AI-facing subset of an article, serialized                 │
│ Avoids re-reading and re-projecting grounding                  │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Layer 3 — Token Count Cache                    Redis          │
│ Counts keyed by content hash and model                         │
│ Avoids remote counting round trips                             │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Layer 4 — Persisted AI Output                  PostgreSQL     │
│ The durable record on findings, scans, and reports              │
│ Survives cache eviction                                        │
└──────────────────────────────────────────────────────────────┘
```

## 3.1 Layer 4 Is the Durable Answer

Layers 1 through 3 are Redis and evictable. Layer 4 is the AI output persisted on the resource itself — `ai_explanation` on a finding, `ai_summary` on a scan.

So a cache flush does not cause regeneration for existing resources. `../04_API/findings.md` §7.3 returns the persisted explanation; the Redis layer exists to avoid generating it for the *next* finding that needs the same one.

## 3.2 Redis Is Shared Across Workers

`ADR-016` uses Redis for Celery, and the AI cache uses the same instance with a distinct key namespace.

Sharing matters: one worker generating an explanation makes it available to every other worker immediately, which is what produces the cross-scan hit rate in §6.

---

# 4. Key Construction

## 4.1 The Response Cache Key

```
ai:resp:{capability}:{prompt_version}:{fingerprint}
```

Where `fingerprint` is the context fingerprint from `CONTEXT_ENGINE.md` §12.1:

```python
fingerprint = sha256(capability, prompt_version, canonical_json(sections))[:32]
```

## 4.2 What the Fingerprint Covers

For `finding_explanation`, the sections in `CONTEXT_ENGINE.md` §4.1 reduce to:

| Component | Varies By |
|-----------|-----------|
| `rule_id`, `rule_version` | The rule |
| `severity`, `confidence`, `cvss_score` | The finding's snapshot |
| `evidence_type` | The evidence shape |
| `detected_value`, `evidence_summary` | The specific observation |
| Knowledge Base fields at pinned version | The article version |
| Website infrastructure | Platform, server, hosting, CDN |

## 4.3 `detected_value` Is What Limits the Hit Rate

Two websites with the same missing header produce identical contexts except for infrastructure — high hit rate.

Two websites with an exposed `.env` produce different `detected_value` strings, because the value contains a path and a byte count. `PRIVACY.md` §5 redacts the domain, so `https://[REDACTED_DOMAIN]/.env returned HTTP 200` is common across sites — but a differing byte count in `evidence_summary` splits the key.

This is correct rather than unfortunate. The explanation may legitimately reference what was observed, and a cache that ignored the observation would serve an explanation describing a different one.

## 4.4 Prompt Version Is Part of the Key

`PROMPTS.md` §4.5 requires it. Promoting a new prompt version invalidates the affected cache naturally rather than needing a flush, and rolling back restores the previous cache rather than regenerating everything.

## 4.5 The Knowledge Base Version Is Inside the Fingerprint

Not a separate key component — it is one of the hashed fields.

The effect is the same: publishing a new article version changes every fingerprint that included it, so old cached explanations become unreachable while remaining correct for the findings that reference the old version. `KNOWLEDGE_BASE_USAGE.md` §4.2 explains why retrieval is always by pinned version, and this is the caching consequence.

## 4.6 Model Is Not in the Key

Two models producing output for the same fingerprint share a cache entry, and the first one to generate wins.

This is deliberate. `MODEL_SELECTION.md` §8.1 makes grounding a hard gate at every class, so any eligible model's output is truthful. A user reading an explanation generated by a self-hosted model during a commercial outage receives a less fluent but equally correct sentence, and `../04_API/scans.md` §12.4 records which model produced it.

Including the model in the key would fragment the cache across every routing decision and, during a failover, would regenerate content that already existed.

---

# 5. The Two-Tier Lookup

## 5.1 Why Two Tiers

`AI_ARCHITECTURE.md` §4.2 checks the cache *before* assembling context, because assembling it costs three database reads.

But the response key requires the assembled context to compute the fingerprint. So a cheaper pre-check runs first.

## 5.2 The Cheap Key

```
ai:pre:{capability}:{prompt_version}:{rule_id}:{rule_version}:{kb_version}:{evidence_type}:{severity}:{confidence}:{detected_value_hash}
```

Every component is available from the finding row and its rule join, with no Knowledge Base read.

## 5.3 The Flow

```
Cheap key lookup
      │
   ┌──┴────────┐
   │           │
  hit         miss
   │           │
   ▼           ▼
Return    Assemble context
          Compute full fingerprint
                │
             ┌──┴────────┐
             │           │
            hit         miss
             │           │
             ▼           ▼
        Return      Generate
        Backfill    Write both keys
        cheap key
```

## 5.4 The Cheap Key Is Not a Weaker Guarantee

It includes every field that drives explanation variance — the rule, the versions, the evidence type, the severity, the confidence, and a hash of the observed value.

The fields it omits are the Knowledge Base narrative text and the website infrastructure. The narrative is determined by `kb_version`, which is present. Website infrastructure can differ between two findings sharing a cheap key, which means a cheap-key hit can serve an explanation generated for a site on Nginx to a site on Apache.

That is an accepted trade. The infrastructure fields only allow the explanation to be environment-aware in passing, and `../05_FRONTEND/FINDINGS_PAGE.md` §8.5 renders the actual hosting-specific remediation from the Knowledge Base rather than from the AI. Where a capability's output depends materially on infrastructure, its cheap key includes those fields.

## 5.5 Backfilling the Cheap Key

A full-fingerprint hit reached through a cheap-key miss writes the cheap key too, so the next equivalent finding avoids the context assembly.

---

# 6. Cross-Tenant Reuse

## 6.1 It Is the Point

An AI explanation cached from one customer's finding serves another customer's identical finding.

Without this, the cost model does not work. `COST_OPTIMIZATION.md` §5 quantifies it: the marginal cost of the thousandth website with a missing HSTS header is zero.

## 6.2 Why It Is Safe

The cached value contains no customer data.

| Input Component | Customer-Specific |
|-----------------|:-----------------:|
| Rule identifier and version | ✖ |
| Knowledge Base content | ✖ |
| Severity, confidence, CVSS | ✖ |
| Evidence type | ✖ |
| `detected_value` after redaction | ✖ — domain removed |
| Website infrastructure | ✖ — Kinsta is not identifying |
| Website domain, name, URL | Excluded entirely |
| Finding, scan, website identifiers | Excluded entirely |

`CONTEXT_ENGINE.md` §4.3 excludes identifiers and names; `PRIVACY.md` §5 redacts domains. The cached output is a sentence about a class of security issue, and it contains nothing that identifies where it was first generated.

## 6.3 The Cache Key Is Content-Derived, Not Tenant-Derived

There is no tenant component in any key.

That is what enables reuse, and it is also why `MODEL_SELECTION.md` §6.2 rejects plan-based model uplift in Phase 1: a Premium-only model would make output tenant-dependent and split the cache, destroying the reuse that makes the whole approach viable.

## 6.4 Scan Summaries Barely Benefit

A scan summary's fingerprint includes the specific finding set, scores, and category breakdown. Two scans producing identical fingerprints is rare.

`COST_OPTIMIZATION.md` §5.3 notes the consequence: scan summaries are the dominant per-scan cost precisely because they do not cache across tenants. Only regeneration of the same scan hits.

---

# 7. Knowledge Base Projection Cache

## 7.1 What Is Cached

The fields in `KNOWLEDGE_BASE_USAGE.md` §5.1, serialized and sanitized:

```
ai:kb:{knowledge_base_id}:{version}
```

## 7.2 Indefinite TTL

`../04_API/knowledge_base.md` §10.3 forbids editing a published version, so a projection at a specific version never changes.

`KNOWLEDGE_BASE_USAGE.md` §9.2 calls this an architectural gift to the AI layer: the most-read grounding input in the system never needs revalidation.

## 7.3 The Practical Effect

A scan producing fourteen findings across nine distinct rules resolves nine projections, nearly all from cache after the first scan in the platform's history that encountered each rule.

`KNOWLEDGE_BASE_USAGE.md` §9.3 notes that grounding assembly rather than inference is where the repeated work would otherwise be — a full-fingerprint miss still avoids nine database reads and nine serialization passes.

---

# 8. What Is Not Cached

| Not Cached | Reason |
|------------|--------|
| Unvalidated responses | `AI_ARCHITECTURE.md` §3.1 — the cache accepts only `ValidatedResponse` |
| Grounding-failed responses | Would serve fabrication indefinitely |
| `insufficient_context` outcomes | See §8.1 |
| Prompts | Reconstructible from registry and context |
| Assembled contexts | Reconstructible; and they contain unredacted data |
| Provider errors | Transient by definition |

## 8.1 `insufficient_context` Is Not Cached

A model correctly declining is a success outcome per `HALLUCINATION_PREVENTION.md` §7.2, but caching the decline would make it permanent.

`HALLUCINATION_PREVENTION.md` §7.3 identifies a rising decline rate as a *context* problem — usually a thin Knowledge Base article. When the article is improved, `../04_API/knowledge_base.md` §10.3 creates a new version, which changes the fingerprint and would produce a fresh attempt anyway. But an un-cached decline also allows a retry to succeed after a transient context assembly issue.

The cost of not caching is small: declines are rare, and each costs one small-model call.

## 8.2 Contexts Are Never Cached

An assembled `Context` contains pre-redaction data, including the customer domain.

Caching it would put customer-identifying data in Redis under a content-derived key with no tenant scoping — precisely the arrangement that makes response caching safe *because* the response contains no such data. `PRIVACY.md` §9 excludes prompt bodies from any durable store outside a gated non-production debug path.

---

# 9. Invalidation

## 9.1 Most Invalidation Is Structural

| Event | Effect |
|-------|--------|
| Prompt version promoted | Keys change; old entries unreachable |
| Knowledge Base version published | Fingerprints change for findings referencing the new version |
| Rule version changed | Fingerprints change |
| Severity default changed | Only affects new findings; historical snapshots unchanged |

No explicit invalidation call is needed for any of these. The key incorporates every input that determines the output, so a change to any input produces a different key.

## 9.2 Explicit Invalidation Is Rare

| Case | Action |
|------|--------|
| A prompt version is found defective after promotion | Delete `ai:resp:{capability}:{version}:*` |
| A model is found to have produced ungrounded output that passed validation | Delete affected capability keys |
| Redis maintenance | Flush the AI namespace |

All three are recovered from without regeneration for existing resources, because Layer 4 holds the persisted output.

## 9.3 Regeneration Is Explicit

`../04_API/reports.md` §10.5 lists adding an AI summary as a reason to regenerate a report, and `AI_ARCHITECTURE.md` §5.4 provides `ai.regenerate_summary`.

A user-requested regeneration bypasses the cache and writes the new result. This is the only path that replaces existing AI output, and `../04_API/findings.md` §3.1 keeps the AI fields separate from the immutable detection fields so it touches nothing else.

---

# 10. Expiry

| Layer | TTL | Reason |
|-------|-----|--------|
| Response cache | 90 days, sliding on access | Frequently used entries persist; rare ones expire |
| Knowledge Base projection | Indefinite | Published versions are immutable |
| Token counts | 30 days | Cheap to recompute |
| Cheap pre-check keys | 30 days | Backfilled on use |

## 10.1 Sliding TTL on Responses

An entry accessed within its window has its TTL refreshed.

The effect is that common findings — missing headers, XML-RPC enabled, server banners — stay cached indefinitely because they recur constantly, while an explanation for a rare rule expires and is regenerated if it reappears. That matches the value distribution: the entries worth keeping are the ones being used.

## 10.2 Memory Bounds

| Layer | Estimated Entries | Estimated Size |
|-------|------------------:|---------------:|
| Response cache | ~5,000 | ~15 MB |
| Knowledge Base projections | ~60 (one per rule version) | ~1 MB |
| Token counts | ~10,000 | ~1 MB |
| Cheap keys | ~8,000 | ~2 MB |

The response cache is bounded by the number of distinct rule, version, and evidence combinations rather than by customer count — which is why it stays small as the platform grows. Sixty rules across a few versions each, times a handful of evidence variations, is a few thousand entries regardless of how many websites are scanned.

---

# 11. Metrics

| Metric | Target | Signal |
|--------|-------:|--------|
| Response cache hit rate — `finding_explanation` | > 85% | Below indicates key fragmentation |
| Response cache hit rate — `scan_summary` | > 10% | Only regeneration hits |
| Knowledge Base projection hit rate | > 98% | Below indicates eviction pressure |
| Token count hit rate | > 70% | Retries and failover |
| Cheap-key hit rate | > 75% | Context assembly avoided |

## 11.1 The Finding Explanation Hit Rate Is the Health Metric

`AI_ARCHITECTURE.md` §14.3 lists a falling cache hit rate as an alerting signal, and this is the one that matters.

Below 85% on finding explanations means either a prompt version was recently promoted — expected and temporary — or keys are fragmenting. Fragmentation usually means a context field was added that varies more than intended, and `COST_OPTIMIZATION.md` §9 treats a hit-rate drop as the leading indicator of a cost regression.

## 11.2 A Low Scan Summary Hit Rate Is Normal

Ten percent is the expected figure, and it reflects §6.4: scan summaries do not reuse across tenants because their fingerprints include the specific finding set.

Reporting it separately prevents a blended hit-rate metric from masking a fall in the explanation rate that actually matters.

---

# 12. Caching Rules

| Rule | Rationale |
|------|-----------|
| Only validated responses are cached | The cache accepts `ValidatedResponse` only |
| Keys are content-derived, never tenant-derived | Enables cross-tenant reuse |
| Cached output contains no customer data | Makes cross-tenant reuse safe |
| Prompt version is part of the key | Promotion and rollback invalidate naturally |
| Knowledge Base version is inside the fingerprint | Pinned retrieval has a caching consequence |
| Model is not in the key | Grounding is a hard gate; fragmentation is wasteful |
| Two-tier lookup | The cheap key avoids three database reads |
| The cheap key includes every variance-driving field | Not a weaker guarantee, a cheaper one |
| Knowledge Base projections have no TTL | Published versions are immutable |
| `insufficient_context` is not cached | Would make a transient decline permanent |
| Contexts are never cached | They contain pre-redaction customer data |
| Response TTL slides on access | Value follows usage |
| Persisted output survives cache loss | A flush does not regenerate existing resources |
| Explanation hit rate is the health metric | The leading indicator of cost regression |
| Summary hit rate reported separately | Prevents a blended metric masking a fall |

---

# 13. Summary

Caching is what makes InspectWP's AI layer affordable, and immutability is what makes the caching safe. `ADR-010` freezes completed scans and evidence, `../04_API/knowledge_base.md` §10.3 freezes published article versions, and `PROMPTS.md` §4.3 freezes prompt versions — so AI output derived from those inputs is itself immutable and a cached response can never be stale-but-wrong.

Keys are derived entirely from content, with no tenant component. That is the design's central choice: an explanation generated for one customer's missing HSTS header serves every other customer's identical finding, which reduces the marginal cost of the thousandth such website to zero. It is safe because the cached value contains nothing customer-specific — `CONTEXT_ENGINE.md` §4.3 excludes identifiers and names, and `PRIVACY.md` §5 redacts domains, leaving a sentence about a class of security issue.

That single property has a consequence elsewhere in the architecture. `MODEL_SELECTION.md` §6.2 declines to give Premium customers better models in Phase 1 partly because tenant-dependent output would split the cache and destroy the reuse. The cost model and the routing decision are coupled through the cache key.

A two-tier lookup handles the awkwardness that the response key requires an assembled context while assembling a context costs three database reads. A cheap key built from the finding row alone catches the common case; the full fingerprint is used for exactness and for the write. And the response cache stays small as the platform grows, because it is bounded by the number of distinct rule, version, and evidence combinations rather than by how many websites are scanned.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `PROMPTS.md`
- `MODEL_SELECTION.md`
- `TOKEN_MANAGEMENT.md`
- `COST_OPTIMIZATION.md`
- `HALLUCINATION_PREVENTION.md`
- `PRIVACY.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/knowledge_base.md`
- `../04_API/findings.md`
- `../04_API/scans.md`
- `../04_API/reports.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/STATE_MANAGEMENT.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Caching specification |
