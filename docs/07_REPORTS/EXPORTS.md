# InspectWP - Report Exports

**Project:** InspectWP  
**Document:** Exports & Download  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how report artifacts leave the platform: the download path, filenames, compression, streaming, and the Phase 2 batch and scheduled export capabilities.

`../04_API/reports.md` §9 defines the download endpoint, and it is the one endpoint in the API that does not return JSON. That exception carries obligations the rest of the API does not have — a multi-megabyte binary response, resumability, an authenticated file transfer, and a filename that has to be useful in a downloads folder six weeks later.

One rule governs everything below: every retrieval passes through the API. `STORAGE.md` §9.2 makes API authorization the actual access control, and §4 explains why presigned storage URLs are not used despite being the obvious optimization.

---

# 2. Scope

## In Scope

- The download endpoint and flow
- Filename construction
- Content types and headers
- Streaming and range requests
- Compression
- Integrity verification on download
- Download accounting
- Phase 2 batch export
- Phase 2 scheduled export
- Future formats and integrations

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Storage backends and keys | `STORAGE.md` |
| Report generation | `REPORT_ENGINE.md` |
| Shared links | `SHARING.md` |
| Format contents | `HTML_REPORT.md`, `PDF_REPORT.md`, `JSON_REPORT.md` |
| API contract | `../04_API/reports.md` |
| Client download handling | `../05_FRONTEND/REPORT_PAGE.md` §7 |

---

# 3. The Download Endpoint

```
GET /api/v1/reports/{report_id}/download
Authorization: Bearer <access_token>
```

```http
200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="example.com-technical-security-report-scan-26-2026-07-31.pdf"
Content-Length: 1847293
Accept-Ranges: bytes
X-Checksum-SHA256: 9b3f1e7c5a2d8f4b6e0c1a3d5f7b9e2c4a6d8f0b2e4c6a8d0f2b4e6c8a0d2f4b
Cache-Control: private, max-age=300, must-revalidate
ETag: "sha256-9b3f1e7c"
X-Content-Type-Options: nosniff
```

## 3.1 Flow

```
GET /reports/{id}/download
      │
      ▼
1. Authenticate                          401 on failure
      │
      ▼
2. Resolve ownership                     404 if not owned
   report → scan → website → project → user
      │
      ▼
3. Report status                         409 report_not_ready
                                         409 report_generation_failed
                                         410 report_expired
      │
      ▼
4. Rate limit — download bucket           429
      │
      ▼
5. Artifact exists?                      500 report_file_missing
      │
      ▼
6. Range request?  ──── yes ──►  206 Partial Content
      │ no
      ▼
7. Stream from storage · 200 OK
      │
      ▼
8. Increment download_count · audit event
```

## 3.2 Ownership Resolves the Full Chain

`../04_API/reports.md` §14.1 resolves `reports → scan_sessions → websites → projects.user_id = current_user`.

A report belonging to another user returns `404 resource_not_found`, per the enumeration rule in `../04_API/API_GUIDELINES.md` §13.4 — a `403` would confirm the report exists.

## 3.3 Status Gates Are Distinct

| Status | Response |
|--------|----------|
| `generating` | `409 report_not_ready` |
| `failed` | `409 report_generation_failed` |
| `archived` — expired | `410 report_expired` |
| Deleted | `404 resource_not_found` |
| `completed` | `200` or `206` |

`410` rather than `404` for expiry is meaningful: the report existed and its artifact was deliberately removed under retention. `STORAGE.md` §7.2 keeps the record so the distinction is available, and `../05_FRONTEND/REPORT_PAGE.md` §11.1 offers regeneration on that response.

## 3.4 Download Has Its Own Rate Limit Bucket

`../04_API/RATE_LIMITING.md` §5.1 gives it 30 per minute for Free and 60 for Premium.

A separate bucket because downloads are bandwidth-bound rather than compute-bound. Sharing the `read` bucket would let a user exhaust their read allowance on three PDF downloads, blocking the interface.

---

# 4. Every Retrieval Passes Through the API

## 4.1 No Presigned URLs

The obvious optimization is a presigned storage URL, letting the client download directly from object storage and removing the transfer from the application.

It is not used.

## 4.2 Why Not

