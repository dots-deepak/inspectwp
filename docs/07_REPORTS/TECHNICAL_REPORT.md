# InspectWP - Technical Report

**Project:** InspectWP  
**Document:** Technical Report  
**Report Type:** `technical`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the contents and layout of the Technical Report — the complete, evidence-bearing record of a scan, written for the person who will fix what it found.

`../03_DATABASE/reports.md` §5 describes it as a detailed report for developers, and §9 of that document lists its sections. `../04_API/reports.md` §6.1 marks it available to every plan in every format, because it is the report the product exists to produce: a developer who receives it has everything needed to remediate everything found, without opening the application.

That last property is the design goal. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that users never be left wondering how to resolve an issue, and a Technical Report that requires a follow-up question has failed.

---

# 2. Scope

## In Scope

- Audience and purpose
- Section-by-section contents
- Findings and evidence presentation
- HTTP, header, TLS, and DNS detail
- Knowledge Base guidance rendering
- Remediation and verification
- References
- Statistics and metadata
- Layout and option handling

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Generation pipeline | `REPORT_ENGINE.md` |
| Format rendering | `HTML_REPORT.md`, `PDF_REPORT.md`, `JSON_REPORT.md` |
| Executive and Verification types | `EXECUTIVE_REPORT.md`, `VERIFICATION_REPORT.md` |
| Branding | `BRANDING.md` |
| AI narrative content | `../06_AI/REPORT_GENERATION.md` |

---

# 3. Audience

A WordPress developer, site administrator, or security engineer with remediation responsibility. Competent, not necessarily a security specialist.

| Assumption | Consequence |
|------------|-------------|
| Reads selectively | Sections are self-contained and navigable |
| Will act on it | Every finding carries remediation |
| May not have application access | Nothing refers the reader to a screen |
| May verify independently | Evidence is reproducible |
| May be a third party | No account-specific context assumed |

## 3.1 Nothing Refers the Reader to the Application

A Technical Report is frequently forwarded to a developer who has no InspectWP account.

So the report contains no "click here to view", no "see the dashboard", and no assumption that the reader can run a scan. `SHARING.md` §3 anticipates this and `../04_API/reports.md` §13 makes shared links a Phase 2 capability — but a downloaded PDF forwarded by email is a Phase 1 reality.

---

# 4. Section Order

```
1.  Cover page
2.  Scan overview
3.  Security score
4.  Executive summary                      AI, optional
5.  Category breakdown
6.  Risk narrative                         AI, optional
7.  Findings summary
8.  Suggested remediation sequence         AI grouping, optional
9.  Findings detail                        one block per finding
10. Infrastructure
11. Scan statistics
12. Report metadata
```

Derived from `../03_DATABASE/reports.md` §9, which lists scan overview, website information, security score, executive summary, scan statistics, findings, evidence, risk breakdown, Knowledge Base guidance, and remediation steps.

## 4.1 Why Summary Precedes Detail

A reader opening a 40-page report needs to know the shape of the problem before reading its parts. Sections 2 through 8 fit within the first three pages and answer: how bad is it, what categories are affected, what should I do first.

Section 9 is the working reference, consulted per finding rather than read through.

## 4.2 Optional Sections Are Omitted, Not Emptied

`REPORT_ENGINE.md` §6.5 decides section presence at build time. A report without AI narrative omits sections 4, 6, and 8 entirely.

`../06_AI/REPORT_GENERATION.md` §10.2 requires this: an empty "Executive Summary" heading reads as a defect in the deliverable.

---

# 5. Cover Page

