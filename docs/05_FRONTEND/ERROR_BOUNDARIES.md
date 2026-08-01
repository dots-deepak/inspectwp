# InspectWP - Error Boundaries

**Project:** InspectWP  
**Document:** Error Boundaries & Recovery  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how the InspectWP web application contains failure, what it shows the user when something breaks, and how a user recovers without reloading the page.

The governing principle is blast radius. A dashboard has six independent widgets, each reading a different endpoint. If one of them fails, the correct outcome is five working widgets and one error card — not a blank page. Conversely, a session that cannot be recovered must not leave the user clicking on controls that will never respond.

`../04_API/ERROR_HANDLING.md` §5 gives every failure a stable code and an architectural category, and `../04_API/ERROR_HANDLING.md` §7 declares whether retrying can help. This document is how that structured information becomes an interface a user can act on rather than a generic apology.

---

# 2. Scope

## In Scope

- The four containment levels
- React error boundaries and Next.js `error.tsx`
- Suspense boundaries and their relationship to errors
- Query error handling at the component level
- Error state components and their content
- Retry interfaces
- Not-found handling
- Error reporting and correlation
- Recovery paths per error category

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Error object structure and code registry | `../04_API/ERROR_HANDLING.md` |
| Typed client errors and retry classification | `API_CLIENT.md` §7, §8 |
| Query retry configuration | `STATE_MANAGEMENT.md` §4 |
| Form field errors | `FORMS.md` §7 |
| Table error states | `TABLES.md` §10 |
| Session expiry | `AUTH_FLOW.md` §11 |

---

# 3. The Four Levels

```
┌──────────────────────────────────────────────────────────────┐
│ Level 1 — Field                                              │
│ A single input failed validation.                            │
│ Inline message; the rest of the form is untouched.            │
│ Owner: FORMS.md §7                                            │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Level 2 — Component                                          │
│ One widget's query failed.                                    │
│ Inline error card with retry; the page is intact.             │
│ Owner: §5                                                     │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Level 3 — Route Segment                                      │
│ A render error escaped a component.                           │
│ error.tsx replaces the segment; the shell survives.           │
│ Owner: §6                                                     │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Level 4 — Application                                        │
│ The shell, a provider, or the session failed.                  │
│ Full-page error with request_id.                              │
│ Owner: §6.4                                                   │
└──────────────────────────────────────────────────────────────┘
```

## 3.1 Choosing a Level

| Failure | Level |
|---------|------:|
| Invalid email in a form | 1 |
| Dashboard widget query failed | 2 |
| Findings table query failed | 2 |
| Evidence panel query failed | 2 |
| A component threw during render | 3 |
| The route's primary resource is unavailable | 3 |
| A provider failed to initialize | 4 |
| The session cannot be resolved | 4 |
| The query client failed to construct | 4 |

## 3.2 Most Failures Belong at Level 2

Nearly every failure in this application is a failed query, and a failed query is a component-level concern.

This matters because the default instinct is to let errors bubble. TanStack Query is configured with `throwOnError: false` (`STATE_MANAGEMENT.md` §4.1) specifically to prevent that: a query error becomes a value the component inspects rather than an exception that escalates to a route boundary and blanks the screen.

A dashboard where one slow endpoint takes down five working widgets is a worse product than one that shows five results and one retry button.

---

# 4. Error Boundaries and Suspense

## 4.1 What Each Catches

| Mechanism | Catches | Does Not Catch |
|-----------|---------|----------------|
| React error boundary | Render, lifecycle, and constructor errors in children | Event handlers, async code, server component errors |
| Next.js `error.tsx` | The above, plus errors thrown in Server Components | Errors in `layout.tsx` at the same level |
| Suspense boundary | Pending states, not errors | Errors — needs a paired boundary |
| Query `isError` | API failures | Render errors |

## 4.2 Boundaries Do Not Catch Async Errors

```tsx
// ❌ never reaches an error boundary
function Component() {
  useEffect(() => {
    void fetchSomething()   // rejection is unhandled
  }, [])
}

// ✅ becomes state the component inspects
function Component() {
  const query = useSomething()
  if (query.isError) return <ErrorState error={query.error} onRetry={query.refetch} />
}
```

