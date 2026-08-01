# InspectWP - PDF Report

**Project:** InspectWP  
**Document:** PDF Report Format  
**Format:** `pdf`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the PDF report format: the paginated, print-fidelity document that InspectWP customers hand to clients.

`../03_DATABASE/reports.md` §6 lists PDF among the Phase 1 formats, and `../00_OVERVIEW/01_PRD.md` §7 names PDF reports a functional requirement. It is the format with the strongest expectations attached: a PDF is what appears in a client meeting, in an engagement deliverable, and in an audit file, and it is judged on presentation in a way an HTML file is not.

It is also the most expensive format to produce. `../03_DATABASE/reports.md` §18 requires that PDF generation not block scan execution, and `../04_API/reports.md` §14.2 caps concurrency because rendering is memory-intensive. §10 below treats size and memory as first-class engineering concerns rather than operational footnotes.

---

# 2. Scope

## In Scope

- Generation flow
- Rendering engine and its isolation
- Page setup
- Pagination rules
- Headers and footers
- Table layout across pages
- Typography and fonts
- Branding placement
- Print optimization
- Size and memory limits
- Metadata and accessibility

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Generation pipeline | `REPORT_ENGINE.md` |
| HTML structure and print stylesheet | `HTML_REPORT.md` |
| Report contents per type | `TECHNICAL_REPORT.md`, `EXECUTIVE_REPORT.md`, `VERIFICATION_REPORT.md` |
| Branding tokens | `BRANDING.md` |
| Storage and checksums | `STORAGE.md` |
| Download | `EXPORTS.md` |

---

# 3. Generation Flow

```
ReportContent                          REPORT_ENGINE.md §6
      │
      ▼
Render HTML with the print stylesheet   HTML_REPORT.md §9.2
      │
      ▼
Write to a temporary file
      │
      ▼
Headless Chromium  ·  file:// input  ·  no network
      │
      ▼
Chromium print-to-PDF
      │
      ▼
Post-process
   · embed fonts
   · set document metadata
   · resolve page numbers in the contents
      │
      ▼
SHA-256  ·  page count  ·  size
      │
      ▼
Write artifact                          STORAGE.md
```

## 3.1 PDF Renders the Same HTML

`REPORT_ENGINE.md` §8.3 states the decision: PDF renders the HTML report through a print pipeline rather than through a separate layout engine.

The alternative — a dedicated PDF layout library — means two layout implementations, two sets of layout bugs, and a PDF that can disagree with the HTML report generated from the same scan. Rendering the same document means they agree by construction, and `HTML_REPORT.md` §9.7 notes the reciprocal benefit: print behaviour is exercised on every PDF generation rather than depending on someone remembering to print an HTML report.

## 3.2 Two Rendering Passes

Page numbers in the table of contents cannot be known before layout. So Chromium runs twice:

```
Pass 1   render · extract anchor page positions
Pass 2   inject page numbers into the contents · render final
```

`TECHNICAL_REPORT.md` §8.1 makes the findings table an index with page numbers, and this is what resolves them. A single pass would leave the contents useless in the format where it matters most.

## 3.3 The Second Pass Cannot Shift Layout

Injected page numbers occupy a fixed-width right-aligned column reserved in pass one, so adding `12` where `—` stood cannot reflow anything.

Without that reservation, a two-digit page number could widen a row, push a line, and invalidate the positions pass one measured — producing a contents whose numbers are off by one in the second half of the document.

---

# 4. Rendering Engine

## 4.1 Headless Chromium

| Property | Value |
|----------|-------|
| Engine | Headless Chromium, version pinned |
| Input | `file://` URL to the rendered HTML |
| Output | `print-to-pdf` |
| Instances | One per render |
| Lifetime | Terminated after each render |

## 4.2 Isolation

`REPORT_ENGINE.md` §8.4 specifies the constraints:

| Constraint | Reason |
|------------|--------|
| No network access | The HTML is self-contained; access would be an SSRF surface |
| Filesystem restricted to the input file | Same |
| No extensions, no GPU, no sandbox escape | Attack surface reduction |
| Memory cap per instance | A large report must not exhaust a worker |
| 90-second timeout | Bounds a hung render |

## 4.3 No Network Access Is a Security Control

A report contains values reflected from a scanned website. `HTML_REPORT.md` §10.1 identifies evidence excerpts, header values, and HTML extracts as attacker-controllable.

A browser rendering that content with network access could be induced to make requests — the same class of concern that leads `../04_API/reports.md` §9.5 to serve HTML reports as attachments rather than inline. Chromium with `--disable-features=NetworkService` and no proxy cannot.

