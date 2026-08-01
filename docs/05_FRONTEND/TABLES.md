# InspectWP - Tables

**Project:** InspectWP  
**Document:** Data Tables  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how tabular data is presented in the InspectWP web application.

Tables are the primary interface of this product. Findings, scans, websites, projects, reports, and the rule catalog are all lists, and a user's working day is largely spent scanning, filtering, and sorting them. `../03_DATABASE/finding_instances.md` §17 identifies finding queries as the most frequently executed operations after dashboard requests — the interface equivalent is that the findings table is the screen users spend the most time in front of.

One decision shapes everything here: the API uses cursor pagination exclusively and does not support page numbers. `../04_API/PAGINATION.md` §3 explains why — scan sessions and findings are append-only, and offset pagination provably duplicates and skips rows as new scans arrive. A silently skipped finding is not a cosmetic defect in a security product, so the interface adapts to cursors rather than faking pages.

---

# 2. Scope

## In Scope

- The shared table component contract
- Cursor pagination in the interface
- Filtering and sorting
- Row selection and bulk actions
- Row expansion and detail panels
- Virtualization
- Empty, loading, and error states
- Density and responsive behaviour
- Accessibility

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Table visual tokens | `DESIGN_SYSTEM.md` §9.6 |
| Query caching and keys | `STATE_MANAGEMENT.md` |
| The filter grammar | `../04_API/FILTERING_AND_SORTING.md` |
| The pagination contract | `../04_API/PAGINATION.md` |
| Findings-specific behaviour | `FINDINGS_PAGE.md` |
| Mobile card layouts | `RESPONSIVE_DESIGN.md` §6 |

---

# 3. Table Inventory

| Table | Endpoint | Default Sort | Selection |
|-------|----------|--------------|:---------:|
| Findings | `GET /findings` | `severity,-detected_at` | ✔ |
| Scan history | `GET /websites/{id}/scans` | `-started_at` | ✖ |
| Websites | `GET /websites` | `-created_at` | ✖ |
| Projects | `GET /projects` | `-created_at` | ✖ |
| Reports | `GET /reports` | `-generated_at` | ✔ |
| Rule catalog | `GET /security-checks` | `rule_id` | ✖ |
| Knowledge Base | `GET /knowledge-base` | `kb_id` | ✖ |
| Sessions | `GET /auth/sessions` | `-last_used_at` | ✖ |
| Scan comparison | `GET /scans/{id}/comparison` | grouped | ✖ |

Default sorts come from `../04_API/PAGINATION.md` §8.1 rather than being chosen independently. The findings default is `severity,-detected_at`, which presents findings in the order the user should act on them.

Selection exists only where a bulk action exists. A checkbox column with nothing to do is visual noise.

---

# 4. The Table Component

## 4.1 Contract

```tsx
export interface DataTableProps<T> {
  // Data
  rows: T[]
  columns: ColumnDef<T>[]
  getRowId: (row: T) => string

  // Cursor pagination
  hasMore: boolean
  isFetchingMore: boolean
  onLoadMore: () => void

  // Sorting
  sort: string
  sortableFields: readonly string[]
  onSortChange: (sort: string) => void

  // State
  isLoading: boolean
  isRefetching: boolean
  error?: ApiError

  // Selection
  selectable?: boolean
  selectedIds?: Set<string>
  onSelectionChange?: (ids: Set<string>) => void

  // Slots
  toolbar?: React.ReactNode
  renderEmpty?: () => React.ReactNode
  renderRowActions?: (row: T) => React.ReactNode
  renderExpanded?: (row: T) => React.ReactNode

  // Behaviour
  onRowClick?: (row: T) => void
  density?: TableDensity
  virtualize?: boolean
  caption: string
}
```

## 4.2 What the Table Does Not Do

| Not Its Responsibility | Owner |
|------------------------|-------|
| Fetching | The feature's container component |
| Client-side sorting | The API — `sort` is a server parameter |
| Client-side filtering | The API — filters are server parameters |
| Client-side pagination | The API — cursors are server-issued |
| Knowing what a finding is | Column definitions and slots |

