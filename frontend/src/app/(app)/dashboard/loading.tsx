import { SkeletonCard, SkeletonList, SkeletonRegion } from '@/components/ui/skeleton'

/**
 * The dashboard's own loading state.
 *
 * WHY THIS ONE OVERRIDES THE GROUP DEFAULT. The group's fallback is a header and a
 * list, which is the shape of most screens here. The dashboard is not one of them:
 * it opens with a score card beside a panel of severity counts, then a category
 * breakdown, then a timeline.
 *
 * Showing a list where a card grid is about to appear makes the page visibly
 * rearrange itself the moment the real content arrives — which reads as a glitch
 * rather than as loading, and is worse than the generic skeleton it replaced.
 *
 * It earns a second file because it is the screen users open most, and the one
 * they see first after signing in.
 */
export default function DashboardLoading() {
  return (
    <SkeletonRegion label="Loading your dashboard" className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <div className="h-7 w-40 animate-pulse rounded-md bg-muted" />
        <div className="h-4 w-56 animate-pulse rounded-md bg-muted" />
      </div>

      {/* Score card and the severity panel beside it. */}
      <div className="grid gap-4 lg:grid-cols-3">
        <SkeletonCard />
        <SkeletonCard className="lg:col-span-2" />
      </div>

      {/* The category breakdown. */}
      <SkeletonCard />

      {/* Recent scans. */}
      <SkeletonList rows={4} label="Loading recent scans" />
    </SkeletonRegion>
  )
}
