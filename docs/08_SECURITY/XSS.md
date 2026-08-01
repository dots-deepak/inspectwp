# InspectWP - XSS Prevention

**Project:** InspectWP  
**Document:** Cross-Site Scripting Prevention  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

InspectWP's stored-XSS exposure is structurally unusual, and it is the reason this document exists as more than a restatement of standard practice.

In a typical application, stored XSS requires an attacker to submit hostile content through a form. In InspectWP, an attacker publishes hostile content on **their own website** and waits for someone to scan it. No account is needed, no form is submitted, and the platform's own scanner is the delivery mechanism — it fetches the content, stores it as evidence, and forwards it into reports, prompts, logs, and a headless browser.

The attacker does not even need to choose their victim. Anyone who scans a hostile site becomes one.

This document traces that chain, specifies the controls at each stage, and covers the conventional reflected and DOM cases.

Threat: **T2**.

---

# 2. Scope

## In Scope

- The scanned-content stored-XSS chain
- Reflected XSS
- Stored XSS from client-supplied fields
- DOM-based XSS
- The report artifact as an XSS delivery vehicle
- Markdown as a vector
- CSP's role and its limits
- Verification

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Encoding per destination | `OUTPUT_ENCODING.md` |
| The complete CSP | `HEADERS.md` §5 |
| Input validation | `INPUT_VALIDATION.md` |
| Report escaping implementation | `../07_REPORTS/HTML_REPORT.md` §10 |
| Token storage | `AUTHENTICATION.md` §5.3 |

---

# 3. Threat Model

| # | Attack | Type | Section |
|---|--------|------|---------|
| I1 | Hostile content on a scanned site executes in a report | **Stored** | §5 |
| I2 | Hostile content on a scanned site executes in the application | **Stored** | §5.5 |
| I3 | Hostile content executes in a log viewer | **Stored** | §5.7 |
| I4 | A project or website name executes when rendered | Stored | §6 |
| I5 | A validation error echoes a value that executes | Reflected | §7 |
| I6 | A query parameter reflected into the page executes | Reflected | §7.3 |
| I7 | A client-side route parameter reaches a sink | DOM | §8 |
| I8 | Markdown produces executing HTML or a `javascript:` link | Stored | §9 |
| I9 | AI output contains a working script or link | Stored | §9.4 |
| I10 | A report artifact executes on the recipient's machine | Stored | §10 |
| I11 | An injected script exfiltrates an access token | Consequence | §11 |
| I12 | An injected script performs actions as the user | Consequence | §11.3 |

---

# 4. Why This Platform Is Different

## 4.1 The Attacker Needs No Relationship With Us

```
Conventional stored XSS
────────────────────────
Attacker registers an account
      │
Attacker submits <script> through a form
      │
Validation, escaping, or a WAF may reject it
      │
Victim views the attacker's content
```

```
InspectWP stored XSS
────────────────────
Attacker publishes hostile content on their own site
      │  no account · no form · no submission
      ▼
Someone scans that site
      │  the victim self-selects
      ▼
Our scanner fetches and stores the content as evidence
      │  it cannot be rejected — it IS the finding
      ▼
Evidence flows to report HTML, PDF, UI, prompts, logs, CSV
      │
      ▼
Execution wherever encoding is missing
```

## 4.2 The Content Cannot Be Rejected

The point that shapes every control. A `Server:` header containing a script tag is a legitimate observation about a website, and refusing to record it means refusing to scan hostile sites — which is most of what a security scanner exists for.

`INPUT_VALIDATION.md` §8.1 states it: scanned content is captured, bounded, and encoded per destination. There is no validation gate that could apply.

## 4.3 A Hostile Site Is a Plausible Scan Target

Not hypothetical. Security professionals scan sites they suspect are compromised. A user auditing a site that an attacker has already defaced is a normal reason to use this product.

So the assumption throughout is that scan targets are actively hostile and are aware they are being scanned.

## 4.4 The Highest-Consequence Destination Leaves Our Control

A report artifact is downloaded and opened in a customer's browser, forwarded by email, or placed on a shared drive. `../07_REPORTS/SHARING.md` sends it to recipients with no InspectWP account.

An XSS in a report executes on a machine InspectWP does not control, in a context where the recipient trusts the file because it came from a security vendor. That is worse than an XSS in our own application, and it is why §10's controls are the strictest in the document.

---

# 5. The Scanned-Content Chain — I1, I2, I3

