# InspectWP - Frontend Testing

**Project:** InspectWP  
**Document:** Frontend Testing  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document specifies component testing, hook testing, form testing, accessibility testing, and the Playwright end-to-end layer.

Two decisions shape it. Components are queried by **accessible role** rather than by class or test identifier, which means a component that loses its accessible name fails a functional test rather than only an audit — `README.md` §4.2. And Playwright is a requirement rather than a preference, because three properties can only be observed in a real browser: that no injected script executed, that the CSP blocks what it claims to, and that a `SameSite=Strict` cookie is withheld cross-site.

Roughly 400 component tests and 30 E2E flows.

---

# 2. Scope

## In Scope

- Component testing practice
- Hook testing
- Form testing
- Table and data display testing
- Accessibility testing and its limits
- Routing and route protection
- The authentication flow
- Dashboard and findings pages
- Responsive testing
- Playwright end-to-end flows
- Browser-only security assertions

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Hooks and utilities as pure units | `UNIT_TESTING.md` §9 |
| API contract | `API_TESTING.md` |
| Security assertion content | `../08_SECURITY/VERIFICATION.md` |
| Core Web Vitals targets | `PERFORMANCE_TESTING.md` §9 |
| Component structure | `../05_FRONTEND/COMPONENT_GUIDELINES.md` |

---

# 3. The Layers

```
┌──────────────────────────────────────────────────────────┐
│ Vitest + jsdom · ~400 tests · under 3 minutes             │
│ Components in isolation · hooks · forms · formatters       │
│ No browser · no server · MSW for API responses             │
├──────────────────────────────────────────────────────────┤
│ Playwright · ~30 flows · under 8 minutes                  │
│ Real browsers · real Next.js server · real API             │
│ Journeys · CSP · cookies · no-script-executed              │
└──────────────────────────────────────────────────────────┘
```

## 3.1 The Division

| Question | Layer |
|----------|-------|
| Does this component render the right thing? | Vitest |
| Does this form validate and submit? | Vitest |
| Does this hook behave correctly? | Vitest |
| Can a user complete a journey? | Playwright |
| Does the CSP actually block? | Playwright |
| Is the refresh cookie withheld cross-site? | Playwright |
| Did an injected script execute? | Playwright |

## 3.2 jsdom Is Not a Browser

jsdom implements the DOM API. It does not implement a CSP, does not enforce same-origin policy, does not execute scripts the way a browser does, and does not implement cookie `SameSite` semantics.

So a Vitest test can assert that markup was escaped and cannot assert that nothing executed. `../08_SECURITY/XSS.md` §14.1 is explicit: double-encoded and SVG vectors produce output that looks escaped and runs anyway, and only a real browser distinguishes them.

## 3.3 Thirty E2E Flows, Not Three Hundred

E2E tests are slow, and their value comes from covering journeys rather than cases.

A journey is covered once. Variations of a form's validation belong in Vitest, where they run in milliseconds. `TEST_STRATEGY.md` §3.3's no-duplication rule applies with particular force here, because the cost difference between layers is roughly a thousandfold.

---

# 4. Component Testing

## 4.1 Query by Role

```typescript
// Correct — tests what a user (and a screen reader) perceives
screen.getByRole('button', { name: 'Start scan' })
screen.getByRole('table', { name: 'Findings' })
screen.getByRole('alert')

// Avoid — tests implementation detail
container.querySelector('.btn-primary')
screen.getByTestId('start-scan-button')
```

## 4.2 Why Role Queries Are the Default

`../05_FRONTEND/ACCESSIBILITY.md` §5 requires accessible roles and labels throughout.

A role query means the accessibility requirement and the functional requirement are the same assertion. A component that loses its accessible name breaks a test that says "the user can start a scan", not merely an audit nobody reads — which is the only reliable way accessibility survives refactoring.

## 4.3 Test Identifiers Are a Last Resort

Permitted only where no role or accessible name exists and adding one would be artificial — a decorative container, a chart canvas.

Every use is a small signal that the markup may not be as accessible as intended, so they are reviewed rather than accumulated.

## 4.4 Assert What the User Sees, Not How

```typescript
// Correct
expect(screen.getByRole('status')).toHaveTextContent('3 critical findings')

// Poor — couples to structure
expect(wrapper.find('SeverityBadge').props().count).toBe(3)
```

