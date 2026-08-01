# InspectWP - Knowledge Base Usage

**Project:** InspectWP  
**Document:** Knowledge Base Usage by the AI Layer  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how the AI layer consumes the Security Knowledge Base.

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §11 states the relationship directly: the Knowledge Base should provide structured context to AI, and doing so improves AI accuracy. `../03_DATABASE/knowledge_base.md` §9 goes further and makes it the primary source of truth for AI-generated content, with an explicit prohibition — AI must not invent remediation that contradicts the Knowledge Base.

That relationship is the foundation of the entire grounding strategy. The AI is not asked what a missing HSTS header means; it is given the authoritative answer and asked to restate it for a particular reader. Every other control in `HALLUCINATION_PREVENTION.md` depends on there being an authoritative answer to compare against, and the Knowledge Base is where it lives.

One property makes this work over time: articles are versioned, and findings pin the version they were detected under.

---

# 2. Scope

## In Scope

- Article retrieval for AI context
- Version pinning and why it is non-negotiable
- Which fields are injected and which are withheld
- Citation and attribution
- The constraints the Knowledge Base places on AI output
- Caching of articles for AI use
- Article quality as an AI input

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Article content standards and authoring | `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` |
| Article versioning rules and publishing workflow | `../03_DATABASE/knowledge_base.md` |
| Knowledge Base API endpoints | `../04_API/knowledge_base.md` |
| Context assembly around the article | `CONTEXT_ENGINE.md` |
| Output validation | `HALLUCINATION_PREVENTION.md` |
| Cache mechanics | `CACHING.md` |

---

# 3. The Relationship

## 3.1 Division of Responsibility

```
Scanner            detects           →  a finding exists
Knowledge Base     explains          →  what it means, why, how to fix
AI                 restates          →  for this reader, in plain language
```

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §1 puts it as: the scanner only detects security issues, and the Knowledge Base explains. The AI adds a third layer that changes the register of the explanation without changing its content.

## 3.2 The AI Is a Reader, Not an Author

`ADR-008` separates detection from documentation so that documentation can evolve independently. `ADR-009` has findings reference Knowledge Base entries rather than duplicating them.

The AI participates as a consumer of that separation. It reads an article and produces derived text; it never writes to the Knowledge Base, and Phase 1 has no AI-assisted authoring capability. `../03_DATABASE/knowledge_base.md` §16 places AI-assisted article generation in Phase 4, and `FUTURE_AGENTS.md` §7 keeps it clearly separated.

## 3.3 Why This Ordering Beats Asking the Model Directly

A frontier model knows what HSTS is. It could produce a competent explanation of a missing HSTS header with no Knowledge Base at all.

Three reasons InspectWP does not work that way.

**Consistency.** Two users with the same finding must receive the same guidance. A model asked the same question twice produces two answers, and a user comparing two websites would see different advice for an identical issue.

**Accountability.** `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §10 requires authoritative references and forbids relying on unofficial blogs where an official source exists. An article is reviewed and cites RFCs and OWASP; a model's recollection cites nothing.

**Correctability.** When guidance is wrong, `../03_DATABASE/knowledge_base.md` §12 provides a publishing workflow to fix it. There is no equivalent mechanism for correcting a model's training data.

---

# 4. Retrieval

## 4.1 Retrieval Is by Pinned Version

```python
class KnowledgeBaseRetriever:
    async def for_finding(self, finding: Finding) -> KnowledgeBaseArticle:
        return await self.repository.get_version(
            knowledge_base_id=finding.knowledge_base_id,
            version=finding.knowledge_base_version,     # pinned, not current
        )
```

`../03_DATABASE/finding_instances.md` §4 stores both the Knowledge Base identifier and the version on every finding, and `../03_DATABASE/DATABASE_SCHEMA.md` §17 explains why: it guarantees historical accuracy if recommendations change later.

## 4.2 The Pinned Version Is Non-Negotiable

Retrieving the current version would break three guarantees at once.

**Report reproducibility.** `../04_API/reports.md` §10.4 promises that a report regenerated years later contains the original findings with the original guidance, and `../03_DATABASE/DATABASE_SCHEMA.md` §17 warns explicitly against regenerating historical findings using current Knowledge Base data. An AI narrative derived from a newer article would make a regenerated report differ from the original in exactly the way that promise forbids.

**Cache correctness.** `CACHING.md` §4 includes the Knowledge Base version in the cache key. Retrieving current-version content under a key that names an older version would serve mismatched content indefinitely.

**Grounding attribution.** `HALLUCINATION_PREVENTION.md` §11.4 logs the Knowledge Base version on every failure so a case can be reproduced. A version that does not correspond to what the model was actually given makes that log misleading.

## 4.3 Retrieval Failure

```
Article version not found
        │
        ▼
