'use client'

import { useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { Card, CardContent, CardSection } from '@/components/ui/card'
import { cn } from '@/lib/utils'

/**
 * How to actually put the tag or file on a WordPress site.
 *
 * WHY THIS EXISTS ALONGSIDE THE API'S OWN NOTES. `websites.md` §8.3 returns
 * `summary` and `notes` from the server so that the web application, the CLI and
 * the WordPress plugin all say the same thing — and that guidance is correctly
 * generic, because the CLI's user is not editing a theme.
 *
 * This is the part that is specific to the surface a person is standing on. A
 * customer reading "add this tag to the <head> of your homepage" in a browser is
 * usually a WordPress administrator who has never opened a theme file, and the gap
 * between knowing WHAT to place and knowing WHERE is where verification stalls.
 *
 * IT DOES NOT REPLACE THE API'S NOTES, and must not. The caching warning in
 * particular comes from the server, because it is a property of the checker rather
 * than of WordPress.
 *
 * COLLAPSED BY DEFAULT. A user who has done this before does not need three
 * routes explained; one who has not can open it without leaving the page and
 * losing the token.
 */

interface Route {
  title: string
  detail: string
  steps: string[]
}

const META_ROUTES: Route[] = [
  {
    title: 'A plugin, if you would rather not touch code',
    detail: 'The route most site owners should take. Any header-and-footer plugin works.',
    steps: [
      'Install a plugin such as WPCode or Insert Headers and Footers.',
      'Open its settings and find the field for the site header, sometimes labelled <head>.',
      'Paste the tag exactly as shown above, then save.',
    ],
  },
  {
    title: 'Your theme, if it has a header option',
    detail: 'Many commercial themes expose this without any file editing.',
    steps: [
      'Go to Appearance, then Customise, or open your theme options.',
      'Look for Custom Code, Header Scripts, or a similar field.',
      'Paste the tag there and publish.',
    ],
  },
  {
    title: 'functions.php, if you are comfortable editing code',
    detail:
      'Use a CHILD theme. A parent theme is overwritten by its next update, and the tag goes with it.',
    steps: [
      'Open Appearance, then Theme File Editor, and select your child theme.',
      'Add the snippet below to functions.php, replacing the tag with the one above.',
      'Update the file, then run the check.',
    ],
  },
]

const FUNCTIONS_SNIPPET = `add_action('wp_head', function () {
    echo '<meta name="inspectwp-site-verification" content="YOUR-TOKEN" />';
});`

const FILE_ROUTES: Route[] = [
  {
    title: 'Your hosting file manager',
    detail: 'Available in cPanel, Plesk, and most managed WordPress dashboards.',
    steps: [
      'Open the file manager and navigate to the site root — the folder containing wp-config.php.',
      'Create a new plain text file with the exact name shown above.',
      'Paste the content, save, and run the check.',
    ],
  },
  {
    title: 'SFTP or SSH',
    detail: 'The fastest route if you already have credentials.',
    steps: [
      'Connect to the server and change to the web root.',
      'Write the file with the exact name and contents shown above.',
      'Confirm it is readable in a browser before running the check.',
    ],
  },
]

export function PlacementGuide({ method }: { method: string | null | undefined }) {
  const [open, setOpen] = useState(false)
  const isFile = method === 'verification_file'
  const routes = isFile ? FILE_ROUTES : META_ROUTES

  return (
    <Card>
      <CardContent className="pt-6">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          // `aria-expanded` is what tells a screen reader this is a disclosure and
          // what state it is in. Without it the control announces as a plain
          // button and its effect is invisible.
          aria-expanded={open}
          className={cn(
            'flex w-full items-center justify-between gap-3 text-left',
            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          )}
        >
          <span>
            <span className="block text-sm font-medium">
              {isFile ? 'Where do I put this file?' : 'Where do I put this tag?'}
            </span>
            <span className="mt-0.5 block text-2xs text-muted-foreground">
              {isFile
                ? 'Two ways to upload it, depending on what access you have.'
                : 'Three ways to add it, from no code to some code.'}
            </span>
          </span>
          <ChevronDown
            className={cn(
              'size-4 shrink-0 text-muted-foreground transition-transform duration-fast',
              open && 'rotate-180',
            )}
            aria-hidden="true"
          />
        </button>

        {open ? (
          <div className="mt-5 flex flex-col gap-3">
            {routes.map((route, index) => (
              <CardSection key={route.title}>
                <p className="text-xs font-medium">
                  <span className="tabular text-muted-foreground">{index + 1}. </span>
                  {route.title}
                </p>
                <p className="mt-1 text-2xs leading-relaxed text-muted-foreground">
                  {route.detail}
                </p>
                <ol className="mt-2.5 flex flex-col gap-1.5">
                  {route.steps.map((step, stepIndex) => (
                    <li key={stepIndex} className="flex gap-2 text-2xs leading-relaxed">
                      <span className="tabular shrink-0 text-muted-foreground">
                        {stepIndex + 1}.
                      </span>
                      <span>{step}</span>
                    </li>
                  ))}
                </ol>
              </CardSection>
            ))}

            {!isFile ? (
              <CardSection>
                <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                  functions.php
                </p>
                <pre className="mt-2 overflow-x-auto rounded border bg-background p-2 font-mono text-2xs">
                  <code>{FUNCTIONS_SNIPPET}</code>
                </pre>
                {/* Stated because it is the mistake that costs an hour: the tag
                 * goes in, the check fails, and nobody thinks to look at the CDN. */}
                <p className="mt-2 text-2xs leading-relaxed text-muted-foreground">
                  Replace <span className="font-mono">YOUR-TOKEN</span> with the value above.
                  If the site sits behind a caching plugin or a CDN, purge the cache before
                  running the check — otherwise you will be checking the copy that was
                  served before you made the change.
                </p>
              </CardSection>
            ) : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}
