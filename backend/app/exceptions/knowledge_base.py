"""Knowledge Base exceptions — `docs/04_API/knowledge_base.md` §8.6.

WHY FOUR CODES AND NOT ONE `resource_not_found`.
    Each tells the client something different to do. An unknown identifier means
    retry with a real one; an unknown version means the article exists and this
    revision does not; an unpublished article means stop asking, because no amount
    of retrying will publish it. Collapsing them would leave a client unable to
    distinguish "you asked wrongly" from "this is not available to you".

WHY `knowledge_base_not_published` IS 404 AND NOT 403.
    §596: "A draft article's existence is not information a public caller should
    receive — publishing state is internal editorial workflow." A 403 would confirm
    that an article exists for a rule, which is a small leak of the roadmap: it
    tells an outside reader which checks have guidance being written.

    This is the same reasoning `NotFoundError` uses for tenant data, applied to
    editorial state rather than ownership.
"""

from __future__ import annotations

from app.constants.errors import ErrorCategory, ErrorCode
from app.exceptions.base import AppError


class KnowledgeBaseNotFoundError(AppError):
    """No article with the given `kb_id` — §8.6."""

    status_code = 404
    code = ErrorCode.KNOWLEDGE_BASE_NOT_FOUND
    category = ErrorCategory.VALIDATION
    message = "No knowledge base article with that identifier."


class KnowledgeBaseVersionNotFoundError(AppError):
    """The article exists; that version does not — §8.6.

    Distinct from the above because the client's next move differs: it should call
    `GET /knowledge-base/{kb_id}/versions` to see which versions exist, rather than
    doubt the identifier it already has.
    """

    status_code = 404
    code = ErrorCode.KNOWLEDGE_BASE_VERSION_NOT_FOUND
    category = ErrorCategory.VALIDATION
    message = "That version of the article does not exist."


class KnowledgeBaseNotPublishedError(AppError):
    """The article exists and is not published — §8.6, and see the module docstring.

    404, deliberately. The message says nothing about drafts, because the response
    body is as public as the status code.
    """

    status_code = 404
    code = ErrorCode.KNOWLEDGE_BASE_NOT_PUBLISHED
    category = ErrorCategory.VALIDATION
    message = "No knowledge base article with that identifier."


class SecurityCheckNotFoundError(AppError):
    """No rule with the given `rule_id` — §8.6."""

    status_code = 404
    code = ErrorCode.SECURITY_CHECK_NOT_FOUND
    category = ErrorCategory.VALIDATION
    message = "No security check with that rule identifier."


__all__ = [
    "KnowledgeBaseNotFoundError",
    "KnowledgeBaseNotPublishedError",
    "KnowledgeBaseVersionNotFoundError",
    "SecurityCheckNotFoundError",
]
