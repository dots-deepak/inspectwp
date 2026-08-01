import logging
import time

import httpx

from app.clients.http_response import HttpResponse

logger = logging.getLogger(__name__)


class HttpClient:
    """A thin, reusable wrapper around ``httpx.Client``.

    One instance is built per target site (via ``base_url``) and reused for
    every request to that site. ``get()`` never raises on HTTP/network
    problems — it always returns an :class:`HttpResponse`.
    """

    def __init__(self, base_url: str = "", timeout: float = 10.0) -> None:
        self.client = httpx.Client(
            base_url=base_url,
            headers={"User-Agent": "InspectWP/0.1"},
            timeout=timeout,
            follow_redirects=True,
            verify=True,
        )

    def get(self, endpoint: str) -> HttpResponse:
        start = time.perf_counter()

        try:
            response = self.client.get(endpoint)
        except httpx.TimeoutException as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.error("Timeout after %.0f ms requesting %s", elapsed_ms, exc.request.url)
            return HttpResponse(
                url=str(exc.request.url),
                success=False,
                elapsed_ms=elapsed_ms,
                error="Request timed out",
            )
        except httpx.RequestError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000
            logger.error("Request failed for %s: %s", exc.request.url, exc)
            return HttpResponse(
                url=str(exc.request.url),
                success=False,
                elapsed_ms=elapsed_ms,
                error=f"Connection failed: {exc}",
            )

        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "Fetched %s -> %s in %.0f ms",
            response.url,
            response.status_code,
            elapsed_ms,
        )
        return HttpResponse(
            url=str(response.url),
            success=True,
            status_code=response.status_code,
            headers=dict(response.headers),
            text=response.text,
            elapsed_ms=elapsed_ms,
        )

    def close(self) -> None:
        """Release the underlying network connections."""
        self.client.close()