This is the reason query errors are handled explicitly at Level 2 rather than relied upon to bubble. An error boundary around a component that fetches in an effect catches nothing.

## 4.3 Suspense Needs a Paired Boundary

```tsx
<ErrorBoundary fallback={<WidgetError />}>
  <Suspense fallback={<WidgetSkeleton />}>
    <SecurityScoreCard />
  </Suspense>
</ErrorBoundary>
```

Suspense handles pending; the boundary handles failure. A Suspense boundary alone leaves an error to escalate past it.

`ARCHITECTURE.md` §5.3 streams dashboard widgets behind independent Suspense boundaries, and each one is paired.

---

# 5. Level 2 — Component Errors

## 5.1 The Standard Shape

```tsx
export function SecurityScoreCard({ websiteId }: { websiteId: string }) {
  const query = useWebsiteOverview(websiteId)

  if (query.isLoading) return <ScoreCardSkeleton />

  if (query.isError) {
    return (
      <Card>
        <CardContent>
          <ErrorState
            error={query.error}
            onRetry={query.refetch}
            isRetrying={query.isRefetching}
            context="security score"
          />
        </CardContent>
      </Card>
    )
  }

  return <ScoreDisplay overview={query.data} />
}
```

The card frame is preserved so the dashboard grid does not reflow. A widget that vanishes on error shifts every widget below it, which `PERFORMANCE.md` §11 tracks as layout shift and which makes an already-degraded page feel broken.

## 5.2 The `ErrorState` Component

```tsx
export interface ErrorStateProps {
  error: ApiError
  onRetry?: () => void
  isRetrying?: boolean
  context?: string
  compact?: boolean
}
```

```tsx
export function ErrorState({ error, onRetry, isRetrying, context }: ErrorStateProps) {
  const presentation = errorPresentation(error)

  return (
    <div className="flex flex-col items-center gap-3 py-6 text-center" role="alert">
      <presentation.Icon className="size-8 text-muted-foreground" aria-hidden="true" />

      <div className="space-y-1">
        <p className="text-sm font-medium">{presentation.title(context)}</p>
        <p className="text-xs text-muted-foreground">{presentation.body}</p>
      </div>

      {presentation.action ? <presentation.action /> : null}

      {onRetry && isRetryableError(error) ? (
        <Button size="sm" variant="outline" onClick={onRetry} disabled={isRetrying}>
          {isRetrying ? <Loader2 className="mr-2 size-3.5 animate-spin" /> : null}
          Try again
        </Button>
      ) : null}

      {shouldShowRequestId(error) ? (
        <p className="font-mono text-2xs text-muted-foreground">
          Reference: {error.requestId}
        </p>
      ) : null}
    </div>
  )
}
```

## 5.3 The Retry Button Appears Only When Retrying Can Help

`isRetryableError` consults the classification in `API_CLIENT.md` §8.1, derived from the `Retry` column in `../04_API/ERROR_HANDLING.md` §8.

| Error | Retry Button |
|-------|:------------:|
| `internal_error`, `service_unavailable` | ✔ |
| `database_unavailable`, `queue_unavailable` | ✔ |
| Network failure, timeout | ✔ |
| `rate_limit_exceeded` | ✔ with a countdown |
| `resource_not_found` | ✖ |
| `permission_denied` | ✖ |
| `validation_failed` | ✖ |
| `email_not_verified` | ✖ — offers verification instead |
| `scan_quota_exceeded` | ✖ — offers upgrade instead |

A retry button on a `403` is a button that fails identically every time. Offering it teaches the user the product is unreliable, when in fact the product is working correctly and refusing an unpermitted action.

## 5.4 Presentation by Code, Then Category

