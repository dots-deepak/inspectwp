# Engineering standards

## 1. Architecture and clean code
- Modular monolith; one server and ordinary function calls. Modules have narrow inputs/outputs; no cross-module import cycles. Router validates input and orchestrates; analysis functions consume typed observations and return deterministic findings. Shared adapters own side effects. Avoid premature interfaces, registries, plugin frameworks and generic base classes.
- Python: PEP 8, clear typed function signatures, small functions, predictable names, minimal docstrings for non-obvious decisions. Prefer stdlib where practical. Separate configuration from code and test adapter injection from production behavior.
- Declare/pin only necessary dependencies; separate development from runtime. Keep direct runtime pins in `backend/requirements.txt`, local test dependencies in `backend/requirements-dev.txt`, and the full resolved development install set in `backend/requirements-lock.txt`; regenerate the lock only after an intentional dependency change. Audit new dependency purpose, maintenance, license, security, size and alternatives. Never silently add a library just to satisfy one test.
- No empty future folders, fake endpoints, toy results in production, copied assets/signatures or unrelated refactors. Improve related code only when necessary to acceptance criteria.
- Git: respect existing uncommitted work. Review diff before finishing. No force reset, destructive clean, commits, branch creation, push or deployment without explicit approval. Never commit credentials or raw client data.

## 2. Common API contract

Recommended initial Pydantic schemas (adjust at Phase 00 with a documented decision):

Request: submitted `url`, optional supported scan mode and selected module IDs. Normalize but preserve submitted URL redacted; reject credentials, non-HTTP schemes, invalid ports, malformed inputs, excessively long URL. Default ports 80/443 only.

Response example (illustrative, not real scan):

```json
{
  "schema_version": "1.0",
  "target": {"requested_url": "https://example.com/", "final_url": "https://example.com/", "scope": "single_page"},
  "scan": {"mode": "static", "started_at": "2026-12-30T00:00:00Z", "duration_ms": 123, "status": "partial"},
  "modules": [{
    "id": "security",
    "status": "completed",
    "duration_ms": 12,
    "findings": [{
      "check_id": "SEC-04",
      "title": "Content Security Policy",
      "status": "warning",
      "severity": "medium",
      "confidence": "high",
      "value": {"present": false},
      "evidence": [{"source": "response_headers", "observed": "No enforced CSP header observed"}],
      "recommendation": "Review whether a restrictive policy fits this site.",
      "limitations": ["Only the inspected response was checked."]
    }],
    "errors": []
  }],
  "limitations": ["Browser-dependent checks were not run in static mode."]
}
```

- Result statuses: pass, warning, fail, info, unknown, not_applicable, not_run, error. Module execution status: completed, partial, failed, skipped. Scan status: completed, partial, failed. Do not conflate execution status with finding severity.
- Severity: critical/high/medium/low/info/none and confidence high/medium/low/unknown based on evidence, not guesswork. No severe vulnerability claim without credible matching evidence.
- Provide stable check IDs, stable schema version, sanitized evidence, source type/time, scope and remediation where useful. Explain uncertainty. Avoid dumping headers verbatim when they contain secrets; preserve non-sensitive fields.
- FastAPI validation errors and bad input are structured; use 400/422 for invalid, 429 limits, 503 busy/unavailable as applicable, and success with module errors for partial scan rather than fake results. Clear safe error codes, no raw stack traces.
- Document selected routes and response examples via OpenAPI. Validate serializability, backward compatibility and type shape. API tests cover invalid requests too.

## 3. Safe external scanning (release-blocking)

This scanner accepts attacker-controlled URLs, HTML, scripts and DNS answers. Treat every input as untrusted.

