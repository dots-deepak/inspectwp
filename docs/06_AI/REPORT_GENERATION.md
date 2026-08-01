# InspectWP - AI Report Generation

**Project:** InspectWP  
**Document:** AI Contribution to Report Generation  
**Version:** 1.0  
**Status:** Approved  
**Owner:** AI & Reporting Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies what the AI contributes to an InspectWP report, and what it is forbidden from touching.

`../03_DATABASE/reports.md` §10 states the boundary: AI may generate an executive summary, a business risk narrative, prioritized recommendations, and an overall security assessment — and AI content is supplementary and must never alter findings, evidence, severity, or the security score.

A report is the platform's deliverable. `../05_FRONTEND/REPORT_PAGE.md` §1 notes that a downloaded PDF exists outside InspectWP's control and may already have been recorded by whoever received it. AI narrative in that document is read by people who did not choose the tool, cannot ask how a paragraph was produced, and may act on it in front of a client. That raises the standard for grounding above every other AI surface in the product.

---

# 2. Scope

## In Scope

- Where AI narrative appears in each report type
- The generation flow and its position relative to rendering
- Per-report-type narrative
- Recommendation ordering in reports
- Multi-format behaviour
- Failure and regeneration
- Attribution in a delivered document

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Report engine, templates, rendering | `../07_REPORTS/` |
| Report API contract | `../04_API/reports.md` |
| Report presentation in the application | `../05_FRONTEND/REPORT_PAGE.md` |
| Summary schemas | `AI_SUMMARIES.md` |
| Priority computation | `RISK_PRIORITIZATION.md` |
| Validation | `HALLUCINATION_PREVENTION.md` |

---

# 3. AI Sections per Report Type

| Section | Technical | Executive | Verification |
|---------|:---------:|:---------:|:------------:|
| Executive summary | ✔ | ✔ | ✔ |
| Risk narrative | ✔ | ✖ | ✖ |
| Business impact narrative | ✖ | ✔ | ✖ |
| Recommended priorities | ✔ | ✔ | ✔ |
| Finding grouping | ✔ | ✖ | ✖ |
| Verification narrative | ✖ | ✖ | ✔ |
| Per-finding explanation | ✔ | ✖ | ✖ |

## 3.1 What Is Never AI-Generated

| Never Generated | Source |
|-----------------|--------|
| Security score, grade, risk level | Scan Session |
| Severity, CVSS, confidence per finding | Finding Instance |
| Evidence | Finding Instance |
| Remediation steps and hosting guides | Knowledge Base article at pinned version |
| Verification steps | Same |
| References | Same |
| Comparison classification | `GET /scans/{id}/comparison` |
| Statistics — checks run, passed, failed | Scan Session |
| Category scores and weights | Scan summary |

`../03_DATABASE/reports.md` §21 requires every report to be reproducible from its originating Scan Session and Finding Instances. Everything in this table comes from those records directly, and AI narrative sits alongside it rather than replacing any of it.

## 3.2 The Technical Report Carries the Most AI Content and Depends on It Least

A Technical report contains every finding with evidence, Knowledge Base guidance, remediation steps, hosting-specific configuration, verification steps, and references — all rendered from the immutable record.

The AI adds an executive summary at the front, a risk narrative, grouped recommendations, and a plain-language explanation per finding. Remove all of it and the report remains complete and actionable: a developer has everything needed to fix everything found.

That is the correct relationship. `README.md` §11 offers it as the architecture's self-test — switch the AI off and InspectWP remains a complete auditing platform, just a less readable one.

## 3.3 The Executive Report Depends on AI Most

An Executive report is narrative by nature. `../04_API/reports.md` §6.2 excludes evidence and per-finding remediation, leaving overall risk, business impact, priorities, and trend.

Without AI, an Executive report is a score, a severity breakdown, and a list of finding titles. That is thinner, but it is not broken — `../07_REPORTS/EXECUTIVE_REPORT.md` specifies a deterministic fallback composition, and §8 below covers the degraded state.

---

# 4. Generation Flow

## 4.1 Sequence

```
Client                API              Report Worker         AI Worker
  │                    │                     │                   │
  │ POST /scans/{id}/reports                 │                   │
  ├───────────────────►│                     │                   │
  │                    │ create report row   │                   │
  │                    │ status=generating   │                   │
  │                    ├────────────────────►│                   │
  │ 202 Accepted       │                     │                   │
  │◄───────────────────┤                     │                   │
  │                    │                     │                   │
  │                    │      load scan, findings, KB articles    │
  │                    │                     │                   │
  │                    │      AI narrative cached?                │
  │                    │                     ├──────────────────►│
  │                    │                     │  reuse or generate │
  │                    │                     │◄──────────────────┤
  │                    │                     │                   │
  │                    │      render HTML / PDF / JSON            │
  │                    │      compute checksum · store            │
  │                    │      status=completed                    │
  │                    │                     │                   │
  │ GET /reports/{id}  │                     │                   │
  ├───────────────────►│                     │                   │
  │ 200 completed      │                     │                   │
  │◄───────────────────┤                     │                   │
```