`HTML_REPORT.md` §10.4's Content Security Policy is the defence for a reader's browser; this is the defence for InspectWP's own.

## 4.4 One Instance per Render

A shared browser instance across renders would let one tenant's report share a process with another's.

Given that a report contains a customer's security weaknesses and that the input HTML contains attacker-influenced content, process isolation between renders is worth the startup cost. `../04_API/reports.md` §14.2's concurrency cap accounts for the memory this implies.

## 4.5 The Version Is Pinned

Chromium's layout can shift between versions, changing pagination and therefore bytes.

`REPORT_ENGINE.md` §9.5 makes the pinned version part of the generator identity, so upgrading it increments `generator_version`. `../04_API/reports.md` §10.4 already tells users that layout may differ if the generator changed while findings remain identical, and this is what makes that statement precise.

---

# 5. Page Setup

```css
@page {
  size: A4;
  margin: 18mm 16mm 20mm 16mm;
}
```

| Property | Value | Reason |
|----------|-------|--------|
| Size | A4 | The primary audience is European and Asian agencies |
| Top margin | 18mm | Room for a running header |
| Side margins | 16mm | Comfortable measure at 11pt |
| Bottom margin | 20mm | Room for a running footer |

## 5.1 A4 Rather Than Letter

`../00_OVERVIEW/01_PRD.md` §5 names WordPress developers, freelancers, and digital agencies as the primary audience, and `../03_DATABASE/profiles.md` §6 gives `Asia/Kolkata` as its time zone example.

A4 is the correct default for that audience. `EXPORTS.md` §8 records Letter as a Phase 2 configuration option, and the difference is a margin adjustment rather than a layout change — A4 content prints on Letter with a slightly larger bottom margin and no reflow.

## 5.2 Base Size Is 11pt

`HTML_REPORT.md` §6.3 uses 15px on screen; the print stylesheet reduces to 11pt.

11pt at a 16mm margin yields roughly 90 characters per line on A4, which matches the screen measure. Larger would push a 40-page report toward 55 pages; smaller reads poorly on paper.

---

# 6. Headers and Footers

```
┌──────────────────────────────────────────────────────────────┐
│  example.com · Technical Security Report        31 July 2026   │  ← header
│  ──────────────────────────────────────────────────────────   │
│                                                               │
│  [ page content ]                                             │
│                                                               │
│  ──────────────────────────────────────────────────────────   │
│  InspectWP · Scan #26                          Page 8 of 34    │  ← footer
└──────────────────────────────────────────────────────────────┘
```

## 6.1 Contents

| Position | Content |
|----------|---------|
| Header left | Website domain · report type |
| Header right | Scan date |
| Footer left | Generator mark · scan number |
| Footer right | Page N of M |

## 6.2 Every Page Identifies the Report

A printed report is photocopied, faxed, filed, and separated. A loose page from an InspectWP report must be identifiable.

The domain and scan number in the running header and footer mean a single page found in a file is attributable to a specific assessment of a specific website — which is what an auditor needs and what a reader assembling a document from a printer tray needs.

## 6.3 Page N of M Requires the Two-Pass Render

`M` is unknown until layout completes, so it is injected in pass two alongside the contents page numbers (§3.2).

## 6.4 The Cover Page Has No Header or Footer

```css
@page :first { margin-top: 0; }
.cover { break-after: page; }
```

A cover carrying a running header duplicates information the cover already presents more prominently.

## 6.5 Branding in the Footer

`BRANDING.md` §7 specifies the footer mark. In Phase 1 it is the InspectWP wordmark; Phase 2 white-label replaces it per `BRANDING.md` §10, and `../03_DATABASE/reports.md` §19 lists white-label branding among Phase 2 report extensions.

---

# 7. Pagination

## 7.1 Rules

```css
.cover                  { break-after: page; }
.finding                { break-inside: avoid; }
.finding__header        { break-after: avoid; }
.evidence               { break-inside: avoid; }
.remediation            { break-inside: avoid; }
.code-block             { break-inside: avoid; }
h2, h3, h4              { break-after: avoid; }
thead                   { display: table-header-group; }
tr                      { break-inside: avoid; }
p                       { orphans: 3; widows: 3; }
```

## 7.2 A Finding Stays Whole Where It Fits

`break-inside: avoid` on a finding block.

`HTML_REPORT.md` §9.5 gives the reason: a finding split across a page boundary separates its severity from its remediation, which is the pairing a reader needs together. A long finding must break, but its constituent blocks each avoid internal breaks.

## 7.3 Block-Level Integrity

