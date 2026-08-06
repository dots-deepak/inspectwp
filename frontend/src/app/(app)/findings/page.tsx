'use client'

import { useSearchParams } from 'next/navigation'
import { Suspense, useMemo, useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { ChevronDown, Search, ShieldCheck, X } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { SkeletonCard, SkeletonList, SkeletonRegion } from '@/components/ui/skeleton'
import { FindingCard, FindingList } from '@/components/security/finding-card'
import { SeverityBadge } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { CATEGORY_ORDER, SEVERITIES, categoryLabel, severityVariant } from '@/lib/severity'
import { findings, type FindingFilters } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { cn } from '@/lib/utils'
import type { Finding } from '@/types/api'

/**
 * Findings — docs/05_FRONTEND/FINDINGS_PAGE.md, TABLES.md §5.
 *
 * A CARD LIST, NOT A TABLE. FINDINGS_PAGE.md: "The list is a card list, and a finding opens as a
 * route rather than a panel."
 *
 * CURSOR PAGINATION, WITH "LOAD MORE" AND NO PAGE NUMBERS. TABLES.md §5 and PAGINATION.md §2:
 * offset pagination is not supported, because findings are append-only and immutable — "rows
 * arrive while a client is paging", and `OFFSET 40` then skips or duplicates rows depending on
 * how many appeared above the window. `useInfiniteQuery` with the server's `next_cursor` is the
 * only correct traversal.
 *
 * PAGINATION TERMINATES ON `has_more`, NEVER ON AN EMPTY PAGE. README.md §8: `has_more` is exact,
 * so a client that stopped when a page came back empty would make one wasted request every time
 * and would stop early if the API ever returned a short page.
 *
 * FILTERS ARE SERVER-SIDE, INCLUDING `is_open`. FILTERING_AND_SORTING.md §5.4.2 defines
 * `is_open` on the server "precisely so clients do not each invent it", and §5.4.1 makes
 * `severity[gte]` an ORDERED comparison — "at least this serious" is how triage actually works,
 * and filtering client-side would have to reimplement the risk ordering.
 *
 * GROUPING IS A DISPLAY CHOICE OVER A SERVER-ORDERED LIST. The API returns
 * `severity,-detected_at`; grouping by severity or category re-partitions what arrived without
 * refetching, which keeps the cursor valid. A client-side SORT would break it, because the
 * cursor is bound to the sort that produced it (TABLES.md §386).
 */

type Grouping = 'none' | 'severity' | 'category'

function FindingsPageContent() {
  const params = useSearchParams()

  // The URL is the source of truth for filters, so a filtered view is shareable and survives a
  // reload — ROUTING.md treats query state as navigational rather than component state.
  const [severityGte, setSeverityGte] = useState<string | null>(
    params.get('severity[gte]'),
  )
  const [category, setCategory] = useState<string | null>(params.get('category'))
  const [openOnly, setOpenOnly] = useState(params.get('is_open') !== 'false')
  const [search, setSearch] = useState(params.get('q') ?? '')
  const [grouping, setGrouping] = useState<Grouping>('severity')

  const filters: FindingFilters = useMemo(
    () => ({
      limit: 25,
      ...(openOnly ? { is_open: true } : {}),
      ...(severityGte ? { 'severity[gte]': severityGte } : {}),
      ...(category ? { category } : {}),
      // §8.3 sets a two-character floor; a one-character `q` is rejected by the API, so it is
      // not sent.
      ...(search.trim().length >= 2 ? { q: search.trim() } : {}),
    }),
    [openOnly, severityGte, category, search],
  )

  const query = useInfiniteQuery({
    queryKey: queryKeys.findings.list(filters),
    queryFn: ({ pageParam }) =>
      findings.list({ ...filters, ...(pageParam ? { cursor: pageParam } : {}) }),
    initialPageParam: undefined as string | undefined,
    // Terminate on `has_more`, which is exact. Not on an empty page.
    getNextPageParam: (last) => (last.pagination.has_more ? last.pagination.next_cursor : null),
  })

  const rows = query.data?.pages.flatMap((page) => page.data) ?? []

  /**
   * How many findings each category holds, from what has been LOADED.
   *
   * NOT A TOTAL, AND THE DISTINCTION MATTERS. The list is cursor-paginated, so a
   * count here describes the pages fetched so far rather than the whole result
   * set. Presenting it as a total would be the same error as reporting an unprobed
   * path as absent — a number that looks authoritative and is not.
   *
   * It is still worth showing: it tells a user which categories are worth opening,
   * which is what a filter bar is for.
   */
  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const finding of rows) {
      counts.set(finding.category, (counts.get(finding.category) ?? 0) + 1)
    }
    return counts
  }, [rows])
  const filtered = severityGte || category || !openOnly || search.trim().length >= 2

  return (
    <>
      <PageHeader
        title="Findings"
        description="Every issue InspectWP has observed, newest and most severe first."
      />

      <div className="flex flex-col gap-4">
        <Card>
          <CardContent className="flex flex-col gap-4 pt-6">
            {/* Search. `q` is a PREFIX over the rule id — §8.2 for this resource — so the
                placeholder says so rather than implying full-text search over evidence. */}
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search by rule — HDR, DNS-002, KB-FIL-006"
                className="pl-9"
                aria-label="Search findings by rule identifier"
              />
            </div>

            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <FilterGroup label="Severity">
                <FilterChip
                  active={severityGte === null}
                  onClick={() => setSeverityGte(null)}
                  label="All"
                />
                {SEVERITIES.slice(0, 4).map((severity) => (
                  <button
                    key={severity}
                    type="button"
                    onClick={() =>
                      setSeverityGte(severityGte === severity ? null : severity)
                    }
                    aria-pressed={severityGte === severity}
                    className={cn(
                      'rounded-sm transition-opacity duration-fast focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                      severityGte && severityGte !== severity ? 'opacity-40' : '',
                    )}
                  >
                    <SeverityBadge severity={severity} size="sm" />
                    <span className="sr-only">
                      {severityGte === severity
                        ? `Remove the ${severity} and above filter`
                        : `Show ${severity} and above`}
                    </span>
                  </button>
                ))}
              </FilterGroup>

              <FilterGroup label="Status">
                <FilterChip
                  active={openOnly}
                  onClick={() => setOpenOnly(true)}
                  label="Open only"
                />
                <FilterChip
                  active={!openOnly}
                  onClick={() => setOpenOnly(false)}
                  label="All statuses"
                />
              </FilterGroup>

              <FilterGroup label="Group by">
                {(['severity', 'category', 'none'] as const).map((option) => (
                  <FilterChip
                    key={option}
                    active={grouping === option}
                    onClick={() => setGrouping(option)}
                    label={option === 'none' ? 'Nothing' : categoryOrSeverityLabel(option)}
                  />
                ))}
              </FilterGroup>
            </div>

            <FilterGroup label="Category">
              <FilterChip
                active={category === null}
                onClick={() => setCategory(null)}
                label="All"
              />
              {CATEGORY_ORDER.map((value) => {
                const count = categoryCounts.get(value) ?? 0
                // A CATEGORY WITH NOTHING IN IT IS HIDDEN, NOT SHOWN AS ZERO —
                // unless it is the one currently selected, which must stay
                // visible so the user can see what they filtered to and undo it.
                //
                // Nine permanently-empty chips would teach a reader that the bar
                // is decoration. Hiding them makes the bar describe THIS scan.
                if (count === 0 && category !== value) return null
                return (
                  <FilterChip
                    key={value}
                    active={category === value}
                    onClick={() => setCategory(category === value ? null : value)}
                    label={`${categoryLabel(value)} ${count}`}
                  />
                )
              })}
            </FilterGroup>

            {filtered ? (
              <div className="flex items-center gap-2 border-t pt-3">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSeverityGte(null)
                    setCategory(null)
                    setOpenOnly(true)
                    setSearch('')
                  }}
                >
                  <X aria-hidden="true" />
                  Clear filters
                </Button>
                <span className="text-2xs text-muted-foreground" aria-live="polite">
                  {rows.length} shown
                  {query.data?.pages[0]?.pagination.has_more ? ' so far' : ''}
                </span>
              </div>
            ) : null}
          </CardContent>
        </Card>

        {query.isLoading ? (
          <SkeletonList rows={6} label="Loading findings" />
        ) : rows.length === 0 ? (
          <Card>
            <CardContent className="pt-6">
              {/* THREE DIFFERENT EMPTY STATES, because they mean different things. A filter
                  that matched nothing offers to clear itself; a genuinely clean site is told
                  so and offered nothing, because there is no action to take. */}
              {filtered ? (
                <EmptyState
                  icon={Search}
                  title="No findings match these filters"
                  description="Try widening the severity range or clearing the category filter."
                  action={
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setSeverityGte(null)
                        setCategory(null)
                        setOpenOnly(true)
                        setSearch('')
                      }}
                    >
                      Clear filters
                    </Button>
                  }
                />
              ) : (
                <EmptyState
                  icon={ShieldCheck}
                  title="No findings"
                  description="Every check that ran against your websites passed."
                />
              )}
            </CardContent>
          </Card>
        ) : (
          <>
            {grouping === 'none' ? (
              <FindingList label="Findings">
                {rows.map((finding) => (
                  <FindingCard key={finding.finding_id} finding={finding} showWebsite />
                ))}
              </FindingList>
            ) : (
              <GroupedFindings rows={rows} grouping={grouping} />
            )}

            {/* "Load more" — never a page number. PAGINATION.md §3.4: a cursor cannot jump to
                an arbitrary page, which is why filtering exists to reach specific data. */}
            {query.hasNextPage ? (
              <div className="flex justify-center pt-2">
                <Button
                  variant="outline"
                  loading={query.isFetchingNextPage}
                  onClick={() => void query.fetchNextPage()}
                >
                  Load more findings
                </Button>
              </div>
            ) : rows.length > 10 ? (
              <p className="pt-2 text-center text-2xs text-muted-foreground">
                End of results.
              </p>
            ) : null}
          </>
        )}
      </div>
    </>
  )
}

