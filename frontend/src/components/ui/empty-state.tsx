import type { LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * Empty state.
 *
 * WHY THIS IS A COMPONENT AND NOT A `<p>Nothing here</p>` AT EACH CALL SITE. An empty state
 * has to distinguish three situations that look identical and mean opposite things:
 *
 *   nothing exists yet        →  offer the action that creates the first one
 *   nothing matches a filter →  offer to clear the filter
 *   nothing is wrong         →  say so, and do NOT offer an action
 *
 * The third is the one a security product gets wrong. DASHBOARD.md §6.6 covers zero open
 * findings, and the right treatment is a plain statement — not an illustration, not a
 * celebration, and certainly not a call to action. A user with a clean site does not need
 * encouraging; they need confirmation that the check ran.
 *
 * DESIGN_SYSTEM.md §8.2 sizes the empty-state icon at 24–32px and keeps it neutral: an empty
 * state is not a severity.
 */
export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
  compact,
}: {
  icon?: LucideIcon
  title: string
  description?: string
  action?: React.ReactNode
  className?: string
  /** For an empty state inside a card, where a full-height block would be absurd. */
  compact?: boolean
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center text-center',
        compact ? 'gap-2 py-8' : 'gap-3 py-16',
        className,
      )}
    >
      {Icon ? (
        <Icon
          className={cn('text-muted-foreground', compact ? 'size-5' : 'size-8')}
          strokeWidth={1.5}
          aria-hidden="true"
        />
      ) : null}
      <p className={cn('font-medium', compact ? 'text-sm' : 'text-base')}>{title}</p>
      {description ? (
        <p className="max-w-sm text-xs leading-relaxed text-muted-foreground">{description}</p>
      ) : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  )
}
