# InspectWP - AI Summaries

**Project:** InspectWP  
**Document:** AI Summary Catalog  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document catalogs every summary the AI layer produces: its audience, its inputs, its output schema, where it appears, and which phase it belongs to.

`../00_OVERVIEW/02_ROADMAP.md` Phase 1 lists four AI features — issue explanation, remediation summary, report summary, and security score explanation. This document specifies them concretely and separates them from the later summary types the roadmap places in Phase 2 and beyond.

The organizing principle is that each summary has exactly one reader. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires reports understandable by both developers and non-technical users, and `../04_API/reports.md` §6.2 achieves that by producing different documents rather than one compromise. Summaries follow the same rule: a summary written for two audiences serves neither.

---

# 2. Scope

## In Scope

- The Phase 1 summary catalog with schemas
- Finding explanation
- Scan summary
- Executive summary
- Risk narrative
- Score explanation
- Finding grouping
- Phase 2 and later summaries, clearly separated

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Prompt text | `PROMPTS.md` |
| Context inputs | `CONTEXT_ENGINE.md` |
| Validation | `HALLUCINATION_PREVENTION.md` |
| Report assembly | `REPORT_GENERATION.md` |
| Priority computation | `RISK_PRIORITIZATION.md` |
| Presentation | `../05_FRONTEND/FINDINGS_PAGE.md`, `REPORT_PAGE.md` |

---

# 3. Catalog

| Summary | Audience | Capability | Phase | Surface |
|---------|----------|------------|:-----:|---------|
| Finding explanation | Developer | `finding_explanation` | 1 | `../04_API/findings.md` §7.3 |
| Priority rationale | Developer | `finding_explanation` | 1 | Same |
| Executive summary | Business stakeholder | `scan_summary` | 1 | `../04_API/scans.md` §12.3 |
| Risk narrative | Technical reviewer | `scan_summary` | 1 | Same |
| Recommended priorities | Either | `scan_summary` | 1 | Same |
| Score explanation | Either | `scan_summary` | 1 | Within the risk narrative |
| Finding grouping | Developer | `finding_grouping` | 1 | Scan and report views |
| Business impact narrative | Business stakeholder | `report_narrative` | 1 | `REPORT_GENERATION.md` §6 |
| Verification narrative | Either | `report_narrative` | 1 | `REPORT_GENERATION.md` §8 |
| Website summary | Either | — | 2 | §10.1 |
| Trend summary | Business stakeholder | — | 2 | §10.2 |
| Portfolio summary | Agency | — | 2 | §10.3 |
| Daily digest | Either | — | 2 | §10.4 |

Everything at Phase 1 is implemented. Everything at Phase 2 is specified in §10 as a design commitment and is not built.

---

# 4. Finding Explanation

## 4.1 Audience and Purpose

A WordPress developer or site administrator who must fix the finding. Competent, not a security specialist.

## 4.2 Schema

```python
class FindingExplanationSchema(BaseModel):
    plain_language: str = Field(min_length=40, max_length=600)
    priority_rationale: str = Field(min_length=20, max_length=300)
    insufficient_context: bool = False
```

## 4.3 Example

```json
{
  "plain_language": "A configuration file on your website is readable by anyone on the internet. Files like this normally hold your database password and other application secrets, so you should assume those values are already known. The file needs to be blocked from public access, and every credential it contained should be changed.",
  "priority_rationale": "This is the highest-priority item in this scan because it can lead directly to full database access and requires no technical skill to exploit once someone finds it.",
  "insufficient_context": false
}
```

## 4.4 It Does Not Restate Remediation

`PROMPTS.md` §5.7 instructs against it and `CONTEXT_ENGINE.md` §4.4 withholds the steps entirely.

`../05_FRONTEND/FINDINGS_PAGE.md` §8 renders the Knowledge Base remediation directly, and a user reading the same advice twice in slightly different words is receiving noise. The explanation may allude to the fix — "the file needs to be blocked" — without reproducing the procedure.

## 4.5 Hedging Follows Detection Confidence

| Confidence | Register |
|------------|----------|
| `high` | Direct — "the file is publicly accessible" |
| `medium` | Qualified — "the server appears to be running" |
| `low` | Uncertain — "this may indicate" |

