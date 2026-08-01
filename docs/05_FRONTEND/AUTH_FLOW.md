# InspectWP - Frontend Authentication Flow

**Project:** InspectWP  
**Document:** Authentication Flow  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend & Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies how the InspectWP web application establishes, maintains, and terminates a user session.

It is the client half of `../04_API/AUTHENTICATION.md`. That document defines the token model, the endpoint contract, and the server's authorization stages. This document defines what the browser does: where the access token is held, how a session survives a page reload, how refresh is coordinated, how routes are guarded, and what happens when a session ends unexpectedly.

The division matters because the security properties of this design depend on both halves. `../04_API/AUTHENTICATION.md` §3.4 keeps the refresh token in an `HttpOnly` cookie and the access token out of persistent storage — but only the client can honour the second half of that. A frontend that writes the access token to `localStorage` for convenience defeats the protection entirely while leaving the API contract untouched.

---

# 2. Scope

## In Scope

- Where tokens are held in the browser
- Registration and email verification
- Login and session establishment
- Session bootstrap on page load
- Token refresh and its coordination
- Logout, single and everywhere
- Password reset and change
- Route protection and the unauthorized flow
- Session expiry handling
- Multi-tab behaviour

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Token format, lifetimes, server behaviour | `../04_API/AUTHENTICATION.md` |
| The refresh coordinator implementation | `API_CLIENT.md` §9 |
| Middleware and route groups | `ROUTING.md` §7 |
| Form validation | `FORMS.md` |
| Session and password screens | `SETTINGS_PAGE.md` §7 |
| Password hashing and secret storage | `../08_SECURITY/` |

---

# 3. Token Storage

## 3.1 The Model

```
┌───────────────────────────────────────────────────────────┐
│ Access Token                                              │
│                                                           │
│ Where     module-level variable in memory                 │
│ Lifetime  15 minutes                                      │
│ Sent as   Authorization: Bearer <token>                    │
│ Survives  navigation within the SPA                        │
│ Lost on   page reload, tab close                           │
│                                                           │
│ NOT in localStorage · sessionStorage · cookie · React state│
└───────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────┐
│ Refresh Token                                             │
│                                                           │
│ Where     HttpOnly cookie, SameSite=Strict                │
│ Scope     Path=/api/v1/auth                                │
│ Lifetime  30 days sliding, 180 day ceiling                 │
│ Sent      automatically by the browser                     │
│ Readable  by JavaScript: never                             │
│ Survives  reload, tab close, browser restart               │
└───────────────────────────────────────────────────────────┘
```

## 3.2 Why the Access Token Is Not Persisted

`localStorage` and `sessionStorage` are readable by any script running on the origin. A single cross-site scripting flaw — in the application, in a dependency, in an ad script that should never have been added — yields a working credential.

Keeping the access token in a module-level variable means an injected script cannot read it from storage. It can still make requests as the user while it is running, but it cannot exfiltrate a token for later use, and closing the tab ends its access.

The cost is that a page reload loses the token. §5 shows that cost is one silent refresh call, measured in tens of milliseconds. That is a good trade.

## 3.3 Why the Access Token Is Not React State

```tsx
// ❌
const [accessToken, setAccessToken] = useState<string | null>(null)
```

Three problems. The API client is not a React component and cannot read component state. Every token refresh would re-render every consumer. And React DevTools displays component state, putting the token on screen for anyone with the extension installed.

A module-level variable in `services/api/refresh.ts` is readable by the client, invisible to React, and unaffected by rendering. `API_CLIENT.md` §9.5 holds the implementation.

## 3.4 Why the Refresh Cookie Is Scoped

`Path=/api/v1/auth` means the browser sends the refresh cookie only to authentication endpoints. `GET /findings` does not carry it.

This narrows exposure: a logging misconfiguration or a proxy that records request headers on data endpoints cannot capture the long-lived credential. Combined with `SameSite=Strict`, a cross-site request cannot trigger a refresh, which is what removes the need for a separate CSRF token — `../04_API/AUTHENTICATION.md` §15 notes that all state change requires a `Bearer` header, which a cross-site form cannot set.