## 4.5 Severity Rendering Is Asserted Semantically

`../00_OVERVIEW/00_PROJECT_VISION.md` §9 restricts colour to communicating severity, and `../05_FRONTEND/DESIGN_SYSTEM.md` §6 pairs every colour with a text label.

```typescript
it('communicates severity by text, not colour alone', () => {
  render(<FindingRow finding={criticalFinding} />)
  expect(screen.getByText('Critical')).toBeInTheDocument()
})
```

`../05_FRONTEND/ACCESSIBILITY.md` §7's requirement that colour is never the sole carrier of meaning. A test asserting a CSS class would pass while the label was missing.

## 4.6 The `null` Case Is Asserted for Every Numeric Display

```typescript
it('renders a null score as an absence indicator, never zero', () => {
  render(<ScoreCard score={null} />)
  expect(screen.getByText('—')).toBeInTheDocument()
  expect(screen.queryByText('0')).not.toBeInTheDocument()
})
```

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §8.3 and `../08_SECURITY/OUTPUT_ENCODING.md` §5.4. The same invariant is asserted in the scorer — `UNIT_TESTING.md` §6.3 — because either end could break it independently.

A `null` score means "not yet computed". Rendering it as `0` tells a customer their site scored zero when it was never assessed.

## 4.7 API Responses Come From MSW

Mock Service Worker intercepts at the network layer, so components use the real `../05_FRONTEND/API_CLIENT.md` code path rather than a stubbed hook.

Stubbing the hook would skip request construction, error mapping, and retry logic — which is where a meaningful share of frontend defects live.

## 4.8 Loading, Empty, Error, and Success Are All Asserted

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §7 requires all four states for any data-driven component.

| State | Assertion |
|-------|-----------|
| Loading | A skeleton or status region, not a blank area |
| Empty | An explanatory empty state, not a bare table |
| Error | A message with a recovery action |
| Success | The data |

The empty state is the one most often omitted, and `../05_FRONTEND/FINDINGS_PAGE.md` makes it product-relevant: a scan with no findings is a *good* result and must read as one rather than as a failure.

---

# 5. Hook Testing

`UNIT_TESTING.md` §9.2 covers pure hooks. The component-adjacent cases:

## 5.1 Data Hooks Against MSW

| Assertion |
|-----------|
| Loading, success, and error states resolve correctly |
| Cursor pagination advances without duplication |
| A `401` triggers exactly one refresh |
| Query invalidation refetches after a mutation |
| A cancelled request does not update state |

## 5.2 Concurrent Refresh Serialization

Asserted at unit level in `UNIT_TESTING.md` §9.2 and again through the hook, because the consequence is security-relevant.

`../08_SECURITY/AUTHENTICATION.md` §6.5: several racing refresh attempts look like token reuse and revoke the whole family. `../05_FRONTEND/API_CLIENT.md` §9's shared-promise serialization is what prevents a burst of `401`s from logging the user out.

## 5.3 TanStack Query Cache Keys Include the Resource Identity

```typescript
it('does not serve one website\'s findings for another', async () => {
  const { result: a } = renderHook(() => useFindings({ websiteId: 'A' }))
  await waitFor(() => expect(a.current.isSuccess).toBe(true))

  const { result: b } = renderHook(() => useFindings({ websiteId: 'B' }))
  expect(b.current.data).not.toEqual(a.current.data)
})
```

A cache key omitting a filter parameter serves stale results from a different resource. Not a security boundary — the API enforces ownership regardless, per `../08_SECURITY/AUTHORIZATION.md` §5.3 — but a correctness defect that displays one website's findings under another's name, which for this product is a trust problem.

---

# 6. Form Testing

`../05_FRONTEND/FORMS.md` defines the React Hook Form and Zod pattern.

## 6.1 Every Form Asserts Five Things

| # | Assertion |
|---|-----------|
| 1 | Invalid input shows a field-level error |
| 2 | The error is associated with the field via `aria-describedby` |
| 3 | Valid input submits the expected payload |
| 4 | A server `422` maps onto the correct fields |
| 5 | Submission is disabled while in flight |

## 6.2 Server Errors Map Onto Fields

