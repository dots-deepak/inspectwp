'use client'

import { forwardRef, useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/**
 * A password field with a reveal toggle.
 *
 * WHY A REVEAL CONTROL IS A SECURITY FEATURE RATHER THAN A CONCESSION.
 * A masked field a user cannot check produces two behaviours, both worse than
 * showing the characters: shorter and simpler passwords, because a long one is
 * hard to type blind, and repeated failed sign-ins that count against the
 * lockout in `RATE_LIMITING.md` §6. NIST SP 800-63B says as much — it recommends
 * allowing the user to see the secret while entering it.
 *
 * IT DEFAULTS TO HIDDEN, and it must. Shoulder-surfing is real, and the user
 * chooses when to expose the value rather than the form choosing for them.
 *
 * THE BUTTON IS NOT IN THE TAB ORDER. `tabIndex={-1}` keeps Tab moving from the
 * password field to the submit button, which is what someone typing credentials
 * expects. The control stays reachable by pointer, and by keyboard through the
 * form's other affordances — a toggle that intercepted Tab would make every
 * sign-in slower for the sake of a control most people never use.
 *
 * `aria-pressed` RATHER THAN A CHANGING LABEL ALONE. The button is a toggle, and
 * announcing its STATE is what tells a screen-reader user whether their password
 * is currently visible — which is the thing they cannot see for themselves.
 *
 * IT NEVER AUTOFILLS FROM THE WRONG FIELD. `autoComplete` is passed through by
 * the caller: `current-password` on sign-in, `new-password` on registration. Get
 * that wrong and a browser offers the saved password in a field meant for a new
 * one, which users accept and then cannot sign in with.
 */
export const PasswordInput = forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, ...props }, ref) => {
  const [visible, setVisible] = useState(false)

  return (
    <div className="relative">
      <Input
        {...props}
        ref={ref}
        type={visible ? 'text' : 'password'}
        // Room for the button, so a long password does not run underneath it.
        className={cn('pr-10', className)}
      />
      <button
        type="button"
        // NOT `submit`. Inside a form an unqualified button submits it, so
        // revealing the password would attempt a sign-in with whatever is typed
        // so far — and on this form that is a failed attempt against the lockout.
        onClick={() => setVisible((value) => !value)}
        tabIndex={-1}
        aria-pressed={visible}
        aria-label={visible ? 'Hide password' : 'Show password'}
        className={cn(
          'absolute right-0 top-0 grid h-full w-10 place-items-center',
          'text-muted-foreground transition-colors duration-fast hover:text-foreground',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          'rounded-r-md',
        )}
      >
        {visible ? (
          <EyeOff className="size-4" aria-hidden="true" />
        ) : (
          <Eye className="size-4" aria-hidden="true" />
        )}
      </button>
    </div>
  )
})
PasswordInput.displayName = 'PasswordInput'
