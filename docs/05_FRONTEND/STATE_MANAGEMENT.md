# InspectWP - Frontend State Management

**Project:** InspectWP  
**Document:** State Management  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines where each kind of state lives in the InspectWP web application, how server data is cached and invalidated, and how the interface stays consistent with an API whose records are immutable.

State management is where most frontend inconsistency originates. A dashboard showing 14 open findings while the findings table shows 13 is not a rendering bug — it is two caches disagreeing. In a security product that disagreement is corrosive: a user who catches the interface contradicting itself once will not trust the next number it shows them.

The architecture is deliberately conservative. There is no global store, no client-side data normalization, and no attempt to derive one resource from another. TanStack Query owns server state, React Context owns a small amount of session state, and components own their own interaction state.

---

# 2. Scope

## In Scope

- The state taxonomy and where each kind belongs
- TanStack Query configuration and query key structure
- Cache lifetimes per resource class
- Invalidation rules and the resource dependency map
- Polling for asynchronous operations
- Optimistic updates and when not to use them
- React Context usage
- Local and form state boundaries
- Error recovery

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Fetch wrapper, token attachment, typed errors | `API_CLIENT.md` |
| Session establishment and refresh mechanics | `AUTH_FLOW.md` |
| Form validation | `FORMS.md` |
| Table interaction state | `TABLES.md` |
| Error boundary placement | `ERROR_BOUNDARIES.md` |
| Rendering strategy | `ARCHITECTURE.md` §5 |

---

# 3. State Taxonomy

Five kinds of state, each with exactly one home.

```
┌─────────────────────────────────────────────────────────┐
│ Server State            TanStack Query                  │
│ Owned by the API. Fetched, cached, invalidated.          │
│ Findings · scans · websites · projects · reports · KB    │
└─────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────┐
│ Session State           React Context                   │
│ Cross-cutting, per-session. Derived from server state.   │
│ Current user · preferences · theme                       │
└─────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────┐
│ URL State               Search parameters               │
│ Shareable and reload-safe.                               │
│ Filters · sort · search query                            │
└─────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────┐
│ Form State              React Hook Form                 │
│ Values, touched, errors, submission.                     │
└─────────────────────────────────────────────────────────┘
┌─────────────────────────────────────────────────────────┐
│ Local State             useState / useReducer           │
│ Transient interaction. Dies with the component.          │
│ Panel open · row selection · hover · menu state          │
└─────────────────────────────────────────────────────────┘
```

## 3.1 Placement Rules

| Question | Home |
|----------|------|
| Does the API own it? | Server state |
| Should it survive a reload or a shared link? | URL state |
| Do unrelated components need it? | Session state |
| Is it a form field? | Form state |
| Otherwise | Local state |

Applied in order, the first match wins. Most state is local, and that is correct — a drawer's open state has no business existing anywhere beyond the component that owns the drawer.

## 3.2 Server State Is Never Copied Into Context

The single most common state management error in a React application is copying fetched data into a context or store "so other components can use it".

```tsx
// ❌ two sources of truth, guaranteed to diverge
const [websites, setWebsites] = useState([])
useEffect(() => { fetchWebsites().then(setWebsites) }, [])
```

```tsx
// ✅ one source of truth
const { data } = useWebsites()
```

TanStack Query is already a shared cache. Two components calling `useWebsites()` share one cache entry, one request, and one invalidation path. Copying the result into Context creates a second copy that no invalidation reaches, which is exactly how a dashboard ends up disagreeing with a table.

## 3.3 No Global Store

There is no Redux, Zustand, or Jotai store in this application.

The reason is that InspectWP has almost no genuine client state. Nearly everything on screen is server data, and server data belongs in a query cache that understands staleness, refetching, and invalidation. The residual client state — current user, preferences, theme, sidebar collapse — is small, rarely changes, and is served adequately by Context.

Introducing a global store would create a third place data could live and a third opportunity for it to disagree with the other two.

---

# 4. TanStack Query Configuration

## 4.1 Defaults

