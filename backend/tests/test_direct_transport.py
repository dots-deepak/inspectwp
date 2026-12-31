import asyncio
import ssl
import unittest
from unittest.mock import AsyncMock, patch

from app.core.safe_fetch import DirectTransport, FetchError
from app.core.target import normalize_target


PUBLIC_IP = "93.184.216.34"


class FixtureWriter:
    def __init__(self, peer: str, ssl_object=None) -> None:
        self.peer = (peer, 443)
        self.ssl_object = ssl_object
        self.written = b""
        self.closed = False

    def get_extra_info(self, key: str):
        if key == "peername":
            return self.peer
        if key == "ssl_object":
            return self.ssl_object
        return None

    def write(self, value: bytes) -> None:
        self.written = value

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


def fixture_reader(payload: bytes) -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_data(payload)
    reader.feed_eof()
    return reader


class FixtureSSLObject:
    def getpeercert(self):
        return {
            "subject": ((('commonName', 'example.com'),),),
            "issuer": ((('commonName', 'Fixture CA'),),),
            "notBefore": "Jan  1 00:00:00 2026 GMT",
            "notAfter": "Jan  1 00:00:00 2027 GMT",
        }

    def cipher(self):
        return ("TLS_AES_128_GCM_SHA256", "TLSv1.3", 128)

    def version(self):
        return "TLSv1.3"


class DirectTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_connects_to_validated_ip_and_keeps_tls_hostname_verification(self) -> None:
        writer = FixtureWriter(PUBLIC_IP, FixtureSSLObject())
        response_bytes = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nok"
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(response_bytes), writer)),
        ) as connect:
            result = await DirectTransport(2).request(
                normalize_target("https://example.com/path"), PUBLIC_IP, 32
            )

        kwargs = connect.await_args.kwargs
        self.assertEqual(kwargs["host"], PUBLIC_IP)
        self.assertEqual(kwargs["server_hostname"], "example.com")
        self.assertEqual(kwargs["ssl"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(kwargs["ssl"].check_hostname)
        self.assertIn(b"Host: example.com", writer.written)
        self.assertEqual(result.body, b"ok")
        self.assertEqual(result.tls_metadata["protocol"], "TLSv1.3")
        self.assertTrue(result.tls_metadata["verified"])

    async def test_rejects_actual_peer_mismatch_before_sending_request(self) -> None:
        writer = FixtureWriter("93.184.216.35")
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(b""), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 32
                )

        self.assertEqual(caught.exception.code, "peer_mismatch")
        self.assertEqual(writer.written, b"")
        self.assertTrue(writer.closed)

    async def test_caps_content_length_before_reading_body(self) -> None:
        payload = b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n"
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "response_too_large")

    async def test_rejects_compressed_body_without_decoding(self) -> None:
        payload = b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: 1\r\n\r\nx"
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "encoded_response_not_supported")

    async def test_rejects_ambiguous_transfer_encoding_and_content_length(self) -> None:
        payload = (
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n"
            b"Content-Length: 1\r\n\r\n0\r\n\r\n"
        )
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "invalid_response")

    async def test_preserves_repeated_safe_headers_and_omits_sensitive_headers(self) -> None:
        payload = (
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n"
            b"Cache-Control: public\r\nCache-Control: max-age=60\r\n"
            b"Set-Cookie: session=secret-cookie; Secure; HttpOnly; SameSite=Lax; Path=/\r\n"
            b"Authorization: Bearer secret-token\r\n"
            b"Content-Length: 2\r\n\r\nok"
        )
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            result = await DirectTransport(2).request(
                normalize_target("https://example.com/"), PUBLIC_IP, 8
            )

        self.assertEqual(result.protocol, "HTTP/1.1")
        self.assertEqual(result.headers["cache-control"], ("public", "max-age=60"))
        self.assertEqual(result.headers["content-type"], ("text/html",))
        self.assertNotIn("set-cookie", result.headers)
        self.assertNotIn("authorization", result.headers)
        self.assertNotIn("secret-cookie", repr(result))
        self.assertEqual(result.cookie_attributes[0]["samesite"], "Lax")
        self.assertTrue(result.cookie_attributes[0]["secure"])
        self.assertTrue(result.cookie_attributes[0]["httponly"])
        self.assertNotIn("session", repr(result.cookie_attributes))

    async def test_rejects_oversized_allowlisted_header_value(self) -> None:
        payload = b"HTTP/1.1 200 OK\r\nServer: " + b"x" * 4097 + b"\r\nContent-Length: 0\r\n\r\n"
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "headers_too_large")

    async def test_caps_repeated_header_value_count(self) -> None:
        repeated = b"".join(b"Cache-Control: public\r\n" for _ in range(17))
        payload = b"HTTP/1.1 200 OK\r\n" + repeated + b"Content-Length: 0\r\n\r\n"
        writer = FixtureWriter(PUBLIC_IP)
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(return_value=(fixture_reader(payload), writer)),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "headers_too_large")

    async def test_rejects_invalid_tls_certificate(self) -> None:
        writer = FixtureWriter(PUBLIC_IP)
        certificate_error = ssl.SSLCertVerificationError("synthetic certificate detail")
        with patch(
            "app.core.safe_fetch.asyncio.open_connection",
            new=AsyncMock(side_effect=certificate_error),
        ):
            with self.assertRaises(FetchError) as caught:
                await DirectTransport(2).request(
                    normalize_target("https://example.com/"), PUBLIC_IP, 8
                )

        self.assertEqual(caught.exception.code, "tls_verification_failed")
        self.assertNotIn("synthetic certificate detail", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