- Only public HTTP/HTTPS and approved ports. Reject userinfo, alternate/non-canonical IP forms, invalid host/IDN, localhost/internal names, all non-global destinations (loopback, private, link-local, multicast, reserved, unspecified, IPv4-mapped IPv6 and other unsafe ranges). Reject mixed public/private DNS answers.
- Resolve and validate all candidate A/AAAA answers, then ensure the actual outbound connection uses a validated public address, not a later unchecked DNS resolution. Preserve correct TLS SNI/certificate verification and Host semantics. Do not assume a URL validator plus default HTTPX transport prevents DNS rebinding. Use a tested constrained transport or controlled egress mechanism; if peer binding/egress cannot be guaranteed, block public scanning and ask for review.
- Disable automatic redirects; validate every hop again and enforce scope, budget and safe cross-origin policy. Block redirects to private destinations, non-approved protocols/ports or credential-bearing endpoints. Reapply checks for secondary resources. No environment proxies unless explicitly configured/trusted; no implicit credential forwarding.
- TLS validation on by default. An invalid certificate is an observation/failure, not a reason to silently disable verification. No downloads of arbitrary binaries or large bodies.
- Use single bounded SafeFetch entry point for all external HTTP calls, including enrichment. Stream capped decoded and encoded responses; stop on size, content type, time or redirect limits. Validate XML without external entity/DTD retrieval; cap depth/size. Cap JSON nesting/text and evidence length.
- DNS lookups use approved resolver/egress, bounded query types, no zone transfers, subdomain brute force, SMTP probes, port scans or private-network queries.
- Browser requires the same policy at every outbound request and redirect, dedicated isolated worker/context and infrastructure egress blocking private/metadata destinations. Deny uncontrolled service workers, downloads, WebSockets and unsupported schemes as appropriate. Browser URL checks alone are insufficient; ensure actual network connection safety even for JS-driven and third-party requests. No secrets, cookies or authenticated states from operator. Apply sandbox, CPU/memory/request/byte/time limits and cleanup. Disable browser scanning until tests prove these controls.
- Rate and concurrency limits per requester and target domain; safe passive GET/HEAD only where appropriate; honor access restrictions and target authorization, never evade WAF/captcha/paywalls. No exploit payloads, credential guessing, sensitive file contents or unauthorized active checks.
- Keep user-facing target URLs, logs and outputs sanitized. Redact cookie values, tokens in URLs, Authorization/Set-Cookie values, personal email addresses, localStorage values, sensitive headers and exception details. Avoid raw external HTML in logs, prompts, source or report. Display text as text, escaping untrusted values. No persistent scan artifacts; ephemeral screenshot/report data only per explicitly approved policy.
- Use original fixtures/synthetic local server/mocks for security regression. Local mock testing may use a test-only injected resolver/transport; never create a production bypass flag accepting private IPs.
- Operational launch gate: review actual host networking, egress/firewall, limits, resource isolation, dependency vulnerabilities, secret handling and legal/data-source terms. Never deploy an unverified scanner.

Reference: OWASP SSRF Prevention Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html

## 4. Test and verification standards

Tests should be deterministic and local by default; no third-party live site as required CI dependency.

- Unit: parse good/bad/ambiguous input; boundary logic and evidence/status.
- Contract: FastAPI endpoint accepts valid JSON, rejects malformed or invalid URLs, correct response codes/schema and redaction.
- Integration: fixture website with headers, HTML, redirects, cookies, DNS/browser adapters mocked or isolated. Include WordPress/non-WP, partial response, blocked/captcha/soft-404, malformed markup/JSON/XML, low evidence, timeout and truncation.
- Networking: address class, IDN, host ambiguity, redirect revalidation, DNS rebinding, actual connection binding, oversize decoded payload, timeout, cancellation, resource/scan limits and private browser subresources. Critical safety checks must pass before any real URL scan.
- Advisory fixtures: matching and nonmatching versions/ranges, semantically ambiguous versions, unknown, stale feed, provider error. Use synthetic data or appropriately licensed samples.
- Regression: new behavior requires evidence; rerun affected tests for repairs, all previous accepted tests before phase review. Do not delete tests, relax security policy or alter expected output just to green the suite. If a test specification is wrong, document and obtain approval if the acceptance contract changes.
- Manual verification: developer can run Swagger/Postman for active endpoint and review output/edge cases. Smoke test only authorized real sites after local safety gates. Test results from mocked data must be labelled.
- For performance measure real elapsed time, peak memory, number of fetches and resource sizes; use targets declared in phase spec. Don't make benchmark claims without results.
- Prefer minimal built-in unittest or pytest if approved, one runner, short fixtures, simple mock adapters. Add linter/formatter only if justified. No giant quality stack or unnecessary coverage tooling; acceptance check coverage matters more than arbitrary percentages.

## 5. Frontend standards (later)

Semantic accessible HTML, Tailwind build, minimal vanilla JS, mobile-first, reduced motion, real label/input/error and keyboard focus. Accessible colors/status not color-only. Report uses evidence and unknown states; no fake progress or decorative charts. Use safe JSON rendering without innerHTML for target data. Browser-assisted test locally using synthetic report data. Build a distinct interface, not a lookalike of reference service.

## 6. Definition of done

A phase is ready only when its agreed checks are implemented, required tests run and pass, prior modules regressions pass, safety checks pass, changed files are reviewed, dependencies justified, errors and limits handled, and actual commands/results/limitations recorded. Developer accepts before next phase. Public release only after the full documented coverage and safety gate; not a pentest, legal compliance or complete inventory guarantee.
