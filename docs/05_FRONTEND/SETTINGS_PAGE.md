# InspectWP - Settings Page

**Project:** InspectWP  
**Document:** Settings Screens  
**Routes:** `/settings/*`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies the settings screens — where a user manages their identity, appearance, notifications, credentials, sessions, and plan.

Settings span two API resources with a deliberate boundary. `../04_API/users.md` owns the account: email, password, role, status, quotas. `../04_API/profile.md` owns preferences: localization, appearance, notifications, accessibility. `../03_DATABASE/profiles.md` §1 explains why they are separate — keeping authentication lightweight while allowing preferences to evolve independently.

The interface presents both as one settings area, because a user does not think in terms of which table a field lives in. What it must not do is blur the security boundary between them: changing a theme is a preference update, and changing a password is a credential operation with entirely different requirements.

---

# 2. Scope

## In Scope

- Section structure and navigation
- Profile identity
- Appearance and accessibility
- Localization
- Notification preferences
- Security: password, sessions, account closure
- Plan and quotas
- API keys (Phase 2)
- Save behaviour and confirmation

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Authentication mechanics | `AUTH_FLOW.md` |
| Form validation | `FORMS.md` |
| Theme mechanics | `THEMING.md` |
| Preference semantics | `../04_API/profile.md` |
| Account operations | `../04_API/users.md` |
| Quota values | `../04_API/RATE_LIMITING.md` §7 |

---

# 3. Section Structure

```
/settings                    →  redirect to /settings/profile
/settings/profile               identity
/settings/appearance            theme, density, accessibility
/settings/localization          time zone, formats, language
/settings/notifications         email preferences
/settings/security              password, sessions, closure
/settings/plan                  plan, quotas, usage
/settings/api-keys              Phase 2
```

## 3.1 Layout

```
┌──────────┬──────────────────┬───────────────────────────────────────┐
│          │  Settings        │  Profile                              │
│ ⬜ Dash   │                  │                                       │
│ 📁 Proj   │  Profile      ●  │  Identity                             │
│ 🌐 Sites  │  Appearance      │  Display name  [ Priya Sharma      ]  │
│ 🔎 Scans  │  Localization    │  First name    [ Priya             ]  │
│ 🛡 Find   │  Notifications   │  Last name     [ Sharma            ]  │
│ 📄 Rep    │  Security        │  Job title     [ Lead Developer    ]  │
│ 📖 KB     │  Plan            │  Company       [ Sharma Digital    ]  │
│          │  API keys   🔒   │                                       │
│ ⚙ Set  ●  │                  │                    [ Save changes ]   │
└──────────┴──────────────────┴───────────────────────────────────────┘
```

Section navigation is a nested layout at `/settings/layout.tsx`, per `ROUTING.md` §9.3. Moving between sections re-renders only the panel.

## 3.2 `/settings` Redirects

```tsx
// app/(app)/settings/page.tsx
import { redirect } from 'next/navigation'
export default function SettingsPage() {
  redirect('/settings/profile')
}
```

A settings landing page listing links the sidebar already shows is a wasted click. `ROUTING.md` §9.3 records the decision.

## 3.3 Sections Are Grouped by What They Do, Not by Which Table They Touch

`display_name` is stored on `profiles` and readable through both `/users/me` and `/profile` (`../04_API/profile.md` §3.4). Password is an account operation. Both appear in settings, in sections a user would expect.

The one place the boundary is preserved visibly is Security, which contains only credential and session operations — because those carry different requirements from every other setting, as §7 shows.

---

# 4. Profile

