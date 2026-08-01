# InspectWP - Design System

**Project:** InspectWP  
**Document:** Design System  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering & Design  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the visual vocabulary of InspectWP: colour, typography, spacing, elevation, iconography, and the core component set.

It exists to make one constraint operational. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 states that colour should only communicate severity and that the default visual identity remains monochrome. That single sentence determines nearly every decision below, and it is the reason this design system looks unlike most SaaS products.

The reasoning is worth stating plainly. In a security product, colour is the fastest signal a user can process — faster than reading a label, faster than parsing a number. If colour is spent on buttons, links, navigation highlights, and section headers, then a red "Critical" badge is competing with a blue "Save" button and a green success toast for the same channel. The user's eye stops treating colour as meaningful, and the product loses its most efficient way to say *this one matters*.

So the interface is grey, and severity is the only thing that is not.

---

# 2. Scope

## In Scope

- Colour tokens and the severity palette
- Typography scale and usage
- Spacing, sizing, radius, and elevation
- Iconography rules
- Core components: buttons, cards, badges, alerts, inputs, tables
- Security-specific components: severity, score, grade, confidence
- Motion

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Dark and light mode mechanics | `THEMING.md` |
| Component composition and props | `COMPONENT_GUIDELINES.md` |
| Contrast verification and WCAG conformance | `ACCESSIBILITY.md` |
| Breakpoints and layout adaptation | `RESPONSIVE_DESIGN.md` |
| Form input behaviour | `FORMS.md` |
| Table behaviour | `TABLES.md` |
| Report document styling | `../07_REPORTS/` |

---

# 3. Design Principles

## 3.1 Monochrome by Default

Surfaces, text, borders, buttons, and navigation are neutral. A screen with no findings on it should contain no colour at all.

## 3.2 Colour Means Severity

The only colours in the interface communicate risk. A coloured element that is not conveying severity is a defect.

Two narrow exceptions exist and are enumerated in §4.6, because a product that cannot signal destructive confirmation or successful completion is worse, not purer.

## 3.3 Hierarchy Through Space and Weight

Where other products use colour to separate sections, InspectWP uses whitespace, type weight, and hairline borders. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 calls for clean layouts, large whitespace, clear hierarchy, and consistent spacing — that is the mechanism replacing colour.

## 3.4 Density Is a User Choice

`../03_DATABASE/profiles.md` §4 gives users a `table_density` preference of `compact`, `comfortable`, or `spacious`. An agency reviewing forty websites wants compact; a user reading one finding wants spacious. The system supports both rather than choosing.

## 3.5 Never Signal Absence as Risk

A `null` score is not a low score. `../04_API/API_GUIDELINES.md` §8.2 keeps `null` and `0` distinct, and the visual system must too: absence renders as neutral text, never as a severity colour. Rendering an unscanned website in red is a false alarm, and `../00_OVERVIEW/00_PROJECT_VISION.md` §4 forbids exaggerating findings.

---

# 4. Colour

## 4.1 Token Architecture

Colours are CSS custom properties, defined once per theme and consumed through Tailwind. No component contains a literal colour value.

```css
/* styles/tokens.css */
:root {
  /* Surfaces */
  --background:        0 0% 100%;
  --foreground:        240 6% 10%;
  --card:              0 0% 100%;
  --card-foreground:   240 6% 10%;
  --popover:           0 0% 100%;
  --muted:             240 5% 96%;
  --muted-foreground:  240 4% 46%;
  --subtle:            240 5% 98%;

  /* Lines */
  --border:            240 6% 90%;
  --border-strong:     240 6% 82%;
  --input:             240 6% 90%;
  --ring:              240 6% 20%;

  /* Interactive — neutral by design */
  --primary:              240 6% 10%;
  --primary-foreground:   0 0% 98%;
  --secondary:            240 5% 96%;
  --secondary-foreground: 240 6% 10%;
  --accent:               240 5% 94%;
  --accent-foreground:    240 6% 10%;

  /* Severity — the only semantic colour */
  --severity-critical:      0 72% 42%;
  --severity-critical-bg:   0 78% 96%;
  --severity-critical-fg:   0 74% 30%;

  --severity-high:          22 85% 42%;
  --severity-high-bg:       28 92% 95%;
  --severity-high-fg:       20 82% 30%;

  --severity-medium:        38 88% 40%;
  --severity-medium-bg:     45 96% 94%;
  --severity-medium-fg:     32 82% 28%;

  --severity-low:           215 60% 44%;
  --severity-low-bg:        214 88% 96%;
  --severity-low-fg:        216 62% 32%;

  --severity-info:          240 4% 46%;
  --severity-info-bg:       240 5% 96%;
  --severity-info-fg:       240 6% 30%;

  /* Outcome — narrow, enumerated exceptions */
  --resolved:          152 56% 34%;
  --resolved-bg:       150 62% 95%;
  --resolved-fg:       154 60% 24%;

  --destructive:            0 72% 42%;
  --destructive-foreground: 0 0% 98%;

  --radius: 0.5rem;
}
```

