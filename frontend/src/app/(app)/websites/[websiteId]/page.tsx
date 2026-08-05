'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { CategoryCard } from '@/components/security/category-card'
import { FindingCard, FindingList } from '@/components/security/finding-card'
import { SecurityScoreCard } from '@/components/security/security-score-card'
import { SeverityCount } from '@/components/security/severity-badge'
import { TechnologyCard } from '@/components/security/technology-card'
import { TimelineCard } from '@/components/security/timeline-card'
import { VerificationCard } from '@/components/security/verification-card'
import { PageHeader } from '@/layouts/app-shell'
import { SEVERITIES } from '@/lib/severity'
import { findings, websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { formatRelative } from '@/utils/format'
import { QuickScanButton } from '../../dashboard/quick-scan-button'

/**
 * Website detail — docs/05_FRONTEND/WEBSITE_PAGE.md.
 *
 * EVERYTHING DERIVES FROM THE LATEST COMPLETED SCAN. `websites.md` §11.4: "A running scan does
 * not affect the overview, so the page does not flicker between partial states while a scan is
 * in progress."
 *
 * `/websites/{id}/overview` was never built (a Step 7 carried-forward item), so the score, the
 * category breakdown, the finding counts and the trend all come from `/websites/{id}/score` — one
 * request, and the same numbers the API reports elsewhere. Recorded in `ROADMAP.md`.
 *
 * VERIFICATION LEADS WHEN IT IS OUTSTANDING, because an unverified website cannot be scanned at
 * all and nothing else on the page can change until it is.
 */
export default function WebsiteDetailPage() {
  const params = useParams<{ websiteId: string }>()
  const websiteId = params.websiteId

  const website = useQuery({
    queryKey: queryKeys.websites.detail(websiteId),
    queryFn: () => websites.get(websiteId),
  })

  const score = useQuery({
    queryKey: queryKeys.websites.score(websiteId),
    queryFn: () => websites.score(websiteId),
    // A never-verified site has no scan and therefore no score; asking is still correct — the
    // API answers with nulls rather than 404, per §11.4 — so this is not gated.
    retry: false,
  })

  const open = useQuery({
    queryKey: queryKeys.findings.list({ website_id: websiteId, is_open: true }),
    queryFn: () => findings.forWebsite(websiteId, { is_open: true, limit: 8 }),
  })

  const verified = website.data?.verification_status === 'verified'
  const payload = score.data

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Websites', href: '/websites' },
          { label: website.data?.normalized_domain ?? 'Website' },
        ]}
        title={website.data?.normalized_domain ?? 'Website'}
        description={
          website.data?.latest_scan_at
            ? `Last scanned ${formatRelative(website.data.latest_scan_at)}`
            : verified
              ? 'Verified and ready to scan'
              : undefined
        }
        actions={
          verified ? (
            <QuickScanButton websiteId={websiteId} label="Scan now" />
          ) : (
            <Button asChild size="sm">
              <Link href={`/websites/${websiteId}/verify`}>Verify ownership</Link>
            </Button>
          )
        }
      />

      {website.isLoading ? (
        <SkeletonRegion label="Loading website" className="grid gap-4 lg:grid-cols-3">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </SkeletonRegion>
      ) : (
        <div className="flex flex-col gap-6">
          {/* Verification first when outstanding — it is the blocker. */}
          {!verified && website.data ? (
            <VerificationCard
              status={website.data.verification_status}
              verifiedAt={website.data.verified_at}
              websiteId={websiteId}
            />
          ) : null}

          <div className="grid gap-4 lg:grid-cols-3">
            <SecurityScoreCard
              score={payload?.score.security_score ?? null}
              grade={payload?.score.grade ?? null}
              gradeLabel={payload?.score.grade_label ?? null}
              scale={payload?.score.scale ?? null}
              caption={
                payload?.completed_at
                  ? `From scan #${payload.scan_number} · ${formatRelative(payload.completed_at)}`
                  : undefined
              }
              trend={
                payload?.trend
                  ? {
                      change: payload.trend.score_change,
                      direction: payload.trend.direction,
                    }
                  : null
              }
            />

            <Card>
              <CardHeader className="pb-2">
                <CardTitle as="h2" className="text-sm font-medium text-muted-foreground">
                  Open findings
                </CardTitle>
              </CardHeader>
              <CardContent>
                {(payload?.findings.total ?? 0) === 0 ? (
                  <p className="py-2 text-sm text-muted-foreground">
                    {payload?.score.security_score === null
                      ? 'Nothing measured yet.'
                      : 'No open findings.'}
                  </p>
                ) : (
                  <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
                    {SEVERITIES.map((severity) => (
                      <SeverityCount
                        key={severity}
                        severity={severity}
                        count={payload?.findings[severity] ?? 0}
                      />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* The technology stack. Every field is detection output, and an undetected field
                says "Not detected" rather than guessing — see the component. */}
            <TechnologyCard
              facts={{
                platform: website.data?.platform ?? null,
                httpsEnabled: website.data?.primary_url.startsWith('https://') ?? null,
              }}
            />
          </div>

          {payload?.category_scores.length ? (
            <CategoryCard categories={payload.category_scores} />
          ) : null}

          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="flex flex-col">
              <CardHeader className="flex-row items-start justify-between gap-4">
                <CardTitle as="h2">Open findings</CardTitle>
                <Link
                  href={`/findings?website_id=${websiteId}&is_open=true`}
                  className="shrink-0 text-xs underline underline-offset-4 hover:no-underline"
                >
                  View all
                </Link>
              </CardHeader>
              <CardContent className="flex-1">
                {(open.data?.data.length ?? 0) === 0 ? (
                  <EmptyState
                    compact
                    icon={ShieldCheck}
                    title={verified ? 'Nothing outstanding' : 'Not scanned yet'}
                    description={
                      verified
                        ? 'Every check that ran against this site passed.'
                        : 'Verify ownership to run the first scan.'
                    }
                  />
                ) : (
                  <FindingList label="Open findings for this website">
                    {(open.data?.data ?? []).slice(0, 6).map((finding) => (
                      <FindingCard key={finding.finding_id} finding={finding} />
                    ))}
                  </FindingList>
                )}
              </CardContent>
            </Card>

            <TimelineCard
              points={payload?.trend?.history ?? []}
              limit={8}
              total={payload?.trend?.total_scans_scored}
              href={`/websites/${websiteId}/timeline`}
              description="Every completed full scan of this website."
            />
          </div>

          {verified && website.data ? (
            <VerificationCard
              status={website.data.verification_status}
              verifiedAt={website.data.verified_at}
              websiteId={websiteId}
            />
          ) : null}
        </div>
      )}
    </>
  )
}
