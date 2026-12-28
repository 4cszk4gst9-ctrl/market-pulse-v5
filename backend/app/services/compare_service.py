"""Institutional Compare & Baskets engine: weighted baskets, drift/monthly rebalancing, FRED:* dual-axis macro legs, USD FX conversion, Sharpe/Beta/Alpha/Up-Down Capture/Drawdown/Rolling Corr, and chart event pins."""

from __future__ import annotations

import asyncio
import math
from typing import Any, Optional

import numpy as np
import pandas as pd
from fastapi import HTTPException

from ..providers.edgar_client import EdgarClient
from ..providers.fred_client import FredClient
from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider
from ..security import parse_target_spec

WINDOW_SESSIONS: dict[str, int] = {
    "1M": 21,
    "3M": 63,
    "6M": 126,
    "1Y": 252,
    "3Y": 756,
    "5Y": 1260,
    "MAX": 5000,
}

HORIZON_LOOKBACKS: list[tuple[str, int]] = [
    ("1D", 1),
    ("1W", 5),
    ("1M", 21),
    ("3M", 63),
    ("YTD", -1),
    ("1Y", 252),
    ("3Y", 756),
]

# Currency -> (Yahoo FX symbol, multiply_direct)
# Direct pair (e.g. EURUSD=X = USD per 1 EUR): usd_px = local_px * fx
# Inverted pair (e.g. JPY=X = JPY per 1 USD): usd_px = local_px / fx
FX_PAIR_MAP: dict[str, tuple[str, bool]] = {
    "EUR": ("EURUSD=X", True),
    "GBP": ("GBPUSD=X", True),
    "AUD": ("AUDUSD=X", True),
    "NZD": ("NZDUSD=X", True),
    "JPY": ("JPY=X", False),
    "CHF": ("CHF=X", False),
    "HKD": ("HKD=X", False),
    "CAD": ("CAD=X", False),
    "INR": ("INR=X", False),
    "SEK": ("SEK=X", False),
    "KRW": ("KRW=X", False),
}


def _pearson_corr(x: pd.Series, y: pd.Series) -> Optional[float]:
    if len(x) < 5 or len(y) < 5:
        return None
    arr_x = x.to_numpy(dtype=float)
    arr_y = y.to_numpy(dtype=float)
    if np.std(arr_x) == 0 or np.std(arr_y) == 0:
        return None
    val = float(np.corrcoef(arr_x, arr_y)[0, 1])
    return None if math.isnan(val) else round(val, 3)


def _spearman_corr(x: pd.Series, y: pd.Series) -> Optional[float]:
    """Spearman rank correlation computed strictly with pandas rank + numpy corrcoef (zero scipy)."""
    if len(x) < 5 or len(y) < 5:
        return None
    rx = x.rank(method="average").to_numpy(dtype=float)
    ry = y.rank(method="average").to_numpy(dtype=float)
    if np.std(rx) == 0 or np.std(ry) == 0:
        return None
    val = float(np.corrcoef(rx, ry)[0, 1])
    return None if math.isnan(val) else round(val, 3)


def compute_drawdown_recovery_days(values: pd.Series) -> tuple[float, int | str | None]:
    """Compute Max Drawdown % and recovery trading days (or 'Unrecovered' if not yet back to peak)."""
    if len(values) < 2:
        return 0.0, None
    cum_max = values.cummax()
    dd = (values / cum_max) - 1.0
    trough_pos = int(np.argmin(dd.to_numpy(dtype=float)))
    max_dd_pct = round(float(dd.iloc[trough_pos]) * 100.0, 2)
    if max_dd_pct >= -0.01:
        return max_dd_pct, 0

    peak_val = float(cum_max.iloc[trough_pos])
    after_trough = values.iloc[trough_pos + 1 :]
    recovered = after_trough[after_trough >= peak_val * 0.9999]
    if len(recovered) > 0:
        rec_pos = int(values.index.get_loc(recovered.index[0]))
        return max_dd_pct, max(1, rec_pos - trough_pos)
    return max_dd_pct, "Unrecovered"


