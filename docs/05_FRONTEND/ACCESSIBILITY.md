# InspectWP - Accessibility

**Project:** InspectWP  
**Document:** Accessibility  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the accessibility standard for the InspectWP web application and the concrete obligations that meet it.

`../00_OVERVIEW/01_PRD.md` §12 lists accessibility as a non-functional requirement, and `../03_DATABASE/profiles.md` §4 gives every user high-contrast, reduced-motion, and font-scaling preferences that the interface must honour. Those are the starting points, not the whole obligation.

There is a particular reason accessibility matters in this product. InspectWP's output is often not consumed by the person who ran the scan. An agency runs an audit and sends findings to a client's developer; a security consultant produces a report for a compliance officer. The audience is wide and not self-selected, which means the interface cannot assume its users share one set of abilities. And the product's core value — understanding a security problem well enough to fix it — is entirely lost if the severity of a finding is conveyed only by a colour a user cannot distinguish.

---

# 2. Scope

## In Scope

- The conformance target
- Keyboard navigation and focus management
- Screen reader support
- Semantic markup and ARIA
- Colour and contrast
- Text sizing and reflow
- Motion
- Forms, tables, charts, and dialogs
- Testing and review

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Colour token values | `DESIGN_SYSTEM.md` §4 |
| Theme and high-contrast mechanics | `THEMING.md` §8 |
| Component-level obligations per tier | `COMPONENT_GUIDELINES.md` §9 |
| Form field wiring | `FORMS.md` §6.3 |
| Table semantics | `TABLES.md` §14 |
| Report document accessibility | `../07_REPORTS/` |

---

# 3. Conformance Target

**WCAG 2.2 Level AA.**

| Level | Position |
|-------|----------|
| A | Baseline; every criterion met |
| AA | The target; every criterion met |
| AAA | Selectively adopted where cheap — see §3.2 |

WCAG 2.2 rather than 2.1, because its additions are directly relevant: focus appearance (2.4.11), dragging alternatives (2.5.7), and target size (2.5.8) all apply to a dense dashboard with drag-free requirements and small table controls.

## 3.1 Why AA and Not AAA

AAA requires a 7:1 contrast ratio for body text. Meeting it universally would force near-black text on pure white, which causes halation and is uncomfortable for extended reading — the opposite of the outcome intended. It would also make the muted-text tier impossible, and with it the visual hierarchy that `../00_OVERVIEW/00_PROJECT_VISION.md` §9 calls for.

AA is met unconditionally. AAA is available to users who need it through the `high_contrast` preference, which raises contrast beyond AA where achievable (`THEMING.md` §8.2). That is a better answer than forcing one ratio on everyone.

## 3.2 Selectively Adopted AAA Criteria

| Criterion | Reason |
|-----------|--------|
| 2.4.9 Link Purpose (Link Only) | Link text is self-describing throughout; "click here" is never used |
| 2.5.5 Target Size (Enhanced) | 44px targets on touch viewports |
| 3.3.9 Accessible Authentication (Enhanced) | No cognitive test in authentication; password managers fully supported |

---

# 4. Keyboard Navigation

## 4.1 The Standard

Every function is operable from a keyboard alone. No feature requires a pointer.

## 4.2 Global Keys

| Key | Action |
|-----|--------|
| `Tab` / `Shift+Tab` | Move forward and backward |
| `Enter` | Activate buttons and links |
| `Space` | Activate buttons, toggle checkboxes |
| `Escape` | Close dialog, drawer, menu, or popover |
| `Arrow` keys | Move within menus, tabs, radio groups, selects |
| `Home` / `End` | First and last item in a list or menu |
| `Cmd/Ctrl+K` | Command palette |
| `/` | Focus the search field on a list page |

Single-character shortcuts are limited to `/` and are disabled while any text input has focus, per WCAG 2.1.4. A user typing a domain into a search box must not have their keystrokes intercepted.

## 4.3 Tab Order Follows the Document

