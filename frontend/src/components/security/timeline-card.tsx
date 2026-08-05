'use client'

import Link from 'next/link'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { cn } from '@/lib/utils'
import { formatDelta, formatRelative } from '@/utils/format'
import { ScanSearch } from 'lucide-react'
import type { TrendPoint } from '@/types/api'

/**
 * TimelineCard — the security timeline.
 *
 * A LIST, NOT A CHART, AND THAT IS DELIBERATE. DASHBOARD.md §4.3 rules out a score gauge and a
 * per-category radar for the same reason: "Impressive and unreadable." A user looking at a
 * timeline wants to know when the score moved and by how much, which a labelled list states
 * exactly and a sparkline approximates.
 *
 * The bar beside each entry is positional, not decorative: it encodes the score on a fixed
 * 0–100 track so the shape of the history is visible at a glance without a second axis to
 * read. `WEBSITE_PAGE.md` §6.2 fixes the score axis at 0–100 rather than auto-scaling for
 * exactly this reason — "so a three-point variation does not look dramatic".
 *
 * THE DELTA IS NEUTRAL. An improving score is not a severity (DESIGN_SYSTEM.md §10.3), so
 * there is no green arrow. The sign carries the direction and the word carries it again.
 *
 * A `null` SCORE IS SKIPPED BY THE API, not rendered as a gap at zero: the score history
 * excludes unscored scans, because a failed scan did not measure a zero.
 */
export function TimelineCard({
  points,
  title = 'Security timeline',
  description,
  total,
  truncated,
  href,
  className,
  limit,
}: {
  points: TrendPoint[]
  title?: string
  description?: string
  /** The true number of scored scans, which may exceed what is returned. */
  total?: number
  truncated?: boolean
  href?: string
  className?: string
  limit?: number
}) {
  // Newest first for reading; the API returns oldest-first for charting.
  const ordered = [...points].reverse()
  const shown = limit ? ordered.slice(0, limit) : ordered

  return (
    <Card className={cn('flex flex-col', className)}>
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <CardTitle as="h2">{title}</CardTitle>
          {description ? (
            <p className="text-xs text-muted-foreground">{description}</p>
          ) : null}
        </div>
        {href && shown.length > 0 ? (
          <Link
            href={href}
            className="shrink-0 text-xs underline underline-offset-4 hover:no-underline"
          >
            View all
          </Link>
        ) : null}
      </CardHeader>

      <CardContent className="flex-1">
        {shown.length === 0 ? (
          <EmptyState
            compact
            icon={ScanSearch}
            title="No scored scans yet"
            description="A completed scan will appear here with its score."
          />
        ) : (
          <>
            <ol className="flex flex-col gap-2.5">
              {shown.map((point) => (
                <li key={point.scan_id}>
                  <Link
                    href={`/scans/${point.scan_id}`}
                    className={cn(
                      'group flex items-center gap-3 rounded-md px-2 py-1.5 -mx-2',
                      'transition-colors duration-fast hover:bg-accent/50',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    )}
                  >
                    <span className="tabular w-8 shrink-0 text-sm font-semibold">
                      {point.score}
                    </span>

                    {/* The fixed 0–100 track. Neutral fill — a score is not a severity. */}
                    <span
                      className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-muted"
                      aria-hidden="true"
                    >
                      <span
                        className="block h-full rounded-full bg-foreground/60"
                        style={{ width: `${point.score}%` }}
                      />
                    </span>

                    <span className="w-9 shrink-0 text-right text-2xs text-muted-foreground">
                      {point.grade ?? '—'}
                    </span>

                    <span className="tabular w-10 shrink-0 text-right text-2xs text-muted-foreground">
                      {formatDelta(deltaFor(points, point)) ?? ''}
                    </span>

                    <time
                      className="w-16 shrink-0 text-right text-2xs text-muted-foreground"
                      dateTime={point.completed_at}
                      title={point.completed_at}
                    >
                      {formatRelative(point.completed_at)}
                    </time>
                  </Link>
                </li>
              ))}
            </ol>

            {/* A truncated history says so. PAGINATION.md §9.2 makes the same argument for
             * `total_count`: a truncated list that does not admit it reads as complete. */}
            {truncated && total ? (
              <p className="mt-3 text-2xs text-muted-foreground">
                Showing the {shown.length} most recent of {total} scored scans.
              </p>
            ) : null}
          </>
        )}
      </CardContent>
    </Card>
  )
}

/**
 * The change from the scan before this one.
 *
 * Computed against the ORIGINAL oldest-first series rather than the reversed display order, so
 * "previous" means earlier in time and not higher up the list. Getting this backwards would
 * invert every arrow on the card.
 */
function deltaFor(points: TrendPoint[], point: TrendPoint): number | null {
  const index = points.findIndex((candidate) => candidate.scan_id === point.scan_id)
  if (index <= 0) return null
  const previous = points[index - 1]
  if (!previous) return null
  return point.score - previous.score
}
