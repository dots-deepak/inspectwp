# InspectWP - Reports Documentation

**Project:** InspectWP  
**Document:** Reports Documentation Overview  
**Folder:** `docs/07_REPORTS`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines the InspectWP reporting system: how a report is generated, what each report type contains, how each format is rendered, where artifacts are stored, and how they are shared and exported.

Reports are the product's deliverable. Findings are consumed inside the application, but a report is what an agency hands to a client, what a consultant attaches to an engagement summary, and what a compliance officer files. `../04_API/reports.md` §1 notes the consequence: a downloaded PDF exists outside InspectWP's control, may already have been recorded by whoever received it, and cannot be corrected after the fact.

That single property shapes the entire system. A report is not a view of current data — it is an immutable artifact of a moment, and everything in this folder follows from treating it that way.

---

# 2. Reporting Philosophy

## 2.1 Reports Are Generated Artifacts, Never Sources of Truth

```
        Scan Session          immutable · ADR-010
              │
              ▼
        Finding Instances     immutable · evidence frozen
              │
              ▼
        Knowledge Base        versioned · pinned per finding
              │
              ▼
        AI narrative          grounded · attributed
              │
              ▼
        ┌───────────────┐
        │    Report     │  ◄── reads only
        │  presentation │
        └───────────────┘
```

## 2.2 Reports Never Modify Anything

| Never Modified | Guarantee |
|----------------|-----------|
| Scan Sessions | `ADR-010`, `../03_DATABASE/scan_sessions.md` §7 |
| Finding Instances | `../03_DATABASE/finding_instances.md` §5 |
| Evidence | Same |
| Security scores | `../03_DATABASE/reports.md` §10 |
| Knowledge Base articles | `../03_DATABASE/knowledge_base.md` §5 |

`../03_DATABASE/reports.md` §2 states it directly: the reports entity is not responsible for running scans, detecting findings, managing the Knowledge Base, AI detection logic, or security rule definitions. It is a presentation layer.

## 2.3 Every Report Is Reproducible From Its Scan

`../03_DATABASE/reports.md` §21 requires it, and `../04_API/reports.md` §10.4 names the three mechanisms that make it true:

| Mechanism | Effect |
|-----------|--------|
| The scan is immutable | Findings, scores, and statistics cannot drift |
| Findings pin `knowledge_base_version` | Guidance is what was recorded, not what is current |
| Generation reads the Scan Artifact | The canonical snapshot, per `ADR-011` |

A report regenerated in 2028 from a 2026 scan contains the 2026 findings with the 2026 guidance. `../03_DATABASE/DATABASE_SCHEMA.md` §17 warns explicitly against regenerating historical findings using current Knowledge Base data, and this folder's design forecloses it.

## 2.4 Reports Contain Nothing That Is Not in the Scan Data

Every value in a report traces to one of five sources:

| Source | Contributes |
|--------|-------------|
| Scan Session | Score, grade, statistics, versions, timing |
| Finding Instances | Findings, evidence, severity, confidence |
| Knowledge Base at pinned version | Explanations, remediation, references |
| Scan comparison | Verification classification |
| AI narrative, grounded in the above | Summaries and prose |

Nothing is computed at render time beyond formatting. `REPORT_ENGINE.md` §5 specifies the data contract.

## 2.5 The Six Report Principles

| Principle | Meaning |
|-----------|---------|
| Immutable | A completed report is never edited; regeneration creates a new one |
| Versioned | The report definition and generator versions are recorded |
| Reproducible | Identical inputs produce identical content |
| Downloadable | Every report is retrievable as a file |
| Shareable | Phase 2 — with mandatory expiry and audit |
| Printable | Every format is designed for print, not only for screen |

## 2.6 Printable Is Not an Afterthought

An HTML report that renders badly when printed has failed, because a substantial fraction of security reports end up as paper in a meeting or a PDF printed from a browser.

`HTML_REPORT.md` §9 specifies print stylesheets, and `PDF_REPORT.md` treats pagination as a first-class concern rather than a rendering side effect.

---

# 3. Report Types and Formats

## 3.1 Phase 1 Types

