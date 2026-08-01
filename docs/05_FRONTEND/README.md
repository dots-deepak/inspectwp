# InspectWP - Frontend Documentation

**Project:** InspectWP  
**Document:** Frontend Documentation Overview  
**Folder:** `docs/05_FRONTEND`  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Frontend Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This folder defines the architecture of the InspectWP web application — the Next.js client that every user interacts with.

The frontend is the Presentation Layer described in `../01_ARCHITECTURE/ARCHITECTURE.md` §4. It owns the user interface, the dashboard, report views, authentication screens, and settings. It owns no business rules, performs no security detection, and never touches the database. Its entire relationship with the platform passes through the HTTP contract specified in `../04_API/`.

That boundary is the single most important thing to understand about this folder. `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §10 lists `Frontend → Database` as a forbidden dependency, and the frontend is a strict consumer of the API contract rather than a co-author of it. When a screen needs data the API does not expose, the correct response is to specify a new endpoint in `../04_API/` — not to assemble it client-side from unrelated calls.

The documentation exists because `ADR-018` establishes Documentation-First Development. The frontend architecture is designed, reviewed, and agreed before components are written, for the same reason the API is: it prevents each feature from inventing its own data-fetching pattern, its own error handling, and its own idea of what "open findings" means.

---

# 2. Folder Overview

The folder is organized in four tiers, from foundations to specific screens.

| Tier | Documents | Purpose |
|------|-----------|---------|
| **Foundations** | `ARCHITECTURE.md`, `ROUTING.md`, `STATE_MANAGEMENT.md`, `API_CLIENT.md`, `AUTH_FLOW.md` | How the application is structured, routed, and connected to the backend |
| **Design** | `DESIGN_SYSTEM.md`, `COMPONENT_GUIDELINES.md`, `THEMING.md`, `RESPONSIVE_DESIGN.md`, `ACCESSIBILITY.md` | How the interface looks, composes, and adapts |
| **Patterns** | `FORMS.md`, `TABLES.md`, `ERROR_BOUNDARIES.md`, `PERFORMANCE.md` | Recurring problems solved once |
| **Screens** | `DASHBOARD.md`, `WEBSITE_PAGE.md`, `FINDINGS_PAGE.md`, `REPORT_PAGE.md`, `SETTINGS_PAGE.md` | The major surfaces, specified against the API |

Foundations are read first and assumed by everything else. Screen documents never restate a foundation — when `FINDINGS_PAGE.md` says a table is paginated, it means exactly what `TABLES.md` and `../04_API/PAGINATION.md` define.

---

# 3. Frontend Philosophy

Nine principles govern every decision in this folder. Each protects something specific.

## 3.1 API First

The API contract is fixed before the interface is built. Screens are designed against documented endpoints, documented enum values, and documented error codes.

The alternative — building a screen and then asking the backend for whatever it needs — produces endpoints shaped by one component's convenience rather than by the domain. `../04_API/README.md` §6.1 makes the API resource-oriented for exactly this reason, and the frontend upholds it by consuming resources rather than requesting bespoke payloads.

## 3.2 Type Safe End to End

TypeScript types are **generated from the OpenAPI schema**, never hand-written. `../04_API/openapi.md` §10.2 makes this a build step: a contract change surfaces as a compile error in the frontend rather than as a broken page in production.

Hand-written types drift silently, and the drift is discovered by a user.

## 3.3 Server First, Client Where It Earns It

The App Router allows most of the application to render on the server. Server Components are the default; a component becomes a Client Component only when it needs interactivity, browser APIs, or subscription-based state.

This is not dogma about a framework feature. It is how the dashboard meets its 500 ms budget from `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §21 — shipping less JavaScript is the most reliable performance improvement available.

## 3.4 Mobile First

Layouts are authored for the narrowest viewport and enhanced upward. `../00_OVERVIEW/01_PRD.md` §12 lists mobile responsiveness as a non-functional requirement, and `../00_OVERVIEW/01_PRD.md` §15 makes a responsive dashboard an acceptance criterion.

Mobile-first is a discipline rather than a preference: a layout designed at 1440px and then compressed produces a mobile experience that works by accident. `RESPONSIVE_DESIGN.md` specifies the approach.

## 3.5 Colour Communicates Severity, Nothing Else

`../00_OVERVIEW/00_PROJECT_VISION.md` §9 is explicit: colour should only communicate severity, and the default visual identity remains monochrome.

This is the most consequential design constraint in the product. When the interface is monochrome, a red badge means something. When buttons, links, headers, and navigation are all coloured, a critical finding competes with a "Save" button for attention — and the user's eye stops trusting colour as a risk signal. `DESIGN_SYSTEM.md` §4 and `THEMING.md` §5 enforce it.

