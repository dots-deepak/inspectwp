'use client'

import Link from 'next/link'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight,
  FolderPlus,
  Globe,
  Plus,
  ScanSearch,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonList, SkeletonRegion } from '@/components/ui/skeleton'
import { CategoryCard } from '@/components/security/category-card'
import { FindingCard, FindingList } from '@/components/security/finding-card'
import { SecurityScoreCard } from '@/components/security/security-score-card'
import { SeverityCount } from '@/components/security/severity-badge'
import { TimelineCard } from '@/components/security/timeline-card'
import { VerificationCard } from '@/components/security/verification-card'
import { PageHeader } from '@/layouts/app-shell'
import { SEVERITIES } from '@/lib/severity'
import { scans } from '@/services/api/resources'
import { queryKeys, STALE } from '@/services/api/queryKeys'
import {
  portfolioCategories,
  portfolioScore,
  portfolioSeverities,
  useDashboard,
} from '@/hooks/use-dashboard'
import { QuickScanButton } from './quick-scan-button'

/**
 * The dashboard — docs/05_FRONTEND/DASHBOARD.md.
 *
 * WIDGET ORDER IS PRIORITY ORDER, AND IT IS THE DOM ORDER. §4.2 fixes the sequence, and §4.3 of
 * RESPONSIVE_DESIGN.md makes the DOM match it "so on mobile the stacking sequence is the
 * priority sequence". A layout that looks right on desktop and stacks in a different order on a
 * phone is two designs, and the phone gets the worse one.
 *
 *   0  Action banner        a blocked website cannot be scanned; nothing else matters first
 *   1  Portfolio score      the single number that answers "how am I doing?"
 *   2  Open findings        the work outstanding
 *   3  Category scores      where the work is
 *   4  Recent findings      what to look at, worst first
 *   5  Recent improvements  what the last scan fixed
 *   6  Verification         which sites cannot be scanned yet
 *   7  Security timeline    what happened over time
 *   8  Quick actions        what to do next
 *
 * WHAT IS DELIBERATELY ABSENT, from §4.3: no activity feed, no score gauge, no radar chart, no
 * announcements panel, no time-range selectors. "The dashboard has six widgets. Each answers a
 * question a user actually has." The brief's sections map onto that list; nothing decorative
 * was added to fill space.
 *
 * NOT ONE COLOUR APPEARS ON THIS PAGE EXCEPT SEVERITY. The score is neutral, the trend is
 * neutral, the category bars are neutral, the primary button is near-black. That is what makes
 * the four severity counts the first thing the eye lands on — DESIGN_SYSTEM.md §1.
 */
