'use client'

import { useRouter } from 'next/navigation'
import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { AppShell } from '@/layouts/app-shell'
import { profile as profileApi } from '@/services/api/resources'
import { queryKeys, STALE } from '@/services/api/queryKeys'
import { useAuth } from '@/store/auth-context'
import { usePreferences } from '@/store/preferences-context'

/**
 * The protected route group — docs/05_FRONTEND/ROUTING.md, AUTH_FLOW.md.
 *
 * THE THREE-STATE GUARD IS THE WHOLE POINT OF THIS FILE.
 *
 *   loading        →  render a neutral placeholder. The session is genuinely unknown: a
 *                     reload lost the in-memory access token while the HttpOnly refresh
 *                     cookie survived, and one refresh call is in flight.
 *   anonymous      →  redirect to /login.
 *   authenticated  →  render the shell.
 *
 * Collapsing `loading` into `anonymous` is what makes an application flash its login page on
 * every hard refresh. AUTH_FLOW.md: "The application must determine, before rendering anything
 * meaningful, whether a session exists."
 *
 * THE PLACEHOLDER IS NOT A SKELETON OF THE DASHBOARD. A skeleton promises content that is
 * arriving; at this moment we do not yet know whether the user is entitled to any. A centred
 * spinner makes no claim.
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { status } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (status === 'anonymous') router.replace('/login')
  }, [status, router])

  if (status !== 'authenticated') {
    return (
      <div className="grid min-h-dvh place-items-center" role="status" aria-live="polite">
        <span className="sr-only">Checking your session</span>
        <Loader2 className="motion-always size-5 animate-spin text-muted-foreground" aria-hidden="true" />
      </div>
    )
  }

  return (
    <AppShell>
      <PreferencesSync />
      {children}
    </AppShell>
  )
}

/**
 * Apply the server-stored display preferences once the profile loads.
 *
 * THEMING.md §7: theme, density, contrast, motion and formats come from `/profile`, so they
 * follow a user across devices rather than living in one browser. docs/03_DATABASE/profiles.md
 * §4 is where they are stored.
 *
 * RENDERS NOTHING, AND FAILS SILENTLY. A profile that will not load is not a reason to block
 * the application: the defaults are usable, and `globals.css` already honours the SYSTEM
 * reduced-motion and contrast preferences independently — DESIGN_SYSTEM.md §11.2 honours motion
 * "twice" for exactly this reason.
 */
function PreferencesSync() {
  const { apply } = usePreferences()

  const { data } = useQuery({
    queryKey: queryKeys.profile.detail,
    queryFn: () => profileApi.get(),
    staleTime: STALE.reference,
    // A missing or failing profile endpoint must not surface an error banner over the
    // dashboard. The user's security data is unaffected by their font scale.
    retry: false,
  })

  useEffect(() => {
    apply(data)
  }, [data, apply])

  return null
}