---

# 4. Registration

## 4.1 Flow

```
/register
    │
    │  POST /auth/register
    ▼
201 Created           no tokens returned
    │
    ▼
Verification email dispatched
    │
    ▼
→ /login?registered=1
    │
    ▼
"Check your email to verify your address"
```

## 4.2 Registration Returns No Session

`../04_API/AUTHENTICATION.md` §6.3 returns `201` with the user object and no tokens, and the client redirects to sign in rather than logging the user in automatically.

The reason given in that document is worth restating: separating registration from session creation keeps one code path for session establishment. Auto-login would mean two paths that must both correctly set up the token, schedule refresh, seed the session query, and handle failure — and the second one would be the one that eventually breaks.

## 4.3 Verification Is Surfaced but Not Blocking

`../04_API/AUTHENTICATION.md` §10.3 permits an unverified user to sign in, read their profile, and create a project, but not to create a website or start a scan.

The interface mirrors this. An unverified user reaches the dashboard and sees a persistent banner:

```
┌──────────────────────────────────────────────────────────┐
│  Verify your email address                               │
│                                                          │
│  We sent a link to priya@agency.example. Verify your     │
│  address to add websites and run scans.                  │
│                                                          │
│  [ Resend email ]                    Change address →    │
└──────────────────────────────────────────────────────────┘
```

Website and scan controls are disabled with the same explanation. This is `ARCHITECTURE.md` §13 applied: a control that always produces `403 email_not_verified` teaches the user the product is broken, so the constraint is shown instead of the error.

## 4.4 Verification Token Handling

```
/verify-email?token=evt_7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d
    │
    ▼
Read token from search params
    │
    ▼
POST /auth/email/verify
    │
    ▼
router.replace('/verify-email')     token removed from URL and history
    │
    ├── success ──► invalidate session ──► → /dashboard
    │
    └── invalid_verification_token ──► offer resend
```

The URL is replaced immediately after submission. A verification token in browser history survives in a shared screenshot, in a synced history, and in a back-button press — and it is a live credential until consumed.

---

# 5. Login and Session Establishment

## 5.1 Flow

```
/login
    │
    │  POST /auth/login  { email, password, client_type: "browser" }
    ▼
200 OK
    │  Set-Cookie: inspectwp_refresh=...  HttpOnly · Secure · SameSite=Strict
    │  body: { access_token, expires_in, user }
    ▼
setAccessToken(access_token)
    │
    ▼
scheduleProactiveRefresh(expires_in)
    │
    ▼
queryClient.setQueryData(queryKeys.users.me, user)
    │
    ▼
prefetch profile
    │
    ▼
→ validated redirect target, or /dashboard
```

## 5.2 Implementation

```ts
// features/auth/api/mutations.ts
"use client"
export function useLogin() {
  const qc = useQueryClient()
  const router = useRouter()
  const searchParams = useSearchParams()

  return useMutation({
    mutationFn: (input: LoginInput) => login(input),

    onSuccess: async (result) => {
      setAccessToken(result.access_token)
      scheduleProactiveRefresh(result.expires_in)

      qc.setQueryData(queryKeys.users.me, result.user)
      await qc.prefetchQuery({
        queryKey: queryKeys.profile.detail,
        queryFn: getProfile,
      })

      router.replace(safeRedirect(searchParams.get('redirect')) ?? '/dashboard')
    },
  })
}
```

## 5.3 Seeding the Session Cache

`../04_API/AUTHENTICATION.md` §7.2 embeds the user object in the login response specifically so the frontend can render an authenticated shell without a second request.

Writing it into the query cache with `setQueryData` means `AuthContext` — which reads `queryKeys.users.me` per `STATE_MANAGEMENT.md` §10.2 — resolves immediately. Without this, the dashboard would mount, `AuthContext` would report `loading`, and the shell would flash before the user's name appeared.

Prefetching the profile is what prevents a second flash: theme, density, and date format all come from `/profile`, and `THEMING.md` §7 explains why resolving them before first paint matters.

