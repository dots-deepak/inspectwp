"""VerificationService — proving a user controls a website.

PURPOSE
    Establish that whoever registered a website actually controls it, before
    the platform will scan it.

    docs/04_API/websites.md §8.1 states why this exists at all: "Verification
    is not a licensing formality. Without it, InspectWP would scan any URL on
    request, which means anyone could direct scan traffic at a website they
    have no relationship with, [and] the platform could be used to fingerprint
    third-party infrastructure at scale."

ARCHITECTURE
    Token issuance and checking are separate operations against one stored
    token. Issuance is cheap and local; checking makes ONE bounded outbound
    request through `app/utils/http_fetch.py`, which re-runs the full SSRF
    validation on every hop.

    The two Phase 1 methods differ only in where the token is looked for, so
    they share issuance, expiry, attempt accounting, and result recording. A
    third method (DNS TXT, §8.2) adds a lookup function and nothing else.

SECURITY CONSIDERATIONS
    * ONE ACTIVE TOKEN PER WEBSITE. Issuing a new one invalidates the previous
      (§8.4), "so a token left in place from an abandoned attempt cannot be
      reused".
    * ATTEMPTS ARE CAPPED AT 20 PER TOKEN (§8.6) — "Prevents using the check
      endpoint as a request-generation tool". The cap is the reason this
      endpoint is not a general-purpose HTTP proxy.
    * A MINIMUM INTERVAL between checks (§8.6) bounds the request rate a single
      caller can direct at a third party.
    * CROSS-DOMAIN REDIRECTS ARE NOT FOLLOWED. Enforced in the fetcher, and it
      is what stops an attacker registering `victim.example`, redirecting from
      a domain they control, and verifying ownership of a site they do not own.
    * VERIFICATION IS NOT REVOKED BY TOKEN REMOVAL (§8.7): it is a
      point-in-time proof, and users legitimately clean up afterwards.

TOKEN DESIGN
    See `app/utils/verification.py`. 128 bits of CSPRNG output, hex-encoded.

FUTURE EXTENSIBILITY
    §8.2's Phase 2 methods (DNS TXT, WordPress plugin, authenticated API)
    attach as new `_check_*` functions plus an enum member. Nothing about
    issuance, expiry, attempt accounting, or the status transition changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.utils import transaction
from app.exceptions.verification import (
    VerificationFailedError,
    VerificationMethodUnsupportedError,
    VerificationRateLimitedError,
    VerificationTokenExpiredError,
    VerificationTooManyAttemptsError,
)
from app.models.enums import VerificationMethod, VerificationStatus, WebsiteStatus
from app.models.website import Website
from app.services.website import WebsiteService
from app.utils.http_fetch import FetchReason, FetchResult, fetch_url
from app.utils.url import Resolver
from app.utils.verification import (
    VERIFICATION_FILE_PATH,
    extract_file_token,
    extract_meta_token,
    generate_token,
    meta_tag_snippet,
    tokens_match,
)

logger = get_logger(__name__)

#: §8.6 — 7 days. "Long enough for a developer handover, short enough to
#: expire abandoned attempts."
TOKEN_LIFETIME = timedelta(days=7)

#: §8.6 — 20 per token.
MAX_ATTEMPTS = 20

#: §8.6 — minimum 10 seconds between checks.
MIN_CHECK_INTERVAL = timedelta(seconds=10)

#: §8.2 — the methods available in Phase 1. Requesting anything else returns
#: `verification_method_unsupported`, "naming the methods currently available".
PHASE_1_METHODS: frozenset[VerificationMethod] = frozenset(
    {VerificationMethod.HTML_META_TAG, VerificationMethod.VERIFICATION_FILE}
)


@dataclass(slots=True)
class VerificationState:
    """The verification view of a website — §8.3's response shape."""

    website: Website
    instructions: dict[str, Any]
    available_methods: list[str]


