'use client'

import { useSearchParams } from 'next/navigation'
import { useMemo, useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { Search, ShieldCheck, X } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { SkeletonList } from '@/components/ui/skeleton'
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

export default function FindingsPage() {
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
              {CATEGORY_ORDER.map((value) => (
                <FilterChip
                  key={value}
                  active={category === value}
                  onClick={() => setCategory(category === value ? null : value)}
                  label={categoryLabel(value)}
                />
              ))}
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
    <div className="flex flex-col gap-6">
      {ordered.map(([key, group]) => (
        <section key={key} aria-labelledby={`group-${key}`}>
          <div className="mb-2 flex items-center gap-2">
            <h2 id={`group-${key}`} className="text-xs font-medium uppercase tracking-wide">
              {grouping === 'severity' ? (
                <SeverityBadge severity={key} size="sm" />
              ) : (
                <span className="text-muted-foreground">{categoryLabel(key)}</span>
              )}
            </h2>
            <Badge variant="outline" size="sm">
              {group.length}
            </Badge>
          </div>
          <FindingList label={`${key} findings`}>
            {group.map((finding) => (
              <FindingCard key={finding.finding_id} finding={finding} showWebsite />
            ))}
          </FindingList>
        </section>
      ))}
    </div>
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
