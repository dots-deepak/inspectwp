# InspectWP - CSRF Protection

**Project:** InspectWP  
**Document:** Cross-Site Request Forgery Protection  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

InspectWP does not use CSRF tokens. That is a conclusion, not an omission, and this document is the reasoning behind it — written down because "we don't have CSRF tokens" is indistinguishable from a gap unless the argument is recorded.

The short version: CSRF exists because browsers attach cookies automatically. InspectWP's API takes credentials from an `Authorization` header, which a browser never attaches on its own. The one cookie the platform does use is scoped and flagged so that it cannot be triggered cross-site.

This document specifies where the exposure actually is, which controls close it, and the conditions under which the conclusion would stop holding.

Threat: **T3**.

---

# 2. Scope

## In Scope

- The CSRF threat model as it applies to this architecture
- Why a Bearer-header API is not CSRF-exposed
- The refresh cookie: the only real exposure, and its controls
- Why no CSRF token is used
- Login and logout CSRF
- The conditions that would require a token
- Verification

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| CORS policy | `API_SECURITY.md` §5 |
| Cookie attributes as part of the session model | `AUTHENTICATION.md` §6.2 |
| XSS, which defeats every CSRF control | `XSS.md` |
| Header set | `HEADERS.md` |

---

# 3. What CSRF Is, Precisely

An attacker causes a victim's browser to send a state-changing request to InspectWP, and the browser attaches the victim's credentials because the browser attaches credentials to requests based on **destination**, not on **initiator**.

```
Victim is logged in to InspectWP
        │
        ▼
Victim visits attacker.example
        │
        ▼
The page triggers a request to inspectwp.com
        │
        ▼
Does the browser attach the victim's credentials?
        │
        ├── credentials are in a cookie ──► YES, automatically
        │                                    the request is authenticated
        │                                    CSRF is possible
        │
        └── credentials are in a header ──► NO
                                             the attacker's page must set it
                                             it cannot read the token to do so
                                             CSRF is not possible
```

## 3.1 The Distinction That Decides Everything

CSRF is not about *sending* a request cross-origin — anyone can send a request to any public endpoint at any time. It is about the request being **authenticated** without the attacker holding the credential.

A hostile page can `POST` to `https://api.inspectwp.com/v1/scans` right now. Without an `Authorization` header it receives `401`, which is not an attack. The attack requires the browser to supply authentication the attacker does not possess, and that only happens with cookies.

## 3.2 CORS Does Not Prevent CSRF

The most common confusion in this area, and worth stating explicitly.

| Mechanism | Governs |
|-----------|---------|
| CORS | Whether **script** may **read a response** cross-origin |
| CSRF defence | Whether a **request** may be **authenticated** cross-origin |

A CSRF attack does not need to read the response. Starting a scan, deleting a report, or changing an email address is damage done at request time. `API_SECURITY.md` §5.4 makes the same point from the other direction: CORS is not an access control.

CORS *does* contribute indirectly, via preflight — §6.3 — but it is not the defence.

---

# 4. The API Is Not CSRF-Exposed

## 4.1 Bearer Credentials Are Not Automatic

`../04_API/AUTHENTICATION.md` §4 sends the access token as `Authorization: Bearer <token>`.

The browser does not attach that header to any request it did not originate from code holding the token. An attacker's page would have to set it, which requires reading the token, which requires script execution in InspectWP's origin — at which point the attacker has XSS and CSRF is irrelevant.

## 4.2 The Token Is Not Reachable From Another Origin

`../05_FRONTEND/AUTH_FLOW.md` §3.2 stores the access token in a module-level JavaScript variable.

| Storage | Reachable Cross-Origin |
|---------|:---------------------:|
| Cookie | Attached automatically — the CSRF vector |
| `localStorage` | No, but readable by same-origin script |
| Module variable | No, and not persisted |

Same-origin policy prevents an attacker's page from reading a variable in ours. There is no mechanism by which `attacker.example` obtains the token.

## 4.3 Every State-Changing Endpoint Requires the Header

No mutation endpoint accepts cookie authentication. Not as a fallback, not for convenience, not in development.

**This is the invariant the whole document rests on.** If one endpoint accepted the refresh cookie for authentication, that endpoint would be CSRF-exposed and every argument here would fail for it. `VERIFICATION.md` §11.1 asserts it across the generated route table rather than trusting review.