The table is presentational. It receives rows and reports intent through callbacks. This is what lets one component serve nine tables with entirely different columns, empty states, and actions — the composition rule from `COMPONENT_GUIDELINES.md` §6.2.

## 4.3 Sorting and Filtering Are Never Client-Side

A table showing 50 of 1,847 findings cannot sort correctly client-side: it would sort the loaded page, producing an ordering that looks right and is wrong.

`../04_API/FILTERING_AND_SORTING.md` §3.1 restricts sortable and filterable fields to indexed columns precisely so the server can do this within budget. `sortableFields` is passed to the table so only supported columns render as sortable — a column header that produces `422 unsupported_sort_field` is a defect the interface should prevent rather than surface.

## 4.4 `caption` Is Required

```tsx
<DataTable caption="Security findings for example.com" /* ... */ />
```

Rendered visually hidden. A screen reader user encountering a table needs to know what it contains before navigating it, and `caption` is required rather than optional so it cannot be forgotten. `ACCESSIBILITY.md` §10 covers table semantics.

---

# 5. Pagination

## 5.1 The Interface Consequence of Cursors

`../04_API/PAGINATION.md` §3.4 states the cost plainly: cursor pagination cannot jump to page seven. The interface therefore offers no page numbers.

```
┌──────────────────────────────────────────────────────┐
│  … 50 rows …                                         │
├──────────────────────────────────────────────────────┤
│              Showing 50 findings                     │
│                [ Load more ]                         │
└──────────────────────────────────────────────────────┘
```

```
┌──────────────────────────────────────────────────────┐
│  … 100 rows …                                        │
├──────────────────────────────────────────────────────┤
│              All 87 findings shown                   │
└──────────────────────────────────────────────────────┘
```

## 5.2 Load More Rather Than Infinite Scroll

Explicit "Load more" is used instead of automatic loading on scroll.

| Reason | Detail |
|--------|--------|
| Reachable footer | Infinite scroll makes anything below the table permanently unreachable |
| Control | A user reviewing findings decides when to fetch more |
| Predictable focus | Keyboard focus is not disturbed by content appearing during scroll |
| Bounded requests | Accidental scrolling cannot trigger a series of fetches |
| Honest state | The button says whether more exists |

Automatic loading is used in one place only: the mobile card list, where the footer contains nothing and thumb-scrolling is the primary interaction. `RESPONSIVE_DESIGN.md` §6 specifies it.

## 5.3 Termination on `has_more`

```tsx
const query = useInfiniteQuery({
  queryKey: queryKeys.findings.list(filters),
  queryFn: ({ pageParam }) => listFindings({ ...filters, cursor: pageParam, limit: 50 }),
  initialPageParam: undefined as string | undefined,
  getNextPageParam: (last) =>
    last.pagination.has_more ? last.pagination.next_cursor : undefined,
})
```

`../04_API/PAGINATION.md` §6.3 guarantees `has_more` is exact rather than estimated, and `next_cursor` is `null` if and only if `has_more` is `false`.

Terminating on an empty `data` array instead would be wrong: a full final page is possible, and treating it as "more to come" produces an extra empty request on every complete traversal.

## 5.4 Page Sizes

| Table | `limit` |
|-------|--------:|
| Findings | 50 |
| Findings with Knowledge Base expansion | 25 |
| Scan history | 25 |
| Websites, projects | 25 |
| Reports | 25 |
| Rule catalog, Knowledge Base | 50 |

Resource-specific maxima from `../04_API/PAGINATION.md` §5.1 are respected. Requesting `limit=50` with `expand=knowledge_base` returns `422 limit_exceeded`, because each expansion inlines a full article.

Fifty for findings rather than twenty-five: a scan produces around fourteen findings and a website's history produces many more, so fifty covers most single-scan views in one request.

## 5.5 Counts Are Opt-In

`../04_API/PAGINATION.md` §9 makes `total_count` opt-in because an exact count requires a second aggregate query over the filtered set.