class VerificationService:
    """Ownership verification flows.

    The resolver is injected for the same reason `WebsiteService` injects one:
    the SSRF blocking behaviour must be testable without a network.
    """

    def __init__(self, session: AsyncSession, *, resolver: Resolver | None = None) -> None:
        self.session = session
        self.websites = WebsiteService(session, resolver=resolver)
        self._resolver = resolver

    # ── Read ──────────────────────────────────────────────────────────

    async def get_state(self, website_id: UUID, owner_id: UUID) -> VerificationState:
        """Read verification state and instructions — §8.3.

        INSTRUCTIONS ARE SERVED BY THE API, not hardcoded in a client. §8.3:
        "the WordPress plugin, the CLI, and the web application all present
        identical guidance, and a change to the verification mechanism does not
        require a frontend release."

        A website with no token yet gets `available_methods` and no
        instructions — there is nothing to instruct until a method is chosen.
        """
        website = await self.websites.get(website_id, owner_id)
        return VerificationState(
            website=website,
            instructions=self._instructions(website),
            available_methods=sorted(method.value for method in PHASE_1_METHODS),
        )

    # ── Issue ─────────────────────────────────────────────────────────

    async def issue_token(
        self, website_id: UUID, owner_id: UUID, method: VerificationMethod
    ) -> VerificationState:
        """Choose a method and issue a token — §8.4.

        ISSUING INVALIDATES ANY PREVIOUS TOKEN, because there is exactly one
        token column. §8.4: "Switching methods issues a new token and
        invalidates the previous one, so a token left in place from an
        abandoned attempt cannot be reused."

        THE ATTEMPT COUNTER RESETS. §8.6 caps attempts PER TOKEN, so a fresh
        token gets a fresh budget — a user who genuinely could not place a tag
        must not be locked out permanently by a cap that exists to bound
        outbound requests.

        ALREADY-VERIFIED WEBSITES CAN STILL RE-ISSUE. Verification is a
        point-in-time proof (§8.7) and re-proving it is harmless, so this does
        not refuse. What it does NOT do is clear the existing verified status —
        issuing a token must not un-verify a site mid-flow.
        """
        if method not in PHASE_1_METHODS:
            raise VerificationMethodUnsupportedError(
                method.value, sorted(m.value for m in PHASE_1_METHODS)
            )

        website = await self.websites.get(website_id, owner_id)
        now = datetime.now(UTC)

        async with transaction(self.session):
            website.verification_method = method
            website.verification_token = generate_token()
            website.verification_token_issued_at = now
            website.verification_token_expires_at = now + TOKEN_LIFETIME
            website.verification_attempts = 0
            website.last_verification_check_at = None
            website.last_verification_result = None

            # Only move to PENDING if not already verified — see the docstring.
            if website.verification_status is not VerificationStatus.VERIFIED:
                website.verification_status = VerificationStatus.PENDING

            await self.session.flush()

        await self.session.refresh(website)

        # §15 — `website.verification_requested`. The TOKEN IS NOT LOGGED: it
        # is a bearer proof of ownership, and a log line carrying it would let
        # anyone with log access verify a domain they do not control.
        logger.info(
            "website.verification_requested",
            website_id=str(website.id),
            owner_id=str(owner_id),
            method=method.value,
        )
        return VerificationState(
            website=website,
            instructions=self._instructions(website),
            available_methods=sorted(m.value for m in PHASE_1_METHODS),
        )

    # ── Check ─────────────────────────────────────────────────────────

    async def check(self, website_id: UUID, owner_id: UUID) -> Website:
        """Attempt verification — §8.5.

        THE GUARDS RUN BEFORE THE OUTBOUND REQUEST, in this order, and the
        order matters: each one is a reason NOT to generate traffic toward a
        third party, so the cheapest and most absolute come first.

          1. No token issued        -> nothing to check
          2. Token expired (§8.6)   -> a new token is required
          3. Attempt cap (§8.6)     -> "Prevents using the check endpoint as a
                                        request-generation tool"
          4. Minimum interval       -> bounds the rate at the third party

        Only after all four does a request leave the platform.

        A FAILED CHECK STILL CONSUMES AN ATTEMPT. Otherwise the cap means
        nothing: an attacker would simply keep failing.
        """
        website = await self.websites.get(website_id, owner_id)
        now = datetime.now(UTC)

        if not website.verification_token or website.verification_method is None:
            raise VerificationFailedError(
                reason="no_token_issued",
                message="No verification token has been issued for this website.",
                details={"hint": "Choose a verification method to receive a token."},
            )

        if (
            website.verification_token_expires_at is not None
            and website.verification_token_expires_at <= now
        ):
            # Recorded on the row so the state endpoint reports EXPIRED without
            # the client having to compare timestamps itself.
            async with transaction(self.session):
                website.verification_status = VerificationStatus.EXPIRED
                await self.session.flush()
            raise VerificationTokenExpiredError()

        if website.verification_attempts >= MAX_ATTEMPTS:
            raise VerificationTooManyAttemptsError(website.verification_attempts, MAX_ATTEMPTS)

        if (
            website.last_verification_check_at is not None
            and now - website.last_verification_check_at < MIN_CHECK_INTERVAL
        ):
            wait = MIN_CHECK_INTERVAL - (now - website.last_verification_check_at)
            raise VerificationRateLimitedError(max(1, int(wait.total_seconds())))

        check_url = self._check_url(website)
        result = await fetch_url(
            check_url,
            resolver=self._resolver,
            # §8.6 — cross-domain redirects are refused during verification.
            # This is the flag that closes the ownership bypass in §6.7.
            same_domain_redirects_only=True,
        )

        reason = self._evaluate(website, result)
        verified = reason is None

        async with transaction(self.session):
            website.verification_attempts += 1
            website.last_verification_check_at = now
            website.last_verification_result = "verified" if verified else reason

            if verified:
                website.verification_status = VerificationStatus.VERIFIED
                website.verified_at = now
                # §8.5 — "The website transitions pending_verification ->
                # verified... and becomes scannable." An ARCHIVED website is
                # left archived: verifying it does not un-archive it.
                if website.status is WebsiteStatus.PENDING_VERIFICATION:
                    website.status = WebsiteStatus.VERIFIED
            elif website.verification_status is not VerificationStatus.VERIFIED:
                # A failed re-check of an ALREADY-VERIFIED website does not
                # un-verify it — §8.7: "removing the meta tag or file does not
                # un-verify the website."
                website.verification_status = VerificationStatus.FAILED

            await self.session.flush()

        await self.session.refresh(website)

        # §15 — `website.verification_attempted` records the outcome reason and
        # observed status. §15: "This is the audit trail that distinguishes a
        # user struggling with a caching plugin from someone repeatedly probing
        # a domain they do not control."
        logger.info(
            "website.verification_attempted",
            website_id=str(website.id),
            owner_id=str(owner_id),
            method=website.verification_method.value,
            outcome="verified" if verified else reason,
            http_status=result.status_code,
            attempts=website.verification_attempts,
        )

        if not verified:
            raise VerificationFailedError(
                reason=reason or FetchReason.UNEXPECTED_STATUS.value,
                message=self._failure_message(website, reason, check_url),
                details={
                    "method": website.verification_method.value,
                    "check_url": check_url,
                    "http_status": result.status_code,
                    "reason": reason,
                    "attempts": website.verification_attempts,
                    "max_attempts": MAX_ATTEMPTS,
                    "hint": _HINTS.get(reason or "", "Confirm the token is in place and retry."),
                },
            )

        logger.info(
            "website.verified",
            website_id=str(website.id),
            owner_id=str(owner_id),
            method=website.verification_method.value,
        )
        return website

    # ── Internals ─────────────────────────────────────────────────────

    def _check_url(self, website: Website) -> str:
        """The URL a check fetches — §8.3, §8.4.

        The meta-tag method fetches the HOMEPAGE; the file method fetches the
        well-known path. Both are derived from `primary_url`, which is
        immutable (§9.4) — so a check can never be pointed somewhere else by
        editing the website.
        """
        base = website.primary_url.rstrip("/")
        if website.verification_method is VerificationMethod.VERIFICATION_FILE:
            return f"{base}{VERIFICATION_FILE_PATH}"
        return base or website.primary_url

    def _evaluate(self, website: Website, result: FetchResult) -> str | None:
        """Decide the outcome. Returns None on success, else a §8.5 reason.

        A TRANSPORT FAILURE IS REPORTED AS ITSELF. The fetcher already
        classified it — `tls_error`, `unreachable`, `blocked_by_waf` — and
        every one maps to a different user action, which §8.5 says is the whole
        point: "A verification failure that says only 'failed' generates a
        support ticket; one that says 'purge your cache' resolves itself."
        """
        if not result.ok:
            return result.reason.value

        expected = website.verification_token or ""
        if website.verification_method is VerificationMethod.VERIFICATION_FILE:
            found = extract_file_token(result.body)
        else:
            found = extract_meta_token(result.body)

        if found is None:
            # §8.5 distinguishes "the page loaded but the token is absent" from
            # "the file is not there" — the first means a placement or caching
            # problem, the second a path problem.
            return (
                FetchReason.FILE_NOT_FOUND.value
                if (website.verification_method is VerificationMethod.VERIFICATION_FILE)
                else "token_not_found"
            )

        if not tokens_match(expected, found):
            # A DIFFERENT token is present — §8.5's `token_mismatch`, whose
            # hint is "An old token is in place; use the current one". Common
            # after a method switch, and unactionable if reported as
            # `token_not_found`.
            return "token_mismatch"

        return None

    def _failure_message(self, website: Website, reason: str | None, check_url: str) -> str:
        """A message naming what was looked for and where — §8.5's example."""
        if reason == "token_not_found":
            return f"The verification tag was not found on {check_url}."
        if reason == FetchReason.FILE_NOT_FOUND.value:
            return f"The verification file was not found at {check_url}."
        if reason == "token_mismatch":
            return f"A different verification token is present at {check_url}."
        return f"Verification could not be completed for {check_url}."

    def _instructions(self, website: Website) -> dict[str, Any]:
        """Build §8.3 / §8.4's `instructions` object.

        Empty when no method has been chosen: there is nothing to instruct
        until the user picks one and a token exists to publish.
        """
        method = website.verification_method
        token = website.verification_token
        if method is None or not token:
            return {}

        base = website.primary_url.rstrip("/")

        if method is VerificationMethod.VERIFICATION_FILE:
            return {
                "method": method.value,
                "summary": "Upload a file to your website root.",
                "file_path": VERIFICATION_FILE_PATH,
                "file_content": token,
                "check_url": f"{base}{VERIFICATION_FILE_PATH}",
                "notes": [
                    "The file must return HTTP 200 with the exact content shown.",
                    "Content-Type is not checked; a plain text file is recommended.",
                    "The file may be removed once verification succeeds.",
                ],
            }

        return {
            "method": method.value,
            "summary": "Add the following tag inside the <head> of your homepage.",
            "snippet": meta_tag_snippet(token),
            "check_url": base,
            "notes": [
                "The tag must appear in the HTML source of the homepage.",
                "Caching plugins and CDNs may delay visibility. Purge your cache before checking.",
                "The tag may be removed once verification succeeds.",
            ],
        }