```ts
export function errorPresentation(error: ApiError) {
  switch (error.code) {
    case 'resource_not_found':
      return { Icon: FileQuestion, title: () => 'Not found',
               body: 'This item no longer exists or is not available to you.' }

    case 'email_not_verified':
      return { Icon: MailWarning, title: () => 'Verify your email',
               body: 'Verify your email address to use this feature.',
               action: ResendVerificationButton }

    case 'website_not_verified':
      return { Icon: ShieldQuestion, title: () => 'Website not verified',
               body: 'Verify ownership of this website before scanning it.',
               action: VerifyWebsiteButton }

    case 'scan_quota_exceeded':
      return { Icon: Gauge, title: () => 'Scan limit reached',
               body: quotaMessage(error), action: UpgradeButton }

    case 'plan_limit_exceeded':
      return { Icon: Lock, title: () => 'Plan limit reached',
               body: error.message, action: UpgradeButton }

    case 'rate_limit_exceeded':
      return { Icon: Clock, title: () => 'Too many requests',
               body: retryAfterMessage(error) }
  }

  switch (error.category) {
    case 'authorization':
      return { Icon: Lock, title: () => 'Not available',
               body: 'You do not have access to this.' }

    case 'validation':
      return { Icon: AlertCircle, title: () => 'Could not load',
               body: 'The request was not valid.' }

    case 'business':
      return { Icon: AlertTriangle, title: () => 'Cannot continue',
               body: error.message }

    case 'network':
    case 'timeout':
      return { Icon: WifiOff, title: () => 'Connection problem',
               body: 'Check your connection and try again.' }

    default:
      return { Icon: AlertTriangle, title: (c?: string) =>
                 c ? `Could not load ${c}` : 'Something went wrong',
               body: 'Something went wrong on our side. We have been notified.' }
  }
}
```

The category fallback is what makes new error codes safe. `../04_API/VERSIONING.md` §4.1 permits added codes within a major version, and a client that failed closed on an unrecognized code would break on any additive release.

## 5.5 Errors Carry Their Remedy

The distinctive property of this mapping is that recoverable business failures offer the action that resolves them rather than only describing the problem.

| Error | Action Offered |
|-------|----------------|
| `email_not_verified` | Resend verification email |
| `website_not_verified` | Go to verification |
| `scan_quota_exceeded` | View plans, with the reset date shown |
| `plan_limit_exceeded` | View plans |
| `report_not_ready` | Poll automatically; no action needed |
| `scan_already_running` | Link to the running scan |

`../04_API/ERROR_HANDLING.md` §4.3 populates `details` with exactly what these actions need — `scan_already_running` names the blocking `running_scan_id` so the interface can link directly to it, and `scan_quota_exceeded` carries `resets_at` and `upgrade_url`.

The API went to that trouble so the client would not have to guess. Rendering only `error.message` and ignoring `details` wastes it.

## 5.6 Compact Errors in Dense Contexts

```tsx
<ErrorState error={error} onRetry={refetch} compact />
```

```
⚠ Could not load  ·  Retry
```

Used in table cells, sidebar counters, and inline badges where a full error block would break the layout. The full error remains available on hover or focus.

---

# 6. Level 3 and 4 — Route and Application

## 6.1 Boundary Placement

```
app/
├── error.tsx                         Level 4 — application
├── global-error.tsx                  Level 4 — root layout failure
├── not-found.tsx                     shared not-found
│
└── (app)/
    ├── error.tsx                     Level 3 — inside the shell
    ├── dashboard/error.tsx
    ├── websites/
    │   ├── error.tsx
    │   └── [websiteId]/
    │       ├── error.tsx             Level 3 — website subtree
    │       ├── not-found.tsx
    │       └── findings/error.tsx    Level 3 — findings tab only
    ├── findings/error.tsx
    ├── scans/[scanId]/error.tsx
    └── reports/error.tsx
```

## 6.2 Boundary Depth Determines What Survives

| Boundary | Survives |
|----------|----------|
| `(app)/error.tsx` | Sidebar and header |
| `websites/[websiteId]/error.tsx` | Shell, website header, tabs |
| `websites/[websiteId]/findings/error.tsx` | All of the above, only the tab panel replaced |

The deepest boundary is placed at the most granular useful point. A failure in the findings tab leaves the website header and tab navigation intact, so the user can move to the scans tab instead of reloading the page. `ROUTING.md` §12 records the placement.

## 6.3 Route Error Boundary