```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│                        [ InspectWP ]                         │
│                                                              │
│                                                              │
│              Technical Security Report                       │
│                                                              │
│                      example.com                             │
│                                                              │
│              Scan #26  ·  31 July 2026                       │
│                                                              │
│                                                              │
│                    Security score                            │
│                          82                                  │
│                          B                                   │
│                                                              │
│              14 findings  ·  1 critical  ·  3 high            │
│                                                              │
│                                                              │
│              Prepared by  Priya Sharma                       │
│                           Sharma Digital                     │
│              Generated    31 July 2026 11:43 UTC              │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

## 5.1 The Cover States the Verdict

Score, grade, and the critical and high counts appear on the cover.

A report whose cover carries only a title requires the reader to turn a page to learn whether anything is wrong. Putting the verdict on the cover means a report forwarded by email is triageable from its first page.

## 5.2 Attribution Comes From the Profile

`../04_API/profile.md` §3.2 supplies `display_name`, `job_title`, and `company_name`, and §4.2 of that document notes they exist for report attribution.

`BRANDING.md` §8 specifies the block. In Phase 1 the InspectWP mark is fixed; Phase 2 white-label replaces it per `BRANDING.md` §10.

## 5.3 Colour on the Cover Is Severity Only

`../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to severity, and `../05_FRONTEND/DESIGN_SYSTEM.md` §10.3 keeps scores neutral.

The cover's score is neutral; the critical and high counts carry severity colour. `BRANDING.md` §4 applies the same palette used in the application, so a user moving between screen and document sees one visual language.

---

# 6. Scan Overview

```
┌──────────────────────────────────────────────────────────────┐
│  Scan Overview                                                │
│                                                               │
│  Website            example.com                                │
│  Name               Client A - Marketing Site                  │
│  Project            Client A                                   │
│  Platform           WordPress 6.5.2                             │
│                                                               │
│  Scan               #26  ·  full scan                           │
│  Started            31 July 2026 11:42:10 UTC                   │
│  Completed          31 July 2026 11:42:38 UTC                   │
│  Duration           28.4 seconds                                │
│  Trigger            Manual                                      │
│                                                               │
│  Scanner            1.0.0                                       │
│  Rule set           2026.07.1                                   │
│  Checks executed    47                                          │
│  Checks passed      33                                          │
└──────────────────────────────────────────────────────────────┘
```

## 6.1 Checks Executed and Passed Appear Early

`../04_API/scans.md` §3.1 provides `rules_executed` and `rules_passed`.

They appear here, not only in statistics, because they qualify everything that follows. "14 findings" means something different against 47 checks than against 200, and `../05_FRONTEND/TABLES.md` §9.4 applies the same reasoning to a clean result: an unqualified all-clear is ambiguous between thorough and absent.

## 6.2 Timestamps Render in the Generator's Time Zone

`../04_API/profile.md` §9 makes time zone a presentation preference. The report renders in the generating user's zone and labels it.

Labelling matters. A report read by a recipient in another zone must be unambiguous about what "11:42" means, and `STORAGE.md` §5 notes the consequence for checksums: two reports of the same scan generated by users in different zones legitimately differ.

---

# 7. Security Score and Category Breakdown

```
┌──────────────────────────────────────────────────────────────┐
│  Security Score                                               │
│                                                               │
│                     82   /  100                                │
│                     B                                          │
│                     Medium risk                                │
│                                                               │
│  Previous scan      79  ·  C  ·  30 July 2026                  │
│  Change             +3                                         │
│                                                               │
│  Scoring algorithm  1.0                                        │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│  Category Breakdown                                           │
│                                                               │
│  Category                    Score  Weight  Findings           │
│  ─────────────────────────────────────────────────────────    │
│  SSL / TLS                     100     25%         0           │
│  Information disclosure         85     10%         2           │
│  WordPress                      78     20%         3           │
│  Cookies                        70     15%         3           │
│  HTTP security headers          62     25%         5           │
│  Files and directories          40      5%         1           │
└──────────────────────────────────────────────────────────────┘
```

## 7.1 Weights Are Shown

`../04_API/scans.md` §12.5 returns category scores with their weights so the overall figure is explainable rather than opaque.

Showing them lets a reader see why the score is 82: strong TLS at a 25% weight offsetting weak headers at the same weight. `../00_OVERVIEW/00_PROJECT_VISION.md` §8 makes transparency a product principle, and a score without its derivation is not transparent.

## 7.2 The Algorithm Version Is Recorded