Tab order is document order. `tabindex` values above zero are never used, because they create an order that diverges from the visual layout and cannot be reasoned about locally.

`tabindex="-1"` is used only for programmatic focus targets: error summaries, dialog containers, and skip-link destinations.

## 4.4 Skip Links

```tsx
<a href="#main-content" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-md focus:bg-background focus:px-4 focus:py-2 focus:ring-2">
  Skip to main content
</a>
```

The application shell has a sidebar with roughly a dozen links plus a header. Without a skip link, a keyboard user traverses all of them on every page. Two skip targets are provided: main content, and the primary data table on list pages.

## 4.5 Focus Appearance

```css
:focus-visible {
  outline: 2px solid hsl(var(--ring));
  outline-offset: 2px;
}
```

| Requirement | Value |
|-------------|-------|
| Thickness | 2px minimum |
| Offset | 2px, so the ring is not confused with a border |
| Contrast | 3:1 against adjacent colours |
| Visibility | Never removed; `outline: none` without a replacement is forbidden |

`:focus-visible` rather than `:focus`, so a pointer click on a button does not leave a ring behind while keyboard focus still shows one.

The ring uses `--ring`, which is neutral. `DESIGN_SYSTEM.md` §4.2 restricts colour to severity, and a coloured focus ring would be a persistent non-severity colour on screen.

## 4.6 Focus Management

| Event | Focus Moves To |
|-------|----------------|
| Dialog opens | The dialog container, or its first field |
| Dialog closes | The element that opened it |
| Drawer opens | The drawer heading |
| Drawer closes | The trigger |
| Route change | The main content heading |
| Form submission fails | The first field with an error |
| Row expands | The expanded region |
| "Load more" completes | Back to the "Load more" button |
| Toast with an action appears | Nothing; focus is not stolen |

## 4.7 Two Cases That Are Easy to Get Wrong

**Focus after "Load more."** `TABLES.md` §14.1 restores focus to the button. Without this, focus falls to the document start and a keyboard user must re-traverse the entire table to continue.

**Focus on route change.** A client-side navigation does not reset focus the way a document load does. Focus is moved to the main heading and the new page title is announced, otherwise a screen reader user hears nothing and their focus remains on a link that no longer exists.

```tsx
"use client"
export function RouteAnnouncer() {
  const pathname = usePathname()
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    document.querySelector<HTMLElement>('#main-content h1')?.focus()
    if (ref.current) ref.current.textContent = document.title
  }, [pathname])

  return <div ref={ref} aria-live="polite" aria-atomic="true" className="sr-only" />
}
```

## 4.8 Focus Traps

Dialogs and drawers trap focus while open: `Tab` cycles within, `Escape` closes, and focus returns to the trigger. Nothing else traps focus — a trap outside a modal context is a keyboard user unable to leave.

## 4.9 No Drag-Only Interaction

WCAG 2.5.7 requires a non-dragging alternative for any drag operation. InspectWP has no drag interaction at all: no reordering by drag, no drag-to-select, no drag-resize.

This is a deliberate design constraint rather than an accident. Where reordering might be wanted, the interface uses sort controls; where resizing might be wanted, it uses density preferences.

---

# 5. Screen Reader Support

## 5.1 Targets

| Combination | Priority |
|-------------|----------|
| NVDA + Firefox (Windows) | Primary |
| JAWS + Chrome (Windows) | Primary |
| VoiceOver + Safari (macOS) | Primary |
| VoiceOver + Safari (iOS) | Secondary |
| TalkBack + Chrome (Android) | Secondary |

## 5.2 Landmarks

```tsx
<a href="#main-content">Skip to main content</a>
<header>
  <nav aria-label="Primary">…</nav>
</header>
<aside aria-label="Sections">…</aside>
<main id="main-content" tabIndex={-1}>
  <h1>Findings</h1>
  …
</main>
```

One `<main>` per page. Every `<nav>` has a distinguishing label, since a page has both primary and section navigation and "navigation, navigation" is not useful.

