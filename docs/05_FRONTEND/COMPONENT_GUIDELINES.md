# InspectWP - Component Guidelines

**Project:** InspectWP  
**Document:** Component Guidelines  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how components are structured, named, composed, and typed in the InspectWP web application.

`../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §3 requires Single Responsibility, composition over inheritance, and convention over configuration. This document applies those principles to React components, so that a developer joining the project can predict where a component lives, what its props look like, and whether it may fetch data — without reading its implementation.

The alternative is a codebase where three components render a severity badge, two of them slightly wrong, and none of them reusable. That outcome is not caused by carelessness; it is caused by the absence of an agreed answer to "where does this go and what may it do?"

---

# 2. Scope

## In Scope

- The component tier model and where each tier lives
- Naming conventions
- File and folder structure
- Composition patterns
- Props design and typing
- Server and Client Component boundaries per tier
- Accessibility obligations per component
- Performance obligations
- The component review checklist

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Visual tokens and the core component set | `DESIGN_SYSTEM.md` |
| Application structure and dependency rules | `ARCHITECTURE.md` |
| Data fetching and caching | `STATE_MANAGEMENT.md` |
| Form components | `FORMS.md` |
| Table components | `TABLES.md` |
| WCAG conformance detail | `ACCESSIBILITY.md` |
| Measurement and budgets | `PERFORMANCE.md` |

---

# 3. The Tier Model

Components fall into four tiers. The tier determines the location, the permitted dependencies, and whether the component may know about a domain resource.

```
┌──────────────────────────────────────────────────────────────┐
│ Tier 1 — Primitives                      components/ui/      │
│ shadcn/ui. Button, Input, Dialog, Badge, Table, Tooltip.     │
│ Knows: nothing about InspectWP                               │
│ May fetch: no                                                │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Tier 2 — Shared Components   components/data · feedback ·    │
│                              charts · security               │
│ DataTable, EmptyState, ErrorState, SeverityBadge,            │
│ SecurityScore, SeverityBarChart.                             │
│ Knows: shared enum types only                                │
│ May fetch: no                                                │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Tier 3 — Feature Components   features/*/components/         │
│ FindingsTable, EvidencePanel, ScanProgressCard,              │
│ VerificationInstructions.                                    │
│ Knows: one domain resource                                   │
│ May fetch: yes, through its feature's hooks                  │
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ Tier 4 — Route Compositions   app/**/page.tsx · layout.tsx   │
│ Arranges Tier 3 components. Owns no logic.                   │
│ Knows: which features a screen needs                         │
│ May fetch: no — composes only                                │
└──────────────────────────────────────────────────────────────┘
```

## 3.1 Dependency Direction

```
Tier 4  →  Tier 3  →  Tier 2  →  Tier 1

Never upward.
```

| Forbidden | Consequence |
|-----------|-------------|
| Tier 2 imports a feature type | The component is no longer shareable |
| Tier 2 fetches data | Bypasses the cache; unusable in a table cell |
| Tier 1 knows about severity | Primitives become application-specific |
| Tier 3 imports another feature's internals | Creates a feature dependency graph |
| Tier 4 contains logic | Logic becomes untestable and unreusable |

## 3.2 The Tier 2 Boundary Is the One That Matters

`SeverityBadge` is Tier 2 and takes `severity: string`. It does **not** take `finding: Finding`.

The difference decides whether it can be used in the Knowledge Base article view, the rule catalog, the scan summary, the report preview, and the dashboard breakdown — or only in findings.

```tsx
// ❌ Tier 2 component bound to a feature
export function SeverityBadge({ finding }: { finding: Finding }) {
  return <Badge>{finding.severity}</Badge>
}

