"""Bounded HTTP fetching with DNS validation and validated-peer binding."""

from __future__ import annotations

import asyncio
import email.utils
import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from urllib.parse import urljoin

from app.core.config import Settings
from app.core.context import RequestBudgetExceeded, ScanContext
from app.core.target import NormalizedTarget, TargetError, normalize_target


SAFE_RESPONSE_HEADER_NAMES = frozenset(
    {
        "content-length",
        "content-type",
        "content-encoding",
        "x-robots-tag",
        "transfer-encoding",
        "location",
        "cache-control",
        "etag",
        "last-modified",
        "age",
        "vary",
        "expires",
        "server",
        "x-powered-by",
        "via",
        "x-cache",
        "x-cache-status",
        "x-served-by",
        "x-varnish",
        "cf-ray",
        "content-security-policy",
        "content-security-policy-report-only",
        "strict-transport-security",
        "x-frame-options",
        "x-content-type-options",
        "referrer-policy",
        "permissions-policy",
        "cross-origin-opener-policy",
        "cross-origin-embedder-policy",
        "cross-origin-resource-policy",
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
        "access-control-expose-headers",
        "access-control-max-age",
    }
)
SAFE_RESPONSE_HEADER_NAMES = SAFE_RESPONSE_HEADER_NAMES | frozenset(
    {
        "content-security-policy",
        "content-security-policy-report-only",
        "strict-transport-security",
        "x-frame-options",
        "x-content-type-options",
        "referrer-policy",
        "permissions-policy",
        "cross-origin-opener-policy",
        "cross-origin-embedder-policy",
        "cross-origin-resource-policy",
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
        "access-control-expose-headers",
        "access-control-max-age",
    }
)
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9a-z-]+$")
_BEARER_TOKEN = re.compile(r"(?i)(\bbearer\s+)[a-z0-9._~+/-]+=*")
_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)\b(token|secret|password|api[-_]?key|authorization)(\s*[=:]\s*)[^;,\s]+"
)
_SINGLETON_HEADERS = frozenset(
    {"content-length", "content-encoding", "transfer-encoding", "location"}
)
_MAX_HEADER_VALUES = 16
_MAX_HEADER_VALUE_BYTES = 4096


