# InspectWP - Input Validation

**Project:** InspectWP  
**Document:** Input Validation and SSRF Defence  
**Version:** 1.0  
**Status:** Approved  
**Owner:** Security Engineering Team  
**Last Updated:** 31 July 2026

---

# 1. Purpose

`../01_ARCHITECTURE/ARCHITECTURE.md` §16 states two of its eight security principles as "never trust user input" and "always validate URLs". The second is listed separately from the first for a reason: in InspectWP, a URL is not merely input to validate — it is an instruction to make an outbound request, which makes URL validation a different and more consequential problem than field validation.

This document specifies both. §5 covers the general validation architecture. §6 is the complete SSRF threat model that `../04_API/websites.md` §6.5 deferred here, recorded in `README.md` §6.2.

There is a third category unique to this platform: content InspectWP itself harvests from scanned websites. It is untrusted, it arrives from the platform's own scanner rather than from a client, and it flows into prompts, reports, logs, and a headless browser. §8 covers it.

Threats: **T1** SSRF, **T2** scanned-content injection, contributing to **T4** and **T7**.

---

# 2. Scope

## In Scope

- The validation layer architecture
- Server-side validation with Pydantic
- Client-side validation with Zod, and its security status
- The complete SSRF threat model and URL validation
- Filter, sort, and pagination parameter validation
- Scanned-content treatment
- Webhook endpoint validation
- Validation error information discipline

## Out of Scope

| Concern | Authoritative Document |
|---------|------------------------|
| Per-field rules per resource | `../04_API/` resource documents |
| Query construction safety | `SQL_INJECTION.md` |
| Encoding on output | `OUTPUT_ENCODING.md`, `XSS.md` |
| Prompt injection specifics | `../06_AI/PROMPTS.md` §7 |
| Request size bounds | `API_SECURITY.md` §8 |
| Form UX | `../05_FRONTEND/FORMS.md` |

---

# 3. Threat Model

| # | Attack | Threat | Section |
|---|--------|--------|---------|
| F1 | Register a URL pointing at an internal service | **T1** | §6 |
| F2 | Use a hostname that resolves into private space | **T1** | §6.5 |
| F3 | Change DNS after registration so the scan hits internal space | **T1** | §6.6 |
| F4 | Redirect a scan from a public site to an internal one | **T1** | §6.7 |
| F5 | Reach a cloud metadata endpoint | **T1** | §6.4 |
| F6 | Use a non-HTTP scheme to reach a local resource | **T1** | §6.3 |
| F7 | Encode a payload to bypass syntactic checks | T1, T2 | §6.9 |
| F8 | Register a webhook endpoint pointing internally | **T1** | §9 |
| F9 | Inject SQL through a filter parameter | T4 | §7 |
| F10 | Filter or sort on a column that discloses or scans | T4, T7 | §7.2 |
| F11 | Tamper with a pagination cursor | T4 | §7.4 |
| F12 | Submit a value that passes validation and breaks a downstream consumer | T2 | §8 |
| F13 | Cause resource exhaustion with a pathological regex input | Availability | §5.6 |
| F14 | Learn internals from a validation error | T9 | §10 |

---

