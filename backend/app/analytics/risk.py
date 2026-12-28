"""Institutional risk, statistical, drawdown, and benchmark-relative analytics (zero scipy)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
import pandas as pd

# Minimum statistical sample sizes (returns) before reporting metrics as reliable
MIN_OBS_BASIC = 20        # annualized return/vol, Pearson/Spearman correlation
MIN_OBS_SHARPE = 60       # Sharpe, Sortino
MIN_OBS_BETA_ALPHA = 60   # OLS beta, regression alpha, tracking error, IR, up/down capture
MIN_OBS_VAR = 60          # Historical VaR(95%), Expected Shortfall / CVaR(95%)


def _clean_float(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None or not math.isfinite(float(val)):
        return None
    return round(float(val), digits)


def pearson_corr(x: pd.Series, y: pd.Series, *, min_obs: int = MIN_OBS_BASIC) -> Optional[float]:
    aligned = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
    if len(aligned) < min_obs:
        return None
    arr_x = aligned["x"].to_numpy(dtype=float)
    arr_y = aligned["y"].to_numpy(dtype=float)
    if np.std(arr_x) == 0 or np.std(arr_y) == 0:
        return None
    val = float(np.corrcoef(arr_x, arr_y)[0, 1])
    return _clean_float(val, 3)


def spearman_corr(x: pd.Series, y: pd.Series, *, min_obs: int = MIN_OBS_BASIC) -> Optional[float]:
    """Spearman rank correlation computed strictly with pandas rank + numpy corrcoef (zero scipy)."""
    aligned = pd.concat([x.rename("x"), y.rename("y")], axis=1).dropna()
    if len(aligned) < min_obs:
        return None
    rx = aligned["x"].rank(method="average").to_numpy(dtype=float)
    ry = aligned["y"].rank(method="average").to_numpy(dtype=float)
    if np.std(rx) == 0 or np.std(ry) == 0:
        return None
    val = float(np.corrcoef(rx, ry)[0, 1])
    return _clean_float(val, 3)


def compute_drawdown_recovery(values: pd.Series) -> tuple[Optional[float], int | str | None, Optional[str], Optional[str], Optional[str]]:
    """Compute Max Drawdown %, recovery trading days (or 'Unrecovered'), and peak/trough/recovery dates."""
    clean = values.dropna()
    if len(clean) < 2:
        return None, None, None, None, None
    cum_max = clean.cummax()
    dd = (clean / cum_max) - 1.0
    trough_pos = int(np.argmin(dd.to_numpy(dtype=float)))
    max_dd_pct = round(float(dd.iloc[trough_pos]) * 100.0, 2)
    trough_date = str(clean.index[trough_pos])

    peak_val = float(cum_max.iloc[trough_pos])
    peak_candidates = clean.iloc[: trough_pos + 1]
    peak_match = peak_candidates[peak_candidates >= peak_val * 0.999999]
    peak_date = str(peak_match.index[0]) if len(peak_match) > 0 else str(clean.index[0])

    if max_dd_pct >= -0.01:
        return max_dd_pct, 0, peak_date, trough_date, trough_date

    after_trough = clean.iloc[trough_pos + 1 :]
    recovered = after_trough[after_trough >= peak_val * 0.9999]
    if len(recovered) > 0:
        rec_date = str(recovered.index[0])
        rec_pos = int(clean.index.get_loc(recovered.index[0]))
        return max_dd_pct, max(1, rec_pos - trough_pos), peak_date, trough_date, rec_date
    return max_dd_pct, "Unrecovered", peak_date, trough_date, None


def compute_rolling_correlation(
    a_daily: pd.Series,
    b_daily: pd.Series,
    *,
    window: int = 60,
    min_obs: int = 20,
) -> tuple[dict[str, Optional[float]], int]:
    """Compute rolling Pearson correlation returning (date->corr map, actual window used)."""
    aligned = pd.concat([a_daily.rename("a"), b_daily.rename("b")], axis=1).dropna()
    if len(aligned) < min_obs:
        return {}, 0
    actual_win = min(window, len(aligned)) if len(aligned) >= window else max(min_obs, len(aligned) // 2)
    rolling = aligned["a"].rolling(actual_win).corr(aligned["b"])
    out: dict[str, Optional[float]] = {}
    for dt, val in rolling.items():
        if pd.isna(val) or not math.isfinite(float(val)):
            out[str(dt)] = None
        else:
            out[str(dt)] = round(float(val), 3)
    return out, actual_win


@dataclass
class RiskMetrics:
    """Comprehensive risk and benchmark-relative statistical metrics."""

    observations: int
    total_return_pct: Optional[float] = None
    annualized_return_pct: Optional[float] = None
    annualized_vol_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    max_drawdown_recovery_days: int | str | None = None
    max_drawdown_peak_date: Optional[str] = None
    max_drawdown_trough_date: Optional[str] = None
    max_drawdown_recovery_date: Optional[str] = None
    return_vol_ratio: Optional[float] = None
    best_day_pct: Optional[float] = None
    worst_day_pct: Optional[float] = None
    excess_return_pct: Optional[float] = None
    beta_vs_other: Optional[float] = None
    alpha_annualized_pct: Optional[float] = None
    tracking_error_pct: Optional[float] = None
    information_ratio: Optional[float] = None
    up_capture_pct: Optional[float] = None
    down_capture_pct: Optional[float] = None
    var_95_daily_pct: Optional[float] = None
    expected_shortfall_95_pct: Optional[float] = None
    rf_annual_pct: Optional[float] = None
    rf_source: str = "unavailable"
    insufficient_sample_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "observations": self.observations,
            "total_return_pct": self.total_return_pct,
            "annualized_return_pct": self.annualized_return_pct,
            "annualized_vol_pct": self.annualized_vol_pct,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "max_drawdown_pct": self.max_drawdown_pct,
            "max_drawdown_recovery_days": self.max_drawdown_recovery_days,
            "max_drawdown_peak_date": self.max_drawdown_peak_date,
            "max_drawdown_trough_date": self.max_drawdown_trough_date,
            "max_drawdown_recovery_date": self.max_drawdown_recovery_date,
            "return_vol_ratio": self.return_vol_ratio,
            "best_day_pct": self.best_day_pct,
            "worst_day_pct": self.worst_day_pct,
            "excess_return_pct": self.excess_return_pct,
            "beta_vs_other": self.beta_vs_other,
            "alpha_annualized_pct": self.alpha_annualized_pct,
            "tracking_error_pct": self.tracking_error_pct,
            "information_ratio": self.information_ratio,
            "up_capture_pct": self.up_capture_pct,
            "down_capture_pct": self.down_capture_pct,
            "var_95_daily_pct": self.var_95_daily_pct,
            "expected_shortfall_95_pct": self.expected_shortfall_95_pct,
            "rf_annual_pct": self.rf_annual_pct,
            "rf_source": self.rf_source,
            "insufficient_sample_reasons": self.insufficient_sample_reasons,
        }


def compute_risk_metrics(
    values: pd.Series,
    *,
    benchmark_returns: Optional[pd.Series] = None,
    rf_series: Optional[pd.Series] = None,
    rf_override_annual: Optional[float] = None,
    rf_source_label: str = "unavailable",
    allow_small_sample: bool = False,
) -> RiskMetrics:
    """Compute institutional risk & regression-based attribution metrics.

    - Enforces minimum sample sizes unless `allow_small_sample=True`.
    - Keeps simple `excess_return_pct` strictly separate from OLS `alpha_annualized_pct`.
    - Never silently assumes a hardcoded risk-free rate.
    """
    clean_vals = values.dropna()
    rets = clean_vals.pct_change().dropna()
    n_obs = len(rets)
    reasons: list[str] = []

    if n_obs < 2:
        return RiskMetrics(
            observations=n_obs,
            rf_source=rf_source_label,
            insufficient_sample_reasons=["Need at least 2 return observations."],
        )

    total_ret_pct = ((float(clean_vals.iloc[-1]) / float(clean_vals.iloc[0])) - 1.0) * 100.0
    max_dd_pct, rec_days, pk_dt, tr_dt, rec_dt = compute_drawdown_recovery(clean_vals)
    best_day_pct = float(rets.max()) * 100.0
    worst_day_pct = float(rets.min()) * 100.0

    # Resolve risk-free rate (causal series preferred, then explicit override, else unavailable)
    rf_daily: Optional[pd.Series] = None
    rf_annual: Optional[float] = None
    resolved_rf_source = rf_source_label

    if rf_series is not None and len(rf_series.dropna()) > 0:
        rf_clean = rf_series.dropna().sort_index()
        rf_clean = rf_clean[~rf_clean.index.duplicated(keep="last")]
        comb = sorted(set(rets.index) | set(rf_clean.index))
        rf_ann_aligned = rf_clean.reindex(comb).ffill(limit=5).reindex(rets.index)
        if rf_ann_aligned.notna().any():
            rf_daily = rf_ann_aligned / 252.0
            rf_annual = float(rf_ann_aligned.dropna().mean())
            if resolved_rf_source == "unavailable":
                resolved_rf_source = "treasury_3m_series"

    if rf_annual is None and rf_override_annual is not None and math.isfinite(rf_override_annual):
        rf_annual = float(rf_override_annual)
        rf_daily = pd.Series(rf_annual / 252.0, index=rets.index, dtype=float)
        if resolved_rf_source == "unavailable":
            resolved_rf_source = "user_override"

    basic_ok = allow_small_sample or n_obs >= MIN_OBS_BASIC
    sharpe_ok = allow_small_sample or n_obs >= MIN_OBS_SHARPE
    var_ok = allow_small_sample or n_obs >= MIN_OBS_VAR

    ann_ret_dec: Optional[float] = None
    ann_vol_dec: Optional[float] = None
    ret_vol: Optional[float] = None

    if basic_ok:
        ann_ret_dec = (float(clean_vals.iloc[-1]) / float(clean_vals.iloc[0])) ** (252.0 / n_obs) - 1.0
        ann_vol_dec = float(rets.std(ddof=1)) * math.sqrt(252.0)
        if ann_vol_dec > 0:
            ret_vol = (ann_ret_dec * 100.0) / (ann_vol_dec * 100.0)
    else:
        reasons.append(f"Annualized return/vol need >= {MIN_OBS_BASIC} return obs (got {n_obs}).")

    sharpe: Optional[float] = None
    sortino: Optional[float] = None
    if sharpe_ok and ann_ret_dec is not None and ann_vol_dec is not None:
        if rf_annual is not None and rf_daily is not None:
            aligned_rf = pd.concat([rets.rename("r"), rf_daily.rename("rf")], axis=1).dropna()
            if len(aligned_rf) >= (2 if allow_small_sample else MIN_OBS_SHARPE):
                excess = aligned_rf["r"] - aligned_rf["rf"]
                ex_std = float(excess.std(ddof=1))
                if ex_std > 0:
                    sharpe = (float(excess.mean()) / ex_std) * math.sqrt(252.0)
                downside = np.minimum(excess.to_numpy(dtype=float), 0.0)
                down_dev = float(np.sqrt(np.mean(downside ** 2)))
                if down_dev > 0:
                    sortino = (float(excess.mean()) / down_dev) * math.sqrt(252.0)
        else:
            reasons.append("Risk-free rate unavailable; Sharpe/Sortino suppressed instead of assuming a hardcoded rate.")
    elif not sharpe_ok:
        reasons.append(f"Sharpe/Sortino need >= {MIN_OBS_SHARPE} return obs (got {n_obs}).")

    # Historical VaR(95%) & Expected Shortfall / CVaR(95%)
    var_95_pct: Optional[float] = None
    es_95_pct: Optional[float] = None
    if var_ok:
        arr = rets.to_numpy(dtype=float)
        q05 = float(np.percentile(arr, 5))
        var_95_pct = q05 * 100.0
        tail = arr[arr <= q05]
        if len(tail) > 0:
            es_95_pct = float(np.mean(tail)) * 100.0
    else:
        reasons.append(f"VaR/Expected Shortfall need >= {MIN_OBS_VAR} return obs (got {n_obs}).")

    # Benchmark-relative metrics
    excess_ret_pct: Optional[float] = None
    beta: Optional[float] = None
    alpha_pct: Optional[float] = None
    tracking_err_pct: Optional[float] = None
    info_ratio: Optional[float] = None
    up_capture: Optional[float] = None
    down_capture: Optional[float] = None

    if benchmark_returns is not None:
        aligned = pd.concat([rets.rename("a"), benchmark_returns.rename("b")], axis=1).dropna()
        n_b = len(aligned)
        if n_b >= 2:
            # Simple cumulative excess return (NOT regression alpha)
            a_cum = float((1.0 + aligned["a"]).prod()) - 1.0
            b_cum = float((1.0 + aligned["b"]).prod()) - 1.0
            excess_ret_pct = (a_cum - b_cum) * 100.0

        beta_ok = allow_small_sample or n_b >= MIN_OBS_BETA_ALPHA
        if beta_ok and n_b >= 5:
            a_arr = aligned["a"].to_numpy(dtype=float)
            b_arr = aligned["b"].to_numpy(dtype=float)
            diff_arr = a_arr - b_arr
            te_daily = float(np.std(diff_arr, ddof=1))
            if te_daily > 0:
                tracking_err_pct = te_daily * math.sqrt(252.0) * 100.0
                info_ratio = (float(np.mean(diff_arr)) / te_daily) * math.sqrt(252.0)

            # OLS Beta & Jensen's Alpha on excess returns when Rf is available
            if rf_daily is not None:
                rf_b = rf_daily.reindex(aligned.index).ffill(limit=5)
                valid_rf_mask = rf_b.notna()
                if int(valid_rf_mask.sum()) >= (5 if allow_small_sample else MIN_OBS_BETA_ALPHA):
                    a_ex = aligned.loc[valid_rf_mask, "a"].to_numpy(dtype=float) - rf_b.loc[valid_rf_mask].to_numpy(dtype=float)
                    b_ex = aligned.loc[valid_rf_mask, "b"].to_numpy(dtype=float) - rf_b.loc[valid_rf_mask].to_numpy(dtype=float)
                    var_b = float(np.var(b_ex, ddof=1))
                    if var_b > 0:
                        cov = float(np.cov(a_ex, b_ex, ddof=1)[0, 1])
                        beta_raw = cov / var_b
                        if math.isfinite(beta_raw):
                            beta = beta_raw
                            alpha_daily = float(np.mean(a_ex)) - beta_raw * float(np.mean(b_ex))
                            alpha_pct = alpha_daily * 252.0 * 100.0
            else:
                var_b = float(np.var(b_arr, ddof=1))
                if var_b > 0:
                    cov = float(np.cov(a_arr, b_arr, ddof=1)[0, 1])
                    beta_raw = cov / var_b
                    if math.isfinite(beta_raw):
                        beta = beta_raw

            up_mask = aligned["b"] > 0
            down_mask = aligned["b"] < 0
            if int(up_mask.sum()) >= 2:
                b_up_mean = float(aligned.loc[up_mask, "b"].mean())
                if b_up_mean > 0:
                    up_capture = (float(aligned.loc[up_mask, "a"].mean()) / b_up_mean) * 100.0
            if int(down_mask.sum()) >= 2:
                b_dn_mean = float(aligned.loc[down_mask, "b"].mean())
                if b_dn_mean < 0:
                    down_capture = (float(aligned.loc[down_mask, "a"].mean()) / b_dn_mean) * 100.0
        elif not beta_ok:
            reasons.append(f"Beta/Alpha/TE/IR/Capture need >= {MIN_OBS_BETA_ALPHA} aligned obs (got {n_b}).")

    return RiskMetrics(
        observations=n_obs,
        total_return_pct=_clean_float(total_ret_pct, 2),
        annualized_return_pct=_clean_float(ann_ret_dec * 100.0, 2) if ann_ret_dec is not None else None,
        annualized_vol_pct=_clean_float(ann_vol_dec * 100.0, 2) if ann_vol_dec is not None else None,
        sharpe_ratio=_clean_float(sharpe, 2),
        sortino_ratio=_clean_float(sortino, 2),
        max_drawdown_pct=max_dd_pct,
        max_drawdown_recovery_days=rec_days,
        max_drawdown_peak_date=pk_dt,
        max_drawdown_trough_date=tr_dt,
        max_drawdown_recovery_date=rec_dt,
        return_vol_ratio=_clean_float(ret_vol, 2),
        best_day_pct=_clean_float(best_day_pct, 2),
        worst_day_pct=_clean_float(worst_day_pct, 2),
        excess_return_pct=_clean_float(excess_ret_pct, 2),
        beta_vs_other=_clean_float(beta, 2),
        alpha_annualized_pct=_clean_float(alpha_pct, 2),
        tracking_error_pct=_clean_float(tracking_err_pct, 2),
        information_ratio=_clean_float(info_ratio, 2),
        up_capture_pct=_clean_float(up_capture, 1),
        down_capture_pct=_clean_float(down_capture, 1),
        var_95_daily_pct=_clean_float(var_95_pct, 2),
        expected_shortfall_95_pct=_clean_float(es_95_pct, 2),
        rf_annual_pct=_clean_float(rf_annual * 100.0, 2) if rf_annual is not None else None,
        rf_source=resolved_rf_source,
        insufficient_sample_reasons=reasons,
    )


def compute_big_move_stress(a_rets: pd.Series, b_rets: pd.Series, top_n: int = 5) -> dict[str, Any]:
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
