# InspectWP - API Pagination

**Project:** InspectWP  
**Document:** Pagination Contract  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Backend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how InspectWP returns collections.

Pagination is mandatory on every collection endpoint. `../03_DATABASE/DATABASE_SCHEMA.md` §21 states that pagination is required for large datasets, and `../01_ARCHITECTURE/ARCHITECTURE.md` §18 lists it as a core performance strategy. This document specifies the single mechanism that satisfies both.

The contract exists because collections in InspectWP grow without bound. A website accumulates scan sessions indefinitely — historical scans are retained permanently under `../03_DATABASE/scan_sessions.md` §18 — and a single scan produces dozens of findings. An agency monitoring two hundred websites for two years holds a findings history that no endpoint may attempt to return in one response.

---

# 2. Scope

## In Scope

- The cursor pagination contract used by every collection endpoint
- Cursor encoding, stability, and expiry
- Page metadata and its guarantees
- Page size limits and defaults
- Total counts and why they are opt-in
- Interaction with sorting and filtering
- Client traversal patterns

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Filter grammar and sortable fields | `FILTERING_AND_SORTING.md` |
| Response envelope and field naming | `API_GUIDELINES.md` §7, §8 |
| Error codes returned for invalid cursors | `ERROR_HANDLING.md` §8.1 |
| Index strategy supporting paginated queries | `../03_DATABASE/*.md` Index Strategy sections |
| Infinite scroll and table pagination UI | `../05_FRONTEND/` |

---

# 3. Why Cursor Pagination

InspectWP uses cursor pagination — sometimes called keyset pagination — everywhere. Offset pagination is not supported. This is a deliberate decision with three justifications.

## 3.1 Correctness Over Append-Only Data

Scan Sessions and Finding Instances are append-only and immutable (`ADR-010`). New rows arrive at the front of the default ordering, which is `-created_at`. Under offset pagination, that produces provably wrong results:

```
Client reads page 1        OFFSET 0  LIMIT 25   → rows  1–25
New scan completes         a row is inserted at position 1
Client reads page 2        OFFSET 25 LIMIT 25   → rows 25–49
                                                   ↑
                                          row 25 is returned twice,
                                          and one row is never seen
```

The user sees a duplicate and silently misses a finding. In a security product, silently omitting a finding from a list is not a cosmetic defect.

Cursor pagination encodes *where the previous page ended* rather than *how many rows to skip*, so insertions ahead of the cursor cannot shift the window.

## 3.2 Constant-Time Page Access

`OFFSET 10000` requires PostgreSQL to locate and discard ten thousand rows before returning any. Latency grows linearly with depth, and the p95 budget of 300 ms in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 fails on deep pages precisely when a customer with a long history is looking.

A cursor becomes an indexed range predicate:

```sql
WHERE (created_at, id) < ('2026-07-30T11:42:00Z', '3f7c...')
ORDER BY created_at DESC, id DESC
LIMIT 26
```

The composite indexes already specified in the entity documents — `(website_id, started_at DESC)` in `scan_sessions.md` §17, `(scan_session_id, severity)` in `finding_instances.md` §15 — make this an index range scan whose cost does not depend on how far into the collection the client has travelled.

## 3.3 One Mechanism, No Exceptions

Supporting both offset and cursor pagination would double the query surface, double the test matrix, and let clients choose the mechanism that breaks under load. One mechanism is documented, implemented, and tested.

## 3.4 What Is Given Up

Cursor pagination cannot jump to "page 7". This is an honest cost, and it is acceptable because no InspectWP interface needs random page access: dashboards show recent activity, findings lists are filtered and sorted rather than numbered, and reports are generated server-side from complete datasets rather than assembled from pages.

Where a user genuinely needs to narrow a large collection, filtering is the correct tool and is specified in `FILTERING_AND_SORTING.md`. Filtering answers "show me the critical findings on this website", which is the real question behind "let me jump to page 7".

---

# 4. Request Contract

## 4.1 Parameters

| Parameter | Type | Default | Constraints | Purpose |
|-----------|------|---------|-------------|---------|
| `limit` | integer | `25` | 1–100 | Maximum items in the page |
| `cursor` | string | absent | Opaque | Position returned by a previous page |
| `include_total` | boolean | `false` | — | Request an exact total count |

## 4.2 First Page

Omit `cursor`:

```http
GET /api/v1/websites/3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8/scans?limit=25
Authorization: Bearer <access_token>
```

## 4.3 Subsequent Pages