## 5.1 Where Hostile Content Enters

| Source | Rule Family |
|--------|-------------|
| Response headers | `HDR-` |
| Server and technology banners | `SRV-` |
| HTML meta tags and generator strings | `WP-`, `INF-` |
| Exposed file contents | `FIL-` |
| Cookie names and attributes | `COK-` |
| TLS certificate subject fields | `SSL-` |
| DNS record values | `DNS-` |
| Redirect target URLs | Multiple |
| Error page content | Multiple |

`../02_SCANNER/SCANNER_CATALOG.md` §7 defines the families. Every one produces evidence, and every evidence field is a potential carrier.

## 5.2 Treatment at Capture

| Step | Action |
|------|--------|
| Bound | 4 KiB per evidence excerpt |
| Strip control characters | Except tab, newline, carriage return |
| Replace invalid UTF-8 | With the replacement character, not dropped |
| Remove null bytes | Would truncate downstream |
| Redact secret-shaped values | **T6**, `../04_API/findings.md` §6.5 |
| Escape | **No** — stored raw |

`OUTPUT_ENCODING.md` §4.2 explains why escaping at capture would be wrong: the stored value must be the observed value, or the evidence misrepresents the finding.

## 5.3 The Destination Matrix

| Destination | Control | If It Fails |
|-------------|---------|-------------|
| JSON API response | JSON escaping | Safe as JSON; the client must encode |
| Report HTML | Entity escaping + sanitization + CSP | I1, I10 |
| Report PDF | No markup interpretation | Cosmetic only |
| Report JSON | JSON escaping | Consumer's concern |
| Application UI | React escaping | I2 |
| CSV export | Formula neutralization | Formula execution, not XSS |
| AI prompt | Delimiting | Prompt injection, not XSS |
| Log field | Structured field | I3 |
| Download filename | Character allowlist | Header injection |

## 5.4 Report HTML — I1

Three layers, per `../07_REPORTS/HTML_REPORT.md` §10:

| Layer | Control | Failure Mode It Covers |
|-------|---------|------------------------|
| 1 | Template autoescaping, never disabled | The default case |
| 2 | Sanitization of any structured content | A template author bypasses layer 1 |
| 3 | `<meta>` CSP in the artifact | Layers 1 and 2 both fail |

Layer 1 is the real control. Layers 2 and 3 exist because layer 1 is one `|safe` away from being absent, and `VERIFICATION.md` §15.2 greps for escape-disabling constructs precisely because that mistake is a single character with a total consequence.

`OUTPUT_ENCODING.md` §6.5 additionally forbids scanned content from reaching a `href`, `src`, `<script>`, `<style>`, or event-handler context, because entity escaping is insufficient in all five. The report content model — the discriminated-union sections in `../07_REPORTS/REPORT_ENGINE.md` §6 — makes those contexts unreachable rather than defended.

## 5.5 The Application UI — I2

React escapes `{value}` by default, which covers almost everything.

Two additional rules:

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §9 prohibits `dangerouslySetInnerHTML` for any value derived from scan data, without exception.

And `../05_FRONTEND/REPORT_PAGE.md` §6.2 renders the report view **from API data**, not from the generated artifact. This is the decisive control: if the artifact were embedded, scanned-site content would execute in the application's origin with access to the DOM and to the in-memory access token.

`HEADERS.md` §5.7 sets `frame-src 'none'` so that a future attempt to embed the artifact is blocked at the browser rather than quietly working.

## 5.6 React Does Not Protect URL Contexts

`<a href={value}>` with `value = "javascript:alert(1)"` produces a working XSS. React escapes text; it does not validate URLs.

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §9.4 requires a link component that validates the scheme against `http`, `https`, and `mailto`. Scan data does not currently produce user-facing links, and knowledge base references do — so the control applies where it is needed and is in place before it becomes needed elsewhere.

## 5.7 Log Viewers — I3

A log aggregator's web interface renders log fields. A field containing markup is an XSS in the operations tooling, executing in whatever session an engineer is using.

InspectWP does not control the third-party viewer, so the control is at emission: structured fields rather than interpolated messages, truncated to 256 characters, and scanned content never used as the message string. `OUTPUT_ENCODING.md` §9.4 covers it.

`HEADERS.md` §8.2 makes the equivalent point about the CSP report viewer. An XSS in a security monitoring tool is entirely plausible and particularly unfortunate.

---

# 6. Client-Supplied Stored Content — I4

Distinct from scanned content, and much simpler.

