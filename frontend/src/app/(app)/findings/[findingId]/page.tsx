'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, CircleSlash, ExternalLink, Fingerprint, History } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { SkeletonCard, SkeletonRegion } from '@/components/ui/skeleton'
import { ConfidenceIndicator } from '@/components/security/confidence-indicator'
import { SeverityBadge } from '@/components/security/severity-badge'
import { StatusBadge } from '@/components/security/status-badge'
import { PageHeader } from '@/layouts/app-shell'
import { categoryLabel } from '@/lib/severity'
import { findings } from '@/services/api/resources'
import { queryKeys, STALE } from '@/services/api/queryKeys'
import { messageFor } from '@/services/api/errors'
import { formatDateTime, formatRelative } from '@/utils/format'

/**
 * Finding detail — docs/05_FRONTEND/FINDINGS_PAGE.md §8, §9.
 *
 * THERE IS NO "MARK AS RESOLVED" BUTTON, AND ITS ABSENCE IS THE CONTRACT.
 *
 * README.md §8: "`resolved` requires a Verification Scan → No 'Mark as resolved' control
 * exists," and it emphasises the reason: "The interface must not offer an affordance the contract
 * forbids — an error message is not a substitute for a control that should never have been
 * shown."
 *
 * findings.md §8.5 explains what that protects: "a security product that lets users
 * self-declare fixes reports claims rather than observations — and the score, the dashboard, and
 * every report would inherit that." So the actions offered are Acknowledge, Start work, and
 * Dispute. Resolution comes from re-scanning.
 *
 * EVIDENCE IS A SEPARATE REQUEST, GATED ON THIS PAGE BEING OPEN. findings.md §6 makes it its own
 * endpoint "precisely so fifty table rows do not each carry a full evidence object", and
 * STATE_MANAGEMENT.md §11.1 gates the query. It is `staleTime: Infinity` because captured
 * evidence is immutable by contract (`finding_instances.md` §5) — refetching it would spend a
 * request to receive identical bytes.
 *
 * NO GUIDANCE PROSE IS RENDERED FROM THE FINDING. `ADR-008`/`ADR-009` keep remediation in the
 * versioned article, and the finding carries only its `title`. The Knowledge Base link points at
 * the PINNED version, so a user reads the guidance that was current when the finding was
 * detected — findings.md §7.4.
 */