# 4. The Layer Architecture

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1 · Client — Zod                                        │
│ Purpose: usability. Immediate feedback, fewer round trips.     │
│ Security value: NONE. Bypassable with one curl command.       │
├──────────────────────────────────────────────────────────────┤
│ Layer 2 · Edge — Nginx                                        │
│ Purpose: resource bounds. Body, header, and query size.        │
│ Security value: DoS resistance before allocation.             │
├──────────────────────────────────────────────────────────────┤
│ Layer 3 · API boundary — Pydantic          ◄── AUTHORITATIVE  │
│ Purpose: type, shape, range, format, and every bound.         │
│ Security value: the boundary. Nothing untyped passes it.      │
├──────────────────────────────────────────────────────────────┤
│ Layer 4 · Domain — service layer                              │
│ Purpose: rules requiring database or business context.        │
│ Security value: uniqueness, ownership, state legality.        │
├──────────────────────────────────────────────────────────────┤
│ Layer 5 · Persistence — PostgreSQL                            │
│ Purpose: the final invariant. Constraints, types, checks.     │
│ Security value: correctness even if a layer above is bypassed.│
├──────────────────────────────────────────────────────────────┤
│ Layer 6 · Execution — pre-request revalidation                │
│ Purpose: state may have changed since acceptance.             │
│ Security value: F3 — the only layer that catches DNS drift.   │
└──────────────────────────────────────────────────────────────┘
```

## 4.1 Layer 1 Has No Security Value, and Saying So Matters

Zod validation in `../05_FRONTEND/FORMS.md` improves the product and protects nothing. An attacker does not use the form.

Stating this explicitly prevents the failure where a rule exists only on the client — for instance a URL check implemented in Zod and assumed to be enforced. `VERIFICATION.md` §12.2 asserts that every client-side rule has a server-side counterpart, by submitting each invalid value directly to the API.

## 4.2 Layer 6 Is the One Most Systems Lack

Validation at acceptance is standard. Re-validation at execution is not, and for InspectWP it is essential.

A website registered on Monday is scanned on Tuesday. Between those moments the hostname's DNS record can change to point at `127.0.0.1`. The registration-time check was correct and is now irrelevant. §6.6 is the control.

## 4.3 Layer 5 Constraints Are Not Redundant

Database constraints duplicate checks the application already performs. `../03_DATABASE/DATABASE_SCHEMA.md` §11 keeps them anyway.

They are the invariant that holds when a migration script, an administrative query, a future service, or a bug in layer 3 writes directly. A `CHECK` constraint on a severity enum means an invalid severity cannot exist in the database regardless of what wrote it — and `../07_REPORTS/` and `../06_AI/` both assume finding data is well-formed.

---

# 5. Server-Side Validation

## 5.1 Pydantic Is the Boundary

Every request body, path parameter, and query parameter is validated by a Pydantic model before a handler runs.

There is no path by which an unvalidated value reaches business logic. `../04_API/API_GUIDELINES.md` §7 requires explicit request and response models on every endpoint.

## 5.2 What Every Model Declares

| Constraint | Requirement |
|-----------|-------------|
| Type | Always explicit; never `Any` |
| String length | `max_length` on every string, without exception |
| Numeric range | `ge`/`le` on every number |
| Collection length | `max_items` on every list |
| Enums | Python enums, never free strings |
| Optionality | Explicit; `None` distinguished from absent |
| Extra fields | **Forbidden** — §5.4 |
| Format | Pattern or a dedicated validator |

## 5.3 An Unbounded String Is a Review Failure

`API_SECURITY.md` §8.3 makes it a rule. The reasoning:

A 256 KiB body bound does not protect a single field. One unbounded string can carry the whole 256 KiB into a regular expression, a Unicode normalization pass, a database column, a log line, an AI prompt, and a report.

Each of those has a cost or a limit that a large value violates. The bound belongs at the field, where the legitimate maximum is known.

## 5.4 Extra Fields Are Rejected, Not Ignored

`model_config = ConfigDict(extra="forbid")` on every request model.

Ignoring unknown fields is the common default and it hides two failures. A client sending `is_admin: true` receives a success response and reasonably believes it worked — a silent no-op is worse than an error. And a field renamed in a refactor leaves clients sending the old name and receiving success while nothing happens.

`422` with the offending field named is the correct answer to both.

## 5.5 Enums Rather Than Strings

A severity, a status, a report format, a sort direction — all Python enums.

A free string accepted and compared later means the invalid-value check lives wherever the comparison happens, and one code path will get it wrong. An enum rejects at the boundary, and downstream code can assume validity.

## 5.6 Regular Expression Safety — F13

Every pattern used in validation is reviewed for catastrophic backtracking.

The dangerous shapes are nested quantifiers and alternation with overlapping branches — `(a+)+`, `(a|a)*`. A crafted input against such a pattern consumes exponential time and stalls a worker.

| Control | Effect |
|---------|--------|
| Field length bounds precede the pattern | An exponential blow-up needs length |
| Patterns are anchored | No unbounded scanning |
| Nested quantifiers are prohibited | Reviewed at authoring time |
| Complex formats use parsers, not patterns | URLs and emails especially |
| Pattern evaluation is benchmarked in tests | `VERIFICATION.md` §12.3 |

URLs are parsed, never regex-matched. §6 explains why a regex is the wrong tool for a URL entirely.

## 5.7 Unicode Normalization

Text fields are NFKC-normalized before validation.

Without it, two visually identical strings differ byte-wise, which breaks uniqueness checks and permits homograph confusion in names and project titles. `PASSWORD_POLICY.md` §3.5 covers the password-specific case, where normalization must happen at registration, change, **and** verification or the hash never matches.

## 5.8 Null Bytes Are Rejected

A null byte in a string field is rejected outright rather than stripped.

Null bytes truncate strings in C-based libraries — including some database drivers and filesystem calls — so a value that passes validation can become a shorter, different value downstream. Rejection is safer than sanitization, because sanitization requires knowing every downstream consumer's behaviour.

---

# 6. URL Validation and SSRF

This section discharges the deferral from `../04_API/websites.md` §6.5.

## 6.1 Why SSRF Is a Core-Function Risk Here

Most applications encounter SSRF at an edge — an avatar fetcher, a link previewer, a webhook. InspectWP's central function is *fetch the URL the user gave us and analyse the response*.

That means SSRF cannot be eliminated by removing a feature. It must be contained by validating the target at every point where the target could differ from what was approved.

## 6.2 The Full Attack Surface

| Entry Point | Fetches | Document |
|-------------|---------|----------|
| `POST /websites` | The registered URL | `../04_API/websites.md` §6 |
| `POST /websites/{id}/verification/check` | The verification path | `../04_API/websites.md` §8 |
| Scan execution | The target, repeatedly | `../02_SCANNER/` |
| `POST /webhook-subscriptions` (Phase 2) | The subscriber endpoint | `../04_API/WEBHOOKS.md` §9 |
| Webhook delivery (Phase 2) | The subscriber endpoint | Same |
| Report rendering | Any resource the artifact references | `../07_REPORTS/PDF_REPORT.md` §4 |
| `PATCH /profile` avatar URL | Potentially, if hot-linked | `../04_API/profile.md` |

## 6.3 Stage 1 — Syntactic Validation — F6

Applied at registration, before any network activity.

| Check | Rule |
|-------|------|
| Parseable | Standard library parser; parse failure rejects |
| Scheme | `http` or `https` only — an allowlist |
| Host present | A URL with no host is rejected |
| Userinfo | `user:pass@host` rejected outright |
| Port | 80, 443, or 8000–9000; everything else rejected |
| Length | ≤2048 characters |
| Fragment | Stripped; never sent |
| Control characters | Rejected |
| IDN | Punycode-converted, then re-validated |

**Why an allowlist of schemes.** A denylist misses `file:`, `gopher:`, `dict:`, `ftp:`, `data:`, `jar:`, and whatever the HTTP library supports next. `file:///etc/passwd` is the obvious case; the less obvious ones are worse because they are less likely to be tested.