/**
 * Grouped display.
 *
 * PARTITIONS WHAT ARRIVED; DOES NOT SORT OR FETCH. The server ordered the list, and a group is
 * a heading over a subset of it — so the cursor stays valid and the order within each group is
 * still the server's `severity,-detected_at`.
 */
function GroupedFindings({ rows, grouping }: { rows: Finding[]; grouping: Grouping }) {
  const groups = new Map<string, Finding[]>()
  for (const finding of rows) {
    const key = grouping === 'severity' ? finding.severity : finding.category
    const bucket = groups.get(key) ?? []
    bucket.push(finding)
    groups.set(key, bucket)
  }
  const ordered = [...groups.entries()].sort(([a], [b]) =>
    grouping === 'severity'
      ? severityVariant(a).rank - severityVariant(b).rank
      : (CATEGORY_ORDER as readonly string[]).indexOf(a) -
        (CATEGORY_ORDER as readonly string[]).indexOf(b),
  )

  return (
    <div className="flex flex-col gap-3">
      {ordered.map(([key, group]) => (
        <FindingGroup key={key} groupKey={key} grouping={grouping} findings={group} />
      ))}
    </div>
  )
}

/**
 * One collapsible group of findings.
 *
 * WHY IT COLLAPSES. A scan of a real site produces sixty findings across eight
 * categories, and an always-open list means scrolling past forty Info entries to
 * reach the two that matter. Collapsing turns the page into a summary a reader
 * can scan in one screen, then open the part they intend to work on.
 *
 * WHAT STAYS VISIBLE WHEN CLOSED IS THE POINT. A collapsed header still carries
 * the category, the count, and the worst severity inside it — so closing a group
 * hides the detail without hiding the fact that something serious is in there.
 * A collapsed section that showed only a name would make an unopened group
 * indistinguishable from an empty one.
 *
 * DEFAULT OPEN, WITH ONE EXCEPTION. A user arriving at a filtered list wants to
 * see it, so groups start expanded — except Info, which is inventory rather than
 * work. Starting Info closed is what keeps twelve plugin entries from burying two
 * High findings, and it is one click to open.
 *
 * `<details>` RATHER THAN STATE AND A DIV. The element is a disclosure widget
 * natively: keyboard operation, `aria-expanded`, and find-in-page all work without
 * anything being wired, and a browser that never runs the JavaScript still opens
 * it. A hand-rolled version reimplements those and usually forgets the third.
 */
