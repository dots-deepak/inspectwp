'use client'

import { useRouter } from 'next/navigation'
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { auth } from '@/services/api/resources'
import { bootstrapSession, onSessionEnd, setAccessToken } from '@/services/api/client'
import type { CurrentUser } from '@/types/api'

/**
 * Session state — docs/05_FRONTEND/AUTH_FLOW.md, docs/05_FRONTEND/STATE_MANAGEMENT.md §10.
 *
 * WHY CONTEXT AND NOT TANSTACK QUERY. The session is client state, not server state: the
 * access token lives in a module variable in memory (see `services/api/client.ts`) and is not
 * a cacheable resource. STATE_MANAGEMENT.md draws the line — Query owns what the server owns,
 * Context owns what the client owns.
 *
 * THE THREE-STATE `status` IS LOAD-BEARING. A boolean `isAuthenticated` cannot express
 * "we do not know yet", and that is the state the application starts in: a reload loses the
 * in-memory token while the `HttpOnly` refresh cookie survives, so until one refresh call
 * returns, the answer is genuinely unknown.
 *
 * Rendering a signed-out shell during that window is what makes an application flash the
 * login page on every refresh. AUTH_FLOW.md: "The application must determine, before
 * rendering anything meaningful, whether a session exists."
 */

type AuthStatus = 'loading' | 'authenticated' | 'anonymous'

interface AuthState {
  status: AuthStatus
  user: CurrentUser | null
  signIn: (email: string, password: string) => Promise<void>
  register: (input: {
    email: string
    password: string
    display_name: string
    accepted_terms: boolean
  }) => Promise<void>
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<CurrentUser | null>(null)

  /**
   * Bootstrap: spend one refresh call to learn whether a session exists.
   *
   * This is the price of keeping the access token out of `localStorage`, and AUTH_FLOW.md
   * argues it is worth paying: storage readable by any script on the origin turns a single
   * XSS anywhere — "in the application, in a dependency, in an ad script that should never
   * have been added" — into a working credential.
   */
  useEffect(() => {
    let cancelled = false

    void (async () => {
      const restored = await bootstrapSession()
      if (cancelled) return
      if (!restored) {
        setStatus('anonymous')
        return
      }
      try {
        const me = await auth.me()
        if (cancelled) return
        setUser(me)
        setStatus('authenticated')
      } catch {
        if (!cancelled) setStatus('anonymous')
      }
    })()

    return () => {
      cancelled = true
    }
  }, [])

  /**
   * React to a session ending anywhere in the application.
   *
   * The client calls this when a 401 is not `token_expired`, or when a refresh fails. Routing
   * it through a callback rather than having the client import a router keeps
   * `services/` free of framework dependencies — the client is testable without Next.
   */
  useEffect(() => {
    onSessionEnd(() => {
      setUser(null)
      setStatus('anonymous')
      router.replace('/login')
    })
  }, [router])

  const signIn = useCallback(async (email: string, password: string) => {
    const session = await auth.login(email, password)
    setAccessToken(session.access_token)
    const me = await auth.me()
    setUser(me)
    setStatus('authenticated')
  }, [])

  const register = useCallback(async (input: Parameters<AuthState['register']>[0]) => {
    const session = await auth.register(input)
    setAccessToken(session.access_token)
    const me = await auth.me()
    setUser(me)
    setStatus('authenticated')
  }, [])

  /**
   * Sign out.
   *
   * THE LOCAL STATE IS CLEARED WHETHER OR NOT THE SERVER CALL SUCCEEDS. A user who clicks
   * "Sign out" on a flaky connection must not remain signed in — and the refresh cookie is
   * cleared by the server on success, so the worst case of a failed call is a still-valid
   * cookie whose access token this client no longer holds. Leaving the UI signed in would be
   * strictly worse: the user believes they have left a shared machine.
   */
  const signOut = useCallback(async () => {
    try {
      await auth.logout()
    } catch {
      // Deliberately swallowed — see above.
    } finally {
      setAccessToken(null)
      setUser(null)
      setStatus('anonymous')
      router.replace('/login')
    }
  }, [router])

  const value = useMemo<AuthState>(
    () => ({ status, user, signIn, register, signOut }),
    [status, user, signIn, register, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>')
  return context
}