**Why userinfo is rejected rather than stripped.** `https://expected.example@attacker.example/` is read by humans as pointing at `expected.example` and by parsers as pointing at `attacker.example`. Rejecting removes the ambiguity entirely; stripping silently changes the target the user asked for.

**Why the port allowlist.** Without it, a URL can name any port on any host, turning website registration into a port scanner. The 8000–9000 range is permitted because it hosts legitimate development and staging servers.

**Why IDN is converted then re-validated.** Punycode conversion can produce a different host than the visual form suggests, so validation must run against the converted value. Validating before conversion checks a string that is not the one that will be resolved.

## 6.4 Stage 2 — Denied Destinations — F5

| Range / Host | Reason |
|--------------|--------|
| `127.0.0.0/8`, `::1` | Loopback |
| `10/8`, `172.16/12`, `192.168/16` | RFC 1918 private |
| `169.254.0.0/16`, `fe80::/10` | Link-local — includes cloud metadata |
| `100.64.0.0/10` | Carrier-grade NAT |
| `0.0.0.0/8`, `::` | Unspecified |
| `224.0.0.0/4`, `ff00::/8` | Multicast |
| `240.0.0.0/4` | Reserved |
| `fc00::/7` | IPv6 unique local |
| `::ffff:0:0/96` | IPv4-mapped IPv6 — §6.8 |
| `169.254.169.254` | AWS, Azure, GCP metadata |
| `metadata.google.internal` | GCP metadata by name |
| `localhost` and any name resolving to loopback | Loopback by name |
| The platform's own internal hostnames | Self-scanning internal services |

**Cloud metadata deserves the explicit entry** even though `169.254.169.254` is inside link-local. It is the single highest-value SSRF target in a cloud deployment — it returns IAM credentials — and naming it separately means a change to the link-local rule cannot accidentally expose it.

**The platform's own hostnames matter too.** `postgres`, `redis`, and the internal service names in `../10_DEPLOYMENT/DOCKER_COMPOSE.md` resolve inside the container network. Without denying them, a user could register `http://redis:6379/` and have the scanner speak to the platform's own datastore.

## 6.5 Stage 3 — DNS Resolution at Registration — F2

The stage that catches the attack a syntactic check cannot see.

```
Hostname: internal.attacker.example        ← public name, valid syntax
      │
      ▼
Resolve A and AAAA records
      │
      ▼
internal.attacker.example → 10.0.0.5
      │
      ▼
Check every resolved address against §6.4
      │
      ▼
Rejected — blocked_url_target
```

