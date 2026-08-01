# InspectWP - Forms

**Project:** InspectWP  
**Document:** Forms & Validation  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines how forms are built in the InspectWP web application: validation with Zod, state with React Hook Form, and the mapping of server-side validation errors back onto the fields that produced them.

The central problem forms solve here is that InspectWP validates twice. The client validates to give immediate feedback; the API validates because `../04_API/API_GUIDELINES.md` §15 makes validation a security boundary and a client is never trusted. Those two validations must agree in vocabulary, and where they disagree — the client cannot know whether a project name is taken, or whether a hostname resolves to a private address — the server's answer must land on the right field rather than in a generic banner.

Getting that mapping right is what separates a form that feels responsive from one that feels like it is arguing with the user.

---

# 2. Scope

## In Scope

- Zod schema authoring and reuse
- React Hook Form configuration
- Field components and their accessibility contract
- Client validation rules
- Server error mapping
- Loading, success, and error states
- Destructive confirmation forms
- The application's form inventory

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Input visual design | `DESIGN_SYSTEM.md` §9.5 |
| Component structure | `COMPONENT_GUIDELINES.md` |
| Mutation caching and invalidation | `STATE_MANAGEMENT.md` |
| Error object structure | `../04_API/ERROR_HANDLING.md` |
| Field-level validation codes | `../04_API/ERROR_HANDLING.md` §6.2 |
| Authentication form flows | `AUTH_FLOW.md` |

---

# 3. Stack

| Concern | Library | Reason |
|---------|---------|--------|
| Form state | React Hook Form | Uncontrolled by default; re-renders only what changed |
| Validation | Zod | One schema produces both runtime validation and the TypeScript type |
| Bridge | `@hookform/resolvers/zod` | Connects the two |
| Fields | shadcn/ui `Form` primitives | Label, description, and error wiring built in |

## 3.1 Why Uncontrolled

React Hook Form keeps values in refs rather than component state, so typing in one field does not re-render the whole form. On the website creation form this is imperceptible; on the notification preferences form with eighteen switches it is the difference between instant and laggy.

## 3.2 One Schema, One Type

```ts
export const createProjectSchema = z.object({
  project_name: z.string().trim().min(1).max(255),
  description: z.string().trim().max(2000).optional(),
})

export type CreateProjectInput = z.infer<typeof createProjectSchema>
```

The type is derived, never written alongside the schema. Two declarations of the same shape drift, and the drift produces a form that compiles while submitting a field the schema rejects.

---

# 4. Schemas

## 4.1 Location

```
features/projects/schemas/
├── createProject.schema.ts
└── updateProject.schema.ts

features/websites/schemas/
├── createWebsite.schema.ts
├── updateWebsite.schema.ts
└── verification.schema.ts

features/auth/schemas/
├── login.schema.ts
├── register.schema.ts
├── resetPassword.schema.ts
└── changePassword.schema.ts

features/findings/schemas/
├── findingStatus.schema.ts
└── falsePositive.schema.ts

lib/validation.ts        shared primitives
```

Schemas live with their feature. Shared primitives live in `lib/validation.ts` because they encode contract rules used by several features.

## 4.2 Shared Primitives

```ts
// lib/validation.ts
import { z } from 'zod'

export const uuidSchema = z.string().uuid('Must be a valid identifier.')

export const emailSchema = z
  .string()
  .trim()
  .toLowerCase()
  .min(1, 'Email address is required.')
  .max(254, 'Email address is too long.')
  .email('Enter a valid email address.')

export const passwordSchema = z
  .string()
  .min(12, 'Password must be at least 12 characters.')
  .max(128, 'Password must be 128 characters or fewer.')

export const noHtmlSchema = z
  .string()
  .refine((v) => !/<[^>]*>/.test(v), 'HTML is not allowed.')

export const websiteUrlSchema = z
  .string()
  .trim()
  .min(1, 'Website URL is required.')
  .max(2048, 'URL is too long.')
  .refine((v) => /^https?:\/\//i.test(v), 'URL must start with http:// or https://')
  .refine((v) => !BLOCKED_HOST_PATTERN.test(v), 'Private and local addresses cannot be scanned.')
```