// ✅ Tier 2 component taking a primitive
export function SeverityBadge({ severity }: { severity: string }) {
  return <Badge>{severityLabel(severity)}</Badge>
}
```

The second form works everywhere severity appears. The first works in one place and will be copied into a second, which is how a codebase acquires two severity badges that eventually disagree.

## 3.3 Why `security/` Is Tier 2 Rather Than a Feature

`components/security/` holds `SeverityBadge`, `SecurityScore`, `GradeBadge`, `ConfidenceIndicator`, and `StatusBadge`.

These use domain vocabulary but appear across findings, scans, websites, projects, reports, the dashboard, and the Knowledge Base. Placing them inside any one feature would force six features to import from that one, violating §3.1.

They qualify as Tier 2 because they take shared enum types from `types/api.ts` — which every tier may import — and know nothing about the resources that carry those enums. `ARCHITECTURE.md` §3.1 records the same decision.

---

# 4. Naming

## 4.1 Conventions

| Element | Convention | Example |
|---------|-----------|---------|
| Component file | `PascalCase.tsx` | `FindingsTable.tsx` |
| Component name | `PascalCase`, matches the filename | `FindingsTable` |
| Hook file | `camelCase.ts` with `use` prefix | `useFindings.ts` |
| Utility file | `camelCase.ts` | `formatDate.ts` |
| Type file | `camelCase.ts` or `index.ts` | `types/index.ts` |
| Schema file | `camelCase.schema.ts` | `createWebsite.schema.ts` |
| Folder | `kebab-case` | `knowledge-base/` |
| Props type | `{Component}Props` | `FindingsTableProps` |
| Boolean prop | `is`, `has`, `can`, `should` | `isLoading`, `canVerify` |
| Handler prop | `on{Event}` | `onSelect`, `onStatusChange` |
| Render prop | `render{Slot}` | `renderEmpty`, `renderActions` |

Folders use `kebab-case` while component files use `PascalCase`. This matches the `snake_case` folder and `PascalCase` class convention in `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §13, adapted to JavaScript idiom, and it keeps folder names URL-safe where they mirror routes.

## 4.2 Name by Domain, Not by Shape

```
❌ Table.tsx           in features/findings/
❌ Panel.tsx           in features/scans/
❌ Card.tsx            in features/websites/

✅ FindingsTable.tsx
✅ ScanProgressPanel.tsx
✅ WebsiteSummaryCard.tsx
```

Shape-based names collide across features and are unsearchable. Six files named `Table.tsx` in an editor's file switcher are indistinguishable, and the import list at the top of a route composition becomes meaningless.

## 4.3 Names Match the Domain Vocabulary

Component names use the terminology from `../04_API/README.md` §8 and the entity documents:

| Correct | Incorrect | Reason |
|---------|-----------|--------|
| `ScanSessionCard` or `ScanCard` | `AuditCard` | The entity is a Scan Session |
| `FindingsTable` | `IssuesTable`, `VulnsTable` | The entity is a Finding Instance |
| `KnowledgeBaseDrawer` | `HelpDrawer`, `DocsDrawer` | The entity is a Knowledge Base article |
| `SecurityCheckCatalog` | `RulesList` | The entity is a Security Check |
| `WebsiteVerification` | `DomainValidation` | The process is ownership verification |

A component named `VulnsTable` renders Finding Instances, and a developer searching for "finding" will not locate it. Consistent vocabulary across API, database, and interface is what `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §23 means by documented modules.

---

# 5. File Structure

## 5.1 One Component Per File

```
components/security/
├── SeverityBadge.tsx
├── SecurityScore.tsx
├── GradeBadge.tsx
├── ConfidenceIndicator.tsx
├── StatusBadge.tsx
└── index.ts
```

Except for tightly coupled subcomponents that are never used independently:

```tsx
// components/data/DataTable.tsx
export function DataTable<T>(props: DataTableProps<T>) { /* ... */ }

