'use client'

import { ThemeProvider as NextThemes } from 'next-themes'

/**
 * Theme — docs/05_FRONTEND/THEMING.md.
 *
 * `attribute="class"` puts `.dark` on `<html>`, which is what the token overrides in
 * `styles/tokens.css` key off. `defaultTheme="system"` respects the operating system until
 * the user chooses; THEMING.md §7 then lets the profile preference take over, so a choice
 * follows the user across devices rather than living in one browser.
 *
 * `disableTransitionOnChange` prevents every colour on the page animating during a theme
 * switch. DESIGN_SYSTEM.md §11.1 caps motion at 240ms for information density, and a
 * full-page cross-fade is the opposite of that.
 */
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  return (
    <NextThemes attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      {children}
    </NextThemes>
  )
}
