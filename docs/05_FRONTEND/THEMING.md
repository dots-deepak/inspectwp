# InspectWP - Theming

**Project:** InspectWP  
**Document:** Theming  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how InspectWP renders in light and dark mode, how theme tokens are structured, and how the user's stored appearance preferences are applied.

Theming in this product carries an unusual constraint. `../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to severity and keeps the default identity monochrome, which means the theme system has almost no brand colour to manage — but it must guarantee that five severity hues remain distinguishable and legible against two completely different backgrounds. A severity palette tuned for white surfaces becomes muddy on near-black, and a critical finding that reads as a dull maroon in dark mode has lost the signal the whole design system was built to protect.

The theme is also not purely a client concern. `../03_DATABASE/profiles.md` §4 stores theme, accent colour, density, contrast, motion, and font scale server-side, so a user's appearance follows them across devices. That makes theme resolution part of session bootstrap rather than a local toggle.

---

# 2. Scope

## In Scope

- Theme modes and resolution
- Token architecture for light and dark
- The dark-mode severity palette and why it differs
- Preventing the flash of incorrect theme
- Profile-driven appearance
- Accent colour
- High contrast
- Charts, images, and third-party surfaces
- Branding

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| The token values themselves | `DESIGN_SYSTEM.md` §4.1 |
| Contrast ratios and WCAG conformance | `ACCESSIBILITY.md` §6 |
| Preference persistence contract | `../04_API/profile.md` |
| Report document styling | `../07_REPORTS/` |
| White-label branding (Phase 2) | `../00_OVERVIEW/02_ROADMAP.md` |

---

# 3. Theme Modes

| Mode | Value | Behaviour |
|------|-------|-----------|
| System | `system` | Follows `prefers-color-scheme` |
| Light | `light` | Always light |
| Dark | `dark` | Always dark |

`system` is the default, matching `../03_DATABASE/profiles.md` §11, which sets the new-profile theme to System.

The allowed values match `../03_DATABASE/profiles.md` §6 exactly. There is no additional mode — no "auto by time of day", no "high contrast" as a fourth mode. High contrast is an independent accessibility preference (§8) rather than a theme, because a user may need it in either mode.

## 3.1 Implementation

```tsx
// providers/ThemeProvider.tsx
"use client"
import { ThemeProvider as NextThemes } from 'next-themes'
import { usePreferences } from '@/store/preferences'

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const { preferences } = usePreferences()

  return (
    <NextThemes
      attribute="class"
      defaultTheme={preferences?.appearance.theme ?? 'system'}
      enableSystem
      disableTransitionOnChange
      storageKey="inspectwp-theme"
    >
      {children}
    </NextThemes>
  )
}
```

`disableTransitionOnChange` suppresses transitions during a theme switch. Without it, every coloured surface animates independently and the switch looks like a rendering fault rather than a deliberate change.

---

# 4. Preventing the Flash

## 4.1 The Problem

A user with dark mode set loads the page. The server renders light-mode HTML because it does not know the preference. The browser paints white. React hydrates, reads the preference, and switches to dark.

The result is a white flash on every navigation and reload — visually jarring, and genuinely uncomfortable for a user who chose dark mode for eye strain.

## 4.2 The Mechanism

`next-themes` writes a blocking inline script into the document head that runs before first paint, reads the stored theme, and sets the class on `<html>`:

```tsx
// app/layout.tsx
<html lang="en" suppressHydrationWarning>
```

`suppressHydrationWarning` is required because the script mutates `<html>` before React hydrates, producing an intentional server-client mismatch on that element. Without it, React logs a hydration warning on every page load.

## 4.3 Two Sources of Truth, Reconciled

The stored theme exists in two places, and they can disagree on first load.

| Source | Available | Authoritative |
|--------|-----------|:-------------:|
| `localStorage` under `inspectwp-theme` | Before first paint | For the initial paint |
| `GET /profile` → `appearance.theme` | After session bootstrap | Long-term |

```
Page load
    │
    ▼