| Rule | Reason |
|------|--------|
| Both A and AAAA are resolved | An IPv6-only path would otherwise bypass the check |
| **Every** returned address is checked | One private address in a multi-record response rejects the whole hostname |
| Resolution failure rejects | An unresolvable target cannot be scanned anyway |
| The resolved address is never returned to the caller | `API_SECURITY.md` §10.5 — otherwise this is a DNS oracle |

**Checking every address, not the first**, closes a real evasion: return one public and one private address and hope the validator samples the public one while the HTTP client picks the private one.

## 6.6 Stage 4 — Re-Validation at Scan Time — F3

`../04_API/websites.md` §6.5. The stage that makes the rest durable.

```
Registration on Monday
      │  internal.attacker.example → 203.0.113.10 · public · accepted
      ▼
Attacker changes the DNS record
      │  internal.attacker.example → 10.0.0.5
      ▼
Scan on Tuesday
      │
      ▼
Worker re-resolves before the first request
      │
      ▼
10.0.0.5 is private
      │
      ▼
Scan fails · target_now_private · the website is flagged for re-verification
```

Without this stage, every earlier check is a one-time formality an attacker waits out.

**The remaining gap, stated honestly.** Between the worker's resolution and the HTTP library's own resolution there is a window — the classic DNS rebinding race. Closing it entirely requires connecting by resolved IP with an explicit `Host` header, which breaks TLS SNI and virtual hosting and would therefore break the product.

The window is instead narrowed and contained:

| Mitigation | Effect |
|-----------|--------|
| Resolution immediately precedes the request | The window is milliseconds |
| DNS responses are not cached across the boundary | No stale-good result |
| **Worker egress is network-restricted at the infrastructure layer** | A successful rebind reaches nothing |
| Response size and time are bounded | Limits what a success returns |

The infrastructure control is the one that actually closes it. `../10_DEPLOYMENT/ARCHITECTURE.md` places scanner workers on a network segment with no route to internal services, so winning the race yields a connection refused. Application-layer SSRF validation is depth; network segmentation is the boundary.

## 6.7 Stage 5 — Redirect Handling — F4

`../04_API/websites.md` §8.6.

| Rule | Reason |
|------|--------|
| Maximum 5 redirects | Loop and chain bounds |
| Every hop re-validated through stages 1–3 | A redirect is a new target |
| Cross-registrable-domain redirects **not followed** during verification | You cannot prove ownership of a site that redirects elsewhere |
| Scheme downgrade https→http not followed | Would move the request to cleartext |
| Redirects to denied ranges rejected | The obvious case |

**Cross-domain redirects are a verification-integrity issue as much as an SSRF one.** If `victim.example` redirects to `attacker.example`, and verification followed it, an attacker could place a verification token on their own site and claim ownership of the victim's domain — which would then let them scan it. `../04_API/websites.md` §8.1 gates production scanning on verification, so this is the control protecting **T5** as well as **T1**.

## 6.8 IPv4-Mapped IPv6 — F7 Variant

`::ffff:7f00:1` is `127.0.0.1` expressed as IPv6. A validator checking IPv4 ranges against an IPv6 address string finds no match and permits it.

Every resolved address is normalized to a canonical form before range comparison, so the mapped representation is compared as the IPv4 address it denotes. This is the kind of bypass that is obvious once known and absent from most implementations.

## 6.9 Encoding Bypasses — F7

| Technique | Handling |
|-----------|----------|
| Decimal IP — `http://2130706433/` | Parsed as an integer address, normalized, matched to `127.0.0.1` |
| Octal — `http://0177.0.0.1/` | Normalized |
| Hex — `http://0x7f000001/` | Normalized |
| Partial — `http://127.1/` | Normalized to `127.0.0.1` |
| Double URL encoding | Decoded once; a still-encoded result rejects |
| Unicode host confusables | Punycode conversion then re-validation |
| Trailing dot — `http://localhost./` | Stripped before resolution |

**The general rule: normalize, then compare.** Every one of these bypasses works by presenting a value the validator and the HTTP client interpret differently. Using the standard library's address parser — which produces the same canonical form the network stack will use — eliminates the class rather than enumerating it.

This is also why URLs are parsed rather than regex-matched. A regular expression compares the string an attacker wrote; a parser compares the address the client will dial.

## 6.10 Response Bounds

Validating the target is not sufficient. What comes back is bounded too.