Pass the `next_cursor` from the previous response verbatim:

```http
GET /api/v1/websites/3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8/scans
    ?limit=25
    &cursor=eyJ2IjoxLCJzIjoiLXN0YXJ0ZWRfYXQiLCJrIjpbIjIwMjYtMDctMzBUMTE6NDI6MDBaIiwiM2Y3YyJdLCJmIjoiYTdmM2M5ZTEifQ
```

Cursors are opaque. Clients must not decode, construct, modify, or persist them beyond the lifetime of a traversal.

## 4.4 Cursor and Query Consistency

A cursor is bound to the query that produced it. Changing `sort` or any filter while reusing a cursor returns `422 Unprocessable Entity` with code `invalid_cursor`.

```http
GET /api/v1/findings?severity=critical&cursor=<cursor from an unfiltered query>

422 Unprocessable Entity

{
  "error": {
    "code": "invalid_cursor",
    "message": "The cursor does not match the current query parameters. Restart the traversal from the first page.",
    "category": "validation",
    "details": {
      "reason": "filter_mismatch"
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/invalid_cursor"
  }
}
```

Rejecting the mismatch is the safe behaviour. Silently applying a stale cursor to a new query would return a page from the middle of a result set the client has never seen, which is worse than an error.

`limit` is exempt: a client may change page size mid-traversal without invalidating the cursor.

---

# 5. Page Size

| Property | Value | Rationale |
|----------|-------|-----------|
| Default | 25 | Fills a typical table viewport without over-fetching |
| Minimum | 1 | Useful for existence probes and integration tests |
| Maximum | 100 | Bounds serialization cost and response size |

A `limit` above 100 returns `422 Unprocessable Entity` with code `limit_exceeded`:

```json
{
  "error": {
    "code": "limit_exceeded",
    "message": "The maximum page size is 100.",
    "category": "validation",
    "details": {
      "requested_limit": 500,
      "maximum_limit": 100
    },
    "request_id": "9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b",
    "timestamp": "2026-07-31T11:42:07Z",
    "documentation_url": "https://docs.inspectwp.com/api/errors/limit_exceeded"
  }
}
```

The request is rejected rather than silently clamped. Silent clamping means a client requesting 500 receives 100, concludes the collection has 100 items, and stops — a data-loss bug that is very hard to find. An explicit error surfaces the mistake immediately.

## 5.1 Resource-Specific Maxima

Two resources carry heavier payloads and reduce the ceiling:

| Resource | Maximum `limit` | Reason |
|----------|-----------------|--------|
| `GET /findings` with `expand=knowledge_base` | 25 | Each expansion inlines a full Knowledge Base article |
| `GET /scans` with `fields` including `scan_artifact` | 10 | Scan Artifacts contain raw headers, DNS records, and SSL details |

These maxima are stated in the resource documents and enforced identically, with `limit_exceeded` naming the applicable maximum.

---

# 6. Response Contract

## 6.1 Envelope

```json
200 OK

{
  "data": [
    {
      "scan_id": "b2d4f6a8-1c3e-4a5b-8d9e-0f1a2b3c4d5e",
      "scan_number": 26,
      "scan_type": "full_scan",
      "scan_status": "completed",
      "security_score": 82,
      "grade": "B",
      "started_at": "2026-07-31T11:42:10Z",
      "completed_at": "2026-07-31T11:42:38Z"
    },
    {
      "scan_id": "a1c3e5f7-9b2d-4e6a-8c1f-3d5b7a9c1e3f",
      "scan_number": 25,
      "scan_type": "verification_scan",
      "scan_status": "completed",
      "security_score": 79,
      "grade": "C",
      "started_at": "2026-07-29T08:14:02Z",
      "completed_at": "2026-07-29T08:14:09Z"
    }
  ],
  "pagination": {
    "limit": 25,
    "has_more": true,
    "next_cursor": "eyJ2IjoxLCJzIjoiLXN0YXJ0ZWRfYXQiLCJrIjpbIjIwMjYtMDctMjlUMDg6MTQ6MDJaIiwiYTFjMyJdLCJmIjoiYTdmM2M5ZTEifQ",
    "prev_cursor": null,
    "total_count": null
  }
}
```

## 6.2 Pagination Object

| Field | Type | Always Present | Meaning |
|-------|------|:--------------:|---------|
| `limit` | integer | Yes | Page size actually applied |
| `has_more` | boolean | Yes | Whether further items exist after this page |
| `next_cursor` | string \| null | Yes | Cursor for the following page; `null` when `has_more` is `false` |
| `prev_cursor` | string \| null | Yes | Cursor for the preceding page; `null` on the first page |
| `total_count` | integer \| null | Yes | Exact total when `include_total=true`, otherwise `null` |

