# InspectWP - Report Engine

**Project:** InspectWP  
**Document:** Report Engine  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the Report Engine: the component that turns an immutable Scan Session into a downloadable artifact.

`../01_ARCHITECTURE/ARCHITECTURE.md` §4 places the Report Generator in the Business Layer, and `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §15 sketches the flow: findings, Knowledge Base, recommendations, AI summary, generate HTML, generate PDF, store, download.

The engine's defining constraint is determinism. `../04_API/reports.md` §9.4 exposes a SHA-256 checksum so a report presented to a client or an auditor can be verified as unmodified, and `../04_API/reports.md` §10.4 promises that regeneration reproduces the original content. Neither promise survives an engine whose output depends on when it ran, which model was available, or how a dictionary happened to iterate.

---

# 2. Scope

## In Scope

- Engine architecture and components
- The generation pipeline
- Data sources and the data contract
- The content model
- Template system
- Rendering engines per format
- AI integration
- Versioning
- Error handling
- Background job orchestration
- Determinism requirements

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Per-format rendering detail | `HTML_REPORT.md`, `PDF_REPORT.md`, `JSON_REPORT.md` |
| Per-type content | `TECHNICAL_REPORT.md`, `EXECUTIVE_REPORT.md`, `VERIFICATION_REPORT.md` |
| Branding | `BRANDING.md` |
| Storage | `STORAGE.md` |
| Download and export | `EXPORTS.md` |
| API contract | `../04_API/reports.md` |
| AI narrative content | `../06_AI/REPORT_GENERATION.md` |

---

# 3. Architecture

## 3.1 Components

```
┌──────────────────────────────────────────────────────────────────┐
│                       ReportService                              │
│      validates the request · creates the record · enqueues        │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌──────────────────────────────────────────────────────────────────┐
│                     Celery report queue                          │
│                    priority 3 · ADR-016                          │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌──────────────────────────────────────────────────────────────────┐
│                      ReportGenerator                             │
│                                                                  │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐      │
│  │ DataLoader     │  │ ContentBuilder │  │ Renderer       │      │
│  │ scan · findings│→ │ typed content  │→ │ HTML/PDF/JSON  │      │
│  │ KB · AI · cmp  │  │ model          │  │                │      │
│  └────────────────┘  └────────────────┘  └────────────────┘      │
│           │                                       │              │
│           ▼                                       ▼              │
│  ┌────────────────┐                      ┌────────────────┐      │
│  │ Sanitizer      │                      │ StorageWriter  │      │
│  │ escapes        │                      │ checksum · put │      │
│  │ scanned content│                      │                │      │
│  └────────────────┘                      └────────────────┘      │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    Report record updated
                    status = completed
```

## 3.2 Component Responsibilities

| Component | Owns | Must Not |
|-----------|------|----------|
| `ReportService` | Request validation, record creation, enqueue | Render anything |
| `DataLoader` | Reading scan, findings, articles, AI, comparison | Compute or derive values |
| `Sanitizer` | Escaping scanned-site content | Alter meaning |
| `ContentBuilder` | Assembling the typed content model | Fetch data |
| `Renderer` | Producing format-specific output | Fetch data or compute values |
| `StorageWriter` | Writing the artifact and its checksum | Modify content |

## 3.3 Placement

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §7 places it at `backend/app/reports/`:

```
backend/app/reports/
├── service.py             ReportService
├── generator.py           ReportGenerator
├── loader.py              DataLoader
├── content/
│   ├── model.py           the typed content model
│   ├── technical.py       ContentBuilder per type
│   ├── executive.py
│   └── verification.py
├── renderers/
│   ├── html.py
│   ├── pdf.py
│   └── json.py
├── templates/
│   ├── base.html
│   ├── technical.html
│   ├── executive.html
│   ├── verification.html
│   └── partials/
├── sanitize.py
├── storage.py
└── versions.py
```

## 3.4 Layer Rules

```
Allowed

ReportService  →  ReportGenerator  →  Repository  (read)
ReportGenerator  →  AI Layer                      (read cached narrative)
ReportGenerator  →  StorageWriter


