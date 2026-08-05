'use client'

import { AuthProvider } from '@/store/auth-context'
import { PreferencesProvider } from '@/store/preferences-context'
import { QueryProvider } from './query-provider'
import { ThemeProvider } from './theme-provider'

/**
 * Provider composition — docs/05_FRONTEND/README.md §5 and ARCHITECTURE.md §10.
 *
 * WHY `providers/` IS SEPARATE FROM `store/`. README.md §5: "`store/` holds the Context
 * definitions — the state shape, the reducer, the hook. `providers/` holds their
 * composition... Separating definition from composition keeps the root layout readable and
 * prevents a circular import between a provider and the feature that consumes it."
 *
 * THE ORDER IS NOT ARBITRARY:
 *
 *   ThemeProvider      outermost — it writes a class on <html> before paint, so a
 *                      dark-mode user does not see a white flash
 *   QueryProvider      next — AuthProvider's sign-in invalidates queries
 *   PreferencesProvider next — it must exist before any component reads density
 *   AuthProvider       innermost — it uses the router and may redirect, which needs the
 *                      others already mounted
 */
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider>
      <QueryProvider>
        <PreferencesProvider>
          <AuthProvider>{children}</AuthProvider>
        </PreferencesProvider>
      </QueryProvider>
    </ThemeProvider>
  )
}