`HALLUCINATION_PREVENTION.md` §8.2 makes this a supplied property rather than a self-assessment. Confidence belongs to the scanner, per `../02_SCANNER/RULE_ENGINE.md` §16.

## 4.6 Volume Drives Its Design

Finding explanation is the highest-volume capability by call count: one per distinct finding per scan.

That is why its context budget is the smallest at 1,200 tokens (`CONTEXT_ENGINE.md` §11.2), why it routes to the smallest capable model (`MODEL_SELECTION.md` §5), and why its cache hit rate matters most (`CACHING.md` §6). The explanation for `HDR-001` at Knowledge Base version 1.2.0 with `http_header_absent` evidence is identical for every website that has it.

---

# 5. Scan Summary

## 5.1 One Capability, Three Outputs

```python
class ScanSummarySchema(BaseModel):
    executive_summary: str = Field(min_length=100, max_length=800)
    risk_narrative: str = Field(min_length=100, max_length=1200)
    recommended_priorities: list[str] = Field(min_length=1, max_length=5)
    insufficient_context: bool = False

    @field_validator("recommended_priorities")
    def bound_items(cls, v):
        for item in v:
            if not 20 <= len(item) <= 200:
                raise ValueError("each priority must be 20-200 characters")
        return v
```

Three outputs from one call rather than three calls, because all three derive from the same context and a single generation is one third the cost and latency.

## 5.2 Executive Summary

**Audience:** a business stakeholder who will not read the findings list.

```
This website has strong transport security but is missing several browser
protection headers. One critical issue requires immediate attention: an
environment configuration file is publicly accessible and may expose
database credentials.
```

Two to four sentences. Names the strongest area and the most urgent problem, and nothing else. `../04_API/reports.md` §6.2 excludes technical detail from executive output, and the summary respects that even where it appears alongside technical content.

## 5.3 Risk Narrative

**Audience:** a technical reviewer.

```
The exposed environment file is the most urgent problem, as it can disclose
credentials that grant direct access to the site's database. The missing
Content-Security-Policy header increases exposure to cross-site scripting,
and cookies lacking the Secure attribute may be transmitted over
unencrypted connections. Transport security is well configured, with
TLS 1.3 and a valid certificate.
```

Longer, ordered by risk, and explains *why* each item matters rather than restating what it is.

Note the cross-site scripting mention. `HALLUCINATION_PREVENTION.md` §6.6 rejects vulnerability classes outside the findings — but `context.finding_vocabulary` includes terms present in the supplied Knowledge Base articles, and the CSP article legitimately references cross-site scripting as the risk CSP mitigates. The check passes because the term was grounded.

## 5.4 Recommended Priorities

```json
[
  "Remove or block public access to the exposed environment file, then rotate every credential it contained",
  "Add a Content-Security-Policy header to reduce cross-site scripting exposure",
  "Set the Secure and SameSite attributes on session cookies"
]
```

One to five items, ordered.

The order comes from the deterministic priority computation in `RISK_PRIORITIZATION.md` §5, supplied in the context. The AI phrases the items; it does not rank them. `RISK_PRIORITIZATION.md` §9 explains why ranking must stay deterministic.

## 5.5 Score Explanation Lives in the Risk Narrative

`../00_OVERVIEW/02_ROADMAP.md` Phase 1 lists "AI Security Score Explanation" as a feature. It is not a separate field.

`../04_API/scans.md` §12.5 supplies category scores with their weights, and `CONTEXT_ENGINE.md` §5.3 passes them through. The risk narrative uses them to explain the score in the course of explaining the risk — "transport security is well configured" is the score explanation for a 100-scoring SSL category at 25% weight.

A separate `score_explanation` field would produce a paragraph restating the same category breakdown the narrative already covers, which `../00_OVERVIEW/00_PROJECT_VISION.md` §9's call for minimal distraction argues against.

## 5.6 Truncation Changes the Wording

`CONTEXT_ENGINE.md` §5.5 caps findings at 25 with a `findings_omitted` record, and `HALLUCINATION_PREVENTION.md` §6.9 rejects generalizations over a truncated context.

A summary on a truncated context says "the most significant issues include" rather than "all findings relate to". The `findings_omitted` counts let it be accurate about scope: "68 findings were identified; the most significant are summarized below."

---

# 6. Finding Grouping

## 6.1 Purpose