`../03_DATABASE/scan_sessions.md` §8 requires the scoring algorithm to be versioned for historical consistency.

A reader comparing this report to one from six months earlier needs to know whether the algorithm changed. `REPORT_ENGINE.md` §6.2 carries it in `ReportMeta`.

## 7.3 Categories Sort by Score Ascending

Worst first. The reader's attention belongs on the 40 rather than the 100, and `../04_API/websites.md` §9.1 uses the same ordering for the same reason.

---

# 8. Findings Summary

```
┌──────────────────────────────────────────────────────────────┐
│  Findings Summary                                             │
│                                                               │
│  ⬢ Critical    1                                              │
│  ⚠ High        3                                              │
│  ⓘ Medium      6                                              │
│  ⓘ Low         4                                              │
│  ○ Info        0                                              │
│  ─────────────────                                            │
│  Total        14                                              │
│                                                               │
│  Severity  Finding                        Rule      Page      │
│  ────────────────────────────────────────────────────────     │
│  ⬢ Crit    Environment File Exposure      FIL-006      8      │
│  ⚠ High    Missing Content-Security-Policy HDR-002     9      │
│  ⚠ High    TRACE Method Enabled           SRV-002     10      │
│  ⚠ High    Insecure CORS Configuration    HDR-008     11      │
│  ⓘ Med     Cookie Missing SameSite        COK-003     12      │
│  …                                                            │
└──────────────────────────────────────────────────────────────┘
```

## 8.1 The Table Is an Index

Page numbers in PDF, anchor links in HTML. A 40-page report needs a way to reach a specific finding without scrolling.

`PDF_REPORT.md` §7 specifies page-number resolution, and `HTML_REPORT.md` §5 specifies anchors.

## 8.2 Ordering Is Severity Then Recency

`../04_API/PAGINATION.md` §8.1 makes this the default findings order, and the report uses the same one so a reader moving between the application and the document sees a consistent sequence.

Severity uses risk order, not alphabetical — `../04_API/FILTERING_AND_SORTING.md` §7.4 makes that native to the database.

## 8.3 Informational Findings Are Included but Counted Separately

`WP-001 WordPress Detected` is a fact rather than a problem. It appears in the detail section and in the count, and `../06_AI/RISK_PRIORITIZATION.md` §5.2 weights it zero so it never appears in a remediation sequence.

Omitting it would leave a reader wondering why 14 findings are listed when the application showed 15.

---

# 9. Suggested Remediation Sequence

```
┌──────────────────────────────────────────────────────────────┐
│  Suggested Remediation Sequence                    ✨ AI       │
│                                                               │
│  1. Environment file exposure                    Critical      │
│     FIL-006                                                    │
│     about 30 minutes  ·  Medium difficulty  ·  SSH              │
│                                                               │
│  2. Browser protection headers                   High           │
│     HDR-001, HDR-002, HDR-003                                  │
│     All three are response headers in the same server           │
│     configuration block and can be fixed together.              │
│     about 20 minutes  ·  Easy  ·  Hosting panel                 │
│                                                               │
│  3. Cookie attributes                            Medium         │
│     COK-001, COK-003                                            │
│     about 15 minutes  ·  Easy                                   │
│                                                               │
│  Generated by llama3.1:8b from the findings in this report       │
└──────────────────────────────────────────────────────────────┘
```

## 9.1 The Order Comes From the Algorithm

`../06_AI/RISK_PRIORITIZATION.md` §5 computes the ranking; the AI supplies group names and rationales. `../06_AI/RISK_PRIORITIZATION.md` §9.3 validates that the order was not altered.

`../06_AI/REPORT_GENERATION.md` §7.2 explains why order preservation matters more here than on screen: the printed order *is* the recommendation, a reader works down the list, and an altered order would cause the wrong thing to be fixed first with nothing in the document revealing it.

## 9.2 Effort Data Comes From the Knowledge Base