Inline script reads localStorage · applies class      no flash
    │
    ▼
Session bootstrap · GET /profile resolves
    │
    ▼
Profile theme differs from localStorage?
    │
    ├── no  ──►  nothing happens
    │
    └── yes ──►  apply profile theme · update localStorage
```

The reconciliation matters when a user changes their theme on one device: the next load on a second device paints with the stale local value and corrects once the profile resolves. That produces one brief switch on the first load after a cross-device change, which is preferable to either a flash on every load or ignoring the stored preference.

Prefetching the profile during login (`AUTH_FLOW.md` §5.3) means the authenticated path usually has the correct value before first meaningful paint.

## 4.4 `localStorage` Is Acceptable Here

`AUTH_FLOW.md` §3.2 forbids putting the access token in `localStorage` because it is readable by any script on the origin.

A theme preference is not a credential. Its disclosure is meaningless, and its tampering causes at most a wrong colour scheme. Using `localStorage` for it is the only way to avoid the flash, since a cookie would require a server round trip the inline script cannot make.

The distinction is worth stating explicitly, because "we do not use `localStorage`" is a rule that gets over-applied.

---

# 5. Token Architecture

## 5.1 Structure

```css
/* styles/themes.css */
:root {
  --background:        0 0% 100%;
  --foreground:        240 6% 10%;
  --card:              0 0% 100%;
  --muted:             240 5% 96%;
  --muted-foreground:  240 4% 46%;
  --border:            240 6% 90%;
  --border-strong:     240 6% 82%;
  --ring:              240 6% 20%;

  --primary:              240 6% 10%;
  --primary-foreground:   0 0% 98%;
  --secondary:            240 5% 96%;
  --secondary-foreground: 240 6% 10%;

  --severity-critical:      0 72% 42%;
  --severity-critical-bg:   0 78% 96%;
  --severity-critical-fg:   0 74% 30%;
  /* … high, medium, low, info … */

  --resolved:    152 56% 34%;
  --destructive: 0 72% 42%;
}

.dark {
  --background:        240 10% 6%;
  --foreground:        240 5% 96%;
  --card:              240 8% 9%;
  --muted:             240 6% 14%;
  --muted-foreground:  240 5% 62%;
  --border:            240 6% 18%;
  --border-strong:     240 6% 26%;
  --ring:              240 5% 76%;

  --primary:              240 5% 96%;
  --primary-foreground:   240 6% 10%;
  --secondary:            240 6% 16%;
  --secondary-foreground: 240 5% 96%;

  --severity-critical:      0 78% 62%;
  --severity-critical-bg:   0 46% 16%;
  --severity-critical-fg:   0 82% 78%;
  /* … high, medium, low, info … */

  --resolved:    152 52% 58%;
  --destructive: 0 78% 62%;
}
```

## 5.2 Rules

| Rule | Rationale |
|------|-----------|
| Every token defined in both themes | A missing token inherits the wrong value silently |
| HSL channel triplets, not full colours | Enables Tailwind opacity: `bg-card/60` |
| Semantic names, never colour names | `--muted`, not `--gray-100` |
| No literal colours in components | Breaks theming; `DESIGN_SYSTEM.md` §4.1 forbids it |
| Class strategy, not media query only | Allows explicit override of the system preference |

## 5.3 Dark Is Not Inverted Light

Naive inversion produces `#000000` on `#ffffff`, which is uncomfortable to read: maximum contrast causes halation, where light text appears to bleed into a pure black background.

The dark background is `240 10% 6%` — near-black with a slight blue cast — and the foreground is `240 5% 96%` rather than pure white. Cards sit at `240 8% 9%`, marginally lighter than the page, so surfaces separate without borders doing all the work.

This is the same approach used by the products named in `../00_OVERVIEW/00_PROJECT_VISION.md` §9, and it is why their dark modes are usable for a full working day.