`../03_DATABASE/knowledge_base.md` §9 permits grouped recommendations, and `../05_FRONTEND/DASHBOARD.md` §11 shows the value: one remediation frequently fixes several findings.

## 6.2 Schema

```python
class FindingGroupingSchema(BaseModel):
    groups: list[FindingGroup] = Field(min_length=1, max_length=6)
    ungrouped_rule_ids: list[str] = Field(default_factory=list)
    insufficient_context: bool = False


class FindingGroup(BaseModel):
    name: str = Field(min_length=5, max_length=60)
    rationale: str = Field(min_length=20, max_length=200)
    rule_ids: list[str] = Field(min_length=2)
```

## 6.3 Example

```json
{
  "groups": [
    {
      "name": "Browser protection headers",
      "rationale": "All three are response headers added in the same server configuration block, so they can be fixed together.",
      "rule_ids": ["HDR-001", "HDR-002", "HDR-003"]
    },
    {
      "name": "Cookie attributes",
      "rationale": "Both relate to attributes set where session cookies are issued.",
      "rule_ids": ["COK-001", "COK-003"]
    }
  ],
  "ungrouped_rule_ids": ["FIL-006", "WP-003"]
}
```

## 6.4 Every Rule Identifier Must Appear Exactly Once

Validation checks that the union of `rule_ids` and `ungrouped_rule_ids` equals the supplied set, with no duplicates and no additions.

`HALLUCINATION_PREVENTION.md` §6.3 rejects unsupplied identifiers, and this capability needs the stronger completeness check: a grouping that silently dropped a critical finding would present an incomplete remediation plan as a complete one.

## 6.5 It Runs Only Above Eight Findings

`AI_ARCHITECTURE.md` §5.4 sets the threshold. Below it, a severity-ordered list reads better than an imposed hierarchy, and the token spend is unjustified.

## 6.6 Groupings Reflect Curated Relationships

`CONTEXT_ENGINE.md` §7.3 supplies `related_checks` from the Knowledge Base, per `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §16.

The model proposes group names and rationales; the relationships come from reviewed article metadata. A grouping derived purely from the model's sense of similarity would occasionally combine findings whose remediations are unrelated, which is worse than no grouping — it would suggest a single fix where two are needed.

---

# 7. Business Impact Narrative

## 7.1 Audience and Purpose

A business stakeholder reading an Executive report. Answers "what does this cost us if we ignore it?"

## 7.2 Schema

```python
class BusinessImpactSchema(BaseModel):
    overall_risk_statement: str = Field(min_length=100, max_length=600)
    business_impacts: list[str] = Field(min_length=1, max_length=5)
    recommended_actions: list[str] = Field(min_length=1, max_length=5)
    insufficient_context: bool = False
```

## 7.3 Example

```json
{
  "overall_risk_statement": "This website carries one critical and three high-severity issues. The most serious allows public access to stored credentials, which could give an attacker direct access to customer data held in the site's database.",
  "business_impacts": [
    "Potential unauthorized access to customer data held in the site database",
    "Possible fraudulent use of third-party services billed to the business",
    "Increased exposure to session hijacking for visitors on public networks"
  ],
  "recommended_actions": [
    "Treat the exposed configuration file as an incident: block access and rotate all credentials",
    "Schedule server configuration work to add the missing browser protection headers",
    "Re-run a verification scan once changes are deployed"
  ]
}
```

## 7.4 Every Impact Traces to a Knowledge Base Field

`business_impacts` entries derive from `business_impact` on the supplied articles, which `CONTEXT_ENGINE.md` §6.1 supplies per top finding for the executive report type.

`HALLUCINATION_PREVENTION.md` §6.6 rejects claims outside the supplied context, so an impact naming regulatory penalties would fail unless the article's `compliance_impact` mentioned them. `../04_API/knowledge_base.md` §7.1 carries that field, and `KNOWLEDGE_BASE_USAGE.md` §5.2 withholds it from Phase 1 AI context — so compliance claims are not generated in Phase 1 at all.

## 7.5 It Names No Rule Identifiers

An executive summary containing `FIL-006` is speaking to the wrong reader.

`../04_API/reports.md` §6.2 excludes technical detail from Executive reports, and the schema's length bounds plus the prompt's audience statement in `PROMPTS.md` §5.6 keep the register right. Identifiers appear in the Technical report, where they are useful.

---

# 8. Verification Narrative

## 8.1 Audience and Purpose

Whoever requested the verification. Answers "did the fix work, and what else changed?"

## 8.2 Schema

```python
class VerificationNarrativeSchema(BaseModel):
    outcome_statement: str = Field(min_length=60, max_length=500)
    regression_note: str | None = Field(default=None, max_length=400)
    next_step: str = Field(min_length=20, max_length=250)
    insufficient_context: bool = False
