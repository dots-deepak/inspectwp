# InspectWP - Security Headers

**Project:** InspectWP  
**Document:** Security Headers  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

This document is the authoritative specification for every security header InspectWP emits, on all three of its response surfaces.

`../05_FRONTEND/ROUTING.md` §7.5 deferred the complete Content-Security-Policy here, noting that it is set in `next.config.ts` because it requires nonce coordination with the framework. `README.md` §6.2 records the deferral. §5 discharges it.

There is a second reason this document matters more here than in most products. InspectWP's own scanner flags missing and weak security headers as findings — the `HDR-` rule family in `../02_SCANNER/SCANNER_CATALOG.md` §7. `README.md` §2.1 requires the platform to pass its own scanner, so every header the product recommends is a header the product must set.

---

# 2. Scope

## In Scope

- The three response surfaces and why their policies differ
- The complete application CSP, directive by directive
- The API header set
- HSTS, framing, sniffing, referrer, and permissions policy
- CSP reporting
- Cache control on authenticated responses
- Header verification

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Report artifact CSP | `../07_REPORTS/HTML_REPORT.md` §10.4 — reproduced here for contrast |
| XSS threat model | `XSS.md` |
| CSRF analysis | `CSRF.md` |
| TLS configuration | `ENCRYPTION.md` §4, `../10_DEPLOYMENT/HTTPS.md` |
| Nginx configuration | `../10_DEPLOYMENT/NGINX.md` |

---

# 3. Three Surfaces, Three Policies

```
┌────────────────────────────────────────────────────────────────┐
│ Surface 1 · Application — app.inspectwp.com                     │
│ Next.js. Runs our own JavaScript.                               │
│ Policy: permissive enough to function, nonce-gated scripts.      │
│ Set in: next.config.ts + middleware for the nonce                │
├────────────────────────────────────────────────────────────────┤
│ Surface 2 · API — api.inspectwp.com                             │
│ JSON only. Renders nothing.                                     │
│ Policy: default-src 'none'. Nothing is permitted.               │
│ Set in: FastAPI middleware + Nginx                              │
├────────────────────────────────────────────────────────────────┤
│ Surface 3 · Report artifact — a downloaded .html file           │
│ Self-contained. Opened outside our origin. Contains scanned      │
│ content. Never rendered inline in the application.              │
│ Policy: the strictest of the three. No network at all.          │
│ Set in: a <meta> tag inside the artifact                        │
└────────────────────────────────────────────────────────────────┘
```

## 3.1 Why the Report Policy Is Stricter Than the Application's

Counter-intuitive at first: the application is our own code and the report is a static file, yet the report gets the tighter policy.

The report contains **scanned-website content** — header values, HTML excerpts, server banners — and it is opened in contexts InspectWP does not control: a customer's browser, an email attachment, a shared drive. `../07_REPORTS/HTML_REPORT.md` §10 layers escaping, sanitization, and CSP because the artifact must be safe even if one layer has a gap.

The application, by contrast, needs to execute its own JavaScript to work at all. `connect-src 'none'` in a report is free; in the application it would break everything.

## 3.2 The Report CSP Is Reproduced Here Only for Contrast

```
default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';
img-src data:; font-src 'none'; connect-src 'none'; form-action 'none'; base-uri 'none'
```

`../07_REPORTS/HTML_REPORT.md` §10.4 is authoritative. Two things to note: `connect-src 'none'` means a successful injection cannot exfiltrate anything, and `img-src data:` means no external request can be triggered — so the artifact cannot phone home even if scripted.

`script-src 'unsafe-inline'` looks alarming and is deliberate: the artifact needs a small amount of inline script for section collapsing, and a nonce is meaningless in a file with no server. The containment is that `connect-src 'none'` leaves an injected script with nowhere to send data, and the escaping layers mean there should be no injected script in the first place.

---

# 4. The Application Header Set

Surface 1, `app.inspectwp.com`.