---

# 6. The Dark Severity Palette

## 6.1 Why It Differs

The severity palette is the only colour in the interface, and it must survive both themes.

A hue tuned for a white background is typically dark and saturated so it contrasts against the surface. On a near-black background that same colour is barely distinguishable from the background — a `hsl(0 72% 42%)` critical red on a `hsl(240 10% 6%)` surface is a dark smudge.

Dark mode therefore raises lightness and adjusts saturation:

| Severity | Light | Dark | Change |
|----------|-------|------|--------|
| Critical | `0 72% 42%` | `0 78% 62%` | +20% lightness |
| High | `22 85% 42%` | `24 88% 62%` | +20% lightness |
| Medium | `38 88% 40%` | `40 92% 60%` | +20% lightness |
| Low | `215 60% 44%` | `214 78% 68%` | +24% lightness |
| Info | `240 4% 46%` | `240 5% 66%` | +20% lightness |

Background tints invert rather than lighten: `--severity-critical-bg` moves from a pale tint (`0 78% 96%`) to a dark, desaturated version of the hue (`0 46% 16%`).

## 6.2 The Distinguishability Requirement

Beyond contrast against the background, adjacent severity levels must remain distinguishable from each other. Critical and High are the pair most likely to collapse, since both are warm.

```
Light mode
  Critical  0 72% 42%     High  22 85% 42%     hue distance 22°
Dark mode
  Critical  0 78% 62%     High  24 88% 62%     hue distance 24°
```

Hue separation is preserved or slightly increased in dark mode, because raised lightness reduces perceived hue difference. Verification is part of the theme review checklist in §12.

`DESIGN_SYSTEM.md` §4.3 explains why `low` breaks to a cool hue — that decision pays off most in dark mode, where a five-step warm ramp at elevated lightness would be nearly uniform.

## 6.3 Severity Never Relies on Colour Alone

Every severity indication carries an icon and a text label, per `DESIGN_SYSTEM.md` §4.4. Even if a theme adjustment degraded a hue, the finding remains identifiable.

This is a WCAG 1.4.1 requirement (`ACCESSIBILITY.md` §8) and a practical safeguard: it means a theme regression is a cosmetic problem rather than a functional one.

---

# 7. Profile-Driven Appearance

## 7.1 What the Profile Controls

From `../03_DATABASE/profiles.md` §4 and `../04_API/profile.md` §3.2:

| Preference | Values | Effect |
|------------|--------|--------|
| `theme` | `system`, `light`, `dark` | Colour scheme |
| `accent_color` | `neutral`, `blue`, `violet`, `emerald`, `amber` | Accent, §9 |
| `table_density` | `compact`, `comfortable`, `spacious` | Row spacing |
| `sidebar_collapsed` | boolean | Navigation width |
| `high_contrast` | boolean | Contrast, §8 |
| `reduced_motion` | boolean | Animation |
| `font_scale` | 0.875–1.5 | Root font size |

## 7.2 Application

```tsx
// layouts/AppShell.tsx
"use client"
export function AppShell({ children }: { children: React.ReactNode }) {
  const { preferences } = usePreferences()
  const a11y = preferences?.accessibility

  return (
    <div
      data-density={preferences?.appearance.table_density ?? 'comfortable'}
      data-accent={preferences?.appearance.accent_color ?? 'neutral'}
      data-high-contrast={a11y?.high_contrast || undefined}
      data-reduced-motion={a11y?.reduced_motion || undefined}
      style={
        a11y?.font_scale && a11y.font_scale !== 1
          ? ({ '--font-scale': String(a11y.font_scale) } as CSSProperties)
          : undefined
      }
    >
      {children}
    </div>
  )
}
```

Data attributes on a single wrapper rather than props threaded through the tree. A preference change re-renders one element, and CSS selectors do the rest.

## 7.3 Font Scale

```css
:root { --font-scale: 1; }
html { font-size: calc(16px * var(--font-scale)); }
```

