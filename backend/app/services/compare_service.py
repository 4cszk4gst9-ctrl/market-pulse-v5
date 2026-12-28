"""Compare & Baskets service: head-to-head tickers, 6 themes, custom equal-weight baskets, Big-Move Stress, no scipy."""

from __future__ import annotations

import asyncio
import math
from typing import Any, Optional

import numpy as np
import pandas as pd
from fastapi import HTTPException

from ..providers.market_data import MarketDataProvider
from ..security import parse_target_spec

WINDOW_SESSIONS: dict[str, int] = {
    "1M": 21,
    "3M": 63,
    "6M": 126,
    "1Y": 252,
    "3Y": 756,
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


def _risk_metrics(values: pd.Series, bench_returns: Optional[pd.Series] = None) -> dict[str, Optional[float]]:
    rets = values.pct_change().dropna()
    if len(rets) < 2:
        return {
            "total_return_pct": None,
            "annualized_vol_pct": None,
            "max_drawdown_pct": None,
            "return_vol_ratio": None,
            "best_day_pct": None,
            "worst_day_pct": None,
            "beta_vs_other": None,
        }
    total_ret = ((float(values.iloc[-1]) / float(values.iloc[0])) - 1.0) * 100.0
    ann_vol = float(rets.std(ddof=1)) * math.sqrt(252.0) * 100.0
    cum_max = values.cummax()
    drawdowns = (values / cum_max) - 1.0
    max_dd = float(drawdowns.min()) * 100.0
    ann_ret = ((float(values.iloc[-1]) / float(values.iloc[0])) ** (252.0 / max(1, len(rets))) - 1.0) * 100.0
    ret_vol = (ann_ret / ann_vol) if ann_vol > 0 else None

    beta: Optional[float] = None
    if bench_returns is not None:
        aligned = pd.concat([rets.rename("a"), bench_returns.rename("b")], axis=1).dropna()
        if len(aligned) >= 5:
            var_b = float(np.var(aligned["b"].to_numpy(dtype=float), ddof=1))
            if var_b > 0:
                cov = float(np.cov(aligned["a"].to_numpy(dtype=float), aligned["b"].to_numpy(dtype=float), ddof=1)[0, 1])
                if not math.isnan(cov):
                    beta = round(cov / var_b, 2)

    return {
        "total_return_pct": round(total_ret, 2),
        "annualized_vol_pct": round(ann_vol, 2) if not math.isnan(ann_vol) else None,
        "max_drawdown_pct": round(max_dd, 2) if not math.isnan(max_dd) else None,
        "return_vol_ratio": round(ret_vol, 2) if (ret_vol is not None and not math.isnan(ret_vol)) else None,
        "best_day_pct": round(float(rets.max()) * 100.0, 2),
        "worst_day_pct": round(float(rets.min()) * 100.0, 2),
        "beta_vs_other": beta,
    }


def _compute_big_move_stress(a_rets: pd.Series, b_rets: pd.Series, top_n: int = 5) -> dict[str, Any]:
    """Measure how Leg B performed on Leg A's biggest up days and biggest down days."""
    df = pd.concat([a_rets.rename("a"), b_rets.rename("b")], axis=1).dropna()
    if len(df) < 4:
        return {
            "sample_size": 0,
            "on_a_biggest_up_days": None,
            "on_a_biggest_down_days": None,
        }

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
        # Allow 1Y if at least 230 sessions, 3Y if at least 650 sessions
        min_req = {252: 230, 756: 650}.get(lookback)
        if min_req and len(series) >= min_req:
            base = float(series.iloc[0])
            return round(((latest / base) - 1.0) * 100.0, 2) if base > 0 else None
        return None
    base = float(series.iloc[-1 - lookback])
    if base <= 0:
        return None
    return round(((latest / base) - 1.0) * 100.0, 2)


def _build_equal_weight_leg(
    spec: dict[str, Any],
    price_frame: pd.DataFrame,
    charts_by_sym: dict[str, dict[str, Any]],
    window_df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, list[dict[str, Any]], list[str], list[str]]:
    """Construct equal-weight buy-and-hold ($10,000 start) series across full history and selected window."""
    available = [t for t in spec["tickers"] if t in price_frame.columns and price_frame[t].dropna().shape[0] >= 2]
    missing = [t for t in spec["tickers"] if t not in available]
    if not available:
        raise HTTPException(
            status_code=404,
            detail=f"No price history found for {spec['id']} ({', '.join(spec['tickers'])}).",
        )

    # Align window subset for $10,000 equal-weight buy-and-hold
    w_sub = window_df[available].dropna()
    if len(w_sub) < 2:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient overlapping trading history for {spec['id']}.",
        )

    per_slot = 10_000.0 / len(available)
    shares_w = {t: per_slot / float(w_sub[t].iloc[0]) for t in available}
    window_val = sum(w_sub[t] * shares_w[t] for t in available)

    # Full history equal-weight buy-and-hold for multi-horizon table
    f_sub = price_frame[available].dropna()
    shares_f = {t: per_slot / float(f_sub[t].iloc[0]) for t in available}
    full_val = sum(f_sub[t] * shares_f[t] for t in available)

    # Ranked constituent breakdown over the selected window
    constituents: list[dict[str, Any]] = []
    currencies: list[str] = []
    for t in available:
        chart = charts_by_sym[t]
        curr = chart.get("currency") or "USD"
        if curr not in currencies:
            currencies.append(curr)
        start_px = float(w_sub[t].iloc[0])
        end_px = float(w_sub[t].iloc[-1])
        ret_pct = ((end_px / start_px) - 1.0) * 100.0
        end_val = shares_w[t] * end_px
        dollar_pnl = end_val - per_slot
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
                "dollar_contribution": round(dollar_pnl, 2),
                "weight_start_pct": round(100.0 / len(available), 1),
            }
        )

    constituents.sort(key=lambda x: x["window_return_pct"], reverse=True)
    return full_val, window_val, constituents, currencies, missing


