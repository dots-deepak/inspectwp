# Master audit checklist

## How to use

This is the **required MVP baseline derived from public documentation**, organized by implementation module. It maps the reference service's documented report sections and related public checkers. It is not a claim that all undisclosed reference fields were verified. In each authorized phase, copy only the relevant IDs into its phase spec. Each ID may contain several explicit subchecks; test each separately and tick the ID only after its subchecks have been accounted for.

Modes: **S** static HTTP/HTML/TLS, **D** DNS, **B** isolated browser, **E** licensed/free enrichment. All checks must expose evidence, scope and confidence. Explicit unknown/not_applicable/not_run is valid output for an individual target; implementation coverage is a separate status. A legitimately unavailable signal is not a successful security check. No active exploitation.

## Core and server/headers (Core then 01)

| ID | Check | Mode | Notes / evidence |
|---|---|---|---|
| CORE-01 | Input URL validation and safe normalization; domain/host, scheme, path, IDN, redirect destination | S | Reject ambiguous/malformed, non-public targets; record original/final URL safely |
| CORE-02 | Fetch outcome, status, content type, redirect count, timeout and blocked reason | S | Do not report a WAF/challenge page as a real content audit |
| CORE-03 | Timestamps, requested/final scope, truncation, mode, source and elapsed duration | S | Explicit budget errors; no stored scan history |
| SRV-01 | HTTP status and redirect chain; HTTPS upgrade | S | Distinguish final response, redirects, errors |
| SRV-02 | Response headers, repeated headers, cache headers, encoding, server/banner and powered-by | S | Preserve structure; redact secrets; not all version banners reliable |
| SRV-03 | Final observed HTTP protocol, response timing, transfer/decoded size, compression | S | Do not infer HTTP/2/3 from advertisement alone; distinguish supported vs observed |
| SRV-04 | Server technology/PHP version hints, CDN/reverse proxy/cache signatures | S | Unknown when not exposed; do not claim origin from proxy |
| SRV-05 | IP address evidence and hosting/region hints | D/E | IP returned by DNS/peer; geolocation/ASN/host/CDN only from permitted evidence |
| SRV-06 | Cache behavior and public header hints (Cache-Control, ETag, Last-Modified, Age, Vary) | S | Observed only, not full cache correctness |

## Generic Security (02; WP-specific checks extended in 07)

| ID | Check | Mode | Notes / evidence |
|---|---|---|---|
| SEC-01 | HTTPS availability and redirected final scheme | S | Distinguish HTTP-only, invalid TLS, inaccessible |
| SEC-02 | TLS certificate validation, expiration, issuer, subject/hostname, valid-from/until, negotiated protocol/cipher | S | Verified peer connection; chain validation; mark unavailable correctly |
| SEC-03 | TLS configuration signals from safe bounded negotiation | S | Do not claim all ciphers/protocols audited; no exhaustive handshake scanning |
| SEC-04 | CSP: presence, parse key directives, unsafe patterns, report-only vs enforced, frame-ancestors | S | Context-aware severity, no exploit claims |
| SEC-05 | HSTS: max-age, includeSubDomains, preload token | S | Meaningful only with HTTPS; token ≠ actual preload enrollment |
| SEC-06 | X-Frame-Options and effective frame-ancestors; X-Content-Type-Options | S | Missing legacy header is not automatically vulnerable if equivalent controls exist |
| SEC-07 | Referrer-Policy and Permissions-Policy | S | Presence and relevant syntax; contextual findings |
| SEC-08 | COOP, COEP, CORP and cross-origin response policies | S | Context-aware recommendations, not mandatory for every page |
| SEC-09 | Server/X-Powered-By version exposure | S | Evidence and confidence; banners can be altered |
| SEC-10 | Mixed-content references: HTTP scripts/styles/iframes/images on HTTPS, active vs passive | S/B | Separate DOM references from actually loaded/blocked resources |
| SEC-11 | Cookie attributes: Secure, HttpOnly, SameSite, domain/path/expiry | S/B | Context-aware; never output raw cookie values |
| SEC-12 | Publicly documented WordPress login, REST, XML-RPC and feed presence | S | Only safe read-only probes on authorized targets; presence ≠ vulnerability |
| SEC-13 | Public error/debug/config exposure signals | S | Use bounded benign fixtures and safe, approved checks; don't collect credentials or disclose file contents |
| SEC-14 | Core/plugin/theme version status and known advisory correlation | S/E | See VULN module; no version means unknown, not vulnerable by default |
| SEC-15 | Security/caching plugin indicators | S/B | Public fingerprint only; absence of marker isn't proof missing |
| SEC-16 | CORS-related response hints and header inconsistencies | S | Report observed policy, not exploitability; no credentialed requests |

