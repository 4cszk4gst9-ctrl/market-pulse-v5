"""Multi-source global market data provider: Yahoo Finance (query1->query2), Twelve Data, Finnhub, Stooq."""

from __future__ import annotations

import csv
import io
import logging
import math
from datetime import datetime, timezone
from typing import Any, Optional

from ..config import Settings
from .http_client import AsyncHTTPClient

logger = logging.getLogger(__name__)

YAHOO_HOSTS = ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com")

CURRENCY_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "EUR": "€",
    "JPY": "¥",
    "GBP": "£",
    "GBp": "£",
    "GBX": "£",
    "CAD": "C$",
    "HKD": "HK$",
    "AUD": "A$",
    "CHF": "CHF ",
    "INR": "₹",
    "KRW": "₩",
    "CNY": "¥",
    "CNH": "¥",
    "TWD": "NT$",
    "SGD": "S$",
    "SEK": "kr ",
    "NOK": "kr ",
    "DKK": "kr ",
    "BRL": "R$",
    "MXN": "MX$",
    "ZAR": "R",
    "NZD": "NZ$",
    "PLN": "zł",
}

EXCHANGE_DEFAULT_CURRENCY: dict[str, str] = {
    ".T": "JPY",
    ".AS": "EUR",
    ".DE": "EUR",
    ".PA": "EUR",
    ".MI": "EUR",
    ".MC": "EUR",
    ".BR": "EUR",
    ".L": "GBP",
    ".TO": "CAD",
    ".V": "CAD",
    ".HK": "HKD",
    ".AX": "AUD",
    ".SW": "CHF",
    ".NS": "INR",
    ".BO": "INR",
    ".KS": "KRW",
    ".TW": "TWD",
    ".SI": "SGD",
    ".ST": "SEK",
}

STOOQ_SUFFIX_MAP: dict[str, str] = {
    ".T": ".jp",
    ".L": ".uk",
    ".DE": ".de",
    ".AS": ".nl",
    ".PA": ".fr",
    ".SW": ".ch",
    ".HK": ".hk",
    ".TO": ".ca",
    ".AX": ".au",
}

TWELVEDATA_EXCHANGE_MAP: dict[str, str] = {
    ".T": "TSE",
    ".L": "LSE",
    ".DE": "XETR",
    ".AS": "XAMS",
    ".PA": "XPAR",
    ".TO": "TSX",
    ".HK": "HKEX",
    ".AX": "ASX",
    ".SW": "SIX",
    ".NS": "NSE",
}

ALLOWED_QUOTE_TYPES = {
    "EQUITY",
    "ETF",
    "INDEX",
    "FUTURE",
    "CURRENCY",
    "MUTUALFUND",
    "ADR",
    "COMMON STOCK",
    "ETP",
}


def get_currency_symbol(code: Optional[str]) -> str:
    if not code:
        return "$"
    return CURRENCY_SYMBOLS.get(code, CURRENCY_SYMBOLS.get(code.upper(), f"{code.upper()} "))


def infer_currency_from_symbol(symbol: str) -> str:
    upper = symbol.upper()
    for suffix, curr in EXCHANGE_DEFAULT_CURRENCY.items():
        if upper.endswith(suffix):
            return curr
    return "USD"


def to_stooq_symbol(symbol: str) -> str:
    """Translate Yahoo-style global symbol into Stooq CSV symbol."""
    raw = symbol.strip()
    upper = raw.upper()

    special = {
        "^GSPC": "^spx",
        "^IXIC": "^ndq",
        "^DJI": "^dji",
        "^VIX": "^vix",
        "^TNX": "10usy.b",
        "CL=F": "cl.f",
        "GC=F": "gc.f",
        "DX-Y.NYB": "dx.f",
    }
    if upper in special:
        return special[upper]

    for yahoo_suffix, stooq_suffix in STOOQ_SUFFIX_MAP.items():
        if upper.endswith(yahoo_suffix):
            base = upper[: -len(yahoo_suffix)]
            if yahoo_suffix == ".HK" and base.isdigit():
                base = str(int(base))
            return f"{base.lower()}{stooq_suffix}"

    if upper.startswith("^"):
        return upper.lower()

    if "=X" in upper:
        return upper.replace("=X", "").lower()

    if "=F" in upper:
        return upper.replace("=F", ".f").lower()

    # US equity / ETF: Stooq uses hyphen for share class (e.g., BRK.B -> brk-b.us)
    base = upper.replace(".", "-").lower()
    return f"{base}.us"