```tsx
// providers/QueryProvider.tsx
"use client"
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      retry: (failureCount, error) => isRetryableError(error) && failureCount < 3,
      retryDelay: (attempt) =>
        Math.min(1000 * 2 ** attempt, 8000) * (0.8 + Math.random() * 0.4),
      refetchOnWindowFocus: true,
      refetchOnReconnect: true,
      refetchOnMount: true,
      throwOnError: false,
    },
    mutations: {
      retry: false,
      throwOnError: false,
    },
  },
})
```

## 4.2 Why These Values

**`staleTime: 30_000`.** Security data changes when a scan completes, which is a discrete event the interface already knows about. Thirty seconds avoids refetching on every navigation while keeping data fresh enough that a user moving between screens sees current values. Resource-specific overrides are in §5.

**`retry` consults the error.** `../04_API/ERROR_HANDLING.md` §7 declares each code as `never`, `after_change`, or `safe`. Retrying a `422` or a `403` fails identically while consuming rate limit budget. `API_CLIENT.md` §7 implements `isRetryableError`.

**`retryDelay` includes jitter.** ±20% prevents synchronized retry storms across tabs, matching the client guidance in `../04_API/ERROR_HANDLING.md` §7.1.

**`refetchOnWindowFocus: true`.** An agency user leaves a dashboard open across a working day. Refetching on focus means returning to the tab shows current data rather than a morning snapshot.

**`mutations.retry: false`.** A repeated `POST /scans` without an idempotency key creates a second scan and consumes additional quota (`../04_API/scans.md` §5.1). Mutation retries are explicit user actions, never automatic.

**`throwOnError: false`.** Errors are handled by components and boundaries rather than thrown, so a single failing widget does not escalate to a route boundary. `ERROR_BOUNDARIES.md` §5 specifies the levels.

---

# 5. Query Keys

## 5.1 Structure

```ts
// services/api/queryKeys.ts
export const queryKeys = {
  auth: {
    session: ['auth', 'session'] as const,
    sessions: ['auth', 'sessions'] as const,
  },
  users: {
    me: ['users', 'me'] as const,
    quotas: ['users', 'me', 'quotas'] as const,
  },
  profile: {
    detail: ['profile'] as const,
  },
  projects: {
    all: ['projects'] as const,
    list: (filters?: ProjectFilters) => ['projects', 'list', filters ?? {}] as const,
    detail: (id: string) => ['projects', 'detail', id] as const,
    summary: (id: string) => ['projects', 'detail', id, 'summary'] as const,
    statistics: (id: string, period: string) =>
      ['projects', 'detail', id, 'statistics', period] as const,
  },
  websites: {
    all: ['websites'] as const,
    list: (filters?: WebsiteFilters) => ['websites', 'list', filters ?? {}] as const,
    detail: (id: string) => ['websites', 'detail', id] as const,
    overview: (id: string) => ['websites', 'detail', id, 'overview'] as const,
    verification: (id: string) => ['websites', 'detail', id, 'verification'] as const,
  },
  scans: {
    all: ['scans'] as const,
    list: (filters?: ScanFilters) => ['scans', 'list', filters ?? {}] as const,
    detail: (id: string) => ['scans', 'detail', id] as const,
    status: (id: string) => ['scans', 'detail', id, 'status'] as const,
    summary: (id: string) => ['scans', 'detail', id, 'summary'] as const,
    artifact: (id: string) => ['scans', 'detail', id, 'artifact'] as const,
    comparison: (id: string, against?: string) =>
      ['scans', 'detail', id, 'comparison', against ?? 'previous'] as const,
  },
  findings: {
    all: ['findings'] as const,
    list: (filters?: FindingFilters) => ['findings', 'list', filters ?? {}] as const,
    detail: (id: string) => ['findings', 'detail', id] as const,
    evidence: (id: string) => ['findings', 'detail', id, 'evidence'] as const,
    guidance: (id: string) => ['findings', 'detail', id, 'guidance'] as const,
  },
  reports: {
    all: ['reports'] as const,
    list: (filters?: ReportFilters) => ['reports', 'list', filters ?? {}] as const,
    detail: (id: string) => ['reports', 'detail', id] as const,
  },
  knowledgeBase: {
    all: ['knowledge-base'] as const,
    list: (filters?: KbFilters) => ['knowledge-base', 'list', filters ?? {}] as const,
    detail: (kbId: string) => ['knowledge-base', 'detail', kbId] as const,
    version: (kbId: string, version: string) =>
      ['knowledge-base', 'detail', kbId, 'version', version] as const,
  },
  securityChecks: {
    all: ['security-checks'] as const,
    list: (filters?: CheckFilters) => ['security-checks', 'list', filters ?? {}] as const,
    detail: (ruleId: string) => ['security-checks', 'detail', ruleId] as const,
  },
} as const
```

