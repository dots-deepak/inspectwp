'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy, FileCode, FileText } from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardSection, CardTitle } from '@/components/ui/card'
import { SkeletonCard } from '@/components/ui/skeleton'
import { VerificationCard } from '@/components/security/verification-card'
import { PlacementGuide } from './placement-guide'
import { PageHeader } from '@/layouts/app-shell'
import { websites } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { messageFor } from '@/services/api/errors'
import { cn } from '@/lib/utils'

/**
 * Verification — docs/04_API/websites.md §8.
 *
 * WHY THIS PAGE MATTERS MORE THAN IT LOOKS. §8.1: "Verification is not a licensing formality.
 * Without it, InspectWP would scan any URL on request" — so this is the gate that makes the
 * product a security tool rather than a way to direct traffic at someone else's site. The page
 * says that plainly, because a user asked to prove ownership deserves to know why.
 *
 * THREE METHODS, AND THE USER PICKS ON CAPABILITY, NOT PREFERENCE. A meta tag needs template
 * access; a file needs upload access; a DNS record needs registrar access. The descriptions name
 * the access required so a user can choose the one they can actually complete, rather than
 * starting the wrong one and backtracking.
 *
 * THE TOKEN IS SHOWN VERBATIM IN MONOSPACE, WITH A COPY BUTTON. DESIGN_SYSTEM.md §5.4 uses
 * monospace for values that must be reproduced exactly — a mistyped token is a failed check with
 * no explanation, and this is the one screen where character-level accuracy decides the outcome.
 */

const METHODS = [
  {
    id: 'html_meta_tag',
    icon: FileCode,
    title: 'Meta tag',
    description: 'Add one tag to your homepage. Needs theme or plugin access.',
  },
  {
    id: 'verification_file',
    icon: FileText,
    title: 'File upload',
    description: 'Upload a small text file. Needs FTP, SFTP, or a file manager.',
  },
] as const