```tsx
// app/(app)/websites/[websiteId]/findings/error.tsx
"use client"
export default function FindingsError({
  error,
  reset,
}: {
  error: Error & { digest?: string }
  reset: () => void
}) {
  useEffect(() => { reportError(error, { boundary: 'website-findings' }) }, [error])

  return (
    <Card>
      <CardContent className="py-10">
        <div className="flex flex-col items-center gap-4 text-center" role="alert">
          <AlertTriangle className="size-10 text-muted-foreground" aria-hidden="true" />
          <div className="space-y-1">
            <h2 className="text-lg font-medium">Could not load findings</h2>
            <p className="text-sm text-muted-foreground">
              Something went wrong on our side. We have been notified.
            </p>
          </div>
          <div className="flex gap-2">
            <Button onClick={reset}>Try again</Button>
            <Button variant="outline" asChild>
              <Link href={`/websites/${websiteId}`}>Back to overview</Link>
            </Button>
          </div>
          {error.digest ? (
            <p className="font-mono text-2xs text-muted-foreground">
              Reference: {error.digest}
            </p>
          ) : null}
        </div>
      </CardContent>
    </Card>
  )
}
```

`reset` re-renders the segment without a full page reload. It is the right first offer: many render errors are transient, caused by a specific data shape that a refetch resolves.

The secondary action navigates upward, so a user whose retry fails is not stuck.

## 6.4 Application Boundary

```tsx
// app/error.tsx
"use client"
export default function AppError({ error, reset }) {
  useEffect(() => { reportError(error, { boundary: 'application' }) }, [error])

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-6 px-4 text-center">
      <ShieldAlert className="size-12 text-muted-foreground" aria-hidden="true" />
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold">Something went wrong</h1>
        <p className="max-w-md text-sm text-muted-foreground">
          We hit an unexpected problem. Your data is safe. Try again, or return
          to the dashboard.
        </p>
      </div>
      <div className="flex gap-3">
        <Button onClick={reset}>Try again</Button>
        <Button variant="outline" asChild><Link href="/dashboard">Dashboard</Link></Button>
      </div>
      {error.digest ? (
        <p className="font-mono text-xs text-muted-foreground">
          Reference: {error.digest}
        </p>
      ) : null}
    </div>
  )
}
```

"Your data is safe" is deliberate. A user seeing a full-page error in a security auditing tool reasonably wonders whether their scan history survived. It did: `ADR-010` makes completed scans and findings immutable, and a client render error cannot touch them. Saying so costs one sentence and removes a real worry.

## 6.5 Global Error Boundary

```tsx
// app/global-error.tsx
"use client"
export default function GlobalError({ error, reset }) {
  return (
    <html lang="en">
      <body>
        <div style={{ padding: '4rem 1rem', textAlign: 'center', fontFamily: 'system-ui' }}>
          <h1>InspectWP is temporarily unavailable</h1>
          <p>Please reload the page. If the problem continues, contact support.</p>
          <button onClick={reset}>Reload</button>
        </div>
      </body>
    </html>
  )
}
```

This catches a failure in the root layout, which means providers may not have mounted. It therefore renders its own `<html>` and `<body>`, uses inline styles rather than Tailwind classes, and imports nothing from the design system.

Depending on the design system here would be a boundary that fails to render when the design system is what failed.

---

# 7. Not Found

## 7.1 One Screen for Two Situations

`../04_API/API_GUIDELINES.md` §13.4 returns `404 resource_not_found` both for a resource that does not exist and for one belonging to another tenant, so that UUIDs cannot be used to enumerate other customers' data.

The interface must not distinguish them either.

```tsx
// app/(app)/websites/[websiteId]/not-found.tsx
export default function WebsiteNotFound() {
  return (
    <EmptyState
      icon={FileQuestion}
      title="Website not found"
      description="This website does not exist, or it is not available to your account."
      action={<Button asChild><Link href="/websites">All websites</Link></Button>}
    />
  )
}
```

The wording covers both cases without revealing which applies. Rendering "You do not have access to this website" would confirm the website exists, which is precisely the disclosure the API's `404`-over-`403` rule prevents.

`ROUTING.md` §8.3 records the same requirement.

