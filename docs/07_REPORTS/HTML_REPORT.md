# InspectWP - HTML Report

**Project:** InspectWP  
**Document:** HTML Report Format  
**Format:** `html`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the HTML report format: a single self-contained file that renders identically in any modern browser, offline, and on paper.

`../03_DATABASE/reports.md` §6 lists HTML among the Phase 1 formats. Its role is distinct from the PDF: HTML is the format a user archives, forwards, and searches, while PDF is the one they print or attach to a formal engagement summary.

Two constraints shape it. It must be genuinely self-contained, because a report opened offline or from an email attachment cannot fetch a stylesheet. And it must be safe to open, because `../04_API/reports.md` §9.5 notes that a report contains evidence excerpts and values reflected from the scanned website — content that is attacker-controlled in the relevant sense.

---

# 2. Scope

## In Scope

- Document structure
- Self-containment
- Layout and typography
- Navigation
- Interactive sections
- Responsive behaviour
- Print support
- Accessibility
- Escaping and content safety

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Generation pipeline | `REPORT_ENGINE.md` |
| Report contents per type | `TECHNICAL_REPORT.md`, `EXECUTIVE_REPORT.md`, `VERIFICATION_REPORT.md` |
| PDF rendering | `PDF_REPORT.md` |
| Branding tokens | `BRANDING.md` |
| Why it is served as an attachment | `../04_API/reports.md` §9.5 |
| In-application report viewing | `../05_FRONTEND/REPORT_PAGE.md` |

---

# 3. Self-Containment

## 3.1 One File, No External Requests

```
report.html
├── <style>          all CSS, inlined
├── <script>         minimal JS, inlined, optional
├── fonts            system font stack — no web fonts
├── icons            inline SVG
└── content          the report
```

| Excluded | Reason |
|----------|--------|
| External stylesheets | Fail offline and in email clients |
| Web fonts | Fail offline; a fallback shifts layout |
| Remote images | Fail offline; leak a request to the recipient's network |
| CDN scripts | Fail offline; a supply-chain surface |
| Analytics | A report must not phone home |

## 3.2 A Report Must Not Phone Home

The strongest reason for zero external requests is not offline capability.

A report is forwarded to a client, an auditor, or a developer at another organization. If opening it issued a request to an InspectWP-controlled host, InspectWP would learn when and from where a customer's security report was read. That is surveillance of a document the customer owns, and no analytics benefit justifies it.

`SHARING.md` §7 logs access to *hosted* shared links, which is a different thing — the owner opted into hosting and can see who retrieved it.

## 3.3 System Font Stack

```css
font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
             "Helvetica Neue", Arial, sans-serif;
font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo,
             Consolas, "Liberation Mono", monospace;
```

`../05_FRONTEND/DESIGN_SYSTEM.md` §5.1 uses Inter and JetBrains Mono in the application. The HTML report cannot, because embedding them as base64 would add several hundred kilobytes to every file and referencing them remotely violates §3.1.

`BRANDING.md` §5 accepts the divergence. A report in a system font is unremarkable; a report that fails to load its font and reflows is not.

## 3.4 Typical Size

| Report | Findings | Size |
|--------|---------:|-----:|
| Executive | — | 40–60 KB |
| Technical without evidence | 14 | 90–140 KB |
| Technical with evidence | 14 | 150–250 KB |
| Technical with evidence | 60 | 400–700 KB |
| Verification | — | 60–100 KB |

Small enough to email. `PDF_REPORT.md` §10 notes that PDF is the format with a size ceiling; HTML scales more gracefully.

---

# 4. Document Structure

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow, noarchive">
  <meta name="referrer" content="no-referrer">
  <title>Technical Security Report · example.com · Scan 26</title>
  <style>/* … */</style>