## 4.2 AI Narrative Is Resolved Before Rendering, Not During

The report worker obtains all narrative first, then renders. It does not call the AI layer from inside a template.

Three reasons. A template that awaits a provider would hold a partially rendered document open for tens of seconds. A failure mid-render would produce a report with some AI sections and not others. And `../07_REPORTS/PDF_REPORT.md` pagination requires the full content before layout, since text length determines page breaks.

## 4.3 Most Narrative Is Already Cached

`AI_ARCHITECTURE.md` §5.1 generates the scan summary when the scan completes, not when a report is requested.

By the time a user requests a report, the executive summary, risk narrative, and recommended priorities usually exist. `CACHING.md` §6 serves them from cache, and only report-type-specific sections — business impact for Executive, verification narrative for Verification — are generated at report time.

This is why report generation targets 5–15 seconds (`../04_API/reports.md` §7.5) despite involving AI: in the common case it involves no inference at all.

## 4.4 Regeneration Reuses Narrative

`../04_API/reports.md` §10.4 promises that a regenerated report contains identical findings and remediation, because the scan is immutable and Knowledge Base references are version-pinned.

The AI narrative behaves the same way: regeneration reuses the cached narrative rather than generating new text. Two reports from one scan therefore carry identical prose, which is what makes the reproducibility promise in `../05_FRONTEND/REPORT_PAGE.md` §9.2 true of the whole document rather than only its deterministic parts.

The exception is `../04_API/reports.md` §10.5's case: a report generated during a provider outage has `includes_ai_summary: false`, and regeneration may add the narrative. That is an addition to a previously absent section, not a replacement of existing text.

---

# 5. Executive Summary in Reports

## 5.1 Position

First content section, after the cover page and before findings.

`../07_REPORTS/TECHNICAL_REPORT.md` and `../07_REPORTS/EXECUTIVE_REPORT.md` specify layout. `../05_FRONTEND/REPORT_PAGE.md` §8.3 places it above findings as a skippable introduction — a reader can ignore it entirely and lose nothing factual.

## 5.2 Content

From `AI_SUMMARIES.md` §5.2, unchanged between the application and the report. One generation serves both surfaces, so a user who read the summary on screen and then in the PDF sees the same words.

## 5.3 It Is Marked in the Document

```
┌──────────────────────────────────────────────────────────────┐
│  Executive Summary                                            │
│                                                               │
│  This website has strong transport security but is missing      │
│  several browser protection headers. One critical issue        │
│  requires immediate attention: an environment configuration    │
│  file is publicly accessible and may expose database           │
│  credentials.                                                  │
│                                                               │
│  ─────────────────────────────────────────────────────────    │
│  Generated by llama3.1:8b from the findings in this report      │
└──────────────────────────────────────────────────────────────┘
```

`../05_FRONTEND/REPORT_PAGE.md` §8.2 makes the marker and model attribution required in reports, and the reason is specific to a delivered artifact: a reader who did not choose the tool and cannot ask how a paragraph was produced deserves to know which parts were generated.

"from the findings in this report" also states the grounding, which is a claim the reader can check by reading on.

---

# 6. Business Impact Narrative

## 6.1 Executive Reports Only

Schema in `AI_SUMMARIES.md` §7.2. Generated at report time, because the Technical and Verification contexts do not include the per-finding business impact fields it needs.

## 6.2 Layout

```
┌──────────────────────────────────────────────────────────────┐
│  Business Impact                                              │
│                                                               │
│  This website carries one critical and three high-severity      │
│  issues. The most serious allows public access to stored        │
│  credentials, which could give an attacker direct access to     │
│  customer data held in the site's database.                     │
│                                                               │
│  Potential consequences                                        │
│  • Unauthorized access to customer data in the site database    │
│  • Fraudulent use of third-party services billed to the         │
│    business                                                     │
│  • Increased session hijacking exposure for visitors on          │
│    public networks                                              │
│                                                               │
│  Recommended actions                                           │
│  1. Treat the exposed configuration file as an incident:        │
│     block access and rotate all credentials                     │
│  2. Schedule server configuration work for the missing          │
│     browser protection headers                                  │
│  3. Re-run a verification scan once changes are deployed         │
└──────────────────────────────────────────────────────────────┘
```

