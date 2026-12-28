"""Shared async HTTP client with curl_cffi Chrome TLS impersonation, httpx fallback, TTL cache, and semaphore."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

try:
    from curl_cffi.requests import AsyncSession as CurlAsyncSession  # type: ignore

    HAS_CURL_CFFI = True
except Exception:  # pragma: no cover - fallback when curl_cffi unavailable
    CurlAsyncSession = None
    HAS_CURL_CFFI = False

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class TTLCache:
    """Simple bounded in-memory TTL cache."""

    def __init__(self, max_items: int = 512) -> None:
        self.max_items = max_items
        self._store: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Optional[Any]:
        entry = self._store.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if len(self._store) >= self.max_items:
            # Evict expired entries first, then oldest
            now = time.monotonic()
            expired = [k for k, (exp, _) in self._store.items() if exp <= now]
            for k in expired:
                self._store.pop(k, None)
            if len(self._store) >= self.max_items:
                oldest_key = next(iter(self._store))
                self._store.pop(oldest_key, None)
        self._store[key] = (time.monotonic() + ttl_seconds, value)

    def clear(self) -> None:
        self._store.clear()


class AsyncHTTPClient:
    """Resilient async HTTP client preferring curl_cffi Chrome impersonation with httpx fallback."""

    def __init__(self, concurrency: int = 10, timeout: float = 12.0) -> None:
        self._semaphore = asyncio.Semaphore(max(1, concurrency))
        self._timeout = timeout
        self._httpx: Optional[httpx.AsyncClient] = None
        self._curl: Any = None
        self.cache = TTLCache(max_items=1024)

    async def _ensure_httpx(self) -> httpx.AsyncClient:
        if self._httpx is None or self._httpx.is_closed:
            self._httpx = httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=True,
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            )
        return self._httpx

    async def _ensure_curl(self) -> Any:
        if not HAS_CURL_CFFI:
            return None
        if self._curl is None:
            self._curl = CurlAsyncSession(impersonate="chrome", timeout=self._timeout)
        return self._curl

    async def get_text(
        self,
        url: str,
        *,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        use_curl: bool = True,
        timeout: Optional[float] = None,
    ) -> tuple[int, str]:
        req_timeout = timeout if timeout is not None else self._timeout
        async with self._semaphore:
            if use_curl and HAS_CURL_CFFI:
                try:
                    curl = await self._ensure_curl()
                    resp = await curl.get(url, params=params, headers=headers, timeout=req_timeout)
                    return int(resp.status_code), str(resp.text)
                except Exception as exc:
                    logger.debug("curl_cffi GET failed for %s (%s); falling back to httpx", url, exc)
            client = await self._ensure_httpx()
            resp = await client.get(url, params=params, headers=headers, timeout=req_timeout)
            return int(resp.status_code), resp.text

    async def get_json(
        self,
        url: str,
        *,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
        use_curl: bool = True,
        timeout: Optional[float] = None,
    ) -> tuple[int, Any]:
        req_timeout = timeout if timeout is not None else self._timeout
        async with self._semaphore:
            if use_curl and HAS_CURL_CFFI:
                try:
                    curl = await self._ensure_curl()
                    resp = await curl.get(url, params=params, headers=headers, timeout=req_timeout)
                    status = int(resp.status_code)
                    if status >= 400:
                        return status, None
                    return status, resp.json()
                except Exception as exc:
                    logger.debug("curl_cffi JSON failed for %s (%s); falling back to httpx", url, exc)
            client = await self._ensure_httpx()
            resp = await client.get(url, params=params, headers=headers, timeout=req_timeout)
            status = int(resp.status_code)
            if status >= 400:
                return status, None
            return status, resp.json()

    async def close(self) -> None:
        if self._httpx is not None and not self._httpx.is_closed:
            await self._httpx.aclose()
            self._httpx = None
        if self._curl is not None:
            try:
                await self._curl.close()
            except Exception:
                pass
            self._curl = None