`../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §7, §8, and §9 record estimated fix time, difficulty, and required skills. `../06_AI/REPORT_GENERATION.md` §7.3 notes these come from the article, not from the AI.

They are what makes the sequence actionable for planning: a reader can see that three findings are 20 minutes of work in one configuration change.

## 9.3 Grouping Completeness Is Verified

`../06_AI/AI_SUMMARIES.md` §6.4 requires every finding to appear exactly once across groups and ungrouped items, and `../06_AI/REPORT_GENERATION.md` §7.4 makes it a correctness requirement in a report.

A sequence that silently omitted a critical finding would present an incomplete plan as complete, and a reader working through it would believe they had finished.

## 9.4 Omitted When AI Is Unavailable

The section is AI-dependent and is omitted entirely if narrative is absent. The findings detail section remains complete, so the report is still fully actionable — just without a suggested order.

---

# 10. Findings Detail

## 10.1 One Block per Finding

```
┌──────────────────────────────────────────────────────────────┐
│  ⬢ Critical                                                   │
│  Environment File Exposure                                     │
│                                                               │
│  Rule           FIL-006  ·  version 1.0.0                       │
│  Category       Files and directories                           │
│  Confidence     High                                            │
│  CVSS           9.1                                             │
│  CWE            CWE-538  Insertion of Sensitive Information      │
│                 into Externally-Accessible File or Directory     │
│  OWASP          A05:2021  Security Misconfiguration              │
│  Detected       31 July 2026 11:42:31 UTC                       │
│  Occurrences    First detection                                 │
│  ─────────────────────────────────────────────────────────    │
│  What was detected                                             │
│                                                               │
│  A .env configuration file is publicly accessible and may       │
│  expose database credentials, API keys, and application         │
│  secrets.                                                       │
│                                                               │
│  In plain language                                  ✨ AI       │
│  A configuration file on your website is readable by anyone      │
│  on the internet. Files like this normally hold your database    │
│  password and other application secrets, so you should assume    │
│  those values are already known.                                 │
│  ─────────────────────────────────────────────────────────    │
│  Evidence                                                      │
│                                                               │
│  Request        GET https://example.com/.env                    │
│  Response       200  ·  application/octet-stream  ·  412 bytes   │
│  Matched        DB_PASSWORD=                                     │
│                                                               │
│  DB_HOST=localhost                                              │
│  DB_USER=[redacted]                                             │
│  DB_PASSWORD=[redacted]                                         │
│                                                               │
│  Secret values are redacted. InspectWP records that the file     │
│  is exposed and which keys it contains, not their values.        │
│  ─────────────────────────────────────────────────────────    │
│  Why it matters                                                │
│                                                               │
│  Disclosed database credentials can allow an attacker to read,   │
│  modify, or destroy application data. Disclosed API keys may     │
│  permit fraudulent use of paid third-party services billed to   │
│  the site owner.                                                 │
│  ─────────────────────────────────────────────────────────    │
│  How to fix it              30 minutes  ·  Medium  ·  SSH        │
│                                                               │
│  Block public access to the file and rotate every credential     │
│  it contained.                                                   │
│                                                               │
│  1. Immediately deny public access, or move the file outside     │
│     the document root.                                           │
│  2. Rotate every credential and key the file contained.          │
│     Assume all of them are compromised.                          │
│  3. Review application and database logs for unauthorized        │
│     access.                                                      │
│  4. Configure the web server to deny requests for all dotfiles.  │
│                                                               │
│  Nginx                                                          │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │ location ~ /\. {                                          │ │
│  │     deny all;                                             │ │
│  │     return 404;                                           │ │
│  │ }                                                         │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                               │
│  Apache                                                         │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │ <FilesMatch "^\.">                                        │ │
│  │     Require all denied                                    │ │
│  │ </FilesMatch>                                             │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                               │
│  ⚠ Common mistakes                                             │
│  • Blocking only /.env while other dotfiles stay reachable       │
│  • Fixing access without rotating the exposed credentials         │
│  • Relying on a CDN rule while the origin remains reachable       │
│  ─────────────────────────────────────────────────────────    │
│  How to verify the fix                                         │
│                                                               │
│  1. Request https://example.com/.env and confirm a 403 or 404.   │
│  2. Confirm other dotfiles are also denied.                      │
│  3. Run a verification scan for this finding.                    │
│  ─────────────────────────────────────────────────────────    │
│  References                                                    │
│                                                               │
│  OWASP A05:2021 Security Misconfiguration          OWASP        │
│  https://owasp.org/Top10/A05_2021-Security_Misconfiguration/    │
│                                                               │
│  CWE-538                                            MITRE       │
│  https://cwe.mitre.org/data/definitions/538.html                │
│  ─────────────────────────────────────────────────────────    │
│  Guidance source   KB-FIL-006  ·  version 1.0.0                 │
└──────────────────────────────────────────────────────────────┘
```

## 10.2 The Order Is What a Reader Needs, in Order

| Position | Answers |
|---------:|---------|
| Header | How serious is this? |
| What was detected | What is the issue? |
| In plain language | What does that mean for me? |
| Evidence | How do you know? |
| Why it matters | What happens if I ignore it? |
| How to fix it | What do I do? |
| Common mistakes | How might I get it wrong? |
| How to verify | How do I confirm I fixed it? |
| References | Where can I read more? |

`../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires every finding to include what was detected, why it matters, the impact, the recommended fix, hosting-specific instructions, verification steps, and references. This sequence delivers all seven.