## 5.4 Login Failures

| Code | Presentation |
|------|-------------|
| `invalid_credentials` | Generic message on the form: "Email or password is incorrect" |
| `account_suspended` | Full message with a support contact link |
| `account_inactive` | Full message with a support contact link |
| `too_many_attempts` | Countdown derived from `Retry-After`; submit disabled |
| `validation_failed` | Field errors mapped to inputs |

The generic message for `invalid_credentials` is deliberate. `../04_API/AUTHENTICATION.md` §7.4 returns an identical response with identical timing whether the email exists or the password is wrong, and the interface must not undo that. "No account with that email" would reintroduce the existence oracle the API is careful to avoid.

```tsx
{error?.code === 'too_many_attempts' ? (
  <Alert variant="warning">
    Too many failed attempts. Try again in{' '}
    <Countdown seconds={error.retryAfter ?? 900} />.
  </Alert>
) : null}
```

The countdown uses `Retry-After` rather than a fixed guess, because the server's lockout window is authoritative and configurable.

---

# 6. Session Bootstrap on Page Load

## 6.1 The Problem

A page reload loses the in-memory access token. The refresh cookie survives. The application must determine, before rendering anything meaningful, whether a session exists.

Doing this badly produces the most visible authentication defect there is: a flash of the sign-in page for a user who is signed in, or a flash of the dashboard for a user who is not.

## 6.2 Flow

```
Page load
    │
    ▼
Middleware: refresh cookie present?
    │
    ├── no  ──►  → /login  (never reaches the client)
    │
    └── yes
         │
         ▼
    Client mounts · AuthContext status = "loading"
         │
         ▼
    POST /auth/refresh          the cookie is sent automatically
         │
    ┌────┴─────┐
    │          │
   200        401
    │          │
    ▼          ▼
setAccessToken   clearSession
seed session     → /login?redirect=<current>
status =
"authenticated"
    │
    ▼
Render the application
```

## 6.3 Implementation

```tsx
// store/auth.tsx
"use client"
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [bootstrapped, setBootstrapped] = useState(false)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      if (!getAccessToken()) {
        await refreshAccessToken()
      }
      if (!cancelled) setBootstrapped(true)
    })()
    return () => { cancelled = true }
  }, [])

  const query = useQuery({
    queryKey: queryKeys.users.me,
    queryFn: getCurrentUser,
    enabled: bootstrapped,
    staleTime: 30_000,
    gcTime: Infinity,
    retry: false,
  })

  // ...
}
```

The session query is gated on `bootstrapped`, so it does not fire before the token exists. Firing it first would produce a guaranteed `401`, a refresh, and a retry on every single page load — three round trips where one suffices.

## 6.4 Middleware Prevents the Common Flash

`ROUTING.md` §7 has middleware redirect a cookie-less request to `/login` before any client code runs. That handles the majority case — a genuinely signed-out visitor — without the client ever mounting.

The client bootstrap handles the remainder: a cookie that exists but is expired, revoked, or belongs to a deactivated account. That case cannot be detected on the edge without validating the token, which `ROUTING.md` §7.3 explains would add a round trip to every navigation.

## 6.5 The Loading Gate

While `status === 'loading'`, protected layouts render a shell skeleton rather than content or a redirect:

```tsx
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { status } = useAuth()
  if (status === 'loading') return <AppShellSkeleton />
  if (status === 'unauthenticated') return <SessionExpired />
  return <>{children}</>
}
```

Rendering the skeleton rather than nothing is what avoids the flash. The window is short — one refresh call — but on a slow connection it is long enough to see, and a page that flickers between states reads as unreliable.

---

# 7. Token Refresh

## 7.1 Two Paths

| Path | Trigger | Visible to the User |
|------|---------|---------------------|
| Proactive | Timer at `expires_in - 60s` | No |
| Reactive | A request returns `401 token_expired` | No |

Proactive refresh is the normal case. Reactive refresh is the safety net for a suspended laptop, a paused timer, or a clock skew.

## 7.2 Serialization Is Mandatory

