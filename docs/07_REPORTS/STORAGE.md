# InspectWP - Report Storage

**Project:** InspectWP  
**Document:** Report Storage  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Reporting & Analytics Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies where report artifacts live, how they are named and identified, how their integrity is verified, and how retention and cleanup work.

`../03_DATABASE/reports.md` §13 fixes the arrangement: generated reports are stored outside the database, with the database holding only metadata — file path, storage provider, file size, checksum.

That separation carries a consequence worth stating early. An artifact can be removed while its record persists, and `../04_API/reports.md` §12.2 relies on it for retention: an expired report keeps its metadata, its checksum, and its link to an immutable scan, so it can be regenerated. `README.md` §4.7 states the principle — retention removes artifacts, never records.

---

# 2. Scope

## In Scope

- Storage backends
- The storage key scheme
- Metadata held in the database
- Checksums and integrity
- Retention and expiry
- Cleanup
- Access control at rest
- Backup and durability
- Regeneration after loss

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Generation pipeline | `REPORT_ENGINE.md` |
| Download and streaming | `EXPORTS.md` |
| Shared links | `SHARING.md` |
| Report API contract | `../04_API/reports.md` |
| Infrastructure provisioning | `../10_DEPLOYMENT/` |
| Platform-wide data protection | `../08_SECURITY/` |

---

# 3. Backends

## 3.1 Two Backends

| Environment | Backend |
|-------------|---------|
| Development | Local file system |
| Production | Object storage |

From `../03_DATABASE/reports.md` §13.

## 3.2 One Interface

```python
class ReportStorage(Protocol):
    async def put(self, key: str, data: bytes | AsyncIterator[bytes],
                  content_type: str) -> StoredObject: ...
    async def get(self, key: str) -> AsyncIterator[bytes]: ...
    async def get_range(self, key: str, start: int, end: int | None) -> AsyncIterator[bytes]: ...
    async def exists(self, key: str) -> bool: ...
    async def delete(self, key: str) -> None: ...
    async def stat(self, key: str) -> ObjectStat | None: ...
```

The same abstraction reasoning as `../06_AI/PROVIDERS.md` §3.1: no application code above the storage layer knows which backend is in use, so a deployment change is configuration rather than a refactor.

`get_range` exists because `../04_API/reports.md` §9.3 supports range requests so an interrupted download can resume.

## 3.3 Local File System

```
/var/lib/inspectwp/reports/
└── 2026/
    └── 07/
        └── 31/
            └── e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e.pdf
```

| Property | Value |
|----------|-------|
| Root | Configuration |
| Layout | Date-partitioned |
| Permissions | `0600`, owned by the application user |
| Directory permissions | `0700` |

Date partitioning keeps directory sizes manageable and makes retention cleanup a directory walk rather than a full scan.

## 3.4 Object Storage

| Property | Value |
|----------|-------|
| Bucket | Configuration; not public |
| Encryption at rest | Server-side, mandatory |
| Versioning | Enabled |
| Public access | Blocked at the bucket level |
| Lifecycle rules | Not used — see §7.4 |

## 3.5 The Bucket Is Never Public

`../04_API/reports.md` §9 authenticates every download, and `../04_API/reports.md` §14.1 resolves ownership through the full chain from report to scan to website to project to user.

A public bucket would bypass all of it. Anyone who guessed or obtained a key would read a customer's security report, and `EXPORTS.md` §4 routes every retrieval through the API for exactly this reason.

## 3.6 Encryption at Rest Is Mandatory

A report contains a named website's exploitable weaknesses, and `../03_DATABASE/DATABASE_SCHEMA.md` §23 makes backup encryption mandatory for the database.

`../08_SECURITY/` owns key management.

---

# 4. Keys

## 4.1 Scheme

```
reports/{yyyy}/{mm}/{dd}/{report_id}.{ext}
```

```
reports/2026/07/31/e7a9c1b3-5d7f-4b9a-8c1e-3f5a7b9c1d3e.pdf
reports/2026/07/31/f8b0d2e4-6e8a-4c0b-9d2f-4a6b8c0d2e4f.html
reports/2026/07/31/a9c1b3d5-7f9a-4c1b-8d3e-5a7b9c1d3e5f.json
```

## 4.2 The Key Is Derived From the Report Identifier Only

Not from the website, the scan, the customer, or the report type.

| Excluded | Reason |
|----------|--------|
| Website domain | A key would disclose which customer's report it is |
| Customer or project identifier | Same |
| Scan number | Same, and it would allow enumeration within a website |
| Report type | Adds no addressing value |

## 4.3 A Key Must Disclose Nothing