HSL channel triplets rather than complete colour values, so Tailwind can apply opacity: `bg-severity-critical/10`. `THEMING.md` §4 holds the dark-mode overrides.

## 4.2 The Severity Palette

| Severity | Meaning (`../00_OVERVIEW/01_PRD.md` §9) | Hue | Rationale |
|----------|------------------------------------------|-----|-----------|
| `critical` | Immediate action required | Deep red | Universally read as stop |
| `high` | Resolve as soon as possible | Burnt orange | Distinct from critical at a glance |
| `medium` | Improvement recommended | Amber | Caution without alarm |
| `low` | Minor improvement | Muted blue | Informational, not warm |
| `info` | No immediate risk | Neutral grey | Deliberately not coloured |

## 4.3 Why `low` Is Blue and `info` Is Grey

A five-step warm ramp — red, orange, amber, yellow, pale yellow — is indistinguishable at badge size and collapses entirely for users with red-green colour vision deficiency. The two lowest levels would be the hardest to tell apart, which is backwards: those are the levels a user most needs to distinguish from actionable ones.

Breaking the ramp at `low` with a cool hue makes the boundary between "you should act" and "you might act" visible at a glance. And `info` is grey because informational findings genuinely carry no risk — `WP-001 WordPress Detected` in `../02_SCANNER/SCANNER_CATALOG.md` §7 is a fact, not a problem. Colouring it would spend the colour channel on something that requires nothing.

## 4.4 Colour Is Never the Only Signal

Every severity indication carries a text label, and rank-ordered lists carry position.

```tsx
// ❌ colour alone
<span className="h-2 w-2 rounded-full bg-severity-critical" />

// ✅ colour plus label
<SeverityBadge severity="critical" />   // renders a coloured dot AND "Critical"
```

`ACCESSIBILITY.md` §8 makes this a WCAG 1.4.1 requirement. It also serves users on greyscale displays, in bright sunlight, and reading a printed report.

## 4.5 Unknown Severity

`../04_API/VERSIONING.md` §4 permits new enum members within a major version. An unrecognized severity renders in the `info` treatment with the raw value as its label:

```tsx
const variant = SEVERITY_VARIANTS[severity] ?? SEVERITY_VARIANTS.info
```

A component that throws on an unknown severity would break on a permitted API change. Rendering it as `critical` would be worse — inventing alarm from an unknown value.

## 4.6 The Two Exceptions

| Exception | Colour | Justification |
|-----------|--------|---------------|
| Destructive confirmation | `--destructive` | A delete button that looks like a save button is a hazard. This is risk communication of a different kind |
| Resolved and verified | `--resolved` | The remediation loop in `../02_SCANNER/SECURITY_KNOWLEDGE_BASE.md` §6 ends in confirmation, and confirmation deserves to be legible |

`--destructive` shares the `critical` hue deliberately. Both mean the same thing: consequences.

Nothing else may introduce colour. Success toasts for ordinary saves are neutral. Links are neutral with an underline. Focus rings are neutral. Charts use the severity palette when plotting severity and neutral greys otherwise.

## 4.7 Charts