## DNS, email and hosting (03)

| ID | Check | Mode | Notes |
|---|---|---|---|
| DNS-01 | A and AAAA public addresses, CNAME chain, basic resolution errors | D | Preserve TTL; public destination safety remains enforced |
| DNS-02 | NS, SOA, MX and TXT records for appropriate host/registrable domain | D | Distinguish observed name vs root; use bounded public suffix handling when needed |
| DNS-03 | Reverse PTR of observed public IPs; consistency of available answers | D | No broad DNS enumeration; timeout/negative results explicit |
| DNS-04 | Basic IPv4/IPv6 and alias consistency | D | No active port scan or arbitrary IP sweep |
| MAIL-01 | SPF record presence, basic validity and multiple/conflicting SPF records | D | Bounded DNS lookups; no email delivery guarantee |
| MAIL-02 | DMARC record presence, policy and basic tag validation | D | Distinguish missing/invalid from timeout |
| MAIL-03 | DKIM public key record when selector is known/authorized and supplied or evidenced | D | No arbitrary selector brute-force; unknown if selector unavailable |
| MAIL-04 | MX availability and format | D | No SMTP probing or sending email |
| HOST-01 | Hosting/CDN identification, IP and country/region if evidence available | S/D/E | Header/provider/ASN evidence; proxy != origin; licensing gate for data |
| HOST-02 | PHP/server banner, protocol, relevant response compression information | S | Implemented by the existing server response using one SafeFetch result; unknown when hidden, encoded responses rejected |

## CMS and WordPress (04)

| ID | Check | Mode | Notes |
|---|---|---|---|
| CMS-01 | CMS detection (WordPress and other common publicly fingerprinted platforms) | S/B | Independent signatures, multiple evidence sources; unknown when insufficient |
| WP-01 | WordPress detection and exposed core version | S/B | Generator, asset paths or public metadata; distinguish version hints from confirmation |
| WP-02 | Core release status/support indicator | E | Current approved official public version source; date and freshness |
| WP-03 | REST API, XML-RPC, RSS/feed availability and public endpoint signals | S | Allowed bounded requests; no write methods or authentication attempts |
| WP-04 | Possible multisite, Gutenberg/block editor and block-theme hints | S/B | Unknown if not externally visible |
| WP-05 | Core asset/resource paths, caching and other WordPress indicators | S/B | Paths do not prove installed/active state of all components |
| WP-06 | WordPress-specific security/exposure observations | S/E | Reuse SEC-12–15 and VULN IDs, do not duplicate scans |

## SEO (05)

| ID | Check | Mode | Notes |
|---|---|---|---|
| SEO-01 | Page title and meta description presence, contents/length, duplicates on current page | S/B | No site-wide duplication claim from a single page |
| SEO-02 | Canonical URL validity and representation; meta robots and X-Robots-Tag | S | Resolve relative URLs, no search-index certification |
| SEO-03 | robots.txt availability and parsed directives | S | Respect scan policy; only authorized bounded fetches |
| SEO-04 | XML sitemap detection from robots.txt, standard hints and document links; basic validity, index vs URLset | S | Bound XML parsing and bytes; do not recursively crawl all listed pages |
| SEO-05 | Open Graph and social metadata (title, description, image, URL/type; Twitter/X cards where visible) | S/B | Explain missing/invalid fields |
| SEO-06 | JSON-LD structured data presence, types, parse errors | S/B | Not rich-result eligibility guarantee |
| SEO-07 | Indexability signals, language/hreflang where present | S | Unknown if blocked and avoid claims about Google ranking |
| SEO-08 | H1/H2/heading structure and images' alt signals | S/B | Reuse content module data |
| SEO-09 | Webmaster/analytics tool evidence and favicon/feed availability | S/B | Reuse TOOLS/HTML data, no duplicate fetching |
| SEO-10 | RSS/Atom feed discoverability and well-formedness | S | Link rel/known bounded feed URL; no recursive content fetch |

## HTML, content, fonts and images (05; B enrichment in 08)