## 6.3 Every Consequence Traces to a Knowledge Base Field

`AI_SUMMARIES.md` §7.4 grounds each entry in the `business_impact` field of a supplied article, and `HALLUCINATION_PREVENTION.md` §6.6 rejects claims outside the supplied context.

A consequence naming regulatory penalties fails unless the article's `compliance_impact` supports it — and `KNOWLEDGE_BASE_USAGE.md` §5.2 withholds that field from Phase 1 AI context, so compliance claims are not generated at all in Phase 1.

This matters in a report more than anywhere else. An executive reading "this may constitute a GDPR breach" will escalate, and a fabricated compliance claim would be the most damaging thing the AI layer could produce.

## 6.4 No Rule Identifiers

`AI_SUMMARIES.md` §7.5 keeps identifiers out of executive output. An Executive report containing `FIL-006` is speaking to the wrong reader, and `../04_API/reports.md` §6.2 excludes technical detail by design.

---

# 7. Recommendation Ordering

## 7.1 The Order Comes From the Algorithm

`RISK_PRIORITIZATION.md` §5 computes the ranking; the AI phrases each item. `RISK_PRIORITIZATION.md` §9.3 validates that the AI did not reorder.

## 7.2 Why Order Preservation Matters More in a Report

On screen, a user browsing findings can reorder by any sortable column and forms their own view.

In a report, the printed order *is* the recommendation. A client reading a PDF works down the list, and if the AI led with the item it found most interesting to explain rather than the highest-ranked one, the client fixes the wrong thing first — and nothing in the document reveals that the order was altered.

## 7.3 Grouped Recommendations in Technical Reports

`AI_SUMMARIES.md` §6 groups findings by shared remediation. In a Technical report this appears as a work plan:

```
┌──────────────────────────────────────────────────────────────┐
│  Suggested Remediation Sequence                               │
│                                                               │
│  1. Environment file exposure                    Critical      │
│     FIL-006 · about 30 minutes · Medium difficulty              │
│                                                               │
│  2. Browser protection headers                   High           │
│     HDR-001, HDR-002, HDR-003                                  │
│     All three are response headers in the same server           │
│     configuration block and can be fixed together.              │
│     about 20 minutes · Easy                                     │
│                                                               │
│  3. Cookie attributes                            Medium         │
│     COK-001, COK-003                                            │
│     about 15 minutes · Easy                                     │
└──────────────────────────────────────────────────────────────┘
```