Storage keys appear in logs, in monitoring, in backup manifests, and in object storage console listings.

A key of `reports/client-a/example.com/scan-26/technical.pdf` would tell anyone with access to any of those that a report exists for a named website — and would allow guessing adjacent keys. A UUID discloses nothing and cannot be guessed, which is the same reasoning `ADR-005` gives for UUID primary keys.

## 4.4 The Key Is Not the Download Filename

`EXPORTS.md` §5 supplies a descriptive filename in `Content-Disposition`:

```
example.com-technical-security-report-scan-26-2026-07-31.pdf
```

`../04_API/reports.md` §9.2 provides it, and `../05_FRONTEND/REPORT_PAGE.md` §7.3 notes why: a user downloading reports for six client sites needs to tell them apart in a downloads folder.

An opaque key at rest and a descriptive filename on delivery serve two different needs, and conflating them would sacrifice one.

## 4.5 Date Partitioning Is by Generation Date

Not by scan date. A report generated in August from a July scan lives under August.

Retention (§7) is measured from generation, so partitioning by generation makes cleanup a bounded directory walk.

## 4.6 Regeneration Produces a New Key

`../04_API/reports.md` §10.3 creates a new report record on regeneration and leaves the original untouched.

A new record means a new identifier means a new key. The original artifact and its checksum survive — which matters because `../05_FRONTEND/REPORT_PAGE.md` §9.3 notes that checksum may already have been recorded by whoever received the document.

---

# 5. Metadata

## 5.1 Held in the Database

| Field | Purpose |
|-------|---------|
| `report_id` | Primary identifier; derives the key |
| `storage_provider` | `local` or `object` |
| `storage_key` | The key |
| `file_size_bytes` | Streaming decisions, quota reporting |
| `checksum` | Integrity verification |
| `content_type` | Response header |
| `page_count` | PDF only |
| `expires_at` | Retention |
| `status` | `generating`, `completed`, `failed`, `archived` |
| `download_count` | Audit |
| `last_downloaded_at` | Audit |

Matching the output and status attributes in `../03_DATABASE/reports.md` §4.

## 5.2 The Storage Path Is Never Exposed

`../04_API/reports.md` §3.1 states it: the API never exposes a storage path.

Exposing it would leak the storage layout and invite direct access attempts that bypass the authorization in `../04_API/reports.md` §14.1. Retrieval is exclusively through `GET /reports/{report_id}/download`.

## 5.3 `storage_provider` Is Recorded per Report

A deployment migrating from local to object storage will hold reports in both.

Recording the provider per report means retrieval works for old and new artifacts during a migration, without a backfill being a prerequisite for the cutover.

## 5.4 Metadata Survives the Artifact

The central property of the separation.

| State | Metadata | Artifact |
|-------|:--------:|:--------:|
| `completed` | ✔ | ✔ |
| `archived` — expired | ✔ | ✖ |
| Deleted by the user | ✔, marked deleted | ✖ |
| Storage failure | ✔ | ✖ |

In every case the record retains the scan reference, the versions, and the checksum — so the artifact is regenerable and the historical fact that a report existed is preserved.

## 5.5 Two Reports of One Scan Can Differ

`TECHNICAL_REPORT.md` §6.2 renders timestamps in the generating user's time zone, and `BRANDING.md` §8.2 renders their attribution.

So two Technical PDFs of scan #26 generated by users in different zones have different bytes and different checksums. `REPORT_ENGINE.md` §9.1 requires determinism given identical `ReportData` — and the profile is part of that data, so this is consistent rather than a violation.

`../04_API/reports.md` §5.3's reuse check matches on scan, type, format, and options, not on the generating user. A second user generating the same combination receives the first user's report, with the first user's attribution. That is a deliberate simplification: it avoids storing near-identical artifacts per user, and the attribution names who generated it rather than who downloaded it.

---

# 6. Checksums

## 6.1 SHA-256 of the Stored Artifact

`../04_API/reports.md` §9.4 returns it on the resource and as `X-Checksum-SHA256`.

## 6.2 Computed Before Storage

```
Render
   │
   ▼
Compute SHA-256 over the rendered bytes
   │
   ▼
Write to storage
   │
   ▼
Read back and verify
   │
   ▼
Persist checksum · status = completed
```

## 6.3 Read-Back Verification

The artifact is read back and re-hashed before the report is marked complete.

A truncated write that went unnoticed would produce a `completed` report whose download fails or delivers a corrupt file. `REPORT_ENGINE.md` §12.5 requires that a `completed` report always have a retrievable artifact, and read-back is what makes that true rather than assumed.

