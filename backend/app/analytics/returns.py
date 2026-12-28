"""Price series normalization, adjustment coverage tracking, and canonical horizon returns."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, Optional, Sequence

import pandas as pd

ReturnBasis = Literal["total_return", "split_adjusted", "raw_close", "mixed", "price_only"]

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


@dataclass
class NormalizedSeries:
    """Standardized price series with explicit adjustment coverage and metadata."""

    series: pd.Series
    basis: ReturnBasis
    adjustment_coverage_pct: float
    total_bars: int
    adjusted_bars: int
    currency: str
    exchange_timezone: Optional[str] = None
    session_status: Literal["completed", "intraday", "unknown"] = "completed"
    source: str = ""
    warnings: list[str] | None = None

    @property
    def is_total_return(self) -> bool:
        return self.basis == "total_return"


@dataclass(frozen=True)
class HorizonReturn:
    """Canonical return for a single horizon with explicit availability."""

    horizon: str
    return_pct: Optional[float]
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    observations: int = 0
    unavailable_reason: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "horizon": self.horizon,
            "return_pct": self.return_pct,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "observations": self.observations,
            "unavailable_reason": self.unavailable_reason,
        }


def _is_valid_pos(val: Any) -> bool:
    if val is None:
        return False
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f) and f > 0


def normalize_price_series(
    bars: Sequence[dict[str, Any]],
    *,
    preferred_basis: str = "total_return",
    currency: str = "USD",
    exchange_timezone: Optional[str] = None,
    session_status: Literal["completed", "intraday", "unknown"] = "completed",
    source: str = "",
    provider_reports_adjusted: Optional[bool] = None,
) -> NormalizedSeries:
    """Normalize raw OHLCV/chart bar dicts into a clean date-indexed price series.

    Explicitly records whether every bar carried a valid `adj_close` value and
    NEVER silently labels a raw close series as `total_return`.
    """
    dates: list[str] = []
    values: list[float] = []
    total_bars = 0
    adjusted_bars = 0
    warnings: list[str] = []

    use_adj = preferred_basis == "total_return"

    for bar in bars:
        dt = bar.get("date")
        if not dt:
            continue
        raw_close = bar.get("close")
        adj_close = bar.get("adj_close")
        has_adj = _is_valid_pos(adj_close)
        has_raw = _is_valid_pos(raw_close)
        if not has_adj and not has_raw:
            continue

        total_bars += 1
        if use_adj and has_adj:
            val = float(adj_close)
            adjusted_bars += 1
        elif has_raw:
            val = float(raw_close)
            if has_adj:
                adjusted_bars += 1
        else:
            continue

        dates.append(str(dt))
        values.append(val)

    if total_bars == 0:
        return NormalizedSeries(
            series=pd.Series(dtype=float),
            basis="raw_close",
            adjustment_coverage_pct=0.0,
            total_bars=0,
            adjusted_bars=0,
            currency=currency or "USD",
            exchange_timezone=exchange_timezone,
            session_status=session_status,
            source=source,
            warnings=["No valid positive price observations found."],
        )

    coverage_pct = round((adjusted_bars / total_bars) * 100.0, 2)

    # Determine honest return basis — never assume total_return without full adjusted coverage
    if use_adj and adjusted_bars == total_bars:
        if provider_reports_adjusted is False:
            basis: ReturnBasis = "split_adjusted"
            warnings.append("Provider reports split-adjusted (not dividend-adjusted) prices.")
        else:
            basis = "total_return"
    elif use_adj and adjusted_bars > 0:
        basis = "raw_close"
        # A single unadjusted bar must never be spliced into an adjusted series.
        raw = {str(b["date"]): float(b["close"]) for b in bars if b.get("date") and _is_valid_pos(b.get("close"))}
        dates, values = list(raw), list(raw.values())
        warnings.append(
            f"Only {adjusted_bars}/{total_bars} ({coverage_pct:.1f}%) bars have adj_close; using raw closes throughout."
        )
    elif preferred_basis == "split_adjusted":
        basis = "split_adjusted"
    else:
        basis = "raw_close"
        if use_adj and provider_reports_adjusted is not True:
            warnings.append("No adj_close values present; using raw close (price-only basis).")

    s = pd.Series(values, index=dates, dtype=float)
    s = s[~s.index.duplicated(keep="last")].sort_index()

    return NormalizedSeries(
        series=s,
        basis=basis,
        adjustment_coverage_pct=coverage_pct,
        total_bars=total_bars,
        adjusted_bars=adjusted_bars,
        currency=currency or "USD",
        exchange_timezone=exchange_timezone,
        session_status=session_status,
        source=source,
        warnings=warnings or None,
    )


def combine_return_basis(bases: Sequence[str]) -> str:
    """Combine constituent return bases without ever hiding price-only or mixed components."""
    unique = {b for b in bases if b}
    if not unique:
        return "price_only"
    if unique == {"total_return"}:
        return "total_return"
    if unique == {"split_adjusted"}:
        return "split_adjusted"
    if unique <= {"raw_close", "price_only"}:
        return "price_only"
    return "mixed"


def compute_horizon_returns(
    series: pd.Series,
    *,
    horizons: Sequence[tuple[str, int]] = HORIZON_LOOKBACKS,
    strict_history: bool = True,
) -> dict[str, HorizonReturn]:
    """Compute canonical trailing horizon returns from a single date-indexed series.

    When `strict_history=True`, insufficient history yields `return_pct=None` with
    an explicit `unavailable_reason` instead of silently substituting a shorter window.
    """
    clean = series.dropna()
    out: dict[str, HorizonReturn] = {}

    if len(clean) < 2:
        for label, _ in horizons:
            out[label] = HorizonReturn(
                horizon=label,
                return_pct=None,
                observations=len(clean),
                unavailable_reason="Insufficient price observations (need at least 2).",
            )
        return out

    latest = float(clean.iloc[-1])
    end_date = str(clean.index[-1])

    for label, lookback in horizons:
        if label == "YTD":
            try:
                latest_year = int(end_date[:4])
                prev_year = clean[[int(str(d)[:4]) < latest_year for d in clean.index]]
                if len(prev_year) > 0:
                    base_val = float(prev_year.iloc[-1])
                    base_dt = str(prev_year.index[-1])
                    obs = int((clean.index >= base_dt).sum())
                else:
                    curr_year = clean[[int(str(d)[:4]) == latest_year for d in clean.index]]
                    if len(curr_year) >= 2 and not strict_history:
                        base_val = float(curr_year.iloc[0])
                        base_dt = str(curr_year.index[0])
                        obs = len(curr_year)
                    else:
                        out[label] = HorizonReturn(
                            horizon=label,
                            return_pct=None,
                            observations=len(curr_year),
                            unavailable_reason="No prior-year closing observation available for YTD base.",
                        )
                        continue
                if base_val > 0 and math.isfinite(base_val) and math.isfinite(latest):
                    out[label] = HorizonReturn(
                        horizon=label,
                        return_pct=round(((latest / base_val) - 1.0) * 100.0, 2),
                        start_date=base_dt,
                        end_date=end_date,
                        observations=obs,
                    )
                else:
                    out[label] = HorizonReturn(
                        horizon=label,
                        return_pct=None,
                        observations=obs,
                        unavailable_reason="Invalid base price for YTD calculation.",
                    )
            except Exception:
                out[label] = HorizonReturn(
                    horizon=label,
                    return_pct=None,
                    unavailable_reason="Unable to parse dates for YTD calculation.",
                )
            continue

        if len(clean) <= lookback:
            # Allow a tiny calendar tolerance only when non-strict (or for 1Y/3Y holiday drift ~2-3%)
            min_req = None if strict_history else {252: 240, 756: 720}.get(lookback)
            if min_req and len(clean) >= min_req:
                base_val = float(clean.iloc[0])
                base_dt = str(clean.index[0])
                obs = len(clean)
            else:
                out[label] = HorizonReturn(
                    horizon=label,
                    return_pct=None,
                    observations=len(clean),
                    unavailable_reason=f"Need >{lookback} sessions for {label}; only {len(clean)} available.",
                )
                continue
        else:
            base_val = float(clean.iloc[-1 - lookback])
            base_dt = str(clean.index[-1 - lookback])
            obs = lookback + 1

        if base_val <= 0 or not math.isfinite(base_val) or not math.isfinite(latest):
            out[label] = HorizonReturn(
                horizon=label,
                return_pct=None,
                observations=obs,
                unavailable_reason=f"Invalid base price for {label} calculation.",
            )
        else:
            out[label] = HorizonReturn(
                horizon=label,
                return_pct=round(((latest / base_val) - 1.0) * 100.0, 2),
                start_date=base_dt,
                end_date=end_date,
                observations=obs,
            )

    return out