## 4.3 Schemas Mirror the API Contract Exactly

Every constraint traces to a documented API rule.

| Constraint | Source |
|------------|--------|
| Password minimum 12, maximum 128 | `../04_API/AUTHENTICATION.md` §6.2 |
| Email lowercase, maximum 254 | `../04_API/AUTHENTICATION.md` §6.1 |
| Project name 1–255, trimmed, no HTML | `../04_API/projects.md` §6.3 |
| Description maximum 2000, no HTML | `../04_API/projects.md` §6.1 |
| Website name 1–255, no HTML | `../04_API/websites.md` §5.1 |
| URL scheme `http` or `https` only | `../04_API/websites.md` §6.3 |
| Private and loopback addresses rejected | `../04_API/websites.md` §6.3 |
| False positive note 10–1000 characters | `../04_API/findings.md` §9.2 |
| Status note maximum 1000 characters | `../04_API/findings.md` §8.3 |
| Time zone must be a valid IANA identifier | `../04_API/profile.md` §3.2 |
| `font_scale` between 0.875 and 1.5 | `../04_API/profile.md` §3.2 |

A client constraint stricter than the server's rejects input the API would accept. A looser one produces a round trip that fails, which is the pattern that makes a form feel unresponsive.

## 4.4 The Client Cannot Validate Everything

Three classes of rule are server-only, and the client must not attempt them.

| Rule | Why the Client Cannot Check It |
|------|-------------------------------|
| Project name uniqueness | Requires the user's other projects |
| Website domain uniqueness | Same |
| Hostname resolves to public address space | Requires DNS resolution |
| Password appears in a breach list | Requires the breach dataset |
| Current password is correct | Requires the hash |

`../04_API/websites.md` §6.4 resolves DNS at registration and rejects a public hostname that resolves into private space — the standard DNS-rebinding path into SSRF. No amount of client-side pattern matching substitutes for it.

The client's URL check in §4.2 catches the obvious cases so the user gets immediate feedback on `localhost` or `ftp://`. The authoritative check is the server's, and §7 shows how its answer reaches the field.

---

# 5. Form Setup

## 5.1 Pattern

```tsx
"use client"
export function CreateWebsiteForm({ projectId, onSuccess }: CreateWebsiteFormProps) {
  const form = useForm<CreateWebsiteInput>({
    resolver: zodResolver(createWebsiteSchema),
    mode: 'onBlur',
    reValidateMode: 'onChange',
    defaultValues: {
      project_id: projectId,
      website_name: '',
      primary_url: '',
      default_scan_type: 'full_scan',
    },
  })

  const mutation = useCreateWebsite()

  async function onSubmit(values: CreateWebsiteInput) {
    try {
      const website = await mutation.mutateAsync(values)
      toast.success(`${website.normalized_domain} added.`)
      onSuccess?.(website)
    } catch (error) {
      applyServerErrors(form, error)
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-6" noValidate>
        {/* fields */}
      </form>
    </Form>
  )
}
```

## 5.2 Validation Timing

| Setting | Value | Reason |
|---------|-------|--------|
| `mode` | `onBlur` | Validate when a field is left, not on every keystroke |
| `reValidateMode` | `onChange` | Once a field has an error, clear it as soon as it is fixed |

Validating on every keystroke shows "Email address is required" while a user types the first character of their address, which is both wrong and irritating. Validating only on submit hides three problems until the end. `onBlur` then `onChange` gives feedback at the moment the user has finished with a field, and removes it the moment they correct it.

## 5.3 `noValidate` Is Deliberate

Native browser validation is disabled so that all messages come from Zod. Browser messages are unstyled, inconsistent across browsers, not translatable, and not associated with the field in a way screen readers announce reliably.