| Bound | Value | Reason |
|-------|-------|--------|
| Response body | 5 MiB | Memory exhaustion |
| Connection timeout | 10 s | Worker occupancy |
| Read timeout | 30 s | Slow-loris from the target |
| Total scan time | Per `../02_SCANNER/RULE_ENGINE.md` §20 | Bounded work |
| Content types parsed | An allowlist | No arbitrary parser exposure |
| Decompression ratio | Capped | Compression bombs |

The decompression cap is the one most often missing. A 1 KiB gzip response can expand to gigabytes, and a scanner that decompresses without a ratio limit is trivially killed by a hostile target.

## 6.11 The Complete Chain

```
User-supplied URL
      │
      ▼
① Syntactic — scheme, host, port, userinfo, length, control chars, IDN
      │
      ▼
② Denied destinations — literal addresses and names
      │
      ▼
③ DNS resolution — every A and AAAA record, normalized, range-checked
      │
      ▼
      ── accepted; stored ──
      │
      ▼    (later, at scan time)
④ Re-resolution — stages ① through ③ again
      │
      ▼
⑤ Per-redirect re-validation — up to 5 hops
      │
      ▼
⑥ Response bounds — size, time, type, decompression ratio
      │
      ▼
⑦ Network segmentation — the worker cannot route to internal services
```

Seven stages. Stage ⑦ is the only one that does not depend on application code being correct, which is why `SECURITY_ARCHITECTURE.md` §6.1 names it as the control that holds when the others fail.

---

# 7. Filter, Sort, and Pagination Parameters

## 7.1 Allowlists Per Resource — F9

`../04_API/FILTERING_AND_SORTING.md` §4 defines, per resource, which fields are filterable, which operators each accepts, and the type of each value.

A field not on the list is rejected with `422`. There is no path by which a client-supplied string reaches a column name, a join, or an operator.

`SQL_INJECTION.md` §6 covers the query-construction side. The point here is that the allowlist is what makes parameterization sufficient — parameterized values are safe, but a column name cannot be a parameter, so the column must come from a closed set.

## 7.2 Allowlists Serve Three Purposes — F10

| Purpose | Without It |
|---------|-----------|
| Injection prevention | A column name is not parameterizable |
| Performance | Filtering an unindexed column scans the table |
| Disclosure | An internal column becomes queryable |

The third is the one usually forgotten. Permitting a filter on an internal state column lets a caller infer values they were never shown, by observing which rows a filter returns. That is **T7** through a legitimate-looking feature.

## 7.3 Sort Fields Are Allowlisted Separately

A field may be filterable and not sortable, or the reverse.

Sorting requires an index to be affordable, and sorting on a high-cardinality unindexed column is a denial-of-service vector. `../04_API/FILTERING_AND_SORTING.md` §6 also requires every sort to include a deterministic tiebreaker, because keyset pagination over a non-unique sort key skips or repeats rows — a correctness failure with an authorization consequence, per `AUTHORIZATION.md` §9.3.

## 7.4 Cursors Are Validated, Not Interpreted — F11

`../04_API/PAGINATION.md` §7.4: an opaque cursor whose integrity check fails is rejected with `422 invalid_cursor`.

It is never partially parsed, never repaired, never treated as a best-effort hint. A tampered cursor is a client error or an attack, and both deserve rejection rather than an attempt to guess intent.

---

# 8. Scanned Content — F12

## 8.1 The Distinct Category

Content InspectWP harvests from scanned websites is untrusted, but it is unlike client input in three ways:

| Property | Client Input | Scanned Content |
|----------|--------------|-----------------|
| Arrives via | A request | The platform's own scanner |
| Rejectable | Yes — `422` | **No** — it is the product |
| Attacker | The caller | A third party who may not be the caller |
| Destinations | Database | Prompts, reports, browser, logs, filenames |

**It cannot be rejected.** A server banner containing a script tag is a legitimate observation about a website. Refusing to record it would mean refusing to scan hostile sites, which is most of what a security scanner is for.

So it is **captured, bounded, and encoded per destination** rather than validated for acceptability.

## 8.2 Bounds at Capture

| Bound | Value |
|-------|-------|
| Evidence excerpt | 4 KiB per finding |
| Header value recorded | 8 KiB |
| Extracted text | 64 KiB per rule |
| Total evidence per scan | Bounded per `../02_SCANNER/RULE_ENGINE.md` §19 |
| Control characters | Stripped except tab, newline, carriage return |
| Invalid UTF-8 | Replaced with the replacement character, not dropped |
| Null bytes | Removed |