| Block | Never Split |
|-------|:-----------:|
| Finding header — severity, title, metadata | ✔ |
| Evidence | ✔ |
| Remediation steps | ✔ |
| A configuration code block | ✔ |
| Common mistakes | ✔ |
| Verification steps | ✔ |
| References | ✔ |

A configuration block split across pages is the worst case: a reader copying an Nginx directive from two pages will get it wrong, and the failure will look like the guidance being wrong.

## 7.4 Headings Are Never Orphaned

`break-after: avoid` on headings keeps a heading with the content it introduces.

A page ending with "How to fix it" and nothing beneath it is a common and avoidable defect.

## 7.5 Orphans and Widows

`orphans: 3; widows: 3` prevents a single line of a paragraph stranded at a page boundary.

Three rather than two, because a two-line fragment still reads as a mistake.

## 7.6 A Long Findings Table Breaks Freely

`tr { break-inside: avoid; }` with `thead` repeating, and no `break-inside` restriction on the table itself.

A still-present table with 60 rows must break. What must not happen is a row splitting or a header vanishing — `HTML_REPORT.md` §9.6 notes that a table spanning three pages without a repeated header loses the reader's ability to tell severity from scan count.

## 7.7 Typical Page Counts

| Report | Findings | Pages |
|--------|---------:|------:|
| Executive | — | 4 |
| Technical without evidence | 14 | 14–18 |
| Technical with evidence | 14 | 20–28 |
| Technical with evidence | 40 | 45–60 |
| Technical with evidence | 100 | 100–140 |
| Verification | — | 6–10 |

`EXECUTIVE_REPORT.md` §13.1 fixes the Executive report at four pages regardless of scan size, which is what §10.4 relies on when a Technical report exceeds its limits.

---

# 8. Executive Report Page Budget

## 8.1 Four Pages, Enforced

`EXECUTIVE_REPORT.md` §13.1 allocates one page each to cover, risk and grade, impact and findings, and actions and trend.

## 8.2 Enforcement Is by Content Capping, Not by Truncation

`EXECUTIVE_REPORT.md` §13.2 caps top findings, business impacts, recommended actions, and trend bullets at five or fewer each.

The budget is met by bounding what is included rather than by cutting a rendered document. A truncated PDF would end mid-sentence; a capped one ends where it was designed to.

## 8.3 A Fifth Page Is a Defect

If an Executive report renders to five pages, the cause is a section exceeding its bounds — an AI narrative above its schema limit, or an uncapped list.

`../06_AI/PROMPTS.md` §8.3 enforces length bounds in the output schema rather than requesting them in the prompt, precisely so this cannot happen. A five-page Executive report is caught in testing as a schema or capping regression.

---

# 9. Typography and Fonts

## 9.1 Fonts Are Embedded

```
Sans   DejaVu Sans        subset, embedded
Mono   DejaVu Sans Mono   subset, embedded
```

## 9.2 Why Not the System Stack

`HTML_REPORT.md` §3.3 uses a system font stack because embedding would bloat every HTML file.

PDF is the opposite case. An unembedded font is substituted by the reader's PDF viewer, which changes metrics, reflows text, and can shift pagination — meaning the page numbers in the contents no longer match. `REPORT_ENGINE.md` §9.3 lists font substitution among the sources of non-determinism, and embedding removes it.

## 9.3 DejaVu Rather Than Inter

`../05_FRONTEND/DESIGN_SYSTEM.md` §5.1 uses Inter in the application.

DejaVu is used here for coverage: it includes the Latin Extended, Cyrillic, and Greek ranges that a report may need for an internationalized domain rendered in punycode form or a website name in a non-Latin script. `BRANDING.md` §5 accepts the divergence, and at 11pt on paper the difference is not noticeable.

## 9.4 Subsetting

Only glyphs present in the document are embedded, which keeps the font contribution to roughly 60–90 KB rather than several hundred.

## 9.5 Print Scale

| Element | Screen | Print |
|---------|-------:|------:|
| Body | 15px | 11pt |
| Small print | 13px | 9pt |
| Code | 14px | 9.5pt |
| Section heading | 20px | 14pt |
| Report title | 32px | 22pt |
| Cover score | 64px | 42pt |

## 9.6 Code Is 9.5pt, Not 9pt

A configuration block at 9pt on paper is at the edge of comfortable reading, and a reader transcribing an Nginx directive needs to distinguish `{` from `(` and `1` from `l`.

Half a point costs almost nothing in page count and removes a transcription risk.

---

# 10. Size and Memory

## 10.1 Limits