## 10.3 Evidence Establishes Credibility

`../03_DATABASE/finding_instances.md` §10 requires evidence sufficient for independent verification, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires every issue to be backed by evidence collected during the scan.

The request, the response metadata, the matched pattern, and the redacted excerpt let a reader reproduce the observation. A report asserting a critical finding without showing what was seen asks for trust it has not earned.

## 10.4 Redaction Is Explained Where It Appears

The note beneath the excerpt is required. `../04_API/findings.md` §6.5 redacts secret-shaped values, and `../05_FRONTEND/FINDINGS_PAGE.md` §7.5 explains why a reader seeing `[redacted]` might otherwise assume the scanner failed to read the file.

In a report the explanation matters more, because the reader cannot ask.

## 10.5 Absent Headers Show What Was Present

For a missing-header finding, evidence lists the headers that *were* observed:

```
Evidence

Header not present    Content-Security-Policy

Headers observed on https://example.com/
server, content-type, x-frame-options,
x-content-type-options, referrer-policy

Checked               200 response
```

`../04_API/findings.md` §6.6 requires this, because it proves the response was examined and the header genuinely absent rather than the check having silently failed.

## 10.6 Hosting Guidance Is Ordered by Detection

`../04_API/findings.md` §7.5 returns the guide matching the detected server software first.

The example shows Nginx before Apache because the scan detected Nginx. `../05_FRONTEND/FINDINGS_PAGE.md` §8.5 calls this the difference between advice and instructions — presenting eleven environments equally would make the reader do matching the platform already did.

## 10.7 Common Mistakes Are Verbatim

`../06_AI/KNOWLEDGE_BASE_USAGE.md` §5.3 withholds `common_mistakes` from AI context precisely so it is never paraphrased.

Its precision is its value. `../04_API/knowledge_base.md` §7.3 notes that a warning is frequently more useful than the instruction it accompanies, and softening "makes the subdomain unreachable" into "may cause issues" would remove exactly that.

## 10.8 The Guidance Source Is Cited

`KB-FIL-006 · version 1.0.0` closes every finding block.

`../06_AI/KNOWLEDGE_BASE_USAGE.md` §6.2 explains why: a question about why the report said something is answerable by reading the article it came from, provided the exact version is known.

## 10.9 The AI Paragraph Is Marked and Skippable

`../05_FRONTEND/REPORT_PAGE.md` §8.2 makes the marker and attribution required, and `../06_AI/REPORT_GENERATION.md` §5.3 explains the reason: a reader who did not choose the tool and cannot ask how a paragraph was produced deserves to know which parts were generated.

Every other paragraph in the block comes from the Knowledge Base or the scan. A reader can skip the AI paragraph and lose nothing factual.

---

# 11. Evidence by Type