Log knowledge_base_version_not_found  ·  a platform data defect
        │
        ▼
Abort the AI job  ·  record ai_status
```

`../04_API/findings.md` §7.7 registers this error and notes it should never occur — `../03_DATABASE/DATABASE_SCHEMA.md` §22 retains versions permanently.

The job aborts rather than falling back to the current version. A silent substitution would produce a narrative attributed to a version that did not generate it, which is worse than no narrative.

## 4.4 A Missing Mapping Is a Data Defect

`../02_SCANNER/SCANNER_MODULES.md` §23 requires every rule to map to exactly one Knowledge Base entry, and `../04_API/findings.md` §7.7 registers `knowledge_base_mapping_missing` as a `500`-class platform defect.

If it occurs, the AI job aborts and the defect is logged loudly. The AI must not compensate by explaining a finding from the rule identifier alone — that would be ungrounded generation of exactly the kind §3.3 rejects.

---

# 5. Field Injection

## 5.1 Fields Supplied to the AI

| Field | Purpose |
|-------|---------|
| `knowledge_base_id` | Identifier the output may reference |
| `version` | Recorded for attribution |
| `summary` | One-paragraph statement of the issue |
| `technical_explanation` | The substance to restate |
| `common_causes` | Lets an explanation suggest a likely cause |
| `business_impact` | Source for business-facing narrative |
| `technical_impact` | Source for developer-facing narrative |
| `remediation_summary` | One sentence, so the fix can be alluded to |
| `severity` | Cross-check against the finding's severity |

## 5.2 Fields Withheld

| Withheld | Reason |
|----------|--------|
| `remediation.steps` | `CONTEXT_ENGINE.md` §4.4 — supplying invites restating |
| `remediation.hosting_guides` | Environment-specific configuration; rendered directly |
| `remediation.common_mistakes` | Rendered directly; a warning must not be paraphrased |
| `verification` | Rendered directly |
| `references` | Citations are rendered from the article, never generated |
| `compliance_mappings` | Phase 1 AI has no compliance narrative |
| `detection_logic_summary` | Describes the scanner; not the reader's concern |
| `related_checks` | Supplied only to the grouping capability |

## 5.3 Withholding `common_mistakes` Is Deliberate

`../04_API/knowledge_base.md` §7.3 notes that a warning is frequently more valuable than the instruction it accompanies — the HSTS example there observes that `includeSubDomains` applied to an HTTP-only subdomain makes it unreachable.

That warning is precise, and its precision is the value. A paraphrase that softened "makes it unreachable" into "may cause issues" would strip out the part a user needs. `../05_FRONTEND/FINDINGS_PAGE.md` §8.6 renders it verbatim with warning treatment, and the AI is not given the opportunity to restate it.

## 5.4 Withholding `references` Preserves Attribution

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §10 requires authoritative sources and `../04_API/knowledge_base.md` §7.4 restricts them to a permitted set with a `source` label.

References are rendered directly from the article. Supplying them to a model risks a reference appearing in narrative in a slightly altered form — a wrong RFC number, a plausible but incorrect OWASP category — and `HALLUCINATION_PREVENTION.md` §6.3 would then have to distinguish a legitimate citation from a corrupted one.

Not supplying them means any URL or RFC number in output is fabricated and can be rejected unconditionally, which is the same clean property that makes the CVE check in `HALLUCINATION_PREVENTION.md` §4.4 decisive.

## 5.5 `severity` Is Supplied for Cross-Checking

The article's `severity` and the finding's `severity` should agree, since `../03_DATABASE/finding_instances.md` §11 snapshots severity from the rule at detection.

They can legitimately differ if the rule's default severity changed after the finding was detected. Supplying both lets the context builder detect the divergence and use the finding's value — the historically accurate one — while logging the mismatch for review.

---

# 6. Citation and Attribution

## 6.1 What Is Recorded

Every AI output derived from an article records:

```json
{
  "ai_explanation": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "generated_at": "2026-07-31T11:42:55Z",
    "knowledge_base_id": "KB-FIL-006",
    "knowledge_base_version": "1.0.0",
    "prompt_version": 1,
    "plain_language": "…",
    "priority_rationale": "…"
  }
}
```

## 6.2 Why the Version Is Recorded on the Output

A question about why an explanation said something is answerable by reading the article it was derived from — provided the exact version is known.

Without it, an explanation generated from version 1.0.0 and read after 1.2.0 was published would appear to contradict the article a reviewer opens, and the contradiction would be indistinguishable from a hallucination.

## 6.3 The Interface Shows the Source

`../05_FRONTEND/FINDINGS_PAGE.md` §9.1 renders the AI explanation beneath the Knowledge Base content and labels it as a summary of it. `../05_FRONTEND/FINDINGS_PAGE.md` §8.4 shows a notice when the pinned version is not current, with a `change_summary` from `../04_API/knowledge_base.md` §8.3.

So a user reading an older explanation sees both that a newer article exists and what changed in it. That is the honest presentation of version pinning: the guidance shown is what was recorded, and the user is told a revision exists rather than being silently switched to it.

## 6.4 The AI Never Generates a Citation

Output contains no URLs, no RFC numbers, no OWASP category strings, and no CWE identifiers beyond those supplied.

`HALLUCINATION_PREVENTION.md` §6.3 rejects unsupplied identifiers, and §5.4 above explains why references are withheld entirely. Citations belong to the article and are rendered from it.

---

# 7. Constraints the Knowledge Base Imposes

## 7.1 The Non-Contradiction Rule

`../03_DATABASE/knowledge_base.md` §9 states it: AI must not invent remediation that contradicts the Knowledge Base.

`PROMPTS.md` §5.1 constraint 4 instructs the model accordingly, and `HALLUCINATION_PREVENTION.md` §6.8 validates it — configuration directives, header names, and file paths in output must appear in the supplied article.

## 7.2 Why Contradiction Is Worse Than Fabrication

An invented CVE is obviously wrong once checked. A contradictory remediation is subtly wrong and may be acted upon.

If the article recommends `max-age=31536000` and the AI narrative suggests a shorter value, a user may apply the shorter one. The result is a partially effective fix, a verification scan that still reports the finding, and a user who followed the product's own advice and got the wrong outcome.

The article's recommendation is reviewed; the model's is not. Non-contradiction is what keeps the reviewed one authoritative.

## 7.3 Article Quality Bounds AI Quality

The AI cannot produce a good explanation from a thin article.

An article with a two-sentence `technical_explanation` and an empty `business_impact` gives the model almost nothing to restate, and the most likely outcomes are `insufficient_context` — the correct behaviour, per `HALLUCINATION_PREVENTION.md` §7 — or padding, which validation may or may not catch.

`HALLUCINATION_PREVENTION.md` §7.3 makes a rising `insufficient_context` rate a context-quality signal, and in practice it most often points at a specific article rather than at the prompt.

## 7.4 Article Quality Requirements for AI Suitability

| Field | Minimum for AI Use |
|-------|--------------------|
| `summary` | One complete paragraph |
| `technical_explanation` | Two or more paragraphs explaining mechanism and risk |
| `business_impact` | One paragraph in non-technical language |
| `technical_impact` | One paragraph |
| `common_causes` | Two or more entries |
| `remediation_summary` | One complete sentence |

`../03_DATABASE/knowledge_base.md` §11 makes summary, technical explanation, and remediation required for publication. These are the additional thresholds for an article to produce useful AI output, checked as part of the publishing review in `../04_API/knowledge_base.md` §10.3.

An article below them is publishable and usable in the interface; its AI capability simply declines more often.

---

# 8. Multi-Article Context

## 8.1 Where Several Articles Are Needed

| Capability | Articles |
|------------|----------|
| Finding explanation | One |
| Scan summary | One `business_impact` sentence per included finding |
| Report narrative — executive | One `business_impact` per top finding |
| Finding grouping | `remediation_summary` and `related_checks` per finding |

## 8.2 Only Compressed Fields Are Used

`CONTEXT_ENGINE.md` §5.2 supplies six finding fields plus a one-sentence business impact.

A scan summary for fourteen findings given fourteen full articles would consume tens of thousands of tokens for detail the summary does not use, and would push the capability onto a large model — inverting the routing in `MODEL_SELECTION.md` §5.

## 8.3 `related_checks` Comes From the Article

`../03_DATABASE/knowledge_base.md` §4 stores related checks per article, and `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §16 explains their purpose: helping users improve overall security by seeing what is connected.