**Invalid UTF-8 is replaced rather than dropped** because dropping changes the length and can make two distinct values equal, while replacement preserves the observation that something unusual was present.

## 8.3 Redaction at Capture

`../04_API/findings.md` §6.5 redacts secret-shaped values while preserving key names.

`DB_PASSWORD=[redacted]` proves the file exposed a database credential without InspectWP storing it. The finding is that the file is reachable; the value is a third party's secret the platform has no reason to hold. **T6**.

## 8.4 Encoding Is Per Destination, Not at Capture

The critical architectural point.

Sanitizing at capture — stripping tags, escaping HTML — would be wrong. The stored value must remain the *observed* value, because the evidence is the observation. HTML-escaping at capture would show `&lt;script&gt;` in a JSON API response, which misrepresents what the scanner found.

So the raw observation is stored, and each consumer encodes for its own context:

| Destination | Treatment | Owner |
|-------------|-----------|-------|
| JSON API response | JSON string escaping | Serializer |
| Report HTML | HTML entity escaping + sanitization + CSP | `../07_REPORTS/HTML_REPORT.md` §10 |
| PDF | Text-only rendering, no HTML interpretation | `../07_REPORTS/PDF_REPORT.md` §5 |
| Application UI | React's default escaping; never `dangerouslySetInnerHTML` | `../05_FRONTEND/COMPONENT_GUIDELINES.md` §9 |
| AI prompt | Delimited, labelled untrusted, length-bounded | `../06_AI/PROMPTS.md` §7 |
| Log line | Structured field, never interpolated | `AUDIT_LOGGING.md` §6 |
| Download filename | Character allowlist, both header forms | `../07_REPORTS/EXPORTS.md` §5.5 |

`OUTPUT_ENCODING.md` develops this. The rule: **validate on input, encode on output, and never confuse the two.**

## 8.5 Scanned Content as Prompt Input

`../06_AI/PROMPTS.md` §7 layers four defences, and the bounded consequence is what makes it tolerable.

A successful prompt injection corrupts *narrative*. It cannot create, modify, or delete a finding, change a severity, or alter a score, because `../06_AI/AI_ARCHITECTURE.md` §13 makes those fields structurally absent from every AI output schema.

That is the difference between an injection that produces misleading prose — caught by the grounding gates in `../06_AI/HALLUCINATION_PREVENTION.md` — and one that falsifies security findings.

---

# 9. Webhook Endpoint Validation — F8

Phase 2. `../04_API/WEBHOOKS.md` §9.4.

## 9.1 The Same Validator

A webhook endpoint is a user-supplied URL the platform will make outbound requests to. That is the SSRF definition, so it uses the identical validation chain from §6.

**One validator, one set of rules, one place to fix a bypass.** A second implementation would drift, and the drift would be invisible until exploited.

## 9.2 Additional Constraints

| Constraint | Reason |
|-----------|--------|
| `https` only — no `http` | Payloads contain customer data |
| Re-validated at every delivery, not only at registration | F3 applies to webhooks too |
| Response body discarded, not parsed | The response is not data we want |
| Response size bounded at 8 KiB | Even discarded, it is read |
| Redirects **not followed** | A redirect target was never approved |
| HMAC-signed | The receiver can verify authenticity |
| Repeated failures disable the subscription | Not a retry amplifier |

## 9.3 Webhook Redirects Are Not Followed at All

Stricter than scanning, where five hops are permitted.

A scan follows redirects because that is how websites work and the target is the subject of the analysis. A webhook endpoint is an address the user asserted; if it redirects, the destination is one the user did not register and the platform did not validate. Refusing is correct, and `../04_API/WEBHOOKS.md` §9.4 surfaces it as a delivery failure so the user can fix their configuration.

---

# 10. Validation Errors — F14

## 10.1 The Shape

```json
{
  "error": {
    "code": "validation_failed",
    "message": "The request contains invalid fields.",
    "category": "validation",
    "details": {
      "fields": [
        { "field": "url", "code": "blocked_url_target",
          "message": "This URL target is not permitted." },
        { "field": "name", "code": "too_long",
          "message": "Must be at most 200 characters." }
      ]
    },
    "request_id": "req_01J8Z9K2M4N6P8Q0R2S4T6V8W0"
  }
}
```

## 10.2 What Errors Never Contain

| Excluded | Why |
|----------|-----|
| The failing regular expression | Discloses internal logic |
| The database constraint name | Discloses schema |
| The resolved IP address | **T1** — makes registration a DNS oracle |
| The submitted value echoed back | Reflected-XSS vector if a client renders it |
| A stack frame or exception class | **T9** |
| Whether a similar record exists | **T7** |

