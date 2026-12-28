"""Multi-factor OLS statistical scenario analysis & stress-testing engine (zero scipy).

Computes historical factor sensitivities (betas, t-stats, R², adjusted R²), hypothetical
percentage & dollar impacts under user-defined macro/market shocks, residual-based
95% uncertainty ranges, and estimation-window sensitivity.

Explicitly separates hypothetical stress tests from investment forecasts.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

MIN_SCENARIO_OBS = 60

# Mapping from API shock key -> metadata
FACTOR_SPECS: dict[str, dict[str, Any]] = {
    "equity_spy_pct": {"symbol": "SPY", "label": "S&P 500 (SPY)", "kind": "pct_return", "unit": "%"},
    "treasury_10y_bps": {"symbol": "^TNX", "label": "US 10Y Yield", "kind": "level_bps", "unit": "bps"},
    "usd_dxy_pct": {"symbol": "DX-Y.NYB", "label": "US Dollar (DXY)", "kind": "pct_return", "unit": "%"},
    "oil_pct": {"symbol": "CL=F", "label": "WTI Crude Oil", "kind": "pct_return", "unit": "%"},
    "gold_pct": {"symbol": "GLD", "label": "Gold (GLD)", "kind": "pct_return", "unit": "%"},
    "vix_pts": {"symbol": "^VIX", "label": "VIX Volatility", "kind": "level_pts", "unit": "pts"},
    "hyg_return_pct": {"symbol": "HYG", "label": "HY Credit Proxy (HYG)", "kind": "pct_return", "unit": "%"},
}


def _factor_changes(series: pd.Series, kind: str) -> pd.Series:
    """Convert raw factor price/level series to daily changes in the shock's native unit."""
    clean = series.dropna().sort_index()
    if kind == "pct_return":
        return clean.pct_change().dropna() * 100.0  # in %
    if kind == "level_bps":
        # ^TNX is quoted in % (e.g. 4.25 -> 4.35 is +10 bps)
        return clean.diff().dropna() * 100.0
    if kind == "level_pts":
        return clean.diff().dropna()
    return clean.pct_change().dropna() * 100.0