`FORMS.md` §6.3 provides the accessible association instead.

---

# 6. Fields

## 6.1 Standard Field

```tsx
<FormField
  control={form.control}
  name="primary_url"
  render={({ field }) => (
    <FormItem>
      <FormLabel>Website URL</FormLabel>
      <FormControl>
        <Input
          {...field}
          type="url"
          inputMode="url"
          autoComplete="url"
          placeholder="https://example.com"
          disabled={mutation.isPending}
        />
      </FormControl>
      <FormDescription>
        The public homepage of the website you want to audit.
      </FormDescription>
      <FormMessage />
    </FormItem>
  )}
/>
```

## 6.2 Reusable Field Components

Repeated patterns are extracted rather than duplicated:

```
components/form/
├── TextField.tsx
├── TextareaField.tsx
├── SelectField.tsx
├── SwitchField.tsx
├── PasswordField.tsx          strength indicator, reveal toggle
├── UrlField.tsx               normalization preview
├── TimezoneField.tsx          searchable IANA list
└── FormActions.tsx            submit and cancel layout
```

`UrlField` shows a live normalization preview, which is a small feature with a real payoff:

```
You entered      HTTPS://WWW.Example.COM/index.php?utm_source=x
Will be stored   https://www.example.com
```

`../04_API/websites.md` §6.1 normalizes aggressively — dropping the query string, the default document, and the default port. Showing the result before submission prevents the user from being surprised that the URL they typed is not the URL they see afterwards, and `../04_API/websites.md` §6.2 keeps `display_url` precisely because users recognize what they typed.

## 6.3 Accessibility Contract

Every field satisfies these, and shadcn/ui's `Form` primitives wire them automatically:

| Requirement | Mechanism |
|-------------|-----------|
| Label associated | `<label for>` matching the input `id` |
| Description associated | `aria-describedby` |
| Error associated | `aria-describedby` including the message id |
| Invalid state exposed | `aria-invalid="true"` |
| Required state exposed | `aria-required="true"` |
| Error announced | `role="alert"` on the message |
| Correct keyboard | `inputMode` and `type` set appropriately |
| Autofill supported | `autoComplete` set correctly |

`autoComplete` is not optional. `autoComplete="current-password"` and `autoComplete="new-password"` are what let a password manager fill and save credentials correctly, and a security product that fights password managers is encouraging weaker passwords.

## 6.4 Error Presentation

```
┌────────────────────────────────────────────────┐
│ Website URL                                    │
│ ┌────────────────────────────────────────────┐ │
│ │ https://internal.example.test              │ │  ← destructive border
│ └────────────────────────────────────────────┘ │
│ ⚠ This host resolves to a private network      │
│   address and cannot be scanned.               │
└────────────────────────────────────────────────┘
```

Messages appear beneath the field, in the destructive tone, with an icon. They are sentences with terminal punctuation, and they say what to do rather than only what is wrong.

| Poor | Better |
|------|--------|
| Invalid | Enter a valid email address. |
| Too short | Password must be at least 12 characters. |
| Error | This host resolves to a private network address and cannot be scanned. |
| Failed | You already monitor example.com in the project "Client A". |

The last example is the API's own message from `../04_API/websites.md` §5.4, which names the existing project so the user's next action is obvious.

---

# 7. Server Error Mapping

## 7.1 The Contract

`../04_API/ERROR_HANDLING.md` §6.3 returns every validation failure at once, with a `details.fields` array carrying a field path, a stable code, a message, and sometimes a constraint:

```json
422 Unprocessable Entity
{
  "error": {
    "code": "validation_failed",
    "category": "validation",
    "details": {
      "fields": [
        {
          "field": "primary_url",
          "code": "blocked_url_target",
          "message": "This host resolves to a private network address and cannot be scanned.",
          "value": "https://internal.example.test"
        }
      ]
    }
  }
}
```

## 7.2 Mapping Implementation