</head>
<body>
  <a class="skip-link" href="#main">Skip to report content</a>

  <header class="cover" role="banner">…</header>

  <nav class="toc" aria-label="Report sections">…</nav>

  <main id="main">
    <section id="scan-overview" aria-labelledby="h-scan-overview">…</section>
    <section id="security-score" aria-labelledby="h-security-score">…</section>
    <section id="findings" aria-labelledby="h-findings">…</section>
    <!-- one section per finding -->
    <section id="finding-fil-006" aria-labelledby="h-fil-006">…</section>
  </main>

  <footer role="contentinfo">…</footer>
</body>
</html>
```

## 4.1 `noindex` Is Mandatory

A report contains a named website's security weaknesses. If a user places one on a web server — which happens, because HTML is convenient to host — it must not be indexed.

`SHARING.md` §6 applies the same header to hosted shared links, and `../04_API/reports.md` §13 lists `noindex` among the fixed constraints for Phase 2 sharing.

## 4.2 `referrer: no-referrer`

Every external reference in a report is a Knowledge Base citation — OWASP, MITRE, IETF, MDN.

Without this, clicking one sends the report's URL as a referrer. If the report is hosted, that URL identifies the customer's report to a third party.

## 4.3 The Title Is Descriptive

`Technical Security Report · example.com · Scan 26` becomes the browser tab, the bookmark, and the printed page header.

`../05_FRONTEND/ROUTING.md` §13 applies the same reasoning to application titles: a user working across several client sites needs to tell documents apart.

---

# 5. Navigation

## 5.1 Table of Contents

```
┌──────────────────────────────────────────────────────────────┐
│  Contents                                                     │
│                                                               │
│  Scan overview                                                 │
│  Security score                                                │
│  Category breakdown                                            │
│  Findings summary                                              │
│  Suggested remediation sequence                                 │
│                                                               │
│  Findings                                                      │
│    ⬢ Environment File Exposure                    FIL-006      │
│    ⚠ Missing Content-Security-Policy              HDR-002      │
│    ⚠ TRACE Method Enabled                         SRV-002      │
│    …                                                          │
│                                                               │
│  Infrastructure                                                │
│  Scan statistics                                               │
│  Report information                                            │
└──────────────────────────────────────────────────────────────┘
```

Anchor links to section identifiers. `TECHNICAL_REPORT.md` §8.1 makes the findings table an index, and in HTML it is a set of links rather than page numbers.

## 5.2 Findings Have Stable Anchors

```
#finding-fil-006
#finding-hdr-002
```

Derived from the rule identifier rather than from a sequence number or a UUID.

That makes a link to a specific finding stable and meaningful. A developer can be sent `report.html#finding-fil-006` and land on the finding, and the anchor is readable enough to be quoted in a message.

Where a scan produces several findings from one rule, a suffix disambiguates: `#finding-fil-006-2`.

## 5.3 Severity Markers in the Contents

The contents carries severity indicators so a reader can navigate by priority rather than by name. It is the only place other than the findings sections where colour appears.

## 5.4 A Back-to-Contents Link per Section

```html
<a class="to-contents" href="#contents">Back to contents</a>
```

Rendered at the end of each finding section, hidden in print. In a 40-section document, scrolling back is otherwise the only way to move between findings.

## 5.5 No Sticky Navigation

The contents is a block at the top, not a fixed sidebar.

A sticky element consumes viewport on a phone, complicates print, and requires JavaScript to behave well. A block that appears once and is linked from every section achieves the same result with none of that.

---

# 6. Layout

## 6.1 Single Column

```
┌──────────────────────────────────────────────┐
│              max-width 52rem                  │
│                                              │
│   Content is a single column, centred.        │
│   Tables and code blocks may exceed it and    │
│   scroll within their own container.          │
│                                              │
└──────────────────────────────────────────────┘
```

## 6.2 A 52rem Measure

Roughly 90 characters at the report's base size — wider than the 72ch prose measure in `../05_FRONTEND/DESIGN_SYSTEM.md` §6.3, because a report contains tables and code that need width.

## 6.3 Base Size Is 15px

