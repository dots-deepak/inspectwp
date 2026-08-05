'use client'

import Link from 'next/link'
import { ShieldCheck, ShieldQuestion, ShieldX } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { formatDate } from '@/utils/format'

/**
 * VerificationCard — docs/04_API/websites.md §8.
 *
 * WHY VERIFICATION GETS A CARD OF ITS OWN RATHER THAN A BADGE SOMEWHERE. §8.1: "Verification
 * is not a licensing formality. Without it, InspectWP would scan any URL on request" — and an
 * unverified website cannot be scanned at all. DASHBOARD.md §4.2 puts the action banner at
 * position 0 for the same reason: "A blocked website cannot be scanned; nothing else matters
 * until it is."
 *
 * So an unverified state is not a neutral informational note. It is the blocker, and the card
 * leads with the action that clears it.
 *
 * THE UNVERIFIED STATE USES THE WARNING TONE, NOT THE CRITICAL ONE. An unverified website is
 * not a security finding — nothing is wrong with the site. It is a step the user has not
 * finished. Rendering it in critical red would spend the strongest signal in the palette on
 * an onboarding task, which is exactly the devaluation DESIGN_SYSTEM.md §1 warns about.
 */

type VerificationTone = 'verified' | 'pending' | 'failed'

const STATES: Record<
  VerificationTone,
  { icon: typeof ShieldCheck; label: string; className: string; iconClass: string }
> = {
  verified: {
    icon: ShieldCheck,
    label: 'Verified',
    className: 'border-resolved/25 bg-resolved-bg',
    iconClass: 'text-resolved',
  },
  pending: {
    icon: ShieldQuestion,
    label: 'Not verified',
    className: 'border-severity-medium/25 bg-severity-medium-bg',
    iconClass: 'text-severity-medium',
  },
  failed: {
    icon: ShieldX,
    label: 'Verification failed',
    className: 'border-severity-medium/25 bg-severity-medium-bg',
    iconClass: 'text-severity-medium',
  },
}

function toneFor(status: string): VerificationTone {
  if (status === 'verified') return 'verified'
  if (status === 'failed' || status === 'expired') return 'failed'
  return 'pending'
}

export function VerificationCard({
  status,
  verifiedAt,
  websiteId,
  websiteName,
  method,
  className,
  compact,
}: {
  status: string
  verifiedAt?: string | null
  websiteId: string
  websiteName?: string
  method?: string | null
  className?: string
  /** For a dashboard summary, where the full card would dominate. */
  compact?: boolean
}) {
  const tone = toneFor(status)
  const state = STATES[tone]
  const Icon = state.icon

  if (compact) {
    return (
      <div
        className={cn(
          'flex items-center gap-2.5 rounded-md border px-3 py-2',
          state.className,
          className,
        )}
      >
        <Icon className={cn('size-4 shrink-0', state.iconClass)} aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-xs font-medium">
          {websiteName ?? state.label}
        </span>
        {tone === 'verified' ? (
          <span className="shrink-0 text-2xs text-muted-foreground">{state.label}</span>
        ) : (
          <Link
            href={`/websites/${websiteId}/verify`}
            className="shrink-0 text-2xs font-medium underline underline-offset-2 hover:no-underline"
          >
            Verify
          </Link>
        )}
      </div>
    )
  }

  return (
    <Card className={cn(state.className, className)}>
      <CardHeader className="flex-row items-start gap-3 pb-3">
        <Icon className={cn('mt-0.5 size-5 shrink-0', state.iconClass)} aria-hidden="true" />
        <div className="flex min-w-0 flex-col gap-1">
          <CardTitle as="h2" className="text-sm">
            {state.label}
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {tone === 'verified'
              ? `Ownership confirmed${verifiedAt ? ` on ${formatDate(verifiedAt)}` : ''}${
                  method ? ` by ${methodLabel(method)}` : ''
                }.`
              : tone === 'failed'
                ? 'The check did not find the token. Confirm it is in place and try again.'
                : 'This website must be verified before it can be scanned.'}
          </p>
        </div>
      </CardHeader>

      {tone !== 'verified' ? (
        <CardContent className="pt-0">
          <Button asChild size="sm">
            <Link href={`/websites/${websiteId}/verify`}>
              {tone === 'failed' ? 'Try verification again' : 'Verify ownership'}
            </Link>
          </Button>
        </CardContent>
      ) : null}
    </Card>
  )
}

function methodLabel(method: string): string {
  const labels: Record<string, string> = {
    html_meta_tag: 'meta tag',
    verification_file: 'file upload',
    dns_txt_record: 'DNS record',
  }
  return labels[method] ?? method.replace(/_/g, ' ')
}
