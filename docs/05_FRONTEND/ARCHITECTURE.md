# InspectWP - Frontend Architecture

**Project:** InspectWP  
**Document:** Frontend Architecture  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the internal structure of the InspectWP web application: how code is organized, where each kind of logic belongs, which components render on the server, how data reaches a screen, and how failure and loading are handled.

It is the frontend counterpart to `../01_ARCHITECTURE/ARCHITECTURE.md`. That document establishes the frontend as the Presentation Layer with a fixed module list; this document specifies how those modules are populated and how they depend on one another.

The structure exists to answer one question consistently: *where does this code go?* Without an agreed answer, a codebase accumulates three data-fetching patterns, two severity badges, and business logic distributed across components — the outcome `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §2 exists to prevent.

---

# 2. Architectural Overview

```
                        Browser
                           │
                           ▼
        ┌──────────────────────────────────────┐
        │            Next.js Server            │
        │                                      │
        │   Middleware      route protection   │
        │   Layouts         shell composition  │
        │   Server Comps    static structure   │
        │   Route Handlers  BFF where needed   │
        └──────────────────────────────────────┘
                           │
                           │  HTML + RSC payload
                           ▼
        ┌──────────────────────────────────────┐
        │            Browser Runtime           │
        │                                      │
        │   Providers       Query · Theme ·    │
        │                   Auth · Toast       │
        │   Client Comps    interactivity      │
        │   TanStack Query  server state       │
        │   Context         session state      │
        └──────────────────────────────────────┘
                           │
                           │  HTTPS · Bearer JWT
                           ▼
              FastAPI Backend  /api/v1
```

## 2.1 Layer Responsibilities

| Layer | Owns | Must Not |
|-------|------|----------|
| `app/` | Routes, layouts, loading and error boundaries, metadata | Contain business logic or API calls beyond a feature hook |
| `features/` | Domain queries, mutations, schemas, domain components | Import from another feature's internals |
| `components/` | Presentational, domain-agnostic UI | Fetch data or know about resources |
| `layouts/` | Shell compositions — sidebar, header, page frames | Fetch domain data |
| `services/` | API client, generated types, endpoint functions | Contain React or presentation logic |
| `store/` | Context state definitions | Duplicate server state |
| `providers/` | Provider composition | Contain state logic |
| `hooks/` | Cross-feature hooks | Contain domain-specific logic |
| `lib/` | Framework-agnostic utilities | Import React |
| `utils/` | Formatting and small helpers | Contain domain rules |

## 2.2 Dependency Rules

```
Allowed

app/  →  features/  →  services/  →  API
  │         │
  │         └──────►  components/  ·  lib/  ·  utils/
  │
  └──────────────►  layouts/  ·  providers/


Forbidden

components/  →  features/          presentational must stay domain-free
components/  →  services/          components never fetch
features/A   →  features/B/internal  no cross-feature reach-in
lib/         →  React               lib is framework-agnostic
anything     →  Database            per DEVELOPMENT_BLUEPRINT §10
```

The `components/ → features/` prohibition is the one most often violated. A `SeverityBadge` that imports a findings type has become a findings component and can no longer be used in a Knowledge Base view. Shared components take primitive or shared-type props only.

---

# 3. Folder Structure

```
frontend/src/