| Field | Rendered In |
|-------|-------------|
| Project name and description | UI, reports |
| Website label | UI, reports |
| User name | UI, reports, emails |
| Report title | UI, reports |
| Company name for white-label | Reports |

## 6.1 Same Treatment, Different Rejection Rules

These fields are validated on input — length-bounded, control characters rejected, NFKC-normalized — and then escaped on output identically to scanned content.

Validation is stricter because these values *can* be rejected. A project name containing a null byte is refused; a server banner containing one is recorded with the byte removed.

## 6.2 White-Label Branding Is the Notable Case

`../07_REPORTS/BRANDING.md` §5 places customer-supplied company names and colours into report templates.

| Field | Control |
|-------|---------|
| Company name | Length-bounded, entity-escaped |
| Colour values | Validated against a strict hex pattern |
| Logo, Phase 2 | Re-encoded, never stored as uploaded |

**Colour values matter more than they look.** A colour string interpolated into a `<style>` block is a CSS injection point — and `OUTPUT_ENCODING.md` §6.5 notes that CSS context has its own escaping rules with edge cases. Validating against `^#[0-9a-fA-F]{6}$` means the value cannot contain anything but hexadecimal digits, which removes the need to escape a CSS context correctly.

---

# 7. Reflected XSS — I5, I6

## 7.1 The API Reflects Almost Nothing

The primary defence is architectural. `../04_API/ERROR_HANDLING.md` §4.1 returns field names and machine codes, never the submitted value.

```json
{ "field": "url", "code": "invalid_scheme",
  "message": "Only http and https URLs are supported." }
```

The message is a fixed string from a catalogue. It is not constructed from the input.

## 7.2 Why Echoing Values Is Prohibited

`API_SECURITY.md` §10.3 lists it among the things errors never contain.

An echoed value is reflected content, and whether it executes depends entirely on how the client renders it. A client that displays an error message with `innerHTML` — a plausible implementation in someone else's Phase 2 integration — turns our helpful echo into their vulnerability.

Not echoing removes the dependency on every client's rendering discipline.

## 7.3 Query Parameters in the Application — I6

Next.js server components render on the server, and a query parameter interpolated into markup is a reflected XSS.

| Control | Source |
|---------|--------|
| Route parameters are typed and validated | `../05_FRONTEND/ROUTING.md` §5 |
| Search parameters are parsed with Zod | `../05_FRONTEND/ROUTING.md` §6 |
| Values render through JSX, never as HTML | `../05_FRONTEND/COMPONENT_GUIDELINES.md` §9 |
| CSP with a per-request nonce | `HEADERS.md` §5.3 |

An unparsed parameter reaching markup is prevented by the parsing requirement; the CSP is what holds if it does.

---

# 8. DOM-Based XSS — I7

## 8.1 The Sinks

| Sink | Status |
|------|--------|
| `innerHTML` | Prohibited for any dynamic value |
| `outerHTML` | Prohibited |
| `document.write` | Prohibited |
| `eval`, `new Function` | Prohibited; CSP omits `'unsafe-eval'` |
| `setTimeout`/`setInterval` with a string | Prohibited |
| `location` assignment from data | Scheme-validated |
| `dangerouslySetInnerHTML` | Prohibited for scan data |
| `element.setAttribute("on*", …)` | Prohibited |
| `<a href>` from data | Scheme-validated |

## 8.2 React Removes Most of the Class

React's declarative rendering means application code rarely touches the DOM directly. The sinks above are reachable but unusual, which is what makes a lint rule effective — a violation stands out rather than blending in.

`../05_FRONTEND/COMPONENT_GUIDELINES.md` §9 makes the prohibitions lint-enforced rather than review-enforced.

## 8.3 Third-Party Components Are the Residual Risk

Recharts, Radix under shadcn/ui, and any future dependency may use these sinks internally.

| Control | Source |
|---------|--------|
| Dependencies are pinned | `../05_FRONTEND/ARCHITECTURE.md` §12 |
| Vulnerability scanning in CI | `VERIFICATION.md` §10 |
| No untrusted data reaches a component's HTML-accepting prop | Review |
| CSP as containment | `HEADERS.md` §5 |

**`strict-dynamic` limits what CSP can do here**, and `HEADERS.md` §5.3 says so: a nonce-bearing script can load any script it chooses, so a compromised dependency is not stopped by the policy. Supply-chain risk is addressed by pinning and scanning, not by CSP.

---

