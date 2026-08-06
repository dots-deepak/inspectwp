'use client'

import Link from 'next/link'
import { useQueries, useQuery } from '@tanstack/react-query'
import { ChevronRight, FolderOpen, FolderPlus, Globe } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { RiskBadge } from '@/components/security/risk-badge'
import { PageHeader } from '@/layouts/app-shell'
import { projects } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { NOT_SCANNED, formatCount } from '@/utils/format'
import { cn } from '@/lib/utils'
import type { ProjectScorePayload } from '@/types/api'

/**
 * Projects — the portfolio index.
 *
 * THE FOUR CARDS THE BRIEF ASKS FOR — website count, average score, critical findings, recent
 * scan — come from `/projects/{id}/score`, which is the Security Score Engine's portfolio
 * aggregate. `/projects/{id}/summary` was never built (a Step 6 carried-forward item), and
 * README.md §3.1 forbids assembling its payload from several client calls.
 *
 * `average_security_score` IS UNWEIGHTED AND THE CARD SAYS SO — `projects.md` §9.5: "Weighting
 * by traffic or importance would require data InspectWP does not have, and an invented weighting
 * would misrepresent risk."
 *
 * NEVER-SCANNED WEBSITES ARE EXCLUDED AND COUNTED SEPARATELY, per §9.5: including them as zero
 * "would show a portfolio as critically insecure when it is merely incompletely onboarded".
 */
export default function ProjectsPage() {
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.projects.list(),
    queryFn: () => projects.list({ limit: 50 }),
  })

  const rows = data?.data ?? []

  const scoreQueries = useQueries({
    queries: rows.map((project) => ({
      queryKey: queryKeys.projects.score(project.project_id),
      queryFn: () => projects.score(project.project_id),
    })),
  })

  return (
    <>
      <PageHeader
        title="Projects"
        description="Group websites by client, environment, or however you work."
        actions={
          <Button asChild size="sm">
            <Link href="/projects/new">
              <FolderPlus aria-hidden="true" />
              New project
            </Link>
          </Button>
        }
      />

      {isLoading ? (
        <SkeletonRegion label="Loading projects" className="grid gap-4 lg:grid-cols-2">
          <SkeletonCard />
          <SkeletonCard />
        </SkeletonRegion>
      ) : rows.length === 0 ? (
        <Card>
          <CardContent className="pt-6">
            <EmptyState
              icon={FolderOpen}
              title="No projects yet"
              description="A project holds the websites you audit together. Most people start with one."
              action={
                <Button asChild>
                  <Link href="/projects/new">
                    <FolderPlus aria-hidden="true" />
                    New project
                  </Link>
                </Button>
              }
            />
          </CardContent>
        </Card>
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {rows.map((project, index) => (
            <li key={project.project_id}>
              <ProjectCard
                name={project.project_name}
                description={project.description}
                websiteCount={project.website_count}
                href={`/projects/${project.project_id}`}
                score={scoreQueries[index]?.data}
                loading={scoreQueries[index]?.isPending ?? true}
              />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function ProjectCard({
  name,
  description,
  websiteCount,
  href,
  score,
  loading,
}: {
  name: string
  description: string | null
  websiteCount: number
  href: string
  score: ProjectScorePayload | undefined
  /**
   * Whether this card's score is still loading.
   *
   * WITHOUT IT THE CARD STATED SOMETHING FALSE. The score arrives from a
   * per-project query that resolves after the list, so `score` is `undefined` for
   * the first second or two — and the fallbacks below turned that into "Not yet
   * scanned" and "0 critical". A project with twelve criticals therefore showed
   * zero, confidently, until its query landed.
   *
   * That is the same mistake as reporting an unprobed path as absent: an absence
   * of data rendered as a measurement of zero. A placeholder says "not known
   * yet", which is what is true.
   */
  loading: boolean
}) {
  const average = score?.security.average_security_score ?? null
  const critical = score?.findings.critical ?? 0
  const high = score?.findings.high ?? 0

  return (
    <Link
      href={href}
      className={cn(
        'group flex h-full flex-col gap-4 rounded-lg border bg-card p-6',
        'transition-colors duration-fast hover:bg-accent/30',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-medium leading-tight">{name}</h2>
          {description ? (
            <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{description}</p>
          ) : null}
        </div>
        <ChevronRight
          className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5"
          aria-hidden="true"
        />
      </div>

      {/* The four figures. Neutral throughout — a score is not a severity. */}
      <dl
        className="grid grid-cols-2 gap-4 border-t pt-4 sm:grid-cols-4"
        aria-busy={loading || undefined}
      >
        <Metric label="Websites" value={formatCount(websiteCount)} icon={Globe} />
        <Metric
          label="Average score"
          value={average === null ? NOT_SCANNED : String(average)}
          muted={average === null}
          hint={average !== null ? 'Unweighted' : undefined}
          loading={loading}
        />
        <Metric
          label="Critical"
          value={formatCount(critical)}
          // The number is neutral; what carries risk is the severity badge, and a count of
          // zero must not be styled as a success.
          muted={critical === 0}
          loading={loading}
        />
        <Metric label="High" value={formatCount(high)} muted={high === 0} loading={loading} />
      </dl>

      {loading ? (
        <div className="mt-auto h-5 w-24 animate-pulse rounded-full bg-muted" aria-hidden="true" />
      ) : score?.security.risk_level ? (
        <div className="mt-auto flex items-center gap-2">
          <RiskBadge riskLevel={score.security.risk_level} size="sm" />
          {score.websites.never_scanned > 0 ? (
            <span className="text-2xs text-muted-foreground">
              {score.websites.never_scanned} not yet scanned
            </span>
          ) : null}
        </div>
      ) : null}
    </Link>
  )
}

function Metric({
  label,
  value,
  icon: Icon,
  muted,
  hint,
  loading,
}: {
  label: string
  value: string
  icon?: typeof Globe
  muted?: boolean
  hint?: string
  loading?: boolean
}) {
  return (
    <div>
      {/* The LABEL is rendered while loading and the VALUE is not. A label is a
       * property of the card; a value is a measurement, and there is no
       * measurement yet. Keeping the label also stops the grid reflowing when the
       * numbers arrive. */}
      <dt className="flex items-center gap-1 text-2xs uppercase tracking-wide text-muted-foreground">
        {Icon ? <Icon className="size-3" aria-hidden="true" /> : null}
        {label}
      </dt>
      {loading ? (
        <dd className="mt-1">
          {/* Sized to the line it replaces, so nothing moves when the real figure
           * lands. `aria-hidden` because the region already announces itself as
           * busy — a screen reader should not read a decorative bar. */}
          <span
            className="block h-[1.125rem] w-12 animate-pulse rounded bg-muted"
            aria-hidden="true"
          />
        </dd>
      ) : (
        <dd
          className={cn(
            'tabular mt-1 text-lg font-semibold leading-none',
            muted && 'text-sm font-normal text-muted-foreground',
          )}
        >
          {value}
        </dd>
      )}
      {hint && !loading ? (
        <p className="mt-0.5 text-2xs text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  )
}
