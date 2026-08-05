'use client'

import { useRouter } from 'next/navigation'
import { useEffect } from 'react'
import { Loader2 } from 'lucide-react'
import { useAuth } from '@/store/auth-context'

/**
 * The root route.
 *
 * A CLIENT-SIDE BRANCH RATHER THAN A `redirect()` IN A SERVER COMPONENT, because the session lives
 * in memory on the client. AUTH_FLOW.md keeps the access token out of storage and out of a
 * readable cookie, so the server cannot know whether a session exists — only the refresh cookie
 * can answer that, and answering it is what `bootstrapSession()` does after hydration.
 *
 * ROUTING.md §168 reserves `/` for a public landing page, which is a marketing surface outside
 * this step's scope. Until it exists, `/` sends a signed-in user to their dashboard and everyone
 * else to sign in — which is the behaviour a bookmarked root should have either way.
 */
export default function RootPage() {
  const { status } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (status === 'authenticated') router.replace('/dashboard')
    if (status === 'anonymous') router.replace('/login')
  }, [status, router])

  return (
    <div className="grid min-h-dvh place-items-center" role="status" aria-live="polite">
      <span className="sr-only">Loading InspectWP</span>
      <Loader2
        className="motion-always size-5 animate-spin text-muted-foreground"
        aria-hidden="true"
      />
    </div>
  )
}