## 3.6 Never Render Absence as Zero

`../04_API/API_GUIDELINES.md` §8.2 distinguishes `null` from `0`, and every resource document repeats the warning. A website that has never been scanned has `latest_security_score: null`. Rendering that as `0` presents a newly onboarded asset as the least secure one in the portfolio.

The interface shows "Not yet scanned" for `null` and a score for a number. This rule appears in `DESIGN_SYSTEM.md`, `TABLES.md`, `DASHBOARD.md`, and `WEBSITE_PAGE.md` because it is violated by omission rather than by intent.

## 3.7 Accessible by Construction

`../00_OVERVIEW/01_PRD.md` §12 lists accessibility as a requirement, and `../03_DATABASE/profiles.md` §4 gives users high-contrast, reduced-motion, and font-scaling preferences that the interface must honour.

Accessibility retrofitted is accessibility half-done. Semantic markup, keyboard operability, and focus management are part of every component's definition, not a later audit. `ACCESSIBILITY.md` specifies the standard.

## 3.8 Component Driven, Duplication Free

Business meaning is encoded once. There is one severity badge, one findings table, one score display, one date formatter.

`../04_API/FILTERING_AND_SORTING.md` §5.4.2 defines `is_open` server-side precisely so clients do not each invent it. The frontend follows the same principle internally: a second implementation of "open findings" is a future inconsistency between two screens.

## 3.9 Professional, Not Flashy

The application should feel like GitHub, Vercel, Stripe Dashboard, Cloudflare Dashboard, and Linear — the references in `../00_OVERVIEW/00_PROJECT_VISION.md` §9, which prioritize usability over visual effects.

Users come to InspectWP to understand a security problem and fix it. Animation, gradients, and decoration compete with that. Clean layouts, generous whitespace, clear hierarchy, and fast interaction are the product's visual argument.

---

# 4. Technology Stack

| Concern | Technology | Source |
|---------|-----------|--------|
| Framework | Next.js 15+, App Router only | `ADR-003` |
| Language | TypeScript | `ADR-003` |
| Styling | Tailwind CSS | `ADR-003` |
| Component primitives | shadcn/ui | `ADR-003` |
| Server state | TanStack Query | `STATE_MANAGEMENT.md` |
| Client state | React Context | `STATE_MANAGEMENT.md` |
| Forms | React Hook Form | `FORMS.md` |
| Validation | Zod | `FORMS.md` |
| Charts | Recharts | `DASHBOARD.md` |
| Icons | Lucide | `DESIGN_SYSTEM.md` |
| Theming | next-themes | `THEMING.md` |
| Authentication | JWT access tokens, refresh tokens in HttpOnly cookies | `../04_API/AUTHENTICATION.md` |

The Pages Router is not used anywhere. App Router only, per the modern Next.js practice this stack is built around.

---

# 5. Folder Structure

```
frontend/

├── src/
│   ├── app/                    Next.js App Router: routes, layouts, pages
│   ├── components/             Shared presentational components
│   ├── features/               Feature modules — one per domain resource
│   ├── layouts/                Shell compositions used by route layouts
│   ├── hooks/                  Cross-feature React hooks
│   ├── services/               API client and generated types
│   ├── store/                  React Context state definitions
│   ├── providers/              Provider composition mounted in the root layout
│   ├── types/                  Shared and generated TypeScript types
│   ├── lib/                    Framework-agnostic utilities
│   ├── utils/                  Formatting and small helpers
│   └── styles/                 Global CSS and Tailwind layers
│
├── public/                     Static assets
├── tests/                      Component and integration tests
├── next.config.ts
├── tailwind.config.ts
├── tsconfig.json
└── package.json
```

This is the structure from `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` §8 and `../01_ARCHITECTURE/ARCHITECTURE.md` §6, with one addition.

**`providers/` is new.** The blueprint lists `store/` for state. `store/` holds the Context definitions — the state shape, the reducer, the hook. `providers/` holds their composition: the single tree of providers mounted in the root layout. Separating definition from composition keeps the root layout readable and prevents a circular import between a provider and the feature that consumes it. `ARCHITECTURE.md` §10 specifies the composition.

Nothing else is renamed or removed. `layouts/`, `store/`, and `utils/` all retain the roles the blueprint assigns them.

## 5.1 Feature Modules

`features/` is where domain logic lives, one module per API resource:

```
src/features/
├── auth/
├── projects/
├── websites/
├── scans/
├── findings/
├── reports/
├── knowledge-base/
├── profile/
└── dashboard/
```

Each module owns its queries, mutations, components, schemas, and types. `ARCHITECTURE.md` §4 specifies the internal shape and the rules that keep modules from reaching into one another.