| Type | Audience | Document |
|------|----------|----------|
| Technical | Developers and security engineers | `TECHNICAL_REPORT.md` |
| Executive | Business stakeholders | `EXECUTIVE_REPORT.md` |
| Verification | Whoever requested the verification | `VERIFICATION_REPORT.md` |

From `../03_DATABASE/reports.md` §5 and `../04_API/reports.md` §6.

## 3.2 Phase 1 Formats

| Format | Document |
|--------|----------|
| HTML | `HTML_REPORT.md` |
| PDF | `PDF_REPORT.md` |
| JSON | `JSON_REPORT.md` |

## 3.3 Availability Matrix

| Type | HTML | PDF | JSON |
|------|:----:|:---:|:----:|
| Technical | ✔ | ✔ | ✔ |
| Executive | ✔ | ✔ | ✖ |
| Verification | ✔ | ✔ | ✔ |

`../04_API/reports.md` §6.4 excludes Executive JSON: an executive report's value is in prose and layout, and a JSON serialization of it would be a strictly worse technical report.

## 3.4 Future Types

| Type | Phase | Source |
|------|:-----:|--------|
| Compliance | 3 | `../00_OVERVIEW/02_ROADMAP.md` |
| Risk Trend | 3 | Same |
| Portfolio | 3 | `../03_DATABASE/reports.md` §19 |
| White-label | 2 | Same |
| Organization | 3 | Same |

`BRANDING.md` §10 covers white-label, and `EXPORTS.md` §9 covers the future formats DOCX, CSV, and Markdown.

---

# 4. Design Principles

## 4.1 One Content Model, Three Renderers

```
        Report Content Model
     assembled once from scan data
              │
      ┌───────┼───────┐
      ▼       ▼       ▼
    HTML     PDF    JSON
```

`REPORT_ENGINE.md` §6 specifies the model. A single assembly step means the three formats cannot disagree — a user generating all three from one scan gets the same findings, the same guidance, and the same narrative.

## 4.2 Rendering Is Deterministic

Given identical input and an identical generator version, rendering produces identical bytes.

That is what makes the checksum in `../04_API/reports.md` §9.4 meaningful, and it is why `RISK_PRIORITIZATION.md` §5.8 requires deterministic tie-breaking and `06_AI/REPORT_GENERATION.md` §4.4 reuses cached AI narrative on regeneration.

## 4.3 Generation Is Asynchronous

`../03_DATABASE/reports.md` §18 requires background generation and states that PDF generation must not block scan execution. `ADR-016` provides Celery.

`REPORT_ENGINE.md` §4 specifies the job flow, and `../04_API/reports.md` §5.2 returns `202 Accepted`.

## 4.4 AI Narrative Is Additive and Optional

`../03_DATABASE/reports.md` §10 makes AI content supplementary and forbids it altering findings, evidence, severity, or the score.

A report generated without AI is complete. `EXECUTIVE_REPORT.md` §8 specifies the deterministic fallback for the type that depends on narrative most, and `../04_API/RATE_LIMITING.md` §9.2 requires that an AI failure never block a report.

## 4.5 Report Content Is Never Rendered as Untrusted HTML in the Application

`../04_API/reports.md` §9.5 serves HTML reports as attachments rather than inline, because they contain evidence excerpts and values reflected from the scanned website.

`../05_FRONTEND/REPORT_PAGE.md` §6.2 explains the consequence: the application's report viewer renders from API data rather than from the generated artifact, because rendering scanned-site content inline from the application origin would be a stored cross-site scripting risk against InspectWP itself.

`HTML_REPORT.md` §10 specifies the escaping that makes the standalone artifact safe to open.

## 4.6 Storage Holds Files; the Database Holds Metadata

`../03_DATABASE/reports.md` §13 keeps generated artifacts outside the database, with only metadata persisted.

`STORAGE.md` specifies local and object storage, naming, checksums, and retention.

## 4.7 Retention Removes Artifacts, Never Records

`../04_API/reports.md` §12.2 keeps the metadata record when an artifact expires, and the underlying scan remains permanent.

