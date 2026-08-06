import type { Config } from 'tailwindcss'
// A STATIC IMPORT, NOT `require()`. This file is TypeScript with ESM semantics, so
// `require` is not defined in it — the previous `plugins: [require('…')]` threw
// `ReferenceError: require is not defined` when PostCSS loaded the config, which
// surfaces as a page failing to compile rather than as a config error.
//
// The `require` form is what Tailwind's own JavaScript examples use, and it works
// in a `.js` config. It does not survive the move to `.ts`.
import animate from 'tailwindcss-animate'

/**
 * Tailwind configuration — the token names from docs/05_FRONTEND/DESIGN_SYSTEM.md.
 *
 * EVERY COLOUR IS A CSS VARIABLE REFERENCE, never a literal. That is what makes theming
 * work: `bg-card` resolves through `--card`, which `.dark` overrides, so no component
 * needs a `dark:` variant for its surface. A component written with `bg-white` would be
 * invisible in dark mode and there would be no single place to fix it.
 *
 * The `<alpha-value>` placeholder is what lets `bg-severity-critical/10` work — Tailwind
 * substitutes the opacity into the HSL triplet. §4.1 chose channel triplets for exactly
 * this.
 */
const config: Config = {
  darkMode: ['class'],
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    container: {
      center: true,
      padding: '1.5rem',
      // 1440px — DESIGN_SYSTEM.md §6.3: "Wider rows become hard to track across."
      screens: { '2xl': '1440px' },
    },
    extend: {
      // RESPONSIVE_DESIGN.md §3. `xl` (1280px) is the primary target; `lg` is desktop entry.
      screens: {
        sm: '640px',
        md: '768px',
        lg: '1024px',
        xl: '1280px',
        '2xl': '1536px',
      },
      colors: {
        background: 'hsl(var(--background) / <alpha-value>)',
        foreground: 'hsl(var(--foreground) / <alpha-value>)',
        subtle: 'hsl(var(--subtle) / <alpha-value>)',
        border: 'hsl(var(--border) / <alpha-value>)',
        'border-strong': 'hsl(var(--border-strong) / <alpha-value>)',
        input: 'hsl(var(--input) / <alpha-value>)',
        ring: 'hsl(var(--ring) / <alpha-value>)',
        card: {
          DEFAULT: 'hsl(var(--card) / <alpha-value>)',
          foreground: 'hsl(var(--card-foreground) / <alpha-value>)',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover) / <alpha-value>)',
          foreground: 'hsl(var(--popover-foreground) / <alpha-value>)',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted) / <alpha-value>)',
          foreground: 'hsl(var(--muted-foreground) / <alpha-value>)',
        },
        primary: {
          DEFAULT: 'hsl(var(--primary) / <alpha-value>)',
          foreground: 'hsl(var(--primary-foreground) / <alpha-value>)',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary) / <alpha-value>)',
          foreground: 'hsl(var(--secondary-foreground) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent) / <alpha-value>)',
          foreground: 'hsl(var(--accent-foreground) / <alpha-value>)',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive) / <alpha-value>)',
          foreground: 'hsl(var(--destructive-foreground) / <alpha-value>)',
        },
        // The severity palette — §4.2. The ONLY semantic colour in the system.
        severity: {
          critical: 'hsl(var(--severity-critical) / <alpha-value>)',
          'critical-bg': 'hsl(var(--severity-critical-bg) / <alpha-value>)',
          'critical-fg': 'hsl(var(--severity-critical-fg) / <alpha-value>)',
          high: 'hsl(var(--severity-high) / <alpha-value>)',
          'high-bg': 'hsl(var(--severity-high-bg) / <alpha-value>)',
          'high-fg': 'hsl(var(--severity-high-fg) / <alpha-value>)',
          medium: 'hsl(var(--severity-medium) / <alpha-value>)',
          'medium-bg': 'hsl(var(--severity-medium-bg) / <alpha-value>)',
          'medium-fg': 'hsl(var(--severity-medium-fg) / <alpha-value>)',
          low: 'hsl(var(--severity-low) / <alpha-value>)',
          'low-bg': 'hsl(var(--severity-low-bg) / <alpha-value>)',
          'low-fg': 'hsl(var(--severity-low-fg) / <alpha-value>)',
          info: 'hsl(var(--severity-info) / <alpha-value>)',
          'info-bg': 'hsl(var(--severity-info-bg) / <alpha-value>)',
          'info-fg': 'hsl(var(--severity-info-fg) / <alpha-value>)',
        },
        // §4.6's second exception: confirmed resolution deserves to be legible.
        resolved: {
          DEFAULT: 'hsl(var(--resolved) / <alpha-value>)',
          bg: 'hsl(var(--resolved-bg) / <alpha-value>)',
          fg: 'hsl(var(--resolved-fg) / <alpha-value>)',
        },
      },
      borderRadius: {
        // §7.1
        sm: '4px',
        md: '6px',
        lg: '8px',
        xl: '12px',
      },
      fontFamily: {
        sans: ['var(--font-sans)', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['var(--font-mono)', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      fontSize: {
        // §5.2. `2xs` exists for table meta and timestamps, which 12px overwhelms.
        '2xs': ['11px', { lineHeight: '16px', fontWeight: '500' }],
        xs: ['12px', { lineHeight: '16px' }],
        sm: ['14px', { lineHeight: '20px' }],
        base: ['16px', { lineHeight: '24px' }],
        lg: ['18px', { lineHeight: '28px' }],
        xl: ['20px', { lineHeight: '28px' }],
        '2xl': ['24px', { lineHeight: '32px' }],
        '3xl': ['30px', { lineHeight: '36px' }],
        '5xl': ['48px', { lineHeight: '1' }],
      },
      boxShadow: {
        // §7.3: a shadow means "this floats above the page and will go away". Cards,
        // tables and panels never carry one, so a shadow reliably indicates overlay.
        sm: '0 1px 2px 0 rgb(0 0 0 / 0.05)',
        md: '0 4px 12px -2px rgb(0 0 0 / 0.08), 0 2px 4px -2px rgb(0 0 0 / 0.06)',
        lg: '0 12px 32px -8px rgb(0 0 0 / 0.12), 0 4px 8px -4px rgb(0 0 0 / 0.08)',
      },
      transitionDuration: {
        // §11.1. Nothing animates longer than 240ms: "animation on a data-dense dashboard
        // delays information rather than presenting it."
        fast: '120ms',
        DEFAULT: '180ms',
        slow: '240ms',
      },
      keyframes: {
        'collapsible-down': {
          from: { height: '0' },
          to: { height: 'var(--radix-collapsible-content-height)' },
        },
        'collapsible-up': {
          from: { height: 'var(--radix-collapsible-content-height)' },
          to: { height: '0' },
        },
      },
      animation: {
        'collapsible-down': 'collapsible-down 180ms ease-out',
        'collapsible-up': 'collapsible-up 180ms ease-out',
      },
    },
  },
  plugins: [animate],
}

export default config