```ts
// components/charts/palette.ts
export const SEVERITY_CHART_COLORS = {
  critical: 'hsl(var(--severity-critical))',
  high:     'hsl(var(--severity-high))',
  medium:   'hsl(var(--severity-medium))',
  low:      'hsl(var(--severity-low))',
  info:     'hsl(var(--severity-info))',
} as const

export const NEUTRAL_SERIES = [
  'hsl(240 6% 20%)',
  'hsl(240 5% 40%)',
  'hsl(240 4% 58%)',
  'hsl(240 5% 74%)',
] as const
```

A severity breakdown chart uses the severity palette. A score-over-time chart uses a single neutral line, because a score is not a severity and colouring it would imply a mapping that does not exist. `DASHBOARD.md` §6 specifies chart usage.

---

# 5. Typography

## 5.1 Families

| Role | Family | Usage |
|------|--------|-------|
| Interface | Inter (variable) | All interface text |
| Monospace | JetBrains Mono | Evidence, headers, URLs, rule IDs, code |

```ts
// lib/fonts.ts
import { Inter, JetBrains_Mono } from 'next/font/google'

export const inter = Inter({
  subsets: ['latin'],
  variable: '--font-sans',
  display: 'swap',
})

export const mono = JetBrains_Mono({
  subsets: ['latin'],
  variable: '--font-mono',
  display: 'swap',
})
```

`next/font` self-hosts and inlines the font CSS, eliminating a third-party request and the layout shift that comes with it. `PERFORMANCE.md` §5 covers the impact.

## 5.2 Scale

| Token | Size | Line Height | Weight | Usage |
|-------|-----:|------------:|-------:|-------|
| `text-2xs` | 11px | 16px | 500 | Table meta, timestamps |
| `text-xs` | 12px | 16px | 400–500 | Badges, captions, helper text |
| `text-sm` | 14px | 20px | 400–500 | Body default, table cells, labels |
| `text-base` | 16px | 24px | 400 | Long-form prose, Knowledge Base |
| `text-lg` | 18px | 28px | 500 | Card titles |
| `text-xl` | 20px | 28px | 600 | Section headings |
| `text-2xl` | 24px | 32px | 600 | Page titles |
| `text-3xl` | 30px | 36px | 700 | Score display |
| `text-5xl` | 48px | 1 | 700 | Dashboard hero score |

## 5.3 Why 14px Is the Default

Interface text defaults to 14px, not 16px.

InspectWP is a data-dense application. A findings table shows severity, title, category, status, confidence, and timestamp per row, and an agency user scans forty rows. At 16px those columns require horizontal compression or wrapping; at 14px they fit and remain readable.

Long-form prose — Knowledge Base articles, remediation instructions, AI narratives — uses 16px, because that content is read rather than scanned. `FINDINGS_PAGE.md` §8 applies it in the guidance drawer.

Users who need larger text set `font_scale` in their profile (`../03_DATABASE/profiles.md` §4), which scales the root size and carries the whole system with it. `ACCESSIBILITY.md` §9 covers the mechanism.

## 5.4 Monospace Is for Verbatim Content

Monospace marks content that must be reproduced exactly:

```
Header          Strict-Transport-Security
Rule            HDR-001
Knowledge Base  KB-HDR-001
URL             https://example.com/.env
Evidence        DB_PASSWORD=[redacted]
Version         2026.07.1
```

`../03_DATABASE/finding_instances.md` §10 requires evidence to be reproducible and machine-readable where possible. Monospace signals "this is the literal value" and makes character-level differences visible — the difference between `SAMEORIGIN` and `sameorigin` matters when a user is copying a header value.

## 5.5 Numeric Alignment

Tabular numbers align in columns:

```css
.tabular { font-variant-numeric: tabular-nums; }
```

Applied to scores, counts, durations, and file sizes. Proportional digits make a column of numbers ragged and slow to compare, which defeats the purpose of a table.

---

# 6. Spacing and Sizing

## 6.1 Scale

A 4px base scale. Values outside it are not used.