| Concern | Consequence |
|---------|-------------|
| A presigned URL is a bearer credential | Anyone holding it can retrieve the report for its lifetime |
| It bypasses ownership resolution | The check happens once, at issue, not per retrieval |
| It cannot be revoked | Deleting the report does not invalidate an outstanding URL |
| It appears in browser history and referrer headers | And in any log that records the URL |
| Accounting is lost | `../04_API/reports.md` §9.7 requires download counting |

`STORAGE.md` §9.2 makes API authorization the actual access control, and a presigned URL is precisely the mechanism that circumvents it.

## 4.3 The Bandwidth Cost Is Accepted

Streaming through the application costs bandwidth and worker time that direct storage access would not.

For a product whose artifacts are a customer's exploitable weaknesses, an access path that cannot be revoked and cannot be audited is not an acceptable trade. `SHARING.md` §4 makes the same choice for shared links, which are also served through the application rather than as presigned URLs.

## 4.4 The Exception Is Deliberately Narrow

There is no configuration to enable presigned URLs, and no admin override.

An option would eventually be enabled for a performance investigation and left on.

---

# 5. Filenames

## 5.1 Pattern

```
{domain}-{type}-security-report-scan-{number}-{date}.{ext}
```

```
example.com-technical-security-report-scan-26-2026-07-31.pdf
store.example.com-executive-security-report-scan-14-2026-07-28.pdf
example.com-verification-security-report-scan-26-2026-07-31.json
```

## 5.2 Construction

| Component | Source | Treatment |
|-----------|--------|-----------|
| Domain | `normalized_domain` | Lowercase; dots retained |
| Type | `report_type` | Lowercase |
| Scan number | `scan_number` | Integer |
| Date | Scan completion date | `yyyy-mm-dd` |
| Extension | `report_format` | `pdf`, `html`, `json` |

## 5.3 The Filename Is Descriptive Because a Downloads Folder Is Not

`../05_FRONTEND/REPORT_PAGE.md` §7.3 gives the reason: a user downloading reports for six client sites needs to tell them apart, and `report.pdf` does not.

`STORAGE.md` §4.4 notes the deliberate asymmetry — an opaque key at rest, a descriptive filename on delivery. Conflating them would sacrifice either disclosure resistance or usability.

## 5.4 The Scan Date, Not the Generation Date

A report generated in August from a July scan carries the July date.

The filename identifies the assessment, not the moment someone rendered it. A user comparing two reports needs to know which scan each describes, and `STORAGE.md` §4.5 partitions storage by generation date for the separate purpose of retention cleanup.

## 5.5 Sanitization

```python
def safe_filename(name: str) -> str:
    name = unicodedata.normalize("NFKD", name)
    name = re.sub(r"[^\w.\-]", "-", name)
    name = re.sub(r"-{2,}", "-", name).strip("-.")
    return name[:180]
```

| Removed | Reason |
|---------|--------|
| Path separators | Directory traversal in a filename |
| Control characters | Header injection |
| Non-ASCII | Inconsistent client handling |
| Leading dots | Hidden files on Unix |

A domain is customer-controlled — `../04_API/websites.md` §6 normalizes it, and an internationalized domain is stored in punycode form, so it is already ASCII. Sanitizing anyway is cheap and removes a class of assumption.

## 5.6 Both Header Forms

```
Content-Disposition: attachment;
  filename="example.com-technical-security-report-scan-26-2026-07-31.pdf";
  filename*=UTF-8''example.com-technical-security-report-scan-26-2026-07-31.pdf
```

The quoted form for older clients, the RFC 5987 form for correctness.

## 5.7 `attachment` Always, Including HTML

`../04_API/reports.md` §9.5 serves HTML reports as attachments rather than inline, and `HTML_REPORT.md` §10.5 explains why: a report contains evidence excerpts and values reflected from the scanned website, and rendering it inline from the API origin would execute untrusted content in a security context holding the user's session.

`X-Content-Type-Options: nosniff` accompanies it, so a browser cannot decide to render a response the server marked as a download.

---

# 6. Compression

## 6.1 Applied by Format

| Format | Compression |
|--------|-------------|
| PDF | None |
| HTML | gzip or br when the client advertises support |
| JSON | gzip or br when the client advertises support |

## 6.2 PDF Is Already Compressed

Its internal streams are deflate-compressed. Applying transport compression yields a few percent for full CPU cost on a multi-megabyte payload.

## 6.3 HTML and JSON Compress Very Well