| Header | Value |
|--------|-------|
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains; preload` |
| `Content-Security-Policy` | §5 |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | §9 |
| `Cross-Origin-Opener-Policy` | `same-origin` |
| `Cross-Origin-Resource-Policy` | `same-origin` |
| `Cross-Origin-Embedder-Policy` | `credentialless` |
| `X-DNS-Prefetch-Control` | `off` |
| `Server` | Suppressed |
| `X-Powered-By` | Never sent |

## 4.1 HSTS

| Directive | Purpose |
|-----------|---------|
| `max-age=63072000` | Two years — long enough to be meaningful across devices |
| `includeSubDomains` | Covers every subdomain, including ones not yet created |
| `preload` | Browsers refuse cleartext before the first request |

`includeSubDomains` is the directive that requires thought: it commits every present and future subdomain to HTTPS. A subdomain that later needs to serve cleartext will not be able to.

That is accepted deliberately. Without it, an attacker who can induce a request to a non-existent subdomain over cleartext has a cookie-injection path, and the `Domain`-less cookie scoping in `AUTHENTICATION.md` §6.2 is a separate defence rather than a substitute.

`preload` is effectively irreversible on a useful timescale — removal takes months. `../10_DEPLOYMENT/HTTPS.md` treats it as a commitment rather than a setting.

## 4.2 `X-Frame-Options: DENY` Alongside `frame-ancestors`

`frame-ancestors 'none'` in the CSP supersedes `X-Frame-Options` in every modern browser. Both are sent.

The reason is not legacy browser support in the abstract — it is that `X-Frame-Options` is what a scanner, an auditor, and a compliance checklist look for, including InspectWP's own `HDR-` rules. Sending both costs a few bytes and satisfies both the specification and the ecosystem.

## 4.3 `Referrer-Policy`

`strict-origin-when-cross-origin` sends the full URL for same-origin navigation, only the origin for cross-origin HTTPS, and nothing when downgrading to HTTP.

The concern is specific: application URLs contain resource UUIDs — `/websites/{uuid}/scans/{uuid}`. A permissive referrer policy leaks those identifiers to any external site a user navigates to. They are not credentials, since `AUTHORIZATION.md` §5.3 re-derives ownership regardless, but they are customer data and there is no reason to emit them.

## 4.4 Cross-Origin Isolation Headers

| Header | Blocks |
|--------|--------|
| `Cross-Origin-Opener-Policy: same-origin` | A cross-origin opener retaining a `window` reference |
| `Cross-Origin-Resource-Policy: same-origin` | Other origins embedding our resources |
| `Cross-Origin-Embedder-Policy: credentialless` | Credentialed cross-origin subresource loads |

`COEP: credentialless` rather than `require-corp`: `require-corp` demands explicit opt-in headers from every cross-origin resource, which would break the third-party resources the application legitimately loads. `credentialless` achieves most of the isolation without that coordination cost.

---

# 5. The Content-Security-Policy

This section discharges the deferral from `../05_FRONTEND/ROUTING.md` §7.5.

## 5.1 The Policy

```
default-src 'self';
script-src 'self' 'nonce-{RANDOM}' 'strict-dynamic';
style-src 'self' 'unsafe-inline';
img-src 'self' data: blob:;
font-src 'self';
connect-src 'self' https://api.inspectwp.com;
media-src 'none';
object-src 'none';
frame-src 'none';
worker-src 'self' blob:;
manifest-src 'self';
form-action 'self';
frame-ancestors 'none';
base-uri 'none';
upgrade-insecure-requests;
report-uri /api/v1/csp-report;
report-to csp-endpoint
```

## 5.2 Directive by Directive

| Directive | Value | Reasoning |
|-----------|-------|-----------|
| `default-src` | `'self'` | Deny by default; every other directive is a considered exception |
| `script-src` | `'self' 'nonce-…' 'strict-dynamic'` | §5.3 |
| `style-src` | `'self' 'unsafe-inline'` | §5.4 — the one real compromise |
| `img-src` | `'self' data: blob:` | §5.5 |
| `font-src` | `'self'` | Fonts are self-hosted; `../05_FRONTEND/PERFORMANCE.md` §7 |
| `connect-src` | `'self' https://api.inspectwp.com` | §5.6 |
| `media-src` | `'none'` | No audio or video anywhere in the product |
| `object-src` | `'none'` | No plugins; a legacy XSS vector |
| `frame-src` | `'none'` | The application embeds nothing — §5.7 |
| `worker-src` | `'self' blob:` | Next.js may instantiate workers from blobs |
| `manifest-src` | `'self'` | PWA manifest |
| `form-action` | `'self'` | An injected form cannot post credentials off-origin |
| `frame-ancestors` | `'none'` | Clickjacking; supersedes `X-Frame-Options` |
| `base-uri` | `'none'` | §5.8 |
| `upgrade-insecure-requests` | — | Catches a stray cleartext subresource reference |

