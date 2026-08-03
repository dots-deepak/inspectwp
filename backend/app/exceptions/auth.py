"""Authentication and authorization exceptions.

PURPOSE
    Give every failure in docs/04_API/AUTHENTICATION.md §16 a typed class, so
    the code a client receives is decided once — here — rather than at each
    raise site.

RESPONSIBILITIES
    Carry status, code, and category. Nothing else. They extend `AppError`, so
    the handlers registered in Step 2 serialize them into the documented
    envelope with no new handler.

SECURITY CONSIDERATIONS
    * MESSAGES ARE FIXED AND UNINFORMATIVE WHERE THAT MATTERS.
      `InvalidCredentialsError` says the same thing whether the email is
      unknown or the password is wrong (§7.4), because the alternative is a
      free account-existence oracle on an unauthenticated endpoint.
    * `TokenExpiredError` is deliberately DISTINGUISHABLE from
      `InvalidTokenError`. That is a considered disclosure: knowing a token
      expired tells an attacker nothing they cannot already determine by
      reading the unencrypted `exp` claim in the token they hold.
    * No exception carries the token, the password, or the hash. These objects
      reach logs and error handlers.

BEST PRACTICES
    One class per documented code, so an endpoint cannot invent a status for a
    situation §16 already answers.

WHY THIS ARCHITECTURE
    The service layer raises a domain concept and never chooses an HTTP
    status. That is what keeps `DEVELOPMENT_BLUEPRINT.md` §9's rule true — the
    service layer must not contain HTTP — while still producing precisely the
    documented response.
"""

from __future__ import annotations

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class AuthenticationError(AppError):
    """Base for failures to establish an identity. Always 401."""

    status_code = 401
    code = ErrorCode.UNAUTHENTICATED
    category = ErrorCategory.AUTHENTICATION
    message = "Authentication is required to access this resource."


class InvalidTokenError(AuthenticationError):
    """Malformed, wrong type, or unverifiable — §16.

    ONE CODE FOR MANY CAUSES, deliberately. Bad signature, wrong issuer, wrong
    audience, missing claim, and wrong `typ` all land here. The client's
    reaction is identical for every one of them — discard tokens, redirect to
    login — and naming which check failed would tell someone probing the
    endpoint how to iterate toward a token that passes.
    """

    code = ErrorCode.INVALID_TOKEN
    message = "The provided token is invalid."


class TokenExpiredError(AuthenticationError):
    """Access token past `exp` — §16.

    SEPARATE FROM `InvalidTokenError` BY DESIGN. §16.1 defines the only
    correct reaction: call `/auth/refresh`, then retry the original request
    once. A client that cannot distinguish expiry from invalidity must treat
    every 401 as a logout, which would end every session after fifteen
    minutes.
    """

    code = ErrorCode.TOKEN_EXPIRED
    message = "The access token has expired."


class TokenRevokedError(AuthenticationError):
    """Explicitly revoked before natural expiry — §16.

    Raised when a `jti` or `sid` is found in the Redis denylist. The token is
    still cryptographically valid and unexpired; it has simply been withdrawn.
    """

    code = ErrorCode.TOKEN_REVOKED
    message = "This session has been revoked. Please sign in again."


class TokenReuseDetectedError(AuthenticationError):
    """A consumed refresh token was presented again — §3.3, §8.2.

    TREATED AS EVIDENCE OF THEFT, not as a client bug. A refresh token is
    consumed on rotation, so a second presentation means two parties hold the
    same token — and only one of them is the legitimate user.

    Raising this revokes the ENTIRE session family and notifies the account
    owner. §3.3: it "converts a silent, indefinite compromise into a single
    detectable event".

    The genuine race — two browser tabs refreshing at once — is handled before
    this is reached, by §8.5's grace window.
    """

    code = ErrorCode.TOKEN_REUSE_DETECTED
    message = "This session has been terminated for security reasons. Please sign in again."


class SessionExpiredError(AuthenticationError):
    """The absolute session ceiling was reached — §8.4.

    Distinct from `TokenExpiredError`: refreshing will not help, because the
    ceiling is measured from the ORIGINAL login and no rotation extends it.
    """

    code = ErrorCode.SESSION_EXPIRED
    message = "This session has reached its maximum lifetime. Please sign in again."