## 5.3 Heading Hierarchy

```
h1  Page title                       exactly one
h2  Major section
h3  Subsection or card title
h4  Detail grouping
```

No level is skipped. Screen reader users navigate by heading, and a jump from `h2` to `h4` implies a missing section.

Headings are never chosen for visual size. A visually small heading uses `h3` with a smaller type class rather than being demoted to a `div`.

## 5.4 Live Regions

| Region | Politeness | Content |
|--------|-----------|---------|
| Route announcer | `polite` | New page title |
| Toast container | `polite` | Toast text |
| Form errors | `assertive` | "3 fields need attention" |
| Table row count | `polite` | "50 more findings loaded, 100 shown" |
| Scan progress | `polite`, throttled | "Scan 62 percent complete" |
| Session ended | `assertive` | "Your session ended" |

## 5.5 Scan Progress Is Throttled

Scan status polls every two seconds (`../04_API/scans.md` §6.5). Announcing every update would produce fifteen interruptions during a thirty-second scan, making the page unusable with a screen reader.

Announcements are throttled to meaningful transitions:

```
"Scan started"
"Scan 25 percent complete, checking SSL and TLS"
"Scan 50 percent complete, checking security headers"
"Scan 75 percent complete, checking WordPress security"
"Scan complete. Security score 82, grade B. 14 findings: 1 critical, 3 high, 6 medium, 4 low."
```

Every 25% plus the terminal state. The final announcement carries the full result, since that is what the user was waiting for and hunting for it afterwards is the alternative.

## 5.6 Visually Hidden Text

```tsx
<td>
  <span className="sr-only">Severity: </span>
  <SeverityBadge severity="critical" />
</td>
```

Used to supply context that is visually obvious from position but absent in a linear reading. `sr-only` uses the clipping technique rather than `display: none`, so the content remains in the accessibility tree.

---

# 6. Colour and Contrast

## 6.1 Requirements

| Content | Ratio |
|---------|------:|
| Body text | 4.5:1 |
| Large text (18px+, or 14px bold) | 3:1 |
| Interface component borders | 3:1 |
| Focus indicators | 3:1 |
| Icons conveying meaning | 3:1 |
| Chart data marks | 3:1 against background |
| Disabled controls | Exempt, but kept above 3:1 in practice |

## 6.2 Severity Contrast

Verified in both themes, both as badge foreground on badge background and as accent against the page:

| Severity | Light on tint | Dark on tint | Meets |
|----------|--------------:|-------------:|-------|
| Critical | 6.8:1 | 7.1:1 | AA |
| High | 6.2:1 | 6.9:1 | AA |
| Medium | 5.9:1 | 6.7:1 | AA |
| Low | 6.4:1 | 7.3:1 | AA |
| Info | 7.2:1 | 7.6:1 | AA |

Ratios are asserted in CI, not measured once by hand. A token adjustment that drops a severity below AA fails the build (§12.2), because the severity palette is the one place in this product where a contrast regression has a functional consequence rather than a cosmetic one.

## 6.3 Disabled Controls Stay Legible

A disabled control is exempt from contrast requirements, but InspectWP keeps disabled text above 3:1 anyway.

Disabled controls are common here: `AUTH_FLOW.md` §10.3 gates scan, report, and website controls on verification, plan, and quota. A user needs to read the label of a control they cannot use, in order to understand what they are missing — and a faded label they cannot read makes the accompanying explanation pointless.

---

# 7. Semantic Markup and ARIA

## 7.1 HTML Before ARIA

```tsx
// ❌
<div role="button" tabIndex={0} onClick={handle} onKeyDown={handleKey}>Scan</div>

// ✅
<button type="button" onClick={handle}>Scan</button>
```

The native element provides role, focusability, keyboard activation, disabled semantics, and form participation. Reconstructing them is how keyboard support ends up subtly broken — a handler that responds to `Enter` but not `Space`, or a control that cannot be reached at all.

## 7.2 Element Choices