## 5.3 `script-src` — Nonces and `strict-dynamic`

The most consequential directive.

A per-request nonce is generated in Next.js middleware, injected into the policy header, and attached to every script tag the framework emits. An injected `<script>` has no nonce and does not execute.

**Why not a hash allowlist**: Next.js emits inline bootstrap scripts whose content varies by route and build. Maintaining hashes would mean recomputing them on every build, and a stale hash silently breaks the application.

**Why `strict-dynamic`**: Next.js loads chunks dynamically by creating script elements at runtime. `strict-dynamic` propagates trust from a nonce-bearing script to scripts it creates, which is what makes code splitting compatible with a nonce-based policy.

**What `strict-dynamic` costs, stated plainly.** It means a nonce-bearing script can load any script it chooses. If an attacker achieves script injection *inside* trusted code — through a compromised dependency rather than through markup injection — `strict-dynamic` does not stop it. The trade is accepted because the alternative is `'unsafe-inline'` on `script-src`, which is strictly worse, and because supply-chain risk is addressed separately in `VERIFICATION.md` §10.

**Why no `'unsafe-eval'`**: nothing in the application requires it. `../05_FRONTEND/FORMS.md` uses Zod, which does not eval; `../05_FRONTEND/TABLES.md` and Recharts do not either. Its absence is verified rather than assumed.

## 5.4 `style-src 'unsafe-inline'` — The Honest Compromise

The one place the policy is weaker than it should be.

Tailwind's compiled output is a stylesheet served from our origin, which `'self'` covers. But Next.js injects inline `<style>` elements for critical CSS, Recharts sets inline styles on SVG elements for computed dimensions, and Radix — under shadcn/ui — sets inline styles for positioning floating elements.

Nonce-based style gating would require every one of those to carry the nonce, which none of them supports.

**What the exposure actually is.** CSS injection can restyle the page, and with attacker-controlled selectors it can exfiltrate limited information — for instance, using attribute selectors and background-image requests to leak a value character by character. `img-src` limits where those requests may go, and `connect-src` limits script-based exfiltration.

CSS injection cannot execute script. So the residual risk is defacement and narrow-channel leakage, not code execution, and it depends on an injection point existing in the first place — which `XSS.md` §4 addresses directly.

This is recorded as a known compromise rather than a solved problem. It is revisited whenever the framework or the component libraries make nonce-gated styles workable.

## 5.5 `img-src 'self' data: blob:`

| Source | Needed For |
|--------|-----------|
| `'self'` | Application images, `next/image` output |
| `data:` | Inline SVG icons from Lucide; small placeholders |
| `blob:` | Client-generated previews |

**No external image hosts.** `../05_FRONTEND/PERFORMANCE.md` §8.2 routes all images through `next/image`, which serves from our own origin. That is a performance decision with a security consequence: the image optimizer would otherwise be a proxy that fetches arbitrary URLs — a **T1** SSRF surface — so its host allowlist and this directive reinforce each other.

Avatar images, if ever supported, must be re-hosted rather than hot-linked.

## 5.6 `connect-src 'self' https://api.inspectwp.com`

The exfiltration boundary. Even if script executes, it cannot send data to an attacker-controlled endpoint via `fetch`, `XMLHttpRequest`, `WebSocket`, or `sendBeacon`.

`'self'` is required for Next.js internals and route handlers. The API origin is explicit rather than wildcarded — no `https://*.inspectwp.com`, because a wildcard would cover a subdomain an attacker might come to control.

**If an error-reporting service is added**, its endpoint must be added here explicitly, and `../05_FRONTEND/ERROR_BOUNDARIES.md` §9.3 already constrains what may be sent to it — never findings, evidence, or tokens.

## 5.7 `frame-src 'none'`

The application embeds no iframes. Notably it does **not** render report HTML in an iframe.

`../05_FRONTEND/REPORT_PAGE.md` §6.2 renders the report view from API data rather than from the artifact, precisely so scanned-site content never enters the application's origin. `frame-src 'none'` is the enforcement of that decision at the browser level — a future contributor who tries to embed the artifact finds it blocked rather than working.

## 5.8 `base-uri 'none'`

An injected `<base href="https://attacker.example/">` re-points every relative URL on the page.

That converts a markup injection with no script capability into a full script-loading capability, since relative script sources would resolve to the attacker's origin. `base-uri 'none'` removes the element's effect entirely, and nothing in the application uses it.

