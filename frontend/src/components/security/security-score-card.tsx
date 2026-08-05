import { Minus, TrendingDown, TrendingUp } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { GRADE_SCALE } from '@/lib/severity'
import { NOT_SCANNED, formatDelta } from '@/utils/format'
import type { GradeBand } from '@/types/api'

/**
 * SecurityScoreCard — docs/05_FRONTEND/DESIGN_SYSTEM.md §10.2, §10.3 and DASHBOARD.md §5.
 *
 * THE `null` BRANCH IS THE MOST CONSEQUENTIAL LINE IN THE APPLICATION.
 *
 * DESIGN_SYSTEM.md §14: "A never-scanned website returns `null`, and rendering it as `0`
 * beside a failing grade would tell a user their new site is catastrophically insecure when
 * nothing has been measured. In a product built on not exaggerating findings, that is the
 * worst first impression available — and it is a one-line omission away at all times."
 *
 * So a `null` score renders as "Not yet scanned" in neutral text, with no grade, no trend and
 * no colour.
 *
 * THE SCORE IS NEUTRAL — NOT GREEN AT 90 AND RED AT 30. §10.3: "A green 82 and a red 34 would
 * introduce a second colour scale that competes with severity — and worse, would imply a
 * mapping between score bands and severity levels that does not exist. A score of 60 does not
 * mean 'medium severity'; it means the weighted algorithm produced 60."
 *
 * The grade letter and the severity breakdown beside it carry the interpretation.
 *
 * THE SCALE IS PRINTED WITH THE GRADE. docs/07_REPORTS/EXECUTIVE_REPORT.md §7.1: "A grade
 * without its scale is uninterpretable to a first-time reader." The API returns its own scale
 * in the score payload, so the server's copy is preferred and the local constant is the
 * fallback — which keeps a band change from needing a frontend release.
 */
export function SecurityScoreCard({
  score,
  grade,
  gradeLabel,
  scale,
  caption,
  trend,
  size = 'default',
  footer,
  title = 'Security score',
  className,
}: {
  score: number | null
  grade: string | null
  gradeLabel?: string | null
  scale?: GradeBand[] | null
  /** What the number describes — "From the latest completed scan". */
  caption?: string
  trend?: { change: number | null; direction?: string; label?: string } | null
  size?: 'default' | 'hero'
  footer?: React.ReactNode
  title?: string
  className?: string
}) {
  const bands = scale?.length ? scale : GRADE_SCALE
  const band = grade ? bands.find((row) => row.grade === grade) : undefined
  const label = gradeLabel ?? band?.label ?? null

  return (
    <Card className={cn('flex flex-col', className)}>
      <CardHeader className="pb-2">
        <CardTitle as="h2" className="text-sm font-medium text-muted-foreground">
          {title}
        </CardTitle>
      </CardHeader>

      <CardContent className="flex flex-1 flex-col gap-3">
        {score === null ? (
          /* Never measured. Neutral, and explicit about why there is no number. */
          <div className="flex flex-1 flex-col justify-center gap-1 py-2">
            <p className="text-lg font-medium text-muted-foreground">{NOT_SCANNED}</p>
            <p className="text-xs text-muted-foreground">
              Run a scan to measure this site.
            </p>
          </div>
        ) : (
          <>
            <div className="flex items-baseline gap-3">
              <span
                className={cn(
                  'tabular font-bold leading-none',
                  size === 'hero' ? 'text-5xl' : 'text-3xl',
                )}
              >
                {score}
              </span>
              {grade ? (
                <span className="flex items-baseline gap-2">
                  <span
                    className={cn(
                      'font-semibold leading-none text-muted-foreground',
                      size === 'hero' ? 'text-2xl' : 'text-xl',
                    )}
                  >
                    {grade}
                  </span>
                  {label ? (
                    <span className="text-xs text-muted-foreground">{label}</span>
                  ) : null}
                </span>
              ) : null}
            </div>

            {caption ? <p className="text-xs text-muted-foreground">{caption}</p> : null}

            {trend ? <ScoreTrendLine {...trend} /> : null}

            {/* The scale, printed. Rendered as a definition list so a screen reader reads
             * band and meaning as a pair rather than as eight loose numbers. */}
            {band ? (
              <details className="group mt-auto">
                <summary
                  className={cn(
                    'cursor-pointer list-none text-2xs text-muted-foreground underline underline-offset-2',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  )}
                >
                  Grade scale
                </summary>
                <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1">
                  {bands.map((row) => (
                    <div
                      key={row.grade}
                      className={cn(
                        'flex items-baseline justify-between gap-2 text-2xs',
                        row.grade === grade ? 'font-semibold' : 'text-muted-foreground',
                      )}
                    >
                      <dt className="tabular">
                        {row.grade}
                        <span className="ml-1.5 font-normal">
                          {row.min}–{row.max}
                        </span>
                      </dt>
                      <dd className="truncate">{row.label}</dd>
                    </div>
                  ))}
                </dl>
              </details>
            ) : null}
          </>
        )}

        {footer}
      </CardContent>
    </Card>
  )
}

/**
 * The trend line beneath a score.
 *
 * NEUTRAL, NOT GREEN AND RED. DASHBOARD.md §5.5 makes the trend neutral for the same reason
 * the score is: an improving score is not a severity, and a green arrow would be a second
 * colour scale. The ARROW DIRECTION carries the meaning, and the word beside it carries it
 * again for anyone who cannot see the glyph.
 *
 * A `null` change renders nothing at all — a website with one scan has no trend, and "0" would
 * claim it had held steady.
 */
function ScoreTrendLine({
  change,
  direction,
  label,
}: {
  change: number | null
  direction?: string
  label?: string
}) {
  if (change === null) return null

  const Icon = change > 0 ? TrendingUp : change < 0 ? TrendingDown : Minus
  const delta = formatDelta(change)
  const word = direction === 'improved' || change > 0 ? 'up' : change < 0 ? 'down' : 'unchanged'

  return (
    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="tabular font-medium text-foreground">{delta}</span>
      <span>
        {word} {label ?? 'since the previous scan'}
      </span>
    </p>
  )
}
