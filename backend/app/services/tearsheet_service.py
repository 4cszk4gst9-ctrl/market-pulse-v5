"""Global Tearsheet service: quotes, returns, 52W range, fundamentals, RSS news, and optional SEC filings."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import HTTPException

from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider


class TearsheetService:
    """Builds a grounded Global Equity/ETF/Asset Tearsheet for any worldwide ticker."""

    def __init__(self, market_data: MarketDataProvider, macro_news: MacroNewsProvider) -> None:
        self.market_data = market_data
        self.macro_news = macro_news

    async def get_tearsheet(self, symbol: str) -> dict[str, Any]:
        sym = symbol.strip().upper()
        chart = await self.market_data.fetch_chart(sym, range_str="3y", interval="1d", ttl_seconds=180.0)
        if chart is None:
            raise HTTPException(status_code=404, detail=f"No market data available for '{sym}'.")

        company_name = chart.get("name") or sym
        fundamentals, news, filings = await asyncio.gather(
            self.market_data.fetch_fundamentals(sym),
            self.macro_news.fetch_news(sym, company_name, limit=8),
            self.macro_news.fetch_sec_filings(sym, limit=6),
        )

        price = chart.get("price")
        low_52w = chart.get("fifty_two_week_low")
        high_52w = chart.get("fifty_two_week_high")
        range_position_pct: Optional[float] = None
        if price is not None and low_52w is not None and high_52w is not None and high_52w > low_52w:
            pct = ((price - low_52w) / (high_52w - low_52w)) * 100.0
            range_position_pct = round(max(0.0, min(100.0, pct)), 1)

        history = chart.get("history") or []
        series = [{"date": b["date"], "close": b["close"]} for b in history]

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
            "returns": chart.get("returns") or {},
            "range_52w": {
                "low": low_52w,
                "high": high_52w,
                "position_pct": range_position_pct,
            },
            "fundamentals": fundamentals,
            "history": series,
            "news": news,
            "sec_filings": filings,
        }

    async def get_batch_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        """Fetch compact quote cards for Watchlist tickers concurrently."""
        if not symbols:
            return []

        async def _one(sym: str) -> dict[str, Any]:
            chart = await self.market_data.fetch_chart(sym, range_str="1mo", interval="1d", ttl_seconds=120.0)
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
                    "source": "unavailable",
                }
            return {
                "symbol": chart["symbol"],
                "name": chart.get("name") or sym,
                "exchange": chart.get("exchange") or "",
                "currency": chart.get("currency") or "USD",
                "currency_symbol": chart.get("currency_symbol") or "$",
                "price": chart.get("price"),
                "change": chart.get("change"),
                "change_pct": chart.get("change_pct"),
                "source": chart.get("source"),
            }

        return list(await asyncio.gather(*[_one(s) for s in symbols]))
