"""Knowledge base seed articles — Step 4 Part 6.

WHY THIS FILE EXISTS
    knowledge_base.md §5: "Every Knowledge Base entry belongs to exactly one
    Security Check. Each Security Check should have one active Knowledge Base
    entry." A seeded rule catalog with no articles is a catalog that cannot
    produce a usable finding — a finding without remediation guidance tells a
    customer they have a problem and nothing about fixing it.

WHY ONLY IMPLEMENTED RULES HAVE ARTICLES
    This is the honest part. Writing 48 authoritative security articles is
    content work, not database work. Inventing 48 shallow articles would be worse
    than seeding none: they would be PUBLISHED, so reports would cite them, and
    docs/06_AI/HALLUCINATION_PREVENTION.md treats the knowledge base as ground
    truth against which AI output is checked. Filling it with placeholder text
    would corrupt the reference the AI layer is verified against.

    So an article is written when its rule's detector is written. As of Step 13
    that is every HTTP security header rule — all sixteen, because a rule that
    cites a missing article produces a finding with no remediation, which tells a
    customer they have a problem and nothing about fixing it.

    A handful of articles for rules NOT yet implemented (SSL-001, WP-002,
    FIL-006) predate this and are kept: they are complete and correct, and their
    parent rules remain DRAFT so nothing executes. Every remaining rule has no
    article, and `seed.py` reports exactly how many.

ARTICLE CONTENT IS NOT DUPLICATED FROM THE RULE
    A rule module documents its DETECTION LOGIC — why it fires and what it
    excludes. An article documents what the customer should DO. The two overlap
    only where they must, and the rule never carries remediation text: RULE_ENGINE
    .md §14 keeps descriptions out of findings precisely so this file is the one
    place guidance lives and can be versioned independently.

WHY THE SEEDED ARTICLES ARE `PUBLISHED`
    §8: "Only Published entries are available to reports and dashboards."
    These are complete and correct, so publishing them is right. Their PARENT
    RULES remain DRAFT, so nothing executes yet — the article is ready before
    the detector, which is the correct order.

VERSIONING
    Every article starts at 1.0.0. §7: a new version is a NEW ROW, never an
    edit, because findings pin the version string and editing in place would
    retroactively change what historical reports say.
"""

from __future__ import annotations

from typing import Any

from app.models.enums import KnowledgeBaseStatus

_AUTHOR = "InspectWP Security Engineering"


def _article(
    rule_id: str,
    kb_id: str,
    title: str,
    *,
    summary: str,
    technical_explanation: str,
    remediation: str,
    short_description: str = "",
    business_risk: str = "",
    security_risk: str = "",
    verification_steps: str = "",
    best_practices: str = "",
    common_causes: str = "",
    owasp: tuple[str, ...] = (),
    cwe: tuple[str, ...] = (),
    external: tuple[str, ...] = (),
    estimated_fix_minutes: int | None = None,
    fix_difficulty: str | None = None,
) -> dict[str, Any]:
    """Build one article row.

    `slug` is derived from `kb_id` so it is unique by construction — the
    unique constraint is on `(slug, version)`.
    """
    return {
        "kb_id": kb_id,
        "rule_id": rule_id,
        "version": "1.0.0",
        "slug": kb_id.lower(),
        "title": title,
        "short_description": short_description or summary[:200],
        "summary": summary,
        "technical_explanation": technical_explanation,
        "common_causes": common_causes or None,
        "business_risk": business_risk or None,
        "security_risk": security_risk or None,
        "remediation": remediation,
        "best_practices": best_practices or None,
        "verification_steps": verification_steps or None,
        "owasp_references": list(owasp),
        "cwe_references": list(cwe),
        "external_references": list(external),
        "estimated_fix_minutes": estimated_fix_minutes,
        "fix_difficulty": fix_difficulty,
        "status": KnowledgeBaseStatus.PUBLISHED,
        "author": _AUTHOR,
    }