```ts
// lib/forms/applyServerErrors.ts
export function applyServerErrors<T extends FieldValues>(
  form: UseFormReturn<T>,
  error: unknown,
): void {
  if (!(error instanceof ApiError)) {
    toast.error('Something went wrong. Please try again.')
    return
  }

  if (error.code === 'validation_failed' && error.fieldErrors.length > 0) {
    let focused = false
    for (const fieldError of error.fieldErrors) {
      const path = toFormPath(fieldError.field)
      form.setError(path as Path<T>, {
        type: 'server',
        message: fieldError.message,
      }, { shouldFocus: !focused })
      focused = true
    }
    return
  }

  const mapped = FIELD_BY_ERROR_CODE[error.code]
  if (mapped && mapped in form.getValues()) {
    form.setError(mapped as Path<T>, {
      type: 'server',
      message: error.message,
    }, { shouldFocus: true })
    return
  }

  form.setError('root', { type: 'server', message: error.message })
}
```

## 7.3 Field Paths Translate Directly

`../04_API/ERROR_HANDLING.md` §6.4 uses dotted and bracketed paths — `notification_preferences.weekly_summary`, `finding_ids[2]` — which is the same notation React Hook Form uses. `toFormPath` is nearly an identity function, and that is not a coincidence: the API chose the notation partly so this mapping would be trivial.

## 7.4 Business Errors Map to Fields

Some failures are not `validation_failed` but still belong on a specific field:

```ts
const FIELD_BY_ERROR_CODE: Record<string, string> = {
  email_already_registered: 'email',
  project_name_taken:       'project_name',
  website_url_taken:        'primary_url',
  blocked_target:           'primary_url',
  invalid_credentials:      'password',
  weak_password:            'new_password',
  invalid_reset_token:      'root',
  verification_failed:      'root',
}
```

`409 project_name_taken` is a business conflict rather than a validation failure, but from the user's point of view it is a problem with the name field. Showing it there — rather than in a banner above the form — puts the message where the fix happens.

`invalid_credentials` maps to `password` rather than `email`, because `../04_API/AUTHENTICATION.md` §7.4 returns an identical response whether the email is unknown or the password is wrong. Placing the message on the email field would imply the address is the problem, undoing the API's deliberate non-disclosure.

## 7.5 Form-Level Errors

Errors with no field home go to `root`:

```tsx
{form.formState.errors.root ? (
  <Alert variant="destructive" role="alert">
    <AlertTriangle className="size-4" aria-hidden="true" />
    <AlertDescription>{form.formState.errors.root.message}</AlertDescription>
  </Alert>
) : null}
```

## 7.6 Focus Moves to the First Error

`shouldFocus: true` on the first error moves keyboard and screen reader focus to it. Without this, a keyboard user submitting a long form receives errors they must hunt for, and a screen reader user may not learn that submission failed at all.

## 7.7 Unrecoverable Errors Show the Request ID

```tsx
{error?.category === 'infrastructure' ? (
  <Alert variant="destructive" role="alert">
    <AlertDescription>
      Something went wrong on our side. Please try again.
      <span className="mt-1 block font-mono text-2xs text-muted-foreground">
        Reference: {error.requestId}
      </span>
    </AlertDescription>
  </Alert>
) : null}
```

`../04_API/ERROR_HANDLING.md` §10.3 makes the frontend responsible for surfacing `request_id`, because it is the only value that correlates the failure across API and worker logs.

---

# 8. Submission States

## 8.1 States

```
idle  ──►  validating  ──►  submitting  ──►  success
                                   │
                                   └──►  error  ──►  idle
```

## 8.2 During Submission

```tsx
<FormActions>
  <Button type="button" variant="outline" onClick={onCancel} disabled={mutation.isPending}>
    Cancel
  </Button>
  <Button type="submit" disabled={mutation.isPending}>
    {mutation.isPending ? (
      <>
        <Loader2 className="mr-2 size-4 animate-spin" aria-hidden="true" />
        Adding website…
      </>
    ) : (
      'Add website'
    )}
  </Button>
</FormActions>
```

