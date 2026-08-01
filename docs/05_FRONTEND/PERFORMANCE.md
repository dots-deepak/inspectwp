# InspectWP - Frontend Performance

**Project:** InspectWP  
**Document:** Performance  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the performance budgets of the InspectWP web application and the techniques that meet them.

`../00_OVERVIEW/00_PROJECT_VISION.md` §4 lists performance as a core product principle: the platform should feel responsive even when scanning multiple websites. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 sets a 300 ms API budget and a 500 ms dashboard budget, and `../04_API/API_GUIDELINES.md` §19 assigns per-endpoint budgets on the server side.

The frontend's obligation is to not squander those budgets. An API that answers in 180 ms rendered by a client that ships 900 KB of JavaScript produces a slow product, and the user experiences the total rather than the parts. The techniques below exist to keep the client's share of the total small.

---

# 2. Scope

## In Scope

- Performance budgets and Core Web Vitals targets
- Code splitting and lazy loading
- Server Component strategy as a performance technique
- Streaming and Suspense
- Font and image optimization
- Client and network caching
- Memoization
- List and table performance
- Bundle composition and enforcement
- Measurement

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Server-side API performance | `../04_API/API_GUIDELINES.md` §19 |
| Database query performance | `../03_DATABASE/DATABASE_SCHEMA.md` §21 |
| Scanner execution time | `../02_SCANNER/RULE_ENGINE.md` §20 |
| Query caching semantics | `STATE_MANAGEMENT.md` §6 |
| Rendering strategy rationale | `ARCHITECTURE.md` §5 |
| Deployment and CDN configuration | `../10_DEPLOYMENT/` |

---

# 3. Budgets

## 3.1 Core Web Vitals

| Metric | Target | Threshold |
|--------|-------:|-----------|
| Largest Contentful Paint | < 1.8s | Good < 2.5s |
| Interaction to Next Paint | < 130ms | Good < 200ms |
| Cumulative Layout Shift | < 0.05 | Good < 0.1 |
| Time to First Byte | < 500ms | Good < 800ms |
| First Contentful Paint | < 1.2s | — |

Targets are set inside the "good" thresholds rather than at them, so ordinary variance does not push a release into the "needs improvement" band.

## 3.2 Application Budgets

| Measure | Budget |
|---------|-------:|
| Shared JavaScript (first load) | 130 KB gzipped |
| Route-specific JavaScript | 60 KB gzipped |
| Total first load, dashboard | 190 KB gzipped |
| CSS | 25 KB gzipped |
| Dashboard interactive | < 1.5s |
| Route transition | < 200ms |
| Table filter response | < 400ms |
| Table sort response | < 400ms |
| Panel or drawer open | < 100ms |
| Theme switch | < 50ms |

## 3.3 Why the Dashboard Budget Is the One That Matters

The dashboard is the landing screen after every sign-in and the most frequently visited route in the application. It is also the most expensive: it composes project summaries, website overviews, quota state, and recent activity, and it is the only screen with charts.

If the dashboard is fast, the product feels fast. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 gives it 500 ms server-side, and §7 below explains how streaming makes that a *perceived* 500 ms rather than a wait for the slowest widget.

---

# 4. Code Splitting

## 4.1 Automatic Route Splitting

The App Router splits by route automatically. Each route's components, and only those, load when it is visited.

This is why the folder structure in `ARCHITECTURE.md` §3 matters for performance and not only for organization: a module imported by two routes appears in the shared bundle, while one imported by a single route stays in that route's chunk.

## 4.2 Deliberate Lazy Loading

| Component | Reason | Loaded |
|-----------|--------|--------|
| Charts (Recharts) | Large dependency, DOM-dependent | On chart render |
| Command palette | Rarely opened | On `Cmd+K` |
| Evidence viewer with syntax highlighting | Only on expansion | On open |
| Report preview | Only on the report page | On demand |
| Time zone picker | Large IANA list | On focus |
| Markdown renderer | Knowledge Base only | On article render |

```tsx
const SeverityDonutChart = dynamic(
  () => import('@/components/charts/SeverityDonutChart').then((m) => m.SeverityDonutChart),
  { ssr: false, loading: () => <ChartSkeleton className="h-48" /> },
)
```

