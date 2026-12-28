"""Global Tearsheet v6 service: quotes, returns, 50D/200D MAs, 52W range, vs SPY overlay, fundamentals, RSS news, and live SEC EDGAR XBRL & filings."""

from __future__ import annotations

import asyncio
import math
from typing import Any, Optional

import numpy as np
from fastapi import HTTPException

from ..providers.edgar_client import EdgarClient
from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider


def _range_pos(val: Optional[float], low: Optional[float], high: Optional[float]) -> Optional[float]:
    if val is None or low is None or high is None or high <= low:
        return None
    pct = ((val - low) / (high - low)) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)


class TearsheetService:
    """Builds a grounded Global Equity/ETF/Asset Tearsheet with technicals, relative SPY overlay, and live SEC EDGAR data."""

    def __init__(
        self,
        market_data: MarketDataProvider,
        macro_news: MacroNewsProvider,
        edgar: Optional[EdgarClient] = None,
    ) -> None:
        self.market_data = market_data
        self.macro_news = macro_news
        self.edgar = edgar

    async def get_tearsheet(self, symbol: str) -> dict[str, Any]:
        sym = symbol.strip().upper()
        chart = await self.market_data.fetch_chart(sym, range_str="3y", interval="1d", ttl_seconds=180.0)
        if chart is None:
            raise HTTPException(status_code=404, detail=f"No market data available for '{sym}'.")

        company_name = chart.get("name") or sym
        edgar_task = (
            self.edgar.get_company_edgar(sym)
            if self.edgar is not None
            else self._empty_edgar(sym)
        )
        spy_task = (
            self.market_data.fetch_chart("SPY", range_str="3y", interval="1d", ttl_seconds=300.0)
            if sym != "SPY"
            else asyncio.sleep(0, result=None)
        )

        fundamentals, news, edgar_data, spy_chart = await asyncio.gather(
            self.market_data.fetch_fundamentals(sym),
            self.macro_news.fetch_news(sym, company_name, limit=8),
            edgar_task,
            spy_task,
        )

        price = chart.get("price")
        low_52w = chart.get("fifty_two_week_low")
        high_52w = chart.get("fifty_two_week_high")
        history = chart.get("history") or []
        closes = [float(b["close"]) for b in history if b.get("close")]

        ma50 = round(float(np.mean(closes[-50:])), 4) if len(closes) >= 50 else None
        ma200 = round(float(np.mean(closes[-200:])), 4) if len(closes) >= 200 else None

        # 1Y realized annualized volatility & 1Y alpha vs SPY (for ETF/Index adaptive fundamentals)
        vol_1y_pct: Optional[float] = None
        if len(closes) >= 30:
            recent = np.array(closes[-252:], dtype=float)
            rets = np.diff(recent) / recent[:-1]
            if len(rets) >= 10:
                std = float(np.std(rets, ddof=1)) * math.sqrt(252.0) * 100.0
                if not math.isnan(std):
                    vol_1y_pct = round(std, 2)

        returns = chart.get("returns") or {}
        excess_ret_1y_vs_spy: Optional[float] = None
        spy_map: dict[str, float] = {}
        if isinstance(spy_chart, dict) and spy_chart.get("history"):
            spy_map = {b["date"]: float(b["close"]) for b in spy_chart["history"] if b.get("close")}
            spy_1y = (spy_chart.get("returns") or {}).get("1Y")
            if returns.get("1Y") is not None and spy_1y is not None:
                excess_ret_1y_vs_spy = round(float(returns["1Y"]) - float(spy_1y), 2)

        series = [
            {
                "date": b["date"],
                "close": b["close"],
                "spy_close": spy_map.get(b["date"]),
            }
            for b in history
        ]

        filings = edgar_data.get("filings") or []
        if not filings and self.edgar is None:
            filings = await self.macro_news.fetch_sec_filings(sym, limit=6)

        return {
            "symbol": chart["symbol"],
            "name": company_name,
            "exchange": chart.get("exchange") or "",
            "quote_type": chart.get("quote_type") or "EQUITY",
            "currency": chart.get("currency") or "USD",
            "currency_symbol": chart.get("currency_symbol") or "$",
            "price": price,
            "previous_close": chart.get("previous_close"),
            "change": chart.get("change"),
            "change_pct": chart.get("change_pct"),
            "as_of": chart.get("as_of"),
            "source": chart.get("source"),
            "return_basis": chart.get("return_basis") or "raw_close",
            "adjustment_coverage_pct": chart.get("adjustment_coverage_pct"),
            "returns": returns,
            "range_52w": {
                "low": low_52w,
                "high": high_52w,
                "position_pct": _range_pos(price, low_52w, high_52w),
                "ma50": ma50,
                "ma50_position_pct": _range_pos(ma50, low_52w, high_52w),
                "ma200": ma200,
                "ma200_position_pct": _range_pos(ma200, low_52w, high_52w),
            },
            "fundamentals": {
                **fundamentals,
                "vol_1y_pct": vol_1y_pct,
                "excess_return_1y_vs_spy_pct": excess_ret_1y_vs_spy,
                "alpha_1y_vs_spy_pct": excess_ret_1y_vs_spy,
            },
            "history": series,
            "news": news,
            "sec_filings": filings,
            "edgar": edgar_data,
        }

    @staticmethod
    async def _empty_edgar(symbol: str) -> dict[str, Any]:
        return {
            "symbol": symbol,
            "cik": None,
            "entity_name": None,
            "configured": False,
            "status": "unconfigured",
            "degraded_reason": None,
            "filings": [],
            "financials": {"quarterly": [], "annual": []},
            "as_of": None,
            "source": "sec_edgar_unconfigured",
        }

    async def get_batch_quotes(self, symbols: list[str], *, include_earnings: bool = False) -> list[dict[str, Any]]:
        """Fetch compact quote cards + 1W/1M returns (and optional next_earnings) for Watchlist tickers."""
        if not symbols:
            return []

        async def _one(sym: str) -> dict[str, Any]:
            chart = await self.market_data.fetch_chart(sym, range_str="2mo", interval="1d", ttl_seconds=120.0)
            next_earnings = None
            if include_earnings:
                try:
                    fund = await self.market_data.fetch_fundamentals(sym)
                    next_earnings = fund.get("next_earnings")
                except Exception:
                    pass
            if chart is None:
                return {
                    "symbol": sym,
                    "name": sym,
                    "exchange": "",
                    "currency": "USD",
                    "currency_symbol": "$",
                    "price": None,
                    "change": None,
                    "change_pct": None,
                    "return_1w": None,
                    "return_1m": None,
                    "next_earnings": next_earnings,
                    "as_of": None,
                    "source": "unavailable",
                }
            rets = chart.get("returns") or {}
            return {
                "symbol": chart["symbol"],
                "name": chart.get("name") or sym,
                "exchange": chart.get("exchange") or "",
                "currency": chart.get("currency") or "USD",
                "currency_symbol": chart.get("currency_symbol") or "$",
                "price": chart.get("price"),
                "change": chart.get("change"),
                "change_pct": chart.get("change_pct"),
                "return_1w": rets.get("1W"),
                "return_1m": rets.get("1M"),
                "next_earnings": next_earnings,
                "as_of": chart.get("as_of"),
                "source": chart.get("source"),
            }

        return list(await asyncio.gather(*[_one(s) for s in symbols]))
