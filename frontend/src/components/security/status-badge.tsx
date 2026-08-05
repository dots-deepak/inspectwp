import { cn } from '@/lib/utils'
import { statusVariant } from '@/lib/severity'

/**
 * StatusBadge — docs/05_FRONTEND/DESIGN_SYSTEM.md §10.5.
 *
 * ONLY `resolved` CARRIES COLOUR. §10.5: "The lifecycle is a workflow, not a risk scale." A
 * user reading a column of statuses must not see a severity ramp that is not there — an
 * `in_progress` finding is not more dangerous than a `detected` one, it is further along.
 *
 * §4.6 permits the one exception because "the remediation loop ends in confirmation, and
 * confirmation deserves to be legible". A user who fixed something should be able to see that
 * they did.
 */
export function StatusBadge({
  status,
  size = 'default',
  className,
}: {
  status: string
  size?: 'sm' | 'default'
  className?: string
}) {
  const variant = statusVariant(status)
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
      {Icon ? (
        <Icon
          className={cn(
            'size-3 shrink-0',
            // The verification spinner keeps moving under reduced motion — §11.2's one
            // exception — because a frozen spinner reads as a hung application.
            variant.spin && 'motion-always animate-spin',
          )}
          aria-hidden="true"
        />
      ) : null}
      {variant.label}
    </span>
  )
}
