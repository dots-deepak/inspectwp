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
 * Create an account — docs/05_FRONTEND/AUTH_FLOW.md, FORMS.md §8.
 *
 * THE PASSWORD RULE IS TWELVE CHARACTERS AND NOTHING ELSE. docs/08_SECURITY/PASSWORD_POLICY.md
 * §4.2 and AUTHENTICATION.md §6.2 set a 12-character minimum with NO composition requirements —
 * no "must contain a symbol", no "must contain a digit".
 *
 * That is a deliberate policy, not an omission. Composition rules push users toward
 * `Password1!`, which is shorter and more guessable than a passphrase; length is the property
 * that actually resists an offline attack. The interface must not add a rule the policy
 * rejected, because a client-side "needs a special character" would train users into exactly
 * the passwords the policy is designed to avoid.
 *
 * SERVER FIELD ERRORS ARE MAPPED ONTO INPUTS. FORMS.md §8: the API returns
 * `details.fields[]` with a `field` path, and each is attached to its own input rather than
 * shown as one banner — a user told "validation failed" has to guess which of three fields
 * to fix.
 */

const schema = z
  .object({
    display_name: z.string().min(1, 'Enter your name').max(150, 'That name is too long'),
    email: z.string().min(1, 'Enter your email address').email('Enter a valid email address'),
    // 12 characters. No composition rules — see the note above.
    password: z.string().min(12, 'Use at least 12 characters'),
    confirm: z.string().min(1, 'Confirm your password'),
    accepted_terms: z.literal(true, {
      errorMap: () => ({ message: 'You must accept the terms to continue' }),
    }),
  })
  .refine((values) => values.password === values.confirm, {
    path: ['confirm'],
    message: 'The passwords do not match',
  })

type Values = z.infer<typeof schema>

export default function RegisterPage() {
  const { register: createAccount } = useAuth()
  const router = useRouter()
  const [formError, setFormError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), mode: 'onSubmit' })

  const onSubmit = async (values: Values) => {
    setFormError(null)
    try {
      await createAccount({
        email: values.email,
        password: values.password,
        display_name: values.display_name,
        accepted_terms: values.accepted_terms,
      })
      router.replace('/dashboard')
    } catch (error) {
      if (isApiError(error)) {
        // `email_already_registered` belongs on the email input, where the user can act on it.
        if (error.code === 'email_already_registered') {
          setError('email', { message: 'An account with this email already exists' })
          return
        }
        if (error.code === 'weak_password') {
          setError('password', { message: error.message })
          return
        }
        // FORMS.md §8 — map every field error the server reported onto its input.
        const fields = error.fieldErrors
        if (fields.length > 0) {
          for (const field of fields) {
            setError(field.field as keyof Values, { message: field.message })
          }
          return
        }
      }
      setFormError(messageFor(error))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2" className="text-xl">
          Create an account
        </CardTitle>
        <CardDescription>Audit a WordPress site you control in minutes.</CardDescription>
      </CardHeader>

      <CardContent>
        <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-4" noValidate>
          {formError ? (
            <Alert variant="destructive" role="alert">
              <AlertDescription className="text-xs">{formError}</AlertDescription>
            </Alert>
          ) : null}

          <Field label="Name" error={errors.display_name?.message} required>
            {(field) => (
              <Input {...field} {...register('display_name')} autoComplete="name" autoFocus />
            )}
          </Field>

          <Field label="Email" error={errors.email?.message} required>
            {(field) => (
              <Input
                {...field}
                {...register('email')}
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
              />
            )}
          </Field>

          <Field
            label="Password"
            hint="At least 12 characters. A memorable passphrase is stronger than a short complex one."
            error={errors.password?.message}
            required
          >
            {(field) => (
              <PasswordInput
                {...field}
                {...register('password')}
                autoComplete="new-password"
              />
            )}
          </Field>

          <Field label="Confirm password" error={errors.confirm?.message} required>
            {(field) => (
              <PasswordInput
                {...field}
                {...register('confirm')}
                autoComplete="new-password"
              />
            )}
          </Field>

          <div className="flex flex-col gap-1.5">
            <label className="flex items-start gap-2.5 text-xs">
              <input
                type="checkbox"
                {...register('accepted_terms')}
                className="mt-0.5 size-4 shrink-0 rounded-sm border-input accent-primary"
                aria-invalid={errors.accepted_terms ? true : undefined}
              />
              <span className="text-muted-foreground">
                I will only scan websites I own or have permission to test.
              </span>
            </label>
            {errors.accepted_terms ? (
              <p role="alert" className="text-xs text-destructive">
                {errors.accepted_terms.message}
              </p>
            ) : null}
          </div>

          <Button type="submit" loading={isSubmitting} className="mt-1 w-full">
            Create account
          </Button>

          <p className="text-center text-xs text-muted-foreground">
            Already have an account?{' '}
            <Link href="/login" className="underline underline-offset-4 hover:no-underline">
              Sign in
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  )
}