| ID | Check | Mode | Notes |
|---|---|---|---|
| HTML-01 | Doctype, language, charset, viewport | S/B | Static vs rendered source distinguished |
| HTML-02 | Favicon/icon links and observed accessibility/reachability | S | Bound resource checks; validate type without loading excessive assets |
| HTML-03 | CSS and JS resource references/counts; third-party vs same-site | S/B | URLs sanitized; counts based on stated snapshot |
| HTML-04 | Mixed content and runtime warnings/console errors | S/B | Reuse security and browser capture; no raw private messages |
| HTML-05 | HTML payload size, parse status and notable markup issues | S | Do not introduce a full HTML validator unless required |
| CONT-01 | Word count and text extraction, H1–H6 hierarchy/counts | S/B | Ignore script/style/template; label heuristic |
| CONT-02 | Image count, declared dimensions, format/size when safely observed | S/B | Avoid downloading all images; unknown for unsupported indicators |
| CONT-03 | Missing/empty alt text, distinguish decorative alt from missing when detectable | S/B | No semantic quality guarantee |
| CONT-04 | Fonts used/referenced, external vs locally served Google Fonts / other CDNs | S/B | CSS hints vs network-observed fonts |
| CONT-05 | Public email-address presence/count | S | Minimize personal data; redact addresses unless specifically approved; never harvest or store |
| CONT-06 | Link summaries and content scope | S/B | Same-page evidence; not full-site broken-link crawler |

## WordPress plugins, themes and page builders (06)

| ID | Check | Mode | Notes |
|---|---|---|---|
| PLG-01 | Public plugin slug/path signatures and strongest evidence | S/B | Deduplicate by slug; don't claim complete installed list |
| PLG-02 | Observed version or version hint (public asset/metadata) | S/B | Asset cache-buster may differ; confidence; unknown if ambiguous |
| PLG-03 | Public plugin directory metadata: canonical name, author, description, latest version, website, install count, required WP/PHP, update date and price/free/premium hint if available | E | Use official directory or licensed metadata; unknown for private/premium fields |
| PLG-04 | Total detected plugins; cache/security/builder/add-on categories | S/B/E | Observed-vs-inferred distinction; never brute-force hidden plugins |
| THM-01 | Active theme and potential parent/child theme | S/B | Public stylesheet/path/metadata evidence; CDN rewrites may obscure |
| THM-02 | Theme name, slug, version hint, author, URL, latest version and price where available | S/E | Official public data; avoid speculative premium details |
| THM-03 | Classic vs block/FSE theme indicators | S/B | Unknown when insufficient |
| BLD-01 | Detect common builders/editors and count matching indicators | S/B | Elementor, Divi, WPBakery, Beaver, Bricks, Oxygen, Breakdance, Kadence Blocks, Thrive Architect, Gutenberg as publicly documented examples; independently authored signatures |
| BLD-02 | Multiple builders, builder add-ons and dominant observed builder | S/B | Absence of marker does not establish Classic Editor |

## Vulnerability correlation and WP security completion (07)

| ID | Check | Mode | Notes |
|---|---|---|---|
| VULN-01 | Free/licensed, timestamped advisory source validation | E | Source, license/attribution, date, staleness, coverage and provider errors |
| VULN-02 | Core/plugin/theme advisory matching by canonical identity and confirmed version range | S/E | Tested inclusive/exclusive version boundaries; no exploit requests |
| VULN-03 | Advisory ID/CVE if known, affected/patched version, severity, source link, remediation | E | Do not re-publish restricted full text; cite provider |
| VULN-04 | Outdated, removed/closed directory listing and unsupported status | E | Distinguish out-of-date from known vulnerable; source may be absent |
| VULN-05 | Unknown versions and ambiguous slug matching | S/E | Potential advisory ≠ confirmed vulnerable; no match ≠ safe |
| VULN-06 | Stale/missing feed, upstream error and unsupported proprietary components | E | Explicit unknown; no fake data or hard-coded vulnerability claims |
| VULN-07 | Safe public WordPress configuration/exposure signals on authorized targets | S | SEC-12/13/15; no credential harvesting, bypass or exploit verification |

## Privacy/GDPR signals, browser data and external tools (08)

