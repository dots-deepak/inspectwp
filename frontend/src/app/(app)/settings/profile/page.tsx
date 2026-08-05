'use client'

import Link from 'next/link'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { PageHeader } from '@/layouts/app-shell'
import { useAuth } from '@/store/auth-context'
import { formatDate } from '@/utils/format'

/**
 * Profile — docs/05_FRONTEND/SETTINGS_PAGE.md.
 *
 * WHAT IS READ-ONLY HERE, AND WHY THE PAGE SAYS SO RATHER THAN SHOWING DISABLED INPUTS.
 *
 * The account fields this page would edit have no endpoint: `PATCH /users/me` is documented in
 * ROUTING.md §105 and was never built, and neither was `/auth/password/*` or `/auth/sessions`
 * (Step 5 carried all three forward). Rendering a name field that silently fails to save, or a
 * "Change password" form that posts to a 404, would be worse than not offering them — a user who
 * believes they rotated a password and did not is left less safe than one who knows they cannot.
 *
 * So the account details are DISPLAYED, and each unavailable action states plainly that it is not
 * in this release. README.md §8 applies the same principle to the missing "Mark as resolved"
 * control: "The interface must not offer an affordance the contract forbids — an error message is
 * not a substitute for a control that should never have been shown."
 *
 * Recorded in `ROADMAP.md`. The page needs no redesign when the endpoints ship — each section
 * becomes a form in place.
 */
export default function ProfilePage() {
  const { user, signOut } = useAuth()

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Settings', href: '/settings' },
          { label: 'Profile' },
        ]}
        title="Profile"
        description="Your account details."
      />

      <div className="flex max-w-2xl flex-col gap-4">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Account</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="flex flex-col divide-y">
              <Row label="Name">{user?.display_name ?? '—'}</Row>
              <Row label="Email">
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs">{user?.email ?? '—'}</span>
                  {user ? (
                    <Badge variant={user.email_verified ? 'resolved' : 'outline'} size="sm">
                      {user.email_verified ? 'Verified' : 'Unverified'}
                    </Badge>
                  ) : null}
                </span>
              </Row>
              <Row label="Role">{user?.role ?? '—'}</Row>
              <Row label="Member since">
                {user?.created_at ? formatDate(user.created_at) : '—'}
              </Row>
            </dl>
          </CardContent>
        </Card>

        {/* Each unavailable capability, named honestly rather than shown as a dead control. */}
        <Card>
          <CardHeader>
            <CardTitle as="h2">Security</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <Alert variant="default">
              <AlertTitle>Password changes are not in this release</AlertTitle>
              <AlertDescription>
                The password endpoints are not deployed yet, so this build cannot change or reset
                a password. Contact support if you need your account credentials rotated.
              </AlertDescription>
            </Alert>

            <Alert variant="default">
              <AlertTitle>Session management is not in this release</AlertTitle>
              <AlertDescription>
                Signing out ends this session. Listing and revoking sessions on other devices
                arrives with the sessions endpoint.
              </AlertDescription>
            </Alert>

            <div>
              <Button variant="outline" size="sm" onClick={() => void signOut()}>
                Sign out
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Appearance</CardTitle>
            <p className="text-xs text-muted-foreground">
              Theme, density and accessibility preferences are stored on your profile and follow
              you across devices.
            </p>
          </CardHeader>
          <CardContent>
            <Button asChild variant="outline" size="sm">
              <Link href="/settings">Appearance settings</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-2 py-3 first:pt-0 last:pb-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  )
}