Because the entire spacing and type scale uses `rem`, scaling the root scales the whole system proportionally. A user at 1.25 gets larger text *and* proportionally larger padding, touch targets, and line heights — not larger text crammed into unchanged boxes.

`ACCESSIBILITY.md` §9 covers the mechanism and its interaction with browser zoom.

## 7.4 Server-Side Persistence Is the Point

These preferences could live in `localStorage`. They live on the server because `../03_DATABASE/profiles.md` §15 anticipates cross-device synchronization, and because accessibility preferences in particular must be portable.

A user who needs `font_scale: 1.375` needs it on every machine they use. Storing it locally would mean re-configuring the product on each device — and on a shared or managed machine where system preferences cannot be changed, the InspectWP preference may be the only one available.

## 7.5 A Preference Never Changes Data

`../04_API/profile.md` §9 states the binding rule: a preference affects presentation only. The API returns UTC timestamps regardless of `timezone`, and the documented default sort regardless of `preferred_scan_view`.

Theming honours this absolutely. No appearance preference alters what is fetched, filtered, or sorted — only how it is drawn.

---

# 8. High Contrast

## 8.1 Independent of Theme

```css
[data-high-contrast] {
  --border:            240 6% 60%;
  --border-strong:     240 6% 40%;
  --muted-foreground:  240 6% 28%;
  --ring:              240 6% 10%;
}

.dark [data-high-contrast] {
  --border:            240 6% 42%;
  --border-strong:     240 6% 58%;
  --muted-foreground:  240 5% 82%;
  --ring:              0 0% 100%;
}
```

High contrast is not a fourth theme. It is a modifier that applies within light or dark, because a user may need it in either.

## 8.2 What It Changes

| Element | Effect |
|---------|--------|
| Borders | Substantially darker in light, lighter in dark |
| Muted text | Raised to full body contrast |
| Focus rings | Thicker and higher contrast |
| Severity foregrounds | Pushed toward AAA where achievable |
| Disabled states | Remain distinguishable rather than fading out |

Muted text is the most consequential. `--muted-foreground` at `240 4% 46%` meets AA for body text but is uncomfortable for many users at small sizes. High contrast raises it to near-body contrast, which affects timestamps, helper text, and table metadata throughout the application.

## 8.3 Forced Colors

```css
@media (forced-colors: active) {
  .severity-badge {
    border: 1px solid CanvasText;
    forced-color-adjust: none;
  }
}
```

Windows High Contrast mode overrides author colours entirely, which would erase the severity palette. Explicit `forced-colors` handling preserves the icon and label so severity remains identifiable — the fallback that §6.3 makes possible.

---

# 9. Accent Colour

## 9.1 Deliberately Constrained

`../03_DATABASE/profiles.md` §4 offers `neutral`, `blue`, `violet`, `emerald`, and `amber`, defaulting to `neutral`.

```css
[data-accent="neutral"] { --accent-hue: 240; --accent-sat: 6%;  }
[data-accent="blue"]    { --accent-hue: 217; --accent-sat: 78%; }
[data-accent="violet"]  { --accent-hue: 262; --accent-sat: 72%; }
[data-accent="emerald"] { --accent-hue: 158; --accent-sat: 64%; }
[data-accent="amber"]   { --accent-hue: 38;  --accent-sat: 84%; }
```

## 9.2 What the Accent May and May Not Touch

| May | May Not |
|-----|---------|
| Active navigation indicator | Buttons |
| Focus ring | Badges |
| Selected state in lists | Alerts |
| Progress bar fill | Severity indicators |
| Chart accent series | Score displays |
| Link hover underline | Anything conveying risk |

`DESIGN_SYSTEM.md` §4.2 restricts colour to severity, and the accent is not an exception to that — it is a small personalization applied to interface affordances that carry no risk meaning.