def compute_risk_metrics(
    values: pd.Series,
    *,
    bench_returns: Optional[pd.Series] = None,
    risk_free_annual: float = 0.04,
) -> dict[str, Any]:
    """Compute institutional risk & attribution metrics (Sharpe, Beta, Alpha, Up/Down Capture, Drawdown & Recovery)."""
    rets = values.pct_change().dropna()
    if len(rets) < 2:
        return {
            "total_return_pct": None,
            "annualized_return_pct": None,
            "annualized_vol_pct": None,
            "sharpe_ratio": None,
            "max_drawdown_pct": None,
            "max_drawdown_recovery_days": None,
            "return_vol_ratio": None,
            "best_day_pct": None,
            "worst_day_pct": None,
            "beta_vs_other": None,
            "alpha_annualized_pct": None,
            "up_capture_pct": None,
            "down_capture_pct": None,
        }

    total_ret = ((float(values.iloc[-1]) / float(values.iloc[0])) - 1.0) * 100.0
    n_days = max(1, len(rets))
    ann_ret_dec = (float(values.iloc[-1]) / float(values.iloc[0])) ** (252.0 / n_days) - 1.0
    ann_ret_pct = ann_ret_dec * 100.0
    ann_vol_dec = float(rets.std(ddof=1)) * math.sqrt(252.0)
    ann_vol_pct = ann_vol_dec * 100.0

    sharpe = ((ann_ret_dec - risk_free_annual) / ann_vol_dec) if ann_vol_dec > 0 else None
    ret_vol = (ann_ret_pct / ann_vol_pct) if ann_vol_pct > 0 else None
    max_dd_pct, recovery_days = compute_drawdown_recovery_days(values)

    beta: Optional[float] = None
    alpha_pct: Optional[float] = None
    up_capture: Optional[float] = None
    down_capture: Optional[float] = None

    if bench_returns is not None:
        aligned = pd.concat([rets.rename("a"), bench_returns.rename("b")], axis=1).dropna()
        if len(aligned) >= 5:
            a_arr = aligned["a"].to_numpy(dtype=float)
            b_arr = aligned["b"].to_numpy(dtype=float)
            var_b = float(np.var(b_arr, ddof=1))
            if var_b > 0:
                cov = float(np.cov(a_arr, b_arr, ddof=1)[0, 1])
                if not math.isnan(cov):
                    beta = round(cov / var_b, 2)
                    b_ann_dec = float((1.0 + aligned["b"]).prod()) ** (252.0 / len(aligned)) - 1.0
                    alpha_dec = (ann_ret_dec - risk_free_annual) - beta * (b_ann_dec - risk_free_annual)
                    if not math.isnan(alpha_dec):
                        alpha_pct = round(alpha_dec * 100.0, 2)

            up_mask = aligned["b"] > 0
            down_mask = aligned["b"] < 0
            if int(up_mask.sum()) >= 2:
                b_up_mean = float(aligned.loc[up_mask, "b"].mean())
                if b_up_mean > 0:
                    up_capture = round((float(aligned.loc[up_mask, "a"].mean()) / b_up_mean) * 100.0, 1)
            if int(down_mask.sum()) >= 2:
                b_dn_mean = float(aligned.loc[down_mask, "b"].mean())
                if b_dn_mean < 0:
                    down_capture = round((float(aligned.loc[down_mask, "a"].mean()) / b_dn_mean) * 100.0, 1)

    return {
        "total_return_pct": round(total_ret, 2),
        "annualized_return_pct": round(ann_ret_pct, 2) if not math.isnan(ann_ret_pct) else None,
        "annualized_vol_pct": round(ann_vol_pct, 2) if not math.isnan(ann_vol_pct) else None,
        "sharpe_ratio": round(sharpe, 2) if (sharpe is not None and not math.isnan(sharpe)) else None,
        "max_drawdown_pct": max_dd_pct,
        "max_drawdown_recovery_days": recovery_days,
        "return_vol_ratio": round(ret_vol, 2) if (ret_vol is not None and not math.isnan(ret_vol)) else None,
        "best_day_pct": round(float(rets.max()) * 100.0, 2),
        "worst_day_pct": round(float(rets.min()) * 100.0, 2),
        "beta_vs_other": beta,
        "alpha_annualized_pct": alpha_pct,
        "up_capture_pct": up_capture,
        "down_capture_pct": down_capture,
    }


