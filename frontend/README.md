# InspectWP Frontend

The InspectWP web application — a Next.js 15 App Router client that presents scan results,
findings, security scores and verification comparisons produced by the backend.

This document describes what exists, what does not, and the reasoning behind the choices that
are not obvious from reading the code. The specification it implements is
[`docs/05_FRONTEND/`](../docs/05_FRONTEND/); where this README and that folder disagree, the
folder wins and this file is the bug.

---

## 1. Status: written, not verified

**Node.js is not installed on the machine this was authored on.** As a direct consequence:

| Command | Purpose | Has it run? |
|---------|---------|-------------|
| `npm install` | Resolve the dependency tree | ❌ Never |
| `npm run typecheck` | `tsc --noEmit` under `strict` | ❌ Never |
| `npm run build` | Production build | ❌ Never |
| `npm run lint` | ESLint via `eslint-config-next` | ❌ Never |
| `npm run dev` | Render a page in a browser | ❌ Never |

Three checks were run in place of a compiler, because they do not need one:

| Check | Result |
|-------|--------|
| Every `@/…` import resolves to a file that exists | ✅ 209 of 209 |
| Every named import matches an export in its target file | ✅ All |
| Every external import is declared in `package.json` | ✅ All |

Those rule out the error class most likely in code written in a single pass — a component
imported under a name nobody created. They do **not** rule out type errors, and two were
already found and fixed by reading (a `string | null` passed to a `string` parameter, and a
polymorphic `CardTitle` whose forwarded ref would not narrow). **Expect the first real `tsc`
run to find more.** Treat this application as unverified until `npm run build` passes.

---

## 2. Running it

```bash
npm install
cp .env.example .env.local   # point NEXT_PUBLIC_API_BASE_URL at the API
npm run typecheck            # do this first — see §1
npm run dev
```

The API must be running and reachable at `NEXT_PUBLIC_API_BASE_URL`. Nothing here mocks it:
every screen reads real endpoints, so a page with no backend shows its error state rather than
placeholder content.

---

## 3. Types are hand-written, and should not stay that way

`src/types/api.ts` is **hand-written**, which
[`docs/05_FRONTEND/README.md`](../docs/05_FRONTEND/README.md) §3.2 forbids: types are meant to
be generated from the OpenAPI schema so that a backend field rename becomes a compile error
rather than `undefined` rendered into a page.

The generator is wired and has never been run, because running it requires the API up and a
Node toolchain present:

```bash
npm run types:generate   # writes src/types/api-generated.ts; requires the API on :8000
```

`src/types/api.ts` exists so the application could be written at all. It is a stopgap, and the
first task for anyone with a working toolchain is to generate the real types and reconcile the
differences — which is also the cheapest audit of whether these 13 pages read the API correctly.

---

## 4. Dependencies, and why the list is short

```
next  react  react-dom            The framework
@tanstack/react-query             Server state: caching, retry, cursor pagination
react-hook-form  zod              Forms and validation, shared with the API's own contracts
@hookform/resolvers               The bridge between the two
next-themes                       Light/dark without a hydration flash
lucide-react                      Icons — one per concept, per DESIGN_SYSTEM.md §8.3
class-variance-authority          Component variants as data rather than string concatenation
clsx  tailwind-merge              Class composition (`cn`)
@radix-ui/react-slot              `asChild`, so a Button can BE a Link and keep one focus ring
```

**Seven declared packages were removed rather than shipped unused:** `recharts` and six Radix
primitives (`dialog`, `dropdown-menu`, `tooltip`, `collapsible`, `tabs`, `label`). Nothing
imported them. For most products an unused dependency is dead weight; for a product whose
entire purpose is telling people what they are exposing, it is dead weight *and* audit surface
that its own scanner would have opinions about. Re-add them when a component needs one.

**Framer Motion is deliberately absent**, though the implementation brief listed it.
[`DESIGN_SYSTEM.md`](../docs/05_FRONTEND/DESIGN_SYSTEM.md) §11.1 caps every transition at 240ms
and confines motion to opacity and small transforms — which CSS does natively. An animation
library would add a bundle for capability the design system spends its §11 forbidding.

