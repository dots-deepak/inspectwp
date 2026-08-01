# InspectWP - Responsive Design

**Project:** InspectWP  
**Document:** Responsive Design  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how the InspectWP interface adapts across viewport sizes.

`../00_OVERVIEW/01_PRD.md` §12 lists mobile responsiveness as a non-functional requirement, and §15 makes a responsive dashboard an acceptance criterion. `ACCESSIBILITY.md` §9.4 makes reflow at 320px a WCAG 1.4.10 obligation rather than a preference.

The difficulty is specific to this product. InspectWP is a data-dense application whose central screen is a table with six columns, and tables are the interface element that survives narrow viewports least well. A findings table scrolled sideways on a phone hides the severity column — the one piece of information that makes every other column meaningful. So the answer is not to compress the table; it is to stop rendering a table.

---

# 2. Scope

## In Scope

- Breakpoints and the mobile-first method
- Layout behaviour per viewport class
- Navigation adaptation
- Table to card transformation
- Dashboard reflow
- Detail panels and drawers
- Forms
- Touch targets and interaction
- Testing

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Spacing scale and density | `DESIGN_SYSTEM.md` §6 |
| Reflow as a WCAG criterion | `ACCESSIBILITY.md` §9 |
| Table behaviour and column priority | `TABLES.md` §13 |
| Route structure | `ROUTING.md` |
| Screen content | The screen documents |

---

# 3. Breakpoints

## 3.1 Scale

| Token | Min width | Class | Primary device |
|-------|----------:|-------|----------------|
| — | 320px | Small phone | Baseline |
| `sm` | 640px | Large phone, landscape | — |
| `md` | 768px | Tablet portrait | Tablet |
| `lg` | 1024px | Tablet landscape, small laptop | Desktop entry |
| `xl` | 1280px | Laptop, desktop | Primary target |
| `2xl` | 1536px | Large desktop | Wide |

Tailwind defaults, unmodified. Custom breakpoints are a recurring source of confusion between design and implementation, and the defaults align with real device classes closely enough.

## 3.2 The Two Boundaries That Matter

Most components change at one of two points.

**`md` (768px)** is where tables become cards and the sidebar becomes a drawer. Below it, a table cannot show enough columns to be useful.

**`lg` (1024px)** is where the persistent sidebar appears and multi-column layouts open up. Below it, horizontal space is better spent on content than on navigation.

Other breakpoints adjust spacing and column counts. These two change structure.

## 3.3 Design Target Is 1440px, Baseline Is 320px

Layouts are designed at 1440px, because that is where the primary audience works — `../00_OVERVIEW/01_PRD.md` §5 names WordPress developers, freelancers, and digital agencies, all of whom work on laptops.

They are *authored* mobile-first from 320px, which is a different thing. §4 explains why.

---

# 4. Mobile First as a Method

## 4.1 Default Styles Are the Narrowest Case

```tsx
// ✅ mobile-first
<div className="flex flex-col gap-4 lg:flex-row lg:gap-6">

// ❌ desktop-first
<div className="flex flex-row gap-6 max-lg:flex-col max-lg:gap-4">
```

Unprefixed classes describe the smallest viewport. Prefixed classes add capability as space allows.

## 4.2 Why the Direction Matters

Both forms produce the same rendering. They do not produce the same outcome over time.

Authoring desktop-first means every component starts with an assumption of abundant width, and narrow-viewport behaviour is an override applied afterwards. Overrides get forgotten. A component added in month six with only desktop styles looks correct in review — on the reviewer's laptop — and is broken on a phone.

Mobile-first inverts the failure. A component with no responsive prefixes at all renders as a single stacked column, which is unpolished but functional. The failure mode of forgetting is degraded rather than broken.

## 4.3 Content Order Is the Mobile Order

At narrow widths, the DOM order becomes the visual order. That order must be the priority order.