| Rule | Reason |
|------|--------|
| Submit disabled while pending | Prevents duplicate submission |
| Cancel disabled while pending | Cancelling mid-request leaves ambiguous state |
| Fields disabled while pending | Edits during submission are lost silently |
| Button width preserved | Prevents layout shift as the label changes |
| Progressive label | "Adding website…" is more informative than a bare spinner |

The spinner keeps its animation under reduced motion, per `DESIGN_SYSTEM.md` §11.2, because a frozen indicator reads as a hung application.

## 8.3 Duplicate Submission Cannot Occur

Three defences, because each covers a different failure:

**Disabled submit** stops a second click.

**Mutations do not auto-retry** (`STATE_MANAGEMENT.md` §4.1), so a network failure does not silently produce a second request.

**Idempotency keys** on creation (`API_CLIENT.md` §8.4), so even a user-initiated retry cannot create two websites, two scans, or two reports.

`../04_API/API_GUIDELINES.md` §9 explains why the third matters most: a duplicate scan consumes quota and issues a second round of requests to the customer's website.

## 8.4 Success

| Context | Treatment |
|---------|-----------|
| Creation in a dialog | Close the dialog, toast, navigate to the resource |
| Creation on a page | Navigate to the resource, toast |
| Settings update | Inline confirmation on the section, no navigation |
| Destructive action | Close, toast, navigate to the parent |
| Verification success | Replace the form with a success state and a next action |

```tsx
toast.success('Website added', {
  description: `${website.normalized_domain} is ready to verify.`,
  action: {
    label: 'Verify now',
    onClick: () => router.push(`/websites/${website.website_id}/verify`),
  },
})
```

The toast action carries the workflow forward. `../04_API/websites.md` §5.2 creates a website in `pending_verification`, and `../04_API/scans.md` §5.4 will refuse a scan until it is verified — so verification is the only sensible next step, and offering it immediately is better than letting the user find it.

## 8.5 Settings Forms Confirm Inline

```
┌──────────────────────────────────────────────────────┐
│  Localization                          ✓ Saved       │
│                                                      │
│  Time zone      [ Asia/Kolkata            ▾ ]        │
│  Date format    [ dd/MM/yyyy              ▾ ]        │
│                                                      │
│                              [ Save changes ]        │
└──────────────────────────────────────────────────────┘
```

A toast for a settings save pulls the user's attention away from the section they are editing. An inline marker that fades after a few seconds confirms without interrupting. `SETTINGS_PAGE.md` §5 specifies the pattern.

---

# 9. Destructive Confirmation

## 9.1 The Contract Requires Typed Confirmation

`../04_API/projects.md` §12.3 requires the project slug as a deletion confirmation, and `../04_API/websites.md` §10.3 requires the normalized domain. Both documents give the same reason: a plain confirmation dialogue is not enough friction for an operation that removes a client's entire portfolio from view.

## 9.2 Form

```tsx
const schema = z.object({
  confirmation: z.literal(website.normalized_domain, {
    errorMap: () => ({ message: `Type ${website.normalized_domain} to confirm.` }),
  }),
})
```

```
┌─────────────────────────────────────────────────────────┐
│  Delete website                                         │
│                                                         │
│  This removes example.com from your account.             │
│                                                         │
│  Scan history, findings, and reports are preserved and   │
│  can be restored by support.                             │
│                                                         │
│  Type example.com to confirm:                            │
│  ┌───────────────────────────────────────────────────┐  │
│  │                                                   │  │
│  └───────────────────────────────────────────────────┘  │
│                                                         │
│                      [ Cancel ]  [ Delete website ]     │
└─────────────────────────────────────────────────────────┘
```

## 9.3 Consequences Are Stated Accurately