---

## 5. Two decisions worth knowing before you edit anything

### 5.1 The access token never leaves memory

It is a module-level variable in [`src/services/api/client.ts`](src/services/api/client.ts) —
not `localStorage`, not `sessionStorage`, not a non-`httpOnly` cookie. A reload therefore loses
it, and `bootstrapSession()` spends one refresh call at startup to get a new one.

That cost is the point. `AUTH_FLOW.md`'s reasoning: storage readable by any script on the origin
means a single cross-site scripting flaw — in the application, in a dependency, in a script
someone added for analytics — yields a working credential. A security product that stores its
own credential where a scanner would flag it has an argument it cannot win.

The refresh is also **one shared in-flight promise**. The API rotates the refresh token on use
and treats reuse as theft, so six queries mounting at once and each firing its own refresh would
present an already-rotated token, trip reuse detection, and revoke the session. The user would
be signed out by loading a page. One promise, awaited by all six.

### 5.2 Colour means severity, and means nothing else

Surfaces, borders, buttons, links, focus rings, scores, grades and trend arrows are all grey.
The five severity hues from `DESIGN_SYSTEM.md` §4.2 are the only colour on screen, plus the two
exceptions §4.6 enumerates.

This is a functional constraint, not a taste. If a Critical badge is one coloured thing among
twelve, it is decoration; if it is the only coloured thing on the page, the eye finds it before
the user has read a word. A coloured primary button, a green success banner or a blue link added
later does not merely look inconsistent — it costs the product the mechanism it uses to direct
attention. `DESIGN_SYSTEM.md` §1: "the interface is grey, and severity is the only thing that
is not."

---

## 6. Layout of the source

| Path | Contents |
|------|----------|
| `src/app/` | Routes. `(auth)` and `(app)` are route groups with separate layouts |
| `src/components/ui/` | Primitives: button, card, badge, input, alert, skeleton, empty state |
| `src/components/security/` | Domain components — severity badge, score card, finding card, … |
| `src/layouts/` | `AppShell` (sidebar, drawer, top bar) and `PageHeader` |
| `src/services/api/` | Fetch client, resource functions, query keys, error mapping |
| `src/store/` | Auth and preference contexts |
| `src/lib/` | `cn`, fonts, severity/status/category maps |
| `src/utils/` | Formatting — scores, deltas, relative time |
| `src/styles/` | `tokens.css` (design tokens verbatim from §4.1) and `globals.css` |
| `src/types/` | API types — see §3 |

`src/lib/` is worth one note: the repository's root `.gitignore` inherits `lib/` from the Python
template, which silently matched this folder. A negation was added for it. Without that, a clone
would be missing `cn` and would not build — and the omission would look like nothing at all in
`git status`.

---

## 7. Routes the interface links to and this step did not build

Eight routes are reachable from the navigation or from links inside pages, are specified in
[`ROUTING.md`](../docs/05_FRONTEND/ROUTING.md), and currently 404:

`/websites` · `/websites/new` · `/scans` · `/scans/[id]` · `/scans/[id]/compare` ·
`/projects/new` · `/knowledge-base` · `/findings/[id]/dispute`

They are listed here rather than removed from the navigation, because the navigation matches the
specification and the gap is the missing pages, not the links. Anyone continuing this work should
expect these to be the next step.

---

## Summary

A complete Next.js 15 application implementing 13 pages and 10 domain components against
`docs/05_FRONTEND/`, with the access token held in memory, a single shared token refresh, and
colour reserved for severity. **It has never been compiled or rendered**, because Node.js is
absent from the authoring machine; import resolution was verified mechanically instead, and two
type errors were found by reading. Types are hand-written and should be generated. Eight
documented routes are not yet built.

---

## Version History

| Version | Date | Change |
|---------|------|--------|
| 1.0.0 | 5 August 2026 | Initial application: configuration, tokens, API client, 7 primitives, 10 domain components, app shell, 13 pages. Unverified — no Node toolchain |
