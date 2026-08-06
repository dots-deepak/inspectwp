'use client'

import Link from 'next/link'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { BookOpen, ChevronRight, Search } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { SkeletonList } from '@/components/ui/skeleton'
import { SeverityBadge } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { catalog, knowledgeBase } from '@/services/api/resources'
import { STALE, queryKeys } from '@/services/api/queryKeys'
import { CATEGORY_LABELS } from '@/lib/severity'
import { cn } from '@/lib/utils'

/**
 * The Knowledge Base — docs/04_API/knowledge_base.md §8.
 *
 * THIS IS THE ONE PAGE IN THE APPLICATION THAT IS NOT ABOUT THE USER'S DATA. §60: the Knowledge
 * Base "is general security guidance, not customer data — what HSTS is and how to enable it on
 * Nginx belongs to the industry, not to one tenant." So it shows no scores, no findings, no
 * websites: it is the reference shelf, and mixing tenant data in would make a public resource
 * look private.
 *
 * COVERAGE IS SHOWN ALONGSIDE THE ARTICLES, from `/security-checks/categories`. A user reading
 * a list of 58 articles has no way to know whether that is the whole product; the category
 * counts say what InspectWP checks and how much of it currently runs. Categories with zero
 * runnable rules are shown as zero rather than hidden — the same choice the Score Engine makes
 * for an unassessed category.
 *
 * FILTERING IS CLIENT-SIDE HERE, AND THAT IS SAFE ONLY BECAUSE THE COLLECTION IS COMPLETE.
 * `GET /knowledge-base` is unpaginated by design — one article per rule, a closed set — so
 * filtering the loaded list filters everything. On `/findings` or `/websites` the same code
 * would filter one page and present it as the whole set, which is why those pages filter on the
 * server instead.
 *
 * THE `q` PARAMETER IS DELIBERATELY NOT USED. §8.5 scopes it to metadata and says full-text
 * search over article bodies "will arrive as a dedicated search endpoint rather than by
 * overloading `q`". A search box that silently searched titles only would promise more than it
 * does, so the label says what it matches.
 */
export default function KnowledgeBasePage() {
  const [term, setTerm] = useState('')
  const [category, setCategory] = useState('')

  const articles = useQuery({
    queryKey: queryKeys.knowledgeBase.list,
    queryFn: () => knowledgeBase.list(),
    staleTime: STALE.reference,
  })

  const categories = useQuery({
    queryKey: queryKeys.catalog.categories,
    queryFn: () => catalog.categories(),
    staleTime: STALE.reference,
  })

  // MEMOISED, BECAUSE `?? []` BUILDS A NEW ARRAY EVERY RENDER. Both `useMemo`s below take
  // `rows` as a dependency, so an unstable identity made each of them recompute on every
  // render — the memo was there and doing nothing.
  const rows = useMemo(() => articles.data ?? [], [articles.data])

  const filtered = useMemo(() => {
    const needle = term.trim().toLowerCase()
    return rows.filter((article) => {
      if (category && article.category !== category) return false
      if (!needle) return true
      return (
        article.title.toLowerCase().includes(needle) ||
        article.rule_id.toLowerCase().includes(needle) ||
        (article.short_description ?? '').toLowerCase().includes(needle)
      )
    })
  }, [rows, term, category])

  /** Categories that actually have articles, so the filter never offers an empty result. */
  const present = useMemo(() => {
    const counts = new Map<string, number>()
    for (const article of rows) {
      counts.set(article.category, (counts.get(article.category) ?? 0) + 1)
    }
    return counts
  }, [rows])

  return (
    <>
      <PageHeader
        title="Knowledge base"
        description="What each check looks for, why it matters, and how to fix it."
      />

      <div className="flex flex-col gap-6">
        {/* ── Coverage ────────────────────────────────────────────── */}
        {categories.data?.data.length ? (
          <Card>
            <CardContent className="pt-6">
              <h2 className="text-sm font-medium">What InspectWP checks</h2>
              <p className="mt-0.5 text-2xs text-muted-foreground">
                Counted from the live rule catalog, not maintained by hand.
              </p>
              <ul className="mt-4 grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
                {categories.data.data.map((row) => (
                  <li key={row.category} className="flex items-baseline justify-between gap-3">
                    <span className="min-w-0">
                      <span className="text-xs">{row.display_name}</span>
                      <span className="mt-0.5 block text-2xs leading-relaxed text-muted-foreground">
                        {row.description}
                      </span>
                    </span>
                    <span className="tabular shrink-0 text-xs text-muted-foreground">
                      {/* Runnable out of catalogued. Both numbers, because a category with
                       * rules that do not yet run is not the same as one with none. */}
                      {row.enabled_rule_count}/{row.rule_count}
                    </span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        ) : null}

        {/* ── Filters ─────────────────────────────────────────────── */}
        <div className="flex flex-col gap-3">
          <div className="relative sm:max-w-sm">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              value={term}
              onChange={(event) => setTerm(event.target.value)}
              placeholder="Search titles and rule ids"
              aria-label="Search the knowledge base by title or rule id"
              className="pl-8"
            />
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by category">
            <Button
              variant={category === '' ? 'secondary' : 'ghost'}
              size="sm"
              aria-pressed={category === ''}
              onClick={() => setCategory('')}
            >
              All
            </Button>
            {[...present.entries()].map(([value, count]) => (
              <Button
                key={value}
                variant={category === value ? 'secondary' : 'ghost'}
                size="sm"
                aria-pressed={category === value}
                onClick={() => setCategory(value)}
              >
                {CATEGORY_LABELS[value] ?? value}
                <span className="tabular text-muted-foreground">{count}</span>
              </Button>
            ))}
          </div>
        </div>

        {/* ── Articles ────────────────────────────────────────────── */}
        {articles.isLoading ? <SkeletonList rows={6} label="Loading articles" /> : null}

        {!articles.isLoading && rows.length === 0 ? (
          <EmptyState
            icon={BookOpen}
            title="No articles are published yet"
            description="Guidance is published alongside the rules it explains."
          />
        ) : null}

        {!articles.isLoading && rows.length > 0 && filtered.length === 0 ? (
          <EmptyState
            title="Nothing matches"
            description="Try a different term, or clear the category filter."
            action={
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setTerm('')
                  setCategory('')
                }}
              >
                Clear filters
              </Button>
            }
          />
        ) : null}

        {filtered.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {filtered.map((article) => (
              <li key={article.knowledge_base_id}>
                <Link
                  href={`/knowledge-base/${article.knowledge_base_id}`}
                  className={cn(
                    'group flex items-start gap-3 rounded-md border p-3',
                    'transition-colors duration-fast hover:bg-accent/40',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  )}
                >
                  <SeverityBadge severity={article.severity} className="mt-0.5 shrink-0" />

                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{article.title}</p>
                    {article.short_description ? (
                      <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                        {article.short_description}
                      </p>
                    ) : null}
                    <p className="mt-1.5 font-mono text-2xs text-muted-foreground">
                      {article.rule_id} · {article.knowledge_base_id} · v{article.version}
                    </p>
                  </div>

                  <ChevronRight
                    className="mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </>
  )
}