```
Website page, mobile
  1. Website name and verification status
  2. Security score
  3. Open finding counts
  4. Primary action
  5. Recent scans
  6. Findings
```

Reordering visually with `order-*` utilities at wider breakpoints is acceptable; reordering *content* is not. Screen readers and keyboard navigation follow DOM order, so a visual reorder that diverges from it creates a mismatch between what is seen and what is traversed. `ACCESSIBILITY.md` §4.3 requires tab order to match visual order.

---

# 5. Layout by Viewport Class

## 5.1 Mobile — Under 768px

```
┌─────────────────────────┐
│ ☰   InspectWP      ⚙ 👤 │  header, sticky
├─────────────────────────┤
│                         │
│  Dashboard              │
│                         │
│  ┌───────────────────┐  │
│  │ Security score    │  │  full-width cards
│  │        78         │  │  stacked
│  │        C          │  │
│  └───────────────────┘  │
│                         │
│  ┌───────────────────┐  │
│  │ Open findings     │  │
│  │ ⬢ 1  ⚠ 5  ⓘ 12   │  │
│  └───────────────────┘  │
│                         │
│  Recent scans           │
│  ┌───────────────────┐  │
│  │ example.com       │  │  cards, not rows
│  │ 82 · B · 2h ago   │  │
│  └───────────────────┘  │
│                         │
└─────────────────────────┘
```

| Property | Value |
|----------|-------|
| Navigation | Hamburger opening a full-height drawer |
| Columns | One |
| Cards | Full width, 16px gutter |
| Tables | Card lists |
| Detail views | Full-screen routes, not panels |
| Filters | Bottom sheet |
| Density | Forced to `comfortable` for touch |

## 5.2 Tablet — 768px to 1023px

```
┌───────────────────────────────────────────┐
│ ☰   InspectWP                      ⚙ 👤   │
├───────────────────────────────────────────┤
│  Dashboard                                │
│  ┌─────────────────┐ ┌─────────────────┐  │
│  │ Security score  │ │ Open findings   │  │  two columns
│  └─────────────────┘ └─────────────────┘  │
│                                           │
│  Recent scans                             │
│  ┌───────────────────────────────────────┐│
│  │ Website    │ Score │ Findings │ When  ││  table returns,
│  └───────────────────────────────────────┘│  reduced columns
└───────────────────────────────────────────┘
```

| Property | Value |
|----------|-------|
| Navigation | Drawer; icon rail on landscape |
| Columns | Two |
| Tables | Table with priority 1–3 columns |
| Detail views | Full-screen routes |
| Filters | Popover |

## 5.3 Desktop — 1024px and Above

```
┌──────────┬────────────────────────────────────────────────────┐
│          │  Findings                                          │
│ ⬜ Dash   │  ┌──────────────────────────────────────────────┐  │
│ 📁 Proj   │  │ 🔍  Severity ▾  Status ▾  Category ▾         │  │
│ 🌐 Sites  │  └──────────────────────────────────────────────┘  │
│ 🔎 Scans  │                                                    │
│ 🛡 Find   │  ┌─────────┬─────────────────┬────────┬─────────┐  │
│ 📄 Rep    │  │Severity │ Finding         │ Status │Detected │  │
│ 📖 KB     │  ├─────────┼─────────────────┼────────┼─────────┤  │
│          │  │⬢ Crit   │ .env exposed    │Detected│ 2m ago  │  │
│ ⚙ Set     │  │⚠ High   │ Missing CSP     │Ack'd   │ 2m ago  │  │
│          │  └─────────┴─────────────────┴────────┴─────────┘  │
└──────────┴────────────────────────────────────────────────────┘
```

| Property | Value |
|----------|-------|
| Navigation | Persistent sidebar, collapsible to a rail |
| Columns | Up to three |
| Tables | Full columns |
| Detail views | Side panel beside the table |
| Filters | Inline bar |
| Content max width | 1440px |
| Density | User preference honoured |

