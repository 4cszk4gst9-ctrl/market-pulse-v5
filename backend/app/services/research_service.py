"""Fundamental Equity Research Workspace service (Phase 2 — Market Pulse v7).

Provides progressive endpoints:
- overview: fast price/profile/EV/technicals/material developments
- financials: 10Y annual, 20Q quarterly, and TTM XBRL statements + industry-adaptive ratios
- valuation: grounded point-in-time multiples without fabricated forward estimates
- peers: side-by-side peer benchmarking across configurable symbol lists
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import HTTPException

from ..analytics.fundamentals import (
    compute_fundamental_ratios,
    compute_valuation_multiples,
    is_financial_institution,
)
from ..provenance import make_provenance
from ..providers.edgar_client import EdgarClient
from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider


class ResearchService:
    """Orchestrates equity overview, standardized XBRL statements, ratios, valuation, and peer comparisons."""

    def __init__(
        self,
        market_data: MarketDataProvider,
        macro_news: MacroNewsProvider,
        edgar: Optional[EdgarClient] = None,
    ) -> None:
        self.market_data = market_data
        self.macro_news = macro_news
        self.edgar = edgar
        self._requests = {}

    async def _fallback(self,sym):
        from ..providers.public_data import statements
        http=self.market_data.http
        key="statements:"+sym
        cached=http.cache.get(key)
        if cached is not None:
            return cached
        async def fetch():
            try:
                result=await statements(http,sym)
            except Exception:
                result={}
            http.cache.set(key,result,900 if result else 90)
            return result
        if key not in self._requests:
            task=asyncio.create_task(fetch())
            self._requests[key]=task
            task.add_done_callback(lambda _:self._requests.pop(key,None))
        return await asyncio.shield(self._requests[key])

    async def get_overview(self, symbol: str) -> dict[str, Any]:
        sym = symbol.strip().upper()
        chart = await self.market_data.fetch_chart(sym, range_str="1y", interval="1d", ttl_seconds=180.0)
        if chart is None:
            raise HTTPException(status_code=404, detail=f"No market data available for '{sym}'.")

        name = chart.get("name") or sym
        tasks = [
            self.market_data.fetch_fundamentals(sym),
            self.macro_news.fetch_news(sym, name, limit=8),
        ]
        if self.edgar is not None and self.edgar.configured:
            tasks.append(self.edgar.fetch_submissions(sym, limit=8))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        fund = results[0] if not isinstance(results[0], Exception) else {}
        news = results[1] if not isinstance(results[1], Exception) else []
        sub = results[2] if len(results) > 2 and not isinstance(results[2], Exception) else {}

        return {
            "symbol": chart["symbol"],
            "name": name,
            "exchange": chart.get("exchange") or "",
            "quote_type": chart.get("quote_type") or "EQUITY",
            "sector": fund.get("sector"),
            "industry": fund.get("industry"),
            "sic": sub.get("sic"),
            "sic_description": sub.get("sic_description"),
            "currency": chart.get("currency") or "USD",
            "currency_symbol": chart.get("currency_symbol") or "$",
            "price": chart.get("price"),
            "change": chart.get("change"),
            "change_pct": chart.get("change_pct"),
            "market_cap": fund.get("market_cap"),
            "dividend_yield": fund.get("dividend_yield"),
            "next_earnings": fund.get("next_earnings"),
            "returns": chart.get("returns") or {},
            "return_basis": chart.get("return_basis") or "raw_close",
            "adjustment_coverage_pct": chart.get("adjustment_coverage_pct"),
            "recent_filings": (sub.get("filings") or [])[:6],
            "news": news,
            "provenance": make_provenance(
                source=str(chart.get("source") or "market_data"),
                observation_date=chart.get("as_of"),
                currency=chart.get("currency") or "USD",
                unit=chart.get("currency") or "USD",
                methodology=str(chart.get("return_basis") or "raw_close"),
                coverage_pct=chart.get("adjustment_coverage_pct"),
                freshness="unknown",
            ),
        }

    async def get_financials(self, symbol: str, *, period: str = "annual", filed_by: Optional[str] = None) -> dict[str, Any]:
        sym = symbol.strip().upper()
        p = period.strip().lower()
        if p not in ("annual", "quarterly", "ttm"):
            raise HTTPException(status_code=400, detail="Invalid period. Allowed: annual, quarterly, ttm.")

        configured=bool(self.edgar and self.edgar.configured)
        edgar_data, fund = await asyncio.gather(
            (self.edgar.get_company_edgar(sym, filed_by=filed_by) if filed_by else self.edgar.get_company_edgar(sym)) if configured else asyncio.sleep(0,result={}),
            self.market_data.fetch_fundamentals(sym),
        )
        fin=edgar_data.get("financials") or {}
        source="sec_edgar"
        if not filed_by and not fin.get(p):
            alternate=await self._fallback(sym)
            if alternate.get(p):
                fin=alternate
                source="yahoo_timeseries"
        reason="SEC_IDENTITY is required for SEC filings and historical cutoffs." if not configured else "No supported USD data returned for this period."
        annual = fin.get("annual") or []
        quarterly = fin.get("quarterly") or []
        ttm = fin.get("ttm")

        bank_mode = is_financial_institution(
            sic=edgar_data.get("sic"),
            sector=fund.get("sector"),
            industry=fund.get("industry"),
        )

        if p == "annual":
            rows = annual
            latest_for_ratios = annual[-1] if annual else None
            prior_for_ratios = annual[-2] if len(annual) >= 2 else None
        elif p == "quarterly":
            rows = quarterly
            latest_for_ratios = quarterly[-1] if quarterly else None
            from ..providers.edgar_client import _find_prior_year_row
            prior_for_ratios = _find_prior_year_row(quarterly, latest_for_ratios["period_end"]) if latest_for_ratios else None
        else:
            rows = [ttm] if ttm else []
            latest_for_ratios = ttm
            prior_for_ratios = None

        ratios = (
            compute_fundamental_ratios(latest_for_ratios, prior_for_ratios, is_bank_or_insurer=bank_mode)
            if latest_for_ratios
            else None
        )

        return {
            "symbol": sym,
            "cik": edgar_data.get("cik"),
            "entity_name": edgar_data.get("entity_name"),
            "sic": edgar_data.get("sic"),
            "sic_description": edgar_data.get("sic_description"),
            "taxonomy": fin.get("taxonomy", "us-gaap"),
            "period": p,
            "status": "ok" if rows else "unconfigured" if not configured else "empty",
            "source": source if rows else "unavailable",
            "degraded_reason": None if rows else reason,
            "industry_mode": "financial_institution" if bank_mode else "corporate",
            "filed_by": filed_by,
            "rows": rows,
            "ttm": ttm,
            "ratios": ratios,
            "provenance": make_provenance(
                source=source if rows else "unavailable",
                observation_date=rows[-1].get("period_end") if rows else None,
                currency="USD",
                unit="USD",
                methodology="provider_usd" if source=="yahoo_timeseries" else "latest_filed_usd_xbrl",
                actual_observations=len(rows),
                freshness="unknown" if rows else "unavailable",
                missing_or_fallback=edgar_data.get("degraded_reason"),
            ),
        }

    async def get_valuation(self, symbol: str) -> dict[str, Any]:
        sym = symbol.strip().upper()
        fund_task = self.market_data.fetch_fundamentals(sym)
        edgar_task = (
            self.edgar.get_company_edgar(sym)
            if (self.edgar is not None and self.edgar.configured)
            else asyncio.sleep(0, result={})
        )
        fund, edgar_data = await asyncio.gather(fund_task, edgar_task)
        fin = (edgar_data or {}).get("financials") or {}
        origin="sec_edgar"
        if not fin.get("ttm"):
            fallback=await self._fallback(sym)
            if fallback.get("ttm"):
                fin=fallback
                origin="yahoo_timeseries"
        ttm = fin.get("ttm")
        quarterly = fin.get("quarterly") or []
        annual = fin.get("annual") or []
        latest_bs = quarterly[-1] if quarterly else (annual[-1] if annual else None)

        bank_mode = is_financial_institution(
            sic=(edgar_data or {}).get("sic"),
            sector=fund.get("sector"),
            industry=fund.get("industry"),
        )
        cap=fund.get("market_cap") if fund.get("market_cap_currency") == "USD" else None
        cap_basis=fund.get("market_cap_source","Yahoo Finance") if cap else "unavailable"
        if not cap:
            alt=await self._fallback(sym)
            periods=alt.get("quarterly") or []
            shares=periods[-1].get("ordinary_shares") if periods else None
            if shares and shares>0:
                from datetime import date
                quote=await self.market_data.fetch_chart(sym,range_str="1y",interval="1d",ttl_seconds=180) or {}
                if quote.get("price") and quote.get("currency")=="USD" and quote.get("as_of"):
                    age=(date.fromisoformat(quote["as_of"][:10])-date.fromisoformat(periods[-1]["period_end"])).days
                    if 0<=age<=180:
                        cap=shares*quote["price"]
                        cap_basis="Estimate using quote × ordinary shares at "+periods[-1]["period_end"]
        multiples = compute_valuation_multiples(
            market_cap=cap,
            ttm_period=ttm,
            latest_balance_sheet=latest_bs,
            is_bank_or_insurer=bank_mode,
        )
        return {
            "symbol": sym,
            "industry_mode": "financial_institution" if bank_mode else "corporate",
            "multiples": multiples,
            "cap_basis":cap_basis,
            "origin":origin if ttm else "unavailable",
            "provenance": make_provenance(
                source="market_data,"+origin if ttm else "market_data",
                observation_date=multiples.get("financials_as_of"),
                currency="USD",
                unit="ratio",
                methodology="trailing_usd",
                freshness="unknown" if multiples.get("market_cap") else "unavailable",
            ),
        }

    async def get_peers(self, symbols: list[str]) -> dict[str, Any]:
        if not symbols:
            return {"peers": []}

        async def _one(sym: str) -> dict[str, Any]:
            try:
                val, fin, quote = await asyncio.gather(
                    self.get_valuation(sym),
                    self.get_financials(sym, period="ttm"),
                    self.market_data.fetch_chart(sym,range_str="1y",interval="1d",ttl_seconds=180),
                    return_exceptions=True,
                )
                val,fin,quote=[x if isinstance(x,dict) else {} for x in (val,fin,quote)]
                mult = val.get("multiples") or {}
                ratios = fin.get("ratios") or {}
                ttm = fin.get("ttm") or {}
                return {
                    "symbol": sym,
                    "price":quote.get("price"),"currency":quote.get("currency"),
                    "change_pct":quote.get("change_pct"),"quote_date":quote.get("as_of"),
                    "return_1m_pct":(quote.get("returns") or {}).get("1M"),
                    "financial_source":fin.get("source","unavailable"),
                    "error":fin.get("degraded_reason") or ("No TTM data" if not ttm else None),
                    "entity_name": fin.get("entity_name") or sym,
                    "industry_mode": val.get("industry_mode"),
                    "cap_basis":val.get("cap_basis"),
                    "market_cap": mult.get("market_cap"),
                    "enterprise_value": mult.get("enterprise_value"),
                    "ev_to_revenue": mult.get("ev_to_revenue"),
                    "ev_to_ebitda": mult.get("ev_to_ebitda"),
                    "pe_trailing": mult.get("pe_trailing"),
                    "p_to_fcf": mult.get("p_to_fcf"),
                    "fcf_yield_pct": mult.get("fcf_yield_pct"),
                    "ttm_revenue": ttm.get("revenue"),
                    "gross_margin_pct": ratios.get("gross_margin_pct"),
                    "operating_margin_pct": ratios.get("operating_margin_pct"),
                    "fcf_margin_pct": ratios.get("fcf_margin_pct"),
                    "roic_pct": ratios.get("roic_pct"),
                    "roe_pct": ratios.get("roe_pct"),
                    "net_debt_to_ebitda": ratios.get("net_debt_to_ebitda"),
                    "as_of": mult.get("financials_as_of"),
                }
            except Exception:
                return {"symbol": sym, "error": "Provider unavailable"}

        peers = list(await asyncio.gather(*[_one(s) for s in symbols[:10]]))
        return {
            "peers": peers,
            "count": len(peers),
            "provenance": make_provenance(
                source="per_row",
                currency="USD",
                unit="mixed",
                methodology="trailing_usd",
                actual_observations=len(peers),
                freshness="unknown",
            ),
        }