The mapping to the API is one-to-one and deliberate. A `features/findings/` module corresponds to `../04_API/findings.md`, which corresponds to `../03_DATABASE/finding_instances.md`. One concept, one name, at every layer of the system.

---

# 6. Document Index

| Document | Defines |
|----------|---------|
| `ARCHITECTURE.md` | Folder structure, feature modules, component hierarchy, rendering strategy, Server and Client Components, data fetching, layouts, providers, error and loading states |
| `ROUTING.md` | App Router structure, route groups, protected and public routes, dynamic routes, nested layouts, middleware, navigation flow |
| `STATE_MANAGEMENT.md` | TanStack Query configuration, query keys, cache strategy, invalidation, optimistic updates, Context usage, local and form state |
| `API_CLIENT.md` | Fetch wrapper, authentication, typed errors, retry strategy, token refresh, interceptors, generated types |
| `AUTH_FLOW.md` | Login, logout, refresh, session validation, route protection, middleware, unauthorized handling |
| `DESIGN_SYSTEM.md` | Colour, typography, spacing, radius, shadows, icons, and the core component vocabulary including severity treatment |
| `COMPONENT_GUIDELINES.md` | Atomic structure, naming, composition, props, accessibility and performance expectations per component |
| `FORMS.md` | React Hook Form with Zod, server error mapping, loading and success states, reusable inputs |
| `TABLES.md` | Data tables, cursor pagination, filtering, sorting, bulk actions, virtualization, empty states |
| `THEMING.md` | Dark and light modes, theme tokens, colour system, profile-driven appearance, branding |
| `ACCESSIBILITY.md` | WCAG target, keyboard navigation, screen readers, focus management, ARIA, contrast |
| `ERROR_BOUNDARIES.md` | Error boundaries, Suspense, retry interfaces, error pages, recovery paths |
| `PERFORMANCE.md` | Code splitting, lazy loading, images, caching, streaming, memoization, bundle budgets, Core Web Vitals |
| `DASHBOARD.md` | Dashboard layout, widgets, charts, security score, risk breakdown, recent activity, quick actions |
| `WEBSITE_PAGE.md` | Website detail, verification, scan history, security timeline, findings, reports, actions |
| `FINDINGS_PAGE.md` | Findings list, filters, severity treatment, evidence panel, Knowledge Base drawer, AI summary, bulk actions |
| `REPORT_PAGE.md` | Report list, generation, viewer, download, AI summary, sharing |
| `SETTINGS_PAGE.md` | Profile, notifications, security, sessions, appearance, preferences, API keys |
| `RESPONSIVE_DESIGN.md` | Breakpoints, mobile, tablet and desktop layouts, navigation adaptation, responsive tables and dashboard |

---

# 7. Reading Order

```
1.  ARCHITECTURE.md         ← structure everything else assumes
        │
2.  ROUTING.md              ← how screens are reached
        │
3.  API_CLIENT.md           ← how data arrives
4.  AUTH_FLOW.md            ← how a session is established
        │
5.  STATE_MANAGEMENT.md     ← how data is cached and invalidated
        │
6.  DESIGN_SYSTEM.md        ← the visual vocabulary
7.  COMPONENT_GUIDELINES.md ← how components are built
        │
8.  FORMS.md · TABLES.md · ERROR_BOUNDARIES.md
                            ← recurring patterns
        │
9.  THEMING.md · RESPONSIVE_DESIGN.md · ACCESSIBILITY.md · PERFORMANCE.md
                            ← cross-cutting quality
        │
10. DASHBOARD.md · WEBSITE_PAGE.md · FINDINGS_PAGE.md
    REPORT_PAGE.md · SETTINGS_PAGE.md
                            ← screens
```

Screen documents assume every foundation. Reading `DASHBOARD.md` before `STATE_MANAGEMENT.md` will leave the caching behaviour of its widgets unexplained.

---

# 8. Relationship to the API

The frontend consumes the contract in `../04_API/` exactly as specified. Several API decisions have direct interface consequences, and they are listed here because they are easy to violate accidentally.