---

# 6. Tables Become Cards

## 6.1 The Transformation

Below `md`, every table renders as a card list.

```
Desktop
┌─────────┬────────────────────────┬─────────┬──────────┬──────────┐
│⬢ Crit   │ Environment File Expo… │FIL-006  │ Detected │ 2m ago   │
└─────────┴────────────────────────┴─────────┴──────────┴──────────┘

Mobile
┌────────────────────────────────────┐
│ ⬢ Critical                    ⋯    │
│ Environment File Exposure          │
│ FIL-006 · Detected · 2 minutes ago │
└────────────────────────────────────┘
```

## 6.2 Why Not Horizontal Scrolling

A findings table has six columns. At 375px, roughly two fit.

Scrolled sideways, the user loses the severity column — and severity is what makes the rest of the row meaningful. A status of "Detected" and a timestamp of "2 minutes ago" tell you nothing without knowing whether the finding is critical or informational.

`ACCESSIBILITY.md` §9.4 also makes this a WCAG 1.4.10 failure: a table requiring both vertical and horizontal scrolling is two-dimensional scrolling of content that could reflow.

## 6.3 Card Composition

Each card carries the priority 1–2 columns prominently and the rest as a metadata line:

```tsx
<article className="rounded-lg border p-4">
  <div className="flex items-start justify-between gap-3">
    <SeverityBadge severity={finding.severity} />
    <RowActionsMenu row={finding} />
  </div>

  <h3 className="mt-2 text-sm font-medium">{finding.title}</h3>

  <p className="mt-1 text-xs text-muted-foreground">
    <span className="font-mono">{finding.rule_id}</span>
    {' · '}{statusLabel(finding.status)}
    {' · '}{formatRelative(finding.detected_at)}
  </p>
</article>
```

The card is an `<article>` rather than a `<div>`, so it is a navigable landmark on mobile screen readers where a table's row semantics are gone.

## 6.4 Card Lists per Table

| Table | Card Content |
|-------|--------------|
| Findings | Severity, title, rule, status, detected |
| Scans | Scan number, score, grade, status, when |
| Websites | Domain, verification, score, open findings |
| Projects | Name, website count, average score |
| Reports | Type, format, generated, size |
| Rule catalog | Rule ID, name, severity, category |

## 6.5 Mobile Card Lists Load Automatically

`TABLES.md` §5.2 uses an explicit "Load more" button on desktop, and automatic loading on the mobile card list.

Desktop reasoning does not apply here: there is nothing below the list to make unreachable, and thumb-scrolling is the primary interaction. An intersection observer triggers the next page as the last card approaches the viewport.

The button remains available as a fallback when the observer is unsupported, so the pattern degrades rather than breaking.

---

# 7. Navigation

## 7.1 Three Modes

| Viewport | Mode |
|----------|------|
| Under `lg` | Drawer, opened by a hamburger |
| `lg` and above | Persistent sidebar, 240px |
| `lg` and above, collapsed | Icon rail, 64px |

## 7.2 Mobile Drawer

```
┌─────────────────────────┐
│ InspectWP            ✕  │
├─────────────────────────┤
│ ⬜ Dashboard             │
│ 📁 Projects              │
│ 🌐 Websites              │
│ 🔎 Scans                 │
│ 🛡 Findings              │
│ 📄 Reports               │
│ 📖 Knowledge Base        │
├─────────────────────────┤
│ ⚙ Settings               │
│ 👤 Priya Sharma          │
│    Sign out              │
└─────────────────────────┘
```

| Behaviour | Detail |
|-----------|--------|
| Trigger | Hamburger, top left |
| Opens from | Left, full height, 280px or 85% viewport |
| Overlay | Dimmed backdrop, tap to close |
| Close | `Escape`, backdrop tap, close button |
| Focus | Trapped while open; restored to the trigger |
| Navigation | Closes on route change |
| Scroll | Body scroll locked |