Forbidden

ReportGenerator  →  Scanner Layer
ReportGenerator  →  writing findings, evidence, severity, or scores
Renderer         →  Repository
Renderer         →  AI Layer
```

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §9 forbids the Report Layer from detecting or modifying findings. The `Renderer → Repository` prohibition is the engine's own addition, and §6.4 explains why it matters.

---

# 4. The Pipeline

## 4.1 End to End

```
POST /scans/{scan_id}/reports
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. Validate                                                 │
│    scan completed · type on plan · format valid for type    │
│    ../04_API/reports.md §5.4                                │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Reuse check                                              │
│    existing completed report, same type/format/options?     │
│    hit → return it with reused: true                        │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. Create record · status = generating · enqueue            │
│    202 Accepted with Location                               │
└─────────────────────────────────────────────────────────────┘
      │
      ▼   worker
┌─────────────────────────────────────────────────────────────┐
│ 4. Load                                                     │
│    scan · summary · findings · evidence · articles          │
│    AI narrative · comparison (verification only)            │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. Sanitize scanned-site values                             │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 6. Build the content model for the requested type           │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 7. Render for the requested format                          │
└─────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 8. Compute SHA-256 · write artifact · update record         │
│    status = completed · size · checksum · page count         │
└─────────────────────────────────────────────────────────────┘
```

## 4.2 Reuse Precedes Everything

`../04_API/reports.md` §5.3 returns an existing report rather than generating a duplicate, because a report generated from an immutable scan with identical options is byte-for-byte reproducible.

Checking before enqueueing means a duplicate request costs one indexed lookup rather than a worker slot and a full render. `../05_FRONTEND/REPORT_PAGE.md` §5.6 surfaces the reuse to the user with an explanation, because silently returning an old artifact would look like the button not working.

## 4.3 Loading Is a Single Phase

All data is loaded before the content model is built, and no further reads occur afterwards.

Two reasons. `HTML_REPORT.md` and `PDF_REPORT.md` both need the complete content before layout — PDF pagination in particular depends on total text length. And a render that could fetch would make output dependent on database state at render time rather than at load time, which breaks the determinism §9 requires.

## 4.4 Sanitization Happens Once, Before the Content Model

Scanned-site values are escaped at load, not at render.

`HTML_REPORT.md` §10 needs HTML-escaped content, `JSON_REPORT.md` §8 needs JSON-safe content, and `PDF_REPORT.md` needs neither but must not receive control characters. Sanitizing once into a neutral form and letting each renderer apply its own encoding is simpler than three sanitization passes, and it means a new format inherits the protection.

---

# 5. Data Sources

## 5.1 The Complete Source Set

| Source | Endpoint or Table | Provides |
|--------|-------------------|----------|
| Scan Session | `scan_sessions` | Score, grade, risk level, statistics, versions, timing |
| Scan summary | `GET /scans/{id}/summary` | Category scores and weights |
| Scan Artifact | JSONB on `scan_sessions` | HTTP, TLS, DNS, technology, rule log |
| Finding Instances | `finding_instances` | Findings with severity, confidence, CVSS, status |
| Finding evidence | `finding_instances.evidence` | Per-finding evidence objects |
| Knowledge Base | `knowledge_base` at pinned version | Explanations, remediation, references |
| Security Checks | `security_checks` | Category, standards mappings |
| Comparison | `GET /scans/{id}/comparison` | Verification classification |
| AI narrative | Cached AI output | Summaries and prose |
| Website | `websites` | Name, domain, platform, infrastructure |
| Profile | `profiles` | Time zone, date format, attribution |

## 5.2 Knowledge Base Retrieval Is by Pinned Version

```python
article = kb_repository.get_version(
    knowledge_base_id=finding.knowledge_base_id,
    version=finding.knowledge_base_version,   # pinned, never current
)
```

`../03_DATABASE/DATABASE_SCHEMA.md` §17 stores both fields on every finding, and `../03_DATABASE/DATABASE_SCHEMA.md` §17 warns that reports must never regenerate historical findings using current Knowledge Base data.

This single line is the mechanism behind `../04_API/reports.md` §10.4's reproducibility promise. `../06_AI/KNOWLEDGE_BASE_USAGE.md` §4.2 applies the same rule to AI context.

## 5.3 Comparison Is Loaded, Never Derived

`../04_API/reports.md` §6.3 notes that the Verification report is built from the same server-side comparison logic as the dashboard, so the two cannot disagree.

`VERIFICATION_REPORT.md` §4 renders the four groups it is given. A generator that classified findings itself would eventually diverge from `GET /scans/{id}/comparison`, and a user seeing different numbers in a report and on screen has no way to tell which is right.

## 5.4 AI Narrative Is Loaded From Cache, Not Generated Inline

`../06_AI/REPORT_GENERATION.md` §4.2 requires narrative to be resolved before rendering, and §4.3 notes that most of it already exists because `../06_AI/AI_ARCHITECTURE.md` §5.1 generates the scan summary at scan completion.

Only report-type-specific narrative — business impact for Executive, verification narrative for Verification — is generated at report time.

## 5.5 Profile Supplies Presentation Only

Time zone and date format from `../04_API/profile.md` §3.2 determine how timestamps render. Job title and company supply the "prepared by" attribution in `BRANDING.md` §8.

`../04_API/profile.md` §9 states the binding rule: a preference never changes API data, only presentation. A report renders the same findings regardless of whose profile generated it, and `STORAGE.md` §5 accounts for the consequence — two reports of the same scan by different users have different bytes and therefore different checksums.

## 5.6 The Data Contract

The `DataLoader` returns a frozen structure, and the `ContentBuilder` receives nothing else:

```python
@dataclass(frozen=True)
class ReportData:
    scan: Scan
    summary: ScanSummary
    artifact: ScanArtifact
    website: Website
    findings: tuple[LoadedFinding, ...]
    comparison: ScanComparison | None
    ai: AiNarrative | None
    profile: ReportProfile
    generated_at: datetime


