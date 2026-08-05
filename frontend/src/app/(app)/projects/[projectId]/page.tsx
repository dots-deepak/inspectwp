'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { Globe, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { SecurityScoreCard } from '@/components/security/security-score-card'
import { SeverityCount } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { SEVERITIES } from '@/lib/severity'
import { projects, websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { WebsiteRow } from './website-row'

/**
 * Project detail — the brief's four cards, plus the websites inside.
 *
 * THE GRADE DISTRIBUTION IS A LIST, NOT A PIE CHART. DASHBOARD.md §4.3 rules out a radar chart
 * for being "impressive and unreadable", and the same applies here: eight bands with small counts
 * are read faster as labelled rows than as wedges.
 */
export default function ProjectDetailPage() {
  const params = useParams<{ projectId: string }>()
  const projectId = params.projectId

  const project = useQuery({
    queryKey: queryKeys.projects.detail(projectId),
    queryFn: () => projects.get(projectId),
  })

  const score = useQuery({
    queryKey: queryKeys.projects.score(projectId),
    queryFn: () => projects.score(projectId),
  })

  const sites = useQuery({
    queryKey: queryKeys.websites.list({ project_id: projectId }),
    queryFn: () => websites.list({ project_id: projectId, limit: 50 }),
  })

  const rows = sites.data?.data ?? []
  const security = score.data?.security
  const findings = score.data?.findings

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Projects', href: '/projects' },
          { label: project.data?.project_name ?? 'Project' },
        ]}
        title={project.data?.project_name ?? 'Project'}
        description={project.data?.description ?? undefined}
        actions={
          <Button asChild size="sm">
            <Link href={`/websites/new?project=${projectId}`}>
              <Plus aria-hidden="true" />
              Add website
            </Link>
          </Button>
        }
      />

      {score.isLoading ? (
        <SkeletonRegion label="Loading project" className="grid gap-4 lg:grid-cols-3">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </SkeletonRegion>
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid gap-4 lg:grid-cols-3">
            <SecurityScoreCard
              title="Average score"
              score={security?.average_security_score ?? null}
              grade={security?.average_grade ?? null}
              gradeLabel={security?.grade_label ?? null}
              scale={security?.scale ?? null}
              caption={
                score.data
                  ? `Unweighted across ${score.data.websites.scored} scanned of ${score.data.websites.total} website${score.data.websites.total === 1 ? '' : 's'}.`
                  : undefined
              }
            />

            <Card>
              <CardHeader className="pb-2">
                <CardTitle as="h2" className="text-sm font-medium text-muted-foreground">
                  Open findings
                </CardTitle>
              </CardHeader>
              <CardContent>
                {(findings?.total ?? 0) === 0 ? (
                  <p className="py-2 text-sm text-muted-foreground">
                    No open findings across this project.
                  </p>
                ) : (
                  <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
                    {SEVERITIES.map((severity) => (
                      <SeverityCount
                        key={severity}
                        severity={severity}
                        count={findings?.[severity] ?? 0}
                      />
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle as="h2" className="text-sm font-medium text-muted-foreground">
                  Score range
                </CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="flex flex-col gap-2 text-sm">
                  <div className="flex items-baseline justify-between gap-2">
                    <dt className="text-muted-foreground">Highest</dt>
                    <dd className="tabular font-semibold">
                      {security?.highest_security_score ?? '—'}
                    </dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-2">
                    <dt className="text-muted-foreground">Lowest</dt>
                    <dd className="tabular font-semibold">
                      {security?.lowest_security_score ?? '—'}
                    </dd>
                  </div>
                  <div className="flex items-baseline justify-between gap-2 border-t pt-2">
                    <dt className="text-muted-foreground">Not yet scanned</dt>
                    <dd className="tabular">{score.data?.websites.never_scanned ?? 0}</dd>
                  </div>
                </dl>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Websites</CardTitle>
              <p className="text-xs text-muted-foreground">
                Worst score first, so the site needing attention is at the top.
              </p>
            </CardHeader>
            <CardContent>
              {sites.isLoading ? (
                <SkeletonCard />
              ) : rows.length === 0 ? (
                <EmptyState
                  compact
                  icon={Globe}
                  title="No websites in this project"
                  action={
                    <Button asChild size="sm">
                      <Link href={`/websites/new?project=${projectId}`}>Add website</Link>
                    </Button>
                  }
                />
              ) : (
                <ul className="flex flex-col gap-2">
                  {/* Worst first — DASHBOARD.md §7.2 applies the same ordering to "needs
                      attention", and §7.3 promotes unverified and unscanned sites, because a
                      site that cannot be scanned is the most urgent thing on the page. */}
                  {[...rows]
                    .sort((a, b) => {
                      const aBlocked = a.verification_status !== 'verified' ? 0 : 1
                      const bBlocked = b.verification_status !== 'verified' ? 0 : 1
                      if (aBlocked !== bBlocked) return aBlocked - bBlocked
                      const aScore = a.latest_security_score
                      const bScore = b.latest_security_score
                      if (aScore === null && bScore === null) return 0
                      if (aScore === null) return -1
                      if (bScore === null) return 1
                      return aScore - bScore
                    })
                    .map((website) => (
                      <WebsiteRow key={website.website_id} website={website} />
                    ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  )
}
