import { SkeletonList } from '@/components/ui/skeleton'

/**
 * The loading state for every page in the application group.
 *
 * WHAT IT FIXES. Clicking a navigation item did nothing visible for two or three
 * seconds. The pages already render skeletons while their data loads — but that
 * code had not run yet: Next.js was still fetching the route's JavaScript chunk,
 * and until it arrives the PREVIOUS page stays on screen. A user who clicks
 * "Projects" and sees the dashboard for three seconds concludes the click missed.
 *
 * `loading.tsx` IS THE FRAMEWORK'S OWN ANSWER TO THAT WINDOW. Next.js wraps the
 * segment in a Suspense boundary and renders this the instant navigation starts,
 * so the gap is filled by the framework rather than by anything the page has to
 * remember to do.
 *
 * ONE FILE AT THE GROUP LEVEL RATHER THAN NINETEEN. Every route under `(app)`
 * inherits this unless it provides its own, so a route added later is covered
 * without the author knowing this file exists — the same reason the rate limiter
 * is middleware rather than a per-route dependency.
 *
 * IT IS DELIBERATELY GENERIC. A per-page skeleton matching each layout exactly
 * would be better for the two seconds it is visible and worse for every day after
 * that, because nineteen skeletons drift from nineteen pages silently. A header
 * and a list is the shape of most screens here, and being approximately right
 * costs nothing at this duration.
 *
 * NOTE ON WHAT YOU WILL SEE IN DEVELOPMENT. `next dev` compiles a route the first
 * time it is visited, so the pause is seconds. In a production build the chunk is
 * already built and the same navigation is usually imperceptible — this fallback
 * exists for the slow-network case, not only for the development one.
 */
export default function Loading() {
  return (
    <div className="flex flex-col gap-6">
      {/* The page header's shape — a title and a line of description. Reserving it
       * stops the content jumping down when the real header arrives. */}
      <div className="flex flex-col gap-3 lg:mb-2">
        <div className="h-7 w-48 animate-pulse rounded-md bg-muted" />
        <div className="h-4 w-72 animate-pulse rounded-md bg-muted" />
      </div>

      <SkeletonList rows={5} label="Loading" />
    </div>
  )
}