@dataclass(frozen=True)
class LoadedFinding:
    finding: Finding
    evidence: FindingEvidence | None
    article: KnowledgeBaseArticle       # at the pinned version
    check: SecurityCheck
```

Frozen, so no stage can mutate loaded data. `LoadedFinding` binds each finding to its article at load time, which makes it structurally impossible for a renderer to accidentally resolve a current-version article.

---

# 6. The Content Model

## 6.1 One Model, Three Renderers

```
        ReportData
             │
             ▼
      ContentBuilder            per report type
             │
             ▼
      ReportContent             typed, format-agnostic
             │
     ┌───────┼───────┐
     ▼       ▼       ▼
   HTML     PDF    JSON
```

`README.md` §4.1 states the principle: one assembly step means the three formats cannot disagree.

## 6.2 Structure

```python
@dataclass(frozen=True)
class ReportContent:
    meta: ReportMeta
    cover: CoverPage
    sections: tuple[Section, ...]


@dataclass(frozen=True)
class ReportMeta:
    report_id: UUID
    report_type: ReportType
    report_version: str
    generator_version: str
    scan_id: UUID
    scan_number: int
    website_domain: str
    generated_at: datetime
    scanner_version: str
    rule_set_version: str
    score_algorithm_version: str
    priority_algorithm_version: str
    ai_provider: str | None
    ai_model: str | None
    ai_prompt_version: int | None