## 5.9 The Nonce Must Be Per Request

Generated per request from a CSPRNG, at least 128 bits, base64-encoded.

A reused nonce is equivalent to `'unsafe-inline'` for anyone who has seen it once — an attacker reads the nonce from one response and includes it in an injected script for the next.

This is why the nonce is generated in middleware rather than at build time, and why `../05_FRONTEND/ROUTING.md` §7.5 noted that CSP must live in framework configuration rather than in Nginx: Nginx cannot coordinate a nonce with the rendered markup.

## 5.10 Report-Only Deployment First

A new or changed CSP is deployed as `Content-Security-Policy-Report-Only` for at least one full release cycle before enforcement.

A policy that blocks a legitimate resource breaks the application in a way that is often subtle — a chart that does not render, a font that falls back, a dynamic import that fails on one route. Report-only surfaces those without user impact.

Both headers may be sent simultaneously: an enforced current policy plus a report-only candidate.

---

# 6. The API Header Set

Surface 2, `api.inspectwp.com`. `API_SECURITY.md` §11 covers the reasoning; the values:

| Header | Value |
|--------|-------|
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains; preload` |
| `Content-Security-Policy` | `default-src 'none'; frame-ancestors 'none'; base-uri 'none'` |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `no-referrer` |
| `Cache-Control` | `no-store` on authenticated responses |
| `Cross-Origin-Resource-Policy` | `same-site` |
| `Server` | Suppressed |

## 6.1 `default-src 'none'` on JSON

A CSP on a response nobody renders looks like theatre. It is defence in depth against a specific chain: a `Content-Type` mistake or a sniffing failure causing a JSON response to be treated as a document.

Since a findings response contains scanned-site content, that chain would be a stored-XSS delivery path. The policy denies script execution if it ever happens, and it costs nothing.

## 6.2 `Referrer-Policy: no-referrer` Is Stricter Here

The API never navigates, so there is no legitimate need to send a referrer at all. Full suppression is correct, whereas the application needs same-origin referrers for analytics and navigation behaviour.

## 6.3 `Cache-Control: no-store`

`no-store` rather than `no-cache`, because `no-cache` permits storage with revalidation while `no-store` forbids storage.

A findings response must not persist in a shared proxy or on disk. `AUTHORIZATION.md` §12 makes this the HTTP counterpart of the application-cache rule: nothing authorized for one caller is retained where another could reach it.

## 6.4 Download Responses

| Header | Value |
|--------|-------|
| `Content-Type` | The artifact's actual type |
| `Content-Disposition` | `attachment; filename="…"; filename*=UTF-8''…` |
| `X-Content-Type-Options` | `nosniff` |
| `Cache-Control` | `no-store` |
| `Content-Security-Policy` | `default-src 'none'; sandbox` |

`attachment` rather than `inline` for HTML reports is essential: `inline` would render scanned-site content in our origin's security context, which is the exact chain `../05_FRONTEND/REPORT_PAGE.md` §6.2 avoids.

Filename construction is specified in `../07_REPORTS/EXPORTS.md` §5.5 — sanitized, with both the ASCII and RFC 5987 forms, since an unsanitized filename derived from a domain is a header-injection vector.

---

# 7. `Permissions-Policy`

```
accelerometer=(), ambient-light-sensor=(), autoplay=(), battery=(),
camera=(), display-capture=(), document-domain=(), encrypted-media=(),
fullscreen=(self), gamepad=(), geolocation=(), gyroscope=(),
magnetometer=(), microphone=(), midi=(), payment=(),
picture-in-picture=(), publickey-credentials-get=(self),
screen-wake-lock=(), serial=(), usb=(), xr-spatial-tracking=()
```

## 7.1 Deny Everything, Then Grant Two

`fullscreen=(self)` supports full-screen chart viewing in `../05_FRONTEND/DASHBOARD.md`.

`publickey-credentials-get=(self)` is granted for WebAuthn, which `PASSWORD_POLICY.md` §9.1 places in Phase 3. Granting it now costs nothing — the API is unused until then — and means the header does not need changing when MFA arrives, which is one fewer thing to get wrong during that work.

## 7.2 `document-domain=()` Matters

Setting `document.domain` relaxes same-origin restrictions between a page and its subdomains, which is a deliberate weakening of origin isolation. Nothing in the application needs it, and disabling it prevents an injected script from using it.

---

# 8. CSP Reporting

## 8.1 The Endpoint

`POST /api/v1/csp-report`, unauthenticated because the browser sends it without credentials.

| Control | Reason |
|---------|--------|
| Aggressively rate-limited per IP | An unauthenticated write endpoint |
| Body capped at 8 KiB | Resource bound |
| Schema-validated; malformed reports discarded | Untrusted input |
| Stored aggregated, not per-event | Volume |
| `blocked-uri` truncated to origin | May contain a URL with data |
| Never rendered in any interface without escaping | It is attacker-influenced content |

## 8.2 Reports Are Untrusted Input

A CSP report is a browser-supplied JSON body that anyone can post. It is treated with the same suspicion as any other unauthenticated input — validated, bounded, and escaped wherever displayed.

The failure mode worth naming: a report viewer that renders `blocked-uri` without escaping is an XSS vulnerability in a security monitoring tool, which is both ironic and entirely plausible. `OUTPUT_ENCODING.md` §8 covers the general rule.

## 8.3 What Reports Are Used For

| Signal | Meaning |
|--------|---------|
| A sudden rise in `script-src` violations | Possible injection attempt, or a broken deployment |
| Violations naming an unknown external host | Possible injected content or a browser extension |
| Steady violations on one route | A legitimate resource the policy blocks |
| `base-uri` violations | Almost certainly an injection attempt |

**Extension noise is the dominant signal, and it must be filtered rather than alerted on.** Browser extensions inject scripts and styles constantly, and every one produces a violation report. A policy monitored without filtering produces enough noise that real violations are missed — which is how CSP reporting typically fails as a control.

---

# 9. Header Placement

| Header | Set By | Why There |
|--------|--------|-----------|
| Application CSP | Next.js `next.config.ts` + middleware | Requires nonce coordination with rendering |
| Application other headers | `next.config.ts` | Framework-adjacent, version-controlled with the app |
| API headers | FastAPI middleware | Applied to every response including errors |
| HSTS | Nginx **and** the application | Must be present even if the app fails |
| `Server` suppression | Nginx | The proxy adds it |
| Download headers | FastAPI response construction | Per-artifact values |
| Report artifact CSP | A `<meta>` tag in the artifact | There is no server to send a header |

## 9.1 HSTS Is Set at Both Layers

If the application returns a `502`, Nginx generates the response and the application's headers are absent.

HSTS must be present on that response too — a browser learning the policy only from successful responses has a gap during an outage. This is the general principle: headers that must never be missing are set at the layer that always responds.

## 9.2 The API Set Is Middleware, Not Route Decoration

Middleware covers every response, including exception handlers and validation failures that never reach a route.

Route-level decoration means a new route is unprotected until someone remembers. `AUTHORIZATION.md` §11.1 makes the same argument for administrative gating: the correct default requires removing something to break, not remembering something to maintain.

---

# 10. Rules

| Rule | Threat |
|------|--------|
| Every surface has an explicit, documented policy | T2 |
| The application CSP is nonce-based with `strict-dynamic` | T2 |
| The nonce is per-request, ≥128 bits, from a CSPRNG | T2 |
| `script-src` never includes `'unsafe-inline'` or `'unsafe-eval'` | T2 |
| `style-src 'unsafe-inline'` is a documented, reviewed compromise | T2 |
| `connect-src` lists origins explicitly; no wildcards | T6 |
| `img-src` permits no external hosts | T1 |
| `frame-src 'none'`; report HTML is never embedded | T2 |
| `base-uri 'none'` | T2 |
| `object-src 'none'` | T2 |
| A new or changed CSP ships report-only for one release cycle first | Availability |
| HSTS carries `includeSubDomains` and `preload` | T3 |
| HSTS is set at both Nginx and the application | T3 |
| `X-Frame-Options: DENY` accompanies `frame-ancestors 'none'` | T2 |
| `nosniff` on every response on every surface | T2 |
| `Cache-Control: no-store` on all authenticated API responses | T4 |
| HTML reports are served `attachment`, never `inline` | T2 |
| `Permissions-Policy` denies by default | Least privilege |
| API headers are applied by middleware, not per route | T9 |
| `Server` and `X-Powered-By` are suppressed | T9 |
| CSP reports are treated as untrusted input and escaped when displayed | T2 |
| Extension noise is filtered before alerting | Signal quality |
| The report artifact policy is stricter than the application's | T2 |

---

# 11. Verification

| Assertion | Type |
|-----------|------|
| Every documented header is present on an application response | Automated |
| Every documented header is present on an API response | Automated |
| HSTS is present on a `502` generated by Nginx | Automated |
| The CSP nonce differs between two consecutive responses | Automated |
| The nonce is ≥16 bytes of entropy | Automated |
| `script-src` contains neither `'unsafe-inline'` nor `'unsafe-eval'` | Automated |
| `connect-src` contains no wildcard | Automated |
| `img-src` contains no external host | Automated |
| An injected script without a nonce does not execute | Automated, Playwright |
| An injected `<base>` tag has no effect | Automated, Playwright |
| A `fetch` to an external origin from the app is blocked | Automated, Playwright |
| An HTML report download carries `Content-Disposition: attachment` | Automated |
| Authenticated API responses carry `no-store` | Automated |
| No response carries `Server` or `X-Powered-By` | Automated |
| The report artifact contains the documented `<meta>` CSP | Automated |
| A CSP report with a script payload in `blocked-uri` renders escaped | Automated |
| The CSP report endpoint rejects a 9 KiB body | Automated |
| InspectWP's own scanner reports no `HDR-` findings against its domains | Automated, release gate |

## 11.1 The Last Assertion Is the Release Gate

`VERIFICATION.md` §4 runs InspectWP's scanner against InspectWP's own domains, and an open `HDR-` finding blocks a release.

This is the concrete form of `README.md` §2.1. A product that reports a missing `Content-Security-Policy` on a customer's site while lacking one has no argument to make, and the only way that stays true is to make it a gate rather than an intention.

---

# 12. Summary

This document discharges the complete Content-Security-Policy that `../05_FRONTEND/ROUTING.md` deferred, and specifies the header set on all three of InspectWP's response surfaces — application, API, and downloaded report artifact.

The three policies differ, and the ordering is counter-intuitive: the **report artifact** gets the strictest policy, not the application. The artifact contains scanned-website content and is opened in contexts InspectWP does not control, so `connect-src 'none'` and `img-src data:` leave an injected script with nowhere to send anything. The application needs to execute its own JavaScript to function, so it gets a nonce-based `script-src` with `strict-dynamic` instead. The API renders nothing and gets `default-src 'none'` — which looks like theatre on a JSON response and is not: a `Content-Type` mistake causing a findings response to be treated as a document would be a stored-XSS delivery path, and the policy costs nothing.

Two compromises are recorded rather than hidden. `style-src 'unsafe-inline'` is required because Next.js, Recharts, and Radix all set inline styles that cannot carry a nonce; the residual risk is defacement and narrow-channel CSS exfiltration rather than code execution, and it is revisited whenever the libraries make nonce-gated styles workable. And `strict-dynamic` means a nonce-bearing script can load any script it chooses, so it does not protect against a compromised dependency — accepted because the alternative is `'unsafe-inline'` on `script-src`, which is strictly worse.

Several placement decisions matter as much as the values. HSTS is set at Nginx **and** in the application, because a `502` is generated by the proxy and a browser that learns the policy only from successful responses has a gap during an outage. API headers come from middleware rather than route decoration, so a new route is protected by default. And the CSP must live in framework configuration rather than in Nginx, because a per-request nonce has to be coordinated with the rendered markup — a reused nonce is equivalent to `'unsafe-inline'` for anyone who has seen it once.

Finally, this document has a gate the others do not. InspectWP's own scanner flags weak and missing headers as `HDR-` findings, and an open one against the platform's own domains blocks a release. Every header the product recommends is a header the product must set, and making that a gate rather than an intention is the only way it stays true.

---

# 13. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `API_SECURITY.md`
- `XSS.md`
- `CSRF.md`
- `OUTPUT_ENCODING.md`
- `AUTHORIZATION.md`
- `PASSWORD_POLICY.md`
- `ENCRYPTION.md`
- `VERIFICATION.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/PERFORMANCE.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../05_FRONTEND/DASHBOARD.md`
- `../05_FRONTEND/ERROR_BOUNDARIES.md`
- `../05_FRONTEND/FORMS.md`
- `../05_FRONTEND/TABLES.md`
- `../07_REPORTS/HTML_REPORT.md`
- `../07_REPORTS/EXPORTS.md`
- `../10_DEPLOYMENT/NGINX.md`
- `../10_DEPLOYMENT/HTTPS.md`

---

# 14. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Security Headers specification; discharges the CSP deferred from `../05_FRONTEND/ROUTING.md` §7.5 |