class InvalidCredentialsError(AuthenticationError):
    """Wrong email or wrong password — §7.4.

    THE MESSAGE MUST NOT DISTINGUISH THE TWO, and neither must the timing.
    §7.4: "Unknown email and wrong password return an identical response with
    identical timing." `core/security.py:dummy_verify()` handles the timing;
    this fixed message handles the content.
    """

    code = ErrorCode.INVALID_CREDENTIALS
    message = "The email address or password is incorrect."


class AccountSuspendedError(AuthenticationError):
    """An administrator suspended the account — §16."""

    code = ErrorCode.ACCOUNT_SUSPENDED
    message = "This account has been suspended. Please contact support."


class AccountInactiveError(AuthenticationError):
    """Archived or soft-deleted — §16."""

    code = ErrorCode.ACCOUNT_INACTIVE
    message = "This account is no longer active. Please contact support."


class TooManyAttemptsError(AppError):
    """Login lockout is active — §7.4.

    429 rather than 401. The credentials were not evaluated at all, so
    reporting an authentication failure would be inaccurate — and would let an
    attacker keep probing while believing each attempt was assessed.

    `retry_after` is populated so the client can render a countdown rather
    than retrying blindly.
    """

    status_code = 429
    code = ErrorCode.TOO_MANY_ATTEMPTS
    category = ErrorCategory.AUTHENTICATION
    message = "Too many failed sign-in attempts. Please try again later."


class EmailAlreadyRegisteredError(AppError):
    """The address already has an account — §6.5.

    A CONSIDERED DISCLOSURE, and the reasoning is written down in §6.5 because
    it will otherwise be re-litigated: returning 201 and silently emailing the
    existing owner hides existence but leaves the new user unable to tell
    whether they now have an account.

    InspectWP is a paid B2B product where addresses are not secret, and
    `/auth/register` is rate limited per IP, so honest failure is the better
    trade. §9 explicitly does NOT extend this reasoning to password reset,
    where a non-disclosing response is used instead.
    """

    status_code = 409
    code = ErrorCode.EMAIL_ALREADY_REGISTERED
    category = ErrorCategory.BUSINESS
    message = "An account already exists for this email address."


class EmailNotVerifiedError(AppError):
    """The operation requires a verified address — §10.3.

    403, not 401: the caller IS authenticated. §3.5 gates scanning rather than
    login, because locking unverified users out entirely "produces support
    tickets rather than security".
    """

    status_code = 403
    code = ErrorCode.EMAIL_NOT_VERIFIED
    category = ErrorCategory.AUTHORIZATION
    message = "This action requires a verified email address."


class PermissionDeniedError(AppError):
    """The role does not permit the operation — §16.

    USED FOR ROLE CHECKS ONLY, never for ownership. §13 answers an unowned
    resource with 404 rather than 403, because a 403 confirms the resource
    exists and turns UUID identifiers into an enumeration oracle.

    The difference is what is being hidden: a role boundary is public
    knowledge (the capability matrix is documented), while the existence of
    another tenant's data is not.
    """

    status_code = 403
    code = ErrorCode.PERMISSION_DENIED
    category = ErrorCategory.AUTHORIZATION
    message = "You do not have permission to perform this action."


class WeakPasswordError(AppError):
    """The password fails policy — §16.

    422 with `details` naming the specific rule violated, because §16 requires
    the client to "show the specific rule violated". A generic rejection makes
    users guess, and guessing produces weaker passwords than being told the
    requirement.

    THE PASSWORD ITSELF IS NEVER PLACED IN `details`. It would reach logs and
    error responses through the same envelope that carries the reason.
    """

    status_code = 422
    code = ErrorCode.WEAK_PASSWORD
    category = ErrorCategory.VALIDATION
    message = "The password does not meet the security requirements."


__all__ = [
    "AccountInactiveError",
    "AccountSuspendedError",
    "AuthenticationError",
    "EmailAlreadyRegisteredError",
    "EmailNotVerifiedError",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "PermissionDeniedError",
    "SessionExpiredError",
    "TokenExpiredError",
    "TokenReuseDetectedError",
    "TokenRevokedError",
    "TooManyAttemptsError",
    "WeakPasswordError",
]