| Token | px | Typical Use |
|-------|---:|-------------|
| `0.5` | 2 | Hairline offsets |
| `1` | 4 | Icon-to-text gap |
| `1.5` | 6 | Badge padding |
| `2` | 8 | Tight internal padding |
| `3` | 12 | Compact row padding |
| `4` | 16 | Default padding, card padding |
| `5` | 20 | Comfortable row padding |
| `6` | 24 | Card padding, section gap |
| `8` | 32 | Section separation |
| `10` | 40 | Page section gap |
| `12` | 48 | Major separation |
| `16` | 64 | Page top spacing |

## 6.2 Density Tokens

`table_density` maps to concrete values:

| Preference | Row padding | Row height | Font | Card padding |
|------------|-------------|-----------:|------|--------------|
| `compact` | `py-2 px-3` | 36px | `text-xs` | `p-4` |
| `comfortable` | `py-3 px-4` | 48px | `text-sm` | `p-6` |
| `spacious` | `py-4 px-5` | 60px | `text-sm` | `p-8` |

```tsx
const { tableDensity } = usePreferences()
<TableRow className={DENSITY[tableDensity].row}>
```

Density is read from Context (`STATE_MANAGEMENT.md` §10.3) rather than passed down, so a single preference change re-renders every table consistently.

## 6.3 Layout Constraints

| Container | Max Width | Reason |
|-----------|----------:|--------|
| Application content | 1440px | Wider rows become hard to track across |
| Prose and articles | 72ch | Comfortable reading measure |
| Forms | 640px | Long inputs are harder to scan |
| Modals | 480–720px | By content |
| Detail panels | 420px | Beside a table |

## 6.4 Touch Targets

Minimum 44×44px for any interactive element on touch viewports, per WCAG 2.5.5. On pointer viewports, 32px is permitted for dense table controls.

`RESPONSIVE_DESIGN.md` §5 specifies how dense tables adapt rather than shrinking targets below the minimum.

---

# 7. Radius, Borders, and Elevation

## 7.1 Radius

| Token | Value | Usage |
|-------|------:|-------|
| `rounded-sm` | 4px | Badges, small controls |
| `rounded-md` | 6px | Inputs, buttons |
| `rounded-lg` | 8px | Cards, panels |
| `rounded-xl` | 12px | Modals, drawers |
| `rounded-full` | — | Avatars, dots, pills |

## 7.2 Borders Do the Work Shadows Would

InspectWP separates surfaces with hairline borders rather than shadows.

| Token | Value |
|-------|-------|
| `border` | 1px `--border` |
| `border-strong` | 1px `--border-strong` |

A card is a bordered rectangle, not a floating panel. This is the visual language of the products in `../00_OVERVIEW/00_PROJECT_VISION.md` §9 — GitHub, Linear, Vercel — and it holds up better in dark mode, where shadows read as murk rather than elevation.

## 7.3 Shadows Signal Overlay Only

| Token | Usage |
|-------|-------|
| `shadow-sm` | Dropdowns, popovers, tooltips |
| `shadow-md` | Modals, drawers |
| `shadow-lg` | Command palette |

A shadow means "this floats above the page and will go away". Cards, tables, and panels never carry one, so a shadow reliably indicates transient overlay.

---

# 8. Iconography

## 8.1 Library

Lucide, exclusively. One library keeps stroke weight, optical size, and corner treatment consistent.

## 8.2 Sizing

| Size | px | Usage |
|-----:|---:|-------|
| `xs` | 14 | Inline with `text-xs` |
| `sm` | 16 | Buttons, table cells, default |
| `md` | 20 | Section headers, nav |
| `lg` | 24 | Empty states, feature callouts |
| `xl` | 32 | Empty state hero |

Stroke width 1.5 at 14–20px, 2 at 24px and above.

## 8.3 Canonical Assignments

| Concept | Icon |
|---------|------|
| Dashboard | `LayoutDashboard` |
| Project | `FolderOpen` |
| Website | `Globe` |
| Scan | `ScanSearch` |
| Finding | `ShieldAlert` |
| Report | `FileText` |
| Knowledge Base | `BookOpen` |
| Settings | `Settings` |
| Critical / High | `AlertOctagon` / `AlertTriangle` |
| Medium / Low | `AlertCircle` / `Info` |
| Info | `Circle` |
| Resolved | `CheckCircle2` |
| False positive | `CircleSlash` |
| Verified | `ShieldCheck` |
| Unverified | `ShieldQuestion` |
| Running | `Loader2` with `animate-spin` |
| Evidence | `Fingerprint` |
| Download | `Download` |
| External link | `ExternalLink` |