## 5.2 Why Hierarchical Keys

The hierarchy is what makes invalidation precise. `['findings']` prefixes every findings key, so one call invalidates lists, details, evidence, and guidance together:

```ts
queryClient.invalidateQueries({ queryKey: queryKeys.findings.all })
```

While a narrower call touches only one finding:

```ts
queryClient.invalidateQueries({ queryKey: queryKeys.findings.detail(findingId) })
```

Flat keys such as `['findingsList']` and `['findingDetail']` cannot express this relationship, so every invalidation becomes either too broad or a list of individual calls that someone will forget to extend.

## 5.3 Keys Are Centralized

Query keys are never written inline. A key typed by hand in a component will eventually differ by one character from the key used to invalidate it, producing a cache entry that never updates — a bug that is nearly invisible in review and obvious to a user.

## 5.4 Filters Are Part of the Key

`queryKeys.findings.list(filters)` includes the filter object, so each filter combination is a distinct cache entry. Changing severity from `high` to `critical` fetches; changing back is served from cache.

Filter objects are normalized before keying — keys sorted, array values sorted, empty values removed — so `{severity: ['high','critical']}` and `{severity: ['critical','high']}` produce one entry rather than two. This mirrors the cursor filter-hash normalization in `../04_API/PAGINATION.md` §9.

---

# 6. Cache Strategy

## 6.1 Lifetimes by Resource Class

| Resource | `staleTime` | `gcTime` | Reasoning |
|----------|------------:|---------:|-----------|
| Knowledge Base article | 1 hour | 24 hours | `public, max-age=3600`; changes rarely (`../04_API/knowledge_base.md` §9) |
| Knowledge Base version | Infinity | 24 hours | Published versions are immutable |
| Security Check catalog | 1 hour | 24 hours | Changes on rule releases only |
| Completed scan | Infinity | 30 minutes | Immutable under `ADR-010` |
| Scan artifact | Infinity | 10 minutes | Immutable; large payload |
| Finding evidence | Infinity | 30 minutes | Evidence never changes |
| Finding guidance | 1 hour | 24 hours | Pinned version; effectively immutable |
| Finding detail | 30 seconds | 5 minutes | Lifecycle status is mutable |
| Findings list | 30 seconds | 5 minutes | Reflects status changes |
| Website detail and overview | 30 seconds | 5 minutes | Counts change on scan completion |
| Project summary | 60 seconds | 5 minutes | Aggregate; API caches 60s |
| Project statistics | 5 minutes | 10 minutes | Expensive; API caches 300s |
| Running scan status | 0 | 1 minute | The point is to observe change |
| Report metadata | 30 seconds | 5 minutes | Status changes during generation |
| Quotas | 60 seconds | 5 minutes | Changes on scan and report creation |
| Session | 30 seconds | Infinity | Kept while the tab lives |

## 6.2 Immutable Data Is Cached Forever

`staleTime: Infinity` on completed scans, evidence, and pinned Knowledge Base versions is not an optimization guess — it is a direct consequence of the API contract.

`ADR-010` makes completed Scan Sessions immutable. `../04_API/scans.md` §16 lists five explicit guarantees: score, grade, counts, findings, evidence, engine versions, and the Scan Artifact never change. `../04_API/findings.md` §3.1 freezes everything on a finding except lifecycle status.

A cached copy of immutable data can never be stale-but-wrong. Refetching it would be pure waste, and `../04_API/API_GUIDELINES.md` §11 already grants these responses `private, max-age=300, must-revalidate` for the same reason.