## 4.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Profile                                                             │
│                                                                      │
│  Identity                                                            │
│  ┌────┐                                                              │
│  │ PS │  [ Change avatar ]   [ Remove ]                               │
│  └────┘                                                              │
│                                                                      │
│  Display name    [ Priya Sharma                              ]       │
│                  Shown throughout InspectWP                           │
│  First name      [ Priya                                     ]       │
│  Last name       [ Sharma                                    ]       │
│  Job title       [ Lead Developer                            ]       │
│  Company         [ Sharma Digital                            ]       │
│                  Used for report attribution                          │
│                                                                      │
│                                              [ Save changes ]        │
│  ──────────────────────────────────────────────────────────────────  │
│  Email address                                                       │
│  priya@agency.example                              🛡 Verified        │
│                                              [ Change email ]        │
└──────────────────────────────────────────────────────────────────────┘
```

## 4.2 Job Title and Company Explain Themselves

`../04_API/profile.md` §3.2 includes these because reports carry a "prepared by" attribution and Phase 2 white-label reporting will need them.

The helper text states the use. A user asked for their job title with no explanation reasonably wonders why a security scanner wants it.

## 4.3 Email Change Is Separated

Email is displayed with its verification status and a separate action, rather than being an editable field in the identity form.

`../04_API/users.md` §6.4 makes an email change a multi-step security operation: the current password is required in the same request, a confirmation is sent to the new address, a security notice is sent to the old one, and the change is not applied until confirmed.

Presenting it as an ordinary text input beside "Job title" would misrepresent it. `FORMS.md` §7 handles the dedicated form.

## 4.4 Unverified Email Is Surfaced Here Too

```
priya@agency.example                          ⚠ Not verified
Verify your address to add websites and run scans.
                                     [ Resend email ]
```

`AUTH_FLOW.md` §4.3 shows the same state as a persistent banner. Repeating it here is deliberate: a user who dismissed the banner mentally will come to settings looking for it.

## 4.5 Pending Email Change

```
priya@agency.example                          🛡 Verified
⏳ Change to priya@newagency.example pending confirmation.
   Expires in 22 hours.               [ Resend ]  [ Cancel ]
```

`../04_API/users.md` §6.4 stores the new address as `pending_email` with a 24-hour token. Showing the pending state prevents a user who missed the email from assuming the change failed and starting over.

---

# 5. Appearance

## 5.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Appearance                                                          │
│                                                                      │
│  Theme                                                               │
│  ┌───────────┐  ┌───────────┐  ┌───────────┐                         │
│  │  ☀        │  │  🌙       │  │  💻       │                         │
│  │  Light    │  │  Dark     │  │  System ● │                         │
│  └───────────┘  └───────────┘  └───────────┘                         │
│                                                                      │
│  Accent colour                                                       │
│  ( ● ) Neutral  ( ) Blue  ( ) Violet  ( ) Emerald  ( ) Amber          │
│  Applies to navigation and focus indicators only. Severity colours    │
│  are never affected.                                                  │
│                                                                      │
│  Table density                                                       │
│  (   ) Compact   ( ● ) Comfortable   (   ) Spacious                   │
│                                                                      │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │ ⬢ Critical │ Environment File Exposure   │ Detected │ 2h ago  │  │
│  │ ⚠ High     │ Missing CSP header          │ Ack'd    │ 2h ago  │  │
│  └────────────────────────────────────────────────────────────────┘  │
│  Live preview                                                         │
│  ──────────────────────────────────────────────────────────────────  │
│  Accessibility                                                       │
│  [   ] High contrast          Increases border and text contrast      │
│  [   ] Reduce motion          Minimizes animation                     │
│                                                                      │
│  Text size    ─────●───────────  100%                                 │
│               87%          150%                                       │
└──────────────────────────────────────────────────────────────────────┘
```

## 5.2 Appearance Changes Apply Immediately

Theme, density, accent, contrast, motion, and text size apply as the user changes them, with no save button.

An appearance control whose effect requires a save is guessing. A user choosing between Comfortable and Spacious needs to see the difference, and the setting is trivially reversible.

Changes are persisted optimistically per `STATE_MANAGEMENT.md` §9.1, since a preference update's outcome is fully determined by the request.

## 5.3 The Live Preview Shows Real Content

The preview renders two findings rows using the actual table components.

A preview of abstract boxes tells a user nothing about whether Compact is too dense to read. Showing real severity badges at the selected density and theme answers the question they are actually asking.

## 5.4 The Accent Constraint Is Explained

`../04_API/profile.md` §3.2 and `THEMING.md` §9.2 confine the accent to navigation indicators, focus rings, and selection states, and forbid it on badges, alerts, and anything conveying risk.