```

`ReportMeta` is what `../06_AI/REPORT_GENERATION.md` §11.2 renders as the metadata block — every version that influenced the document.

## 6.3 Sections Are Typed

```python
Section = (
    ScoreSection
    | NarrativeSection
    | CategoryBreakdownSection
    | FindingsSection
    | FindingDetailSection
    | ComparisonSection
    | InfrastructureSection
    | StatisticsSection
    | MetadataSection
)
```

A discriminated union rather than a generic block list. Each renderer handles each section type exhaustively, and adding a section type produces a compile error in every renderer that has not handled it — which is what prevents a new section silently rendering in HTML and vanishing from PDF.

## 6.4 Renderers Receive Content and Nothing Else

A renderer has no repository, no AI client, and no HTTP client.

That is why §3.4 forbids `Renderer → Repository`. A template that could fetch would make output depend on database state at render time, and a template that could call the AI layer would make it depend on provider availability mid-render — both breaking determinism and, in the second case, risking a partially narrated document.

## 6.5 Section Presence Is Decided by the Builder

```python
def build_technical(data: ReportData) -> ReportContent:
    sections: list[Section] = [
        ScoreSection.from_data(data),
    ]
    if data.ai and data.ai.executive_summary:
        sections.append(NarrativeSection.executive(data.ai))
    sections.append(CategoryBreakdownSection.from_data(data))
    if data.ai and data.ai.risk_narrative:
        sections.append(NarrativeSection.risk(data.ai))
    sections.append(FindingsSection.from_data(data))
    # …