| Table | `include_total` | Reason |
|-------|:---------------:|--------|
| Findings | ✔ | Users need to know the size of what they are triaging |
| Reports | ✔ | Small sets; cheap |
| Scan history | ✖ | `total_scan_count` is already on the website resource |
| Websites, projects | ✖ | Counts come from summary endpoints |
| Rule catalog | ✔ | Fixed, cacheable |

`include_total` is sent on the first page only. The value is stable within a traversal, so requesting it per page pays for the same count repeatedly.

Counts above 10,000 return `total_count_is_capped: true` and render as "10,000+".

## 5.6 Cursors Are Not URL State

`ROUTING.md` §10.3 keeps cursors out of the URL, because `../04_API/PAGINATION.md` §4.4 binds each cursor to the sort and filters that produced it — a shared link containing a mid-traversal cursor would open at an arbitrary position in a result set the recipient has never seen.

Cursors live in the infinite-query cache. A shared URL opens at the first page of the shared filter set.

## 5.7 Cursor Invalidation

If a filter changes mid-traversal and a stale cursor is somehow used, the API returns `422 invalid_cursor`:

```tsx
if (error.code === 'invalid_cursor') {
  query.remove()
  void query.refetch()
  return
}
```

The table silently restarts from the first page. `../04_API/PAGINATION.md` §4.4 documents rejection as the safe behaviour, and a silent restart is the correct interface response — the user changed a filter and expects new results, so beginning at the top is what they wanted anyway.

---

# 6. Filtering

## 6.1 Filter Bar

```
┌────────────────────────────────────────────────────────────────────┐
│  🔍 Search rules…    Severity ▾   Status ▾   Category ▾   ⋯ More   │
│                                                                    │
│  Severity: Critical, High ✕     Status: Open ✕        Clear all     │
└────────────────────────────────────────────────────────────────────┘
```

Active filters appear as removable chips beneath the controls. Without them a user who set a filter, scrolled, and returned cannot tell why the list is short — and concludes the data is missing rather than filtered.

## 6.2 Filters Live in the URL

```
/findings?severity=critical,high&is_open=true&sort=severity,-detected_at
```

Parameter names and values mirror `../04_API/FILTERING_AND_SORTING.md` exactly, so the URL translates directly into a request with no mapping layer. `ROUTING.md` §10.2 explains why that matters: a developer debugging a filtered view can paste the parameters into a `curl` call.

## 6.3 Filter Controls by Type

| Filter Type | Control | Example |
|-------------|---------|---------|
| Enum, single | Select | `report_type` |
| Enum, multiple | Multi-select with checkboxes | `severity`, `status` |
| Ordered enum | Threshold select | `severity[gte]` |
| Boolean | Toggle | `is_open`, `enabled` |
| Date range | Range picker | `detected_at[gte]`, `detected_at[lte]` |
| Numeric range | Two inputs | `security_score[lt]` |
| Text search | Debounced input | `q` |
| Reference | Searchable select | `project_id`, `website_id` |

## 6.4 Severity Threshold Is a Distinct Control

`../04_API/FILTERING_AND_SORTING.md` §5.4.1 supports `severity[gte]` using risk order rather than alphabetical order:

```
Minimum severity:  ( ) Any   ( ) Low   ( ) Medium   (•) High   ( ) Critical
                                                    ↑
                                   returns Critical and High
```

Offered alongside multi-select because "at least this serious" is how triage actually works and is a single control rather than four checkbox clicks. The label says "Minimum severity" so the inclusive-upward behaviour is not a surprise.

## 6.5 The `is_open` Toggle

`../04_API/FILTERING_AND_SORTING.md` §5.4.2 defines `is_open` server-side as the four unresolved statuses.

```
[ ✓ ] Open findings only
```

The interface uses the server's definition rather than assembling four status values, and `is_open` is mutually exclusive with `status` — selecting explicit statuses clears the toggle. Sending both returns `422 inconsistent_fields`, and a client that hardcoded the four statuses would break the day a fifth is added.

## 6.6 Search Is Debounced