`CONTEXT_ENGINE.md` §7.3 supplies them to the grouping capability so groupings follow curated relationships rather than the model's guess about what looks similar. The model proposes names for groups; the relationships are given to it.

---

# 9. Caching

## 9.1 Articles Are Cached Aggressively

`../03_DATABASE/knowledge_base.md` §15 notes that articles change infrequently, that frequently accessed entries should be cached, and that reports should avoid repeated queries for identical articles. `../04_API/knowledge_base.md` §9 grants specific versions an `immutable` cache directive.

| Cached | TTL |
|--------|-----|
| Article at a specific version | Indefinite |
| AI-projected article fields | Indefinite |
| Current-version pointer | 1 hour |

## 9.2 A Published Version Is Immutable

`../04_API/knowledge_base.md` §10.3 forbids editing a published version — a revision creates a new version.

So an article at a specific version can be cached forever. This is a genuine architectural gift to the AI layer: the most-read grounding input in the system never needs revalidation.

## 9.3 The AI Projection Is Cached Separately

The fields in §5.1, serialized and sanitized, are cached as a unit keyed by `knowledge_base_id` and `version`.

A scan producing fourteen findings across nine distinct rules resolves nine projections, nearly all from cache after the first scan that encountered each rule. `COST_OPTIMIZATION.md` §5 counts this among the largest savings in the AI layer, because grounding assembly rather than inference is where the repeated work would otherwise be.

