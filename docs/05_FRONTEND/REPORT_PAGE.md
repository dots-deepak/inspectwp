# InspectWP - Report Page

**Project:** InspectWP  
**Document:** Report Screens  
**Routes:** `/reports`, `/reports/[reportId]`, `/websites/[websiteId]/reports`, `/scans/[scanId]/reports`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the report screens — where a user generates, reviews, downloads, and shares the documents InspectWP produces.

Reports are the product's deliverable. Findings are consumed inside the application; a report is what an agency hands to a client, what a consultant attaches to an engagement summary, and what a compliance officer files. `../03_DATABASE/reports.md` §1 describes them as the presentation layer, and `../04_API/reports.md` §1 notes that they are where InspectWP's output leaves the platform.

That gives this screen an unusual property. A downloaded PDF exists outside InspectWP's control, may already have been recorded by whoever received it, and cannot be corrected after the fact. The interface therefore treats reports as immutable artifacts rather than as views — and one design decision follows directly from it, explained in §6: report *views* are rendered from API data, and report *HTML* is never rendered in the application.

---

# 2. Scope

## In Scope

- The report list
- Report generation
- Report types and their audiences
- The report viewer
- Download and integrity verification
- Regeneration
- Deletion
- Sharing (Phase 2)
- AI summary presentation

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Report content, layout, and templates | `../07_REPORTS/` |
| Scan detail | `WEBSITE_PAGE.md` §8 |
| Findings presentation | `FINDINGS_PAGE.md` |
| AI generation | `../06_AI/` |
| Table mechanics | `TABLES.md` |
| Download transport | `API_CLIENT.md` §12 |

---

# 3. Routes and Entry Points

| Route | Scope |
|-------|-------|
| `/reports` | Every report across the account |
| `/websites/[websiteId]/reports` | One website, across its scans |
| `/scans/[scanId]/reports` | One scan |
| `/reports/[reportId]` | One report |

Generation is initiated from a scan, because `../04_API/reports.md` §4 roots creation at `POST /scans/{scan_id}/reports` — a report cannot exist without a completed scan.

---

# 4. Report List

## 4.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Reports                                                             │
│                                                                      │
│  Type ▾   Format ▾   Website ▾   Date range ▾                         │
│                                                                      │
│  ┌───────────┬────────────┬────────┬───────┬──────────┬───────────┐  │
│  │ Website   │ Type       │ Format │ Score │ Generated│           │  │
│  ├───────────┼────────────┼────────┼───────┼──────────┼───────────┤  │
│  │example.com│ Technical  │ PDF    │  82   │ 2h ago   │ ⬇  ⋯      │  │
│  │example.com│ Executive  │ PDF    │  82   │ 2h ago   │ ⬇  ⋯      │  │
│  │store.exa… │ Verification│ HTML  │  64   │ 1d ago   │ ⬇  ⋯      │  │
│  │blog.exam… │ Technical  │ JSON   │  91   │ 3d ago   │ ⬇  ⋯      │  │
│  │example.com│ Technical  │ PDF    │  ⟳ Generating…   │           │  │
│  └───────────┴────────────┴────────┴───────┴──────────┴───────────┘  │
│                                                                      │
│                        [ Load more ]                                 │
└──────────────────────────────────────────────────────────────────────┘
```

Filters and sorts from `../04_API/FILTERING_AND_SORTING.md` §5.5, default sort `-generated_at`.

## 4.2 The Score Is the Scan's Snapshot

The score column shows `security_score` from the report, which `../04_API/reports.md` §3.1 captures at generation time.

A report generated from scan #24 shows 79 even if the website now scores 82. That is correct: the report documents a point in time, and showing the current score would misrepresent what the recipient of that PDF is looking at.

## 4.3 Generating Reports Appear in the List

A report with `status: generating` occupies its row with a progress indicator rather than being hidden until complete. `../04_API/reports.md` §7.5 puts typical generation at 5–15 seconds for PDF, which is long enough that a user who initiated it and sees nothing will initiate it again.

The row polls the report resource at two seconds, per `../04_API/reports.md` §7.1, and stops on `is_terminal`.

## 4.4 Failed Reports Show Their Reason

```
│ example.com │ Technical │ PDF │ ⚠ Failed │ 1h ago │ ⟳ ⋯ │
              PDF rendering exceeded the memory limit