## 6.3 Guarantees

The contract makes five promises that clients may rely on.

**`has_more` is exact.** It is computed by requesting `limit + 1` rows and discarding the extra, never estimated. A client that trusts `has_more` will not terminate a traversal early.

**`data` never exceeds `limit`.** The sentinel row is removed before serialization.

**An empty collection returns `200`, not `404`.** `data` is `[]`, `has_more` is `false`, both cursors are `null`. An empty result is a successful query.

**Ordering is total.** Every sort includes the resource identifier as a final tiebreaker (§8.2), so no two items can compare equal and no item can be skipped or duplicated between pages.

**`next_cursor` is `null` if and only if `has_more` is `false`.** These two fields never disagree.

## 6.4 Empty Collection

```json
200 OK

{
  "data": [],
  "pagination": {
    "limit": 25,
    "has_more": false,
    "next_cursor": null,
    "prev_cursor": null,
    "total_count": null
  }
}
```

---

# 7. Cursor Encoding

Cursors are opaque to clients. The internal structure is documented here for backend implementers and for anyone debugging a traversal.

## 7.1 Structure

A cursor is a base64url-encoded, unpadded JSON object:

```json
{
  "v": 1,
  "s": "-started_at",
  "k": ["2026-07-29T08:14:02Z", "a1c3e5f7-9b2d-4e6a-8c1f-3d5b7a9c1e3f"],
  "f": "a7f3c9e1",
  "d": "forward"
}
```

| Key | Meaning |
|-----|---------|
| `v` | Cursor format version; allows the encoding to evolve |
| `s` | Sort specification the cursor was produced under |
| `k` | Sort key values of the boundary row, ending with its identifier |
| `f` | Hash of the normalized filter set, used for the consistency check in §4.4 |
| `d` | Direction: `forward` or `backward` |

## 7.2 Why the Filter Hash Exists

Without `f`, a client could pass a cursor from an unfiltered findings query into a `severity=critical` query. The resulting page would be positionally valid and semantically meaningless. The hash makes that mismatch detectable, producing `invalid_cursor` rather than a plausible-looking wrong answer.

## 7.3 Why the Cursor Is Opaque

Encoding is base64url rather than a readable composite key so that:

- The internal sort key composition can change without breaking clients
- Clients cannot hand-craft cursors that produce unindexed queries
- Column names and internal ordering semantics are not part of the public contract

Opacity is a versioning tool, not obfuscation.

## 7.4 Query Translation

For `sort=-started_at` with the cursor above:

```sql
SELECT ...
FROM scan_sessions
WHERE website_id = $1
  AND (started_at, id) < ($2, $3)
ORDER BY started_at DESC, id DESC
LIMIT 26;
```

Backward traversal inverts both the comparison and the `ORDER BY`, then reverses the resulting rows before serialization so `data` is always in the client's requested order.

## 7.5 Validity

Cursors do not expire on a timer. A cursor remains valid as long as:

- The cursor format version is supported
- The sort specification is unchanged
- The filter hash matches
- The referenced resource still exists

A cursor pointing at a row that has since been hard-deleted still works: the comparison is against key *values*, not a row reference. Because Scan Sessions, Finding Instances, and Reports are never hard-deleted (`../03_DATABASE/DATABASE_SCHEMA.md` §12), this case arises only for soft-deleted Projects and Websites, where the boundary values remain a valid position in the ordering.

Unsupported cursor versions return `invalid_cursor` with `details.reason` set to `unsupported_version`.

---

# 8. Interaction With Sorting

## 8.1 Default Ordering

Every collection has a documented default sort so pagination is deterministic without client input.

| Collection | Default Sort | Rationale |
|------------|--------------|-----------|
| `GET /projects` | `-created_at` | Newest projects first |
| `GET /websites` | `-created_at` | Newest websites first |
| `GET /scans` | `-started_at` | Scan history reads newest-first |
| `GET /findings` | `severity,-detected_at` | Highest risk first, then most recent |
| `GET /reports` | `-generated_at` | Newest reports first |
| `GET /security-checks` | `rule_id` | Catalog reads as a stable index |
| `GET /knowledge-base` | `kb_id` | Reference material reads as a stable index |
| `GET /auth/sessions` | `-last_used_at` | Most recently active device first |

