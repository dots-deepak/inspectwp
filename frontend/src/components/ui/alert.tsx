import { cva, type VariantProps } from 'class-variance-authority'
import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * Alert — docs/05_FRONTEND/DESIGN_SYSTEM.md §9.4.
 *
 * USED SPARINGLY, AND THE DOCUMENT SAYS WHY. §9.4: "`00_PROJECT_VISION.md` §9 calls for
 * minimal distraction, and a page with three stacked alerts has none of the user's attention
 * left for its content."
 *
 * `warning` BORROWS THE MEDIUM-SEVERITY TONE AND `destructive` THE CRITICAL TONE, rather than
 * introducing new hues. That keeps the palette closed: a user who has learned amber means
 * "improvement recommended" reads an amber alert the same way, and no sixth colour arrives to
 * dilute the five that mean something.
 *
 * `success` IS THE RESOLVED TONE, and it is for VERIFICATION SUCCEEDING — not for an ordinary
 * save. §4.6: "Success toasts for ordinary saves are neutral." Colouring every save green
 * would spend the resolved colour on something that carries no security meaning.
 */
const alertVariants = cva(
  'relative flex w-full gap-3 rounded-lg border p-4 text-sm [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:mt-0.5',
  {
    variants: {
      variant: {
        default: 'border-border bg-subtle text-foreground',
        warning: 'border-severity-medium/25 bg-severity-medium-bg text-severity-medium-fg',
        destructive:
          'border-severity-critical/25 bg-severity-critical-bg text-severity-critical-fg',
        success: 'border-resolved/25 bg-resolved-bg text-resolved-fg',
      },
    },
    defaultVariants: { variant: 'default' },
  },
)

const ICONS = {
  default: Info,
  warning: AlertTriangle,
  destructive: ShieldAlert,
  success: CheckCircle2,
} as const

export interface AlertProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof alertVariants> {
  /** Pass `false` to omit the icon where the surrounding layout already carries one. */
  icon?: boolean
}

export function Alert({ className, variant = 'default', icon = true, children, ...props }: AlertProps) {
  const Icon = ICONS[variant ?? 'default']
  return (
    <div
      // `role="alert"` is deliberately NOT the default. It interrupts a screen reader
      // immediately, which is right for a scan failure and wrong for a standing notice that
      // a website needs verifying — that one should be read in document order. A caller that
      // needs the interruption passes `role="alert"` explicitly.
      className={cn(alertVariants({ variant }), className)}
      {...props}
    >
      {icon ? <Icon aria-hidden="true" /> : null}
      <div className="flex min-w-0 flex-col gap-1">{children}</div>
    </div>
  )
}

export function AlertTitle({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn('font-medium leading-tight', className)} {...props} />
}

export function AlertDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn('text-xs opacity-90', className)} {...props} />
}
