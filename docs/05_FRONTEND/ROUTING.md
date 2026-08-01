# InspectWP - Frontend Routing

**Project:** InspectWP  
**Document:** Routing & Navigation  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document defines the URL structure of the InspectWP web application, how routes are grouped and protected, and how a user moves between screens.

Routing is more consequential than it appears in a security product. A URL is what a user bookmarks, what they paste into a ticket, and what they send to a colleague. `../04_API/projects.md` §7.3 and `../04_API/websites.md` §7 make slugs immutable specifically so links keep working after a rename — a decision that only pays off if the frontend builds URLs from stable identifiers.

The App Router is used exclusively. The Pages Router is not present anywhere in the application.

---

# 2. Scope

## In Scope

- The complete route map
- Route groups and their layouts
- Public, authentication, and protected routes
- Dynamic segments and identifier strategy
- Nested layouts and tab navigation
- Middleware responsibilities
- Search parameters as state
- Navigation flow and breadcrumbs

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Authentication mechanics | `AUTH_FLOW.md` |
| Data fetching within a route | `STATE_MANAGEMENT.md` |
| Layout composition detail | `ARCHITECTURE.md` §8 |
| Screen content | The screen documents |
| Mobile navigation | `RESPONSIVE_DESIGN.md` §7 |

---

# 3. Route Map

```
/                                    landing                    public
/knowledge-base                      article index              public
/knowledge-base/[kbId]               article                    public
/security-checks                     rule catalog               public

/login                               sign in                    auth
/register                            create account             auth
/verify-email                        confirm address            auth
/forgot-password                     request reset              auth
/reset-password                      complete reset             auth

/dashboard                           overview                   protected
/projects                            project list               protected
/projects/[projectId]                project detail             protected
/websites                            website list               protected
/websites/[websiteId]                website overview           protected
/websites/[websiteId]/scans          scan history               protected
/websites/[websiteId]/findings       website findings           protected
/websites/[websiteId]/reports        website reports            protected
/websites/[websiteId]/verify         ownership verification     protected
/scans/[scanId]                      scan detail                protected
/scans/[scanId]/compare              scan comparison            protected
/findings                            all findings               protected
/findings/[findingId]                finding detail             protected
/reports                             report list                protected
/reports/[reportId]                  report viewer              protected
/settings                            → /settings/profile        protected
/settings/profile                    identity                   protected
/settings/appearance                 theme and density          protected
/settings/notifications              notification preferences   protected
/settings/security                   password and sessions      protected
/settings/api-keys                   API keys (Phase 2)         protected
/admin/users                         account management         administrator
/admin/security-checks               rule administration        administrator
/admin/knowledge-base                article authoring          administrator
```

Every route corresponds to something the API exposes. There is no screen assembled from unrelated calls to work around a missing endpoint — `README.md` §10 makes that an API gap rather than a frontend problem.

## 3.1 Route to API Mapping

| Route | Primary Endpoints |
|-------|-------------------|
| `/dashboard` | `GET /projects`, `GET /projects/{id}/summary`, `GET /websites`, `GET /users/me/quotas` |
| `/projects/[projectId]` | `GET /projects/{id}`, `GET /projects/{id}/summary`, `GET /projects/{id}/websites` |
| `/websites/[websiteId]` | `GET /websites/{id}`, `GET /websites/{id}/overview` |
| `/websites/[websiteId]/scans` | `GET /websites/{id}/scans` |
| `/websites/[websiteId]/findings` | `GET /websites/{id}/findings` |
| `/websites/[websiteId]/verify` | `GET`/`POST /websites/{id}/verification`, `POST .../check` |
| `/scans/[scanId]` | `GET /scans/{id}`, `GET /scans/{id}/summary`, `GET /scans/{id}/findings` |
| `/scans/[scanId]/compare` | `GET /scans/{id}/comparison` |
| `/findings` | `GET /findings` |
| `/findings/[findingId]` | `GET /findings/{id}`, `/evidence`, `/guidance` |
| `/reports/[reportId]` | `GET /reports/{id}`, `GET /reports/{id}/download` |
| `/knowledge-base/[kbId]` | `GET /knowledge-base/{kbId}` |
| `/settings/*` | `GET`/`PATCH /profile`, `GET`/`PATCH /users/me`, `GET /auth/sessions` |

