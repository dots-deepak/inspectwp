'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ScanSearch } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { isApiError, messageFor } from '@/services/api/errors'
import { queryKeys } from '@/services/api/queryKeys'
import { scans } from '@/services/api/resources'

/**
 * Quick scan — docs/05_FRONTEND/DASHBOARD.md §9, WEBSITE_PAGE.md §7.
 *
 * `POST /scans` RETURNS `202 Accepted`, NOT A RESULT. scans.md §5.2: "the resource exists but
 * the work it represents has not been performed." So the button navigates to the scan, which is
 * where progress is polled — it does not wait, and it does not pretend to have a score.
 *
 * THE REFUSALS ARE SPECIFIC, BECAUSE THE REMEDIES ARE. scans.md §5.4's six gates each return a
 * distinct code precisely so a client can respond correctly, and collapsing them into "could not
 * start scan" throws that away:
 *
 *   website_not_verified   → route to verification. Nothing else will work first.
 *   scan_already_running   → link to the scan in flight, rather than offering a second.
 *   website_archived       → the site was retired; restoring it is the action.
 *   scan_quota_exceeded    → waiting or upgrading, not retrying.
 *
 * §9 of DASHBOARD.md would rather a control be DISABLED WITH AN EXPLANATION than fail on click,
 * and `/users/me/quotas` is the endpoint that would allow it — but it was never built. So the
 * refusal is surfaced clearly at the point of action instead, which is the honest second best.
 * Recorded in `ROADMAP.md`.
 *
 * THE MUTATION DOES NOT RETRY. A retried scan request would create a second scan from one click,
 * and `queryClient` defaults already disable it for mutations.
 */
export function QuickScanButton({
  websiteId,
  label = 'Quick scan',
  variant = 'default',
}: {
  websiteId: string
  label?: string
  variant?: 'default' | 'outline'
}) {
  const router = useRouter()
  const queryClient = useQueryClient()
  const [refusal, setRefusal] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: () => scans.create({ website_id: websiteId }),
    onSuccess: (scan) => {
      // A new scan changes the scan list and, once it completes, the website's score. Both
      // caches are invalidated now rather than on completion, because the list should show the
      // queued scan immediately — STATE_MANAGEMENT.md §8's invalidation set.
      void queryClient.invalidateQueries({ queryKey: queryKeys.scans.all })
      void queryClient.invalidateQueries({ queryKey: queryKeys.websites.detail(websiteId) })
      router.push(`/scans/${scan.scan_id}`)
    },
    onError: (error) => {
      if (isApiError(error)) {
        if (error.code === 'website_not_verified') {
          router.push(`/websites/${websiteId}/verify`)
          return
        }
        if (error.code === 'scan_already_running') {
          const running = error.details?.scan_id
          if (typeof running === 'string') {
            router.push(`/scans/${running}`)
            return
          }
          setRefusal('A scan is already running for this website.')
          return
        }
      }
      setRefusal(messageFor(error))
    },
  })

  return (
    <div className="flex flex-col items-end gap-1">
      <Button
        size="sm"
        variant={variant}
        loading={mutation.isPending}
        onClick={() => {
          setRefusal(null)
          mutation.mutate()
        }}
      >
        <ScanSearch aria-hidden="true" />
        {label}
      </Button>
      {refusal ? (
        <p role="alert" className="max-w-xs text-right text-2xs text-muted-foreground">
          {refusal}
        </p>
      ) : null}
    </div>
  )
}