export default function DashboardPage() {
  const { websites, scoresByWebsite, openFindings, latestScanId, loading } = useDashboard()

  const { score, counted } = portfolioScore(scoresByWebsite)
  const severities = portfolioSeverities(scoresByWebsite)
  const categories = portfolioCategories(scoresByWebsite)

  const unverified = websites.filter((row) => row.verification_status !== 'verified')
  const neverScanned = websites.filter((row) => row.latest_scan_id === null)
  const scannedWebsites = websites.filter((row) => row.latest_scan_id !== null)

  // The grade of the portfolio average. Taken from any website's scale so the bands come from
  // the server rather than from a client constant that could drift.
  const anyPayload = [...scoresByWebsite.values()][0]
  const scale = anyPayload?.score.scale ?? null
  const portfolioGrade =
    score === null ? null : (scale ?? []).find((band) => score >= band.min && score <= band.max)

  /** The longest history across the portfolio, for the timeline. */
  const timeline =
    [...scoresByWebsite.values()]
      .map((payload) => payload.trend?.history ?? [])
      .sort((a, b) => b.length - a.length)[0] ?? []

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={
          websites.length > 0
            ? `${websites.length} website${websites.length === 1 ? '' : 's'} monitored`
            : undefined
        }
        actions={
          <>
            <Button asChild variant="outline" size="sm">
              <Link href="/websites/new">
                <Plus aria-hidden="true" />
                Add website
              </Link>
            </Button>
            {scannedWebsites[0] ? (
              <QuickScanButton websiteId={scannedWebsites[0].website_id} />
            ) : null}
          </>
        }
      />

      {loading ? <DashboardSkeleton /> : null}

      {!loading && websites.length === 0 ? (
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              icon={Globe}
              title="Add your first website"
              description="Register a site you own, verify it, and InspectWP will audit it for exposed files, weak headers, DNS and mail authentication, and server misconfiguration."
              action={
                <Button asChild>
                  <Link href="/websites/new">
                    <Plus aria-hidden="true" />
                    Add website
                  </Link>
                </Button>
              }
            />
          </CardContent>
        </Card>
      ) : null}

      {!loading && websites.length > 0 ? (
        <div className="flex flex-col gap-6">
          {/* 0 — the action banner. §4.2: "A blocked website cannot be scanned; nothing else
              matters until it is." */}
          {unverified.length > 0 ? (
            <Alert variant="warning">
              <AlertTitle>
                {unverified.length === 1
                  ? `Verify ${unverified[0]?.normalized_domain} to run its first scan`
                  : `${unverified.length} websites need verification before they can be scanned`}
              </AlertTitle>
              <AlertDescription>
                InspectWP only scans sites whose ownership has been confirmed.
              </AlertDescription>
              <div className="mt-2">
                <Button asChild size="sm" variant="outline">
                  <Link href={`/websites/${unverified[0]?.website_id}/verify`}>
                    Verify ownership
                    <ArrowRight aria-hidden="true" />
                  </Link>
                </Button>
              </div>
            </Alert>
          ) : null}

          {/* 1, 2 — portfolio score and open findings, side by side on desktop. */}
          <div className="grid gap-4 lg:grid-cols-3">
            <SecurityScoreCard
              title="Portfolio score"
              score={score}
              grade={portfolioGrade?.grade ?? null}
              gradeLabel={portfolioGrade?.label ?? null}
              scale={scale}
              // §5.3 requires the interface to SAY the average is unweighted, and §5.4 to say
              // what was excluded. Both, in one sentence a user can act on.
              caption={
                counted === websites.length
                  ? `Unweighted average across ${counted} scanned website${counted === 1 ? '' : 's'}.`
                  : `Unweighted average across ${counted} scanned website${counted === 1 ? '' : 's'}. ${neverScanned.length} not yet scanned.`
              }
            />

            <Card className="lg:col-span-2">
              <CardHeader className="flex-row items-start justify-between gap-4">
                <div className="flex flex-col gap-1">
                  <CardTitle as="h2">Open findings</CardTitle>
                  <p className="text-xs text-muted-foreground">
                    Unresolved across every scanned website.
                  </p>
                </div>
                <Link
                  href="/findings?is_open=true"
                  className="shrink-0 text-xs underline underline-offset-4 hover:no-underline"
                >
                  View all
                </Link>
              </CardHeader>
              <CardContent>
                {severities.total === 0 ? (
                  /* §6.6 — zero open findings. A plain statement: no illustration, no
                     celebration, and no call to action. A user with a clean site needs
                     confirmation the check ran, not encouragement. */
                  <EmptyState
                    compact
                    icon={ShieldCheck}
                    title="No open findings"
                    description="Every check that ran against your websites passed."
                  />
                ) : (
                  <>
                    {/* §6.3 — severity order, never size order. A breakdown sorted by count
                        moves the criticals whenever the numbers change, so a user scanning for
                        them has to read the labels every time. */}
                    <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
                      {SEVERITIES.map((severity) => (
                        <SeverityCount
                          key={severity}
                          severity={severity}
                          count={severities[severity]}
                        />
                      ))}
                    </div>
                    <p className="mt-4 border-t pt-3 text-xs text-muted-foreground">
                      <span className="tabular font-medium text-foreground">
                        {severities.total}
                      </span>{' '}
                      open in total
                    </p>
                  </>
                )}
              </CardContent>
            </Card>
          </div>

          {/* 3 — category scores. The brief's eight categories, plus the ninth the API
              reports, each showing whether it was assessed at all. */}
          {categories.length > 0 ? <CategoryCard categories={categories} /> : null}

          {/* 4, 5 — recent findings and recent improvements. */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="flex flex-col">
              <CardHeader className="flex-row items-start justify-between gap-4">
                <CardTitle as="h2">Recent findings</CardTitle>
                <Link
                  href="/findings?is_open=true"
                  className="shrink-0 text-xs underline underline-offset-4 hover:no-underline"
                >
                  View all
                </Link>
              </CardHeader>
              <CardContent className="flex-1">
                {openFindings.length === 0 ? (
                  <EmptyState compact icon={ShieldCheck} title="Nothing outstanding" />
                ) : (
                  <FindingList label="Recent open findings">
                    {openFindings.slice(0, 5).map((finding) => (
                      <FindingCard key={finding.finding_id} finding={finding} showWebsite />
                    ))}
                  </FindingList>
                )}
              </CardContent>
            </Card>

            <RecentImprovements scanId={latestScanId} />
          </div>

          {/* 6, 7 — verification summary and the security timeline. */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="flex flex-col">
              <CardHeader>
                <CardTitle as="h2">Verification</CardTitle>
                <p className="text-xs text-muted-foreground">
                  Only verified websites can be scanned.
                </p>
              </CardHeader>
              <CardContent className="flex-1">
                <ul className="flex flex-col gap-2">
                  {websites.slice(0, 6).map((website) => (
                    <li key={website.website_id}>
                      <VerificationCard
                        compact
                        status={website.verification_status}
                        websiteId={website.website_id}
                        websiteName={website.normalized_domain}
                      />
                    </li>
                  ))}
                </ul>
                {websites.length > 6 ? (
                  <p className="mt-3 text-2xs text-muted-foreground">
                    Showing 6 of {websites.length} websites.
                  </p>
                ) : null}
              </CardContent>
            </Card>

            <TimelineCard
              points={timeline}
              limit={6}
              description="Scores from completed full scans."
            />
          </div>

          {/* 8 — quick actions. */}
          <QuickActions hasWebsites={websites.length > 0} />
        </div>
      ) : null}
    </>
  )
}

/**
 * Recent improvements — what the most recent scan actually fixed.
 *
 * READS `/scans/{id}/comparison`, which is the Verification Scan Engine's own answer to "what
 * changed". §11.1 requires comparison be computed server-side "because the comparison logic must
 * match what Verification Reports contain. One implementation guarantees the dashboard and the
 * report agree" — so this widget does not subtract two finding lists client-side.
 *
 * IT DISTINGUISHES `resolved` FROM `rules_no_longer_available`. §11.5: a rule that did not run
 * is not a fix, and "silently reporting a removed rule as a fix would tell the user they solved a
 * problem they never touched". The API separates them; this renders only the first.
 */
function RecentImprovements({ scanId }: { scanId: string | null }) {
  const { data, isLoading, error } = useQuery({
    queryKey: queryKeys.scans.comparison(scanId ?? 'none'),
    queryFn: () => scans.comparison(scanId as string),
    enabled: scanId !== null,
    // A comparison of two completed scans is immutable — STATE_MANAGEMENT.md §5.
    staleTime: STALE.immutable,
    retry: false,
  })

  return (
    <Card className="flex flex-col">
      <CardHeader className="flex-row items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <CardTitle as="h2">Recent improvements</CardTitle>
          <p className="text-xs text-muted-foreground">Fixed since the previous scan.</p>
        </div>
        {scanId && data ? (
          <Link
            href={`/scans/${scanId}/compare`}
            className="shrink-0 text-xs underline underline-offset-4 hover:no-underline"
          >
            Full comparison
          </Link>
        ) : null}
      </CardHeader>

      <CardContent className="flex-1">
        {isLoading ? (
          <SkeletonList rows={3} label="Loading recent improvements" />
        ) : !scanId || error || !data ? (
          /* A first-ever scan has nothing to compare against, and the API says so with a 422.
             That is not an error worth an alert — it is the expected state of a new account. */
          <EmptyState
            compact
            icon={ScanSearch}
            title="No comparison yet"
            description="A second completed scan will show what changed."
          />
        ) : data.resolved.length === 0 ? (
          <EmptyState
            compact
            icon={Sparkles}
            title="Nothing resolved in the last scan"
            description={
              data.summary.introduced_count > 0
                ? `${data.summary.introduced_count} new finding${data.summary.introduced_count === 1 ? '' : 's'} appeared instead.`
                : 'The findings are unchanged since the previous scan.'
            }
          />
        ) : (
          <>
            <ul className="flex flex-col gap-2">
              {data.resolved.slice(0, 5).map((entry) => (
                <li
                  key={`${entry.rule_id}-${entry.baseline_finding_id}`}
                  className="flex items-start gap-3 rounded-md border border-resolved/25 bg-resolved-bg p-3"
                >
                  <ShieldCheck
                    className="mt-0.5 size-4 shrink-0 text-resolved"
                    aria-hidden="true"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium text-resolved-fg">{entry.title}</p>
                    <p className="mt-0.5 font-mono text-2xs text-resolved-fg/70">
                      {entry.rule_id}
                      {entry.instances && entry.instances > 1
                        ? ` · ${entry.instances} instances`
                        : ''}
                    </p>
                  </div>
                </li>
              ))}
            </ul>

            {/* §11.5's flag, surfaced. A user reading "3 resolved" deserves to know if
                fourteen other rules simply did not run in that scan. */}
            {data.rules_no_longer_available.length > 0 ? (
              <p className="mt-3 border-t pt-3 text-2xs text-muted-foreground">
                {data.rules_no_longer_available.length} check
                {data.rules_no_longer_available.length === 1 ? '' : 's'} did not run in that scan
                and {data.rules_no_longer_available.length === 1 ? 'is' : 'are'} not counted as
                fixed.
              </p>
            ) : null}
          </>
        )}
      </CardContent>
    </Card>
  )
}

function QuickActions({ hasWebsites }: { hasWebsites: boolean }) {
  const actions = [
    {
      href: '/websites/new',
      icon: Plus,
      title: 'Add a website',
      description: 'Register another site to audit.',
    },
    {
      href: '/projects',
      icon: FolderPlus,
      title: 'Organise into projects',
      description: 'Group websites by client or environment.',
    },
    {
      href: '/findings?severity[gte]=high&is_open=true',
      icon: ArrowRight,
      title: 'Triage high severity',
      description: 'Start with what matters most.',
      disabled: !hasWebsites,
    },
  ]

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Quick actions</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-2 sm:grid-cols-3">
          {actions.map((action) => (
            <li key={action.href}>
              <Link
                href={action.href}
                aria-disabled={action.disabled || undefined}
                className="flex h-full flex-col gap-1 rounded-md border p-3 transition-colors duration-fast hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring aria-disabled:pointer-events-none aria-disabled:opacity-50"
              >
                <span className="flex items-center gap-1.5 text-xs font-medium">
                  <action.icon className="size-3.5" aria-hidden="true" />
                  {action.title}
                </span>
                <span className="text-2xs text-muted-foreground">{action.description}</span>
              </Link>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

/**
 * The loading state.
 *
 * IT HAS THE SHAPE OF THE PAGE. A single spinner would be replaced by a three-column grid and
 * everything below would jump; a skeleton with the same geometry does not move when data lands.
 * One `role="status"` for the whole region, not one per bar — see `skeleton.tsx`.
 */
function DashboardSkeleton() {
  return (
    <SkeletonRegion label="Loading your dashboard" className="flex flex-col gap-6">
      <div className="grid gap-4 lg:grid-cols-3">
        <SkeletonCard />
        <SkeletonCard className="lg:col-span-2" />
      </div>
      <SkeletonCard />
      <div className="grid gap-4 lg:grid-cols-2">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    </SkeletonRegion>
  )
}