export default function VerifyPage() {
  const params = useParams<{ websiteId: string }>()
  const websiteId = params.websiteId
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  const website = useQuery({
    queryKey: queryKeys.websites.detail(websiteId),
    queryFn: () => websites.get(websiteId),
  })

  const verification = useQuery({
    queryKey: queryKeys.websites.verification(websiteId),
    queryFn: () => websites.verification(websiteId),
    retry: false,
  })

  const start = useMutation({
    mutationFn: (method: string) => websites.startVerification(websiteId, method),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.websites.verification(websiteId), data)
      setError(null)
    },
    onError: (cause) => setError(messageFor(cause)),
  })

  const check = useMutation({
    mutationFn: () => websites.checkVerification(websiteId),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.websites.verification(websiteId), data)
      // A successful check changes the website's own status, which gates scanning everywhere.
      void queryClient.invalidateQueries({ queryKey: queryKeys.websites.all })
      setError(null)
    },
    onError: (cause) => setError(messageFor(cause)),
  })

  const state = verification.data
  const verified = state?.verification_status === 'verified'
  const token = state?.verification_token ?? null
  const instructions = state?.instructions

  // WHAT THE USER MUST PLACE, TAKEN FROM THE API'S OWN FIELDS.
  //
  // This previously read `instructions.meta_tag` and `instructions.dns_record`,
  // neither of which the API sends — so it fell through to the raw token and
  // displayed a bare hex string under the heading "Add this meta tag". The server
  // sends `snippet`, which is the complete `<meta …>` element.
  //
  // `websites.md` §8.3 puts the guidance on the server on purpose: "a change to
  // the verification mechanism does not require a frontend release". Guessing the
  // key names defeated exactly that.
  const placement = instructions?.snippet ?? instructions?.file_content ?? token ?? ''

  // The methods the API says it supports, not the ones this file happens to list.
  // The page used to offer DNS, which Phase 1 rejects — presenting a choice the
  // server refuses is worse than presenting fewer choices.
  const offered = state?.available_methods?.length
    ? METHODS.filter((method) => state.available_methods?.includes(method.id))
    : METHODS

  const copy = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard access can be denied. The token is visible and selectable either way, so
      // there is nothing to recover from — and an error toast here would be noise.
    }
  }

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          {
            label: website.data?.normalized_domain ?? 'Website',
            href: `/websites/${websiteId}`,
          },
          { label: 'Verification' },
        ]}
        title="Verify ownership"
        description={`Prove you control ${website.data?.normalized_domain ?? 'this website'} before InspectWP scans it.`}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          {error ? (
            <Alert variant="destructive" role="alert">
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          ) : null}

          {verified ? (
            <Alert variant="success">
              <AlertTitle>Ownership confirmed</AlertTitle>
              <AlertDescription>
                This website can now be scanned. You can remove the verification token if you
                prefer, though leaving it in place avoids re-verifying later.
              </AlertDescription>
              <div className="mt-2">
                <Button asChild size="sm">
                  <Link href={`/websites/${websiteId}`}>Back to website</Link>
                </Button>
              </div>
            </Alert>
          ) : verification.isLoading ? (
            <SkeletonCard />
          ) : !token ? (
            /* No verification started yet — choose a method. */
            <Card>
              <CardHeader>
                <CardTitle as="h2">Choose a method</CardTitle>
                <p className="text-xs text-muted-foreground">
                  Any one of these proves control. Pick whichever access you already have.
                </p>
              </CardHeader>
              <CardContent>
                <ul className="grid gap-2 sm:grid-cols-3">
                  {offered.map((method) => (
                    <li key={method.id}>
                      <button
                        type="button"
                        onClick={() => start.mutate(method.id)}
                        disabled={start.isPending}
                        className={cn(
                          'flex h-full w-full flex-col gap-1.5 rounded-md border p-4 text-left',
                          'transition-colors duration-fast hover:bg-accent/50',
                          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                          'disabled:pointer-events-none disabled:opacity-50',
                        )}
                      >
                        <method.icon className="size-4 text-muted-foreground" aria-hidden="true" />
                        <span className="text-sm font-medium">{method.title}</span>
                        <span className="text-2xs leading-relaxed text-muted-foreground">
                          {method.description}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : (
            /* A verification is in progress — show what to place, then check. */
            <Card>
              <CardHeader>
                <CardTitle as="h2">
                  {state?.verification_method === 'verification_file'
                    ? 'Upload this file'
                    : 'Add this meta tag'}
                </CardTitle>
                {/* The API's own one-liner, not ours — §8.3 keeps the wording on the
                 * server so the CLI and the plugin say the same thing. */}
                <p className="text-xs text-muted-foreground">
                  {instructions?.summary ?? 'Place it exactly as shown, then run the check.'}
                </p>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                {state?.instructions?.file_path ? (
                  <CardSection>
                    <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                      Path
                    </p>
                    <p className="mt-1 break-all font-mono text-xs">
                      {state.instructions.file_path}
                    </p>
                  </CardSection>
                ) : null}

                <CardSection className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                      {state?.verification_method === 'verification_file'
                        ? 'File contents'
                        : 'Meta tag'}
                    </p>
                    <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-all font-mono text-xs">
                      <code>{placement}</code>
                    </pre>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    className="shrink-0"
                    onClick={() => void copy(placement)}
                  >
                    {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                    {/* The label changes with the state so a screen reader hears the
                        confirmation, not just a changed icon. */}
                    {copied ? 'Copied' : 'Copy'}
                  </Button>
                </CardSection>

                <div className="flex flex-wrap items-center gap-2">
                  <Button loading={check.isPending} onClick={() => check.mutate()}>
                    Check verification
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={start.isPending}
                    onClick={() => start.mutate(state?.verification_method ?? 'html_meta_tag')}
                  >
                    Start over with a new token
                  </Button>
                </div>

                {instructions?.notes?.length ? (
                  <ul className="flex flex-col gap-1.5 border-t pt-3">
                    {instructions.notes.map((note) => (
                      <li key={note} className="text-2xs leading-relaxed text-muted-foreground">
                        {note}
                      </li>
                    ))}
                  </ul>
                ) : null}

                {state?.verification_status === 'failed' ? (
                  <Alert variant="warning">
                    <AlertTitle>The token was not found</AlertTitle>
                    <AlertDescription>
                      Confirm it is live at the location above — a caching layer or CDN may still
                      be serving the previous response.
                    </AlertDescription>
                  </Alert>
                ) : null}
              </CardContent>
            </Card>
          )}

          {/* Only once a method is chosen — a guide to placing something the user
           * has not been given yet is noise on the screen where they are choosing. */}
          {token && !verified ? (
            <PlacementGuide method={state?.verification_method} />
          ) : null}
        </div>

        <div className="flex flex-col gap-4">
          {website.data ? (
            <VerificationCard
              status={website.data.verification_status}
              verifiedAt={website.data.verified_at}
              websiteId={websiteId}
              method={state?.verification_method}
            />
          ) : null}

          <Card>
            <CardHeader className="pb-3">
              <CardTitle as="h2" className="text-base">
                Why this is required
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-xs leading-relaxed text-muted-foreground">
                A scanner that runs against any URL on request is a way to direct traffic at
                other people&apos;s servers. Verification is what makes InspectWP a tool you use
                on your own sites — and it is checked on every scan, not just the first.
              </p>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  )
}