| Purpose | Element |
|---------|---------|
| Action | `<button type="button">` |
| Navigation | `<a href>` via `next/link` |
| Form submission | `<button type="submit">` |
| Tabular data | `<table>` |
| List | `<ul>`, `<ol>` |
| Grouped form fields | `<fieldset>` with `<legend>` |
| Expandable region | `<details>` or a button with `aria-expanded` |
| Progress | `<progress>` or `role="progressbar"` |
| Emphasis | `<strong>`, `<em>` |
| Verbatim value | `<code>` |

## 7.3 ARIA Used Only Where HTML Falls Short

| Pattern | ARIA |
|---------|------|
| Combobox and searchable select | `role="combobox"`, `aria-expanded`, `aria-activedescendant` |
| Tab navigation | Links with `aria-current="page"` |
| Sort state | `aria-sort` on the sorted header |
| Expanded row | `aria-expanded` on the trigger |
| Loading region | `aria-busy` |
| Modal | `role="dialog"`, `aria-modal`, `aria-labelledby` |
| Live announcements | `aria-live` |
| Icon-only control | `aria-label` on the control, `aria-hidden` on the glyph |
| Additional description | `aria-describedby` |

Tabs use `aria-current="page"` rather than the ARIA tab pattern, because `ROUTING.md` §9.4 makes them links to distinct routes. The ARIA tab pattern describes in-page panels and would announce navigation as if the page were not changing.

## 7.4 Icon-Only Controls

```tsx
<Button variant="ghost" size="icon" aria-label="Download report">
  <Download className="size-4" aria-hidden="true" />
</Button>
```

`aria-hidden` on the glyph prevents the icon name being announced alongside the label. A tooltip is always provided as well, since the label serves screen readers while the tooltip serves a sighted user who cannot identify the glyph.

## 7.5 Disabled Controls Explain Themselves

```tsx
<Tooltip content="Verify this website before scanning">
  <Button disabled aria-describedby="scan-blocked">Start scan</Button>
</Tooltip>
<span id="scan-blocked" className="sr-only">
  This website must be verified before it can be scanned.
</span>
```

A dimmed button with no explanation is indistinguishable from a defect, and for a screen reader user it is simply an unavailable control with no stated reason. `COMPONENT_GUIDELINES.md` §9.1 makes this a component obligation.

---

# 8. Colour Is Never the Only Signal

WCAG 1.4.1, and the criterion with the largest practical consequence in this product.

| Information | Signals |
|-------------|---------|
| Severity | Colour + icon + text label |
| Finding status | Colour (resolved only) + icon + text |
| Confidence | Neutral bar indicator + text |
| Scan status | Icon + text |
| Verification status | Icon + text |
| Score | Number + grade letter |
| Trend | Arrow icon + signed value |
| Chart series | Colour + legend + accessible data table |
| Required field | Asterisk + `aria-required` |
| Field error | Border + icon + message text |

## 8.1 Why This Is Load-Bearing

`DESIGN_SYSTEM.md` §4.2 makes colour the primary severity signal because it is the fastest channel available. That decision only holds if colour is redundant rather than exclusive.

Roughly one in twelve men has a form of colour vision deficiency, and the red-orange-amber region of the severity ramp is exactly where that deficiency is most limiting. A user who cannot separate Critical from High by hue must still be able to triage, and the icon and label are what make that possible.

The same redundancy serves greyscale displays, printed reports, bright-sunlight viewing, and — as `THEMING.md` §6.3 notes — turns a theme regression into a cosmetic problem instead of a functional one.

## 8.2 Trend Indicators

```tsx
<span className="inline-flex items-center gap-1">
  {change > 0 ? <TrendingUp className="size-3.5" aria-hidden="true" />
              : <TrendingDown className="size-3.5" aria-hidden="true" />}
  <span>{change > 0 ? '+' : ''}{change}</span>
  <span className="sr-only">
    {change > 0 ? 'improved by' : 'declined by'} {Math.abs(change)} points
  </span>
</span>
```

