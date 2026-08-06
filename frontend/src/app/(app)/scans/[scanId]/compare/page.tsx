'use client'

import { Suspense } from 'react'

import Link from 'next/link'
import { useParams, useSearchParams } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Minus } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { SeverityBadge } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { scans } from '@/services/api/resources'
import { STALE, queryKeys } from '@/services/api/queryKeys'
import { isApiError, messageFor } from '@/services/api/errors'
import { formatDelta, formatRelative, formatScore } from '@/utils/format'
import { cn } from '@/lib/utils'
import type { ComparisonEntry } from '@/types/api'

/**
 * Compare two scans — docs/04_API/scans.md §11.
 *
 * FOUR GROUPS, AND THE ORDER IS THE POINT: introduced, reappeared, resolved, still open.
 * A comparison exists to answer "did my fix work, and did I break anything". Introduced comes
 * first because it is the only group that needs action today; resolved comes third because it is
 * reassurance, not work. Sorting by severity within each group would bury a new Critical under an
 * old one.
 *
 * REAPPEARED IS ITS OWN GROUP, NOT A KIND OF INTRODUCED. The Verification Engine distinguishes
 * them, and the difference matters to a user: something introduced is new, something reappeared
 * is a fix that did not hold. The second is a process problem and reads differently.
 *
 * `algorithm_changed` IS SURFACED WHEN IT IS TRUE. If the scoring version differs between the
 * two scans, part of the score change is the algorithm rather than the site — and a user reading
 * "−6" as their own doing would draw the wrong conclusion. The banner says so.
 *
 * THE COMPARISON IS COMPUTED, NEVER STORED, so both scans being immutable makes the result
 * immutable too — hence `STALE.immutable`.
 *
 * `?against=` OVERRIDES THE BASELINE. §11.2 defaults it server-side to the previous completed
 * scan, which is what a user means by "what changed" nine times out of ten.
 */

const GROUPS = [
  {
    key: 'introduced',
    title: 'Introduced',
    blurb: 'Not present in the baseline scan. These are the ones to look at first.',
  },
  {
    key: 'reappeared',
    title: 'Reappeared',
    blurb: 'Resolved once and detected again — a fix that did not hold.',
  },
  {
    key: 'resolved',
    title: 'Resolved',
    blurb: 'Present in the baseline and no longer detected.',
  },
  {
    key: 'persisting',
    title: 'Still open',
    blurb: 'Present in both scans, unchanged.',
  },
] as const

function CompareScansPageContent() {
  const params = useParams<{ scanId: string }>()
  const search = useSearchParams()
  const scanId = params.scanId
  const against = search.get('against') ?? undefined

  const comparison = useQuery({
    queryKey: queryKeys.scans.comparison(scanId, against),
    queryFn: () => scans.comparison(scanId, against),
    staleTime: STALE.immutable,
    retry: false,
  })

  const data = comparison.data
  const score = data?.score

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Scans', href: '/scans' },
          { label: 'Scan', href: `/scans/${scanId}` },
          { label: 'Compare' },
        ]}
        title="What changed"
        description={
          data
            ? `Scan #${data.current_scan.scan_number} compared with #${data.baseline_scan.scan_number}`
            : undefined
        }
        actions={
          <Button asChild variant="outline" size="sm">
            <Link href={`/scans/${scanId}`}>Back to scan</Link>
          </Button>
        }
      />

      {comparison.isLoading ? <SkeletonCard /> : null}

      {comparison.isError ? (
        <EmptyState
          title={
            isApiError(comparison.error) && comparison.error.status === 404
              ? 'There is nothing to compare against'
              : 'The comparison could not be loaded'
          }
          description={
            isApiError(comparison.error) && comparison.error.status === 404
              ? 'This is the first completed scan of this website, so there is no earlier scan to measure it against. The next one will have one.'
              : messageFor(comparison.error)
          }
          action={
            <Button asChild size="sm" variant="outline">
              <Link href={`/scans/${scanId}`}>Back to scan</Link>
            </Button>
          }
        />
      ) : null}

      {data ? (
        <div className="flex flex-col gap-6">
          {score?.algorithm_changed ? (
            <Alert variant="warning">
              <AlertTitle>The scoring algorithm changed between these scans</AlertTitle>
              <AlertDescription>
                Part of the score difference comes from the change in how scores are calculated,
                not from a change to your site. The findings below are unaffected — they are
                matched by fingerprint, which does not depend on scoring.
              </AlertDescription>
            </Alert>
          ) : null}

          {/* ── The score movement ──────────────────────────────────── */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                Score
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <span className="tabular text-2xl font-semibold tracking-tight">
                  {formatScore(score?.previous_score ?? null)}
                </span>
                <ArrowRight className="size-4 text-muted-foreground" aria-hidden="true" />
                <span className="tabular text-2xl font-semibold tracking-tight">
                  {formatScore(score?.current_score ?? null)}
                </span>

                {/* NEUTRAL, NOT GREEN OR RED. Colour means severity here and nothing else —
                 * DESIGN_SYSTEM.md §4.6. The arrow and the sign carry the direction. */}
                {score?.change != null && score.change !== 0 ? (
                  <span className="flex items-center gap-1 text-sm text-muted-foreground">
                    {score.direction === 'improved' ? (
                      <ArrowUpRight className="size-3.5" aria-hidden="true" />
                    ) : score.direction === 'declined' ? (
                      <ArrowDownRight className="size-3.5" aria-hidden="true" />
                    ) : (
                      <Minus className="size-3.5" aria-hidden="true" />
                    )}
                    <span className="tabular">{formatDelta(score.change)}</span>
                  </span>
                ) : (
                  <span className="text-sm text-muted-foreground">No change</span>
                )}
              </div>

              {score?.grade_changed ? (
                <p className="text-xs text-muted-foreground">
                  Grade moved from{' '}
                  <span className="font-medium text-foreground">
                    {score.previous_grade ?? '—'}
                  </span>{' '}
                  to{' '}
                  <span className="font-medium text-foreground">{score.current_grade ?? '—'}</span>
                  .
                </p>
              ) : null}

              <CardSection className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {GROUPS.map((group) => (
                  <div key={group.key}>
                    <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                      {group.title}
                    </p>
                    <p className="tabular mt-0.5 text-lg font-medium">
                      {data[group.key].length}
                    </p>
                  </div>
                ))}
              </CardSection>

              <p className="border-t pt-3 text-2xs text-muted-foreground">
                Baseline scan #{data.baseline_scan.scan_number}
                {data.baseline_scan.completed_at
                  ? ` · ${formatRelative(data.baseline_scan.completed_at)}`
                  : ''}
                {' → '}
                scan #{data.current_scan.scan_number}
                {data.current_scan.completed_at
                  ? ` · ${formatRelative(data.current_scan.completed_at)}`
                  : ''}
              </p>
            </CardContent>
          </Card>

          {/* ── The four groups ─────────────────────────────────────── */}
          {GROUPS.map((group) => (
            <ChangeGroup
              key={group.key}
              title={group.title}
              blurb={group.blurb}
              entries={data[group.key]}
            />
          ))}
        </div>
      ) : null}
    </>
  )
}