def _build_verdict(
    a_label: str,
    b_label: str,
    window: str,
    risk_a: dict[str, Optional[float]],
    risk_b: dict[str, Optional[float]],
    pearson: Optional[float],
    spearman: Optional[float],
    stress: dict[str, Any],
) -> str:
    ret_a = risk_a.get("total_return_pct")
    ret_b = risk_b.get("total_return_pct")
    dd_a = risk_a.get("max_drawdown_pct")
    dd_b = risk_b.get("max_drawdown_pct")
    vol_a = risk_a.get("annualized_vol_pct")
    vol_b = risk_b.get("annualized_vol_pct")

    parts: list[str] = []
    if ret_a is not None and ret_b is not None:
        diff = round(ret_a - ret_b, 2)
        if abs(diff) < 0.5:
            parts.append(
                f"Over {window}, {a_label} ({ret_a:+.2f}%) and {b_label} ({ret_b:+.2f}%) finished nearly neck-and-neck ({diff:+.2f}% spread)."
            )
        elif diff > 0:
            parts.append(
                f"Over {window}, {a_label} ({ret_a:+.2f}%) outperformed {b_label} ({ret_b:+.2f}%) by {diff:+.2f} percentage points."
            )
        else:
            parts.append(
                f"Over {window}, {b_label} ({ret_b:+.2f}%) outperformed {a_label} ({ret_a:+.2f}%) by {abs(diff):.2f} percentage points."
            )

    if dd_a is not None and dd_b is not None and vol_a is not None and vol_b is not None:
        smoother = a_label if abs(dd_a) < abs(dd_b) else b_label
        parts.append(
            f"Risk profile: {a_label} saw {vol_a:.1f}% annualized vol / {dd_a:.1f}% max drawdown vs. "
            f"{b_label} at {vol_b:.1f}% vol / {dd_b:.1f}% max drawdown ({smoother} had the shallower peak-to-trough drop)."
        )

    if spearman is not None or pearson is not None:
        corr_val = spearman if spearman is not None else pearson
        assert corr_val is not None
        if corr_val >= 0.7:
            relation = "tightly co-moved"
        elif corr_val >= 0.35:
            relation = "moderately tracked together"
        elif corr_val <= -0.25:
            relation = "moved inversely"
        else:
            relation = "showed low daily co-movement"
        parts.append(
            f"Daily returns {relation} (Pearson {pearson if pearson is not None else '—'}, Spearman {spearman if spearman is not None else '—'})."
        )

    down = stress.get("on_a_biggest_down_days")
    if down and down.get("avg_a_return_pct") is not None and down.get("avg_b_return_pct") is not None:
        parts.append(
            f"On {a_label}'s {down['count']} worst days (avg {down['avg_a_return_pct']:+.2f}%), "
            f"{b_label} averaged {down['avg_b_return_pct']:+.2f}%."
        )

    return " ".join(parts)