One icon per concept, application-wide. Two icons for "finding" across two screens is a small inconsistency that makes the product feel assembled rather than designed.

## 8.4 Icons Are Not Labels

Icon-only controls carry an accessible name and a tooltip:

```tsx
<Button variant="ghost" size="icon" aria-label="Download report">
  <Download className="size-4" aria-hidden="true" />
</Button>
```

`aria-hidden` on the icon prevents a screen reader announcing the glyph name alongside the label. `ACCESSIBILITY.md` §7 covers the pattern.

---

# 9. Core Components

## 9.1 Button

| Variant | Appearance | Usage |
|---------|-----------|-------|
| `default` | Dark fill, light text | Primary action, one per view |
| `secondary` | Muted fill | Secondary actions |
| `outline` | Border, transparent | Tertiary actions |
| `ghost` | Transparent, hover fill | Toolbar and table actions |
| `link` | Underlined text | Inline navigation |
| `destructive` | Destructive fill | Delete and archive confirmation |

| Size | Height | Padding |
|------|-------:|---------|
| `sm` | 32px | `px-3` |
| `default` | 36px | `px-4` |
| `lg` | 44px | `px-6` |
| `icon` | 36×36px | — |

The primary button is dark neutral rather than blue. A blue primary button would be the largest colour on most screens, competing directly with severity badges.

Every button supports a loading state that disables interaction and preserves width, so the layout does not shift while a mutation runs. `FORMS.md` §7 covers submission states.

## 9.2 Card

```tsx
<Card>
  <CardHeader>
    <CardTitle>Security Score</CardTitle>
    <CardDescription>From the latest completed scan</CardDescription>
  </CardHeader>
  <CardContent>{/* ... */}</CardContent>
  <CardFooter>{/* optional */}</CardFooter>
</Card>
```

Bordered, `rounded-lg`, `p-6` at comfortable density, no shadow. Cards do not nest — a card inside a card produces double borders and ambiguous hierarchy. Use a bordered section instead.

## 9.3 Badge

| Variant | Usage |
|---------|-------|
| `default` | Neutral labels: category, platform, version |
| `outline` | Secondary labels: rule ID, confidence |
| `severity-*` | Severity only |
| `resolved` | Resolved and verified states |
| `destructive` | Archived, failed, suspended |

Neutral is the default. A badge is coloured only when it carries severity or an enumerated outcome from §4.6.

## 9.4 Alert

| Variant | Colour | Usage |
|---------|--------|-------|
| `default` | Neutral | Informational notices |
| `warning` | Medium severity tone | Verification required, quota nearly exhausted |
| `destructive` | Critical tone | Scan failed, session ended, destructive confirmation |
| `success` | Resolved tone | Verification succeeded |

Alerts are used sparingly. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 calls for minimal distraction, and a page with three stacked alerts has none of the user's attention left for its content.

## 9.5 Input

36px height, `rounded-md`, `--input` border, neutral focus ring. Error state uses a `--destructive` border and an associated message; `FORMS.md` §6 specifies the association.

## 9.6 Table

Bordered container, `--muted` header row, hairline row dividers, no zebra striping.

Zebra striping is omitted because it adds visual noise to a surface that already carries severity colour. Row separation is achieved with a 1px divider, which is enough at every density. `TABLES.md` specifies behaviour.

---

# 10. Security Components

These encode domain meaning and live in `components/security/` per `ARCHITECTURE.md` §3.1. They take primitive props and are used by every feature.

## 10.1 SeverityBadge

```tsx
export function SeverityBadge({
  severity,
  size = 'default',
}: {
  severity: string
  size?: 'sm' | 'default'
}) {
  const variant = SEVERITY_VARIANTS[severity as Severity] ?? SEVERITY_VARIANTS.info
  const Icon = variant.icon

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-sm border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-2xs' : 'px-2 py-0.5 text-xs',
        variant.className,
      )}
    >
      <Icon className="size-3 shrink-0" aria-hidden="true" />
      {variant.label}
    </span>
  )
}
```