---

# 4. Route Groups

Route groups organize the file tree and attach distinct layouts without appearing in URLs.

```
app/
├── (public)/
│   ├── layout.tsx                marketing header · footer
│   ├── page.tsx                  →  /
│   ├── knowledge-base/
│   │   ├── page.tsx              →  /knowledge-base
│   │   └── [kbId]/page.tsx       →  /knowledge-base/{kbId}
│   └── security-checks/
│       └── page.tsx              →  /security-checks
│
├── (auth)/
│   ├── layout.tsx                centred card · logo · no navigation
│   ├── login/page.tsx            →  /login
│   ├── register/page.tsx         →  /register
│   ├── verify-email/page.tsx     →  /verify-email
│   ├── forgot-password/page.tsx  →  /forgot-password
│   └── reset-password/page.tsx   →  /reset-password
│
└── (app)/
    ├── layout.tsx                AppShell · sidebar · header
    ├── dashboard/page.tsx        →  /dashboard
    ├── projects/
    ├── websites/
    ├── scans/
    ├── findings/
    ├── reports/
    ├── settings/
    └── admin/
```

## 4.1 Why Three Groups

Each group has a fundamentally different chrome, and the difference is functional rather than cosmetic.

| Group | Layout | Reason |
|-------|--------|--------|
| `(public)` | Marketing header, footer, sign-in call to action | Reached by unauthenticated visitors and search engines |
| `(auth)` | Centred card, no navigation | Navigation would offer links the visitor cannot use |
| `(app)` | Sidebar, header, user menu | The working application |

The `(auth)` group deliberately omits navigation. A sign-in page with a sidebar linking to `/dashboard` invites a click that returns the user to the sign-in page, which reads as a broken application.

## 4.2 Groups Do Not Nest Protection

Route groups are an organizational device, not a security boundary. Protection comes from middleware (§7) and from server-side authorization on every API request. A route inside `(app)` is not protected *because* of the group — it is protected because middleware matches its path and because the API enforces ownership on every call.

Relying on a folder name for access control would be client-side authorization, which is not authorization.

---

# 5. Public Routes

| Route | Content | Rendering |
|-------|---------|-----------|
| `/` | Product landing page | Static |
| `/knowledge-base` | Article index, filterable by category and severity | Static, revalidated hourly |
| `/knowledge-base/[kbId]` | Full article | Static, revalidated hourly |
| `/security-checks` | Rule catalog grouped by category | Static, revalidated hourly |

## 5.1 Why the Knowledge Base Is Public

`../04_API/AUTHENTICATION.md` §14 makes the Knowledge Base and rule catalog publicly readable, and `../04_API/knowledge_base.md` §3.1 explains why: the rule catalog is published capability documentation, and security guidance is general knowledge rather than customer data.

The frontend exposes both without authentication for three reasons.

**Evaluation.** A prospective customer can see exactly which checks InspectWP performs before creating an account.

**Discoverability.** Static, indexable articles on HSTS, XML-RPC exposure, and directory listing are genuine acquisition surface for a security product.

**Report links.** A report shared with a client contains references to Knowledge Base articles. Those links must resolve for a reader who has no InspectWP account.

## 5.2 No Tenant Data Is Reachable

Public routes render only global content. There is no public route that accepts a website, scan, finding, or report identifier. `../04_API/knowledge_base.md` §11.1 notes these are the only resources with no ownership dimension, which is exactly what makes public rendering safe.

## 5.3 Static Generation

```tsx
// app/(public)/knowledge-base/[kbId]/page.tsx
export const revalidate = 3600

export async function generateStaticParams() {
  const { data } = await fetchKnowledgeBaseIndex()
  return data.map((article) => ({ kbId: article.knowledge_base_id }))
}

export async function generateMetadata({ params }) {
  const { kbId } = await params
  const article = await fetchKnowledgeBaseArticle(kbId)
  return {
    title: article.title,
    description: article.short_description,
    openGraph: { title: article.title, description: article.short_description },
  }
}
```