## 7.2 Triggering Not Found

```tsx
if (query.isError && query.error.code === 'resource_not_found') {
  notFound()
}
```

`notFound()` renders the nearest `not-found.tsx`, keeping the shell and any parent layout intact.

## 7.3 Retention Is Not Not-Found

`../04_API/scans.md` §15.1 returns `403 plan_limit_exceeded` — not `404` — for a scan outside a Free User's retention window, because the data exists and is preserved.

```tsx
if (error.code === 'plan_limit_exceeded' && error.details?.quota === 'scan_history_days') {
  return <RetentionLimitState resetsWith="upgrade" />
}
```

```
┌──────────────────────────────────────────────────────┐
│                      🔒                              │
│            This scan is outside your                 │
│              history window                          │
│                                                      │
│   Your plan includes 90 days of scan history. This    │
│   scan is preserved and will be available if you      │
│   upgrade.                                           │
│                                                      │
│                 [ View plans ]                       │
└──────────────────────────────────────────────────────┘
```

Saying "preserved" is accurate and important. `../03_DATABASE/scan_sessions.md` §18 makes completed scans permanent, and telling a user their history was deleted would be false — and would undermine the immutability guarantee the product is built on.

---

# 8. Suspense and Streaming

## 8.1 Boundary Granularity

```tsx
export default function DashboardPage() {
  return (
    <PageContainer>
      <PageHeader title="Dashboard" />

      <div className="grid gap-6 lg:grid-cols-3">
        <ErrorBoundary fallback={<WidgetError context="security score" />}>
          <Suspense fallback={<ScoreCardSkeleton />}><SecurityScoreCard /></Suspense>
        </ErrorBoundary>

        <ErrorBoundary fallback={<WidgetError context="risk breakdown" />}>
          <Suspense fallback={<BreakdownSkeleton />}><RiskBreakdown /></Suspense>
        </ErrorBoundary>

        <ErrorBoundary fallback={<WidgetError context="quota" />}>
          <Suspense fallback={<QuotaSkeleton />}><QuotaCard /></Suspense>
        </ErrorBoundary>
      </div>

      <ErrorBoundary fallback={<WidgetError context="recent scans" />}>
        <Suspense fallback={<TableSkeleton rows={5} />}><RecentScansTable /></Suspense>
      </ErrorBoundary>
    </PageContainer>
  )
}
```

Independent boundaries mean a slow widget delays only itself and a failing widget replaces only itself. This is what makes the 500 ms dashboard target in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 achievable as perceived performance.

## 8.2 Skeletons Match Their Content

A skeleton reproduces the shape of what replaces it, per `ARCHITECTURE.md` §11.2. A mismatched skeleton causes layout shift when real content arrives, which is both a Core Web Vitals regression (`PERFORMANCE.md` §11) and a page that appears to jump while loading.

## 8.3 Loading and Error Are Mutually Exclusive

```tsx
if (query.isLoading) return <Skeleton />
if (query.isError) return <ErrorState error={query.error} />
return <Content data={query.data} />
```

Checked in that order, never combined. A component that renders a skeleton and an error simultaneously is showing two contradictory states.

---

# 9. Reporting

## 9.1 What Is Reported

| Error | Reported |
|-------|:--------:|
| Render error caught by a boundary | ✔ |
| `500`, `502`, `503`, `504` | ✔ |
| Network failure, timeout | ✔ sampled |
| `422 validation_failed` | ✖ |
| `401`, `403` | ✖ |
| `404` | ✖ |
| `409` business conflicts | ✖ |
| `429` rate limits | ✔ sampled |

Client errors are expected behaviour and are already logged server-side at `INFO` level per `../04_API/ERROR_HANDLING.md` §10.1. Reporting them from the client would bury the failures that need attention under noise nobody can act on.

## 9.2 Report Contents