├── app/
│   ├── layout.tsx                    root layout · providers · fonts
│   ├── globals.css
│   ├── not-found.tsx
│   ├── error.tsx                     root error boundary
│   │
│   ├── (public)/                     unauthenticated route group
│   │   ├── layout.tsx
│   │   ├── page.tsx                  landing
│   │   └── knowledge-base/
│   │
│   ├── (auth)/                       authentication route group
│   │   ├── layout.tsx
│   │   ├── login/
│   │   ├── register/
│   │   ├── verify-email/
│   │   ├── forgot-password/
│   │   └── reset-password/
│   │
│   └── (app)/                        authenticated application
│       ├── layout.tsx                shell · sidebar · header
│       ├── dashboard/
│       ├── projects/
│       ├── websites/
│       ├── scans/
│       ├── findings/
│       ├── reports/
│       └── settings/
│
├── features/
│   ├── auth/
│   ├── projects/
│   ├── websites/
│   ├── scans/
│   ├── findings/
│   ├── reports/
│   ├── knowledge-base/
│   ├── profile/
│   └── dashboard/
│
├── components/
│   ├── ui/                           shadcn/ui primitives
│   ├── data/                         table · pagination · empty · skeleton
│   ├── feedback/                     alert · toast · error state
│   ├── charts/                       Recharts wrappers
│   └── security/                     severity · score · grade · confidence
│
├── layouts/
│   ├── AppShell.tsx
│   ├── PageHeader.tsx
│   ├── PageContainer.tsx
│   └── SplitPane.tsx
│
├── hooks/
│   ├── useDebounce.ts
│   ├── useMediaQuery.ts
│   ├── useClipboard.ts
│   ├── usePolling.ts
│   └── useTableState.ts
│
├── services/
│   ├── api/
│   │   ├── client.ts                 fetch wrapper
│   │   ├── errors.ts                 typed error model
│   │   ├── endpoints/                one module per API resource
│   │   └── queryKeys.ts
│   └── generated/
│       └── schema.ts                 generated from openapi.json
│
├── store/
│   ├── auth.tsx
│   ├── preferences.tsx
│   └── ui.tsx
│
├── providers/
│   ├── AppProviders.tsx
│   ├── QueryProvider.tsx
│   └── ThemeProvider.tsx
│
├── types/
│   ├── api.ts                        re-exports from generated schema
│   ├── domain.ts                     derived domain aliases
│   └── common.ts
│
├── lib/
│   ├── severity.ts                   severity order and comparison
│   ├── score.ts                      score to grade mapping
│   ├── cursor.ts                     opaque cursor handling
│   └── validation.ts                 shared Zod primitives
│
├── utils/
│   ├── formatDate.ts
│   ├── formatBytes.ts
│   ├── formatDuration.ts
│   └── cn.ts
│
└── styles/
    ├── tokens.css                    CSS custom properties
    └── themes.css                    light and dark token sets
```

## 3.1 Why `security/` Is a Shared Component Directory

`components/security/` holds `SeverityBadge`, `SecurityScore`, `GradeBadge`, `ConfidenceIndicator`, and `RiskLevel`.

These are domain-aware in vocabulary but appear across findings, scans, websites, projects, reports, dashboard, and the Knowledge Base. Placing them in any single feature would force six features to import from one, violating §2.2.

They take primitive props — `severity: Severity`, `score: number | null` — and know nothing about findings or scans. The shared enum types come from `types/api.ts`, which every layer may import.

---

# 4. Feature Modules

## 4.1 Standard Shape

Every feature module has the same internal structure:

```
features/findings/
├── api/
│   ├── queries.ts            useFindings, useFinding, useEvidence, useGuidance
│   └── mutations.ts          useUpdateFindingStatus, useMarkFalsePositive, useVerifyFinding
├── components/
│   ├── FindingsTable.tsx
│   ├── FindingRow.tsx
│   ├── FindingFilters.tsx
│   ├── EvidencePanel.tsx
│   ├── GuidanceDrawer.tsx
│   └── FindingStatusMenu.tsx
├── schemas/
│   └── findingStatus.schema.ts
├── types/
│   └── index.ts
├── lib/
│   └── findingHelpers.ts
└── index.ts                  public surface
```

## 4.2 The Public Surface Rule

`index.ts` is the only file another module may import from:

```ts
// features/findings/index.ts
export { FindingsTable } from './components/FindingsTable'
export { FindingFilters } from './components/FindingFilters'
export { useFindings, useFinding } from './api/queries'
export type { FindingFilterState } from './types'
```

```ts
// ✅ allowed
import { FindingsTable } from '@/features/findings'

// ❌ forbidden
import { FindingRow } from '@/features/findings/components/FindingRow'
```

Without this rule, `FindingRow` becomes a de facto public component and cannot be refactored without breaking unrelated screens. The barrel file makes the intended surface explicit and enforceable by lint rule.

## 4.3 Module to API Mapping

Each module maps to exactly one API resource document, preserving the naming chain from `../04_API/README.md` §8.

| Feature Module | API Document | Database Table |
|----------------|-------------|----------------|
| `auth/` | `../04_API/AUTHENTICATION.md` | `users` |
| `profile/` | `../04_API/profile.md` | `profiles` |
| `projects/` | `../04_API/projects.md` | `projects` |
| `websites/` | `../04_API/websites.md` | `websites` |
| `scans/` | `../04_API/scans.md` | `scan_sessions` |
| `findings/` | `../04_API/findings.md` | `finding_instances` |
| `reports/` | `../04_API/reports.md` | `reports` |
| `knowledge-base/` | `../04_API/knowledge_base.md` | `knowledge_base`, `security_checks` |
| `dashboard/` | Composes several resources | — |

`dashboard/` is the one module without a single resource. It composes project summaries and website overviews, and it holds no domain logic of its own — it arranges what other features expose.

## 4.4 Cross-Feature Composition

When a screen needs two features, composition happens in `app/`, not inside a feature:

```tsx
// app/(app)/websites/[websiteId]/page.tsx
import { WebsiteOverview } from '@/features/websites'
import { ScanHistoryTable } from '@/features/scans'
import { FindingsTable } from '@/features/findings'