| Limit | Value |
|-------|------:|
| Chromium memory per instance | 1.5 GB |
| Render timeout | 90 seconds |
| Maximum output size | 40 MB |
| Maximum page count | 400 |
| Findings above which evidence is capped | 150 |

## 10.2 A Large Report Is a Real Case

A neglected WordPress site with 40 rules failing across multiple paths can produce 200 findings. With full evidence that is a 150-page document and a memory-intensive render.

`../04_API/reports.md` §7.4 shows the failure this produces and its guidance.

## 10.3 Evidence Is Capped Above 150 Findings

Beyond 150 findings, evidence blocks are omitted from findings ranked below the top 150 by priority, and the report states it:

```
┌──────────────────────────────────────────────────────────────┐
│  ⓘ  This report contains 214 findings. Evidence detail is      │
│     included for the 150 highest-priority findings. Generate    │
│     a report for a specific scan or use the JSON format for     │
│     complete evidence.                                          │
└──────────────────────────────────────────────────────────────┘
```

The statement is required. `../05_FRONTEND/TABLES.md` §9.3's reasoning applies: an omission that is not disclosed presents a partial document as complete.

## 10.4 Failure Guidance Is Specific

`../04_API/reports.md` §7.4 returns guidance suggesting an HTML report or a technical report without evidence.

| Failure | Guidance |
|---------|----------|
| Memory limit | Generate HTML, or Technical without evidence |
| Page limit | Generate JSON for the full data set |
| Timeout | Retry; if it recurs, generate HTML |

`REPORT_ENGINE.md` §11.3 does not retry a memory failure, because it will recur identically. The guidance directs to a format that will succeed, which is why the failure has a workaround rather than a dead end.

## 10.5 Concurrency

`../04_API/reports.md` §14.2 caps concurrent generations at 2 for Free and 10 for Premium.

At 1.5 GB per Chromium instance, ten concurrent large renders is 15 GB. `../10_DEPLOYMENT/` sizes workers accordingly, and without the cap ten simultaneous large reports would exhaust memory and fail all ten rather than queueing.

## 10.6 Typical Sizes

| Report | Findings | Size |
|--------|---------:|-----:|
| Executive | — | 180–320 KB |
| Technical without evidence | 14 | 500 KB–1.1 MB |
| Technical with evidence | 14 | 1.2–2.4 MB |
| Technical with evidence | 60 | 4–8 MB |
| Verification | — | 400–800 KB |

`EXPORTS.md` §5 streams downloads above 2 MB, and `../05_FRONTEND/REPORT_PAGE.md` §7.4 shows progress at that threshold.

---

# 11. Print Optimization

## 11.1 Colour Discipline Reduces Ink

Colour appears only in severity indicators. `HTML_REPORT.md` §6.5 notes the reasoning is legibility, and the ink saving is a genuine side benefit.

A report with coloured section headers, tinted table rows, and a coloured cover consumes substantially more ink and looks worse on a monochrome printer.

## 11.2 No Background Fills on Large Areas

```css
@media print {
  .card, .section, table   { background: none; }
  .code-block              { background: none; border: 1px solid #ccc; }
  .severity                { background: none; }
}
```

Backgrounds are replaced with borders. A tinted code block prints as a grey rectangle that reduces the legibility of the code inside it.

Severity badges lose their background tint and retain their icon, label, and a coloured border — which `../05_FRONTEND/ACCESSIBILITY.md` §8.1 makes sufficient, because severity never relies on colour alone.

## 11.3 Greyscale Is Verified

`../05_FRONTEND/ACCESSIBILITY.md` §12.5 makes greyscale rendering a release test, and for PDF it is a realistic scenario rather than a simulation — office printers are frequently monochrome.

Every severity level must remain distinguishable in greyscale by its icon and label.

## 11.4 Links Print Their URLs

`HTML_REPORT.md` §9.4 appends URLs after external links in print. `TECHNICAL_REPORT.md` §10.1 includes Knowledge Base references, and on paper a link text without its URL is unusable.

Internal anchors are excluded, and the contents uses page numbers instead.

## 11.5 Links Remain Clickable in the PDF

Chromium's print-to-PDF preserves anchors as PDF link annotations.

So the contents is navigable in a PDF viewer *and* carries page numbers for print. Both audiences are served by the same document.

---

# 12. Document Metadata

```
Title       Technical Security Report · example.com · Scan 26
Author      Sharma Digital
Subject     Passive security assessment of example.com
Keywords    security, wordpress, audit, inspectwp
Creator     InspectWP 1.0.3
Producer    InspectWP Report Engine
CreationDate 2026-07-31T11:43:11Z
```

## 12.1 Author Is the Generating Organization