```typescript
it('maps a server field error onto the field', async () => {
  server.use(http.post('*/websites', () => HttpResponse.json({
    error: { code: 'validation_failed', category: 'validation', details: { fields: [
      { field: 'url', code: 'blocked_url_target', message: 'This URL target is not permitted.' }
    ]}}
  }, { status: 422 })))

  render(<AddWebsiteForm />)
  await user.type(screen.getByRole('textbox', { name: 'Website URL' }), 'https://x.example/')
  await user.click(screen.getByRole('button', { name: 'Add website' }))

  expect(await screen.findByText('This URL target is not permitted.')).toBeInTheDocument()
})
```

`../04_API/ERROR_HANDLING.md` §4.1's field array exists to make this mapping mechanical — `API_TESTING.md` §8.6 notes it is why all field errors are returned together.

## 6.3 Client Validation Is Asserted to Mirror the Server

`../08_SECURITY/INPUT_VALIDATION.md` §4.1: client validation has no security value. It has correctness value, and a client that accepts what the server rejects produces a confusing experience.

`SECURITY_TESTING.md` §5.2 asserts the stronger direction — every client-side rule has a server-side counterpart, verified by submitting each invalid value directly to the API.

## 6.4 No Control Exists for a Forbidden Action

```typescript
it('offers no resolve control on a finding', () => {
  render(<FindingDetail finding={finding} />)

  expect(screen.queryByRole('button', { name: /resolve/i })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /dismiss/i })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /edit/i })).not.toBeInTheDocument()
})
```

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §11.2 forbids an interface control for an action the contract does not support, and `ADR-010` makes findings immutable.

`API_TESTING.md` §7.1 asserts the endpoints return `405`. This asserts the interface does not pretend otherwise, and together they close the loop — a control that appears and then fails is worse than no control.

## 6.5 Disabled Controls Explain Themselves

```typescript
it('explains why scanning is unavailable on an unverified website', () => {
  render(<ScanButton website={unverifiedWebsite} />)

  const button = screen.getByRole('button', { name: 'Start scan' })
  expect(button).toBeDisabled()
  expect(button).toHaveAccessibleDescription(/verify.*ownership/i)
})
```

A disabled control with no explanation is a dead end. `../05_FRONTEND/COMPONENT_GUIDELINES.md` §11.3 requires the reason, and asserting the *accessible* description means the explanation reaches assistive technology rather than only a tooltip.

---

# 7. Tables

`../05_FRONTEND/TABLES.md` defines the pattern.

| Assertion |
|-----------|
| Column headers use `<th>` with a scope |
| Sorting sets `aria-sort` on the active column |
| Sorting issues the documented query parameters |
| The next page appends without duplication |
| The empty state renders when there are no rows |
| A row's action set matches what the contract permits |
| Keyboard navigation reaches every interactive cell |
| The table scrolls horizontally without the page scrolling |

## 7.1 Horizontal Overflow Is Contained

`../05_FRONTEND/RESPONSIVE_DESIGN.md` §8: wide content scrolls inside its own container, and the page body never scrolls horizontally.

A findings table with evidence columns is wide by nature, and a page that scrolls sideways on mobile is the most common responsive defect in a data-heavy product.

## 7.2 `aria-sort` Rather Than a Visual Indicator Alone

An arrow glyph communicates sort state to sighted users. `aria-sort` communicates it to everyone, and `../05_FRONTEND/ACCESSIBILITY.md` §8 requires it.

---

# 8. Routing and Route Protection

## 8.1 Route Protection Is Asserted, With Its Limits Stated

| Assertion | Level |
|-----------|-------|
| An unauthenticated visit to a protected route redirects to login | Playwright |
| The intended destination is preserved and restored after login | Playwright |
| An authenticated visit to login redirects to the dashboard | Playwright |
| A non-administrator visiting `/admin` sees no admin data | Playwright |
| Every API call from a route with a forged cookie returns `401` | Playwright |

## 8.2 Middleware Is Not a Security Boundary, and the Test Says So

```typescript
test('a forged refresh cookie yields a shell whose every request fails', async ({ page }) => {
  await page.context().addCookies([{ name: 'refresh_token', value: 'forged', ... }])

  const responses: number[] = []
  page.on('response', r => { if (r.url().includes('/api/v1/')) responses.push(r.status()) })

  await page.goto('/dashboard')

  expect(responses.length).toBeGreaterThan(0)
  expect(responses.every(s => s === 401)).toBe(true)
})
```

`../05_FRONTEND/ROUTING.md` §7.3 is explicit that middleware checks only for the *presence* of a cookie and cannot read the access token, making it a navigation optimization rather than an authorization control.

