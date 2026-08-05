import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { CATEGORY_ORDER, categoryLabel, severityVariant } from '@/lib/severity'
import { formatCount } from '@/utils/format'
import type { CategoryScore } from '@/types/api'

/**
 * CategoryCard — the per-category score breakdown.
 *
 * THE `assessed: false` CASE IS THE WHOLE REASON THIS COMPONENT NEEDS CARE.
 *
 * Four of the nine categories have no rules yet, and the Security Score Engine reports them
 * with `assessed: false` and `effective_weight: 0` rather than omitting them or scoring them
 * 100. The interface must show that distinction, because the three states look identical if
 * you only render a number:
 *
 *     assessed, no findings   →  100. Every rule ran and passed. A real result.
 *     assessed, findings      →  a score below 100.
 *     NOT assessed            →  no score. Nothing was checked.
 *
 * Rendering the third as 100 would tell a user their TLS configuration is perfect when
 * InspectWP has never looked at it — which is the "this site is secure" assertion
 * `HALLUCINATION_PREVENTION.md` §4.5 forbids, expressed as a progress bar.
 *
 * So an unassessed category renders "Not assessed" with an empty track and is visually
 * de-emphasised, and it is NOT sorted among the scored ones.
 *
 * THE PROGRESS TRACK IS NEUTRAL. DESIGN_SYSTEM.md §10.3 keeps scores uncoloured, and a
 * category score is a score. What carries risk is the `worst_severity` badge beside it.
 */
export function CategoryCard({
  categories,
  className,
}: {
  categories: CategoryScore[]
  className?: string
}) {
  // Assessed first, worst score first within that — the order a user should read. Unassessed
  // last, because they carry no result to compare.
  const ordered = [...categories].sort((a, b) => {
    if (a.assessed !== b.assessed) return a.assessed ? -1 : 1
    if (!a.assessed) return orderIndex(a.category) - orderIndex(b.category)
    return (a.score ?? 100) - (b.score ?? 100)
  })

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle as="h2">Category scores</CardTitle>
        <p className="text-xs text-muted-foreground">
          Weighted across the categories this scan assessed.
        </p>
      </CardHeader>
      <CardContent>
        <ul className="divide-y">
          {ordered.map((category) => (
            <CategoryRow key={category.category} category={category} />
          ))}
        </ul>
      </CardContent>
    </Card>
  )
}

function CategoryRow({ category }: { category: CategoryScore }) {
  const label = categoryLabel(category.category)
  const assessed = category.assessed
  const score = category.score

  return (
    <li className="flex items-center gap-4 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className={cn('truncate text-sm font-medium', !assessed && 'text-muted-foreground')}>
            {label}
          </span>
          {assessed && category.worst_severity ? (
            <span
              className="size-1.5 shrink-0 rounded-full"
              style={{ backgroundColor: severityVariant(category.worst_severity).solid }}
              // The dot is decorative: the count and severity are stated in the text
              // beside it, so §4.4's colour-is-never-the-only-signal rule is satisfied
              // without repeating the label twice in one row.
              aria-hidden="true"
            />
          ) : null}
        </div>

        {/* The track. Neutral fill, empty when unassessed. */}
        <div
          className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-muted"
          role="presentation"
        >
          {assessed && score !== null ? (
            <div
              className="h-full rounded-full bg-foreground/70"
              style={{ width: `${score}%` }}
            />
          ) : null}
        </div>

        <p className="mt-1.5 text-2xs text-muted-foreground">
          {assessed ? (
            <>
              {formatCount(category.findings)}{' '}
              {category.findings === 1 ? 'finding' : 'findings'}
              {category.effective_weight ? (
                <> · {Math.round(category.effective_weight * 100)}% of the score</>
              ) : null}
            </>
          ) : (
            'No checks for this category ran in this scan'
          )}
        </p>
      </div>

      <div className="shrink-0 text-right">
        {assessed && score !== null ? (
          <span className="tabular text-lg font-semibold leading-none">{score}</span>
        ) : (
          <span className="text-xs text-muted-foreground">Not assessed</span>
        )}
      </div>
    </li>
  )
}

function orderIndex(category: string): number {
  const index = (CATEGORY_ORDER as readonly string[]).indexOf(category)
  return index === -1 ? CATEGORY_ORDER.length : index
}