KNOWLEDGE_BASE_ARTICLES: list[dict[str, Any]] = [
    _article(
        "HDR-001",
        "KB-HDR-001",
        "HTTP Strict Transport Security (HSTS) Not Enabled",
        summary=(
            "The site does not send a Strict-Transport-Security header, so a browser "
            "will still attempt an initial plaintext HTTP connection to this domain."
        ),
        technical_explanation=(
            "HSTS instructs a browser to communicate with a host over HTTPS only, for a "
            "stated period. Without it, a user who types the domain, follows an http:// "
            "link, or has a stale bookmark makes one request in the clear before any "
            "redirect happens.\n\n"
            "That first request is the whole issue. An attacker positioned on the "
            "network can intercept it and serve their own content instead of allowing "
            "the redirect — the victim never sees a certificate warning, because no "
            "TLS handshake was ever attempted. The redirect to HTTPS does not prevent "
            "this; it happens too late."
        ),
        common_causes=(
            "The header is frequently omitted because HTTPS is already enforced by a "
            "redirect, which appears to solve the problem. It does not: a redirect "
            "acts after the plaintext request has already been sent."
        ),
        business_risk=(
            "Session cookies and credentials can be captured on untrusted networks. "
            "HSTS is also an explicit expectation of several compliance regimes, so "
            "its absence is commonly raised during audit."
        ),
        security_risk=(
            "Enables SSL stripping and man-in-the-middle interception of the first "
            "request to the domain."
        ),
        remediation=(
            "Send the header on every HTTPS response:\n\n"
            "    Strict-Transport-Security: max-age=31536000; includeSubDomains\n\n"
            "Apache:\n"
            '    Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains"\n\n'
            "nginx:\n"
            '    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;\n\n'
            "ROLL OUT max-age GRADUALLY. Start at 300 seconds, confirm every subdomain "
            "serves valid HTTPS, then raise to a year. The directive is not revocable "
            "within its lifetime — a browser that has seen max-age=31536000 will refuse "
            "plaintext for this host for a year, and there is no way to reach those "
            "users to correct it if a subdomain is not ready."
        ),
        best_practices=(
            "Add includeSubDomains only once every subdomain serves valid HTTPS. "
            "Consider preload submission afterwards, understanding that removal from "
            "the preload list takes months."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i strict-transport-security\n\n"
            "The header must appear on the HTTPS response. A header sent on the plain "
            "HTTP response is ignored by browsers by design."
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-319",),
        external=(
            "https://datatracker.ietf.org/doc/html/rfc6797",
            "https://owasp.org/www-project-secure-headers/",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-002",
        "KB-HDR-002",
        "Content-Security-Policy Not Set",
        summary=(
            "The site sends no Content-Security-Policy header, so the browser applies "
            "no restriction on where scripts, styles, frames and other resources may "
            "be loaded from."
        ),
        technical_explanation=(
            "CSP is an allowlist the server gives the browser: these are the origins I "
            "intend to load code from, refuse everything else. Without it, any script "
            "that reaches the page executes, regardless of where it came from.\n\n"
            "That matters because it is the second line of defence against cross-site "
            "scripting. Input escaping is the first, and escaping fails — a plugin that "
            "renders a setting unescaped, a theme that echoes a query parameter, a "
            "comment field that permits an attribute. CSP is what limits the damage "
            "when escaping fails somewhere in a codebase nobody has fully audited, "
            "which describes every WordPress site with plugins.\n\n"
            "It also constrains data exfiltration. An injected script that cannot reach "
            "an attacker-controlled origin cannot send anything it reads."
        ),
        common_causes=(
            "CSP requires knowing which origins a site legitimately uses, and on a "
            "WordPress site that list is determined by the theme and every active "
            "plugin. The work of enumerating it is why the header is usually absent "
            "rather than any disagreement about its value."
        ),
        business_risk=(
            "A single XSS flaw in any plugin can read session cookies, alter page "
            "content, or capture form submissions. CSP is an explicit requirement in "
            "PCI DSS 4.0 for pages handling payment data."
        ),
        security_risk=(
            "No mitigation for cross-site scripting, clickjacking via framing, or "
            "exfiltration to attacker-controlled origins."
        ),
        remediation=(
            "DEPLOY IN REPORT-ONLY MODE FIRST. An enforcing policy that is slightly "
            "wrong breaks the site; a report-only policy that is wrong breaks nothing "
            "and tells you exactly what to fix.\n\n"
            "1. Start with report-only and a reporting endpoint:\n\n"
            "       Content-Security-Policy-Report-Only: default-src 'self'; "
            "report-uri /csp-report\n\n"
            "2. Run it for a fortnight. Collect the violations — they are the origins "
            "your theme and plugins actually use.\n\n"
            "3. Add each legitimate origin, then switch the header name to "
            "Content-Security-Policy.\n\n"
            "A workable starting policy for a typical WordPress site:\n\n"
            "       default-src 'self';\n"
            "       script-src 'self' 'nonce-{random}';\n"
            "       style-src 'self' 'unsafe-inline';\n"
            "       img-src 'self' data: https:;\n"
            "       frame-ancestors 'self';\n"
            "       base-uri 'self'\n\n"
            "PREFER A NONCE TO 'unsafe-inline' FOR SCRIPTS. WordPress emits inline "
            "script, so the temptation is to allow all of it — but 'unsafe-inline' in "
            "script-src re-permits exactly the injection CSP exists to stop, leaving a "
            "policy that looks configured and blocks nothing. 'unsafe-inline' in "
            "style-src is a much smaller compromise and is usually acceptable."
        ),
        best_practices=(
            "Include frame-ancestors and base-uri: neither is covered by default-src, "
            "so a policy can look complete and still permit framing and base-tag "
            "injection. Generate a fresh nonce per response — a static nonce is "
            "equivalent to 'unsafe-inline'."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i '^content-security-policy:'\n\n"
            "Then open the browser console and confirm no CSP violations are reported "
            "during normal use, including the admin area."
        ),
        owasp=("A05:2021", "A03:2021"),
        cwe=("CWE-1021", "CWE-79"),
        external=(
            "https://www.w3.org/TR/CSP3/",
            "https://owasp.org/www-project-secure-headers/",
        ),
        estimated_fix_minutes=240,
        fix_difficulty="hard",
    ),
    _article(
        "HDR-003",
        "KB-HDR-003",
        "No Framing Protection Configured",
        summary=(
            "The site sends neither X-Frame-Options nor a Content-Security-Policy "
            "frame-ancestors directive, so any other website may load it inside a frame."
        ),
        technical_explanation=(
            "Clickjacking works by loading the target site in a transparent frame over "
            "attacker-controlled content. The victim believes they are interacting with "
            "the attacker's page; the clicks land on the framed site, in the victim's "
            "authenticated session.\n\n"
            "On a WordPress site the actions worth stealing are administrative: "
            "changing a setting, approving a comment, adding a user. Nonce checks do "
            "not help — the framed page carries valid nonces, because it genuinely is "
            "the real page loaded by the real user.\n\n"
            "Framing also enables reading side channels. An attacker who cannot see "
            "the frame's contents can often infer them from its dimensions or from "
            "how long it takes to load."
        ),
        common_causes=(
            "Neither header is a default. A site has framing protection only if "
            "someone configured it."
        ),
        business_risk=(
            "State-changing actions can be performed as an authenticated user without "
            "their knowledge. Also a common finding in penetration tests and security "
            "questionnaires."
        ),
        security_risk="Clickjacking and UI redress against authenticated users.",
        remediation=(
            "PREFER frame-ancestors. It is the current standard, it supersedes "
            "X-Frame-Options where both are present, and it supports multiple origins "
            "correctly:\n\n"
            "    Content-Security-Policy: frame-ancestors 'self'\n\n"
            "If you have no CSP yet, X-Frame-Options is a one-line equivalent:\n\n"
            "    X-Frame-Options: SAMEORIGIN\n\n"
            "nginx:\n"
            "    add_header Content-Security-Policy \"frame-ancestors 'self'\" always;\n\n"
            "Apache:\n"
            "    Header always set Content-Security-Policy \"frame-ancestors 'self'\"\n\n"
            "DO NOT USE X-Frame-Options: ALLOW-FROM. It was removed from the "
            "specification and is ignored by every current browser, so it leaves a site "
            "unprotected while appearing configured. frame-ancestors with an explicit "
            "origin list is how to permit specific embedders."
        ),
        best_practices=(
            "Use SAMEORIGIN rather than DENY unless nothing on the site frames itself — "
            "WordPress uses same-origin frames in parts of the admin interface, and DENY "
            "can break the theme customiser and some plugin previews."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -iE 'x-frame-options|frame-ancestors'\n\n"
            "Then build a local HTML file containing an <iframe> pointing at the site "
            "and confirm it refuses to render."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1021",),
        external=(
            "https://datatracker.ietf.org/doc/html/rfc7034",
            "https://owasp.org/www-community/attacks/Clickjacking",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-004",
        "KB-HDR-004",
        "X-Content-Type-Options Header Not Set",
        summary=(
            "The site does not send X-Content-Type-Options: nosniff, allowing browsers "
            "to infer a resource's type from its content rather than its declared "
            "Content-Type."
        ),
        technical_explanation=(
            "MIME sniffing is a legacy browser behaviour: when a response's declared "
            "type looks wrong, the browser guesses from the bytes. It exists because "
            "many early servers were misconfigured.\n\n"
            "The security problem is that an attacker who can upload a file may be able "
            "to get it interpreted as something other than what the server labels it. A "
            "file served as text/plain whose contents begin like HTML can be sniffed as "
            "HTML and executed in the site's origin — turning a benign upload endpoint "
            "into stored cross-site scripting."
        ),
        business_risk=(
            "Uploaded content can become executable script in the site's own origin, "
            "which reaches session cookies and any data the user can see."
        ),
        security_risk="Enables stored XSS via content-type confusion on uploaded files.",
        remediation=(
            "Send on every response:\n\n"
            "    X-Content-Type-Options: nosniff\n\n"
            "Apache:\n"
            '    Header always set X-Content-Type-Options "nosniff"\n\n'
            "nginx:\n"
            '    add_header X-Content-Type-Options "nosniff" always;\n\n'
            "The header has one valid value and no configuration to weigh up. It should "
            "be applied globally rather than per route."
        ),
        best_practices=(
            "Ensure Content-Type is correct on every response before enabling nosniff. "
            "The header makes the declared type authoritative, so a resource served "
            "with the wrong type will now fail to load rather than being silently "
            "corrected."
        ),
        verification_steps="curl -sI https://example.com | grep -i x-content-type-options",
        owasp=("A05:2021",),
        cwe=("CWE-16", "CWE-430"),
        external=("https://owasp.org/www-project-secure-headers/",),
        estimated_fix_minutes=10,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-005",
        "KB-HDR-005",
        "Referrer-Policy Not Set",
        summary=(
            "The site does not state a referrer policy, so what URL information it "
            "discloses to third parties depends entirely on the visitor's browser."
        ),
        technical_explanation=(
            "When a browser follows a link or loads a third-party resource, it sends a "
            "Referer header naming the page the request came from. Without a policy, "
            "how much of that URL is sent is the browser's choice.\n\n"
            "Current browsers default to strict-origin-when-cross-origin, which sends "
            "only the origin across origins — so a modern visitor is already "
            "reasonably protected. That default is recent, is not guaranteed, and does "
            "not apply to older browsers or to embedded contexts that override it.\n\n"
            "What leaks when it does leak is the path and query string. On a WordPress "
            "site those routinely carry password-reset tokens, unsubscribe tokens, "
            "preview keys, and search terms — values that were meant for one recipient "
            "and end up in a third party's access log."
        ),
        common_causes="No policy is a browser default, not a configuration choice.",
        business_risk=(
            "One-time tokens embedded in URLs can be captured by any third-party "
            "resource the page loads, including analytics and advertising."
        ),
        security_risk=(
            "Disclosure of paths, query parameters, and URL-embedded tokens to third-party origins."
        ),
        remediation=(
            "Send an explicit policy so behaviour does not depend on the visitor's "
            "browser:\n\n"
            "    Referrer-Policy: strict-origin-when-cross-origin\n\n"
            "nginx:\n"
            '    add_header Referrer-Policy "strict-origin-when-cross-origin" always;\n\n'
            "Apache:\n"
            '    Header always set Referrer-Policy "strict-origin-when-cross-origin"\n\n'
            "strict-origin-when-cross-origin sends the full URL within your own site, "
            "the origin only to other HTTPS sites, and nothing at all when downgrading "
            "to HTTP. That combination keeps internal analytics working while disclosing "
            "nothing useful externally.\n\n"
            "STOP PUTTING SECRETS IN URLS as well. A referrer policy limits who sees "
            "them; it does not stop them appearing in server logs, browser history, or "
            "a pasted link."
        ),
        best_practices=(
            "Avoid no-referrer unless required — it breaks referrer-based analytics and "
            "some payment gateways that verify the originating page."
        ),
        verification_steps="curl -sI https://example.com | grep -i referrer-policy",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://www.w3.org/TR/referrer-policy/",),
        estimated_fix_minutes=10,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-006",
        "KB-HDR-006",
        "Permissions-Policy Not Set",
        summary=(
            "The site does not restrict which powerful browser features it and its "
            "embedded frames may request, such as camera, microphone and geolocation."
        ),
        technical_explanation=(
            "Permissions-Policy lets a site declare which browser features may be used "
            "and by whom. Without it, every feature keeps its browser default, which "
            "generally permits a same-origin page to prompt the user — and, crucially, "
            "permits embedded third-party frames to prompt as well.\n\n"
            "This is defence in depth rather than a barrier. The browser still asks the "
            "user before granting camera or location access, so its absence does not "
            "expose anything directly. What it does is leave the door open for content "
            "you did not write: an advertising frame, an embedded widget, or injected "
            "script can ask for permissions your site never needs, and a user who "
            "trusts your domain may grant them."
        ),
        common_causes=(
            "The header is relatively recent and no server or WordPress default sets it."
        ),
        business_risk=(
            "Third-party embeds can prompt visitors for access to hardware on your "
            "domain's behalf, which reflects on your site's trustworthiness rather than "
            "theirs."
        ),
        security_risk=(
            "Unnecessary attack surface for embedded and injected content; no direct exposure."
        ),
        remediation=(
            "Deny the features the site does not use:\n\n"
            "    Permissions-Policy: camera=(), microphone=(), geolocation=()\n\n"
            "nginx:\n"
            '    add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;\n\n'
            "An empty allowlist `()` denies the feature everywhere, including to your "
            "own pages. `(self)` permits your origin only. `*` permits every embedded "
            "frame, which is what the header exists to prevent.\n\n"
            "ONLY DENY WHAT YOU DO NOT USE. A site with a store locator needs "
            "geolocation=(self); denying it outright breaks the feature with no browser "
            "error the user can act on."
        ),
        best_practices=(
            "Add features to the list as you confirm they are unused, rather than "
            "denying everything at once. If you are migrating from Feature-Policy, note "
            "that the syntax differs — the older header used space-separated origins "
            "without parentheses."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i permissions-policy\n\n"
            "Then exercise any feature the site legitimately uses and confirm it still "
            "works."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://www.w3.org/TR/permissions-policy/",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-007",
        "KB-HDR-007",
        "Content-Security-Policy Permits Unsafe Sources",
        summary=(
            "A Content-Security-Policy is present but permits inline script, dynamic "
            "code evaluation, or wildcard script origins — which removes most of the "
            "protection the policy appears to provide."
        ),
        technical_explanation=(
            "CSP restricts where code may come from. Three source expressions undo that "
            "for scripts:\n\n"
            "'unsafe-inline' permits any inline <script> block and inline event handler. "
            "Since injected script is almost always inline, this re-permits exactly the "
            "attack CSP exists to stop.\n\n"
            "'unsafe-eval' permits eval() and its relatives, so a string reaching the "
            "page can still become executing code.\n\n"
            "A bare * or data: in a script directive permits code from any origin, or "
            "carried inside its own URL.\n\n"
            "Separately, frame-ancestors and base-uri are NOT covered by default-src. A "
            "policy can look complete while still permitting the page to be framed and "
            "its <base> tag to be hijacked — which redirects every relative URL on the "
            "page, including form actions.\n\n"
            "A NONCE OR HASH MAKES 'unsafe-inline' INERT. Browsers implementing CSP "
            "Level 2 or later ignore 'unsafe-inline' when the same directive carries a "
            "nonce or hash, so keeping it as a fallback for old browsers is correct and "
            "is not reported here."
        ),
        common_causes=(
            "WordPress core, themes and plugins all emit inline script, so "
            "'unsafe-inline' is the shortest path to a policy that does not break the "
            "site. It is usually added during rollout and never revisited."
        ),
        business_risk=(
            "The site carries the operational cost of a CSP without the protection, and "
            "an audit that checks only for the header's presence will pass it."
        ),
        security_risk=("Cross-site scripting remains exploitable despite a policy being in place."),
        remediation=(
            "REPLACE 'unsafe-inline' WITH A NONCE. Generate a fresh random value per "
            "response, put it in the header, and add it to each script tag you emit:\n\n"
            "    Content-Security-Policy: script-src 'self' 'nonce-A1b2C3d4'\n\n"
            '    <script nonce="A1b2C3d4"> ... </script>\n\n'
            "In WordPress, filter script_loader_tag to add the attribute to enqueued "
            "scripts. The nonce MUST be different on every response — a static value is "
            "equivalent to 'unsafe-inline', because an attacker can read it from the "
            "page and reuse it.\n\n"
            "Remove 'unsafe-eval' by finding what needs it. It is usually one library, "
            "and often an older version that has since removed the dependency.\n\n"
            "Replace * and data: in script directives with the specific origins you "
            "load code from.\n\n"
            "Add the two directives default-src does not cover:\n\n"
            "    frame-ancestors 'self'; base-uri 'self'"
        ),
        best_practices=(
            "Keep 'unsafe-inline' alongside a nonce if you support old browsers — modern "
            "ones ignore it. 'unsafe-inline' in style-src is a much smaller compromise "
            "than in script-src and is usually acceptable."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i '^content-security-policy:'\n\n"
            "Confirm script-src contains no 'unsafe-inline' without a nonce, no "
            "'unsafe-eval', and no bare wildcard. Reload the site twice and confirm the "
            "nonce value changes."
        ),
        owasp=("A05:2021", "A03:2021"),
        cwe=("CWE-1021", "CWE-79"),
        external=("https://www.w3.org/TR/CSP3/#framework-directive-source-list",),
        estimated_fix_minutes=180,
        fix_difficulty="hard",
    ),
    _article(
        "HDR-008",
        "KB-HDR-008",
        "Cross-Origin Resource Sharing Misconfigured",
        summary=(
            "The site's CORS headers permit other origins to read its responses in a way "
            "that bypasses the browser's same-origin protection."
        ),
        technical_explanation=(
            "The same-origin policy stops one site from reading another's responses. "
            "CORS is the mechanism for relaxing that deliberately, and it has one "
            "combination that must never appear together:\n\n"
            "    Access-Control-Allow-Origin: *\n"
            "    Access-Control-Allow-Credentials: true\n\n"
            "Browsers REFUSE this combination — the request fails. Which is precisely "
            "why observing it matters: it means the server was configured to allow "
            "credentials from any origin, and a server in that state very commonly "
            "echoes back whatever Origin it is sent instead. Against such a server, any "
            "website a victim visits can read that victim's authenticated responses, "
            "including the WordPress REST API.\n\n"
            "Allowing the origin `null` with credentials is directly exploitable: `null` "
            "is what a sandboxed iframe or a local file sends, and any attacker page can "
            "produce one.\n\n"
            "A wildcard WITHOUT credentials is a different matter. It permits anonymous "
            "cross-origin reads, which is correct for a public API, a font, or a CDN "
            "asset, and exposes nothing that was not already public."
        ),
        common_causes=(
            "A wildcard added to fix a cross-origin error during development, or a "
            "plugin that reflects the Origin header to make an integration work."
        ),
        business_risk=(
            "Authenticated data readable by any site the user visits, including content "
            "behind a login and REST API responses containing user records."
        ),
        security_risk=(
            "Cross-origin disclosure of authenticated responses; in the reflected-origin "
            "case, equivalent to a full read of the victim's session."
        ),
        remediation=(
            "NEVER COMBINE A WILDCARD WITH CREDENTIALS. If the endpoint needs "
            "credentials, name the origins explicitly:\n\n"
            "    Access-Control-Allow-Origin: https://app.example.com\n"
            "    Access-Control-Allow-Credentials: true\n"
            "    Vary: Origin\n\n"
            "The Vary header is required, not optional. Without it a shared cache can "
            "serve one origin's allowed-origin response to another.\n\n"
            "IF YOU REFLECT THE ORIGIN, VALIDATE IT AGAINST AN ALLOWLIST — exact string "
            "comparison, not a suffix match. `https://example.com.attacker.tld` ends "
            "with nothing useful, but a naive `endswith('example.com')` accepts it.\n\n"
            "Never allow the `null` origin.\n\n"
            "If the endpoint serves only public data, drop "
            "Access-Control-Allow-Credentials entirely and keep the wildcard."
        ),
        best_practices=(
            "Apply CORS per endpoint rather than globally — a site-wide wildcard applies "
            "to the admin area and the REST API as well as to the fonts it was added "
            "for. Review what the WordPress REST API exposes at /wp-json/ before "
            "allowing any cross-origin access to it."
        ),
        verification_steps=(
            "curl -sI -H 'Origin: https://attacker.example' https://example.com | "
            "grep -i access-control\n\n"
            "The response must not echo the supplied origin, and must not combine a "
            "wildcard with credentials."
        ),
        owasp=("A05:2021", "A01:2021"),
        cwe=("CWE-942", "CWE-346"),
        external=("https://fetch.spec.whatwg.org/#http-cors-protocol",),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "HDR-009",
        "KB-HDR-009",
        "HSTS Configured Weakly",
        summary=(
            "A Strict-Transport-Security header is present but its lifetime is short, "
            "set to zero, or it does not cover subdomains — so it protects less than its "
            "presence suggests."
        ),
        technical_explanation=(
            "HSTS works by memory: a browser that has seen the header refuses plaintext "
            "for this host until max-age expires. Everything about its effectiveness "
            "follows from that.\n\n"
            "max-age=0 is a valid instruction to FORGET the entry. It is how a site "
            "deliberately backs out of HTTPS enforcement, and it is also what a "
            "misconfiguration produces. Either way, HSTS is currently doing nothing.\n\n"
            "A max-age shorter than the gap between a visitor's visits means the memory "
            "has expired before they return, so the header is present and ineffective "
            "for exactly the visitors it was meant to protect.\n\n"
            "Without includeSubDomains, a subdomain served over plaintext remains "
            "available for interception — and a cookie set on a subdomain can often be "
            "read on the parent domain, so the weakest subdomain sets the ceiling."
        ),
        common_causes=(
            "A gradual rollout that stalled. Starting at max-age=300 is correct process; "
            "the low value is meant to be raised once every subdomain is verified, and "
            "the raising step is easy to forget."
        ),
        business_risk=(
            "Reduced or absent protection against protocol downgrade despite the header "
            "appearing in a configuration review as handled."
        ),
        security_risk=(
            "SSL stripping remains possible for returning visitors, and for any "
            "subdomain when includeSubDomains is absent."
        ),
        remediation=(
            "Raise max-age to one year and add subdomain coverage:\n\n"
            "    Strict-Transport-Security: max-age=31536000; includeSubDomains\n\n"
            "ADD includeSubDomains ONLY AFTER CONFIRMING EVERY SUBDOMAIN SERVES VALID "
            "HTTPS. This includes ones you may have forgotten: staging, mail, cpanel, "
            "legacy hosts, and anything a plugin created. A subdomain without a valid "
            "certificate becomes unreachable for the whole max-age period, and there is "
            "no way to reach affected users to correct it.\n\n"
            "If you are mid-rollout, the sequence is:\n\n"
            "    max-age=300  ->  max-age=86400  ->  max-age=31536000\n\n"
            "verifying at each step. If you see max-age=0 and did not set it "
            "deliberately, treat it as a configuration error — most likely two headers "
            "being set by different layers, where the last one wins."
        ),
        best_practices=(
            "Do not add preload unless you accept that removal takes months and is not "
            "under your control. It is a strong setting and an irreversible one."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i strict-transport-security\n\n"
            "Then check each subdomain individually before adding includeSubDomains:\n\n"
            "    curl -sI https://sub.example.com | head -1"
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-319",),
        external=("https://datatracker.ietf.org/doc/html/rfc6797#section-6.1",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "HDR-010",
        "KB-HDR-010",
        "X-Frame-Options Value Not Recognised",
        summary=(
            "An X-Frame-Options header is present with a value browsers do not act on, "
            "so the site has no framing protection from it while appearing configured."
        ),
        technical_explanation=(
            "X-Frame-Options has exactly two values browsers honour: DENY and "
            "SAMEORIGIN. Anything else is ignored, and the page is framable.\n\n"
            "ALLOW-FROM is the case worth spelling out. It was intended to permit a "
            "named origin, was removed from the specification, and was never "
            "implemented by Chrome at all. A site relying on it has no protection "
            "whatsoever — and unlike a missing header, its configuration says the "
            "opposite, so nobody revisits it.\n\n"
            "A typo, an empty value, or a bare origin has the same effect for the same "
            "reason: the browser does not recognise the value and applies no "
            "restriction."
        ),
        common_causes=(
            "ALLOW-FROM copied from documentation written before it was removed, or a "
            "value supplied by a plugin setting that accepts free text."
        ),
        business_risk=(
            "The same clickjacking exposure as no header at all, with the added cost "
            "that a configuration review will not find it."
        ),
        security_risk="Clickjacking and UI redress against authenticated users.",
        remediation=(
            "USE frame-ancestors INSTEAD. It is the only way to express what ALLOW-FROM "
            "was for, and it supports multiple origins:\n\n"
            "    Content-Security-Policy: frame-ancestors 'self' https://partner.example.com\n\n"
            "If you only need to permit your own site, either header works:\n\n"
            "    X-Frame-Options: SAMEORIGIN\n\n"
            "Remove the ALLOW-FROM header once frame-ancestors is in place. Leaving it "
            "does no harm to browsers, and it will mislead the next person to read the "
            "configuration."
        ),
        best_practices=(
            "If you already have a CSP, use frame-ancestors alone — browsers prefer it "
            "and a second header is one more place for the two to disagree."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -iE 'x-frame-options|frame-ancestors'\n\n"
            "Then attempt to frame the site from a local HTML file and confirm it "
            "refuses."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1021",),
        external=("https://datatracker.ietf.org/doc/html/rfc7034#section-2.1",),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-011",
        "KB-HDR-011",
        "Referrer-Policy Discloses Full URLs",
        summary=(
            "The site's referrer policy sends complete URLs — including path and query "
            "string — to third-party origins."
        ),
        technical_explanation=(
            "unsafe-url instructs the browser to send the full URL as the referrer on "
            "every request, cross-origin and downgraded alike. It is the most permissive "
            "value the specification defines, and its name is a deliberate warning.\n\n"
            "The consequence is that every third-party resource a page loads receives "
            "the full address of that page. On a WordPress site the paths worth "
            "protecting are the ones carrying single-use tokens: password reset links, "
            "unsubscribe links, post preview keys, and any plugin that passes an "
            "identifier in a query string.\n\n"
            "A value the browser does not recognise has a different problem: the browser "
            "falls back to its own default, which on current versions is safe. Such a "
            "header is not leaking — it is simply not doing anything, and the site's "
            "behaviour depends on the visitor's browser rather than on its own "
            "configuration."
        ),
        common_causes=(
            "unsafe-url is occasionally set to make referrer-based analytics or an "
            "affiliate integration report more detail."
        ),
        business_risk=(
            "One-time tokens and internal URL structure disclosed to every third party "
            "the page loads, including analytics and advertising networks."
        ),
        security_risk=(
            "Account takeover where a reset token appears in a URL and is disclosed to "
            "a third party that logs referrers."
        ),
        remediation=(
            "Replace the policy:\n\n"
            "    Referrer-Policy: strict-origin-when-cross-origin\n\n"
            "This still sends the full URL for same-origin requests, so internal "
            "analytics continue to work. If a third-party integration genuinely needs "
            "more, scope the looser policy to the specific pages it applies to using a "
            "referrerpolicy attribute on the individual element rather than a site-wide "
            "header.\n\n"
            "A comma-separated list is valid, and the LAST value the browser recognises "
            "wins. So `no-referrer, unsafe-url` is effectively unsafe-url on every "
            "modern browser — check the end of the list, not the beginning."
        ),
        best_practices=(
            "If analytics motivated unsafe-url, pass the data you need explicitly as a "
            "parameter you control instead of relying on the referrer."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i referrer-policy\n\n"
            "Confirm the last recognised value in the list is a strict one."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://www.w3.org/TR/referrer-policy/#referrer-policy-unsafe-url",),
        estimated_fix_minutes=10,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-012",
        "KB-HDR-012",
        "Permissions-Policy Grants a Sensitive Feature to Every Origin",
        summary=(
            "The site's Permissions-Policy grants camera, microphone or geolocation "
            "access with a wildcard allowlist, which includes every embedded "
            "third-party frame."
        ),
        technical_explanation=(
            "A feature listed with `*` is available to the page and to every frame it "
            "embeds, whatever the origin. That is the one setting the header exists to "
            "avoid: the point of Permissions-Policy is to stop content you did not "
            "write from requesting capabilities your site does not need.\n\n"
            "The browser still prompts the user, so nothing is granted silently. What "
            "the wildcard removes is the barrier that would have prevented an "
            "advertising frame, an embedded widget, or injected script from asking at "
            "all — and the prompt a user sees names your domain, not the embedder's."
        ),
        common_causes=(
            "A wildcard added while debugging an embedded widget that needed a feature, "
            "then left in place."
        ),
        business_risk=(
            "Third-party embeds can prompt your visitors for camera, microphone or "
            "location access under your domain's name."
        ),
        security_risk=(
            "Unnecessary capability surface for embedded and injected content. No direct "
            "exposure — the browser prompt remains."
        ),
        remediation=(
            "Narrow the allowlist to what actually needs the feature:\n\n"
            "    Permissions-Policy: camera=(), microphone=(), geolocation=(self)\n\n"
            "`()` denies the feature everywhere. `(self)` permits your own origin only. "
            "If a specific third party legitimately needs it, name that origin rather "
            "than using a wildcard:\n\n"
            '    Permissions-Policy: camera=(self "https://widget.example.com")\n\n'
            "Note the quoting: origins in an allowlist are quoted strings, and `self` "
            "is not."
        ),
        best_practices=(
            "Audit which embedded third parties are present before narrowing, so the "
            "change does not silently break a widget. Browsers report a blocked feature "
            "in the console, which makes verification straightforward."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i permissions-policy\n\n"
            "Then exercise any legitimate use of the feature and confirm it still works."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://www.w3.org/TR/permissions-policy/#allowlists",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-013",
        "KB-HDR-013",
        "Cross-Origin-Opener-Policy Not Set",
        summary=(
            "The page shares its browsing context group with any window that opens it, "
            "so an opener retains a scriptable reference to it."
        ),
        technical_explanation=(
            "When one page opens another, the two share a browsing context group and the "
            "opened page exposes `window.opener`. Same-origin policy limits what can be "
            "read across that reference, but it does not sever it: an opener can still "
            "navigate the opened window, and the shared group is what makes several "
            "cross-window side channels measurable.\n\n"
            "COOP: same-origin severs the relationship. A page opened from a "
            "cross-origin site gets a fresh browsing context group with no opener "
            "reference at all.\n\n"
            "This also prevents reverse tabnabbing, where a page you linked to "
            "navigates the tab it was opened from to a phishing page — although "
            "`rel=noopener` handles that case from the linking side."
        ),
        common_causes="No server or WordPress default sets the header.",
        business_risk=(
            "A page opened from an attacker's site can be navigated or measured by that "
            "site, which supports phishing and cross-window information leaks."
        ),
        security_risk=(
            "Cross-window attacks and the timing side channels that motivated "
            "cross-origin isolation."
        ),
        remediation=(
            "    Cross-Origin-Opener-Policy: same-origin\n\n"
            "nginx:\n"
            '    add_header Cross-Origin-Opener-Policy "same-origin" always;\n\n'
            "IF YOUR SITE USES POPUP FLOWS, USE same-origin-allow-popups INSTEAD:\n\n"
            "    Cross-Origin-Opener-Policy: same-origin-allow-popups\n\n"
            "OAuth logins, payment gateways and social sharing widgets open a popup and "
            "need to keep a reference to it. Bare same-origin severs that reference and "
            "the popup can no longer report back, which breaks the flow with no error "
            "the user can act on. Test any login or checkout path after changing this."
        ),
        best_practices=(
            'Add rel="noopener noreferrer" to outbound target=_blank links as well. '
            "COOP protects your pages when opened; rel=noopener protects the pages you "
            "link to."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i cross-origin-opener-policy\n\n"
            "Then complete a login and, if present, a checkout, to confirm no popup "
            "flow broke."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1021",),
        external=(
            "https://html.spec.whatwg.org/multipage/browsers.html#cross-origin-opener-policies",
        ),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-014",
        "KB-HDR-014",
        "Cross-Origin Isolation Incomplete",
        summary=(
            "Cross-Origin-Opener-Policy is set to same-origin but "
            "Cross-Origin-Embedder-Policy is absent, so cross-origin isolation is not "
            "active."
        ),
        technical_explanation=(
            "Cross-origin isolation requires BOTH headers. COOP separates the browsing "
            "context group; COEP ensures no cross-origin resource is loaded without "
            "explicit permission. With only one present, `crossOriginIsolated` is false "
            "and the capabilities isolation unlocks — SharedArrayBuffer, "
            "high-resolution timers, precise memory measurement — remain unavailable.\n\n"
            "This is an informational finding, not a vulnerability. Nothing is exposed. "
            "It is reported because setting COOP: same-origin is a deliberate act that "
            "usually indicates isolation was the goal, and half-configured isolation "
            "provides none of the capability while carrying the COOP behaviour change."
        ),
        common_causes=(
            "COEP is the harder half: require-corp refuses every cross-origin resource "
            "that has not opted in, so adding it breaks fonts, embeds and analytics "
            "until each is addressed. It is frequently deferred and then forgotten."
        ),
        business_risk=(
            "None directly. Features that depend on cross-origin isolation will not "
            "work, which may be why a developer is investigating."
        ),
        security_risk=("None. This is an unused hardening feature rather than an exposure."),
        remediation=(
            "PREFER credentialless. It achieves isolation without requiring every "
            "cross-origin resource to send its own CORP header:\n\n"
            "    Cross-Origin-Embedder-Policy: credentialless\n\n"
            "Cross-origin resources are then loaded without credentials, which works for "
            "public assets — fonts, images, scripts from a CDN — and is far less "
            "disruptive than require-corp.\n\n"
            "If you need require-corp, every cross-origin resource must send:\n\n"
            "    Cross-Origin-Resource-Policy: cross-origin\n\n"
            "For third-party resources you do not control, that means either the "
            "provider supports it or you proxy the asset from your own origin.\n\n"
            "IF YOU DO NOT NEED ISOLATION, THE OTHER RESOLUTION IS ALSO VALID: leave "
            "COEP unset. COOP: same-origin is worthwhile on its own, and this finding "
            "does not require action."
        ),
        best_practices=(
            "Deploy COEP in report-only mode first — "
            "Cross-Origin-Embedder-Policy-Report-Only — and collect the blocked "
            "resources before enforcing. On a WordPress site with plugins, the list is "
            "usually longer than expected."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i cross-origin-\n\n"
            "Then in the browser console, evaluate `crossOriginIsolated`. It must be "
            "true, and no resource may be missing from the page."
        ),
        cwe=("CWE-16",),
        external=("https://html.spec.whatwg.org/multipage/browsers.html#coep",),
        estimated_fix_minutes=120,
        fix_difficulty="hard",
    ),
    _article(
        "HDR-015",
        "KB-HDR-015",
        "Cross-Origin-Resource-Policy Not Set",
        summary=("The document does not declare which origins may embed it as a subresource."),
        technical_explanation=(
            "CORP lets a resource refuse to be loaded cross-origin at all — a stronger "
            "statement than CORS, which governs whether a response may be READ. Its "
            "purpose is to close the side channels that let an attacker infer something "
            "about a resource they cannot read, such as its size or whether it loaded "
            "successfully.\n\n"
            "Its absence on a top-level HTML document is normal and this finding is "
            "informational. Documents are not usually loaded as subresources, and CORP "
            "does not prevent framing — that is frame-ancestors and X-Frame-Options.\n\n"
            "Where it matters is a site pursuing cross-origin isolation with COEP: "
            "require-corp, because then every cross-origin resource needs a CORP header "
            "to remain loadable. The observation on the document is a useful signal "
            "about the site's posture."
        ),
        common_causes="No server default sets it, and most sites do not need it.",
        business_risk="None directly.",
        security_risk=(
            "Minor. Leaves cross-origin read side channels available against resources "
            "that would otherwise refuse to load."
        ),
        remediation=(
            "For a document that nothing should embed:\n\n"
            "    Cross-Origin-Resource-Policy: same-origin\n\n"
            "For a resource intended to be used across subdomains:\n\n"
            "    Cross-Origin-Resource-Policy: same-site\n\n"
            "A PUBLIC ASSET NEEDS cross-origin, AND THAT IS CORRECT. A CDN, a font, or "
            "an image intended for embedding must send:\n\n"
            "    Cross-Origin-Resource-Policy: cross-origin\n\n"
            "That is not a weakness and this rule does not report it — it is the header "
            "doing its job by explicitly permitting what should be permitted.\n\n"
            "IF YOU ARE NOT PURSUING CROSS-ORIGIN ISOLATION, NO ACTION IS NEEDED. This "
            "is a note about posture, not a defect."
        ),
        best_practices=(
            "Set it per resource type rather than globally: same-origin on documents and "
            "private endpoints, cross-origin on assets you intend others to use."
        ),
        verification_steps="curl -sI https://example.com | grep -i cross-origin-resource-policy",
        cwe=("CWE-200",),
        external=("https://fetch.spec.whatwg.org/#cross-origin-resource-policy-header",),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "HDR-016",
        "KB-HDR-016",
        "Deprecated Security Headers Present",
        summary=(
            "The site sends one or more security headers that current browsers ignore, "
            "which can leave the impression that a protection is in place when it is not."
        ),
        technical_explanation=(
            "None of these headers makes a site less safe by being present. Browsers "
            "ignore them, so they have no effect at all. The problem is what their "
            "presence implies to whoever reads the configuration next.\n\n"
            "X-XSS-Protection controlled the XSS Auditor, removed from Chrome 78 and "
            "Edge and never implemented by Firefox. It was withdrawn partly because the "
            "auditor itself introduced information-disclosure side channels. An operator "
            "who sees `X-XSS-Protection: 1; mode=block` concludes XSS is handled and "
            "does not add a Content-Security-Policy — which is the actual replacement.\n\n"
            "Public-Key-Pins was removed from Chrome 72. It was withdrawn because a "
            "pinning error rendered a domain unreachable for the pin lifetime with no "
            "recovery path. Certificate Transparency and CAA records replaced it.\n\n"
            "Expect-CT is inert since Chrome 107; Certificate Transparency is now "
            "enforced unconditionally.\n\n"
            "Feature-Policy is a different case: it was RENAMED to Permissions-Policy "
            "and its syntax changed. Some browsers still honour it, so the restrictions "
            "may actually be working — but new browsers read only the new header, so the "
            "site is progressively losing the protection it configured."
        ),
        common_causes=(
            "A hardening snippet copied from a guide written before these headers were "
            "removed. They tend to appear together for that reason."
        ),
        business_risk=(
            "The real risk is inaction: a configuration that appears hardened does not "
            "get the protection it needs. Some compliance checklists also still ask for "
            "X-XSS-Protection, which perpetuates the confusion."
        ),
        security_risk=(
            "None from the headers themselves. The exposure is whatever the replacement "
            "mechanism would have covered and does not, because nobody added it."
        ),
        remediation=(
            "REMOVE THE HEADER AND ADD ITS REPLACEMENT. Removing alone changes nothing.\n\n"
            "X-XSS-Protection -> Content-Security-Policy (see KB-HDR-002). If you want "
            "to keep a header for the browsers that still have an auditor, "
            "`X-XSS-Protection: 0` explicitly disables it, which is the current "
            "recommendation and is not reported by this rule.\n\n"
            "Public-Key-Pins -> a CAA DNS record naming your certificate authority, plus "
            "Certificate Transparency monitoring. Do not attempt to reintroduce pinning.\n\n"
            "Expect-CT -> nothing needed; enforcement is unconditional.\n\n"
            "Feature-Policy -> Permissions-Policy (see KB-HDR-006). The syntax differs: "
            "`geolocation 'self'` becomes `geolocation=(self)`. Send both during "
            "migration if you support older browsers."
        ),
        best_practices=(
            "Review the whole header block when you find one of these. They arrive "
            "together, and the same snippet usually omits the headers that matter now."
        ),
        verification_steps=(
            "curl -sI https://example.com | "
            "grep -iE 'x-xss-protection|public-key-pins|expect-ct|feature-policy'\n\n"
            "Expect no output, and confirm the replacement header is present instead."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1104",),
        external=("https://owasp.org/www-project-secure-headers/#div-headers",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "INF-001",
        "KB-INF-001",
        "Server Header Discloses the Web Server Version",
        summary=(
            "The Server response header names the web server software and its version, "
            "which lets an attacker match the host against published advisories without "
            "sending another request."
        ),
        technical_explanation=(
            "HTTP defines the Server header as optional. Most servers populate it by "
            "default, and many append the exact build: `nginx/1.18.0`, "
            "`Apache/2.4.41 (Ubuntu)`, `Microsoft-IIS/10.0`.\n\n"
            "The version is what matters, not the product name. Knowing a site runs nginx "
            "narrows nothing — most sites do. Knowing it runs 1.18.0 identifies a build "
            "from April 2020 and tells an attacker precisely which of the advisories "
            "published since then have not been applied.\n\n"
            "This is reconnaissance rather than a vulnerability. Removing the header does "
            "not patch anything; it removes the shortcut that lets an attacker skip "
            "probing and go straight to a version-specific attempt. The distinction "
            "matters because hiding the version of an unpatched server leaves it just as "
            "exploitable, and slightly harder for you to audit."
        ),
        common_causes=(
            "The header is populated by default in every mainstream web server. "
            "Suppressing it is the deliberate act, and on Apache it requires a directive "
            "that cannot be set in .htaccess."
        ),
        business_risk=(
            "Increases the likelihood of being selected by automated tooling after a "
            "public disclosure. Commonly raised in penetration tests and security "
            "questionnaires."
        ),
        security_risk="Assists version-specific exploitation and target selection.",
        remediation=(
            "nginx — remove the version, keeping the product name:\n\n"
            "    server_tokens off;\n\n"
            "Apache — this must be in the main configuration, not .htaccess:\n\n"
            "    ServerTokens Prod\n"
            "    ServerSignature Off\n\n"
            "IIS — remove the header with an outbound rewrite rule, or blank it with the "
            "URL Rewrite module.\n\n"
            "KEEP PATCHING REGARDLESS. This change makes the site less interesting to a "
            "scan; it does not make it safer. If the version you were disclosing was out "
            "of date, updating it is the work that matters and this is housekeeping."
        ),
        best_practices=(
            "Removing the header entirely is possible but occasionally breaks monitoring "
            "tools and CDN behaviour that expect it. `server_tokens off` — the product "
            "name without the version — is the safer default."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i '^server:'\n\n"
            "Expect either no output or a product name with no digits."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "INF-002",
        "KB-INF-002",
        "PHP Version Publicly Disclosed",
        summary=(
            "The exact PHP version is published in a response header. For a WordPress "
            "site this is the most actionable version an attacker can learn."
        ),
        technical_explanation=(
            "PHP adds `X-Powered-By: PHP/8.2.10` to every response when the `expose_php` "
            "directive is on, which is the default. Some Apache builds also append the "
            "version to the Server header.\n\n"
            "It is more useful to an attacker than the web server version. A WordPress "
            "site's exploitable surface is dominated by PHP: the interpreter version "
            "determines which core and plugin exploits apply at all, and which "
            "deserialisation and file-handling behaviours are available.\n\n"
            "The disclosure becomes materially worse when the branch is past end of life. "
            "PHP 7.4 stopped receiving security patches in November 2022 and 8.1 in "
            "December 2025. A disclosed EOL version does not merely identify the host — it "
            "advertises that the host cannot be patched without an upgrade, which is a "
            "project rather than a change."
        ),
        common_causes="`expose_php = On` is the shipped default in every PHP distribution.",
        business_risk=(
            "Automated tooling selects targets by version after a disclosure. An EOL "
            "interpreter is also a compliance finding in its own right under PCI DSS."
        ),
        security_risk=(
            "Assists version-specific exploitation. Where the version is end of life, "
            "confirms that no patch exists for known issues."
        ),
        remediation=(
            "1. Turn the header off in php.ini:\n\n"
            "       expose_php = Off\n\n"
            "   Then restart PHP-FPM or Apache. This cannot be set with ini_set() at "
            "runtime — the header is written before your code runs.\n\n"
            "2. Remove it from the Server header if Apache is appending it:\n\n"
            "       ServerTokens Prod\n\n"
            "3. IF YOUR VERSION IS END OF LIFE, UPGRADE. That is the actual finding. "
            "Hiding an EOL version leaves every unpatched issue exploitable and removes "
            "your own ability to audit what you are running.\n\n"
            "   Supported branches are listed at php.net/supported-versions.php. Test "
            "plugin compatibility on a staging copy first — a major PHP upgrade breaks "
            "older plugins, and a broken site is a worse outcome than a disclosed version."
        ),
        best_practices=(
            "Track PHP's published end-of-life dates and plan upgrades ahead of them "
            "rather than after an audit. Most managed hosts offer a one-click switch with "
            "a rollback."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -iE 'x-powered-by|^server:'\n\n"
            "Expect no PHP version in either. Then confirm the running version is "
            "supported:  php -v"
        ),
        owasp=("A05:2021", "A06:2021"),
        cwe=("CWE-200",),
        external=(
            "https://www.php.net/supported-versions.php",
            "https://owasp.org/www-project-secure-headers/",
        ),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "INF-003",
        "KB-INF-003",
        "X-Powered-By Header Present",
        summary=(
            "The site sends an X-Powered-By header, whose only function is to advertise "
            "the technology stack."
        ),
        technical_explanation=(
            "Unlike Server, which HTTP defines and which some infrastructure consumes, "
            "X-Powered-By has no protocol function at all. No client behaviour depends on "
            "it, no cache reads it, and removing it breaks nothing.\n\n"
            "It exists because several runtimes add it by default as a form of "
            "attribution. What it does in practice is tell an attacker which stack to "
            "target before they have looked at a single page.\n\n"
            "That makes this an unusually clean finding: there is no configuration to "
            "weigh, no legitimate use to preserve, and the remediation is one directive "
            "with no side effects."
        ),
        common_causes=(
            "Added by default by PHP (`expose_php`), ASP.NET, and several Node frameworks "
            "including Express."
        ),
        business_risk="Reconnaissance value to an attacker; no operational benefit to you.",
        security_risk="Discloses the application stack, narrowing an attacker's search.",
        remediation=(
            "PHP — php.ini:\n\n"
            "    expose_php = Off\n\n"
            "Express — in your application:\n\n"
            "    app.disable('x-powered-by');\n\n"
            "ASP.NET — web.config:\n\n"
            "    <httpProtocol><customHeaders>\n"
            '        <remove name="X-Powered-By" />\n'
            "    </customHeaders></httpProtocol>\n\n"
            "Or strip it at the edge, which covers every backend at once:\n\n"
            "    nginx:   proxy_hide_header X-Powered-By;\n"
            "    Apache:  Header always unset X-Powered-By"
        ),
        best_practices=(
            "Strip it at the reverse proxy or CDN as well as at the origin. A backend "
            "added later will reintroduce it, and an edge rule catches that."
        ),
        verification_steps="curl -sI https://example.com | grep -i x-powered-by",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://owasp.org/www-project-secure-headers/",),
        estimated_fix_minutes=10,
        fix_difficulty="easy",
    ),
    _article(
        "INF-005",
        "KB-INF-005",
        "Application Configuration File Readable Over HTTP",
        summary=(
            "A configuration file is served as plain text over HTTP. These files hold "
            "connection strings, routing rules, and frequently credentials."
        ),
        technical_explanation=(
            "Two situations produce this, and the first is the one people miss.\n\n"
            "A file renamed to `.bak`, `.old` or `.orig` is no longer handed to the "
            "interpreter. `config.php` is executed and its source is never seen; "
            "`config.php.bak` is not `.php`, so the server treats it as a static file and "
            "sends the source — including whatever credentials the file exists to hold. "
            "The rename is exactly what an administrator does before editing.\n\n"
            "The second is a configuration file that was always meant to be private but "
            "sits inside the document root. `web.config` is the common case: IIS refuses "
            "it by default, but a site moved behind nginx or Apache loses that protection "
            "and the file becomes an ordinary static asset."
        ),
        common_causes=(
            "A backup taken by hand before an edit and never removed; or a deployment "
            "whose document root is the project directory rather than a public "
            "subdirectory."
        ),
        business_risk=(
            "Where the file holds a connection string, this is direct database exposure. "
            "Where it holds routing rules, it maps the application's internal structure."
        ),
        security_risk="Disclosure of application configuration, and frequently of credentials.",
        remediation=(
            "1. IF THE FILE CONTAINS CREDENTIALS, ROTATE THEM FIRST. Blocking access does "
            "not un-disclose a file that may already have been retrieved.\n\n"
            "2. Delete the backup, or move it outside the document root. This is the "
            "actual fix; the rules below are defence in depth.\n\n"
            "3. Refuse the extensions at the server:\n\n"
            "   nginx:\n"
            "       location ~* \\.(bak|old|orig|save|swp|config)$ { deny all; return 404; }\n\n"
            "   Apache:\n"
            '       <FilesMatch "\\.(bak|old|orig|save|swp|config)$">\n'
            "           Require all denied\n"
            "       </FilesMatch>\n\n"
            "4. Check your access logs for prior requests to the path, to establish "
            "whether disclosure already happened and when."
        ),
        best_practices=(
            "Set the document root to a public subdirectory so configuration is "
            "unreachable by construction. Edit configuration through version control "
            "rather than by copying files on the server."
        ),
        verification_steps=(
            "curl -sI https://example.com/config.php.bak\n"
            "curl -sI https://example.com/web.config\n\n"
            "Expect 403 or 404 for both."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200", "CWE-538"),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "INF-006",
        "KB-INF-006",
        "ASP.NET Runtime Version Disclosed",
        summary=(
            "The X-AspNet-Version header publishes the exact .NET Framework build, which "
            "identifies the runtime's patch level."
        ),
        technical_explanation=(
            "ASP.NET adds this header by default. The value is a build number rather than "
            "a marketing version — `4.0.30319` — and build numbers map to release dates, "
            "so it identifies which monthly security rollups have been applied to the "
            "runtime.\n\n"
            "It has no protocol function. Nothing consumes it and removing it is a "
            "one-line configuration change with no side effects."
        ),
        common_causes="Enabled by default; `enableVersionHeader` defaults to true.",
        business_risk="Reconnaissance value with no operational benefit.",
        security_risk="Identifies the runtime patch level, narrowing target selection.",
        remediation=(
            "web.config:\n\n"
            "    <system.web>\n"
            '        <httpRuntime enableVersionHeader="false" />\n'
            "    </system.web>\n\n"
            "Or remove it at the edge, which also covers headers a future component "
            "adds:\n\n"
            "    <system.webServer><httpProtocol><customHeaders>\n"
            '        <remove name="X-AspNet-Version" />\n'
            "    </customHeaders></httpProtocol></system.webServer>"
        ),
        best_practices=(
            "Audit the whole response header block while you are there — "
            "X-AspNetMvc-Version and X-Powered-By are usually present alongside it and "
            "removed by the same change."
        ),
        verification_steps="curl -sI https://example.com | grep -i x-aspnet-version",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://owasp.org/www-project-secure-headers/",),
        estimated_fix_minutes=10,
        fix_difficulty="easy",
    ),
    _article(
        "INF-007",
        "KB-INF-007",
        "ASP.NET MVC Framework Version Disclosed",
        summary=(
            "The X-AspNetMvc-Version header publishes the MVC framework version the "
            "application was built against."
        ),
        technical_explanation=(
            "This is a different disclosure from the runtime version, and usually a more "
            "telling one.\n\n"
            "The .NET runtime tracks the operating system's update channel, so it is "
            "generally current whether or not anyone is paying attention. The MVC "
            "framework tracks the APPLICATION's dependencies, which are updated only when "
            "somebody rebuilds and redeploys.\n\n"
            "A disclosed MVC 3 or 4 therefore indicates an application that has not been "
            "rebuilt in a long time — which says more about the site's maintenance than "
            "any single version number does."
        ),
        common_causes="Added by default by the MVC handler.",
        business_risk=(
            "Signals an unmaintained application, which is a stronger indicator to an "
            "attacker than the version alone."
        ),
        security_risk="Identifies the application framework version and its advisories.",
        remediation=(
            "In Application_Start, in Global.asax.cs:\n\n"
            "    MvcHandler.DisableMvcResponseHeader = true;\n\n"
            "Or remove it at the edge:\n\n"
            "    <httpProtocol><customHeaders>\n"
            '        <remove name="X-AspNetMvc-Version" />\n'
            "    </customHeaders></httpProtocol>\n\n"
            "IF THE DISCLOSED VERSION IS OLD, THE HEADER IS NOT THE FINDING. An "
            "application still on MVC 3 or 4 is running a framework that left support "
            "years ago. Removing the header hides that from a scanner and changes nothing "
            "about the application."
        ),
        best_practices=(
            "Treat a very old disclosed version as a prompt to review the dependency set "
            "rather than as a header to remove."
        ),
        verification_steps="curl -sI https://example.com | grep -i x-aspnetmvc-version",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://owasp.org/www-project-secure-headers/",),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "INF-008",
        "KB-INF-008",
        "Verbose Error Output Returned to Visitors",
        summary=(
            "The application returns diagnostic detail — warnings, database errors, or "
            "absolute server paths — to visitors instead of a generic error message."
        ),
        technical_explanation=(
            "Diagnostic output is written for a developer reading a terminal, not for a "
            "visitor reading a browser. When it reaches the browser it discloses things "
            "the visitor should not have.\n\n"
            "A PHP warning names the absolute path of the file that produced it, which "
            "reveals the deployment layout, the operating-system user, and frequently the "
            "hosting panel in use. A `mysqli_connect()` warning goes further and names the "
            "database host and username. A WordPress database error prints the failing SQL "
            "statement, disclosing the table prefix — which is what a later injection "
            "attempt needs to know.\n\n"
            "None of this is exploitable on its own. All of it shortens the reconnaissance "
            "an attacker would otherwise have to perform, and the table prefix in "
            "particular converts a blind attempt into a targeted one."
        ),
        common_causes=(
            "`display_errors = On` left from development, or WP_DEBUG enabled on a "
            "production site while diagnosing an unrelated problem."
        ),
        business_risk=(
            "Visitors see broken output, which affects trust directly. The disclosed "
            "detail also supports a more targeted attack."
        ),
        security_risk=(
            "Path, database and schema disclosure; assists injection and file-inclusion attempts."
        ),
        remediation=(
            "PHP — php.ini, and restart the process:\n\n"
            "    display_errors = Off\n"
            "    log_errors = On\n"
            "    error_log = /var/log/php/error.log\n\n"
            "TURN LOGGING ON AS YOU TURN DISPLAY OFF. Suppressing the output without "
            "logging it means the next fault is invisible to you as well as to the "
            "visitor, which is a worse position than the one you started in.\n\n"
            "WordPress — in wp-config.php:\n\n"
            "    define('WP_DEBUG', false);\n"
            "    define('WP_DEBUG_DISPLAY', false);\n"
            "    define('WP_DEBUG_LOG', true);\n\n"
            "Then confirm `wp-content/debug.log` is not itself readable over HTTP — moving "
            "the disclosure into a public file is a common mistake at this step.\n\n"
            "Configure a generic error page for 500 responses so a fault produces a "
            "friendly message rather than a blank page."
        ),
        best_practices=(
            "Route logs to a place you actually read. Errors suppressed and never reviewed "
            "accumulate until one of them matters."
        ),
        verification_steps=(
            "curl -s https://example.com/a-path-that-does-not-exist | head -40\n\n"
            "Expect a generic page with no file paths, no function names, and no SQL. Then "
            "confirm the fault appears in your error log."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-209", "CWE-200"),
        external=("https://owasp.org/www-community/Improper_Error_Handling",),
        estimated_fix_minutes=30,
        fix_difficulty="easy",
    ),
    _article(
        "INF-009",
        "KB-INF-009",
        "Stack Trace Returned to Visitors",
        summary=(
            "The application returns a full call stack to visitors, disclosing its source "
            "layout, its dependencies, and sometimes its credentials."
        ),
        technical_explanation=(
            "A stack trace is a far larger disclosure than a warning, and the difference "
            "is worth being precise about.\n\n"
            "A warning names one file and one line. A trace names EVERY frame on the call "
            "path: the application's source layout including the deployment username, "
            "every library involved with versions inferable from their paths, and the "
            "framework's own internals.\n\n"
            "Framework debug pages go further still. Django's renders the settings object "
            "and the local variables of each frame; Symfony's profiler renders the "
            "request, the executed SQL, and the environment. Where a database frame is on "
            "the stack, the arguments to that frame are the connection string.\n\n"
            "This is not reconnaissance. It is a partial disclosure of source and "
            "configuration, and where credentials are on the stack it is a credential "
            "disclosure."
        ),
        common_causes=(
            "A debug flag left enabled in production — `DEBUG = True` in Django, "
            "`APP_DEBUG=true` in Laravel, customErrors mode Off in ASP.NET. Usually set "
            "while diagnosing a problem and not reverted."
        ),
        business_risk=(
            "Where credentials are on the stack, immediate compromise of the data store. "
            "Otherwise, a detailed map of the application for an attacker to work from."
        ),
        security_risk=(
            "Source, dependency and configuration disclosure; frequently credential disclosure."
        ),
        remediation=(
            "1. IF THE TRACE CONTAINED A CREDENTIAL, ROTATE IT NOW. The page was public; "
            "assume it was read.\n\n"
            "2. Disable debug output for the environment:\n\n"
            "   Django:   DEBUG = False   (and set ALLOWED_HOSTS)\n"
            "   Laravel:  APP_DEBUG=false APP_ENV=production\n"
            "   Rails:    config.consider_all_requests_local = false\n"
            '   ASP.NET:  <customErrors mode="On" defaultRedirect="~/error" />\n'
            "   Node:     do not send err.stack in a response body\n\n"
            "3. Configure a generic error page, and send traces to a log or an error "
            "tracker instead.\n\n"
            "4. Review access logs for requests to paths that would have produced the "
            "trace, to judge whether it was found deliberately."
        ),
        best_practices=(
            "Make the debug flag environment-driven and fail closed — default to off, so a "
            "missing environment variable produces a safe configuration rather than a "
            "debug one. Verify it after every deployment; this setting regresses more "
            "often than most."
        ),
        verification_steps=(
            "curl -s https://example.com/a-path-that-does-not-exist | head -60\n\n"
            "Expect a generic page. Then trigger a genuine application error on a staging "
            "copy and confirm the trace reaches your log and not the browser."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-209", "CWE-497"),
        external=("https://owasp.org/www-community/Improper_Error_Handling",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "INF-010",
        "KB-INF-010",
        "Internal Infrastructure Headers Exposed",
        summary=(
            "Response headers disclose internal hostnames, the proxy chain, request "
            "timings, or a debug profiler handle."
        ),
        technical_explanation=(
            "These headers are added by proxies, load balancers and application middleware "
            "for their own diagnostics, and are frequently forwarded to the client by "
            "accident.\n\n"
            "`X-Backend-Server: web03.internal.example.com` names a host on your private "
            "network. That name is the first thing an attacker needs for an SSRF or "
            "DNS-rebinding attempt, and it also reveals the naming scheme, which implies "
            "web01 and web02.\n\n"
            "`X-Debug-Token` and `X-Debug-Token-Link` are Symfony profiler handles. The "
            "profiler itself, if reachable, renders the full request, the executed SQL, and "
            "the environment — so the header is a pointer at a much larger disclosure "
            "rather than a disclosure itself.\n\n"
            "`X-Runtime` gives per-request processing time to a millisecond, which is "
            "enough to support a timing oracle against a login or a lookup endpoint.\n\n"
            "CDN cache headers — `X-Cache`, `X-Cache-Hits`, `CF-Ray` — are a different "
            "matter. They are normal, they name no internal host, and they are not worth "
            "acting on."
        ),
        common_causes=(
            "A reverse proxy configured to add diagnostic headers and never configured to "
            "strip them on the way out. Debug tokens indicate a development-mode framework "
            "running in production."
        ),
        business_risk=(
            "Internal hostnames materially assist lateral movement and SSRF. A reachable "
            "profiler is a full request and configuration disclosure."
        ),
        security_risk=(
            "Internal topology disclosure; timing side channel; in the debug-token case, a "
            "pointer to an interactive debug surface."
        ),
        remediation=(
            "Strip them at the edge, which is the only place that covers every backend:\n\n"
            "    nginx:\n"
            "        proxy_hide_header X-Backend-Server;\n"
            "        proxy_hide_header X-Runtime;\n"
            "        proxy_hide_header X-Debug-Token;\n"
            "        proxy_hide_header X-Debug-Token-Link;\n\n"
            "    Apache:\n"
            "        Header always unset X-Backend-Server\n"
            "        Header always unset X-Runtime\n\n"
            "IF A DEBUG TOKEN IS PRESENT, THE HEADER IS THE SMALLER PROBLEM. The framework "
            "is running in development mode in production. Set the environment to "
            "production, and check whether the profiler route itself is reachable — "
            "`/_profiler` on Symfony — because that is the actual exposure."
        ),
        best_practices=(
            "Default to an allowlist of response headers at the edge rather than a "
            "denylist. A denylist misses the header a component added last week."
        ),
        verification_steps=(
            "curl -sI https://example.com\n\n"
            "Read the whole header block. Nothing should name an internal host, and no "
            "debug token should be present."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "INF-011",
        "KB-INF-011",
        "Technology Version Disclosed by Header or Generator Tag",
        summary=(
            "A platform header or an HTML generator tag publishes the version of the "
            "software running the site."
        ),
        technical_explanation=(
            "Two sources, and the second is the more common on a WordPress site.\n\n"
            "Platform headers — `X-Generator`, `X-Drupal-Cache`, `X-Litespeed-Cache`, "
            "`X-Redirect-By` — are added by the platform for its own purposes and often "
            "carry a version.\n\n"
            'The `<meta name="generator">` tag is the significant one. WordPress emits '
            "the tag with the exact version into the head of every page by default, so it "
            "is in the HTML of every public page.\n\n"
            "As with any version disclosure, this is not a vulnerability. Its effect is to "
            "turn target selection into a lookup: an attacker with a list of sites and "
            "their exact versions can select only those running a release with a known "
            "issue, instead of probing indiscriminately."
        ),
        common_causes=(
            "Default behaviour. WordPress requires an explicit action to suppress the "
            "generator tag."
        ),
        business_risk=(
            "Increases the likelihood of being selected by automated tooling after a "
            "public disclosure."
        ),
        security_risk="Assists version-specific target selection.",
        remediation=(
            "WordPress — in a small site plugin, or the active theme's functions.php:\n\n"
            "    remove_action('wp_head', 'wp_generator');\n\n"
            "    // Also removed from the feeds, which is a separate output path:\n"
            "    add_filter('the_generator', '__return_empty_string');\n\n"
            "Strip platform headers at the edge:\n\n"
            "    nginx:  proxy_hide_header X-Generator;\n\n"
            "TREAT THIS AS SECONDARY. Keeping WordPress, themes and plugins current is "
            "what closes the vulnerabilities this disclosure helps locate. Hiding the "
            "version of an outdated installation leaves it exactly as exploitable and "
            "slightly harder for you to audit."
        ),
        best_practices=(
            "Enable automatic background updates for minor releases. Check the feed at "
            "/feed/ as well as the page source — the generator appears in both and the "
            "feed is frequently forgotten."
        ),
        verification_steps=(
            "curl -s https://example.com | grep -i 'name=.generator.'\n"
            "curl -s https://example.com/feed/ | grep -i '<generator'\n\n"
            "Expect no output from either."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "FIL-003",
        "KB-FIL-003",
        "Backup File or Database Dump Readable Over HTTP",
        summary=(
            "A backup archive, database dump, or backed-up configuration file is "
            "downloadable by anyone."
        ),
        technical_explanation=(
            "Backups are created for recovery and then left where they were made. When "
            "that place is the document root, they are ordinary static files and the web "
            "server serves them to anyone who asks.\n\n"
            "A database dump is the most serious form. `backup.sql` readable over HTTP is a "
            "complete data breach with no exploitation step: every user record, every "
            "password hash, every order. It is a single GET.\n\n"
            "A backed-up PHP configuration is the subtlest form and nearly as serious. "
            "`wp-config.php` is executed by the interpreter and its source is never seen. "
            "`wp-config.php.bak` is not `.php`, so the server treats it as static and sends "
            "the source — with the database credentials in it. The rename is exactly what "
            "an administrator does before editing the file.\n\n"
            "An archive is less predictable in content and no less exposed."
        ),
        common_causes=(
            "A manual backup before an update, taken in the web root because that is where "
            "the files are; or a backup plugin whose destination directory is public."
        ),
        business_risk=(
            "A readable dump is a reportable data breach in most jurisdictions. Readable "
            "configuration credentials give direct database access."
        ),
        security_risk=(
            "Complete data disclosure, or credential disclosure leading to full compromise."
        ),
        remediation=(
            "1. IF A DUMP OR A CONFIGURATION BACKUP WAS READABLE, TREAT IT AS BREACHED. "
            "Rotate every credential it contains and consider your notification "
            "obligations. The file may have been retrieved and indexed already, and "
            "removing it does not un-disclose it.\n\n"
            "2. Delete the file, or move it outside the document root. This is the fix.\n\n"
            "3. Refuse the extensions at the server, as defence in depth:\n\n"
            "   nginx:\n"
            "       location ~* \\.(sql|bak|old|orig|zip|tar|tgz|save)$ {\n"
            "           deny all; return 404;\n"
            "       }\n\n"
            "   Apache:\n"
            '       <FilesMatch "\\.(sql|bak|old|orig|zip|tar|tgz|save)$">\n'
            "           Require all denied\n"
            "       </FilesMatch>\n\n"
            "4. Search your access logs for requests to the path. A request from an "
            "address that never visited any other page indicates it was found by a scan."
        ),
        best_practices=(
            "Send backups off the web server entirely — object storage or a separate host. "
            "A backup on the same machine as the site does not survive the failure modes "
            "you are backing up against, and in the document root it is a liability."
        ),
        verification_steps=(
            "curl -sI https://example.com/backup.sql\n"
            "curl -sI https://example.com/backup.zip\n"
            "curl -sI https://example.com/wp-config.php.bak\n\n"
            "Expect 403 or 404 for each."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-530", "CWE-200"),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "FIL-005",
        "KB-FIL-005",
        "Git Repository Directory Served Over HTTP",
        summary=(
            "The .git directory is readable over HTTP, exposing the application's source "
            "code and its full commit history."
        ),
        technical_explanation=(
            "Deploying with `git clone` or `git pull` leaves a `.git` directory in the "
            "document root. It is a directory of ordinary files, so unless the server is "
            "configured to refuse it, it is served like any other static content.\n\n"
            "The consequence is larger than source disclosure. Git stores HISTORY, and "
            "history includes what was removed: a credential committed once and deleted in "
            "a later commit is still in the objects. Removing a secret from the working "
            "tree does not remove it from the repository, and that is the single most "
            "common way this becomes a compromise rather than an embarrassment.\n\n"
            "Also disclosed: the remote URL from `.git/config`, which names your private "
            "repository; branch names, which reveal unreleased work; and committer names "
            "and email addresses.\n\n"
            "Public tooling reconstructs a complete working tree from an exposed directory, "
            "so partial exposure should be treated as full exposure."
        ),
        common_causes=(
            "Deploying by cloning the repository into the web root. Common with manual "
            "deployments and with some cPanel-based workflows."
        ),
        business_risk=(
            "Source code disclosure, including any proprietary logic. Where a credential "
            "was ever committed, direct compromise of whatever it protects."
        ),
        security_risk="Source and history disclosure; frequently credential disclosure.",
        remediation=(
            "1. BLOCK THE DIRECTORY:\n\n"
            "   nginx:\n"
            "       location ~ /\\.git { deny all; return 404; }\n\n"
            "   Apache:\n"
            '       <DirectoryMatch "/\\.git">\n'
            "           Require all denied\n"
            "       </DirectoryMatch>\n\n"
            "2. AUDIT THE HISTORY FOR SECRETS, and rotate anything you find. This is the "
            "step people skip, and it is the one that matters:\n\n"
            "       git log -p | grep -iE 'password|secret|api[_-]?key|token'\n\n"
            "   Tools such as gitleaks or trufflehog do this properly. Every secret that "
            "ever appeared in a commit should be considered public.\n\n"
            "3. Change the deployment method. Build elsewhere and copy only the artifact, "
            "or use a deployment tool that excludes `.git`. Blocking the directory while "
            "continuing to clone into the web root leaves you one server-configuration "
            "mistake away from the same exposure."
        ),
        best_practices=(
            "Deploy artifacts, not repositories. If you must deploy with git, set the "
            "document root to a public subdirectory so `.git` is outside it by construction "
            "rather than by rule."
        ),
        verification_steps=(
            "curl -sI https://example.com/.git/HEAD\n"
            "curl -sI https://example.com/.git/config\n\n"
            "Expect 403 or 404 for both. A 200 for either means the directory is served."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-527", "CWE-200"),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=90,
        fix_difficulty="moderate",
    ),
    _article(
        "FIL-007",
        "KB-FIL-007",
        "Composer Dependency Manifests Readable Over HTTP",
        summary=(
            "composer.json or composer.lock is downloadable, disclosing the PHP dependency "
            "tree and, in the lock file, every exact version."
        ),
        technical_explanation=(
            "Composer writes both files into the project root, which on many deployments "
            "is also the document root. Neither contains a credential; both remove work an "
            "attacker would otherwise have to do.\n\n"
            "`composer.json` lists constraints, which tells an attacker what the "
            "application uses.\n\n"
            "`composer.lock` is the more useful of the two. It lists the EXACT resolved "
            "version of every direct and transitive dependency, so matching the site "
            "against published advisories becomes a lookup rather than an investigation. "
            "There is no probing, no error messages to interpret, and no rate limit to "
            "respect.\n\n"
            "The lock file also frequently names private repositories, which discloses "
            "internal infrastructure alongside the versions."
        ),
        common_causes=(
            "A document root set to the project directory rather than to `public/`. The "
            "default for several PHP frameworks when deployed by hand."
        ),
        business_risk=(
            "Removes the reconnaissance step from a dependency-based attack. Private "
            "repository URLs disclose internal infrastructure."
        ),
        security_risk="Exact dependency versions disclosed, enabling precise advisory matching.",
        remediation=(
            "1. Set the document root to the public subdirectory. This is the real fix and "
            "it also removes several other exposures at once:\n\n"
            "       root /var/www/example.com/public;\n\n"
            "2. If that is not possible, refuse the files:\n\n"
            "   nginx:\n"
            "       location ~ ^/composer\\.(json|lock)$ { deny all; return 404; }\n\n"
            "   Apache:\n"
            '       <FilesMatch "^composer\\.(json|lock)$">\n'
            "           Require all denied\n"
            "       </FilesMatch>\n\n"
            "3. Review the disclosed versions against advisories yourself. The file told an "
            "attacker what you are running; it told you the same thing:\n\n"
            "       composer audit"
        ),
        best_practices=(
            "Run `composer audit` in continuous integration so an advisory affecting a "
            "pinned version fails a build rather than waiting to be found."
        ),
        verification_steps=(
            "curl -sI https://example.com/composer.json\n"
            "curl -sI https://example.com/composer.lock\n\n"
            "Expect 403 or 404 for both."
        ),
        owasp=("A05:2021", "A06:2021"),
        cwe=("CWE-200",),
        external=("https://getcomposer.org/doc/03-cli.md#audit",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "FIL-008",
        "KB-FIL-008",
        "JavaScript Package Manifest Readable Over HTTP",
        summary=(
            "package.json, package-lock.json or yarn.lock is downloadable, disclosing the "
            "build toolchain and sometimes internal registries or hostnames."
        ),
        technical_explanation=(
            "This is the lowest-severity file exposure in the pack, and it is worth being "
            "clear about why rather than overstating it.\n\n"
            "A PHP `composer.lock` describes software running on the server. A JavaScript "
            "`package.json` usually describes the BUILD: its dependencies ran on a "
            "developer's machine or in CI, and what was deployed is bundled output. The "
            "disclosure is about the toolchain rather than the running attack surface.\n\n"
            "The part worth more than the dependency list is `scripts`. Build and deploy "
            "scripts routinely contain deployment commands, internal registry URLs, "
            "staging hostnames, and occasionally a token passed on a command line. A "
            "private registry reference discloses internal infrastructure, which is a "
            "different and larger matter than a list of packages.\n\n"
            "For a site whose front end is genuinely served from these dependencies — a "
            "Next.js or Nuxt application — the version disclosure is more relevant, because "
            "those versions are running."
        ),
        common_causes=(
            "A build directory deployed wholesale instead of only its output, or a document "
            "root set to the project directory."
        ),
        business_risk=(
            "Low in itself. Meaningful where the file names internal hosts or private registries."
        ),
        security_risk=(
            "Toolchain disclosure; internal hostname disclosure where scripts or registry "
            "settings name them."
        ),
        remediation=(
            "1. Deploy build OUTPUT, not the project. The manifests should not be on the "
            "web server at all.\n\n"
            "2. If they must be present, refuse them:\n\n"
            "   nginx:\n"
            "       location ~ ^/(package(-lock)?\\.json|yarn\\.lock)$ {\n"
            "           deny all; return 404;\n"
            "       }\n\n"
            "3. IF THE MANIFEST NAMED A PRIVATE REGISTRY OR AN INTERNAL HOST, that is the "
            "finding to act on rather than the file. Check whether any token appears in a "
            "script or an `.npmrc` alongside it, and rotate it if so.\n\n"
            "4. Review your own dependencies while you are here:\n\n"
            "       npm audit"
        ),
        best_practices=(
            "Keep credentials out of `package.json` scripts entirely — pass them as "
            "environment variables in CI. A script is a file that gets copied around, and "
            "this finding is one of the ways that becomes visible."
        ),
        verification_steps=(
            "curl -sI https://example.com/package.json\n"
            "curl -sI https://example.com/package-lock.json\n"
            "curl -sI https://example.com/yarn.lock\n\n"
            "Expect 403 or 404 for each."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://docs.npmjs.com/cli/commands/npm-audit",),
        estimated_fix_minutes=30,
        fix_difficulty="easy",
    ),
    _article(
        "SRV-002",
        "KB-SRV-002",
        "TRACE or TRACK Method Advertised",
        summary=(
            "The server advertises TRACE, TRACK or DEBUG among its allowed methods. "
            "These are debugging facilities with no place in production."
        ),
        technical_explanation=(
            "TRACE echoes the request back to the client, headers included. Cross-Site "
            "Tracing used that echo to read cookies marked HttpOnly: the flag stops "
            "script reading a cookie from the document, but TRACE put the cookie in a "
            "response BODY, which script could read.\n\n"
            "Every current browser blocks TRACE outright, which is why this is not the "
            "immediate threat it was in 2003. Two things keep it worth fixing. A proxy "
            "or a non-browser client in the request path is not bound by that block, and "
            "an enabled TRACE handler is a debugging surface nobody is maintaining.\n\n"
            "TRACK is the IIS equivalent with the same echo behaviour. DEBUG is worse "
            "than either: in some ASP.NET configurations it permits attaching a debugger "
            "to the running application, which is code execution rather than disclosure.\n\n"
            "INSPECTWP DETECTS THIS BY READING THE Allow HEADER, NEVER BY SENDING TRACE. "
            "That means a server which supports the method without advertising it is not "
            "detected. The trade is deliberate — issuing the request would be intrusive "
            "testing against your server — and it means a clean result here is not proof "
            "the method is disabled. Verify with the command below."
        ),
        common_causes=(
            "TRACE is enabled by default in older Apache builds and in some IIS "
            "installations. It is rarely switched on deliberately."
        ),
        business_risk=(
            "A debugging facility reachable from the internet. Commonly raised in "
            "penetration tests and in PCI DSS assessments, where an enabled TRACE method "
            "is a named finding."
        ),
        security_risk=(
            "Request echo supporting Cross-Site Tracing where a non-browser client is in "
            "the path. With DEBUG, potential code execution."
        ),
        remediation=(
            "Apache — in the main configuration, not .htaccess:\n\n"
            "    TraceEnable Off\n\n"
            "nginx does not implement TRACE, so nothing is needed unless a proxied "
            "backend accepts it. To be certain:\n\n"
            "    if ($request_method !~ ^(GET|HEAD|POST|OPTIONS)$) { return 405; }\n\n"
            "IIS — block the verbs with request filtering:\n\n"
            "    <security><requestFiltering><verbs>\n"
            '        <add verb="TRACE" allowed="false" />\n'
            '        <add verb="TRACK" allowed="false" />\n'
            '        <add verb="DEBUG" allowed="false" />\n'
            "    </verbs></requestFiltering></security>\n\n"
            "IF DEBUG WAS ADVERTISED, TREAT IT AS URGENT and check whether the "
            "application is running in a debug configuration at all — the method being "
            "reachable usually means it is."
        ),
        best_practices=(
            "Restrict methods to the ones the application uses, at the edge as well as at "
            "the origin. A method blocked only at the origin returns if a proxy is added "
            "in front later."
        ),
        verification_steps=(
            "curl -sI -X OPTIONS https://example.com | grep -i '^allow:'\n\n"
            "The Allow header must not name TRACE, TRACK or DEBUG. Then confirm the method "
            "is actually refused rather than merely unadvertised:\n\n"
            "    curl -si -X TRACE https://example.com | head -1\n\n"
            "Expect 405 or 501. This is a request InspectWP will not make on your behalf."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16", "CWE-489"),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "SRV-003",
        "KB-SRV-003",
        "OPTIONS Response Advertises Write Methods or WebDAV",
        summary=(
            "The server's OPTIONS response names state-changing methods, or advertises "
            "WebDAV, on a path that serves web pages."
        ),
        technical_explanation=(
            "OPTIONS is a documented part of HTTP and CORS preflight requires it, so a "
            "server answering it is doing its job. This finding is about what the answer "
            "CONTAINS.\n\n"
            "PUT, DELETE and PATCH advertised at the document root mean those handlers are "
            "enabled and reachable. Before WebDAV was usually disabled, PUT at the web "
            "root was a direct file-upload route to code execution.\n\n"
            "IT DOES NOT PROVE WRITES SUCCEED. Authorisation may still refuse them, and "
            "InspectWP will not test that — testing it means attempting a write against "
            "your server. What it proves is that the methods are enabled, which is worth "
            "knowing and worth removing if the application does not use them.\n\n"
            "A DAV or MS-Author-Via header means WebDAV is configured. On a site serving "
            "web pages that is almost always unintended, usually left from a publishing "
            "workflow nobody uses any more."
        ),
        common_causes=(
            "WebDAV enabled during setup for file publishing and never disabled; or an "
            "application framework registering every method on every route by default."
        ),
        business_risk=(
            "An enabled write surface on a public path. Whether it is reachable depends on "
            "authorisation you should verify rather than assume."
        ),
        security_risk=(
            "Potential unauthorised file modification if authorisation is missing or "
            "misconfigured; reconnaissance value regardless."
        ),
        remediation=(
            "1. Establish whether the application uses these methods. Most WordPress sites "
            "need only GET, HEAD and POST.\n\n"
            "2. Disable WebDAV if it is not in use:\n\n"
            "   Apache:  a2dismod dav dav_fs && systemctl restart apache2\n"
            "   IIS:     remove the WebDAV Publishing role feature\n\n"
            "3. Restrict methods at the server:\n\n"
            "   nginx:\n"
            "       if ($request_method !~ ^(GET|HEAD|POST|OPTIONS)$) { return 405; }\n\n"
            "   Apache:\n"
            "       <LimitExcept GET HEAD POST OPTIONS>\n"
            "           Require all denied\n"
            "       </LimitExcept>\n\n"
            "4. VERIFY AUTHORISATION SEPARATELY. Restricting the advertised list is the "
            "quick fix; confirming that a PUT would have been refused anyway is the one "
            "that matters, and it needs a test InspectWP does not perform."
        ),
        best_practices=(
            "Allowlist methods per route rather than globally where the application has an "
            "API — a blanket restriction breaks a REST endpoint that legitimately needs "
            "PUT or DELETE."
        ),
        verification_steps=(
            "curl -sI -X OPTIONS https://example.com | grep -iE '^(allow|dav|ms-author-via):'\n\n"
            "Expect GET, HEAD, POST, OPTIONS and no DAV headers."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-004",
        "KB-SRV-004",
        "Directory Listing Returned Instead of a Document",
        summary=(
            "A directory on the site returns a server-generated list of its files instead "
            "of a document or a refusal."
        ),
        technical_explanation=(
            "When a directory has no index document, a server configured with autoindex "
            "generates one: a list of every file it contains, with sizes and timestamps.\n\n"
            "The listing is not itself a vulnerability. It is a map. It reveals filenames "
            "nobody linked — an editor's backup, an exported spreadsheet, a developer's "
            "note, a PDF that was uploaded to a draft and never published. It turns "
            "'guess what is in this directory' into 'read the list', which is the "
            "difference between an attacker needing luck and needing a browser.\n\n"
            "On a WordPress uploads directory the exposure is usually documents rather "
            "than code: media attached to unpublished posts is still on disk and still "
            "served, because WordPress does not gate the uploads directory by post "
            "status.\n\n"
            "HOW INSPECTWP FOUND THE DIRECTORY. Only paths your own site referenced are "
            "requested — a directory containing an image the page loaded, or a path named "
            "in robots.txt. No directory name is ever guessed, so this finding always "
            "concerns a path that is already discoverable from your published output."
        ),
        common_causes=(
            "Apache ships with `Options Indexes` enabled in several distributions. nginx "
            "does not, so an nginx site with this finding has autoindex switched on "
            "deliberately somewhere."
        ),
        business_risk=(
            "Unpublished and internal documents become discoverable. Under GDPR, personal "
            "data in an indexable uploads directory is a disclosure."
        ),
        security_risk=(
            "Information disclosure, and a map of filenames that supports targeted "
            "requests for files that were never linked."
        ),
        remediation=(
            "Apache — remove Indexes from the Options for the directory, or globally:\n\n"
            "    <Directory /var/www/html>\n"
            "        Options -Indexes\n"
            "    </Directory>\n\n"
            "In .htaccess, if that is all you control:\n\n"
            "    Options -Indexes\n\n"
            "nginx — find and remove the autoindex directive:\n\n"
            "    autoindex off;\n\n"
            "IIS — disable Directory Browsing for the site in the management console.\n\n"
            "THEN REVIEW WHAT WAS LISTED. Turning off the listing stops new visitors "
            "browsing it; it does not un-disclose anything already indexed by a search "
            "engine or retrieved. Check what the directory contains and move anything "
            "that should not be public."
        ),
        best_practices=(
            "Place an empty index.html in directories that must remain browsable to the "
            "application, as defence in depth against a configuration change. Keep uploads "
            "and backups in separate trees so a single Options change cannot expose both."
        ),
        verification_steps=(
            "curl -s https://example.com/wp-content/uploads/ | head -20\n\n"
            "Expect 403, 404, or a page — not a list of files. Search for the directory in "
            "a search engine as well, using a site: query, to see whether the listing was "
            "already indexed."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-548", "CWE-200"),
        external=("https://owasp.org/www-community/attacks/Forced_browsing",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "SRV-005",
        "KB-SRV-005",
        "Apache Default Page Served",
        summary=("The hostname returns Apache's stock default document rather than a site."),
        technical_explanation=(
            "Every Apache distribution ships a default document in the web root — "
            "'It works!' on Debian and Ubuntu, a 'Test Page' on RHEL. Seeing it means the "
            "virtual host answering this hostname is not the site anybody configured.\n\n"
            "Three things follow, and the second is the one that matters most.\n\n"
            "The host is unmanaged, so nothing on it is being patched deliberately. The "
            "default document root is exposed, and Apache's default configuration enables "
            "`Options Indexes` on it in several distributions — so the directory may be "
            "browsable as well. And the page itself names the distribution and the "
            "configuration file layout, which is a free fingerprint.\n\n"
            "It is frequently a symptom rather than the problem: a DNS record pointing at "
            "a decommissioned server, a certificate installed on the wrong virtual host, "
            "or a subdomain nobody removed. Those are worth resolving because a hostname "
            "that reaches a server you are not managing is a hostname somebody else may "
            "eventually control."
        ),
        common_causes=(
            "A DNS record left pointing at a server after a migration; a virtual host "
            "whose ServerName does not match the hostname being requested; or a newly "
            "provisioned server not yet configured."
        ),
        business_risk=(
            "A hostname under your brand serving a vendor's test page. Where the record "
            "points at infrastructure you no longer control, it is a subdomain-takeover "
            "risk."
        ),
        security_risk=(
            "Indicates an unmanaged host. Fingerprints the distribution, and the default "
            "document root is often browsable."
        ),
        remediation=(
            "1. Establish what this hostname should serve. If nothing, remove the DNS "
            "record — that is the fix, and it also closes the takeover risk.\n\n"
            "2. If it should serve a site, correct the virtual host:\n\n"
            "       <VirtualHost *:443>\n"
            "           ServerName example.com\n"
            "           DocumentRoot /var/www/example.com/public\n"
            "       </VirtualHost>\n\n"
            "3. Remove the default document and disable the default site:\n\n"
            "       a2dissite 000-default && systemctl reload apache2\n\n"
            "4. Configure a catch-all virtual host that returns 404 for unmatched "
            "hostnames, so a future misconfiguration produces nothing rather than a "
            "default page."
        ),
        best_practices=(
            "Make the first virtual host a deliberate catch-all that serves nothing. "
            "Apache uses the first matching host for unmatched requests, so whichever "
            "site happens to be first otherwise becomes the default by accident."
        ),
        verification_steps=(
            "curl -s https://example.com | head -20\n\n"
            "Expect your own content. Also confirm the document root is not browsable:\n\n"
            "    curl -sI https://example.com/icons/"
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1188", "CWE-200"),
        external=("https://httpd.apache.org/docs/current/vhosts/",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-006",
        "KB-SRV-006",
        "Nginx Default Page Served",
        summary=(
            "The hostname returns nginx's stock 'Welcome to nginx!' document rather than a site."
        ),
        technical_explanation=(
            "This is a stronger signal than Apache's equivalent, and the reason is worth "
            "understanding.\n\n"
            "nginx serves its default site for any hostname that matches no server_name "
            "directive. So finding this page usually means the requested hostname is not "
            "configured on this server at all — not merely that the site is unmanaged, but "
            "that nginx does not know about it.\n\n"
            "That points directly at the cause: either the DNS record is pointing "
            "somewhere it should not, or a server block is missing or has the wrong "
            "server_name. Both are configuration errors with a clear fix.\n\n"
            "The security consequence is the same as any default page. The hostname is "
            "under your brand, it serves a vendor page, and if the record points at "
            "infrastructure you no longer control it is a subdomain-takeover risk."
        ),
        common_causes=(
            "A server block whose server_name does not include this hostname; a wildcard "
            "DNS record catching names nobody configured; or a default_server block left "
            "from the distribution package."
        ),
        business_risk=(
            "A brand hostname serving a vendor page. Where the record points at "
            "infrastructure you no longer control, a takeover risk."
        ),
        security_risk="Indicates an unconfigured hostname. Fingerprints the server.",
        remediation=(
            "1. Establish what this hostname should serve. If nothing, remove the DNS "
            "record.\n\n"
            "2. Add or correct the server block:\n\n"
            "       server {\n"
            "           listen 443 ssl;\n"
            "           server_name example.com www.example.com;\n"
            "           root /var/www/example.com/public;\n"
            "       }\n\n"
            "3. Replace the default site with an explicit catch-all that serves nothing:\n\n"
            "       server {\n"
            "           listen 443 ssl default_server;\n"
            "           server_name _;\n"
            "           return 404;\n"
            "       }\n\n"
            "   And remove the packaged default:\n\n"
            "       rm /etc/nginx/sites-enabled/default"
        ),
        best_practices=(
            "Always define an explicit default_server that returns 404. Without one, "
            "whichever server block loads first becomes the default, which makes the "
            "behaviour depend on filename ordering."
        ),
        verification_steps=(
            "curl -s https://example.com | head -20\n\n"
            "Expect your own content. Then confirm an unconfigured name returns 404:\n\n"
            "    curl -sI -H 'Host: not-configured.example.com' https://example.com"
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1188", "CWE-200"),
        external=("https://nginx.org/en/docs/http/server_names.html",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-007",
        "KB-SRV-007",
        "IIS Default Page Served",
        summary=("The hostname returns IIS's stock default document rather than a site."),
        technical_explanation=(
            "IIS ships a default document referencing `iisstart.png`. Seeing it means the "
            "request reached the Default Web Site binding rather than the intended one.\n\n"
            "On IIS this most often comes from host-header bindings: a site bound to an IP "
            "and port without a host header catches every request for that address, "
            "including hostnames meant for other sites. The Default Web Site is bound that "
            "way out of the box.\n\n"
            "The consequences are those of any default page — an unmanaged host, a "
            "fingerprint, and a brand hostname serving a vendor document — with the "
            "addition that on IIS the default site's physical path is "
            "`C:\\inetpub\\wwwroot`, which is a well-known location an attacker will try "
            "next."
        ),
        common_causes=(
            "A site binding without a host header; the Default Web Site left running; or "
            "a DNS record pointing at the server before the site was created."
        ),
        business_risk=(
            "A brand hostname serving a vendor page, and an indication that the server's "
            "bindings are not deliberate."
        ),
        security_risk="Indicates an unmanaged binding. Fingerprints the server and its layout.",
        remediation=(
            "1. Establish what this hostname should serve. If nothing, remove the DNS "
            "record.\n\n"
            "2. Give every site an explicit host-header binding in IIS Manager, so no site "
            "catches requests for names it does not own.\n\n"
            "3. Stop the Default Web Site:\n\n"
            "       Stop-Website -Name 'Default Web Site'\n\n"
            "4. Remove or replace the default document in C:\\inetpub\\wwwroot."
        ),
        best_practices=(
            "Bind every site to a specific host header. A binding without one is the IIS "
            "equivalent of a catch-all, and it produces this finding the first time a new "
            "DNS record appears."
        ),
        verification_steps=(
            "curl -s https://example.com | head -20\n\n"
            "Expect your own content, and no reference to iisstart.png."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1188", "CWE-200"),
        external=("https://learn.microsoft.com/en-us/iis/",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-008",
        "KB-SRV-008",
        "Default Server Error Page Returned",
        summary=(
            "A request for a path that does not exist returns the server's stock error "
            "document rather than a custom one. On Apache the stock page also publishes "
            "the server version."
        ),
        technical_explanation=(
            "A default error page is three lines of vendor text. It contains no stack "
            "trace, no file path and no diagnostic detail — which is what separates this "
            "from a verbose error page, reported separately as KB-INF-008.\n\n"
            "Two things make it worth fixing.\n\n"
            "It names the server, and on Apache it names the version: the default 404 "
            "includes `<address>Apache/2.4.41 (Ubuntu) Server at example.com Port 80"
            "</address>`. That is a banner disclosure on a path nobody thinks to check, "
            "and `ServerTokens Prod` does not remove it from every distribution's error "
            "document — several ship an ErrorDocument that prints it regardless.\n\n"
            "It also confirms no custom error handling exists. That matters for what "
            "happens NEXT: when the application does fail, whatever the framework produces "
            "will be shown to visitors, because nothing is configured to intercept it."
        ),
        common_causes=(
            "No ErrorDocument or error_page directive configured. It is the default state "
            "on every server and requires an explicit act to change."
        ),
        business_risk=(
            "Visitors see a vendor error page rather than your site, which affects trust. "
            "The version disclosure is commonly raised in assessments."
        ),
        security_risk=(
            "Server product and often version disclosure, on a path that is easy to reach "
            "and easy to forget."
        ),
        remediation=(
            "Apache:\n\n"
            "    ErrorDocument 404 /errors/404.html\n"
            "    ErrorDocument 500 /errors/500.html\n"
            "    ServerSignature Off\n"
            "    ServerTokens Prod\n\n"
            "nginx:\n\n"
            "    error_page 404 /errors/404.html;\n"
            "    error_page 500 502 503 504 /errors/500.html;\n"
            "    server_tokens off;\n\n"
            "IIS — set a custom error page per status code in the site's Error Pages "
            "feature, with Detailed errors disabled for remote requests.\n\n"
            "MAKE THE ERROR PAGE STATIC. An error page that runs application code can "
            "fail for the same reason the original request did, and the fallback is the "
            "vendor page you were replacing."
        ),
        best_practices=(
            "Cover 500 as well as 404. A 500 error page is the one that matters most, "
            "because it is the one that appears when something is actually wrong — and it "
            "is the one most often left unconfigured because it is harder to trigger while "
            "testing."
        ),
        verification_steps=(
            "curl -s https://example.com/no-such-path | head -20\n\n"
            "Expect your own error page, with no server name and no version. Check the "
            "response for an <address> or <center> element specifically — that is where a "
            "default page publishes the version."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200", "CWE-1188"),
        external=("https://owasp.org/www-community/Improper_Error_Handling",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-009",
        "KB-SRV-009",
        "Plaintext HTTP Serves Content Instead of Redirecting",
        summary=(
            "The site works over HTTPS, and the same host over http:// serves the page "
            "rather than redirecting to it."
        ),
        technical_explanation=(
            "HSTS only protects a browser that has already seen the header. Every first "
            "visit, every stale bookmark, every typed hostname and every emailed http:// "
            "link makes one request in the clear before any protection applies.\n\n"
            "If the plaintext version redirects, that request is a 301 with no content and "
            "no cookie — the exposure is one round trip of the URL. If it SERVES THE PAGE, "
            "the request completes: the HTML goes out unencrypted, the session cookie goes "
            "with it, and an attacker on the network path can rewrite the response before "
            "the user ever reaches HTTPS.\n\n"
            "The difference is not subtle. A redirect limits the exposure to a URL; serving "
            "content removes the limit entirely.\n\n"
            "This is a separate finding from having no HTTPS at all, which is KB-SSL-001 "
            "and more serious. Here TLS works — it is simply not enforced."
        ),
        common_causes=(
            "A virtual host or server block listening on port 80 that was configured "
            "before the certificate was installed and never changed to a redirect. Also "
            "common after a migration, where the new server's port-80 block was copied from "
            "the old one."
        ),
        business_risk=(
            "Session cookies and submitted data readable on untrusted networks. Search "
            "engines may index the plaintext URLs, producing insecure links that outlive "
            "any later fix."
        ),
        security_risk=(
            "Cleartext transmission of the page and any cookie on it; response injection "
            "by a network-positioned attacker."
        ),
        remediation=(
            "nginx — replace the port-80 server block's content with a redirect:\n\n"
            "    server {\n"
            "        listen 80;\n"
            "        server_name example.com www.example.com;\n"
            "        return 301 https://$host$request_uri;\n"
            "    }\n\n"
            "Apache:\n\n"
            "    <VirtualHost *:80>\n"
            "        ServerName example.com\n"
            "        Redirect permanent / https://example.com/\n"
            "    </VirtualHost>\n\n"
            "USE 301 OR 308, NOT 302. A permanent redirect is cached by the browser, so a "
            "returning visitor does not make the plaintext request at all.\n\n"
            "THEN ADD HSTS, so the browser stops making the request even once "
            "(see KB-HDR-001). The redirect and the header are complementary: the redirect "
            "handles the first visit, HSTS handles every one after it.\n\n"
            "Update your WordPress site URLs as well, or the redirect will fire on every "
            "asset and slow the site measurably:\n\n"
            "    Settings > General > WordPress Address / Site Address"
        ),
        best_practices=(
            "Redirect at the edge if you use a CDN, so the plaintext request never reaches "
            "the origin. Check for hardcoded http:// links in content afterwards — a "
            "redirect masks them rather than fixing them."
        ),
        verification_steps=(
            "curl -sI http://example.com | head -3\n\n"
            "Expect 301 or 308 with a Location header pointing at https://. A 200 means the "
            "plaintext version is still serving content."
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-319",),
        external=("https://datatracker.ietf.org/doc/html/rfc7231#section-6.4.2",),
        estimated_fix_minutes=30,
        fix_difficulty="easy",
    ),
    _article(
        "SRV-010",
        "KB-SRV-010",
        "The Same Site Is Served Independently Over HTTP and HTTPS",
        summary=(
            "Both schemes return the same document, neither redirecting to the other. There "
            "are two live copies of the site with two configurations to maintain."
        ),
        technical_explanation=(
            "This is a step beyond a missing redirect. The plaintext version is not a "
            "leftover listener — it is a working copy of the site, and it has its own "
            "configuration.\n\n"
            "In practice the plaintext copy is the one that stops receiving the security "
            "headers, because whoever configured HSTS, CSP and the rest configured them on "
            "the HTTPS virtual host. This finding lists exactly which headers are present "
            "on HTTPS and absent on plaintext, and that list is the concrete consequence: "
            "a visitor arriving over http:// receives none of them.\n\n"
            "Two further problems follow from duplication. Cookie scope differs, so a "
            "cookie set without the Secure attribute on the plaintext copy travels to both. "
            "And search engines can index the plaintext URLs, producing insecure inbound "
            "links that persist long after the configuration is fixed.\n\n"
            "The fix is the same as for a missing redirect, which is why the two findings "
            "usually resolve together."
        ),
        common_causes=(
            "A port-80 virtual host that duplicates the port-443 one — frequently created "
            "by a hosting control panel, which writes both blocks when a certificate is "
            "added and does not remove the first."
        ),
        business_risk=(
            "Two configurations to keep in step, and the plaintext one silently lacks the "
            "protections. Duplicate indexed URLs also split search ranking."
        ),
        security_risk=(
            "Plaintext transmission, and a version of the site without its security headers."
        ),
        remediation=(
            "1. Replace the plaintext virtual host with a redirect. See KB-SRV-009 for the "
            "configuration — one change resolves both findings.\n\n"
            "2. Confirm your security headers are set in a place BOTH schemes would inherit "
            "if the plaintext copy ever returns. Defining them once, in the server-wide "
            "configuration rather than per virtual host, is what stops this recurring.\n\n"
            "3. Add HSTS afterwards (KB-HDR-001).\n\n"
            "4. Check for indexed plaintext URLs with a `site:` query and submit the "
            "canonical HTTPS versions if a search engine has both."
        ),
        best_practices=(
            "Set security headers at the server or edge level, not per virtual host. A "
            "per-host definition is why the plaintext copy lacks them, and it will be why "
            "the next host lacks them too."
        ),
        verification_steps=(
            "curl -sI http://example.com | head -3\n"
            "curl -sI https://example.com | head -3\n\n"
            "The plaintext request must return a redirect. Compare the full header blocks "
            "as well — they should not differ."
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-319", "CWE-1188"),
        external=("https://owasp.org/www-project-secure-headers/",),
        estimated_fix_minutes=30,
        fix_difficulty="easy",
    ),
    _article(
        "SRV-011",
        "KB-SRV-011",
        "Redirect Chain Downgrades, Loops, or Runs Long",
        summary=(
            "The homepage's redirect chain either drops from HTTPS to HTTP, fails to "
            "terminate, or takes three or more hops to arrive."
        ),
        technical_explanation=(
            "The three cases are different problems and are reported at different "
            "severities.\n\n"
            "A SCHEME DOWNGRADE is the serious one. A chain that goes https:// -> http:// "
            "moves an already-encrypted session to cleartext, and the browser follows it "
            "without warning. Whatever happens afterwards, the request in between was in "
            "the clear. It is almost always an artefact: a canonical redirect written with "
            "a hardcoded http:// prefix that nobody updated after the certificate was "
            "installed.\n\n"
            "A LOOP, or a chain that hits the hop ceiling, means visitors reach nothing at "
            "all. It is usually two rules disagreeing — a www-to-apex redirect in the "
            "server configuration and an apex-to-www one in the application.\n\n"
            "A LONG CHAIN is a performance and maintainability matter rather than a "
            "security one. Each hop is a round trip, and each is a place a mistake can be "
            "made. It is reported at Low for that reason and no higher.\n\n"
            "If InspectWP reported that IT stopped at a cross-domain hop, that is a limit "
            "of the scanner and not a defect in your site — the finding says so and is "
            "informational."
        ),
        common_causes=(
            "A hardcoded scheme in a redirect rule; overlapping rules in the server "
            "configuration and the application; or a chain accumulated over several "
            "migrations where each step added a rule and removed none."
        ),
        business_risk=(
            "A downgrade exposes the session. A loop makes the site unreachable. A long "
            "chain costs measurable page-load time on every visit."
        ),
        security_risk=(
            "For the downgrade case, cleartext transmission of a session that was already "
            "encrypted."
        ),
        remediation=(
            "1. FIX ANY DOWNGRADE FIRST. Find the rule with a hardcoded http:// and change "
            "it, or make it scheme-relative:\n\n"
            "       nginx:   return 301 https://$host$request_uri;\n"
            "       Apache:  Redirect permanent / https://example.com/\n\n"
            "2. Collapse the chain to a single hop. Decide on one canonical form — apex or "
            "www, with or without a trailing slash — and redirect straight to it:\n\n"
            "       http://example.com      -> https://www.example.com/  (one hop)\n"
            "       http://www.example.com  -> https://www.example.com/  (one hop)\n\n"
            "   rather than chaining scheme and host changes separately.\n\n"
            "3. For a loop, look for the same redirect defined in two places. A WordPress "
            "site typically has candidates in the server configuration, in .htaccess, and "
            "in the Site Address setting.\n\n"
            "4. Add HSTS once the chain is correct (KB-HDR-001), so the plaintext hop stops "
            "happening at all."
        ),
        best_practices=(
            "Define redirects in one layer only. A rule in the server configuration and "
            "another in the application is how loops and long chains happen, and it is "
            "difficult to reason about after the fact."
        ),
        verification_steps=(
            "curl -sIL https://example.com | grep -iE '^(HTTP/|location:)'\n\n"
            "Expect at most one redirect, and every Location on https://."
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-601", "CWE-319"),
        external=("https://datatracker.ietf.org/doc/html/rfc7231#section-6.4",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-012",
        "KB-SRV-012",
        "Cache-Control Permits Shared Caching of a Response That Sets a Cookie",
        summary=(
            "The response is marked publicly cacheable and also issues a cookie, so a "
            "shared cache may store it and serve one visitor's cookie to another."
        ),
        technical_explanation=(
            "A shared cache — a CDN, a corporate proxy, an ISP transparent cache — stores a "
            "response marked `Cache-Control: public` and serves it to other users. That is "
            "the point of the directive and it is correct for static content.\n\n"
            "It becomes a problem when the stored response also carried a Set-Cookie "
            "header. The cache may serve that response, cookie included, to the next person "
            "who requests the same URL — handing them a session that belongs to somebody "
            "else. Well-behaved caches strip Set-Cookie or refuse to store such responses, "
            "but not all do, and the behaviour depends on caches you do not control.\n\n"
            "The combination is the finding; neither header alone is. `public` on a static "
            "marketing page is correct and desirable. A cookie on a `private` response is "
            "correct too. It is specifically `public` plus Set-Cookie that should not "
            "occur.\n\n"
            "This is a recurring real failure on WordPress: a caching plugin marks "
            "everything `public` for performance, the login or comment flow issues a "
            "session cookie, and the two meet at the CDN."
        ),
        common_causes=(
            "A caching plugin or CDN rule applying `public` site-wide without excluding "
            "responses that set cookies, or without excluding logged-in traffic."
        ),
        business_risk=(
            "Session sharing between visitors, which is an account-takeover path and a "
            "reportable data incident if it occurs."
        ),
        security_risk=(
            "Cross-user session disclosure through a shared cache. Exploitation depends on "
            "a cache in the path that stores the cookie, which InspectWP cannot observe."
        ),
        remediation=(
            "1. Never send `public` with Set-Cookie. Use `private` when a response carries "
            "a cookie, and `no-store` for anything genuinely per-user:\n\n"
            "       Cache-Control: private, no-cache, must-revalidate\n\n"
            "2. In nginx, exclude cookie-bearing responses from the cache:\n\n"
            "       proxy_no_cache $http_cookie;\n"
            "       proxy_cache_bypass $http_cookie;\n\n"
            "3. WordPress — configure your caching plugin to bypass the cache for "
            "logged-in users and for any request carrying a `wordpress_logged_in_` cookie. "
            "Most plugins have this setting; some do not enable it by default.\n\n"
            "4. If a CDN is in front, confirm it is not overriding your directives. Several "
            "will cache a `private` response unless told otherwise."
        ),
        best_practices=(
            "Set caching directives per response type rather than site-wide. Static assets "
            "want `public, max-age=31536000, immutable`; anything that can carry a session "
            "wants `private` at most."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -iE '^(cache-control|set-cookie|age|x-cache):'\n\n"
            "A response with Set-Cookie must not also say `public`. If you use a CDN, check "
            "its cache-status header on a logged-in request too."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-524", "CWE-525"),
        external=("https://datatracker.ietf.org/doc/html/rfc9111#section-5.2",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "SRV-013",
        "KB-SRV-013",
        "Compression Enabled on a Response Carrying a Session Cookie",
        summary=(
            "The response is compressed and also issues a session cookie. This is the "
            "precondition for a compression side channel — and disabling compression is "
            "usually the wrong response."
        ),
        technical_explanation=(
            "BREACH and CRIME exploit the fact that compression makes a response smaller "
            "when it contains repeated text. An attacker who can inject a guess into a page "
            "that also contains a secret can measure the compressed size and learn whether "
            "the guess matched, one character at a time.\n\n"
            "IT REQUIRES FOUR THINGS, and InspectWP can observe exactly one of them "
            "passively:\n\n"
            "  1. compression enabled                          — observed\n"
            "  2. a secret reflected in the response body       — not observed\n"
            "  3. attacker-controlled input reflected alongside — not observed\n"
            "  4. response sizes observable across many requests — not observed\n\n"
            "This finding reports the first and says plainly that the other three were not "
            "checked. It is Low for that reason. A tool that reported High on a quarter of "
            "the preconditions would be asserting a vulnerability it cannot see.\n\n"
            "DISABLING COMPRESSION IS USUALLY THE WRONG FIX. It costs every visitor "
            "bandwidth and page-load time to mitigate an attack that needs thousands of "
            "requests and a specific reflection pattern. The effective mitigations address "
            "the secret rather than the transport."
        ),
        common_causes=(
            "Compression enabled site-wide, which is the correct default. This finding is "
            "not usually a mistake — it is a condition worth being aware of."
        ),
        business_risk=(
            "Low. Extracting a token this way requires sustained access and a specific "
            "reflection pattern, and is rare in practice outside research settings."
        ),
        security_risk=(
            "A compression side channel MAY allow extraction of a reflected secret, if the "
            "three unobserved preconditions also hold."
        ),
        remediation=(
            "ADDRESS THE SECRET, NOT THE COMPRESSION.\n\n"
            "1. Use a per-request CSRF token rather than a per-session one. A token that "
            "changes on every response cannot be extracted a character at a time, because "
            "each guess is measured against a different secret.\n\n"
            "2. Do not reflect user input into a page that also contains a token. That "
            "reflection is precondition 3, and it is the one under your control.\n\n"
            "3. Add length masking if your framework supports it — a random amount of "
            "padding per response defeats the size measurement.\n\n"
            "4. ONLY IF the page genuinely reflects both a secret and user input and you "
            "cannot change either, disable compression for that specific route:\n\n"
            "       nginx:  gzip off;   (inside the location block, not globally)\n\n"
            "DO NOT DISABLE COMPRESSION SITE-WIDE for this. The bandwidth and latency cost "
            "to every visitor outweighs the risk on almost every site."
        ),
        best_practices=(
            "Keep compression on. Rotate CSRF tokens per request. Treat this finding as "
            "context for a design decision rather than as a defect to remove."
        ),
        verification_steps=(
            "curl -sI -H 'Accept-Encoding: gzip' https://example.com | "
            "grep -iE '^(content-encoding|set-cookie):'\n\n"
            "Then check whether the page reflects any query parameter into its body "
            "alongside a token. If it does not, precondition 3 does not hold and this "
            "finding needs no action."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-310",),
        external=("https://www.breachattack.com/",),
        estimated_fix_minutes=60,
        fix_difficulty="hard",
    ),
    _article(
        "SRV-014",
        "KB-SRV-014",
        "Content-Type Does Not Match the Response Body",
        summary=(
            "An HTML document is served with a Content-Type that says otherwise, or with "
            "none at all. Where X-Content-Type-Options is also absent, the page is relying "
            "on browser sniffing to render."
        ),
        technical_explanation=(
            "A browser decides how to treat a response from its Content-Type. When the "
            "declared type is wrong, older behaviour is to sniff the bytes and use what "
            "they look like instead — so HTML labelled `text/plain` renders as HTML "
            "anyway.\n\n"
            "That is the mechanism `X-Content-Type-Options: nosniff` exists to stop, and it "
            "is why these two findings are connected. If your Content-Type is wrong AND "
            "nosniff is absent, the page currently DEPENDS on sniffing to display "
            "correctly. Adding nosniff — which KB-HDR-004 recommends — would break it.\n\n"
            "So there is an ordering dependency: fix the Content-Type first, then add "
            "nosniff. Doing it the other way round takes the site down.\n\n"
            "The security consequence of relying on sniffing is content-type confusion: an "
            "attacker who can get a file served from your origin may be able to have it "
            "interpreted as something other than what you labelled it — turning an upload "
            "endpoint into stored cross-site scripting.\n\n"
            "A missing charset parameter is a much smaller matter, reported informationally. "
            "It allowed UTF-7 based XSS in browsers that no longer exist."
        ),
        common_causes=(
            "A server missing a MIME mapping for the file extension being served, or an "
            "application writing a response without setting a type. Occasionally a reverse "
            "proxy rewriting it."
        ),
        business_risk=(
            "The page may render inconsistently across browsers, and the recommended "
            "security header cannot be enabled until this is corrected."
        ),
        security_risk=(
            "Content-type confusion, which supports stored XSS where any user-supplied file "
            "is served from the same origin."
        ),
        remediation=(
            "1. FIX THE CONTENT-TYPE FIRST. Send the correct type with a charset:\n\n"
            "       Content-Type: text/html; charset=UTF-8\n\n"
            "   nginx — confirm the MIME map is included and covers the extension:\n\n"
            "       include mime.types;\n"
            "       default_type application/octet-stream;\n"
            "       charset utf-8;\n\n"
            "   Apache:\n\n"
            "       AddDefaultCharset UTF-8\n"
            "       AddType text/html .html\n\n"
            "2. THEN add the header, and not before:\n\n"
            "       X-Content-Type-Options: nosniff\n\n"
            "   Adding it while the Content-Type is still wrong will stop the page "
            "rendering. Test on a staging copy.\n\n"
            "3. Check the types on uploaded files as well. A `.php` served as text or an "
            "image served as `text/html` are both worse than this finding."
        ),
        best_practices=(
            "Set the type explicitly per response in the application rather than relying on "
            "extension mapping, for anything generated. Serve user uploads from a separate "
            "origin so a confusion there cannot reach your session cookies."
        ),
        verification_steps=(
            "curl -sI https://example.com | grep -i '^content-type:'\n\n"
            "Expect `text/html; charset=UTF-8`. Then, after adding nosniff, load the site "
            "and confirm it still renders."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-430", "CWE-16"),
        external=("https://mimesniff.spec.whatwg.org/",),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-001",
        "KB-DNS-001",
        "DNSSEC Not Enabled",
        summary=(
            "The zone publishes no DNSSEC keys, so a resolver cannot verify that the "
            "answers it receives for this domain are the ones you published."
        ),
        technical_explanation=(
            "DNS answers are unauthenticated by default. A resolver takes what it is "
            "given, and anything on the path — a compromised resolver, a hostile "
            "network, a cache-poisoning attack — can substitute a different address.\n\n"
            "DNSSEC signs the zone so a validating resolver can detect substitution. It "
            "does not encrypt anything and it does not hide your records; it establishes "
            "that the answer came from you.\n\n"
            "It matters most for the records other controls depend on. A CAA record "
            "restricting certificate issuance is only as trustworthy as the zone it "
            "lives in — an attacker who can forge DNS answers can forge the CAA record "
            "away, then pass domain validation at a CA of their choosing. The same "
            "applies to SPF, DMARC and DKIM: all four are DNS records, and all four are "
            "forgeable in an unsigned zone.\n\n"
            "PUBLISHING KEYS WITH A BROKEN CHAIN IS WORSE THAN NOT SIGNING. A validating "
            "resolver returns SERVFAIL when signatures do not verify, so the domain "
            "becomes unresolvable rather than merely unverified — and most public "
            "resolvers now validate."
        ),
        common_causes=(
            "DNSSEC is off by default at most registrars and requires action at both the "
            "DNS host and the registrar. A broken chain usually follows a key rotation "
            "where the DS record at the registrar was not updated."
        ),
        business_risk=(
            "An attacker able to influence DNS answers can redirect visitors and mail, "
            "and can defeat the DNS-based controls that protect certificate issuance and "
            "email authentication. A broken chain is a full outage."
        ),
        security_risk=(
            "Answer forgery and cache poisoning; undermines CAA, SPF, DKIM and DMARC, "
            "each of which is itself a DNS record."
        ),
        remediation=(
            "1. Enable DNSSEC at your DNS host. Most managed providers — Cloudflare, "
            "Route 53, Azure DNS — sign the zone with one setting and handle key "
            "rotation for you.\n\n"
            "2. PUBLISH THE DS RECORD AT YOUR REGISTRAR. This is the step people miss, "
            "and without it the zone is signed but the chain of trust does not reach it, "
            "so nothing validates. Your DNS host gives you the DS values; the registrar "
            "has a DNSSEC section to paste them into.\n\n"
            "3. Verify the chain before you consider it done:\n\n"
            "       dig +dnssec example.com          # look for the ad flag\n"
            "       delv example.com                 # explicit validation\n\n"
            "4. IF YOU EVER MIGRATE DNS HOSTS, DISABLE DNSSEC FIRST. Moving a signed "
            "zone without removing the DS record leaves the old keys referenced and the "
            "new zone unverifiable — which takes the domain offline for validating "
            "resolvers until the DS record is corrected and the old one expires."
        ),
        best_practices=(
            "Use a provider that rotates keys automatically. Set a monitoring check on "
            "the ad flag rather than trusting it silently, because a broken chain is an "
            "outage that only affects some visitors and is easy to miss."
        ),
        verification_steps=(
            "dig +dnssec example.com | grep -E 'flags:.* ad|RRSIG'\n\n"
            "Expect the ad flag and RRSIG records. Then confirm the chain reaches the "
            "root:\n\n"
            "    dig DS example.com @1.1.1.1"
        ),
        owasp=("A05:2021", "A08:2021"),
        cwe=("CWE-350",),
        external=("https://datatracker.ietf.org/doc/html/rfc4033",),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-002",
        "KB-DNS-002",
        "SPF Record Missing",
        summary=(
            "No SPF record is published, so any host on the internet can send mail "
            "claiming to be this domain and receivers have nothing to check it against."
        ),
        technical_explanation=(
            "SPF publishes, in DNS, the list of hosts authorised to send mail for the "
            "domain. A receiver compares the connecting server against that list.\n\n"
            "Without it there is no list, so nothing fails. An attacker sends invoices, "
            "password resets or payroll-change requests apparently from your domain, and "
            "the receiving mail server has no basis to object.\n\n"
            "THIS MATTERS EVEN IF YOU SEND NO MAIL — arguably more. A domain nobody uses "
            "for email is a better vehicle for fraud than one with active mail flow, "
            "because nobody is watching it and nobody will notice. RFC 7505's null MX "
            "declares that a domain accepts no mail, and such a domain still wants "
            "`v=spf1 -all` to declare that it sends none either.\n\n"
            "SPF ALONE IS NOT ENOUGH. It authorises sending hosts but tells receivers "
            "nothing about what to do on failure, and it does not check the From address "
            "the recipient actually sees. DMARC supplies both — see KB-DNS-003."
        ),
        common_causes=(
            "SPF is not created by default; it must be published deliberately. "
            "Frequently missing on secondary domains, parked domains and domains used "
            "only for a website."
        ),
        business_risk=(
            "Your domain can be used in phishing and invoice fraud against your own "
            "customers and staff. Commonly required by insurers and enterprise "
            "procurement."
        ),
        security_risk="Email spoofing; no sender authorisation for receivers to check.",
        remediation=(
            "IF THE DOMAIN SENDS NO MAIL, publish the strictest possible record:\n\n"
            '    example.com.  TXT  "v=spf1 -all"\n\n'
            "IF IT DOES SEND MAIL, list the senders. Start permissively and tighten:\n\n"
            "    v=spf1 include:_spf.google.com include:sendgrid.net ~all\n\n"
            "then change `~all` to `-all` once you are confident nothing legitimate is "
            "missing.\n\n"
            "COUNT YOUR LOOKUPS. Each `include`, `a`, `mx`, `ptr`, `exists` and "
            "`redirect` costs one, and RFC 7208 caps the total at TEN — including "
            "lookups inside the records you include. Exceeding it makes the record a "
            "permerror, which most receivers treat as no SPF at all. A record that looks "
            "careful can therefore do nothing.\n\n"
            "PUBLISH IT AS A TXT RECORD. The dedicated `SPF` record type was retired by "
            "RFC 7208 in 2014 and no receiver reads it.\n\n"
            "Then add DMARC (KB-DNS-003), which is what makes SPF have an effect."
        ),
        best_practices=(
            "One SPF record only — two is a permerror. Use `include:` for providers "
            "rather than listing their addresses, so their changes do not break you. "
            "Review it whenever you add a mail provider, including marketing and "
            "ticketing tools."
        ),
        verification_steps=(
            "dig +short TXT example.com | grep spf1\n\n"
            "Expect exactly one record. Then confirm your lookup count is at or under "
            "ten using any public SPF validator."
        ),
        owasp=("A05:2021", "A07:2021"),
        cwe=("CWE-290", "CWE-16"),
        external=("https://datatracker.ietf.org/doc/html/rfc7208",),
        estimated_fix_minutes=30,
        fix_difficulty="easy",
    ),
    _article(
        "DNS-003",
        "KB-DNS-003",
        "DMARC Record Missing",
        summary=(
            "No DMARC record is published, so receivers have no instruction about what to "
            "do when SPF and DKIM fail, and nothing checks the From address the recipient "
            "sees."
        ),
        technical_explanation=(
            "DMARC is what makes SPF and DKIM worth having, and that is the part most "
            "often misunderstood.\n\n"
            "SPF authorises sending hosts. DKIM signs messages. Neither tells a receiver "
            "what to DO when the check fails — so a forgery that fails SPF is still "
            "delivered, because nothing asked for it to be rejected.\n\n"
            "Neither checks the address the recipient actually sees, either. SPF "
            "validates the envelope sender and DKIM validates whatever domain signed; "
            "both can pass on a message whose visible From header is your domain and "
            "whose real origin is not. DMARC adds ALIGNMENT: the authenticated domain "
            "must match the visible From.\n\n"
            "So a domain with a perfect `-all` SPF record and no DMARC is still spoofable "
            "in every mailbox whose provider defaults to accepting. The work is half done "
            "and produces no effect."
        ),
        common_causes=(
            "DMARC is newer than SPF and requires a separate record at a separate name, "
            "`_dmarc.example.com`, which is easy to overlook."
        ),
        business_risk=(
            "Exact-domain spoofing remains possible despite SPF and DKIM. Google and "
            "Yahoo have required DMARC for bulk senders since 2024, so its absence also "
            "affects deliverability."
        ),
        security_risk=(
            "Email spoofing with From-header alignment unchecked; no enforcement "
            "instruction for receivers."
        ),
        remediation=(
            "START IN MONITORING MODE, WITH REPORTING. The reports are the point of this "
            "step — without them you cannot see what enforcement would break:\n\n"
            '    _dmarc.example.com.  TXT  "v=DMARC1; p=none; rua=mailto:dmarc@example.com"\n\n'
            "Leave it for two to four weeks and read the aggregate reports. They will "
            "show senders you had forgotten — a ticketing system, a payroll provider, a "
            "marketing tool.\n\n"
            "THEN RAISE THE POLICY:\n\n"
            "    p=none  ->  p=quarantine  ->  p=reject\n\n"
            "moving on when the reports show nothing legitimate failing.\n\n"
            "DO NOT LEAVE IT AT p=none. That is the commonest DMARC state on the "
            "internet and it provides no protection — it only asks for reports. If you "
            "publish nothing else, publish `p=none; rua=`, and put a calendar reminder "
            "to revisit it.\n\n"
            "Use a report-processing service unless you enjoy reading XML."
        ),
        best_practices=(
            "Set `sp=reject` explicitly if subdomains should be protected, and remember "
            "that a wildcard DNS record does not create subdomain mail senders — every "
            "non-existent subdomain is spoofable without `sp`. Keep `pct` at 100 outside "
            "a deliberate rollout."
        ),
        verification_steps=(
            "dig +short TXT _dmarc.example.com\n\n"
            "Expect one record beginning v=DMARC1 with a p= tag and an rua= address."
        ),
        owasp=("A05:2021", "A07:2021"),
        cwe=("CWE-290", "CWE-16"),
        external=("https://datatracker.ietf.org/doc/html/rfc7489",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-004",
        "KB-DNS-004",
        "No DKIM Key Found at Any Known Selector",
        summary=(
            "None of the eight commonly used DKIM selectors returns a usable key, so this "
            "domain's mail is probably unsigned. A custom selector would not be found by "
            "this method."
        ),
        technical_explanation=(
            "DKIM signs each outgoing message with a private key and publishes the "
            "matching public key in DNS, at a name the signature itself names — the "
            "selector. A receiver reads the selector from the message, fetches that key, "
            "and verifies the signature.\n\n"
            "That gives DKIM a property SPF lacks: it survives forwarding. An SPF check "
            "fails when a mailing list or a forwarding rule relays your message, because "
            "the connecting host is now the forwarder. A DKIM signature travels with the "
            "message and still verifies. For DMARC to pass after forwarding, DKIM is "
            "what carries it.\n\n"
            "WHY THIS FINDING IS REPORTED AT MEDIUM CONFIDENCE. DNS cannot be enumerated: "
            "there is no query that lists the names under `_domainkey`. A scanner can "
            "only ask for selectors it already knows, and this one asked eight that major "
            "providers publish as defaults. If your provider signs with a custom "
            "selector, your DKIM is working and this check could not see it.\n\n"
            "Check the finding's evidence for the list of selectors queried before "
            "acting on it."
        ),
        common_causes=(
            "DKIM requires a key pair and a DNS record per sending service, so it is "
            "frequently configured for the main mail provider and forgotten for "
            "marketing, ticketing and transactional senders."
        ),
        business_risk=(
            "Messages are more likely to be filtered, and DMARC cannot pass for forwarded "
            "mail. Required by Google and Yahoo for bulk senders since 2024."
        ),
        security_risk=(
            "No cryptographic proof of message integrity or origin; DMARC alignment rests "
            "on SPF alone, which forwarding breaks."
        ),
        remediation=(
            "1. FIRST CONFIRM WHETHER YOU ALREADY HAVE DKIM under a selector this check "
            "does not know. Send a message to yourself and read the "
            "`DKIM-Signature` header — the `s=` tag is your selector:\n\n"
            "       dig +short TXT <your-selector>._domainkey.example.com\n\n"
            "   If that returns a key, DKIM is working and no action is needed.\n\n"
            "2. Otherwise enable DKIM at each sending service. Every mainstream provider "
            "generates the key and gives you the DNS record to publish:\n\n"
            "       Google Workspace:  Admin > Apps > Gmail > Authenticate email\n"
            "       Microsoft 365:     Defender portal > Email authentication\n"
            "       SendGrid, Mailgun, Postmark: domain authentication settings\n\n"
            "3. ONE KEY PER SENDING SERVICE. Each publishes its own selector, and they "
            "coexist — you do not have to choose.\n\n"
            "4. Use a 2048-bit key where the provider offers a choice. 1024 is the "
            "minimum RFC 8301 permits; 512-bit keys have been factorable for years.\n\n"
            "REMOVE TESTING MODE when you are done. A record with `t=y` asks receivers to "
            "ignore the verification result, so DKIM is published and doing nothing."
        ),
        best_practices=(
            "Keep an inventory of every service that sends as your domain, and check DKIM "
            "for each — the forgotten sender is the one that breaks when you raise DMARC "
            "to reject. Rotate keys yearly if your provider supports it."
        ),
        verification_steps=(
            "Send a message to an external address and inspect the headers for\n"
            "`dkim=pass`. Then confirm the key resolves:\n\n"
            "    dig +short TXT <selector>._domainkey.example.com"
        ),
        owasp=("A05:2021", "A07:2021"),
        cwe=("CWE-290",),
        external=("https://datatracker.ietf.org/doc/html/rfc6376",),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-005",
        "KB-DNS-005",
        "SPF Policy Weak or Ineffective",
        summary=(
            "An SPF record exists but authorises too much, or receivers will discard it entirely."
        ),
        technical_explanation=(
            "Four failure shapes, and the first two are the ones operators do not see.\n\n"
            "A BARE `all` MEANS `+all`. RFC 7208 §4.6.2 defaults an unqualified mechanism "
            "to pass, so `v=spf1 include:_spf.example.com all` authorises every host on "
            "the internet. Reading your own record, it looks restrictive.\n\n"
            "MORE THAN TEN DNS-LOOKUP MECHANISMS makes the record a permerror, and most "
            "receivers treat a permerror as no SPF at all. Each `include`, `a`, `mx`, "
            "`ptr`, `exists` and `redirect` costs one — INCLUDING the lookups inside the "
            "records you include, which is why a record with four includes can exceed ten "
            "without looking like it. So a carefully written `-all` policy can do nothing, "
            "and your own configuration gives no hint.\n\n"
            "TWO SPF RECORDS is also a permerror (§3.2). It happens when a second provider "
            "is added by publishing a second record instead of extending the first.\n\n"
            "`?all` IS NEUTRAL, which receivers treat much as they treat no policy."
        ),
        common_causes=(
            "Lookup-limit overruns accumulate as providers are added. Bare `all` is "
            "usually a typo for `-all`. Two records happen when a provider's setup "
            "instructions are followed literally on a domain that already had SPF."
        ),
        business_risk=(
            "The domain remains spoofable while appearing protected — the worst of both "
            "positions, because nobody revisits a control they believe is in place."
        ),
        security_risk="Email spoofing; SPF ineffective or ignored by receivers.",
        remediation=(
            "FIX A BARE `all` OR `+all` FIRST:\n\n"
            "    v=spf1 include:_spf.google.com -all\n\n"
            "FOR A LOOKUP OVERRUN, flatten or reduce:\n\n"
            "  * remove providers you no longer use — the commonest and best fix\n"
            "  * replace `include:` with the provider's `ip4:`/`ip6:` ranges where they "
            "publish stable ones. This trades maintenance for lookups, so only do it "
            "where the provider documents the addresses\n"
            "  * use a subdomain for bulk mail with its own SPF record, moving those "
            "lookups out of the apex\n\n"
            "  Do NOT use an automated flattening service that rewrites your record on a "
            "schedule unless you accept a third party controlling your SPF.\n\n"
            "FOR TWO RECORDS, merge them into one — combine the mechanisms, keep one "
            "`all`:\n\n"
            "    v=spf1 include:_spf.google.com include:sendgrid.net -all\n\n"
            "USE `~all` WHILE YOU VERIFY, then `-all`. Softfail is a legitimate permanent "
            "choice and is not reported by this scanner."
        ),
        best_practices=(
            "Check the lookup count with a validator after every change, because the "
            "count depends on records you do not control. Avoid `ptr` entirely — RFC 7208 "
            "§5.5 discourages it and it costs a lookup."
        ),
        verification_steps=(
            "dig +short TXT example.com | grep spf1\n\n"
            "Confirm one record, ending `-all` or `~all`, and check the lookup count with "
            "a public SPF validator — the count cannot be read from the record alone."
        ),
        owasp=("A05:2021", "A07:2021"),
        cwe=("CWE-290", "CWE-16"),
        external=("https://datatracker.ietf.org/doc/html/rfc7208#section-4.6.4",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-006",
        "KB-DNS-006",
        "DMARC Policy Weak or Not Enforcing",
        summary=(
            "A DMARC record exists but asks receivers to take no action, applies to only a "
            "fraction of mail, or leaves subdomains unprotected."
        ),
        technical_explanation=(
            "`p=none` asks receivers to report and do nothing. It is the correct FIRST "
            "step — it lets you see what enforcement would break before you enable it — "
            "and it provides no protection while it is in place.\n\n"
            "`p=none` WITHOUT `rua=` IS THE STATE WORTH SINGLING OUT, and it is extremely "
            "common. Monitoring mode with no report destination means nobody receives the "
            "reports the mode exists to produce. The configuration cannot progress, "
            "because the information needed to progress is being discarded. It is not a "
            "rollout in progress; it is one that never started, and it will sit unchanged "
            "for years.\n\n"
            "`pct` BELOW 100 IS THE QUIET ONE. `p=reject; pct=10` rejects a tenth of "
            "forgeries and delivers nine tenths, while the record reads as fully "
            "enforcing. `pct` is a rollout control and is frequently left behind.\n\n"
            "`sp=none` UNDER AN ENFORCING `p=` leaves every subdomain spoofable — "
            "including ones that do not exist, which an attacker can use freely because "
            "no DNS record is needed to put a name in a From header."
        ),
        common_causes=(
            "`p=none` is where every correct rollout starts, and raising it requires "
            "reading reports, which requires having configured `rua`. `pct` is left from "
            "a staged rollout."
        ),
        business_risk=(
            "Exact-domain spoofing remains possible. Bulk senders to Google and Yahoo may "
            "also see deliverability effects from a non-enforcing policy."
        ),
        security_risk="Email spoofing; the published policy is not enforced by receivers.",
        remediation=(
            "IF YOU HAVE NO `rua=`, ADD IT TODAY — this is the blocker:\n\n"
            "    v=DMARC1; p=none; rua=mailto:dmarc@example.com\n\n"
            "Use a report-processing service; the raw reports are XML and there will be "
            "many.\n\n"
            "THEN RAISE THE POLICY over two to four weeks per step:\n\n"
            "    p=none  ->  p=quarantine  ->  p=reject\n\n"
            "moving on when the reports show only sources you recognise failing. The "
            "reports will surface senders you had forgotten — that is what they are "
            "for.\n\n"
            "REMOVE `pct` when the rollout is done, or set it to 100. A partial policy is "
            "a partial protection and reads as a complete one.\n\n"
            "SET `sp=reject` if subdomains should be protected, or remove `sp` entirely so "
            "`p` applies to them.\n\n"
            "Do not jump straight to `p=reject` on a domain with several senders. You will "
            "lose legitimate mail, and the pressure to revert will be immediate."
        ),
        best_practices=(
            "Treat the rollout as a project with dates rather than an intention. A "
            "`p=none` record with no review date is the configuration this finding exists "
            "to catch."
        ),
        verification_steps=(
            "dig +short TXT _dmarc.example.com\n\n"
            "Expect `p=reject` or `p=quarantine`, no `pct` below 100, and an `rua=` "
            "address."
        ),
        owasp=("A05:2021", "A07:2021"),
        cwe=("CWE-290", "CWE-16"),
        external=("https://datatracker.ietf.org/doc/html/rfc7489#section-6.3",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-007",
        "KB-DNS-007",
        "CAA Record Missing",
        summary=(
            "No CAA record restricts which certificate authorities may issue certificates "
            "for this domain, so any of the hundred-plus publicly trusted CAs may."
        ),
        technical_explanation=(
            "Since 2017 the CA/Browser Forum baseline requirements oblige every publicly "
            "trusted CA to check CAA before issuing. With no CAA record, all of them are "
            "permitted — so an attacker who can pass ANY ONE CA's domain validation "
            "obtains a certificate that every browser trusts.\n\n"
            "CAA narrows that to the CAs you name. It is a small record with a "
            "disproportionate effect, because it turns a hundred opportunities into "
            "one.\n\n"
            "WHAT IT DOES NOT DO, because CAA is often overstated. It does not stop a CA "
            "that ignores the requirement, it does not stop a compromised CA, and it does "
            "not stop an attacker who controls your DNS — a CAA record is only as "
            "trustworthy as the zone it lives in, which is why this pairs with DNSSEC "
            "(KB-DNS-001).\n\n"
            "AN `iodef`-ONLY RECORD RESTRICTS NOTHING. `iodef` supplies a contact for "
            "violation reports. A domain with only `iodef` has a CAA record and no "
            "issuance policy, which reads as configured and permits every CA."
        ),
        common_causes=(
            "CAA is not created by default and is not mentioned in most certificate "
            "issuance workflows, so it is simply never added."
        ),
        business_risk=(
            "Mis-issuance enables convincing interception and phishing with a valid "
            "certificate. Increasingly expected in security questionnaires."
        ),
        security_risk="Any trusted CA may issue for the domain; mis-issuance risk.",
        remediation=(
            "Publish a record naming the CAs you use. For Let's Encrypt:\n\n"
            '    example.com.  CAA  0 issue "letsencrypt.org"\n'
            '    example.com.  CAA  0 issuewild "letsencrypt.org"\n'
            '    example.com.  CAA  0 iodef "mailto:security@example.com"\n\n'
            "LIST EVERY CA YOU ACTUALLY USE BEFORE PUBLISHING. If your CDN issues "
            "certificates on your behalf — Cloudflare, Fastly, CloudFront — its CA must "
            "be listed too, or renewals will start failing. This is the mistake that "
            "makes CAA feel risky, and it is entirely avoidable by checking first.\n\n"
            "Common values:\n\n"
            "    letsencrypt.org        Let's Encrypt\n"
            "    digicert.com           DigiCert\n"
            "    sectigo.com            Sectigo\n"
            "    pki.goog               Google Trust Services\n"
            "    amazon.com             AWS Certificate Manager\n\n"
            "TO FORBID ISSUANCE ENTIRELY on a domain that should never have a "
            "certificate:\n\n"
            '    example.com.  CAA  0 issue ";"\n\n'
            "Include `issuewild` separately — a policy for `issue` does not cover wildcard "
            "certificates."
        ),
        best_practices=(
            "Publish at the apex; CAs walk up the tree, so the apex record covers "
            "subdomains. Include the `iodef` contact so a CA can tell you about an "
            "attempted violation. Review it when you change CDN or CA."
        ),
        verification_steps=(
            "dig +short CAA example.com\n\n"
            "Expect at least one `issue` property. Then confirm your next renewal "
            "succeeds — a CAA record that omits your CA fails silently until renewal."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-295",),
        external=("https://datatracker.ietf.org/doc/html/rfc8659",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "DNS-008",
        "KB-DNS-008",
        "Wildcard DNS Record Detected",
        summary=(
            "The zone resolves names nobody configured, so every possible subdomain points "
            "at the site. This is legitimate for some architectures and has consequences "
            "worth knowing."
        ),
        technical_explanation=(
            "A wildcard record answers for any name that has no explicit record. A probe "
            "for an obviously synthetic hostname resolved, which is how this was observed — "
            "one query for a fixed name that cannot have been configured.\n\n"
            "Three consequences, and the second surprises people:\n\n"
            "EVERY TYPO AND GUESS RESOLVES. `secure-login.example.com`, "
            "`account-verify.example.com` — an attacker gets a hostname under your real "
            "domain without touching your DNS. For phishing that is most of the work.\n\n"
            "COOKIES SCOPED TO THE PARENT DOMAIN GO TO ALL OF THEM. A cookie set with "
            "`Domain=example.com` is sent to every hostname under it, including ones the "
            "wildcard invented. Anyone who can serve content on any of those — a shared "
            "host, a stale service, a misconfigured virtual host — receives your session "
            "cookies. This is the consequence most operators have not considered.\n\n"
            "CERTIFICATE ISSUANCE FOR ARBITRARY NAMES BECOMES EASIER, because HTTP-01 "
            "domain validation succeeds wherever the wildcard points.\n\n"
            "A WILDCARD IS OFTEN CORRECT. Multi-tenant platforms, preview environments and "
            "vanity subdomains need one. This is reported at Low, informationally, rather "
            "than as a defect."
        ),
        common_causes=(
            "Deliberate on multi-tenant platforms. Accidental where a hosting panel adds "
            "one by default, or where a `*` record was used to simplify setup and left in "
            "place."
        ),
        business_risk=(
            "Phishing hostnames under your own domain are more convincing than "
            "look-alike domains, and harder for staff to spot."
        ),
        security_risk=(
            "Broadens phishing surface; parent-scoped cookies reach unintended hosts; "
            "eases certificate issuance for arbitrary names."
        ),
        remediation=(
            "FIRST DECIDE WHETHER YOU NEED IT. If the wildcard is deliberate — a "
            "multi-tenant product, a preview environment — keep it and take the two steps "
            "below. If it is not, remove it and add explicit records for the hostnames you "
            "actually use.\n\n"
            "IF YOU KEEP IT:\n\n"
            "1. SCOPE COOKIES TO THE EXACT HOST. Do not set `Domain=` at all unless you "
            "genuinely need cross-subdomain sessions — omitting it makes the cookie "
            "host-only, which is the safe default:\n\n"
            "       Set-Cookie: session=...; Secure; HttpOnly; SameSite=Lax\n\n"
            "   In WordPress, `COOKIE_DOMAIN` in wp-config.php controls this.\n\n"
            "2. Point the wildcard at a host that serves a definite 404 rather than at the "
            "main site, so an invented hostname does not render your content.\n\n"
            "3. Add `sp=reject` to your DMARC record — a wildcard does not create mail "
            "senders, but subdomain spoofing is a related surface (KB-DNS-006).\n\n"
            "Consider a separate domain for tenant subdomains, so a wildcard there cannot "
            "reach cookies set on your primary domain."
        ),
        best_practices=(
            "Prefer explicit records. Where a wildcard is required, keep it on a domain "
            "that holds no sessions, and never set a parent-domain cookie on a zone with a "
            "wildcard."
        ),
        verification_steps=(
            "dig +short A definitely-not-a-real-host.example.com\n\n"
            "Expect no answer. If the wildcard is intentional, confirm instead that your "
            "session cookie has no `Domain=` attribute:\n\n"
            "    curl -sI https://example.com | grep -i set-cookie"
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://datatracker.ietf.org/doc/html/rfc4592",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-009",
        "KB-DNS-009",
        "DNS TTL Long Enough to Delay Incident Response",
        summary=(
            "A record's time-to-live is a day or more, so moving the domain during an "
            "incident would take that long to take effect for visitors whose resolvers "
            "have cached it."
        ),
        technical_explanation=(
            "TTL tells resolvers how long they may cache an answer. It is a trade: a long "
            "TTL means fewer queries, faster lookups and resilience if your DNS host has "
            "an outage; a short one means changes propagate quickly.\n\n"
            "THIS IS AN OPERATIONAL OBSERVATION, NOT A VULNERABILITY. Nothing is exposed. "
            "What a long TTL removes is your ability to act quickly, and the scenarios "
            "where that matters are the ones you least want to be slow in:\n\n"
            "  * the host is compromised and you need to move the domain to a clean "
            "server. Resolvers that cached the old address keep sending visitors — and "
            "attackers keep receiving them — for the remainder of the TTL\n"
            "  * a DDoS arrives and you need to move behind a scrubbing service\n"
            "  * mail is failing and MX must change\n\n"
            "HOW TO READ THE NUMBER IN THE FINDING. It was observed through a caching "
            "resolver, which counts the TTL down — so it is the REMAINING lifetime and a "
            "lower bound on what you configured. A record set to 86400 and cached for an "
            "hour reports 82800. Compare against your zone file rather than against this "
            "value."
        ),
        common_causes=(
            "86400 is a common default at registrars and in zone templates, and it is "
            "rarely revisited because nothing draws attention to it until an incident."
        ),
        business_risk=(
            "Extended downtime or extended exposure during an incident, bounded by the TTL "
            "rather than by how fast you can respond."
        ),
        security_risk=(
            "None directly. It lengthens the window during which a compromised host keeps "
            "receiving traffic after you have moved away from it."
        ),
        remediation=(
            "A REASONABLE DEFAULT for records that might need to move quickly:\n\n"
            "    A, AAAA, CNAME   300 to 3600 seconds\n"
            "    MX               3600\n"
            "    TXT (SPF, DMARC) 3600\n"
            "    NS, SOA          86400 is fine — these rarely change\n\n"
            "LOWER IT BEFORE A PLANNED CHANGE, NOT DURING ONE. Reduce the TTL to 300 at "
            "least one full old-TTL period ahead — so a day ahead if it is currently "
            "86400 — then make the change, then raise it again. Lowering it at the moment "
            "you need to move does nothing, because the old long TTL is already cached.\n\n"
            "THIS IS A TRADE, NOT A DEFECT. A short TTL means more queries and more "
            "dependence on your DNS provider being reachable. If you have deliberately "
            "chosen a long TTL for stability, this finding needs no action — it exists so "
            "the choice is deliberate rather than inherited from a default."
        ),
        best_practices=(
            "Pick TTLs by how fast you might need to change each record, not one value for "
            "the zone. Keep a note of the pre-change lowering step in your runbook, "
            "because it is the part that gets forgotten under pressure."
        ),
        verification_steps=(
            "dig example.com A | grep -A1 'ANSWER SECTION'\n\n"
            "The second column is the TTL in seconds. Compare it against your zone "
            "configuration rather than against the value in this finding."
        ),
        cwe=("CWE-16",),
        external=("https://datatracker.ietf.org/doc/html/rfc1035#section-3.2.1",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "DNS-010",
        "KB-DNS-010",
        "MX Records Misconfigured",
        summary=(
            "The mail exchanger records will not deliver mail reliably: a target is a CNAME "
            "or does not resolve, a null MX contradicts real exchangers, or there is no "
            "failover ordering."
        ),
        technical_explanation=(
            "AN MX POINTING AT A CNAME IS FORBIDDEN by RFC 2181 §10.3, and the consequence "
            "is the worst kind of mail fault: some senders follow the CNAME anyway, some "
            "reject the domain outright. Delivery becomes sender-dependent, so the symptom "
            "is 'mail from certain organisations does not arrive' — which is extremely "
            "hard to diagnose from your side, because most mail works.\n\n"
            "AN MX THAT DOES NOT RESOLVE fails at that priority. If it is the lowest "
            "priority the loss is invisible; if it is the primary, mail queues at senders "
            "and eventually bounces.\n\n"
            "A NULL MX ALONGSIDE REAL ONES is a contradiction. RFC 7505's `0 .` declares "
            "the domain accepts no mail; publishing it beside working exchangers gives "
            "receivers two incompatible instructions, and they resolve it inconsistently.\n\n"
            "EQUAL PRIORITIES ARE NOT A DEFECT, which is why that case is reported at Low. "
            "Senders distribute across same-priority hosts rather than preferring one, "
            "which is exactly what a load-balanced platform wants. It is reported because "
            "you may have intended failover ordering and not got it."
        ),
        common_causes=(
            "A CNAME target usually comes from pointing MX at a hostname a provider gave "
            "you that happens to be a CNAME. A stale MX survives a provider migration. "
            "Equal priorities are often deliberate."
        ),
        business_risk=(
            "Inbound mail is lost or delayed, intermittently and by sender, which is "
            "difficult to attribute and easy to blame on the sender."
        ),
        security_risk=(
            "Availability, primarily. Where a lower-priority fallback host is less well "
            "secured than the primary, forced failover can also route mail to weaker "
            "infrastructure."
        ),
        remediation=(
            "FOR A CNAME TARGET — point MX at a name with A or AAAA records:\n\n"
            "    example.com.  MX  10 mail.example.com.\n"
            "    mail.example.com.  A  203.0.113.10\n\n"
            "Not at a name that is itself a CNAME. If your provider gave you a CNAME "
            "target, ask them for the hostname to use in MX — they will have one.\n\n"
            "FOR AN UNRESOLVABLE TARGET — remove the stale record, or publish the missing "
            "address record. A leftover MX from a previous provider is the usual cause.\n\n"
            "FOR A NULL MX CONTRADICTION — decide which is true. If the domain accepts "
            "mail, remove the null MX. If it does not, remove the real exchangers and keep "
            "only:\n\n"
            "    example.com.  MX  0 .\n\n"
            "FOR PRIORITIES — use distinct values if you want failover ordering:\n\n"
            "    10 primary.example.com.\n"
            "    20 backup.example.com.\n\n"
            "and keep them equal if you want distribution. Both are correct; choose "
            "deliberately.\n\n"
            "END WITH A DELIVERY TEST from an external address, not just a DNS check."
        ),
        best_practices=(
            "Trailing dots matter in zone files — a missing one turns "
            "`mail.example.com` into `mail.example.com.example.com`. Review MX records "
            "whenever you change mail provider, and remove the old ones in the same "
            "change."
        ),
        verification_steps=(
            "dig +short MX example.com\n\n"
            "Then confirm each target resolves and is not a CNAME:\n\n"
            "    dig +short A mail.example.com\n"
            "    dig +short CNAME mail.example.com     # expect nothing\n\n"
            "Finally send a message from an external address."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://datatracker.ietf.org/doc/html/rfc2181#section-10.3",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    _article(
        "DNS-011",
        "KB-DNS-011",
        "Deprecated DNS Record Type Published",
        summary=(
            "The zone publishes a record type that either no longer does what its presence "
            "implies, or discloses information nobody intends to publish."
        ),
        technical_explanation=(
            "Two types, for two different reasons.\n\n"
            "THE `SPF` RECORD TYPE (RR 99) was retired by RFC 7208 §3.1 in 2014. No "
            "receiver reads it. If your SPF policy is published there and nowhere else, "
            "you have no working SPF at all — while your own configuration shows a policy, "
            "which is why the problem persists. If a valid TXT record is also present, the "
            "SPF record is harmless clutter and this is cleanup.\n\n"
            "THE `HINFO` RECORD publishes the host's CPU architecture and operating system "
            "as free text. It was designed for a network where machines advertised their "
            "capabilities to each other; today nothing consumes it and it is an "
            "information disclosure that narrows an attacker's exploit selection before "
            "they touch the service — the same problem as a `Server` header carrying a "
            "version, and equally unnecessary.\n\n"
            "ONE `HINFO` VALUE IS NOT A DISCLOSURE. RFC 8482 replaced `ANY` responses with "
            "a synthesised HINFO containing `RFC8482`. Cloudflare and others do this, and "
            "it is a correct anti-amplification measure — this scanner recognises it and "
            "does not report it."
        ),
        common_causes=(
            "An `SPF` record usually predates 2014 or was created by a tool that published "
            "both types. `HINFO` is almost always inherited from an old zone file that "
            "nobody has read since."
        ),
        business_risk=(
            "For `SPF`, a control you believe is in place and is not. For `HINFO`, "
            "operating-system disclosure that assists targeting."
        ),
        security_risk=(
            "SPF ineffective where the policy exists only in the retired type; OS "
            "fingerprint disclosure via HINFO."
        ),
        remediation=(
            "FOR AN `SPF` RECORD:\n\n"
            "1. Confirm the same policy exists in a TXT record:\n\n"
            "       dig +short TXT example.com | grep spf1\n\n"
            "2. If it does NOT, copy it there FIRST — the TXT record is what receivers "
            "read, and removing the SPF record before publishing it would leave you with "
            "nothing.\n\n"
            "3. Then delete the SPF-type record.\n\n"
            "FOR A `HINFO` RECORD, simply delete it. Nothing consumes it and nothing will "
            "break — but confirm the value is not `RFC8482`, which is a deliberate "
            "anti-amplification measure your DNS provider set and which you should leave "
            "alone.\n\n"
            "While you are in the zone, look for other records nobody remembers adding. "
            "Stale `TXT` verification tokens from services you no longer use are the "
            "commonest, and they disclose which vendors you once evaluated."
        ),
        best_practices=(
            "Review the zone yearly. A zone file accumulates records and almost never "
            "loses them, and each one is something you are publishing to anyone who asks."
        ),
        verification_steps=(
            "dig +short SPF example.com      # expect nothing\n"
            "dig +short HINFO example.com    # expect nothing, or RFC8482\n\n"
            "Then confirm SPF still works:\n\n"
            "    dig +short TXT example.com | grep spf1"
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200", "CWE-1104"),
        external=("https://datatracker.ietf.org/doc/html/rfc7208#section-3.1",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "DNS-012",
        "KB-DNS-012",
        "Nameserver Advertises Recursion",
        summary=(
            "One of the domain's authoritative nameservers set the RA flag, meaning it also "
            "offers recursive resolution. This is informational and does not establish "
            "that recursion is open to the internet."
        ),
        technical_explanation=(
            "An authoritative nameserver answers queries about the zones it holds. A "
            "recursive resolver answers queries about anything, by asking other servers. "
            "Running both in one process is common and is not itself a problem.\n\n"
            "It becomes a problem when recursion is available to anyone. An open resolver "
            "is used for DNS amplification: an attacker sends a small query with a forged "
            "source address, and the resolver sends a much larger answer to the victim. "
            "The resolver's owner becomes an unwitting participant in a denial-of-service "
            "attack against a third party, and their bandwidth pays for it.\n\n"
            "WHAT THIS FINDING ESTABLISHES, AND WHAT IT DOES NOT. It was produced by "
            "asking the nameserver for your own domain's SOA record — a query it exists to "
            "answer — with recursion NOT requested, and reading the RA flag it volunteered "
            "in reply.\n\n"
            "That flag means the server offers recursion to SOMEBODY. Many operators run "
            "one process that is authoritative for their zones and recursive for their own "
            "network, with access controls refusing outside queries. That configuration is "
            "correct and still sets RA.\n\n"
            "Confirming whether recursion is actually open would require asking the server "
            "to resolve a domain it has no authority over — an abuse test this scanner "
            "does not perform. So this is reported as an observation to check, not as a "
            "vulnerability."
        ),
        common_causes=(
            "A single BIND or PowerDNS instance serving both roles, which is the default "
            "in several distribution packages and in many self-hosted setups."
        ),
        business_risk=(
            "If recursion is genuinely open: participation in amplification attacks, "
            "bandwidth cost, and appearance on abuse blocklists that can affect your own "
            "mail and web reputation."
        ),
        security_risk=(
            "Potential DNS amplification participation, and cache-poisoning exposure for "
            "the clients that use the recursive service."
        ),
        remediation=(
            "1. CHECK WHETHER RECURSION IS ACTUALLY OPEN, from outside your network:\n\n"
            "       dig @your-nameserver-ip example.org A\n\n"
            "   If that returns an answer for a domain your server has no authority over, "
            "recursion is open and needs closing. If it refuses, your access controls are "
            "working and no action is needed.\n\n"
            "2. IF IT IS OPEN — separate the roles, which is the durable fix. An "
            "authoritative server should not be recursive at all:\n\n"
            "       BIND:      recursion no;   in the authoritative view\n"
            "       PowerDNS:  run pdns_server and pdns_recursor separately\n"
            "       Unbound:   bind it to internal interfaces only\n\n"
            "3. IF YOU NEED BOTH ON ONE HOST, restrict recursion by source:\n\n"
            "       BIND:\n"
            "           acl internal { 10.0.0.0/8; 192.168.0.0/16; };\n"
            "           allow-recursion { internal; };\n\n"
            "4. Enable response rate limiting as defence in depth, so a residual "
            "misconfiguration cannot be used at volume:\n\n"
            "       rate-limit { responses-per-second 10; };\n\n"
            "USE A MANAGED DNS PROVIDER if you would rather not maintain this. They do not "
            "offer recursion on authoritative servers, and this class of problem does not "
            "arise."
        ),
        best_practices=(
            "Keep authoritative and recursive service on separate hosts. Test from outside "
            "your network after any nameserver change — an access control that works from "
            "the office says nothing about the internet."
        ),
        verification_steps=(
            "From outside your network:\n\n"
            "    dig @your-nameserver-ip example.org A +norecurse\n"
            "    dig @your-nameserver-ip example.org A\n\n"
            "Expect REFUSED or an empty answer for both. An answer to the second means "
            "recursion is open."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=("https://www.cisa.gov/news-events/alerts/2013/03/29/dns-amplification-attacks",),
        estimated_fix_minutes=90,
        fix_difficulty="hard",
    ),
    _article(
        "SSL-001",
        "KB-SSL-001",
        "HTTPS Not Enabled",
        summary=(
            "The site is reachable over plaintext HTTP and does not enforce an "
            "encrypted connection. All traffic is transmitted in the clear."
        ),
        technical_explanation=(
            "Without TLS, every byte between browser and server is readable and "
            "modifiable by anyone on the network path: the local Wi-Fi network, the "
            "ISP, any intermediate hop.\n\n"
            "For a WordPress site the immediate consequence is administrative: the "
            "login form at /wp-login.php submits a username and password, and over "
            "plaintext both are visible to any observer. The session cookie issued "
            "afterwards is equally visible, so an attacker does not even need the "
            "password — replaying the cookie is sufficient.\n\n"
            "Modification matters as much as interception. An attacker who can rewrite "
            "responses can inject script into any page the site serves."
        ),
        common_causes=(
            "Most often a site that predates free certificate authorities, or a "
            "staging environment promoted to production without its TLS configuration."
        ),
        business_risk=(
            "Browsers mark plaintext sites as 'Not secure', which measurably affects "
            "trust and conversion. Search engines rank HTTPS sites preferentially. "
            "Transmitting personal data unencrypted is a compliance failure under GDPR "
            "and PCI DSS."
        ),
        security_risk=(
            "Complete disclosure of credentials, session cookies, and submitted data; "
            "and full content injection by any network-positioned attacker."
        ),
        remediation=(
            "1. Obtain a certificate. Let's Encrypt issues them free and automates "
            "renewal:\n\n"
            "       certbot --apache      # or --nginx\n\n"
            "2. Redirect all HTTP traffic to HTTPS with 301.\n\n"
            "3. Update WordPress site URLs so assets are not requested over HTTP, "
            "which would otherwise produce mixed-content warnings:\n\n"
            "       Settings > General > WordPress Address / Site Address\n\n"
            "4. Add HSTS afterwards, so the redirect itself cannot be intercepted "
            "(see KB-HDR-001).\n\n"
            "Automate renewal. A certificate that expires produces a full-page browser "
            "interstitial, which is a harder outage than having no certificate at all."
        ),
        best_practices=(
            "Serve TLS 1.2 and 1.3 only. Redirect rather than serving both schemes. "
            "Confirm no asset is still referenced over http:// after migrating."
        ),
        verification_steps=(
            "curl -sI http://example.com | head -1\n\n"
            "Expect a 301 or 308 to the https:// URL. Then load the site and confirm "
            "the browser reports no mixed content."
        ),
        owasp=("A02:2021",),
        cwe=("CWE-319",),
        external=(
            "https://letsencrypt.org/getting-started/",
            "https://wordpress.org/documentation/article/https-for-wordpress/",
        ),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "WP-002",
        "KB-WP-002",
        "WordPress Version Publicly Exposed",
        summary=(
            "The installed WordPress version is discoverable from the site's public "
            "output, most commonly via a generator meta tag or asset query strings."
        ),
        technical_explanation=(
            'WordPress emits its version in a <meta name="generator"> tag and appends '
            "it as a query string to core CSS and JavaScript URLs. It is also present "
            "in the RSS feed.\n\n"
            "This is not a vulnerability on its own. Its significance is that it turns "
            "targeting into a lookup: an attacker with a list of sites and their exact "
            "versions can select only those running a release with a known "
            "vulnerability, rather than probing indiscriminately. Removing it does not "
            "make the site secure — it makes the site uninteresting to a scan looking "
            "for a specific version."
        ),
        common_causes=(
            "Default behaviour. No configuration is required to expose it; suppressing "
            "it is the deliberate act."
        ),
        business_risk=(
            "Increases the likelihood of being selected by automated attack tooling "
            "following a public disclosure."
        ),
        security_risk=(
            "Assists version-specific exploitation and reconnaissance. Information "
            "disclosure, not direct compromise."
        ),
        remediation=(
            "Remove the generator tag and version query strings in the active theme's "
            "functions.php or a small site plugin:\n\n"
            "    remove_action('wp_head', 'wp_generator');\n\n"
            "    add_filter('style_loader_src', 'inspectwp_strip_version', 9999);\n"
            "    add_filter('script_loader_src', 'inspectwp_strip_version', 9999);\n"
            "    function inspectwp_strip_version($src) {\n"
            "        return $src ? remove_query_arg('ver', $src) : $src;\n"
            "    }\n\n"
            "TREAT THIS AS SECONDARY. Keeping WordPress, themes, and plugins current is "
            "what actually closes the vulnerabilities this disclosure helps locate. "
            "Hiding the version of an outdated installation leaves it just as "
            "exploitable, and slightly harder for you to audit."
        ),
        best_practices=(
            "Enable automatic background updates for minor releases. Removing version "
            "query strings can affect cache busting, so verify assets still update for "
            "returning visitors after a deployment."
        ),
        verification_steps=(
            "curl -s https://example.com | grep -i 'name=\"generator\"'\n\n"
            "Expect no output. Also check the feed at /feed/ and any enqueued asset URL."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "FIL-006",
        "KB-FIL-006",
        "Environment File Publicly Accessible",
        summary=(
            "A .env file is readable over HTTP. These files hold database credentials, "
            "API keys, and application secrets in plaintext."
        ),
        technical_explanation=(
            "Environment files are configuration, not web content. They are placed in "
            "the application root, which on many deployments is also the document root "
            "— so unless the server is explicitly configured to refuse them, they are "
            "served as plain text to anyone who requests the path.\n\n"
            "There is no exploitation step to describe. The file is fetched with a "
            "single GET and its entire contents are disclosed: database host, username "
            "and password, mail credentials, third-party API keys, and any application "
            "signing secret.\n\n"
            "This is among the highest-impact findings the scanner can report, because "
            "it usually grants direct database access without touching the application "
            "at all."
        ),
        common_causes=(
            "Deploying a framework application with its document root set to the "
            "project directory rather than to the public subdirectory; or copying a "
            ".env into the web root during a manual deployment."
        ),
        business_risk=(
            "Direct compromise of the database and every integrated third-party "
            "service. Constitutes a reportable data breach in most jurisdictions if "
            "customer data is reachable with the disclosed credentials."
        ),
        security_risk="Complete credential disclosure leading to full system compromise.",
        remediation=(
            "TREAT EVERY SECRET IN THE FILE AS COMPROMISED. Blocking access is the "
            "second step, not the first — the file may have been retrieved and indexed "
            "already, and blocking it does not un-disclose it.\n\n"
            "1. Rotate every credential the file contains: database passwords, API "
            "keys, mail credentials, application signing keys.\n\n"
            "2. Move the file outside the document root. This is the actual fix; the "
            "server rules below are defence in depth.\n\n"
            "3. Block access at the server:\n\n"
            "   Apache:\n"
            '       <FilesMatch "^\\.env">\n'
            "           Require all denied\n"
            "       </FilesMatch>\n\n"
            "   nginx:\n"
            "       location ~ /\\.env { deny all; return 404; }\n\n"
            "4. Review access logs for prior requests to the path, to establish whether "
            "disclosure already occurred and when."
        ),
        best_practices=(
            "Set the document root to the public directory only. Keep .env out of "
            "version control. Prefer a secret manager over files on disk where the "
            "hosting platform offers one."
        ),
        verification_steps=(
            "curl -sI https://example.com/.env\n\n"
            "Expect 403 or 404. A 200 means the file is still being served."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-538", "CWE-200"),
        external=("https://owasp.org/www-project-web-security-testing-guide/",),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
    # ── Cookie Security ───────────────────────────────────────────────
    _article(
        "COK-001",
        "KB-COK-001",
        "Cookie Sent Without the Secure Flag",
        summary="A cookie is set without `Secure`, so the browser will also send it over plain HTTP.",
        technical_explanation=(
            "The `Secure` attribute tells the browser to send a cookie only over HTTPS. "
            "Without it, the cookie travels with any request to an http:// URL on the "
            "domain — a hardcoded image, a mistyped link, a resource an attacker injected "
            "on a shared network — in cleartext, where anyone on the path can read it.\n\n"
            "For a session cookie this is the session itself, handed over with no "
            "interaction from the user and no sign that anything happened.\n\n"
            "HSTS reduces the exposure and does not remove it. The first visit before the "
            "policy is cached is unprotected, and a subdomain outside the policy stays "
            "unprotected permanently."
        ),
        remediation=(
            "1. Add the Secure attribute wherever the cookie is set.\n\n"
            "   PHP:\n"
            "       session_set_cookie_params(['secure' => true, 'httponly' => true, "
            "'samesite' => 'Lax']);\n\n"
            "   WordPress (wp-config.php):\n"
            "       define('FORCE_SSL_ADMIN', true);\n\n"
            "2. If a proxy or CDN terminates TLS, confirm the application knows the "
            "request was HTTPS — otherwise the framework omits Secure because it believes "
            "the connection is plaintext. This is the usual cause on a site that already "
            "redirects to HTTPS.\n\n"
            "3. Add HSTS as well, so the browser never attempts the plaintext request in "
            "the first place."
        ),
        short_description="A cookie is missing the Secure attribute.",
        business_risk=(
            "A session cookie readable on the network allows account takeover without a "
            "password. For a site handling customer data, that is a reportable breach."
        ),
        security_risk=(
            "Any plaintext request to the domain discloses the cookie to a network "
            "observer. On shared or public Wi-Fi that observer is anyone."
        ),
        verification_steps=(
            "curl -sI https://example.com/ | grep -i set-cookie\n\n"
            "Every Set-Cookie line should contain Secure."
        ),
        best_practices=(
            "Set Secure, HttpOnly and SameSite together — they defend different attacks "
            "and cost nothing to combine. Prefer the framework's session configuration "
            "over setting headers by hand, so every cookie inherits the same defaults."
        ),
        common_causes=(
            "TLS terminated at a proxy without forwarding the scheme, so the application "
            "believes the request was plaintext. Cookies set by plugins that predate "
            "widespread HTTPS. Development configuration deployed unchanged."
        ),
        owasp=("A05:2021", "A02:2021"),
        cwe=("CWE-614", "CWE-311"),
        external=(
            "https://developer.mozilla.org/docs/Web/HTTP/Headers/Set-Cookie",
            "https://owasp.org/www-community/controls/SecureCookieAttribute",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "COK-002",
        "KB-COK-002",
        "Cookie Sent Without the HttpOnly Flag",
        summary="A cookie is set without `HttpOnly`, so page scripts can read its value.",
        technical_explanation=(
            "`HttpOnly` hides a cookie from `document.cookie`. Without it, any JavaScript "
            "running on the page can read the value and send it anywhere.\n\n"
            "That is what turns a cross-site scripting flaw from defacement into account "
            "takeover. The flaw might be in the theme, in a plugin, or in an analytics "
            "snippet somebody pasted in — a WordPress site typically runs code from a "
            "dozen sources, and any one of them is enough.\n\n"
            "The flag does not prevent the flaw. It removes the most valuable thing the "
            "flaw can reach."
        ),
        remediation=(
            "1. Add HttpOnly wherever the cookie is set.\n\n"
            "   PHP:\n"
            "       session_set_cookie_params(['httponly' => true, 'secure' => true, "
            "'samesite' => 'Lax']);\n\n"
            "   nginx, for a cookie set upstream:\n"
            "       proxy_cookie_flags ~ secure httponly samesite=lax;\n\n"
            "2. If a script genuinely needs to read a value, split it: keep the session "
            "identifier in an HttpOnly cookie and expose only the non-sensitive part.\n\n"
            "3. Check cookies set by plugins as well as by the application — they are set "
            "by separate code and often miss the flag."
        ),
        short_description="A cookie is missing the HttpOnly attribute.",
        business_risk=(
            "One cross-site scripting flaw anywhere on the site becomes a session theft "
            "rather than a cosmetic defect."
        ),
        security_risk=(
            "Any script on the page — first-party, plugin, or injected — can read the "
            "cookie and exfiltrate it."
        ),
        verification_steps=(
            "curl -sI https://example.com/ | grep -i set-cookie\n\n"
            "Session cookies should contain HttpOnly."
        ),
        best_practices=(
            "Treat HttpOnly as the default and justify each exception, rather than the "
            "other way round. Review it whenever a new plugin sets a cookie."
        ),
        common_causes=(
            "A framework default left unchanged. A cookie originally read by client-side "
            "code whose consumer has since been removed. Plugins setting cookies directly "
            "with setcookie() and omitting the flags."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1004",),
        external=(
            "https://owasp.org/www-community/HttpOnly",
            "https://developer.mozilla.org/docs/Web/HTTP/Cookies",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "COK-003",
        "KB-COK-003",
        "Cookie Sent Without a SameSite Attribute",
        summary="A cookie is set without `SameSite`, leaving cross-site request protection to the browser default.",
        technical_explanation=(
            "`SameSite` controls whether a cookie accompanies a request that another site "
            "originated. It is the cross-site request forgery defence that needs no token "
            "and no code change.\n\n"
            "Current browsers default an absent attribute to `Lax`, so the protection is "
            "usually present — but it is the browser's decision rather than the site's, it "
            "varies by browser and version, and older clients default to `None`. Setting "
            "it explicitly is what makes the behaviour yours.\n\n"
            "`SameSite=None` without `Secure` is the more serious case: the specification "
            "requires the two together, and a browser seeing `None` alone rejects the "
            "cookie entirely. That configuration is both unsafe and usually broken."
        ),
        remediation=(
            "1. Set SameSite=Lax unless the cookie is genuinely needed cross-site.\n\n"
            "   PHP:\n"
            "       session_set_cookie_params(['samesite' => 'Lax', 'secure' => true, "
            "'httponly' => true]);\n\n"
            "2. Use Strict for cookies that should never accompany an inbound link — an "
            "administrative session, for example. Be aware that a user following a link "
            "from email will arrive logged out.\n\n"
            "3. If a cookie must work in a third-party context — an embedded widget or a "
            "payment iframe — use SameSite=None AND Secure together. Neither works "
            "without the other."
        ),
        short_description="A cookie is missing an explicit SameSite attribute.",
        business_risk=(
            "A logged-in user visiting an attacker's page can be made to perform actions "
            "on your site without knowing."
        ),
        security_risk=(
            "Cross-site request forgery against any state-changing endpoint that relies on "
            "the cookie for authentication."
        ),
        verification_steps=(
            "curl -sI https://example.com/ | grep -i set-cookie\n\n"
            "Each line should contain SameSite=Lax or SameSite=Strict, or SameSite=None "
            "alongside Secure."
        ),
        best_practices=(
            "Lax is the right default for a session cookie. Reserve None for cookies with "
            "a demonstrated cross-site requirement, and pair it with Secure every time."
        ),
        common_causes=(
            "Configuration written before SameSite was widely supported. A cookie set for "
            "an embedded context that no longer exists. Relying on the browser default "
            "because it currently happens to be safe."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-1275", "CWE-352"),
        external=(
            "https://developer.mozilla.org/docs/Web/HTTP/Headers/Set-Cookie/SameSite",
            "https://owasp.org/www-community/attacks/csrf",
        ),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "COK-004",
        "KB-COK-004",
        "Cookie Scope or Lifetime Wider Than Necessary",
        summary="A cookie is readable by more hosts, or lives longer, than its purpose requires.",
        technical_explanation=(
            "These are the cookie problems that survive a Secure/HttpOnly/SameSite "
            "audit.\n\n"
            "A Domain attribute broader than the host that set it shares the cookie with "
            "every subdomain. A session scoped to example.com rather than app.example.com "
            "is readable by the marketing site, the staging host, and anything else on the "
            "domain — including whatever a subdomain takeover would put there.\n\n"
            "A credential cookie that persists for years is a live credential on a shared "
            "computer long after the user has stopped thinking about the site. It also "
            "widens the window in which a stolen cookie remains useful.\n\n"
            "Neither is automatically wrong, which is why this finding carries medium "
            "confidence: a product genuinely spanning several subdomains needs the wider "
            "Domain. What it should not be is accidental."
        ),
        remediation=(
            "1. Remove the Domain attribute unless subdomains genuinely need the cookie. "
            "Omitting it scopes the cookie to the exact host that set it, which is the "
            "safe default.\n\n"
            "2. If subdomains do need it, confirm that every one of them is trusted and "
            "under your control — including any that a hosting provider may point "
            "elsewhere.\n\n"
            "3. Shorten the lifetime of credential cookies. A session cookie with no "
            "Expires or Max-Age ends when the browser closes, which is the safest option; "
            "a remember-me cookie rarely needs more than thirty days.\n\n"
            "4. Use the __Host- name prefix for cookies that should never be shared. A "
            "browser will only accept it when the cookie is Secure, has Path=/, and has no "
            "Domain — so the protection is enforced rather than configured."
        ),
        short_description="A cookie is scoped to more hosts, or lives longer, than it needs.",
        business_risk=(
            "A cookie shared across subdomains is only as secure as the least secure "
            "subdomain, which is frequently one nobody maintains."
        ),
        security_risk=(
            "Subdomain compromise or takeover exposes the cookie. A long-lived credential "
            "remains valid long after a device has changed hands."
        ),
        verification_steps=(
            "curl -sI https://example.com/ | grep -i set-cookie\n\n"
            "Check the Domain attribute against the host, and Max-Age against the purpose."
        ),
        best_practices=(
            "Scope to the narrowest host that works. Prefer session cookies for "
            "authentication and a separate, shorter-lived token for remember-me. Consider "
            "the __Host- prefix, which makes the scoping unforgeable."
        ),
        common_causes=(
            "A Domain set during a subdomain migration and never narrowed. A "
            "remember-me duration copied from an example. Multisite configuration sharing "
            "cookies across a network by default."
        ),
        owasp=("A05:2021",),
        cwe=("CWE-565", "CWE-539"),
        external=(
            "https://developer.mozilla.org/docs/Web/HTTP/Headers/Set-Cookie",
            "https://datatracker.ietf.org/doc/html/rfc6265#section-4.1.2.3",
        ),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    # ── WordPress ─────────────────────────────────────────────────────
    _article(
        "WP-001",
        "KB-WP-001",
        "WordPress Detected",
        summary="The site is running WordPress. This is a fact, not a fault.",
        technical_explanation=(
            "InspectWP identified WordPress from the homepage alone — asset paths under "
            "wp-content and wp-includes, the REST API link, the generator meta tag, or "
            "headers WordPress adds.\n\n"
            "Running WordPress is not a weakness. It is recorded because it determines "
            "which other checks apply, and because a report listing WordPress findings "
            "without ever stating that the site IS WordPress reads as an assumption "
            "rather than an observation."
        ),
        remediation=(
            "No action is required. If you would prefer the platform to be less obvious, "
            "removing the generator meta tag and versioned asset query strings makes "
            "casual identification harder — see KB-WP-002.\n\n"
            "Treat that as tidiness rather than security. Anyone determined enough to "
            "attack the site will identify WordPress from the asset paths regardless."
        ),
        short_description="The site runs WordPress.",
        business_risk="None on its own.",
        security_risk=(
            "Knowing the platform narrows an attacker's search, but WordPress is "
            "identifiable from markup that cannot practically be removed."
        ),
        verification_steps="curl -s https://example.com/ | grep -Eo 'wp-(content|includes)'",
        best_practices=(
            "Keep core, themes and plugins current. Platform obscurity is not a control; "
            "patching is."
        ),
        owasp=(),
        cwe=("CWE-200",),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=0,
        fix_difficulty="easy",
    ),
    _article(
        "WP-003",
        "KB-WP-003",
        "XML-RPC Enabled",
        summary="xmlrpc.php is reachable, which removes rate limiting from two attacks.",
        technical_explanation=(
            "XML-RPC is a legacy remote interface, largely superseded by the REST API. It "
            "is not a vulnerability, but it weakens two defences.\n\n"
            "system.multicall packs many operations into one HTTP request. A login "
            "throttle that counts requests sees one request carrying hundreds of password "
            "attempts, so the throttle counts one.\n\n"
            "pingback.ping asks the site to fetch a URL you specify. That makes the site a "
            "reflector for requests aimed at a third party — participation in someone "
            "else's attack, from your IP address and your bandwidth."
        ),
        remediation=(
            "1. If nothing uses it, block it at the web server, which costs no PHP:\n\n"
            "   Apache:\n"
            '       <Files "xmlrpc.php">\n'
            "           Require all denied\n"
            "       </Files>\n\n"
            "   nginx:\n"
            "       location = /xmlrpc.php { deny all; return 404; }\n\n"
            "2. If something does use it — the classic mobile app, or Jetpack — disable "
            "just the dangerous method instead:\n\n"
            "       add_filter('xmlrpc_methods', function ($methods) {\n"
            "           unset($methods['pingback.ping']);\n"
            "           return $methods;\n"
            "       });\n\n"
            "3. Check what actually calls it before blocking. Jetpack and some backup "
            "plugins depend on XML-RPC, and blocking it silently breaks them."
        ),
        short_description="The XML-RPC endpoint is publicly reachable.",
        business_risk=(
            "Credential attacks proceed faster than your login throttling suggests, and "
            "the site can be enlisted in attacks on others."
        ),
        security_risk=(
            "Amplified brute-force via system.multicall; outbound request reflection via "
            "pingback.ping."
        ),
        verification_steps=(
            "curl -s https://example.com/xmlrpc.php\n\n"
            "A blocked endpoint returns 403 or 404. If it answers 'XML-RPC server accepts "
            "POST requests only', it is still enabled."
        ),
        best_practices=(
            "Disable it unless a specific integration needs it. If one does, disable "
            "pingback and keep the rest."
        ),
        common_causes="Enabled by default in WordPress and rarely reviewed.",
        owasp=("A05:2021",),
        cwe=("CWE-16",),
        external=(
            "https://wordpress.org/documentation/article/hardening-wordpress/",
            "https://developer.wordpress.org/apis/xml-rpc/",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "WP-004",
        "KB-WP-004",
        "REST API User Enumeration",
        summary="The REST API publishes your usernames to anyone.",
        technical_explanation=(
            "/wp-json/wp/v2/users returns the site's authors, and each entry's slug is the "
            "username. WordPress serves this by design so themes can list contributors.\n\n"
            "For a magazine that is a feature. For most sites it turns password guessing "
            "from two unknowns into one: an attacker stops guessing who and guesses only "
            "what. It also identifies the administrator, which is the account they will "
            "target."
        ),
        remediation=(
            "1. Restrict the endpoint to authenticated callers:\n\n"
            "       add_filter('rest_endpoints', function ($endpoints) {\n"
            "           if (isset($endpoints['/wp/v2/users'])) {\n"
            "               unset($endpoints['/wp/v2/users']);\n"
            "           }\n"
            "           return $endpoints;\n"
            "       });\n\n"
            "   Check first whether your theme uses the endpoint for an author page.\n\n"
            "2. Block author archive enumeration too, which discloses the same names "
            "through /?author=1:\n\n"
            "       add_action('template_redirect', function () {\n"
            "           if (is_author()) { wp_redirect(home_url(), 301); exit; }\n"
            "       });\n\n"
            "3. Use display names that differ from login names, so a disclosed author "
            "name is not also a username.\n\n"
            "4. Enable two-factor authentication. Once a username is known — and it "
            "usually can be — the password is the only thing left."
        ),
        short_description="Usernames are published through the REST API.",
        business_risk=(
            "Credential attacks become materially easier, and the administrator account "
            "is identified for the attacker."
        ),
        security_risk="Half of every credential pair is disclosed without authentication.",
        verification_steps=(
            "curl -s https://example.com/wp-json/wp/v2/users\n\n"
            "Expect 401 or an empty array. A list containing slug values is the disclosure."
        ),
        best_practices=(
            "Assume usernames will leak eventually and defend the password: two-factor "
            "authentication and login throttling matter more than concealment."
        ),
        common_causes="WordPress default. Author archives enabled by the theme.",
        owasp=("A01:2021",),
        cwe=("CWE-200",),
        external=(
            "https://developer.wordpress.org/rest-api/reference/users/",
            "https://owasp.org/www-community/attacks/Brute_force_attack",
        ),
        estimated_fix_minutes=30,
        fix_difficulty="moderate",
    ),
    _article(
        "WP-005",
        "KB-WP-005",
        "Directory Listing Enabled",
        summary="A WordPress directory is served as a browsable index of its contents.",
        technical_explanation=(
            "With no index file and no explicit configuration, many web servers respond to "
            "a directory request with a listing of everything inside it.\n\n"
            "For /wp-content/uploads/ that is every file ever uploaded, including files "
            "nobody linked to — draft attachments, exported spreadsheets, a database dump "
            "someone left there once. For /wp-content/plugins/ it is the plugin inventory, "
            "which is otherwise something an attacker has to guess at."
        ),
        remediation=(
            "1. Disable indexing at the server.\n\n"
            "   Apache, in .htaccess or the virtual host:\n"
            "       Options -Indexes\n\n"
            "   nginx, in the server or location block:\n"
            "       autoindex off;\n\n"
            "2. Review what the listing exposed before you close it. Anything that should "
            "not have been public is now known to have been public, and the remedy for "
            "that file is different from the remedy for the listing.\n\n"
            "3. Move genuinely private files out of the web root entirely. A directory "
            "index is one way they leak; a guessed filename is another, and only "
            "relocation addresses both."
        ),
        short_description="A directory is browsable.",
        business_risk=(
            "Files never intended for publication become discoverable without any "
            "vulnerability being exploited."
        ),
        security_risk=(
            "Inventory disclosure: uploads, plugin names and versions, backups left in "
            "place."
        ),
        verification_steps=(
            "curl -s https://example.com/wp-content/uploads/\n\n"
            "Expect 403 or a redirect. An HTML list of filenames is the finding."
        ),
        best_practices=(
            "Disable indexing globally rather than per directory, so a new directory is "
            "covered by default."
        ),
        common_causes=(
            "Server defaults. An index.php removed during a migration. A directory created "
            "by a plugin outside the paths the hardening covered."
        ),
        owasp=("A01:2021",),
        cwe=("CWE-548",),
        external=(
            "https://owasp.org/www-project-web-security-testing-guide/",
            "https://httpd.apache.org/docs/current/mod/core.html#options",
        ),
        estimated_fix_minutes=15,
        fix_difficulty="easy",
    ),
    _article(
        "WP-006",
        "KB-WP-006",
        "Readme File Accessible",
        summary="WordPress ships readme.html, which names the version to anyone.",
        technical_explanation=(
            "/readme.html is part of a WordPress install and states the version in plain "
            "text. It serves no purpose on a live site — it is documentation for whoever "
            "installed it, and they have already finished.\n\n"
            "It is reported separately from the version disclosure in KB-WP-002 because "
            "the fix is different: that one is a tag to remove, this one is a file to "
            "delete. Treating them as one finding means doing half the work and believing "
            "it is done."
        ),
        remediation=(
            "1. Delete the file:\n\n"
            "       rm /path/to/wordpress/readme.html\n\n"
            "2. Expect it to come back. A core update restores it, so either add the "
            "deletion to your deployment process or block the path at the server:\n\n"
            "   nginx:\n"
            "       location = /readme.html { deny all; return 404; }\n\n"
            "3. Delete license.txt at the same time — see KB-WP-007. It is the same "
            "housekeeping and the same update restores it."
        ),
        short_description="readme.html is publicly readable.",
        business_risk="Contributes to version disclosure; no direct impact alone.",
        security_risk="Confirms WordPress and names the version without authentication.",
        verification_steps=(
            "curl -sI https://example.com/readme.html\n\n"
            "Expect 403 or 404."
        ),
        best_practices=(
            "Automate the deletion in your deployment, since a core update puts it back."
        ),
        common_causes="Default installation, never tidied. Restored by a core update.",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=5,
        fix_difficulty="easy",
    ),
    _article(
        "WP-007",
        "KB-WP-007",
        "License File Accessible",
        summary="WordPress ships license.txt, which confirms the platform.",
        technical_explanation=(
            "/license.txt is the GPL text WordPress distributes. It is identical on every "
            "install and discloses nothing beyond confirming that the site is WordPress.\n\n"
            "It is reported because of what it indicates rather than what it contains: "
            "core files deployed and never cleaned up. That is the same housekeeping gap "
            "that leaves readme.html and wp-admin/install.php in place, and those do "
            "matter."
        ),
        remediation=(
            "1. Delete the file:\n\n"
            "       rm /path/to/wordpress/license.txt\n\n"
            "2. A core update will restore it, so block the path or automate the removal "
            "in your deployment.\n\n"
            "3. Treat this as a prompt to check the rest: readme.html, "
            "wp-admin/install.php, and any wp-config backup left beside the original."
        ),
        short_description="license.txt is publicly readable.",
        business_risk="Negligible on its own.",
        security_risk=(
            "Confirms the platform, and indicates a default install that was never "
            "hardened."
        ),
        verification_steps="curl -sI https://example.com/license.txt",
        best_practices="Remove it with readme.html as one deployment step.",
        common_causes="Default installation, never tidied.",
        owasp=("A05:2021",),
        cwe=("CWE-200",),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=5,
        fix_difficulty="easy",
    ),
    _article(
        "WP-008",
        "KB-WP-008",
        "Debug Log Accessible",
        summary="wp-content/debug.log is readable over HTTP, and PHP logs leak a great deal.",
        technical_explanation=(
            "WP_DEBUG_LOG writes PHP errors to wp-content/debug.log — a path inside the "
            "web root, which the server serves like any other file.\n\n"
            "PHP error output is not sanitised. It routinely contains absolute filesystem "
            "paths, SQL fragments including query values, POST data, API keys passed as "
            "function arguments, and the stack of whatever was executing. The file grows "
            "for as long as debugging stays on.\n\n"
            "The usual history is ordinary: a developer enabled debugging to diagnose a "
            "problem, fixed the problem, and left the setting."
        ),
        remediation=(
            "1. Turn debug logging off in wp-config.php:\n\n"
            "       define('WP_DEBUG', false);\n"
            "       define('WP_DEBUG_LOG', false);\n"
            "       define('WP_DEBUG_DISPLAY', false);\n\n"
            "2. Delete the existing log. Turning logging off does not remove what has "
            "already been written, and the file remains readable.\n\n"
            "       rm wp-content/debug.log\n\n"
            "3. If you need logging on a live site, write it outside the web root:\n\n"
            "       define('WP_DEBUG_LOG', '/var/log/wordpress/debug.log');\n\n"
            "4. Block the path as defence in depth:\n\n"
            "   nginx:\n"
            "       location ~* /wp-content/debug\\.log { deny all; return 404; }\n\n"
            "5. Treat what the log contained as disclosed. If it held database errors "
            "with query values, or an API key, rotate the credential."
        ),
        short_description="A PHP debug log is publicly readable.",
        business_risk=(
            "Whatever the site logged is public. That commonly includes customer data in "
            "query fragments and credentials passed as arguments."
        ),
        security_risk=(
            "Path disclosure, database structure, and frequently secrets — all without "
            "authentication."
        ),
        verification_steps=(
            "curl -sI https://example.com/wp-content/debug.log\n\n"
            "Expect 403 or 404. Any 200 with content is the finding."
        ),
        best_practices=(
            "Never write logs inside the web root. Treat a leaked log as a disclosure of "
            "everything in it, not merely as a misconfiguration."
        ),
        common_causes=(
            "Debugging enabled to diagnose a problem and never disabled. A staging "
            "configuration deployed to production unchanged."
        ),
        owasp=("A01:2021", "A09:2021"),
        cwe=("CWE-532",),
        external=(
            "https://wordpress.org/documentation/article/debugging-in-wordpress/",
            "https://owasp.org/www-project-top-ten/",
        ),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    _article(
        "WP-009",
        "KB-WP-009",
        "wp-config Backup Detected",
        summary="A backup copy of wp-config.php is served as plain text, exposing the database credentials.",
        technical_explanation=(
            "wp-config.php holds the database name, host, username and password, plus the "
            "authentication salts that sign session cookies.\n\n"
            "PHP never serves the original because the interpreter executes it. Rename it "
            "to wp-config.php.bak or .save and the extension no longer maps to PHP — so "
            "the server sends the source, credentials included, to anyone who asks.\n\n"
            "This is the most severe finding this scanner produces, and it is almost never "
            "caused by an attack. It is caused by an editor writing a backup, or by "
            "someone taking a copy before a change and forgetting it."
        ),
        remediation=(
            "1. Delete the file immediately:\n\n"
            "       rm wp-config.php.bak wp-config.php.save\n\n"
            "2. TREAT THE CREDENTIALS AS COMPROMISED. The file was publicly readable; you "
            "cannot know who read it. Change the database password and update wp-config.php.\n\n"
            "3. Regenerate the authentication salts at "
            "https://api.wordpress.org/secret-key/1.1/salt/ and replace them in "
            "wp-config.php. This invalidates every existing session, including any an "
            "attacker holds.\n\n"
            "4. Review database and access logs for connections you cannot account for.\n\n"
            "5. Block the pattern at the server so the next backup is not served:\n\n"
            "   nginx:\n"
            "       location ~* wp-config\\.php.+ { deny all; return 404; }\n\n"
            "6. Stop editing configuration files in place on the server. Edit locally and "
            "deploy, so no backup is ever written into the web root."
        ),
        short_description="A readable wp-config backup exposes the database credentials.",
        business_risk=(
            "Complete database compromise: customer data, orders, users. On shared hosting "
            "frequently more than one site's."
        ),
        security_risk=(
            "Database credentials and authentication salts disclosed to unauthenticated "
            "visitors. Full read and write access to the database."
        ),
        verification_steps=(
            "curl -sI https://example.com/wp-config.php.bak\n"
            "curl -sI https://example.com/wp-config.php.save\n\n"
            "Both must return 403 or 404."
        ),
        best_practices=(
            "Never create backups inside the web root. Use version control and deployment "
            "rather than in-place edits. Consider moving wp-config.php one directory above "
            "the web root, which WordPress supports."
        ),
        common_causes=(
            "An editor's automatic backup. A manual copy taken before a change. A migration "
            "that copied the whole directory including working files."
        ),
        owasp=("A01:2021", "A05:2021"),
        cwe=("CWE-530", "CWE-538"),
        external=(
            "https://wordpress.org/documentation/article/editing-wp-config-php/",
            "https://owasp.org/www-community/vulnerabilities/Information_exposure_through_query_strings_in_url",
        ),
        estimated_fix_minutes=60,
        fix_difficulty="moderate",
    ),
    _article(
        "WP-010",
        "KB-WP-010",
        "Installation Files Exposed",
        summary="wp-admin/install.php is still reachable, which is either a version leak or a takeover.",
        technical_explanation=(
            "Which of two things this means depends on the state of the site, and both are "
            "bad.\n\n"
            "On a finished install, install.php reports that WordPress is already installed "
            "and names the version — a disclosure equivalent to readme.html.\n\n"
            "On an UNFINISHED one — a fresh deployment, a restored backup whose database "
            "did not come with it, a staging copy pointed at an empty database — the page "
            "offers to configure the site. Whoever reaches it first chooses the "
            "administrator username and password. That is a complete takeover requiring no "
            "vulnerability and no skill.\n\n"
            "InspectWP does not submit the form, so it cannot tell you which case applies. "
            "Check that yourself, and check it first."
        ),
        remediation=(
            "1. Confirm which case you are in by opening the page. If it offers a setup "
            "form, the site is unconfigured and anyone can claim it — treat that as "
            "urgent.\n\n"
            "2. Block the installer at the server once installation is complete:\n\n"
            "   Apache:\n"
            '       <Files "install.php">\n'
            "           Require all denied\n"
            "       </Files>\n\n"
            "   nginx:\n"
            "       location = /wp-admin/install.php { deny all; return 404; }\n"
            "       location = /wp-admin/setup-config.php { deny all; return 404; }\n\n"
            "3. Do not simply delete the file. A core update restores it, so a server rule "
            "outlasts a deletion.\n\n"
            "4. If the site was unconfigured, assume someone may have completed the "
            "installation. Verify the administrator accounts before doing anything else."
        ),
        short_description="The WordPress installer is publicly reachable.",
        business_risk=(
            "On an unconfigured site, anyone can take ownership. On a configured one, the "
            "version is disclosed."
        ),
        security_risk=(
            "Site takeover where installation is incomplete; version disclosure otherwise."
        ),
        verification_steps=(
            "curl -sI https://example.com/wp-admin/install.php\n\n"
            "Expect 403 or 404 on a live site."
        ),
        best_practices=(
            "Block installer paths in the server configuration as part of deployment, so "
            "the protection survives core updates."
        ),
        common_causes=(
            "Installation completed but never hardened. A staging copy deployed with no "
            "database. A restored backup whose database restore failed."
        ),
        owasp=("A01:2021", "A05:2021"),
        cwe=("CWE-200", "CWE-284"),
        external=("https://wordpress.org/documentation/article/hardening-wordpress/",),
        estimated_fix_minutes=20,
        fix_difficulty="easy",
    ),
    # ── SSL/TLS ───────────────────────────────────────────────────────
    _article(
        "WP-011",
        "KB-WP-011",
        "WordPress Plugins Detected",
        summary="The plugins your site publishes in its own page source, with the versions their assets advertise.",
        technical_explanation=(
            "WordPress serves plugin assets from predictable public paths — "
            "/wp-content/plugins/<name>/ — and appends the plugin's version to each "
            "URL. Every one of those addresses is written into your homepage for a "
            "browser to fetch, so anyone viewing the page source can read the same "
            "list InspectWP just did.\n\n"
            "This is not a weakness. It is the context that makes the rest of the "
            "report actionable: most WordPress compromises arrive through a plugin "
            "rather than through core, so knowing which plugins are installed and "
            "what versions they claim turns 'keep your plugins updated' into a list "
            "of specific things to check.\n\n"
            "TWO LIMITS WORTH UNDERSTANDING. The list is a floor, not a census — a "
            "plugin with no front-end assets, which includes most security and "
            "backup plugins, publishes nothing on the homepage and does not appear "
            "here. And the version comes from the asset's query string, which "
            "WordPress defaults to the plugin version but which a plugin may set to "
            "anything. Treat both as observations rather than as an audit."
        ),
        remediation=(
            "There is nothing to fix here. The useful actions are:\n\n"
            "1. Check each plugin listed against its current release. Plugins, then "
            "themes, then core, is the order in which WordPress sites are actually "
            "attacked.\n\n"
            "2. Remove plugins you do not use. Deactivating is not enough — a "
            "deactivated plugin's files are still on disk and still reachable, and "
            "several notable vulnerabilities have been exploitable in plugins that "
            "were switched off.\n\n"
            "3. If you would rather not advertise versions, remove the query string "
            "from asset URLs:\n\n"
            "       add_filter('script_loader_src', fn($src) => remove_query_arg('ver', $src));\n"
            "       add_filter('style_loader_src', fn($src) => remove_query_arg('ver', $src));\n\n"
            "   Understand what this buys: it slows down casual scanning and does "
            "nothing against anyone who looks at the plugin's own files. Update "
            "first; hide second.\n\n"
            "4. Turn on automatic updates for plugins you trust, under Plugins in "
            "the admin. The risk of an unattended update is almost always smaller "
            "than the risk of an unpatched one."
        ),
        short_description="The plugins visible in your page source, with versions.",
        business_risk=(
            "An outdated plugin with a public advisory is the most common route "
            "into a WordPress site. Publishing versions tells an attacker which "
            "advisories to read."
        ),
        security_risk=(
            "Plugin and version disclosure lets an attacker match your installation "
            "against known vulnerabilities without probing the site further."
        ),
        verification_steps=(
            "curl -s https://example.com/ | grep -Eo 'wp-content/plugins/[^/]+' | sort -u\n\n"
            "The same list this finding reports."
        ),
        best_practices=(
            "Fewer plugins is better security. Delete what you do not use rather "
            "than deactivating it, and prefer plugins with a recent release and an "
            "active maintainer."
        ),
        common_causes="WordPress default behaviour — the paths and versions are how it loads assets.",
        owasp=("A06:2021",),
        cwe=("CWE-200", "CWE-1104"),
        external=(
            "https://wordpress.org/documentation/article/manage-plugins/",
            "https://owasp.org/www-project-top-ten/2021/A06_2021-Vulnerable_and_Outdated_Components",
        ),
        estimated_fix_minutes=0,
        fix_difficulty="easy",
    ),
    _article(
        "WP-012",
        "KB-WP-012",
        "WordPress Theme Detected",
        summary="The active theme, its parent if it has one, and whether customisations are protected from updates.",
        technical_explanation=(
            "WordPress enqueues the active theme's style.css and continues serving "
            "the parent theme's assets when a child theme is in use. Two theme names "
            "in the page source with one stylesheet between them is what identifies a "
            "child theme.\n\n"
            "WHY THE CHILD-THEME ANSWER MATTERS. Editing a parent theme directly "
            "works until that theme updates, at which point every change is "
            "overwritten. That is not a security problem by itself — it becomes one "
            "reliably, because the usual response to losing customisations is to stop "
            "updating the theme. An unmaintained theme is among the most common ways "
            "a WordPress site is compromised, and it arrives through this exact "
            "sequence.\n\n"
            "Any additional theme still serving assets is also listed. An inactive "
            "theme's files remain on disk and remain reachable, so it still needs "
            "updating — or deleting."
        ),
        remediation=(
            "1. If you have customised a theme and no child theme is reported, "
            "create one before the next update. Two files are enough:\n\n"
            "       /wp-content/themes/yourtheme-child/style.css\n"
            "       /*\n"
            "        Theme Name: Your Theme Child\n"
            "        Template: yourtheme\n"
            "       */\n\n"
            "       /wp-content/themes/yourtheme-child/functions.php\n"
            "       <?php\n"
            "       add_action('wp_enqueue_scripts', function () {\n"
            "           wp_enqueue_style('parent', get_parent_theme_file_uri('style.css'));\n"
            "       });\n\n"
            "   Then move your customisations into it and activate it.\n\n"
            "2. Delete themes you are not using. A default theme kept for emergencies "
            "is reasonable; three abandoned ones are three things to patch.\n\n"
            "3. Keep the PARENT theme updated. A child theme does not receive "
            "security fixes — the parent does, and the child exists so that updating "
            "it is safe.\n\n"
            "4. If your theme came from outside the WordPress directory, confirm it "
            "still has a maintainer. An abandoned commercial theme is the hardest "
            "case to fix later."
        ),
        short_description="The active theme, its parent, and any others still serving assets.",
        business_risk=(
            "A theme that cannot be updated without losing your site's design tends "
            "not to be updated at all, and an unmaintained theme is a common route "
            "to compromise."
        ),
        security_risk=(
            "Theme and version disclosure aids targeting. An unused theme left on "
            "disk remains exploitable whether or not it is active."
        ),
        verification_steps=(
            "curl -s https://example.com/ | grep -Eo 'wp-content/themes/[^/]+' | sort -u"
        ),
        best_practices=(
            "Customise through a child theme, keep the parent updated, and delete "
            "themes you do not use rather than leaving them deactivated."
        ),
        common_causes=(
            "Customisation applied directly to a parent theme. Themes installed while "
            "evaluating options and never removed."
        ),
        owasp=("A06:2021",),
        cwe=("CWE-200", "CWE-1104"),
        external=(
            "https://developer.wordpress.org/themes/advanced-topics/child-themes/",
            "https://wordpress.org/documentation/article/manage-themes/",
        ),
        estimated_fix_minutes=45,
        fix_difficulty="moderate",
    ),
]