`amber` overlaps the medium-severity hue, which is why the accent is confined to navigation and focus and never appears on a badge. An accent-coloured badge would be indistinguishable from a severity badge, which is the failure the whole restriction exists to prevent.

## 9.3 Why Not More Colours

Every additional accent hue is another combination to verify against light mode, dark mode, high contrast, and forced colours, and another opportunity to collide with a severity hue.

Five options serve personalization adequately. More would multiply the verification matrix while making it likelier that some combination undermines the severity signal.

---

# 10. Charts

## 10.1 Theme-Aware by Token

```tsx
// components/charts/useChartTheme.ts
"use client"
export function useChartTheme() {
  const { resolvedTheme } = useTheme()

  return useMemo(() => ({
    grid:  'hsl(var(--border))',
    axis:  'hsl(var(--muted-foreground))',
    text:  'hsl(var(--foreground))',
    tooltipBg:     'hsl(var(--card))',
    tooltipBorder: 'hsl(var(--border))',
    severity: {
      critical: 'hsl(var(--severity-critical))',
      high:     'hsl(var(--severity-high))',
      medium:   'hsl(var(--severity-medium))',
      low:      'hsl(var(--severity-low))',
      info:     'hsl(var(--severity-info))',
    },
    neutralSeries: [
      'hsl(var(--foreground))',
      'hsl(var(--muted-foreground))',
      'hsl(var(--border-strong))',
    ],
  }), [resolvedTheme])
}
```

Recharts requires explicit colour values and cannot read CSS variables from a stylesheet, so the hook resolves them and re-runs on theme change.

## 10.2 Charts Follow the Same Colour Restriction

A severity breakdown chart uses the severity palette. A score-over-time chart uses a single neutral line.

`DESIGN_SYSTEM.md` §4.7 explains why: colouring a score line green-to-red would introduce a second colour scale and imply a mapping between score bands and severity levels that does not exist. A score of 60 is not "medium severity" — it is the output of the weighted algorithm in `../04_API/scans.md` §12.5.

## 10.3 Charts Are Not the Only Presentation

Every chart is accompanied by the same data in text or table form, per `ACCESSIBILITY.md` §11. A severity donut sits beside a severity count list; a score trend sits beside first and latest values.

This serves screen reader users and also serves anyone reading a printed report or a greyscale screen. `DASHBOARD.md` §6 specifies the pairings.

---

# 11. Branding

## 11.1 Phase 1

| Asset | Treatment |
|-------|-----------|
| Logo | Monochrome wordmark; `currentColor`, adapts automatically |
| Favicon | Light and dark variants via `prefers-color-scheme` |
| Open Graph image | Fixed light variant; social platforms do not respect theme |
| Email templates | Light only; email client dark-mode support is unreliable |

A monochrome logo drawn with `currentColor` is the simplest possible answer to theming a brand mark, and it is consistent with the monochrome identity rather than an exception to it.

## 11.2 Phase 2 White-Label

`../00_OVERVIEW/02_ROADMAP.md` places white-label reporting in Phase 2, and `../04_API/profile.md` §13 anticipates a `branding` preference group.

Constraints already fixed, so Phase 2 requires no rework here:

| Constraint | Reason |
|------------|--------|
| Branding applies to reports, not the application | The application is the product; reports are the deliverable |
| Brand colour cannot override severity tokens | Would break the risk signal |
| Brand colour is validated for contrast on upload | An unreadable report is worse than an unbranded one |
| Logo constrained in aspect ratio and file size | Report layout must remain predictable |

The first is the important one. A client-branded report is a legitimate agency requirement; a client-branded application would mean an agency's customer believes InspectWP is the agency's own tool, which is a different product decision entirely.

---

# 12. Theme Review Checklist

Every visual change is verified in all four states before merge.