| Format | Typical | Compressed | Ratio |
|--------|--------:|-----------:|------:|
| HTML, 14 findings | 220 KB | 42 KB | 5.2× |
| JSON, 14 findings | 380 KB | 48 KB | 7.9× |
| JSON, 200 findings | 4.2 MB | 420 KB | 10× |

`JSON_REPORT.md` §13.2 declines to deduplicate Knowledge Base articles across findings, preferring self-containment. The redundancy that decision creates is exactly what compresses at 10×, which is why the trade is acceptable.

## 6.4 Compression Is Streamed

Applied as the artifact streams from storage rather than by loading it fully.

A 4 MB JSON export buffered for compression would occupy memory per concurrent download, and `../04_API/reports.md` §9.3 requires streaming.

## 6.5 Compression Is Skipped for Range Requests

A range request returns raw bytes with `Content-Range`.

Compressing a range would make the byte offsets meaningless. `Accept-Ranges: bytes` and `Content-Encoding` are mutually exclusive in any coherent implementation.

---

# 7. Streaming and Range Requests

## 7.1 Everything Streams

```python
async def download(report_id: UUID, range_header: str | None):
    report = await authorize(report_id)
    stat = await storage.stat(report.storage_key)

    if range_header:
        start, end = parse_range(range_header, stat.size)
        return StreamingResponse(
            storage.get_range(report.storage_key, start, end),
            status_code=206,
            headers=range_headers(start, end, stat.size, report),
        )

    return StreamingResponse(
        maybe_compress(storage.get(report.storage_key)),
        status_code=200,
        headers=download_headers(report, stat),
    )
```

`../03_DATABASE/reports.md` §18 requires large reports to be streamed during download.

## 7.2 Range Requests Enable Resumption

```http
GET /api/v1/reports/{report_id}/download
Range: bytes=1048576-

206 Partial Content
Content-Range: bytes 1048576-1847292/1847293
Content-Length: 798717
```

`../04_API/reports.md` §9.3 supports them so an interrupted download can resume — which matters for a 60-finding PDF at 8 MB on a poor connection.

## 7.3 Ranges Are Validated

| Condition | Response |
|-----------|----------|
| Well-formed, within bounds | `206` |
| `start` beyond file size | `416 Range Not Satisfiable` |
| Multiple ranges | `200`, full body — multipart is not supported |
| Malformed header | `200`, full body |

Ignoring a malformed range rather than erroring follows the specification and is more forgiving of client bugs than failing.

## 7.4 The Timeout Is Extended

`../05_FRONTEND/API_CLIENT.md` §4 uses a 120-second download timeout against the 15-second default.

A large report on a slow connection legitimately takes longer than any interactive request.

## 7.5 Progress Above 2 MB

`../05_FRONTEND/REPORT_PAGE.md` §7.4 shows a progress indicator when `file_size_bytes` exceeds 2 MB, using `Content-Length`.

`PDF_REPORT.md` §10.6 puts a 60-finding PDF at 4–8 MB, which is well past the threshold and long enough that a silent wait reads as a failure.

---

# 8. Integrity on Download

## 8.1 The Checksum Header

`X-Checksum-SHA256` on every full download, matching the value on the resource per `../04_API/reports.md` §9.4.

Omitted on `206` responses — a partial body has a different hash, and supplying the full-file checksum against a partial body invites a false mismatch.

## 8.2 `ETag` Is Derived From the Checksum

```
ETag: "sha256-9b3f1e7c"
```

A report artifact is immutable, so a content-derived `ETag` is exactly correct: a conditional request with `If-None-Match` returns `304 Not Modified` and the artifact can never have changed under the same value.

## 8.3 Verification Is Offered, Not Required

`../05_FRONTEND/REPORT_PAGE.md` §7.5 surfaces the checksum and the `shasum` command.

`../04_API/reports.md` §9.4 gives the reason: a report is evidence, and a consultant whose report is disputed can prove the file is the one InspectWP produced. It is a niche capability that matters enormously to the few users who need it.

## 8.4 A Server-Side Mismatch Fails the Download

`STORAGE.md` §6.6 marks the report failed and logs at `ERROR` if a computed hash differs from the stored checksum.

Serving a corrupt artifact silently would be worse than failing, particularly for a document a user may present as evidence.

---

# 9. Download Accounting

## 9.1 Recorded per Download

| Field | Purpose |
|-------|---------|
| `download_count` | Incremented |
| `last_downloaded_at` | Updated |
| Audit event `report.downloaded` | User, report, website, timestamp |

