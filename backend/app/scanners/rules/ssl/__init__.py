"""SSL/TLS rules — SSL-001, with SSL-002 to SSL-007 pending a collector.

WHAT IS HERE
    SSL-001 only. It reads the scheme probe the server collector already makes,
    so it needs nothing new and adds no requests.

WHY THE OTHER SIX ARE NOT HERE, AND WHAT THEY NEED
    SSL-002 (invalid), SSL-003 (expired), SSL-006 (self-signed) and SSL-007
    (chain issues) all describe a certificate the scanner CANNOT CURRENTLY SEE,
    for a reason that is worth stating plainly:

        The HTTP client verifies certificates. A site with an expired, self-signed
        or mis-chained certificate makes the connection FAIL — so the scan has no
        response, no certificate, and nothing to report beyond "unreachable".

    Observing those four therefore requires a deliberate second handshake with
    verification disabled, purely to read the certificate the client would
    otherwise refuse. That is still passive — a handshake sends no request and
    asks for no resource — but it is the first place this scanner would switch
    off a security control on purpose, and it deserves an explicit decision rather
    than arriving inside a rule.

    SSL-004 (weak TLS version) and SSL-005 (weak ciphers) need something further:
    the connection reports what was NEGOTIATED, which is the best both sides
    agreed on. Learning that a server still ACCEPTS TLS 1.0 means offering only
    TLS 1.0 and seeing whether it answers — one deliberate handshake per version
    tested. `HTTPResponse.tls` already records the negotiated protocol and cipher,
    so a weak NEGOTIATED version is reportable today; a weak SUPPORTED one is not.

    Both are recorded in `TODO.md` rather than half-built here.

WHAT THIS PACK MUST NEVER DO
    No downgrade attempt against a live connection, no cipher enumeration beyond
    offering a version and observing the answer, and no certificate fetched from
    anywhere but the host being scanned. ADR-006 and `PASSIVE_SCANNING.md` exclude
    the first two as active testing.
"""

from app.scanners.rules.ssl import (
    ssl_001_https_not_enabled,
)

__all__ = ["ssl_001_https_not_enabled"]