`../08_SECURITY/SECURITY_ARCHITECTURE.md` §4.4: the authorization boundary is the API and only the API. This test asserts the documented behaviour — a forged cookie gets you a shell that cannot load anything — rather than asserting that middleware blocks, which it does not claim to do.

## 8.3 Search Parameters Are Parsed Before Use

`../05_FRONTEND/ROUTING.md` §6 parses search parameters with Zod.

| Assertion |
|-----------|
| A valid parameter set applies |
| An invalid value falls back to the default rather than crashing |
| An unexpected parameter is ignored |
| A parameter value never reaches markup unparsed |

The last is a reflected-XSS concern — `../08_SECURITY/XSS.md` §7.3 — and the CSP is the backstop if it fails.

---

# 9. Accessibility Testing

## 9.1 Automated: axe-core on Every Page and Component Suite

```typescript
it('has no automatically detectable accessibility violations', async () => {
  const { container } = render(<FindingsPage />)
  expect(await axe(container)).toHaveNoViolations()
})
```

## 9.2 Automated Testing Catches Roughly a Third

Stated plainly because the alternative is treating a green axe run as compliance.

| Caught | Not Caught |
|--------|-----------|
| Missing labels and alt text | A heading order that is valid and incomprehensible |
| Insufficient contrast on static colours | A focus order that jumps across a form |
| Missing form associations | A live region that announces too much or too little |
| Invalid ARIA usage | A keyboard trap in a custom widget |
| Missing document language | Whether an error message is actually useful |

`../05_FRONTEND/ACCESSIBILITY.md` §12.2 makes the same point about contrast: manual verification happens once and then decays, so it needs a cadence rather than a good intention.

## 9.3 Manual Procedures With a Cadence

`TEST_STRATEGY.md` §12:

| Procedure | Cadence | Owner |
|-----------|---------|-------|
| Screen reader pass on a new page | Per page | Frontend |
| Keyboard-only navigation of a new flow | Per flow | Frontend |
| Contrast verification on a design change | Per change | Frontend |
| Full WCAG 2.2 AA audit | Semi-annually | Frontend |

## 9.4 Keyboard Navigation Is Automated Where Possible

```typescript
test('the findings table is fully keyboard navigable', async ({ page }) => {
  await page.goto('/findings')
  await page.keyboard.press('Tab')

  const reached: string[] = []
  for (let i = 0; i < 40; i++) {
    reached.push(await page.evaluate(() => document.activeElement?.getAttribute('aria-label') ?? ''))
    await page.keyboard.press('Tab')
  }

  expect(reached).toContain('Filter by severity')
  expect(reached).toContain('Sort by detected date')
  expect(new Set(reached).size).toBeGreaterThan(5)   // not trapped
})
```

Tab order and traps are automatable. Whether the resulting order is *sensible* is not, which is why §9.3 exists.

## 9.5 Focus Management on Navigation and Modals

| Assertion |
|-----------|
| A route change moves focus to the main heading |
| A modal traps focus while open |
| Closing a modal restores focus to the trigger |
| A destructive confirmation focuses the safe option |

`../05_FRONTEND/ACCESSIBILITY.md` §9. Focus that stays on a removed element leaves a keyboard user with no position at all.

---

# 10. Page-Level Testing

## 10.1 Dashboard

`../05_FRONTEND/DASHBOARD.md`.

| Assertion |
|-----------|
| Score cards render, with `null` as an absence indicator |
| Trend charts render with six months of seeded history |
| A chart with one data point renders without error |
| A chart with no data shows an empty state |
| Charts have accessible text alternatives |
| Recent scans link to their detail pages |
| Widgets load independently; one failure does not blank the page |

The last is `../05_FRONTEND/ERROR_BOUNDARIES.md` §5's per-widget boundary — a dashboard where one failing widget destroys the page is a common and avoidable defect.

## 10.2 Findings Page

`../05_FRONTEND/FINDINGS_PAGE.md`.

| Assertion |
|-----------|
| Findings render grouped by severity |
| Every severity has a text label, not colour alone |
| Confidence is displayed |
| Evidence renders escaped |
| Guidance comes from the knowledge base, not the finding |
| Filters apply and combine |
| The `Passed` state renders as a positive result |
| An empty result reads as good news |
| No resolve, dismiss, or edit control exists |

