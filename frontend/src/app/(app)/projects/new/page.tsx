'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/input'
import { PageHeader } from '@/layouts/app-shell'
import { projects } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { messageFor } from '@/services/api/errors'

/**
 * Create a project — docs/04_API/projects.md §5.
 *
 * WHY A PROJECT EXISTS AT ALL, SAID ON THE PAGE. A user arriving here from an empty dashboard
 * does not know why they must create a container before adding a website. `projects.md` §3: a
 * project is the ownership boundary — every website belongs to one, and every authorization
 * check resolves through it. So the page explains it in one sentence instead of presenting an
 * unexplained required step.
 *
 * TWO FIELDS, ONE REQUIRED. `project_name` is the only thing the API needs. A form that also
 * asked for a slug, a colour and a client reference would be a longer road to the same place —
 * and `projects.md` §5.2 generates the slug server-side precisely so the client does not.
 *
 * ON SUCCESS IT NAVIGATES INTO THE PROJECT, not back to the list. The user's next act is
 * adding a website, which lives there.
 */

const schema = z.object({
  project_name: z
    .string()
    .trim()
    .min(1, 'A name is required.')
    .max(120, 'Keep it under 120 characters.'),
  description: z.string().trim().max(500, 'Keep it under 500 characters.').optional(),
})

type Values = z.infer<typeof schema>

export default function NewProjectPage() {
  const router = useRouter()
  const queryClient = useQueryClient()
  const [failure, setFailure] = useState<string | null>(null)

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { project_name: '', description: '' },
  })

  const create = useMutation({
    mutationFn: (values: Values) =>
      projects.create({
        project_name: values.project_name,
        // An empty string is not a description. Sending one would store a value the user did
        // not write, and `null` is what "not provided" means in the API.
        description: values.description ? values.description : undefined,
      }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.projects.all })
      router.replace(`/projects/${project.project_id}`)
    },
    onError: (cause) => setFailure(messageFor(cause)),
  })

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Projects', href: '/projects' },
          { label: 'New' },
        ]}
        title="New project"
        description="A project groups websites and owns them. Every website belongs to exactly one."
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

            <Field
              label="Project name"
              required
              hint="How you will recognise it in a list. A client name, or an environment."
              error={form.formState.errors.project_name?.message}
            >
              {(props) => (
                <Input
                  {...props}
                  {...form.register('project_name')}
                  autoFocus
                  autoComplete="off"
                  placeholder="Acme Corporation"
                />
              )}
            </Field>

            <Field
              label="Description"
              hint="Optional. Useful when someone else inherits the account."
              error={form.formState.errors.description?.message}
            >
              {(props) => (
                <Input {...props} {...form.register('description')} autoComplete="off" />
              )}
            </Field>
          </CardContent>

          <CardFooter className="justify-end gap-2">
            <Button asChild variant="ghost" size="sm" type="button">
              <Link href="/projects">Cancel</Link>
            </Button>
            <Button type="submit" size="sm" loading={create.isPending}>
              Create project
            </Button>
          </CardFooter>
        </Card>
      </form>
    </>
  )
}
