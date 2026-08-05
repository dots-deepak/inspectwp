import Link from 'next/link'
import { ChevronRight, ShieldQuestion } from 'lucide-react'
import { cn } from '@/lib/utils'
import { NOT_SCANNED, formatRelative } from '@/utils/format'
import type { Website } from '@/types/api'

/**
 * One website in a list.
 *
 * THREE STATES, AND THEY MUST NOT LOOK ALIKE:
 *
 *   unverified   →  cannot be scanned. The blocker, and it leads.
 *   never scanned →  "Not yet scanned". NOT a score of zero.
 *   scored        →  the number, neutral.
 *
 * DESIGN_SYSTEM.md §3.5: "A `null` score is not a low score... Rendering an unscanned website in
 * red is a false alarm." All three are neutral here; the unverified state carries an icon and a
 * word rather than a colour, because an incomplete onboarding step is not a security risk.
 */
export function WebsiteRow({ website }: { website: Website }) {
  const unverified = website.verification_status !== 'verified'
  const scored = website.latest_security_score !== null

  return (
    <li>
      <Link
        href={`/websites/${website.website_id}`}
        className={cn(
          'group flex items-center gap-4 rounded-md border p-3',
          'transition-colors duration-fast hover:bg-accent/40',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        )}
      >
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{website.normalized_domain}</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-2xs text-muted-foreground">
            {unverified ? (
              <>
                <ShieldQuestion className="size-3 shrink-0" aria-hidden="true" />
                Verification required
              </>
            ) : website.latest_scan_at ? (
              <>Scanned {formatRelative(website.latest_scan_at)}</>
            ) : (
              <>Verified · never scanned</>
            )}
          </p>
        </div>

        <div className="shrink-0 text-right">
          {scored ? (
            <>
              <span className="tabular text-lg font-semibold leading-none">
                {website.latest_security_score}
              </span>
              {website.latest_grade ? (
                <span className="ml-1.5 text-xs text-muted-foreground">
                  {website.latest_grade}
                </span>
              ) : null}
            </>
          ) : (
            <span className="text-xs text-muted-foreground">{NOT_SCANNED}</span>
          )}
        </div>

        <ChevronRight
          className="size-4 shrink-0 text-muted-foreground transition-transform duration-fast group-hover:translate-x-0.5"
          aria-hidden="true"
        />
      </Link>
    </li>
  )
}
