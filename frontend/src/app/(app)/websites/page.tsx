'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { Globe, Plus, Search, ShieldAlert } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { SkeletonList } from '@/components/ui/skeleton'
import { WebsiteRow } from '@/app/(app)/projects/[projectId]/website-row'
import { PageHeader } from '@/layouts/app-shell'
import { websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { cn } from '@/lib/utils'

/**
 * Every website, across every project — docs/04_API/websites.md §4.
 *
 * WHY THIS PAGE EXISTS SEPARATELY FROM `/projects`. Projects answer "how is this client
 * doing"; this answers "which of my sites needs attention", which is the question someone
 * opens the product to ask. Making them navigate a project to reach a site they already know
 * the name of is a directory tree pretending to be a workflow.
 *
 * UNVERIFIED SITES ARE SURFACED, NOT BURIED. A site that cannot be scanned produces no
 * findings and therefore no score, so a list sorted by risk would put it last — exactly
 * backwards, because it is the one the user must act on before the product can help at all.
 * The counter at the top names them.
 *
 * CURSOR PAGINATION WITH AN EXPLICIT BUTTON, NOT INFINITE SCROLL. `PAGINATION.md` §3: a cursor
 * "does not degrade with depth". The button is a deliberate choice on top of that — infinite
 * scroll makes the page footer unreachable and, on a list a user is auditing, hides how much is
 * left. `has_more` is the only signal used; a total count is `null` when counting is expensive.
 *
 * SEARCH IS SERVER-SIDE, ON A DEBOUNCE-FREE SUBMIT. Filtering the loaded page client-side would
 * search one page and report the result as the whole set — the failure `FILTERING_AND_SORTING.md`
 * §3.4 warns about: "a client that believes it requested severity=critical and receives every
 * finding may report a filtered view that is not filtered."
 */
export default function WebsitesPage() {
  const [term, setTerm] = useState('')
  const [query, setQuery] = useState('')

  const list = useInfiniteQuery({
    queryKey: queryKeys.websites.list({ q: query || undefined }),
    queryFn: ({ pageParam }) =>
      websites.list({ limit: 25, cursor: pageParam, q: query || undefined }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) =>
      last.pagination.has_more ? (last.pagination.next_cursor ?? undefined) : undefined,
  })

  const rows = list.data?.pages.flatMap((page) => page.data) ?? []
  const unverified = rows.filter((row) => row.verification_status !== 'verified').length

  return (
    <>
      <PageHeader
        title="Websites"
        description={
          rows.length > 0
            ? `${rows.length === 1 ? '1 website' : `${rows.length} websites`}${
                list.hasNextPage ? ' so far' : ''
              }`
            : undefined
        }
        actions={
          <Button asChild size="sm">
            <Link href="/websites/new">
              <Plus aria-hidden="true" />
              Add website
            </Link>
          </Button>
        }
      />

      <div className="flex flex-col gap-4">
        <form
          onSubmit={(event) => {
            event.preventDefault()
            setQuery(term.trim())
          }}
          className="flex gap-2"
          role="search"
        >
          <div className="relative flex-1 sm:max-w-sm">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              value={term}
              onChange={(event) => setTerm(event.target.value)}
              placeholder="Search by domain or name"
              aria-label="Search websites"
              className="pl-8"
            />
          </div>
          <Button type="submit" variant="outline" size="sm">
            Search
          </Button>
          {query ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setTerm('')
                setQuery('')
              }}
            >
              Clear
            </Button>
          ) : null}
        </form>

        {unverified > 0 ? (
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4">
              <p className="flex items-center gap-2 text-xs text-muted-foreground">
                <ShieldAlert className="size-4 shrink-0" aria-hidden="true" />
                {unverified === 1
                  ? '1 website is not verified yet and cannot be scanned.'
                  : `${unverified} websites are not verified yet and cannot be scanned.`}
              </p>
            </CardContent>
          </Card>
        ) : null}

        {list.isLoading ? <SkeletonList rows={4} label="Loading websites" /> : null}

        {!list.isLoading && rows.length === 0 ? (
          <EmptyState
            icon={Globe}
            title={query ? 'No websites match that search' : 'No websites yet'}
            description={
              query
                ? 'Try a different domain or clear the search.'
                : 'Add the first site you want to keep an eye on.'
            }
            action={
              query ? (
                <Button variant="outline" size="sm" onClick={() => { setTerm(''); setQuery('') }}>
                  Clear search
                </Button>
              ) : (
                <Button asChild size="sm">
                  <Link href="/websites/new">Add website</Link>
                </Button>
              )
            }
          />
        ) : null}

        {rows.length > 0 ? (
          <ul className={cn('flex flex-col gap-2')}>
            {rows.map((website) => (
              <WebsiteRow key={website.website_id} website={website} />
            ))}
          </ul>
        ) : null}

        {list.hasNextPage ? (
          <div className="flex justify-center pt-2">
            <Button
              variant="outline"
              size="sm"
              loading={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              Load more
            </Button>
          </div>
        ) : null}
      </div>
    </>
  )
}