```ts
export function reportError(error: unknown, context: Record<string, unknown>) {
  const payload = {
    message: error instanceof Error ? error.message : String(error),
    stack: error instanceof Error ? error.stack : undefined,
    digest: (error as { digest?: string }).digest,
    requestId: error instanceof ApiError ? error.requestId : undefined,
    errorCode: error instanceof ApiError ? error.code : undefined,
    category: error instanceof ApiError ? error.category : undefined,
    route: window.location.pathname,
    userId: getCurrentUserId(),
    release: process.env.NEXT_PUBLIC_RELEASE,
    ...context,
  }
  // dispatch
}
```

`requestId` is the field that matters. It correlates the client-side report with the API and worker logs, and `../04_API/ERROR_HANDLING.md` §10.3 makes that identifier the entry point to the whole support workflow.

## 9.3 What Is Never Reported

| Excluded | Reason |
|----------|--------|
| Access and refresh tokens | Credentials |
| Password fields | Credentials |
| Full request or response bodies | May contain evidence and customer data |
| Evidence content | May contain secrets from a scanned site |
| Website URLs and domains | Customer-identifying |
| Email addresses | Personal data |

`route` uses the path template — `/websites/[websiteId]` — rather than the resolved path, so identifiers do not leak into a third-party error service. `../04_API/ERROR_HANDLING.md` §10.2 forbids logging tokens and sensitive bodies server-side, and the client applies the same rule.

Evidence exclusion is specific to this product: `../04_API/findings.md` §6.5 redacts secret-shaped values in evidence precisely because an exposed `.env` file is a Critical finding, and shipping that content to an error aggregator would move the exposure rather than report it.

---

# 10. Recovery by Category

| Category | Automatic | Interface Offers |
|----------|-----------|------------------|
| `validation` | None | Field messages, or a not-found screen |
| `authentication` | Refresh once on `token_expired` | Sign-in modal otherwise |
| `authorization` | None | The specific remedy: verify, upgrade |
| `business` | Retry where `safe` | The resolving action |
| `scanner` | Worker retries up to 3 times | Rescan, with guidance |
| `ai` | None | Nothing — the section is omitted |
| `database` | Retry with backoff | Retry button |
| `infrastructure` | Retry with backoff | Retry button, `request_id` |
| `external_service` | Retry with backoff | Retry button |
| `network` | Retry on reconnect | Offline notice |

## 10.1 AI Failures Are Invisible

```tsx
{summary.ai_summary.available ? <AiSummaryCard summary={summary.ai_summary} /> : null}
```

No error, no empty card, no "AI unavailable" banner.

`../04_API/scans.md` §12.4 and `../04_API/RATE_LIMITING.md` §9.2 make AI content supplementary: a scan, its findings, its score, and its report are complete and correct without it. Surfacing an error for an optional enhancement teaches the user to distrust a page that is working perfectly.

`STATE_MANAGEMENT.md` §12.2 records the same rule.

## 10.2 Scan Failures Are Not Request Failures

`../04_API/ERROR_HANDLING.md` §5.2 reports a failed scan on the resource with `200 OK`, because reading a failed scan is a successful read.

```tsx
if (scan.scan_status === 'failed' && scan.failure) {
  return <ScanFailureCard failure={scan.failure} onRescan={handleRescan} />
}
```

```
┌────────────────────────────────────────────────────────────┐
│  ⚠  Scan failed                                            │
│                                                            │
│  The website did not respond within the connection          │
│  timeout.                                                   │
│                                                            │
│  Confirm the website is publicly reachable and not          │
│  blocking automated requests. If a firewall or WAF is        │
│  in place, allowlist the InspectWP scanner.                  │
│                                                            │
│  3 attempts · failed during HTTP checks                     │
│                                                            │
│                                        [ Try again ]        │
└────────────────────────────────────────────────────────────┘
```

The guidance text comes from `failure.guidance`, which the API supplies for exactly this purpose. `../04_API/scans.md` §8.2 explains why: a scan failure is frequently something the *website owner* must fix — a WAF blocking the scanner, an unreachable host, a TLS misconfiguration — and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 requires that users are never left wondering how to resolve an issue.

The retry button appears only when `failure.retryable` is `true`.

## 10.3 Offline

```tsx
const isOnline = useOnlineStatus()

{!isOnline ? (
  <div className="sticky top-0 z-50 bg-muted px-4 py-2 text-center text-xs" role="status">
    You are offline. Changes will not be saved until the connection returns.
  </div>
) : null}
```

