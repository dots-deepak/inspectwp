'use client'

import { useParams } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { TimelineCard } from '@/components/security/timeline-card'
import { PageHeader } from '@/layouts/app-shell'
import { websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { formatDate, formatDelta } from '@/utils/format'

/**
 * Security timeline — the full scored history of one website.
 *
 * "UNLIMITED HISTORY" MEANS UNLIMITED IN THE DATA. Every scan is retained permanently —
 * `relationships.md` §15 forbids cascading deletes and `ADR-010` makes a completed scan immutable
 * — so nothing is ever discarded. What one response returns is capped, and the API reports
 * `total_scans_scored` so this page can say which it is showing. PAGINATION.md §9.2 makes the
 * same argument for `total_count`: a truncated list that does not admit it reads as complete.
 *
 * THE HISTORY IS FULL SCANS ONLY, filtered server-side. A verification scan runs one rule, so its
 * score describes one rule rather than the site — plotting it would show a website that verified
 * a single header fix as having collapsed and then recovered.
 *
 * BEST AND WORST ARE STATED, NOT INFERRED FROM THE CHART. A user asking "how good has this ever
 * been" should read a number, not estimate a peak from a bar.
 */
export default function TimelinePage() {
  const params = useParams<{ websiteId: string }>()
  const websiteId = params.websiteId

  const website = useQuery({
    queryKey: queryKeys.websites.detail(websiteId),
    queryFn: () => websites.get(websiteId),
  })

  const score = useQuery({
    queryKey: queryKeys.websites.score(websiteId),
    queryFn: () => websites.score(websiteId),
  })

  const trend = score.data?.trend

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          {
            label: website.data?.normalized_domain ?? 'Website',
            href: `/websites/${websiteId}`,
          },
          { label: 'Timeline' },
        ]}
        title="Security timeline"
        description={
          trend?.total_scans_scored
            ? `${trend.total_scans_scored} scored scan${trend.total_scans_scored === 1 ? '' : 's'} of ${website.data?.normalized_domain ?? 'this website'}`
            : undefined
        }
      />

      {score.isLoading ? (
        <SkeletonRegion label="Loading timeline" className="flex flex-col gap-4">
          <SkeletonCard />
          <SkeletonCard />
        </SkeletonRegion>
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Current" value={trend?.current_score ?? null} />
            <Stat
              label="Best"
              value={trend?.best_score ?? null}
              caption={trend?.best_at ? formatDate(trend.best_at) : undefined}
            />
            <Stat
              label="Worst"
              value={trend?.worst_score ?? null}
              caption={trend?.worst_at ? formatDate(trend.worst_at) : undefined}
            />
            <Stat
              label="Last 30 days"
              // `null` means there was no basis 30 days ago, which is not the same as "no
              // change". A new website has not held its score steady for a month.
              value={trend?.monthly_change ?? null}
              signed
              caption={
                trend?.scans_last_30_days
                  ? `${trend.scans_last_30_days} scan${trend.scans_last_30_days === 1 ? '' : 's'}`
                  : 'No scans in the window'
              }
            />
          </div>

          {/* A version change is flagged, because part of a delta may be the algorithm rather
              than the site — the same warning `scans.md` §11.5 gives for a rule set change. */}
          {trend?.spans_algorithm_versions ? (
            <Card>
              <CardContent className="pt-6">
                <p className="text-xs text-muted-foreground">
                  Some scans in this history were scored by a different version of the scoring
                  algorithm. Part of any change across that boundary reflects the algorithm
                  rather than the website.
                </p>
              </CardContent>
            </Card>
          ) : null}

          <TimelineCard
            points={trend?.history ?? []}
            title="Every scored scan"
            total={trend?.total_scans_scored}
            truncated={
              (trend?.total_scans_scored ?? 0) > (trend?.history.length ?? 0)
            }
            description="Newest first. Select a scan to see what it found."
          />
        </div>
      )}
    </>
  )
}

function Stat({
  label,
  value,
  caption,
  signed,
}: {
  label: string
  value: number | null
  caption?: string
  signed?: boolean
}) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle as="h2" className="text-sm font-medium text-muted-foreground">
          {label}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {value === null ? (
          <p className="text-sm text-muted-foreground">Not available</p>
        ) : (
          <p className="tabular text-3xl font-bold leading-none">
            {signed ? (formatDelta(value) ?? '—') : value}
          </p>
        )}
        {caption ? <p className="mt-2 text-2xs text-muted-foreground">{caption}</p> : null}
      </CardContent>
    </Card>
  )
}