---

# 5. The Refresh Cookie — The Only Real Exposure

## 5.1 Why There Is a Cookie at All

The refresh token must survive a page reload and must not be readable by script. A cookie with `HttpOnly` is the only browser storage with both properties: `localStorage` survives reload but is script-readable; a module variable is not script-readable cross-origin but does not survive reload.

So the platform accepts one cookie, and it is the one place CSRF needs analysing.

## 5.2 What a CSRF Attack Would Achieve

Nothing useful, and the reason is worth spelling out.

If a hostile page could trigger `POST /api/v1/auth/refresh`, the browser would attach the cookie and the endpoint would rotate the token and return a new access token **in the response body**.

The attacker cannot read that response — CORS blocks it, since `attacker.example` is not in the allowlist per `API_SECURITY.md` §5.3. So the outcome is: the victim's refresh token rotates, and the attacker learns nothing.

The victim's client then presents its now-superseded token at its next refresh, which triggers reuse detection and revokes the family per `AUTHENTICATION.md` §6.5. The victim is logged out.

**So the worst case is a forced logout.** That is a nuisance, not a compromise — and it is closed anyway by the controls below.

## 5.3 The Controls

| Control | Effect |
|---------|--------|
| `SameSite=Strict` | The browser does not send the cookie on any cross-site request |
| `HttpOnly` | Script cannot read it |
| `Secure` | Never sent over cleartext |
| `Path=/api/v1/auth` | Only refresh and logout paths receive it |
| No `Domain` | Not shared with sibling subdomains |
| CORS exact-match origins | A hostile origin cannot read the response |
| Rotation with reuse detection | A replayed token revokes the family |

## 5.4 `SameSite=Strict` Is the Defence

This is the CSRF control. `Strict` means the browser withholds the cookie on **every** cross-site request — not only on subresource loads but on top-level navigation initiated from another site.

`Lax`, the browser default, would still send the cookie on top-level `GET` navigation. That is why `Strict` is chosen rather than accepted by default: the refresh endpoint is `POST`-only, so `Lax` would likely be adequate — but relying on a method restriction to make a cookie policy safe is a chain of two assumptions where one suffices.

**The cost of `Strict`**, and it is real: a user following a link from an external site — an email, a Slack message, a search result — arrives at `app.inspectwp.com` without the cookie being sent on that navigation. `../05_FRONTEND/AUTH_FLOW.md` §7 handles this: the application makes its own same-site request to refresh, which does carry the cookie, so the user is authenticated a moment after landing rather than being shown a login form.

## 5.5 `Path` Reduces the Exposed Surface

`Path=/api/v1/auth` means only the auth endpoints ever receive the long-lived credential. `AUTHENTICATION.md` §6.2 covers the logging benefit; the CSRF benefit is that the set of endpoints for which cookie-based CSRF is even conceivable is two: refresh and logout.

A smaller surface is a smaller argument to maintain.

---

# 6. Additional Layers

Not required given §5, and present because `SECURITY_ARCHITECTURE.md` §7 requires every significant threat to be covered at three or more layers.

## 6.1 JSON-Only Request Bodies

`API_SECURITY.md` §7.1 requires `application/json` on every request body.

An HTML form cannot send JSON. Forms are limited to `application/x-www-form-urlencoded`, `multipart/form-data`, and `text/plain` — and all three are rejected with `415`.

**This closes the no-script CSRF path.** A form auto-submitted by an attacker's page is the classic delivery mechanism precisely because it needs no JavaScript and triggers no preflight. Requiring JSON eliminates it.

## 6.2 No Multipart Anywhere

`multipart/form-data` is rejected on every endpoint in Phase 1. `API_SECURITY.md` §7.3 explains the broader reasoning; for CSRF it removes the second form-based delivery path.

## 6.3 Preflight on Every Cross-Origin State Change

A cross-origin `fetch` with `Content-Type: application/json` is not a "simple request", so the browser issues an `OPTIONS` preflight first.

The preflight is answered against the exact-match origin allowlist in `API_SECURITY.md` §5.3. A hostile origin fails preflight and the actual request is never sent.

This is where CORS *does* contribute to CSRF defence — not by governing the response, but by causing the request to be gated before it happens. §3.2's distinction still holds: this works because the content-type requirement forces a preflight, not because CORS is a CSRF control.

