import { cn } from '@/lib/utils'

/**
 * Skeleton — docs/05_FRONTEND/ERROR_BOUNDARIES.md and PERFORMANCE.md.
 *
 * A SKELETON MATCHES THE SHAPE OF WHAT IS LOADING. A single grey block that becomes a
 * three-column card layout produces a visible jump; a skeleton with the same geometry does
 * not. That is the whole reason to prefer one over a spinner for content that has a known
 * shape.
 *
 * IT IS ANNOUNCED ONCE, NOT PER ELEMENT. A card skeleton made of nine `Skeleton` elements
 * would have a screen reader announce "loading" nine times. The wrappers below carry a single
 * `role="status"` with an accessible label, and the individual bars are `aria-hidden` — which
 * is what ACCESSIBILITY.md means by managing the loading announcement rather than emitting
 * it.
 */
export function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden="true"
      className={cn('animate-pulse rounded-md bg-muted', className)}
      {...props}
    />
  )
}

/** A loading region. One announcement for the whole thing. */
export function SkeletonRegion({
  label,
  className,
  children,
}: {
  label: string
  className?: string
  children: React.ReactNode
}) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={className}>
      <span className="sr-only">{label}</span>
      {children}
    </div>
  )
}

/** The shape of a metric card, so the dashboard does not reflow when data arrives. */
export function SkeletonCard({ className }: { className?: string }) {
  return (
    <div className={cn('rounded-lg border bg-card p-6', className)}>
      <Skeleton className="h-3 w-24" />
      <Skeleton className="mt-4 h-10 w-20" />
      <Skeleton className="mt-3 h-3 w-32" />
    </div>
  )
}

/** The shape of a finding or website row. */
export function SkeletonRow() {
  return (
    <div className="flex items-center gap-4 rounded-lg border bg-card p-4">
      <Skeleton className="h-5 w-20 rounded-sm" />
      <div className="flex-1 space-y-2">
        <Skeleton className="h-3.5 w-2/3" />
        <Skeleton className="h-3 w-24" />
      </div>
      <Skeleton className="h-3 w-16" />
    </div>
  )
}

export function SkeletonList({ rows = 5, label }: { rows?: number; label: string }) {
  return (
    <SkeletonRegion label={label} className="space-y-2">
      {Array.from({ length: rows }, (_, index) => (
        <SkeletonRow key={index} />
      ))}
    </SkeletonRegion>
  )
}
