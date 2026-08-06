'use client'

import Link from 'next/link'
import { useParams, useRouter } from 'next/navigation'
import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardFooter, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { Field } from '@/components/ui/input'
import { SkeletonCard } from '@/components/ui/skeleton'
import { ConfidenceIndicator } from '@/components/security/confidence-indicator'
import { SeverityBadge } from '@/components/security/severity-badge'
import { PageHeader } from '@/layouts/app-shell'
import { findings } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { messageFor } from '@/services/api/errors'
import { cn } from '@/lib/utils'

/**
 * Report a finding as a false positive — docs/04_API/findings.md §9.
 *
 * WHY THIS IS A PAGE AND NOT A DROPDOWN. Every other status change is a decision about work —
 * "I have accepted this risk", "I am ignoring this". This one is a claim that the SCANNER IS
 * WRONG, and §9 requires a reason and a note so the claim can be reviewed rather than merely
 * recorded. A one-click dropdown item would collect neither, and a rule with a real defect would
 * be silently suppressed by every user who hit it instead of being fixed once.
 *
 * THE EVIDENCE IS SHOWN BESIDE THE FORM, DELIBERATELY. The most common false "false positive" is
 * a user who has misread what was detected — a header present on one URL and absent on the one
 * that was checked. Putting the observed value in front of them before they type is the cheapest
 * way to resolve that, and it costs a reader nothing when they are right.
 *
 * `apply_to_future_scans` IS OFF BY DEFAULT AND SAYS WHAT IT DOES. Suppression across future
 * scans is how a real issue becomes permanently invisible: the finding stops reappearing, the
 * score stops reflecting it, and nobody remembers why. Opt-in, with the consequence stated.
 *
 * A NOTE IS REQUIRED, NOT OPTIONAL. §9 asks for one, and the reason is the reviewer: "not
 * applicable" without a sentence explaining why cannot be acted on, so the rule never improves
 * and the next user files the same report.
 */

const REASONS = [
  {
    value: 'not_applicable',
    label: 'Not applicable here',
    description: 'The check is valid but does not apply to this site or this path.',
  },
  {
    value: 'compensating_control',
    label: 'Handled another way',
    description: 'Something else already mitigates this — a WAF, a CDN rule, a proxy.',
  },
  {
    value: 'incorrect_detection',
    label: 'The detection is wrong',
    description: 'What was reported is not what the site actually returns.',
  },
  {
    value: 'accepted_by_design',
    label: 'Intentional',
    description: 'This configuration is deliberate and understood.',
  },
] as const

const schema = z.object({
  reason: z.string().min(1, 'Choose the closest reason.'),
  note: z
    .string()
    .trim()
    .min(10, 'A sentence or two, so this can be reviewed.')
    .max(1000, 'Keep it under 1000 characters.'),
  apply_to_future_scans: z.boolean(),
})

type Values = z.infer<typeof schema>

