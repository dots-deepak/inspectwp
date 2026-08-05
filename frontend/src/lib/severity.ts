import {
  AlertCircle,
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Circle,
  CircleSlash,
  Info,
  Loader2,
  type LucideIcon,
} from 'lucide-react'

/**
 * The domain vocabulary — severity, status, category, grade.
 *
 * WHY THIS FILE EXISTS. docs/05_FRONTEND/README.md §3.8: "Business meaning is encoded once.
 * There is one severity badge, one findings table, one score display, one date formatter."
 * A second mapping of severity to colour is a future inconsistency between two screens.
 *
 * It is also where the OPEN-ENUM rule lives. docs/04_API/VERSIONING.md §4 permits new enum
 * members within a major version, so every lookup here falls back rather than throwing —
 * see `severityVariant`.
 */

export const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info'] as const
export type Severity = (typeof SEVERITIES)[number]

export interface SeverityVariant {
  label: string
  icon: LucideIcon
  /** Badge treatment: tinted background, matching text, hairline border. */
  className: string
  /** Solid token, for chart series and count dots. */
  solid: string
  /** Rank for sorting. Lower is more severe — the order a user should act in. */
  rank: number
}

/**
 * The severity palette — DESIGN_SYSTEM.md §4.2, with §8.3's canonical icons.
 *
 * §4.4: colour is NEVER the only signal. Every variant carries a label and an icon as well
 * as a hue, which serves users with colour vision deficiency, users on greyscale displays,
 * users in bright sunlight, and anyone reading a printed report. WCAG 1.4.1.
 */
export const SEVERITY_VARIANTS: Record<Severity, SeverityVariant> = {
  critical: {
    label: 'Critical',
    icon: AlertOctagon,
    className:
      'border-severity-critical/25 bg-severity-critical-bg text-severity-critical-fg',
    solid: 'hsl(var(--severity-critical))',
    rank: 0,
  },
  high: {
    label: 'High',
    icon: AlertTriangle,
    className: 'border-severity-high/25 bg-severity-high-bg text-severity-high-fg',
    solid: 'hsl(var(--severity-high))',
    rank: 1,
  },
  medium: {
    label: 'Medium',
    icon: AlertCircle,
    className: 'border-severity-medium/25 bg-severity-medium-bg text-severity-medium-fg',
    solid: 'hsl(var(--severity-medium))',
    rank: 2,
  },
  low: {
    label: 'Low',
    icon: Info,
    className: 'border-severity-low/25 bg-severity-low-bg text-severity-low-fg',
    solid: 'hsl(var(--severity-low))',
    rank: 3,
  },
  info: {
    label: 'Info',
    icon: Circle,
    className: 'border-severity-info/25 bg-severity-info-bg text-severity-info-fg',
    solid: 'hsl(var(--severity-info))',
    rank: 4,
  },
}

/**
 * Resolve a severity, falling back to the `info` treatment.
 *
 * DESIGN_SYSTEM.md §4.5: "A component that throws on an unknown severity would break on a
 * permitted API change. Rendering it as `critical` would be worse — inventing alarm from an
 * unknown value."
 *
 * The RAW VALUE becomes the label so an unrecognised severity is visible rather than
 * silently relabelled "Info" — a user seeing `catastrophic` in a neutral badge knows the
 * client is behind the API, which is true and actionable.
 */
