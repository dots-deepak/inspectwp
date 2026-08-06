'use client'

import { Suspense } from 'react'

import Link from 'next/link'
import { useParams, useSearchParams } from 'next/navigation'
import { useQuery } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { SeverityBadge } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { knowledgeBase } from '@/services/api/resources'
import { STALE, queryKeys } from '@/services/api/queryKeys'
import { formatRelative } from '@/utils/format'

/**
 * One Knowledge Base article — docs/04_API/knowledge_base.md §7, §8.
 *
 * `?version=` PINS THE ARTICLE, AND THAT IS WHY THIS PAGE MATTERS. §74: findings store both
 * `knowledge_base_id` and `knowledge_base_version` so "historical findings keep referencing the
 * version used when they were detected", and "an API that could only return the current version
 * would break every historical report the moment an article was revised." A finding detected in
 * June links here with its version, and gets the guidance it was actually detected against.
 *
 * READING AN OLD VERSION SAYS SO, LOUDLY. §559: seeing `is_current_version: false` raises the
 * question "is the newer version a wording improvement or a substantive change to the
 * remediation — the difference between ignoring it and acting on it". The banner cannot answer
 * that yet (no `change_summary` is recorded), so it says what it knows and offers the link
 * rather than implying the difference is cosmetic.
 *
 * `steps` MAY BE EMPTY AND THE PAGE HANDLES IT AS NORMAL. The API parses an authored numbered
 * list and publishes prose whole — 19 of 58 articles are lists, the rest prose. So `summary` is
 * always rendered and `steps` only when present, rather than treating prose as missing content.
 *
 * NO SEVERITY-COLOURED HEADINGS. The badge carries the severity and nothing else on the page
 * does, per DESIGN_SYSTEM.md §4.6 — an article about a Critical issue is not a red page.
 */