Between the application's 14px interface size and its 16px prose size (`../05_FRONTEND/DESIGN_SYSTEM.md` §5.3).

A report is read rather than scanned, which argues for larger. It also contains dense tables, which argues for smaller. 15px prints legibly at A4 without adjustment, which settles it.

## 6.4 Section Rhythm

| Element | Spacing |
|---------|---------|
| Between top-level sections | 3rem |
| Between finding sections | 2.5rem, with a rule above |
| Within a finding, between blocks | 1.25rem |
| Paragraph spacing | 0.75rem |

`../05_FRONTEND/DESIGN_SYSTEM.md` §3.3 uses whitespace and hairline rules rather than colour to establish hierarchy, and the report follows the same approach.

## 6.5 Colour Is Severity Only

`BRANDING.md` §4 carries the report palette, which is the application palette from `../05_FRONTEND/DESIGN_SYSTEM.md` §4.1.

Across an entire report the only colour appears in severity badges, severity counts, and the contents markers. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to severity, and a 40-page document is where that restriction pays off most — a red badge is findable by scanning a printed page.

## 6.6 Light Only

The report has no dark mode.

`prefers-color-scheme` would produce a document that looks different for the sender and the recipient, and a dark-background report printed on paper wastes ink and reads badly. `../05_FRONTEND/THEMING.md` §11.1 makes the same choice for email templates.

---

# 7. Interactive Sections

## 7.1 JavaScript Is Optional and Minimal

The report is fully readable with JavaScript disabled. Interactivity is progressive enhancement.

| Feature | Without JS |
|---------|------------|
| Collapsible evidence | Expanded |
| Collapsible finding sections | Expanded |
| Copy button on code blocks | Absent; text selectable |
| In-page filter | Absent; all findings shown |

## 7.2 Collapsible Evidence Uses `<details>`

```html
<details open>
  <summary>Evidence</summary>
  <div class="evidence">…</div>
</details>
```

Native `<details>` rather than scripted toggling. It works without JavaScript, is keyboard operable, is announced correctly by screen readers, and prints expanded.

`open` by default, because a collapsed evidence block in a report requires the reader to discover that evidence exists. `TECHNICAL_REPORT.md` §10.3 makes evidence the credibility layer, and hiding it by default would undercut that.

## 7.3 Copy Buttons on Configuration Blocks

```html
<div class="code-block">
  <pre><code>location ~ /\. { deny all; return 404; }</code></pre>
  <button type="button" class="copy" aria-label="Copy configuration">Copy</button>
</div>
```

`../05_FRONTEND/FINDINGS_PAGE.md` §8.7 gives the reason: a user hand-typing an Nginx block will make a mistake, and the resulting failure looks like the guidance being wrong.

Hidden in print.

## 7.4 An In-Page Severity Filter

```
Show:  [ ✓ ] Critical  [ ✓ ] High  [ ✓ ] Medium  [ ✓ ] Low  [ ✓ ] Info
```

Hides finding sections by severity. Useful on a 60-finding report.

| Constraint | Reason |
|------------|--------|
| All checked by default | A filtered default would hide findings silently |
| State is not persisted | A reopened report must show everything |
| Hidden in print | Print must always be complete |
| Counts remain unchanged | Hiding a section must not alter a stated total |

The last is the important one. `../05_FRONTEND/TABLES.md` §9.3 warns that a filtered view reading as an all-clear is the most consequential empty-state error, and a filter that changed the summary counts would produce exactly that in a document.

## 7.5 No Search Box

Browsers have find-in-page, and it searches the whole document including collapsed `<details>` in current browsers.

A custom search would need an index, would not cover text the browser already searches, and would break when JavaScript is disabled.

---

# 8. Responsive Behaviour

| Viewport | Behaviour |
|----------|-----------|
| Under 640px | Single column; tables become definition lists; contents collapses |
| 640–1024px | Single column; tables scroll horizontally within their container |
| Above 1024px | Centred 52rem column |