TanStack Query's `refetchOnReconnect` (`STATE_MANAGEMENT.md` §4.1) refreshes data when connectivity returns, so no manual retry is needed.

Mutations are blocked while offline rather than queued. An optimistic scan creation that fails on reconnect would leave the user believing a scan was queued when none was — and `../04_API/scans.md` §5.4 gates scan creation on quota and concurrency checks that cannot be evaluated offline.

## 10.4 Stale Data Beats an Error

```tsx
{query.isError && query.data ? (
  <div className="flex items-center gap-2 border-b bg-muted/50 px-4 py-2 text-xs" role="status">
    <AlertCircle className="size-3.5" aria-hidden="true" />
    <span>Could not refresh. Showing data from {formatRelative(query.dataUpdatedAt)}.</span>
    <Button size="sm" variant="ghost" onClick={query.refetch}>Retry</Button>
  </div>
) : null}
```

Discarding usable data because a background refresh failed leaves the user unable to work. A timestamped notice lets them judge whether staleness matters — which for a findings list refreshed two minutes ago it usually does not.

---

# 11. Error Boundary Rules

| Rule | Rationale |
|------|-----------|
| Failure contained at the smallest useful level | One widget must not take down five |
| Query errors handled as state, not thrown | Boundaries do not catch async errors |
| `throwOnError: false` on queries | Prevents escalation to a route boundary |
| Suspense always paired with a boundary | Suspense handles pending only |
| Error frames preserve layout | A vanishing widget shifts the page |
| Retry offered only when retrying can help | A button that always fails erodes trust |
| Presentation keys on `code`, falls back to `category` | New codes must be safe |
| Recoverable errors offer their remedy | The API populates `details` for this |
| `request_id` shown on server errors | The only diagnostic handle |
| Not-found and forbidden render identically | Prevents existence disclosure |
| Retention limits say "preserved" | Deleting history would be false |
| `global-error.tsx` imports no design system | It may be what failed |
| Application error states data is safe | A reasonable worry in this product |
| AI failures are silent | Optional content must not raise alarms |
| Scan failures render the API's guidance | Often the owner's problem to fix |
| Mutations blocked offline, not queued | Quota and concurrency cannot be checked |
| Stale data marked, not discarded | Usable data beats an error card |
| Client errors not reported to the aggregator | They are expected and logged server-side |
| Evidence and identifiers never reported | Would move a disclosure rather than report it |

---

# 12. Summary

InspectWP contains failure at four levels chosen by blast radius: a field, a component, a route segment, and the application. Nearly every failure belongs at the component level, which is why TanStack Query is configured not to throw — a query error is a value the component inspects rather than an exception that escalates and blanks a working page.

Error presentation keys on the stable error code and falls back to the architectural category, so a code added in a future release renders sensibly rather than breaking the client. Recoverable business failures offer the action that resolves them rather than only describing the problem: `../04_API/ERROR_HANDLING.md` §4.3 populates `details` with the blocking scan identifier, the quota reset date, and the upgrade path specifically so the interface can do this, and rendering only `error.message` wastes that effort.

Three cases are specific to this product. Not-found and cross-tenant access render one identical screen, because distinguishing them would confirm another customer's data exists and undo the API's `404`-over-`403` rule. A scan outside a Free User's retention window says the scan is *preserved*, because it is — telling a user their immutable history was deleted would be false and would undercut the guarantee the product rests on. And scan failures render the API's own `failure.guidance`, because a WAF blocking the scanner is the website owner's problem to fix and leaving them to guess would violate the commitment that no user is left wondering how to resolve an issue.

The `global-error.tsx` boundary imports nothing from the design system, uses inline styles, and renders its own document shell. A boundary that depends on the code that may have failed is a boundary that fails to render exactly when it is needed.

---

# 13. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `API_CLIENT.md`
- `AUTH_FLOW.md`
- `FORMS.md`
- `TABLES.md`
- `PERFORMANCE.md`
- `ACCESSIBILITY.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/VERSIONING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Error Boundaries & Recovery specification |
