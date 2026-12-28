"""Deterministic Phase 1 financial integrity tests for Market Pulse v7.

Covers mandatory calculation, reconciliation, FX causality, adjustment coverage,
risk-free sourcing, sample-size gating, concentration, and NaN/Inf validation invariants.
"""

from __future__ import annotations

import math
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException

from app.analytics import (
    compute_basket_concentration,
    compute_horizon_returns,
    compute_risk_metrics,
    convert_series_to_usd,
    normalize_price_series,
    resolve_basket_fx_status,
    simulate_portfolio,
)
from app.config import Settings
from app.security import parse_target_spec
from app.services.compare_service import CompareService
from test_app import FakeMacroNewsProvider, FakeMarketDataProvider


def _bdate_index(n: int, start: str = "2024-01-02") -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, periods=n)]


@pytest.mark.asyncio
async def test_t01_identical_assets_zero_spread():
    """T01: Identical assets produce identical returns and zero relative spread."""
    settings = Settings(env="test")
    svc = CompareService(FakeMarketDataProvider(settings), macro_news=FakeMacroNewsProvider(settings))
    res = await svc.compare("SPY", "SPY", window="1Y", rebalance="drift")
    assert res["left"]["ending_value_10k"] == res["right"]["ending_value_10k"]
    assert res["left"]["risk"]["total_return_pct"] == res["right"]["risk"]["total_return_pct"]
    assert all(row["spread_pct"] == 0.0 for row in res["series"])
    assert all(row["relative_ratio"] == 100.0 for row in res["series"])


@pytest.mark.asyncio
async def test_t02_compare_summary_and_horizon_1y_reconcile():
    """T02: period_start summary 1Y return MUST equal horizon table 1Y return (no SaaS/IaaS contradiction)."""
    settings = Settings(env="test")
    svc = CompareService(FakeMarketDataProvider(settings), macro_news=FakeMacroNewsProvider(settings))
    res = await svc.compare("THEME:SAAS", "THEME:IAAS", window="1Y", rebalance="monthly", methodology="period_start")
    row_1y = next(h for h in res["horizons"] if h["horizon"] == "1Y")
    assert row_1y["methodology"] == "period_start"
    assert row_1y["a_return_pct"] == res["left"]["risk"]["total_return_pct"]
    assert row_1y["b_return_pct"] == res["right"]["risk"]["total_return_pct"]


@pytest.mark.parametrize("mode", ["drift", "monthly", "quarterly", "annual"])
@pytest.mark.parametrize("tx_bps", [0.0, 10.0, 25.0])
def test_t03_t04_ledger_accounting_reconciles_all_rebalance_modes(mode: str, tx_bps: float):
    """T03 & T04: start + sum(gross_contributions) - total_tx_costs == ending_value for all modes & costs."""
    dates = _bdate_index(300, "2023-01-03")
    rng = np.random.default_rng(42)
    df = pd.DataFrame(
        {
            "AAA": 100.0 * np.cumprod(1.0 + rng.normal(0.0006, 0.015, size=300)),
            "BBB": 50.0 * np.cumprod(1.0 + rng.normal(0.0002, 0.02, size=300)),
            "CCC": 200.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.012, size=300)),
        },
        index=dates,
    )
    ledger = simulate_portfolio(
        df,
        {"AAA": 0.5, "BBB": 0.3, "CCC": 0.2},
        rebalance=mode,
        initial_capital=10_000.0,
        tx_cost_bps=tx_bps,
        record_daily_frames=True,
    )
    assert ledger.reconciled
    assert abs(ledger.reconciliation_error) < 1e-6

    sum_gross = sum(c.gross_contribution for c in ledger.constituents)
    sum_net = sum(c.net_contribution for c in ledger.constituents)
    assert abs((10_000.0 + sum_gross - ledger.total_tx_costs) - ledger.ending_value) < 0.02
    assert abs((10_000.0 + sum_net) - ledger.ending_value) < 0.02

    if mode != "drift":
        assert ledger.rebalance_count > 0
        assert ledger.total_turnover_pct > 0
        if tx_bps > 0:
            assert ledger.total_tx_costs > 0
    else:
        assert ledger.rebalance_count == 0
        assert ledger.total_turnover_pct == 0.0
        assert ledger.total_tx_costs == 0.0


def test_t05_concentration_and_leave_one_out_renormalization():
    """T05: Exclusion analysis renormalizes remaining weights and surfaces >100% contribution concentration."""
    dates = _bdate_index(100, "2024-01-02")
    df = pd.DataFrame(
        {
            "WINNER": np.linspace(100.0, 200.0, 100),  # +100%
            "LOSER": np.linspace(100.0, 50.0, 100),    # -50%
            "FLAT": np.full(100, 100.0),               # 0%
        },
        index=dates,
    )
    ledger = simulate_portfolio(df, {"WINNER": 0.4, "LOSER": 0.4, "FLAT": 0.2}, rebalance="drift", initial_capital=10_000.0)
    conc = compute_basket_concentration(ledger.constituents)
    # WINNER +$4,000, LOSER -$2,000, FLAT $0 -> net +$2,000 -> WINNER drove 200% of net gain!
    assert conc["top_positive_contributor"]["symbol"] == "WINNER"
    assert conc["top1_contribution_share_pct"] == 200.0
    assert conc["concentration_alert"] is not None
    # Excluding WINNER leaves LOSER (40/60 * -50%) + FLAT (20/60 * 0%) = -33.33%
    assert conc["ex_largest_return_pct"] == pytest.approx(-33.33, abs=0.05)