Trend is neutral in colour, per `DESIGN_SYSTEM.md` §4.2 — a green upward arrow would be a non-severity colour. The arrow direction and the signed number carry the meaning, and the hidden text spells out the direction because "+4" alone is ambiguous when read aloud.

---

# 9. Text Sizing and Reflow

## 9.1 Requirements

| Criterion | Requirement | Compliance |
|-----------|-------------|-----------|
| 1.4.4 Resize Text | 200% without loss of function | `rem` throughout |
| 1.4.10 Reflow | 320px wide, no two-dimensional scrolling | Mobile-first layouts |
| 1.4.12 Text Spacing | Survives increased spacing | No fixed-height text containers |

## 9.2 Everything Uses `rem`

Font sizes, spacing, and container widths use `rem`. Browser zoom and the user's default font size both scale the entire interface proportionally.

Pixel values appear only for borders (`1px`) and small decorative marks, where scaling would blur rather than help.

## 9.3 Font Scale Preference

```css
:root { --font-scale: 1; }
html { font-size: calc(16px * var(--font-scale)); }
```

`../03_DATABASE/profiles.md` §4 allows 0.875 to 1.5 in steps of 0.125.

This is independent of browser zoom and composes with it: a user at 1.25 font scale and 150% browser zoom gets both. `THEMING.md` §7.3 notes the important property — because the whole system is `rem`-based, scaling the root scales padding, line height, and touch targets as well, rather than producing larger text in unchanged boxes.

## 9.4 Reflow Without Horizontal Scrolling

`RESPONSIVE_DESIGN.md` §6 transforms tables into card lists below `md`. This is a reflow requirement as much as a design preference: a horizontally scrolling table at 320px hides the column that identifies each row, which is a two-dimensional scrolling failure under 1.4.10.

The one permitted exception is a wide code block or an evidence excerpt, which scrolls within its own container. WCAG explicitly allows this for content requiring a specific layout.

## 9.5 No Text in Images

All text is real text. Charts label with SVG text rather than baked-in labels. The one exception is the Open Graph social image, which is exempt as decorative and duplicated by the page title and description.

---

# 10. Tables

Requirements are specified in `TABLES.md` §14; the accessibility rationale is here.

| Requirement | Reason |
|-------------|--------|
| Real `<table>` markup | Screen readers announce position: "row 3 of 50, column 2 of 6" |
| Required `<caption>` | A user needs to know what the table contains before navigating it |
| `<th scope="col">` | Associates each cell with its header when read out |
| `aria-sort` | Sort state is otherwise conveyed by an icon alone |
| Sortable headers are `<button>` | Must be activatable by keyboard |
| Row-identifying checkbox labels | "Select" alone is useless in a list of fifty |
| Select-all names its scope | "Select 50 findings on this page" prevents a wrong assumption |
| Row count announced on load | Otherwise nothing indicates new content arrived |
| Focus restored after "Load more" | Otherwise the table must be re-traversed |

Virtualization is restricted to above 500 rows (`TABLES.md` §12.2) partly for accessibility: it breaks browser find-in-page and confuses row-count announcement, so applying it to a 50-row table trades real accessibility for imaginary performance.

---

# 11. Charts

## 11.1 Every Chart Has a Text Equivalent

```tsx
<figure>
  <figcaption className="text-sm font-medium">Findings by severity</figcaption>

  <div aria-hidden="true">
    <SeverityDonutChart data={data} />
  </div>

  <table className="sr-only">
    <caption>Findings by severity</caption>
    <thead>
      <tr><th scope="col">Severity</th><th scope="col">Count</th></tr>
    </thead>
    <tbody>
      {data.map((d) => (
        <tr key={d.severity}>
          <th scope="row">{severityLabel(d.severity)}</th>
          <td>{d.count}</td>
        </tr>
      ))}
    </tbody>
  </table>
</figure>
```