```tsx
const [input, setInput] = useState(searchParams.get('q') ?? '')
const debounced = useDebounce(input, 300)

useEffect(() => {
  setFilters({ q: debounced || null })
}, [debounced])
```

300ms. Minimum two characters, per `../04_API/FILTERING_AND_SORTING.md` §8.3; shorter returns `422 too_short`, so the interface waits rather than sending it.

## 6.7 Filter Changes Dim Rather Than Clear

```tsx
const query = useInfiniteQuery({
  // ...
  placeholderData: keepPreviousData,
})

<TableBody className={cn(query.isPlaceholderData && 'opacity-50 transition-opacity')}>
```

Clearing the table on a filter change produces a flash of empty state, which reads as "no results" for a moment before results appear. `ARCHITECTURE.md` §11.3 specifies the behaviour; it is a small detail that makes filtering feel reliable rather than jumpy.

---

# 7. Sorting

## 7.1 Column Headers

```
┌───────────┬────────────────────────┬──────────┬─────────────┐
│ Severity ↑│ Finding                │ Status   │ Detected ↓  │
└───────────┴────────────────────────┴──────────┴─────────────┘
```

```tsx
<TableHead>
  {isSortable ? (
    <button
      type="button"
      onClick={() => onSortChange(nextSort(sort, field))}
      className="inline-flex items-center gap-1 hover:text-foreground"
      aria-sort={ariaSort(sort, field)}
    >
      {label}
      <SortIcon state={sortState(sort, field)} aria-hidden="true" />
    </button>
  ) : (
    label
  )}
</TableHead>
```

Cycle: unsorted → descending → ascending → unsorted. Descending first, because the common intent on a newly sorted column is "show me the most" — the highest score, the most recent scan, the most severe finding.

## 7.2 Only Documented Fields Are Sortable

`sortableFields` comes from `../04_API/FILTERING_AND_SORTING.md` §7.3. Non-sortable columns render as plain text with no affordance.

| Table | Sortable |
|-------|----------|
| Findings | `severity`, `detected_at`, `confidence`, `cvss_score`, `rule_id`, `status` |
| Scans | `started_at`, `completed_at`, `security_score`, `scan_number`, `duration_seconds` |
| Websites | `created_at`, `website_name`, `normalized_domain`, `latest_security_score`, `latest_scan_date` |
| Projects | `created_at`, `updated_at`, `project_name`, `slug` |
| Reports | `generated_at`, `report_type`, `file_size` |
| Rule catalog | `rule_id`, `severity`, `category`, `rule_name` |

`evidence` is deliberately absent, per `../04_API/FILTERING_AND_SORTING.md` §6.1 — it is JSONB with nine rule-specific shapes that no index can serve.

## 7.3 Enum Sorts Use Risk Order

`sort=severity` returns critical, high, medium, low, info — not alphabetical order. `../04_API/FILTERING_AND_SORTING.md` §7.4 makes this native to the database through ENUM declaration order.

The interface displays the direction accordingly: ascending on severity means "most severe first", which is the opposite of what alphabetical ascending would suggest. The sort indicator shows a downward arrow for risk-descending regardless of the underlying direction keyword, because the user is thinking in risk rather than in enum ordinals.

## 7.4 Sorting Resets the Traversal

Changing the sort discards loaded pages and starts over, because the cursor is bound to the sort that produced it. Scroll position resets to the top of the table, which is correct: the first row under a new sort is the row the user wanted to see.

---

# 8. Selection and Bulk Actions

## 8.1 Available Bulk Actions

| Table | Actions |
|-------|---------|
| Findings | Acknowledge, mark in progress, mark false positive, verify selected |
| Reports | Delete selected |

No other table has one. `../04_API/scans.md` §4 offers no bulk operation on scans, and websites and projects are managed individually.

## 8.2 Selection Bar

```
┌────────────────────────────────────────────────────────────────────┐
│  3 findings selected      Acknowledge   In progress   Verify   ⋯   │
│                                                        Clear ✕     │
└────────────────────────────────────────────────────────────────────┘
```

Appears above the table when the selection is non-empty, replacing the filter bar to avoid two competing toolbars.