function DataTableHeader<T>(props: HeaderProps<T>) { /* ... */ }
function DataTableRow<T>(props: RowProps<T>) { /* ... */ }
function DataTableSkeleton(props: SkeletonProps) { /* ... */ }
```

`DataTableRow` outside `DataTable` is meaningless, so splitting it into its own file adds an import without adding clarity. The test is whether the subcomponent could be used alone.

## 5.2 Internal Ordering

```tsx
"use client"

// 1. Imports — external, then internal
import { useState } from 'react'
import { AlertTriangle } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { cn } from '@/utils/cn'
import type { Severity } from '@/types/api'

// 2. Constants
const SEVERITY_VARIANTS = { /* ... */ } as const

// 3. Props
export interface SeverityBadgeProps {
  severity: string
  size?: 'sm' | 'default'
  className?: string
}

// 4. Component
export function SeverityBadge({ severity, size = 'default', className }: SeverityBadgeProps) {
  // ...
}

// 5. Private helpers
function resolveVariant(severity: string) { /* ... */ }
```

Consistent ordering means a reviewer knows where to look. The props interface immediately above the component is the most important part of the convention, because props are what a reader needs first.

## 5.3 Named Exports Only

```tsx
// ✅
export function SeverityBadge() { /* ... */ }

// ❌
export default function SeverityBadge() { /* ... */ }
```

Named exports are refactor-safe, autocomplete correctly, and cannot be imported under a different name by mistake. The exception is `app/` route files, where Next.js requires a default export.

## 5.4 Barrel Files Mark the Public Surface

```ts
// features/findings/index.ts
export { FindingsTable } from './components/FindingsTable'
export { FindingFilters } from './components/FindingFilters'
export { EvidencePanel } from './components/EvidencePanel'
export { useFindings, useFinding } from './api/queries'
export type { FindingFilterState } from './types'
```

Everything not exported here is private to the feature, per `ARCHITECTURE.md` §4.2. Barrel files exist only at feature and shared-directory roots — not in every folder, which produces circular imports and defeats tree-shaking.

---

# 6. Composition

## 6.1 Composition Over Configuration

```tsx
// ❌ configuration — grows without bound
<Card
  title="Security Score"
  description="Latest scan"
  showBadge
  badgeText="B"
  footerText="Updated 2 minutes ago"
  footerAction="Rescan"
  onFooterAction={handleRescan}
/>

// ✅ composition — extends without modification
<Card>
  <CardHeader>
    <CardTitle>Security Score</CardTitle>
    <CardDescription>Latest scan</CardDescription>
  </CardHeader>
  <CardContent>
    <SecurityScore score={82} grade="B" size="hero" />
  </CardContent>
  <CardFooter>
    <span className="text-xs text-muted-foreground">Updated 2 minutes ago</span>
    <Button size="sm" variant="outline" onClick={handleRescan}>Rescan</Button>
  </CardFooter>
</Card>
```

The configuration form requires a new prop for every variation and eventually contains flags that interact in undocumented ways. The composition form absorbs new requirements without a signature change. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §3 names composition over inheritance as a principle; this is its practical form in React.

## 6.2 Slots for Variable Regions

```tsx
export interface DataTableProps<T> {
  data: T[]
  columns: ColumnDef<T>[]
  renderEmpty?: () => React.ReactNode
  renderError?: (error: ApiError, retry: () => void) => React.ReactNode
  renderRowActions?: (row: T) => React.ReactNode
  toolbar?: React.ReactNode
}
```

Slots let one table serve findings, scans, websites, and reports with entirely different empty states and row actions, without the table knowing what any of them are. `TABLES.md` §4 specifies the table contract.

## 6.3 Wrapping Rather Than Branching

```tsx
// ❌ one component, five modes
<StatusDisplay type="finding" | "scan" | "website" | "report" | "verification" />