`STORAGE.md` §8 and `../05_FRONTEND/REPORT_PAGE.md` §11.2 both use the same wording — the scan and findings are *preserved* — because telling a user their immutable history was deleted would be false and would undercut the guarantee the product rests on.

---

# 5. Folder Structure

```
docs/07_REPORTS/

├── README.md                  ← this document
│
│   ── Engine ──
├── REPORT_ENGINE.md
│
│   ── Formats ──
├── HTML_REPORT.md
├── PDF_REPORT.md
├── JSON_REPORT.md
│
│   ── Types ──
├── TECHNICAL_REPORT.md
├── EXECUTIVE_REPORT.md
├── VERIFICATION_REPORT.md
│
│   ── Presentation ──
├── BRANDING.md
│
│   ── Delivery ──
├── STORAGE.md
├── SHARING.md
└── EXPORTS.md
```

---

# 6. Document Index

| Document | Defines |
|----------|---------|
| `REPORT_ENGINE.md` | Generation pipeline, architecture, data sources, rendering engine, AI integration, templates, versioning, error handling, background jobs |
| `HTML_REPORT.md` | Structure, layout, navigation, interactive sections, responsive behaviour, styling, print support, accessibility, escaping |
| `PDF_REPORT.md` | Generation flow, rendering engine, pagination, headers and footers, table layout, branding, print optimization |
| `JSON_REPORT.md` | Schema, export format, metadata, findings, AI summary, score, versioning, validation |
| `TECHNICAL_REPORT.md` | Findings, evidence, HTTP and header and SSL and DNS detail, Knowledge Base guidance, remediation, references |
| `EXECUTIVE_REPORT.md` | Audience, executive summary, risk overview, business impact, score, trend, recommendations, AI narrative, layout |
| `VERIFICATION_REPORT.md` | Previous and current scan, fixed and remaining and new findings, score comparison, timeline, verification results |
| `BRANDING.md` | Logo, colour, typography, white-label, client branding, footer, cover pages, themes |
| `STORAGE.md` | Local and object storage, naming, metadata, versioning, retention, cleanup, checksums |
| `SHARING.md` | Public and expiring links, password protection, access control, email delivery, audit logging, enterprise sharing |
| `EXPORTS.md` | Export pipeline, download flow, naming, compression, batch and scheduled export, future integrations |

---

# 7. Reading Order

```
1.  REPORT_ENGINE.md        ← the pipeline everything else fits into
        │
2.  TECHNICAL_REPORT.md     ← the canonical content set
3.  EXECUTIVE_REPORT.md
4.  VERIFICATION_REPORT.md  ← what each type contains
        │
5.  HTML_REPORT.md
6.  PDF_REPORT.md
7.  JSON_REPORT.md          ← how content becomes an artifact
        │
8.  BRANDING.md             ← presentation layer
        │
9.  STORAGE.md              ← where artifacts live
10. EXPORTS.md              ← how they are retrieved
11. SHARING.md              ← how they reach third parties
```

Types before formats, because a format document specifies how to render content that the type documents define.

---

# 8. Relationship to the Rest of the Architecture

| Document | Constraint It Imposes |
|----------|-----------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | Actionability, no exaggeration, evidence-based reporting, professional presentation |
| `../00_OVERVIEW/01_PRD.md` | Report deliverables, finding content requirements, risk levels |
| `../00_OVERVIEW/02_ROADMAP.md` | Which report types belong to which phase |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | Report Engine as a business-layer component |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | Report generation flow |
| `../01_ARCHITECTURE/DECISIONS.md` | `ADR-010` immutability, `ADR-011` Scan Artifact, `ADR-016` background jobs |
| `../02_SCANNER/RULE_ENGINE.md` | The Scan Artifact as the reporting source of truth |
| `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` | Article structure rendered into reports |
| `../04_API/reports.md` | The complete report API contract |
| `../04_API/scans.md` | Scan summary, artifact, and comparison payloads |
| `../04_API/findings.md` | Finding, evidence, and guidance payloads |
| `../05_FRONTEND/REPORT_PAGE.md` | How reports are requested, viewed, and downloaded |
| `../06_AI/REPORT_GENERATION.md` | What AI contributes and what it may not touch |
| `../03_DATABASE/reports.md` | Entity semantics, lifecycle, storage strategy, audit events |
| `../08_SECURITY/` | Artifact protection, sharing controls |
| `../10_DEPLOYMENT/` | Storage backends, worker capacity |