```

## 8.3 Example

```json
{
  "outcome_statement": "Two of the issues from the previous scan have been resolved, including the missing Secure cookie attribute. The security score improved from 79 to 82. One critical issue remains open and has now been present across four consecutive scans.",
  "regression_note": "Two new high-severity issues appeared since the previous scan: an insecure CORS configuration and an enabled TRACE method. Both relate to server configuration and may have been introduced by a recent deployment.",
  "next_step": "Address the remaining critical environment file exposure, then investigate whether the recent server configuration change introduced the two new issues."
}
```

## 8.4 `regression_note` Is Null When Nothing Regressed

The field exists so a regression is stated prominently rather than buried in a general narrative.

`../04_API/scans.md` §11.4 distinguishes `introduced` from `reappeared` because a reappearance means a fix was undone — usually a deployment or process problem rather than an unknown weakness. `CONTEXT_ENGINE.md` §6.3 preserves both groups, and this field is where the narrative surfaces them.

## 8.5 Comparison Groups Are Given, Not Derived

`../04_API/scans.md` §11 computes the four groups server-side, and `../04_API/reports.md` §6.3 notes that one implementation guarantees the report and the dashboard agree.

The narrative describes groups it is handed. A model classifying findings into resolved, introduced, reappeared, and persisting would produce a report that could disagree with the comparison view showing the same scan.

---

# 9. Where Summaries Appear

| Summary | API | Frontend | Report |
|---------|-----|----------|--------|
| Finding explanation | `GET /findings/{id}/guidance` | Guidance drawer, below Knowledge Base | Technical |
| Priority rationale | Same | Same | Technical |
| Executive summary | `GET /scans/{id}/summary` | Scan detail | All three |
| Risk narrative | Same | Scan detail | Technical, Executive |
| Recommended priorities | Same | Scan detail | All three |
| Finding grouping | Same | Scan detail, report | Technical |
| Business impact | Report generation | Report viewer | Executive |
| Verification narrative | Report generation | Report viewer | Verification |

## 9.1 Presentation Rules Apply Everywhere

| Rule | Source |
|------|--------|
| Marked as AI-generated | `../05_FRONTEND/FINDINGS_PAGE.md` §9.2 |
| Model attributed | `../04_API/scans.md` §12.4 |
| Placed below authoritative content | `../05_FRONTEND/FINDINGS_PAGE.md` §9.2 |
| Omitted silently when unavailable in the app | `../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 |
| Absence explained on reports | `../05_FRONTEND/REPORT_PAGE.md` §8.4 |

The last two differ deliberately. In the application, a missing AI section costs the user nothing factual and an error would be noise. In a report, a missing section means a delivered artifact lacks something its author intended to include, which is worth stating.

---

# 10. Phase 2 and Later Summaries

**None of the following is implemented.** They are specified as design commitments so that the Phase 1 architecture does not need reshaping.

## 10.1 Website Summary — Phase 2

**Audience:** either. **Scope:** one website across its scan history.

```python
class WebsiteSummarySchema(BaseModel):
    posture_statement: str
    persistent_issues: list[str]
    improvement_note: str | None
    insufficient_context: bool = False
```

Requires trend context across scans, which `CONTEXT_ENGINE.md` does not build in Phase 1. `../00_OVERVIEW/02_ROADMAP.md` Phase 2 lists AI Trend Analysis.

## 10.2 Trend Summary — Phase 2

**Audience:** business stakeholder. **Scope:** score and finding trajectory over a period.

Needs the time-series context that `../04_API/projects.md` §10.3 already provides through `score_timeline`. The deterministic trend calculation stays in `RISK_PRIORITIZATION.md` §8; the AI narrates it.

## 10.3 Portfolio Summary — Phase 2