## 10.3 Guidance Comes From the Knowledge Base

```typescript
it('renders guidance from the knowledge base, not from the finding', () => {
  render(<FindingDetail finding={finding} knowledgeBase={kbEntry} />)

  expect(screen.getByText(kbEntry.recommendation)).toBeInTheDocument()
  expect(finding).not.toHaveProperty('recommendation')
})
```

`../03_DATABASE/DATABASE_SCHEMA.md` §9 forbids storing description or recommendation on a finding, and `ADR-008`/`ADR-009` separate the knowledge base from detection logic.

Asserting the finding object *lacks* the field catches a future contributor who adds it as a convenience — which would silently break the versioned-guidance property that makes reports reproducible.

## 10.4 Report Page

| Assertion |
|-----------|
| The report renders from API data |
| **No iframe or injected HTML from the artifact** |
| Download triggers an authenticated request |
| Sharing controls appear only for the owner |
| Expiry is required when creating a share link |
| A `generating` report shows progress, not a broken download |

## 10.5 The Report Artifact Is Never Embedded

```typescript
it('renders the report from API data and embeds no artifact', () => {
  const { container } = render(<ReportPage report={report} sections={sections} />)

  expect(container.querySelector('iframe')).toBeNull()
  expect(container.innerHTML).not.toContain('<!DOCTYPE')
})
```

`../05_FRONTEND/REPORT_PAGE.md` §6.2 and `../08_SECURITY/XSS.md` §5.5. Embedding the artifact would execute scanned-site content in the application's origin, with access to the DOM and the in-memory access token.

`../08_SECURITY/HEADERS.md` §5.7's `frame-src 'none'` is the browser-level enforcement; this is the component-level assertion, and `SECURITY_TESTING.md` §7.3 verifies the CSP actually blocks.

## 10.6 Settings Page

| Assertion |
|-----------|
| Profile updates submit correctly |
| A password change requires the current password |
| Sessions list with recognisable metadata |
| Revoking a session removes it |
| A deletion request warns about the grace period |
| Data export requests submit and explain delivery |

The grace period warning is required by `../08_SECURITY/PRIVACY.md` §8.2 — it must be disclosed at the point of deletion so the user knows their data is not yet gone.

---

# 11. Playwright End-to-End

## 11.1 The Thirty Flows

| # | Flow |
|---|------|
| 1 | Register → verify email → land on the dashboard |
| 2 | Login → dashboard |
| 3 | Login with wrong credentials → uniform error |
| 4 | Password reset end to end |
| 5 | Logout → protected route redirects |
| 6 | Session survives a page reload |
| 7 | Access token expiry triggers a transparent refresh |
| 8 | Create a project |
| 9 | Add a website → verification instructions |
| 10 | Verify a website |
| 11 | Attempt to scan an unverified website → blocked with a reason |
| 12 | Start a scan → progress → completion |
| 13 | View findings for a completed scan |
| 14 | Filter and sort findings |
| 15 | Paginate findings across three pages |
| 16 | Open a finding and read its knowledge base guidance |
| 17 | Generate an executive report |
| 18 | Download a PDF report |
| 19 | Create a share link with expiry |
| 20 | Open a share link unauthenticated |
| 21 | An expired share link returns not-found |
| 22 | Change a password → other sessions end |
| 23 | Revoke a session from the settings page |
| 24 | Request a data export |
| 25 | Request deletion → cancel it |
| 26 | Free plan quota exhaustion → upgrade prompt |
| 27 | Toggle the theme; it persists |
| 28 | Mobile viewport: complete flow 12 |
| 29 | Keyboard-only: complete flow 12 |
| 30 | A hostile-evidence report renders with no script execution |

## 11.2 Flow 7 Is the One Most Likely to Be Broken by a Refactor

```typescript
test('an expired access token refreshes transparently', async ({ page }) => {
  await login(page)
  await page.clock.fastForward('16:00')          // past the 15-minute lifetime

  await page.getByRole('link', { name: 'Findings' }).click()

  await expect(page.getByRole('table', { name: 'Findings' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Sign in' })).not.toBeVisible()
})
```

`../05_FRONTEND/AUTH_FLOW.md` §6. The user must never see a login screen because a token expired mid-session, and this is a whole-stack property no unit test can express.

## 11.3 Flow 30 Is the Property Assertion