export default function FindingDetailPage() {
  const params = useParams<{ findingId: string }>()
  const findingId = params.findingId

  const { data: finding, isLoading } = useQuery({
    queryKey: queryKeys.findings.detail(findingId),
    queryFn: () => findings.get(findingId),
  })

  const { data: evidence } = useQuery({
    queryKey: queryKeys.findings.evidence(findingId),
    queryFn: () => findings.evidence(findingId),
    // Gated on the finding having evidence at all — §6.8 permits a finding to carry none.
    enabled: finding?.has_evidence === true,
    staleTime: STALE.immutable,
  })

  if (isLoading) {
    return (
      <SkeletonRegion label="Loading finding" className="flex flex-col gap-4">
        <SkeletonCard />
        <SkeletonCard />
      </SkeletonRegion>
    )
  }

  if (!finding) {
    return (
      <Alert variant="destructive" role="alert">
        <AlertTitle>Finding not found</AlertTitle>
        <AlertDescription>
          It may have been removed, or it belongs to another account.{' '}
          <Link href="/findings" className="underline underline-offset-2">
            Back to findings
          </Link>
        </AlertDescription>
      </Alert>
    )
  }

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Findings', href: '/findings' },
          { label: finding.rule_id },
        ]}
        title={finding.title}
        actions={<LifecycleActions finding={finding} />}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          {/* What was observed. Facts only — the interpretation is in the article. */}
          <Card>
            <CardHeader className="flex-row flex-wrap items-center gap-2 pb-3">
              <SeverityBadge severity={finding.severity} />
              <StatusBadge status={finding.status} />
              <Badge variant="default">{categoryLabel(finding.category)}</Badge>
              <span className="font-mono text-2xs text-muted-foreground">
                {finding.rule_id} · v{finding.rule_version}
              </span>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              {finding.evidence_summary ? (
                <p className="measure text-sm">{finding.evidence_summary}</p>
              ) : null}

              <dl className="grid gap-3 sm:grid-cols-2">
                <Fact label="Detected">
                  <time dateTime={finding.detected_at} title={finding.detected_at}>
                    {formatDateTime(finding.detected_at)}
                  </time>
                </Fact>
                <Fact label="Confidence">
                  <ConfidenceIndicator confidence={finding.confidence} />
                </Fact>
                {finding.affected_url ? (
                  <Fact label="Location" full>
                    <span className="break-all font-mono text-xs">{finding.affected_url}</span>
                  </Fact>
                ) : null}
                {finding.cvss_score !== null ? (
                  <Fact label="CVSS">
                    <span className="tabular">{finding.cvss_score}</span>
                  </Fact>
                ) : null}
                {finding.owasp_category ? (
                  <Fact label="OWASP">{finding.owasp_category}</Fact>
                ) : null}
                {finding.cwe_id ? (
                  <Fact label="CWE">
                    <span className="font-mono text-xs">{finding.cwe_id}</span>
                  </Fact>
                ) : null}
              </dl>
            </CardContent>
          </Card>

          {/* Evidence — §6. What makes a finding trustworthy rather than an assertion. */}
          {finding.has_evidence ? (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle as="h2" className="flex items-center gap-2 text-base">
                  <Fingerprint className="size-4" aria-hidden="true" />
                  Evidence
                </CardTitle>
                <p className="text-xs text-muted-foreground">
                  Captured during the scan. Secret-shaped values are redacted; key names are
                  kept so the exposure is still provable.
                </p>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                {evidence?.evidence?.items.map((item, index) => (
                  <CardSection key={index} className="flex flex-col gap-2">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <span className="font-mono text-xs font-medium">{item.subject}</span>
                      <Badge variant="outline" size="sm">
                        {item.method.replace(/_/g, ' ')}
                      </Badge>
                    </div>
                    {/* Observed and expected side by side. §Evidence: a finding stating only
                        the observed value "asks the user to already know the answer". */}
                    <dl className="grid gap-1.5 text-xs">
                      <div className="flex gap-2">
                        <dt className="w-16 shrink-0 text-muted-foreground">Observed</dt>
                        <dd className="min-w-0 break-all font-mono">
                          {item.observed ?? (
                            <span className="text-muted-foreground">Not present</span>
                          )}
                        </dd>
                      </div>
                      {item.expected ? (
                        <div className="flex gap-2">
                          <dt className="w-16 shrink-0 text-muted-foreground">Expected</dt>
                          <dd className="min-w-0 break-all font-mono">{item.expected}</dd>
                        </div>
                      ) : null}
                    </dl>
                    {item.raw ? (
                      <pre className="overflow-x-auto rounded-sm bg-muted p-2 font-mono text-2xs">
                        {item.raw}
                      </pre>
                    ) : null}
                  </CardSection>
                )) ?? <SkeletonCard />}

                {/* §6.7 — instance-specific verification steps, so a user can confirm the
                    finding independently rather than taking it on trust. */}
                {evidence?.verification_steps?.length ? (
                  <div className="border-t pt-3">
                    <h3 className="text-xs font-medium">Verify this yourself</h3>
                    <ol className="mt-2 flex flex-col gap-1.5">
                      {evidence.verification_steps.map((step, index) => (
                        <li key={index} className="flex gap-2 text-xs text-muted-foreground">
                          <span className="tabular shrink-0 text-foreground">{index + 1}.</span>
                          <span className="break-words font-mono">{step}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : null}
        </div>

        <div className="flex flex-col gap-4">
          {/* Guidance lives in the article, at the PINNED version. */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="flex items-center gap-2 text-base">
                <BookOpen className="size-4" aria-hidden="true" />
                Guidance
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <p className="text-xs text-muted-foreground">
                Remediation steps live in the Knowledge Base article, at the version recorded
                when this finding was detected.
              </p>
              <dl className="flex flex-col gap-1.5 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Article</dt>
                  <dd className="font-mono">{finding.knowledge_base_id ?? '—'}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">Version</dt>
                  <dd className="font-mono">{finding.knowledge_base_version}</dd>
                </div>
              </dl>
              <Button asChild variant="outline" size="sm" className="w-full">
                <Link href={`/knowledge-base/${finding.knowledge_base_id ?? ''}`}>
                  Read the article
                  <ExternalLink aria-hidden="true" />
                </Link>
              </Button>
            </CardContent>
          </Card>

          {/* History — derived from the immutable series, not from a counter. */}
          {finding.occurrence_count !== null && finding.occurrence_count !== undefined ? (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle as="h2" className="flex items-center gap-2 text-base">
                  <History className="size-4" aria-hidden="true" />
                  History
                </CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="flex flex-col gap-1.5 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">Consecutive scans</dt>
                    <dd className="tabular font-medium">{finding.occurrence_count}</dd>
                  </div>
                  {finding.first_detected_at ? (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">First seen</dt>
                      <dd title={finding.first_detected_at}>
                        {formatRelative(finding.first_detected_at)}
                      </dd>
                    </div>
                  ) : null}
                  {finding.total_occurrences ? (
                    <div className="flex justify-between gap-2">
                      <dt className="text-muted-foreground">Total occurrences</dt>
                      <dd className="tabular">{finding.total_occurrences}</dd>
                    </div>
                  ) : null}
                </dl>

                {/* A reappearance is a regression, and it deserves saying so — scans.md §11.4:
                    it "means a fix was undone, which usually indicates a deployment or
                    configuration process problem". */}
                {finding.reappeared ? (
                  <Alert variant="warning" className="mt-3">
                    <AlertDescription className="text-xs">
                      This issue was resolved previously and has returned. A fix may have been
                      undone by a deployment.
                    </AlertDescription>
                  </Alert>
                ) : null}
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                How this gets resolved
              </CardTitle>
            </CardHeader>
            <CardContent>
              {/* Stated plainly, because the absent control needs explaining. A user looking
                  for "Mark as resolved" should find the reason it is not here. */}
              <p className="text-xs leading-relaxed text-muted-foreground">
                Apply the fix, then run a scan. InspectWP marks a finding resolved only when a
                scan confirms it is gone — so the score reflects what was measured rather than
                what was reported.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  )
}

function Fact({
  label,
  children,
  full,
}: {
  label: string
  children: React.ReactNode
  full?: boolean
}) {
  return (
    <div className={full ? 'sm:col-span-2' : undefined}>
      <dt className="text-2xs uppercase tracking-wide text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm">{children}</dd>
    </div>
  )
}

/**
 * The lifecycle actions a USER may take — findings.md §8.2's user-triggered rows only.
 *
 * `resolved` IS NOT AMONG THEM, AND CANNOT BE. See the page docstring.
 */
function LifecycleActions({
  finding,
}: {
  finding: { finding_id: string; status: string }
}) {
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)

  const transition = useMutation({
    mutationFn: (status: string) => findings.transition(finding.finding_id, status),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.findings.detail(finding.finding_id),
      })
      // The list shows status too, so it is invalidated as well — a detail view that updated
      // while the list behind it went stale is the inconsistency the key hierarchy prevents.
      void queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
    },
    onError: (cause) => setError(messageFor(cause)),
  })

  const next =
    finding.status === 'detected'
      ? { status: 'acknowledged', label: 'Acknowledge' }
      : finding.status === 'acknowledged'
        ? { status: 'in_progress', label: 'Start work' }
        : null

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex items-center gap-2">
        {next ? (
          <Button
            size="sm"
            variant="outline"
            loading={transition.isPending}
            onClick={() => {
              setError(null)
              transition.mutate(next.status)
            }}
          >
            {next.label}
          </Button>
        ) : null}
        {finding.status !== 'false_positive' &&
        finding.status !== 'resolved' &&
        finding.status !== 'closed' ? (
          <Button asChild size="sm" variant="ghost">
            <Link href={`/findings/${finding.finding_id}/dispute`}>
              <CircleSlash aria-hidden="true" />
              Dispute
            </Link>
          </Button>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-2xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  )
}