```

A missing AI narrative omits the section entirely rather than producing an empty heading. `../06_AI/REPORT_GENERATION.md` §10.2 requires this, and `EXECUTIVE_REPORT.md` §8 specifies the fallback composition for the type that depends on narrative most.

`../05_FRONTEND/ERROR_BOUNDARIES.md` §10.1 applies the same reasoning in the application: an absent optional section is not an error state.

---

# 7. Templates

## 7.1 Jinja2 With Autoescaping

```python
env = Environment(
    loader=FileSystemLoader("app/reports/templates"),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
```

| Setting | Reason |
|---------|--------|
| `autoescape` | Defence in depth beyond the Sanitizer |
| `StrictUndefined` | A missing variable raises rather than rendering empty |
| `trim_blocks`, `lstrip_blocks` | Deterministic whitespace |

## 7.2 `StrictUndefined` Is Not Optional

A template referencing a field the content model does not provide fails the render rather than producing a blank.

In a security report a silently blank field is dangerous: an empty severity cell or a missing evidence block reads as "nothing to report" rather than as a template bug. Failing loudly means the defect is caught in testing rather than delivered to a client.

## 7.3 Structure

```
templates/
├── base.html                 document shell, styles, print rules
├── technical.html
├── executive.html
├── verification.html
└── partials/
    ├── cover.html
    ├── score.html
    ├── narrative.html
    ├── category_breakdown.html
    ├── findings_summary.html
    ├── finding_detail.html
    ├── evidence.html
    ├── remediation.html
    ├── comparison.html
    ├── infrastructure.html
    ├── statistics.html
    └── metadata.html
```

Partials map one-to-one onto section types, so §6.3's exhaustiveness requirement is visible in the file tree.

## 7.4 Templates Contain No Logic Beyond Presentation

| Allowed | Forbidden |
|---------|-----------|
| Iteration over provided collections | Filtering or sorting |
| Conditional presence of a provided field | Computing a value |
| Formatting a provided value | Deriving a severity or a count |
| Including a partial | Fetching anything |

A template that sorted findings would put the ordering decision in three places — the API default sort, the priority algorithm, and the template — and they would eventually disagree. `../06_AI/RISK_PRIORITIZATION.md` §7.1 owns the ordering, and the builder applies it.

## 7.5 One Template Set, Three Formats

HTML and PDF share templates; `PDF_REPORT.md` §4 renders the same HTML through a print pipeline with a print stylesheet.

JSON has no template — `JSON_REPORT.md` §4 serializes the content model directly, because a template producing JSON would be a serializer written in the wrong language.

---

# 8. Rendering Engines

## 8.1 Per Format

| Format | Engine | Output |
|--------|--------|--------|
| HTML | Jinja2 with inlined CSS | Single self-contained file |
| PDF | Headless Chromium print-to-PDF | Paginated document |
| JSON | Direct serialization of the content model | Structured export |

## 8.2 HTML Is Self-Contained

`HTML_REPORT.md` §3 produces one file with inlined CSS and no external requests.

A report emailed to a client, archived, or opened offline must render identically. External stylesheets, web fonts, and remote images would all fail in at least one of those situations, and a report that renders differently for the recipient than for the author is not a reliable deliverable.

## 8.3 PDF Renders the Same HTML

`PDF_REPORT.md` §4 uses headless Chromium against the rendered HTML with a print stylesheet.

The alternative — a dedicated PDF layout library — would mean two layout implementations and two sets of layout bugs. Rendering the same HTML means the PDF and the HTML report agree by construction, and `PDF_REPORT.md` §5's pagination concerns are handled in CSS rather than in a second engine.

## 8.4 Chromium Is Isolated

| Constraint | Reason |
|------------|--------|
| No network access | The HTML is self-contained; network access would be an SSRF surface |
| Filesystem restricted to the input file | Same |
| Memory cap | A large report must not exhaust a worker |
| 90-second timeout | Bounds a hung render |
| One instance per render | Isolation between tenants |

The network restriction is a security control. A report contains values reflected from a scanned website, and a browser rendering it with network access could be induced to make requests — the same class of concern that `../04_API/reports.md` §9.5 addresses by serving HTML reports as attachments.

## 8.5 Memory Failure Is Reported With Guidance

`../04_API/reports.md` §7.4 shows the failure payload, including guidance suggesting an HTML report or a technical report without evidence to reduce document size.

`PDF_REPORT.md` §10 specifies the thresholds. A 214-finding report with full evidence is genuinely large, and telling the user how to get a usable artifact is better than an unqualified failure.

---

# 9. Determinism

## 9.1 The Requirement

Given identical `ReportData` and an identical `generator_version`, rendering produces identical bytes.

## 9.2 Why It Matters

| Depends On It | Source |
|---------------|--------|
| Checksum verification | `../04_API/reports.md` §9.4 |
| Regeneration reproducibility | `../04_API/reports.md` §10.4 |
| Reuse returning an equivalent artifact | `../04_API/reports.md` §5.3 |

## 9.3 Sources of Non-Determinism and Their Controls

| Source | Control |
|--------|---------|
| `generated_at` | Part of `ReportData`; identical input includes identical timestamp |
| Dictionary iteration order | Content model uses tuples and ordered structures |
| Set iteration | Sets are sorted before rendering |
| Floating-point formatting | Fixed precision per field |
| Locale-dependent formatting | Explicit format strings, never locale defaults |
| Font substitution | Fonts embedded, per `PDF_REPORT.md` §4 |
| AI narrative variation | Cached narrative reused, per `../06_AI/REPORT_GENERATION.md` §4.4 |
| Priority tie-breaks | Deterministic, per `../06_AI/RISK_PRIORITIZATION.md` §5.8 |
| Whitespace from template blocks | `trim_blocks` and `lstrip_blocks` |
| Chromium version | Pinned; a change increments `generator_version` |

## 9.4 The AI Control Is the Least Obvious

A language model given the same prompt twice may produce different text. `../06_AI/PROMPTS.md` §8.5 uses low temperature, which reduces variation without eliminating it.

Determinism is achieved by not regenerating: `../06_AI/REPORT_GENERATION.md` §4.4 reuses the cached narrative, and `../06_AI/CACHING.md` §4 keys it on the input fingerprint. Two reports from one scan therefore carry identical prose.

Without this, `../05_FRONTEND/REPORT_PAGE.md` §9.2's statement that regeneration produces identical content would be true of findings and false of narrative — which is worse than being false of both, because the difference would be invisible.

## 9.5 A Chromium Upgrade Is a Generator Version Change

Chromium's layout can shift between versions, altering pagination and therefore bytes.

The pinned version is part of the generator identity, and upgrading it increments `generator_version`. `../04_API/reports.md` §10.4 already tells users that layout may differ if the generator changed while findings remain identical, and this is the mechanism that makes that statement precise rather than a hedge.

---

# 10. Versioning

## 10.1 Two Axes

| Axis | Changes When | Field |
|------|--------------|-------|
| Report definition | Sections added, removed, reordered; content set changed | `report_version` |
| Generator | Rendering, layout, typography, engine version | `generator_version` |

Both on the report resource per `../04_API/reports.md` §3.1.

## 10.2 The Separation Is Load-Bearing

`../04_API/reports.md` §10.4 promises identical findings on regeneration while acknowledging layout may differ.

That promise is only expressible with two axes. `report_version` unchanged means the same information is present; `generator_version` changed means it may be arranged differently. A single version could not distinguish "we improved the typography" from "we added a section".

## 10.3 What Requires Which

| Change | `report_version` | `generator_version` |
|--------|:----------------:|:-------------------:|
| New section added | ✔ | ✔ |
| Section removed | ✔ | ✔ |
| Sections reordered | ✔ | ✔ |
| A field added to a section | ✔ | ✔ |
| Typography changed | ✖ | ✔ |
| Page margins changed | ✖ | ✔ |
| Chromium upgraded | ✖ | ✔ |
| A template bug fixed | ✖ | ✔ |
| CSS refactored with identical output | ✖ | ✖ |

## 10.4 Historical Reports Keep Their Versions

A report generated under `report_version: 1.0` and `generator_version: 1.0.3` records both permanently.

`ADR-010` makes the scan immutable and `../03_DATABASE/reports.md` §11 requires historical reports to preserve layout, data, AI summary, and Knowledge Base version. Recomputing a historical report under a new definition would change a delivered document's content.

---

# 11. Background Jobs

## 11.1 Queue Position

`../04_API/RATE_LIMITING.md` §8.4 assigns priority 3 — above AI at 2, below every scan type.

A scan produces the data a report presents, so completing scans before generating reports is the correct ordering under load. And a report is regenerable while a scan consumes a customer's website resources.

## 11.2 The Job

```python
@celery.task(
    bind=True,
    max_retries=2,
    soft_time_limit=90,
    time_limit=120,
)
def generate_report(self, report_id: str) -> None:
    try:
        generator.generate(UUID(report_id))
    except TransientStorageError as exc:
        raise self.retry(exc=exc, countdown=30)
    except ReportGenerationError as exc:
        repository.mark_failed(report_id, exc.failure())
```

## 11.3 Retry Is Narrow

| Failure | Retry |
|---------|:-----:|
| Transient storage write failure | ✔ |
| Database connection failure | ✔ |
| Chromium crash | ✔ once |
| Memory limit exceeded | ✖ |
| Template render error | ✖ |
| Missing Knowledge Base version | ✖ |
| Scan not completed | ✖ |

`../04_API/reports.md` §7.4 marks the report failed with a reason and guidance. `PDF_REPORT.md` §10 explains why a memory failure is not retried: it will recur identically, and the guidance directs the user to a format that will succeed.

## 11.4 Concurrency

`../04_API/reports.md` §14.2 caps concurrent generations at 2 for Free and 10 for Premium.

PDF rendering is memory-intensive — a Chromium instance per render — so concurrency is capped in addition to rate. Without it, ten simultaneous large reports would exhaust worker memory and fail all ten.

## 11.5 Status Polling

`../04_API/reports.md` §7.1 uses the report resource rather than a status sub-resource, because the payload is small and generation takes seconds.

`../05_FRONTEND/REPORT_PAGE.md` §4.3 polls at two seconds and stops on `is_terminal`.

---

# 12. Error Handling

## 12.1 Failure Is Recorded on the Resource

```json
{
  "report_id": "…",
  "status": "failed",
  "failure": {
    "code": "report_generation_failed",
    "message": "PDF rendering exceeded the memory limit for this report.",
    "category": "infrastructure",
    "failed_at": "2026-07-31T12:30:41Z",
    "retryable": true,
    "details": { "stage": "pdf_render", "finding_count": 214 },
    "guidance": "Try generating an HTML report, or a technical report without evidence, to reduce document size."
  }
}
```

`../04_API/reports.md` §7.4 returns `200 OK` — reading a failed report is a successful read.

## 12.2 Failure Codes

| Code | Cause | Retryable |
|------|-------|:---------:|
| `report_generation_failed` | Render or engine failure | Varies |
| `report_file_missing` | Metadata exists, artifact unreadable | ✔ |
| `knowledge_base_version_not_found` | A pinned version is missing | ✖ |
| `storage_unavailable` | Storage backend down | ✔ |
| `template_error` | Template defect | ✖ |

## 12.3 A Missing Knowledge Base Version Fails the Report

`../04_API/findings.md` §7.7 notes this should never occur, because `../03_DATABASE/DATABASE_SCHEMA.md` §22 retains versions permanently.

If it does, the report fails rather than falling back to the current version. `../06_AI/KNOWLEDGE_BASE_USAGE.md` §4.3 applies the same rule to AI context: a silent substitution would produce a document attributing guidance to a version that did not generate it, which is worse than no document.

## 12.4 AI Failure Never Fails a Report

`../04_API/RATE_LIMITING.md` §9.2 and `../06_AI/REPORT_GENERATION.md` §10.1 both require it. The report completes with `includes_ai_summary: false` and an `ai_status`.

## 12.5 Partial Artifacts Are Never Stored

Storage writes happen after a successful render and checksum. A failed render leaves no file, so a `completed` report always has a retrievable artifact and `report_file_missing` genuinely indicates a storage inconsistency rather than a half-written file.

---

# 13. Sequence Diagrams

## 13.1 Successful Generation

```
Client         API        Queue      Worker      AI Cache    Storage     DB
  │             │           │          │            │           │        │
  │ POST        │           │          │            │           │        │
  ├────────────►│           │          │            │           │        │
  │             │ validate  │          │            │           │        │
  │             ├───────────────────────────────────────────────────────►│
  │             │ reuse?    │          │            │           │        │
  │             ├───────────────────────────────────────────────────────►│
  │             │ create    │          │            │           │        │
  │             ├───────────────────────────────────────────────────────►│
  │             │ enqueue   │          │            │           │        │
  │             ├──────────►│          │            │           │        │
  │ 202         │           │          │            │           │        │
  │◄────────────┤           │          │            │           │        │
  │             │           │ dispatch │            │           │        │
  │             │           ├─────────►│            │           │        │
  │             │           │          │ load       │           │        │
  │             │           │          ├───────────────────────────────►│
  │             │           │          │ narrative  │           │        │
  │             │           │          ├───────────►│           │        │
  │             │           │          │◄───────────┤           │        │
  │             │           │          │ sanitize   │           │        │
  │             │           │          │ build      │           │        │
  │             │           │          │ render     │           │        │
  │             │           │          │ checksum   │           │        │
  │             │           │          │ put        │           │        │
  │             │           │          ├───────────────────────►│        │
  │             │           │          │ completed  │           │        │
  │             │           │          ├───────────────────────────────►│
  │ GET         │           │          │            │           │        │
  ├────────────►│           │          │            │           │        │
  │ 200         │           │          │            │           │        │
  │◄────────────┤           │          │            │           │        │
```

## 13.2 AI Unavailable

```
Worker      AI Cache     Renderer      Storage      DB
  │            │            │             │          │
  │ narrative  │            │             │          │
  ├───────────►│            │             │          │
  │  miss      │            │             │          │
  │◄───────────┤            │             │          │
  │ generate   │            │             │          │
  ├───────────►│            │             │          │
  │  ai_provider_unavailable│             │          │
  │◄───────────┤            │             │          │
  │ build without narrative sections      │          │
  ├────────────────────────►│             │          │
  │            │  rendered  │             │          │
  │◄────────────────────────┤             │          │
  │ put        │            │             │          │
  ├──────────────────────────────────────►│          │
  │ completed · includes_ai_summary=false │          │
  ├─────────────────────────────────────────────────►│
```

The report completes. `../05_FRONTEND/REPORT_PAGE.md` §8.4 surfaces the absence to the author, and the document itself carries no placeholder — `../06_AI/REPORT_GENERATION.md` §10.4 explains that a client receiving the PDF has no interest in InspectWP's provider availability.

## 13.3 Regeneration

```
Client         API        Worker      AI Cache    Storage      DB
  │             │            │           │           │          │
  │ POST /reports/{id}/regenerate        │           │          │
  ├────────────►│            │           │           │          │
  │             │ create NEW record, linked to original          │
  │             ├────────────────────────────────────────────────►│
  │ 202         │            │           │           │          │
  │◄────────────┤            │           │           │          │
  │             │            │ load same scan        │          │
  │             │            ├──────────────────────────────────►│
  │             │            │ narrative HIT         │           │
  │             │            ├──────────►│           │          │
  │             │            │◄──────────┤           │          │
  │             │            │ render with current generator     │
  │             │            │ put NEW artifact      │          │
  │             │            ├──────────────────────►│          │
  │             │            │ original untouched    │          │
```

`../04_API/reports.md` §10.3 keeps the original with its checksum, because that checksum may already have been recorded by whoever received the document.

---

# 14. Report Engine Rules

| Rule | Rationale |
|------|-----------|
| Reuse is checked before enqueueing | A duplicate costs a lookup, not a worker |
| All data is loaded in one phase | Pagination needs complete content; determinism needs fixed input |
| Knowledge Base retrieval is by pinned version | The reproducibility promise depends on it |
| Comparison is loaded, never derived | Report and dashboard must agree |
| AI narrative is loaded from cache | Determinism and speed |
| Sanitization happens once, at load | New formats inherit protection |
| `ReportData` is frozen | No stage can mutate loaded data |
| `LoadedFinding` binds article at load | A renderer cannot resolve a current version |
| One content model, three renderers | The formats cannot disagree |
| Section types are a discriminated union | A new section cannot be silently omitted |
| Renderers have no repository or AI client | Determinism |
| Section presence is decided by the builder | A missing narrative omits the section |
| `StrictUndefined` on templates | A blank field reads as "nothing to report" |
| Templates contain no filtering or sorting | Ordering lives in one place |
| HTML is self-contained | Must render offline and for the recipient |
| PDF renders the same HTML | One layout implementation |
| Chromium has no network access | A report contains scanned-site content |
| Rendering is byte-deterministic | Checksums and reproducibility |
| Chromium upgrade increments the generator version | Layout can shift |
| Two version axes | Distinguishes content change from layout change |
| Historical reports keep their versions | `ADR-010` |
| Retry is narrow and reasoned | Memory failure recurs identically |
| Concurrency capped for PDF | Chromium is memory-intensive |
| Partial artifacts are never stored | `completed` must mean retrievable |
| A missing pinned article fails the report | Silent substitution misattributes guidance |
| AI failure never fails a report | `../04_API/RATE_LIMITING.md` §9.2 |

---

# 15. Summary

The Report Engine loads an immutable Scan Session, its findings with evidence, the Knowledge Base articles at the versions those findings pinned, a server-computed comparison, and cached AI narrative — assembles them into one typed content model per report type, and renders that model into HTML, PDF, or JSON.

Determinism is the engine's organizing constraint. `../04_API/reports.md` §9.4's checksum and §10.4's reproducibility promise both require that identical input and an identical generator version produce identical bytes, so the design eliminates every source of variation it can: tuples rather than sets, explicit format strings rather than locale defaults, embedded fonts, a pinned Chromium version, deterministic priority tie-breaks, and — least obviously — cached AI narrative rather than regeneration. Without that last control, the reproducibility statement would be true of findings and false of prose, which is worse than being false of both because the difference would be invisible.

Two structural choices prevent whole classes of defect. The content model is assembled once and rendered three ways, so the formats cannot disagree; and section types form a discriminated union, so adding a section produces a compile error in any renderer that has not handled it rather than a section that appears in HTML and vanishes from PDF. `LoadedFinding` binds each finding to its pinned article at load time, making it structurally impossible for a template to resolve a current-version article and quietly break the reproducibility guarantee.

The engine also carries one security control worth naming. Headless Chromium renders with no network access, because a report contains values reflected from a scanned website and a browser rendering that content with network access could be induced to make requests — the same concern that leads `../04_API/reports.md` §9.5 to serve HTML reports as attachments rather than inline.

---

# 16. Related Documents

- `README.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `BRANDING.md`
- `STORAGE.md`
- `EXPORTS.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/profile.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/REPORT_GENERATION.md`
- `../06_AI/KNOWLEDGE_BASE_USAGE.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../06_AI/CACHING.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Report Engine specification |