`../04_API/AUTHENTICATION.md` §8.2 revokes an entire session family when a consumed refresh token is presented again, treating it as evidence of theft.

A dashboard mounting six widgets with an expired token would produce six concurrent refresh attempts. The first consumes the token; the remaining five present a consumed token; the session family is revoked; the user is signed out and shown a security notice about token reuse — for doing nothing but loading a page.

`../04_API/AUTHENTICATION.md` §8.5 provides a 10-second server-side grace window and, in the same section, requires the frontend to serialize refresh calls through a single shared promise. Relying on the grace window instead of serializing is not acceptable: the window is short by design so an attacker cannot depend on it, which means a slow network can exceed it.

`API_CLIENT.md` §9.2 holds the coordinator.

## 7.3 Proactive Timing

```
Access token issued          expires_in = 900s
        │
        ├──────────────────────────────────────► t = 840s
        │                                        refresh fires
        │
        └──────────────────────────────────────► t = 900s
                                                 token would expire
```

Sixty seconds of margin covers a slow refresh call, a briefly offline connection, and modest clock skew. Refreshing at the last second would leave no room for the refresh itself to fail and be retried.

The timer is cleared and rescheduled on every successful refresh, so a long session refreshes continuously without accumulating timers.

## 7.4 Suspended Tabs

A suspended laptop pauses the timer. On wake, the timer fires late and the token has already expired.

The reactive path handles it: the next request returns `401 token_expired`, one refresh runs, and the request retries. Because refresh is serialized, a wake that triggers several simultaneous refetches produces one refresh call.

TanStack Query's `refetchOnWindowFocus` and `refetchOnReconnect` (`STATE_MANAGEMENT.md` §4.1) mean the wake also refreshes the data, so the user returns to a current screen rather than an afternoon-old one.

## 7.5 Refresh Failure

```
POST /auth/refresh → 401
        │
        ▼
Cause distinguished by code
        │
        ├── token_expired          the refresh token itself expired
        ├── token_revoked          logout elsewhere, or password change
        ├── token_reuse_detected   theft suspected; family revoked
        ├── session_expired        180-day ceiling reached
        └── account_inactive       account archived or suspended
        │
        ▼
clearSession()
        │
        ▼
→ /login?redirect=<current>&reason=<code>
```

`reason` drives the message on the sign-in page:

| Reason | Message |
|--------|---------|
| `token_expired`, `session_expired` | "Your session expired. Please sign in again." |
| `token_revoked` | "You were signed out. Please sign in again." |
| `token_reuse_detected` | "For your security, we ended all sessions. Please sign in again." |
| `account_suspended` | "This account is suspended. Contact support." |

Naming the cause is worth the effort. A user who is silently returned to a sign-in page assumes a bug; a user told their session expired understands what happened and does not file a ticket.

---

# 8. Logout

## 8.1 Single Session

```
User selects Sign out
    │
    │  POST /auth/logout
    ▼
204 No Content
    │  Set-Cookie: inspectwp_refresh=; Max-Age=0
    ▼
setAccessToken(null)
clearRefreshTimer()
queryClient.clear()
    │
    ▼
→ /login
```

## 8.2 Local State Is Cleared Regardless of the Response

```ts
export function useLogout() {
  const qc = useQueryClient()
  const router = useRouter()

  return useMutation({
    mutationFn: () => logout(),
    onSettled: () => {
      setAccessToken(null)
      clearRefreshTimer()
      qc.clear()
      router.replace('/login')
    },
  })
}
```

`onSettled` rather than `onSuccess`. A user who clicks sign out on a failing network must still be signed out locally — leaving them apparently authenticated because a request failed is both confusing and a real risk on a shared machine.

`../04_API/AUTHENTICATION.md` §11.1 makes logout idempotent, so a retry after a network failure is harmless.

## 8.3 The Cache Must Be Cleared

`queryClient.clear()` is not optional. The cache holds the previous user's findings, websites, and reports. Without clearing, signing in as a different user on the same machine would briefly render the previous user's data from cache before refetches complete.