# 9. Markdown — I8, I9

## 9.1 Where It Appears

| Source | Trust |
|--------|-------|
| Knowledge base entries | Administrator-authored, reviewed |
| AI-generated narrative | Untrusted model output |
| Scanned content | **Never rendered as markdown** |

## 9.2 HTML Is Disabled

Most markdown renderers pass raw HTML through by default, which makes markdown rendering an HTML injection path.

Both renderers — the application's and the report engine's — are configured with inline and block HTML disabled. `../05_FRONTEND/COMPONENT_GUIDELINES.md` §9.5 and `../07_REPORTS/REPORT_ENGINE.md` §8.

## 9.3 Schemes Are Allowlisted Separately

`[click](javascript:alert(1))` is valid markdown and produces a working link in a renderer that does not check schemes.

Disabling HTML does not cover this. The renderer's scheme allowlist is `http`, `https`, `mailto` — a separate configuration, and one commonly missed because disabling HTML feels like it should be sufficient.

## 9.4 AI Output Is Sanitized Despite Being Ours — I9

Model output is untrusted. A prompt injection from scanned content — the **T2** chain — could cause a model to emit a link or markup.

| Layer | Control |
|-------|---------|
| 1 | Prompt-level delimiting; `../06_AI/PROMPTS.md` §7 |
| 2 | Output schema validation; `../06_AI/AI_ARCHITECTURE.md` §12 |
| 3 | Safety gate on the response |
| 4 | Markdown rendered with HTML off and schemes allowlisted |
| 5 | CSP |

Layer 4 is where an injection that survived the AI gates is neutralized, which is why it is configured identically in both renderers rather than relying on the gates being complete.

---

# 10. The Report Artifact — I10

The highest-consequence case, restated because its context differs from everything else in this document.

## 10.1 It Executes Outside Our Control

Downloaded, emailed, placed on a shared drive, opened by a recipient with no account. The recipient trusts it because it came from a security vendor.

## 10.2 The Controls

| Control | Source |
|---------|--------|
| Entity escaping | `../07_REPORTS/HTML_REPORT.md` §10.2 |
| Sanitization | §10.3 |
| `<meta>` CSP | §10.4 |
| Served `attachment`, never `inline` | `HEADERS.md` §6.4 |
| Never rendered in the application | `../05_FRONTEND/REPORT_PAGE.md` §6.2 |
| No external resources | Self-contained |
| Checksum recorded | `../04_API/reports.md` §9.4 |

## 10.3 The Artifact CSP

```
default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';
img-src data:; font-src 'none'; connect-src 'none'; form-action 'none'; base-uri 'none'
```

`script-src 'unsafe-inline'` looks like a contradiction in an XSS document. The reasoning, from `HEADERS.md` §3.2: the artifact needs a small amount of inline script for section collapsing, and a nonce is meaningless in a file with no server to generate one per request.

**The containment is `connect-src 'none'` and `img-src data:`.** An injected script has no way to send anything anywhere — no `fetch`, no `XMLHttpRequest`, no `WebSocket`, no `sendBeacon`, and no external image request. It can deface the document it is already in, and it cannot exfiltrate.

That is a genuine limitation honestly stated rather than a claim that the artifact is unscriptable. The escaping layers are what prevent injection; the CSP is what makes a successful injection nearly worthless.

## 10.4 `attachment` Rather Than `inline`

`inline` would render the artifact in a browser tab on our origin — placing scanned-site content in the same origin as the application, which is the exact chain §5.5 avoids.

---

# 11. Consequences of a Successful XSS

## 11.1 Access Token Exposure — I11

`AUTHENTICATION.md` §5.3 covers the containment honestly.

| Storage | XSS Outcome |
|---------|-------------|
| `localStorage` | Token stolen; persists across sessions |
| Module variable | Token stolen; expires in ≤15 minutes |

Script execution in the origin means the token is reachable either way. The module variable removes *durable* theft — an injection that fires once cannot harvest a credential left behind for later — and removes the shared-browser case where persistent storage retains a token.

## 11.2 The Refresh Token Is Not Reachable

`HttpOnly` means injected script cannot read it. So an XSS yields at most fifteen minutes of access with no ability to renew — a materially different incident from indefinite account access.

## 11.3 Acting as the User — I12

An injected script can make authenticated requests during its window.

