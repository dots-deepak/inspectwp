import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

/**
 * Badge — docs/05_FRONTEND/DESIGN_SYSTEM.md §9.3.
 *
 * NEUTRAL IS THE DEFAULT. §9.3: "A badge is coloured only when it carries severity or an
 * enumerated outcome from §4.6." A category badge, a platform badge, a version badge and a
 * rule id are all grey — which is precisely what leaves the severity badge beside them
 * legible.
 *
 * THERE IS DELIBERATELY NO `severity` VARIANT HERE. Severity has its own component, because
 * §4.4 requires it to carry an icon and a label as well as a colour. A variant on a generic
 * badge would let a caller render the colour alone, which is the WCAG 1.4.1 failure the
 * design system spends a section preventing.
 */
const badgeVariants = cva(
  cn(
    'inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm border font-medium',
    '[&_svg]:size-3 [&_svg]:shrink-0',
  ),
  {
    variants: {
      variant: {
        default: 'border-transparent bg-muted text-foreground',
        outline: 'border-border-strong text-muted-foreground',
        // §4.6's second exception — confirmed resolution deserves to be legible.
        resolved: 'border-resolved/25 bg-resolved-bg text-resolved-fg',
        // Archived, failed, suspended. Neutral: a failed scan is not a security risk.
        muted: 'border-transparent bg-muted text-muted-foreground',
      },
      size: {
        default: 'px-2 py-0.5 text-xs',
        sm: 'px-1.5 py-0.5 text-2xs',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, size, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant, size }), className)} {...props} />
}

export { badgeVariants }