| API Contract | Frontend Consequence | Specified In |
|--------------|---------------------|--------------|
| Cursor pagination, no page numbers | Tables use "Load more" or previous/next, never numbered pages | `TABLES.md` §5 |
| `has_more` is exact | Pagination terminates on `has_more`, never on an empty page | `TABLES.md` §5 |
| Enums are open sets | Unknown enum values render through a neutral fallback | `DESIGN_SYSTEM.md` §4.4 |
| Unknown error codes | Handled by `category`, never by message text | `API_CLIENT.md` §6 |
| `401 token_expired` | Refresh once, retry once, then redirect | `AUTH_FLOW.md` §5 |
| Cross-tenant returns `404` | A missing resource shows "not found", never "forbidden" | `ERROR_BOUNDARIES.md` §7 |
| `202 Accepted` on scan creation | Poll `/status` at 2s, stop on `is_terminal` | `WEBSITE_PAGE.md` §7 |
| Findings carry no guidance prose | Knowledge Base is fetched separately or expanded | `FINDINGS_PAGE.md` §8 |
| `knowledge_base_version` is pinned | Guidance shows the recorded version, with a notice when newer exists | `FINDINGS_PAGE.md` §8.4 |
| `resolved` requires a Verification Scan | No "Mark as resolved" control exists | `FINDINGS_PAGE.md` §9 |
| HTML reports are attachments | Report views are rendered from API data, never from report HTML | `REPORT_PAGE.md` §6 |
| Knowledge Base is publicly cacheable | Articles are cached aggressively; findings are not | `PERFORMANCE.md` §7 |
| Profile drives appearance | Theme, density, contrast, motion, and formats come from `/profile` | `THEMING.md` §7 |
| Quotas are introspectable | Controls are disabled with an explanation before a limit is hit | `DASHBOARD.md` §9 |

The absence of a "Mark as resolved" control deserves emphasis. `../04_API/findings.md` §8.5 makes resolution reachable only through a Verification Scan, because a security product that lets users self-declare fixes reports claims rather than observations. The interface must not offer an affordance the contract forbids — an error message is not a substitute for a control that should never have been shown.

---

# 9. Related Documentation

| Document | Constraint It Imposes |
|----------|-----------------------|
| `../00_OVERVIEW/00_PROJECT_VISION.md` | Design philosophy, monochrome identity, colour-for-severity, product principles |
| `../00_OVERVIEW/01_PRD.md` | Screens, user roles, risk levels, acceptance criteria, usability requirements |
| `../00_OVERVIEW/02_ROADMAP.md` | Which capabilities belong to Phase 1 |
| `../01_ARCHITECTURE/ARCHITECTURE.md` | Presentation Layer role, frontend module list |
| `../01_ARCHITECTURE/SYSTEM_DESIGN.md` | User journey, scan lifecycle, dashboard flow |
| `../01_ARCHITECTURE/DECISIONS.md` | `ADR-003` stack, `ADR-010` immutability, `ADR-013` finding lifecycle, `ADR-017` JWT |
| `../01_ARCHITECTURE/DEVELOPMENT_BLUEPRINT.md` | Frontend structure, dependency rules, naming, performance targets |
| `../04_API/` | The complete HTTP contract |
| `../03_DATABASE/*.md` | Field semantics and enum values surfaced in the interface |
| `../02_SCANNER/SCANNER_CATALOG.md` | Rule identifiers, categories, severities displayed to users |
| `../06_AI/` | AI content boundaries |
| `../07_REPORTS/` | Report content and layout |
| `../08_SECURITY/` | Client-side security requirements |
| `../09_TESTING/` | Frontend test strategy |

---

# 10. Change Management

Frontend changes follow the same documentation-first sequence as the API:

```
Requirement
      │
      ▼
Confirm the API exposes what the screen needs
      │
      ├── it does ──────────────────► document the screen here
      │
      └── it does not ──────────────► specify the endpoint in 04_API first
                                       then return here
      │
      ▼
Update the relevant 05_FRONTEND document
      │
      ▼
Implement · generated types · tests
      │
      ▼
Accessibility and performance review
      │
      ▼
Release
```

The branch is the point of the diagram. A screen that needs data the API does not provide is an API gap, and assembling it from three client-side calls is how dashboards become slow and inconsistent with reports. `../04_API/README.md` §11 owns that side of the process.

---

# 11. Summary

The `05_FRONTEND` folder specifies the InspectWP web application: a Next.js 15 App Router client written in TypeScript, styled with Tailwind and shadcn/ui, with server state in TanStack Query and forms in React Hook Form and Zod.

The application is a strict consumer of the API contract in `../04_API/`. It holds no business rules, performs no detection, and derives its types from the OpenAPI schema so that a contract change breaks the build rather than a page. Where a screen needs data the API does not expose, the API is extended first.

Two constraints from the Project Vision shape the interface more than any framework choice. Colour communicates severity and nothing else, so that a red badge remains a trustworthy risk signal rather than one decoration among many. And the interface must never render absence as zero, because a website that has never been scanned is not a website scoring zero — and in a security product, a false alarm costs the same trust as a missed finding.

The result should feel like the dashboards it is measured against: GitHub, Vercel, Stripe, Cloudflare, Linear. Clean, fast, monochrome, and unremarkable in every way except how quickly a user can understand a security problem and fix it.

---

# 12. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Frontend Documentation Overview |
