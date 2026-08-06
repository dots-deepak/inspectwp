'use client'

import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { Suspense, useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { Field, Input } from '@/components/ui/input'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { PageHeader } from '@/layouts/app-shell'
import { projects, websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { messageFor } from '@/services/api/errors'
import { cn } from '@/lib/utils'

/**
 * Add a website — docs/04_API/websites.md §5.
 *
 * THE PAGE SAYS UP FRONT THAT VERIFICATION COMES NEXT, because it does and because a user who
 * expects a scan to start is about to be confused. §8.1: "Verification is not a licensing
 * formality. Without it, InspectWP would scan any URL on request." Adding a site and then
 * discovering a second required step feels like a bait; saying so first makes it a sequence.
 *
 * A PROJECT MUST BE CHOSEN, AND THE CHOICE IS PRESENTED AS A LIST, NOT A `<select>`.
 * There are usually two or three projects, and a radio list shows all of them at once with
 * their website counts — enough context to pick correctly. A `select` hides the options behind
 * a click and gives a keyboard user a worse time for no gain at this size.
 *
 * WITH NO PROJECTS THERE IS NOTHING TO CHOOSE, so the page becomes a signpost to
 * `/projects/new` rather than a form with one disabled field. A required empty dropdown is the
 * least helpful way to say "do something else first".
 *
 * `?project=` PRE-SELECTS, so arriving from inside a project keeps the context the user was
 * already in — `ROUTING.md`'s deep-link expectation.
 */

const schema = z.object({
  project_id: z.string().min(1, 'Choose a project.'),
  website_name: z
    .string()
    .trim()
    .min(1, 'A name is required.')
    .max(120, 'Keep it under 120 characters.'),
  primary_url: z
    .string()
    .trim()
    .min(1, 'A URL is required.')
    // HTTPS is not required HERE. A site served over plain HTTP is exactly the kind this
    // product exists to report on, and refusing to add it would hide the finding rather than
    // raise it. `websites.md` §5.3 normalises the URL server-side.
    .refine((value) => /^https?:\/\/.+/i.test(value), 'Start with http:// or https://'),
})

type Values = z.infer<typeof schema>

function NewWebsitePageContent() {
  const router = useRouter()
  const params = useSearchParams()
  const queryClient = useQueryClient()
  const [failure, setFailure] = useState<string | null>(null)

  const projectList = useQuery({
    queryKey: queryKeys.projects.list({ limit: 100 }),
    queryFn: () => projects.list({ limit: 100 }),
  })

  const options = projectList.data?.data ?? []
  const preselected = params.get('project') ?? ''

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { project_id: preselected, website_name: '', primary_url: '' },
  })

  const create = useMutation({
    mutationFn: (values: Values) => websites.create(values),
    onSuccess: (website) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.websites.all })
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects.all })
      // Straight to verification: it is the next required step, and the user is here now.
      router.replace(`/websites/${website.website_id}/verify`)
    },
    onError: (cause) => setFailure(messageFor(cause)),
  })

  const selected = form.watch('project_id')

  if (projectList.isLoading) {
    return (
      <>
        <PageHeader title="Add website" />
        <div className="max-w-xl">
          <SkeletonCard />
        </div>
      </>
    )
  }

  if (options.length === 0) {
    return (
      <>
        <PageHeader
          breadcrumbs={[{ label: 'Dashboard', href: '/dashboard' }, { label: 'Add website' }]}
          title="Add website"
        />
        <EmptyState
          title="Create a project first"
          description="Every website belongs to a project, and you do not have one yet."
          action={
            <Button asChild size="sm">
              <Link href="/projects/new">New project</Link>
            </Button>
          }
        />
      </>
    )
  }

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Websites', href: '/websites' },
          { label: 'Add' },
        ]}
        title="Add website"
        description="You will be asked to prove you control it before the first scan runs."
      />

      <form
        onSubmit={form.handleSubmit((values) => {
          setFailure(null)
          create.mutate(values)
        })}
        className="max-w-xl"
      >
        <Card>
          <CardContent className="flex flex-col gap-5 pt-6">
            {failure ? (
              <Alert variant="destructive" role="alert">
                <AlertDescription className="text-xs">{failure}</AlertDescription>
              </Alert>
            ) : null}

            <fieldset className="flex flex-col gap-1.5">
              <legend className="text-xs font-medium">Project</legend>
              <ul className="mt-1 flex flex-col gap-1.5">
                {options.map((project) => (
                  <li key={project.project_id}>
                    <label
                      className={cn(
                        'flex cursor-pointer items-center justify-between gap-3 rounded-md border p-3',
                        'transition-colors duration-fast hover:bg-accent/50',
                        'focus-within:ring-2 focus-within:ring-ring',
                        selected === project.project_id && 'bg-accent',
                      )}
                    >
                      <span className="flex items-center gap-2.5">
                        <input
                          type="radio"
                          value={project.project_id}
                          {...form.register('project_id')}
                          className="size-3.5 accent-[hsl(var(--foreground))]"
                        />
                        <span className="text-sm">{project.project_name}</span>
                      </span>
                      <span className="text-2xs text-muted-foreground">
                        {project.website_count === 1
                          ? '1 website'
                          : `${project.website_count} websites`}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
              {form.formState.errors.project_id ? (
                <p role="alert" className="text-xs text-destructive">
                  {form.formState.errors.project_id.message}
                </p>
              ) : null}
            </fieldset>

            <Field
              label="Website name"
              required
              hint="How it appears in your lists."
              error={form.formState.errors.website_name?.message}
            >
              {(props) => (
                <Input
                  {...props}
                  {...form.register('website_name')}
                  autoComplete="off"
                  placeholder="Acme marketing site"
                />
              )}
            </Field>

            <Field
              label="Primary URL"
              required
              hint="The homepage. Include the scheme — http:// is fine, and worth knowing about."
              error={form.formState.errors.primary_url?.message}
            >
              {(props) => (
                <Input
                  {...props}
                  {...form.register('primary_url')}
                  inputMode="url"
                  autoComplete="url"
                  placeholder="https://example.com"
                />
              )}
            </Field>

            <Alert>
              <AlertTitle>Verification comes next</AlertTitle>
              <AlertDescription>
                InspectWP only scans sites you can prove you control — otherwise it would be a
                way to point traffic at other people&apos;s servers. You can verify with a meta
                tag, a file, or a DNS record.
              </AlertDescription>
            </Alert>
          </CardContent>

          <CardFooter className="justify-end gap-2">
            <Button asChild variant="ghost" size="sm" type="button">
              <Link href="/websites">Cancel</Link>
            </Button>
            <Button type="submit" size="sm" loading={create.isPending}>
              Add website
            </Button>
          </CardFooter>
        </Card>
      </form>
    </>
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
export default function NewWebsitePage() {
  return (
    <Suspense fallback={<SkeletonRegion label="Loading form" className="flex flex-col gap-4"><SkeletonCard /></SkeletonRegion>}>
      <NewWebsitePageContent />
    </Suspense>
  )
}
