'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { GitCompareArrows, Globe } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonList } from '@/components/ui/skeleton'
import { CategoryCard } from '@/components/security/category-card'
import { FindingCard } from '@/components/security/finding-card'
import { SecurityScoreCard } from '@/components/security/security-score-card'
import { SeverityCount } from '@/components/security/severity-badge'
import { StatusBadge } from '@/components/security/status-badge'
import { PageHeader } from '@/layouts/app-shell'
import { scans, websites } from '@/services/api/resources'
import { POLL_INTERVAL_MS, STALE, queryKeys } from '@/services/api/queryKeys'
import { formatRelative } from '@/utils/format'

/**
 * One scan — docs/04_API/scans.md §6, §12.
 *
 * THIS PAGE HAS TWO STATES AND THEY ARE GENUINELY DIFFERENT SCREENS.
 * While a scan runs there is no score, no breakdown and no finding list — only progress. When it
 * finishes, progress is meaningless and the results are everything. Rendering both at once, with
 * one half showing zeros, would present "no findings" as a result rather than as an absence.
 *
 * PROGRESS POLLS AT 2s AND STOPS ON `is_terminal`. `scans.md` §6.4 derives `is_terminal`
 * server-side "so a client never enumerates the terminal states" — which is what stops the
 * frontend from polling forever after someone adds a new one. The moment it flips, the query
 * for the results is enabled.
 *
 * A COMPLETED SCAN IS CACHED FOREVER. `ADR-010` makes it immutable, so `STALE.immutable` is a
 * consequence of the contract rather than a guess — `STATE_MANAGEMENT.md` §5.
 *
 * A FAILED SCAN SHOWS WHAT FAILED AND OFFERS NOTHING ELSE. No score card, no empty finding
 * list. §7's failure object carries a reason, and a page that shows "0 findings" for a scan
 * that never ran is stating something false.
 */