```
┌─────────────┐  ┌─────────┐  ┌───────────┐  ┌───────┐  ┌────────┐
│ ⬢ Critical  │  │ ⚠ High  │  │ ⓘ Medium  │  │ ⓘ Low │  │ ○ Info │
└─────────────┘  └─────────┘  └───────────┘  └───────┘  └────────┘
     red            orange         amber        blue       grey
```

Icon, label, and colour together. Any one of the three alone would be insufficient for some user.

## 10.2 SecurityScore

```tsx
export function SecurityScore({
  score,
  grade,
  size = 'default',
}: {
  score: number | null
  grade: string | null
  size?: 'sm' | 'default' | 'hero'
}) {
  if (score === null) {
    return <span className="text-muted-foreground text-sm">Not yet scanned</span>
  }
  // ...
}
```

The `null` branch is the most important line in this document's component section. `../04_API/websites.md` §11.4 and `../04_API/projects.md` §9.6 return `null` for never-scanned resources, and `../04_API/API_GUIDELINES.md` §8.2 warns explicitly against rendering it as zero.

A newly onboarded website displaying "0" beside a red grade tells the user their site is catastrophically insecure when in fact nothing has been measured. In a product whose value rests on not exaggerating findings, that is the worst possible first impression.

## 10.3 Score Colour Mapping

Scores are neutral. They are not coloured by band.

```
┌──────────┐
│    82    │   large, neutral, tabular
│    B     │   grade beneath
└──────────┘
```

This is a deliberate departure from convention. A green 82 and a red 34 would introduce a second colour scale that competes with severity — and worse, would imply a mapping between score bands and severity levels that does not exist. A score of 60 does not mean "medium severity"; it means the weighted algorithm in `../04_API/scans.md` §12.5 produced 60.

The grade letter and the severity breakdown beside it carry the interpretation. `DASHBOARD.md` §5 shows the composition.

## 10.4 ConfidenceIndicator

`../03_DATABASE/finding_instances.md` §7 defines high, medium, and low confidence, and `../02_SCANNER/RULE_ENGINE.md` §16 notes that confidence helps users understand reliability.

Rendered as a neutral three-step indicator with a tooltip, never in colour:

```
Confidence  ▮▮▮  High      Detected directly from the response
Confidence  ▮▮▯  Medium    Inferred from a server fingerprint
Confidence  ▮▯▯  Low       Heuristic with limited evidence
```

Confidence is not severity. Colouring a low-confidence critical finding in amber would conflate two independent dimensions and understate a real risk.

## 10.5 StatusBadge

Finding lifecycle status from `../04_API/findings.md` §8.1:

| Status | Treatment |
|--------|-----------|
| `detected` | Neutral outline |
| `acknowledged` | Neutral filled |
| `in_progress` | Neutral filled with a progress icon |
| `verification` | Neutral filled with a spinner |
| `resolved` | Resolved tone |
| `closed` | Neutral muted |
| `false_positive` | Neutral muted with `CircleSlash` |

Only `resolved` carries colour, per §4.6. The lifecycle is a workflow, not a risk scale.

---

# 11. Motion

## 11.1 Durations

| Token | Duration | Usage |
|-------|---------:|-------|
| `instant` | 0ms | State toggles |
| `fast` | 120ms | Hover, focus |
| `default` | 180ms | Dropdowns, tooltips |
| `slow` | 240ms | Drawers, modals |

Nothing animates longer than 240ms. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 prioritizes usability over visual effects, and animation on a data-dense dashboard delays information rather than presenting it.