Skipped for artifacts above 20 MB, where the read cost is material and the object storage backend's own integrity check suffices.

## 6.4 The JSON Report Embeds Its Own Checksum

`JSON_REPORT.md` §6.3 notes the oddity: a document cannot contain the checksum of itself.

```
Serialize with "checksum": "sha256:0000…"   placeholder
      │
      ▼
Compute SHA-256 of the serialized bytes
      │
      ▼
Substitute the real value in place, same byte length
      │
      ▼
The stored artifact's checksum is the embedded value
```

The placeholder is exactly the length of a hex SHA-256 with prefix, so substitution cannot change the byte count and invalidate the hash.

## 6.5 Verification Is Offered to Users

`../05_FRONTEND/REPORT_PAGE.md` §7.5 surfaces the checksum and the `shasum` command.

`../04_API/reports.md` §9.4 gives the reason: a report is evidence, and one presented to a client or an auditor should be verifiable as unmodified since generation. A consultant whose report is disputed can prove the file is the one InspectWP produced.

## 6.6 A Mismatch Is a Storage Fault

If a download's computed hash differs from the stored checksum, the artifact is corrupt.

```
Mark status = failed  ·  failure code report_file_missing
Log at ERROR with the report id and storage key
Offer regeneration
```

`../04_API/reports.md` §9.6 registers `report_file_missing` as `retryable: safe`, and regeneration reproduces the artifact from the immutable scan.

---

# 7. Retention

## 7.1 Per Plan

| Plan | Artifact Retention |
|------|--------------------|
| Free | 90 days from generation |
| Premium | Indefinite |

From `../04_API/reports.md` §12.2.

## 7.2 Expiry Archives the Artifact, Not the Record

```
expires_at reached
      │
      ▼
Delete the artifact from storage
      │
      ▼
status = archived  ·  storage_key retained  ·  checksum retained
      │
      ▼
Download → 410 report_expired
Regenerate → new artifact from the immutable scan
```

## 7.3 The Wording Is "Preserved", Consistently

`../05_FRONTEND/REPORT_PAGE.md` §11.2, `../04_API/RATE_LIMITING.md` §7.1, and `README.md` §4.7 all use it.

The scan, its findings, and its evidence are permanent under `ADR-010` and `../03_DATABASE/scan_sessions.md` §18. Only the rendered file expires, and it is reproducible.

Writing "90 days retained" would imply the audit history was deleted, which is false and would undercut the guarantee the product rests on. `../05_FRONTEND/SETTINGS_PAGE.md` §9.5 uses "90 days visible" for the parallel scan-history case for the same reason.

## 7.4 Object Storage Lifecycle Rules Are Not Used

It would be simpler to configure a bucket lifecycle policy to expire objects after 90 days.

It is not done, because the policy would not know the plan. A Premium customer's artifacts must persist indefinitely, and a bucket-level rule cannot distinguish them — nor can it update `status` to `archived` so `../04_API/reports.md` §12.2 can return `410 report_expired` rather than a `500`.

Retention is enforced by a scheduled job that reads `expires_at` from the database, which knows both the plan and the record.

## 7.5 A Plan Upgrade Does Not Restore Expired Artifacts

An artifact deleted at 90 days is gone. Upgrading extends retention for artifacts that still exist and removes `expires_at` from future ones.

The expired report remains regenerable, which is the whole point of §7.2. `../05_FRONTEND/REPORT_PAGE.md` §11.1 offers regeneration on the expiry notice.

## 7.6 Retention Is Configurable

```
REPORT_RETENTION_FREE_DAYS=90
REPORT_RETENTION_PREMIUM_DAYS=0
```

Zero meaning indefinite. `../04_API/RATE_LIMITING.md` §3.4 makes plan limits configuration so pricing can change without a deployment, and retention is a plan limit.

---

# 8. Cleanup

## 8.1 The Scheduled Job

```
Daily, off-peak
      │
      ▼
Select reports where expires_at < now and status = completed
      │
      ▼
For each, in batches:
   delete the artifact
   set status = archived
   write an audit event
      │
      ▼
Reconcile orphans        §8.3
```

## 8.2 Deletion Is Idempotent

An artifact already absent is not an error. The job sets `status = archived` regardless, so a partial previous run resolves on the next.

## 8.3 Orphan Reconciliation

Two directions:

| Orphan | Cause | Action |
|--------|-------|--------|
| Artifact with no record | Crash between write and commit | Delete after 24 hours |
| Record with no artifact | Storage failure, or manual deletion | Set `status = archived`, log at `WARNING` |