export default function ScanDetailPage() {
  const params = useParams<{ scanId: string }>()
  const scanId = params.scanId

  const scan = useQuery({
    queryKey: queryKeys.scans.detail(scanId),
    queryFn: () => scans.get(scanId),
  })

  const running = scan.data?.scan_status === 'running' || scan.data?.scan_status === 'queued'

  const progress = useQuery({
    queryKey: queryKeys.scans.status(scanId),
    queryFn: () => scans.status(scanId),
    enabled: running,
    staleTime: STALE.progress,
    // §6.4 — stop on the server's own terminal flag, then refresh the scan itself so the page
    // switches from progress to results without the user reloading.
    refetchInterval: (query) => (query.state.data?.is_terminal ? false : POLL_INTERVAL_MS),
  })

  const terminal = progress.data?.is_terminal
  const completed = scan.data?.scan_status === 'completed'
  const failed = scan.data?.scan_status === 'failed' || scan.data?.scan_status === 'cancelled'

  const score = useQuery({
    queryKey: queryKeys.scans.score(scanId),
    queryFn: () => scans.score(scanId),
    enabled: completed,
    staleTime: STALE.immutable,
  })

  const findings = useQuery({
    queryKey: queryKeys.findings.list({ scan_session_id: scanId }),
    queryFn: () => scans.findings(scanId, { limit: 50 }),
    enabled: completed,
    staleTime: STALE.immutable,
  })

  const website = useQuery({
    queryKey: queryKeys.websites.detail(scan.data?.website_id ?? ''),
    queryFn: () => websites.get(scan.data?.website_id ?? ''),
    enabled: Boolean(scan.data?.website_id),
  })

  // A terminal progress response means the scan record itself is now stale — it still says
  // `running`. IN AN EFFECT, NOT IN THE RENDER BODY: calling `refetch` during render
  // schedules a state update from inside a render pass, which React either warns about or
  // turns into a loop depending on timing.
  useEffect(() => {
    if (terminal && running) void scan.refetch()
    // `scan` is intentionally absent: including the query object re-runs this on every
    // render, and the two flags are what actually gate the refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [terminal, running])

  const row = scan.data

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Scans', href: '/scans' },
          { label: row ? `Scan #${row.scan_number}` : 'Scan' },
        ]}
        title={row ? `Scan #${row.scan_number}` : 'Scan'}
        description={
          website.data
            ? `${row?.scan_type === 'verification_scan' ? 'Verification scan' : 'Full scan'} of ${website.data.normalized_domain}`
            : undefined
        }
        actions={
          <div className="flex items-center gap-2">
            {website.data ? (
              <Button asChild variant="outline" size="sm">
                <Link href={`/websites/${website.data.website_id}`}>
                  <Globe aria-hidden="true" />
                  Website
                </Link>
              </Button>
            ) : null}
            {completed ? (
              <Button asChild variant="outline" size="sm">
                <Link href={`/scans/${scanId}/compare`}>
                  <GitCompareArrows aria-hidden="true" />
                  Compare
                </Link>
              </Button>
            ) : null}
          </div>
        }
      />

      {scan.isLoading ? <SkeletonCard /> : null}

      {/* ── Running ─────────────────────────────────────────────────── */}
      {row && running ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">
              {progress.data?.current_stage ?? 'Starting'}
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              {progress.data
                ? `Stage ${progress.data.stages_completed + 1} of ${progress.data.stages_total} · ${progress.data.rules_executed} of ${progress.data.rules_total} checks`
                : 'Waiting for the worker to pick this up.'}
            </p>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            {/* A determinate bar, because the API gives a real percentage. An indeterminate
             * shimmer would imply we do not know, when we do. */}
            <div
              className="h-1.5 w-full overflow-hidden rounded-full bg-muted"
              role="progressbar"
              aria-valuenow={progress.data?.progress_percent ?? 0}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Scan progress"
            >
              <div
                className="h-full bg-foreground transition-[width] duration-slow"
                style={{ width: `${progress.data?.progress_percent ?? 0}%` }}
              />
            </div>

            <div className="flex flex-wrap gap-x-8 gap-y-2 text-xs">
              <span className="text-muted-foreground">
                <span className="tabular font-medium text-foreground">
                  {progress.data?.progress_percent ?? 0}%
                </span>{' '}
                complete
              </span>
              <span className="text-muted-foreground">
                <span className="tabular font-medium text-foreground">
                  {progress.data?.findings_so_far ?? 0}
                </span>{' '}
                findings so far
              </span>
              {progress.data?.estimated_remaining_seconds != null ? (
                <span className="text-muted-foreground">
                  about{' '}
                  <span className="tabular font-medium text-foreground">
                    {Math.max(1, Math.round(progress.data.estimated_remaining_seconds))}s
                  </span>{' '}
                  remaining
                </span>
              ) : null}
            </div>

            <p className="text-2xs text-muted-foreground">
              This page updates itself. You can leave and come back.
            </p>
          </CardContent>
        </Card>
      ) : null}

      {/* ── Failed or cancelled ─────────────────────────────────────── */}
      {row && failed ? (
        <Alert variant="warning">
          <AlertTitle>
            {row.scan_status === 'cancelled' ? 'This scan was cancelled' : 'This scan failed'}
          </AlertTitle>
          <AlertDescription>
            {row.failure?.detail ??
              row.failure?.reason ??
              'No reason was recorded. Running a new scan is the fastest way to find out whether it recurs.'}
          </AlertDescription>
          {website.data ? (
            <div className="mt-3">
              <Button asChild size="sm">
                <Link href={`/websites/${website.data.website_id}`}>Back to website</Link>
              </Button>
            </div>
          ) : null}
        </Alert>
      ) : null}

      {/* ── Completed ───────────────────────────────────────────────── */}
      {row && completed ? (
        <div className="flex flex-col gap-6">
          <div className="grid gap-4 lg:grid-cols-3">
<SecurityScoreCard
              score={score.data?.score.security_score ?? row.security_score}
              grade={score.data?.score.grade ?? row.grade}
              gradeLabel={score.data?.score.grade_label ?? undefined}
              scale={score.data?.score.scale}
              caption={
                row.scan_type === 'verification_scan'
                  ? 'A verification scan re-runs one check, so this score describes that check rather than the site.'
                  : undefined
              }
              className="lg:col-span-1"
            />

            <Card className="lg:col-span-2">
              <CardHeader className="pb-3">
                <CardTitle as="h2" className="text-base">
                  What this scan found
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
                  {(
                    [
                      ['critical', row.critical_count],
                      ['high', row.high_count],
                      ['medium', row.medium_count],
                      ['low', row.low_count],
                      ['info', row.info_count],
                    ] as const
                  ).map(([severity, count]) => (
                    <SeverityCount key={severity} severity={severity} count={count ?? 0} />
                  ))}
                </div>

                <CardSection className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {(
                    [
                      ['Checks run', row.rules_executed],
                      ['Passed', row.rules_passed],
                      ['Skipped', row.rules_skipped],
                      ['Errored', row.rules_failed],
                    ] as const
                  ).map(([label, value]) => (
                    <div key={label}>
                      <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                        {label}
                      </p>
                      <p className="tabular mt-0.5 text-sm">{value ?? '—'}</p>
                    </div>
                  ))}
                </CardSection>

                {/* SKIPPED CHECKS ARE NAMED, NOT HIDDEN. A skipped check produced no
                 * evidence either way, and a user reading a clean score deserves to know
                 * that part of the surface was not examined. */}
                {row.rules_skipped ? (
                  <p className="text-2xs leading-relaxed text-muted-foreground">
                    {row.rules_skipped} check{row.rules_skipped === 1 ? '' : 's'} were skipped —
                    their preconditions did not hold on this site, so they neither passed nor
                    failed.
                  </p>
                ) : null}

                <p className="border-t pt-3 text-2xs text-muted-foreground">
                  Completed {row.completed_at ? formatRelative(row.completed_at) : 'recently'}
                  {row.duration_seconds !== null
                    ? ` in ${Math.round(row.duration_seconds)}s`
                    : ''}
                  {' · '}
                  <StatusBadge status={row.scan_status} />
                </p>
              </CardContent>
            </Card>
          </div>

          {score.data?.category_scores?.length ? (
            <section className="flex flex-col gap-3">
              <h2 className="text-sm font-medium">By category</h2>
              <CategoryCard categories={score.data.category_scores} />
            </section>
          ) : null}

          <section className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium">Findings</h2>
              <Button asChild variant="ghost" size="sm">
                <Link href={`/findings?scan_session_id=${scanId}`}>Open in Findings</Link>
              </Button>
            </div>

            {findings.isLoading ? <SkeletonList rows={4} label="Loading findings" /> : null}

            {!findings.isLoading && (findings.data?.data.length ?? 0) === 0 ? (
              <EmptyState
                title="Nothing was found"
                description="Every check that could run on this site passed. That is a result, not an absence — the checks that were skipped are counted above."
              />
            ) : null}

            {findings.data?.data.length ? (
              <div className="flex flex-col gap-2">
                {findings.data.data.map((finding) => (
                  <FindingCard key={finding.finding_id} finding={finding} />
                ))}
              </div>
            ) : null}

            {findings.data?.pagination.has_more ? (
              <p className="text-2xs text-muted-foreground">
                Showing the first {findings.data.data.length}.{' '}
                <Link
                  href={`/findings?scan_session_id=${scanId}`}
                  className="underline underline-offset-2"
                >
                  See all
                </Link>
                .
              </p>
            ) : null}
          </section>
        </div>
      ) : null}
    </>
  )
}