Fix times and difficulty come from the Knowledge Base articles (`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §7 and §8), not from the AI. The AI supplies the group name and the one-sentence rationale.

## 7.4 Grouping Completeness Is Validated Before Rendering

`AI_SUMMARIES.md` §6.4 requires every supplied rule identifier to appear exactly once across groups and ungrouped items.

In a report this becomes a correctness requirement rather than a nicety. A remediation sequence that silently omitted a critical finding would present an incomplete plan as a complete one, and a user working through it would believe they had finished.

---

# 8. Verification Narrative

## 8.1 Verification Reports Only

Schema in `AI_SUMMARIES.md` §8.2.

## 8.2 Layout

```
┌──────────────────────────────────────────────────────────────┐
│  Verification Outcome                                         │
│                                                               │
│  Two of the issues from the previous scan have been resolved,   │
│  including the missing Secure cookie attribute. The security   │
│  score improved from 79 to 82. One critical issue remains       │
│  open and has now been present across four consecutive scans.   │
│                                                               │
│  ⚠ Two new high-severity issues appeared since the previous     │
│    scan: an insecure CORS configuration and an enabled TRACE    │
│    method. Both relate to server configuration and may have     │
│    been introduced by a recent deployment.                      │
│                                                               │
│  Next step                                                     │
│  Address the remaining critical environment file exposure,      │
│  then investigate whether the recent server configuration       │
│  change introduced the two new issues.                          │
└──────────────────────────────────────────────────────────────┘
```

## 8.3 The Regression Note Is Prominent

`AI_SUMMARIES.md` §8.4 makes `regression_note` a distinct field so a regression is stated rather than buried.

A Verification report exists to answer "did the fix work". A report that answered yes while two new high-severity issues appeared would be technically accurate and practically misleading, and `../04_API/scans.md` §11.4 keeps `introduced` and `reappeared` separate for the same reason.

## 8.4 The Classification Is Not AI Work

`AI_SUMMARIES.md` §8.5 and `../04_API/reports.md` §6.3 both make the point: the four comparison groups are computed server-side by `GET /scans/{id}/comparison`, and the report renders the same classification the dashboard shows.

`../05_FRONTEND/REPORT_PAGE.md` §6.5 notes that the report viewer uses the same comparison components as the website page, so all three surfaces agree by construction. A model classifying findings would break that.

---

# 9. Multi-Format Behaviour

## 9.1 One Narrative, Three Renderings

| Format | AI Narrative |
|--------|--------------|
| HTML | Rendered into styled sections |
| PDF | Rendered with pagination |
| JSON | Included as structured fields |

Generated once and rendered three ways. A user who generates all three formats from one scan gets identical prose.

## 9.2 JSON Carries Narrative as Data

```json
{
  "ai_summary": {
    "available": true,
    "provider": "ollama",
    "model": "llama3.1:8b",
    "prompt_version": 1,
    "generated_at": "2026-07-31T11:42:52Z",
    "executive_summary": "…",
    "risk_narrative": "…",
    "recommended_priorities": ["…"],
    "finding_groups": [ "…" ]
  }
}
```

`../04_API/reports.md` §6.5 makes the JSON report a self-contained export reusing the same schemas as the REST API, so a consumer already parsing `../04_API/scans.md` §12.3 needs no new types.

`prompt_version` appears in the export because a downstream consumer comparing narrative across scans needs to know whether a difference came from the data or from a prompt change.

## 9.3 No Markdown, in Any Format

`PROMPTS.md` §8.4 forbids markdown in output. In a report this is not stylistic.

A `**bold**` marker renders as literal asterisks in a PDF. And rendering model-supplied markdown as HTML would be a content-injection surface, for the reasons `../05_FRONTEND/REPORT_PAGE.md` §6.2 gives about scanned-site content in report documents.

Structure is carried by the schema — `recommended_priorities` is an array, `business_impacts` is an array — and rendered by the template.

---

# 10. Failure and Degradation

## 10.1 A Report Never Fails Because of AI

```
Report generation
      │
      ▼
Resolve AI narrative
      │
   ┌──┴────────────┐
   │               │
success        unavailable
   │               │
   ▼               ▼
Render with    Render without
narrative      narrative
   │               │
   ▼               ▼
status=completed  status=completed
                  includes_ai_summary=false
                  ai_status=<reason>
```

`../04_API/RATE_LIMITING.md` §9.2 requires that exceeding the AI limit never blocks a report, and `AI_ARCHITECTURE.md` §10.3 shows the response: the report is `completed`, not `failed`.

## 10.2 The Degraded Report Is Coherent, Not Gappy

Templates do not leave an empty "Executive Summary" heading. `../07_REPORTS/REPORT_ENGINE.md` specifies conditional sections, and a report without narrative omits the section entirely.

For the Executive report, which depends on narrative most, `../07_REPORTS/EXECUTIVE_REPORT.md` specifies a deterministic fallback composition — score, grade, severity breakdown, top findings with their Knowledge Base summaries, and trend figures. Thinner than the AI version, and a complete document.

## 10.3 Absence Is Stated on the Report Resource

```json
{
  "status": "completed",
  "includes_ai_summary": false,
  "ai_status": "rate_limited",
  "ai_message": "AI summary was not generated because the hourly limit was reached. Regenerate the report later to include it."
}
```

`../05_FRONTEND/REPORT_PAGE.md` §8.4 surfaces this in the interface, and notes why reports are the one place AI absence is explained rather than silent: a delivered artifact missing a section its author intended to include is a different problem from a page rendering one fewer card.

## 10.4 The Document Itself Says Nothing About It

The rendered report contains no "AI summary unavailable" notice.

A client receiving a PDF has no interest in InspectWP's provider availability, and a placeholder would read as a defect in the deliverable. The absence is surfaced to the *author* through the API and the interface, where it is actionable, and the document is simply a report without a narrative section.

---

# 11. Attribution in a Delivered Document

## 11.1 Three Attributions

| Attribution | Location |
|-------------|----------|
| Per-section AI marker and model | Beneath each generated section |
| Report generator version | Report metadata block |
| Knowledge Base versions | Per finding, with its guidance |

## 11.2 Metadata Block

```
┌──────────────────────────────────────────────────────────────┐
│  Report Information                                           │
│                                                               │
│  Scan                 #26 · 31 July 2026 11:42 UTC              │
│  Website              example.com                               │
│  Scanner              1.0.0 · rule set 2026.07.1                │
│  Score algorithm      1.0                                       │
│  Report generator     1.0.3                                     │
│  AI narrative         llama3.1:8b · prompt v1                   │
│  Checksum             sha256:9b3f1e7c…                          │
└──────────────────────────────────────────────────────────────┘
```

Every version that influenced the document. `../03_DATABASE/reports.md` §11 requires reports to preserve layout, data, AI summary, and Knowledge Base version, and this block is where that becomes visible to a reader.

## 11.3 Why a Delivered Document Needs This

`../05_FRONTEND/REPORT_PAGE.md` §7.5 offers checksum verification because a report is evidence and one presented to a client or auditor should be verifiable as unmodified.

The version block serves the same purpose for content. A consultant whose report is questioned can state exactly which scanner version, which rule set, which scoring algorithm, and which model produced it — and `../04_API/reports.md` §10.4 guarantees that regenerating under those same versions reproduces the document.

---

# 12. Report Generation Rules

| Rule | Rationale |
|------|-----------|
| AI adds narrative; it never touches findings, evidence, severity, or score | `../03_DATABASE/reports.md` §10 |
| Narrative resolved before rendering, never during | Template await, partial failure, pagination |
| Most narrative comes from the scan-completion cache | Report generation usually involves no inference |
| Regeneration reuses cached narrative | Reproducibility covers prose, not just data |
| Executive summary sits above findings, skippable | A reader loses nothing factual by ignoring it |
| Every section marked with its model | Report readers did not choose the tool |
| Business impact grounded in Knowledge Base fields | A fabricated compliance claim is the worst case |
| No compliance claims in Phase 1 | The mapping fields are not supplied |
| No rule identifiers in executive output | Wrong register for the reader |
| Recommendation order preserved and validated | The printed order is the recommendation |
| Grouping completeness validated before rendering | An omitted finding implies a finished plan |
| Comparison classification is server-computed | Report, viewer, and dashboard must agree |
| One narrative, three formats | Identical prose across formats |
| `prompt_version` in JSON export | Distinguishes data change from prompt change |
| No markdown in any format | Literal asterisks in PDF; injection surface in HTML |
| A report never fails because of AI | `../04_API/RATE_LIMITING.md` §9.2 |
| Degraded reports omit sections, not leave them empty | A gap reads as a defect |
| Absence stated on the resource, not in the document | The client has no interest in provider availability |
| Version block records every influencing version | Makes reproducibility demonstrable |

---

# 13. Summary

The AI contributes narrative to reports and nothing else. Scores, severities, evidence, remediation steps, verification steps, references, comparison classifications, and statistics all render from the immutable scan record and version-pinned Knowledge Base articles, exactly as `../03_DATABASE/reports.md` §21 requires for reproducibility.

Narrative is resolved before rendering rather than during it, and most of it already exists — `AI_ARCHITECTURE.md` §5.1 generates the scan summary when the scan completes, so by the time a report is requested the executive summary and priorities are cached. That is why report generation targets 5–15 seconds despite involving AI: in the common case it involves no inference at all. Regeneration reuses the same cached narrative, which is what makes `../04_API/reports.md` §10.4's reproducibility promise true of the whole document rather than only its deterministic parts.

Two constraints tighten in a report relative to the application. Recommendation order preservation becomes a correctness requirement, because the printed order *is* the recommendation — a client works down the list, and an AI that led with the most interesting item rather than the highest-ranked one would cause the wrong thing to be fixed first with nothing in the document revealing it. And grounding for business impact matters more here than anywhere: an executive reading a fabricated compliance claim will escalate, which is why `KNOWLEDGE_BASE_USAGE.md` §5.2 withholds the compliance fields entirely and Phase 1 generates no compliance narrative at all.

When AI is unavailable the report completes, omits the affected sections rather than leaving empty headings, and states the absence on the report *resource* rather than in the document. A client receiving a PDF has no interest in InspectWP's provider availability, and a placeholder notice would read as a defect in the deliverable — while the author, who can regenerate, is told in the interface where it is actionable.

---

# 14. Related Documents

- `README.md`
- `AI_ARCHITECTURE.md`
- `AI_SUMMARIES.md`
- `RISK_PRIORITIZATION.md`
- `CONTEXT_ENGINE.md`
- `KNOWLEDGE_BASE_USAGE.md`
- `HALLUCINATION_PREVENTION.md`
- `CACHING.md`
- `PROMPTS.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../03_DATABASE/reports.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/TECHNICAL_REPORT.md`
- `../07_REPORTS/EXECUTIVE_REPORT.md`
- `../07_REPORTS/VERIFICATION_REPORT.md`
- `../07_REPORTS/PDF_REPORT.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial AI Report Generation specification |
