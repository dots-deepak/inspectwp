import { Inter, JetBrains_Mono } from 'next/font/google'

/**
 * Typefaces — docs/05_FRONTEND/DESIGN_SYSTEM.md §5.1.
 *
 * `next/font` self-hosts and inlines the font CSS, which removes a third-party request and
 * the layout shift that comes with it. PERFORMANCE.md §5 covers the impact.
 *
 * JetBrains Mono is not decoration: §5.4 uses monospace for content that must be reproduced
 * exactly — header names, rule ids, URLs, evidence — because "the difference between
 * SAMEORIGIN and sameorigin matters when a user is copying a header value".
 */
export const sans = Inter({
  subsets: ['latin'],
  variable: '--font-sans',
  display: 'swap',
})

export const mono = JetBrains_Mono({
  subsets: ['latin'],
  variable: '--font-mono',
  display: 'swap',
})