## 4.3 Charts Are the Single Largest Win

Recharts and its D3 dependencies are the biggest client dependency in the application. A static import into any shared module pulls it into the shared bundle, where it loads on every route — including the findings table, the settings pages, and the sign-in screen, none of which render a chart.

Lazy loading keeps roughly 90 KB out of the initial payload. `ssr: false` is required because Recharts measures the DOM to size its container.

`COMPONENT_GUIDELINES.md` §8.3 makes this a component rule rather than an optimization, because a single careless static import silently reverses it.

## 4.4 Barrel Files Are Kept Shallow

```ts
// ❌ importing one component pulls in the whole tree
// components/index.ts
export * from './ui'
export * from './data'
export * from './charts'    // Recharts now reaches every consumer
export * from './security'
```

Barrel files exist only at feature and category roots, per `COMPONENT_GUIDELINES.md` §5.4. A root barrel re-exporting everything defeats tree-shaking and is how a chart library ends up in a sign-in page bundle.

`components/charts/` has no barrel at all. Consumers import the specific chart, which forces the lazy-loading decision to be visible at the call site.

---

# 5. Server Components as a Performance Technique

## 5.1 The Mechanism

A Server Component's JavaScript never reaches the browser. It renders to HTML on the server and ships as markup.

For an application with as many small presentational components as this one, that is the dominant lever. `ARCHITECTURE.md` §6 makes Server Components the default and requires the `"use client"` boundary to sit as deep as possible.

## 5.2 The Findings Table Illustrates the Scale

A findings page shows 50 rows. Each row renders a severity badge, a status badge, a confidence indicator, and a formatted timestamp.

| Component | Instances | Tier | Ships to Client |
|-----------|----------:|------|:---------------:|
| `SeverityBadge` | 50 | 2 | ✖ |
| `StatusBadge` | 50 | 2 | ✖ |
| `ConfidenceIndicator` | 50 | 2 | ✖ |
| `FindingRow` interaction | 50 | 3 | ✔ |

Keeping the three badge components server-rendered removes 150 component instances from the client bundle and from hydration. They are pure functions of their props, so there is nothing for the client to do with them.

`COMPONENT_GUIDELINES.md` §8.2 records this as a component obligation.

## 5.3 The Boundary Position Is Measurable

```tsx
// ❌ PageContainer, PageHeader, and every static child ship to the client
"use client"
export default function FindingsPage() { /* ... */ }

// ✅ only the interactive workspace ships
export default function FindingsPage() {
  return (
    <PageContainer>
      <PageHeader title="Findings" />
      <FindingsWorkspace />
    </PageContainer>
  )
}
```

A `"use client"` at the route level converts the whole subtree to client components. This is the most common way a route exceeds its 60 KB budget, and it is invisible in review unless someone checks the bundle.

---

# 6. Fonts

```ts
// lib/fonts.ts
export const inter = Inter({
  subsets: ['latin'],
  variable: '--font-sans',
  display: 'swap',
  preload: true,
})

export const mono = JetBrains_Mono({
  subsets: ['latin'],
  variable: '--font-mono',
  display: 'swap',
  preload: false,
})
```

| Decision | Reason |
|----------|--------|
| `next/font` | Self-hosts, inlines the CSS, eliminates a third-party request |
| Variable fonts | One file covers every weight |
| `display: 'swap'` | Text renders immediately in a fallback |
| `subsets: ['latin']` | Phase 1 is English-only per `../04_API/profile.md` §3.2 |
| Monospace not preloaded | Used in evidence and identifiers, below the fold |

`next/font` also generates a size-adjusted fallback, which is what keeps the swap from causing layout shift. A self-hosted font without that adjustment trades a network request for a CLS regression.

Monospace is deliberately not preloaded. It appears in evidence panels, rule identifiers, and header values — none of which are in the initial viewport on any route.

---

# 7. Streaming and Suspense

## 7.1 The Dashboard Composition