That is a cross-tenant data exposure caused entirely by the client, on an API that did everything correctly.

## 8.4 Logout Everywhere

```
POST /auth/logout-all
```

Offered in `/settings/security` alongside the session list, and always offered after a password change. `../04_API/AUTHENTICATION.md` §11.2 revokes every refresh token and deny-lists every access token for the user.

`SETTINGS_PAGE.md` §7 specifies the session management interface.

---

# 9. Password Reset and Change

## 9.1 Reset — Unauthenticated

```
/forgot-password
    │
    │  POST /auth/password/forgot
    ▼
202 Accepted
    │
    ▼
"If an account exists for that address, a reset link has been sent."
```

The message is non-committal because the API response is. `../04_API/AUTHENTICATION.md` §9.1 deliberately does not disclose whether the address exists, and the interface must not infer it — showing "No account found" would reintroduce the existence oracle.

```
/reset-password?token=prt_4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c
    │
    ▼
Read token · POST /auth/password/reset
    │
    ▼
router.replace('/reset-password')
    │
    ▼
→ /login?reset=1
```

As with verification, the token is consumed immediately and stripped from the URL.

`../04_API/AUTHENTICATION.md` §9.3 revokes every session on reset, so the user must sign in again. The interface says so rather than attempting to continue.

## 9.2 Change — Authenticated

```
/settings/security
    │
    │  POST /users/me/password
    │  { current_password, new_password, revoke_other_sessions: true }
    ▼
200 OK
    │  new access token + rotated refresh cookie
    ▼
setAccessToken(result.access_token)
scheduleProactiveRefresh(result.expires_in)
invalidate auth.sessions
    │
    ▼
"Password updated. 3 other sessions were signed out."
```

Two behaviours are worth noting.

**The current password is required** even though the user holds a valid session. `../04_API/users.md` §7.3 explains why: a session proves possession, not knowledge, and without this a stolen fifteen-minute token becomes permanent account takeover.

**The current session survives.** `../04_API/users.md` §7.2 returns a fresh token pair so the user is not signed out of the tab they just used. The interface adopts the new token silently and reports how many other sessions ended.

---

# 10. Route Protection

## 10.1 Three Layers

```
Layer 1 — Middleware                    edge
   Refresh cookie present?
   Navigation optimization only
        │
        ▼
Layer 2 — Client session gate           browser
   RequireAuth · loading · unauthenticated
   Prevents rendering a broken shell
        │
        ▼
Layer 3 — API authorization             server
   Six ordered stages per request
   THE authorization boundary
```

## 10.2 Only Layer 3 Is Authorization

This is the point of the section. Layers 1 and 2 exist to avoid rendering the wrong thing. Neither protects data.

`../04_API/AUTHENTICATION.md` §13 runs authenticate, role, email verification, ownership, plan, and state checks on every request, re-deriving ownership from the database each time. A user who bypasses the client entirely — a fabricated cookie, a modified bundle, a direct `curl` — faces the same six stages.

The consequence for frontend work is that client-side checks may be added for user experience and must never be trusted for correctness. Hiding the administrator navigation is courtesy; the `403` from `/admin/users` is the control.

## 10.3 Capability Gating

Beyond authentication, the interface gates on capability so users do not meet avoidable errors.

| Capability | Source | When Unavailable |
|------------|--------|------------------|
| Create website | `email_verified` | Disabled with a verify prompt |
| Start scan | `email_verified`, website `verification_status`, quota | Disabled with the specific reason |
| Executive report | `role` | Hidden with an upgrade note |
| Administrator pages | `role` | Navigation hidden |
| Add project or website | Plan limits from `/users/me/quotas` | Disabled with an upgrade path |

```tsx
export function useCanStartScan(website: Website) {
  const { isEmailVerified } = useAuth()
  const { data: quotas } = useQuotas()

  if (!isEmailVerified)
    return { allowed: false, reason: 'email_not_verified' as const }
  if (website.verification_status !== 'verified')
    return { allowed: false, reason: 'website_not_verified' as const }
  if (website.status === 'archived')
    return { allowed: false, reason: 'website_archived' as const }
  if (quotaExhausted(quotas, 'full_scans_per_month'))
    return { allowed: false, reason: 'scan_quota_exceeded' as const }

  return { allowed: true } as const
}
```