The helper text says so, because a user selecting Amber and seeing no change in their findings table would otherwise think the setting was broken. `THEMING.md` §9.2 gives the reason: Amber overlaps the medium-severity hue, and an accent-coloured badge would be indistinguishable from a severity badge.

## 5.5 Compact Density Is Noted as Desktop-Only

```
(   ) Compact       Desktop only — touch devices use Comfortable
```

`RESPONSIVE_DESIGN.md` §11.2 overrides Compact on touch viewports, because 36px rows fall below the 44px touch minimum.

Stating it prevents a user setting Compact on a laptop and concluding the preference is broken on their tablet.

## 5.6 Accessibility Settings Sit Here, Not in a Separate Section

High contrast, reduced motion, and text size are appearance settings, and a user looking for them will look under Appearance.

Placing them in a separate "Accessibility" section is a common pattern and a mild failure: it treats accessibility as a special case rather than as part of how the interface looks, and it adds a navigation step for the users who most need these controls.

## 5.7 Text Size Scales Everything

`THEMING.md` §7.3 applies `font_scale` at the root, so the entire `rem`-based system scales proportionally — larger text with proportionally larger padding, line heights, and touch targets.

The slider shows a percentage rather than a raw multiplier, because 1.25 means nothing to most users and 125% means something to everyone.

---

# 6. Localization

## 6.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Localization                                                        │
│                                                                      │
│  Time zone       [ 🔍 Asia/Kolkata                          ▾ ]      │
│                  Used for displaying dates and in reports             │
│  Language        [ English                                  ▾ ]      │
│                  More languages are planned                           │
│  Date format     ( ) 2026-07-31   ( ● ) 31/07/2026   ( ) 07/31/2026   │
│  Time format     (   ) 12-hour    ( ● ) 24-hour                       │
│  Week starts     (   ) Sunday     ( ● ) Monday                        │
│                                                                      │
│  Preview     31/07/2026 14:22                                         │
│                                                                      │
│                                              [ Save changes ]        │
└──────────────────────────────────────────────────────────────────────┘
```

## 6.2 Date Format Options Show Real Dates

`( ) 2026-07-31   ( ● ) 31/07/2026   ( ) 07/31/2026`

Rather than `yyyy-MM-dd`, `dd/MM/yyyy`, `MM/dd/yyyy`. The format tokens are meaningful to developers and opaque to everyone else, and the ambiguity between the second and third options is exactly what a user needs to see resolved.

## 6.3 Time Zone Requires an IANA Identifier

`../04_API/profile.md` §3.2 rejects offsets such as `+05:30` with `invalid_timezone`, because an offset cannot represent daylight-saving transitions and would produce wrong timestamps twice a year.

The control is a searchable select over the IANA list, so an invalid value cannot be submitted. The list is lazily loaded, per `PERFORMANCE.md` §4.2 — it is large and needed on one screen.

## 6.4 Time Zone Affects Presentation Only

`../04_API/profile.md` §9 states the binding rule: the API always returns UTC timestamps, and the time zone is applied at render time.

The helper text says the setting is used for display and in reports, which is accurate and sets the right expectation. A user who assumed it changed scan scheduling would be disappointed later — and scheduled scanning is Phase 2 anyway.

## 6.5 Language Has One Option and Says So

`../04_API/profile.md` §3.2 accepts only `en` in Phase 1, with multi-language Knowledge Base support planned for Phase 3.

The select shows one option with "More languages are planned" rather than being hidden. A user for whom language matters can see that the product intends to support it.

---

# 7. Notifications

## 7.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Notifications                                                       │
│                                                                      │
│  [ ✓ ] Email notifications                                            │
│        Master switch. When off, no notification emails are sent.       │
│  ──────────────────────────────────────────────────────────────────  │
│  Scans                                                               │
│  [ ✓ ] Scan completed                                                 │
│  [ ✓ ] Scan failed                                                    │
│                                                                      │
│  Security                                                            │
│  [ ✓ ] New critical findings                                          │
│  [ ✓ ] Security alerts                                                │
│                                                                      │
│  Summaries                                          Phase 2           │
│  [ ✓ ] Weekly summary                                                 │
│  [   ] Monthly summary                                                │
│                                                                      │
│  Product                                                             │
│  [   ] Product updates and announcements                              │
│  ──────────────────────────────────────────────────────────────────  │
│  ⓘ Some emails are always sent: email verification, password           │
│    changes, session security alerts, and account notices.              │
│    [ What is always sent? ]                                           │
│                                                                      │
│                                              [ Save changes ]        │
└──────────────────────────────────────────────────────────────────────┘
```

