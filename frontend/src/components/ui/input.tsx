'use client'

import { forwardRef, useId } from 'react'
import { cn } from '@/lib/utils'

/**
 * Input, Label and Field — docs/05_FRONTEND/DESIGN_SYSTEM.md §9.5 and FORMS.md §6.
 *
 * `Field` EXISTS BECAUSE THE ASSOCIATION IS THE HARD PART. An input, its label, its helper
 * text and its error message have to be linked by id for a screen reader to announce them
 * together — and doing that by hand at every call site is how one form ends up with an
 * unlabelled input.
 *
 * FORMS.md §6 specifies the association; `Field` performs it. `aria-describedby` points at
 * whichever of helper and error is present, and `aria-invalid` is what tells assistive
 * technology the value was rejected. Colour alone would not: DESIGN_SYSTEM.md §4.4 forbids
 * colour as the only signal, and a red border is exactly that.
 */

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, type = 'text', ...props }, ref) => (
    <input
      ref={ref}
      type={type}
      className={cn(
        'h-9 w-full rounded-md border border-input bg-background px-3 text-sm',
        'placeholder:text-muted-foreground',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        'focus-visible:ring-offset-2 focus-visible:ring-offset-background',
        'disabled:cursor-not-allowed disabled:opacity-50',
        'aria-[invalid=true]:border-destructive',
        className,
      )}
      {...props}
    />
  ),
)
Input.displayName = 'Input'

export const Label = forwardRef<
  HTMLLabelElement,
  React.LabelHTMLAttributes<HTMLLabelElement>
>(({ className, ...props }, ref) => (
  <label ref={ref} className={cn('text-sm font-medium', className)} {...props} />
))
Label.displayName = 'Label'

export interface FieldProps {
  label: string
  /** Guidance shown before an error occurs. Kept mounted so the layout does not jump. */
  hint?: string
  error?: string
  required?: boolean
  className?: string
  children: (props: {
    id: string
    'aria-describedby': string | undefined
    'aria-invalid': boolean | undefined
  }) => React.ReactNode
}

export function Field({ label, hint, error, required, className, children }: FieldProps) {
  const id = useId()
  const hintId = `${id}-hint`
  const errorId = `${id}-error`

  // The error wins when both are present: a user who has just been rejected needs the reason,
  // not the original instruction. Both ids are never announced together.
  const describedBy = error ? errorId : hint ? hintId : undefined

  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <Label htmlFor={id}>
        {label}
        {required ? (
          <span className="text-muted-foreground" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </Label>

      {children({
        id,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : undefined,
      })}

      {error ? (
        // `role="alert"` so the message is announced when it appears, rather than only when
        // the user happens to navigate back to the input.
        <p id={errorId} role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : hint ? (
        <p id={hintId} className="text-xs text-muted-foreground">
          {hint}
        </p>
      ) : null}
    </div>
  )
}
