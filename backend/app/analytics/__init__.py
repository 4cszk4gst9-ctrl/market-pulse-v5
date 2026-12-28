"""Centralized quantitative financial analytics engine for Market Pulse v7.

All return normalization, FX alignment, portfolio ledger accounting, risk metrics,
and concentration analytics live here as the single source of truth.
Zero scipy dependency — implemented strictly with stdlib, numpy, and pandas.
"""

from .concentration import compute_basket_concentration
from .fx import (
    FX_PAIR_MAP,
    FxConversionResult,
    convert_series_to_usd,
    resolve_basket_fx_status,
)
from .ledger import (
    ConstituentLedgerSummary,
    LedgerResult,
    RebalanceMode,
    RebalanceTrade,
    simulate_portfolio,
)
from .returns import (
    HORIZON_LOOKBACKS,
    WINDOW_SESSIONS,
    HorizonReturn,
    NormalizedSeries,
    combine_return_basis,
    compute_horizon_returns,
    normalize_price_series,
)
from .risk import (
    MIN_OBS_BASIC,
    MIN_OBS_BETA_ALPHA,
    MIN_OBS_SHARPE,
    MIN_OBS_VAR,
    RiskMetrics,
    compute_big_move_stress,
    compute_drawdown_recovery,
    compute_risk_metrics,
    compute_rolling_correlation,
    pearson_corr,
    spearman_corr,
)

__all__ = [
    "FX_PAIR_MAP",
    "FxConversionResult",
    "convert_series_to_usd",
    "resolve_basket_fx_status",
    "ConstituentLedgerSummary",
    "LedgerResult",
    "RebalanceMode",
    "RebalanceTrade",
    "simulate_portfolio",
    "HORIZON_LOOKBACKS",
    "WINDOW_SESSIONS",
    "HorizonReturn",
    "NormalizedSeries",
    "combine_return_basis",
    "compute_horizon_returns",
    "normalize_price_series",
    "MIN_OBS_BASIC",
    "MIN_OBS_BETA_ALPHA",
    "MIN_OBS_SHARPE",
    "MIN_OBS_VAR",
    "RiskMetrics",
    "compute_big_move_stress",
    "compute_drawdown_recovery",
    "compute_risk_metrics",
    "compute_rolling_correlation",
    "pearson_corr",
    "spearman_corr",
    "compute_basket_concentration",
]