Hourly revalidation matches the `public, max-age=3600` directive in `../04_API/knowledge_base.md` §9. Articles change infrequently, so the vast majority of requests are served without touching the API.

---

# 6. Authentication Routes

| Route | Purpose | Redirect When Authenticated |
|-------|---------|----------------------------|
| `/login` | Sign in | → `/dashboard` |
| `/register` | Create an account | → `/dashboard` |
| `/verify-email` | Confirm an address from an emailed token | Stays; verification is valid while signed in |
| `/forgot-password` | Request a reset link | → `/dashboard` |
| `/reset-password` | Complete a reset from an emailed token | Stays; a signed-in user may still be completing a reset |

## 6.1 Token-Bearing Routes

`/verify-email` and `/reset-password` receive tokens as search parameters:

```
/verify-email?token=evt_7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d
/reset-password?token=prt_4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c
```

Two rules apply.

**The token is submitted immediately and never persisted.** It is read from the URL, posted to the API, and discarded. It is not written to `localStorage`, `sessionStorage`, or a cookie.

**The URL is replaced after submission.** `router.replace('/verify-email')` removes the token from the address bar and from browser history, so a shared screenshot or a back-button press does not expose a live credential.

## 6.2 Redirect Preservation

An unauthenticated request to a protected route preserves the intended destination:

```
GET /findings?severity=critical
      │
      ▼
No session
      │
      ▼
→ /login?redirect=%2Ffindings%3Fseverity%3Dcritical
      │
      ▼
Sign in succeeds
      │
      ▼
→ /findings?severity=critical
```

The `redirect` parameter is validated before use: it must be a relative path beginning with a single `/`, must not begin with `//`, and must not contain a scheme. An unvalidated redirect parameter is an open redirect, which turns the sign-in page into a phishing relay. `AUTH_FLOW.md` §8 specifies the validation.

---

# 7. Middleware

## 7.1 Responsibilities

```ts
// middleware.ts
export const config = {
  matcher: [
    '/dashboard/:path*',
    '/projects/:path*',
    '/websites/:path*',
    '/scans/:path*',
    '/findings/:path*',
    '/reports/:path*',
    '/settings/:path*',
    '/admin/:path*',
    '/login',
    '/register',
    '/forgot-password',
  ],
}
```

Middleware performs three checks:

| Check | Behaviour |
|-------|-----------|
| Protected route without a refresh cookie | Redirect to `/login?redirect=...` |
| Authentication route with a refresh cookie | Redirect to `/dashboard` |
| Security headers | Applied to every matched response |

## 7.2 What Middleware Can and Cannot Know

Middleware runs on the edge and can read cookies. It **cannot** read the access token, which lives in browser memory by design (`../04_API/AUTHENTICATION.md` §3.4).

It therefore checks only for the **presence** of the `inspectwp_refresh` cookie. It does not validate it, decode it, or determine the user's role.

```
Middleware knows        a refresh cookie exists
Middleware does not know whether it is valid
                        who the user is
                        what role they hold
                        whether their email is verified
```

## 7.3 Why Presence-Only Checking Is Correct

This is the most important thing to understand about routing security in this application.

Middleware is a **navigation optimization**, not an authorization mechanism. Its purpose is to avoid rendering an application shell for a visitor who obviously has no session, so they land on the sign-in page instead of a flash of empty dashboard.

Real authorization happens twice, and neither involves middleware:

**At the API, on every request.** `../04_API/AUTHENTICATION.md` §13 runs six ordered stages — authenticate, role, email verification, ownership, plan, state — and re-derives ownership from the database each time. A forged cookie reaches an API that refuses it.

**In the client, on session resolution.** `AUTH_FLOW.md` §6 validates the session by exchanging the refresh cookie for an access token. A cookie that fails produces an immediate redirect.