```typescript
test('a report containing hostile evidence executes nothing', async ({ page }) => {
  const violations: string[] = []
  page.on('console', m => { if (m.text().includes('XSS')) violations.push(m.text()) })
  page.on('dialog', d => { violations.push('dialog'); d.dismiss() })
  const requests: string[] = []
  page.on('request', r => { if (!r.url().startsWith(BASE)) requests.push(r.url()) })

  await page.goto(`/reports/${hostileEvidenceReportId}`)
  await expect(page.getByRole('heading', { name: 'Security Report' })).toBeVisible()

  expect(violations).toEqual([])
  expect(requests).toEqual([])
})
```

`../08_SECURITY/XSS.md` §14.1: this asserts the property rather than the implementation. Entity-presence checks pass while a double-encoded or SVG vector executes.

The `requests` assertion matters as much as the console one — a successful injection whose exfiltration is blocked still tried, and catching the attempt is what proves `connect-src` is doing its job.

## 11.4 Flows 28 and 29 Cover the Same Journey Differently

Flow 12 is the core journey. Running it at a mobile viewport and again with keyboard only is cheaper than writing separate mobile and keyboard suites, and it exercises the paths users actually take.

`../05_FRONTEND/RESPONSIVE_DESIGN.md` and `../05_FRONTEND/ACCESSIBILITY.md` both require the full journey to work, not merely the pages to render.

## 11.5 No `sleep`, Ever

`TEST_DATA.md` §11.4. Playwright's auto-waiting covers most cases; the rest use an explicit condition.

A scan completing is waited on by polling the status region until it reads completed, with a timeout — never by sleeping for what a scan usually takes.

## 11.6 Browser Matrix

| Browser | When |
|---------|------|
| Chromium | Every run |
| Firefox | Nightly and release |
| WebKit | Nightly and release |
| Chromium mobile viewport | Every run, flow 28 |

Chromium on every run keeps the merge check fast. The full matrix nightly catches engine-specific defects without paying for them on every push.

---

# 12. Browser-Only Security Assertions

`SECURITY_TESTING.md` §7 owns these. Listed here because they run in this layer.

| Assertion |
|-----------|
| An injected script without the CSP nonce does not execute |
| A `fetch` to an external origin is blocked by `connect-src` |
| An injected `<base>` tag has no effect |
| The CSP nonce differs between two page loads |
| The refresh cookie is not sent on a cross-site navigation |
| The refresh cookie is absent from requests to data endpoints |
| Following an external link yields an authenticated session with no login prompt |
| The access token is absent from `localStorage` and `sessionStorage` |
| An HTML report downloads as an attachment rather than rendering inline |

## 12.1 The Cross-Site Cookie Pair

`../08_SECURITY/CSRF.md` §5.4's trade, asserted in both directions.

`SameSite=Strict` withholds the cookie on cross-site navigation, which is the CSRF defence. Its cost is that a user following an external link arrives without the cookie on that navigation — and `../05_FRONTEND/AUTH_FLOW.md` §7 absorbs it by making a same-site refresh call.

Asserting only the first would leave the second free to regress into a login prompt for anyone arriving from an email.

---

# 13. Rules

| Rule |
|------|
| Query by accessible role; test identifiers are a last resort and are reviewed |
| jsdom cannot assert that nothing executed; use a browser |
| Thirty E2E flows, covering journeys rather than cases |
| Severity is asserted by text label, never by colour class |
| `null` is asserted to render as an absence indicator, never `0` |
| API responses come from MSW so the real client code path runs |
| Loading, empty, error, and success are all asserted |
| An empty findings result is asserted to read as good news |
| Concurrent refresh serialization is asserted |
| Query cache keys are asserted to include resource identity |
| Every form asserts validation, association, payload, server mapping, and in-flight state |
| Client validation is asserted to mirror the server |
| **No control exists for an action the contract forbids** |
| Disabled controls are asserted to carry an accessible explanation |
| Tables assert header scope, `aria-sort`, and contained horizontal overflow |
| Middleware is asserted as a navigation aid, not a boundary |
| Search parameters are asserted parsed before use |
| axe-core runs on every page and component suite |
| Automated accessibility coverage is stated as partial |
| Screen reader and keyboard passes are manual with a named cadence |
| Focus management is asserted on navigation and modals |
| Guidance is asserted to come from the knowledge base, and findings to lack it |
| **The report artifact is asserted never embedded** |
| The deletion grace period is asserted disclosed |
| Token refresh transparency is an E2E flow |
| A hostile-evidence report asserts no execution **and** no outbound request |
| The core journey is repeated at mobile viewport and keyboard-only |
| No `sleep` anywhere; conditions with timeouts |
| Chromium on every run; the full matrix nightly |