The reasons mirror the API's gate sequence in `../04_API/scans.md` §5.4 in the same order, so the client's explanation matches what the server would have said.

---

# 11. The Unauthorized Flow

## 11.1 Mid-Session Expiry

```
User is working
    │
    ▼
Request → 401 (not token_expired)
    │
    ▼
Session cannot be recovered
    │
    ▼
Modal, not a redirect
    │
    ┌──────────────────────────────────┐
    │  Your session ended               │
    │                                   │
    │  Sign in again to continue.       │
    │  Unsaved changes may be lost.     │
    │                                   │
    │            [ Sign in ]            │
    └──────────────────────────────────┘
    │
    ▼
→ /login?redirect=<current>
```

A modal rather than an immediate redirect. A user mid-way through a form deserves to know why they are being moved, and an unexplained jump to a sign-in page loses their work without acknowledgement. The modal is not dismissible, since nothing on the page will function.

## 11.2 Redirect Validation

```ts
export function safeRedirect(target: string | null): string | null {
  if (!target) return null
  if (!target.startsWith('/')) return null       // absolute URL
  if (target.startsWith('//')) return null       // protocol-relative
  if (target.includes('\\')) return null         // backslash tricks
  if (/^\/+[a-z][a-z0-9+.-]*:/i.test(target)) return null  // embedded scheme
  return target
}
```

An unvalidated `redirect` parameter is an open redirect, which turns the sign-in page into a phishing relay: a link to `inspectwp.com/login?redirect=https://evil.example` would send a user who has just entered credentials to an attacker's page carrying the trust of the InspectWP domain.

Only relative paths beginning with a single `/` are accepted.

## 11.3 Post-Login Restoration

```
/findings?severity=critical  →  401
        │
        ▼
→ /login?redirect=%2Ffindings%3Fseverity%3Dcritical
        │
        ▼
Sign in
        │
        ▼
→ /findings?severity=critical
```

Filters survive because `ROUTING.md` §10 keeps them in the URL. The user returns to the exact view they lost, which is the practical payoff of that decision.

---

# 12. Multi-Tab Behaviour

## 12.1 What Is and Is Not Shared

| Item | Shared Across Tabs | Why |
|------|:------------------:|-----|
| Refresh cookie | ✔ | Cookies are per-origin |
| Access token | ✖ | Per-tab memory |
| Query cache | ✖ | Per-tab |
| Refresh timer | ✖ | Per-tab |

Each tab holds its own access token and refreshes independently.

## 12.2 Independent Refresh Is Safe

Two tabs refreshing at different times is not a reuse problem: each refresh presents the *current* cookie, consumes it, and receives a new one, which the browser stores for both tabs. Rotation is sequential across the origin.

The hazard is two tabs refreshing *simultaneously* with the same cookie value. `API_CLIENT.md` §9.2 serializes within a tab; across tabs the server's 10-second grace window (`../04_API/AUTHENTICATION.md` §8.5) covers the narrow remaining race. Staggering proactive refresh by a small random offset per tab reduces the collision probability further.

## 12.3 Logout Propagation

Signing out in one tab clears the cookie for the origin. Other tabs keep working until their access token expires, then fail to refresh and show the session-ended modal.

A `BroadcastChannel` makes this immediate:

```ts
const channel = new BroadcastChannel('inspectwp-auth')

channel.onmessage = (event) => {
  if (event.data.type === 'logout') {
    setAccessToken(null)
    clearRefreshTimer()
    queryClient.clear()
    router.replace('/login?reason=signed_out_elsewhere')
  }
}
```

This is a genuine improvement rather than polish. On a shared machine, a user who signs out expects every tab to be signed out — leaving a dashboard full of security findings visible in a background tab is a real disclosure.

---

# 13. Security Checklist

Client-side obligations. Server-side controls are in `../04_API/AUTHENTICATION.md` §15.

