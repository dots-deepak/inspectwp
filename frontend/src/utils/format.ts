/**
 * Formatting — one implementation of each, per README.md §3.8.
 *
 * THE MOST IMPORTANT FUNCTION HERE IS `formatScore`. README.md §3.6 and DESIGN_SYSTEM.md
 * §10.2 both say the same thing, and §14 calls it "the single most consequential component
 * rule": a `null` score renders as "Not yet scanned", never as `0`.
 *
 * "A newly onboarded website displaying '0' beside a red grade tells the user their site is
 * catastrophically insecure when in fact nothing has been measured. In a product whose value
 * rests on not exaggerating findings, that is the worst possible first impression."
 *
 * It is a one-line omission away at all times, which is why it lives in a shared function
 * rather than in each component's JSX.
 */

export const NOT_SCANNED = 'Not yet scanned'
export const NOT_MEASURED = 'Not measured'

/** A score, or the honest absence of one. NEVER `0` for `null`. */
export function formatScore(score: number | null | undefined): string {
  return score === null || score === undefined ? NOT_SCANNED : String(score)
}

/** A count. Zero IS a real count here — "0 open findings" is a result, not an absence. */
export function formatCount(count: number | null | undefined): string {
  return count === null || count === undefined ? '—' : new Intl.NumberFormat().format(count)
}

/**
 * A signed delta, for trends. `+4`, `−3`, `0`.
 *
 * Uses U+2212 MINUS rather than a hyphen: at 11px a hyphen-minus is barely visible against a
 * digit, and a score that fell reads as a score that rose.
 */
export function formatDelta(delta: number | null | undefined): string | null {
  if (delta === null || delta === undefined) return null
  if (delta === 0) return '0'
  return delta > 0 ? `+${delta}` : `−${Math.abs(delta)}`
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return '—'
  return `${value.toFixed(digits)}%`
}

/**
 * An absolute date and time.
 *
 * Locale and time zone come from the browser rather than being hard-coded. THEMING.md §7
 * routes formats through the profile once it is loaded; until then the browser's own
 * settings are a better guess than a fixed `en-US`.
 */
export function formatDateTime(value: string | Date | null | undefined): string {
  const date = toDate(value)
  if (!date) return '—'
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

export function formatDate(value: string | Date | null | undefined): string {
  const date = toDate(value)
  if (!date) return '—'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

/**
 * A relative time — "2h ago", "3d ago".
 *
 * The dashboard's recent-scan list reads better relative than absolute: a user checking
 * whether a scan is current cares that it was two hours ago, not that it was 14:32. The
 * absolute value goes in a `title` attribute so it is still available on hover, which
 * ACCESSIBILITY.md requires of any abbreviated content.
 */
export function formatRelative(value: string | Date | null | undefined): string {
  const date = toDate(value)
  if (!date) return '—'

  const seconds = Math.round((date.getTime() - Date.now()) / 1000)
  const absolute = Math.abs(seconds)

  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ['second', 60],
    ['minute', 3600],
    ['hour', 86_400],
    ['day', 604_800],
    ['week', 2_629_800],
    ['month', 31_557_600],
  ]

  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto', style: 'narrow' })
  let divisor = 1
  for (const [unit, limit] of units) {
    if (absolute < limit) return formatter.format(Math.round(seconds / divisor), unit)
    divisor = limit
  }
  return formatter.format(Math.round(seconds / 31_557_600), 'year')
}

/** Seconds as a duration — "28.4s", "2m 14s". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}m ${Math.round(seconds % 60)}s`
}

/**
 * A host, for display where a full URL would wrap.
 *
 * The full URL always remains available — a truncated URL in a security finding is a value
 * the user may need to copy, and `finding_instances.md` §10 requires evidence be
 * reproducible.
 */
export function hostOf(url: string | null | undefined): string {
  if (!url) return '—'
  try {
    return new URL(url).host
  } catch {
    return url
  }
}

function toDate(value: string | Date | null | undefined): Date | null {
  if (!value) return null
  const date = value instanceof Date ? value : new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}