export default async function WebsitePage({ params }) {
  const { websiteId } = await params
  return (
    <PageContainer>
      <WebsiteOverview websiteId={websiteId} />
      <ScanHistoryTable websiteId={websiteId} />
      <FindingsTable websiteId={websiteId} />
    </PageContainer>
  )
}
```

The route composes; the features do not know about each other. `features/websites/` never imports from `features/scans/`.

---

# 5. Rendering Strategy

## 5.1 Rendering Modes by Route

| Route | Mode | Rationale |
|-------|------|-----------|
| `/` landing | Static | Marketing content; no per-user data |
| `/knowledge-base` | Static with revalidation | Public, cacheable per `../04_API/knowledge_base.md` §9 |
| `/knowledge-base/[kbId]` | Static with revalidation | Same; revalidated hourly |
| `/login`, `/register` | Static | Forms only; no server data |
| `/dashboard` | Dynamic, streamed | Per-user, authenticated |
| `/projects`, `/websites` | Dynamic, streamed | Per-user |
| `/websites/[id]` | Dynamic, streamed | Per-user |
| `/findings` | Dynamic, streamed | Per-user, heavily filtered |
| `/reports` | Dynamic | Per-user |
| `/settings/*` | Dynamic | Per-user |

## 5.2 Why the Knowledge Base Is Static

The Knowledge Base is the only user-facing content that is identical for every customer. `../04_API/knowledge_base.md` §9 gives it `public, max-age=3600` and specific versions `immutable`.

Rendering it statically with hourly revalidation means article pages are served without touching the API, which matters because report generation and finding guidance resolve articles constantly. It also makes the Knowledge Base indexable, which is genuine acquisition value for a security product.

Everything else is per-user and therefore dynamic. There is no route where one user's cached HTML could be served to another.

## 5.3 Streaming

Authenticated pages stream. The shell renders immediately; data-dependent regions arrive as they resolve:

```tsx
export default function DashboardPage() {
  return (
    <PageContainer>
      <PageHeader title="Dashboard" />

      <Suspense fallback={<ScoreCardSkeleton />}>
        <SecurityScoreCard />
      </Suspense>

      <Suspense fallback={<RiskBreakdownSkeleton />}>
        <RiskBreakdown />
      </Suspense>

      <Suspense fallback={<TableSkeleton rows={5} />}>
        <RecentScansTable />
      </Suspense>
    </PageContainer>
  )
}
```

Independent Suspense boundaries mean a slow widget delays only itself. This is what makes the 500 ms dashboard target from `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 achievable as *perceived* performance: the user sees structure and progressive content rather than a blank page waiting on the slowest call.

---

# 6. Server and Client Components

## 6.1 Default

**Server Components are the default.** A component becomes a Client Component only for a specific reason.

## 6.2 Decision Rule

```
Does the component need any of:
  · event handlers          onClick, onChange, onSubmit
  · React state or effects  useState, useEffect, useReducer
  · browser APIs            window, localStorage, matchMedia
  · Context consumption
  · TanStack Query hooks
  · a client-only library    Recharts, next-themes
        │
   ┌────┴─────┐
   │          │
  yes         no
   │          │
   ▼          ▼
"use client"  Server Component
```

## 6.3 Classification

| Component Class | Type | Reason |
|-----------------|------|--------|
| Route pages and layouts | Server | Structure and metadata |
| `PageHeader`, `PageContainer` | Server | Presentational only |
| `SeverityBadge`, `GradeBadge` | Server | Pure rendering from props |
| Static card and list shells | Server | No interactivity |
| `AppShell` navigation | Client | Active route, collapse state |
| All data tables | Client | Sorting, filtering, pagination |
| All forms | Client | React Hook Form |
| All charts | Client | Recharts requires the DOM |
| Theme toggle | Client | next-themes |
| Evidence panel, guidance drawer | Client | Open and close state |
| Scan status polling | Client | Interval-based queries |
| Toasts and dialogs | Client | Portal and state |

## 6.4 Pushing the Boundary Down

The `"use client"` directive should sit as deep in the tree as possible.

```tsx
// ❌ the whole page becomes client-rendered
"use client"
export default function FindingsPage() {
  const [filters, setFilters] = useState({})
  return (
    <PageContainer>
      <PageHeader title="Findings" />
      <FindingFilters value={filters} onChange={setFilters} />
      <FindingsTable filters={filters} />
    </PageContainer>
  )
}
```

```tsx
// ✅ only the interactive island is client-rendered
export default function FindingsPage() {
  return (
    <PageContainer>
      <PageHeader title="Findings" />
      <FindingsWorkspace />   {/* "use client" lives here */}
    </PageContainer>
  )
}
```

`PageContainer` and `PageHeader` stay on the server. The rule is measurable rather than stylistic: `"use client"` at the page level ships the entire subtree to the browser, and `PERFORMANCE.md` §10 sets bundle budgets that this rule is how you meet.

## 6.5 Server Components Do Not Call the API Directly

Server Components render structure. They do not fetch domain data.

The reason is authentication. `../04_API/AUTHENTICATION.md` §3.4 keeps the access token in browser memory and never in a readable cookie, precisely so cross-site scripting cannot exfiltrate it. A Server Component has no access to that token, so a server-side fetch would either need a token in a readable cookie — reintroducing the risk the design eliminates — or a separate server-side credential, which would break per-user authorization.

Data therefore arrives through TanStack Query in Client Components. `STATE_MANAGEMENT.md` §4 specifies the pattern, and `API_CLIENT.md` §5 specifies how the token is attached.

The exception is genuinely public data. The Knowledge Base requires no authentication (`../04_API/AUTHENTICATION.md` §14), so its Server Components fetch directly and benefit from static rendering.

---

# 7. Data Fetching

## 7.1 Model

```
Client Component
      │
      ▼