| Attempted Action | Blocked By |
|-----------------|------------|
| Change the password | Current password required |
| Change the email | Current password required |
| Read another tenant's data | `AUTHORIZATION.md` §7 |
| Modify a finding | The endpoint does not exist |
| Exfiltrate data to an external host | `connect-src` in `HEADERS.md` §5.6 |
| Create a persistent credential | Phase 2 keys will require re-authentication |

`connect-src 'self' https://api.inspectwp.com` is the control that matters most here: reading data is possible, and sending it somewhere is not.

## 11.4 The Report Artifact Case Is the Worst

An XSS in a report executes on a recipient's machine, outside our origin, with no session to steal and no API to call.

Which is why §10.3's `connect-src 'none'` is the correct containment: there is nothing to steal locally, so the only value in an artifact injection is exfiltration, and exfiltration is what the policy removes.

---

# 12. CSP's Role and Its Limits

## 12.1 What CSP Provides

| Directive | Prevents |
|-----------|----------|
| `script-src` with a nonce | Injected inline and external scripts |
| `connect-src` | Exfiltration |
| `object-src 'none'` | Plugin-based execution |
| `base-uri 'none'` | Relative-URL redirection into script loading |
| `frame-src 'none'` | Embedding the report artifact |
| `form-action 'self'` | An injected form posting off-origin |

## 12.2 What CSP Does Not Provide

| Limit | Consequence |
|-------|-------------|
| `style-src 'unsafe-inline'` is required | CSS injection is possible; `HEADERS.md` §5.4 |
| `strict-dynamic` propagates trust | A compromised dependency is not stopped |
| CSS exfiltration channels exist | Narrow, and real |
| The report artifact allows inline script | Contained by `connect-src 'none'` |

## 12.3 CSP Is the Last Layer, Not the First

Every limitation above is a reason not to treat CSP as the primary control. Escaping and encoding are the primary controls; CSP is what reduces the consequence when they fail.

A team that treats CSP as the defence relaxes it under pressure — a directive loosened to make a library work, and the last layer becomes decorative. `HEADERS.md` §5.10 requires report-only deployment for changes precisely so a policy is tightened deliberately rather than loosened reactively.

---

# 13. Rules

| Rule | Threat |
|------|--------|
| Scanned content is stored raw and encoded per destination | I1, I2 |
| Scanned content is never rejected; it is bounded and redacted | Product |
| Template autoescaping is never disabled for scan data | I1 |
| Scanned content never reaches URL, script, style, or event-handler contexts | I1 |
| Report HTML has three independent layers | I1, I10 |
| The application never renders the report artifact | I2 |
| `frame-src 'none'` enforces that at the browser | I2 |
| `dangerouslySetInnerHTML` is prohibited for scan-derived data | I2 |
| `href` values from data are scheme-validated; React does not do this | I2 |
| Scanned content in logs is a bounded structured field, never the message | I3 |
| Client-supplied text is validated on input and escaped on output | I4 |
| Branding colours are validated against a strict hex pattern | I4 |
| Error responses never echo submitted values | I5 |
| Route and search parameters are parsed before rendering | I6 |
| DOM sinks are lint-prohibited | I7 |
| CSP omits `'unsafe-eval'` | I7 |
| Markdown renders with HTML disabled | I8 |
| Markdown schemes are allowlisted separately | I8 |
| AI markdown output is sanitized despite originating from us | I9 |
| HTML reports are served `attachment`, never `inline` | I10 |
| The artifact CSP sets `connect-src 'none'` | I10 |
| Access tokens are never persisted client-side | I11 |
| The refresh token is `HttpOnly` | I11 |
| Credential changes require the current password | I12 |
| `connect-src` restricts exfiltration destinations | I12 |
| CSP is the last layer, never the first | All |

---

# 14. Verification

One shared corpus — script tags, event handlers, `javascript:` URLs, entity-encoded and double-encoded variants, SVG-based vectors, CSS expressions, and null-byte splits — asserted at every destination.