The dialogue says scan history is preserved, because it is. `../04_API/websites.md` §10.3 makes deletion a soft delete that retains every Scan Session, Finding Instance, and Report, per `../03_DATABASE/relationships.md` §15.

Overstating the consequence — "this permanently deletes all data" — would be a lie that discourages a reversible action, and would misrepresent the immutability guarantee the product is built on. Understating it would be worse. The dialogue says exactly what happens.

## 9.4 Submit Stays Disabled Until the Text Matches

```tsx
const confirmation = form.watch('confirmation')
const canDelete = confirmation === website.normalized_domain

<Button type="submit" variant="destructive" disabled={!canDelete || mutation.isPending}>
  Delete website
</Button>
```

This is the one place `watch` is used rather than uncontrolled fields, because the button state genuinely depends on the current value.

---

# 10. Form Inventory

| Form | Endpoint | Notes |
|------|----------|-------|
| Register | `POST /auth/register` | Password strength indicator; terms acceptance required |
| Login | `POST /auth/login` | Lockout countdown from `Retry-After` |
| Forgot password | `POST /auth/password/forgot` | Non-disclosing response |
| Reset password | `POST /auth/password/reset` | Token from URL, consumed and stripped |
| Verify email | `POST /auth/email/verify` | Token from URL, consumed and stripped |
| Create project | `POST /projects` | Name uniqueness is server-side |
| Edit project | `PATCH /projects/{id}` | `If-Match` for optimistic concurrency |
| Delete project | `DELETE /projects/{id}` | Slug confirmation |
| Create website | `POST /websites` | URL normalization preview |
| Edit website | `PATCH /websites/{id}` | URL field is read-only and explains why |
| Delete website | `DELETE /websites/{id}` | Domain confirmation |
| Choose verification method | `POST /websites/{id}/verification` | Method selection |
| Start scan | `POST /scans` | Scan type; gated on verification and quota |
| Change finding status | `POST /findings/{id}/status` | Optional note; no "resolved" option |
| Mark false positive | `POST /findings/{id}/false-positive` | Reason required, note 10–1000 characters |
| Generate report | `POST /scans/{id}/reports` | Type and format default from profile |
| Update profile | `PATCH /profile` | Grouped; partial updates only |
| Change password | `POST /users/me/password` | Current password required |
| Close account | `DELETE /users/me` | Password plus typed confirmation |

## 10.1 The Website URL Field Is Read-Only on Edit

```tsx
<FormItem>
  <FormLabel>Website URL</FormLabel>
  <FormControl>
    <Input value={website.primary_url} readOnly disabled className="font-mono" />
  </FormControl>
  <FormDescription>
    A website URL cannot be changed. To monitor a different URL, add it as a new
    website so that existing scan history stays accurate.
  </FormDescription>
</FormItem>
```

`../04_API/websites.md` §9.4 makes `primary_url` immutable, because scan history carries an implicit assertion about which host was examined and a changed URL would misattribute immutable findings.

The field is shown rather than hidden, with the reason and the remedy. Hiding it would leave a user wondering where the URL went; showing an editable field that returns `422 immutable_field` would waste their time.

## 10.2 The Finding Status Form Has No "Resolved" Option

```tsx
const STATUS_OPTIONS = [
  { value: 'acknowledged', label: 'Acknowledged' },
  { value: 'in_progress',  label: 'In progress' },
]
// resolved is deliberately absent — see ../04_API/findings.md §8.5
```

`../04_API/findings.md` §8.5 makes `resolved` reachable only through a Verification Scan, because a security product that lets users self-declare fixes reports claims rather than observations.

The form offers what the contract permits, and the Verify action sits beside it. Offering a "Resolved" option that always returns `409 invalid_finding_transition` would teach users the product is broken — the rule from `ARCHITECTURE.md` §13 and `COMPONENT_GUIDELINES.md` §13.

## 10.3 The False Positive Note Is Mandatory