The findings default deserves comment. Ordering by severity before recency reflects the product philosophy in `../00_OVERVIEW/00_PROJECT_VISION.md` §8: findings are presented in the order the user should act on them. Severity sorting follows the enum's risk order — `critical`, `high`, `medium`, `low`, `info` — not alphabetical order.

## 8.2 Tiebreaker

Every sort has the resource identifier appended as a final descending tiebreaker, whether or not the client requested it:

```
sort=-started_at          →  ORDER BY started_at DESC, id DESC
sort=severity,-detected_at →  ORDER BY severity ASC, detected_at DESC, id DESC
```

This is mandatory. Two scans can share a `started_at` value to millisecond precision; two findings from the same scan share `detected_at` exactly. Without a unique tiebreaker the ordering is not total, and rows can be duplicated or skipped at page boundaries — the same defect that disqualifies offset pagination.

## 8.3 Sortable Fields

Only indexed fields are sortable, and the sortable set is enumerated per resource in `FILTERING_AND_SORTING.md` §7. An unsupported field returns `422` with code `unsupported_sort_field`. This restriction is what keeps paginated queries index-backed and therefore within budget.

---

# 9. Total Counts

## 9.1 Opt-In Only

`total_count` is `null` unless the client sends `include_total=true`.

```http
GET /api/v1/findings?website_id=3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8&include_total=true
```

```json
{
  "data": [ "..." ],
  "pagination": {
    "limit": 25,
    "has_more": true,
    "next_cursor": "eyJ2IjoxLCJzIjo...",
    "prev_cursor": null,
    "total_count": 1847
  }
}
```

## 9.2 Why Counting Is Opt-In

An exact count requires a second aggregate query over the entire filtered set. On a findings history of a hundred thousand rows this can cost more than the page itself, and most callers do not need it — infinite-scroll lists and dashboard widgets care only about `has_more`.

Making counts opt-in means the common request stays fast and the caller that genuinely needs a total pays for it knowingly.

## 9.3 Cost and Restrictions

| Property | Value |
|----------|-------|
| Additional cost | One `COUNT(*)` over the filtered set |
| Computed on | The first page only; later pages return the cached value in the cursor traversal |
| Cache | 60 seconds per user, per normalized query, in Redis |
| Maximum | Counts above 10,000 return `10000` with `total_count_is_capped: true` |

The cap exists because the difference between 47,000 and 48,000 findings is not information a user acts on, while the count that produces it is expensive. When the cap applies, the pagination object carries the flag:

```json
"pagination": {
  "limit": 25,
  "has_more": true,
  "next_cursor": "eyJ2IjoxLCJzIjo...",
  "prev_cursor": null,
  "total_count": 10000,
  "total_count_is_capped": true
}
```

Clients should render this as "10,000+".

## 9.4 Precomputed Counts Are Not Pagination Totals

Dashboards do not use `include_total`. Website and scan severity breakdowns are maintained as denormalized values per `../03_DATABASE/websites.md` §18 and `../03_DATABASE/scan_sessions.md` §4, and are returned on the resource itself:

```json
GET /api/v1/websites/{website_id}/overview

{
  "website_id": "3f7c2a91-5b6d-4e8f-a1b2-c3d4e5f6a7b8",
  "latest_security_score": 82,
  "open_finding_count": 14,
  "critical_count": 1,
  "high_count": 3,
  "medium_count": 6,
  "low_count": 4,
  "info_count": 0
}
```

These are the numbers dashboards display. Pagination totals answer a different question — how long is this specific filtered list — and should not be used for summary tiles.

---

# 10. Client Traversal Patterns

## 10.1 Forward Traversal

```
GET /api/v1/findings?limit=50
        │
        ▼
has_more == true?
        │
   ┌────┴─────┐
  yes         no
   │           │
   ▼           ▼
GET ...?limit=50&cursor=<next_cursor>    done
   │
   └──► loop
```

Clients terminate on `has_more == false`, never on an empty `data` array — a full final page is possible, and treating it as "not finished" is correct.

## 10.2 Backward Traversal

`prev_cursor` walks toward the start of the collection, supporting a "previous page" control in table views. It is `null` on the first page.

```http
GET /api/v1/scans?limit=25&cursor=<prev_cursor>
```

The response is ordered identically to a forward page; the client does not reverse anything.

## 10.3 Bounded Export

Exports must be bounded. A client extracting a full findings history should filter by scan and stop at a defined ceiling:

```
GET /api/v1/scans/{scan_id}/findings?limit=100
    │
    ▼
Accumulate; follow next_cursor
    │
    ▼
Stop at 10,000 items or when has_more == false
```

For genuinely complete datasets, the correct tool is a JSON report (`reports.md` §6), which is generated asynchronously by a worker and delivers the whole scan in one artifact. Paginating an entire history through the API to reconstruct what a report already provides wastes both parties' capacity.

## 10.4 Anti-Patterns

| Anti-Pattern | Consequence |
|--------------|-------------|
| Decoding or constructing cursors | Breaks on any cursor format change |
| Persisting cursors across sessions | Sort or filter drift produces `invalid_cursor` |
| Reusing a cursor after changing filters | `422 invalid_cursor` |
| Requesting `limit=1000` | `422 limit_exceeded` |
| Sending `include_total=true` on every page | Redundant; the value is stable within a traversal |
| Terminating on empty `data` instead of `has_more` | Premature termination on a full final page |
| Paginating to build a dashboard count | Use precomputed overview values instead |

---

# 11. Implementation Requirements

Requirements for the backend implementation of any paginated endpoint.

| Requirement | Detail |
|-------------|--------|
| Sentinel fetch | Query `limit + 1` rows; `has_more` is whether the extra row exists |
| Index coverage | The `(sort_field, id)` tuple must be covered by an index; verified against the entity Index Strategy |
| Total ordering | The identifier tiebreaker is appended in the query builder, never left to callers |
| Parameter binding | Cursor key values are bound parameters, never interpolated |
| Cursor validation | Version, sort match, filter hash, and structure validated before query construction |
| Filter hash | Computed from the normalized, sorted filter set so parameter order does not affect the hash |
| Ownership scoping | Ownership predicates are applied before pagination, so a cursor cannot cross a tenant boundary |
| Count caching | `total_count` cached in Redis for 60 seconds per user and normalized query |
| Cap enforcement | Counts are computed with a `LIMIT 10001` guard rather than an unbounded aggregate |

The ownership requirement is the one most easily overlooked. Because ownership is enforced as a query predicate rather than a post-filter, a page can never contain another tenant's rows, and `has_more` can never reflect rows the caller may not see.

---

# 12. Testing Requirements

| Test | Assertion |
|------|-----------|
| Full traversal completeness | Every item appears exactly once across all pages |
| Insertion during traversal | Inserting rows at the front does not duplicate or skip items |
| Deletion during traversal | Soft-deleting a boundary row does not break the following page |
| Boundary page | A collection of exactly `limit` items returns `has_more == false` |
| Empty collection | `200`, empty `data`, `null` cursors |
| Tiebreaker stability | Items sharing a sort value paginate without duplication |
| Filter mismatch | Cursor reuse with changed filters returns `invalid_cursor` |
| Limit rejection | `limit=101` returns `limit_exceeded` |
| Backward traversal | Walking backward from page 3 reproduces page 2 exactly |
| Count correctness | `total_count` equals the number of items in a full traversal, up to the cap |
| Cap flag | Sets above the cap return `10000` and `total_count_is_capped: true` |
| Index usage | `EXPLAIN` shows an index scan, not a sequential scan, for each paginated query |
| Ownership isolation | A cursor from one tenant returns no rows for another tenant |

---

# 13. Summary

Every InspectWP collection is paginated with opaque cursors, a default page size of 25, and a hard maximum of 100.

Cursor pagination is used exclusively because InspectWP's largest collections are append-only and immutable, where offset pagination provably duplicates and skips rows as new scans arrive — an unacceptable failure mode for a product whose value depends on not omitting findings. Cursors also give constant-time page access, which is what makes the 300 ms collection budget achievable at any traversal depth.

Responses carry a `data` array and a `pagination` object whose `has_more` flag is exact rather than estimated, whose cursors are `null` at the collection boundaries, and whose ordering is made total by an identifier tiebreaker appended to every sort. Total counts are opt-in and capped, because exact counts over large filtered sets cost more than the pages they describe, and because dashboards should read precomputed overview values instead.

The cost of this design is the inability to jump to an arbitrary page number. That capability is deliberately traded for correctness and predictable latency, and filtering serves the underlying user need better than page numbers ever did.

---

# 14. Related Documents

- `API_GUIDELINES.md`
- `FILTERING_AND_SORTING.md`
- `ERROR_HANDLING.md`
- `scans.md`
- `findings.md`
- `reports.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../03_DATABASE/scan_sessions.md`
- `../03_DATABASE/finding_instances.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Pagination contract |