## 8.1 Tables Become Definition Lists on Narrow Screens

```
Desktop
Severity  Finding                    Rule      Scans
⬢ Crit    Environment File Exposure  FIL-006      4

Mobile
Environment File Exposure
Severity   ⬢ Critical
Rule       FIL-006
Scans      4
```

`../05_FRONTEND/RESPONSIVE_DESIGN.md` §6.2 gives the reasoning: a table scrolled sideways on a phone hides the column that identifies the row.

## 8.2 Code Blocks Scroll

Configuration blocks scroll horizontally within their container rather than wrapping.

Wrapping a configuration directive risks a reader copying a broken value. `../05_FRONTEND/ACCESSIBILITY.md` §9.4 permits container-scoped horizontal scrolling for content requiring a specific layout, and this is that case.

## 8.3 Mobile Matters More Than Expected

A report forwarded by email is frequently first opened on a phone. A report that is unreadable there will not be read at all, whatever it looks like on a desktop.

---

# 9. Print Support

## 9.1 Print Is a First-Class Target

`README.md` §2.6 states it: an HTML report that renders badly when printed has failed, because a substantial fraction of security reports become paper in a meeting.

## 9.2 Print Stylesheet

```css
@media print {
  .toc,
  .to-contents,
  .copy,
  .severity-filter,
  .skip-link          { display: none; }

  details             { display: block; }
  details > summary   { list-style: none; }

  body                { font-size: 11pt; max-width: none; }

  .cover              { break-after: page; }
  .finding            { break-inside: avoid; }
  h2, h3              { break-after: avoid; }
  table               { break-inside: auto; }
  thead               { display: table-header-group; }

  a[href^="http"]::after { content: " (" attr(href) ")"; font-size: 9pt; }
  a[href^="#"]::after    { content: none; }

  @page {
    size: A4;
    margin: 18mm 16mm;
  }
}
```

## 9.3 All `<details>` Print Expanded

A collapsed section in a printed document is content that simply does not exist for the reader.

## 9.4 External URLs Are Printed

`a[href^="http"]::after` appends the URL after the link text.

`TECHNICAL_REPORT.md` §10.1 includes Knowledge Base references, and on paper a link is unusable without its URL. Internal anchors are excluded, because printing `(#finding-fil-006)` after every contents entry would be noise.

## 9.5 Findings Avoid Page Breaks

`break-inside: avoid` on a finding block keeps a finding on one page where it fits.

A finding split across a page boundary separates its severity from its remediation, which is exactly the pairing a reader needs together. Long findings break, but the header, evidence, and remediation blocks each avoid internal breaks.

## 9.6 Table Headers Repeat

`thead { display: table-header-group; }` repeats a header row on each page.

A still-present table spanning three pages is unreadable without it — the reader loses which column is severity and which is scan count.

## 9.7 Print Is Tested, Not Assumed

`PDF_REPORT.md` §4 renders PDF from this same HTML with this stylesheet, so print behaviour is exercised on every PDF generation.

That coupling is deliberate: a print regression is caught by PDF tests rather than requiring someone to remember to print an HTML report.

---

# 10. Escaping and Content Safety

## 10.1 The Threat

A report contains values from a scanned website:

| Field | Attacker-Controllable |
|-------|:---------------------:|
| Evidence excerpts | ✔ |
| Detected values | ✔ |
| Header values | ✔ |
| HTML content extracts | ✔ |
| Server banners | ✔ |
| Redirect URLs | ✔ |

Anyone who can put content on a website InspectWP scans can put content into an InspectWP report.

## 10.2 Three Layers

```
Layer 1 — Sanitizer at load
  REPORT_ENGINE.md §4.4
  Control characters, bidirectional overrides, length caps

Layer 2 — Jinja2 autoescaping
  REPORT_ENGINE.md §7.1
  HTML-escapes every interpolated value

Layer 3 — Content Security Policy
  §10.4
  Blocks execution even if escaping failed
```