class CompareService:
    """Head-to-head equity, theme, and custom equal-weight basket comparison engine."""

    def __init__(self, market_data: MarketDataProvider) -> None:
        self.market_data = market_data

    async def compare(self, left_raw: str, right_raw: str, window: str = "1Y") -> dict[str, Any]:
        win = window.strip().upper()
        if win not in WINDOW_SESSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid window '{window}'. Allowed: {', '.join(WINDOW_SESSIONS.keys())}",
            )

        spec_a = parse_target_spec(left_raw)
        spec_b = parse_target_spec(right_raw)

        unique_tickers = list(dict.fromkeys(spec_a["tickers"] + spec_b["tickers"]))

        async def _fetch(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            chart = await self.market_data.fetch_chart(sym, range_str="3y", interval="1d", ttl_seconds=300.0)
            return sym, chart

        fetched = await asyncio.gather(*[_fetch(t) for t in unique_tickers])
        charts_by_sym: dict[str, dict[str, Any]] = {sym: ch for sym, ch in fetched if ch and ch.get("history")}

        # Build aligned DataFrame across global exchanges with ffill(limit=2)
        series_map: dict[str, pd.Series] = {}
        for sym, ch in charts_by_sym.items():
            dates = [b["date"] for b in ch["history"]]
            closes = [b.get("adj_close") or b["close"] for b in ch["history"]]
            s = pd.Series(closes, index=dates, dtype=float)
            s = s[~s.index.duplicated(keep="last")]
            series_map[sym] = s

        if not series_map:
            raise HTTPException(status_code=404, detail="Unable to retrieve historical prices for the requested targets.")

        price_frame = pd.DataFrame(series_map).sort_index()
        # Cross-exchange alignment: forward-fill up to 2 trading days for international holiday mismatches
        price_frame = price_frame.ffill(limit=2)

        # Determine overlapping dates between available Leg A and Leg B tickers
        avail_a = [t for t in spec_a["tickers"] if t in price_frame.columns]
        avail_b = [t for t in spec_b["tickers"] if t in price_frame.columns]
        if not avail_a:
            raise HTTPException(status_code=404, detail=f"No price data available for '{spec_a['id']}'.")
        if not avail_b:
            raise HTTPException(status_code=404, detail=f"No price data available for '{spec_b['id']}'.")

        common_cols = list(dict.fromkeys(avail_a + avail_b))
        aligned_all = price_frame[common_cols].dropna()
        if len(aligned_all) < 3:
            raise HTTPException(
                status_code=400,
                detail="Insufficient overlapping trading sessions between the two targets.",
            )

        sessions = WINDOW_SESSIONS[win]
        window_df = aligned_all.tail(sessions + 1)

        full_a, win_a, const_a, curr_a, missing_a = _build_equal_weight_leg(spec_a, price_frame, charts_by_sym, window_df)
        full_b, win_b, const_b, curr_b, missing_b = _build_equal_weight_leg(spec_b, price_frame, charts_by_sym, window_df)

        # Align both window series on exact same index
        pair_win = pd.concat([win_a.rename("a"), win_b.rename("b")], axis=1).dropna()
        # Rebase cleanly to exact $10,000 on first aligned date
        a_10k = (pair_win["a"] / float(pair_win["a"].iloc[0])) * 10_000.0
        b_10k = (pair_win["b"] / float(pair_win["b"].iloc[0])) * 10_000.0
        a_ret = ((a_10k / 10_000.0) - 1.0) * 100.0
        b_ret = ((b_10k / 10_000.0) - 1.0) * 100.0
        spread = a_ret - b_ret
        rel_ratio = (a_10k / b_10k) * 100.0

        chart_series = [
            {
                "date": str(dt),
                "a_growth_10k": round(float(a_10k.loc[dt]), 2),
                "b_growth_10k": round(float(b_10k.loc[dt]), 2),
                "a_return_pct": round(float(a_ret.loc[dt]), 2),
                "b_return_pct": round(float(b_ret.loc[dt]), 2),
                "spread_pct": round(float(spread.loc[dt]), 2),
                "relative_ratio": round(float(rel_ratio.loc[dt]), 2),
            }
            for dt in pair_win.index
        ]

        # Multi-horizon difference table
        pair_full = pd.concat([full_a.rename("a"), full_b.rename("b")], axis=1).dropna()
        horizons: list[dict[str, Any]] = []
        for label, lookback in HORIZON_LOOKBACKS:
            ra = _series_return_for_horizon(pair_full["a"], label, lookback)
            rb = _series_return_for_horizon(pair_full["b"], label, lookback)
            diff = round(ra - rb, 2) if (ra is not None and rb is not None) else None
            horizons.append(
                {
                    "horizon": label,
                    "a_return_pct": ra,
                    "b_return_pct": rb,
                    "diff_pct": diff,
                }
            )

        a_daily = a_10k.pct_change().dropna()
        b_daily = b_10k.pct_change().dropna()
        risk_a = _risk_metrics(a_10k, bench_returns=b_daily)
        risk_b = _risk_metrics(b_10k, bench_returns=a_daily)
        pearson = _pearson_corr(a_daily, b_daily)
        spearman = _spearman_corr(a_daily, b_daily)
        stress = _compute_big_move_stress(a_daily, b_daily, top_n=5)

        # Mixed-currency detection & disclosure
        all_currencies = list(dict.fromkeys(curr_a + curr_b))
        mixed_currency = len(all_currencies) > 1
        mixed_disclosure: Optional[str] = None
        if mixed_currency:
            mixed_disclosure = (
                f"Mixed-currency comparison ({', '.join(all_currencies)}): returns and $10,000 equal-weight growth "
                "are computed in each security's local listing currency without FX conversion (cross-exchange dates aligned via ffill limit=2)."
            )

        # Friendly labels for single tickers
        if spec_a["kind"] == "ticker" and spec_a["id"] in charts_by_sym:
            spec_a["full_name"] = charts_by_sym[spec_a["id"]].get("name") or spec_a["id"]
        if spec_b["kind"] == "ticker" and spec_b["id"] in charts_by_sym:
            spec_b["full_name"] = charts_by_sym[spec_b["id"]].get("name") or spec_b["id"]

        verdict = _build_verdict(
            spec_a["label"],
            spec_b["label"],
            win,
            risk_a,
            risk_b,
            pearson,
            spearman,
            stress,
        )

        return {
            "window": win,
            "start_date": chart_series[0]["date"],
            "end_date": chart_series[-1]["date"],
            "sessions": len(chart_series),
            "left": {
                **spec_a,
                "currencies": curr_a,
                "missing_tickers": missing_a,
                "ending_value_10k": chart_series[-1]["a_growth_10k"],
                "risk": risk_a,
                "constituents": const_a if spec_a["kind"] != "ticker" else [],
            },
            "right": {
                **spec_b,
                "currencies": curr_b,
                "missing_tickers": missing_b,
                "ending_value_10k": chart_series[-1]["b_growth_10k"],
                "risk": risk_b,
                "constituents": const_b if spec_b["kind"] != "ticker" else [],
            },
            "mixed_currency": mixed_currency,
            "mixed_currency_disclosure": mixed_disclosure,
            "currencies": all_currencies,
            "correlation": {
                "pearson": pearson,
                "spearman": spearman,
            },
            "verdict": verdict,
            "horizons": horizons,
            "big_move_stress": stress,
            "series": chart_series,
        }
