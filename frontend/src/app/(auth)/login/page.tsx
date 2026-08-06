'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/input'
import { PasswordInput } from '@/components/ui/password-input'
import { isApiError, messageFor } from '@/services/api/errors'
import { useAuth } from '@/store/auth-context'

/**
 * Sign in — docs/05_FRONTEND/AUTH_FLOW.md, FORMS.md.
 *
 * THE ERROR MESSAGE DOES NOT SAY WHICH FIELD WAS WRONG, AND THAT IS A SECURITY DECISION.
 * docs/04_API/AUTHENTICATION.md returns one `invalid_credentials` for a wrong password and for
 * an unknown address, because distinguishing them turns the login form into an account
 * enumeration oracle. The interface must not helpfully undo that by saying "no account with
 * that email".
 *
 * `too_many_attempts` IS SURFACED SEPARATELY, because the remedy differs: a user who has
 * mistyped a password should try again, and a user who has been rate limited should wait. Both
 * rendered as "invalid credentials" would have the second retrying into a longer lockout.
 *
 * VALIDATION IS ZOD, RESOLVED THROUGH REACT HOOK FORM — FORMS.md's stack. The email check is
 * deliberately loose: the server is the authority on whether an address exists, and a client
 * regex that rejects a valid address is a user who cannot sign in.
 */

const schema = z.object({
  email: z.string().min(1, 'Enter your email address').email('Enter a valid email address'),
  password: z.string().min(1, 'Enter your password'),
})

type Values = z.infer<typeof schema>

export default function LoginPage() {
  const { signIn } = useAuth()
  const router = useRouter()
  const [formError, setFormError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), mode: 'onSubmit' })

  const onSubmit = async (values: Values) => {
    setFormError(null)
    try {
      await signIn(values.email, values.password)
      router.replace('/dashboard')
    } catch (error) {
      if (isApiError(error) && error.code === 'too_many_attempts') {
        const wait = error.retryAfter
        setFormError(
          wait
            ? `Too many attempts. Try again in ${Math.ceil(wait / 60)} minute${wait > 60 ? 's' : ''}.`
            : 'Too many attempts. Please wait a few minutes and try again.',
        )
        return
      }
      // Everything else, including a wrong password and an unknown address, gets the
      // server's own single message.
      setFormError(messageFor(error))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2" className="text-xl">
          Sign in
        </CardTitle>
        <CardDescription>Continue to your security dashboard.</CardDescription>
      </CardHeader>

      <CardContent>
        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
          {formError ? (
            /* `role="alert"` so the failure is announced when it arrives — a user who
             * submitted with the keyboard is not looking at the top of the form. */
            <Alert variant="destructive" role="alert">
              <AlertDescription className="text-xs">{formError}</AlertDescription>
            </Alert>
          ) : null}

          <Field label="Email" error={errors.email?.message} required>
            {(field) => (
              <Input
                {...field}
                {...register('email')}
                type="email"
                autoComplete="email"
                // Autofocus on a page whose only purpose is this form. ACCESSIBILITY.md
                // permits it where the form IS the page; it would be hostile on a dashboard.
                autoFocus
                placeholder="you@example.com"
              />
            )}
          </Field>

          <Field label="Password" error={errors.password?.message} required>
            {(field) => (
              <PasswordInput
                {...field}
                {...register('password')}
                autoComplete="current-password"
              />
            )}
          </Field>

          <Button type="submit" loading={isSubmitting} className="mt-1 w-full">
            Sign in
          </Button>

          <div className="flex items-center justify-between text-xs">
            <Link
              href="/forgot-password"
              className="text-muted-foreground underline underline-offset-4 hover:text-foreground"
            >
              Forgot your password?
            </Link>
            <Link href="/register" className="underline underline-offset-4 hover:no-underline">
              Create an account
            </Link>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