The first arises because `REPORT_ENGINE.md` §4.1 writes the artifact before updating the record. A 24-hour grace period avoids deleting an artifact for a record that is mid-commit.

The second is how a silent storage loss becomes visible rather than surfacing as a `report_file_missing` when a user downloads.

## 8.4 User Deletion Removes the Artifact Immediately

`../04_API/reports.md` §11.2 deletes the stored artifact and marks the record deleted.

`../05_FRONTEND/REPORT_PAGE.md` §10.2 notes that report deletion is the one deletion in InspectWP that removes real data, and that it is safe because a report is derived — the immutable scan, its findings, and its Artifact all remain.

## 8.5 Failed Generations Leave Nothing

`REPORT_ENGINE.md` §12.5 writes to storage only after a successful render and checksum, so a failed generation produces no artifact to clean up.

That is why `report_file_missing` genuinely indicates a storage inconsistency rather than a half-written file.

---

# 9. Access Control at Rest

## 9.1 Layers

```
Layer 1  API authorization
         Ownership chain per ../04_API/reports.md §14.1

Layer 2  Bucket or directory policy
         No public access; application credentials only

Layer 3  Encryption at rest
         Server-side, mandatory

Layer 4  Opaque keys
         Disclose nothing, cannot be guessed
```

## 9.2 Layer 1 Is the Authorization

Layers 2 through 4 are defence in depth. Every retrieval passes through `GET /reports/{report_id}/download`, which resolves ownership from report to scan to website to project to user.

`EXPORTS.md` §4.2 forbids presigned URLs for this reason: a presigned URL is a bearer credential that bypasses the ownership check for its lifetime.

## 9.3 Application Credentials Are Narrow

| Permission | Granted |
|------------|:-------:|
| Put object under `reports/` | ✔ |
| Get object under `reports/` | ✔ |
| Delete object under `reports/` | ✔ |
| List bucket | ✖ |
| Modify bucket policy | ✖ |
| Access other prefixes | ✖ |

List is withheld deliberately. Nothing in the application enumerates the bucket — keys are derived from database records — and withholding it means a compromised application credential cannot discover which reports exist.

## 9.4 Keys Are Not Logged

Storage keys appear in structured logs only under `DEBUG`, which is not enabled in production.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §20 forbids logging sensitive data, and while a key discloses nothing by §4.3, a log containing keys plus a compromised credential would together enable retrieval.

---

# 10. Durability and Backup

## 10.1 Artifacts Are Derived Data

| Data | Recoverable |
|------|-------------|
| Scan Sessions | ✖ — must be backed up |
| Finding Instances | ✖ — must be backed up |
| Knowledge Base | ✖ — must be backed up |
| Report metadata | ✖ — must be backed up |
| Report artifacts | ✔ — regenerable |

`../03_DATABASE/DATABASE_SCHEMA.md` §23 requires daily database backups with point-in-time recovery. Artifacts do not need the same treatment.

## 10.2 Artifacts Are Not Backed Up

A deliberate decision. Object storage durability is high, and a lost artifact is regenerable from the immutable scan.

Backing up an artifact store that grows with every report, to protect data that can be reproduced from data already backed up, is cost without benefit. `../03_DATABASE/DATABASE_SCHEMA.md` §22 requires reports generated from historical scans to remain reproducible, and this is what that requirement buys.

## 10.3 A Regenerated Artifact Is Not Byte-Identical Unless Versions Match

`../04_API/reports.md` §10.4 promises identical findings and remediation, and acknowledges layout may differ if the generator changed.

So a regenerated artifact recovers the *content* and may not reproduce the original checksum. `REPORT_ENGINE.md` §10.2 makes the two version axes distinguish this, and a recipient holding a checksum from the original would need the original generator version to reproduce it.

Retaining the original checksum on the record (§5.4) is what makes that determinable rather than a guess.

## 10.4 Object Storage Versioning Is Enabled

Protects against accidental deletion or overwrite through operator error, with a short retention on non-current versions.

It is not a substitute for regeneration — it protects against a mistake, not against a design assumption.

---

# 11. Capacity

## 11.1 Growth

| Input | Estimate |
|-------|---------:|
| Average artifact size | 1.5 MB |
| Reports per scan | 1.4 |
| Scans per website per month | 4 |
| Storage per website per month | ~8 MB |
| Storage per 1,000 websites per year | ~100 GB |

## 11.2 Free Tier Retention Bounds Growth

At 90 days, a Free user's artifact footprint reaches a steady state rather than growing indefinitely.

`../04_API/RATE_LIMITING.md` §7.1 gives a Free user 25 scans and 50 report generations per month, so the bound is roughly 50 × 3 × 1.5 MB ≈ 225 MB per user at steady state.