The chart is `aria-hidden` because an SVG of paths announces nothing useful. The table carries the same data in a form a screen reader can navigate.

## 11.2 Data Is Visible in Text Too

Beyond the hidden table, the same numbers appear as visible text beside every chart:

```
┌──────────────────────┬─────────────────────────┐
│                      │  ⬢ Critical         1   │
│      ╭────────╮      │  ⚠ High             3   │
│     │          │     │  ⓘ Medium           6   │
│      ╰────────╯      │  ⓘ Low              4   │
│                      │  ○ Info             0   │
└──────────────────────┴─────────────────────────┘
```

This serves screen readers, greyscale displays, printed reports, and anyone who simply wants the number rather than a proportion. `DASHBOARD.md` §6 specifies the pairings, and `THEMING.md` §10.3 records the same requirement.

---

# 12. Testing

## 12.1 Automated

| Tool | Scope | Gate |
|------|-------|------|
| `eslint-plugin-jsx-a11y` | Static markup rules | Blocks commit |
| `axe-core` in component tests | Per-component violations | Blocks merge |
| `@axe-core/playwright` | Full pages, both themes | Blocks merge |
| Contrast assertions | Every token pair | Blocks merge |
| Lighthouse accessibility | Score ≥ 95 | Blocks merge |

## 12.2 Contrast Is Asserted, Not Reviewed

```ts
describe('severity contrast', () => {
  for (const theme of ['light', 'dark'] as const) {
    for (const severity of SEVERITIES) {
      it(`${severity} meets AA in ${theme}`, () => {
        expect(contrastRatio(fg(severity, theme), bg(severity, theme)))
          .toBeGreaterThanOrEqual(4.5)
      })
    }
  }
})
```

Manual verification happens once and then decays. A token adjustment six months later drops a severity below AA and nobody notices, because nobody re-measures. Asserting it in CI is what makes the ratios in §6.2 durable.

## 12.3 Automated Testing Catches Roughly Half

Automated tools find missing labels, invalid ARIA, contrast failures, and heading skips. They cannot judge whether focus order is sensible, whether an announcement is useful, whether a label is meaningful, or whether a keyboard flow is workable.

## 12.4 Manual Testing

| Test | Frequency |
|------|-----------|
| Keyboard-only traversal of every screen | Each release |
| Screen reader pass on primary flows | Each release |
| 200% zoom on every screen | Each release |
| Font scale 1.5 on every screen | Each release |
| High contrast in both themes | Each release |
| Windows forced-colors mode | Each release |
| Greyscale rendering | Each release |
| Reduced motion | Each release |

Primary flows for the screen reader pass: sign in, create a website, verify ownership, start a scan, read findings, open evidence and guidance, mark a false positive, verify a fix, generate and download a report.

These are the flows in `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3 — the journey the product exists to support. If any step is not completable with a screen reader, the product is not usable, whatever the automated score says.

## 12.5 Greyscale Testing

Rendering the interface in greyscale verifies §8 directly. Every severity, status, and trend must remain identifiable with no colour at all.

It is the cheapest and most revealing accessibility test available for this product, because it simulates the exact failure the design system's redundancy rules exist to prevent.

---

# 13. Review Checklist

```
Structure
  ☐ One h1; no skipped heading levels
  ☐ Landmarks present; every nav labelled
  ☐ Semantic elements, not div with role

Keyboard
  ☐ Every function reachable and operable
  ☐ Tab order matches visual order
  ☐ No positive tabindex
  ☐ Visible focus on every focusable element
  ☐ Escape closes overlays
  ☐ Focus trapped in modals only
  ☐ Focus restored on close and after Load more

Screen reader
  ☐ Every control has an accessible name
  ☐ Icon-only controls labelled; glyphs aria-hidden
  ☐ Loading and error regions announced
  ☐ Progress announcements throttled
  ☐ Route changes announced

Colour
  ☐ AA contrast in light, dark, and high contrast
  ☐ No information conveyed by colour alone
  ☐ Identifiable in greyscale
  ☐ Forced-colors mode preserves severity