// ✅ a shared primitive, wrapped per domain
export function FindingStatusBadge({ status }: { status: string }) {
  return <StatusBadge {...FINDING_STATUS_VARIANTS[status]} />
}
```

A component with a `type` discriminator accumulates conditional logic in every branch until no one can safely change any of it. Thin wrappers over a shared primitive keep each domain's mapping visible and independently changeable.

## 6.4 Container and Presentation

Feature components that fetch are separated from those that render:

```tsx
// container — Tier 3, fetches
"use client"
export function FindingsTableContainer({ websiteId }: { websiteId: string }) {
  const { filters, setFilters } = useFilterParams()
  const query = useFindings({ website_id: websiteId, ...filters })

  if (query.isLoading) return <FindingsTableSkeleton />
  if (query.isError) return <ErrorState error={query.error} onRetry={query.refetch} />

  return (
    <FindingsTable
      findings={query.data.pages.flatMap((p) => p.data)}
      hasMore={query.hasNextPage}
      isFetchingMore={query.isFetchingNextPage}
      onLoadMore={query.fetchNextPage}
      filters={filters}
      onFiltersChange={setFilters}
    />
  )
}

// presentation — testable without a query client
export function FindingsTable({ findings, hasMore, /* ... */ }: FindingsTableProps) {
  // ...
}
```

The presentation component can be rendered in a test or a visual review with plain arrays. The container is thin enough that its own test is trivial. Merging the two produces a component that cannot be rendered without mocking a query client and an API.

---

# 7. Props

## 7.1 Rules

| Rule | Rationale |
|------|-----------|
| Explicit interface, exported | Consumers and tests need the type |
| No `any` | Types are generated; `any` discards them |
| Prefer primitives and shared types | Keeps Tier 2 reusable |
| Optional props have defaults | Callers should not need to pass everything |
| Booleans default to `false` | `isDisabled` defaults off, not on |
| Accept `className` on visual components | Enables contextual spacing |
| Never accept `style` | Bypasses the token system |
| Handlers named `on{Event}` | Predictable |
| Fewer than eight props | More indicates missing composition |

## 7.2 `className` Yes, `style` No

```tsx
export interface SeverityBadgeProps {
  severity: string
  size?: 'sm' | 'default'
  className?: string          // ✅ merged with cn()
  style?: CSSProperties       // ❌ never
}
```

`className` lets a caller adjust spacing or width in context, and the values still come from Tailwind and therefore from the design tokens.

`style` accepts arbitrary values, which is how a hardcoded `color: '#ff0000'` enters the codebase and survives a theme change into dark mode as an unreadable red on near-black. `DESIGN_SYSTEM.md` §4.1 forbids literal colours for exactly this reason.

## 7.3 Merging Class Names

```tsx
import { cn } from '@/utils/cn'

export function SeverityBadge({ className, ...props }: SeverityBadgeProps) {
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-sm', variant.className, className)}>
      {/* ... */}
    </span>
  )
}
```

`cn` combines `clsx` and `tailwind-merge`, so a caller-supplied `px-4` correctly overrides a default `px-2` rather than producing both classes and depending on stylesheet order.

## 7.4 Discriminated Unions Over Boolean Combinations

```tsx
// ❌ four boolean combinations, two of them meaningless
interface Props {
  isLoading?: boolean
  isError?: boolean
  error?: ApiError
  data?: Finding[]
}

// ✅ states that cannot be combined incorrectly
type Props =
  | { state: 'loading' }
  | { state: 'error'; error: ApiError; onRetry: () => void }
  | { state: 'empty' }
  | { state: 'ready'; findings: Finding[] }
```

The union makes `isLoading && isError` unrepresentable, and TypeScript enforces that `error` is present exactly when `state` is `error`.

## 7.5 Never Pass a Whole Resource Into Tier 2

```tsx
// ❌
<SecurityScore website={website} />