## 6.4 `Origin` Is Not Validated on Every Request

A deliberate omission worth recording.

Validating the `Origin` header on state-changing requests is a legitimate CSRF defence. It is not used here because it would add a check whose failure mode is opaque — a client that omits `Origin`, such as a Phase 2 server-side API consumer, would be rejected with no clear reason — while providing no additional protection over §5.4 and §6.1.

CORS preflight already performs origin validation for browser clients. Duplicating it in application code would mean two places to keep the allowlist correct.

## 6.5 `form-action 'self'`

`HEADERS.md` §5.2 sets it. This is the reverse direction: it prevents an injected form on *our* page from posting to an attacker's origin.

Not CSRF as defined in §3, but the same family of concern, and it costs nothing.

---

# 7. Login and Logout CSRF

## 7.1 Login CSRF

The attack: an attacker forces a victim's browser to log in to an account the attacker controls. Subsequent victim activity happens under the attacker's account, where the attacker can observe it.

Why it does not apply here:

| Reason |
|--------|
| Login returns tokens in the response body, which a hostile origin cannot read |
| The access token must be captured by our own script to be used |
| A cross-origin login attempt requires a preflight against the origin allowlist |
| The refresh cookie set by the response is `SameSite=Strict` and would not be sent from the attacker's context anyway |

There is no state in which the victim is "logged in as the attacker" in the application, because the application's session lives in a variable our script set — not in a cookie the browser adopted.

## 7.2 Logout CSRF

The attack: forcing a victim to log out. Low severity, and closed by `SameSite=Strict` on the refresh cookie, since logout requires it.

The reason it is not dismissed entirely: forced logout has been used as a step in more complex attacks — log the victim out, present a convincing re-authentication prompt, harvest credentials. Closing it is free, so it is closed.

## 7.3 Password Reset CSRF

Forcing a victim to request a password reset produces an email the victim did not ask for. It does not change anything, because completing a reset requires the token from that email.

Rate limiting per `../04_API/RATE_LIMITING.md` §6 bounds the nuisance value.

---

# 8. When This Conclusion Would Stop Holding

The most important section. A "no CSRF token needed" conclusion is contingent, and the conditions are recorded so a future change does not quietly invalidate it.

| Change | Consequence |
|--------|-------------|
| **Any endpoint accepts cookie authentication** | That endpoint becomes CSRF-exposed; a token becomes required |
| **The access token moves to a cookie** | The entire API becomes CSRF-exposed |
| **`SameSite` is relaxed to `Lax` or `None`** | The refresh endpoint becomes reachable cross-site |
| **A form-encoded or multipart endpoint is added** | The no-script form path reopens |
| **A cross-origin embedding context is introduced** | `SameSite=Strict` may need relaxing, requiring a token |
| **A subdomain becomes untrusted** | Cookie scoping and CORS need re-examination |
| **`GET` becomes state-changing anywhere** | Preflight protection is lost; `GET` never preflights |

## 8.1 The Last One Is the Easiest Mistake

A `GET` endpoint that changes state — a verification link, a one-click action, an unsubscribe — is CSRF-exposed by construction, because a simple `GET` triggers no preflight and can be caused by an `<img>` tag.

`../04_API/API_GUIDELINES.md` §5 requires `GET` to be safe and idempotent. `VERIFICATION.md` §11.2 asserts that no `GET` handler performs a write, because this is the kind of rule that erodes through a well-intentioned convenience feature.

## 8.2 Phase 2 Webhooks Are the Inverse Problem

`../04_API/WEBHOOKS.md` §7 signs outbound deliveries with an HMAC so the **receiver** can verify authenticity.

That is the mirror image of CSRF: InspectWP is the one sending an authenticated-looking request to someone else's endpoint, and the signature is what lets them distinguish a genuine delivery from a forged one. Same underlying problem — a request's origin cannot be trusted from its destination — solved with a signature because there is no browser and therefore no cookie.

## 8.3 A Token Would Be Added, Not Improvised

If any condition in §8 occurs, the response is the standard double-submit or synchronizer pattern: a per-session CSRF token issued alongside the session, required in a custom header on every state-changing request, validated server-side, and — critically — the endpoint continuing to reject cookie-only authentication where possible.

Recorded so the decision is a known path rather than an emergency design.

---

# 9. Rules