Text
  ☐ Functional at 200% zoom
  ☐ Functional at font scale 1.5
  ☐ Reflows at 320px without two-dimensional scrolling
  ☐ No fixed-height text containers

Forms
  ☐ Labels associated; descriptions and errors linked
  ☐ aria-invalid on error
  ☐ Errors announced; focus moved to the first
  ☐ autoComplete set correctly
  ☐ Disabled controls explain why

Data
  ☐ Tables semantic with captions and scoped headers
  ☐ Charts have a text equivalent
  ☐ Empty states describe the situation, not just its absence

Motion
  ☐ Nothing over 240ms
  ☐ Reduced motion honoured from both sources
  ☐ No animation triggered by focus alone
```

---

# 14. Accessibility Rules

| Rule | Rationale |
|------|-----------|
| WCAG 2.2 AA unconditionally | The stated target |
| AAA available via high contrast | Better than forcing one ratio on everyone |
| Semantic HTML before ARIA | Native elements provide behaviour ARIA only describes |
| No positive `tabindex` | Divergent order cannot be reasoned about locally |
| Focus always visible | `outline: none` without a replacement is forbidden |
| Neutral focus ring | A coloured ring would be persistent non-severity colour |
| Focus restored after "Load more" | Otherwise the table must be re-traversed |
| Route changes announced and focused | Client navigation does not do this natively |
| Progress announcements throttled | 15 interruptions per scan is unusable |
| Colour never the only signal | The severity design depends on redundancy |
| Contrast asserted in CI | Manual verification decays |
| Disabled controls stay legible and explained | Gated controls are common; an unreadable label is useless |
| `rem` throughout | Zoom and font scale must scale everything |
| Tables reflow to cards below `md` | Sideways scrolling hides the identifying column |
| Every chart has a text equivalent | An SVG of paths announces nothing |
| No drag-only interaction | Removes the requirement rather than working around it |
| Single-character shortcuts disabled in inputs | WCAG 2.1.4 |
| Greyscale test each release | Directly verifies the redundancy rules |

---

# 15. Summary

InspectWP targets WCAG 2.2 Level AA unconditionally, with AAA-level contrast available through the `high_contrast` preference rather than imposed on everyone — because a universal 7:1 ratio would force near-black on white, cause halation, and eliminate the muted-text tier the visual hierarchy depends on.

The criterion that matters most here is 1.4.1, colour is not the only means of conveying information. `DESIGN_SYSTEM.md` §4.2 makes colour the primary severity signal precisely because it is the fastest channel a user has, and that decision is only defensible because colour is redundant. Every severity carries an icon and a text label, so a user who cannot separate Critical from High by hue — a substantial population, in exactly the region of the ramp where deficiency is most limiting — can still triage. The same redundancy serves greyscale screens, printed reports, and turns a dark-mode token regression into a cosmetic issue rather than a functional one.

Two implementation details are easy to omit and expensive to omit. Focus is restored to the "Load more" button after loading, without which a keyboard user must re-traverse an entire table to continue. And scan progress announcements are throttled to 25% intervals plus a full terminal summary, because polling every two seconds would otherwise produce fifteen interruptions during a thirty-second scan and make the page unusable with a screen reader.

Contrast ratios are asserted in CI rather than measured by hand, since manual verification decays the moment a token is adjusted. And the cheapest, most revealing test in this product is greyscale rendering: it simulates exactly the failure the redundancy rules exist to prevent, and it takes one browser setting to run.

---

# 16. Related Documents

- `README.md`
- `DESIGN_SYSTEM.md`
- `THEMING.md`
- `COMPONENT_GUIDELINES.md`
- `FORMS.md`
- `TABLES.md`
- `RESPONSIVE_DESIGN.md`
- `DASHBOARD.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../04_API/scans.md`
- `../03_DATABASE/profiles.md`
- `../09_TESTING/`
- `../07_REPORTS/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Accessibility specification |
