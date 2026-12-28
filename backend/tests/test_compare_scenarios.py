"""Phase 3 tests: expanded 18-theme library, survivorship disclosures, OLS scenario stress engine, and CSV export."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.analytics.scenarios import run_factor_scenario
from app.config import Settings
from app.main import create_app
from app.themes import THEMES
from test_app import FakeMacroNewsProvider, FakeMarketDataProvider


def test_expanded_themes_preserve_legacy_and_include_disclosures():
    """All 6 legacy theme IDs remain, total >= 15 themes, and every theme carries criteria & survivorship disclosure."""
    legacy = {"SAAS", "IAAS", "SEMIS", "MAG7", "BANKS", "GLOBAL_LEADERS"}
    assert legacy.issubset(set(THEMES.keys()))
    assert len(THEMES) >= 15
    for key, t in THEMES.items():
        assert t.id == f"THEME:{key}"
        assert len(t.tickers) >= 4
        assert "survivorship" in t.survivorship_disclosure.lower()
        assert len(t.criteria) > 10


def test_ols_scenario_recovers_known_beta_and_gates_small_samples():
    """Synthetic asset with exact 1.5x SPY beta recovers ~1.5 beta and gates insufficient observations."""
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2023-01-02", periods=200)]
    rng = np.random.default_rng(123)
    spy_rets = rng.normal(0.0005, 0.01, size=200)
    asset_rets = 1.5 * spy_rets + rng.normal(0.0, 0.002, size=200)

    spy_px = pd.Series(100.0 * np.cumprod(1.0 + spy_rets), index=dates)
    asset_px = pd.Series(100.0 * np.cumprod(1.0 + asset_rets), index=dates)

    res = run_factor_scenario(
        asset_px,
        {"equity_spy_pct": spy_px},
        {"equity_spy_pct": -10.0},
        initial_capital=10_000.0,
    )
    assert res["status"] == "ok"
    assert res["r_squared"] > 0.90
    beta = res["factors"][0]["beta"]
    assert beta == pytest.approx(1.5, abs=0.1)
    assert res["estimated_impact_pct"] == pytest.approx(-15.0, abs=1.0)
    assert res["uncertainty_range_pct"]["low_95"] < res["estimated_impact_pct"] < res["uncertainty_range_pct"]["high_95"]
    assert "not an investment forecast" in res["disclosure"].lower()

    # Insufficient sample -> unavailable (never zero risk!)
    short = run_factor_scenario(asset_px.iloc[:20], {"equity_spy_pct": spy_px.iloc[:20]}, {"equity_spy_pct": -10.0})
    assert short["status"] == "unavailable"
    assert short["estimated_impact_pct"] is None


def test_themes_scenarios_and_csv_export_endpoints():
    settings = Settings(env="test")
    app = create_app(
        settings,
        market_data=FakeMarketDataProvider(settings),
        macro_news=FakeMacroNewsProvider(settings),
    )
    client = TestClient(app)

    th = client.get("/api/themes")
    assert th.status_code == 200
    assert len(th.json()["themes"]) >= 15
    assert "survivorship_disclosure" in th.json()["themes"][0]

    sc = client.post(
        "/api/scenarios/analyze",
        json={
            "target": "THEME:SEMIS",
            "window": "1Y",
            "initial_capital": 10000,
            "shocks": {"equity_spy_pct": -5.0, "treasury_10y_bps": 50.0},
        },
    )
    assert sc.status_code == 200
    body = sc.json()
    assert body["status"] in ("ok", "unavailable")
    assert "provenance" in body

    csv_resp = client.get("/api/compare?left=SPY&right=QQQ&window=1Y&format=csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "left_growth,right_growth" in csv_resp.text
