"""Scenario analysis service orchestrating target & macro-factor history fetches."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import pandas as pd
from fastapi import HTTPException

from ..analytics import simulate_portfolio
from ..analytics.scenarios import FACTOR_SPECS, run_factor_scenario
from ..provenance import make_provenance
from ..providers.market_data import MarketDataProvider
from ..security import parse_target_spec


class ScenarioService:
    """Runs statistical factor shock stress tests on any ticker, custom basket, or theme."""

    def __init__(self, market_data: MarketDataProvider) -> None:
        self.market_data = market_data

    async def analyze(
        self,
        target_raw: str,
        shocks: dict[str, float],
        *,
        window: str = "3Y",
        initial_capital: float = 10_000.0,
    ) -> dict[str, Any]:
        spec = parse_target_spec(target_raw)
        if spec["kind"] == "fred":
            raise HTTPException(status_code=400, detail="Scenario analysis supports equities, ETFs, baskets, and themes.")

        win = window.strip().upper()
        range_str = "5y" if win == "5Y" else ("1y" if win == "1Y" else "3y")

        active_factor_keys = [k for k, v in shocks.items() if k in FACTOR_SPECS and v != 0]
        if not active_factor_keys:
            active_factor_keys = ["equity_spy_pct", "treasury_10y_bps"]

        target_tickers = list(spec["tickers"])
        factor_syms = [FACTOR_SPECS[k]["symbol"] for k in active_factor_keys]
        all_syms = list(dict.fromkeys(target_tickers + factor_syms))

        async def _fetch(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            ch = await self.market_data.fetch_chart(sym, range_str=range_str, interval="1d", ttl_seconds=300.0)
            return sym, ch

        fetched = await asyncio.gather(*[_fetch(s) for s in all_syms])
        charts = {sym: ch for sym, ch in fetched if ch and ch.get("history")}

        avail_target = [t for t in target_tickers if t in charts]
        if not avail_target:
            raise HTTPException(status_code=404, detail=f"No price history available for '{spec['id']}'.")

        def _to_series(ch: dict[str, Any]) -> pd.Series:
            s = pd.Series(
                [b.get("adj_close") or b["close"] for b in ch["history"]],
                index=[b["date"] for b in ch["history"]],
                dtype=float,
            )
            return s[~s.index.duplicated(keep="last")].sort_index()

        target_df = pd.DataFrame({t: _to_series(charts[t]) for t in avail_target}).dropna()
        if len(target_df) < 5:
            raise HTTPException(status_code=400, detail="Insufficient overlapping history for target basket.")

        w_map = {t: spec["weights"].get(t, 1.0 / len(avail_target)) for t in avail_target}
        ledger = simulate_portfolio(target_df, w_map, rebalance="drift", initial_capital=initial_capital)

        factor_series_map: dict[str, pd.Series] = {}
        for key in active_factor_keys:
            fsym = FACTOR_SPECS[key]["symbol"]
            if fsym in charts:
                factor_series_map[key] = _to_series(charts[fsym])

        result = run_factor_scenario(
            ledger.portfolio_values,
            factor_series_map,
            shocks,
            initial_capital=initial_capital,
        )
        return {
            "target": {
                "id": spec["id"],
                "label": spec["label"],
                "kind": spec["kind"],
                "tickers": avail_target,
            },
            "window": win,
            **result,
            "provenance": make_provenance(
                source="market_data",
                observation_date=result.get("end_date"),
                currency="USD",
                unit="%",
                methodology="ols_factor_regression",
                actual_observations=result.get("sample_size"),
                freshness="live" if result.get("status") == "ok" else "unavailable",
            ),
        }
