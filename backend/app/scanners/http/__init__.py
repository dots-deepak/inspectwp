"""Scanner HTTP client framework.

PURPOSE
    One bounded, SSRF-checked HTTP client that every scanner module shares.

WHY IT EXISTS
    SCANNER_MODULES.md §3 requires every module to "Perform passive analysis
    only", "Produce evidence", and "Avoid duplicate requests". None of those
    are achievable if each module builds its own client:

      * a module with its own client bypasses the per-hop SSRF revalidation in
        INPUT_VALIDATION.md §6.7, which is the control that stops a redirect
        becoming a fresh attacker-chosen target
      * evidence would be shaped differently per module, so a finding's
        provenance would depend on which module produced it
      * two modules fetching the homepage would issue two requests to a third
        party's server, which the per-domain ceiling exists to bound

    So the client is shared, the response object is one type, and the request
    cache is per scan.

RELATIONSHIP TO `app/utils/http_fetch.py`
    That module is Step 8's verification fetcher: one URL, tight bounds, a
    single purpose. This package GENERALISES it rather than replacing it —
    same SSRF validation, wider configuration, a richer response, and retry.

    `http_fetch` is deliberately left in place: verification's bounds are
    stricter than a scan's, and collapsing them would loosen verification to
    suit the scanner.

FUTURE MODULES THAT WILL USE IT
    Step 11's technology detection reads `HTTPResponse.headers`, `.cookies`,
    and `.body`. Step 12's HTTP scanner reads `.redirect_chain`, `.timing`,
    and `.protocol`. Step 13's SSL scanner reads `.tls`. Every rule in Steps
    16-17 reads evidence this package collected.
"""