## 8.3 Select All Means the Loaded Page

The header checkbox selects the loaded rows, not the whole filtered result set.

```
[ ✓ ] 50 on this page selected.  Select all 1,847 findings?
```

`../04_API/findings.md` §4 offers no bulk endpoint that accepts a filter, so "select all 1,847" would mean issuing 1,847 requests. The interface therefore does not offer it, and states clearly that selection covers the loaded page.

Implying otherwise would be the more dangerous choice: a user who believes they acknowledged 1,847 findings but actually acknowledged 50 has a false picture of their remediation state.

## 8.4 Selection Resets on Filter Change

```tsx
useEffect(() => { setSelectedIds(new Set()) }, [filterKey])
```

A selection made under one filter is meaningless under another, and a bulk action applied to rows the user can no longer see is a data-integrity incident. `STATE_MANAGEMENT.md` §11.2 records the rule.

## 8.5 Bulk Actions Are Sequential With Per-Row Results

There is no bulk endpoint. `../04_API/findings.md` §8.3 transitions one finding at a time, so a bulk action issues one request per row with bounded concurrency:

```tsx
const results = await runWithConcurrency(selectedIds, 4, (id) =>
  updateFindingStatus(id, { status: 'acknowledged' }),
)

const failed = results.filter((r) => r.status === 'rejected')

if (failed.length === 0) {
  toast.success(`${results.length} findings acknowledged.`)
} else {
  toast.warning(
    `${results.length - failed.length} of ${results.length} updated.`,
    { description: `${failed.length} could not be changed.`, action: { label: 'Details', onClick: showDetails } },
  )
}
```

Partial success is reported honestly. Some transitions will legitimately fail — `../04_API/findings.md` §8.7 returns `409 invalid_finding_transition` for a finding already resolved — and reporting "3 findings acknowledged" when one failed would leave the user with a wrong belief about their remediation state.

Concurrency is capped at four to stay within the write rate limit in `../04_API/RATE_LIMITING.md` §5.1.

## 8.6 Bulk Verification Creates One Scan

Selecting several findings and verifying creates a single Verification Scan rather than one per finding:

```ts
await createScan({
  website_id: websiteId,
  scan_type: 'verification_scan',
  source_scan_id: sourceScanId,
  finding_ids: Array.from(selectedIds),
})
```

`../04_API/scans.md` §5.3 accepts a `finding_ids` array and runs only the rules those findings reference. One scan consumes one quota unit and issues one round of requests to the customer's website, where five scans would consume five and multiply the load on a third party.

Bulk verification requires all selected findings to belong to the same website, since a scan targets one website. The interface disables the action and explains when a mixed selection is made.

---

# 9. Empty States

## 9.1 Three Distinct Empty States

| State | Meaning | Content |
|-------|---------|---------|
| No data at all | Nothing has been created | Explain the concept, offer the first action |
| No results | Filters exclude everything | Offer to clear filters |
| Not yet scanned | The resource exists, no scan has run | Offer to scan |

Collapsing these is a common and consequential mistake. "No findings" after a filter is applied reads as "your website is clean", which is a false all-clear.

## 9.2 No Data

```
┌──────────────────────────────────────────────────────┐
│                      🌐                              │
│                                                      │
│                No websites yet                       │
│                                                      │
│    Add a website to start auditing its security.     │
│                                                      │
│                [ Add website ]                       │
└──────────────────────────────────────────────────────┘
```

## 9.3 No Results

```
┌──────────────────────────────────────────────────────┐
│                      🔍                              │
│                                                      │
│              No findings match                       │
│                                                      │
│   No findings match: Severity Critical, Status Open  │
│                                                      │
│              [ Clear filters ]                       │
└──────────────────────────────────────────────────────┘
```

The active filters are named. A user seeing "No findings match" with no explanation may believe there are no findings at all.

## 9.4 No Findings on a Completed Scan

```
┌──────────────────────────────────────────────────────┐
│                      ✓                               │
│                                                      │
│           No issues found in this scan               │
│                                                      │
│   47 checks ran and all passed. Nothing requires     │
│   attention.                                         │
└──────────────────────────────────────────────────────┘
```