```ts
export const falsePositiveSchema = z.object({
  reason: z.enum([
    'not_applicable', 'compensating_control', 'accepted_risk',
    'incorrect_detection', 'test_environment', 'other',
  ]),
  note: z.string().trim()
    .min(10, 'Explain why this is a false positive, in at least 10 characters.')
    .max(1000),
  apply_to_future_scans: z.boolean().default(false),
})
```

`../04_API/findings.md` §9.3 requires the note and explains why: a false positive without an explanation is unreviewable, and a `reason` of `incorrect_detection` recurring on one rule across many websites is a rule defect that should reach maintenance rather than disappearing into a status field.

The form also warns that marking a false positive does not change the current scan's score, per `../04_API/findings.md` §9.5 — a user who expects the score to improve and sees no change will otherwise assume the feature failed.

---

# 11. Form Rules

| Rule | Rationale |
|------|-----------|
| One Zod schema per form; type inferred | Two declarations drift |
| Client constraints mirror API constraints exactly | Stricter rejects valid input; looser wastes a round trip |
| No client attempt at server-only rules | Uniqueness, DNS, and breach checks need server state |
| `mode: 'onBlur'`, `reValidateMode: 'onChange'` | Feedback when a field is finished, cleared when fixed |
| `noValidate` on every form | Browser messages are inconsistent and poorly associated |
| Every field labelled and described accessibly | Screen reader operability |
| `autoComplete` always set | Password managers encourage stronger passwords |
| Server field errors mapped by path | Messages belong where the fix happens |
| Business conflicts mapped to their field | A banner is further from the fix |
| `invalid_credentials` maps to password | Preserves the API's non-disclosure |
| Focus moves to the first error | Keyboard and screen reader users need it |
| `request_id` shown on infrastructure errors | The only diagnostic handle |
| Submit and fields disabled while pending | Prevents duplicates and lost edits |
| Idempotency keys on creation | Duplicate scans consume quota and hit the target |
| Destructive actions require typed confirmation | Contract requirement; real friction |
| Consequences stated accurately | Overstating discourages a reversible action |
| Immutable fields shown read-only with a reason | Hiding confuses; editing wastes time |
| No control for a forbidden transition | An error is not a substitute for a hidden control |

---

# 12. Summary

InspectWP forms pair React Hook Form with Zod so one schema produces both runtime validation and the TypeScript type. Validation runs on blur and re-validates on change, which gives feedback at the moment a user finishes with a field rather than while they are still typing into it.

Client constraints mirror the API's exactly, traced field by field to the resource documents. Where the client cannot validate — project name uniqueness, domain uniqueness, whether a hostname resolves into private address space, whether a password appears in a breach list — it does not try. Those checks need server state, and `../04_API/websites.md` §6.4 resolves DNS specifically because pattern matching cannot detect the rebinding path into SSRF.

The server's answers land on the fields that produced them. `../04_API/ERROR_HANDLING.md` §6.3 returns every field error at once with dotted paths that translate directly into React Hook Form paths, and business conflicts such as `project_name_taken` are mapped to their field rather than to a banner, because the message belongs where the fix happens. `invalid_credentials` maps to the password field rather than the email field, so the interface does not undo the API's deliberate refusal to reveal whether an address is registered.

Two forms are defined as much by what they omit as by what they contain. The website edit form shows the URL read-only with the reason, because scan history carries an assertion about which host was examined. And the finding status form has no "Resolved" option at all, because resolution is reachable only through a Verification Scan — offering a control that reliably returns `409` would teach users the product does not work.

---

# 13. Related Documents

- `README.md`
- `DESIGN_SYSTEM.md`
- `COMPONENT_GUIDELINES.md`
- `STATE_MANAGEMENT.md`
- `API_CLIENT.md`
- `AUTH_FLOW.md`
- `ACCESSIBILITY.md`
- `SETTINGS_PAGE.md`
- `FINDINGS_PAGE.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/websites.md`
- `../04_API/projects.md`
- `../04_API/findings.md`
- `../04_API/profile.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Forms & Validation specification |
