'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { ChevronRight, ScanSearch } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonList } from '@/components/ui/skeleton'
import { SeverityCount } from '@/components/security/severity-badge'
import { StatusBadge } from '@/components/security/status-badge'
import { PageHeader } from '@/layouts/app-shell'
import { scans } from '@/services/api/resources'
import { POLL_INTERVAL_MS, queryKeys } from '@/services/api/queryKeys'
import { formatRelative, formatScore } from '@/utils/format'
import { cn } from '@/lib/utils'

/**
 * Scan history — docs/04_API/scans.md §4.
 *
 * THE LIST POLLS ONLY WHILE SOMETHING IS RUNNING. A scan is a discrete event, so there is
 * nothing to poll for once every row is terminal — `STATE_MANAGEMENT.md` §5: "Security data
 * changes when a scan completes, which is a discrete event the interface already knows about."
 * Polling a settled list forever is a request every two seconds for identical bytes, on every
 * open tab.
 *
 * FILTERS ARE STATUS ONLY, AND SERVER-SIDE. `scans.md` §4 filters on `scan_status`; adding a
 * client-side severity filter here would filter one page and present it as the whole history.
 *
 * A FAILED SCAN SHOWS ITS REASON IN THE ROW. A row that says only "failed" sends the user into
 * a detail page to learn something that fits in six words, and `scans.md` §7 already returns
 * the reason on the list payload.
 */

const FILTERS = [
  { value: '', label: 'All' },
  { value: 'running', label: 'Running' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
] as const

export default function ScansPage() {
  const [status, setStatus] = useState('')

  const list = useInfiniteQuery({
    queryKey: queryKeys.scans.list({ scan_status: status || undefined }),
    queryFn: ({ pageParam }) =>
      scans.list({ limit: 25, cursor: pageParam, scan_status: status || undefined }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) =>
      last.pagination.has_more ? (last.pagination.next_cursor ?? undefined) : undefined,
    // Only while something is in flight — see the module docstring.
    refetchInterval: (query) => {
      const rows = query.state.data?.pages.flatMap((page) => page.data) ?? []
      const active = rows.some(
        (row) => row.scan_status === 'running' || row.scan_status === 'queued',
      )
      return active ? POLL_INTERVAL_MS : false
    },
  })

  const rows = list.data?.pages.flatMap((page) => page.data) ?? []

  return (
    <>
      <PageHeader
        title="Scans"
        description="Every scan across your websites, newest first."
      />

      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
          {FILTERS.map((filter) => (
            <Button
              key={filter.value || 'all'}
              variant={status === filter.value ? 'secondary' : 'ghost'}
              size="sm"
              aria-pressed={status === filter.value}
              onClick={() => setStatus(filter.value)}
            >
              {filter.label}
            </Button>
          ))}
        </div>

        {list.isLoading ? <SkeletonList rows={5} label="Loading scans" /> : null}

        {!list.isLoading && rows.length === 0 ? (
          <EmptyState
            icon={ScanSearch}
            title={status ? `No ${status} scans` : 'No scans yet'}
            description={
              status
                ? 'Try a different status filter.'
                : 'Verify a website and run its first scan to see results here.'
            }
            action={
              status ? (
                <Button variant="outline" size="sm" onClick={() => setStatus('')}>
                  Show all
                </Button>
              ) : (
                <Button asChild size="sm">
                  <Link href="/websites">Go to websites</Link>
                </Button>
              )
            }
          />
        ) : null}

        {rows.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {rows.map((scan) => (
              <li key={scan.scan_id}>
                <Link
                  href={`/scans/${scan.scan_id}`}
                  className={cn(
                    'group flex items-start gap-4 rounded-md border p-3',
                    'transition-colors duration-fast hover:bg-accent/40',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  )}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">Scan #{scan.scan_number}</span>
                      <StatusBadge status={scan.scan_status} />
                      <span className="text-2xs uppercase tracking-wide text-muted-foreground">
                        {scan.scan_type === 'verification_scan' ? 'Verification' : 'Full'}
                      </span>
                    </div>

                    <p className="mt-1 text-2xs text-muted-foreground">
                      {scan.completed_at
                        ? `Completed ${formatRelative(scan.completed_at)}`
                        : scan.started_at
                          ? `Started ${formatRelative(scan.started_at)}`
                          : `Created ${formatRelative(scan.created_at)}`}
                      {scan.duration_seconds !== null
                        ? ` · ${Math.round(scan.duration_seconds)}s`
                        : ''}
                    </p>

                    {/* §7's failure reason, in the row. */}
                    {scan.failure?.reason ? (
                      <p className="mt-1.5 text-2xs text-muted-foreground">
                        {scan.failure.detail ?? scan.failure.reason}
                      </p>
                    ) : null}

                    {scan.finding_count !== null && scan.finding_count > 0 ? (
                      <div className="mt-2">
<div className="flex flex-wrap items-end gap-x-5 gap-y-2">
                          {(
                            [
                              ['critical', scan.critical_count],
                              ['high', scan.high_count],
                              ['medium', scan.medium_count],
                              ['low', scan.low_count],
                              ['info', scan.info_count],
                            ] as const
                          ).map(([severity, count]) => (
                            <SeverityCount key={severity} severity={severity} count={count ?? 0} />
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>

                  <div className="flex shrink-0 items-center gap-3">
                    <span className="tabular text-sm">{formatScore(scan.security_score)}</span>
                    <ChevronRight
                      className="size-4 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5"
                      aria-hidden="true"
                    />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        ) : null}

        {list.hasNextPage ? (
          <div className="flex justify-center pt-2">
            <Button
              variant="outline"
              size="sm"
              loading={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              Load more
            </Button>
          </div>
        ) : null}
      </div>
    </>
  )
}
