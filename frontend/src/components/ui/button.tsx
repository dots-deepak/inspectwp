'use client'

import { Slot } from '@radix-ui/react-slot'
import { cva, type VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import { forwardRef } from 'react'
import { cn } from '@/lib/utils'

/**
 * Button — docs/05_FRONTEND/DESIGN_SYSTEM.md §9.1.
 *
 * THE PRIMARY BUTTON IS DARK NEUTRAL, NOT BLUE. §9.1: "A blue primary button would be the
 * largest colour on most screens, competing directly with severity badges." This is the most
 * visible consequence of the monochrome rule, and the thing that makes the product look
 * unlike most SaaS.
 *
 * `destructive` IS ONE OF ONLY TWO PERMITTED COLOUR EXCEPTIONS (§4.6): "A delete button that
 * looks like a save button is a hazard. This is risk communication of a different kind."
 *
 * THE LOADING STATE PRESERVES WIDTH. §9.1 requires the layout not to shift while a mutation
 * runs. The label stays mounted and the spinner is inserted before it, so a button does not
 * resize mid-click and move whatever sits beside it.
 */
const buttonVariants = cva(
  cn(
    'inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md',
    'text-sm font-medium transition-colors duration-fast',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
    'focus-visible:ring-offset-2 focus-visible:ring-offset-background',
    'disabled:pointer-events-none disabled:opacity-50',
    '[&_svg]:size-4 [&_svg]:shrink-0',
  ),
  {
    variants: {
      variant: {
        default: 'bg-primary text-primary-foreground hover:bg-primary/90',
        secondary: 'bg-secondary text-secondary-foreground hover:bg-secondary/80',
        outline:
          'border border-input bg-transparent hover:bg-accent hover:text-accent-foreground',
        ghost: 'hover:bg-accent hover:text-accent-foreground',
        link: 'text-foreground underline underline-offset-4 hover:no-underline',
        destructive: 'bg-destructive text-destructive-foreground hover:bg-destructive/90',
      },
      size: {
        // §9.1's height table. `lg` is 44px because that is WCAG 2.5.5's touch minimum, so a
        // primary action on a phone is always at least a comfortable target.
        sm: 'h-8 px-3 text-xs',
        default: 'h-9 px-4',
        lg: 'h-11 px-6',
        icon: 'size-9',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean
  loading?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild, loading, children, disabled, ...props }, ref) => {
    const Component = asChild ? Slot : 'button'
    return (
      <Component
        ref={ref}
        className={cn(buttonVariants({ variant, size }), className)}
        disabled={disabled ?? loading}
        // A screen reader is told the control is busy, not merely disabled — a disabled
        // button with no explanation is indistinguishable from a broken one.
        aria-busy={loading || undefined}
        {...props}
      >
        {loading ? <Loader2 className="motion-always animate-spin" aria-hidden="true" /> : null}
        {children}
      </Component>
    )
  },
)
Button.displayName = 'Button'

export { buttonVariants }
