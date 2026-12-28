"""Zero-key macro feeds (full 11-tenor US Treasury XML yield curve, Fiscal Data debt, Fed RSS, BLS/FOMC/PCE catalysts), disambiguated news, and optional Finnhub/FRED."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional
from urllib.parse import quote_plus

from ..cache import TTL_MACRO_DAILY, TieredCacheStore
from ..config import Settings
from .http_client import AsyncHTTPClient

logger = logging.getLogger(__name__)

TREASURY_TENORS: list[tuple[str, str]] = [
    ("1M", "BC_1MONTH"),
    ("3M", "BC_3MONTH"),
    ("6M", "BC_6MONTH"),
    ("1Y", "BC_1YEAR"),
    ("2Y", "BC_2YEAR"),
    ("3Y", "BC_3YEAR"),
    ("5Y", "BC_5YEAR"),
    ("7Y", "BC_7YEAR"),
    ("10Y", "BC_10YEAR"),
    ("20Y", "BC_20YEAR"),
    ("30Y", "BC_30YEAR"),
]

# Official published Federal Reserve FOMC decision dates & BEA/BLS recurring schedules (2026-2027)
KNOWN_MACRO_SCHEDULE: list[dict[str, str]] = [
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-01-13", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-01-28", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-01-30", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-02-11", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-02-27", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-03-11", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-03-18", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-03-27", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-04-10", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-04-29", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-04-30", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-05-12", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-05-29", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-06-10", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-06-17", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-06-26", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-07-14", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-07-29", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-07-31", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-08-12", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-08-28", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-09-11", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-09-16", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-09-25", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-10-14", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-10-28", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-10-30", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-11-12", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-11-25", "source": "BEA Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2026-12-09", "source": "Federal Reserve"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2026-12-10", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2026-12-23", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-01-13", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2027-01-27", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-01-29", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-02-10", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-02-26", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-03-10", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2027-03-17", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-03-26", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-04-13", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2027-04-28", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-04-30", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-05-12", "source": "BLS Schedule"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-05-28", "source": "BEA Schedule"},
    {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-06-10", "source": "BLS Schedule"},
    {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2027-06-16", "source": "Federal Reserve"},
    {"event": "PCE Price Index", "category": "PCE", "date": "2027-06-25", "source": "BEA Schedule"},
]


def _parse_treasury_xml(xml_text: str) -> list[dict[str, Any]]:
    """Parse US Treasury daily par yield curve XML into sorted rows with all 11 tenors."""
    rows: list[dict[str, Any]] = []
    tag_to_tenor = {xml_tag: label for label, xml_tag in TREASURY_TENORS}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return rows

    for entry in root.iter():
        if not entry.tag.endswith("properties"):
            continue
        date_str: Optional[str] = None
        rates: dict[str, Optional[float]] = {label: None for label, _ in TREASURY_TENORS}
        for child in entry:
            tag = child.tag.split("}")[-1]
            text = (child.text or "").strip()
            if not text:
                continue
            if tag == "NEW_DATE":
                date_str = text[:10]
            elif tag in tag_to_tenor:
                try:
                    rates[tag_to_tenor[tag]] = round(float(text), 3)
                except ValueError:
                    pass
        if date_str and (rates.get("2Y") is not None or rates.get("10Y") is not None):
            rows.append(
                {
                    "date": date_str,
                    "us2y": rates.get("2Y"),
                    "us10y": rates.get("10Y"),
                    "rates": rates,
                }
            )

    rows.sort(key=lambda r: r["date"])
    return rows


def _extract_company_tokens(company_name: str) -> list[str]:
    stop = {
        "inc", "corp", "corporation", "ltd", "limited", "plc", "nv", "n.v.", "sa", "s.a.",
        "se", "ag", "co", "company", "holdings", "holding", "group", "the", "etf", "trust",
        "fund", "spdr", "ishares", "vanguard", "invesco", "select", "sector", "index",
    }
    words = re.findall(r"[A-Za-z0-9]{2,}", company_name.lower())
    return [w for w in words if w not in stop][:4]


def _is_relevant_headline(title: str, symbol: str, company_name: str) -> bool:
    t_lower = title.lower()
    base_sym = symbol.split(".")[0].split("^")[-1].lower()
    tokens = _extract_company_tokens(company_name)
    for tok in tokens:
        if len(tok) >= 3 and re.search(rf"\b{re.escape(tok)}\b", t_lower):
            return True
    if len(base_sym) >= 3 and re.search(rf"\b{re.escape(base_sym)}\b", t_lower):
        return True
    if len(base_sym) <= 2:
        if f"({base_sym})" in t_lower or f"${base_sym}" in t_lower or f":{base_sym}" in t_lower:
            return True
        return False
    return False


def _closest_row_on_or_before(rows: list[dict[str, Any]], target_iso: str) -> Optional[dict[str, Any]]:
    eligible = [r for r in rows if r["date"] <= target_iso]
    if eligible:
        return eligible[-1]
    return rows[0] if rows else None


class MacroNewsProvider:
    """Fetches US Treasury full yield curve, Fiscal Data debt, Fed RSS, BLS/FOMC/PCE catalysts, and disambiguated news."""

    def __init__(
        self,
        http: AsyncHTTPClient,
        settings: Settings,
        cache_store: Optional[TieredCacheStore] = None,
    ) -> None:
        self.http = http
        self.settings = settings
        self.cache_store = cache_store

    async def fetch_full_yield_curve(self, *, force: bool = False) -> dict[str, Any]:
        """Fetch full 11-tenor Par Yield Curve (1M..30Y) for Current, 1M Ago, and 1Y Ago from US Treasury XML."""

        async def _live() -> dict[str, Any]:
            now = datetime.now(timezone.utc)
            years = [now.year, now.year - 1]
            all_rows: list[dict[str, Any]] = []
            for yr in years:
                url = (
                    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                    f"pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value={yr}"
                )
                try:
                    status, xml_text = await self.http.get_text(url, use_curl=False, timeout=12.0)
                    if status == 200 and xml_text:
                        all_rows.extend(_parse_treasury_xml(xml_text))
                except Exception as exc:
                    logger.debug("US Treasury full-year XML fetch failed for %s: %s", yr, exc)

            # Fallback to current + prior month XML if full-year query timed out
            if not all_rows:
                months_to_try = [now.strftime("%Y%m")]
                prev_y = now.year - 1 if now.month == 1 else now.year
                prev_m = 12 if now.month == 1 else now.month - 1
                months_to_try.append(f"{prev_y:04d}{prev_m:02d}")
                for ym in months_to_try:
                    url = (
                        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                        f"pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month={ym}"
                    )
                    try:
                        status, xml_text = await self.http.get_text(url, use_curl=False, timeout=10.0)
                        if status == 200 and xml_text:
                            all_rows.extend(_parse_treasury_xml(xml_text))
                    except Exception:
                        pass

            dedup = {r["date"]: r for r in all_rows}
            ordered = [dedup[d] for d in sorted(dedup.keys())]
            tenors = [label for label, _ in TREASURY_TENORS]

            if not ordered:
                return {
                    "tenors": tenors,
                    "current": [None] * len(tenors),
                    "one_month_ago": [None] * len(tenors),
                    "one_year_ago": [None] * len(tenors),
                    "as_of": None,
                    "one_month_ago_date": None,
                    "one_year_ago_date": None,
                    "us2y": None,
                    "us2y_change_bps": None,
                    "us10y": None,
                    "us10y_change_bps": None,
                    "spread_2s10s_bps": None,
                    "spread_2s10s_change_bps": None,
                    "shape": "Unavailable",
                    "source": "unavailable",
                }

            latest = ordered[-1]
            prev = ordered[-2] if len(ordered) >= 2 else None
            latest_dt = date.fromisoformat(latest["date"])
            row_1m = _closest_row_on_or_before(ordered, (latest_dt - timedelta(days=30)).isoformat())
            row_1y = _closest_row_on_or_before(ordered, (latest_dt - timedelta(days=365)).isoformat())

            us10y = latest.get("us10y")
            us2y = latest.get("us2y")
            spread_bps = round((us10y - us2y) * 100.0, 1) if (us10y is not None and us2y is not None) else None
            us10y_chg = (
                round((us10y - prev["us10y"]) * 100.0, 1)
                if (prev and us10y is not None and prev.get("us10y") is not None)
                else None
            )
            us2y_chg = (
                round((us2y - prev["us2y"]) * 100.0, 1)
                if (prev and us2y is not None and prev.get("us2y") is not None)
                else None
            )
            prev_spread = (
                (prev["us10y"] - prev["us2y"]) * 100.0
                if (prev and prev.get("us10y") is not None and prev.get("us2y") is not None)
                else None
            )
            spread_chg = round(spread_bps - prev_spread, 1) if (spread_bps is not None and prev_spread is not None) else None

            if spread_bps is None:
                shape = "Unavailable"
            elif spread_bps < -5.0:
                shape = "Inverted"
            elif spread_bps <= 15.0:
                shape = "Flat"
            else:
                shape = "Normal"

            return {
                "tenors": tenors,
                "current": [latest["rates"].get(t) for t in tenors],
                "one_month_ago": [row_1m["rates"].get(t) if row_1m else None for t in tenors],
                "one_year_ago": [row_1y["rates"].get(t) if row_1y else None for t in tenors],
                "as_of": latest["date"],
                "one_month_ago_date": row_1m["date"] if row_1m else None,
                "one_year_ago_date": row_1y["date"] if row_1y else None,
                "us2y": us2y,
                "us2y_change_bps": us2y_chg,
                "us10y": us10y,
                "us10y_change_bps": us10y_chg,
                "spread_2s10s_bps": spread_bps,
                "spread_2s10s_change_bps": spread_chg,
                "shape": shape,
                "source": "us_treasury_xml",
            }

        if self.cache_store is not None:
            payload, cache_status, age_s = await self.cache_store.get_or_fetch(
                "macro_series_cache",
                "treasury:full_yield_curve",
                ttl_seconds=TTL_MACRO_DAILY,
                stale_seconds=86400 * 7,
                fetcher=_live,
                force=force,
            )
            return {**payload, "cache_status": cache_status, "age_seconds": age_s}

        data = await _live()
        return {**data, "cache_status": "live", "age_seconds": 0}

    async def fetch_treasury_yields(self) -> dict[str, Any]:
        """Fetch US2Y, US10Y, and 2s10s spread (backed by full yield curve cache + optional FRED fallback)."""
        curve = await self.fetch_full_yield_curve()
        if curve.get("us10y") is not None or curve.get("us2y") is not None:
            return {
                "us2y": curve.get("us2y"),
                "us2y_change_bps": curve.get("us2y_change_bps"),
                "us10y": curve.get("us10y"),
                "us10y_change_bps": curve.get("us10y_change_bps"),
                "spread_2s10s_bps": curve.get("spread_2s10s_bps"),
                "spread_2s10s_change_bps": curve.get("spread_2s10s_change_bps"),
                "as_of": curve.get("as_of"),
                "source": curve.get("source", "us_treasury_xml"),
            }
        if self.settings.fred_api_key:
            fred = await self._fetch_fred_yields()
            if fred:
                return fred
        return {
            "us2y": None,
            "us2y_change_bps": None,
            "us10y": None,
            "us10y_change_bps": None,
            "spread_2s10s_bps": None,
            "spread_2s10s_change_bps": None,
            "as_of": None,
            "source": "unavailable",
        }

    async def fetch_fiscal_debt(self, *, force: bool = False) -> dict[str, Any]:
        """Fetch daily U.S. Public Debt from Treasury Fiscal Data API (zero API key required)."""

        async def _live() -> dict[str, Any]:
            url = (
                "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/"
                "accounting/od/debt_to_penny?sort=-record_date&page[size]=30"
            )
            try:
                status, data = await self.http.get_json(url, use_curl=False, timeout=10.0)
                if status != 200 or not isinstance(data, dict):
                    raise ValueError(f"HTTP {status}")
                rows = data.get("data") or []
                parsed: list[dict[str, Any]] = []
                for r in reversed(rows):
                    dt = str(r.get("record_date") or "").strip()
                    val_s = str(r.get("tot_pub_debt_out_amt") or "").strip()
                    if not dt or not val_s:
                        continue
                    try:
                        val_num = float(val_s)
                    except ValueError:
                        continue
                    parsed.append({"date": dt, "value": round(val_num / 1e12, 4), "raw_usd": val_num})
                if not parsed:
                    raise ValueError("Empty debt rows")
                latest = parsed[-1]
                prior = parsed[-2] if len(parsed) >= 2 else None
                delta_b = round((latest["raw_usd"] - prior["raw_usd"]) / 1e9, 2) if prior else None
                return {
                    "total_public_debt": latest["raw_usd"],
                    "total_public_debt_trillions": round(latest["raw_usd"] / 1e12, 3),
                    "delta_billions": delta_b,
                    "record_date": latest["date"],
                    "history": [{"date": p["date"], "value": p["value"]} for p in parsed],
                    "source": "treasury_fiscal_data",
                }
            except Exception as exc:
                logger.debug("Fiscal Data Debt-to-Penny fetch failed: %s", exc)
                return {
                    "total_public_debt": None,
                    "total_public_debt_trillions": None,
                    "delta_billions": None,
                    "record_date": None,
                    "history": [],
                    "source": "unavailable",
                }

        if self.cache_store is not None:
            payload, cache_status, age_s = await self.cache_store.get_or_fetch(
                "macro_series_cache",
                "treasury:debt_to_penny",
                ttl_seconds=TTL_MACRO_DAILY,
                stale_seconds=86400 * 7,
                fetcher=_live,
                force=force,
            )
            return {**payload, "cache_status": cache_status, "age_seconds": age_s}

        return await _live()

    async def _fetch_fred_yields(self) -> Optional[dict[str, Any]]:
        api_key = self.settings.fred_api_key
        if not api_key:
            return None

        async def _get_series(series_id: str) -> list[tuple[str, float]]:
            url = "https://api.stlouisfed.org/fred/series/observations"
            params = {
                "series_id": series_id,
                "api_key": api_key,
                "file_type": "json",
                "sort_order": "desc",
                "limit": 5,
            }
            status, data = await self.http.get_json(url, params=params, use_curl=False, timeout=8.0)
            if status != 200 or not isinstance(data, dict):
                return []
            out: list[tuple[str, float]] = []
            for obs in data.get("observations") or []:
                val = obs.get("value")
                if val and val != ".":
                    try:
                        out.append((obs["date"], float(val)))
                    except ValueError:
                        pass
            return out

        try:
            d10 = await _get_series("DGS10")
            d2 = await _get_series("DGS2")
            if not d10:
                return None
            us10y = d10[0][1]
            us10y_chg = round((d10[0][1] - d10[1][1]) * 100.0, 1) if len(d10) >= 2 else None
            us2y = d2[0][1] if d2 else None
            us2y_chg = round((d2[0][1] - d2[1][1]) * 100.0, 1) if len(d2) >= 2 else None
            spread = round((us10y - us2y) * 100.0, 1) if us2y is not None else None
            prev_spread = (
                round((d10[1][1] - d2[1][1]) * 100.0, 1) if (len(d10) >= 2 and len(d2) >= 2) else None
            )
            spread_chg = round(spread - prev_spread, 1) if (spread is not None and prev_spread is not None) else None
            return {
                "us2y": us2y,
                "us2y_change_bps": us2y_chg,
                "us10y": us10y,
                "us10y_change_bps": us10y_chg,
                "spread_2s10s_bps": spread,
                "spread_2s10s_change_bps": spread_chg,
                "as_of": d10[0][0],
                "source": "fred",
            }
        except Exception as exc:
            logger.debug("FRED yield fetch failed: %s", exc)
            return None

    async def fetch_macro_catalysts(self, today: Optional[date] = None) -> list[dict[str, Any]]:
        """Return upcoming FOMC, CPI, and PCE catalysts (checks live BLS CPI schedule + official calendar)."""
        ref_today = today or datetime.now(timezone.utc).date()
        cache_key = f"macro:catalysts:{ref_today.isoformat()}"
        cached = self.http.cache.get(cache_key)
        if cached is not None:
            return cached

        live_cpi_date = await self._fetch_bls_next_cpi_date(ref_today)

        upcoming: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()
        if live_cpi_date:
            upcoming.append(
                {
                    "event": "CPI Inflation Report",
                    "category": "CPI",
                    "date": live_cpi_date.isoformat(),
                    "days_until": (live_cpi_date - ref_today).days,
                    "source": "BLS Live Schedule",
                }
            )
            seen_keys.add(("CPI", live_cpi_date.isoformat()))

        for item in KNOWN_MACRO_SCHEDULE:
            try:
                ev_date = date.fromisoformat(item["date"])
            except ValueError:
                continue
            if ev_date < ref_today:
                continue
            key = (item["category"], item["date"])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            upcoming.append(
                {
                    "event": item["event"],
                    "category": item["category"],
                    "date": item["date"],
                    "days_until": (ev_date - ref_today).days,
                    "source": item["source"],
                }
            )

        upcoming.sort(key=lambda x: x["date"])

        selected: list[dict[str, Any]] = []
        picked_cats: set[str] = set()
        for item in upcoming:
            cat = item["category"]
            if cat not in picked_cats:
                selected.append(item)
                picked_cats.add(cat)
            if len(picked_cats) == 3:
                break
        for item in upcoming:
            if item not in selected and len(selected) < 4:
                selected.append(item)

        selected.sort(key=lambda x: x["date"])
        self.http.cache.set(cache_key, selected, 3600.0)
        return selected

    def get_macro_events_in_range(self, start_date: str, end_date: str) -> list[dict[str, Any]]:
        """Return FOMC and CPI catalyst dates falling inside [start_date, end_date] for chart event pins."""
        events: list[dict[str, Any]] = []
        for item in KNOWN_MACRO_SCHEDULE:
            if item["category"] not in ("FOMC", "CPI"):
                continue
            if start_date <= item["date"] <= end_date:
                events.append(
                    {
                        "date": item["date"],
                        "category": item["category"],
                        "label": item["category"],
                        "title": item["event"],
                        "source": item["source"],
                    }
                )
        return events

    async def _fetch_bls_next_cpi_date(self, ref_today: date) -> Optional[date]:
        url = "https://www.bls.gov/schedule/news_release/cpi.htm"
        try:
            status, html = await self.http.get_text(
                url,
                headers={"User-Agent": "MarketPulseV6/1.0 (+https://github.com/4cszk4gst9-ctrl/market-pulse-v5)"},
                use_curl=False,
                timeout=6.0,
            )
            if status != 200 or not html:
                return None
            matches = re.findall(
                r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),\s+(202\d)\b",
                html,
            )
            candidates: list[date] = []
            for m_name, day_s, year_s in matches:
                try:
                    parsed = datetime.strptime(f"{m_name} {day_s} {year_s}", "%B %d %Y").date()
                    if parsed >= ref_today:
                        candidates.append(parsed)
                except ValueError:
                    continue
            if candidates:
                return min(candidates)
        except Exception as exc:
            logger.debug("BLS CPI schedule fetch failed: %s", exc)
        return None

    async def fetch_fed_rss(self, limit: int = 12) -> list[dict[str, Any]]:
        """Fetch official Federal Reserve press releases and speeches RSS feeds (zero-key)."""
        urls = [
            ("https://www.federalreserve.gov/feeds/press_monetary.xml", "Federal Reserve (FOMC)"),
            ("https://www.federalreserve.gov/feeds/press_all.xml", "Federal Reserve"),
            ("https://www.federalreserve.gov/feeds/speeches.xml", "Federal Reserve Speeches"),
        ]
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for url, pub in urls:
            rows = await self._parse_rss_feed(url, default_publisher=pub, source="fed_rss")
            for r in rows:
                norm = re.sub(r"\W+", "", r["title"].lower())[:80]
                if norm and norm not in seen:
                    seen.add(norm)
                    items.append(r)
        items.sort(key=lambda x: x.get("published_at") or "", reverse=True)
        return items[:limit]

    async def fetch_finnhub_general_news(self, limit: int = 12) -> list[dict[str, Any]]:
        """Optional Finnhub general market news when FINNHUB_API_KEY is configured."""
        if not self.settings.finnhub_api_key:
            return []
        try:
            status, data = await self.http.get_json(
                "https://finnhub.io/api/v1/news",
                params={"category": "general", "token": self.settings.finnhub_api_key},
                use_curl=False,
                timeout=8.0,
            )
            if status != 200 or not isinstance(data, list):
                return []
            out: list[dict[str, Any]] = []
            for row in data[:limit]:
                title = str(row.get("headline") or "").strip()
                link = str(row.get("url") or "").strip()
                if not title or not link:
                    continue
                ts = row.get("datetime")
                iso = (
                    datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
                    if isinstance(ts, (int, float))
                    else None
                )
                out.append(
                    {
                        "title": title,
                        "link": link,
                        "publisher": str(row.get("source") or "Finnhub"),
                        "published_at": iso,
                        "source": "finnhub",
                    }
                )
            return out
        except Exception as exc:
            logger.debug("Finnhub general news failed: %s", exc)
            return []

    async def fetch_news(self, symbol: str, company_name: str, limit: int = 8) -> list[dict[str, Any]]:
        """Fetch disambiguated RSS headlines from Yahoo Finance RSS + Google News RSS."""
        sym = symbol.strip().upper()
        cache_key = f"news:{sym}:{limit}"
        cached = self.http.cache.get(cache_key)
        if cached is not None:
            return cached

        headlines: list[dict[str, Any]] = []
        seen_titles: set[str] = set()

        yahoo_rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote_plus(sym)}&region=US&lang=en-US"
        yahoo_items = await self._parse_rss_feed(yahoo_rss_url, default_publisher="Yahoo Finance", source="yahoo_rss")
        for item in yahoo_items:
            norm = re.sub(r"\W+", "", item["title"].lower())[:80]
            if norm and norm not in seen_titles:
                seen_titles.add(norm)
                headlines.append(item)

        if len(headlines) < limit:
            clean_name = re.sub(
                r"\b(Inc\.?|Corp\.?|Corporation|Ltd\.?|PLC|N\.V\.|S\.A\.|Holdings?)\b",
                "",
                company_name,
                flags=re.I,
            ).strip()
            query_parts = []
            if clean_name and clean_name.upper() != sym:
                query_parts.append(f'"{clean_name}"')
            query_parts.append(f'"{sym}"')
            q = f"({' OR '.join(query_parts)}) (stock OR shares OR earnings OR market)"
            gnews_url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-US&gl=US&ceid=US:en"
            g_items = await self._parse_rss_feed(gnews_url, default_publisher="Google News", source="google_news_rss")
            for item in g_items:
                if not _is_relevant_headline(item["title"], sym, company_name):
                    continue
                norm = re.sub(r"\W+", "", item["title"].lower())[:80]
                if norm and norm not in seen_titles:
                    seen_titles.add(norm)
                    headlines.append(item)

        result = headlines[:limit]
        self.http.cache.set(cache_key, result, 600.0)
        return result

    async def _parse_rss_feed(
        self, url: str, *, default_publisher: str, source: str
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        try:
            status, xml_text = await self.http.get_text(url, use_curl=False, timeout=7.0)
            if status != 200 or not xml_text:
                return items
            root = ET.fromstring(xml_text)
            for item in root.findall(".//item")[:15]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub_raw = (item.findtext("pubDate") or "").strip()
                src_el = item.find("source")
                publisher = (src_el.text or "").strip() if src_el is not None and src_el.text else default_publisher
                if not title or not link:
                    continue
                if publisher and title.endswith(f" - {publisher}"):
                    title = title[: -(len(publisher) + 3)].strip()
                published_iso: Optional[str] = None
                if pub_raw:
                    try:
                        published_iso = parsedate_to_datetime(pub_raw).astimezone(timezone.utc).isoformat()
                    except Exception:
                        published_iso = pub_raw
                items.append(
                    {
                        "title": title,
                        "link": link,
                        "publisher": publisher,
                        "published_at": published_iso,
                        "source": source,
                    }
                )
        except Exception as exc:
            logger.debug("RSS parse failed for %s: %s", url, exc)
        return items

    async def fetch_sec_filings(self, symbol: str, limit: int = 6) -> list[dict[str, Any]]:
        """Legacy helper preserved for compatibility; primary EDGAR access now lives in EdgarClient."""
        identity = self.settings.sec_identity
        if not identity:
            return []
        sym = symbol.strip().upper()
        if "." in sym or "^" in sym or "=" in sym or "-" in sym:
            return []
        return []