This is a genuine all-clear and the only empty state that is good news. It states the number of checks that ran, taken from `rules_executed` and `rules_passed` on the Scan Session (`../04_API/scans.md` §3.1).

The count matters. "No issues found" alone is ambiguous between "we checked thoroughly" and "we did not check". Naming 47 executed checks makes the clean result credible, which is what `../00_OVERVIEW/00_PROJECT_VISION.md` §8 means by transparency.

## 9.5 Never Scanned

```
┌──────────────────────────────────────────────────────┐
│                      🔎                              │
│                                                      │
│              No scans yet                            │
│                                                      │
│   Run a scan to see this website's security posture. │
│                                                      │
│                [ Start scan ]                        │
└──────────────────────────────────────────────────────┘
```

Distinct from §9.4. A website with no scans has no security information, and `../04_API/websites.md` §11.4 returns `null` scores for exactly this state. Showing a score of zero or an all-clear here would both be false.

---

# 10. Loading and Error States

## 10.1 Initial Load

Skeleton rows matching the final layout, per `ARCHITECTURE.md` §11.2:

```tsx
<TableBody aria-busy="true">
  {Array.from({ length: 10 }).map((_, i) => (
    <TableRow key={i}>
      <TableCell><Skeleton className="h-5 w-16" /></TableCell>
      <TableCell><Skeleton className="h-5 w-64" /></TableCell>
      <TableCell><Skeleton className="h-5 w-24" /></TableCell>
      <TableCell><Skeleton className="h-5 w-20" /></TableCell>
    </TableRow>
  ))}
</TableBody>
```

## 10.2 Loading More

Skeleton rows appended below existing rows, so loaded content does not move.

## 10.3 Error With No Data

```
┌──────────────────────────────────────────────────────┐
│                      ⚠                               │
│              Could not load findings                 │
│                                                      │
│    Something went wrong on our side.                 │
│                                                      │
│                 [ Try again ]                        │
│                                                      │
│    Reference: 9f2c1b7e-4d3a-4f8e-b1c2-5a6d7e8f9a0b   │
└──────────────────────────────────────────────────────┘
```

The `request_id` is shown, per `../04_API/ERROR_HANDLING.md` §10.3.

## 10.4 Error With Existing Data

The rows stay. A quiet banner appears above the table:

```
┌────────────────────────────────────────────────────────────────────┐
│  ⚠  Could not refresh. Showing data from 2 minutes ago.  [ Retry ] │
└────────────────────────────────────────────────────────────────────┘
```

`STATE_MANAGEMENT.md` §12.4 explains the reasoning: discarding usable data because a refresh failed leaves the user unable to work, while a timestamped notice lets them decide whether staleness matters.

---

# 11. Row Interaction

## 11.1 Row Click Navigates

| Table | Row Click |
|-------|-----------|
| Findings | Opens the detail panel |
| Scans | Navigates to the scan |
| Websites | Navigates to the website |
| Projects | Navigates to the project |
| Reports | Opens the report viewer |
| Rule catalog | Opens the Knowledge Base article |

## 11.2 Rows Are Links Where They Navigate

```tsx
<TableCell>
  <Link href={`/scans/${scan.scan_id}`} className="block hover:underline">
    Scan #{scan.scan_number}
  </Link>
</TableCell>
```

An anchor on the primary cell rather than an `onClick` on the row. Middle-click, right-click to copy, and keyboard activation all work without custom handling, and a `<tr>` with a click handler is not keyboard accessible.

Where the whole row must be clickable, an invisible overlay anchor covers it while row actions remain independently reachable.

## 11.3 Row Actions

```
│ ⬢ Critical │ Environment File Exposure │ Detected │ 2m ago │  ⋯  │
```

An overflow menu at the row end. Destructive actions are separated and use the destructive tone, per `DESIGN_SYSTEM.md` §9.1.

## 11.4 Row Expansion

Findings expand in place to show evidence:

```
│ ⬢ Critical │ Environment File Exposure │ Detected │ 2m ago │ ▾ │
├────────────────────────────────────────────────────────────────┤
│  Evidence                                                      │
│  GET https://example.com/.env → 200, 412 bytes                 │
│  Matched: DB_PASSWORD=                                         │
│                                                                │
│  [ View full evidence ]   [ View guidance ]                    │
└────────────────────────────────────────────────────────────────┘
```

Evidence is fetched on expansion, not with the list. `../04_API/findings.md` §6 makes it a separate endpoint precisely so fifty rows do not each carry a full evidence object.

`FINDINGS_PAGE.md` §7 specifies the panel.

---

# 12. Virtualization

## 12.1 When It Applies

| Condition | Virtualize |
|-----------|:----------:|
| Under 100 rows | ✖ |
| 100–500 rows | ✖ |
| Over 500 rows loaded | ✔ |
| Scan artifact rule log | ✔ |
| Mobile card list | ✖ |

## 12.2 Why It Is Usually Unnecessary

Page sizes cap at 50–100 rows, and users rarely traverse beyond a few pages. Virtualization is not free: it complicates keyboard navigation, breaks browser find-in-page, interferes with screen reader row counting, and makes row expansion harder.

Applying it to a 50-row table trades real accessibility for imaginary performance.

## 12.3 Where It Is Justified

The Scan Artifact rule log (`../04_API/scans.md` §10.3) contains one entry per executed rule — 47 in Phase 1, and growing as the catalog expands under `../02_SCANNER/SCANNER_CATALOG.md` §15. A user who has loaded ten pages of findings crosses 500 rows.

```tsx
const virtualizer = useVirtualizer({
  count: rows.length,
  getScrollElement: () => scrollRef.current,
  estimateSize: () => DENSITY[density].rowHeight,
  overscan: 8,
})
```

Find-in-page limitations are disclosed with an in-table search when virtualization is active, so the capability the browser lost is replaced rather than removed.

---

# 13. Density and Responsive Behaviour

## 13.1 Density From Preferences

```tsx
const { tableDensity } = usePreferences()
```

| Preference | Row padding | Height | Font |
|------------|-------------|-------:|------|
| `compact` | `py-2 px-3` | 36px | `text-xs` |
| `comfortable` | `py-3 px-4` | 48px | `text-sm` |
| `spacious` | `py-4 px-5` | 60px | `text-sm` |

From `../03_DATABASE/profiles.md` §4 via Context, so one preference change re-renders every table consistently.

## 13.2 Column Priority

Each column declares a priority, and low-priority columns are dropped as the viewport narrows:

| Priority | Findings Columns | Shown From |
|---------:|------------------|-----------|
| 1 | Severity, Finding | Always |
| 2 | Status | `sm` |
| 3 | Detected | `md` |
| 4 | Category, Confidence | `lg` |
| 5 | Rule ID | `xl` |

## 13.3 Tables Become Cards on Mobile

Below `md`, tables render as a card list rather than a horizontally scrolling table. A table scrolled sideways on a phone hides the column that identifies the row, which makes the remaining columns meaningless.

```
┌────────────────────────────────────┐
│ ⬢ Critical                          │
│ Environment File Exposure           │
│ FIL-006 · Detected · 2 minutes ago  │
│                                  ⋯  │
└────────────────────────────────────┘
```

`RESPONSIVE_DESIGN.md` §6 specifies the transformation.

---

# 14. Accessibility

| Requirement | Implementation |
|-------------|----------------|
| Semantic markup | Real `<table>`, `<thead>`, `<tbody>`, `<th>` |
| Header scope | `<th scope="col">` |
| Accessible name | Required visually-hidden `<caption>` |
| Sort state | `aria-sort` on the sorted header |
| Sortable headers | Real `<button>` inside `<th>` |
| Loading | `aria-busy` on the body |
| Row count changes | `aria-live="polite"` announcement |
| Selection | Checkbox with a row-identifying label |
| Select all | Label naming the scope: "Select 50 findings on this page" |
| Expansion | `aria-expanded` on the trigger |
| Keyboard | All controls reachable in document order |
| Focus | Visible ring; preserved across "Load more" |
| Colour | Severity always accompanied by text |