Feature query hook          features/findings/api/queries.ts
      │
      ▼
Endpoint function           services/api/endpoints/findings.ts
      │
      ▼
API client                  services/api/client.ts
      │  attaches Bearer · handles refresh · maps errors
      ▼
GET /api/v1/findings
```

## 7.2 Layer Contracts

**Endpoint functions** are thin, typed, and React-free:

```ts
// services/api/endpoints/findings.ts
import { apiClient } from '../client'
import type { Finding, FindingListResponse, FindingFilters } from '@/types/api'

export async function listFindings(
  params: FindingFilters & { limit?: number; cursor?: string },
): Promise<FindingListResponse> {
  return apiClient.get('/findings', { params })
}

export async function getFinding(findingId: string): Promise<Finding> {
  return apiClient.get(`/findings/${findingId}`)
}
```

**Query hooks** add caching, keys, and defaults:

```ts
// features/findings/api/queries.ts
"use client"
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { listFindings, getFinding } from '@/services/api/endpoints/findings'
import { queryKeys } from '@/services/api/queryKeys'

export function useFindings(filters: FindingFilters) {
  return useInfiniteQuery({
    queryKey: queryKeys.findings.list(filters),
    queryFn: ({ pageParam }) =>
      listFindings({ ...filters, cursor: pageParam, limit: 50 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) =>
      last.pagination.has_more ? last.pagination.next_cursor : undefined,
  })
}

export function useFinding(findingId: string) {
  return useQuery({
    queryKey: queryKeys.findings.detail(findingId),
    queryFn: () => getFinding(findingId),
  })
}
```

`getNextPageParam` returns `undefined` when `has_more` is `false`, per `../04_API/PAGINATION.md` §6.3. It keys on `has_more` rather than on an empty `data` array, because a full final page is possible and treating it as "more to come" would produce an extra empty request.

**Components consume hooks and never call endpoints directly.** A component that imports from `services/api/endpoints/` bypasses caching, keys, and invalidation.

## 7.3 Mutations

```ts
// features/findings/api/mutations.ts
"use client"
export function useUpdateFindingStatus(findingId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: FindingStatusInput) =>
      updateFindingStatus(findingId, input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
      queryClient.invalidateQueries({ queryKey: queryKeys.websites.all })
    },
  })
}
```

Invalidating websites as well as findings is deliberate. A finding's status change alters the website's `open_finding_count` and severity counts, which `../04_API/websites.md` §3.3 carries on the resource. Stale counts on a website card after a status change is exactly the kind of inconsistency that makes a dashboard untrustworthy. `STATE_MANAGEMENT.md` §7 documents the full dependency map.

---

# 8. Layout Strategy

## 8.1 Layout Hierarchy

```
app/layout.tsx                     root · html · providers · fonts
│
├── (public)/layout.tsx            marketing header · footer
│
├── (auth)/layout.tsx              centred card · logo · no navigation
│
└── (app)/layout.tsx               AppShell · sidebar · header
    │
    ├── dashboard/
    ├── projects/
    ├── websites/
    │   └── [websiteId]/layout.tsx   website header · tabs
    ├── findings/
    ├── reports/
    └── settings/layout.tsx          settings navigation