#: §8.5's actionable hints. "Every reason maps to something the user can act
#: on." A hint that only restates the failure is worth nothing.
_HINTS: dict[str, str] = {
    "token_not_found": "If you use a caching plugin or CDN, purge the cache and try again.",
    "file_not_found": "Confirm the file path and name, and that it returns HTTP 200.",
    "token_mismatch": "An old token is in place. Replace it with the current one shown above.",
    "unreachable": "Confirm the site is publicly reachable and responding.",
    "dns_resolution_failed": "Check the domain's DNS configuration.",
    "tls_error": "There is a certificate or TLS protocol problem on the site.",
    "blocked_by_waf": "Allowlist the InspectWP-Verification/1.0 user agent in your WAF or firewall.",
    "redirect_loop": "Fix the redirect configuration; too many redirects were followed.",
    "blocked_url_target": (
        "The site redirected to a different domain or to an address that cannot be scanned. "
        "Verification must complete on the registered domain."
    ),
    "unexpected_status": "The site returned an unexpected HTTP status.",
    "response_too_large": "The page is unusually large; place the tag near the top of the <head>.",
}


__all__ = [
    "MAX_ATTEMPTS",
    "MIN_CHECK_INTERVAL",
    "PHASE_1_METHODS",
    "TOKEN_LIFETIME",
    "VerificationService",
    "VerificationState",
]
