import { Globe, Server, ShieldCheck } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { cn } from '@/lib/utils'

/**
 * TechnologyCard — the detected technology stack.
 *
 * EVERY VALUE HERE IS DETECTION OUTPUT, NOT CONFIGURATION, and the interface must not blur the
 * two. `websites.md` §11.4: "Fields are `null` when detection was inconclusive rather than
 * guessed — `00_PROJECT_VISION.md` §4 requires that findings never be exaggerated, and an
 * invented hosting provider is a small version of the same failure."
 *
 * So an unknown platform renders "Not detected", never a guess and never a blank that reads as
 * "none". The distinction matters more than it looks: a user who sees "Apache" beside a site
 * running nginx stops trusting every other field on the page.
 *
 * NEUTRAL THROUGHOUT. A technology is not a severity. `WP-001 WordPress Detected` is an
 * informational finding in the catalog, and the stack card is the same kind of statement — a
 * fact about the site, carrying no risk of its own.
 *
 * NOTE ON PROVENANCE: Technology Detection (Step 11) has not been built, so the only fields
 * currently populated are `platform` from the website resource and what the scan's own
 * evidence reports. The card renders what exists and says "Not detected" for the rest rather
 * than hiding the section — a user should be able to see that InspectWP has not identified the
 * stack, which is true.
 */

export interface TechnologyFacts {
  platform?: string | null
  cmsVersion?: string | null
  serverSoftware?: string | null
  hostingProvider?: string | null
  cdn?: string | null
  waf?: boolean | null
  ipAddress?: string | null
  countryCode?: string | null
  httpsEnabled?: boolean | null
  tlsVersion?: string | null
  certificateExpiresAt?: string | null
}

export function TechnologyCard({
  facts,
  className,
}: {
  facts: TechnologyFacts
  className?: string
}) {
  const groups: { icon: typeof Globe; heading: string; rows: [string, React.ReactNode][] }[] = [
    {
      icon: Globe,
      heading: 'Platform',
      rows: [
        ['Platform', value(facts.platform && humanise(facts.platform))],
        ['CMS version', value(facts.cmsVersion)],
      ],
    },
    {
      icon: Server,
      heading: 'Infrastructure',
      rows: [
        ['Server', mono(facts.serverSoftware)],
        ['Hosting', value(facts.hostingProvider)],
        ['CDN', value(facts.cdn)],
        ['IP address', mono(facts.ipAddress)],
      ],
    },
    {
      icon: ShieldCheck,
      heading: 'Transport',
      rows: [
        ['HTTPS', flag(facts.httpsEnabled)],
        ['TLS version', mono(facts.tlsVersion)],
        ['WAF', flag(facts.waf)],
      ],
    },
  ]

  const anythingDetected = groups.some((group) =>
    group.rows.some(([, rendered]) => rendered !== null),
  )

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle as="h2">Technology</CardTitle>
        <p className="text-xs text-muted-foreground">
          Detected passively during the scan. Blank fields were not identified.
        </p>
      </CardHeader>
      <CardContent>
        {!anythingDetected ? (
          <EmptyState
            compact
            icon={Server}
            title="Nothing detected yet"
            description="Technology detection reports what a scan can observe from public responses."
          />
        ) : (
          <div className="flex flex-col gap-5">
            {groups.map((group) => (
              <div key={group.heading}>
                <h3 className="flex items-center gap-1.5 text-2xs font-medium uppercase tracking-wide text-muted-foreground">
                  <group.icon className="size-3" aria-hidden="true" />
                  {group.heading}
                </h3>
                <dl className="mt-2 flex flex-col gap-1.5">
                  {group.rows.map(([label, rendered]) => (
                    <div key={label} className="flex items-baseline justify-between gap-3">
                      <dt className="shrink-0 text-xs text-muted-foreground">{label}</dt>
                      <dd className="min-w-0 truncate text-right text-xs">
                        {rendered ?? <NotDetected />}
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

/** The honest absence. Muted, italic-free, and never a guess. */
function NotDetected() {
  return <span className="text-muted-foreground">Not detected</span>
}

function value(input: string | null | undefined): React.ReactNode {
  return input ? <span className="font-medium">{input}</span> : null
}

/**
 * A verbatim value in monospace — DESIGN_SYSTEM.md §5.4.
 *
 * A server banner, an IP and a TLS version are values a user may copy into a support ticket or
 * compare character by character, and §5.4 makes monospace the signal that "this is the literal
 * value".
 */
function mono(input: string | null | undefined): React.ReactNode {
  return input ? <span className="font-mono text-2xs">{input}</span> : null
}

/**
 * A boolean fact.
 *
 * `false` IS A RESULT AND RENDERS AS "No"; `null` IS AN ABSENCE AND RENDERS AS "Not detected".
 * Collapsing them would tell a user their site has no WAF when InspectWP simply could not tell
 * — the same class of error as rendering a null score as zero.
 */
function flag(input: boolean | null | undefined): React.ReactNode {
  if (input === null || input === undefined) return null
  return (
    <Badge variant={input ? 'default' : 'outline'} size="sm">
      {input ? 'Yes' : 'No'}
    </Badge>
  )
}

function humanise(value: string): string {
  return value.replace(/[_-]/g, ' ').replace(/\b\w/g, (character) => character.toUpperCase())
}