```tsx
export default function DashboardPage() {
  return (
    <PageContainer>
      <PageHeader title="Dashboard" />

      <div className="grid gap-6 lg:grid-cols-3">
        <Suspense fallback={<ScoreCardSkeleton />}><SecurityScoreCard /></Suspense>
        <Suspense fallback={<BreakdownSkeleton />}><RiskBreakdown /></Suspense>
        <Suspense fallback={<QuotaSkeleton />}><QuotaCard /></Suspense>
      </div>

      <Suspense fallback={<TableSkeleton rows={5} />}><RecentScansTable /></Suspense>
      <Suspense fallback={<ListSkeleton rows={4} />}><WebsiteList /></Suspense>
    </PageContainer>
  )
}
```

## 7.2 Why Independent Boundaries Matter

Without them, the page waits for the slowest request before rendering anything:

```
Shared boundary
├── score       120ms
├── breakdown   180ms
├── quota        60ms
├── scans       340ms
└── websites    210ms
                ─────
Nothing visible until  340ms
```

With independent boundaries, each region appears as it resolves:

```
 60ms  quota
120ms  score
180ms  breakdown
210ms  websites
340ms  scans
```

The shell and page header render immediately. Total wall clock is unchanged, but perceived performance is transformed — and perceived performance is what the 500 ms dashboard budget is actually about.

`ERROR_BOUNDARIES.md` §8.1 pairs each Suspense boundary with an error boundary, so a failing widget also replaces only itself.

## 7.3 Skeletons Prevent Layout Shift

Each skeleton reproduces the dimensions of what replaces it. A skeleton of the wrong height causes content below it to jump, which is a direct CLS regression.

`ARCHITECTURE.md` §11.2 specifies the requirement; §11 below covers measurement.

---

# 8. Images

## 8.1 Inventory

InspectWP has very few images, which is a consequence of the monochrome design language in `DESIGN_SYSTEM.md`.

| Asset | Handling |
|-------|----------|
| Logo | Inline SVG with `currentColor` |
| Icons | Lucide SVG components |
| User avatars | `next/image`, remote, fixed dimensions |
| Empty state illustrations | Lucide icons, not raster images |
| Open Graph image | Static, generated at build |
| Knowledge Base diagrams (Phase 2) | `next/image` with explicit dimensions |

## 8.2 Rules

```tsx
<Image
  src={user.avatar_url}
  alt=""
  width={32}
  height={32}
  className="rounded-full"
/>
```

| Rule | Reason |
|------|--------|
| Explicit `width` and `height` always | Reserves space; prevents CLS |
| `priority` only on above-the-fold hero images | Preloading everything defeats the purpose |
| Remote hosts allowlisted in `next.config.ts` | Prevents the optimizer being used as an open proxy |
| Empty `alt` on decorative avatars | The adjacent name is the accessible label |
| SVG for anything monochrome | Scales without a raster request |

The remote-host allowlist is a security requirement as much as a performance one. An unrestricted image optimizer will fetch and cache arbitrary URLs, which is the same server-side request forgery surface that `../04_API/websites.md` §6.3 restricts for scan targets.

---

# 9. Caching

## 9.1 Three Layers

```
Layer 1 — TanStack Query        in memory, per tab
          STATE_MANAGEMENT.md §6

Layer 2 — HTTP cache            browser, honours API directives
          ../04_API/API_GUIDELINES.md §11

Layer 3 — Next.js Data Cache    server, public routes only
          ROUTING.md §5.3
```

## 9.2 Immutable Data Is Cached Indefinitely

| Resource | `staleTime` | Basis |
|----------|------------:|-------|
| Completed scan | Infinity | `ADR-010` |
| Scan artifact | Infinity | Immutable |
| Finding evidence | Infinity | Never changes |
| Knowledge Base version | Infinity | Published versions are immutable |
| Knowledge Base article | 1 hour | `public, max-age=3600` |
| Security check catalog | 1 hour | Changes on rule releases |
| Website overview | 30 seconds | Counts change on scan completion |
| Running scan status | 0 | The point is to observe change |

`staleTime: Infinity` is not a guess. `../04_API/scans.md` §16 lists five explicit immutability guarantees, so a cached completed scan can never be stale-but-wrong. `STATE_MANAGEMENT.md` §6.2 records the reasoning.

