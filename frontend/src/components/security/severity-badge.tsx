import { cn } from '@/lib/utils'
import { severityVariant } from '@/lib/severity'

/**
 * SeverityBadge — docs/05_FRONTEND/DESIGN_SYSTEM.md §10.1.
 *
 * THE MOST IMPORTANT COMPONENT IN THE APPLICATION, because it is the only one permitted to
 * carry colour and therefore the only one a user learns to read at a glance.
 *
 * IT ALWAYS RENDERS THREE SIGNALS: an icon, a label, and a hue. §4.4 forbids colour alone —
 *
 *     ❌  <span className="size-2 rounded-full bg-severity-critical" />
 *     ✅  <SeverityBadge severity="critical" />
 *
 * — and §4.4 explains that this is WCAG 1.4.1 but also serves "users on greyscale displays, in
 * bright sunlight, and reading a printed report". There is no prop to turn the label off,
 * deliberately: an API that permits the inaccessible rendering will eventually be used that
 * way.
 *
 * AN UNKNOWN SEVERITY RENDERS NEUTRALLY WITH ITS RAW VALUE. `severityVariant` handles it —
 * §4.5: "A component that throws on an unknown severity would break on a permitted API
 * change. Rendering it as `critical` would be worse — inventing alarm from an unknown value."
 */
export function SeverityBadge({
  severity,
  size = 'default',
  className,
}: {
  severity: string
  size?: 'sm' | 'default'
  className?: string
}) {
  const variant = severityVariant(severity)
  const Icon = variant.icon

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm border font-medium',
        size === 'sm' ? 'px-1.5 py-0.5 text-2xs' : 'px-2 py-0.5 text-xs',
        variant.className,
        className,
      )}
    >
      <Icon className="size-3 shrink-0" aria-hidden="true" />
      {variant.label}
    </span>
  )
}

/**
 * A severity count — the dashboard's risk breakdown cell.
 *
 * DASHBOARD.md §6.3 fixes the order at critical → info regardless of size: "Severity order,
 * not size order." A breakdown sorted by count puts whatever happens to be most numerous
 * first, and a user scanning for criticals has to read the labels every time instead of
 * looking at the same position.
 *
 * The count is `tabular` so a column of them aligns — DESIGN_SYSTEM.md §5.5.
 */
export function SeverityCount({
  severity,
  count,
  onClick,
  className,
}: {
  severity: string
  count: number
  /** DASHBOARD.md §6.5 — clicking a severity filters the findings list by it. */
  onClick?: () => void
  className?: string
}) {
  const variant = severityVariant(severity)
  const Icon = variant.icon

  const content = (
    <>
      <Icon
        className="size-3.5 shrink-0"
        style={{ color: variant.solid }}
        aria-hidden="true"
      />
      <span className="tabular text-lg font-semibold leading-none">{count}</span>
      <span className="text-2xs text-muted-foreground">{variant.label}</span>
    </>
  )

  const shell = cn('flex flex-col items-start gap-1 rounded-md px-2 py-1.5 text-left', className)

  if (!onClick) return <div className={shell}>{content}</div>

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        shell,
        'transition-colors duration-fast hover:bg-accent',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
      )}
      aria-label={`${count} ${variant.label.toLowerCase()} findings. Filter by ${variant.label.toLowerCase()}.`}
    >
      {content}
    </button>
  )
}