class FetchError(Exception):
    """Safe, stable fetch failure; contains no target or exception details."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, repr=False)
class FetchResponse:
    status_code: int
    headers: dict[str, str | tuple[str, ...]]
    body: bytes
    protocol: str = "HTTP/1.1"
    cookie_attributes: tuple[dict[str, object], ...] = ()
    tls_metadata: dict[str, object] | None = None


@dataclass(frozen=True, repr=False)
class SafeFetchResult:
    requested_url: str
    final_url: str
    status_code: int
    content_type: str | None
    headers: dict[str, tuple[str, ...]]
    body: bytes
    protocol: str
    response_bytes: int
    elapsed_ms: int
    redirect_chain: tuple[str, ...]
    redirect_count: int
    fetched_at: datetime
    cookie_attributes: tuple[dict[str, object], ...] = ()
    tls_metadata: dict[str, object] | None = None


class Resolver(Protocol):
    async def resolve(self, host: str) -> list[str]: ...


class Transport(Protocol):
    async def request(
        self, target: NormalizedTarget, address: str, max_body_bytes: int
    ) -> FetchResponse: ...


def _parse_cookie_attributes(value: str) -> dict[str, object]:
    """Keep cookie policy attributes only; never retain its name or value."""
    result: dict[str, object] = {
        "secure": False,
        "httponly": False,
        "samesite": None,
        "domain": None,
        "path": None,
        "max_age": None,
        "expires": None,
    }
    for part in value.split(";")[1:]:
        name, separator, raw = part.strip().partition("=")
        key = name.strip().lower()
        attribute = raw.strip().strip('"') if separator else ""
        if key == "secure":
            result["secure"] = True
        elif key == "httponly":
            result["httponly"] = True
        elif key == "samesite" and attribute.lower() in {"strict", "lax", "none"}:
            result["samesite"] = attribute.capitalize()
        elif key == "domain" and re.fullmatch(r"\.?[A-Za-z0-9.-]{1,253}", attribute):
            result["domain"] = attribute.lower()
        elif key == "path" and attribute.startswith("/") and len(attribute) <= 256:
            result["path"] = attribute if re.fullmatch(r"/[A-Za-z0-9._~/-]*", attribute) else None
        elif key == "max-age" and re.fullmatch(r"-?\d{1,12}", attribute):
            result["max_age"] = int(attribute)
        elif key == "expires" and len(attribute) <= 64:
            try:
                expiry = email.utils.parsedate_to_datetime(attribute)
                result["expires"] = expiry.astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError, OverflowError):
                pass
    return result


def _verified_tls_metadata(ssl_object: object, host: str) -> dict[str, object] | None:
    """Reduce a verified TLS peer certificate to small public observations."""
    try:
        certificate = ssl_object.getpeercert()  # type: ignore[attr-defined]
        cipher = ssl_object.cipher()  # type: ignore[attr-defined]
        version = ssl_object.version()  # type: ignore[attr-defined]
    except (AttributeError, OSError, ValueError):
        return None
    if not certificate or not version:
        return None

    def common_name(section: object) -> str | None:
        if not isinstance(section, tuple):
            return None
        for group in section:
            if isinstance(group, tuple):
                for key, value in group:
                    if key == "commonName" and isinstance(value, str):
                        return value[:253]
        return None

    return {
        "verified": True,
        "hostname": host,
        "protocol": version[:32],
        "cipher": cipher[0][:128] if cipher else None,
        "cipher_bits": cipher[2] if cipher else None,
        "subject": common_name(certificate.get("subject")),
        "issuer": common_name(certificate.get("issuer")),
        "not_before": certificate.get("notBefore"),
        "not_after": certificate.get("notAfter"),
    }


class SystemResolver:
    async def resolve(self, host: str) -> list[str]:
        records = await asyncio.to_thread(
            socket.getaddrinfo, host, None, socket.AF_UNSPEC, socket.SOCK_STREAM
        )
        addresses = list(dict.fromkeys(record[4][0] for record in records))
        if not addresses:
            raise FetchError("dns_failed")
        return addresses


class DirectTransport:
    """Dial a previously approved literal address, then verify the peer."""

    def __init__(self, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds

    async def request(
        self, target: NormalizedTarget, address: str, max_body_bytes: int
    ) -> FetchResponse:
        try:
            approved_ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise FetchError("unsafe_destination") from None
        if not approved_ip.is_global or getattr(approved_ip, "ipv4_mapped", None) is not None:
            raise FetchError("unsafe_destination")

        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None
        tls_metadata: dict[str, object] | None = None
        try:
            kwargs: dict[str, object] = {}
            if target.scheme == "https":
                tls_context = ssl.create_default_context()
                tls_context.set_alpn_protocols(["http/1.1"])
                kwargs["ssl"] = tls_context
                kwargs["server_hostname"] = target.host
                kwargs["ssl_handshake_timeout"] = self.timeout_seconds
            reader, writer = await asyncio.open_connection(
                host=approved_ip.compressed, port=target.port, **kwargs
            )
            peer = writer.get_extra_info("peername")
            if not peer or ipaddress.ip_address(peer[0]) != approved_ip:
                raise FetchError("peer_mismatch")
            ssl_object = writer.get_extra_info("ssl_object")
            if target.scheme == "https" and ssl_object is not None:
                tls_metadata = _verified_tls_metadata(ssl_object, target.host)

            host_header = f"[{target.host}]" if ":" in target.host else target.host
            request = (
                f"GET {target.request_target} HTTP/1.1\r\n"
                f"Host: {host_header}\r\n"
                "User-Agent: Inspect-WP/0.1 (read-only audit)\r\n"
                "Accept: */*\r\n"
                "Accept-Encoding: identity\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii")
            writer.write(request)
            await writer.drain()
            status_code, protocol, headers, cookie_attributes = await self._read_headers(reader)
            if any(
                value.lower() not in {"", "identity"}
                for value in headers.get("content-encoding", ())
            ):
                raise FetchError("encoded_response_not_supported")
            body = await self._read_body(reader, headers, max_body_bytes)
            return FetchResponse(
                status_code=status_code,
                headers=headers,
                body=body,
                protocol=protocol,
                cookie_attributes=cookie_attributes,
                tls_metadata=tls_metadata,
            )
        except FetchError:
            raise
        except ssl.SSLCertVerificationError as exc:
            raise FetchError("tls_verification_failed") from None
        except TimeoutError as exc:
            raise FetchError("timeout") from None
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError) as exc:
            raise FetchError("transport_error") from None
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except (OSError, ssl.SSLError):
                    pass

    async def _read_headers(
        self, reader: asyncio.StreamReader
    ) -> tuple[int, str, dict[str, tuple[str, ...]], tuple[dict[str, object], ...]]:
        raw = await reader.readuntil(b"\r\n\r\n")
        if len(raw) > 65536:
            raise FetchError("headers_too_large")
        lines = raw[:-4].split(b"\r\n")
        try:
            status_line = lines[0].decode("ascii")
            pieces = status_line.split(" ", 2)
            if (
                len(pieces) < 2
                or pieces[0] not in {"HTTP/1.0", "HTTP/1.1"}
                or len(pieces[1]) != 3
                or not pieces[1].isdigit()
            ):
                raise ValueError
            protocol = pieces[0]
            status_code = int(pieces[1])
            collected: dict[str, list[str]] = {}
            cookie_attributes: list[dict[str, object]] = []
            for line in lines[1:]:
                name, separator, value = line.partition(b":")
                if not separator:
                    raise ValueError
                key = name.decode("ascii").lower()
                if not _HEADER_NAME.fullmatch(key):
                    raise ValueError
                if key == "set-cookie":
                    raw_cookie = value.decode("latin-1").strip(" \t")
                    if len(raw_cookie.encode("latin-1")) > _MAX_HEADER_VALUE_BYTES:
                        raise FetchError("headers_too_large")
                    cookie_attributes.append(_parse_cookie_attributes(raw_cookie))
                    if len(cookie_attributes) > _MAX_HEADER_VALUES:
                        raise FetchError("headers_too_large")
                elif key in SAFE_RESPONSE_HEADER_NAMES:
                    header_value = value.decode("latin-1").strip(" \t")
                    if any(
                        (ord(char) < 0x20 and char != "\t") or ord(char) == 0x7F
                        for char in header_value
                    ):
                        raise ValueError
                    if len(header_value.encode("latin-1")) > _MAX_HEADER_VALUE_BYTES:
                        raise FetchError("headers_too_large")
                    values = collected.setdefault(key, [])
                    if key in _SINGLETON_HEADERS and values:
                        raise ValueError
                    if len(values) >= _MAX_HEADER_VALUES:
                        raise FetchError("headers_too_large")
                    values.append(header_value)
        except (UnicodeError, ValueError) as exc:
            raise FetchError("invalid_response") from None
        if status_code < 100 or status_code > 599:
            raise FetchError("invalid_response")
        return (
            status_code,
            protocol,
            {key: tuple(values) for key, values in collected.items()},
            tuple(cookie_attributes),
        )

    async def _read_body(
        self, reader: asyncio.StreamReader, headers: dict[str, tuple[str, ...]], limit: int
    ) -> bytes:
        transfer_values = headers.get("transfer-encoding", ())
        if transfer_values and "content-length" in headers:
            raise FetchError("invalid_response")
        if transfer_values:
            if transfer_values != ("chunked",):
                raise FetchError("invalid_response")
            return await self._read_chunked(reader, limit)

        length_values = headers.get("content-length", ())
        if length_values:
            try:
                length = int(length_values[0])
            except ValueError as exc:
                raise FetchError("invalid_response") from None
            if length < 0:
                raise FetchError("invalid_response")
            if length > limit:
                raise FetchError("response_too_large")
            return await reader.readexactly(length)

        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await reader.read(min(65536, limit - total + 1))
            if not chunk:
                return b"".join(chunks)
            total += len(chunk)
            if total > limit:
                raise FetchError("response_too_large")
            chunks.append(chunk)

    async def _read_chunked(self, reader: asyncio.StreamReader, limit: int) -> bytes:
        chunks: list[bytes] = []
        total = 0
        while True:
            line = await reader.readline()
            if len(line) > 128 or not line.endswith(b"\r\n"):
                raise FetchError("invalid_response")
            try:
                size = int(line[:-2].split(b";", 1)[0], 16)
            except ValueError as exc:
                raise FetchError("invalid_response") from None
            if size < 0:
                raise FetchError("invalid_response")
            if size == 0:
                trailer_bytes = 0
                while True:
                    trailer = await reader.readline()
                    trailer_bytes += len(trailer)
                    if trailer_bytes > 8192:
                        raise FetchError("headers_too_large")
                    if trailer == b"\r\n":
                        return b"".join(chunks)
                    if not trailer.endswith(b"\r\n"):
                        raise FetchError("invalid_response")
            if total + size > limit:
                raise FetchError("response_too_large")
            chunk = await reader.readexactly(size)
            if await reader.readexactly(2) != b"\r\n":
                raise FetchError("invalid_response")
            chunks.append(chunk)
            total += size


class SafeFetcher:
    def __init__(
        self,
        resolver: Resolver | None = None,
        transport: Transport | None = None,
        settings: Settings | None = None,
        max_body_bytes: int | None = None,
        max_redirects: int | None = None,
    ) -> None:
        self.settings = settings or Settings.from_environment()
        self.resolver = resolver or SystemResolver()
        self.transport = transport or DirectTransport(self.settings.request_timeout_seconds)
        self.max_body_bytes = (
            self.settings.max_response_bytes if max_body_bytes is None else max_body_bytes
        )
        self.max_redirects = self.settings.max_redirects if max_redirects is None else max_redirects
        if self.max_body_bytes < 1 or self.max_redirects < 0:
            raise ValueError("fetch limits are invalid")

    async def fetch(self, submitted_url: str, context: ScanContext) -> SafeFetchResult:
        started = time.perf_counter()
        try:
            current = normalize_target(submitted_url)
        except TargetError as exc:
            raise FetchError(str(exc)) from None
        requested_url = current.redacted_url
        redirect_chain = [requested_url]

        for redirect_count in range(self.max_redirects + 1):
            addresses = await self._resolve(current.host)
            for address in addresses:
                if not self._is_public_address(address):
                    raise FetchError("unsafe_destination")
            try:
                await context.consume_request()
            except RequestBudgetExceeded as exc:
                raise FetchError("request_budget_exceeded") from None

            try:
                async with context.semaphore:
                    async with asyncio.timeout(self.settings.request_timeout_seconds):
                        response = await self.transport.request(
                            current, addresses[0], self.max_body_bytes
                        )
            except TimeoutError as exc:
                raise FetchError("timeout") from None
            except FetchError:
                raise
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                raise FetchError("transport_error") from None

            if len(response.body) > self.max_body_bytes:
                raise FetchError("response_too_large")
            location_values = self._header_values(response.headers, "location")
            if len(location_values) > 1:
                raise FetchError("invalid_response")
            location = location_values[0] if location_values else None
            if response.status_code not in {301, 302, 303, 307, 308} or location is None:
                safe_headers = self._safe_headers(response.headers)
                if any(
                    value.lower() not in {"", "identity"}
                    for value in safe_headers.get("content-encoding", ())
                ):
                    raise FetchError("encoded_response_not_supported")
                content_types = safe_headers.get("content-type", ())
                return SafeFetchResult(
                    requested_url=requested_url,
                    final_url=current.redacted_url,
                    status_code=response.status_code,
                    content_type=content_types[0] if len(content_types) == 1 else None,
                    headers=safe_headers,
                    body=response.body,
                    protocol=response.protocol,
                    response_bytes=len(response.body),
                    elapsed_ms=max(0, int((time.perf_counter() - started) * 1000)),
                    redirect_chain=tuple(redirect_chain),
                    redirect_count=redirect_count,
                    fetched_at=datetime.now(timezone.utc),
                    cookie_attributes=response.cookie_attributes,
                    tls_metadata=response.tls_metadata,
                )
            if redirect_count >= self.max_redirects:
                raise FetchError("redirect_limit_exceeded")
            try:
                next_target = normalize_target(urljoin(current.url, location))
            except (TargetError, ValueError) as exc:
                raise FetchError("unsafe_redirect") from None
            same_origin = next_target.origin == current.origin
            https_upgrade = (
                current.scheme == "http"
                and next_target.scheme == "https"
                and next_target.host == current.host
            )
            if not same_origin and not https_upgrade:
                raise FetchError("redirect_out_of_scope")
            current = next_target
            redirect_chain.append(current.redacted_url)

        raise FetchError("redirect_limit_exceeded")

    @staticmethod
    def _header_values(
        headers: dict[str, str | tuple[str, ...]], name: str
    ) -> tuple[str, ...]:
        value = headers.get(name)
        if value is None:
            return ()
        return value if isinstance(value, tuple) else (value,)

    @classmethod
    def _safe_headers(
        cls, headers: dict[str, str | tuple[str, ...]]
    ) -> dict[str, tuple[str, ...]]:
        safe: dict[str, tuple[str, ...]] = {}
        for name, raw_values in headers.items():
            key = name.lower()
            values = raw_values if isinstance(raw_values, tuple) else (raw_values,)
            if key in _SINGLETON_HEADERS and len(values) > 1:
                raise FetchError("invalid_response")
            if key not in SAFE_RESPONSE_HEADER_NAMES or key == "location":
                continue
            if len(values) > _MAX_HEADER_VALUES or any(
                len(value.encode("utf-8")) > _MAX_HEADER_VALUE_BYTES for value in values
            ):
                raise FetchError("headers_too_large")
            safe[key] = tuple(cls._redact_header_value(value) for value in values)
        return safe

    @staticmethod
    def _redact_header_value(value: str) -> str:
        value = _BEARER_TOKEN.sub(r"\1[REDACTED]", value)
        return _SENSITIVE_ASSIGNMENT.sub(r"\1\2[REDACTED]", value)

    async def _resolve(self, host: str) -> list[str]:
        try:
            async with asyncio.timeout(self.settings.request_timeout_seconds):
                addresses = await self.resolver.resolve(host)
        except TimeoutError as exc:
            raise FetchError("timeout") from None
        except FetchError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise FetchError("dns_failed") from None
        if not addresses:
            raise FetchError("dns_failed")
        return list(dict.fromkeys(addresses))

    @staticmethod
    def _is_public_address(address: str) -> bool:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            return False
        return parsed.is_global and getattr(parsed, "ipv4_mapped", None) is None