## 11.2 Reduced Motion Is Honoured Twice

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}
```

```tsx
const { reducedMotion } = usePreferences()
<div data-reduced-motion={reducedMotion || undefined}>
```

Both the system preference and the profile preference from `../03_DATABASE/profiles.md` §4 are respected. A user who cannot set a system preference on a shared machine can still set it in InspectWP, and it follows them across devices because it is stored server-side.

The scan progress spinner is the one exception: it retains motion under reduced-motion because it communicates that work is ongoing, and a frozen spinner reads as a hung application. Its progress bar is determinate, so the information is available without relying on animation.

---

# 12. Composition Example

A findings table row, showing the system's constraints in combination:

```tsx
<TableRow className={DENSITY[tableDensity].row}>
  <TableCell>
    <SeverityBadge severity={finding.severity} />
  </TableCell>

  <TableCell>
    <div className="flex flex-col gap-0.5">
      <span className="text-sm font-medium">{finding.title}</span>
      <span className="font-mono text-2xs text-muted-foreground">
        {finding.rule_id}
      </span>
    </div>
  </TableCell>

  <TableCell>
    <Badge variant="default">{categoryLabel(finding.category)}</Badge>
  </TableCell>

  <TableCell>
    <StatusBadge status={finding.status} />
  </TableCell>

  <TableCell>
    <ConfidenceIndicator confidence={finding.confidence} />
  </TableCell>

  <TableCell className="text-2xs text-muted-foreground tabular">
    {formatDate(finding.detected_at)}
  </TableCell>
</TableRow>
```

One colour appears in the row: the severity badge. Category, status, and confidence are neutral. The rule ID is monospace because it is a verbatim identifier. The timestamp is tabular and formatted through the profile so it matches the user's configured time zone and format.

Across forty rows, the only colour on screen is the severity column — which is exactly what makes it readable.

---

# 13. Design System Rules

| Rule | Rationale |
|------|-----------|
| Colour only for severity | Protects the fastest signal in a security product |
| Only two colour exceptions | Destructive and resolved; enumerated in §4.6 |
| No literal colours in components | Tokens only; breaks theming otherwise |
| Colour never the sole signal | WCAG 1.4.1; also serves greyscale and print |
| Unknown severity renders as `info` | Enums are open sets |
| Scores are neutral | A second scale would compete with severity |
| `null` renders as "Not yet scanned" | Never as `0`; a false alarm |
| Confidence is neutral | Not a risk scale |
| 14px interface, 16px prose | Data density versus reading comfort |
| Monospace for verbatim values | Character-level differences matter |
| Tabular numerals in columns | Comparison requires alignment |
| 4px spacing scale only | Consistency without arbitration |
| Density from user preference | Serves both scanning and reading |
| Borders separate, shadows overlay | Shadow reliably means transient |
| Cards do not nest | Ambiguous hierarchy |
| One icon per concept | Product feels designed, not assembled |
| Icon-only controls carry names | Screen reader operability |
| Nothing animates past 240ms | Motion delays information |
| Reduced motion honoured from both sources | Portable across devices |

---

# 14. Summary

The InspectWP design system is monochrome, and that is its defining decision. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to severity, and the entire palette follows: neutral surfaces, neutral buttons, neutral links, neutral focus rings, with five severity hues and two narrowly enumerated exceptions for destructive confirmation and confirmed resolution.

The severity ramp breaks at `low` with a cool hue rather than continuing a five-step warm gradient, because the two lowest levels are the ones that must be distinguishable from actionable ones and a warm ramp collapses exactly there — at badge size and for users with red-green colour vision deficiency. `info` is grey because an informational finding carries no risk, and spending colour on it would devalue the channel.

Scores are deliberately neutral rather than banded green-to-red. A second colour scale would compete with severity and would imply a mapping between score bands and risk levels that does not exist. The grade letter and severity breakdown carry the interpretation instead.

The single most consequential component rule is the `null` branch in `SecurityScore`. A never-scanned website returns `null`, and rendering it as `0` beside a failing grade would tell a user their new site is catastrophically insecure when nothing has been measured. In a product built on not exaggerating findings, that is the worst first impression available — and it is a one-line omission away at all times.

---

# 15. Related Documents

- `README.md`
- `COMPONENT_GUIDELINES.md`
- `THEMING.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `TABLES.md`
- `FORMS.md`
- `DASHBOARD.md`
- `FINDINGS_PAGE.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/01_PRD.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/findings.md`
- `../03_DATABASE/finding_instances.md`
- `../03_DATABASE/profiles.md`
- `../07_REPORTS/`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Design System |