---

# 9. What This Folder Deliberately Does Not Own

| Concern | Owner |
|---------|-------|
| Whether a report may be generated | `../04_API/reports.md` §5.4 |
| Report plan gating | `../04_API/reports.md` §14.1 |
| Report rate limits | `../04_API/RATE_LIMITING.md` §9.1 |
| AI narrative content and grounding | `../06_AI/` |
| Priority ordering of recommendations | `../06_AI/RISK_PRIORITIZATION.md` |
| The comparison classification | `../04_API/scans.md` §11 |
| In-application report viewing | `../05_FRONTEND/REPORT_PAGE.md` |

The comparison classification is worth noting. `../04_API/reports.md` §6.3 computes the four verification groups server-side so the report and the dashboard cannot disagree, and `VERIFICATION_REPORT.md` renders a classification it is given rather than deriving one.

---

# 10. Change Management

```
Proposed report change
        │
        ▼
Does it alter what a report asserts?
        │
        ├── yes ──►  Does the assertion exist in the scan data?
        │              │
        │              ├── no ──►  REJECT
        │              │           Reports contain nothing not in scan data
        │              │
        │              └── yes ──► proceed
        │
        └── no  ──►  presentation only; proceed
        │
        ▼
Update the relevant 07_REPORTS document
        │
        ▼
Version the report definition if content changed
        │
        ▼
Version the generator if rendering changed
        │
        ▼
Reproducibility tests pass
        │
        ▼
Release
```

The rejection branch is the important one. A proposal that would have a report state something the scan did not observe is rejected, because `../03_DATABASE/reports.md` §21 requires reproducibility from the scan and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires every claim to rest on collected evidence.

## 10.1 Two Version Axes

| Axis | Changes When | Recorded As |
|------|--------------|-------------|
| Report definition | Sections added, removed, or reordered | `report_version` |
| Generator | Rendering, layout, or typography changed | `generator_version` |

Both appear on the report resource per `../04_API/reports.md` §3.1, and both appear in the report's own metadata block per `../06_AI/REPORT_GENERATION.md` §11.2.

`REPORT_ENGINE.md` §10 specifies the versioning model. The separation matters: a layout improvement changes the generator and leaves the content identical, which is what allows `../04_API/reports.md` §10.4 to promise that a regenerated report contains the same findings while acknowledging that its layout may differ.

---

# 11. Summary

The `07_REPORTS` folder specifies InspectWP's deliverable. A report is a generated, immutable artifact assembled from an immutable scan, version-pinned Knowledge Base guidance, a server-computed comparison, and grounded AI narrative — and it modifies none of them.

Three properties follow from treating a report as an artifact rather than a view. It is reproducible, because the scan is immutable and the guidance is version-pinned, so a report regenerated years later contains the findings and advice originally recorded. It is deterministic, because a checksum is only meaningful if identical inputs produce identical bytes. And it is complete without AI, because narrative is additive and `../04_API/RATE_LIMITING.md` §9.2 forbids an AI failure from blocking a report.

One constraint is easy to miss and important. `../04_API/reports.md` §9.5 serves HTML reports as attachments rather than inline, because a report contains evidence excerpts and values reflected from the scanned website — and `../05_FRONTEND/REPORT_PAGE.md` §6.2 has the application viewer render from API data instead. A security auditing product that could be compromised through the site it audited would be a serious failure, so the artifact is downloaded and the on-screen view is composed separately from the same immutable source.

Retention and deletion both remove artifacts and never records. The wording used throughout — the scan and findings are *preserved* — is chosen deliberately and consistently with `../05_FRONTEND/REPORT_PAGE.md` §11.2, because a report is derived and reproducible while telling a user their immutable audit history was destroyed would be false.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Reports Documentation Overview |
