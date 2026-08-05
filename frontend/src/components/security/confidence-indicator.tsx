import { cn } from '@/lib/utils'
import { CONFIDENCE_STEPS } from '@/lib/severity'

/**
 * ConfidenceIndicator — docs/05_FRONTEND/DESIGN_SYSTEM.md §10.4.
 *
 * NEUTRAL, NEVER COLOURED, AND THE REASON IS WORTH KEEPING IN VIEW. §10.4: "Confidence is not
 * severity. Colouring a low-confidence critical finding in amber would conflate two
 * independent dimensions and understate a real risk."
 *
 * A possible critical exposure is still a critical exposure. The confidence tells the user how
 * certain the scanner is — `RULE_ENGINE.md` §16 calls it reliability — and a user deciding
 * what to investigate needs both numbers separately.
 *
 * THREE STEPS, PLUS A TEXT LABEL. The bars alone would be colour-free but still visual-only;
 * the label is what makes it readable on a screen reader and in a printed report.
 */
export function ConfidenceIndicator({
  confidence,
  showLabel = true,
  className,
}: {
  confidence: string
  showLabel?: boolean
  className?: string
}) {
  const step = CONFIDENCE_STEPS[confidence] ?? {
    label: confidence,
    filled: 0,
    hint: 'Confidence not reported',
  }

  return (
    <span
      className={cn('inline-flex items-center gap-1.5', className)}
      title={step.hint}
      // One accessible name for the whole indicator. Without it a screen reader would
      // announce three anonymous spans and then a word.
      aria-label={`Confidence: ${step.label}. ${step.hint}.`}
    >
      <span className="flex items-end gap-0.5" aria-hidden="true">
        {[0, 1, 2].map((index) => (
          <span
            key={index}
            className={cn(
              'w-1 rounded-sm',
              // Ascending heights, so the indicator reads as a level rather than as three
              // equal marks — legible even at 11px.
              index === 0 ? 'h-1.5' : index === 1 ? 'h-2' : 'h-2.5',
              index < step.filled ? 'bg-muted-foreground' : 'bg-muted',
            )}
          />
        ))}
      </span>
      {showLabel ? (
        <span className="text-2xs text-muted-foreground" aria-hidden="true">
          {step.label}
        </span>
      ) : null}
    </span>
  )
}