## 10.3 The SSRF Rejection Is Deliberately Vague

`blocked_url_target` with "This URL target is not permitted." — and nothing about *why*.

Naming the resolved address, or distinguishing "resolves to a private range" from "port not allowed", turns the endpoint into a reconnaissance tool: submit hostnames, read back internal addresses. The user needs to know their URL was refused; they do not need the platform's view of their DNS.

## 10.4 All Field Errors Are Returned Together

Not the first failure. A client fixing one field at a time across five round trips is a poor experience and generates five times the requests, which interacts badly with rate limiting.

`../05_FRONTEND/FORMS.md` §7 maps the field array onto form fields directly, which is why the array shape is part of the contract.

---

# 11. Rules

| Rule | Threat |
|------|--------|
| Client-side validation has no security value and is never the only enforcement | All |
| Pydantic validates every body, path, and query parameter | All |
| Every string field declares `max_length` | F13, availability |
| Every numeric field declares a range; every list a maximum | Availability |
| Extra fields are rejected, never ignored | Correctness |
| Constrained values are enums, not strings | Correctness |
| Null bytes are rejected, not stripped | F12 |
| Text is NFKC-normalized before validation | Correctness |
| Validation patterns are anchored, length-bounded, and free of nested quantifiers | F13 |
| URLs are parsed, never regex-matched | F7 |
| URL schemes are an allowlist of `http` and `https` | F6 |
| Userinfo in a URL is rejected, not stripped | F7 |
| Ports are allowlisted | F1 |
| IDN is punycode-converted then re-validated | F7 |
| Every resolved A and AAAA record is checked | F2 |
| Addresses are normalized to canonical form before range comparison | F7, F8 |
| Cloud metadata endpoints are denied explicitly by address and by name | F5 |
| The platform's own internal hostnames are denied | F1 |
| Targets are re-resolved at scan time | **F3** |
| Every redirect hop is re-validated | F4 |
| Cross-domain redirects are not followed during verification | F4, T5 |
| Worker egress is network-restricted at the infrastructure layer | **F3** |
| Response size, time, type, and decompression ratio are bounded | Availability |
| Filter and sort fields are allowlisted per resource | F9, F10 |
| Tampered cursors are rejected, never reinterpreted | F11 |
| Scanned content is captured and bounded, never rejected | Product |
| Scanned content is stored raw and encoded per destination | F12 |
| Secret-shaped evidence values are redacted at capture | T6 |
| Webhook endpoints use the identical URL validator | F8 |
| Webhook redirects are not followed at all | F8 |
| Validation errors name fields and never disclose internals or resolved addresses | F14, T1 |
| All field errors are returned together | Usability |

---

# 12. Verification

| Assertion | Type |
|-----------|------|
| No Pydantic string field lacks `max_length` | Automated, introspection |
| No request model permits extra fields | Automated, introspection |
| Every client-side Zod rule has a server-side counterpart | Automated |
| `file:`, `gopher:`, `ftp:`, `data:` URLs are rejected | Automated |
| `https://a@b/` is rejected | Automated |
| A port outside the allowlist is rejected | Automated |
| `http://127.0.0.1/`, `http://[::1]/`, `http://localhost/` are rejected | Automated |
| `http://2130706433/`, `http://0x7f000001/`, `http://127.1/` are rejected | Automated |
| `http://[::ffff:7f00:1]/` is rejected | Automated |
| `http://169.254.169.254/` is rejected | Automated |
| `http://metadata.google.internal/` is rejected | Automated |
| `http://redis:6379/` and `http://postgres:5432/` are rejected | Automated |
| A hostname resolving to `10.0.0.5` is rejected | Automated, stubbed resolver |
| A hostname returning one public and one private address is rejected | Automated |
| A hostname resolving privately only over AAAA is rejected | Automated |
| A scan fails with `target_now_private` when DNS changes after registration | Automated, stubbed resolver |
| A redirect to `127.0.0.1` is not followed | Automated |
| A cross-domain redirect during verification is not followed | Automated |
| An https→http redirect is not followed | Automated |
| A 6-hop redirect chain terminates | Automated |
| A 10 MiB response is truncated at 5 MiB | Automated |
| A gzip bomb is rejected at the ratio cap | Automated |
| A non-allowlisted filter field is rejected | Automated |
| A non-allowlisted sort field is rejected | Automated |
| A tampered cursor returns `422`, not a partial result | Automated |
| A null byte in any string field is rejected | Automated |
| Every validation pattern completes within budget on adversarial input | Automated, benchmark |
| No validation error response contains an IP address | Automated |
| No validation error echoes the submitted value | Automated |
| Scanned content with a script payload survives storage byte-identically | Automated |
| Webhook registration rejects the same URL set as website registration | Automated, shared corpus |
| A webhook endpoint that redirects fails delivery | Automated |