A user who fabricates a cookie value gets past middleware and reaches a shell whose every data request returns `401`. They see nothing. Attempting stronger checks in middleware would mean either validating the refresh token on every navigation — adding a round trip to each page load — or putting role claims in a readable cookie, which is client-controlled data and therefore not a basis for authorization.

## 7.4 Administrator Routes

`/admin/*` is matched by middleware for session presence only. Role enforcement is server-side: `../04_API/AUTHENTICATION.md` §12.2 returns `403 permission_denied` to non-administrators.

The client additionally hides administrator navigation for non-administrators. That is an interface courtesy — showing a menu item that always produces a permission error is poor design, per `ARCHITECTURE.md` §13. It is not a control.

## 7.5 Security Headers

```ts
response.headers.set('X-Frame-Options', 'DENY')
response.headers.set('X-Content-Type-Options', 'nosniff')
response.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin')
response.headers.set('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
```

The Content-Security-Policy is set in `next.config.ts` rather than middleware, since it requires nonce coordination with the framework. `../08_SECURITY/` owns the full policy.

A security auditing product whose own application is missing security headers would be an embarrassment, and `../00_OVERVIEW/00_PROJECT_VISION.md` §8 requires InspectWP to follow security best practices itself.

---

# 8. Dynamic Routes

## 8.1 Identifier Strategy

| Segment | Identifier | Reason |
|---------|-----------|--------|
| `[projectId]` | UUID | `ADR-005`; matches the API path |
| `[websiteId]` | UUID | Same |
| `[scanId]` | UUID | Same |
| `[findingId]` | UUID | Same |
| `[reportId]` | UUID | Same |
| `[kbId]` | `KB-HDR-001` | `../04_API/knowledge_base.md` §5.3 |

UUIDs are used because they are what the API accepts. Routing on a slug would require an extra resolution step on every page load, and slugs are unique only within their parent scope — a website slug is unique within a project, not globally, so a slug-based route would need the project in the path too.

`kbId` uses the human identifier because the Knowledge Base does. `HDR-001` is the identifier used in `../02_SCANNER/SCANNER_CATALOG.md`, in rule manifests, in findings, and in customer conversations. Using anything else in the URL would create a second identifier for one concept.

## 8.2 Slugs in Display, Not in Routes

Slugs are shown to users and used for confirmation, but not for routing.

`../04_API/projects.md` §12.3 requires the project slug as a deletion confirmation, and `../04_API/websites.md` §10.3 requires the normalized domain. The interface displays these values; navigation uses identifiers.

## 8.3 Invalid Identifiers

```
/websites/not-a-uuid
      │
      ▼
Route renders; the query runs
      │
      ▼
API returns 422 validation_failed
      │
      ▼
not-found.tsx
```

An identifier that is well-formed but belongs to another tenant produces `404 resource_not_found`, per `../04_API/API_GUIDELINES.md` §13.4, and renders the same not-found screen.

This is deliberate and worth stating: the interface must not distinguish "does not exist" from "exists but is not yours". Rendering "You do not have access to this website" would confirm the website exists, which is the enumeration disclosure that the API's `404`-over-`403` rule exists to prevent. `ERROR_BOUNDARIES.md` §7 specifies the shared screen.

---

# 9. Nested Layouts

## 9.1 Website Layout

```
app/(app)/websites/[websiteId]/
├── layout.tsx              header · verification banner · tabs
├── page.tsx                overview
├── scans/page.tsx          scan history
├── findings/page.tsx       findings
├── reports/page.tsx        reports
└── verify/page.tsx         verification
```

```tsx
// app/(app)/websites/[websiteId]/layout.tsx
export default async function WebsiteLayout({ children, params }) {
  const { websiteId } = await params
  return (
    <>
      <WebsiteHeader websiteId={websiteId} />
      <WebsiteTabs websiteId={websiteId} />
      <div className="mt-6">{children}</div>
    </>
  )
}
```

## 9.2 Why This Layout Matters

