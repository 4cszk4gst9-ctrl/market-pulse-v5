"""Causal FX conversion without look-ahead bias, plus local vs. FX return decomposition."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, Optional, Sequence

import numpy as np
import pandas as pd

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
    "NOK": ("NOK=X", False),
    "DKK": ("DKK=X", False),
    "KRW": ("KRW=X", False),
    "TWD": ("TWD=X", False),
    "SGD": ("SGD=X", False),
    "BRL": ("BRL=X", False),
    "MXN": ("MXN=X", False),
    "ZAR": ("ZAR=X", False),
}


@dataclass
class FxConversionResult:
    """Result of causally converting a local-currency price series to USD."""

    symbol: str
    currency: str
    series: pd.Series
    local_series: pd.Series
    fx_series: Optional[pd.Series]
    fully_converted: bool
    fx_pair: Optional[str] = None
    missing_fx_dates: int = 0
    local_return_pct: Optional[float] = None
    fx_return_pct: Optional[float] = None
    usd_return_pct: Optional[float] = None
    warning: Optional[str] = None

    def to_summary(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "currency": self.currency,
            "fully_converted": self.fully_converted,
            "fx_pair": self.fx_pair,
            "missing_fx_dates": self.missing_fx_dates,
            "local_return_pct": self.local_return_pct,
            "fx_return_pct": self.fx_return_pct,
            "usd_return_pct": self.usd_return_pct,
            "warning": self.warning,
        }


def _pct_return(s: pd.Series) -> Optional[float]:
    clean = s.dropna()
    if len(clean) < 2:
        return None
    start = float(clean.iloc[0])
    end = float(clean.iloc[-1])
    if start <= 0 or not math.isfinite(start) or not math.isfinite(end):
        return None
    return round(((end / start) - 1.0) * 100.0, 2)


def convert_series_to_usd(
    price_series: pd.Series,
    currency: str,
    fx_series: Optional[pd.Series],
    *,
    symbol: str = "",
    multiply_direct: Optional[bool] = None,
    max_ffill_days: int = 3,
) -> FxConversionResult:
    """Convert a local-currency price series to USD using CAUSAL alignment only.

    Invariants:
    - Uses forward-fill ONLY (`ffill(limit=max_ffill_days)`) on combined dates — NEVER `bfill()`.
    - No future FX observation can ever leak backward onto an earlier trading date.
    - Decomposes total USD return into local asset return and FX translation contribution:
      `(1 + r_usd) = (1 + r_local) * (1 + r_fx)`.
    """
    ccy = (currency or "USD").strip().upper()
    clean_local = price_series.dropna().sort_index()
    clean_local = clean_local[~clean_local.index.duplicated(keep="last")]

    if ccy == "USD":
        local_ret = _pct_return(clean_local)
        return FxConversionResult(
            symbol=symbol,
            currency="USD",
            series=clean_local.copy(),
            local_series=clean_local.copy(),
            fx_series=None,
            fully_converted=True,
            fx_pair=None,
            missing_fx_dates=0,
            local_return_pct=local_ret,
            fx_return_pct=0.0 if local_ret is not None else None,
            usd_return_pct=local_ret,
            warning=None,
        )

    pair_info = FX_PAIR_MAP.get(ccy)
    if fx_series is None or len(fx_series.dropna()) == 0:
        return FxConversionResult(
            symbol=symbol,
            currency=ccy,
            series=clean_local.copy(),
            local_series=clean_local.copy(),
            fx_series=None,
            fully_converted=False,
            fx_pair=pair_info[0] if pair_info else None,
            missing_fx_dates=len(clean_local),
            local_return_pct=_pct_return(clean_local),
            fx_return_pct=None,
            usd_return_pct=None,
            warning=f"No FX series available for {ccy}/USD; kept in local currency {ccy}.",
        )

    if multiply_direct is None:
        if pair_info is None:
            return FxConversionResult(
                symbol=symbol,
                currency=ccy,
                series=clean_local.copy(),
                local_series=clean_local.copy(),
                fx_series=None,
                fully_converted=False,
                fx_pair=None,
                missing_fx_dates=len(clean_local),
                local_return_pct=_pct_return(clean_local),
                fx_return_pct=None,
                usd_return_pct=None,
                warning=f"Unsupported FX currency '{ccy}' in FX_PAIR_MAP; kept in local currency.",
            )
        fx_pair_sym, direct = pair_info
    else:
        fx_pair_sym = pair_info[0] if pair_info else f"{ccy}USD"
        direct = multiply_direct

    clean_fx = fx_series.dropna().sort_index()
    clean_fx = clean_fx[~clean_fx.index.duplicated(keep="last")]
    clean_fx = clean_fx.replace(0, np.nan).dropna()

    # Convert FX rate into USD-per-1-local-unit strictly on FX dates first
    usd_per_local = clean_fx if direct else (1.0 / clean_fx)

    # Causal alignment ONLY: union index, bounded forward-fill, NO bfill() ever!
    combined_idx = sorted(set(clean_local.index) | set(usd_per_local.index))
    aligned_fx = usd_per_local.reindex(combined_idx).ffill(limit=max_ffill_days).reindex(clean_local.index)

    missing_count = int(aligned_fx.isna().sum())
    if aligned_fx.notna().sum() == 0:
        return FxConversionResult(
            symbol=symbol,
            currency=ccy,
            series=clean_local.copy(),
            local_series=clean_local.copy(),
            fx_series=None,
            fully_converted=False,
            fx_pair=fx_pair_sym,
            missing_fx_dates=missing_count,
            local_return_pct=_pct_return(clean_local),
            fx_return_pct=None,
            usd_return_pct=None,
            warning=f"FX series for {ccy}/USD has no overlapping causal dates (no look-ahead applied).",
        )

    converted = (clean_local * aligned_fx).dropna()
    if missing_count > 0:
        # Partial coverage: do NOT claim fully converted or silently mix local/USD values
        warning = (
            f"Missing causal {ccy}/USD FX rate on {missing_count}/{len(clean_local)} dates "
            f"(bounded ffill limit={max_ffill_days}, no bfill look-ahead)."
        )
        fully_converted = False
    else:
        warning = None
        fully_converted = True

    # Exact multiplicative return decomposition on overlapping converted dates
    overlap_idx = converted.index
    local_on_overlap = clean_local.reindex(overlap_idx)
    fx_on_overlap = aligned_fx.reindex(overlap_idx)

    local_ret = _pct_return(local_on_overlap)
    fx_ret = _pct_return(fx_on_overlap)
    usd_ret = _pct_return(converted)

    return FxConversionResult(
        symbol=symbol,
        currency=ccy,
        series=converted if fully_converted else converted,
        local_series=clean_local,
        fx_series=fx_on_overlap,
        fully_converted=fully_converted,
        fx_pair=fx_pair_sym,
        missing_fx_dates=missing_count,
        local_return_pct=local_ret,
        fx_return_pct=fx_ret,
        usd_return_pct=usd_ret,
        warning=warning,
    )


def resolve_basket_fx_status(
    requested_mode: str,
    conversions: Sequence[FxConversionResult],
) -> tuple[Literal["usd", "partial_usd", "local"], list[str], Optional[str]]:
    """Determine honest basket FX label: 'usd' ONLY when 100% of constituents are converted."""
    req = (requested_mode or "local").strip().lower()
    if req != "usd":
        currencies = list(dict.fromkeys(c.currency for c in conversions))
        if len(currencies) > 1:
            return (
                "local",
                [],
                (
                    f"Synthetic local-currency normalized index ({', '.join(currencies)}): returns are computed "
                    "in each security's local listing currency without FX conversion. Toggle 'USD FX' for USD investor returns."
                ),
            )
        return "local", [], None

    unconverted = [c.symbol for c in conversions if c.currency != "USD" and not c.fully_converted]
    converted_non_usd = [c.symbol for c in conversions if c.currency != "USD" and c.fully_converted]
    currencies = list(dict.fromkeys(c.currency for c in conversions))

    if not unconverted:
        if converted_non_usd:
            return (
                "usd",
                [],
                (
                    f"USD FX-Adjusted ({', '.join(currencies)} → USD): all non-USD constituents converted to USD "
                    "using causal spot FX rates (bounded ffill limit=3, zero look-ahead)."
                ),
            )
        return "usd", [], None

    if converted_non_usd:
        return (
            "partial_usd",
            unconverted,
            (
                f"Partial USD FX conversion: {', '.join(unconverted)} could not be fully converted causally "
                "and retain missing/unconverted FX observations. Do not interpret as fully USD-adjusted."
            ),
        )

    return (
        "local",
        unconverted,
        (
            f"USD FX conversion unavailable for {', '.join(unconverted)}; displaying local-currency returns instead."
        ),
    )
