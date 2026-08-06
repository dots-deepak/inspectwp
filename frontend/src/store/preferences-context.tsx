'use client'

import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { Profile, ProfilePatch } from '@/types/api'

/**
 * Display preferences — docs/03_DATABASE/profiles.md §4, docs/05_FRONTEND/THEMING.md §7.
 *
 * WHY THESE ARE CONTEXT AND NOT PROPS. DESIGN_SYSTEM.md §6.2: "Density is read from Context
 * rather than passed down, so a single preference change re-renders every table
 * consistently." Threading `density` through forty components would guarantee that one of
 * them is missed, and the symptom is one card that ignores the setting.
 *
 * THE DEFAULTS MATTER BEFORE THE PROFILE LOADS. A user who has set `spacious` sees
 * `comfortable` for one request, which is a small flicker. A user who has set `reduced_motion`
 * seeing animation for one request is a worse failure, so the CSS `prefers-reduced-motion`
 * media query in `globals.css` covers that case independently — DESIGN_SYSTEM.md §11.2
 * honours it "twice" for exactly this reason.
 */

export type Density = 'compact' | 'comfortable' | 'spacious'

interface Preferences {
  density: Density
  highContrast: boolean
  reducedMotion: boolean
  fontScale: number
  /** Adopt a whole profile — used once, when the session bootstraps. */
  apply: (profile: Profile | null | undefined) => void
  /**
   * Echo a pending `PATCH /profile` body locally, before the server confirms it.
   *
   * SEPARATE FROM `apply` BECAUSE A PATCH IS NOT A PROFILE. The settings page
   * changes one field at a time and wants the interface to respond on click
   * rather than on round-trip. The previous version reused `apply` with a
   * `{...patch} as Profile` cast — which compiled, and would have read
   * `undefined` out of five groups that were not in the patch the moment the type
   * became accurate.
   */
  applyPatch: (patch: ProfilePatch) => void
}

const PreferencesContext = createContext<Preferences | null>(null)

export function PreferencesProvider({ children }: { children: React.ReactNode }) {
  const [density, setDensity] = useState<Density>('comfortable')
  const [highContrast, setHighContrast] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(false)
  const [fontScale, setFontScale] = useState(1)

  /**
   * Preferences reach the DOM as attributes and a custom property, not as classes on every
   * element. `tokens.css` keys `[data-contrast='high']` off the root, and `globals.css`
   * scales `font-size` from `--font-scale` — so one attribute change restyles the whole
   * application without a re-render.
   */
  useEffect(() => {
    const root = document.documentElement
    root.dataset.contrast = highContrast ? 'high' : 'normal'
    root.dataset.reducedMotion = reducedMotion ? 'true' : 'false'
    root.style.setProperty('--font-scale', String(fontScale))
  }, [highContrast, reducedMotion, fontScale])

  const value = useMemo<Preferences>(
    () => ({
      density,
      highContrast,
      reducedMotion,
      fontScale,
      // No per-field guards. `profile.md` §269 guarantees every group and every
      // field is present, and `Profile` now types it that way — so a missing
      // group is a server defect to surface, not a case to paper over. The only
      // check left is the one the server cannot make: whether the request
      // resolved at all.
      apply: (profile) => {
        if (!profile) return
        setDensity(profile.appearance.table_density)
        setHighContrast(profile.accessibility.high_contrast)
        setReducedMotion(profile.accessibility.reduced_motion)
        setFontScale(profile.accessibility.font_scale)
      },

      // Only what the patch actually contains. `!== undefined` rather than a
      // truthiness check, because `false` and `0` are legitimate values here —
      // `if (patch.accessibility?.high_contrast)` would make turning high
      // contrast OFF do nothing at all.
      applyPatch: (patch) => {
        if (patch.appearance?.table_density !== undefined) {
          setDensity(patch.appearance.table_density)
        }
        if (patch.accessibility?.high_contrast !== undefined) {
          setHighContrast(patch.accessibility.high_contrast)
        }
        if (patch.accessibility?.reduced_motion !== undefined) {
          setReducedMotion(patch.accessibility.reduced_motion)
        }
        if (patch.accessibility?.font_scale !== undefined) {
          setFontScale(patch.accessibility.font_scale)
        }
      },
    }),
    [density, highContrast, reducedMotion, fontScale],
  )

  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>
}

export function usePreferences(): Preferences {
  const context = useContext(PreferencesContext)
  if (!context) throw new Error('usePreferences must be used inside <PreferencesProvider>')
  return context
}

/** Density tokens — DESIGN_SYSTEM.md §6.2, mapped to concrete classes. */
export const DENSITY: Record<Density, { card: string; row: string; gap: string }> = {
  compact: { card: 'p-4', row: 'py-2 px-3', gap: 'gap-3' },
  comfortable: { card: 'p-6', row: 'py-3 px-4', gap: 'gap-4' },
  spacious: { card: 'p-8', row: 'py-4 px-5', gap: 'gap-6' },
}
