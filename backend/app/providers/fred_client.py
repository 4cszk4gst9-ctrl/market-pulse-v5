"""Live Federal Reserve Economic Data (FRED) async client with <120 req/min rate limiting, backoff, and tiered cache."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import date, timedelta
from typing import Any, Optional

from ..cache import (
    TTL_MACRO_DAILY,
    TTL_MACRO_LOW_FREQ,
    AsyncTokenBucket,
    TieredCacheStore,
)
from ..config import Settings
from ..macro_series import resolve_fred_series
from .http_client import AsyncHTTPClient

logger = logging.getLogger(__name__)

FRED_BASE_URL = "https://api.stlouisfed.org/fred"

WINDOW_DAYS: dict[str, int] = {
    "1M": 45,
    "3M": 110,
    "6M": 210,
    "1Y": 400,
    "3Y": 1150,
    "5Y": 1900,
    "10Y": 3700,
    "MAX": 10000,
}


def parse_fred_observations(
    raw_observations: list[dict[str, Any]],
    *,
    scale_divisor: float = 1.0,
) -> list[dict[str, Any]]:
    """Filter out FRED '.' missing values and convert numeric observations cleanly."""
    cleaned: list[dict[str, Any]] = []
    divisor = scale_divisor if scale_divisor and scale_divisor != 0 else 1.0
    for obs in raw_observations:
        dt = str(obs.get("date") or "").strip()
        val_raw = str(obs.get("value") or "").strip()
        if not dt or not val_raw or val_raw == ".":
            continue
        try:
            num = float(val_raw) / divisor
        except ValueError:
            continue
        cleaned.append({"date": dt, "value": round(num, 4)})
    return cleaned


class FredClient:
    """Rate-limited async FRED API client with exponential backoff, tiered SQLite caching, and graceful degradation."""

    def __init__(
        self,
        http: AsyncHTTPClient,
        settings: Settings,
        cache_store: TieredCacheStore,
    ) -> None:
        self.http = http
        self.settings = settings
        self.cache_store = cache_store
        # Cap comfortably under FRED's 120 req/min limit (90 req/min = 1.5 req/s, burst 15)
        self._limiter = AsyncTokenBucket(rate_per_second=1.5, capacity=15.0)

    @property
    def configured(self) -> bool:
        return bool(self.settings.fred_api_key)

    async def _request_json(self, path: str, params: dict[str, Any]) -> tuple[int, Any]:
        api_key = self.settings.fred_api_key
        if not api_key:
            return 0, None
        full_params = {**params, "api_key": api_key, "file_type": "json"}
        url = f"{FRED_BASE_URL}{path}"
        backoff = 0.6
        for attempt in range(3):
            await self._limiter.acquire()
            try:
                status, data = await self.http.get_json(url, params=full_params, use_curl=False, timeout=10.0)
                if status in (429, 503) and attempt < 2:
                    sleep_s = backoff * (2 ** attempt) + random.uniform(0.05, 0.35)
                    await asyncio.sleep(sleep_s)
                    continue
                return status, data
            except Exception as exc:
                logger.debug("FRED request error on %s (attempt %d): %s", path, attempt + 1, exc)
                if attempt < 2:
                    await asyncio.sleep(backoff * (2 ** attempt))
        return 503, None

    async def fetch_series(
        self,
        series_spec: str,
        *,
        window: str = "5Y",
        units: str = "auto",
        frequency: str = "",
        force: bool = False,
    ) -> dict[str, Any]:
        """Fetch historical FRED observations with tiered caching and graceful degradation when key is unset."""
        meta = resolve_fred_series(series_spec, units_override=units)
        win = window.strip().upper()
        if win not in WINDOW_DAYS:
            win = "5Y"

        ttl = TTL_MACRO_DAILY if meta["frequency"] in ("daily", "weekly") else TTL_MACRO_LOW_FREQ
        # For YoY (pc1), fetch an extra ~400 days so FRED can compute early observations cleanly
        extra_days = 400 if meta["units"] == "pc1" else 40
        days_back = WINDOW_DAYS[win]
        start_dt = (date.today() - timedelta(days=days_back + extra_days)).isoformat() if win != "MAX" else "1970-01-01"
        cutoff_dt = (date.today() - timedelta(days=days_back)).isoformat() if win != "MAX" else "1900-01-01"

        cache_key = f"fred81:{self.configured}:{meta['fred_id']}:{meta['units']}:{frequency or 'native'}:{win}"

        async def _live_fetch() -> dict[str, Any]:
            params: dict[str, Any] = {
                "series_id": meta["fred_id"],
                "observation_start": start_dt,
                "units": meta["units"],
                "sort_order": "asc",
            }
            if frequency:
                params["frequency"] = frequency

            status, data = await self._request_json("/series/observations", params)
            source="fred"
            if (status!=200 or not isinstance(data,dict) or not data.get("observations")) and not frequency:
                from .public_data import parse_csv
                await self._limiter.acquire()
                try:
                    code,text=await self.http.get_text("https://fred.stlouisfed.org/graph/fredgraph.csv",
                        params={"id":meta["fred_id"]},use_curl=True,timeout=8)
                    obs=parse_csv(text,meta) if code==200 else []
                    if obs:
                        data={"observations":obs}
                        status=200
                        source="fred_public_csv"
                except Exception:
                    logger.warning("No public observations for %s",meta["fred_id"])
            if status != 200 or not isinstance(data, dict):
                return {
                    **meta,
                    "window": win,
                    "configured": self.configured,
                    "status": "degraded" if self.configured else "unconfigured",
                    "degraded_reason": "Public history unavailable. Check the server FRED_API_KEY or retry later.",
                    "observations": [],
                    "latest": None,
                    "prior": None,
                    "delta": None,
                    "as_of": None,
                    "source": "fred_error",
                }

            all_obs = parse_fred_observations(
                data.get("observations") or [],
                scale_divisor=1 if meta["units"] in ("pc1","pch") else meta["scale_divisor"],
            )
            trimmed = [o for o in all_obs if o["date"] >= cutoff_dt]


            latest = trimmed[-1]["value"] if trimmed else None
            prior = trimmed[-2]["value"] if len(trimmed) >= 2 else None
            delta = round(latest - prior, 4) if (latest is not None and prior is not None) else None
            as_of = trimmed[-1]["date"] if trimmed else None

            return {
                **meta,
                "window": win,
                "configured": self.configured,
                "status": "ok" if trimmed else "empty",
                "degraded_reason": None,
                "observations": trimmed,
                "latest": latest,
                "prior": prior,
                "delta": delta,
                "as_of": as_of,
                "source": source,
            }

        payload, cache_status, age_s = await self.cache_store.get_or_fetch(
            "macro_series_cache",
            cache_key,
            ttl_seconds=ttl,
            stale_seconds=86400 * 14,
            fetcher=_live_fetch,
            force=force,
        )
        return {**payload, "cache_status": cache_status, "age_seconds": age_s}

    async def search_series(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        if not self.configured or not query.strip():
            return []
        status, data = await self._request_json(
            "/series/search",
            {"search_text": query.strip(), "limit": min(20, max(1, limit))},
        )
        if status != 200 or not isinstance(data, dict):
            return []
        out: list[dict[str, Any]] = []
        for s in (data.get("seriess") or [])[:limit]:
            sid = str(s.get("id") or "").upper()
            if not sid:
                continue
            out.append(
                {
                    "id": f"FRED:{sid}",
                    "fred_id": sid,
                    "name": str(s.get("title") or sid),
                    "frequency": str(s.get("frequency_short") or ""),
                    "units": str(s.get("units_short") or ""),
                    "source": source,
                }
            )
        return out