`../04_API/findings.md` §6.4 defines nine evidence types. Each renders distinctly.

| Type | Renders |
|------|---------|
| `http_header_absent` | Header name plus headers observed |
| `http_header_value` | Header name, observed value, expected pattern |
| `http_response` | Request, response metadata, matched pattern, excerpt |
| `cookie_attributes` | Cookie name with an attribute table |
| `tls_configuration` | Protocol, cipher, certificate summary |
| `dns_record` | Record type with observed values |
| `html_content` | Selector or pattern with extracted value |
| `redirect_chain` | Chain with status codes |
| `server_banner` | Header or banner value |

## 11.1 Cookie Attributes

```
Evidence

Cookie      PHPSESSID

Attribute    Observed    Expected
─────────────────────────────────
Secure       absent      present
HttpOnly     present     present
SameSite     absent      Lax or Strict
Path         /           —
Expires      session     —
```

A table rather than prose. The finding is a specific attribute's absence, and a table makes the gap visible at a glance.

## 11.2 Redirect Chain

```
Evidence

1.  http://example.com          301  →  https://example.com/
2.  https://example.com/        200
```

## 11.3 An Unknown Type Renders as Formatted JSON

`../04_API/findings.md` §6.4's set may grow. An unrecognized type renders as indented JSON with a note, so a new evidence type produces a readable block rather than an empty section.

`../05_FRONTEND/FINDINGS_PAGE.md` §7.3 applies the same fallback.

---

# 12. Infrastructure

```
┌──────────────────────────────────────────────────────────────┐
│  Infrastructure                                               │
│                                                               │
│  Platform            WordPress 6.5.2                            │
│  Version source      Generator meta tag                         │
│  Server              nginx                                      │
│  PHP                 8.2.14                                     │
│  Hosting             Kinsta                                     │
│  CDN                 Cloudflare                                 │
│  WAF                 Detected                                   │
│  Cache layer         Varnish                                    │
│                                                               │
│  HTTPS               Enabled                                    │
│  TLS                 1.3  ·  TLS_AES_256_GCM_SHA384              │
│  Certificate         Let's Encrypt R3                            │
│  Valid until         12 October 2026  (73 days)                  │
│                                                               │
│  robots.txt          Present  ·  sitemap declared                │
│  sitemap.xml         Present  ·  148 URLs                        │
│  security.txt        Not present                                 │
└──────────────────────────────────────────────────────────────┘
```

## 12.1 From the Scan Artifact

`ADR-011` makes the Scan Artifact the canonical snapshot, and `../04_API/scans.md` §10.3 defines its contents.

## 12.2 Undetected Values Are Omitted, Not Marked Unknown

`../04_API/websites.md` §11.4 returns `null` when detection was inconclusive rather than guessing, and `../05_FRONTEND/WEBSITE_PAGE.md` §4.5 omits rather than showing "Unknown".