This is a substantial win in practice: a user comparing scans, reading findings, and generating a report navigates repeatedly across the same immutable records, and none of those navigations issue a request.

## 9.3 The Knowledge Base Is the Best Cache Target

`../04_API/knowledge_base.md` §9 grants Knowledge Base responses `public, max-age=3600, stale-while-revalidate=86400`, and specific versions `immutable`.

Three consequences:

- Public Knowledge Base routes are statically rendered with hourly revalidation (`ROUTING.md` §5.3), so they never touch the API
- Finding guidance resolves from cache after the first read of an article
- A report with fourteen findings resolves fourteen articles, nearly all from cache

`../03_DATABASE/knowledge_base.md` §15 anticipates exactly this: articles change infrequently, frequently accessed entries should be cached, and reports should avoid repeated queries for identical articles.

## 9.4 Prefetching

| Trigger | Prefetch |
|---------|----------|
| Hover a website row | Website overview |
| Hover a scan row | Scan summary |
| Hover a finding row | Finding evidence |
| Website page loads | Latest scan and open findings |
| Login completes | Profile |
| Findings list renders | The first three Knowledge Base articles referenced |

```tsx
function useHoverPrefetch(websiteId: string) {
  const qc = useQueryClient()
  return () => {
    void qc.prefetchQuery({
      queryKey: queryKeys.websites.overview(websiteId),
      queryFn: () => getWebsiteOverview(websiteId),
      staleTime: 30_000,
    })
  }
}
```

Hover prefetching makes a click feel instant, because the data is usually already cached by the time the navigation completes.

It is applied only to `GET` requests, and only where the payload is small. Prefetching a Scan Artifact on hover would transfer a large document for a row the user may never click.

---

# 10. Memoization and List Performance

## 10.1 Memoize on Evidence

```tsx
export const FindingRow = memo(
  function FindingRow({ finding, isSelected, onSelect }: FindingRowProps) { /* ... */ },
  (prev, next) =>
    prev.finding.finding_id === next.finding.finding_id &&
    prev.finding.status === next.finding.status &&
    prev.isSelected === next.isSelected,
)
```

Justified because the row renders 50 times and re-renders whenever a sibling's selection changes.

The custom comparator compares only the fields the row displays. A default shallow comparison would fail every time, because the parent recreates the finding object reference on each refetch.

## 10.2 Do Not Memoize Trivial Components

```tsx
// ❌ the comparison costs more than the render
export const SeverityBadge = memo(function SeverityBadge({ severity }) {
  return <Badge>{severityLabel(severity)}</Badge>
})
```

`SeverityBadge` renders a span from a string. Wrapping it in `memo` adds a prop comparison on every render to avoid work cheaper than the comparison itself.

`COMPONENT_GUIDELINES.md` §10.1 states the rule: memoization requires evidence from list size or render cost.

## 10.3 Stable Handler Identity

```tsx
const handleSelect = useCallback((findingId: string) => {
  setSelectedIds((prev) => {
    const next = new Set(prev)
    next.has(findingId) ? next.delete(findingId) : next.add(findingId)
    return next
  })
}, [])
```

An inline arrow creates a new reference each parent render, defeating `memo` on every row. The functional `setState` form avoids depending on `selectedIds`, so the callback is stable for the component's lifetime.

## 10.4 Virtualization Is Rarely Needed

`TABLES.md` §12 restricts virtualization to above 500 loaded rows.

Page sizes cap at 50–100, so a user must traverse many pages to reach that threshold. Virtualization breaks browser find-in-page, complicates keyboard navigation, and confuses screen reader row counting — applying it to a 50-row table trades real accessibility for imaginary performance.

## 10.5 Expensive Derivations Are Memoized

```tsx
const grouped = useMemo(
  () => groupBy(findings, (f) => f.category),
  [findings],
)
```

Grouping, sorting, and aggregating over a loaded page are memoized. Formatting a single value is not — `useMemo` around a date format costs more than the format.

---

# 11. Measuring Layout Shift