/**
 * One group of changed findings.
 *
 * AN EMPTY GROUP IS STILL RENDERED, WITH ITS COUNT. "Introduced: 0" is the single most useful
 * line on this page after a fix, and hiding the heading would make its absence ambiguous —
 * a reader cannot tell "nothing was introduced" from "the section failed to load".
 */
function ChangeGroup({
  title,
  blurb,
  entries,
}: {
  title: string
  blurb: string
  entries: ComparisonEntry[]
}) {
  return (
    <section className="flex flex-col gap-3">
      <div>
        <h2 className="flex items-baseline gap-2 text-sm font-medium">
          {title}
          <span className="tabular text-xs font-normal text-muted-foreground">
            {entries.length}
          </span>
        </h2>
        <p className="mt-0.5 text-2xs text-muted-foreground">{blurb}</p>
      </div>

      {entries.length === 0 ? (
        <p className="rounded-md border border-dashed px-3 py-4 text-xs text-muted-foreground">
          None.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {entries.map((entry) => {
            // A finding id is present for the side of the comparison the entry lives on.
            const href = entry.current_finding_id
              ? `/findings/${entry.current_finding_id}`
              : entry.baseline_finding_id
                ? `/findings/${entry.baseline_finding_id}`
                : undefined
            const inner = (
              <div className="flex items-start gap-3">
                <SeverityBadge severity={entry.severity} className="mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm">{entry.title}</p>
                  <p className="mt-0.5 truncate font-mono text-2xs text-muted-foreground">
                    {entry.rule_id}
                    {entry.location ? ` · ${entry.location}` : ''}
                    {entry.instances && entry.instances > 1
                      ? ` · ${entry.instances} locations`
                      : ''}
                  </p>
                </div>
              </div>
            )

            return (
              <li key={`${entry.rule_id}-${entry.location ?? 'site'}`}>
                {href ? (
                  <Link
                    href={href}
                    className={cn(
                      'block rounded-md border p-3 transition-colors duration-fast hover:bg-accent/40',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    )}
                  >
                    {inner}
                  </Link>
                ) : (
                  /* A resolved finding may have no live record to open. Rendering it as a
                   * non-link is honest; a link to a 404 is not. */
                  <div className="rounded-md border p-3">{inner}</div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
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
export default function CompareScansPage() {
  return (
    <Suspense fallback={<SkeletonRegion label="Loading comparison" className="flex flex-col gap-4"><SkeletonCard /></SkeletonRegion>}>
      <CompareScansPageContent />
    </Suspense>
  )
}