```

Route groups do not appear in URLs. `(app)/dashboard/page.tsx` serves `/dashboard`. `ROUTING.md` §4 specifies the groups.

## 8.2 Root Layout

```tsx
// app/layout.tsx
import { AppProviders } from '@/providers/AppProviders'
import { inter } from '@/lib/fonts'
import '@/app/globals.css'

export const metadata = {
  title: { default: 'InspectWP', template: '%s · InspectWP' },
  description: 'Passive WordPress security auditing.',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className={inter.variable}>
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  )
}
```

`suppressHydrationWarning` is required by next-themes, which writes the resolved theme onto `<html>` before React hydrates to avoid a flash of the wrong theme. `THEMING.md` §4 covers it.

## 8.3 Nested Layouts Preserve State

`/websites/[websiteId]/layout.tsx` renders the website header and tab navigation. Moving between the website's overview, scans, findings, and reports tabs re-renders only the tab content — the header does not remount, and the tabs do not flash.

This is a real user benefit rather than a technical nicety. `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3 describes a journey that moves repeatedly between a website's scans and its findings, and a layout that remounts on every tab change makes that journey feel slow regardless of how fast the API is.

---

# 9. Providers

## 9.1 Composition

```tsx
// providers/AppProviders.tsx
"use client"
import { QueryProvider } from './QueryProvider'
import { ThemeProvider } from './ThemeProvider'
import { AuthProvider } from '@/store/auth'
import { PreferencesProvider } from '@/store/preferences'
import { UIProvider } from '@/store/ui'
import { Toaster } from '@/components/feedback/Toaster'

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <QueryProvider>
      <AuthProvider>
        <PreferencesProvider>
          <ThemeProvider>
            <UIProvider>
              {children}
              <Toaster />
            </UIProvider>
          </ThemeProvider>
        </PreferencesProvider>
      </AuthProvider>
    </QueryProvider>
  )
}
```

## 9.2 Ordering

The order is a dependency chain, not a preference.

| Provider | Depends On | Reason |
|----------|-----------|--------|
| `QueryProvider` | Nothing | Every data-dependent provider needs the query client |
| `AuthProvider` | Query | Session state is fetched and refreshed through queries |
| `PreferencesProvider` | Auth | Profile preferences require an authenticated session |
| `ThemeProvider` | Preferences | The stored theme comes from the profile |
| `UIProvider` | Nothing functionally | Placed innermost so it can read the rest |

Reversing Preferences and Theme would produce a visible defect: the theme provider would mount with a default before the profile resolved, and an authenticated user with a dark-mode preference would see a light flash on every load.

## 9.3 Query Client Configuration

```tsx
// providers/QueryProvider.tsx
"use client"
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      retry: (failureCount, error) =>
        isRetryableError(error) && failureCount < 3,
      refetchOnWindowFocus: true,
      refetchOnReconnect: true,
    },
    mutations: { retry: false },
  },
})
```

`retry` consults the typed error model rather than a blanket count. `../04_API/ERROR_HANDLING.md` §7 declares each code's retryability, and retrying a `422` or a `403` will fail identically while consuming rate limit budget. Mutations never retry automatically, because a repeated `POST` without an idempotency key can duplicate a scan or a report. `API_CLIENT.md` §7 specifies the retry rules.