def to_twelvedata_symbol(symbol: str) -> tuple[str, Optional[str]]:
    """Translate Yahoo-style global symbol into Twelve Data (symbol, exchange)."""
    upper = symbol.strip().upper()
    for yahoo_suffix, td_exchange in TWELVEDATA_EXCHANGE_MAP.items():
        if upper.endswith(yahoo_suffix):
            base = upper[: -len(yahoo_suffix)]
            return base, td_exchange
    return upper, None


def _is_crypto_item(symbol: str, quote_type: str) -> bool:
    qt = (quote_type or "").upper()
    sym = (symbol or "").upper()
    if qt == "CRYPTOCURRENCY":
        return True
    if sym.endswith("-USD") and any(
        sym.startswith(prefix)
        for prefix in ("BTC-", "ETH-", "SOL-", "DOGE-", "XRP-", "ADA-", "BNB-", "AVAX-", "LTC-", "DOT-")
    ):
        return True
    return False


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, dict) and "raw" in value:
        value = value["raw"]
    try:
        f = float(value)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _compute_return_pct(series: list[dict[str, Any]], lookback_sessions: int) -> Optional[float]:
    if len(series) < 2:
        return None
    latest = series[-1]["close"]
    idx = max(0, len(series) - 1 - lookback_sessions)
    if idx >= len(series) - 1:
        return None
    base = series[idx]["close"]
    if not base or base <= 0:
        return None
    return round(((latest / base) - 1.0) * 100.0, 2)


def compute_horizon_returns(
    history: list[dict[str, Any]],
    *,
    spot_price: Optional[float] = None,
    previous_close: Optional[float] = None,
) -> dict[str, Optional[float]]:
    """Compute grounded 1D / 1W / 1M / 3M / YTD / 1Y / 3Y percentage returns."""
    returns: dict[str, Optional[float]] = {
        "1D": None,
        "1W": None,
        "1M": None,
        "3M": None,
        "YTD": None,
        "1Y": None,
        "3Y": None,
    }
    if not history:
        if spot_price is not None and previous_close and previous_close > 0:
            returns["1D"] = round(((spot_price / previous_close) - 1.0) * 100.0, 2)
        return returns

    last_close = spot_price if spot_price is not None else history[-1]["close"]

    # 1D return prefers previous_close if present and distinct, else last 2 sessions
    if previous_close and previous_close > 0 and last_close is not None:
        returns["1D"] = round(((last_close / previous_close) - 1.0) * 100.0, 2)
    elif len(history) >= 2 and history[-2]["close"] > 0:
        returns["1D"] = round(((last_close / history[-2]["close"]) - 1.0) * 100.0, 2)

    # Multi-session horizons
    if len(history) >= 6:
        returns["1W"] = _compute_return_pct(history, 5)
    if len(history) >= 22:
        returns["1M"] = _compute_return_pct(history, 21)
    if len(history) >= 64:
        returns["3M"] = _compute_return_pct(history, 63)
    if len(history) >= 253:
        returns["1Y"] = _compute_return_pct(history, min(252, len(history) - 1))
    if len(history) >= 757:
        returns["3Y"] = _compute_return_pct(history, min(756, len(history) - 1))

    # YTD: anchor at last close of previous calendar year (or earliest bar of current year)
    try:
        latest_year = int(history[-1]["date"][:4])
        prev_year_bars = [b for b in history if int(b["date"][:4]) < latest_year]
        if prev_year_bars:
            ytd_base = prev_year_bars[-1]["close"]
        else:
            curr_year_bars = [b for b in history if int(b["date"][:4]) == latest_year]
            ytd_base = None
        if ytd_base and ytd_base > 0 and last_close is not None:
            returns["YTD"] = round(((last_close / ytd_base) - 1.0) * 100.0, 2)
    except (ValueError, IndexError):
        pass

    return returns


