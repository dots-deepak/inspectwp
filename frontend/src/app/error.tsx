'use client'

import { useEffect } from 'react'
import { RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

/**
 * The root error boundary — docs/05_FRONTEND/ERROR_BOUNDARIES.md.
 *
 * IT OFFERS A RETRY, BECAUSE MOST FAILURES HERE ARE TRANSIENT. Next's `reset()` re-renders the
 * segment without a full reload, which recovers from a failed fetch while keeping the user where
 * they were.
 *
 * IT SHOWS NO STACK TRACE AND NO ERROR MESSAGE. `docs/08_SECURITY/API_SECURITY.md` §10.2 keeps
 * internal detail out of responses, and the same reasoning applies to the interface: an exception
 * string can carry a URL, a query, or a schema hint. The `digest` is shown instead — it is the
 * one value that lets support correlate this screen with a server log entry, and it discloses
 * nothing.
 *
 * A CROSS-TENANT RESOURCE NEVER REACHES HERE. README.md §8: the API answers 404 rather than 403
 * for a resource that is not yours, so an unowned id renders "not found" — this boundary is for
 * genuine failures.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string }
  reset: () => void
}) {
  useEffect(() => {
    // The console is the right sink in the browser. A reporting service would be configured in
    // `providers/`, and sending an unredacted message to a third party is what PRIVACY.md
    // constrains — so nothing is transmitted from here.
    console.error(error)
  }, [error])

  return (
    <div className="grid min-h-dvh place-items-center px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle as="h1" className="text-xl">
            Something went wrong
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            The page could not be displayed. Your data is unaffected.
          </p>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Button onClick={reset}>
            <RotateCcw aria-hidden="true" />
            Try again
          </Button>
          {error.digest ? (
            <p className="text-2xs text-muted-foreground">
              Reference{' '}
              <span className="font-mono">{error.digest}</span> — quote this if you contact
              support.
            </p>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