// ✅
<SecurityScore score={website.latest_security_score} grade={website.latest_grade} />
```

The second form works for a website, a scan, a project summary, and a report — all four of which carry a score. The first works for a website only.

---

# 8. Server and Client Components per Tier

## 8.1 Default by Tier

| Tier | Default | Client When |
|------|---------|-------------|
| Tier 1 primitives | Mixed — shadcn/ui marks its own | Interactive primitives are already marked |
| Tier 2 shared | Server | Charts, anything with state |
| Tier 3 feature | Client | Almost always — they fetch or interact |
| Tier 4 route | Server | Never; push interactivity into Tier 3 |

## 8.2 Tier 2 Components Should Stay on the Server

`SeverityBadge`, `SecurityScore`, `GradeBadge`, and `StatusBadge` are pure functions of their props. They render on the server and ship no JavaScript.

This matters at scale rather than individually. A findings table with fifty rows renders fifty severity badges, fifty status badges, and fifty confidence indicators. Keeping them server-rendered removes a hundred and fifty component instances from the client bundle and the hydration pass. `PERFORMANCE.md` §10 tracks the budget this protects.

## 8.3 Charts Must Be Client Components and Lazily Loaded

```tsx
// components/charts/SeverityBarChart.tsx
"use client"
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
```

```tsx
// consumer
const SeverityBarChart = dynamic(
  () => import('@/components/charts/SeverityBarChart').then((m) => m.SeverityBarChart),
  { ssr: false, loading: () => <ChartSkeleton /> },
)
```

Recharts requires DOM measurement, so it cannot render on the server. It is also a substantial dependency, and static importing it into a shared module pulls it into every page that transitively imports that module — including pages with no charts. `PERFORMANCE.md` §4 specifies the lazy-loading rule.

## 8.4 Keep the Boundary Deep

```tsx
// ❌ whole route becomes client-rendered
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

// ✅ only the interactive island
export default function FindingsPage() {
  return (
    <PageContainer>
      <PageHeader title="Findings" />
      <FindingsWorkspace />
    </PageContainer>
  )
}
```

`ARCHITECTURE.md` §6.4 states the rule; this is its component-level form. A `"use client"` at the route level ships `PageContainer`, `PageHeader`, and every static child to the browser for no benefit.

---

# 9. Accessibility Obligations

Every component carries accessibility obligations at authoring time, not at audit time. `ACCESSIBILITY.md` holds the standard; this table is what a component author must satisfy.

| Component Class | Obligations |
|-----------------|-------------|
| Interactive | Keyboard operable, visible focus, accessible name, correct role |
| Icon-only | `aria-label`, `aria-hidden` on the glyph, tooltip |
| Status indicator | Text label alongside colour |
| Loading | `aria-busy`, `aria-live="polite"` on the region |
| Error | `role="alert"`, focus moved to the message |
| Dialog and drawer | Focus trap, `Escape` closes, focus restored on close |
| Table | Semantic `<table>`, `<th scope>`, caption or accessible name |
| Form field | Label associated, `aria-describedby` for help and error, `aria-invalid` |
| Disabled control | Reason exposed, not just visually dimmed |

## 9.1 Disabled Controls Must Explain Themselves

```tsx
// ❌ a dead button
<Button disabled>Start scan</Button>

// ✅ a button that explains itself
<Tooltip content="Verify this website before scanning">
  <Button disabled aria-describedby="scan-disabled-reason">Start scan</Button>
</Tooltip>
<span id="scan-disabled-reason" className="sr-only">
  This website must be verified before it can be scanned.
</span>
```

`AUTH_FLOW.md` §10.3 gates several controls on verification, plan, and quota. A dimmed button with no explanation is indistinguishable from a bug, and for a screen reader user it is simply absent.

## 9.2 Semantic Elements Before ARIA

```tsx
// ❌
<div role="button" tabIndex={0} onClick={handleClick} onKeyDown={handleKeyDown}>