`../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3 describes a journey that moves repeatedly between a website's scan history and its findings while remediating issues. The nested layout means the header and tabs persist across those moves: only the tab panel re-renders.

Without it, every tab change remounts the header, refetches the website, and flashes the tab bar — making a fast API feel slow. This is the single highest-value layout decision in the application, because it sits on the path users travel most.

## 9.3 Settings Layout

```
app/(app)/settings/
├── layout.tsx              settings navigation
├── page.tsx                redirect → /settings/profile
├── profile/page.tsx
├── appearance/page.tsx
├── notifications/page.tsx
├── security/page.tsx
└── api-keys/page.tsx
```

```tsx
// app/(app)/settings/page.tsx
import { redirect } from 'next/navigation'
export default function SettingsPage() {
  redirect('/settings/profile')
}
```

`/settings` redirects rather than rendering an index. A settings landing page listing links the sidebar already shows is a wasted click. `SETTINGS_PAGE.md` §4 specifies the sections.

## 9.4 Tab Navigation

Tabs are links, not state:

```tsx
const tabs = [
  { href: `/websites/${websiteId}`,          label: 'Overview' },
  { href: `/websites/${websiteId}/scans`,    label: 'Scans' },
  { href: `/websites/${websiteId}/findings`, label: 'Findings' },
  { href: `/websites/${websiteId}/reports`,  label: 'Reports' },
]
```

Link-based tabs are addressable, shareable, back-button correct, and keyboard navigable without custom handling. State-based tabs are none of those things, and a user who cannot link to a specific website's findings will paste a screenshot instead.

---

# 10. Search Parameters as State

## 10.1 What Belongs in the URL

| State | In URL | Reason |
|-------|:------:|--------|
| Filters | ✔ | Shareable, bookmarkable, survives reload |
| Sort | ✔ | Same |
| Search query | ✔ | Same |
| Active tab | ✔ | Expressed as a route segment |
| Pagination cursor | ✖ | Opaque and query-bound; see §10.3 |
| Panel open state | ✖ | Transient interface state |
| Selected rows | ✖ | Transient |
| Form values | ✖ | Managed by React Hook Form |

## 10.2 Filter Parameters Mirror the API

```
/findings?severity=critical,high&status=detected&sort=severity,-detected_at
```

Parameter names and values match `../04_API/FILTERING_AND_SORTING.md` exactly. `severity=critical,high` is comma-separated membership; `sort=severity,-detected_at` uses the documented sort grammar.

Mirroring the API is a deliberate simplification: the URL translates directly into a request with no mapping layer, so there is no second vocabulary to keep synchronized. It also means a developer debugging a filtered view can copy the parameters straight into a `curl` call.

## 10.3 Cursors Stay Out of the URL

`../04_API/PAGINATION.md` §7.3 makes cursors opaque, and §4.4 binds each cursor to the sort and filters that produced it — reusing one against a changed query returns `422 invalid_cursor`.

A cursor in the URL would therefore be a bookmark that breaks. Worse, a shared link containing a mid-traversal cursor would open at an arbitrary position in a result set the recipient has never seen.

Cursors live in TanStack Query's infinite-query cache. A shared URL always opens at the first page of the shared filter set, which is the only behaviour that is correct for a recipient.

## 10.4 Updating Parameters

```tsx
"use client"
export function useFilterParams() {
  const router = useRouter()
  const pathname = usePathname()
  const searchParams = useSearchParams()

  const setFilters = useCallback(
    (next: Record<string, string | null>) => {
      const params = new URLSearchParams(searchParams.toString())
      for (const [key, value] of Object.entries(next)) {
        if (value === null || value === '') params.delete(key)
        else params.set(key, value)
      }
      router.replace(`${pathname}?${params}`, { scroll: false })
    },
    [router, pathname, searchParams],
  )

  return { searchParams, setFilters }
}
```

Three details matter. `replace` rather than `push`, so adjusting four filters does not create four history entries the back button must walk through. `scroll: false`, so refining a filter does not jump the user to the top of a long list. And empty values are deleted rather than set to an empty string, keeping URLs clean and preventing `?severity=` from reaching the API as an invalid filter.

---

# 11. Navigation Flow

## 11.1 Primary Journey

Following `../01_ARCHITECTURE/SYSTEM_DESIGN.md` §3:

```
/login
   │
   ▼