## 7.2 The Master Switch Preserves Individual Values

`../04_API/profile.md` §3.2 keeps individual flags intact when `email_enabled` is `false`, so re-enabling restores the prior configuration rather than resetting to defaults.

The interface dims the individual switches rather than clearing them, which makes the behaviour visible.

## 7.3 Always-Sent Messages Are Disclosed

`../04_API/profile.md` §8 lists the messages that ignore every preference: email verification, password reset, password change confirmation, email change confirmation and notice, session reuse detection, account suspension, and account closure.

The disclosure is not legal boilerplate. A user who disables all notifications and then receives a password-change email would reasonably think the preference was ignored. Explaining that security notices are exempt — and why — is the honest version of the same fact.

`../04_API/profile.md` §8 states the underlying reason: a user cannot opt out of being told that their password changed, because that would make silent account takeover possible.

## 7.4 Phase 2 Preferences Are Stored Now

Weekly and monthly summaries are accepted and stored in Phase 1 but produce no delivery until the notification subsystem ships, per `../04_API/profile.md` §3.2.

The section is labelled with its phase. Storing the choices early means a user's preferences are honoured from the moment the feature arrives, rather than defaulting to on for everyone.

## 7.5 Product Updates Default to Off

Marketing email is opt-in and remains off after a reset, per `../04_API/profile.md` §7.4.

---

# 8. Security