Closing on navigation is not automatic in a client-side router. Without it, tapping a link leaves the drawer covering the page the user just navigated to.

## 7.3 Collapsible Rail

The sidebar collapses to icons at `lg` and above, persisted through `sidebar_collapsed` in `../03_DATABASE/profiles.md` §4.

Icon-only items carry a tooltip and an accessible name, per `ACCESSIBILITY.md` §7.4. A rail of unlabelled glyphs is unusable for a screen reader and ambiguous for anyone who has not memorized them.

## 7.4 Bottom Navigation Is Not Used

A mobile bottom tab bar was considered and rejected.

InspectWP has seven primary destinations. A bottom bar accommodates four or five before it becomes unusable, so it would need a "More" item — which reintroduces a drawer alongside the bar and produces two navigation systems.

A single drawer is simpler and, for an application whose mobile use is occasional review rather than primary work, sufficient.

## 7.5 Breadcrumbs Truncate

```
Desktop   Dashboard / Client A / example.com / Findings
Tablet    … / Client A / example.com / Findings
Mobile    ← example.com
```

On mobile the breadcrumb collapses to a single back affordance labelled with the parent. A four-level breadcrumb consumes a full line at 375px and communicates less than one clear back link.

---

# 8. Dashboard Reflow

## 8.1 Grid Behaviour

```tsx
<div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 lg:gap-6">
  <SecurityScoreCard />
  <RiskBreakdownCard />
  <QuotaCard />
</div>
```

| Viewport | Columns |
|----------|--------:|
| Under `sm` | 1 |
| `sm` to `lg` | 2 |
| `lg` and above | 3 |

## 8.2 Charts Adapt Rather Than Shrink

| Chart | Desktop | Mobile |
|-------|---------|--------|
| Severity donut | Donut with legend beside | Donut above, legend below |
| Score trend | Line, 12 points | Line, 6 points, fewer axis labels |
| Category breakdown | Horizontal bars | Ranked list with inline bars |

A twelve-point trend line at 375px produces unreadable axis labels and overlapping points. Reducing to six points shows less data legibly, which is better than showing more illegibly.

The category breakdown abandons the chart entirely below `md` and becomes a ranked list. `ACCESSIBILITY.md` §11.2 already requires every chart to be paired with the same data in text — on mobile, the text version simply becomes the primary presentation.

## 8.3 Score Display Scales

| Viewport | Size |
|----------|-----:|
| Mobile | `text-3xl` |
| Tablet | `text-4xl` |
| Desktop | `text-5xl` |

The hero score is the largest element on the dashboard, and at 48px it consumes a significant portion of a 375px viewport where other information is competing for the same space.

`DESIGN_SYSTEM.md` §10.2's rule holds at every size: a `null` score renders as "Not yet scanned" rather than as a number.

---

# 9. Detail Panels

## 9.1 Three Presentations

| Viewport | Presentation |
|----------|--------------|
| Under `md` | Full-screen route |
| `md` to `lg` | Bottom sheet, 85% height |
| `lg` and above | Side panel, 420px, beside the list |

## 9.2 Findings Detail

```
Desktop — side panel
┌──────────────────────────────┬─────────────────────┐
│ Findings list                │ ⬢ Critical          │
│ ⬢ .env exposed      selected │ Environment File    │
│ ⚠ Missing CSP                │ Exposure            │
│ ⓘ Cookie SameSite            │                     │
│                              │ Evidence            │
│                              │ Guidance            │
└──────────────────────────────┴─────────────────────┘

Mobile — full route
┌─────────────────────────┐
│ ←  Finding              │
├─────────────────────────┤
│ ⬢ Critical              │
│ Environment File        │
│ Exposure                │
│                         │
│ Evidence            ▾   │
│ Guidance            ▾   │
│ Actions             ▾   │
└─────────────────────────┘
```