## 12.1 The Bypass Corpus Is Shared

One corpus of malicious URLs is asserted against website registration, verification, scan re-validation, and webhook registration.

If a bypass is found anywhere, it is added once and every entry point is immediately tested against it. Separate corpora per entry point is how one path ends up with a gap the others do not have.

---

# 13. Summary

Validation here has six layers, and two of them are unusual. The client layer has **no security value at all**, stated explicitly so that no rule ends up living only in Zod — every client-side rule is asserted server-side by submitting the invalid value directly to the API. And there is a sixth layer most systems lack: re-validation at *execution* rather than only at acceptance, because a website registered on Monday is scanned on Tuesday, and the hostname's DNS record can change in between.

SSRF is the dominant concern, and it cannot be designed away. Fetching a user-supplied URL and analysing the response is what InspectWP does, so the defence is seven stages rather than a feature removal: syntactic checks, denied destinations, DNS resolution of every A and AAAA record, re-resolution at scan time, per-hop redirect re-validation, response bounds, and network segmentation. The bypass class that catches most implementations is handled by a single principle — **normalize, then compare** — which is why URLs are parsed with the standard library rather than regex-matched. A regular expression compares the string the attacker wrote; a parser compares the address the network stack will actually dial, which is what makes decimal, octal, hex, partial, and IPv4-mapped-IPv6 encodings a solved class rather than an enumerated list.

One gap is recorded rather than claimed closed. Between the worker's DNS resolution and the HTTP client's own resolution there is a rebinding window, and closing it fully would require connecting by IP with an explicit `Host` header — which breaks TLS SNI and virtual hosting, and therefore breaks the product. The window is narrowed to milliseconds, and the control that actually contains it is not application code at all: scanner workers sit on a network segment with no route to internal services, so winning the race yields a connection refused.

Scanned content is a third input category that behaves unlike client input, and the key decision is that it is **stored raw**. Sanitizing at capture would be wrong — the evidence *is* the observation, and HTML-escaping a server banner at capture would misrepresent what the scanner found in a JSON response. So content is bounded, secret-redacted, and then encoded separately for each of seven destinations. The rule that follows: validate on input, encode on output, and never let one stand in for the other.

Finally, the malicious-URL corpus is shared across website registration, verification, scan re-validation, and webhook registration. Separate corpora per entry point is precisely how one path acquires a gap the others do not have — and since a webhook endpoint is just another user-supplied URL the platform will call, it uses the identical validator rather than a second implementation that would drift.

---

# 14. Related Documents

- `README.md`
- `SECURITY_ARCHITECTURE.md`
- `API_SECURITY.md`
- `SQL_INJECTION.md`
- `OUTPUT_ENCODING.md`
- `XSS.md`
- `AUTHORIZATION.md`
- `AUDIT_LOGGING.md`
- `PRIVACY.md`
- `VERIFICATION.md`
- `../01_ARCHITECTURE/ARCHITECTURE.md`
- `../02_SCANNER/RULE_ENGINE.md`
- `../03_DATABASE/DATABASE_SCHEMA.md`
- `../04_API/API_GUIDELINES.md`
- `../04_API/FILTERING_AND_SORTING.md`
- `../04_API/PAGINATION.md`
- `../04_API/websites.md`
- `../04_API/findings.md`
- `../04_API/profile.md`
- `../04_API/WEBHOOKS.md`
- `../05_FRONTEND/FORMS.md`
- `../05_FRONTEND/COMPONENT_GUIDELINES.md`
- `../06_AI/PROMPTS.md`
- `../06_AI/AI_ARCHITECTURE.md`
- `../06_AI/HALLUCINATION_PREVENTION.md`
- `../07_REPORTS/HTML_REPORT.md`
- `../07_REPORTS/PDF_REPORT.md`
- `../07_REPORTS/EXPORTS.md`
- `../10_DEPLOYMENT/ARCHITECTURE.md`
- `../10_DEPLOYMENT/DOCKER_COMPOSE.md`

---

# 15. Version History

| Version | Date | Description |
|---------|------|-------------|
| 1.0 | 31 July 2026 | Initial Input Validation specification; discharges the SSRF threat model deferred from `../04_API/websites.md` §6.5 |