`../04_API/reports.md` §9.7 requires it and calls it a deliberate audit capability.

## 9.2 Why It Matters

A report contains a complete map of a website's security weaknesses. Knowing that one was retrieved, when, and by whom is relevant information for the account owner.

`../04_API/reports.md` §15 lists `report.downloaded` among the audit events, and notes alongside `report.share_accessed` that these are the events that matter most — they mark the moments the artifact left the platform.

## 9.3 Range Requests Count Once

A resumed download issuing three range requests increments the count once, on the first request of a session identified by report and user within a five-minute window.

Counting each range would make the number meaningless as a measure of retrieval.

## 9.4 Failed Downloads Are Not Counted

A `409`, `410`, or `500` does not increment. The artifact did not leave the platform.

---

# 10. Phase 2 — Batch Export

**Not implemented.** `../03_DATABASE/reports.md` §19 lists multi-website reports among Phase 3 extensions; batch *export* of existing reports is a Phase 2 convenience.

## 10.1 The Capability

```
POST /api/v1/report-exports
{
  "report_ids": ["…", "…", "…"],
  "archive_format": "zip"
}
```

```
202 Accepted
Location: /api/v1/report-exports/{export_id}
```

A worker assembles the archive; the client polls and downloads.

## 10.2 Why It Is Asynchronous

Ten reports at 2 MB each is a 20 MB archive taking seconds to assemble. `../04_API/API_GUIDELINES.md` §19 forbids an endpoint from exceeding its latency budget, and `../04_API/API_GUIDELINES.md` §12 defines the `202` pattern.

It reuses the same job orchestration as report generation, per `REPORT_ENGINE.md` §11.

## 10.3 Ownership Is Resolved per Report

Every report in the request resolves the full ownership chain. A single unowned report fails the whole export with `404`.

Partial success would produce an archive whose contents did not match the request, and a user could probe for the existence of other tenants' reports by observing which identifiers were silently dropped.

## 10.4 Limits

| Limit | Value |
|-------|------:|
| Reports per export | 50 |
| Total uncompressed size | 200 MB |
| Archive retention | 24 hours |
| Exports per hour | 10 |

Archive retention is short because the archive is derived from artifacts that already persist. `STORAGE.md` §10.1's reasoning applies with more force: regenerating an archive is cheap and storing it is redundant.

## 10.5 The Archive Contains a Manifest

```
example-com-reports-2026-07-31.zip
├── manifest.json
├── example.com-technical-security-report-scan-26-2026-07-31.pdf
├── example.com-executive-security-report-scan-26-2026-07-31.pdf
└── store.example.com-technical-security-report-scan-14-2026-07-28.pdf
```

```json
{
  "export_id": "…",
  "generated_at": "2026-07-31T14:22:00Z",
  "report_count": 3,
  "reports": [
    { "filename": "…", "report_id": "…", "scan_id": "…", "website_domain": "example.com",
      "report_type": "technical", "report_format": "pdf",
      "checksum": "sha256:9b3f1e7c…", "size_bytes": 1847293 }
  ]
}
```

The manifest carries each artifact's checksum, so a recipient can verify individual files after extraction. Without it, an archive of six PDFs offers no way to confirm any of them.

## 10.6 Batch Export Is Not Bulk Data Extraction

For programmatic access to many scans' data, the answer is JSON reports per scan or the API.

`JSON_REPORT.md` §1 and `../04_API/PAGINATION.md` §10.3 both establish that a JSON report is the correct bulk-extraction mechanism. Batch export bundles *documents for people* — an agency assembling a quarterly client pack — which is a different need.

---

# 11. Phase 2 — Scheduled Export

**Not implemented.** `../03_DATABASE/reports.md` §19 lists scheduled report delivery among Phase 2 extensions, and it depends on the notification subsystem that `../04_API/profile.md` §3.2 stores preferences for in Phase 1.

## 11.1 The Capability

```
POST /api/v1/report-schedules
{
  "website_id": "…",
  "report_type": "executive",
  "report_format": "pdf",
  "frequency": "monthly",
  "delivery": { "method": "email", "recipients": ["client@example.com"] }
}
```

## 11.2 It Depends on Scheduled Scans

A scheduled report needs a scan to report on. `../04_API/websites.md` §16 places scheduled scans in Phase 2, and a schedule generates a report from the most recent completed scan at its trigger time.

## 11.3 Email Delivery Constraints