`../04_API/profile.md` §3.2 supplies `company_name`, and `BRANDING.md` §8 uses it for attribution.

An agency's report should carry the agency as author. Falling back to `display_name`, then to "InspectWP" when neither is set.

## 12.2 `Creator` Records the Generator Version

Which makes `REPORT_ENGINE.md` §10's generator version recoverable from the file alone, without the InspectWP record. Useful when a report is questioned years later and only the artifact remains.

## 12.3 Tagged PDF

Chromium emits a tagged PDF with a structure tree derived from the HTML semantics.

That gives a PDF reader heading navigation, table structure, and reading order. `HTML_REPORT.md` §11 establishes the semantics; tagging carries them into the artifact, which is what makes a PDF report navigable with assistive technology rather than an image of text.

## 12.4 No Encryption or Restrictions

Reports are not password-protected and carry no permission restrictions.

A restricted PDF is an obstacle to the legitimate reader and no obstacle at all to anyone else. `SHARING.md` §5 places password protection on hosted share links, where it protects the transport rather than the file — and `STORAGE.md` §4 protects artifacts at rest.

---

# 13. PDF Report Rules

| Rule | Rationale |
|------|-----------|
| PDF renders the same HTML | One layout implementation; print behaviour exercised on every render |
| Two passes to resolve page numbers | A contents without page numbers is useless in print |
| Page-number columns reserved in pass one | Injection must not reflow |
| Chromium has no network access | A report contains scanned-site content |
| One instance per render | Process isolation between tenants |
| Chromium version pinned | Layout shifts change bytes |
| A4 default | Matches the primary audience |
| 11pt base | ~90 characters per line; keeps page counts reasonable |
| Every page identifies the report | Loose pages must be attributable |
| Cover has no running header | It duplicates more prominent information |
| Findings avoid page breaks | Severity and remediation stay together |
| Code blocks never split | A split directive is copied wrongly |
| Headings never orphaned | A common, avoidable defect |
| Table headers repeat | A multi-page table is otherwise unreadable |
| Executive report is four pages, capped not truncated | A truncated PDF ends mid-sentence |
| A fifth Executive page is a defect | Schema bounds exist to prevent it |
| Fonts embedded and subsetted | Substitution shifts pagination and breaks the contents |
| Code at 9.5pt | Removes a transcription risk for a negligible cost |
| Evidence capped above 150 findings, and disclosed | An undisclosed omission presents partial as complete |
| Memory failure is not retried | It recurs identically; guidance redirects |
| Concurrency capped | Ten large renders would exhaust memory |
| No background fills in print | A tinted block reduces legibility of its contents |
| Greyscale verified each release | Office printers are monochrome |
| Links print URLs and remain clickable | Both audiences from one document |
| Tagged PDF | Navigable with assistive technology |
| No encryption or permission restrictions | An obstacle to the legitimate reader only |

---

# 14. Summary

The PDF report renders the same HTML as the HTML report, through a print pipeline with a print stylesheet. That coupling means the two formats agree by construction rather than by discipline, and it means print behaviour is exercised on every PDF generation rather than depending on someone remembering to test it.

Two engineering details are less obvious than they look. Chromium runs twice, because page numbers in the table of contents cannot be known before layout — and the number columns are width-reserved in the first pass so that injecting them in the second cannot reflow the document and invalidate the positions just measured. Fonts are embedded and subsetted, unlike the HTML report's system stack, because an unembedded font is substituted by the reader's viewer, which changes metrics, shifts pagination, and leaves the contents page numbers pointing at the wrong pages.

Chromium renders with no network access, and that is a security control rather than a hardening default. A report contains evidence excerpts and header values reflected from a scanned website, and a browser rendering attacker-influenced content with network access could be induced to make requests. The Content Security Policy in `HTML_REPORT.md` §10.4 protects the reader's browser; this protects InspectWP's own.

Size is treated as a real constraint. A neglected site can produce 200 findings, and a 150-page report with full evidence is a memory-intensive render. Evidence is capped above 150 findings with an explicit statement of the omission, memory failures are not retried because they recur identically, and the failure guidance directs the user to a format that will succeed — so the limit has a workaround rather than a dead end.

---

# 15. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `HTML_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `BRANDING.md`
- `STORAGE.md`
- `EXPORTS.md`
- `SHARING.md`
- `../00_OVERVIEW/01_PRD.md`
- `../04_API/reports.md`
- `../04_API/profile.md`
- `../05_FRONTEND/DESIGN_SYSTEM.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../05_FRONTEND/TABLES.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/PROMPTS.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/profiles.md`
- `../10_DEPLOYMENT/`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial PDF Report Format specification |