export function severityVariant(severity: string): SeverityVariant {
  const known = SEVERITY_VARIANTS[severity as Severity]
  if (known) return known
  return {
    ...SEVERITY_VARIANTS.info,
    label: severity.replace(/[_-]/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
  }
}

/** Sort comparator putting the most severe first — the order a user should act in. */
export function bySeverity(a: { severity: string }, b: { severity: string }): number {
  return severityVariant(a.severity).rank - severityVariant(b.severity).rank
}

/* ── Finding lifecycle ─────────────────────────────────────────────── */

export const FINDING_STATUSES = [
  'detected',
  'acknowledged',
  'in_progress',
  'verification',
  'resolved',
  'closed',
  'false_positive',
] as const
export type FindingStatus = (typeof FINDING_STATUSES)[number]

/**
 * Status treatment — DESIGN_SYSTEM.md §10.5.
 *
 * ONLY `resolved` CARRIES COLOUR, per §4.6's second exception. §10.5: "The lifecycle is a
 * workflow, not a risk scale." Colouring `in_progress` amber would make a user reading a
 * list of statuses see a severity ramp that is not there.
 */
export const STATUS_VARIANTS: Record<
  FindingStatus,
  { label: string; className: string; icon?: LucideIcon; spin?: boolean }
> = {
  detected: { label: 'Detected', className: 'border-border-strong text-foreground' },
  acknowledged: {
    label: 'Acknowledged',
    className: 'border-transparent bg-muted text-foreground',
  },
  in_progress: {
    label: 'In progress',
    className: 'border-transparent bg-muted text-foreground',
    icon: Loader2,
  },
  verification: {
    label: 'Verifying',
    className: 'border-transparent bg-muted text-foreground',
    icon: Loader2,
    spin: true,
  },
  resolved: {
    label: 'Resolved',
    className: 'border-resolved/25 bg-resolved-bg text-resolved-fg',
    icon: CheckCircle2,
  },
  closed: { label: 'Closed', className: 'border-transparent bg-muted text-muted-foreground' },
  false_positive: {
    label: 'False positive',
    className: 'border-transparent bg-muted text-muted-foreground',
    icon: CircleSlash,
  },
}

export function statusVariant(status: string) {
  return (
    STATUS_VARIANTS[status as FindingStatus] ?? {
      label: humanise(status),
      className: 'border-border-strong text-muted-foreground',
    }
  )
}

/**
 * The four open states — docs/04_API/FILTERING_AND_SORTING.md §5.4.2.
 *
 * DEFINED FROM THE SERVER'S `is_open` FILTER, and used only for display decisions. §5.4.2:
 * "A client hardcoding four status values would silently break when a fifth open state is
 * introduced" — so any LIST of open findings is fetched with `is_open=true` rather than
 * filtered client-side against this set.
 */
const OPEN_STATUSES = new Set<string>([
  'detected',
  'acknowledged',
  'in_progress',
  'verification',
])

export function isOpenStatus(status: string): boolean {
  return OPEN_STATUSES.has(status)
}

/* ── Rule categories ───────────────────────────────────────────────── */

/**
 * The nine `RuleCategory` values, with the labels a user sees.
 *
 * The keys are the API's enum values verbatim; the labels are shortened for a card header
 * where "Http Security Headers" would wrap. The brief's eight dashboard categories are
 * these minus `files_and_directories`, which is folded into Disclosure in the UI's ordering
 * below because both report exposed content.
 */
export const CATEGORY_LABELS: Record<string, string> = {
  http_security_headers: 'Headers',
  ssl_tls: 'SSL/TLS',
  cookies: 'Cookies',
  wordpress: 'WordPress',
  information_disclosure: 'Disclosure',
  files_and_directories: 'Files',
  dns: 'DNS',
  server_configuration: 'Server',
  security_best_practices: 'Hardening',
}

/** Display order, matching the brief's dashboard list. */
export const CATEGORY_ORDER = [
  'http_security_headers',
  'ssl_tls',
  'wordpress',
  'cookies',
  'server_configuration',
  'dns',
  'information_disclosure',
  'files_and_directories',
  'security_best_practices',
] as const

export function categoryLabel(category: string): string {
  return CATEGORY_LABELS[category] ?? humanise(category)
}

/* ── Confidence ────────────────────────────────────────────────────── */

export const CONFIDENCE_STEPS: Record<string, { label: string; filled: number; hint: string }> =
  {
    high: { label: 'High', filled: 3, hint: 'Detected directly from the response' },
    medium: { label: 'Medium', filled: 2, hint: 'Inferred from a server fingerprint' },
    low: { label: 'Low', filled: 1, hint: 'Heuristic with limited evidence' },
  }

/* ── Grade ─────────────────────────────────────────────────────────── */

/**
 * The grade scale, from the Security Score Engine's eight bands.
 *
 * PRINTED WITH THE GRADE wherever a grade appears alone, because
 * docs/07_REPORTS/EXECUTIVE_REPORT.md §7.1 is right about it: "A grade without its scale is
 * uninterpretable to a first-time reader."
 *
 * The API returns this scale in its score payload, so the client prefers the server's copy
 * and falls back to this one — which keeps a band change from needing a frontend release.
 */
export const GRADE_SCALE = [
  { grade: 'A+', min: 95, max: 100, label: 'Excellent' },
  { grade: 'A', min: 90, max: 94, label: 'Strong' },
  { grade: 'B+', min: 85, max: 89, label: 'Very good' },
  { grade: 'B', min: 80, max: 84, label: 'Good' },
  { grade: 'C+', min: 70, max: 79, label: 'Fair' },
  { grade: 'C', min: 60, max: 69, label: 'Needs improvement' },
  { grade: 'D', min: 40, max: 59, label: 'Weak' },
  { grade: 'F', min: 0, max: 39, label: 'High risk' },
] as const

/* ── Verification ──────────────────────────────────────────────────── */

export const VERIFICATION_LABELS: Record<string, string> = {
  pending: 'Not verified',
  verified: 'Verified',
  failed: 'Verification failed',
  expired: 'Verification expired',
}

function humanise(value: string): string {
  return value.replace(/[_-]/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}