## 11.3 PDF Dominates

| Format | Share of Storage |
|--------|-----------------:|
| PDF | ~70% |
| JSON | ~20% |
| HTML | ~10% |

`PDF_REPORT.md` §10.6 and `JSON_REPORT.md` §13 give the typical sizes. HTML is the smallest and JSON the most compressible.

## 11.4 Compression at Rest

Object storage stores artifacts as generated, without additional compression.

PDF is already compressed internally. HTML and JSON would compress well, but `EXPORTS.md` §6 applies transport compression on download, and compressing at rest would mean decompressing to serve a range request — which `../04_API/reports.md` §9.3 requires for resumable downloads.

---

# 12. Storage Rules

| Rule | Rationale |
|------|-----------|
| Artifacts outside the database, metadata inside | `../03_DATABASE/reports.md` §13 |
| One storage interface | Backend change is configuration |
| The bucket is never public | Every retrieval must pass authorization |
| Encryption at rest is mandatory | Artifacts contain exploitable weaknesses |
| Keys derive from the report identifier only | A key must disclose nothing |
| Keys are opaque, not descriptive | Logs and console listings would leak |
| The key is not the download filename | Two different needs |
| Partitioned by generation date | Retention cleanup is a bounded walk |
| Regeneration produces a new key | The original checksum may be recorded elsewhere |
| The storage path is never exposed by the API | Prevents bypass attempts |
| `storage_provider` recorded per report | Migration without a backfill prerequisite |
| Metadata survives the artifact | Regeneration and historical record |
| Checksum computed before storage, verified by read-back | `completed` must mean retrievable |
| JSON embeds its own checksum via fixed-length placeholder | Substitution must not change byte count |
| A checksum mismatch marks the report failed | Corruption must not be served |
| Expiry archives the artifact, keeps the record | Regeneration remains possible |
| The wording is "preserved", consistently | "Retained" would falsely imply deletion of history |
| Lifecycle rules are not used | A bucket policy cannot know the plan |
| Retention is configurable | Plan limits are configuration |
| Cleanup is idempotent | A partial run resolves on the next |
| Orphans reconciled in both directions | Silent loss becomes visible |
| Failed generations leave no artifact | `report_file_missing` means what it says |
| List permission is withheld | A compromised credential cannot enumerate |
| Artifacts are not backed up | They are regenerable from backed-up data |
| A regenerated artifact may not match the original checksum | Generator version determines it |

---

# 13. Summary

Report artifacts live outside the database and their metadata lives inside it, which is what allows an artifact to be removed while its record persists. That separation is load-bearing: an expired report keeps its checksum, its versions, and its link to an immutable scan, so it can be regenerated — and the wording used throughout the product is that the scan and findings are *preserved*, because writing "90 days retained" would falsely imply the audit history was deleted.

Storage keys are derived from the report identifier alone, with no website, customer, or scan number. Keys appear in logs, monitoring, backup manifests, and object storage console listings, and a key of `reports/client-a/example.com/scan-26/technical.pdf` would disclose that a report exists for a named website and invite guessing adjacent keys. The descriptive filename a user sees on download is supplied separately in `Content-Disposition`, because an opaque key at rest and a recognizable filename on delivery serve two different needs.

Two operational choices are worth noting. Object storage lifecycle rules are not used for retention, because a bucket policy cannot know the customer's plan and cannot update the record's status so the API can return `410 report_expired` rather than a `500`. And artifacts are deliberately not backed up: object storage durability is high, a lost artifact is regenerable from an immutable scan that *is* backed up, and protecting reproducible data with a second copy is cost without benefit.

Integrity is verified twice — the checksum is computed over the rendered bytes and the artifact is read back and re-hashed before the report is marked complete. `REPORT_ENGINE.md` §12.5 requires that a `completed` report always have a retrievable artifact, and read-back is what makes that a fact rather than an assumption. It also means `report_file_missing` genuinely indicates storage loss rather than a half-written file, because a failed render never writes anything at all.

---

# 14. Related Documents

- `README.md`
- `REPORT_ENGINE.md`
- `HTML_REPORT.md`
- `PDF_REPORT.md`
- `JSON_REPORT.md`
- `EXPORTS.md`
- `SHARING.md`
- `BRANDING.md`
- `TECHNICAL_REPORT.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/reports.md`
- `../04_API/RATE_LIMITING.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/SETTINGS_PAGE.md`
- `../06_AI/PROVIDERS.md`
- `../03_DATABASE/reports.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../08_SECURITY/`
- `../10_DEPLOYMENT/`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Report Storage specification |