## 11.1 Sources and Mitigations

| Source | Mitigation |
|--------|-----------|
| Font swap | `next/font` size-adjusted fallback |
| Images without dimensions | Explicit `width` and `height` always |
| Skeleton height mismatch | Skeletons reproduce final dimensions |
| Late-loading charts | Fixed-height container with a matching skeleton |
| Buttons changing width on load | Preserved width during pending state |
| Toasts inserted in flow | Rendered in a fixed-position portal |
| Verification banner appearing | Reserved space, or `position: sticky` |
| Table rows appended | Appended below; existing rows do not move |

## 11.2 Chart Containers Are Fixed

```tsx
<div className="h-48">
  <Suspense fallback={<ChartSkeleton className="h-48" />}>
    <SeverityDonutChart data={data} />
  </Suspense>
</div>
```

The height is on the wrapper, not the chart. A lazily loaded chart resolving into an auto-height container shifts everything below it.

## 11.3 Buttons Preserve Width

```tsx
<Button disabled={isPending} className="min-w-[8.5rem]">
  {isPending ? (
    <><Loader2 className="mr-2 size-4 animate-spin" /> Adding website…</>
  ) : (
    'Add website'
  )}
</Button>
```

"Add website" and "Adding website…" have different widths, and a button that grows mid-submission shifts adjacent controls. `FORMS.md` §8.2 records the requirement.

---

# 12. Enforcement

## 12.1 CI Gates

| Check | Tool | Gate |
|-------|------|------|
| Bundle size | `@next/bundle-analyzer` with limits | Blocks merge |
| Lighthouse performance | Lighthouse CI | Score ≥ 90 |
| Core Web Vitals | Lighthouse CI | All within §3.1 |
| Unexpected dependency in shared bundle | Custom check | Blocks merge |
| Duplicate dependency versions | `npm dedupe --dry-run` | Warns |

## 12.2 The Shared Bundle Check

```
Forbidden in the shared bundle:
  recharts
  d3-*
  react-syntax-highlighter
  any markdown renderer
  the full IANA time zone dataset
```

This is the check that prevents silent regression. Each of these enters the shared bundle through a single careless static import, and none of them is visible in a code review that is looking at logic rather than imports.

Asserting it in CI turns "did someone accidentally import Recharts into a shared module?" from a question nobody asks into a build failure.

## 12.3 Real-User Monitoring

```tsx
// app/reportWebVitals.ts
export function reportWebVitals(metric: NextWebVitalsMetric) {
  void fetch('/api/vitals', {
    method: 'POST',
    keepalive: true,
    body: JSON.stringify({
      name: metric.name,
      value: metric.value,
      route: sanitizeRoute(window.location.pathname),
      release: process.env.NEXT_PUBLIC_RELEASE,
    }),
  })
}
```

`sanitizeRoute` replaces identifiers with their path template — `/websites/[websiteId]` rather than the resolved path — so no customer identifier reaches the metrics store. `ERROR_BOUNDARIES.md` §9.3 applies the same rule to error reporting.

Lab measurements catch regressions before release; field measurements reveal what users on real devices and networks actually experience. An agency user on a laptop with twenty tabs open is not represented by a CI run.

---

# 13. Perceived Performance

Some of the largest wins are not measured by any of the metrics above.

| Technique | Effect |
|-----------|--------|
| Streamed widgets | Content appears progressively rather than all at once |
| Hover prefetch | Navigation feels instant |
| Optimistic status changes | A badge updates before the request returns |
| Filter changes dim rather than clear | No flash of empty state |
| Skeletons matching layout | The page does not jump |
| Determinate scan progress | A 30-second wait feels bounded |
| Seeded session cache on login | No flash before the shell renders |
| Immutable data cached forever | Revisiting a scan is instantaneous |

## 13.1 Determinate Progress Changes a 30-Second Wait

`../04_API/scans.md` §6.2 returns `progress_percent`, `current_stage`, `rules_executed`, and `estimated_remaining_seconds`.

```
Scanning example.com

████████████████░░░░░░░░  62%

Checking WordPress security · 29 of 47 rules · about 11s remaining
```

