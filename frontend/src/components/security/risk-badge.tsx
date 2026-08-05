import { cn } from '@/lib/utils'

/**
 * RiskBadge — the scan-level risk level, from `RiskLevel`.
 *
 * DISTINCT FROM `SeverityBadge`, AND THE DISTINCTION IS THE POINT. A severity describes ONE
 * finding; a risk level describes a WHOLE SCAN. The Security Score Engine derives it from the
 * score band, not from the worst finding — `scan_sessions.md` §8 pairs scores with these
 * words directly (95 Excellent, 82 Good, 61 Needs Improvement, 34 High Risk).
 *
 * IT IS NEUTRAL, for the same reason the score is. DESIGN_SYSTEM.md §10.3: colouring a score
 * band "would imply a mapping between score bands and severity levels that does not exist".
 * A site at `high_risk` is not a "High severity finding", and rendering both in the same orange
 * would teach a user to read them as the same thing.
 *
 * `passed` IS THE ONE THAT EARNS COLOUR — it is `--resolved`, §4.6's second exception. A scan
 * that found nothing wrong is a confirmed clean result, which is the outcome the remediation
 * loop exists to reach.
 */

const RISK_LABELS: Record<string, { label: string; className: string }> = {
  passed: {
    label: 'No issues found',
    className: 'border-resolved/25 bg-resolved-bg text-resolved-fg',
  },
  excellent: { label: 'Excellent', className: 'border-border-strong text-foreground' },
  good: { label: 'Good', className: 'border-border-strong text-foreground' },
  needs_improvement: {
    label: 'Needs improvement',
    className: 'border-border-strong text-muted-foreground',
  },
  high_risk: { label: 'High risk', className: 'border-border-strong text-foreground' },
  critical_risk: { label: 'Critical risk', className: 'border-border-strong text-foreground' },
}

export function RiskBadge({
  riskLevel,
  size = 'default',
  className,
}: {
  riskLevel: string | null | undefined
  size?: 'sm' | 'default'
  className?: string
}) {
  // A scan with no risk level has not been scored. Rendering "Critical risk" for an absent
  // value would be the same false alarm as rendering a null score as zero.
  if (!riskLevel) return null

  const variant =
    RISK_LABELS[riskLevel] ?? {
      label: riskLevel.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      className: 'border-border-strong text-muted-foreground',
    }

  return (
    <span
      className={cn(
        'inline-flex items-center whitespace-nowrap rounded-sm border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-2xs' : 'px-2 py-0.5 text-xs',
        variant.className,
        className,
      )}
    >
      {variant.label}
    </span>
  )
}