---

# 10. Knowledge Base Usage Rules

| Rule | Rationale |
|------|-----------|
| Retrieval is always by the pinned version | Report reproducibility, cache correctness, attribution |
| A missing version aborts the job | Silent substitution misattributes the narrative |
| A missing mapping aborts the job | The AI must not explain from a rule identifier alone |
| Only the fields in §5.1 are supplied | Grounding requires a closed set |
| `remediation.steps` withheld | Supplying invites restating |
| `common_mistakes` withheld | Its precision is the value; a paraphrase loses it |
| `references` withheld | Makes any URL in output rejectable unconditionally |
| `severity` supplied for cross-checking | Detects post-detection rule changes |
| Version recorded on every output | Makes a later review answerable |
| The AI never generates a citation | Citations belong to the article |
| Non-contradiction is validated, not just requested | A contradictory fix may be acted upon |
| Article quality bounds AI quality | Thin articles produce declines |
| Only compressed fields for multi-article context | Full articles would force a larger model |
| `related_checks` supplied for grouping | Curated relationships beat model guesses |
| Article versions cached indefinitely | Published versions are immutable |
| AI projections cached separately | Grounding assembly is the repeated work |

---

# 11. Summary

The Knowledge Base is where the AI's grounding lives, and the relationship is deliberately one-directional: the article is authoritative, the AI restates it, and Phase 1 has no path for AI to author or amend Knowledge Base content.

Retrieval is always by the version pinned on the finding, never the current one. That single rule upholds three separate guarantees — a report regenerated in 2028 contains the guidance recorded in 2026, cache keys naming a version actually correspond to the content served, and a grounding failure logged against a version can be reproduced by reading it. `../03_DATABASE/DATABASE_SCHEMA.md` §17 warns explicitly against regenerating historical findings with current Knowledge Base data, and an AI narrative is exactly the kind of derived content that would otherwise drift.

Several fields are withheld rather than supplied, and the reasoning is consistent with `CONTEXT_ENGINE.md` §5.3: a fact not supplied cannot be misstated. `common_mistakes` is withheld because its precision is its value — a paraphrase that softens "makes the subdomain unreachable" into "may cause issues" removes the warning's usefulness. `references` are withheld so that any URL or RFC number appearing in output is fabricated by definition and can be rejected unconditionally, which is the same clean property that makes the CVE check decisive.

The constraint that matters most is non-contradiction. An invented CVE is obviously wrong once checked; a remediation that contradicts the article is subtly wrong and may be applied. If the article specifies a one-year HSTS max-age and the narrative suggests something shorter, a user follows the product's own advice and gets a partially effective fix. The article's recommendation was reviewed and cites authoritative sources; the model's was not — and non-contradiction is what keeps the reviewed one in charge.

---

# 12. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `CONTEXT_ENGINE.md`
- `PROMPTS.md`
- `HALLUCINATION_PREVENTION.md`
- `CACHING.md`
- `COST_OPTIMIZATION.md`
- `MODEL_SELECTION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../02_SCANNER/SCANNER_MODULES.md`
- `../04_API/knowledge_base.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../03_DATABASE/knowledge_base.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 13. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Knowledge Base Usage specification |