function FindingGroup({
  groupKey,
  grouping,
  findings,
}: {
  groupKey: string
  grouping: Grouping
  findings: Finding[]
}) {
  const isSeverityGroup = grouping === 'severity'
  // The worst severity present, so a closed group still says how bad it is.
  const worst = findings.reduce(
    (acc, finding) =>
      severityVariant(finding.severity).rank < severityVariant(acc).rank
        ? finding.severity
        : acc,
    findings[0]?.severity ?? 'info',
  )
  const openByDefault = isSeverityGroup ? groupKey !== 'info' : worst !== 'info'

  return (
    <details
      open={openByDefault}
      className="group rounded-lg border bg-card"
      // `categoryOrSeverityLabel` names the GROUP-BY chips, not a group key —
      // using it here labelled every section "Category findings".
      aria-label={`${isSeverityGroup ? groupKey : categoryLabel(groupKey)} findings`}
    >
      <summary
        className={cn(
          'flex cursor-pointer list-none items-center gap-3 px-4 py-3',
          'transition-colors duration-fast hover:bg-accent/40',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          'rounded-lg',
        )}
      >
        <ChevronDown
          className="size-4 shrink-0 text-muted-foreground transition-transform duration-fast group-open:rotate-180"
          aria-hidden="true"
        />

        {isSeverityGroup ? (
          <SeverityBadge severity={groupKey} size="sm" />
        ) : (
          <span className="text-sm font-medium">{categoryLabel(groupKey)}</span>
        )}

        <Badge variant="outline" size="sm">
          {findings.length}
        </Badge>

        {/* On a CATEGORY group the worst severity inside is the thing a closed
          * header must still communicate. On a severity group it would repeat the
          * badge already shown. */}
        {!isSeverityGroup && worst !== 'info' ? (
          <span className="ml-auto flex items-center gap-1.5">
            <span className="text-2xs text-muted-foreground">worst</span>
            <SeverityBadge severity={worst} size="sm" />
          </span>
        ) : null}
      </summary>

      <div className="border-t p-3">
        <FindingList label={`${groupKey} findings`}>
          {findings.map((finding) => (
            <FindingCard key={finding.finding_id} finding={finding} showWebsite />
          ))}
        </FindingList>
      </div>
    </details>
  )
}

function FilterGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="mr-1 text-2xs font-medium uppercase tracking-wide text-muted-foreground">
        {label}
      </span>
      {children}
    </div>
  )
}

/**
 * A filter chip.
 *
 * `aria-pressed` RATHER THAN A VISUAL-ONLY ACTIVE STATE. A toggle whose state is conveyed only
 * by a background colour is invisible to a screen reader — ACCESSIBILITY.md requires the state
 * be in the accessibility tree, and `aria-pressed` is how a button expresses it.
 */
function FilterChip({
  active,
  onClick,
  label,
}: {
  active: boolean
  onClick: () => void
  label: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'rounded-sm border px-2 py-0.5 text-xs transition-colors duration-fast',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        active
          ? 'border-transparent bg-primary text-primary-foreground'
          : 'border-border-strong text-muted-foreground hover:bg-accent',
      )}
    >
      {label}
    </button>
  )
}

function categoryOrSeverityLabel(option: 'severity' | 'category'): string {
  return option === 'severity' ? 'Severity' : 'Category'
}

/**
 * `useSearchParams()` FORCES A SUSPENSE BOUNDARY, and its absence is a build failure rather
 * than a runtime one.
 *
 * Next.js cannot know the query string while prerendering, so a client component that reads it
 * has to be able to suspend. Without this wrapper `next build` fails with "useSearchParams()
 * should be wrapped in a suspense boundary" — which is easy to mistake for a routing problem
 * because the page works perfectly in `next dev`.
 *
 * The fallback is a skeleton rather than a spinner: the layout is known, so reserving it stops
 * the page reflowing when the real content arrives.
 */
export default function FindingsPage() {
  return (
    <Suspense fallback={<SkeletonRegion label="Loading findings" className="flex flex-col gap-4"><SkeletonCard /></SkeletonRegion>}>
      <FindingsPageContent />
    </Suspense>
  )
}
