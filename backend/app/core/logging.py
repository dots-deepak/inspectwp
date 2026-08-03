"""Centralized structured logging.

REPLACES the previous pipe-delimited text formatter.
docs/10_DEPLOYMENT/LOGGING.md §4.1 requires structured JSON to stdout, and
§4.4 requires values to be structured FIELDS rather than interpolated into a
message — because a value containing newlines can otherwise forge log
entries, and scanned-site content reaches log fields by design
(docs/08_SECURITY/XSS.md §5.7).

Writing to stdout rather than a file is not merely conventional: it is what
makes the read-only container root filesystem possible
(docs/10_DEPLOYMENT/LOGGING.md §4.2). An application that wrote log files
would need a writable path, which is somewhere an attacker with code
execution could write.

Fields per docs/01_ARCHITECTURE/ARCHITECTURE.md §15: request_id, scan_id,
user_id, timestamp, duration, severity, module.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import Any

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars, merge_contextvars
from structlog.types import EventDict, Processor

from app.constants.errors import REDACTED_FIELDS

#: Substrings that mark a key as sensitive. Broader than REDACTED_FIELDS
#: because logging sees internal names too (`authorization`, `cookie`,
#: `database_url`) — docs/10_DEPLOYMENT/LOGGING.md §6.2.
_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "credential",
    "api_key",
    "private",
    "evidence",
    "prompt",
    # Connection strings carry their password inline. `pydantic`'s
    # `PostgresDsn.__str__()` does NOT mask it — verified, not assumed — so
    # `str(settings.DATABASE_URL)` is a cleartext credential, and
    # alembic/env.py must pass exactly that string to SQLAlchemy.
    "dsn",
    "database_url",
    "redis_url",
    "broker_url",
    "connection_string",
)

_REDACTED = "[redacted]"

#: Matches userinfo credentials inside a URL: `scheme://user:password@host`.
#:
#: KEY-NAME MATCHING IS NOT ENOUGH. The list above only fires on a field
#: someone remembered to name recognisably; a connection string logged as
#: `target`, `arg`, or inside an exception message would pass straight
#: through. This matches the VALUE instead, so the credential is stripped
#: regardless of what the field is called.
#:
#: Only the password group is replaced — the scheme, user, and host stay
#: readable, which is what makes the record useful for debugging at all.
_URL_CREDENTIALS = re.compile(r"(?P<pre>[a-zA-Z][a-zA-Z0-9+.-]*://[^:/\s@]+:)[^@/\s]+(?P<post>@)")

#: A value that is ALREADY a truncated hash is not a secret, and redacting it
#: destroys the only thing that makes it useful.
#:
#: `Settings.secret_fingerprints()` exists precisely so that key identity can
#: be logged safely — SECRETS_MANAGEMENT.md §13.4 uses it to detect that
#: staging and production share a signing key, which is invisible unless the
#: fingerprints are comparable. But the field is necessarily named
#: `secret_key`, which matches the `secret` substring above, so the safety net
#: was swallowing the safe value and emitting:
#:
#:     secret_key=[redacted] jwt_secret_key=[redacted]
#:
#: — two fields that convey nothing and cannot be compared across
#: environments. A `sha256:` prefix is not a format an actual secret takes, so
#: exempting it cannot mask a real leak.
_FINGERPRINT = re.compile(r"^sha256:[0-9a-f]{8}$")

#: Scanned-site content in a field is bounded and never becomes the event name
#: — docs/08_SECURITY/AUDIT_LOGGING.md §6.5.
MAX_FIELD_LENGTH = 256


def _redact_sensitive(_logger: Any, _name: str, event_dict: EventDict) -> EventDict:
    """SAFETY NET — not the primary control.

    docs/08_SECURITY/SECRETS_MANAGEMENT.md §6.1 requires redaction at record
    CONSTRUCTION, because a filter applied at emission fails the moment
    someone adds a handler, changes a formatter, or enables a debug sink.

    This processor exists for the value that reached a record anyway (§6.5).
    It records its own matches so the underlying construction bug gets fixed
    rather than silently masked.
    """
    hits: list[str] = []

    for key in list(event_dict.keys()):
        lowered = key.lower()
        value = event_dict[key]

        if lowered in REDACTED_FIELDS or any(part in lowered for part in _SENSITIVE_KEY_PARTS):
            if isinstance(value, str) and _FINGERPRINT.match(value):
                continue  # already a safe digest — see _FINGERPRINT
            if value not in (None, _REDACTED):
                event_dict[key] = _REDACTED
                hits.append(key)
            continue

        # Value-level pass. Applies to EVERY remaining field, including
        # `event` itself — an exception message is the most common way a
        # connection string reaches a log without a telltale field name.
        if isinstance(value, str) and "://" in value:
            scrubbed = _URL_CREDENTIALS.sub(rf"\g<pre>{_REDACTED}\g<post>", value)
            if scrubbed != value:
                event_dict[key] = scrubbed
                hits.append(key)

    if hits:
        # The field NAME is safe and actionable; the value is gone.
        event_dict["_redaction_triggered"] = sorted(hits)

    return event_dict


def _bound_field_lengths(_logger: Any, _name: str, event_dict: EventDict) -> EventDict:
    """Truncate long string values.

    Scanned-site content is bounded rather than trusted, so one hostile
    response cannot dominate the log stream.
    """
    for key, value in list(event_dict.items()):
        if key == "event":
            continue
        if isinstance(value, str) and len(value) > MAX_FIELD_LENGTH:
            event_dict[key] = value[:MAX_FIELD_LENGTH] + "…[truncated]"
    return event_dict


def _add_module(logger: Any, _name: str, event_dict: EventDict) -> EventDict:
    """Ensure a `module` field is present — ARCHITECTURE.md §15 requires it.

    `get_logger()` binds `module` explicitly, so this is a fallback for a
    logger obtained without a name. It reads `logger.name` DEFENSIVELY:
    `structlog.stdlib.add_logger_name` does the same thing without a guard and
    raises `AttributeError` under `PrintLoggerFactory`, whose `PrintLogger`
    has no `.name` — a crash that only appears once a record actually reaches
    the processor chain, i.e. at INFO and below, which is the production level.
    """
    if "module" not in event_dict:
        event_dict["module"] = event_dict.get("logger") or getattr(logger, "name", "app")
    return event_dict


def configure_logging(level: str = "INFO", *, json_output: bool = True) -> None:
    """Configure process-wide logging. Call ONCE, at startup.

    Every module then obtains its own logger via
    `structlog.get_logger(__name__)` and inherits this configuration.

    Args:
        level: Minimum level. Production runs at INFO — DEBUG would produce
            unusable volume and risks logging values that DEBUG-level
            statements are less careful about (LOGGING.md §5.1).
        json_output: JSON when True. A human-readable console renderer is
            used locally, where the reader is a person rather than a shipper.
    """
    numeric_level = logging.getLevelNamesMapping()[level]

    shared: list[Processor] = [
        merge_contextvars,  # injects request_id/user_id without threading them
        structlog.stdlib.add_log_level,
        # NOTE: `structlog.stdlib.add_logger_name` is deliberately NOT used.
        # It does an unguarded `logger.name`, which raises AttributeError under
        # PrintLoggerFactory. `get_logger()` binds `module` instead, which is
        # what ARCHITECTURE.md §15 actually asks for.
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
        _add_module,
        _redact_sensitive,
        _bound_field_lengths,
        structlog.processors.format_exc_info,
    ]

    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=True)
    )

    structlog.configure(
        processors=[*shared, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )

    # Route stdlib logging (uvicorn, sqlalchemy, celery) to stdout as well.
    # Library-generated messages are where credential leaks actually come
    # from — no review of our own call sites would catch them
    # (SECRETS_MANAGEMENT.md §7.4).
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
        force=True,
    )

    # Uvicorn duplicates what Nginx already logs. Disabling its access log
    # avoids tripling volume with no added information — LOGGING.md §7.3.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False


def get_logger(name: str | None = None) -> Any:
    """Return a logger with `module` already bound.

    Binding at construction rather than relying on a processor to read it off
    the logger object keeps the field correct regardless of which logger
    factory is configured — `PrintLoggerFactory` here, a stdlib factory under
    a different renderer, a capturing factory in tests.
    """
    # `module=` is passed as an INITIAL VALUE, not applied via `.bind()`.
    #
    # `structlog.get_logger()` returns a LAZY proxy that materializes — and,
    # with `cache_logger_on_first_use=True`, caches its processor chain — on
    # first log call. Calling `.bind()` materializes it IMMEDIATELY.
    #
    # Module-level `logger = get_logger(__name__)` statements run at import,
    # before `configure_logging()` has been called. Binding eagerly there
    # freezes structlog's DEFAULT console renderer onto those loggers, so
    # every startup log line would be console-formatted in production while
    # everything logged later was JSON — leaving exactly the records
    # describing a failed boot unparseable by the log shipper.
    #
    # Keyword arguments are stored on the proxy and applied when it finally
    # materializes, which keeps the field and the laziness.
    return structlog.get_logger(module=name) if name else structlog.get_logger()


__all__ = [
    "MAX_FIELD_LENGTH",
    "bind_contextvars",
    "clear_contextvars",
    "configure_logging",
    "get_logger",
]