## 9.3 Mobile Detail Is a Route, Not an Overlay

On mobile, opening a finding navigates to `/findings/[findingId]` rather than opening a panel over the list.

Three reasons. The back button works as the user expects. The URL is shareable, so a developer can send a colleague a link to the specific finding. And a full-screen overlay on mobile is indistinguishable from a route while behaving differently under the back button — which is the single most common source of mobile navigation frustration.

`ROUTING.md` §3 makes `/findings/[findingId]` a real route precisely so this works.

## 9.4 The Guidance Drawer

`FINDINGS_PAGE.md` §8 specifies the Knowledge Base guidance drawer.

| Viewport | Presentation |
|----------|--------------|
| Under `md` | Accordion sections within the finding route |
| `md` to `lg` | Bottom sheet |
| `lg` and above | Right-side drawer, 480px, over the panel |

Guidance is long-form content — technical explanation, business impact, remediation steps, hosting-specific configuration, references. `DESIGN_SYSTEM.md` §5.3 sets prose to 16px, and at 375px that yields roughly 45 characters per line, which is acceptable for reading.

Accordion sections on mobile let a user reach the remediation steps without scrolling past the technical explanation, which is what they usually want.

---

# 10. Forms

## 10.1 Layout

| Viewport | Behaviour |
|----------|-----------|
| Under `md` | Single column, full-width inputs, stacked labels |
| `md` and above | Single column, max 640px |
| `md` and above, paired fields | Two columns where fields are related |

Forms stay single-column at every width. `DESIGN_SYSTEM.md` §6.3 caps them at 640px because long inputs are harder to scan, and multi-column forms produce ambiguous tab order.

## 10.2 Mobile Input Behaviour

```tsx
<Input
  type="url"
  inputMode="url"
  autoComplete="url"
  autoCapitalize="none"
  autoCorrect="off"
  spellCheck={false}
/>
```

| Field | `inputMode` | Notes |
|-------|-------------|-------|
| Email | `email` | `autoCapitalize="none"` |
| URL | `url` | Autocorrect and spellcheck off |
| Numeric | `numeric` | — |
| Search | `search` | Returns a search key |
| Password | — | `autoComplete` per context |

Autocorrect on a URL field is actively harmful. A mobile keyboard will capitalize and "correct" a domain name into something that fails validation, and the user cannot see why. `FORMS.md` §6.3 records the requirement.

## 10.3 Actions Are Sticky on Mobile

```tsx
<div className="sticky bottom-0 -mx-4 border-t bg-background px-4 py-3 md:static md:mx-0 md:border-0 md:px-0">
  <FormActions />
</div>
```

A long form on mobile pushes its submit button below the fold. Sticking the action bar to the bottom keeps it reachable without scrolling to the end, which matters most on the settings forms with many fields.

---

# 11. Touch

## 11.1 Target Sizes

| Context | Minimum |
|---------|--------:|
| Touch viewport | 44×44px |
| Pointer viewport, dense table controls | 32×32px |

WCAG 2.5.8 requires 24px; 44px is the AAA-level enhancement in 2.5.5 and is adopted per `ACCESSIBILITY.md` §3.2.

## 11.2 Density Is Forced on Mobile

```tsx
const { tableDensity } = usePreferences()
const isTouch = useMediaQuery('(pointer: coarse)')
const effectiveDensity = isTouch ? 'comfortable' : tableDensity
```

`compact` density produces 36px rows, which is below the touch minimum. On a touch viewport the preference is overridden to `comfortable`.

This is one of the few places a stored preference is not honoured directly, and the reason is that `compact` on touch produces targets a user cannot reliably hit. `../04_API/profile.md` §9's rule that preferences affect presentation only still holds — nothing about the data changes.

## 11.3 Hover Has No Semantic Role