## 10.3 Autoescaping Is Never Bypassed

```jinja
{# ✅ #}
<code>{{ finding.detected_value }}</code>

{# ❌ never #}
<code>{{ finding.detected_value | safe }}</code>
```

The `safe` filter is forbidden on any value derived from scan data. It is permitted only on report-generated markup constructed by the engine itself, and a lint rule enforces the distinction.

## 10.4 A Content Security Policy Meta Tag

```html
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none';
               style-src 'unsafe-inline';
               script-src 'unsafe-inline';
               img-src data:;
               font-src 'none';
               connect-src 'none';
               form-action 'none';
               base-uri 'none'">
```

| Directive | Effect |
|-----------|--------|
| `default-src 'none'` | No external resource of any kind |
| `connect-src 'none'` | No fetch, XHR, or WebSocket |
| `img-src data:` | Inline SVG only |
| `form-action 'none'` | No submission target |
| `base-uri 'none'` | No base-tag injection |

`'unsafe-inline'` is required because the styles and scripts are inlined, which is the point of §3.1. That weakens the policy against injected inline script — which is why it is the third layer rather than the only one.

`connect-src 'none'` is the directive that matters most: even a successful injection cannot exfiltrate the report's contents.

## 10.5 Why the Application Still Does Not Render This Inline

`../04_API/reports.md` §9.5 serves HTML reports as attachments, and `../05_FRONTEND/REPORT_PAGE.md` §6.2 has the application viewer render from API data instead.

The three layers here make the standalone file safe to open. They do not make it safe to render *inside the application origin*, because a successful injection there would execute in a context holding the user's session — and no CSP applied to embedded content is a stronger guarantee than not embedding it.

## 10.6 Length Caps Bound Payloads

| Field | Cap |
|-------|----:|
| Evidence excerpt | 512 characters |
| Detected value | 200 characters |
| Header value | 200 characters |
| HTML extract | 300 characters |
| Server banner | 100 characters |

Matching `../06_AI/CONTEXT_ENGINE.md` §9.1. Bounded document size, and bounded injection payloads independent of any pattern matching.

---

# 11. Accessibility

`../05_FRONTEND/ACCESSIBILITY.md` §3 targets WCAG 2.2 AA for the application, and the report meets the same standard.

| Requirement | Implementation |
|-------------|----------------|
| Language declared | `<html lang="en">` |
| Skip link | To `#main` |
| Landmarks | `banner`, `navigation`, `main`, `contentinfo` |
| One `h1` | The report title |
| No skipped heading levels | `h1` → `h2` → `h3` |
| Semantic tables | `<th scope>`, `<caption>` |
| Severity not colour-only | Icon plus text label |
| Colour contrast | AA in the report palette |
| Keyboard operable | `<details>`, buttons, links |
| Visible focus | 2px ring, 2px offset |
| Icon-only buttons labelled | `aria-label` on copy buttons |
| Functional at 200% zoom | `rem`-based |
| Reflows at 320px | §8 |
| No motion | Nothing animates |

## 11.1 Severity Is Never Colour Alone

```html
<span class="severity severity--critical">
  <svg aria-hidden="true">…</svg>
  Critical
</span>
```

`../05_FRONTEND/ACCESSIBILITY.md` §8.1 explains why this matters most in a security product: roughly one in twelve men has a form of colour vision deficiency, and the red-orange region of the severity ramp is where it is most limiting.

In a printed greyscale report it is the only thing that works at all.

## 11.2 Tables Have Captions

```html
<table>
  <caption>Findings still present in scan 26</caption>
  <thead><tr><th scope="col">Severity</th>…</tr></thead>
</table>
```

Visually hidden. `../05_FRONTEND/TABLES.md` §4.4 makes captions required rather than optional, and a screen reader user needs to know what a table contains before navigating it.

## 11.3 Greyscale Is the Test

`../05_FRONTEND/ACCESSIBILITY.md` §12.5 calls greyscale rendering the cheapest and most revealing accessibility test available.