def simulate_basket_series(
    df: pd.DataFrame,
    weights: dict[str, float],
    *,
    rebalance: str = "drift",
    initial_capital: float = 10_000.0,
) -> pd.Series:
    """Simulate a weighted basket ($10,000 start) with either buy-and-hold ('drift') or 'monthly' rebalancing."""
    cols = [c for c in weights.keys() if c in df.columns]
    if not cols:
        raise ValueError("No valid columns for basket simulation.")
    w_sum = sum(weights[c] for c in cols)
    norm_w = {c: weights[c] / w_sum for c in cols}

    sub = df[cols].dropna()
    if len(sub) < 2:
        raise ValueError("Insufficient aligned rows for basket simulation.")

    if rebalance != "monthly" or len(cols) == 1:
        shares = {c: (initial_capital * norm_w[c]) / float(sub[c].iloc[0]) for c in cols}
        return sum(sub[c] * shares[c] for c in cols)

    # Monthly rebalancing on the first trading session of each calendar month
    dates = list(sub.index)
    values = np.zeros(len(dates), dtype=float)
    shares = {c: (initial_capital * norm_w[c]) / float(sub[c].iloc[0]) for c in cols}
    prev_ym = str(dates[0])[:7]

    for i, dt in enumerate(dates):
        cur_ym = str(dt)[:7]
        total_val = sum(shares[c] * float(sub[c].iloc[i]) for c in cols)
        values[i] = total_val
        if cur_ym != prev_ym and total_val > 0:
            shares = {c: (total_val * norm_w[c]) / float(sub[c].iloc[i]) for c in cols}
            prev_ym = cur_ym

    return pd.Series(values, index=sub.index, dtype=float)


