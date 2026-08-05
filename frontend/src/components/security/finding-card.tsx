'use client'

import Link from 'next/link'
import { ChevronRight, Fingerprint } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { categoryLabel } from '@/lib/severity'
import { formatRelative, hostOf } from '@/utils/format'
import type { Finding } from '@/types/api'
import { SeverityBadge } from './severity-badge'
import { StatusBadge } from './status-badge'
import { ConfidenceIndicator } from './confidence-indicator'

/**
 * FindingCard — docs/05_FRONTEND/FINDINGS_PAGE.md.
 *
 * A CARD, NOT A TABLE ROW. FINDINGS_PAGE.md: "The list is a card list, and a finding opens as
 * a route rather than a panel." A card survives a narrow viewport without the sideways scroll
 * that hides the column identifying the row — TABLES.md §13.3 makes the same point about why
 * tables become cards below `md`.
 *
 * THE WHOLE CARD IS ONE LINK, not a card containing a link. A user tabbing through a list of
 * forty findings should stop forty times, not a hundred and sixty — and a card with three
 * separate focusable elements produces exactly that. The severity badge, title, category and
 * timestamp are all inside the anchor.
 *
 * ONLY ONE COLOUR APPEARS. DESIGN_SYSTEM.md §12: "Across forty rows, the only colour on screen
 * is the severity column — which is exactly what makes it readable." Category, status and
 * confidence are neutral by construction; the rule id is monospace because it is a verbatim
 * identifier a user may copy.
 *
 * THE TITLE IS THE ONE PIECE OF KNOWLEDGE BASE TEXT PRESENT. `findings.md` §3.4 permits it
 * because it identifies rather than instructs — and without it the list would render `FIL-006`
 * and force the client to resolve fifty articles to draw one page.
 */
export function FindingCard({
  finding,
  href,
  showWebsite,
  className,
}: {
  finding: Finding
  href?: string
  /** On a cross-website list, the host disambiguates two findings of the same rule. */
  showWebsite?: boolean
  className?: string
}) {
  const target = href ?? `/findings/${finding.finding_id}`

  return (
    <li className={className}>
      <Link
        href={target}
        className={cn(
          'group flex items-start gap-4 rounded-lg border bg-card p-4 text-left',
          'transition-colors duration-fast hover:bg-accent/40',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          'focus-visible:ring-offset-2 focus-visible:ring-offset-background',
        )}
      >
        {/* Severity leads, because it is the field a user triages on. */}
        <div className="shrink-0 pt-0.5">
          <SeverityBadge severity={finding.severity} />
        </div>

        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium leading-snug">{finding.title}</p>

          {/* Evidence summary — one line of what was observed. NOT an explanation: the
           * article carries that, and `finding_instances.md` §1 keeps it off the finding. */}
          {finding.evidence_summary ? (
            <p className="mt-0.5 truncate text-xs text-muted-foreground">
              {finding.evidence_summary}
            </p>
          ) : null}

          <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1.5">
            <span className="font-mono text-2xs text-muted-foreground">{finding.rule_id}</span>
            <Badge variant="default" size="sm">
              {categoryLabel(finding.category)}
            </Badge>
            <StatusBadge status={finding.status} size="sm" />
            {finding.has_evidence ? (
              <span
                className="inline-flex items-center gap-1 text-2xs text-muted-foreground"
                title="Evidence was captured for this finding"
              >
                <Fingerprint className="size-3" aria-hidden="true" />
                Evidence
              </span>
            ) : null}
            {showWebsite && finding.affected_url ? (
              <span className="truncate font-mono text-2xs text-muted-foreground">
                {hostOf(finding.affected_url)}
              </span>
            ) : null}
          </div>
        </div>

        <div className="hidden shrink-0 flex-col items-end gap-1.5 sm:flex">
          <ConfidenceIndicator confidence={finding.confidence} />
          <time
            className="tabular text-2xs text-muted-foreground"
            dateTime={finding.detected_at}
            // The absolute value stays available on hover, which ACCESSIBILITY.md requires
            // of any abbreviated content.
            title={finding.detected_at}
          >
            {formatRelative(finding.detected_at)}
          </time>
        </div>

        <ChevronRight
          className="mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5"
          aria-hidden="true"
        />
      </Link>
    </li>
  )
}

/** The list wrapper. A `ul` so a screen reader announces the count before the first item. */
export function FindingList({
  children,
  label,
  className,
}: {
  children: React.ReactNode
  label: string
  className?: string
}) {
  return (
    <ul aria-label={label} className={cn('flex flex-col gap-2', className)}>
      {children}
    </ul>
  )
}