```

`../04_API/reports.md` §7.4 returns `200 OK` with a populated `failure` object, and includes `guidance` — for this failure, suggesting an HTML report or a technical report without evidence to reduce document size.

The regenerate action is offered when `failure.retryable` is `true`.

---

# 5. Generating a Report

## 5.1 The Dialogue

```
┌──────────────────────────────────────────────────────────────────┐
│  Generate report                                                 │
│                                                                  │
│  example.com · scan #26 · score 82 · 14 findings                  │
│                                                                  │
│  Report type                                                     │
│  ┌──────────────────────────┐  ┌──────────────────────────┐      │
│  │ ● Technical              │  │ ○ Executive              │      │
│  │   Full findings,         │  │   Risk summary for       │      │
│  │   evidence, and          │  │   stakeholders. No       │      │
│  │   remediation for        │  │   technical detail.      │      │
│  │   developers.            │  │   Premium               │      │
│  └──────────────────────────┘  └──────────────────────────┘      │
│  ┌──────────────────────────┐                                    │
│  │ ○ Verification           │                                    │
│  │   What changed since a   │                                    │
│  │   previous scan.         │                                    │
│  └──────────────────────────┘                                    │
│                                                                  │
│  Format      ( • ) PDF   (   ) HTML   (   ) JSON                  │
│                                                                  │
│  [ ✓ ] Include evidence for each finding                          │
│  [ ✓ ] Include AI summary                                         │
│                                                                  │
│                              [ Cancel ]  [ Generate report ]     │
└──────────────────────────────────────────────────────────────────┘
```

## 5.2 Type Descriptions Name Their Audience

Each option states who the report is for. `../04_API/reports.md` §6.2 makes the Executive report deliberately exclude evidence and per-finding remediation, and a user choosing blind would pick Technical every time and then wonder why the forty-page document is unsuitable for their client's finance director.

## 5.3 Defaults Come From the Profile

`report_type` and `report_format` default to the user's `default_report_type` and `default_report_format`, per `../04_API/reports.md` §5.1 and `../04_API/profile.md` §9.

This is the one case where a profile preference supplies a request default rather than only affecting presentation. `../04_API/profile.md` §9 notes the distinction explicitly: an explicit client value is unaffected.

## 5.4 Format Availability Is Enforced in the Interface

| Type | PDF | HTML | JSON |
|------|:---:|:----:|:----:|
| Technical | ✔ | ✔ | ✔ |
| Executive | ✔ | ✔ | ✖ |
| Verification | ✔ | ✔ | ✔ |

Selecting Executive disables JSON with a tooltip. `../04_API/reports.md` §6.4 explains why the combination does not exist: an executive report's value is in prose and layout, and a JSON serialization of it would be a strictly worse technical report.

Disabling rather than allowing the selection prevents a `422 report_format_unsupported`, per `ARCHITECTURE.md` §13.

## 5.5 Plan Gating

```
┌──────────────────────────┐
│ ○ Executive        🔒     │
│   Risk summary for       │
│   stakeholders.          │
│   Available on Premium   │
└──────────────────────────┘
```

`../04_API/reports.md` §14.1 makes Executive reports a Premium capability. The option is shown, disabled, and labelled with an upgrade path rather than hidden — a user evaluating the product should be able to see what a paid plan includes.

## 5.6 Reuse Is Surfaced, Not Hidden

```
┌──────────────────────────────────────────────────────────────────┐
│  ⓘ  A Technical PDF already exists for this scan, generated       │
│     2 hours ago.                                                  │
│                                                                  │
│     Completed scans are immutable, so the report would be         │
│     identical.                                                    │
│                                                                  │
│              [ Open existing ]      [ Generate anyway ]           │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/reports.md` §5.3 returns the existing report with `reused: true` rather than generating a duplicate, and §5.3 explains why: a report generated from an immutable scan with identical options is byte-for-byte reproducible.

Telling the user this is better than silently returning an old report, which would look like the button not working. And the explanation is genuinely informative — it communicates that scan results do not drift, which is a property users do not assume.

## 5.7 Verification Reports Need a Baseline

```
Compare against    [ Scan #25 — 79 · 1 day ago      ▾ ]
```

Defaults to the previous completed scan, per `../04_API/reports.md` §6.3. If the website has only one completed scan, the Verification option is disabled with the reason.

---

# 6. The Report Viewer

## 6.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Dashboard / Client A / example.com / Reports / Technical             │
│                                                                      │
│  Technical Security Report                    [ ⬇ Download PDF ]  ⋯  │
│  example.com · scan #26 · generated 2 hours ago                       │
│  18 pages · 1.8 MB · generator v1.0.3                                 │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────────────┐│
│  │  Overview                                                        ││
│  │                                                                  ││
│  │       82        ⬢ 1   ⚠ 3   ⓘ 6   ⓘ 4                            ││
│  │       B         14 findings · 47 checks · 33 passed               ││
│  │                                                                  ││
│  │  Executive summary                                     ✨ AI      ││
│  │  This website has strong transport security but is missing         ││
│  │  several browser protection headers. One critical issue            ││
│  │  requires immediate attention…                                    ││
│  │  ──────────────────────────────────────────────────────────────  ││
│  │  Findings                                                        ││
│  │                                                                  ││
│  │  ⬢ Critical  Environment File Exposure               FIL-006  ▾  ││
│  │  ⚠ High      Missing Content-Security-Policy         HDR-002  ▾  ││
│  │  ⚠ High      TRACE Method Enabled                    SRV-002  ▾  ││
│  │  …                                                               ││
│  └──────────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────────┘
```

## 6.2 The Viewer Renders From API Data, Not From Report HTML

This is the defining decision of the screen.

`../04_API/reports.md` §9.5 serves HTML reports with `Content-Disposition: attachment` rather than inline, and states the reason: an HTML report is a self-contained document containing scan output, including evidence excerpts and values reflected from the scanned website. Rendering it inline from the API origin would execute untrusted content in a security context — a stored cross-site scripting risk against InspectWP itself.

`../01_ARCHITECTURE/ARCHITECTURE.md` §16 requires never trusting user input, and content harvested from a scanned website is user input in the relevant sense. A security auditing product that could be compromised through the site it audited would be a serious failure.

So the viewer composes the same content from the same API resources the report was generated from:

| Section | Source |
|---------|--------|
| Score and grade | `GET /scans/{id}/summary` |
| Category breakdown | Same |
| Executive summary and AI narrative | Same |
| Findings | `GET /scans/{id}/findings` |
| Evidence | `GET /findings/{id}/evidence` |
| Guidance | `GET /findings/{id}/guidance` |
| Comparison | `GET /scans/{id}/comparison` |

The report artifact itself is only ever downloaded.

## 6.3 The Viewer and the Artifact Agree by Construction

Because both are built from the same immutable scan and the same version-pinned Knowledge Base references, the viewer and the downloaded PDF contain the same findings, evidence, and guidance.

`../04_API/reports.md` §10.4 guarantees this on the generation side: the scan is immutable under `ADR-010`, findings pin `knowledge_base_version`, and generation reads from the Scan Artifact. The viewer inherits the same guarantees by reading the same resources.

Layout differs, and `generator_version` is displayed so a difference between the on-screen view and an older downloaded artifact is explainable rather than mysterious.

## 6.4 Findings Expand In Place

```
⬢ Critical  Environment File Exposure                 FIL-006  ▾
├─────────────────────────────────────────────────────────────────┤
│  Evidence                                                       │
│  GET https://example.com/.env → 200 · 412 bytes                  │
│  Matched: DB_PASSWORD=                                          │
│                                                                 │
│  Remediation                          30 minutes · Medium        │
│  1. Deny public access, or move the file outside the root.        │
│  2. Rotate every credential it contained.                         │
│  …                                                              │
│                                                                 │
│  Nginx                                                          │
│  location ~ /\. { deny all; return 404; }              [📋]      │
└─────────────────────────────────────────────────────────────────┘
```

Evidence and guidance are fetched on expansion, using the same components as `FINDINGS_PAGE.md` §7 and §8. One implementation serves both screens, so the report view and the findings view cannot present the same finding differently.

## 6.5 Verification Report View

```
┌──────────────────────────────────────────────────────────────────────┐
│  Verification Report                                                 │
│  example.com · scan #24 → scan #26                                    │
│                                                                      │
│  Score  79 → 82   ▲ +3           Grade  C → B                         │
│                                                                      │
│  ✓ Resolved (2)                                                      │
│  ⚠ Introduced (1)                                                    │
│  ↻ Reappeared (0)                                                    │
│  = Still present (12)                                                │
└──────────────────────────────────────────────────────────────────────┘
```

Uses the same comparison components as `WEBSITE_PAGE.md` §8.4, from the same `GET /scans/{id}/comparison` endpoint.

`../04_API/reports.md` §6.3 notes that the Verification report is built from the same server-side comparison logic, so the report and the dashboard cannot disagree. Sharing the components extends that guarantee to the interface.

---

# 7. Download

## 7.1 The Action

```
[ ⬇ Download PDF ]
```

## 7.2 Downloads Pass Through the API Client

```tsx
async function handleDownload() {
  setDownloading(true)
  try {
    const blob = await downloadReport(report.report_id)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = suggestedFilename(report)
    anchor.click()
    URL.revokeObjectURL(url)
  } finally {
    setDownloading(false)
  }
}
```

A plain anchor `href` cannot be used, because the endpoint requires the `Authorization` header. `../04_API/reports.md` §9 is the one endpoint that does not return JSON, and it is authenticated like every other.

`URL.revokeObjectURL` is called immediately. Report blobs are multi-megabyte, and leaked object URLs accumulate for the document's lifetime — `API_CLIENT.md` §12 records the requirement.

## 7.3 Filenames Are Descriptive

```
example.com-technical-security-report-scan-26-2026-07-31.pdf
```

`../04_API/reports.md` §9.2 supplies a `Content-Disposition` filename, and the client uses it. A user downloading reports for six client sites needs to tell them apart in a downloads folder, and `report.pdf` does not.

## 7.4 Progress for Large Downloads

```
┌──────────────────────────────────────────┐
│  ⬇  Downloading report                   │
│  ████████████░░░░░░░░  1.1 MB of 1.8 MB  │
└──────────────────────────────────────────┘
```

Shown when `file_size_bytes` exceeds 2 MB. `../04_API/reports.md` §9.3 streams artifacts and supports range requests, so an interrupted download can resume.

## 7.5 Integrity Verification Is Offered

```
⋯  Verify checksum
```

```
┌──────────────────────────────────────────────────────────────┐
│  Report integrity                                            │
│                                                              │
│  SHA-256                                                     │
│  9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a…  │
│                                                       [📋]    │
│  Verify a downloaded file matches this value:                 │
│  shasum -a 256 example.com-technical-…-26.pdf         [📋]    │
└──────────────────────────────────────────────────────────────┘
```

`../04_API/reports.md` §9.4 returns the checksum on the resource and as `X-Checksum-SHA256`, because a report is evidence and one presented to a client or an auditor should be verifiable as unmodified since generation.

Surfacing the verification command makes the capability usable rather than theoretical. It is a niche feature that matters enormously to the few users who need it — a consultant whose report is disputed can prove the file is the one InspectWP produced.

---

# 8. AI Summary

## 8.1 Presentation

```
┌──────────────────────────────────────────────────────────────────┐
│  Executive summary                                     ✨ AI      │
│                                                                  │
│  This website has strong transport security but is missing         │
│  several browser protection headers. One critical issue            │
│  requires immediate attention: an environment configuration        │
│  file is publicly accessible and may expose database               │
│  credentials.                                                     │
│                                                                  │
│  Recommended priorities                                          │
│  1. Remove or block public access to the exposed environment file  │
│  2. Add a Content-Security-Policy header                          │
│  3. Set Secure and SameSite attributes on session cookies         │
│                                                                  │
│  Generated by llama3.1:8b from the findings above                 │
└──────────────────────────────────────────────────────────────────┘
```

## 8.2 AI Content Is Marked and Attributed

The `✨ AI` marker and the model attribution are required. `../04_API/scans.md` §12.4 returns `provider` and `model` because `ADR-015` mandates provider abstraction, and a reader should be able to tell which parts of a document were generated.

That transparency matters most in a report handed to a client, where the reader did not choose the tool and cannot ask how a paragraph was produced.

## 8.3 AI Never Alters the Findings

`../04_API/scans.md` §12.4 and `../03_DATABASE/reports.md` §10 both state the constraint: AI content is supplementary and must never alter findings, evidence, severity, or the security score.

The interface reinforces it by placing the AI summary above the findings as an introduction rather than interleaving generated text with detection results. A reader can skip it entirely and lose nothing factual.

## 8.4 Absence Is Explained Here, Unlike Elsewhere

```
┌──────────────────────────────────────────────────────────────────┐
│  ⓘ  This report was generated without an AI summary.              │
│                                                                  │
│     Findings, evidence, and remediation are complete.             │
│                                                  [ Regenerate ]  │
└──────────────────────────────────────────────────────────────────┘
```

`ERROR_BOUNDARIES.md` §10.1 and `FINDINGS_PAGE.md` §9.4 make AI absence silent everywhere else. Reports are the exception.

The reason is that a report is a delivered artifact. `../04_API/reports.md` §10.5 lists adding an AI summary as a legitimate reason to regenerate, and a user who generated a report during a provider outage should know the option exists — otherwise they hand a client a document missing a section they intended to include.

The notice explicitly states that the substantive content is complete, so the absence is not read as a defective report.

---

# 9. Regeneration

## 9.1 The Dialogue

```
┌──────────────────────────────────────────────────────────────────┐
│  Regenerate report                                               │
│                                                                  │
│  Technical · PDF · example.com · scan #26                         │
│                                                                  │
│  This creates a new report. The existing one is kept.              │
│                                                                  │
│  Findings and remediation will be identical — scan #26 is          │
│  immutable. Layout may differ if the report generator has         │
│  been updated since.                                              │
│                                                                  │
│  Format      ( • ) PDF   (   ) HTML   (   ) JSON                  │
│  [ ✓ ] Include evidence                                           │
│  [ ✓ ] Include AI summary                                         │
│                                                                  │
│                          [ Cancel ]  [ Regenerate ]              │
└──────────────────────────────────────────────────────────────────┘
```

## 9.2 The Reproducibility Statement Is Not Reassurance Boilerplate

"Findings and remediation will be identical — scan #26 is immutable" is a substantive guarantee, and `../04_API/reports.md` §10.4 lists the three mechanisms behind it: the scan is immutable under `ADR-010`, findings store `knowledge_base_version`, and generation reads from the Scan Artifact.

`../03_DATABASE/DATABASE_SCHEMA.md` §17 warns that reports must never regenerate historical findings using current Knowledge Base data, and `../03_DATABASE/DATABASE_SCHEMA.md` §22 requires historical reports to remain reproducible.

Stating it in the dialogue matters because a user regenerating a report for a client engagement needs to know whether the document will change. It will not, in any way that affects the audit.

## 9.3 The Original Is Kept

`../04_API/reports.md` §10.3 creates a new report record linked by `regenerated_from_report_id` and never modifies the original.

The original remains downloadable with its original checksum, which matters because that checksum may already have been recorded by whoever received the document.

## 9.4 Version Difference Is Shown

```
│example.com│ Technical │ PDF │ 82 │ just now │ generator v1.1.0 │
│example.com│ Technical │ PDF │ 82 │ 2h ago   │ generator v1.0.3 │
```

`../04_API/reports.md` §10.4 records `generator_version` on every report so a difference between two artifacts from one scan is explainable rather than mysterious.

---

# 10. Deletion

## 10.1 The Dialogue

```
┌──────────────────────────────────────────────────────────────────┐
│  Delete report?                                                  │
│                                                                  │
│  Technical · PDF · example.com · scan #26                         │
│                                                                  │
│  This deletes the generated file. Scan #26, its findings, and      │
│  its evidence are unaffected — you can regenerate this report      │
│  at any time.                                                     │
│                                                                  │
│                          [ Cancel ]  [ Delete report ]           │
└──────────────────────────────────────────────────────────────────┘
```

## 10.2 No Typed Confirmation Is Required

Unlike project and website deletion, report deletion needs no typed confirmation.

`../04_API/reports.md` §11.2 explains why: report deletion is the one deletion in InspectWP that removes real data — the rendered artifact — and it is safe precisely because a report is derived. Everything needed to reproduce it byte-for-byte remains: the immutable scan, its findings, and its Artifact.

Nothing irrecoverable is lost, so the friction is unwarranted. `FORMS.md` §9 reserves typed confirmation for actions that remove a portfolio from view.

## 10.3 Regeneration Is Offered in the Confirmation

Stating that the report can be regenerated is what makes the low friction appropriate. A user who understands the artifact is reproducible will delete confidently; one who fears losing the audit will not delete at all, and their report list will accumulate indefinitely.

---

# 11. Retention

## 11.1 Expiry Notice

```
┌──────────────────────────────────────────────────────────────────┐
│  ⓘ  This report file expired on 29 June 2026.                     │
│                                                                  │
│     Your plan keeps report files for 90 days. Scan #12 and its     │
│     findings are preserved — regenerate to get the file back.      │
│                                                                  │
│                                              [ Regenerate ]      │
└──────────────────────────────────────────────────────────────────┘
```

## 11.2 Retention Removes an Artifact, Not a Record

`../04_API/reports.md` §12.2 keeps the metadata record with `status: archived` and returns `410 report_expired` on download, while the underlying scan remains immutable and permanent.

The notice says the scan and findings are preserved because they are, and because the alternative wording would be false. `ERROR_BOUNDARIES.md` §7.3 applies the same rule to scan retention: telling a user their immutable history was deleted would undercut the guarantee the product rests on.

This is the same principle as §10.2 from the other direction. Both a user deletion and a retention expiry remove a derived file, and in both cases the audit survives.

---

# 12. Sharing — Phase 2

## 12.1 Planned Interface

```
┌──────────────────────────────────────────────────────────────────┐
│  Share report                                          Phase 2   │
│                                                                  │
│  Anyone with the link can view this report.                        │
│                                                                  │
│  Link expires    [ 30 days                          ▾ ]           │
│  [ ✓ ] Require a password                                          │
│  Password        [ ••••••••••••                       ]           │
│                                                                  │
│  https://app.inspectwp.com/shared/7f9a2c4e6b8d0f1a…      [📋]      │
│                                                                  │
│  ⚠ This link exposes this website's security weaknesses to        │
│    anyone who holds it.                                           │
│                                                                  │
│                              [ Cancel ]  [ Create link ]         │
└──────────────────────────────────────────────────────────────────┘
```

## 12.2 The Warning Is Mandatory

`../04_API/reports.md` §13 fixes the design constraints in advance, and the last line of that section states the reasoning: a shared report exposes a customer's security weaknesses to whoever holds the link.

Mandatory expiry, immediate revocation, and an explicit warning are the minimum controls that make the feature responsible rather than merely convenient. Sharing a document that lists a critical exposed credentials file is not the same as sharing a marketing deck, and the interface must not present it as though it were.

## 12.3 Constraints Already Fixed

| Constraint | Source |
|------------|--------|
| High-entropy token, never a report UUID | `../04_API/reports.md` §13 |
| Expiry mandatory, default 30 days, maximum 1 year | Same |
| Optional password protection | Same |
| Access logged with IP and timestamp | Same |
| Revocation immediate | Same |
| `noindex` on shared responses | Same |

These are documented now so the Phase 1 interface does not need rework when sharing arrives.

---

# 13. Responsive Behaviour

| Element | Mobile |
|---------|--------|
| Report list | Cards |
| Generation dialogue | Full-screen sheet |
| Type selection | Stacked cards |
| Viewer header | Stacked; download becomes a full-width button |
| Viewer findings | Accordion sections |
| Comparison groups | Stacked, collapsible |
| Checksum | Monospace block, horizontally scrollable |

The checksum is the one place horizontal scrolling within a container is accepted, per `ACCESSIBILITY.md` §9.4 — a 64-character hash must be reproduced exactly, and wrapping it risks a user copying a broken value.

---

# 14. Report Page Rules

| Rule | Rationale |
|------|-----------|
| Viewer renders from API data, never report HTML | Report HTML contains scanned-site content; inline rendering is an XSS risk |
| Viewer shares components with the findings screen | The two views cannot present a finding differently |
| Score column is the report's snapshot | Showing the current score misrepresents the artifact |
| Generating reports occupy their row | Hiding them causes duplicate generation |
| Failed reports show the API's guidance | Often resolvable by changing format |
| Type options name their audience | Otherwise Technical is always chosen |
| Format availability enforced in the interface | Prevents `422 report_format_unsupported` |
| Premium types shown disabled with an upgrade path | Users should see what a plan includes |
| Reuse surfaced with an explanation | Silent reuse looks like a broken button |
| Downloads pass through the API client | The endpoint is authenticated |
| Object URLs revoked immediately | Multi-megabyte leaks |
| Descriptive filenames | Six client reports in one folder |
| Checksum verification offered with the command | Makes a niche capability usable |
| AI content marked and attributed | A report reader did not choose the tool |
| AI summary precedes findings | A reader can skip it and lose nothing factual |
| AI absence explained on reports only | A delivered artifact may be missing an intended section |
| Regeneration states reproducibility | A user needs to know the audit will not change |
| Original kept with its checksum | The checksum may already be recorded elsewhere |
| `generator_version` displayed | Explains layout differences |
| Report deletion needs no typed confirmation | Only a derived artifact is lost |
| Deletion states that regeneration is possible | Makes the low friction appropriate |
| Retention says the scan is preserved | Any other wording would be false |
| Sharing carries an explicit exposure warning | The link discloses security weaknesses |

---

# 15. Summary

The report screens handle InspectWP's deliverable — the documents that leave the platform and exist outside its control afterwards.

The defining decision is that the viewer renders from API data rather than from the generated report HTML. `../04_API/reports.md` §9.5 serves HTML reports as attachments because they contain evidence excerpts and values reflected from the scanned website, and rendering that inline from the application origin would execute untrusted content in a security context. A security auditing product compromised through the site it audited would be a serious failure, so the artifact is only ever downloaded and the on-screen view is composed from the same immutable scan the artifact was generated from — which also means the two cannot disagree.

Several dialogues state guarantees rather than reassurances. Reuse is surfaced with the explanation that a report from an immutable scan would be byte-for-byte identical, because silently returning an old artifact looks like a broken button. Regeneration states that findings and remediation will be unchanged, because a user regenerating for a client engagement needs to know whether the document will differ. And both deletion and retention expiry say the scan and findings are preserved, because they are — and telling a user their immutable audit was destroyed would undercut the guarantee the product rests on.

Report deletion is the only deletion in the application that needs no typed confirmation, and the reason is instructive: it is the one deletion that removes real data, and it is safe precisely because a report is derived. Everything needed to reproduce it remains behind, so the friction appropriate to removing a client's portfolio from view would be unwarranted here.

AI content is marked, attributed to its model, and placed above the findings as an introduction a reader can skip without losing anything factual. Reports are also the one screen where AI *absence* is explained rather than silent, because a delivered artifact missing a section the author intended to include is a different problem from a page rendering one fewer card.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `API_CLIENT.md`
- `DESIGN_SYSTEM.md`
- `TABLES.md`
- `FORMS.md`
- `ERROR_BOUNDARIES.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `WEBSITE_PAGE.md`
- `FINDINGS_PAGE.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/profile.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../06_AI/`
- `../07_REPORTS/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Report Screens specification |