def _compute_big_move_stress(a_rets: pd.Series, b_rets: pd.Series, top_n: int = 5) -> dict[str, Any]:
    df = pd.concat([a_rets.rename("a"), b_rets.rename("b")], axis=1).dropna()
    if len(df) < 4:
        return {"sample_size": 0, "on_a_biggest_up_days": None, "on_a_biggest_down_days": None}

    k = min(top_n, max(2, len(df) // 4))
    up_days = df.nlargest(k, "a")
    down_days = df.nsmallest(k, "a")

    def _summarize(sub: pd.DataFrame, positive: bool) -> dict[str, Any]:
        same_dir = int(((sub["b"] > 0) if positive else (sub["b"] < 0)).sum())
        days_list = [
            {
                "date": str(idx),
                "a_return_pct": round(float(row["a"]) * 100.0, 2),
                "b_return_pct": round(float(row["b"]) * 100.0, 2),
            }
            for idx, row in sub.iterrows()
        ]
        return {
            "count": len(sub),
            "avg_a_return_pct": round(float(sub["a"].mean()) * 100.0, 2),
            "avg_b_return_pct": round(float(sub["b"].mean()) * 100.0, 2),
            "median_b_return_pct": round(float(sub["b"].median()) * 100.0, 2),
            "same_direction_pct": round((same_dir / len(sub)) * 100.0, 1),
            "days": days_list,
        }

    return {
        "sample_size": len(df),
        "on_a_biggest_up_days": _summarize(up_days, positive=True),
        "on_a_biggest_down_days": _summarize(down_days, positive=False),
    }


def _series_return_for_horizon(series: pd.Series, label: str, lookback: int) -> Optional[float]:
    if len(series) < 2:
        return None
    latest = float(series.iloc[-1])
    if label == "YTD":
        try:
            latest_year = int(str(series.index[-1])[:4])
            prev_year = series[[int(str(d)[:4]) < latest_year for d in series.index]]
            if len(prev_year) > 0:
                base = float(prev_year.iloc[-1])
            else:
                curr_year = series[[int(str(d)[:4]) == latest_year for d in series.index]]
                base = float(curr_year.iloc[0]) if len(curr_year) >= 2 else None
            if base and base > 0:
                return round(((latest / base) - 1.0) * 100.0, 2)
        except Exception:
            return None
        return None

    if len(series) <= lookback:
        min_req = {252: 230, 756: 650}.get(lookback)
        if min_req and len(series) >= min_req:
            base = float(series.iloc[0])
            return round(((latest / base) - 1.0) * 100.0, 2) if base > 0 else None
        return None
    base = float(series.iloc[-1 - lookback])
    if base <= 0:
        return None
    return round(((latest / base) - 1.0) * 100.0, 2)


def _compute_rolling_corr_60d(a_daily: pd.Series, b_daily: pd.Series) -> dict[str, Optional[float]]:
    aligned = pd.concat([a_daily.rename("a"), b_daily.rename("b")], axis=1).dropna()
    if len(aligned) < 10:
        return {}
    win = min(60, max(10, len(aligned) // 3))
    rolling = aligned["a"].rolling(win).corr(aligned["b"])
    out: dict[str, Optional[float]] = {}
    for dt, val in rolling.items():
        if pd.isna(val) or math.isnan(float(val)) or math.isinf(float(val)):
            out[str(dt)] = None
        else:
            out[str(dt)] = round(float(val), 3)
    return out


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
    ) -> dict[str, Any]:
        win = window.strip().upper()
        if win not in WINDOW_SESSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid window '{window}'. Allowed: {', '.join(WINDOW_SESSIONS.keys())}",
            )
        rebal = rebalance.strip().lower()
        if rebal not in ("drift", "monthly"):
            raise HTTPException(status_code=400, detail="Invalid rebalance mode. Allowed: drift, monthly.")
        fx_mode = fx.strip().lower()
        if fx_mode not in ("local", "usd"):
            raise HTTPException(status_code=400, detail="Invalid fx mode. Allowed: local, usd.")

        spec_a = parse_target_spec(left_raw)
        spec_b = parse_target_spec(right_raw)

        # Handle Dual-Axis FRED:* Macro Overlay mode when either leg is a FRED series
        if spec_a["kind"] == "fred" or spec_b["kind"] == "fred":
            return await self._compare_with_fred(spec_a, spec_b, window=win, rebalance=rebal, fx_mode=fx_mode)

        return await self._compare_equities(spec_a, spec_b, window=win, rebalance=rebal, fx_mode=fx_mode)

    async def _fetch_risk_free_rate(self) -> float:
        if self.macro_news is not None:
            try:
                y = await self.macro_news.fetch_treasury_yields()
                if y.get("us2y") is not None:
                    return float(y["us2y"]) / 100.0
                if y.get("us10y") is not None:
                    return float(y["us10y"]) / 100.0
            except Exception:
                pass
        return 0.04

    async def _fetch_equity_price_frame(
        self,
        tickers: list[str],
        *,
        window: str,
        fx_mode: str,
    ) -> tuple[pd.DataFrame, dict[str, dict[str, Any]], bool]:
        range_str = "max" if window == "MAX" else ("5y" if window == "5Y" else "3y")

        async def _fetch(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            chart = await self.market_data.fetch_chart(sym, range_str=range_str, interval="1d", ttl_seconds=300.0)
            return sym, chart

        fetched = await asyncio.gather(*[_fetch(t) for t in tickers])
        charts_by_sym: dict[str, dict[str, Any]] = {sym: ch for sym, ch in fetched if ch and ch.get("history")}
        if not charts_by_sym:
            raise HTTPException(status_code=404, detail="Unable to retrieve historical prices for the requested targets.")

        # Fetch FX series if fx_mode == "usd" and non-USD currencies exist
        fx_applied = False
        fx_series_map: dict[str, tuple[pd.Series, bool]] = {}
        if fx_mode == "usd":
            needed_ccy = {
                ch.get("currency", "USD")
                for ch in charts_by_sym.values()
                if ch.get("currency", "USD") != "USD" and ch.get("currency", "USD") in FX_PAIR_MAP
            }
            if needed_ccy:
                async def _fetch_fx(ccy: str):
                    pair_sym, direct = FX_PAIR_MAP[ccy]
                    ch = await self.market_data.fetch_chart(pair_sym, range_str=range_str, interval="1d", ttl_seconds=600.0)
                    return ccy, ch, direct

                fx_res = await asyncio.gather(*[_fetch_fx(c) for c in needed_ccy])
                for ccy, ch, direct in fx_res:
                    if ch and ch.get("history"):
                        s = pd.Series(
                            [b["close"] for b in ch["history"]],
                            index=[b["date"] for b in ch["history"]],
                            dtype=float,
                        )
                        s = s[~s.index.duplicated(keep="last")]
                        fx_series_map[ccy] = (s, direct)

        series_map: dict[str, pd.Series] = {}
        for sym, ch in charts_by_sym.items():
            dates = [b["date"] for b in ch["history"]]
            closes = [b.get("adj_close") or b["close"] for b in ch["history"]]
            s = pd.Series(closes, index=dates, dtype=float)
            s = s[~s.index.duplicated(keep="last")]
            ccy = ch.get("currency", "USD")
            if fx_mode == "usd" and ccy in fx_series_map:
                fx_s, direct = fx_series_map[ccy]
                aligned_fx = fx_s.reindex(s.index).ffill().bfill()
                if aligned_fx.notna().any():
                    s = (s * aligned_fx) if direct else (s / aligned_fx.replace(0, np.nan))
                    fx_applied = True
            series_map[sym] = s

        price_frame = pd.DataFrame(series_map).sort_index().ffill(limit=2)
        return price_frame, charts_by_sym, fx_applied

    def _build_leg_stats(
        self,
        spec: dict[str, Any],
        price_frame: pd.DataFrame,
        charts_by_sym: dict[str, dict[str, Any]],
        window_df: pd.DataFrame,
        rebalance: str,
    ) -> tuple[pd.Series, pd.Series, list[dict[str, Any]], list[str], list[str], str]:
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

        win_val = simulate_basket_series(w_sub, norm_w, rebalance=rebalance, initial_capital=10_000.0)
        f_sub = price_frame[available].dropna()
        full_val = simulate_basket_series(f_sub, norm_w, rebalance=rebalance, initial_capital=10_000.0)

        constituents: list[dict[str, Any]] = []
        currencies: list[str] = []
        sources = set()
        for t in available:
            chart = charts_by_sym[t]
            sources.add(str(chart.get("source") or ""))
            curr = chart.get("currency") or "USD"
            if curr not in currencies:
                currencies.append(curr)
            start_px = float(w_sub[t].iloc[0])
            end_px = float(w_sub[t].iloc[-1])
            ret_pct = ((end_px / start_px) - 1.0) * 100.0
            alloc = 10_000.0 * norm_w[t]
            end_val = alloc * (end_px / start_px)
            constituents.append(
                {
                    "symbol": t,
                    "name": chart.get("name") or t,
                    "currency": curr,
                    "currency_symbol": chart.get("currency_symbol") or "$",
                    "price": chart.get("price"),
                    "change_1d_pct": chart.get("change_pct"),
                    "window_return_pct": round(ret_pct, 2),
                    "ending_value": round(end_val, 2),
                    "dollar_contribution": round(end_val - alloc, 2),
                    "weight_start_pct": round(norm_w[t] * 100.0, 1),
                }
            )
        constituents.sort(key=lambda x: x["window_return_pct"], reverse=True)
        return_basis = "total_return" if all("yahoo" in s or "fake" in s for s in sources if s) else "price_only"
        return full_val, win_val, constituents, currencies, missing, return_basis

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

        left_sym = spec_a["tickers"][0] if spec_a["kind"] == "ticker" else (spec_a["tickers"][0] if spec_a["tickers"] else None)
        right_sym = spec_b["tickers"][0] if spec_b["kind"] == "ticker" else (spec_b["tickers"][0] if spec_b["tickers"] else None)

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
        # Cap event pins to keep chart clean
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
    ) -> dict[str, Any]:
        unique_tickers = list(dict.fromkeys(spec_a["tickers"] + spec_b["tickers"]))
        (price_frame, charts_by_sym, fx_applied), rf_rate = await asyncio.gather(
            self._fetch_equity_price_frame(unique_tickers, window=window, fx_mode=fx_mode),
            self._fetch_risk_free_rate(),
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
        window_df = aligned_all if window == "MAX" else aligned_all.tail(sessions + 1)

        full_a, win_a, const_a, curr_a, missing_a, basis_a = self._build_leg_stats(
            spec_a, price_frame, charts_by_sym, window_df, rebalance
        )
        full_b, win_b, const_b, curr_b, missing_b, basis_b = self._build_leg_stats(
            spec_b, price_frame, charts_by_sym, window_df, rebalance
        )

        pair_win = pd.concat([win_a.rename("a"), win_b.rename("b")], axis=1).dropna()
        a_10k = (pair_win["a"] / float(pair_win["a"].iloc[0])) * 10_000.0
        b_10k = (pair_win["b"] / float(pair_win["b"].iloc[0])) * 10_000.0
        a_ret = ((a_10k / 10_000.0) - 1.0) * 100.0
        b_ret = ((b_10k / 10_000.0) - 1.0) * 100.0
        spread = a_ret - b_ret
        rel_ratio = (a_10k / b_10k) * 100.0
        a_dd = ((a_10k / a_10k.cummax()) - 1.0) * 100.0
        b_dd = ((b_10k / b_10k.cummax()) - 1.0) * 100.0

        a_daily = a_10k.pct_change().dropna()
        b_daily = b_10k.pct_change().dropna()
        rolling_corr = _compute_rolling_corr_60d(a_daily, b_daily)

        chart_series = [
            {
                "date": str(dt),
                "a_growth_10k": round(float(a_10k.loc[dt]), 2),
                "b_growth_10k": round(float(b_10k.loc[dt]), 2),
                "a_return_pct": round(float(a_ret.loc[dt]), 2),
                "b_return_pct": round(float(b_ret.loc[dt]), 2),
                "spread_pct": round(float(spread.loc[dt]), 2),
                "relative_ratio": round(float(rel_ratio.loc[dt]), 2),
                "a_drawdown_pct": round(float(a_dd.loc[dt]), 2),
                "b_drawdown_pct": round(float(b_dd.loc[dt]), 2),
                "rolling_corr_60d": rolling_corr.get(str(dt)),
            }
            for dt in pair_win.index
        ]

        pair_full = pd.concat([full_a.rename("a"), full_b.rename("b")], axis=1).dropna()
        horizons = []
        for label, lookback in HORIZON_LOOKBACKS:
            ra = _series_return_for_horizon(pair_full["a"], label, lookback)
            rb = _series_return_for_horizon(pair_full["b"], label, lookback)
            diff = round(ra - rb, 2) if (ra is not None and rb is not None) else None
            horizons.append({"horizon": label, "a_return_pct": ra, "b_return_pct": rb, "diff_pct": diff})

        risk_a = compute_risk_metrics(a_10k, bench_returns=b_daily, risk_free_annual=rf_rate)
        risk_b = compute_risk_metrics(b_10k, bench_returns=a_daily, risk_free_annual=rf_rate)
        pearson = _pearson_corr(a_daily, b_daily)
        spearman = _spearman_corr(a_daily, b_daily)
        stress = _compute_big_move_stress(a_daily, b_daily, top_n=5)

        all_currencies = list(dict.fromkeys(curr_a + curr_b))
        mixed_currency = len(all_currencies) > 1
        mixed_disclosure: Optional[str] = None
        if mixed_currency:
            if fx_mode == "usd" and fx_applied:
                mixed_disclosure = (
                    f"USD FX-Adjusted ({', '.join(all_currencies)} → USD): non-USD constituents are converted to USD "
                    "using daily spot FX series (cross-exchange dates aligned via ffill limit=2)."
                )
            else:
                mixed_disclosure = (
                    f"Mixed-currency comparison ({', '.join(all_currencies)}): returns and $10,000 growth are computed "
                    "in each security's local listing currency without FX conversion (toggle 'USD FX' to convert to USD)."
                )

        if spec_a["kind"] == "ticker" and spec_a["id"] in charts_by_sym:
            spec_a["full_name"] = charts_by_sym[spec_a["id"]].get("name") or spec_a["id"]
        if spec_b["kind"] == "ticker" and spec_b["id"] in charts_by_sym:
            spec_b["full_name"] = charts_by_sym[spec_b["id"]].get("name") or spec_b["id"]

        valid_dates = {row["date"] for row in chart_series}
        events, side_ctx = await self._collect_side_context(
            spec_a, spec_b, chart_series[0]["date"], chart_series[-1]["date"], valid_dates
        )

        verdict = self._build_verdict(spec_a["label"], spec_b["label"], window, risk_a, risk_b, pearson, spearman, stress)

        return {
            "chart_mode": "standard",
            "window": window,
            "rebalance": rebalance,
            "fx_mode": "usd" if (fx_mode == "usd" and fx_applied) else "local",
            "risk_free_rate_pct": round(rf_rate * 100.0, 2),
            "start_date": chart_series[0]["date"],
            "end_date": chart_series[-1]["date"],
            "as_of": chart_series[-1]["date"],
            "sessions": len(chart_series),
            "left": {
                **spec_a,
                "currencies": curr_a,
                "missing_tickers": missing_a,
                "return_basis": basis_a,
                "ending_value_10k": chart_series[-1]["a_growth_10k"],
                "risk": risk_a,
                "constituents": const_a if spec_a["kind"] != "ticker" else [],
            },
            "right": {
                **spec_b,
                "currencies": curr_b,
                "missing_tickers": missing_b,
                "return_basis": basis_b,
                "ending_value_10k": chart_series[-1]["b_growth_10k"],
                "risk": risk_b,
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
    ) -> dict[str, Any]:
        """Dual-axis macro overlay when either Leg A or Leg B is a FRED:* series."""
        if self.fred is None:
            raise HTTPException(status_code=503, detail="FRED macro provider is not initialized.")

        fred_on_left = spec_a["kind"] == "fred"
        fred_spec = spec_a if fred_on_left else spec_b
        other_spec = spec_b if fred_on_left else spec_a

        fred_data = await self.fred.fetch_series(fred_spec["id"], window=window, units="auto")
        if not fred_data.get("configured"):
            raise HTTPException(
                status_code=400,
                detail="FRED_API_KEY is not configured on this server; set FRED_API_KEY to compare against FRED:* macro series.",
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
            level_corr = _pearson_corr(df["a"], df["b"])
            chg_corr = _pearson_corr(df["a"].diff().dropna(), df["b"].diff().dropna())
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
                "fx_mode": "local",
                "start_date": series[0]["date"],
                "end_date": series[-1]["date"],
                "as_of": series[-1]["date"],
                "sessions": len(series),
                "left": {**spec_a, "unit": fred_data.get("display_unit", ""), "latest": series[-1]["a_value"], "currencies": [], "missing_tickers": [], "return_basis": "macro_series", "ending_value_10k": series[-1]["a_value"], "risk": {}, "constituents": []},
                "right": {**spec_b, "unit": other_fred.get("display_unit", ""), "latest": series[-1]["b_value"], "currencies": [], "missing_tickers": [], "return_basis": "macro_series", "ending_value_10k": series[-1]["b_value"], "risk": {}, "constituents": []},
                "mixed_currency": False,
                "mixed_currency_disclosure": None,
                "currencies": [],
                "correlation": {"pearson": level_corr, "spearman": chg_corr},
                "verdict": f"Dual-axis macro overlay over {window}: {spec_a['label']} ({series[-1]['a_value']}) vs. {spec_b['label']} ({series[-1]['b_value']}); level correlation {level_corr if level_corr is not None else '—'}, change correlation {chg_corr if chg_corr is not None else '—'}.",
                "horizons": [],
                "big_move_stress": {"sample_size": 0, "on_a_biggest_up_days": None, "on_a_biggest_down_days": None},
                "macro_regime": None,
                "events": [],
                "side_context": {"left_news": [], "right_news": [], "left_filings": [], "right_filings": []},
                "series": series,
            }

        # Case 2: Equity/Theme/Basket vs FRED:* macro series
        (price_frame, charts_by_sym, _), rf_rate = await asyncio.gather(
            self._fetch_equity_price_frame(other_spec["tickers"], window=window, fx_mode=fx_mode),
            self._fetch_risk_free_rate(),
        )
        sessions = WINDOW_SESSIONS[window]
        avail = [t for t in other_spec["tickers"] if t in price_frame.columns]
        aligned_eq = price_frame[avail].dropna()
        window_df = aligned_eq if window == "MAX" else aligned_eq.tail(sessions + 1)

        _, eq_win, const_eq, curr_eq, missing_eq, basis_eq = self._build_leg_stats(
            other_spec, price_frame, charts_by_sym, window_df, rebalance
        )
        eq_10k = (eq_win / float(eq_win.iloc[0])) * 10_000.0
        eq_ret = ((eq_10k / 10_000.0) - 1.0) * 100.0
        eq_dd = ((eq_10k / eq_10k.cummax()) - 1.0) * 100.0

        # Align FRED series onto equity trading dates using forward-fill without distorting equity dates
        combined_idx = sorted(set(eq_10k.index) | set(fred_s.index))
        fred_ffill = fred_s.reindex(combined_idx).ffill().reindex(eq_10k.index).dropna()
        common_dates = eq_10k.index.intersection(fred_ffill.index)
        if len(common_dates) < 3:
            raise HTTPException(status_code=400, detail="Insufficient overlapping dates between equity and FRED macro series.")

        eq_10k = eq_10k.loc[common_dates]
        eq_ret = eq_ret.loc[common_dates]
        eq_dd = eq_dd.loc[common_dates]
        fred_aligned = fred_ffill.loc[common_dates]

        level_corr = _pearson_corr(eq_10k, fred_aligned)
        # Change-based regime correlation (weekly/monthly steps where FRED actually changes)
        fred_changes = fred_aligned.diff().dropna()
        non_zero_chg = fred_changes[fred_changes != 0]
        eq_pct_on_chg = eq_10k.pct_change().reindex(non_zero_chg.index).dropna()
        non_zero_chg = non_zero_chg.reindex(eq_pct_on_chg.index)
        change_corr = _spearman_corr(eq_pct_on_chg, non_zero_chg)

        rising_mask = non_zero_chg > 0
        falling_mask = non_zero_chg < 0
        avg_eq_when_fred_rises = (
            round(float(eq_pct_on_chg[rising_mask].mean()) * 100.0, 2) if int(rising_mask.sum()) >= 2 else None
        )
        avg_eq_when_fred_falls = (
            round(float(eq_pct_on_chg[falling_mask].mean()) * 100.0, 2) if int(falling_mask.sum()) >= 2 else None
        )

        eq_risk = compute_risk_metrics(eq_10k, risk_free_annual=rf_rate)

        series = []
        for dt in common_dates:
            dt_s = str(dt)
            eq_val = round(float(eq_10k.loc[dt]), 2)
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

        eq_leg = {
            **other_spec,
            "currencies": curr_eq,
            "missing_tickers": missing_eq,
            "return_basis": basis_eq,
            "ending_value_10k": round(float(eq_10k.iloc[-1]), 2),
            "risk": eq_risk,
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
        }

        verdict = (
            f"Dual-axis macro overlay ({window}): {other_spec['label']} returned {eq_risk.get('total_return_pct', 0):+.2f}% "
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
            "fx_mode": "local",
            "risk_free_rate_pct": round(rf_rate * 100.0, 2),
            "start_date": series[0]["date"],
            "end_date": series[-1]["date"],
            "as_of": series[-1]["date"],
            "sessions": len(series),
            "left": left_leg,
            "right": right_leg,
            "mixed_currency": False,
            "mixed_currency_disclosure": None,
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