## 6.3 What Is Deliberately Not Cached Long

Finding **detail** is cached briefly even though most of it is immutable, because `status` and `status_note` are mutable (`../04_API/findings.md` §3.1). Caching a finding indefinitely would leave a user looking at "Detected" after they acknowledged it.

Website detail is cached briefly because it carries denormalized counts that change when a scan completes or a finding status changes.

The distinction is between "this record never changes" and "this record mostly never changes". Only the first justifies `Infinity`.

## 6.4 Aligning With API Cache Directives

Client cache lifetimes match the server's `Cache-Control` where one exists:

| API Directive | Client `staleTime` |
|---------------|-------------------:|
| `public, max-age=3600` | 1 hour |
| `public, max-age=86400, immutable` | Infinity |
| `private, max-age=300, must-revalidate` | 30s–5min by mutability |
| `private, max-age=60` | 60 seconds |
| `no-store` | 0 |

Caching client-side for longer than the server permits would show data the API considers expired. Caching for less would waste requests the server has already sanctioned.

---

# 7. Invalidation

## 7.1 The Resource Dependency Map

This is the most important table in the document. Denormalized counts mean a change to one resource affects several, and missing an entry here is how the interface starts contradicting itself.

| Action | Invalidate |
|--------|-----------|
| Create project | `projects.all`, `users.quotas` |
| Update project | `projects.detail(id)`, `projects.list` |
| Archive or delete project | `projects.all`, `websites.all`, `users.quotas` |
| Create website | `websites.all`, `projects.detail(projectId)`, `projects.summary(projectId)`, `users.quotas` |
| Update website | `websites.detail(id)`, `websites.list` |
| Verify website | `websites.detail(id)`, `websites.verification(id)` |
| Archive or delete website | `websites.all`, `projects.all`, `users.quotas` |
| **Create scan** | `scans.all`, `websites.detail(websiteId)`, `users.quotas` |
| **Scan completes** | `scans.all`, `findings.all`, `websites.all`, `projects.all` |
| Cancel scan | `scans.detail(id)`, `scans.list`, `users.quotas` |
| **Change finding status** | `findings.all`, `websites.detail(websiteId)`, `websites.overview(websiteId)`, `projects.summary(projectId)` |
| Mark false positive | Same as status change |
| Request verification | `findings.detail(id)`, `scans.all`, `users.quotas` |
| Generate report | `reports.all`, `users.quotas` |
| Delete report | `reports.all` |
| Update profile | `profile.detail` |
| Change password | `auth.sessions` |
| Revoke session | `auth.sessions` |

## 7.2 Why Scan Completion Invalidates So Broadly

A completed scan is the widest-reaching event in the platform:

```
Scan completes
      │
      ├──► new Finding Instances                  findings.all
      │
      ├──► website latest_security_score          websites.detail
      │    open_finding_count, severity counts    websites.overview
      │
      ├──► project average score, findings        projects.summary
      │
      └──► quota consumption                      users.quotas
```

`../04_API/websites.md` §3.3 keeps these counts as denormalized columns updated by workers on scan completion. Invalidating only `scans` would leave every website card and project summary showing pre-scan numbers — the user would see a new scan in the history with an unchanged score beside it.

## 7.3 Why Finding Status Changes Invalidate Websites

`../04_API/findings.md` §12 notes that a status change alters the website's open finding count. `../04_API/projects.md` §9.5 counts only open findings in project summaries.

So acknowledging a finding changes three numbers on two other resources. A user who resolves a critical finding and returns to the dashboard to see "1 critical" still displayed has caught the interface lying.

## 7.4 Invalidation Helper

Because these rules are easy to get wrong in a component, they are centralized:

```ts
// features/shared/invalidation.ts
export function useInvalidation() {
  const qc = useQueryClient()

  return {
    onScanCompleted: (websiteId: string, projectId: string) => {
      qc.invalidateQueries({ queryKey: queryKeys.scans.all })
      qc.invalidateQueries({ queryKey: queryKeys.findings.all })
      qc.invalidateQueries({ queryKey: queryKeys.websites.detail(websiteId) })
      qc.invalidateQueries({ queryKey: queryKeys.websites.overview(websiteId) })
      qc.invalidateQueries({ queryKey: queryKeys.projects.summary(projectId) })
      qc.invalidateQueries({ queryKey: queryKeys.users.quotas })
    },

    onFindingStatusChanged: (websiteId: string, projectId: string) => {
      qc.invalidateQueries({ queryKey: queryKeys.findings.all })
      qc.invalidateQueries({ queryKey: queryKeys.websites.detail(websiteId) })
      qc.invalidateQueries({ queryKey: queryKeys.websites.overview(websiteId) })
      qc.invalidateQueries({ queryKey: queryKeys.projects.summary(projectId) })
    },

    onQuotaConsumed: () => {
      qc.invalidateQueries({ queryKey: queryKeys.users.quotas })
    },
  }
}
```

A mutation calls one helper rather than assembling invalidations itself. When a new dependency appears, it is added in one place instead of being missed in three.

## 7.5 Immutable Resources Are Never Invalidated

Completed scans, evidence, and pinned Knowledge Base versions are never invalidated, because nothing can change them. `qc.invalidateQueries({ queryKey: queryKeys.scans.all })` on scan completion refreshes *lists* and any in-progress scan, but a cached completed scan will refetch identical bytes.

This is acceptable because the entries are cheap, and it is simpler than maintaining a per-key exclusion list. The point is that no correctness requirement drives it.

---

# 8. Polling

## 8.1 Scan Status

`../04_API/scans.md` §6.5 defines the contract: poll `/scans/{id}/status` every 2 seconds, stop on `is_terminal`.

```ts
// features/scans/api/queries.ts
"use client"
export function useScanStatus(scanId: string, enabled = true) {
  const invalidate = useInvalidation()
  const hasSettled = useRef(false)

  const query = useQuery({
    queryKey: queryKeys.scans.status(scanId),
    queryFn: () => getScanStatus(scanId),
    enabled,
    staleTime: 0,
    refetchInterval: (query) =>
      query.state.data?.is_terminal ? false : 2000,
    refetchIntervalInBackground: false,
  })

  useEffect(() => {
    if (query.data?.is_terminal && !hasSettled.current) {
      hasSettled.current = true
      invalidate.onScanCompleted(websiteId, projectId)
    }
  }, [query.data?.is_terminal])

  return query
}
```

## 8.2 Four Rules

**Stop on `is_terminal`, not on a status list.** `../04_API/scans.md` §6.4 provides `is_terminal` precisely so clients do not enumerate `completed`, `failed`, `cancelled`, `timed_out`. A client that hardcodes those four polls forever when a fifth terminal state is added — a change `../04_API/VERSIONING.md` §4 explicitly permits.

**Do not poll in the background.** `refetchIntervalInBackground: false` stops polling in a hidden tab. A user with six background tabs would otherwise generate three requests per second for results nobody is watching.

**Invalidate exactly once on settle.** The `hasSettled` ref guards against a re-render triggering a second cascade of invalidations.

**Respect the status bucket.** `../04_API/RATE_LIMITING.md` §5.2 allows 600 status requests per minute, which is generous because the endpoint reads Redis rather than PostgreSQL. Two-second polling on ten concurrent scans across two tabs stays well inside it; sub-second polling would not, and `../04_API/RATE_LIMITING.md` §11.3 names it as the most common source of wasted budget.

## 8.3 Report Generation

`../04_API/reports.md` §7.5 uses the resource itself rather than a status sub-resource, because the payload is small and generation takes seconds:

```ts
export function useReport(reportId: string) {
  return useQuery({
    queryKey: queryKeys.reports.detail(reportId),
    queryFn: () => getReport(reportId),
    refetchInterval: (query) =>
      query.state.data?.status === 'generating' ? 2000 : false,
  })
}
```

## 8.4 Nothing Else Polls

No other resource polls. Dashboards, tables, and detail views refetch on focus, on reconnect, and on invalidation. Polling a findings list would produce constant background load for data that changes only when a scan completes — an event the interface already learns about through the scan poll.