| Rule | Threat |
|------|--------|
| The API authenticates via `Authorization: Bearer` only | T3 |
| No endpoint accepts cookie authentication for a state change | T3 |
| The access token is never stored in a cookie | T3 |
| The refresh cookie is `HttpOnly`, `Secure`, `SameSite=Strict`, path-scoped | T3 |
| `SameSite=Strict` is explicit, never left to the browser default | T3 |
| The refresh cookie carries no `Domain` attribute | T3 |
| Request bodies must be `application/json` | T3 |
| Form-encoded and multipart bodies are rejected everywhere | T3 |
| CORS origins are exact-match from a configured list | T3 |
| `GET` is never state-changing | T3 |
| `form-action 'self'` is set | T2 |
| The conditions that would require a CSRF token are documented | Maintainability |

---

# 10. Verification

| Assertion | Type |
|-----------|------|
| No endpoint authenticates from a cookie | Automated, route-table sweep |
| A state-changing request without `Authorization` returns `401` | Automated |
| A request with only the refresh cookie returns `401` on a data endpoint | Automated |
| The refresh cookie carries all four required attributes | Automated |
| The refresh cookie carries no `Domain` attribute | Automated |
| The refresh cookie is absent from requests to non-auth paths | Automated, Playwright |
| A cross-site form submission to a mutation endpoint returns `415` | Automated |
| A `multipart/form-data` body returns `415` on every endpoint | Automated |
| A cross-origin `fetch` from an unlisted origin fails preflight | Automated, Playwright |
| No `GET` handler performs a database write | Automated, static analysis |
| A simulated cross-site navigation does not send the refresh cookie | Automated, Playwright |
| Following an external link results in an authenticated session without a login prompt | Automated, Playwright |

## 10.1 The First Assertion Is the One That Matters

Every argument in this document depends on no endpoint accepting cookie authentication. A single exception — added for convenience, for a webhook receiver, for a download link — would make that endpoint CSRF-exposed while the documentation continued to claim otherwise.

It is asserted across the generated route table rather than by review, because review catches this once and automation catches it forever.

---

# 11. Summary

InspectWP uses no CSRF tokens, and this document exists so that fact reads as a conclusion rather than a gap. CSRF is possible when the browser supplies credentials the attacker does not hold, and browsers do that only for cookies — attached by destination rather than by initiator. The API authenticates from an `Authorization` header, which a hostile page cannot set without first reading the token, which requires script execution in our origin, at which point the attacker has XSS and CSRF is beside the point.

The one cookie the platform uses is the refresh token, and it is the only place the analysis is non-trivial. Even there the worst outcome is modest: a hostile page that triggered a refresh could not read the response, so it would learn nothing and merely rotate the victim's token — causing a forced logout via reuse detection. `SameSite=Strict` closes it anyway, chosen explicitly rather than relying on the browser's `Lax` default, because the refresh endpoint being `POST`-only would probably make `Lax` sufficient and depending on two assumptions where one suffices is the wrong instinct. The cost is that a user arriving from an external link does not send the cookie on that navigation, which the application absorbs by making its own same-site refresh call.

Three additional layers exist because the architecture requires depth rather than because they are needed. Requiring JSON bodies eliminates the classic no-script attack — an auto-submitted HTML form, which cannot send JSON and triggers no preflight. Rejecting multipart removes the second form path. And the content-type requirement forces a CORS preflight on every cross-origin state change, which is where CORS genuinely contributes: not by governing the response, but by gating the request before it is sent.

Two clarifications are worth keeping. CORS is not a CSRF defence — it decides whether script may read a response, while a CSRF attack does damage at request time and never needs to read anything. And the conclusion here is contingent, so §8 lists the seven changes that would invalidate it. The easiest of those to introduce by accident is a state-changing `GET`, since a simple `GET` never preflights and can be triggered by an image tag — which is why "no `GET` handler writes" is asserted by static analysis rather than trusted to convention.

---

# 12. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `AUTHENTICATION.md`
- `API_SECURITY.md`
- `HEADERS.md`
- `XSS.md`
- `VERIFICATION.md`
- `../04_API/AUTHENTICATION.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/RATE_LIMITING.md`
- `../04_API/WEBHOOKS.md`
- `../05_FRONTEND/AUTH_FLOW.md`

---

# 13. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial CSRF Protection specification |