export default function DisputeFindingPage() {
  const params = useParams<{ findingId: string }>()
  const findingId = params.findingId
  const router = useRouter()
  const queryClient = useQueryClient()
  const [failure, setFailure] = useState<string | null>(null)

  const finding = useQuery({
    queryKey: queryKeys.findings.detail(findingId),
    queryFn: () => findings.get(findingId),
  })

  const evidence = useQuery({
    queryKey: queryKeys.findings.evidence(findingId),
    queryFn: () => findings.evidence(findingId),
    enabled: Boolean(finding.data?.has_evidence),
    retry: false,
  })

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { reason: '', note: '', apply_to_future_scans: false },
  })

  const submit = useMutation({
    mutationFn: (values: Values) => findings.disputeFalsePositive(findingId, values),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
      router.replace(`/findings/${findingId}`)
    },
    onError: (cause) => setFailure(messageFor(cause)),
  })

  const row = finding.data
  const chosen = form.watch('reason')
  const suppressing = form.watch('apply_to_future_scans')

  if (finding.isLoading) {
    return (
      <>
        <PageHeader title="Report a false positive" />
        <SkeletonCard />
      </>
    )
  }

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Findings', href: '/findings' },
          { label: row?.rule_id ?? 'Finding', href: `/findings/${findingId}` },
          { label: 'False positive' },
        ]}
        title="Report a false positive"
        description="This is a claim that the scanner got it wrong, so it is reviewed rather than just recorded."
      />

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={form.handleSubmit((values) => {
            setFailure(null)
            submit.mutate(values)
          })}
          className="lg:col-span-2"
        >
          <Card>
            <CardContent className="flex flex-col gap-6 pt-6">
              {failure ? (
                <Alert variant="destructive" role="alert">
                  <AlertDescription className="text-xs">{failure}</AlertDescription>
                </Alert>
              ) : null}

              <fieldset className="flex flex-col gap-1.5">
                <legend className="text-xs font-medium">Why is this wrong?</legend>
                <ul className="mt-1 flex flex-col gap-1.5">
                  {REASONS.map((reason) => (
                    <li key={reason.value}>
                      <label
                        className={cn(
                          'flex cursor-pointer gap-2.5 rounded-md border p-3',
                          'transition-colors duration-fast hover:bg-accent/50',
                          'focus-within:ring-2 focus-within:ring-ring',
                          chosen === reason.value && 'bg-accent',
                        )}
                      >
                        <input
                          type="radio"
                          value={reason.value}
                          {...form.register('reason')}
                          className="mt-0.5 size-3.5 shrink-0 accent-[hsl(var(--foreground))]"
                        />
                        <span className="min-w-0">
                          <span className="block text-sm">{reason.label}</span>
                          <span className="mt-0.5 block text-2xs leading-relaxed text-muted-foreground">
                            {reason.description}
                          </span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
                {form.formState.errors.reason ? (
                  <p role="alert" className="text-xs text-destructive">
                    {form.formState.errors.reason.message}
                  </p>
                ) : null}
              </fieldset>

              <Field
                label="What did we get wrong?"
                required
                hint="A sentence is enough. This is read by whoever maintains the rule."
                error={form.formState.errors.note?.message}
              >
                {(props) => (
                  <textarea
                    {...props}
                    {...form.register('note')}
                    rows={4}
                    className={cn(
                      'w-full rounded-md border bg-background px-3 py-2 text-sm',
                      'placeholder:text-muted-foreground',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    )}
                    placeholder="The header is set at the CDN, so the origin response we check does not carry it."
                  />
                )}
              </Field>

              <div className="flex flex-col gap-2">
                <label className="flex cursor-pointer items-start gap-2.5">
                  <input
                    type="checkbox"
                    {...form.register('apply_to_future_scans')}
                    className="mt-0.5 size-3.5 shrink-0 accent-[hsl(var(--foreground))]"
                  />
                  <span className="text-xs">
                    Suppress this finding in future scans of this website
                  </span>
                </label>

                {/* THE CONSEQUENCE, STATED AT THE MOMENT OF THE CHOICE — not in a tooltip,
                 * and not after the fact. */}
                {suppressing ? (
                  <Alert variant="warning">
                    <AlertTitle>This will stop the check reporting here</AlertTitle>
                    <AlertDescription>
                      Future scans will not raise this finding for this website, and your security
                      score will not reflect it. If the underlying issue is ever real, nothing will
                      tell you.
                    </AlertDescription>
                  </Alert>
                ) : null}
              </div>
            </CardContent>

            <CardFooter className="justify-end gap-2">
              <Button asChild variant="ghost" size="sm" type="button">
                <Link href={`/findings/${findingId}`}>Cancel</Link>
              </Button>
              <Button type="submit" size="sm" loading={submit.isPending}>
                Submit report
              </Button>
            </CardFooter>
          </Card>
        </form>

        {/* ── What was actually detected ──────────────────────────── */}
        <div className="flex flex-col gap-4">
          {row ? (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle as="h2" className="text-base">
                  What we detected
                </CardTitle>
                <p className="text-2xs text-muted-foreground">
                  Worth reading before you write. Most reports turn out to be a different URL.
                </p>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                <div className="flex items-center justify-between gap-3">
                  <SeverityBadge severity={row.severity} />
                  <ConfidenceIndicator confidence={row.confidence} />
                </div>

                <p className="text-sm">{row.title}</p>

                <div className="flex flex-col gap-2">
                  {(
                    [
                      ['Rule', row.rule_id],
                      ['Checked', row.affected_url],
                      ['Observed', row.detected_value],
                    ] as const
                  )
                    .filter(([, value]) => Boolean(value))
                    .map(([label, value]) => (
                      <CardSection key={label}>
                        <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                          {label}
                        </p>
                        <p className="mt-1 break-all font-mono text-2xs">{value}</p>
                      </CardSection>
                    ))}
                </div>

                {evidence.data?.evidence?.items?.length ? (
                  <div className="border-t pt-3">
                    <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                      Evidence
                    </p>
                    <ul className="mt-2 flex flex-col gap-2">
                      {evidence.data.evidence.items.slice(0, 4).map((item, index) => (
                        <li key={index} className="text-2xs">
                          <span className="text-muted-foreground">
                            {item.subject ?? item.location ?? 'Observed'}:{' '}
                          </span>
                          <span className="break-all font-mono">{item.observed ?? '—'}</span>
                          {item.expected ? (
                            <span className="block text-muted-foreground">
                              expected <span className="font-mono">{item.expected}</span>
                            </span>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardContent className="pt-6">
              <p className="text-xs leading-relaxed text-muted-foreground">
                If the detection itself is wrong, this report helps fix the rule for everyone. If
                the issue is simply not relevant to you, marking it as such is enough — you do not
                need to justify it further.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  )
}