/dashboard
   │
   ├──► /projects ──► /projects/[id] ──┐
   │                                    │
   └────────────────────────────────────┴──► /websites/[id]
                                                   │
                    ┌──────────────────────────────┼──────────────────┐
                    ▼                              ▼                  ▼
        /websites/[id]/verify        /websites/[id]/scans   /websites/[id]/findings
                    │                              │                  │
                    │                              ▼                  ▼
                    │                       /scans/[scanId]    /findings/[findingId]
                    │                              │                  │
                    │                              ▼                  ▼
                    │                    /scans/[id]/compare    remediate · verify
                    │                                                 │
                    └─────────────────────────────────────────────────┘
                                          │
                                          ▼
                                /reports/[reportId]
```

## 11.2 Onboarding Path

```
/register
   │
   ▼
/verify-email
   │
   ▼
/login
   │
   ▼
/dashboard  (empty state)
   │
   ▼
Create project
   │
   ▼
Add website
   │
   ▼
/websites/[id]/verify
   │
   ▼
First scan
   │
   ▼
/websites/[id]  with results
```

Email verification precedes website creation because `../04_API/AUTHENTICATION.md` §10.3 gates website creation and scanning on a verified address. The onboarding flow surfaces that requirement at the point it becomes relevant, rather than letting a user fill in a website form and then be refused.

## 11.3 Empty States Are Navigation

An empty dashboard is the most important screen a new user sees. It is not a blank page with a message — it is the primary call to action:

```
No projects yet

Create a project to organize the websites you want to audit.

[ Create project ]
```

Each empty state names the single next action and links to it. `DASHBOARD.md` §10 specifies the sequence, and `TABLES.md` §9 specifies empty state composition.

## 11.4 Breadcrumbs

```
Dashboard  /  Client A  /  example.com  /  Findings
```

| Route | Breadcrumb |
|-------|-----------|
| `/projects/[id]` | Dashboard / {project} |
| `/websites/[id]` | Dashboard / {project} / {website} |
| `/websites/[id]/findings` | Dashboard / {project} / {website} / Findings |
| `/scans/[id]` | Dashboard / {project} / {website} / Scan #{number} |
| `/findings/[id]` | Dashboard / {project} / {website} / Findings / {title} |

Breadcrumbs are built from resource data already loaded, not from a second set of requests. `../04_API/findings.md` §3.1 denormalizes `website_id` and `project_id` onto every finding, and `../04_API/reports.md` §3.1 does the same — so a deep-linked finding can render its full breadcrumb from the single response that loaded it.

That denormalization exists partly for this purpose. Without it, a shared link to a finding would need three additional requests before the page could show where the user is.

---

# 12. Loading and Error Boundaries per Route

```
app/(app)/
├── loading.tsx                  shell skeleton
├── error.tsx                    application-level error
├── not-found.tsx                shared not-found
│
├── dashboard/
│   ├── loading.tsx              dashboard grid skeleton
│   └── error.tsx
│
├── websites/[websiteId]/
│   ├── loading.tsx              website header + content skeleton
│   ├── error.tsx
│   ├── not-found.tsx            unknown or unowned website
│   └── findings/
│       └── loading.tsx          findings table skeleton
│
└── findings/
    ├── loading.tsx
    └── error.tsx
```

Each `loading.tsx` matches the layout it replaces, per `ARCHITECTURE.md` §11.2. Each `error.tsx` isolates failure to its segment: a failed findings query replaces the findings panel while the website header and tabs remain usable, so the user can navigate away rather than reloading.

`ERROR_BOUNDARIES.md` §6 specifies the boundary contents.

---

# 13. Metadata and Titles

```tsx
// static
export const metadata = { title: 'Findings' }