The report does the same. An invented hosting provider is a small version of the exaggeration `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids, and "Unknown" adds a row that carries no information.

## 12.3 Version Source Is Stated

`WordPress 6.5.2 · Generator meta tag` rather than a bare version.

`../02_SCANNER/RULE_ENGINE.md` §16 assigns confidence based on detection method, and stating the source lets a reader judge reliability — a version from a generator tag is more reliable than one inferred from asset fingerprints.

## 12.4 Certificate Expiry Is Included

`../04_API/websites.md` §11.4 includes `certificate_expires_at` because the TLS scanner already collects it.

It is operationally useful in a way a security finding is not: expiry causes an outage rather than a weakness, and a reader who sees 73 days will act on it.

---

# 13. Scan Statistics

```
┌──────────────────────────────────────────────────────────────┐
│  Scan Statistics                                              │
│                                                               │
│  Checks available     47                                       │
│  Checks executed      47                                       │
│  Checks passed        33                                       │
│  Findings produced    14                                       │
│  Checks skipped        0                                       │
│  Checks failed         0                                       │
│                                                               │
│  HTTP requests issued 14                                       │
│  Duration             28.4 seconds                             │
│  Retries               0                                       │
│                                                               │
│  Module               Checks  Findings  Duration               │
│  ─────────────────────────────────────────────────             │
│  Security headers          8         5     0.02s               │
│  SSL / TLS                 7         0     0.41s               │
│  Cookies                   4         3     0.01s               │
│  WordPress security       10         3     2.14s               │
│  Files and directories     6         1     1.82s               │
│  Information disclosure    5         2     0.03s               │
│  DNS                       4         0     0.38s               │
│  Server configuration      3         0     0.06s               │
└──────────────────────────────────────────────────────────────┘
```

## 13.1 HTTP Requests Issued Is Worth Publishing

Fourteen requests for a 47-check audit.

`../04_API/scans.md` §10.4 records why: it demonstrates how light the scanner's footprint is, and it is the practical evidence behind the passive-scanning commitment in `../00_OVERVIEW/00_PROJECT_VISION.md` §13. A site owner reviewing a report can confirm the scan did not hammer their server.

## 13.2 Failed Checks Are Disclosed

`../02_SCANNER/RULE_ENGINE.md` §17 continues a scan when a rule fails, and records it.

A report showing `Checks failed: 2` tells the reader the audit was incomplete in a specific way. Omitting it would present a partial audit as complete, which `../05_FRONTEND/TABLES.md` §9.4's reasoning about qualified all-clears rejects.

## 13.3 Module Timings Come From the Rule Log

`../04_API/scans.md` §10.3 includes a per-rule log with durations, and `../02_SCANNER/RULE_ENGINE.md` §22 requires it.

Aggregated per module, it shows a reader where the scan spent its time — occasionally useful when a site is slow and the owner wants to know which checks were affected.

---

# 14. Report Metadata

```
┌──────────────────────────────────────────────────────────────┐
│  Report Information                                           │
│                                                               │
│  Report              Technical  ·  PDF                          │
│  Report definition   1.0                                        │
│  Generator           1.0.3                                      │
│  Generated           31 July 2026 11:43:11 UTC                  │
│                                                               │
│  Scan                #26  ·  b2d4f6a8-1c3e-4a5b-8d9e-…          │
│  Website             example.com                                │
│  Scanner             1.0.0                                      │
│  Rule set            2026.07.1                                  │
│  Scoring algorithm   1.0                                        │
│  Priority algorithm  1.0                                        │
│  AI narrative        llama3.1:8b  ·  prompt v1                  │
│                                                               │
│  Checksum            sha256:9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c…   │
└──────────────────────────────────────────────────────────────┘
```

## 14.1 Every Influencing Version

`../06_AI/REPORT_GENERATION.md` §11.2 requires it, and `../03_DATABASE/reports.md` §11 requires reports to preserve layout, data, AI summary, and Knowledge Base version.

`../06_AI/REPORT_GENERATION.md` §11.3 explains the practical value: a consultant whose report is questioned can state exactly which scanner version, rule set, scoring algorithm, and model produced it — and `../04_API/reports.md` §10.4 guarantees that regenerating under those versions reproduces the document.

## 14.2 The Checksum Appears in the Document

`../04_API/reports.md` §9.4 returns it as a header and on the resource, and `../05_FRONTEND/REPORT_PAGE.md` §7.5 offers verification.

Printing it inside the document is a small addition with real value: a recipient can verify the file they hold matches the one the sender generated, without needing InspectWP access.

## 14.3 Knowledge Base Versions Are Cited per Finding

Rather than listed here. §10.8 closes each finding block with its article and version, which is where a reader questioning a specific piece of guidance will look.

---

# 15. Options

`../04_API/reports.md` §5.1 accepts two options for this type.

| Option | Default | Effect |
|--------|:-------:|--------|
| `include_evidence` | `true` | Evidence blocks in findings detail |
| `include_ai_summary` | `true` | Sections 4, 6, 8, and per-finding AI paragraphs |

## 15.1 Evidence Off Produces a Shorter, Weaker Report

Without evidence the report retains findings, severity, Knowledge Base guidance, remediation, and references — everything needed to fix the issues.

What it loses is the basis for believing them. §10.3 makes evidence the credibility layer, so a no-evidence report is appropriate for a reader who already trusts the scan and wants a shorter document — not for one receiving findings for the first time.

## 15.2 Evidence Off Is the Documented Remedy for a Size Failure

`../04_API/reports.md` §7.4's guidance suggests a technical report without evidence to reduce document size, and `PDF_REPORT.md` §10 sets the thresholds.

A 214-finding report with full evidence is genuinely large, and this option is why the failure has a workaround rather than a dead end.

---

# 16. Technical Report Rules

| Rule | Rationale |
|------|-----------|
| Nothing refers the reader to the application | Reports are forwarded to people without accounts |
| The cover states score, grade, and critical counts | Triageable from the first page |
| Checks executed and passed appear early | They qualify the finding count |
| Category weights are shown | A score without derivation is not transparent |
| Categories sort worst first | Attention belongs on the 40 |
| Informational findings included, weighted zero | Omitting would confuse the count |
| The findings table is an index with page numbers | 40 pages needs navigation |
| Remediation order comes from the algorithm | The printed order is the recommendation |
| Grouping completeness is verified | An omitted finding implies a finished plan |
| Every finding carries all seven required elements | `../00_OVERVIEW/00_PROJECT_VISION.md` §4 |
| Evidence establishes credibility | A critical claim without evidence asks for unearned trust |
| Redaction is explained where it appears | The reader cannot ask |
| Absent headers list what was observed | Proves the check ran |
| Hosting guidance ordered by detection | Advice versus instructions |
| Common mistakes rendered verbatim | Their precision is their value |
| Guidance source cited per finding | Makes a later question answerable |
| AI paragraphs marked and skippable | Readers did not choose the tool |
| Undetected infrastructure omitted, not "Unknown" | Guessing exaggerates; "Unknown" says nothing |
| Version source stated | Lets a reader judge reliability |
| HTTP request count published | Evidence of a light footprint |
| Failed checks disclosed | A partial audit must not read as complete |
| Every influencing version in metadata | Makes reproducibility demonstrable |
| Checksum printed in the document | Verifiable without platform access |

---

# 17. Summary

The Technical Report is the complete record of a scan, written so that a developer who receives nothing else can remediate everything found. It contains no reference to the application, because it is routinely forwarded to people who have no account.

Its structure moves from verdict to detail: a cover stating the score and the critical count, an overview qualifying the finding count against the number of checks that ran, a category breakdown with weights so the score is explainable, and then one self-contained block per finding answering — in order — how serious it is, what it is, what it means, how we know, what happens if ignored, how to fix it, how it might be got wrong, how to confirm the fix, and where to read more.

Evidence carries more weight in this document than anywhere else in the product. `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires every issue to rest on evidence collected during the scan, and a report asserting a critical exposure to a third party without showing the request, the response, and the matched pattern is asking for trust it has not earned. Absent-header findings list the headers that *were* observed for the same reason: it proves the check ran rather than silently failing.

Three renderings are deliberately verbatim or omitted rather than paraphrased. Common mistakes come straight from the Knowledge Base because their precision is their value. Undetected infrastructure is omitted rather than marked "Unknown", because guessing exaggerates and "Unknown" adds a row with no information. And AI paragraphs are marked, attributed, and skippable — every other paragraph traces to the Knowledge Base or the scan, so a reader who ignores the generated text loses nothing factual.

---

# 18. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `EXECUTIVE_REPORT.md`
- `VERIFICATION_REPORT.md`
- `BRANDING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md`
- `../04_API/reports.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/knowledge_base.md`
- `../04_API/websites.md`
- `../04_API/PAGINATION.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/WEBSITE_PAGE.md`
- `../06_AI/REPORT_GENERATION.md`
- `../06_AI/RISK_PRIORITIZATION.md`
- `../06_AI/KNOWLEDGE_BASE_USAGE.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/scan_sessions.md`

---

# 19. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Technical Report specification |