Phase 2 replaces polling entirely for server-side consumers via webhooks (`../04_API/WEBHOOKS.md`), but browser clients continue to poll indefinitely because they cannot receive deliveries.

---

# 9. Optimistic Updates

## 9.1 Where They Are Used

Optimistic updates are applied narrowly, only where the operation is a local state transition with a predictable outcome.

| Operation | Optimistic | Reason |
|-----------|:----------:|--------|
| Finding status transition | ✔ | Outcome fully determined by the request |
| Mark false positive | ✔ | Same |
| Update profile preference | ✔ | Trivially predictable |
| Toggle sidebar | ✔ | Pure client state |
| Create scan | ✖ | Server assigns identifier, number, queue position |
| Create project or website | ✖ | Server assigns identifier and slug |
| Generate report | ✖ | Server assigns identifier; may return an existing report |
| Request verification | ✖ | Creates a scan |
| Delete anything | ✖ | Confirmation flow already provides feedback |

## 9.2 Implementation

```ts
export function useUpdateFindingStatus(finding: Finding) {
  const qc = useQueryClient()
  const invalidate = useInvalidation()

  return useMutation({
    mutationFn: (input: FindingStatusInput) =>
      updateFindingStatus(finding.finding_id, input),

    onMutate: async (input) => {
      await qc.cancelQueries({ queryKey: queryKeys.findings.detail(finding.finding_id) })
      const previous = qc.getQueryData(queryKeys.findings.detail(finding.finding_id))

      qc.setQueryData(queryKeys.findings.detail(finding.finding_id), (old: Finding) => ({
        ...old,
        status: input.status,
        status_note: input.note ?? old.status_note,
      }))

      return { previous }
    },

    onError: (error, _input, context) => {
      if (context?.previous) {
        qc.setQueryData(queryKeys.findings.detail(finding.finding_id), context.previous)
      }
      toast.error(errorMessage(error))
    },

    onSettled: () => {
      invalidate.onFindingStatusChanged(finding.website_id, finding.project_id)
    },
  })
}
```

## 9.3 Denormalized Counts Are Not Updated Optimistically

The optimistic update above changes the finding's `status` and nothing else. It does not decrement the website's `open_finding_count` or adjust the project's severity breakdown.

Those are server-computed values, and guessing them client-side means guessing wrong at some point — a status transition that does not change open-count classification, a concurrent scan altering the same counts, or a rule the client does not model. A count that flickers to a wrong value and then corrects itself is worse than one that updates a moment later, because the user cannot tell which reading to believe.

Counts arrive from the invalidation in `onSettled`.

## 9.4 Why Creation Is Never Optimistic

`../04_API/scans.md` §5.2 returns `scan_id`, `scan_number`, `queue_position`, and `estimated_start_at` — none of which the client can predict. `../04_API/reports.md` §5.3 may return an *existing* report with `reused: true` rather than creating one.

An optimistically inserted row would need a fabricated identifier that breaks navigation, and would sometimes represent a resource that was never created. `202 Accepted` arrives quickly enough that a pending state is honest and sufficient.

---

# 10. React Context

## 10.1 Three Contexts

| Context | Holds | Source |
|---------|-------|--------|
| `AuthContext` | Current user, session status, sign-in and sign-out actions | `GET /users/me` |
| `PreferencesContext` | Profile preferences and formatting helpers | `GET /profile` |
| `UIContext` | Sidebar collapse, command palette, active drawer | Client only |

## 10.2 Contexts Wrap Queries, They Do Not Duplicate Them

`AuthContext` and `PreferencesContext` hold no independent copy of server data. They read from the query cache and expose a convenient shape:

```tsx
// store/auth.tsx
"use client"
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const query = useQuery({
    queryKey: queryKeys.users.me,
    queryFn: getCurrentUser,
    staleTime: 30_000,
    gcTime: Infinity,
    retry: false,
  })

  const value = useMemo(
    () => ({
      user: query.data ?? null,
      status: query.isLoading ? 'loading'
            : query.data ? 'authenticated'
            : 'unauthenticated',
      isAdministrator: query.data?.role === 'administrator',
      isEmailVerified: query.data?.email_verified ?? false,
      refresh: query.refetch,
    }),
    [query.data, query.isLoading, query.refetch],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
```