// dynamic
export async function generateMetadata({ params }) {
  const { websiteId } = await params
  const website = await fetchWebsite(websiteId)
  return { title: `${website.website_name} · Security Overview` }
}
```

The root template from `ARCHITECTURE.md` §8.2 produces `Findings · InspectWP`.

| Route | Title |
|-------|-------|
| `/dashboard` | Dashboard · InspectWP |
| `/websites/[id]` | example.com · Security Overview · InspectWP |
| `/scans/[id]` | Scan #26 · example.com · InspectWP |
| `/findings/[id]` | Environment File Exposure · example.com · InspectWP |
| `/knowledge-base/[kbId]` | Missing HSTS Header · InspectWP |

Titles carry the website name because users work with several browser tabs open across several client sites. A tab reading only "Findings" is unidentifiable in a row of eight, and in an agency workflow that is a genuine daily friction rather than a detail.

Only public routes set Open Graph metadata. Authenticated routes must not, because their titles contain customer domain names.

---

# 14. Routing Rules

| Rule | Rationale |
|------|-----------|
| App Router only | No Pages Router anywhere |
| Route groups organize, middleware protects | A folder name is not access control |
| Middleware checks cookie presence only | It cannot read the in-memory access token |
| Real authorization is server-side | Client checks are interface courtesy |
| Dynamic segments use API identifiers | Avoids a resolution step and a second vocabulary |
| Slugs display, identifiers route | Slugs are scope-unique, not globally unique |
| Not-found and forbidden render identically | Prevents existence disclosure |
| Filters and sort live in the URL | Shareable and reload-safe |
| Cursors never live in the URL | Opaque and query-bound; a broken bookmark |
| Filter updates use `replace`, not `push` | Prevents history pollution |
| Tabs are links, not state | Addressable, shareable, accessible |
| Redirect parameters are validated | Prevents open redirect |
| Tokens in URLs are consumed and replaced | Prevents credential exposure in history |
| Authenticated routes set no Open Graph metadata | Titles contain customer domains |

---

# 15. Summary

InspectWP uses the Next.js App Router exclusively, organized into three route groups — public, authentication, and application — each with a distinct layout appropriate to who reaches it. The Knowledge Base and rule catalog are public and statically rendered because they are the only content identical for every customer, and because report links must resolve for readers with no account.

Middleware checks for the presence of a refresh cookie and nothing more. It cannot read the access token, which lives in browser memory by design, so it functions as a navigation optimization rather than an authorization mechanism. Real authorization happens at the API on every request, through the six ordered stages in `../04_API/AUTHENTICATION.md` §13. A visitor who forges a cookie reaches a shell whose every request returns `401` and sees nothing.

Filters and sort live in search parameters that mirror the API vocabulary exactly, so a URL translates into a request with no mapping layer and can be pasted into a shared link or a `curl` command. Cursors deliberately stay out of the URL: they are opaque and bound to the query that produced them, so a shared cursor would be a broken bookmark that opens at an arbitrary position in a result set the recipient has never seen.

Two decisions carry more weight than the rest. The nested website layout keeps the header and tabs mounted across the overview, scans, findings, and reports tabs — the path users travel most while remediating, and the difference between a fast API feeling fast and feeling slow. And unknown resources and unowned resources render the same not-found screen, because distinguishing them in the interface would confirm the existence of another tenant's data and undo the `404`-over-`403` rule the API established to prevent exactly that.

---

# 16. Related Documents

- `README.md`
- `ARCHITECTURE.md`
- `AUTH_FLOW.md`
- `STATE_MANAGEMENT.md`
- `ERROR_BOUNDARIES.md`
- `RESPONSIVE_DESIGN.md`
- `DASHBOARD.md`
- `WEBSITE_PAGE.md`
- `FINDINGS_PAGE.md`
- `SETTINGS_PAGE.md`
- `../01_ARCHITECTURE/SYSTEM_DESIGN.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/PAGINATION.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/knowledge_base.md`
- `../08_SECURITY/`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Routing & Navigation specification |