| Desktop | Touch |
|---------|-------|
| Row hover highlight | Omitted |
| Hover-revealed row actions | Always visible |
| Tooltips on hover | Tooltip on tap, or omitted where the label suffices |
| Hover prefetch | Not applicable |

Row actions revealed on hover are unreachable on touch. On touch viewports they are always visible, which costs a little density and gains the ability to use them at all.

Tooltips that duplicate an adjacent visible label are omitted on touch rather than being made tappable, since a tap that only shows a tooltip is a wasted interaction.

## 11.4 No Drag or Swipe Gestures

`ACCESSIBILITY.md` §4.9 records that InspectWP has no drag interaction, satisfying WCAG 2.5.7 by removing the requirement rather than working around it.

Swipe gestures are likewise not used for actions. Swipe-to-delete on a findings card would be undiscoverable, unavailable to keyboard users, and dangerous on a list where a mis-swipe could mark a finding as a false positive.

---

# 12. Media Query Hook

```tsx
// hooks/useMediaQuery.ts
"use client"
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(false)

  useEffect(() => {
    const list = window.matchMedia(query)
    setMatches(list.matches)
    const onChange = (e: MediaQueryListEvent) => setMatches(e.matches)
    list.addEventListener('change', onChange)
    return () => list.removeEventListener('change', onChange)
  }, [query])

  return matches
}

export const useIsMobile = () => useMediaQuery('(max-width: 767px)')
export const useIsTouch  = () => useMediaQuery('(pointer: coarse)')
```

## 12.1 CSS First, the Hook Second

Layout adaptation uses Tailwind's responsive classes. The hook is used only where the *structure* differs rather than the styling:

| Use the hook | Use CSS |
|--------------|---------|
| Table versus card list | Column counts |
| Side panel versus route navigation | Spacing |
| Drawer versus sidebar | Font sizes |
| Chart point count | Visibility |
| Density override on touch | Flex direction |

CSS adaptation works before hydration and costs nothing. The hook returns `false` on first render and corrects after mount, which means a component that chooses between two structures based on it will briefly render the wrong one.

## 12.2 Avoiding the Hydration Flash

```tsx
export function FindingsList({ findings }: { findings: Finding[] }) {
  return (
    <>
      <div className="md:hidden">
        <FindingsCardList findings={findings} />
      </div>
      <div className="hidden md:block">
        <FindingsTable findings={findings} />
      </div>
    </>
  )
}
```

Both structures are rendered and CSS chooses. This costs a small amount of duplicated markup and eliminates the flash entirely, which is the right trade for the most-used screen in the application.

Where duplication is genuinely too expensive — the chart point count, for instance — the hook is used with a fallback that matches the mobile case, so the first render is the more conservative one.

---

# 13. Testing

## 13.1 Required Viewports

| Width | Device Class |
|------:|--------------|
| 320px | Smallest supported |
| 375px | Common phone |
| 390px | Current iPhone |
| 768px | Tablet portrait |
| 1024px | Tablet landscape |
| 1280px | Laptop |
| 1440px | Design target |
| 1920px | Large desktop |

## 13.2 Checklist

```
Layout
  ☐ No horizontal page scroll at 320px
  ☐ No content clipped at any width
  ☐ Tables become cards below md
  ☐ Dashboard reflows to one column below sm
  ☐ Content order matches priority order

Navigation
  ☐ Drawer opens, traps focus, closes on Escape and navigation
  ☐ Sidebar collapses and persists the preference
  ☐ Icon rail items are labelled
  ☐ Breadcrumbs truncate on mobile

Interaction
  ☐ Every target at least 44px on touch
  ☐ Row actions visible without hover on touch
  ☐ Compact density overridden on touch
  ☐ Sticky form actions reachable
  ☐ Correct keyboard type per input

Content
  ☐ Long domain names wrap or truncate with a title
  ☐ Long finding titles truncate to two lines
  ☐ Evidence blocks scroll within their container
  ☐ Charts legible or replaced by a list

Cross-cutting
  ☐ Functional at 200% zoom
  ☐ Functional at font scale 1.5
  ☐ No hydration flash on table or panel structure
  ☐ Landscape phone usable
```