Invalidating `queryKeys.users.me` updates the context automatically, because the context has no state of its own. This is what keeps §3.2's rule true in practice.

## 10.3 Preferences Drive Formatting

```tsx
// store/preferences.tsx
const value = useMemo(() => {
  const p = query.data
  return {
    preferences: p,
    formatDate: (iso: string) => formatWithProfile(iso, p),
    formatDateTime: (iso: string) => formatDateTimeWithProfile(iso, p),
    tableDensity: p?.appearance.table_density ?? 'comfortable',
    reducedMotion: p?.accessibility.reduced_motion ?? false,
    fontScale: p?.accessibility.font_scale ?? 1,
    defaultReportType: p?.dashboard.default_report_type ?? 'technical',
    defaultReportFormat: p?.dashboard.default_report_format ?? 'pdf',
  }
}, [query.data])
```

`../04_API/profile.md` §9 lists what each preference affects and states one binding rule: **a preference never changes API data, only its presentation.** The API always returns UTC timestamps; `timezone`, `date_format`, and `time_format` are applied at render time only.

Every date in the application goes through `formatDate` from this context. A component calling `toLocaleString()` directly ignores the user's configured time zone and format, producing an interface that is inconsistent with itself.

## 10.4 Contexts Are Not Added Casually

Three contexts are enough. A new context requires that the state be genuinely cross-cutting, genuinely client-owned, and genuinely unsuited to the URL or to a query.

Most candidates fail all three tests. "Selected findings for bulk action" is local to the findings workspace; "current filters" belongs in the URL; "website data" belongs in a query.

---

# 11. Local and Form State

## 11.1 Local State

```tsx
"use client"
export function EvidencePanel({ finding }: { finding: Finding }) {
  const [isOpen, setIsOpen] = useState(false)
  const [showRawJson, setShowRawJson] = useState(false)
  const { data } = useFindingEvidence(finding.finding_id, { enabled: isOpen })
  // ...
}
```

`isOpen` and `showRawJson` are local because nothing outside this component needs them and they should not survive a reload. The evidence query is gated on `isOpen`, so opening the panel is what triggers the fetch — `../04_API/findings.md` §6 makes evidence a separate endpoint precisely so it is not loaded for every row in a table.

## 11.2 Selection State

Bulk selection lives in the table workspace component:

```tsx
const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
```

It resets when filters change, because a selection made under one filter is meaningless under another — and a bulk action applied to invisible rows is a data-loss incident waiting to happen. `TABLES.md` §8 specifies the behaviour.

## 11.3 Form State

React Hook Form owns all form state. No form field is mirrored in `useState`, in Context, or in the URL.

```tsx
const form = useForm<CreateWebsiteInput>({
  resolver: zodResolver(createWebsiteSchema),
  defaultValues: { project_id: projectId, website_name: '', primary_url: '' },
})
```

`FORMS.md` specifies validation, server error mapping, and submission states.

---

# 12. Error Recovery

## 12.1 By Error Category

| Category | Recovery |
|----------|----------|
| `authentication` | `token_expired` → refresh once, retry once. Otherwise sign out |
| `authorization` | Show the constraint and its remedy: verify email, upgrade plan |
| `validation` | Map to fields for forms; show not-found for `404` |
| `business` | Show the conflict and the resolving action |
| `scanner` | Reported on the scan resource, not as a request error |
| `ai` | Degrade silently; omit the AI section |
| `infrastructure` | Retry with backoff; show `request_id` |

The mapping is by `category` rather than by `code`, which is what makes unknown codes safe. `../04_API/ERROR_HANDLING.md` §11.2 requires clients to fall back on category, and `../04_API/VERSIONING.md` §4.1 makes new codes a permitted additive change.

## 12.2 AI Failures Degrade Silently

`../04_API/scans.md` §12.4 and `../04_API/RATE_LIMITING.md` §9.2 make AI content supplementary: a scan, its findings, and its score are complete without it.

```tsx
{summary.ai_summary.available ? (
  <AiSummaryCard summary={summary.ai_summary} />
) : null}
```