---

# 10. Error Handling

## 10.1 Four Levels

```
Level 1 — Field
    Validation errors from 422 details.fields
    Rendered inline on the input
    FORMS.md §6

Level 2 — Component
    A widget's query failed
    Inline error card with retry, page intact
    ERROR_BOUNDARIES.md §5

Level 3 — Route
    error.tsx in the route segment
    Segment replaced, shell intact
    ERROR_BOUNDARIES.md §6

Level 4 — Application
    app/error.tsx
    Full-page error with request_id
    ERROR_BOUNDARIES.md §6
```

The level is chosen by blast radius. A failed dashboard widget must not take down the dashboard; a failed session must not leave the user on a broken page.

## 10.2 Typed Errors

Every API failure becomes a typed `ApiError` carrying `code`, `category`, `status`, `requestId`, and `details`. Components branch on `code` or `category` and never on message text, per `../04_API/ERROR_HANDLING.md` §3.2.

```tsx
if (query.isError) {
  const error = query.error
  if (error.code === 'resource_not_found') return <NotFoundState />
  if (error.category === 'authorization') return <NoAccessState />
  return <ErrorState error={error} onRetry={query.refetch} />
}
```

Unknown codes fall through to the generic state, which reads `category`. This is what makes new error codes non-breaking, as `../04_API/VERSIONING.md` §4.1 requires.

## 10.3 The `request_id` Is Always Shown

Every unrecoverable error surfaces its `request_id`. `../04_API/ERROR_HANDLING.md` §10.3 makes the frontend responsible for displaying it, because it is the only value that locates the failure across API logs, worker logs, and database logs.

A support conversation that begins with an identifier resolves in minutes. One that begins with "it said something went wrong" does not.

---

# 11. Loading States

## 11.1 Strategy by Context

| Context | Treatment |
|---------|-----------|
| Initial route load | `loading.tsx` skeleton matching the final layout |
| Streamed widget | Suspense fallback skeleton |
| Table page fetch | Skeleton rows appended below existing rows |
| Filter or sort change | Existing rows dimmed, not removed |
| Mutation in flight | Button spinner, control disabled |
| Scan in progress | Determinate progress bar from `/scans/{id}/status` |
| Report generating | Indeterminate progress with an elapsed timer |

## 11.2 Skeletons Match Their Content

A skeleton reproduces the shape of what replaces it: same row count, same column widths, same card dimensions.

```tsx
export function FindingsTableSkeleton({ rows = 10 }) {
  return (
    <div className="divide-y divide-border" aria-busy="true" aria-live="polite">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center gap-4 px-4 py-3">
          <Skeleton className="h-5 w-16" />   {/* severity */}
          <Skeleton className="h-5 flex-1" /> {/* title */}
          <Skeleton className="h-5 w-24" />   {/* status */}
          <Skeleton className="h-5 w-20" />   {/* detected */}
        </div>
      ))}
    </div>
  )
}
```

A mismatched skeleton causes layout shift when real content arrives, which `PERFORMANCE.md` §11 tracks as Cumulative Layout Shift. Matching the shape is how the metric stays acceptable.

## 11.3 Filter Changes Dim Rather Than Clear

When a user changes a filter, existing rows dim while the new page loads. Clearing the table produces a flash of empty state, which reads as "no results" for a moment before results appear — a small thing that makes filtering feel unreliable.

TanStack Query's `placeholderData` retains the previous page during the transition. `TABLES.md` §7 specifies the behaviour.

## 11.4 Scan Progress Is Determinate

`../04_API/scans.md` §6.2 returns `progress_percent`, `current_stage`, `rules_executed`, and `estimated_remaining_seconds`. The interface uses all of them:

```
Scanning example.com

████████████████░░░░░░░░  62%

Checking WordPress security · 29 of 47 rules · about 11s remaining
```

`current_stage` maps to a readable label from the scanner module list in `../02_SCANNER/SCANNER_MODULES.md` §4. An indeterminate spinner for a 30-second operation is the difference between a user waiting and a user reloading the page.

---

# 12. Type Safety

## 12.1 Generated Types

```
openapi.json (from the API)
        │
        ▼
Code generation (build step)
        │
        ▼
services/generated/schema.ts
        │
        ▼
types/api.ts               curated re-exports
        │
        ▼
Features and components
```

