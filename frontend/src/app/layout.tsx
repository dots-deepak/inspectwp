import type { Metadata } from 'next'
import { ExtensionAttributeCleanup } from './extension-attribute-cleanup'
import { mono, sans } from '@/lib/fonts'
import { Providers } from '@/providers'
import '@/styles/globals.css'

/**
 * Root layout.
 *
 * `suppressHydrationWarning` ON `<html>` IS REQUIRED, NOT INCIDENTAL. `next-themes` writes the
 * theme class onto `<html>` before React hydrates, so the server-rendered markup and the
 * client's first pass differ by that one attribute. Without the suppression React logs a
 * hydration error on every load; with it, a dark-mode user does not see a white flash.
 *
 * THE FONT VARIABLES ARE ON `<html>`, not on `<body>`, so a portal rendered outside the body's
 * subtree — a Radix dialog, a tooltip — still resolves `--font-sans`. A portal that lost the
 * font would render the one part of the UI a user is currently looking at in Times New Roman.
 *
 * `<ExtensionAttributeCleanup />` IS LAST IN `<body>` AND HAS TO BE. It removes attributes that
 * browser extensions write into the markup before hydration — Bitdefender's `bis_skin_checked`
 * being the one that prompted it. That suppression is deliberately NARROW: a genuine hydration
 * mismatch produces the same console error, and hiding ours along with theirs would cost more
 * than the noise it removes.
 */
export const metadata: Metadata = {
  // ROUTING.md §670's title pattern: page, then context, then product.
  title: { default: 'InspectWP', template: '%s · InspectWP' },
  description: 'Passive WordPress security auditing with evidence for every finding.',
  robots: { index: false, follow: false },
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${sans.variable} ${mono.variable}`}>
      <body>
        <Providers>{children}</Providers>
        {/* LAST, and that position is the whole mechanism — it must run after the
         * DOM is parsed and before React hydrates. See the component for why
         * `suppressHydrationWarning` cannot solve this and why nothing broader
         * should be suppressed. */}
        <ExtensionAttributeCleanup />
      </body>
    </html>
  )
}