## 8.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Security                                                            │
│                                                                      │
│  Password                                                            │
│  Last changed 24 July 2026                    [ Change password ]    │
│  ──────────────────────────────────────────────────────────────────  │
│  Active sessions                                                     │
│                                                                      │
│  💻 Windows · Chrome                              This device         │
│     203.0.113.42 · active now                                        │
│                                                                      │
│  📱 iPhone · Safari                                                   │
│     198.51.100.7 · last used 3 hours ago      [ Sign out ]           │
│                                                                      │
│  💻 macOS · Firefox                                                   │
│     203.0.113.42 · last used 2 days ago       [ Sign out ]           │
│                                                                      │
│                                     [ Sign out everywhere ]          │
│  ──────────────────────────────────────────────────────────────────  │
│  Two-factor authentication                          Phase 3           │
│  Add a second step when signing in.                                   │
│  ──────────────────────────────────────────────────────────────────  │
│  Danger zone                                                         │
│  Close account                                                       │
│  Your projects and websites are archived. Scan history, findings,     │
│  and reports are preserved.                                           │
│                                              [ Close account ]       │
└──────────────────────────────────────────────────────────────────────┘
```

## 8.2 Password Change Requires the Current Password

```
┌──────────────────────────────────────────────────────────────────┐
│  Change password                                                 │
│                                                                  │
│  Current password    [ ••••••••••••••••                    ]     │
│  New password        [                                     ]     │
│                      ▮▮▮▮▯  Strong                                │
│                      At least 12 characters                       │
│  Confirm             [                                     ]     │
│                                                                  │
│  [ ✓ ] Sign out other devices                                     │
│        You will stay signed in here.                              │
│                                                                  │
│                          [ Cancel ]  [ Change password ]         │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/users.md` §7.3 requires the current password even though the user holds a valid session, and explains why: a session proves possession, not knowledge, and without this a stolen fifteen-minute access token becomes permanent account takeover.

## 8.3 The Current Session Survives

`../04_API/users.md` §7.2 returns a fresh token pair so the user is not signed out of the tab they just used, and the checkbox label says so explicitly.

`revoke_other_sessions` defaults to `true` because the usual reason to change a password is suspected compromise. Telling the user they will stay signed in here removes the hesitation that would otherwise make them uncheck it.

## 8.4 Session List Is a Security Feature

`../04_API/AUTHENTICATION.md` §11.3 exposes active sessions with device, IP address, and last-used time.

This is how a user detects an unfamiliar device, and it is the reason the endpoint exists. IP addresses are shown to the account owner only and truncated in application logs, per `../04_API/AUTHENTICATION.md` §11.3.

The current session is labelled and has no sign-out button — signing out of the current session belongs in the user menu, not in a list where it looks like one option among several.

## 8.5 Sign Out Everywhere Is Prominent

`../04_API/AUTHENTICATION.md` §11.2 revokes every refresh token and deny-lists every access token.

It is the correct response to a suspected compromise, and a user who suspects one should not have to hunt for it. The confirmation states that they will need to sign in again on every device, including this one.

## 8.6 Account Closure States What Survives

```
┌──────────────────────────────────────────────────────────────────┐
│  Close account                                                   │
│                                                                  │
│  This closes your InspectWP account.                              │
│                                                                  │
│  • You will no longer be able to sign in                          │
│  • Your projects and websites are archived                        │
│  • Scan history, findings, and reports are preserved               │
│  • Contact support if you need to reopen the account               │
│                                                                  │
│  Why are you closing your account? (optional)                     │
│  [ No longer needed                                        ▾ ]    │
│                                                                  │
│  Current password    [ ••••••••••••••••                    ]      │
│                                                                  │
│  Type DELETE MY ACCOUNT to confirm:                                │
│  ┌────────────────────────────────────────────────────────────┐   │
│  │                                                            │   │
│  └────────────────────────────────────────────────────────────┘   │
│                                                                  │
│                          [ Cancel ]  [ Close account ]           │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/users.md` §9.3 makes closure a soft delete with an archival cascade that preserves every Scan Session, Finding Instance, and Report — because `ADR-010` makes them immutable, and immutability a delete request can override is not immutability.

The dialogue says so. Both overstating and understating the consequence would be wrong: claiming permanent erasure would be false, and omitting the archival would leave a user thinking their data was destroyed. `FORMS.md` §9.3 records the principle.

The password and typed confirmation are both required by `../04_API/users.md` §9.1.

## 8.7 The Closure Reason Is Optional

`../04_API/users.md` §9.1 accepts an optional `reason`. It is genuine product feedback, and making it mandatory on a departure form is the kind of friction that produces `other` selected at random.

## 8.8 MFA Is Shown as Planned

`../04_API/AUTHENTICATION.md` §17.2 places TOTP-based MFA in Phase 3. The section appears, disabled, labelled with its phase.

For a security product, showing that MFA is planned is worth more than hiding the gap. A prospective enterprise customer evaluating InspectWP will look for it.

---

# 9. Plan and Quotas

## 9.1 Composition

```
┌──────────────────────────────────────────────────────────────────────┐
│  Plan                                                                │
│                                                                      │
│  Free                                              [ View plans ]    │
│  Billing period 1 July – 1 August 2026                                │
│  ──────────────────────────────────────────────────────────────────  │
│  Usage this period                                                   │
│                                                                      │
│  Full scans              18 of 25                                    │
│  ████████████████░░░░░░  72%                    resets 1 August       │
│                                                                      │
│  Verification scans      34 of 100                                   │
│  ████████░░░░░░░░░░░░░░  34%                    resets 1 August       │
│                                                                      │
│  Report generations      12 of 50                                    │
│  ██████░░░░░░░░░░░░░░░░  24%                    resets 1 August       │
│  ──────────────────────────────────────────────────────────────────  │
│  Limits                                                              │
│                                                                      │
│  Websites                2 of 3                                      │
│  Projects                1 of 1          at limit                    │
│  Concurrent scans        0 of 1                                      │
│  Scan history            90 days visible                             │
└──────────────────────────────────────────────────────────────────────┘
```

## 9.2 Data Comes From One Endpoint

`GET /users/me/quotas`, per `../04_API/users.md` §8.

## 9.3 Periodic and Fixed Limits Are Separated

`../04_API/RATE_LIMITING.md` §7.3 makes the distinction functional rather than cosmetic: exceeding a monthly quota returns `429` and resolves by waiting, while exceeding a website count returns `403` and resolves only by changing something.

Grouping them separately, with reset dates on one group and none on the other, communicates that difference without a paragraph of explanation.

## 9.4 Unlimited Shows Consumption Without a Bar

```
Full scans              312 used
                        Unlimited on your plan
