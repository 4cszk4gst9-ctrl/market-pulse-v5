"""Macro service assembling GET /api/macro (Yield Curve, Dual-Mandate & Liquidity Scorecard, US Public Debt)."""

from __future__ import annotations

import asyncio
from typing import Any

from ..macro_series import FRED_SERIES, MACRO_DOMAINS, SCORECARD_ORDER, list_curated_fred_series, list_macro_domains
from ..providers.fred_client import FredClient
from ..providers.macro_news import MacroNewsProvider


class MacroService:
    """Combines zero-key US Treasury Yield Curve + Fiscal Data Debt with optional live FRED Dual-Mandate Scorecard."""

    def __init__(self, fred: FredClient, macro_news: MacroNewsProvider) -> None:
        self.fred = fred
        self.macro_news = macro_news

    async def get_macro_snapshot(self, *, force: bool = False) -> dict[str, Any]:
        curve_task = self.macro_news.fetch_full_yield_curve(force=force)
        debt_task = self.macro_news.fetch_fiscal_debt(force=force)
        fred_tasks = [
            self.fred.fetch_series(alias, window="3Y", units="auto", force=force)
            for alias in SCORECARD_ORDER
        ]

        curve, debt, *fred_results = await asyncio.gather(curve_task, debt_task, *fred_tasks)

        scorecard: list[dict[str, Any]] = []
        for alias, res in zip(SCORECARD_ORDER, fred_results):
            defn = FRED_SERIES[alias]
            obs = res.get("observations") or []
            sparkline = obs[-24:] if obs else []
            delta = res.get("delta")
            trend = "flat"
            if delta is not None:
                if delta > 0:
                    trend = "up"
                elif delta < 0:
                    trend = "down"

            # Zero-key fallback for DGS2/DGS10/T10Y2Y if FRED key unset
            latest = res.get("latest")
            prior = res.get("prior")
            as_of = res.get("as_of")
            source = res.get("source")

            scorecard.append(
                {
                    "alias": defn.alias,
                    "series_id": defn.fred_id,
                    "compare_spec": defn.compare_spec,
                    "name": defn.name,
                    "short_name": defn.short_name,
                    "category": defn.category,
                    "unit": defn.display_unit,
                    "latest": round(latest, 2) if isinstance(latest, (int, float)) else None,
                    "prior": round(prior, 2) if isinstance(prior, (int, float)) else None,
                    "delta": round(delta, 2) if isinstance(delta, (int, float)) else None,
                    "trend": trend,
                    "as_of": as_of,
                    "source": source,
                    "status": res.get("status", "unconfigured"),
                    "sparkline": sparkline,
                }
            )

        # Append zero-key Treasury 2Y & 10Y tiles when FRED is unconfigured so the scorecard always shows live data
        if not self.fred.configured:
            scorecard.insert(
                0,
                {
                    "alias": "DGS10",
                    "series_id": "DGS10",
                    "compare_spec": "FRED:DGS10",
                    "name": "US 10-Year Treasury Yield",
                    "short_name": "US 10Y (Treasury)",
                    "category": "Rates & Policy",
                    "unit": "%",
                    "latest": curve.get("us10y"),
                    "prior": round(curve["us10y"] - (curve["us10y_change_bps"] / 100.0), 3)
                    if (curve.get("us10y") is not None and curve.get("us10y_change_bps") is not None)
                    else None,
                    "delta": round(curve["us10y_change_bps"] / 100.0, 3) if curve.get("us10y_change_bps") is not None else None,
                    "trend": "up" if (curve.get("us10y_change_bps") or 0) > 0 else ("down" if (curve.get("us10y_change_bps") or 0) < 0 else "flat"),
                    "as_of": curve.get("as_of"),
                    "source": curve.get("source", "us_treasury_xml"),
                    "status": "ok" if curve.get("us10y") is not None else "unavailable",
                    "sparkline": [],
                },
            )
            scorecard.insert(
                1,
                {
                    "alias": "DGS2",
                    "series_id": "DGS2",
                    "compare_spec": "FRED:DGS2",
                    "name": "US 2-Year Treasury Yield",
                    "short_name": "US 2Y (Treasury)",
                    "category": "Rates & Policy",
                    "unit": "%",
                    "latest": curve.get("us2y"),
                    "prior": round(curve["us2y"] - (curve["us2y_change_bps"] / 100.0), 3)
                    if (curve.get("us2y") is not None and curve.get("us2y_change_bps") is not None)
                    else None,
                    "delta": round(curve["us2y_change_bps"] / 100.0, 3) if curve.get("us2y_change_bps") is not None else None,
                    "trend": "up" if (curve.get("us2y_change_bps") or 0) > 0 else ("down" if (curve.get("us2y_change_bps") or 0) < 0 else "flat"),
                    "as_of": curve.get("as_of"),
                    "source": curve.get("source", "us_treasury_xml"),
                    "status": "ok" if curve.get("us2y") is not None else "unavailable",
                    "sparkline": [],
                },
            )

        return {
            "fred_configured": self.fred.configured,
            "degraded_reason": (
                None
                if self.fred.configured
                else "FRED_API_KEY is not set — showing live zero-key U.S. Treasury Yield Curve & Fiscal Data. Add FRED_API_KEY to unlock live Fed Funds, Core PCE, CPI, Payrolls & HY OAS."
            ),
            "yield_curve": curve,
            "scorecard": scorecard,
            "fiscal_snapshot": debt,
            "domain_order": list(MACRO_DOMAINS),
            "domains": list_macro_domains(),
            "curated_series": list_curated_fred_series(),
            "as_of": curve.get("as_of") or debt.get("record_date"),
            "source": "fred+us_treasury_xml+fiscal_data" if self.fred.configured else "us_treasury_xml+fiscal_data",
            "cache_status": curve.get("cache_status", "live"),
            "age_seconds": curve.get("age_seconds", 0),
        }

    async def get_series(self, series_id: str, *, window: str = "5Y", units: str = "auto") -> dict[str, Any]:
        return await self.fred.fetch_series(series_id, window=window, units=units)