A full scan targets 30 seconds (`../02_SCANNER/RULE_ENGINE.md` §20), which is long enough that an indeterminate spinner reads as a hung page. A determinate bar with a named stage makes the same 30 seconds feel bounded and purposeful.

The API supplies all four values specifically so the interface can do this. `ARCHITECTURE.md` §11.4 records the requirement.

## 13.2 Filter Changes Dim Rather Than Clear

`TABLES.md` §6.7 keeps the previous page visible at reduced opacity while a filtered request resolves. Clearing the table would flash an empty state that reads as "no results" before results arrive — a detail that makes filtering feel unreliable regardless of how fast it actually is.

---

# 14. Performance Rules

| Rule | Rationale |
|------|-----------|
| Server Components by default | Their JavaScript never ships |
| `"use client"` as deep as possible | Route-level directives ship the whole subtree |
| Charts always lazily loaded | The single largest bundle win |
| No root barrel re-exporting categories | Defeats tree-shaking |
| No barrel in `components/charts/` | Forces the lazy decision to be visible |
| Fonts through `next/font` | Self-hosted, size-adjusted, no CLS |
| Monospace not preloaded | Below the fold on every route |
| Independent Suspense boundaries | Perceived performance, not total time |
| Skeletons reproduce final dimensions | Prevents layout shift |
| Explicit image dimensions always | Reserves space |
| Remote image hosts allowlisted | Also an SSRF control |
| Immutable resources cached indefinitely | A cached copy cannot be wrong |
| Client cache aligned to API directives | Neither over- nor under-caching |
| Hover prefetch on small `GET` payloads only | Large prefetches waste bandwidth |
| Memoize on evidence, not instinct | The comparison can cost more than the render |
| Custom comparators on list rows | Object identity changes on refetch |
| Stable handler identity in lists | Otherwise `memo` is defeated |
| Virtualize only above 500 rows | It costs real accessibility |
| Fixed-height chart containers | Lazily loaded charts shift the page |
| Buttons preserve width when pending | Label changes shift adjacent controls |
| Bundle composition asserted in CI | Regression is invisible in code review |
| Routes sanitized in metrics and error reports | Identifiers must not leak |

---

# 15. Summary

The frontend's performance obligation is not to squander the budgets the backend already meets. An API answering in 180 ms rendered by a client shipping 900 KB of JavaScript produces a slow product, because the user experiences the total.

The dominant lever is Server Components. A findings page renders 150 badge and indicator instances, all of which are pure functions of their props and none of which need to reach the browser — so the `"use client"` boundary is pushed as deep as the tree allows, and a route-level directive that ships an entire subtree is the most common way a route exceeds its budget.

Lazy loading charts is the single largest bundle win, keeping roughly 90 KB of Recharts and D3 out of every route that renders no chart. It is protected by two structural decisions rather than by discipline alone: `components/charts/` has no barrel file, so the lazy decision must be made visibly at each call site, and CI asserts that Recharts never appears in the shared bundle. A careless static import is invisible in a review that is reading logic rather than imports.

Caching leans on the API's own guarantees. `ADR-010` makes completed scans, evidence, and published Knowledge Base versions immutable, so they are cached indefinitely — a cached copy of immutable data cannot be stale-but-wrong. That turns the most common navigation pattern in the product, moving repeatedly between a scan, its findings, and their guidance, into a sequence with no requests at all.

The largest perceived wins are not in any Core Web Vital. Independent Suspense boundaries make the dashboard appear progressively rather than waiting on its slowest widget, and a determinate scan progress bar with a named stage turns a 30-second wait from a possibly-hung page into a bounded, explicable one. The API returns `progress_percent`, `current_stage`, and `estimated_remaining_seconds` precisely so the interface can do that.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `COMPONENT_GUIDELINES.md`
- `TABLES.md`
- `ERROR_BOUNDARIES.md`
- `DESIGN_SYSTEM.md`
- `DASHBOARD.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/scans.md`
- `../04_API/knowledge_base.md`
- `../03_DATABASE/knowledge_base.md`
- `../10_DEPLOYMENT/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Performance specification |
