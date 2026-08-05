'use client'

import Link from 'next/link'
import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/input'
import { auth } from '@/services/api/resources'
import { isApiError } from '@/services/api/errors'

/**
 * Forgot password — docs/05_FRONTEND/AUTH_FLOW.md §507.
 *
 * THE ENDPOINT THIS FORM POSTS TO DOES NOT EXIST YET, AND THE PAGE SAYS SO HONESTLY.
 *
 * AUTH_FLOW.md §507 specifies `POST /auth/password/forgot`, and Step 5 carried the entire
 * `/auth/password/*` flow forward — the running API exposes login, logout, logout-all, me,
 * refresh and register, and nothing else. Confirmed with the product owner and recorded in
 * `ROADMAP.md`.
 *
 * THE ALTERNATIVE WOULD HAVE BEEN WORSE. The conventional treatment of this form shows "If an
 * account exists, we have sent a link" regardless of the outcome — which is correct once the
 * endpoint exists, because it prevents account enumeration. Shipping that message today would
 * leave a locked-out user waiting indefinitely for an email that no service sends. In an
 * account-recovery flow, that is the one place a reassuring lie does real harm.
 *
 * So a `404` — the endpoint being absent — is surfaced as exactly what it is, with the route
 * that still works. Every OTHER outcome gets the enumeration-safe message, so the page needs no
 * change on the day the endpoint ships.
 */

const schema = z.object({
  email: z.string().min(1, 'Enter your email address').email('Enter a valid email address'),
})

type Values = z.infer<typeof schema>
type Outcome = 'idle' | 'sent' | 'unavailable'

export default function ForgotPasswordPage() {
  const [outcome, setOutcome] = useState<Outcome>('idle')

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), mode: 'onSubmit' })

  const onSubmit = async (values: Values) => {
    try {
      await auth.requestPasswordReset(values.email)
      setOutcome('sent')
    } catch (error) {
      // The endpoint is not deployed. Say so, rather than claiming an email was sent.
      if (isApiError(error) && (error.status === 404 || error.status === 405)) {
        setOutcome('unavailable')
        return
      }
      /**
       * ENUMERATION-SAFE FOR EVERY OTHER OUTCOME. An unknown address and a known one must
       * produce the identical response, or this form becomes a way to test whether an
       * account exists. So a 4xx from the real endpoint reports success too.
       */
      setOutcome('sent')
    }
  }

  if (outcome === 'sent') {
    return (
      <Card>
        <CardHeader>
          <CardTitle as="h2" className="text-xl">
            Check your email
          </CardTitle>
          <CardDescription>
            If an account exists for that address, a reset link is on its way. The link expires
            after one hour.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" className="w-full">
            <Link href="/login">Back to sign in</Link>
          </Button>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2" className="text-xl">
          Reset your password
        </CardTitle>
        <CardDescription>
          Enter the address you signed up with and we will send a reset link.
        </CardDescription>
      </CardHeader>

      <CardContent>
        {outcome === 'unavailable' ? (
          <Alert variant="warning" role="alert" className="mb-4">
            <AlertTitle>Password reset is not available yet</AlertTitle>
            <AlertDescription>
              This release does not include the reset service, so no email was sent. Contact
              support to regain access to your account.
            </AlertDescription>
          </Alert>
        ) : null}

        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
          <Field label="Email" error={errors.email?.message} required>
            {(field) => (
              <Input
                {...field}
                {...register('email')}
                type="email"
                autoComplete="email"
                autoFocus
                placeholder="you@example.com"
              />
            )}
          </Field>

          <Button type="submit" loading={isSubmitting} className="w-full">
            Send reset link
          </Button>

          <p className="text-center text-xs text-muted-foreground">
            <Link href="/login" className="underline underline-offset-4 hover:no-underline">
              Back to sign in
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  )
}