## 14.1 Focus Survives Loading More

```tsx
const buttonRef = useRef<HTMLButtonElement>(null)

async function handleLoadMore() {
  await onLoadMore()
  buttonRef.current?.focus()
  announce(`${newCount} findings loaded. ${total} shown.`)
}
```

A keyboard user who activates "Load more" and loses focus to the document start must re-traverse the entire table. Restoring focus and announcing the result is what makes the pattern usable without a mouse.

---

# 15. Table Rules

| Rule | Rationale |
|------|-----------|
| No page numbers | Cursor pagination cannot address a page |
| Explicit "Load more" on desktop | Keeps the footer reachable and requests bounded |
| Terminate on `has_more` | A full final page is possible |
| Sorting and filtering are server-side | Client sorting of one page is wrong |
| Only documented fields sortable | Prevents `422 unsupported_sort_field` |
| Enum sorts use risk order | Alphabetical severity is meaningless |
| Cursors never in the URL | Query-bound; a broken bookmark |
| `invalid_cursor` restarts silently | The user changed a filter and wants new results |
| Filter changes dim, not clear | Prevents a false empty flash |
| Active filters shown as chips | A short list must not look like missing data |
| Three distinct empty states | "No results" must not read as an all-clear |
| Clean scan states the checks that ran | Makes an all-clear credible |
| Never-scanned shows neither zero nor all-clear | `null` is not a score |
| Selection covers the loaded page and says so | No bulk-by-filter endpoint exists |
| Selection resets on filter change | Acting on invisible rows is a hazard |
| Partial bulk success reported honestly | A wrong remediation picture is worse than a warning |
| Bulk verify creates one scan | Five scans consume five quota units and hit the target five times |
| Rows navigate via anchors | Middle-click, keyboard, and copy-link all work |
| Evidence fetched on expansion | Fifty evidence objects would not fit a page |
| Virtualize only above 500 rows | It costs real accessibility |
| Tables become cards below `md` | Sideways scrolling hides the identifying column |
| Focus restored after "Load more" | Otherwise the table must be re-traversed |

---

# 16. Summary

InspectWP tables are driven entirely by the server. Sorting, filtering, and pagination are API parameters, because a table holding 50 of 1,847 findings cannot order or filter correctly on its own — it would produce an answer that looks right and is wrong.

The absence of page numbers is a direct consequence of `../04_API/PAGINATION.md` §3: findings and scans are append-only, and offset pagination provably duplicates and skips rows as new scans arrive. Silently omitting a finding from a list is not acceptable in a security product, so the interface offers "Load more" and honest counts instead of a page selector, and filtering — which answers the question page numbers were being used to approximate — is given first-class controls.

Three distinctions in this document exist to prevent the interface from making a false statement about security posture. Empty states are separated into no data, no results, and never scanned, because "No findings" after a filter reads as an all-clear. A clean scan names the number of checks that ran, because an unqualified all-clear is ambiguous between thorough and absent. And bulk actions report partial success honestly, because a user who believes they acknowledged fifty findings when one failed carries a wrong picture of their remediation state.

Select-all covers the loaded page and says so, since no bulk-by-filter endpoint exists. Bulk verification creates one Verification Scan with a `finding_ids` array rather than one scan per finding — five scans would consume five quota units and direct five rounds of requests at a customer's website, which the per-domain limits in `../04_API/RATE_LIMITING.md` §8.3 exist to prevent.

---

# 17. Related Documents

- `README.md`
- `DESIGN_SYSTEM.md`
- `COMPONENT_GUIDELINES.md`
- `STATE_MANAGEMENT.md`
- `ROUTING.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `PERFORMANCE.md`
- `FINDINGS_PAGE.md`
- `WEBSITE_PAGE.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/findings.md`
- `../04_API/scans.md`
- `../04_API/RATE_LIMITING.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/profiles.md`

---

# 18. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Data Tables specification |
