"""Normalization and safe display helpers for submitted URLs."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from urllib.parse import quote, urlsplit


MAX_URL_LENGTH = 2048
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class TargetError(ValueError):
    """A submitted target does not meet the URL policy."""


@dataclass(frozen=True, repr=False)
class NormalizedTarget:
    scheme: str
    host: str
    port: int
    path: str
    query: str = field(repr=False)

    @property
    def url(self) -> str:
        authority = f"[{self.host}]" if ":" in self.host else self.host
        return f"{self.scheme}://{authority}{self.request_target}"

    @property
    def request_target(self) -> str:
        path = self.path or "/"
        return f"{path}?{self.query}" if self.query else path

    @property
    def origin(self) -> tuple[str, str, int]:
        return self.scheme, self.host, self.port

    @property
    def redacted_url(self) -> str:
        authority = f"[{self.host}]" if ":" in self.host else self.host
        path = self.path or "/"
        return f"{self.scheme}://{authority}{path}"


def _validate_hostname(host: str) -> str:
    if not host or "%" in host or host.endswith("."):
        raise TargetError("invalid_host")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None

    if address is not None:
        if not address.is_global or getattr(address, "ipv4_mapped", None) is not None:
            raise TargetError("unsafe_destination")
        return address.compressed.lower()

    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise TargetError("invalid_host") from None

    if len(ascii_host) > 253 or "." not in ascii_host:
        raise TargetError("invalid_host")
    labels = ascii_host.split(".")
    if any(not _HOST_LABEL.fullmatch(label) for label in labels):
        raise TargetError("invalid_host")
    if ascii_host == "localhost" or ascii_host.endswith((".localhost", ".local", ".internal", ".test")):
        raise TargetError("unsafe_destination")
    return ascii_host


def normalize_target(value: str) -> NormalizedTarget:
    if not isinstance(value, str) or not value or len(value) > MAX_URL_LENGTH:
        raise TargetError("invalid_url")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise TargetError("invalid_url")

    try:
        parts = urlsplit(value)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"} or not parts.netloc:
            raise TargetError("invalid_url")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise TargetError("userinfo_not_allowed")
        if parts.netloc.endswith(":") or "\\" in parts.netloc:
            raise TargetError("invalid_url")
        raw_host = parts.hostname
        port = parts.port
    except (ValueError, UnicodeError) as exc:
        if isinstance(exc, TargetError):
            raise
        raise TargetError("invalid_url") from None

    host = _validate_hostname(raw_host or "")
    default_port = 443 if scheme == "https" else 80
    if port is not None and port != default_port:
        raise TargetError("port_not_allowed")
    if scheme == "https" and default_port != 443:
        raise TargetError("port_not_allowed")

    path = parts.path or "/"
    if not path.startswith("/"):
        raise TargetError("invalid_url")
    query = parts.query
    if "\\" in path or re.search(r"%(?![0-9A-Fa-f]{2})", path + query):
        raise TargetError("invalid_url")
    path = quote(path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(query, safe="/?%:@!$&'()*+,;=-._~")
    return NormalizedTarget(scheme=scheme, host=host, port=default_port, path=path, query=query)