| Constraint | Reason |
|------------|--------|
| Attachment size cap of 10 MB | Larger is commonly rejected by mail servers |
| Above the cap, a share link is sent instead | `SHARING.md` §5 |
| Recipients must be confirmed | An unconfirmed address is a delivery vector |
| Delivery is logged | `../04_API/reports.md` §15 |
| The email states what it contains | The recipient may not expect it |

## 11.4 Recipient Confirmation Is Required

A schedule sending a security report to `client@example.com` must confirm that address before the first delivery.

Without it, a user could direct recurring security reports about a website to an arbitrary third party — and the reports describe exploitable weaknesses. `SHARING.md` §5 applies equivalent controls to hosted links.

## 11.5 The Email Names Its Contents Plainly

```
Subject: Monthly security report — example.com

This is an automated security assessment summary for example.com,
prepared by Sharma Digital using InspectWP.

Grade: B (82 / 100)
1 critical and 3 high-severity issues require attention.

The full report is attached.
```

`BRANDING.md` §11.2 requires truthful attribution — the email states who prepared it. And the summary in the body means a recipient who cannot open the attachment still receives the substance.

---

# 12. Future Formats

## 12.1 Phase 2

| Format | Type | Use |
|--------|------|-----|
| DOCX | Technical, Executive | Editable for an agency adding commentary |
| CSV | Technical | Findings table for a spreadsheet |
| Markdown | Technical | Pasting into a wiki or an issue tracker |

From `../03_DATABASE/reports.md` §6.

## 12.2 DOCX Is the Most Requested and the Most Awkward

An agency wanting to add its own commentary to an InspectWP report needs an editable document.

It also breaks two properties. `README.md` §2.5 makes reports immutable, and a DOCX is expected to be edited — so an edited DOCX is no longer the report whose checksum InspectWP recorded. And `../04_API/reports.md` §9.4's integrity verification becomes meaningless the moment a user saves the file.

The resolution is to treat DOCX as an *export for adaptation* rather than a report: the checksum verifies what InspectWP produced, and the document states that modifications are not attributable to InspectWP. That is a documentation change rather than an engine change, which is why it can wait for Phase 2.

## 12.3 CSV Carries Only the Findings Table

Not the whole report. A CSV of severity, title, rule, category, confidence, CVSS, status, and detection time — the columns of `TECHNICAL_REPORT.md` §8's summary table.

`JSON_REPORT.md` §5.1 already provides complete structured data. CSV exists for a spreadsheet, and a CSV attempting to represent nested evidence and Knowledge Base guidance would serve nobody.

## 12.4 Markdown Renders From the Same Content Model

`REPORT_ENGINE.md` §6.1 assembles one content model per report type and renders it three ways. Markdown is a fourth renderer over the same model.

One constraint: `../06_AI/PROMPTS.md` §8.4 forbids markdown in AI output precisely so it renders as plain text in HTML and PDF. A Markdown renderer must therefore *add* structure rather than pass through markup, which is straightforward given the typed section model.

---

# 13. Future Integrations

## 13.1 Phase 2 and Later

| Integration | Phase | Mechanism |
|-------------|:-----:|-----------|
| Webhook on report generation | 2 | `../04_API/WEBHOOKS.md` §4.2 `report.generated` |
| Email delivery | 2 | §11 |
| Object storage push to a customer bucket | 3 | Customer-supplied credentials |
| Jira, GitHub, GitLab issue creation | 4 | `../00_OVERVIEW/02_ROADMAP.md` Phase 4 |
| BI connectors | 4 | `../03_DATABASE/reports.md` §19 |

## 13.2 The Webhook Already Exists in the Contract

`../04_API/WEBHOOKS.md` §4.2 defines `report.generated`, and `../04_API/WEBHOOKS.md` §5.3 excludes evidence and Knowledge Base prose from payloads.

So a webhook consumer receives report metadata and a link, then retrieves the artifact through the authenticated endpoint in §3. The webhook notifies; it does not deliver.

That separation matters: `../04_API/WEBHOOKS.md` §12 notes that a webhook endpoint is an unauthenticated write surface protected only by signature verification, and pushing a security report through it would place the artifact somewhere the ownership chain does not reach.

## 13.3 Customer Bucket Push Requires Care

Writing reports into a customer's own object storage is a reasonable Phase 3 request.