// ✅
<button type="button" onClick={handleClick}>
```

A native `<button>` provides role, focusability, keyboard activation, and form semantics for free. Reconstructing them with ARIA is how keyboard support ends up subtly broken. The first rule of ARIA is not to use it when HTML already does the job.

---

# 10. Performance Obligations

## 10.1 Memoize on Evidence, Not on Instinct

```tsx
// ❌ premature — the component is cheap, the wrapper costs more than it saves
export const SeverityBadge = memo(function SeverityBadge({ severity }) { /* ... */ })

// ✅ justified — renders in fifty rows, re-renders on unrelated parent state
export const FindingRow = memo(function FindingRow({ finding, isSelected, onSelect }) {
  // ...
}, (prev, next) =>
  prev.finding.finding_id === next.finding.finding_id &&
  prev.finding.status === next.finding.status &&
  prev.isSelected === next.isSelected,
)
```

`memo` adds a comparison on every render. For a component that renders a span from a string, the comparison costs more than the render. For a table row that re-renders whenever a sibling row's selection changes, it is a real saving.

The custom comparator on `FindingRow` compares only the fields the row displays. A default shallow comparison would fail on every render, because the parent recreates the finding object reference when the query refetches.

## 10.2 Stable Handler Identity in Lists

```tsx
const handleSelect = useCallback((findingId: string) => {
  setSelectedIds((prev) => {
    const next = new Set(prev)
    next.has(findingId) ? next.delete(findingId) : next.add(findingId)
    return next
  })
}, [])
```

An inline arrow function creates a new reference on every parent render, defeating `memo` on every row. The functional `setState` form avoids depending on `selectedIds`, keeping the callback stable for the component's lifetime.

## 10.3 Component Budgets

| Class | Budget |
|-------|--------|
| Tier 1 primitive | Under 2 KB gzipped |
| Tier 2 shared | Under 5 KB gzipped |
| Tier 3 feature | Under 15 KB gzipped |
| Chart component | Lazily loaded, excluded from initial bundle |

`PERFORMANCE.md` §10 specifies enforcement.

## 10.4 No Layout Thrash in Render

Reading `getBoundingClientRect`, `offsetWidth`, or `scrollHeight` during render forces synchronous layout. Measurement belongs in `useEffect` or in a `ResizeObserver`.

Where a component must know a viewport size, `useMediaQuery` provides it from a `matchMedia` subscription rather than from measurement. `RESPONSIVE_DESIGN.md` §9 covers the hook.

---

# 11. Documentation

## 11.1 What Requires a Comment

Most components need none — a clear name and typed props are the documentation. Comments are required where behaviour is non-obvious or where a constraint would otherwise be silently removed.

```tsx
/**
 * Renders a security score, or "Not yet scanned" when the score is null.
 *
 * `null` and `0` are distinct: `null` means the resource has never been
 * scanned, while `0` would be a real score. Rendering `null` as `0` shows a
 * newly onboarded website as catastrophically insecure.
 *
 * See ../04_API/API_GUIDELINES.md §8.2 and DESIGN_SYSTEM.md §10.2.
 */