| Assertion | Type |
|-----------|------|
| Evidence containing the corpus survives storage byte-identically | Automated |
| A report containing the corpus executes no script when opened | Automated, Playwright |
| A report containing the corpus makes no network request when opened | Automated, Playwright |
| A PDF containing the corpus renders it as visible text | Automated |
| The application rendering the corpus executes no script | Automated, Playwright |
| No report template contains an escape-disabling construct | Automated, grep |
| No component passes scan data to `dangerouslySetInnerHTML` | Automated, lint |
| The application embeds no report artifact in any frame | Automated |
| A `javascript:` href in data produces an inert link | Automated |
| Markdown containing raw HTML renders as text | Automated |
| Markdown containing a `javascript:` link renders inert | Automated |
| An invalid branding colour is rejected | Automated |
| No error response echoes a submitted value | Automated |
| An unparsed query parameter cannot reach markup | Automated |
| A script without the CSP nonce does not execute | Automated, Playwright |
| A `fetch` to an external origin from the app is blocked | Automated, Playwright |
| An injected `<base>` tag has no effect | Automated, Playwright |
| An HTML report download carries `Content-Disposition: attachment` | Automated |
| The artifact contains the documented `<meta>` CSP | Automated |
| No log line contains an unescaped newline from scanned content | Automated |
| InspectWP's own scanner reports no CSP finding against its domains | Automated, release gate |

## 14.1 Browser-Level Assertions Are Required

Asserting that output *contains entities* proves the escaping function ran. It does not prove no script executed — double-encoding, SVG vectors, and mutation-XSS all produce output that looks escaped and executes anyway.

`VERIFICATION.md` §15.3 runs the corpus through a real browser and asserts that no script executed and no network request was made. That is the only assertion that tests the property rather than the implementation.

---

# 15. Summary

InspectWP's stored-XSS exposure inverts the usual shape. An attacker does not need an account, a form, or a chosen victim — they publish hostile content on their own website and wait for someone to scan it, and the platform's own scanner becomes the delivery mechanism. Anyone who audits a compromised site is a candidate victim, and auditing compromised sites is a normal reason to use this product. So every control here assumes scan targets are actively hostile and aware they are being scanned.

The content cannot be rejected, which is the constraint that shapes everything else. A `Server:` header containing a script tag is a legitimate observation, and refusing to record it means refusing to scan hostile sites. So content is captured raw, bounded, secret-redacted, and encoded separately at each of nine destinations — and the stored value stays unescaped, because evidence that has been silently altered is evidence a security professional cannot rely on.

The highest-consequence destination is the one that leaves our control. A report artifact is opened on a recipient's machine, forwarded by email, trusted because it came from a security vendor. Its CSP allows `script-src 'unsafe-inline'` — which looks like a contradiction in an XSS document and is stated honestly rather than hidden: a nonce is meaningless in a file with no server, and the artifact needs a little inline script. The containment is `connect-src 'none'` and `img-src data:`, which leave an injected script able to deface the document it is already in and unable to send anything anywhere. The escaping layers prevent injection; the policy makes a successful one nearly worthless.

Two decisions in the application are the ones that matter most, and both are refusals rather than filters. The report view is rendered from API data rather than from the generated artifact, so scanned-site content never executes in our origin — and `frame-src 'none'` means a later attempt to embed it is blocked rather than quietly working. And scanned content is forbidden from reaching URL, script, style, and event-handler contexts in reports, because entity escaping is insufficient in all four; the discriminated-union section model makes those contexts unreachable instead of defended.

Three residual limits are recorded rather than papered over. `style-src 'unsafe-inline'` is required by the framework and the component libraries, so CSS injection and its narrow exfiltration channels remain possible. `strict-dynamic` means a compromised dependency is not stopped by the policy, so supply-chain risk is handled by pinning and scanning instead. And an XSS in the application still yields fifteen minutes of read access, bounded because credential changes require the current password and `connect-src` denies the exfiltration path. The general principle: CSP is the last layer, never the first — a team that treats it as the defence eventually loosens a directive to make a library work, and the last layer becomes decorative.

---

# 16. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `OUTPUT_ENCODING.md`
- `INPUT_VALIDATION.md`
- `HEADERS.md`
- `CSRF.md`
- `AUTHENTICATION.md`
- `AUTHORIZATION.md`
- `AUDIT_LOGGING.md`
- `VERIFICATION.md`
- `../02_SCANNER/SCANNER_CATALOG.md`
- `../04_API/ERROR_HANDLING.md`
- `../04_API/findings.md`
- `../04_API/reports.md`
- `../05_FRONTEND/ARCHITECTURE.md`
- `../05_FRONTEND/ROUTING.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../05_FRONTEND/REPORT_PAGE.md`
- `../06_AI/PROMPTS.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../07_REPORTS/REPORT_ENGINE.md`
- `../07_REPORTS/HTML_REPORT.md`
- `../07_REPORTS/BRANDING.md`
- `../07_REPORTS/SHARING.md`

---

# 17. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial XSS Prevention specification |