```

`../04_API/users.md` §8.2 returns `limit: null` and `remaining: null` with `unlimited: true` rather than a sentinel integer, and the interface must not compute a percentage from `null`.

Consumption is still shown, because it is useful information even where it is not constrained.

## 9.5 Retention Says "Visible", Not "Kept"

```
Scan history            90 days visible
                        Older scans are preserved and become
                        available if you upgrade.
```

`../04_API/RATE_LIMITING.md` §7.1 states the principle: retention limits visibility, never data. `../03_DATABASE/scan_sessions.md` §18 makes completed scans permanent.

Writing "90 days retained" would imply deletion and would be false. This wording is the same one `ERROR_BOUNDARIES.md` §7.3 uses when a user reaches a scan outside their window, and consistency between the two matters — a user who reads one and then the other should not receive contradictory impressions about whether their history exists.

---

# 10. API Keys — Phase 2

## 10.1 Planned Interface

```
┌──────────────────────────────────────────────────────────────────────┐
│  API keys                                            Phase 2          │
│                                                                      │
│  Programmatic access to the InspectWP API.                            │
│                                                                      │
│  ┌──────────────┬───────────────────────┬──────────┬──────────────┐  │
│  │ Name         │ Key                   │ Scopes   │ Last used    │  │
│  ├──────────────┼───────────────────────┼──────────┼──────────────┤  │
│  │ CI gate      │ iwp_live_7f9a…3c5e    │ 3 scopes │ 2 hours ago  │  │
│  └──────────────┴───────────────────────┴──────────┴──────────────┘  │
│                                                                      │
│                                        [ Create API key ]            │
└──────────────────────────────────────────────────────────────────────┘
```

## 10.2 Constraints Already Fixed

From `../04_API/AUTHENTICATION.md` §17.1:

| Constraint | Interface Consequence |
|------------|----------------------|
| Plaintext shown once at creation | A one-time reveal dialogue with a copy button and a warning |
| Stored as a hash | The list shows a truncated prefix only |
| Scoped | Scope selection at creation |
| Independently revocable | Per-key revoke |
| Cannot call `/auth/*` or manage users | Those scopes are not offered |
| Separate rate limit buckets | Per-key usage shown |

## 10.3 The One-Time Reveal Needs a Real Warning

```
┌──────────────────────────────────────────────────────────────────┐
│  API key created                                                 │
│                                                                  │
│  iwp_live_7f9a2c4e6b8d0f1a3c5e7b9d1f3a5c7e            [📋]        │
│                                                                  │
│  ⚠ This is the only time this key will be shown. Copy it now and   │
│    store it somewhere safe. If you lose it, create a new one.       │
│                                                                  │
│                                              [ Done ]            │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/AUTHENTICATION.md` §17.1 shows the plaintext once and stores only a hash, so recovery is impossible by design. A dialogue that a user dismisses without copying costs them a key, and the warning must be prominent enough to prevent that.

The section is documented now so Phase 2 requires no rework.

---

# 11. Save Behaviour

## 11.1 Two Patterns

| Pattern | Sections |
|---------|----------|
| Immediate | Appearance, accessibility |
| Explicit save | Profile, localization, notifications |

## 11.2 Why Appearance Is Immediate

An appearance control whose effect requires a save is guessing. A user choosing a density needs to see it, the change is trivially reversible, and no correctness depends on it.

## 11.3 Why the Others Are Explicit

Profile identity, localization, and notifications are configuration rather than presentation. A half-typed display name should not be saved on every keystroke, and a notification preference toggled while a user is still deciding should not take effect until they commit.

Localization is the interesting case: it *is* presentation, but the format options are compared against each other before choosing, and the preview provides the immediate feedback without persisting each intermediate selection.

## 11.4 Inline Confirmation, Not a Toast

```
┌──────────────────────────────────────────────────────┐
│  Localization                          ✓ Saved        │
│                                                      │
│  Time zone      [ Europe/Berlin              ▾ ]     │
│                                                      │
│                              [ Save changes ]        │
└──────────────────────────────────────────────────────┘
```

`FORMS.md` §8.5 specifies inline confirmation for settings. A toast pulls attention away from the section the user is editing; an inline marker that fades after a few seconds confirms without interrupting.

## 11.5 Unsaved Changes Are Guarded

```
┌──────────────────────────────────────────────────────────────┐
│  Unsaved changes                                             │
│                                                              │
│  You have unsaved changes in Notifications.                   │
│                                                              │
│              [ Discard ]  [ Keep editing ]                   │
└──────────────────────────────────────────────────────────────┘
```

Navigating away from a dirty form prompts. Settings sections are easy to leave by clicking the section navigation, and losing eighteen notification toggles because of a stray click is a real frustration.

## 11.6 Partial Updates Only

```json
PATCH /api/v1/profile
{ "localization": { "timezone": "Europe/Berlin" } }
```

`../04_API/profile.md` §6.2 merges at the field level within supplied groups, and §4 explains why `PUT` is not offered: under replacement semantics, a request containing only the localization group would reset every other preference to its default.

The interface sends only the changed group, and only the changed fields within it.

## 11.7 Preference Changes Never Affect the Session

`../04_API/profile.md` §6.4 requires that no profile update revokes a token or clears the refresh cookie, because preferences carry no authorization weight.

This distinguishes settings from the Security section, where a password change deliberately does revoke other sessions.

---

# 12. Reset to Defaults

```
┌──────────────────────────────────────────────────────────────────┐
│  Reset appearance to defaults?                                   │
│                                                                  │
│  Theme, accent colour, density, and accessibility settings return  │
│  to their defaults. Your name and other profile details are not    │
│  changed.                                                         │
│                                                                  │
│                          [ Cancel ]  [ Reset ]                   │
└──────────────────────────────────────────────────────────────────┘
```

## 12.1 Identity Cannot Be Reset

`../04_API/profile.md` §7.2 excludes `identity` from every reset, including a full one, and requesting it returns `422 invalid_enum_value`.

The reasoning is worth restating: resetting identity would erase the user's name, avatar, job title, and company — data they supplied rather than a preference with a sensible default. A control offering "restore defaults" should never delete a person's name.

The dialogue says identity is unaffected so the user does not hesitate.

## 12.2 Notification Reset Requires Extra Confirmation

```
┌──────────────────────────────────────────────────────────────────┐
│  Reset notifications to defaults?                                │
│                                                                  │
│  ⚠ This re-enables email notifications, including scan            │
│    completion and security alerts.                                │
│                                                                  │
│    You currently have email notifications turned off.             │
│                                                                  │
│                          [ Cancel ]  [ Reset ]                   │
└──────────────────────────────────────────────────────────────────┘
```

`../04_API/profile.md` §7.4 warns that resetting notifications restores defaults that enable email, so a user who deliberately disabled it will find it back on.

The warning names their current state, and the API records a `profile.notifications_reset` audit event so an unexpected re-enablement is traceable.

---

# 13. Responsive Behaviour

| Element | Mobile |
|---------|--------|
| Section navigation | Horizontally scrollable tabs above the panel |
| Forms | Single column, full-width inputs |
| Form actions | Sticky bottom bar |
| Theme selector | Three cards in a row, icons only |
| Density preview | Single row instead of two |
| Session list | Cards |
| Quota bars | Full width |
| API key list | Cards |

`RESPONSIVE_DESIGN.md` §10.3 makes form actions sticky on mobile, which matters most here — the notifications section has eighteen controls, and its save button would otherwise sit well below the fold.

---

# 14. Settings Rules

| Rule | Rationale |
|------|-----------|
| `/settings` redirects to Profile | An index of links the sidebar shows is a wasted click |
| Sections grouped by function, not by table | Users do not think in resources |
| Security contains only credential and session operations | Those carry different requirements |
| Email change is a separate action | It is a multi-step security operation |
| Job title and company explain their use | Otherwise the request seems arbitrary |
| Appearance applies immediately | A control needing a save is guessing |
| Live preview uses real components | Abstract boxes answer nothing |
| Accent constraint explained | A user selecting Amber sees no badge change |
| Compact noted as desktop-only | Touch overrides it |
| Accessibility sits under Appearance | Not a special case; fewer steps for those who need it |
| Text size shown as a percentage | 1.25 means nothing; 125% means something |
| Date formats shown as real dates | Format tokens are opaque and ambiguous |
| Time zone is an IANA searchable select | Offsets break across daylight saving |
| Master notification switch preserves values | Re-enabling restores prior configuration |
| Always-sent messages disclosed | Otherwise a preference looks ignored |
| Phase 2 preferences stored now | Choices honoured when the feature ships |
| Password change requires the current password | A session proves possession, not knowledge |
| Current session survives a password change | Removes hesitation about revoking others |
| Session list shows device and IP | How a user detects an unfamiliar device |
| Sign out everywhere is prominent | The correct response to a suspicion |
| Closure states exactly what survives | Overstating and understating are both wrong |
| Retention says "visible", not "kept" | Data is preserved; deletion would be false |
| Unlimited shows consumption, no bar | Cannot compute a percentage from `null` |
| Inline confirmation, not a toast | A toast interrupts the section being edited |
| Unsaved changes guarded | Eighteen toggles lost to a stray click |
| Partial updates only | `PUT` would reset omitted groups |
| Preference changes never affect the session | Preferences carry no authorization weight |
| Identity is never reset | A reset should not delete a person's name |
| Notification reset warns about current state | It re-enables email the user turned off |

---

# 15. Summary

The settings area presents two API resources as one coherent surface. `../04_API/users.md` owns the account and `../04_API/profile.md` owns preferences, and the interface groups them by what a user is trying to do rather than by which table a field lives in — while keeping the Security section confined to credential and session operations, because those carry requirements nothing else in settings does.

Appearance settings apply immediately with a live preview built from the real table components, because a control whose effect requires a save is asking the user to guess. Everything else uses explicit save with inline confirmation rather than a toast, since a toast pulls attention away from the section being edited, and a dirty-form guard protects a user who leaves the notifications section by clicking the wrong navigation item.

Three disclosures exist because their absence would make the product look broken. The accent-colour constraint is explained, since a user selecting Amber and seeing no change in their findings table would assume a defect rather than a deliberate restriction protecting the severity signal. The always-sent message list is shown, because a user who disables all notifications and then receives a password-change email would think the preference was ignored — when in fact `../04_API/profile.md` §8 exempts security notices precisely so silent account takeover is impossible. And notification reset warns about the user's current state before re-enabling email they turned off.

Two wordings are chosen carefully and consistently with the rest of the documentation. Account closure states that projects and websites are archived while scan history, findings, and reports are preserved — because `ADR-010` makes them immutable, and both overstating and understating that would mislead. And scan history retention says "90 days visible" rather than "90 days retained", because `../04_API/RATE_LIMITING.md` §7.1 limits visibility rather than data, and the alternative wording would tell a user their audit history was deleted when it was not.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `ROUTING.md`
- `STATE_MANAGEMENT.md`
- `AUTH_FLOW.md`
- `DESIGN_SYSTEM.md`
- `THEMING.md`
- `FORMS.md`
- `ACCESSIBILITY.md`
- `RESPONSIVE_DESIGN.md`
- `ERROR_BOUNDARIES.md`
- `PERFORMANCE.md`
- `../04_API/users.md`
- `../04_API/profile.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/RATE_LIMITING.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/profiles.md`
- `../03_DATABASE/users.md`
- `../03_DATABASE/scan_sessions.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Settings Screens specification |