class MarketDataProvider:
    """Async multi-source global equity, ETF, index, commodity, FX, and search provider."""

    def __init__(self, http: AsyncHTTPClient, settings: Settings) -> None:
        self.http = http
        self.settings = settings
        from .fmp import Profiles
        self.profiles = Profiles(http,settings.fmp_api_key)

    async def fetch_chart(
        self,
        symbol: str,
        *,
        range_str: str = "3y",
        interval: str = "1d",
        ttl_seconds: float = 180.0,
    ) -> Optional[dict[str, Any]]:
        """Fetch quote metadata + daily OHLCV history with Yahoo query1->query2 -> Twelve Data -> Stooq failover."""
        sym = symbol.strip().upper()
        cache_key = f"chart:{sym}:{range_str}:{interval}"
        cached = self.http.cache.get(cache_key)
        if cached is not None:
            return cached

        result = await self._fetch_yahoo_chart(sym, range_str=range_str, interval=interval)
        if result is None and self.settings.twelvedata_api_key:
            result = await self._fetch_twelvedata_chart(sym, range_str=range_str)
        if result is None:
            result = await self._fetch_stooq_chart(sym, range_str=range_str)

        if result is not None:
            self.http.cache.set(cache_key, result, ttl_seconds)
        return result

    async def _fetch_yahoo_chart(
        self, symbol: str, *, range_str: str = "3y", interval: str = "1d"
    ) -> Optional[dict[str, Any]]:
        params = {
            "range": range_str,
            "interval": interval,
            "includePrePost": "false",
            "events": "div,splits",
        }
        for host in YAHOO_HOSTS:
            url = f"{host}/v8/finance/chart/{symbol}"
            try:
                status, data = await self.http.get_json(url, params=params)
                if status != 200 or not isinstance(data, dict):
                    continue
                chart = data.get("chart", {})
                results = chart.get("result")
                if not results:
                    continue
                parsed = self._parse_yahoo_chart(symbol, results[0], source=f"yahoo:{host.split('//')[1].split('.')[0]}")
                if parsed:
                    return parsed
            except Exception as exc:
                logger.debug("Yahoo chart fetch failed on %s for %s: %s", host, symbol, exc)
                continue
        return None

    def _parse_yahoo_chart(self, symbol: str, result: dict[str, Any], source: str) -> Optional[dict[str, Any]]:
        meta = result.get("meta") or {}
        timestamps = result.get("timestamp") or []
        indicators = result.get("indicators") or {}
        quotes = (indicators.get("quote") or [{}])[0]
        adjclose_list = ((indicators.get("adjclose") or [{}])[0]).get("adjclose") or []

        raw_currency = str(meta.get("currency") or infer_currency_from_symbol(symbol))
        pence_scale = 0.01 if raw_currency in ("GBp", "GBX") else 1.0
        currency = "GBP" if pence_scale != 1.0 else raw_currency
        currency_symbol = get_currency_symbol(currency)

        closes = quotes.get("close") or []
        opens = quotes.get("open") or []
        highs = quotes.get("high") or []
        lows = quotes.get("low") or []
        volumes = quotes.get("volume") or []

        by_date: dict[str, dict[str, Any]] = {}
        adjusted_count = 0
        for idx, ts in enumerate(timestamps):
            c = _safe_float(closes[idx] if idx < len(closes) else None)
            if c is None or c <= 0:
                continue
            dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
            o = _safe_float(opens[idx] if idx < len(opens) else None)
            h = _safe_float(highs[idx] if idx < len(highs) else None)
            l = _safe_float(lows[idx] if idx < len(lows) else None)
            v = _safe_float(volumes[idx] if idx < len(volumes) else None)
            adj = _safe_float(adjclose_list[idx] if idx < len(adjclose_list) else None)
            if adj is not None and adj > 0:
                adjusted_count += 1
            by_date[dt] = {
                "date": dt,
                "open": round(o * pence_scale, 4) if o is not None else None,
                "high": round(h * pence_scale, 4) if h is not None else None,
                "low": round(l * pence_scale, 4) if l is not None else None,
                "close": round(c * pence_scale, 4),
                "adj_close": round(adj * pence_scale, 4) if (adj is not None and adj > 0) else None,
                "volume": int(v) if v is not None else None,
            }

        history = [by_date[d] for d in sorted(by_date.keys())]
        adj_coverage_pct = round((adjusted_count / len(history)) * 100.0, 2) if history else 0.0
        if history and adjusted_count == len(history):
            return_basis = "total_return"
        elif adjusted_count > 0:
            return_basis = "mixed"
        else:
            return_basis = "raw_close"

        price = _safe_float(meta.get("regularMarketPrice"))
        if price is not None:
            price = round(price * pence_scale, 4)
        elif history:
            price = history[-1]["close"]

        prev_close = _safe_float(meta.get("previousClose"))
        if prev_close is None:
            prev_close = _safe_float(meta.get("chartPreviousClose"))
            # chartPreviousClose for multi-year ranges is the start of the range, not yesterday!
            if len(history) >= 2:
                prev_close = history[-2]["close"] / pence_scale
        if prev_close is not None:
            prev_close = round(prev_close * pence_scale, 4)
        elif len(history) >= 2:
            prev_close = history[-2]["close"]

        if price is None and not history:
            return None

        change = round(price - prev_close, 4) if (price is not None and prev_close is not None) else None
        change_pct = (
            round(((price / prev_close) - 1.0) * 100.0, 2)
            if (price is not None and prev_close and prev_close > 0)
            else None
        )

        high_52w = _safe_float(meta.get("fiftyTwoWeekHigh"))
        low_52w = _safe_float(meta.get("fiftyTwoWeekLow"))
        if high_52w is not None:
            high_52w = round(high_52w * pence_scale, 4)
        if low_52w is not None:
            low_52w = round(low_52w * pence_scale, 4)

        if (high_52w is None or low_52w is None) and history:
            recent = history[-252:]
            highs_valid = [b["high"] or b["close"] for b in recent]
            lows_valid = [b["low"] or b["close"] for b in recent]
            if highs_valid and high_52w is None:
                high_52w = round(max(highs_valid), 4)
            if lows_valid and low_52w is None:
                low_52w = round(min(lows_valid), 4)

        returns = compute_horizon_returns(history, spot_price=price, previous_close=prev_close)

        return {
            "symbol": str(meta.get("symbol") or symbol).upper(),
            "name": str(meta.get("longName") or meta.get("shortName") or symbol),
            "exchange": str(meta.get("fullExchangeName") or meta.get("exchangeName") or ""),
            "quote_type": str(meta.get("instrumentType") or "EQUITY").upper(),
            "currency": currency,
            "currency_symbol": currency_symbol,
            "price": price,
            "previous_close": prev_close,
            "change": change,
            "change_pct": change_pct,
            "fifty_two_week_high": high_52w,
            "fifty_two_week_low": low_52w,
            "volume": int(meta["regularMarketVolume"]) if _safe_float(meta.get("regularMarketVolume")) is not None else None,
            "returns": returns,
            "return_basis": return_basis,
            "adjustment_coverage_pct": adj_coverage_pct,
            "exchange_timezone": str(meta.get("exchangeTimezoneName") or ""),
            "history": history,
            "source": source,
            "as_of": history[-1]["date"] if history else datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        }

    async def _fetch_twelvedata_chart(self, symbol: str, *, range_str: str = "3y") -> Optional[dict[str, Any]]:
        """Official free REST fallback (800 req/day) via Twelve Data."""
        api_key = self.settings.twelvedata_api_key
        if not api_key:
            return None
        td_sym, td_exchange = to_twelvedata_symbol(symbol)
        outputsize = 1600 if range_str in ("5y", "10y", "max") else 800 if range_str == "3y" else 260
        params: dict[str, Any] = {
            "symbol": td_sym,
            "interval": "1day",
            "outputsize": outputsize,
            "apikey": api_key,
        }
        if td_exchange:
            params["exchange"] = td_exchange
        try:
            status, data = await self.http.get_json(
                "https://api.twelvedata.com/time_series",
                params=params,
                use_curl=False,
            )
            if status != 200 or not isinstance(data, dict) or data.get("status") == "error":
                return None
            values = data.get("values") or []
            if not values:
                return None
            meta = data.get("meta") or {}
            currency = str(meta.get("currency") or infer_currency_from_symbol(symbol))
            history: list[dict[str, Any]] = []
            for row in reversed(values):
                c = _safe_float(row.get("close"))
                if c is None or c <= 0:
                    continue
                history.append(
                    {
                        "date": str(row.get("datetime", ""))[:10],
                        "open": _safe_float(row.get("open")),
                        "high": _safe_float(row.get("high")),
                        "low": _safe_float(row.get("low")),
                        "close": round(c, 4),
                        "adj_close": None,
                        "volume": int(_safe_float(row.get("volume")) or 0) or None,
                    }
                )
            if not history:
                return None
            price = history[-1]["close"]
            prev_close = history[-2]["close"] if len(history) >= 2 else None
            recent = history[-252:]
            high_52w = round(max((b["high"] or b["close"]) for b in recent), 4)
            low_52w = round(min((b["low"] or b["close"]) for b in recent), 4)
            change = round(price - prev_close, 4) if prev_close is not None else None
            change_pct = round(((price / prev_close) - 1.0) * 100.0, 2) if (prev_close and prev_close > 0) else None
            return {
                "symbol": symbol.upper(),
                "name": str(meta.get("symbol") or symbol.upper()),
                "exchange": str(meta.get("exchange") or td_exchange or ""),
                "quote_type": str(meta.get("type") or "EQUITY").upper(),
                "currency": currency,
                "currency_symbol": get_currency_symbol(currency),
                "price": price,
                "previous_close": prev_close,
                "change": change,
                "change_pct": change_pct,
                "fifty_two_week_high": high_52w,
                "fifty_two_week_low": low_52w,
                "volume": history[-1]["volume"],
                "returns": compute_horizon_returns(history, spot_price=price, previous_close=prev_close),
                "history": history,
                "source": "twelvedata",
                "as_of": history[-1]["date"],
            }
        except Exception as exc:
            logger.debug("Twelve Data fetch failed for %s: %s", symbol, exc)
            return None

    async def _fetch_stooq_chart(self, symbol: str, *, range_str: str = "3y") -> Optional[dict[str, Any]]:
        """Zero-key global CSV fallback via Stooq."""
        stooq_sym = to_stooq_symbol(symbol)
        url = f"https://stooq.com/q/d/l/?s={stooq_sym}&i=d"
        try:
            status, text = await self.http.get_text(url, use_curl=False)
            if status != 200 or not text or "Date,Open,High,Low,Close" not in text:
                return None
            reader = csv.DictReader(io.StringIO(text))
            rows: list[dict[str, Any]] = []
            for row in reader:
                c = _safe_float(row.get("Close"))
                dt = (row.get("Date") or "").strip()
                if not dt or c is None or c <= 0:
                    continue
                rows.append(
                    {
                        "date": dt,
                        "open": _safe_float(row.get("Open")),
                        "high": _safe_float(row.get("High")),
                        "low": _safe_float(row.get("Low")),
                        "close": round(c, 4),
                        "adj_close": None,
                        "volume": int(_safe_float(row.get("Volume")) or 0) or None,
                    }
                )
            if not rows:
                return None
            limit = 1600 if range_str in ("5y", "10y", "max") else 800 if range_str == "3y" else 260
            history = rows[-limit:]
            currency = infer_currency_from_symbol(symbol)
            price = history[-1]["close"]
            prev_close = history[-2]["close"] if len(history) >= 2 else None
            recent = history[-252:]
            high_52w = round(max((b["high"] or b["close"]) for b in recent), 4)
            low_52w = round(min((b["low"] or b["close"]) for b in recent), 4)
            change = round(price - prev_close, 4) if prev_close is not None else None
            change_pct = round(((price / prev_close) - 1.0) * 100.0, 2) if (prev_close and prev_close > 0) else None
            return {
                "symbol": symbol.upper(),
                "name": symbol.upper(),
                "exchange": "Stooq",
                "quote_type": "EQUITY",
                "currency": currency,
                "currency_symbol": get_currency_symbol(currency),
                "price": price,
                "previous_close": prev_close,
                "change": change,
                "change_pct": change_pct,
                "fifty_two_week_high": high_52w,
                "fifty_two_week_low": low_52w,
                "volume": history[-1]["volume"],
                "returns": compute_horizon_returns(history, spot_price=price, previous_close=prev_close),
                "history": history,
                "source": "stooq",
                "as_of": history[-1]["date"],
            }
        except Exception as exc:
            logger.debug("Stooq fetch failed for %s (%s): %s", symbol, stooq_sym, exc)
            return None

    async def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        fund = await self._base_fundamentals(symbol)
        if not self.settings.fmp_api_key or (fund.get("market_cap") and fund.get("market_cap_currency")):
            return fund
        profile = await self.profiles.get(symbol.strip().upper())
        return {**fund, **profile}

    async def _base_fundamentals(self, symbol: str) -> dict[str, Any]:
        """Best-effort fundamentals (Market Cap, P/E, Dividend Yield, Next Earnings) with clean None fallbacks."""
        sym = symbol.strip().upper()
        cache_key = f"fundamentals:{sym}"
        cached = self.http.cache.get(cache_key)
        if cached is not None:
            return cached

        defaults: dict[str, Any] = {
            "market_cap": None,
            "pe_ratio": None,
            "forward_pe": None,
            "dividend_yield": None,
            "next_earnings": None,
            "sector": None,
            "industry": None,
        }

        params = {"modules": "price,summaryDetail,defaultKeyStatistics,calendarEvents,assetProfile"}
        for host in YAHOO_HOSTS:
            url = f"{host}/v10/finance/quoteSummary/{sym}"
            try:
                status, data = await self.http.get_json(url, params=params, timeout=7.0)
                if status != 200 or not isinstance(data, dict):
                    continue
                res_list = (data.get("quoteSummary") or {}).get("result") or []
                if not res_list:
                    continue
                res = res_list[0]
                price_mod = res.get("price") or {}
                summary = res.get("summaryDetail") or {}
                stats = res.get("defaultKeyStatistics") or {}
                cal = res.get("calendarEvents") or {}
                profile = res.get("assetProfile") or {}

                market_cap = _safe_float(price_mod.get("marketCap")) or _safe_float(summary.get("marketCap"))
                pe_ratio = _safe_float(summary.get("trailingPE"))
                forward_pe = _safe_float(summary.get("forwardPE")) or _safe_float(stats.get("forwardPE"))
                div_yield = _safe_float(summary.get("dividendYield")) or _safe_float(summary.get("yield"))
                if div_yield is not None and div_yield <= 1.0:
                    div_yield = round(div_yield * 100.0, 2)
                elif div_yield is not None:
                    div_yield = round(div_yield, 2)

                next_earnings = None
                earnings_dates = ((cal.get("earnings") or {}).get("earningsDate")) or []
                if earnings_dates and isinstance(earnings_dates[0], dict):
                    next_earnings = earnings_dates[0].get("fmt")

                parsed = {
                    "market_cap": market_cap,
                    "market_cap_currency": price_mod.get("currency"),
                    "pe_ratio": round(pe_ratio, 2) if pe_ratio is not None else None,
                    "forward_pe": round(forward_pe, 2) if forward_pe is not None else None,
                    "dividend_yield": div_yield,
                    "next_earnings": next_earnings,
                    "sector": profile.get("sector"),
                    "industry": profile.get("industry"),
                }
                self.http.cache.set(cache_key, parsed, 900.0)
                return parsed
            except Exception as exc:
                logger.debug("Yahoo quoteSummary failed on %s for %s: %s", host, sym, exc)
                continue

        self.http.cache.set(cache_key, defaults, 300.0)
        return defaults

    async def search_symbols(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        """Global equity/ETF/ADR/index/commodity/FX lookup with Yahoo primary & Finnhub fallback.

        Filters out cryptocurrency noise unless the user typed an exact crypto symbol.
        """
        cleaned = query.strip()
        if not cleaned:
            return []
        cache_key = f"search:{cleaned.lower()}:{limit}"
        cached = self.http.cache.get(cache_key)
        if cached is not None:
            return cached

        results = await self._search_yahoo(cleaned, limit=limit)
        if not results and self.settings.finnhub_api_key:
            results = await self._search_finnhub(cleaned, limit=limit)

        self.http.cache.set(cache_key, results, 300.0)
        return results

    async def _search_yahoo(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        q_upper = query.upper()
        params = {
            "q": query,
            "quotesCount": max(20, limit * 2),
            "newsCount": 0,
            "enableFuzzyQuery": "true",
            "quotesQueryId": "tss_match_phrase_query",
        }
        for host in YAHOO_HOSTS:
            url = f"{host}/v1/finance/search"
            try:
                status, data = await self.http.get_json(url, params=params, timeout=8.0)
                if status != 200 or not isinstance(data, dict):
                    continue
                quotes = data.get("quotes") or []
                items: list[dict[str, Any]] = []
                seen: set[str] = set()
                for q in quotes:
                    sym = str(q.get("symbol") or "").strip().upper()
                    if not sym or sym in seen:
                        continue
                    qt = str(q.get("quoteType") or "").upper()
                    # Exclude crypto clutter unless user typed exact symbol (e.g. BTC-USD)
                    if _is_crypto_item(sym, qt):
                        if q_upper != sym and q_upper != sym.replace("-USD", ""):
                            continue
                    elif qt and qt not in ALLOWED_QUOTE_TYPES:
                        continue
                    curr = infer_currency_from_symbol(sym)
                    seen.add(sym)
                    items.append(
                        {
                            "symbol": sym,
                            "name": str(q.get("longname") or q.get("shortname") or sym),
                            "exchange": str(q.get("exchDisp") or q.get("exchange") or ""),
                            "quote_type": qt or "EQUITY",
                            "currency": curr,
                            "currency_symbol": get_currency_symbol(curr),
                            "source": f"yahoo:{host.split('//')[1].split('.')[0]}",
                        }
                    )
                    if len(items) >= limit:
                        break
                if items:
                    return items
            except Exception as exc:
                logger.debug("Yahoo search failed on %s for %s: %s", host, query, exc)
                continue
        return []

    async def _search_finnhub(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        """Official free REST global symbol search fallback via Finnhub (60 req/min)."""
        api_key = self.settings.finnhub_api_key
        if not api_key:
            return []
        q_upper = query.upper()
        try:
            status, data = await self.http.get_json(
                "https://finnhub.io/api/v1/search",
                params={"q": query, "token": api_key},
                use_curl=False,
                timeout=8.0,
            )
            if status != 200 or not isinstance(data, dict):
                return []
            raw_results = data.get("result") or []
            items: list[dict[str, Any]] = []
            seen: set[str] = set()
            for row in raw_results:
                sym = str(row.get("symbol") or row.get("displaySymbol") or "").strip().upper()
                if not sym or sym in seen or ":" in sym:
                    continue
                qt = str(row.get("type") or "EQUITY").upper()
                if _is_crypto_item(sym, qt) and q_upper != sym:
                    continue
                curr = infer_currency_from_symbol(sym)
                seen.add(sym)
                items.append(
                    {
                        "symbol": sym,
                        "name": str(row.get("description") or sym),
                        "exchange": "Finnhub",
                        "quote_type": "EQUITY" if "STOCK" in qt else qt,
                        "currency": curr,
                        "currency_symbol": get_currency_symbol(curr),
                        "source": "finnhub",
                    }
                )
                if len(items) >= limit:
                    break
            return items
        except Exception as exc:
            logger.debug("Finnhub search failed for %s: %s", query, exc)
            return []
