"""Institutional Compare & Baskets engine built on centralized app.analytics.* modules.

Phase 1 (Market Pulse v7) integrity guarantees:
- Single source of truth via app.analytics.{returns, fx, ledger, risk, concentration}.
- Zero contradiction between period-start chart/summary and horizon table.
- Reconciled holdings-level P&L attribution across drift/monthly/quarterly/annual rebalancing.
- Causal FX conversion (NO bfill look-ahead), honest 'usd' vs 'partial_usd' vs 'local' labeling.
- Explicit adjustment coverage & return basis (never silently labels raw close as total_return).
- Sourced risk-free rate (never silent hardcoded 0.04); labeled optional override.
- Platform-wide DataProvenance metadata on every response.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import pandas as pd
from fastapi import HTTPException

from ..analytics import (
    FX_PAIR_MAP,
    HORIZON_LOOKBACKS,
    WINDOW_SESSIONS,
    FxConversionResult,
    LedgerResult,
    combine_return_basis,
    compute_basket_concentration,
    compute_big_move_stress,
    compute_drawdown_recovery,
    compute_horizon_returns,
    compute_risk_metrics as _analytics_compute_risk_metrics,
    compute_rolling_correlation,
    convert_series_to_usd,
    normalize_price_series,
    pearson_corr,
    resolve_basket_fx_status,
    simulate_portfolio,
    spearman_corr,
)
from ..analytics.ledger import VALID_REBALANCE_MODES
from ..provenance import make_provenance
from ..providers.edgar_client import EdgarClient
from ..providers.fred_client import FredClient
from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider
from ..security import parse_target_spec


# ---------------------------------------------------------------------------
# Backward-compatibility wrappers (preserve existing v6 test imports)
# ---------------------------------------------------------------------------
def compute_drawdown_recovery_days(values: pd.Series) -> tuple[float, int | str | None]:
    max_dd, rec_days, _, _, _ = compute_drawdown_recovery(values)
    return (0.0 if max_dd is None else max_dd), rec_days


def compute_risk_metrics(
    values: pd.Series,
    *,
    bench_returns: Optional[pd.Series] = None,
    risk_free_annual: Optional[float] = None,
) -> dict[str, Any]:
    res = _analytics_compute_risk_metrics(
        values,
        benchmark_returns=bench_returns,
        rf_override_annual=risk_free_annual,
        rf_source_label="explicit_param" if risk_free_annual is not None else "unavailable",
        allow_small_sample=True,
    )
    return res.to_dict()


def simulate_basket_series(
    df: pd.DataFrame,
    weights: dict[str, float],
    *,
    rebalance: str = "drift",
    initial_capital: float = 10_000.0,
) -> pd.Series:
    ledger = simulate_portfolio(
        df,
        weights,
        rebalance=rebalance,
        initial_capital=initial_capital,
    )
    return ledger.portfolio_values


class CompareService:
    """Institutional head-to-head equity, weighted basket, theme, and FRED:* dual-axis macro comparison engine."""

    def __init__(
        self,
        market_data: MarketDataProvider,
        *,
        fred: Optional[FredClient] = None,
        macro_news: Optional[MacroNewsProvider] = None,
        edgar: Optional[EdgarClient] = None,
    ) -> None:
        self.market_data = market_data
        self.fred = fred
        self.macro_news = macro_news
        self.edgar = edgar

    async def compare(
        self,
        left_raw: str,
        right_raw: str,
        *,
        window: str = "1Y",
        rebalance: str = "drift",
        fx: str = "local",
        methodology: str = "period_start",
        initial_capital: float = 10_000.0,
        tx_cost_bps: float = 0.0,
        rf_override: Optional[float] = None,
    ) -> dict[str, Any]:
        win = window.strip().upper()
        if win not in WINDOW_SESSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid window '{window}'. Allowed: {', '.join(WINDOW_SESSIONS.keys())}",
            )
        rebal = rebalance.strip().lower()
        if rebal not in VALID_REBALANCE_MODES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid rebalance mode. Allowed: {', '.join(VALID_REBALANCE_MODES)}.",
            )
        fx_mode = fx.strip().lower()
        if fx_mode not in ("local", "usd"):
            raise HTTPException(status_code=400, detail="Invalid fx mode. Allowed: local, usd.")
        meth = methodology.strip().lower()
        if meth not in ("period_start", "continuous_strategy"):
            raise HTTPException(
                status_code=400,
                detail="Invalid methodology. Allowed: period_start, continuous_strategy.",
            )

        spec_a = parse_target_spec(left_raw)
        spec_b = parse_target_spec(right_raw)

        # Dual-Axis FRED:* Macro Overlay mode when either leg is a FRED series
        if spec_a["kind"] == "fred" or spec_b["kind"] == "fred":
            return await self._compare_with_fred(
                spec_a,
                spec_b,
                window=win,
                rebalance=rebal,
                fx_mode=fx_mode,
                methodology=meth,
                initial_capital=initial_capital,
                tx_cost_bps=tx_cost_bps,
                rf_override=rf_override,
            )

        return await self._compare_equities(
            spec_a,
            spec_b,
            window=win,
            rebalance=rebal,
            fx_mode=fx_mode,
            methodology=meth,
            initial_capital=initial_capital,
            tx_cost_bps=tx_cost_bps,
            rf_override=rf_override,
        )

    async def _fetch_risk_free_rate(
        self, rf_override: Optional[float] = None
    ) -> tuple[Optional[float], str]:
        """Resolve risk-free rate from explicit override or live Treasury yields (never silent 0.04)."""
        if rf_override is not None:
            return float(rf_override), "user_override"
        if self.macro_news is not None:
            try:
                y = await self.macro_news.fetch_treasury_yields()
                if y.get("us3m") is not None:
                    return float(y["us3m"]) / 100.0, "us_treasury_3m"
                if y.get("us2y") is not None:
                    return float(y["us2y"]) / 100.0, "us_treasury_2y"
                if y.get("us10y") is not None:
                    return float(y["us10y"]) / 100.0, "us_treasury_10y"
            except Exception:
                pass
        return None, "unavailable"

    async def _fetch_equity_price_frame(
        self,
        tickers: list[str],
        *,
        window: str,
        fx_mode: str,
    ) -> tuple[
        pd.DataFrame,
        dict[str, dict[str, Any]],
        dict[str, str],
        dict[str, float],
        dict[str, FxConversionResult],
    ]:
        range_str = "max" if window == "MAX" else ("10y" if window == "5Y" else "5y" if window == "3Y" else "3y")

        async def _fetch(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            chart = await self.market_data.fetch_chart(sym, range_str=range_str, interval="1d", ttl_seconds=300.0)
            return sym, chart

        fetched = await asyncio.gather(*[_fetch(t) for t in tickers])
        charts_by_sym: dict[str, dict[str, Any]] = {sym: ch for sym, ch in fetched if ch and ch.get("history")}
        if not charts_by_sym:
            raise HTTPException(status_code=404, detail="Unable to retrieve historical prices for the requested targets.")

        # Fetch FX series if fx_mode == "usd" and non-USD currencies exist
        fx_series_map: dict[str, pd.Series] = {}
        if fx_mode == "usd":
            needed_ccy = {
                str(ch.get("currency") or "USD").upper()
                for ch in charts_by_sym.values()
                if str(ch.get("currency") or "USD").upper() != "USD"
                and str(ch.get("currency") or "USD").upper() in FX_PAIR_MAP
            }
            if needed_ccy:
                async def _fetch_fx(ccy: str):
                    pair_sym, _direct = FX_PAIR_MAP[ccy]
                    ch = await self.market_data.fetch_chart(pair_sym, range_str=range_str, interval="1d", ttl_seconds=600.0)
                    return ccy, ch

                fx_res = await asyncio.gather(*[_fetch_fx(c) for c in needed_ccy])
                for ccy, ch in fx_res:
                    if ch and ch.get("history"):
                        s = pd.Series(
                            [b["close"] for b in ch["history"]],
                            index=[b["date"] for b in ch["history"]],
                            dtype=float,
                        )
                        s = s[~s.index.duplicated(keep="last")].sort_index()
                        fx_series_map[ccy] = s

        series_map: dict[str, pd.Series] = {}
        basis_by_sym: dict[str, str] = {}
        coverage_by_sym: dict[str, float] = {}
        fx_results: dict[str, FxConversionResult] = {}

        for sym, ch in charts_by_sym.items():
            ccy = str(ch.get("currency") or "USD").upper()
            src = str(ch.get("source") or "")
            norm = normalize_price_series(
                ch["history"],
                preferred_basis="total_return",
                currency=ccy,
                exchange_timezone=ch.get("exchange_timezone"),
                source=src,
            )
            basis_by_sym[sym] = norm.basis
            coverage_by_sym[sym] = norm.adjustment_coverage_pct

            if fx_mode == "usd":
                fx_res = convert_series_to_usd(
                    norm.series,
                    ccy,
                    fx_series_map.get(ccy),
                    symbol=sym,
                    max_ffill_days=3,
                )
                fx_results[sym] = fx_res
                series_map[sym] = fx_res.series
            else:
                fx_results[sym] = FxConversionResult(
                    symbol=sym,
                    currency=ccy,
                    series=norm.series,
                    local_series=norm.series,
                    fx_series=None,
                    fully_converted=(ccy == "USD"),
                    local_return_pct=None,
                    fx_return_pct=0.0 if ccy == "USD" else None,
                    usd_return_pct=None,
                )
                series_map[sym] = norm.series

        price_frame = pd.DataFrame(series_map).sort_index().ffill(limit=2)
        return price_frame, charts_by_sym, basis_by_sym, coverage_by_sym, fx_results

    def _build_leg_stats(
        self,
        spec: dict[str, Any],
        price_frame: pd.DataFrame,
        charts_by_sym: dict[str, dict[str, Any]],
        basis_by_sym: dict[str, str],
        coverage_by_sym: dict[str, float],
        fx_results: dict[str, FxConversionResult],
        window_df: pd.DataFrame,
        rebalance: str,
        *,
        initial_capital: float = 10_000.0,
        tx_cost_bps: float = 0.0,
        methodology: str = "period_start",
    ) -> tuple[LedgerResult, LedgerResult, list[dict[str, Any]], list[str], list[str], str, float, dict[str, Any]]:
        available = [t for t in spec["tickers"] if t in price_frame.columns and price_frame[t].dropna().shape[0] >= 2]
        missing = [t for t in spec["tickers"] if t not in available]
        if not available:
            raise HTTPException(
                status_code=404,
                detail=f"No price history found for {spec['id']} ({', '.join(spec['tickers'])}).",
            )

        raw_w = spec.get("weights") or {t: 1.0 / len(available) for t in available}
        avail_w_sum = sum(raw_w.get(t, 1.0 / len(available)) for t in available)
        norm_w = {t: raw_w.get(t, 1.0 / len(available)) / avail_w_sum for t in available}

        w_sub = window_df[available].dropna()
        if len(w_sub) < 2:
            raise HTTPException(status_code=400, detail=f"Insufficient overlapping trading history for {spec['id']}.")

        # Window-specific period-start simulation (reconciles 100% with chart & summary)
        win_ledger = simulate_portfolio(
            w_sub,
            norm_w,
            rebalance=rebalance,
            initial_capital=initial_capital,
            tx_cost_bps=tx_cost_bps,
            methodology="period_start",
        )

        # Continuous strategy simulation across full available history (used only when explicitly requested or for multi-year horizons)
        f_sub = price_frame[available].dropna()
        full_ledger = simulate_portfolio(
            f_sub,
            norm_w,
            rebalance=rebalance,
            initial_capital=initial_capital,
            tx_cost_bps=tx_cost_bps,
            methodology="continuous_strategy",
            record_daily_frames=methodology == "continuous_strategy",
        )
        if methodology == "continuous_strategy":
            positions = full_ledger.daily_position_values.loc[w_sub.index[0]]
            win_ledger = simulate_portfolio(
                w_sub, norm_w, opening_weights=(positions / positions.sum()).to_dict(),
                initial_capital=initial_capital, rebalance=rebalance,
                tx_cost_bps=tx_cost_bps, methodology=methodology,
            )

        # Build constituent rows from the EXACT reconciled ledger
        ledger_for_contrib = win_ledger
        constituents: list[dict[str, Any]] = []
        currencies: list[str] = []
        bases: list[str] = []
        cov_vals: list[float] = []

        for c in ledger_for_contrib.constituents:
            t = c.symbol
            chart = charts_by_sym[t]
            curr = str(chart.get("currency") or "USD").upper()
            if curr not in currencies:
                currencies.append(curr)
            bases.append(basis_by_sym.get(t, "raw_close"))
            cov_vals.append(coverage_by_sym.get(t, 0.0))
            fx_info = fx_results.get(t)
            row = c.to_dict()
            row.update(
                {
                    "name": chart.get("name") or t,
                    "currency": curr,
                    "currency_symbol": chart.get("currency_symbol") or "$",
                    "price": chart.get("price"),
                    "change_1d_pct": chart.get("change_pct"),
                    "return_basis": basis_by_sym.get(t, "raw_close"),
                    "fx_local_return_pct": fx_info.local_return_pct if fx_info else None,
                    "fx_return_pct": fx_info.fx_return_pct if fx_info else None,
                    "fx_fully_converted": fx_info.fully_converted if fx_info else (curr == "USD"),
                }
            )
            constituents.append(row)

        combined_basis = combine_return_basis(bases)
        avg_cov = round(sum(cov_vals) / len(cov_vals), 2) if cov_vals else 0.0
        concentration = (
            compute_basket_concentration(ledger_for_contrib.constituents)
            if spec["kind"] != "ticker"
            else {}
        )
        return full_ledger, win_ledger, constituents, currencies, missing, combined_basis, avg_cov, concentration

    async def _collect_side_context(
        self,
        spec_a: dict[str, Any],
        spec_b: dict[str, Any],
        start_date: str,
        end_date: str,
        valid_dates: set[str],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events: list[dict[str, Any]] = []
        if self.macro_news is not None:
            for ev in self.macro_news.get_macro_events_in_range(start_date, end_date):
                if ev["date"] in valid_dates:
                    events.append(ev)

        left_sym = spec_a["tickers"][0] if spec_a["tickers"] else None
        right_sym = spec_b["tickers"][0] if spec_b["tickers"] else None

        left_news: list[dict[str, Any]] = []
        right_news: list[dict[str, Any]] = []
        left_filings: list[dict[str, Any]] = []
        right_filings: list[dict[str, Any]] = []

        tasks = []
        if self.macro_news is not None and left_sym:
            tasks.append(("ln", self.macro_news.fetch_news(left_sym, spec_a["full_name"], limit=5)))
        if self.macro_news is not None and right_sym:
            tasks.append(("rn", self.macro_news.fetch_news(right_sym, spec_b["full_name"], limit=5)))
        if self.edgar is not None and self.edgar.configured and spec_a["kind"] == "ticker" and left_sym:
            tasks.append(("lf", self.edgar.fetch_submissions(left_sym, limit=8)))
        if self.edgar is not None and self.edgar.configured and spec_b["kind"] == "ticker" and right_sym:
            tasks.append(("rf", self.edgar.fetch_submissions(right_sym, limit=8)))

        if tasks:
            res = await asyncio.gather(*(t[1] for t in tasks), return_exceptions=True)
            for (tag, _), val in zip(tasks, res):
                if isinstance(val, Exception):
                    continue
                if tag == "ln" and isinstance(val, list):
                    left_news = val
                elif tag == "rn" and isinstance(val, list):
                    right_news = val
                elif tag == "lf" and isinstance(val, dict):
                    left_filings = val.get("filings") or []
                elif tag == "rf" and isinstance(val, dict):
                    right_filings = val.get("filings") or []

        for sym_label, filings in ((spec_a["label"], left_filings), (spec_b["label"], right_filings)):
            for f in filings:
                if f.get("form") in ("10-K", "10-Q", "8-K") and f.get("filing_date") in valid_dates:
                    events.append(
                        {
                            "date": f["filing_date"],
                            "category": "SEC",
                            "label": f"{sym_label} {f['form']}",
                            "title": f"{sym_label} filed {f['form']}: {f.get('description') or ''}",
                            "source": "sec_edgar",
                        }
                    )

        events.sort(key=lambda e: e["date"])
        if len(events) > 16:
            events = events[-16:]

        context = {
            "left_news": left_news,
            "right_news": right_news,
            "left_filings": left_filings[:6],
            "right_filings": right_filings[:6],
        }
        return events, context

    async def _compare_equities(
        self,
        spec_a: dict[str, Any],
        spec_b: dict[str, Any],
        *,
        window: str,
        rebalance: str,
        fx_mode: str,
        methodology: str = "period_start",
        initial_capital: float = 10_000.0,
        tx_cost_bps: float = 0.0,
        rf_override: Optional[float] = None,
    ) -> dict[str, Any]:
        unique_tickers = list(dict.fromkeys(spec_a["tickers"] + spec_b["tickers"]))
        (price_frame, charts_by_sym, basis_by_sym, cov_by_sym, fx_results), (rf_rate, rf_source) = await asyncio.gather(
            self._fetch_equity_price_frame(unique_tickers, window=window, fx_mode=fx_mode),
            self._fetch_risk_free_rate(rf_override=rf_override),
        )

        avail_a = [t for t in spec_a["tickers"] if t in price_frame.columns]
        avail_b = [t for t in spec_b["tickers"] if t in price_frame.columns]
        if not avail_a:
            raise HTTPException(status_code=404, detail=f"No price data available for '{spec_a['id']}'.")
        if not avail_b:
            raise HTTPException(status_code=404, detail=f"No price data available for '{spec_b['id']}'.")

        common_cols = list(dict.fromkeys(avail_a + avail_b))
        aligned_all = price_frame[common_cols].dropna()
        if len(aligned_all) < 3:
            raise HTTPException(status_code=400, detail="Insufficient overlapping trading sessions between the two targets.")

        sessions = WINDOW_SESSIONS[window]
        if window != "MAX" and len(aligned_all) <= sessions:
            raise HTTPException(400, f"{window} requires {sessions} returns. Only {len(aligned_all)-1} available. Choose MAX or a shorter window.")
        window_df = aligned_all if window == "MAX" else aligned_all.tail(sessions + 1)

        full_a, win_a, const_a, curr_a, missing_a, basis_a, cov_a, conc_a = self._build_leg_stats(
            spec_a, aligned_all, charts_by_sym, basis_by_sym, cov_by_sym, fx_results, window_df, rebalance,
            initial_capital=initial_capital, tx_cost_bps=tx_cost_bps, methodology=methodology,
        )
        full_b, win_b, const_b, curr_b, missing_b, basis_b, cov_b, conc_b = self._build_leg_stats(
            spec_b, aligned_all, charts_by_sym, basis_by_sym, cov_by_sym, fx_results, window_df, rebalance,
            initial_capital=initial_capital, tx_cost_bps=tx_cost_bps, methodology=methodology,
        )

        # In period_start mode (default), use the window-initialized ledger for chart/summary/matching horizon.
        # In continuous_strategy mode, rebase the continuous full-history ledger at window start.
        pair_win = pd.concat([win_a.portfolio_values.rename("a"), win_b.portfolio_values.rename("b")], axis=1).dropna()
        pair_full = pd.concat([full_a.portfolio_values.rename("a"), full_b.portfolio_values.rename("b")], axis=1).dropna()

        if methodology == "continuous_strategy":
            pair_chart_src = pair_full.reindex(pair_win.index).dropna()
        else:
            pair_chart_src = pair_win

        a_cap = (pair_chart_src["a"] / float(pair_chart_src["a"].iloc[0])) * initial_capital
        b_cap = (pair_chart_src["b"] / float(pair_chart_src["b"].iloc[0])) * initial_capital
        a_ret = ((a_cap / initial_capital) - 1.0) * 100.0
        b_ret = ((b_cap / initial_capital) - 1.0) * 100.0
        spread = a_ret - b_ret
        rel_ratio = (a_cap / b_cap) * 100.0
        a_dd = ((a_cap / a_cap.cummax()) - 1.0) * 100.0
        b_dd = ((b_cap / b_cap.cummax()) - 1.0) * 100.0

        a_daily = a_cap.pct_change().dropna()
        b_daily = b_cap.pct_change().dropna()
        rolling_corr, rolling_win = compute_rolling_correlation(a_daily, b_daily, window=60, min_obs=10)

        chart_series = [
            {
                "date": str(dt),
                "a_growth_10k": round(float(a_cap.loc[dt]), 2),
                "b_growth_10k": round(float(b_cap.loc[dt]), 2),
                "a_return_pct": round(float(a_ret.loc[dt]), 2),
                "b_return_pct": round(float(b_ret.loc[dt]), 2),
                "spread_pct": round(float(spread.loc[dt]), 2),
                "relative_ratio": round(float(rel_ratio.loc[dt]), 2),
                "a_drawdown_pct": round(float(a_dd.loc[dt]), 2),
                "b_drawdown_pct": round(float(b_dd.loc[dt]), 2),
                "rolling_corr_60d": rolling_corr.get(str(dt)),
            }
            for dt in pair_chart_src.index
        ]

        # Horizon table RECONCILIATION FIX:
        # In period_start mode, every horizon row that fits inside the active window is computed on the
        # EXACT same period-start series (and specifically the row matching `window` equals the summary total_return_pct).
        # Longer horizons use period-start simulation on that horizon slice of aligned_all!
        horizons = []
        raw_h_a = compute_horizon_returns(pair_full["a"], horizons=HORIZON_LOOKBACKS, strict_history=True)
        raw_h_b = compute_horizon_returns(pair_full["b"], horizons=HORIZON_LOOKBACKS, strict_history=True)

        for label, lookback in HORIZON_LOOKBACKS:
            if label == "YTD" and methodology == "period_start" and raw_h_a[label].start_date:
                lookback = raw_h_a[label].observations - 1
            if methodology == "period_start" and label == window:
                # Guaranteed exact reconciliation with summary & chart
                ra = round(float(a_ret.iloc[-1]), 2)
                rb = round(float(b_ret.iloc[-1]), 2)
                h_method = "period_start"
            elif methodology == "period_start" and lookback > 0 and len(aligned_all) > lookback:
                h_df = aligned_all.tail(lookback + 1)
                h_w_a = {t: spec_a["weights"][t] for t in avail_a}
                h_w_b = {t: spec_b["weights"][t] for t in avail_b}
                la = simulate_portfolio(h_df[avail_a], h_w_a, rebalance=rebalance, initial_capital=initial_capital, tx_cost_bps=tx_cost_bps, methodology="period_start")
                lb = simulate_portfolio(h_df[avail_b], h_w_b, rebalance=rebalance, initial_capital=initial_capital, tx_cost_bps=tx_cost_bps, methodology="period_start")
                ra = round(la.total_return_pct, 2)
                rb = round(lb.total_return_pct, 2)
                h_method = "period_start"
            else:
                ra = raw_h_a[label].return_pct
                rb = raw_h_b[label].return_pct
                h_method = "continuous_strategy"

            diff = round(ra - rb, 2) if (ra is not None and rb is not None) else None
            horizons.append({
                "horizon": label,
                "a_return_pct": ra,
                "b_return_pct": rb,
                "diff_pct": diff,
                "methodology": h_method,
            })

        risk_a = _analytics_compute_risk_metrics(
            a_cap, benchmark_returns=b_daily, rf_override_annual=rf_rate, rf_source_label=rf_source, allow_small_sample=False
        ).to_dict()
        risk_b = _analytics_compute_risk_metrics(
            b_cap, benchmark_returns=a_daily, rf_override_annual=rf_rate, rf_source_label=rf_source, allow_small_sample=False
        ).to_dict()
        pearson = pearson_corr(a_daily, b_daily, min_obs=20)
        spearman = spearman_corr(a_daily, b_daily, min_obs=20)
        stress = compute_big_move_stress(a_daily, b_daily, top_n=5)

        all_fx_results = [fx_results[t] for t in unique_tickers if t in fx_results]
        actual_fx_mode, unconverted_tickers, mixed_disclosure = resolve_basket_fx_status(fx_mode, all_fx_results)
        all_currencies = list(dict.fromkeys(curr_a + curr_b))
        mixed_currency = len(all_currencies) > 1

        if spec_a["kind"] == "ticker" and spec_a["id"] in charts_by_sym:
            spec_a["full_name"] = charts_by_sym[spec_a["id"]].get("name") or spec_a["id"]
        if spec_b["kind"] == "ticker" and spec_b["id"] in charts_by_sym:
            spec_b["full_name"] = charts_by_sym[spec_b["id"]].get("name") or spec_b["id"]

        valid_dates = {row["date"] for row in chart_series}
        events, side_ctx = await self._collect_side_context(
            spec_a, spec_b, chart_series[0]["date"], chart_series[-1]["date"], valid_dates
        )

        verdict = self._build_verdict(spec_a["label"], spec_b["label"], window, risk_a, risk_b, pearson, spearman, stress)

        active_ledger_a = win_a
        active_ledger_b = win_b

        provenance = make_provenance(
            source=",".join(sorted({str(charts_by_sym[t].get("source") or "") for t in common_cols if t in charts_by_sym})) or "market_data",
            observation_date=chart_series[-1]["date"],
            currency="USD" if actual_fx_mode == "usd" else (all_currencies[0] if len(all_currencies) == 1 else "MIXED"),
            unit="USD" if actual_fx_mode == "usd" else "index",
            methodology=f"{combine_return_basis([basis_a, basis_b])}|{methodology}",
            coverage_pct=round((cov_a + cov_b) / 2.0, 2),
            actual_observations=len(chart_series),
            expected_observations=None if window == "MAX" else WINDOW_SESSIONS[window],
            freshness="unknown",
            missing_or_fallback=(
                f"Missing tickers: {', '.join(missing_a + missing_b)}" if (missing_a or missing_b)
                else (f"Unconverted FX: {', '.join(unconverted_tickers)}" if unconverted_tickers else None)
            ),
        )

        return {
            "chart_mode": "standard",
            "window": window,
            "rebalance": rebalance,
            "methodology": methodology,
            "initial_capital": initial_capital,
            "tx_cost_bps": tx_cost_bps,
            "fx_mode": actual_fx_mode,
            "unconverted_tickers": unconverted_tickers,
            "risk_free_rate_pct": round(rf_rate * 100.0, 2) if rf_rate is not None else None,
            "risk_free_source": rf_source,
            "rolling_corr_window": rolling_win,
            "start_date": chart_series[0]["date"],
            "end_date": chart_series[-1]["date"],
            "as_of": chart_series[-1]["date"],
            "sessions": len(chart_series),
            "provenance": provenance,
            "left": {
                **spec_a,
                "currencies": curr_a,
                "missing_tickers": missing_a,
                "return_basis": basis_a,
                "adjustment_coverage_pct": cov_a,
                "ending_value_10k": chart_series[-1]["a_growth_10k"],
                "total_tx_costs": round(active_ledger_a.total_tx_costs, 2),
                "total_turnover_pct": round(active_ledger_a.total_turnover_pct, 2),
                "rebalance_count": active_ledger_a.rebalance_count,
                "reconciled": active_ledger_a.reconciled,
                "reconciliation_error": round(active_ledger_a.reconciliation_error, 6),
                "risk": risk_a,
                "concentration": conc_a,
                "constituents": const_a if spec_a["kind"] != "ticker" else [],
            },
            "right": {
                **spec_b,
                "currencies": curr_b,
                "missing_tickers": missing_b,
                "return_basis": basis_b,
                "adjustment_coverage_pct": cov_b,
                "ending_value_10k": chart_series[-1]["b_growth_10k"],
                "total_tx_costs": round(active_ledger_b.total_tx_costs, 2),
                "total_turnover_pct": round(active_ledger_b.total_turnover_pct, 2),
                "rebalance_count": active_ledger_b.rebalance_count,
                "reconciled": active_ledger_b.reconciled,
                "reconciliation_error": round(active_ledger_b.reconciliation_error, 6),
                "risk": risk_b,
                "concentration": conc_b,
                "constituents": const_b if spec_b["kind"] != "ticker" else [],
            },
            "mixed_currency": mixed_currency,
            "mixed_currency_disclosure": mixed_disclosure,
            "currencies": all_currencies,
            "correlation": {"pearson": pearson, "spearman": spearman},
            "verdict": verdict,
            "horizons": horizons,
            "big_move_stress": stress,
            "macro_regime": None,
            "events": events,
            "side_context": side_ctx,
            "series": chart_series,
        }

    async def _compare_with_fred(
        self,
        spec_a: dict[str, Any],
        spec_b: dict[str, Any],
        *,
        window: str,
        rebalance: str,
        fx_mode: str,
        methodology: str = "period_start",
        initial_capital: float = 10_000.0,
        tx_cost_bps: float = 0.0,
        rf_override: Optional[float] = None,
    ) -> dict[str, Any]:
        """Dual-axis macro overlay when either Leg A or Leg B is a FRED:* series."""
        if self.fred is None:
            raise HTTPException(status_code=503, detail="FRED macro provider is not initialized.")

        fred_on_left = spec_a["kind"] == "fred"
        fred_spec = spec_a if fred_on_left else spec_b
        other_spec = spec_b if fred_on_left else spec_a

        fred_data = await self.fred.fetch_series(fred_spec["id"], window=window, units="auto")
        if not fred_data.get("observations") and not fred_data.get("configured"):
            raise HTTPException(
                status_code=400,
                detail="Public history unavailable for this series. Configure FRED_API_KEY or retry later.",
            )
        fred_obs = fred_data.get("observations") or []
        if len(fred_obs) < 2:
            raise HTTPException(status_code=404, detail=f"No historical FRED observations found for {fred_spec['id']}.")

        fred_s = pd.Series([o["value"] for o in fred_obs], index=[o["date"] for o in fred_obs], dtype=float)
        fred_s = fred_s[~fred_s.index.duplicated(keep="last")].sort_index()

        # Case 1: Both legs are FRED:* series
        if other_spec["kind"] == "fred":
            other_fred = await self.fred.fetch_series(other_spec["id"], window=window, units="auto")
            other_obs = other_fred.get("observations") or []
            if len(other_obs) < 2:
                raise HTTPException(status_code=404, detail=f"No FRED observations found for {other_spec['id']}.")
            other_s = pd.Series([o["value"] for o in other_obs], index=[o["date"] for o in other_obs], dtype=float)
            other_s = other_s[~other_s.index.duplicated(keep="last")].sort_index()
            idx = sorted(set(fred_s.index) | set(other_s.index))
            df = pd.DataFrame({"a": fred_s.reindex(idx).ffill(), "b": other_s.reindex(idx).ffill()}).dropna()
            if not fred_on_left:
                df = df.rename(columns={"a": "b", "b": "a"})
            level_corr = pearson_corr(df["a"], df["b"], min_obs=5)
            chg_corr = pearson_corr(df["a"].diff().dropna(), df["b"].diff().dropna(), min_obs=5)
            series = [
                {
                    "date": str(dt),
                    "a_value": round(float(df.loc[dt, "a"]), 3),
                    "b_value": round(float(df.loc[dt, "b"]), 3),
                    "a_growth_10k": round(float(df.loc[dt, "a"]), 3),
                    "b_growth_10k": round(float(df.loc[dt, "b"]), 3),
                    "a_return_pct": round(float(df.loc[dt, "a"]), 3),
                    "b_return_pct": round(float(df.loc[dt, "b"]), 3),
                    "spread_pct": round(float(df.loc[dt, "a"] - df.loc[dt, "b"]), 3),
                    "relative_ratio": 100.0,
                    "a_drawdown_pct": 0.0,
                    "b_drawdown_pct": 0.0,
                    "rolling_corr_60d": None,
                }
                for dt in df.index
            ]
            return {
                "chart_mode": "dual_axis",
                "window": window,
                "rebalance": rebalance,
                "methodology": "macro_level_overlay",
                "fx_mode": "local",
                "start_date": series[0]["date"],
                "end_date": series[-1]["date"],
                "as_of": series[-1]["date"],
                "sessions": len(series),
                "provenance": make_provenance(
                    source="fred",
                    observation_date=series[-1]["date"],
                    currency=None,
                    unit=fred_data.get("display_unit", ""),
                    methodology="macro_level",
                    actual_observations=len(series),
                    freshness="fresh",
                ),
                "left": {**spec_a, "unit": fred_data.get("display_unit", ""), "latest": series[-1]["a_value"], "currencies": [], "missing_tickers": [], "return_basis": "macro_series", "ending_value_10k": series[-1]["a_value"], "risk": {}, "constituents": []},
                "right": {**spec_b, "unit": other_fred.get("display_unit", ""), "latest": series[-1]["b_value"], "currencies": [], "missing_tickers": [], "return_basis": "macro_series", "ending_value_10k": series[-1]["b_value"], "risk": {}, "constituents": []},
                "mixed_currency": False,
                "mixed_currency_disclosure": None,
                "currencies": [],
                "correlation": {"pearson": level_corr, "spearman": chg_corr},
                "verdict": f"Dual-axis macro overlay over {window}: {spec_a['label']} ({series[-1]['a_value']}) vs. {spec_b['label']} ({series[-1]['b_value']}); level correlation {level_corr if level_corr is not None else '—'}, change correlation {chg_corr if chg_corr is not None else '—'}. Correlation does not imply causation.",
                "horizons": [],
                "big_move_stress": {"sample_size": 0, "on_a_biggest_up_days": None, "on_a_biggest_down_days": None},
                "macro_regime": None,
                "events": [],
                "side_context": {"left_news": [], "right_news": [], "left_filings": [], "right_filings": []},
                "series": series,
            }

        # Case 2: Equity/Theme/Basket vs FRED:* macro series
        (price_frame, charts_by_sym, basis_by_sym, cov_by_sym, fx_results), (rf_rate, rf_source) = await asyncio.gather(
            self._fetch_equity_price_frame(other_spec["tickers"], window=window, fx_mode=fx_mode),
            self._fetch_risk_free_rate(rf_override=rf_override),
        )
        sessions = WINDOW_SESSIONS[window]
        avail = [t for t in other_spec["tickers"] if t in price_frame.columns]
        aligned_eq = price_frame[avail].dropna()
        window_df = aligned_eq if window == "MAX" else aligned_eq.tail(sessions + 1)

        _, eq_win, const_eq, curr_eq, missing_eq, basis_eq, cov_eq, conc_eq = self._build_leg_stats(
            other_spec, price_frame, charts_by_sym, basis_by_sym, cov_by_sym, fx_results, window_df, rebalance,
            initial_capital=initial_capital, tx_cost_bps=tx_cost_bps, methodology=methodology,
        )
        eq_cap = (eq_win.portfolio_values / float(eq_win.portfolio_values.iloc[0])) * initial_capital
        eq_ret = ((eq_cap / initial_capital) - 1.0) * 100.0
        eq_dd = ((eq_cap / eq_cap.cummax()) - 1.0) * 100.0

        # Align FRED series onto equity trading dates using causal forward-fill ONLY
        combined_idx = sorted(set(eq_cap.index) | set(fred_s.index))
        fred_ffill = fred_s.reindex(combined_idx).ffill().reindex(eq_cap.index).dropna()
        common_dates = eq_cap.index.intersection(fred_ffill.index)
        if len(common_dates) < 3:
            raise HTTPException(status_code=400, detail="Insufficient overlapping dates between equity and FRED macro series.")

        eq_cap = eq_cap.loc[common_dates]
        eq_ret = eq_ret.loc[common_dates]
        eq_dd = eq_dd.loc[common_dates]
        fred_aligned = fred_ffill.loc[common_dates]

        level_corr = pearson_corr(eq_cap, fred_aligned, min_obs=5)
        fred_changes = fred_aligned.diff().dropna()
        non_zero_chg = fred_changes[fred_changes != 0]
        eq_pct_on_chg = eq_cap.pct_change().reindex(non_zero_chg.index).dropna()
        non_zero_chg = non_zero_chg.reindex(eq_pct_on_chg.index)
        change_corr = spearman_corr(eq_pct_on_chg, non_zero_chg, min_obs=5)

        rising_mask = non_zero_chg > 0
        falling_mask = non_zero_chg < 0
        avg_eq_when_fred_rises = (
            round(float(eq_pct_on_chg[rising_mask].mean()) * 100.0, 2) if int(rising_mask.sum()) >= 2 else None
        )
        avg_eq_when_fred_falls = (
            round(float(eq_pct_on_chg[falling_mask].mean()) * 100.0, 2) if int(falling_mask.sum()) >= 2 else None
        )

        eq_risk = _analytics_compute_risk_metrics(
            eq_cap, rf_override_annual=rf_rate, rf_source_label=rf_source, allow_small_sample=False
        ).to_dict()

        series = []
        for dt in common_dates:
            dt_s = str(dt)
            eq_val = round(float(eq_cap.loc[dt]), 2)
            eq_r = round(float(eq_ret.loc[dt]), 2)
            eq_d = round(float(eq_dd.loc[dt]), 2)
            f_val = round(float(fred_aligned.loc[dt]), 3)
            series.append(
                {
                    "date": dt_s,
                    "a_value": f_val if fred_on_left else eq_val,
                    "b_value": eq_val if fred_on_left else f_val,
                    "a_growth_10k": f_val if fred_on_left else eq_val,
                    "b_growth_10k": eq_val if fred_on_left else f_val,
                    "a_return_pct": f_val if fred_on_left else eq_r,
                    "b_return_pct": eq_r if fred_on_left else f_val,
                    "spread_pct": 0.0,
                    "relative_ratio": 100.0,
                    "a_drawdown_pct": 0.0 if fred_on_left else eq_d,
                    "b_drawdown_pct": eq_d if fred_on_left else 0.0,
                    "rolling_corr_60d": None,
                }
            )

        eq_fx_results = [fx_results[t] for t in avail if t in fx_results]
        actual_fx_mode, unconverted, fx_disclosure = resolve_basket_fx_status(fx_mode, eq_fx_results)

        eq_leg = {
            **other_spec,
            "currencies": curr_eq,
            "missing_tickers": missing_eq,
            "return_basis": basis_eq,
            "adjustment_coverage_pct": cov_eq,
            "ending_value_10k": round(float(eq_cap.iloc[-1]), 2),
            "risk": eq_risk,
            "concentration": conc_eq,
            "constituents": const_eq if other_spec["kind"] != "ticker" else [],
            "unit": "$",
        }
        fred_leg = {
            **fred_spec,
            "currencies": [],
            "missing_tickers": [],
            "return_basis": "macro_series",
            "ending_value_10k": round(float(fred_aligned.iloc[-1]), 3),
            "latest": round(float(fred_aligned.iloc[-1]), 3),
            "unit": fred_data.get("display_unit", ""),
            "as_of": fred_data.get("as_of"),
            "risk": {},
            "constituents": [],
        }

        left_leg = fred_leg if fred_on_left else eq_leg
        right_leg = eq_leg if fred_on_left else fred_leg

        macro_regime = {
            "fred_label": fred_spec["label"],
            "equity_label": other_spec["label"],
            "level_correlation": level_corr,
            "change_correlation": change_corr,
            "fred_start": round(float(fred_aligned.iloc[0]), 3),
            "fred_end": round(float(fred_aligned.iloc[-1]), 3),
            "fred_unit": fred_data.get("display_unit", ""),
            "avg_equity_when_macro_rises_pct": avg_eq_when_fred_rises,
            "avg_equity_when_macro_falls_pct": avg_eq_when_fred_falls,
            "rising_observations": int(rising_mask.sum()),
            "falling_observations": int(falling_mask.sum()),
            "disclosure": "Macro series represents a non-investable level/rate; correlation does not imply causation.",
        }

        eq_tot = eq_risk.get("total_return_pct")
        eq_tot_str = f"{eq_tot:+.2f}%" if eq_tot is not None else "—"
        verdict = (
            f"Dual-axis macro overlay ({window}): {other_spec['label']} returned {eq_tot_str} "
            f"while {fred_spec['label']} moved from {macro_regime['fred_start']}{macro_regime['fred_unit']} "
            f"to {macro_regime['fred_end']}{macro_regime['fred_unit']}. "
            f"Level correlation was {level_corr if level_corr is not None else '—'} "
            f"(change-based Spearman {change_corr if change_corr is not None else '—'})."
        )

        valid_dates = {r["date"] for r in series}
        events = (
            [e for e in self.macro_news.get_macro_events_in_range(series[0]["date"], series[-1]["date"]) if e["date"] in valid_dates]
            if self.macro_news is not None
            else []
        )

        return {
            "chart_mode": "dual_axis",
            "window": window,
            "rebalance": rebalance,
            "methodology": methodology,
            "fx_mode": actual_fx_mode,
            "unconverted_tickers": unconverted,
            "risk_free_rate_pct": round(rf_rate * 100.0, 2) if rf_rate is not None else None,
            "risk_free_source": rf_source,
            "start_date": series[0]["date"],
            "end_date": series[-1]["date"],
            "as_of": series[-1]["date"],
            "sessions": len(series),
            "provenance": make_provenance(
                source="market_data,fred",
                observation_date=series[-1]["date"],
                currency="USD" if actual_fx_mode == "usd" else None,
                unit="dual_axis",
                methodology="macro_overlay",
                actual_observations=len(series),
                freshness="unknown",
            ),
            "left": left_leg,
            "right": right_leg,
            "mixed_currency": len(curr_eq) > 1,
            "mixed_currency_disclosure": fx_disclosure,
            "currencies": curr_eq,
            "correlation": {"pearson": level_corr, "spearman": change_corr},
            "verdict": verdict,
            "horizons": [],
            "big_move_stress": {"sample_size": 0, "on_a_biggest_up_days": None, "on_a_biggest_down_days": None},
            "macro_regime": macro_regime,
            "events": events[-16:],
            "side_context": {"left_news": [], "right_news": [], "left_filings": [], "right_filings": []},
            "series": series,
        }

    @staticmethod
    def _build_verdict(
        a_label: str,
        b_label: str,
        window: str,
        risk_a: dict[str, Any],
        risk_b: dict[str, Any],
        pearson: Optional[float],
        spearman: Optional[float],
        stress: dict[str, Any],
    ) -> str:
        ret_a = risk_a.get("total_return_pct")
        ret_b = risk_b.get("total_return_pct")
        dd_a = risk_a.get("max_drawdown_pct")
        dd_b = risk_b.get("max_drawdown_pct")
        sh_a = risk_a.get("sharpe_ratio")
        sh_b = risk_b.get("sharpe_ratio")

        parts: list[str] = []
        if ret_a is not None and ret_b is not None:
            diff = round(ret_a - ret_b, 2)
            if abs(diff) < 0.5:
                parts.append(f"Over {window}, {a_label} ({ret_a:+.2f}%) and {b_label} ({ret_b:+.2f}%) finished nearly flat ({diff:+.2f}% spread).")
            elif diff > 0:
                parts.append(f"Over {window}, {a_label} ({ret_a:+.2f}%) outperformed {b_label} ({ret_b:+.2f}%) by {diff:+.2f} percentage points.")
            else:
                parts.append(f"Over {window}, {b_label} ({ret_b:+.2f}%) outperformed {a_label} ({ret_a:+.2f}%) by {abs(diff):.2f} percentage points.")

        if dd_a is not None and dd_b is not None:
            sh_txt = f" (Sharpe {sh_a:.2f} vs. {sh_b:.2f})" if (sh_a is not None and sh_b is not None) else ""
            parts.append(f"Max drawdown was {dd_a:.1f}% for {a_label} vs. {dd_b:.1f}% for {b_label}{sh_txt}.")

        if spearman is not None or pearson is not None:
            parts.append(f"Daily returns showed Pearson {pearson if pearson is not None else '—'} / Spearman {spearman if spearman is not None else '—'} co-movement.")

        down = stress.get("on_a_biggest_down_days")
        if down and down.get("avg_a_return_pct") is not None and down.get("avg_b_return_pct") is not None:
            parts.append(
                f"On {a_label}'s {down['count']} worst sessions (avg {down['avg_a_return_pct']:+.2f}%), {b_label} averaged {down['avg_b_return_pct']:+.2f}%."
            )
        return " ".join(parts)
