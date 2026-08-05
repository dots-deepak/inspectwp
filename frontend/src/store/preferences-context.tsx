'use client'

import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { Profile } from '@/types/api'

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
  apply: (profile: Profile | null | undefined) => void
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
      apply: (profile) => {
        if (!profile) return
        if (profile.table_density) setDensity(profile.table_density)
        if (typeof profile.high_contrast === 'boolean') setHighContrast(profile.high_contrast)
        if (typeof profile.reduced_motion === 'boolean') setReducedMotion(profile.reduced_motion)
        if (typeof profile.font_scale === 'number') setFontScale(profile.font_scale)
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