```ts
// types/api.ts
import type { components } from '@/services/generated/schema'

export type Finding = components['schemas']['Finding']
export type Scan = components['schemas']['Scan']
export type Website = components['schemas']['Website']
export type Severity = components['schemas']['Severity']
export type ScanStatus = components['schemas']['ScanStatus']
export type FindingStatus = components['schemas']['FindingStatus']
export type ErrorResponse = components['schemas']['ErrorResponse']
```

Application code imports from `types/api.ts`, never from `generated/`. The indirection means a generator change or a schema reorganization is absorbed in one file.

## 12.2 Types Are Never Hand-Written

A hand-written `Finding` interface will drift from the API, and the drift is discovered by a user seeing `undefined`. `../04_API/openapi.md` §10.2 makes generation a build step precisely so a contract change becomes a compile error.

## 12.3 Enum Tolerance

`../04_API/VERSIONING.md` §4.1 requires clients to tolerate unknown enum members. Generated union types are exhaustive at build time but the runtime value may not be, so every enum-driven display has a fallback:

```ts
const SEVERITY_LABELS: Record<Severity, string> = {
  critical: 'Critical', high: 'High', medium: 'Medium',
  low: 'Low', info: 'Info',
}

export function severityLabel(severity: string): string {
  return SEVERITY_LABELS[severity as Severity] ?? 'Unknown'
}
```

A component that throws on an unrecognized `scan_status` would break the day `timed_out` was added — a change the API is explicitly permitted to make within `v1`.

---

# 13. Architecture Rules

Binding for every contribution.

| Rule | Rationale |
|------|-----------|
| Server Components by default | Bundle size is the dominant performance factor |
| `"use client"` as deep as possible | Page-level directives ship the whole subtree |
| No API calls in Server Components for authenticated data | The access token is intentionally not server-readable |
| Components never import from `services/` | Bypasses cache, keys, and invalidation |
| `components/` never imports from `features/` | Keeps shared UI reusable |
| Features import only through another feature's `index.ts` | Preserves refactorability |
| Cross-feature composition happens in `app/` | Prevents a feature dependency graph |
| Types are generated, never written | Prevents silent contract drift |
| Enum displays have a fallback | Enums are open sets |
| `null` is never rendered as `0` | A false security signal |
| Errors branch on `code` or `category` | Messages are editorial |
| `request_id` is shown on unrecoverable errors | The only diagnostic handle |
| Skeletons match final layout | Prevents layout shift |
| Mutations do not auto-retry | Prevents duplicate scans and reports |
| No control exists for a forbidden action | An error is not a substitute for a hidden control |

The last rule is the one most easily broken. `../04_API/findings.md` §8.5 forbids self-declared resolution, so the interface must not render a "Mark as resolved" control that produces a `409`. Showing a control that always fails teaches users the product is broken.

---

# 14. Summary

The InspectWP frontend is a Next.js 15 App Router application organized into feature modules that map one-to-one onto the API resources in `../04_API/`. Routes compose features, features own domain logic, shared components stay domain-free, and the dependency rules that keep those boundaries intact are enforceable by lint rule rather than by convention.

Server Components are the default and the `"use client"` boundary is pushed as deep as the tree allows, because shipping less JavaScript is the most reliable performance lever available and the dashboard has a 500 ms budget to meet. Authenticated data is fetched from Client Components through TanStack Query rather than in Server Components, because the access token lives in browser memory by design — a server-side fetch would require putting it somewhere readable and reintroducing the exact risk that design eliminates. The Knowledge Base is the one exception, and it is static because it is public.

Types are generated from the OpenAPI schema so a contract change breaks the build rather than a page, while every enum display carries a fallback because the API is explicitly allowed to add members within a major version. Errors are typed and handled at four levels chosen by blast radius, always surfacing the `request_id` that makes a failure diagnosable.

The rule that most often needs restating is the last one in §13: if the contract forbids an action, the interface must not offer it. A control that reliably produces a `409` is worse than no control, because it teaches the user that the product does not work.

---

# 15. Related Documents

- `README.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `API_CLIENT.md`
- `AUTH_FLOW.md`
- `COMPONENT_GUIDELINES.md`
- `ERROR_BOUNDARIES.md`
- `PERFORMANCE.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../04_API/README.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/openapi.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Frontend Architecture |