It introduces a credential InspectWP holds for a customer's infrastructure and an outbound write to a customer-supplied target — which is the server-side request forgery surface that `../04_API/websites.md` §6.3 and `../04_API/WEBHOOKS.md` §9.4 both restrict elsewhere. The same allowlist reasoning would apply.

## 13.4 Issue Creation Is Not Export

`../06_AI/FUTURE_AGENTS.md` §6.3 places workflow automation in Phase 4 and fixes the boundary: an automated action must never transition a finding to `resolved`.

Creating a Jira issue from a finding is an action, not an export, and it belongs to that document rather than this one.

---

# 14. Export Rules

| Rule | Rationale |
|------|-----------|
| Every retrieval passes through the API | Authorization, revocability, and accounting |
| No presigned URLs, and no option to enable them | An option would be enabled and left on |
| Ownership resolves the full chain per download | Not once at issue |
| `410` for expiry, `404` for deleted | The distinction is available and useful |
| Downloads have their own rate limit bucket | Bandwidth-bound, not compute-bound |
| Filenames are descriptive | A downloads folder is not self-describing |
| Filenames use the scan date | They identify the assessment, not the render |
| Filenames are sanitized | Domains are customer-controlled |
| `attachment` always, including HTML | Inline rendering is an XSS risk |
| `nosniff` accompanies it | A browser must not override the disposition |
| PDF is not transport-compressed | Already compressed internally |
| HTML and JSON are, streamed | 5–10× reduction |
| Compression skipped for range requests | Byte offsets would be meaningless |
| Everything streams | Buffering a multi-megabyte artifact per download |
| Range requests supported and validated | Resumable downloads on poor connections |
| `ETag` derived from the checksum | The artifact is immutable |
| Checksum header omitted on partial responses | A full-file hash against a partial body invites a false mismatch |
| A server-side mismatch fails the download | Serving corruption silently is worse |
| Downloads are counted and audited | They mark the artifact leaving the platform |
| Range requests count once per session | Otherwise the number is meaningless |
| Batch export is asynchronous | Assembly exceeds the latency budget |
| Batch export fails wholly on an unowned report | Silent dropping is a probe oracle |
| Archives carry a manifest with checksums | Otherwise individual files are unverifiable |
| Archive retention is 24 hours | Derived from artifacts that already persist |
| Batch export is not bulk data extraction | JSON reports and the API serve that |
| Scheduled delivery requires recipient confirmation | Reports describe exploitable weaknesses |
| Webhooks notify; they do not deliver | The ownership chain must reach the artifact |

---

# 15. Summary

Every report retrieval passes through the authenticated API, and the presigned storage URL that would be the obvious optimization is deliberately absent — with no configuration to enable it, because an option like that gets switched on for a performance investigation and left on. A presigned URL is a bearer credential that resolves ownership once at issue rather than per retrieval, cannot be revoked when the report is deleted, appears in browser history, and loses the download accounting that `../04_API/reports.md` §9.7 requires. For artifacts that map a customer's exploitable weaknesses, the bandwidth cost of streaming through the application is the cheaper side of that trade.

Filenames are deliberately descriptive where storage keys are deliberately opaque. `STORAGE.md` §4.3 keeps keys free of any customer identifier because they appear in logs and console listings, while a downloads folder holding reports for six client sites needs names that distinguish them. The filename carries the scan date rather than the generation date, because it identifies the assessment rather than the moment someone rendered it.

HTML reports are served as attachments with `nosniff`, which is the download-path expression of the decision in `../04_API/reports.md` §9.5: a report contains values reflected from a scanned website, and rendering it inline from the API origin would execute untrusted content in a context holding the user's session.

The Phase 2 sections record two constraints worth fixing now. Batch export fails entirely if any requested report is unowned, because silently dropping identifiers would let a user probe for the existence of other tenants' reports. And scheduled email delivery requires recipient confirmation, because without it a user could direct recurring reports describing a website's exploitable weaknesses to an arbitrary third party.

---

# 16. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `STORAGE.md`
- `SHARING.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `TECHNICAL_REPORT.md`
- `BRANDING.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../04_API/reports.md`
- `../04_API/websites.md`
- `../04_API/profile.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/PAGINATION.md`
- `../04_API/WEBHOOKS.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/API_CLIENT.md`
- `../06_AI/PROMPTS.md`
- `../06_AI/FUTURE_AGENTS.md`
- `../03_DATABASE/reports.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Exports & Download specification |