When AI is unavailable, the section is omitted. No error, no empty card, no "AI unavailable" banner — because the user has lost nothing that affects the correctness of what they are looking at. Surfacing an error for an optional enhancement teaches users to distrust a working page.

## 12.3 Quota Failures Should Not Occur

`../04_API/users.md` §8 exposes quota consumption at `/users/me/quotas`, and `../04_API/scans.md` §5.2 returns quota headers on scan creation.

The interface reads quotas on load and disables the scan control when exhausted, with an explanation and an upgrade path. A `429 scan_quota_exceeded` reaching the user means the interface failed to prevent an action it knew would fail — `DASHBOARD.md` §9 specifies the display.

## 12.4 Stale Data Is Marked, Not Hidden

When a background refetch fails, the previous data stays on screen with a quiet indicator:

```tsx
{query.isError && query.data ? (
  <StaleDataNotice
    lastUpdated={query.dataUpdatedAt}
    onRetry={query.refetch}
  />
) : null}
```

Discarding usable data because a refresh failed is worse than showing it with a timestamp. A user who can see "as of 2 minutes ago" can decide whether that matters; a user staring at an error card cannot work at all.

---

# 13. State Management Rules

| Rule | Rationale |
|------|-----------|
| Server data lives only in TanStack Query | Two copies eventually disagree |
| No global store | InspectWP has almost no genuine client state |
| Query keys are centralized and hierarchical | Precise invalidation; no typos |
| Filter objects are normalized before keying | Prevents duplicate cache entries |
| Immutable resources use `staleTime: Infinity` | A cached copy can never be wrong |
| Client cache lifetimes match API directives | Neither over- nor under-caching |
| Invalidation follows the dependency map in §7.1 | Denormalized counts span resources |
| Invalidation goes through the shared helper | One place to extend |
| Polling stops on `is_terminal` | Status lists break on new members |
| Polling pauses in background tabs | Prevents wasted request volume |
| Optimistic updates only for local transitions | Guessing server-computed values misleads |
| Denormalized counts are never optimistic | A flickering wrong count is worse than a late right one |
| Creation is never optimistic | The server assigns identity |
| Contexts wrap queries, never duplicate them | Keeps one source of truth |
| All dates format through preferences | Otherwise the interface contradicts itself |
| Errors recover by category | New codes must be safe |
| AI failures degrade silently | Optional content must not raise alarms |
| Stale data is marked, not discarded | Usable data beats an error card |

---

# 14. Summary

InspectWP separates state into five kinds with one home each. TanStack Query owns everything the API owns; React Context holds a small amount of session state derived from queries rather than copied from them; the URL holds filters and sort; React Hook Form holds form fields; and everything else is local and dies with its component. There is no global store, because the application has almost no state that is genuinely client-owned.

Cache lifetimes follow the API's own guarantees rather than a guessed default. Completed scans, finding evidence, and pinned Knowledge Base versions are cached indefinitely because `ADR-010` makes them immutable and a cached copy can never be stale-but-wrong. Data that is *mostly* immutable — a finding, whose lifecycle status can change — is cached briefly, because the distinction between "never changes" and "mostly never changes" is exactly where an indefinite cache becomes a wrong screen.

The resource dependency map in §7.1 is the document's centre of gravity. Denormalized counts mean a completed scan changes numbers on findings, websites, and projects, and a finding status change alters two other resources. Invalidating too narrowly is how a dashboard ends up showing one critical finding that the findings table says is resolved — and a user who catches that once stops trusting every number the product shows them.

Optimistic updates are used only for transitions whose outcome the request fully determines, and never for server-computed counts. A count that flickers to a wrong value before correcting itself is worse than one that arrives a moment late, because the user has no way to know which reading to believe.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `API_CLIENT.md`
- `AUTH_FLOW.md`
- `FORMS.md`
- `TABLES.md`
- `ERROR_BOUNDARIES.md`
- `PERFORMANCE.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/PAGINATION.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/scans.md`
- `../04_API/findings.md`
- `../04_API/profile.md`
- `../01_ARCHITECTURE/DECISIONS.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial State Management specification |