## 13.3 Long Content Is the Common Failure

Two values break narrow layouts more often than anything else.

**Domain names.** `blog.staging.client-project.example.co.uk` does not fit at 375px. Domains are rendered with `break-all` in cards and truncated with a `title` attribute in tables.

**Finding titles.** Knowledge Base titles such as "Insecure Cross-Origin Resource Sharing Configuration" are long by nature. Titles clamp to two lines with the full text available on the detail view.

Both are tested with deliberately long fixtures rather than with the short examples that appear in documentation, because the short examples always fit.

---

# 14. Responsive Rules

| Rule | Rationale |
|------|-----------|
| Mobile-first authoring | Forgetting degrades rather than breaks |
| 320px is the baseline | WCAG 1.4.10 reflow |
| Structure changes at `md` and `lg` only | Two decision points instead of six |
| Tables become cards below `md` | Sideways scrolling hides the identifying column |
| Mobile card lists load automatically | Nothing below to make unreachable |
| Detail views are routes on mobile | Back button, shareable URL, predictable |
| Drawer closes on navigation | Otherwise it covers the destination |
| No bottom tab bar | Seven destinations exceed its capacity |
| Breadcrumbs collapse to one back link | Four levels consume a line and say less |
| Charts adapt or become lists | Less data legibly beats more illegibly |
| Forms stay single column | Multi-column tab order is ambiguous |
| Form actions sticky on mobile | Long forms push the submit below the fold |
| Autocorrect off on URL fields | Mobile keyboards corrupt domain names |
| 44px touch targets | WCAG 2.5.5 enhanced |
| Compact density overridden on touch | 36px rows are below the touch minimum |
| Row actions always visible on touch | Hover-revealed actions are unreachable |
| No drag or swipe actions | Undiscoverable and dangerous on a findings list |
| CSS for layout, hook for structure | The hook flashes on first render |
| Both structures rendered where duplication is cheap | Eliminates the flash on the most-used screen |
| Long domains and titles tested with real fixtures | Documentation examples always fit |

---

# 15. Summary

InspectWP is authored mobile-first from a 320px baseline and designed at 1440px, where its primary audience of developers and agencies actually works. Authoring direction matters more than it appears: mobile-first means a component that forgets its responsive classes renders as a functional stacked column, while desktop-first means it renders broken on a phone and correct on the reviewer's laptop.

Structure changes at two breakpoints only. At `md`, tables become card lists and the sidebar becomes a drawer. At `lg`, the persistent sidebar and multi-column layouts appear. Everything else adjusts spacing and column counts.

The table transformation is the document's central decision. A findings table has six columns and roughly two fit at 375px — scrolled sideways, the user loses the severity column, which is what makes every other column meaningful. It is also a WCAG 1.4.10 reflow failure. So the table is replaced rather than compressed, and each card carries severity and title prominently with the remainder as a metadata line.

Detail views are real routes on mobile rather than overlays, so the back button behaves as expected and a developer can send a colleague a link to a specific finding. And `compact` density is overridden on touch viewports — one of the few places a stored preference is not honoured directly — because 36px rows produce targets a user cannot reliably hit, and an unusable table honours no preference at all.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `DESIGN_SYSTEM.md`
- `COMPONENT_GUIDELINES.md`
- `TABLES.md`
- `FORMS.md`
- `ACCESSIBILITY.md`
- `PERFORMANCE.md`
- `DASHBOARD.md`
- `FINDINGS_PAGE.md`
- `WEBSITE_PAGE.md`
- `../00_OVERVIEW/01_PRD.md`
- `../04_API/profile.md`
- `../03_DATABASE/profiles.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Responsive Design specification |