| ID | Check | Mode | Notes |
|---|---|---|---|
| PRV-01 | Consent banner/CMP evidence, e.g. Cookiebot, Usercentrics, Complianz, OneTrust, other known tools | S/B | Detection is not legal compliance |
| PRV-02 | Pre-consent page load: cookies set on initial fresh context; count, names, domains, paths, expiration, flags | B/S | Values redacted, no accept/click/sign-in; use fresh isolated context |
| PRV-03 | LocalStorage/sessionStorage presence and keys/counts | B | Redact values and identifiers, never persist raw browser state |
| PRV-04 | Google Consent Mode / TCF interface presence or observable configuration signals | B | No assertion of valid consent based on script alone |
| PRV-05 | Observed third-party domains, requests, resource categories and trackers | S/B | Separate HTML references from actual network requests; country only if reliable data |
| PRV-06 | Google Fonts (local vs remote), Gravatar, Google Maps, reCAPTCHA, external font/CDN resources | S/B | Public signatures + network evidence |
| PRV-07 | Analytics (GA/GTM, Matomo, Plausible, Hotjar, Clarity, others from evidence) | S/B | Pre-consent or later behavior not assumed |
| PRV-08 | Advertising pixels and conversion tools (Meta, Google Ads, LinkedIn, TikTok, etc.) | S/B | Identify observable markers, no tracker payload storage |
| PRV-09 | Embeds and external services (YouTube/Vimeo, payment/forms/scheduling/widgets) | S/B | No payment/form interactions |
| PRV-10 | Consent-state limitation, cross-domain/data-transfer and mixed-content evidence | S/B/E | Technical privacy flags only; no declaration of GDPR compliance |
| TOOL-01 | Webmaster verification markers (Google/Bing and other observed tools) | S/B | Never expose token value |
| TOOL-02 | Tag managers, analytics, SEO/marketing and newsletter tools, chat widgets and UI builders | S/B | Classify available evidence; no hidden-tool claims |
| BROW-01 | Bounded rendered HTML/DOM observation, network summary, safe screenshot | B | Browser isolation; screenshot ephemeral, optional redaction; no persistent storage |
| BROW-02 | Console warnings/errors and blocked/insecure requests | B | Summarized sanitized observations |
| BROW-03 | Fresh context and cleanup, no user interaction by default | B | Mark blocked/partial/unknown when budget exhausted |

## Performance and accessibility completion (09)

| ID | Check | Mode | Notes |
|---|---|---|---|
| PERF-01 | HTTP version observed, content encoding, HTML transfer and decoded payload size | S/B | Reuse server data, clearly mark measurement methodology |
| PERF-02 | Response time/TTFB if instrumented, redirect time, navigation timing | S/B | Point-in-time observation; not lab or field Core Web Vitals unless actually measured |
| PERF-03 | Resource counts, sizes when observed, cache/compression clues, optional browser load milestones | S/B | No full-site asset crawl; no invented Lighthouse score |
| PERF-04 | HTTP/2 and HTTP/3 evidence/advertisement distinction | S/B | If no valid HTTP/3 observation, show unknown; no experimental extra dependency without approval |
| A11Y-01 | Automated applicable WCAG A/AA rule checks and best-practice findings | B | Approved local rule engine or documented subset; evidence and rule version |
| A11Y-02 | Alt attributes, labels, landmarks, headings, language, name/role, contrast where measurable | S/B | Automated checks are a subset; no conformance certification |
| A11Y-03 | Individual findings, affected element selectors, severity and manual-review suggestions | B | Sanitize selectors/snippets; no raw response leakage |

## Report, integration, frontend and final coverage gate (10–12)

- [ ] RPT-01: all applicable modules return uniform typed results; unsupported/no evidence = unknown or not applicable; execution failures separately identified.
- [ ] RPT-02: single input URL, final URL, timestamp, scan mode, bounded scope, duration, findings and prioritized remediation; all 13 reference categories mapped to results (Misc includes browser cookie/storage data and final URL; CMS/WordPress and tools exposed separately).
- [ ] RPT-03: screenshots omitted or bounded ephemeral response only with explicit policy; no persistent report URLs/scan history.
- [ ] RPT-04: test generic, WordPress, non-WP, JS-rendered, redirects, block pages, slow pages, invalid TLS, malformed content, provider errors, missing version evidence and safe rejection cases.
- [ ] RPT-05: check every ID and subcheck against implementation and fixture results; record comparator gaps using public reference reports for authorized representative websites.
- [ ] RPT-06: no unresolved critical scanner security failures, secrets, unsupported claims, silently skipped checks or failing required tests.
- [ ] RPT-07: standalone endpoint behavior and combined report consistent, no duplicate fetches beyond justified mode differences.
- [ ] RPT-08: responsive UI, loading/error/partial/unknown states, keyboard operation, sanitized report rendering. Original visual identity; no copied pages.
- [ ] RPT-09: if a comparator feature cannot be safely or freely supported, record exact limitation and ask developer for scope decision before release; never claim full equivalence.

## Source references

Public sources on 30 Dec 2026: https://inspectwp.com/en ; https://inspectwp.com/en/help/understanding-your-first-report ; https://inspectwp.com/en/wordpress-security-checker ; https://inspectwp.com/en/http-security-header-checker ; https://inspectwp.com/en/gdpr-check ; https://inspectwp.com/en/cookie-checker ; https://inspectwp.com/en/dns-records-checker ; https://inspectwp.com/en/hosting-check ; https://inspectwp.com/en/wordpress-plugin-detector ; https://inspectwp.com/en/wordpress-page-builder-detector ; https://inspectwp.com/en/accessibility-checker . The list includes our own safety/reporting requirements; these are labeled as project choices, not claimed competitor internals.