function ArticlePageContent() {
  const params = useParams<{ kbId: string }>()
  const search = useSearchParams()
  const kbId = params.kbId
  const version = search.get('version')

  const article = useQuery({
    queryKey: [...queryKeys.knowledgeBase.detail(kbId), version ?? 'current'],
    queryFn: () => (version ? knowledgeBase.version(kbId, version) : knowledgeBase.get(kbId)),
    // A pinned version cannot change (§8.4 makes a revision a new version); the current one can.
    staleTime: version ? STALE.immutable : STALE.reference,
    retry: false,
  })

  const data = article.data

  if (article.isLoading) {
    return (
      <>
        <PageHeader title="Knowledge base" />
        <SkeletonCard />
      </>
    )
  }

  if (article.isError || !data) {
    return (
      <>
        <PageHeader
          breadcrumbs={[{ label: 'Knowledge base', href: '/knowledge-base' }]}
          title="Article not found"
        />
        <EmptyState
          title="No published article with that identifier"
          description="It may not be published yet, or the identifier may be wrong."
          action={
            <Button asChild size="sm" variant="outline">
              <Link href="/knowledge-base">Back to the knowledge base</Link>
            </Button>
          }
        />
      </>
    )
  }

  const remediation = data.remediation

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Knowledge base', href: '/knowledge-base' },
          { label: data.rule_id },
        ]}
        title={data.title}
        description={data.short_description ?? undefined}
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="flex flex-col gap-6 lg:col-span-2">
          {!data.is_current_version ? (
            <Alert variant="warning">
              <AlertTitle>You are reading version {data.version}</AlertTitle>
              <AlertDescription>
                Version {data.current_version} is current. What changed between them is not
                recorded, so it is worth reading the current one before acting on this.
              </AlertDescription>
              <div className="mt-3">
                <Button asChild size="sm" variant="outline">
                  <Link href={`/knowledge-base/${data.knowledge_base_id}`}>
                    Read version {data.current_version}
                  </Link>
                </Button>
              </div>
            </Alert>
          ) : null}

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                What this is
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <Prose text={data.summary} />
              <div className="border-t pt-4">
                <h3 className="text-xs font-medium">In detail</h3>
                <Prose text={data.technical_explanation} className="mt-2" />
              </div>
              {data.common_causes.length > 0 ? (
                <div className="border-t pt-4">
                  <h3 className="text-xs font-medium">Why it happens</h3>
                  <ul className="mt-2 flex flex-col gap-1.5">
                    {data.common_causes.map((cause, index) => (
                      <li key={index} className="text-xs leading-relaxed text-muted-foreground">
                        {cause}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                Why it matters
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              {(
                [
                  ['To the business', data.business_impact],
                  ['Technically', data.technical_impact],
                  ['To visitors', data.user_impact],
                  ['For compliance', data.compliance_impact],
                ] as const
              )
                .filter(([, value]) => Boolean(value))
                .map(([label, value]) => (
                  <div key={label}>
                    <h3 className="text-2xs uppercase tracking-wide text-muted-foreground">
                      {label}
                    </h3>
                    <Prose text={value ?? ''} className="mt-1" />
                  </div>
                ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                How to fix it
              </CardTitle>
              {remediation.difficulty || remediation.estimated_fix_time ? (
                <p className="text-2xs text-muted-foreground">
                  {[remediation.difficulty, remediation.estimated_fix_time]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              ) : null}
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <Prose text={remediation.summary} />

              {remediation.steps.length > 0 ? (
                <ol className="flex flex-col gap-3 border-t pt-4">
                  {remediation.steps.map((step, index) => (
                    <li key={index} className="flex gap-3">
                      <span className="tabular mt-px shrink-0 text-2xs text-muted-foreground">
                        {index + 1}.
                      </span>
                      <Prose text={step} />
                    </li>
                  ))}
                </ol>
              ) : null}

              {remediation.best_practice ? (
                <CardSection>
                  <h3 className="text-2xs uppercase tracking-wide text-muted-foreground">
                    Worth knowing
                  </h3>
                  <Prose text={remediation.best_practice} className="mt-1" />
                </CardSection>
              ) : null}

              {remediation.common_mistakes.length > 0 ? (
                <div className="border-t pt-4">
                  <h3 className="text-xs font-medium">Common mistakes</h3>
                  <ul className="mt-2 flex flex-col gap-1.5">
                    {remediation.common_mistakes.map((mistake, index) => (
                      <li key={index} className="text-xs leading-relaxed text-muted-foreground">
                        {mistake}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {remediation.hosting_guides.length > 0 ? (
                <div className="flex flex-col gap-2 border-t pt-4">
                  <h3 className="text-xs font-medium">On your platform</h3>
                  {remediation.hosting_guides.map((guide) => (
                    <CardSection key={guide.environment}>
                      <p className="text-xs font-medium">{guide.environment}</p>
                      <Prose text={guide.instructions} className="mt-1" />
                      {guide.example ? (
                        <pre className="mt-2 overflow-x-auto rounded border bg-background p-2 font-mono text-2xs">
                          <code>{guide.example}</code>
                        </pre>
                      ) : null}
                    </CardSection>
                  ))}
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                Confirming the fix
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <Prose text={data.verification.summary} />
              {data.verification.steps.length > 0 ? (
                <ol className="flex flex-col gap-2">
                  {data.verification.steps.map((step, index) => (
                    <li key={index} className="flex gap-3">
                      <span className="tabular mt-px shrink-0 text-2xs text-muted-foreground">
                        {index + 1}.
                      </span>
                      <Prose text={step} />
                    </li>
                  ))}
                </ol>
              ) : null}
            </CardContent>
          </Card>
        </div>

        {/* ── Sidebar ─────────────────────────────────────────────── */}
        <div className="flex flex-col gap-4">
          <Card>
            <CardContent className="flex flex-col gap-3 pt-6">
              <div className="flex items-center justify-between gap-3">
                <span className="text-2xs uppercase tracking-wide text-muted-foreground">
                  Severity
                </span>
                <SeverityBadge severity={data.severity} />
              </div>

              {(
                [
                  ['Rule', data.rule_id],
                  ['Article', data.knowledge_base_id],
                  ['Version', data.version],
                  ['CVSS', data.cvss_score !== null ? String(data.cvss_score) : null],
                  ['OWASP', data.owasp_category],
                  ['CWE', data.cwe_id],
                ] as const
              )
                .filter(([, value]) => Boolean(value))
                .map(([label, value]) => (
                  <div key={label} className="flex items-baseline justify-between gap-3">
                    <span className="text-2xs uppercase tracking-wide text-muted-foreground">
                      {label}
                    </span>
                    <span className="truncate font-mono text-2xs">{value}</span>
                  </div>
                ))}

              {data.published_at ? (
                <p className="border-t pt-3 text-2xs text-muted-foreground">
                  Published {formatRelative(data.published_at)}
                </p>
              ) : null}
            </CardContent>
          </Card>

          {data.references.length > 0 ? (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle as="h2" className="text-base">
                  Sources
                </CardTitle>
                <p className="text-2xs text-muted-foreground">
                  Official documentation only — never a blog where a standard exists.
                </p>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-col gap-2">
                  {data.references.map((reference) => (
                    <li key={reference.url}>
                      <a
                        href={reference.url}
                        target="_blank"
                        // `noreferrer` as well as `noopener`: the target should not learn which
                        // page in a security tool the reader came from.
                        rel="noopener noreferrer"
                        className="group flex items-start gap-2 text-2xs underline underline-offset-2 hover:no-underline"
                      >
                        <span className="min-w-0 flex-1 break-all">{reference.title}</span>
                        <ExternalLink className="mt-px size-3 shrink-0" aria-hidden="true" />
                      </a>
                      <span className="text-2xs text-muted-foreground">{reference.source}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  )
}

/**
 * Authored prose, rendered as paragraphs.
 *
 * NOT MARKDOWN, AND NOT `dangerouslySetInnerHTML`. The API returns plain text; treating it as
 * HTML would make every article body a stored-XSS vector for whoever writes the next one, and
 * `OUTPUT_ENCODING.md` §7 puts escaping at the point of output — which is what React's default
 * text rendering already does. Blank lines become paragraph breaks, indentation becomes a code
 * block, and nothing else is interpreted.
 */
function Prose({ text, className }: { text: string; className?: string }) {
  const blocks = text.split(/\n\s*\n/).filter((block) => block.trim().length > 0)

  return (
    <div className={className}>
      {blocks.map((block, index) => {
        const indented = /^[ \t]{4,}/.test(block)
        if (indented) {
          return (
            <pre
              key={index}
              className="mt-2 overflow-x-auto rounded border bg-subtle p-2 font-mono text-2xs"
            >
              <code>{block.replace(/^[ \t]{4,}/gm, '')}</code>
            </pre>
          )
        }
        return (
          <p key={index} className="mt-2 text-xs leading-relaxed first:mt-0">
            {block}
          </p>
        )
      })}
    </div>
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
export default function ArticlePage() {
  return (
    <Suspense fallback={<SkeletonRegion label="Loading article" className="flex flex-col gap-4"><SkeletonCard /></SkeletonRegion>}>
      <ArticlePageContent />
    </Suspense>
  )
}
