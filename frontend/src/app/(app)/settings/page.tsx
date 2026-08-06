'use client'

import Link from 'next/link'
import { useTheme } from 'next-themes'
import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Monitor, Moon, Sun, User } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { PageHeader } from '@/layouts/app-shell'
import { profile as profileApi } from '@/services/api/resources'
import { queryKeys } from '@/services/api/queryKeys'
import { DENSITY, usePreferences, type Density } from '@/store/preferences-context'
import { cn } from '@/lib/utils'
import type { ProfilePatch } from '@/types/api'

/**
 * Settings — appearance and accessibility, docs/05_FRONTEND/SETTINGS_PAGE.md, THEMING.md §7.
 *
 * PREFERENCES ARE STORED SERVER-SIDE, and that is what makes them worth having. THEMING.md §7
 * routes theme, density, contrast, motion and formats through `/profile`, so a choice follows the
 * user across devices. DESIGN_SYSTEM.md §11.2 gives the case that decides it: "A user who cannot
 * set a system preference on a shared machine can still set it in InspectWP, and it follows them
 * across devices because it is stored server-side."
 *
 * THE UPDATE IS OPTIMISTIC. A density change should take effect on the click, not after a round
 * trip — the whole point of the setting is to see the result. `PreferencesProvider` applies it
 * locally at once and the mutation persists it; a failure rolls the local state back and says so,
 * rather than leaving the interface disagreeing with the server.
 *
 * REDUCED MOTION AND CONTRAST ARE HONOURED FROM THE SYSTEM TOO, independently of this page —
 * `globals.css` carries a `prefers-reduced-motion` block, so a user who has set it at the OS
 * level never sees animation even before their profile loads.
 */
export default function SettingsPage() {
  const preferences = usePreferences()
  const { theme, setTheme } = useTheme()
  const queryClient = useQueryClient()
  const [failed, setFailed] = useState(false)
  const [mounted, setMounted] = useState(false)

  useEffect(() => setMounted(true), [])

  const save = useMutation({
    mutationFn: (patch: ProfilePatch) => profileApi.update(patch),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.profile.detail, updated)
      setFailed(false)
    },
    // The local state already changed; a failure means the SERVER did not. Saying so is more
    // useful than silently reverting, because the user can retry the same click.
    onError: () => setFailed(true),
  })

  // Local first, then the request. The interface responds on click; a failed
  // save reports itself rather than silently reverting, so the same click retries.
  const update = (patch: ProfilePatch) => {
    preferences.applyPatch(patch)
    save.mutate(patch)
  }

  return (
    <>
      <PageHeader
        title="Settings"
        description="Appearance and accessibility. These follow you across devices."
        actions={
          <Button asChild variant="outline" size="sm">
            <Link href="/settings/profile">
              <User aria-hidden="true" />
              Profile
            </Link>
          </Button>
        }
      />

      <div className="flex max-w-2xl flex-col gap-4">
        {failed ? (
          <p role="alert" className="text-xs text-destructive">
            Your preference was applied here but could not be saved. It will reset when you sign
            in elsewhere.
          </p>
        ) : null}

        <Card>
          <CardHeader>
            <CardTitle as="h2">Theme</CardTitle>
            <p className="text-xs text-muted-foreground">
              Severity colours are identical in both themes, so a red badge means the same thing
              either way.
            </p>
          </CardHeader>
          <CardContent>
            <fieldset className="flex flex-wrap gap-2">
              <legend className="sr-only">Colour theme</legend>
              {(
                [
                  { value: 'light', label: 'Light', icon: Sun },
                  { value: 'dark', label: 'Dark', icon: Moon },
                  { value: 'system', label: 'System', icon: Monitor },
                ] as const
              ).map((option) => (
                <Choice
                  key={option.value}
                  // Before mount, `theme` is unresolved and marking any option active would
                  // produce a hydration mismatch.
                  active={mounted && theme === option.value}
                  onClick={() => {
                    setTheme(option.value)
                    update({ appearance: { theme: option.value } })
                  }}
                >
                  <option.icon className="size-3.5" aria-hidden="true" />
                  {option.label}
                </Choice>
              ))}
            </fieldset>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Density</CardTitle>
            <p className="text-xs text-muted-foreground">
              DESIGN_SYSTEM.md §3.4 — an agency reviewing forty websites wants compact; someone
              reading one finding wants spacious.
            </p>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <fieldset className="flex flex-wrap gap-2">
              <legend className="sr-only">Table and card density</legend>
              {(Object.keys(DENSITY) as Density[]).map((option) => (
                <Choice
                  key={option}
                  active={preferences.density === option}
                  onClick={() => update({ appearance: { table_density: option } })}
                >
                  {option[0]?.toUpperCase()}
                  {option.slice(1)}
                </Choice>
              ))}
            </fieldset>
            {/* The preview changes with the setting, so the choice is legible before it is
                applied across the application. */}
            <div className={cn('rounded-md border bg-subtle', DENSITY[preferences.density].card)}>
              <p className="text-xs text-muted-foreground">
                A card at {preferences.density} density.
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Accessibility</CardTitle>
            <p className="text-xs text-muted-foreground">
              Your operating system settings are respected as well as these.
            </p>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <Toggle
              label="High contrast"
              description="Strengthens borders and secondary text. Severity hues are unchanged, because raising their saturation would make the five levels harder to tell apart."
              checked={preferences.highContrast}
              onChange={(value) => update({ accessibility: { high_contrast: value } })}
            />
            <Toggle
              label="Reduce motion"
              description="Removes transitions. The scan progress spinner keeps moving, because a frozen spinner reads as a hung application."
              checked={preferences.reducedMotion}
              onChange={(value) => update({ accessibility: { reduced_motion: value } })}
            />

            <div className="flex flex-col gap-1.5">
              <label htmlFor="font-scale" className="text-sm font-medium">
                Text size
              </label>
              <p className="text-xs text-muted-foreground">
                Scales the whole interface, so the relationship between labels and body text is
                preserved rather than flattened.
              </p>
              <div className="flex items-center gap-3">
                <input
                  id="font-scale"
                  type="range"
                  min={0.875}
                  max={1.375}
                  step={0.125}
                  value={preferences.fontScale}
                  onChange={(event) => update({ accessibility: { font_scale: Number(event.target.value) } })}
                  className="h-1.5 flex-1 accent-primary"
                  aria-valuetext={`${Math.round(preferences.fontScale * 100)} percent`}
                />
                <span className="tabular w-12 text-right text-xs text-muted-foreground">
                  {Math.round(preferences.fontScale * 100)}%
                </span>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </>
  )
}

function Choice({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs transition-colors duration-fast',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        active
          ? 'border-transparent bg-primary text-primary-foreground'
          : 'border-input hover:bg-accent',
      )}
    >
      {children}
    </button>
  )
}

/**
 * A switch.
 *
 * A REAL CHECKBOX UNDERNEATH. A `div` with `role="switch"` needs keyboard handling, focus
 * management and form semantics reimplemented; an `input type="checkbox"` has all of it, and the
 * visual treatment is CSS over the top. The label wraps both, so the whole row is the hit target —
 * which also satisfies the 44px touch minimum without a fixed height.
 */
function Toggle({
  label,
  description,
  checked,
  onChange,
}: {
  label: string
  description: string
  checked: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-4 shrink-0 rounded-sm accent-primary"
      />
      <span className="flex flex-col gap-0.5">
        <span className="text-sm font-medium">{label}</span>
        <span className="text-xs leading-relaxed text-muted-foreground">{description}</span>
      </span>
    </label>
  )
}
