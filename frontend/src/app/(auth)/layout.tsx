'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'
import { ShieldAlert } from 'lucide-react'
import { useAuth } from '@/store/auth-context'

/**
 * The public auth layout — docs/05_FRONTEND/ROUTING.md §219.
 *
 * A ROUTE GROUP, SO THE SHELL IS NOT MOUNTED. `(auth)` does not appear in the URL; it exists so
 * login, register and forgot-password can share this centred layout without the sidebar, and
 * without each page having to opt out of the application chrome.
 *
 * AN ALREADY-SIGNED-IN USER IS REDIRECTED, per §219's "→ /dashboard" column. A user who
 * bookmarks the login page and returns while their session is live should land where they were
 * going, not be asked to sign in again.
 *
 * THE REDIRECT WAITS FOR `status` TO SETTLE. During `loading` the session is genuinely unknown —
 * a reload has lost the in-memory access token while the refresh cookie survives — and
 * redirecting on `anonymous` before the bootstrap refresh returns would bounce a signed-in user
 * to the login page on every hard refresh.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  const { status } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (status === 'authenticated') router.replace('/dashboard')
  }, [status, router])

  return (
    <div className="grid min-h-dvh place-items-center bg-subtle px-4 py-12">
      {/* 640px form ceiling — DESIGN_SYSTEM.md §6.3: "Long inputs are harder to scan." The
       * card is narrower still, because an auth form has three fields. */}
      <div className="w-full max-w-[26rem]">
        <div className="mb-8 flex flex-col items-center gap-3">
          <Link
            href="/"
            className="flex items-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <span className="grid size-7 place-items-center rounded-md bg-primary text-primary-foreground">
              <ShieldAlert className="size-4" aria-hidden="true" />
            </span>
            <span className="text-base font-semibold tracking-tight">InspectWP</span>
          </Link>
        </div>

        {children}
      </div>
    </div>
  )
}