def test_t06_mixed_currency_never_mislabeled_usd():
    """T06: Partial FX conversion yields 'partial_usd', NOT 'usd'."""
    dates = _bdate_index(20, "2024-06-03")
    eur_px = pd.Series(np.linspace(100.0, 110.0, 20), index=dates)
    jpy_px = pd.Series(np.linspace(1000.0, 1100.0, 20), index=dates)
    eur_fx = pd.Series(np.linspace(1.08, 1.10, 20), index=dates)

    r_eur = convert_series_to_usd(eur_px, "EUR", eur_fx, symbol="ASML.AS")
    r_jpy = convert_series_to_usd(jpy_px, "JPY", None, symbol="7203.T")  # missing FX!

    mode, unconverted, disclosure = resolve_basket_fx_status("usd", [r_eur, r_jpy])
    assert mode == "partial_usd"
    assert unconverted == ["7203.T"]
    assert disclosure is not None and "Partial USD FX" in disclosure


def test_t07_fx_conversion_no_lookahead_bias():
    """T07: Missing leading FX dates MUST remain NaN/excluded — never backfilled from future rates."""
    dates = _bdate_index(10, "2024-06-03")
    eur_px = pd.Series(np.full(10, 100.0), index=dates)
    # FX only starts on day 5!
    fx_late = pd.Series(np.full(5, 1.25), index=dates[5:])

    res = convert_series_to_usd(eur_px, "EUR", fx_late, symbol="SAP.DE", max_ffill_days=3)
    assert not res.fully_converted
    assert res.missing_fx_dates == 5
    # Converted series must NOT contain any dates before the first FX observation
    assert str(res.series.index[0]) == dates[5]
    assert len(res.series) == 5


def test_t08_price_normalization_honest_basis():
    """T08: Raw close bars without adj_close MUST be labeled raw_close, never total_return."""
    bars_raw = [{"date": f"2024-01-{i:02d}", "close": 100.0 + i, "adj_close": None} for i in range(1, 11)]
    norm_raw = normalize_price_series(bars_raw, preferred_basis="total_return")
    assert norm_raw.basis == "raw_close"
    assert norm_raw.adjustment_coverage_pct == 0.0

    bars_mixed = [
        {"date": f"2024-01-{i:02d}", "close": 100.0 + i, "adj_close": (100.0 + i if i <= 5 else None)}
        for i in range(1, 11)
    ]
    norm_mixed = normalize_price_series(bars_mixed, preferred_basis="total_return")
    assert norm_mixed.basis == "raw_close"
    assert norm_mixed.adjustment_coverage_pct == 50.0


def test_t09_incomplete_history_returns_unavailable():
    """T09: Strict horizon returns return None + explicit reason when history is insufficient."""
    dates = _bdate_index(30, "2024-06-03")
    s = pd.Series(np.linspace(100.0, 110.0, 30), index=dates)
    h = compute_horizon_returns(s, strict_history=True)
    assert h["1M"].return_pct is not None
    assert h["1Y"].return_pct is None
    assert h["1Y"].unavailable_reason is not None


def test_t11_small_sample_and_missing_rf_suppressed():
    """T11: Risk metrics suppress Sharpe/Sortino/Beta/Alpha/VaR when sample is too small or Rf unavailable."""
    dates = _bdate_index(15, "2024-06-03")
    s = pd.Series(np.linspace(100.0, 105.0, 15), index=dates)
    rm = compute_risk_metrics(s, rf_override_annual=None, allow_small_sample=False)
    assert rm.annualized_vol_pct is None
    assert rm.sharpe_ratio is None
    assert rm.sortino_ratio is None
    assert rm.var_95_daily_pct is None
    assert rm.expected_shortfall_95_pct is None
    assert rm.rf_source == "unavailable"
    assert len(rm.insufficient_sample_reasons) > 0

    # With sufficient sample (100 obs) and NO Rf: VaR works, Sharpe is suppressed instead of hardcoded 0.04
    dates_long = _bdate_index(100, "2024-01-02")
    rng = np.random.default_rng(7)
    s_long = pd.Series(100.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.01, size=100)), index=dates_long)
    rm_no_rf = compute_risk_metrics(s_long, rf_override_annual=None, allow_small_sample=False)
    assert rm_no_rf.sharpe_ratio is None
    assert rm_no_rf.var_95_daily_pct is not None
    assert rm_no_rf.expected_shortfall_95_pct is not None
    assert rm_no_rf.expected_shortfall_95_pct <= rm_no_rf.var_95_daily_pct


def test_t12_sec01_nan_inf_weights_rejected_and_canonical_precision():
    """SEC-01 & SEC-04: Reject NaN/Inf basket weights and preserve 4-decimal canonical precision."""
    for bad in ("BASKET:AAPL:nan,MSFT:50", "BASKET:AAPL:inf,MSFT:50", "BASKET:AAPL:-inf,MSFT:50"):
        with pytest.raises(HTTPException) as exc:
            parse_target_spec(bad)
        assert exc.value.status_code == 400

    spec = parse_target_spec("BASKET:AAPL:1,MSFT:1,GOOGL:1")
    assert math.isclose(sum(spec["weights"].values()), 1.0, rel_tol=1e-9)
    assert "33.3333" in spec["id"]


def test_zero_scipy_dependency():
    """Ensure scipy is never imported by the analytics engine."""
    assert "scipy" not in sys.modules