export function SecurityScore({ score, grade, size }: SecurityScoreProps) {
```

The comment exists because the `null` branch looks like a defensive check that a well-meaning refactor might simplify away. Recording why it is load-bearing is what prevents that.

## 11.2 Constraints Cite Their Source

A component that enforces a contract rule links to the document that requires it:

```tsx
// No "Mark as resolved" action. Resolution is reachable only through a
// Verification Scan — see ../04_API/findings.md §8.5.
```

Without the citation, a future contributor sees a missing feature rather than a deliberate omission and adds a control that always returns `409`.

---

# 12. Component Review Checklist

```
Placement
  ☐ Correct tier for what it knows and does
  ☐ No upward dependency
  ☐ Tier 2 takes primitives or shared types, not resources
  ☐ Exported from the appropriate barrel file

Naming
  ☐ PascalCase file matching the component name
  ☐ Domain vocabulary, not shape vocabulary
  ☐ Terminology matches the API and entity documents

Props
  ☐ Exported interface, no `any`
  ☐ Optional props have defaults
  ☐ `className` accepted where visual; `style` not accepted
  ☐ Handlers named `on{Event}`
  ☐ Fewer than eight props, or composition is missing

Rendering
  ☐ Server Component unless it needs the client
  ☐ `"use client"` as deep as possible
  ☐ Charts lazily loaded
  ☐ Unknown enum values fall back rather than throwing
  ☐ `null` never rendered as `0`

Accessibility
  ☐ Semantic elements before ARIA
  ☐ Keyboard operable with visible focus
  ☐ Icon-only controls have accessible names
  ☐ Status conveyed by text as well as colour
  ☐ Disabled controls explain why
  ☐ Loading and error regions announced

Performance
  ☐ Memoization justified by list size or render cost
  ☐ Handlers stable where passed into memoized children
  ☐ No layout reads during render
  ☐ Within its tier budget

Correctness
  ☐ No control offered for an action the contract forbids
  ☐ Constraints cite their source document
  ☐ Presentation separable from fetching
```

---

# 13. Anti-Patterns

| Anti-Pattern | Consequence |
|--------------|-------------|
| Tier 2 component taking a resource object | Reusable in one place only |
| Tier 2 component fetching data | Bypasses cache; unusable in a cell |
| `type` discriminator with five branches | Nobody can safely change any branch |
| Configuration props instead of slots | Signature grows without bound |
| `style` prop | Escapes the token system, breaks theming |
| `default` exports outside `app/` | Import names drift |
| Barrel file in every folder | Circular imports, broken tree-shaking |
| `"use client"` at the route level | Ships the whole subtree |
| Static import of a chart library | Pulls Recharts into unrelated pages |
| `memo` on trivial components | Comparison costs more than the render |
| Inline handlers into memoized lists | Defeats the memo entirely |
| `div role="button"` | Keyboard support subtly wrong |
| Disabled control with no explanation | Indistinguishable from a bug |
| Colour without a text label | Fails WCAG 1.4.1 |
| Rendering `null` as `0` | False security alarm |
| Throwing on unknown enum values | Breaks on permitted API additions |
| A control for a forbidden action | Teaches users the product is broken |

---

# 14. Summary

InspectWP components sit in four tiers, and the tier decides what a component may know and do. Primitives know nothing about the product; shared components know shared enum types; feature components know one domain resource and may fetch through their feature's hooks; route compositions arrange feature components and own no logic.

The boundary that matters most is Tier 2. `SeverityBadge` takes `severity: string` rather than `finding: Finding`, and that single choice is what lets it serve findings, scans, websites, projects, reports, the dashboard, and the Knowledge Base. A component bound to one resource will be copied for the second, and the copy will eventually disagree — which is how a codebase ends up with two severity badges that render different labels for the same value.

Composition is preferred over configuration throughout, because a configured component grows a prop per variation until its flags interact in ways nobody can reason about, while a composed one absorbs new requirements without a signature change. Containers are separated from presentation so that visual components can be rendered in a test with plain arrays rather than a mocked query client.

Accessibility and performance are authoring obligations rather than later audits. Semantic HTML comes before ARIA because reconstructing button behaviour is how keyboard support breaks quietly. Memoization requires evidence, since a comparison on a component that renders a span costs more than the render it avoids. And the checklist's last section is the one worth internalizing: a control must never be offered for an action the API contract forbids, and a constraint that looks like a defensive check should cite the document that makes it load-bearing.

---

# 15. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `DESIGN_SYSTEM.md`
- `STATE_MANAGEMENT.md`
- `ACCESSIBILITY.md`
- `PERFORMANCE.md`
- `FORMS.md`
- `TABLES.md`
- `RESPONSIVE_DESIGN.md`
- `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md`
- `../04_API/README.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/findings.md`
- `../04_API/VERSIONING.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Component Guidelines |
