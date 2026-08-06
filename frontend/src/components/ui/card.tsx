import { forwardRef } from 'react'
import { cn } from '@/lib/utils'

/**
 * Card — docs/05_FRONTEND/DESIGN_SYSTEM.md §9.2.
 *
 * A BORDERED RECTANGLE, NOT A FLOATING PANEL. §7.2: "InspectWP separates surfaces with
 * hairline borders rather than shadows... This is the visual language of GitHub, Linear,
 * Vercel — and it holds up better in dark mode, where shadows read as murk rather than
 * elevation."
 *
 * §7.3 makes the corollary a rule: a shadow means "this floats above the page and will go
 * away". Cards never carry one, so a shadow reliably indicates a transient overlay.
 *
 * CARDS DO NOT NEST. §9.2: "a card inside a card produces double borders and ambiguous
 * hierarchy. Use a bordered section instead." `CardSection` is that section.
 */
export const Card = forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn('rounded-lg border bg-card text-card-foreground', className)}
      {...props}
    />
  ),
)
Card.displayName = 'Card'

export const CardHeader = forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn('flex flex-col gap-1 p-6 pb-4', className)} {...props} />
  ),
)
CardHeader.displayName = 'CardHeader'

/**
 * A card title is an `h3` by default.
 *
 * ACCESSIBILITY.md requires a coherent heading outline: a page is `h1`, its sections `h2`,
 * cards within them `h3`. Rendering a card title as a `div` — which looks identical — removes
 * it from the screen-reader heading list, and a user navigating by heading loses the ability
 * to skim the page. `as` exists so a card that IS a page section can be an `h2`.
 */
export function CardTitle({
  className,
  as = 'h3',
  ...props
}: React.HTMLAttributes<HTMLHeadingElement> & { as?: 'h1' | 'h2' | 'h3' | 'h4' }) {
  const merged = { className: cn('text-lg font-medium leading-tight', className), ...props }
  // An explicit switch rather than a dynamic tag: a polymorphic component with a forwarded ref
  // does not narrow under `strict`, and the cast that would silence it is the kind that hides a
  // real mismatch later. Three branches cost nothing.
  // `h1` is for a card that IS the page — the error and not-found screens, where the card
  // carries the only heading there is. Omitting it forced those pages to either mislabel
  // their heading as an `h2` or stop using the component.
  if (as === 'h1') return <h1 {...merged} />
  if (as === 'h2') return <h2 {...merged} />
  if (as === 'h4') return <h4 {...merged} />
  return <h3 {...merged} />
}

export const CardDescription = forwardRef<
  HTMLParagraphElement,
  React.HTMLAttributes<HTMLParagraphElement>
>(({ className, ...props }, ref) => (
  <p ref={ref} className={cn('text-xs text-muted-foreground', className)} {...props} />
))
CardDescription.displayName = 'CardDescription'

export const CardContent = forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn('p-6 pt-0', className)} {...props} />
  ),
)
CardContent.displayName = 'CardContent'

export const CardFooter = forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn('flex items-center gap-2 border-t px-6 py-4', className)}
      {...props}
    />
  ),
)
CardFooter.displayName = 'CardFooter'

/** The alternative to nesting a card — §9.2. A bordered region inside one card. */
export const CardSection = forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(
  ({ className, ...props }, ref) => (
    <div ref={ref} className={cn('rounded-md border bg-subtle p-4', className)} {...props} />
  ),
)
CardSection.displayName = 'CardSection'