**Audience:** agency. **Scope:** every website in a project.

The most valuable of the four for the primary audience in `../00_OVERVIEW/01_PRD.md` §5. `../04_API/projects.md` §10.3 already returns `top_rules` with occurrence counts, which is the grounding a cross-portfolio summary needs.

Deferred to Phase 2 because it requires multi-website context assembly and a token budget substantially larger than any Phase 1 capability.

## 10.4 Daily Digest — Phase 2

**Audience:** either. **Scope:** activity across a day.

Depends on the notification subsystem, which `../04_API/profile.md` §3.2 stores preferences for in Phase 1 and delivers in Phase 2.

## 10.5 What Phase 1 Deliberately Excludes

| Excluded | Reason |
|----------|--------|
| Interactive chat | Phase 5 per `../00_OVERVIEW/02_ROADMAP.md`; needs a different validation model |
| Predictive risk | Phase 5; not grounded in observed data |
| Configuration generation | Phase 5; the Knowledge Base supplies configuration |
| Compliance narrative | Phase 3; requires framework mappings not in AI context |
| Root cause analysis | Phase 4 per `../03_DATABASE/finding_instances.md` §18 |

`FUTURE_AGENTS.md` specifies the later phases.

---

# 11. Summary Rules

| Rule | Rationale |
|------|-----------|
| Each summary has exactly one audience | A summary for two readers serves neither |
| Three scan outputs from one call | Same context; one third the cost and latency |
| Finding explanation never restates remediation | The interface renders it directly |
| Hedging follows detection confidence | Confidence belongs to the scanner |
| Priority order is supplied, not ranked by AI | Ranking stays deterministic |
| Score explanation lives in the risk narrative | A separate field would duplicate it |
| Truncated context changes the wording | Generalization over omissions is false |
| Grouping validates completeness | A dropped finding implies a complete plan that is not |
| Grouping uses curated relationships | Model-guessed similarity can merge unrelated fixes |
| Grouping runs only above eight findings | Below that a flat list is clearer |
| Executive output names no rule identifiers | Wrong register for the reader |
| No compliance claims in Phase 1 | The mapping fields are not supplied |
| Comparison groups are given, not derived | The report must agree with the dashboard |
| All summaries marked and attributed | Readers did not choose the tool |
| Absence silent in the app, explained in reports | A delivered artifact is different |
| Phase 2 summaries specified, not built | Avoids reshaping the architecture later |

---

# 12. Summary

InspectWP produces eight AI summaries in Phase 1, and every one has exactly one reader. That constraint comes from `../04_API/reports.md` §6.2's decision to produce different report types rather than one compromise, and it applies at the summary level for the same reason: an executive summary containing rule identifiers is speaking to the wrong person, and a developer explanation written to reassure a stakeholder is not actionable.

The scan summary produces three outputs from one call — executive summary, risk narrative, and recommended priorities — because all three derive from the same context and three separate calls would triple both cost and latency for no benefit. The score explanation that `../00_OVERVIEW/02_ROADMAP.md` lists as a Phase 1 feature is deliberately not a fourth field: the category scores and weights supplied in context let the risk narrative explain the score while explaining the risk, and a separate field would restate the same breakdown.

Two capabilities are careful about ordering they do not own. Recommended priorities are phrased by the AI but ranked by the deterministic computation in `RISK_PRIORITIZATION.md` §5, and verification narratives describe comparison groups computed server-side by `../04_API/scans.md` §11 — because a model classifying findings into resolved, introduced, reappeared, and persisting could produce a report that disagreed with the dashboard showing the same scan.

Finding explanation is the highest-volume capability and its design follows from that: the smallest context budget, the smallest capable model, and the cache hit rate that matters most. The explanation for a missing HSTS header at a given Knowledge Base version is identical for every website that has it, which is what makes the cost model in `COST_OPTIMIZATION.md` work at all.

---

# 13. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `PROMPTS.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `HALLUCINATION_PREVENTION.md`
- `RISK_PRIORITIZATION.md`
- `REPORT_GENERATION.md`
- `MODEL_SELECTION.md`
- `CACHING.md`
- `FUTURE_AGENTS.md`
- `../00_OVERVIEW/01_PRD.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../04_API/projects.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../03_DATABASE/knowledge_base.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Summary Catalog |