---

# 14. Summary

Two decisions carry this document. Querying by accessible role rather than by class or test identifier means the accessibility requirement and the functional requirement become the same assertion — a component that loses its accessible name fails a test that says "the user can start a scan", which is the only way accessibility survives repeated refactoring. And Playwright is required rather than preferred, because jsdom implements the DOM API without implementing a CSP, same-origin policy, script execution semantics, or cookie `SameSite` behaviour. A Vitest test can prove markup was escaped; only a browser can prove nothing ran, and double-encoded and SVG vectors produce output that satisfies the first while failing the second.

The E2E layer is deliberately small — thirty flows covering journeys rather than cases — because the cost difference between layers is roughly a thousandfold, so form-validation variations belong in Vitest and only whole-stack properties justify a browser. Two flows earn their place specifically. Transparent token refresh asserts that a user never sees a login screen because a token expired mid-session, which is a property no unit test can express and the one most likely to break in a refactor of the API client. And the hostile-evidence report flow asserts both that no script executed *and* that no outbound request was attempted — the second matters as much as the first, because a blocked exfiltration still means something tried, and catching the attempt is what proves `connect-src` is working rather than merely configured.

Several assertions exist to keep the product honest rather than merely functional. Severity is asserted by text label, so colour is never the sole carrier of meaning. `null` is asserted to render as an absence indicator at both ends of the stack, because a score of `0` tells a customer their site scored zero when it was never assessed. An empty findings result is asserted to read as good news, since a clean scan is a positive outcome and a bare table reads as a failure. And guidance is asserted to come from the knowledge base while the finding object is asserted to *lack* the field — which catches a future contributor adding it as a convenience and silently breaking the versioned-guidance property that makes reports reproducible.

Two assertions close loops opened elsewhere. No interface control exists for an action the contract forbids, which pairs with the API-level `405` assertions — a control that appears and then fails is worse than no control. And the report artifact is asserted never embedded, which pairs with `frame-src 'none'` in the CSP: embedding it would execute scanned-site content in the application's origin with access to the DOM and the in-memory token.

Finally, accessibility coverage is stated as partial rather than implied complete. axe-core catches missing labels, contrast, and invalid ARIA; it does not catch a heading order that is valid and incomprehensible, a focus order that jumps across a form, or whether an error message is actually useful. Those get named manual procedures with a cadence, because manual verification without one happens once and then decays.

---

# 15. Related Documents

- `README.md`
- `TEST_STRATEGY.md`
- `TEST_DATA.md`
- `UNIT_TESTING.md`
- `API_TESTING.md`
- `SECURITY_TESTING.md`
- `PERFORMANCE_TESTING.md`
- `../00_OVERVIEW/00_PROJECT_VISION.md`
- `../01_ARCHITECTURE/DECISIONS.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/ERROR_HANDLING.md`
- `../05_FRONTEND/API_CLIENT.md`
- `../05_FRONTEND/AUTH_FLOW.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/DESIGN_SYSTEM.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../05_FRONTEND/FORMS.md`
- `../05_FRONTEND/TABLES.md`
- `../05_FRONTEND/ACCESSIBILITY.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../05_FRONTEND/RESPONSIVE_DESIGN.md`
- `../05_FRONTEND/DASHBOARD.md`
- `../05_FRONTEND/FINDINGS_PAGE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/SETTINGS_PAGE.md`
- `../08_SECURITY/AUTHENTICATION.md`
- `../08_SECURITY/AUTHORIZATION.md`
- `../08_SECURITY/CSRF.md`
- `../08_SECURITY/HEADERS.md`
- `../08_SECURITY/XSS.md`
- `../08_SECURITY/OUTPUT_ENCODING.md`
- `../08_SECURITY/INPUT_VALIDATION.md`
- `../08_SECURITY/PRIVACY.md`
- `../08_SECURITY/SECURITY_ARCHITECTURE.md`
- `../08_SECURITY/VERIFICATION.md`

---

# 16. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Frontend Testing specification |