| Requirement | Implementation |
|-------------|----------------|
| Access token never persisted | Module-level variable only |
| Access token not in React state | Invisible to DevTools |
| Refresh token unreadable by scripts | `HttpOnly` cookie, set by the server |
| Refresh cookie sent narrowly | `Path=/api/v1/auth` |
| Cross-site refresh impossible | `SameSite=Strict` |
| Refresh serialized per tab | Shared promise |
| One retry per refresh | `_isRetry` guard |
| Tokens never logged | Redacted in all client logging |
| Tokens never in URLs | Emailed tokens consumed and stripped |
| Redirects validated | `safeRedirect` allows relative paths only |
| Cache cleared on logout | `queryClient.clear()` |
| Local state cleared even on failure | `onSettled` |
| Logout propagated across tabs | `BroadcastChannel` |
| Sessions visible to the user | `/settings/security` |
| Password change requires current password | Enforced by the form and the API |
| Existence never disclosed | Generic login, reset, and resend messages |

---

# 14. Testing Requirements

| Test | Assertion |
|------|-----------|
| Access token absent from storage | No token in `localStorage` or `sessionStorage` after login |
| Bootstrap with a valid cookie | Session restores without a visible sign-in flash |
| Bootstrap with an invalid cookie | Redirects to `/login` with a reason |
| Concurrent refresh | Six simultaneous `401`s produce one refresh call |
| Single retry | A refreshed request that fails again does not refresh twice |
| Proactive refresh | A timer fires at `expires_in - 60` |
| Suspended tab | An expired token recovers through the reactive path |
| Logout clears cache | No previous-user data is readable after sign-out |
| Logout on network failure | Local state still cleared |
| Logout propagation | A second tab signs out via `BroadcastChannel` |
| Redirect validation | Absolute, protocol-relative, and scheme-bearing targets are rejected |
| Redirect restoration | Filters survive the sign-in round trip |
| Verification gating | Website and scan controls disabled for unverified users |
| Login error uniformity | Unknown email and wrong password render identically |
| Lockout countdown | Derived from `Retry-After` |
| Token stripped from URL | Verification and reset tokens absent from history |
| Password change keeps the session | The current tab remains signed in |
| Reset ends all sessions | Sign-in required afterwards |

The concurrent refresh test is the most important one here. Its failure mode is not a broken page but a user signed out with a security warning for loading a dashboard, and it only manifests under timing that manual testing rarely reproduces.

---

# 15. Summary

The InspectWP frontend holds the access token in a module-level variable and nothing else. `localStorage` is readable by any script on the origin, so persisting it there would mean a single injection yields a durable credential; keeping it in memory means an injected script can act while it runs but cannot exfiltrate a token, and the cost of a page reload is one silent refresh.

The refresh token is an `HttpOnly`, `SameSite=Strict` cookie scoped to `/api/v1/auth`, so JavaScript cannot read it, data endpoints never receive it, and cross-site requests cannot trigger a refresh — which is what removes the need for a separate CSRF token.

Refresh is serialized through a single shared promise, and this is the design's least obvious requirement. `../04_API/AUTHENTICATION.md` §8.2 treats a replayed refresh token as evidence of theft and revokes the whole session family. A dashboard mounting six widgets with an expired token would, without serialization, sign the user out and show them a security warning for doing nothing but loading a page.

Route protection runs at three layers, and only the third is authorization. Middleware checks for a cookie to avoid rendering a shell for an obviously signed-out visitor; the client gate avoids a flash between states; and the API's six ordered stages are the actual boundary, re-deriving ownership on every request. Client-side capability gating exists so users meet an explanation rather than a `403` — but every one of those checks is courtesy, and the server is what makes them true.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `API_CLIENT.md`
- `STATE_MANAGEMENT.md`
- `FORMS.md`
- `ERROR_BOUNDARIES.md`
- `SETTINGS_PAGE.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/users.md`
- `../04_API/scans.md`
- `../04_API/ERROR_HANDLING.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../08_SECURITY/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Authentication Flow specification |