```
States
  ☐ Light
  ☐ Dark
  ☐ Light + high contrast
  ☐ Dark + high contrast

Colour
  ☐ No literal colour values in the diff
  ☐ Every new token defined in both themes
  ☐ Severity hues distinguishable from each other in dark mode
  ☐ Severity contrast meets AA against its background
  ☐ Accent does not collide with any severity hue
  ☐ Nothing conveys meaning by colour alone

Behaviour
  ☐ No flash on load in either mode
  ☐ Theme switch does not animate individual surfaces
  ☐ Charts re-resolve colours on theme change
  ☐ Forced-colors mode keeps severity identifiable
  ☐ Font scale at 1.5 does not break layout
  ☐ Reduced motion honoured from both sources
```

---

# 13. Theming Rules

| Rule | Rationale |
|------|-----------|
| Three theme modes only | Matches the entity contract |
| High contrast is a modifier, not a mode | Needed in either scheme |
| Every token defined in both themes | Missing tokens inherit silently |
| Semantic token names only | `--muted`, not `--gray-100` |
| No literal colours in components | Breaks theming entirely |
| Dark severity hues raised in lightness | Light-tuned hues vanish on near-black |
| Hue separation preserved in dark | Raised lightness compresses perceived difference |
| Severity always carries icon and label | Makes a theme regression cosmetic, not functional |
| Dark is not inverted light | Pure black and white causes halation |
| Inline script sets the class before paint | Prevents the flash |
| `localStorage` for theme is acceptable | Not a credential; the only pre-paint source |
| Profile is long-term authoritative | Preferences follow the user across devices |
| Preferences never change data | Presentation only, per the API contract |
| Font scale applied at the root | Scales spacing and targets proportionally |
| Accent confined to navigation and focus | Cannot compete with severity |
| Charts resolve tokens through a hook | Recharts cannot read CSS variables |
| Score charts stay neutral | A second scale would imply a false mapping |
| Every chart paired with text or table | Accessibility and print |
| Brand colour cannot override severity | Risk signal outranks branding |
| Branding applies to reports, not the app | The application is the product |

---

# 14. Summary

InspectWP supports three theme modes — system, light, and dark — matching the entity contract exactly, with high contrast as an independent modifier because a user may need it in either scheme. A blocking inline script applies the theme class before first paint, eliminating the flash of incorrect theme that would otherwise occur on every load for dark-mode users.

The theme system's real work is protecting the severity palette. Severity is the only colour in the interface, and a hue tuned for white surfaces becomes a dark smudge on near-black. Dark mode therefore raises severity lightness by roughly twenty percent and preserves or slightly increases hue separation, because elevated lightness compresses perceived hue difference and Critical and High are the pair most likely to collapse. The decision in `DESIGN_SYSTEM.md` §4.3 to break the ramp at `low` with a cool hue pays off most here, where a five-step warm ramp at high lightness would be nearly uniform.

Appearance preferences are stored server-side rather than locally because accessibility preferences must be portable. A user who needs a 1.375 font scale needs it on every machine, and on a managed device where system settings are locked the InspectWP preference may be the only one available. Font scale is applied at the root so the entire `rem`-based spacing system scales proportionally — larger text with proportionally larger padding and touch targets, not larger text crammed into unchanged boxes.

The accent colour is deliberately confined to navigation indicators, focus rings, and selection states, and may never appear on a badge, an alert, or a score. The `amber` option overlaps the medium-severity hue, and an accent-coloured badge would be indistinguishable from a severity badge — which is precisely the confusion the monochrome restriction exists to prevent.

---

# 15. Related Documents

- `README.md`
- `DESIGN_SYSTEM.md`
- `ACCESSIBILITY.md`
- `COMPONENT_GUIDELINES.md`
- `STATE_MANAGEMENT.md`
- `AUTH_FLOW.md`
- `SETTINGS_PAGE.md`
- `DASHBOARD.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../00_OVERVIEW/02_ROADMAP.md`
- `../04_API/profile.md`
- `../04_API/scans.md`
- `../03_DATABASE/profiles.md`
- `../07_REPORTS/`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Theming specification |