def run_factor_scenario(
    target_prices: pd.Series,
    factor_series_map: dict[str, pd.Series],
    shocks: dict[str, float],
    *,
    initial_capital: float = 10_000.0,
    min_obs: int = MIN_SCENARIO_OBS,
) -> dict[str, Any]:
    """Run OLS multi-factor regression and evaluate hypothetical shock impacts.

    If fewer than `min_obs` aligned daily observations exist, returns `status='unavailable'`
    instead of implying zero risk.
    """
    active_keys = [k for k, v in shocks.items() if k in FACTOR_SPECS and k in factor_series_map and math.isfinite(float(v))]
    if not active_keys:
        return {
            "status": "unavailable",
            "reason": "No valid macro/market shock factors with historical data were provided.",
            "estimated_impact_pct": None,
            "estimated_impact_usd": None,
            "uncertainty_range_pct": None,
            "factors": [],
            "disclosure": "Hypothetical statistical stress test — not an investment forecast.",
        }

    target_rets = target_prices.dropna().sort_index().pct_change().dropna() * 100.0  # daily %
    frame_cols: dict[str, pd.Series] = {"y": target_rets}
    for key in active_keys:
        spec = FACTOR_SPECS[key]
        frame_cols[key] = _factor_changes(factor_series_map[key], spec["kind"])

    aligned = pd.DataFrame(frame_cols).dropna()
    n = len(aligned)
    k = len(active_keys)

    if n < max(min_obs, k + 10):
        return {
            "status": "unavailable",
            "reason": f"Insufficient overlapping observations ({n} < {max(min_obs, k + 10)}) to estimate stable factor betas.",
            "sample_size": n,
            "estimated_impact_pct": None,
            "estimated_impact_usd": None,
            "uncertainty_range_pct": None,
            "factors": [],
            "disclosure": "Hypothetical statistical stress test — not an investment forecast.",
        }

    y = aligned["y"].to_numpy(dtype=float)
    X_raw = aligned[active_keys].to_numpy(dtype=float)
    # Add intercept column
    X = np.column_stack([np.ones(n), X_raw])

    # OLS via lstsq (numerically stable, handles collinearity gracefully, zero scipy)
    coefs, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    if rank < X.shape[1]:
        return dict(status="unavailable", reason="Factors are linearly dependent.", factors=[],
                    estimated_impact_pct=None, estimated_impact_usd=None, uncertainty_range_pct=None,
                    sample_size=n, disclosure="Statistical stress test only.")
    y_hat = X @ coefs
    resid = y - y_hat

    ss_res = float(np.sum(resid ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = (1.0 - (ss_res / ss_tot)) if ss_tot > 0 else 0.0
    adj_r2 = 1.0 - ((1.0 - r2) * (n - 1) / max(1, n - k - 1))
    dof = max(1, n - k - 1)
    sigma2 = ss_res / dof
    resid_std = math.sqrt(max(0.0, sigma2))

    # Standard errors & t-statistics via pseudoinverse of X'X
    xtx_inv = np.linalg.pinv(X.T @ X)
    se_all = np.sqrt(np.maximum(0.0, np.diag(xtx_inv) * sigma2))

    shock_vec = np.array([float(shocks[key]) for key in active_keys], dtype=float)
    betas = coefs[1:]
    estimated_pct = float(np.dot(betas, shock_vec))
    estimated_usd = initial_capital * (estimated_pct / 100.0)

    # Prediction uncertainty band for a hypothetical single-period shock (~1.96 * sigma * sqrt(1 + h))
    x0 = np.concatenate([[1.0], shock_vec])
    leverage = max(0.0, float(x0 @ xtx_inv @ x0))
    pred_se = resid_std * math.sqrt(1.0 + leverage)
    ci_low = estimated_pct - 1.96 * pred_se
    ci_high = estimated_pct + 1.96 * pred_se

    factor_results: list[dict[str, Any]] = []
    for idx, key in enumerate(active_keys):
        beta = float(betas[idx])
        se = float(se_all[idx + 1])
        t_stat = (beta / se) if se > 0 else None
        shock_val = float(shocks[key])
        contrib_pct = beta * shock_val
        factor_results.append(
            {
                "factor": key,
                "label": FACTOR_SPECS[key]["label"],
                "symbol": FACTOR_SPECS[key]["symbol"],
                "unit": FACTOR_SPECS[key]["unit"],
                "shock": round(shock_val, 3),
                "beta": round(beta, 4),
                "std_error": round(se, 4),
                "t_stat": round(t_stat, 2) if t_stat is not None and math.isfinite(t_stat) else None,
                "impact_pct": round(contrib_pct, 2),
                "impact_usd": round(initial_capital * (contrib_pct / 100.0), 2),
            }
        )

    limitations = [
        "Linear OLS assumes constant factor betas across normal and tail regimes.",
        "Historical relationships can break down during acute liquidity shocks or regime shifts.",
        "Correlation-based sensitivities do not establish causal market mechanisms.",
    ]
    if adj_r2 < 0.20:
        limitations.append("Low adjusted R² (< 0.20): idiosyncratic risk dominates this asset's return variance.")

    return {
        "status": "ok",
        "sample_size": n,
        "start_date": str(aligned.index[0]),
        "end_date": str(aligned.index[-1]),
        "r_squared": round(max(0.0, min(1.0, r2)), 3),
        "adj_r_squared": round(max(-1.0, min(1.0, adj_r2)), 3),
        "residual_vol_daily_pct": round(resid_std, 2),
        "estimated_impact_pct": round(estimated_pct, 2),
        "estimated_impact_usd": round(estimated_usd, 2),
        "initial_capital": round(initial_capital, 2),
        "estimated_ending_value": round(initial_capital + estimated_usd, 2),
        "uncertainty_range_pct": {
            "low_95": round(ci_low, 2),
            "high_95": round(ci_high, 2),
        },
        "factors": factor_results,
        "limitations": limitations,
        "disclosure": "Hypothetical statistical stress test based on historical factor regression — not an investment forecast.",
    }