For a report it is also a realistic scenario rather than a simulation: reports are printed on monochrome office printers routinely.

---

# 12. HTML Report Rules

| Rule | Rationale |
|------|-----------|
| One file, zero external requests | Offline capability, and a report must not phone home |
| System font stack | Embedding fonts bloats; referencing them breaks self-containment |
| `noindex` on every report | Reports get hosted, and must not be indexed |
| `referrer: no-referrer` | A hosted report's URL must not reach a third party |
| Single column, 52rem | Prose plus tables and code |
| 15px base | Reads well on screen and prints legibly at A4 |
| Light only | A dark report prints badly and differs for the recipient |
| Colour is severity only | Findable by scanning a printed page |
| Fully readable without JavaScript | Progressive enhancement only |
| `<details>` for collapsible content | Native, keyboard operable, prints expanded |
| Evidence expanded by default | Hiding the credibility layer undercuts it |
| Filter state not persisted, print unfiltered | A filtered document must not read as complete |
| Filters never change stated counts | A filtered all-clear is the worst error |
| No custom search | Browsers already do it better |
| Stable anchors from rule identifiers | A link to a finding must be quotable |
| Tables become definition lists under 640px | Sideways scroll hides the identifying column |
| Code blocks scroll rather than wrap | Wrapping risks a broken copied value |
| Print stylesheet expands all details | Collapsed content does not exist on paper |
| External URLs printed after links | A paper link is unusable without its URL |
| Findings avoid page breaks | Severity and remediation must stay together |
| Table headers repeat across pages | A three-page table is unreadable otherwise |
| Autoescaping never bypassed on scan data | Layer 2 of injection defence |
| CSP with `connect-src 'none'` | Injection cannot exfiltrate |
| Still not rendered inline in the application | Not embedding beats any embedded CSP |
| Length caps on scanned-site values | Bounded size and bounded payloads |
| WCAG 2.2 AA | Same standard as the application |
| Severity carries an icon and a label | The only thing that works in greyscale |

---

# 13. Summary

The HTML report is one self-contained file with zero external requests. The obvious reason is offline capability, but the stronger one is that a report is forwarded to clients, auditors, and third-party developers — and if opening it issued a request to an InspectWP host, InspectWP would learn when and from where a customer's security report was read. That is surveillance of a document the customer owns.

Print is a first-class target rather than an afterthought. The print stylesheet expands every collapsed section, appends URLs after external links, keeps findings from splitting across page boundaries, and repeats table headers — and because `PDF_REPORT.md` renders PDF from this same HTML with this same stylesheet, print behaviour is exercised on every PDF generation rather than depending on someone remembering to test it.

Content safety uses three layers, because the report contains values from a scanned website and anyone who can put content on a site InspectWP scans can put content into an InspectWP report. Sanitization at load, Jinja2 autoescaping with the `safe` filter forbidden on scan data, and a Content Security Policy whose `connect-src 'none'` means even a successful injection cannot exfiltrate the document. Those layers make the standalone file safe to open — and deliberately do not make it safe to render inside the application origin, which is why `../05_FRONTEND/REPORT_PAGE.md` §6.2 composes the in-app view from API data instead.

One interactive detail carries real weight. The in-page severity filter never alters the stated counts, because `../05_FRONTEND/TABLES.md` §9.3 identifies a filtered view reading as an all-clear as the most consequential presentation error available — and in a document handed to a client, a summary that agreed with a filtered body would be a false statement about their security posture.

---

# 14. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `BRANDING.md`
- `SHARING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../04_API/reports.md`
- `../05_FRONTEND/DESIGN_SYSTEM.md`
- `../05_FRONTEND/THEMING.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../05_FRONTEND/RESPONSIVE_DESIGN.md`
- `../05_FRONTEND/TABLES.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../06_AI/CONTEXT_ENGINE.md`
- `../03_DATABASE/reports.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial HTML Report Format specification |
