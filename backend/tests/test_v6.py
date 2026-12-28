"""Comprehensive v6 unit & integration pytest suite: FRED, EDGAR XBRL, Token Bucket, Weighted/Monthly Compare, Institutional Risk, Dual-Axis FRED, Wire, and Warm endpoint."""

from __future__ import annotations

import asyncio
import time
from datetime import date, timedelta
from typing import Any, Optional

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.cache import AsyncTokenBucket, TieredCacheStore
from app.config import Settings
from app.macro_series import resolve_fred_series
from app.main import create_app
from app.providers.edgar_client import EdgarClient, normalize_xbrl_facts, pad_cik
from app.providers.fred_client import FredClient, parse_fred_observations
from app.providers.http_client import AsyncHTTPClient
from app.security import parse_target_spec
from app.services.compare_service import (
    compute_drawdown_recovery_days,
    compute_risk_metrics,
    simulate_basket_series,
)
from test_app import FakeMacroNewsProvider, FakeMarketDataProvider


# ---------------------------------------------------------------------------
# 1. FRED transforms, "." filtering, and graceful degradation
# ---------------------------------------------------------------------------
def test_fred_alias_resolution_and_dot_filtering():
    cpi = resolve_fred_series("FRED:CPI_YOY")
    assert cpi["fred_id"] == "CPIAUCSL"
    assert cpi["units"] == "pc1"
    assert cpi["display_unit"] == "%"

    pce = resolve_fred_series("CORE_PCE")
    assert pce["fred_id"] == "PCEPILFE"
    assert pce["units"] == "pc1"

    dgs10_chg = resolve_fred_series("FRED:DGS10:chg")
    assert dgs10_chg["fred_id"] == "DGS10"
    assert dgs10_chg["units"] == "chg"

    raw = [
        {"date": "2026-01-01", "value": "3.14"},
        {"date": "2026-02-01", "value": "."},
        {"date": "2026-03-01", "value": ""},
        {"date": "2026-04-01", "value": "3.28"},
    ]
    cleaned = parse_fred_observations(raw)
    assert cleaned == [
        {"date": "2026-01-01", "value": 3.14},
        {"date": "2026-04-01", "value": 3.28},
    ]

    # WALCL millions -> trillions scaling
    walcl = parse_fred_observations([{"date": "2026-01-01", "value": "6800000"}], scale_divisor=1_000_000.0)
    assert walcl[0]["value"] == 6.8


@pytest.mark.asyncio
async def test_fred_graceful_degradation_when_unconfigured(tmp_path):
    cfg = Settings(db_path=str(tmp_path / "fred_unconf.db"), fred_api_key="")
    cache = TieredCacheStore(cfg.db_path)
    fred = FredClient(AsyncHTTPClient(), cfg, cache)
    from unittest.mock import AsyncMock
    fred.http.get_text = AsyncMock(return_value=(503,""))
    res = await fred.fetch_series("FRED:CPI_YOY")
    assert res["configured"] is False
    assert res["status"] == "unconfigured"
    assert res["observations"] == []


# ---------------------------------------------------------------------------
# 2. SEC EDGAR 10-digit CIK padding, XBRL normalizer, 8 req/s pacing, graceful degradation
# ---------------------------------------------------------------------------
def test_edgar_cik_padding_and_xbrl_normalizer():
    assert pad_cik(320193) == "0000320193"
    assert pad_cik("0001045810") == "0001045810"
    assert pad_cik("789019") == "0000789019"

    # Mock SEC companyfacts using fallback revenue tag ("Revenues") + amended filing override
    mock_facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # Annual FY2024 & FY2025 (with an amended restatement on FY2025)
                            {"start": "2023-10-01", "end": "2024-09-28", "val": 390e9, "filed": "2024-11-01", "form": "10-K", "frame": "CY2024"},
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 410e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 420e9, "filed": "2025-12-01", "form": "10-K/A", "frame": "CY2025"},
                            # 5 quarters to verify YoY (Q5 vs Q1)
                            {"start": "2024-07-01", "end": "2024-09-28", "val": 95e9, "filed": "2024-11-01", "form": "10-K", "frame": "CY2024Q3"},
                            {"start": "2024-09-29", "end": "2024-12-28", "val": 120e9, "filed": "2025-01-31", "form": "10-Q", "frame": "CY2024Q4"},
                            {"start": "2024-12-29", "end": "2025-03-29", "val": 98e9, "filed": "2025-05-02", "form": "10-Q", "frame": "CY2025Q1"},
                            {"start": "2025-03-30", "end": "2025-06-28", "val": 92e9, "filed": "2025-08-01", "form": "10-Q", "frame": "CY2025Q2"},
                            {"start": "2025-06-29", "end": "2025-09-27", "val": 104.5e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025Q3"},
                        ]
                    }
                },
                "OperatingIncomeLoss": {
                    "units": {
                        "USD": [
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 126e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 105e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                        ]
                    }
                },
                "EarningsPerShareDiluted": {
                    "units": {
                        "USD/shares": [
                            {"start": "2023-10-01", "end": "2024-09-28", "val": 6.0, "filed": "2024-11-01", "form": "10-K", "frame": "CY2024"},
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 6.9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                        ]
                    }
                },
                "NetCashProvidedByUsedInOperatingActivities": {
                    "units": {
                        "USD": [
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 118e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                        ]
                    }
                },
                "PaymentsToAcquirePropertyPlantAndEquipment": {
                    "units": {
                        "USD": [
                            {"start": "2024-09-29", "end": "2025-09-27", "val": 10e9, "filed": "2025-11-01", "form": "10-K", "frame": "CY2025"},
                        ]
                    }
                },
                "CashAndCashEquivalentsAtCarryingValue": {
                    "units": {"USD": [{"end": "2025-09-27", "val": 35e9, "filed": "2025-11-01"}]}
                },
                "LongTermDebtNoncurrent": {
                    "units": {"USD": [{"end": "2025-09-27", "val": 85e9, "filed": "2025-11-01"}]}
                },
                "ShortTermBorrowings": {
                    "units": {"USD": [{"end": "2025-09-27", "val": 15e9, "filed": "2025-11-01"}]}
                },
            }
        }
    }

    norm = normalize_xbrl_facts(mock_facts)
    assert len(norm["annual"]) == 2
    fy25 = norm["annual"][-1]
    assert fy25["revenue"] == 420e9  # Amended 10-K/A overrides earlier 10-K
    assert fy25["operating_margin_pct"] == 30.0
    assert fy25["net_margin_pct"] == 25.0
    assert fy25["free_cash_flow"] == 108e9
    assert fy25["cash_and_equivalents"] == 35e9
    assert fy25["total_debt"] == 100e9
    assert fy25["eps_yoy_pct"] == 15.0

    assert len(norm["quarterly"]) == 5
    q_last = norm["quarterly"][-1]
    assert q_last["revenue_yoy_pct"] == 10.0  # 104.5B vs 95B


@pytest.mark.asyncio
async def test_edgar_token_bucket_pacing_and_graceful_degradation(tmp_path):
    # Verify token bucket enforces pacing once burst capacity is exhausted
    bucket = AsyncTokenBucket(rate_per_second=20.0, capacity=2.0)
    t0 = time.monotonic()
    for _ in range(5):
        await bucket.acquire()
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.12  # 3 tokens beyond burst of 2 at 20/s takes >= 0.15s

    # Graceful degradation without SEC_IDENTITY
    cfg = Settings(db_path=str(tmp_path / "edgar_unconf.db"), sec_identity="")
    cache = TieredCacheStore(cfg.db_path)
    edgar = EdgarClient(AsyncHTTPClient(), cfg, cache)
    res = await edgar.get_company_edgar("AAPL")
    assert res["configured"] is False
    assert res["status"] == "unconfigured"
    assert res["filings"] == []
    assert res["financials"] == {"quarterly": [], "annual": []}


# ---------------------------------------------------------------------------
# 3. Weighted Baskets, Monthly Rebalancing, Sharpe/Beta/Alpha/Drawdown, Dual-Axis FRED
# ---------------------------------------------------------------------------
def test_weighted_basket_normalization_and_rebalancing():
    parsed = parse_target_spec("BASKET:NVDA:40,AVGO:30,TSM:30")
    assert parsed["kind"] == "basket"
    assert parsed["is_weighted"] is True
    assert abs(sum(parsed["weights"].values()) - 1.0) < 1e-6
    assert abs(parsed["weights"]["NVDA"] - 0.4) < 1e-6

    # Non-100 weights normalize cleanly
    parsed2 = parse_target_spec("BASKET:SPY:3,TLT:1")
    assert abs(parsed2["weights"]["SPY"] - 0.75) < 1e-6
    assert abs(parsed2["weights"]["TLT"] - 0.25) < 1e-6

    # Drift vs monthly rebalancing diverges when one asset trends sharply across months
    dates = [(date(2025, 1, 2) + timedelta(days=i)).isoformat() for i in range(90)]
    df = pd.DataFrame(
        {
            "A": [100.0 * (1.012 ** i) for i in range(90)],
            "B": [100.0 * (0.996 ** i) for i in range(90)],
        },
        index=dates,
    )
    drift = simulate_basket_series(df, {"A": 0.5, "B": 0.5}, rebalance="drift")
    monthly = simulate_basket_series(df, {"A": 0.5, "B": 0.5}, rebalance="monthly")
    assert drift.iloc[0] == pytest.approx(10_000.0)
    assert monthly.iloc[0] == pytest.approx(10_000.0)
    assert drift.iloc[-1] != pytest.approx(monthly.iloc[-1])


def test_institutional_risk_metrics_and_drawdown_recovery():
    # Construct a series with a known drawdown peak -> trough -> recovery
    vals = [100.0, 110.0, 120.0, 108.0, 96.0, 102.0, 115.0, 121.0, 125.0, 126.0]
    bench = [100.0, 105.0, 109.0, 104.0, 100.0, 103.0, 108.0, 111.0, 113.0, 114.0]
    idx = [f"2026-01-{i+1:02d}" for i in range(len(vals))]
    s = pd.Series(vals, index=idx)
    b = pd.Series(bench, index=idx)

    max_dd, rec_days = compute_drawdown_recovery_days(s)
    assert max_dd == pytest.approx(-20.0)  # 96 vs peak 120 = -20%
    assert rec_days == 3  # index 4 (96) -> index 7 (121 >= 120) = 3 days

    risk = compute_risk_metrics(s, bench_returns=b.pct_change().dropna(), risk_free_annual=0.04)
    assert risk["sharpe_ratio"] is not None
    assert risk["beta_vs_other"] is not None
    assert risk["alpha_annualized_pct"] is not None
    assert risk["up_capture_pct"] is not None
    assert risk["down_capture_pct"] is not None
    assert risk["max_drawdown_recovery_days"] == 3


class FakeFredClient(FredClient):
    def __init__(self, settings: Settings, cache: TieredCacheStore) -> None:
        super().__init__(AsyncHTTPClient(), settings, cache)

    @property
    def configured(self) -> bool:
        return True

    async def fetch_series(self, series_spec: str, *, window: str = "5Y", units: str = "auto", frequency: str = "", force: bool = False) -> dict[str, Any]:
        meta = resolve_fred_series(series_spec, units_override=units)
        obs = []
        d = date(2025, 1, 2)
        for i in range(320):
            if d.weekday() < 5:
                obs.append({"date": d.isoformat(), "value": round(4.0 + 0.002 * i + (0.08 if i % 10 == 0 else -0.04), 3)})
            d += timedelta(days=1)
        return {
            **meta,
            "window": window,
            "configured": True,
            "status": "ok",
            "degraded_reason": None,
            "observations": obs,
            "latest": obs[-1]["value"],
            "prior": obs[-2]["value"],
            "delta": round(obs[-1]["value"] - obs[-2]["value"], 3),
            "as_of": obs[-1]["date"],
            "source": "fred_fake",
            "cache_status": "fresh",
            "age_seconds": 0,
        }


class FakeMacroNewsV6(FakeMacroNewsProvider):
    async def fetch_full_yield_curve(self, *, force: bool = False) -> dict[str, Any]:
        return {
            "tenors": ["1M", "3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y", "30Y"],
            "current": [4.3, 4.28, 4.22, 4.15, 4.12, 4.18, 4.25, 4.33, 4.42, 4.65, 4.6],
            "one_month_ago": [4.4, 4.35, 4.3, 4.2, 4.18, 4.22, 4.28, 4.36, 4.45, 4.68, 4.62],
            "one_year_ago": [5.2, 5.15, 5.05, 4.85, 4.6, 4.4, 4.25, 4.22, 4.2, 4.45, 4.38],
            "as_of": "2026-12-24",
            "one_month_ago_date": "2026-11-24",
            "one_year_ago_date": "2025-12-24",
            "us2y": 4.12,
            "us2y_change_bps": -2.0,
            "us10y": 4.42,
            "us10y_change_bps": 3.0,
            "spread_2s10s_bps": 30.0,
            "spread_2s10s_change_bps": 5.0,
            "shape": "Normal",
            "source": "us_treasury_xml",
            "cache_status": "fresh",
            "age_seconds": 0,
        }

    async def fetch_fiscal_debt(self, *, force: bool = False) -> dict[str, Any]:
        return {
            "total_public_debt": 36_200_000_000_000.0,
            "total_public_debt_trillions": 36.2,
            "delta_billions": 12.4,
            "record_date": "2026-12-24",
            "history": [{"date": "2026-12-23", "value": 36.188}, {"date": "2026-12-24", "value": 36.2}],
            "source": "treasury_fiscal_data",
        }

    async def fetch_fed_rss(self, limit: int = 12) -> list[dict[str, Any]]:
        return [
            {
                "title": "Federal Reserve issues FOMC statement",
                "link": "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm",
                "publisher": "Federal Reserve (FOMC)",
                "published_at": "2026-12-09T19:00:00+00:00",
                "source": "fed_rss",
            }
        ]


def test_v6_endpoints_macro_compare_fred_wire_and_warm(tmp_path):
    cfg = Settings(
        db_path=str(tmp_path / "v6_int.db"),
        warm_token="secret-warm-token",
        env="production",
    )
    cache = TieredCacheStore(cfg.db_path)
    md = FakeMarketDataProvider(cfg)
    mn = FakeMacroNewsV6(cfg)
    fred = FakeFredClient(cfg, cache)
    app = create_app(cfg, market_data=md, macro_news=mn, fred_client=fred)
    client = TestClient(app)

    # 1. /api/macro returns full 11-tenor yield curve, scorecard, and US public debt
    r_macro = client.get("/api/macro")
    assert r_macro.status_code == 200
    dm = r_macro.json()
    assert len(dm["yield_curve"]["tenors"]) == 11
    assert dm["yield_curve"]["shape"] == "Normal"
    assert dm["fiscal_snapshot"]["total_public_debt_trillions"] == 36.2
    assert len(dm["scorecard"]) >= 6

    # 2. /api/compare with weighted basket + monthly rebalance
    r_cmp = client.get("/api/compare?left=BASKET:NVDA:50,MSFT:50&right=SPY&window=1Y&rebalance=monthly")
    assert r_cmp.status_code == 200
    dc = r_cmp.json()
    assert dc["rebalance"] == "monthly"
    assert dc["left"]["is_weighted"] is True
    assert dc["left"]["risk"]["sharpe_ratio"] is not None
    assert dc["left"]["risk"]["beta_vs_other"] is not None
    assert "a_drawdown_pct" in dc["series"][0]

    # 3. /api/compare with FRED:* Dual-Axis macro overlay
    r_fred = client.get("/api/compare?left=QQQ&right=FRED:DGS10&window=1Y")
    assert r_fred.status_code == 200
    df = r_fred.json()
    assert df["chart_mode"] == "dual_axis"
    assert df["macro_regime"] is not None
    assert df["macro_regime"]["fred_label"] == "US 10Y"

    # 4. /api/wire aggregates Fed + Markets cleanly with deduplication
    r_wire = client.get("/api/wire?category=all&tickers=AAPL")
    assert r_wire.status_code == 200
    dw = r_wire.json()
    assert any(i["category"] == "fed" for i in dw["items"])
    assert any(i["category"] == "markets" for i in dw["items"])

    # 5. /api/pulse includes RSP/SPY breadth, HYG/LQD credit, and 2Y sub-label
    r_pulse = client.get("/api/pulse")
    assert r_pulse.status_code == 200
    dp = r_pulse.json()
    assert "breadth_rsp_spy" in dp["regime_indicators"]
    assert "credit_hyg_lqd" in dp["regime_indicators"]
    t10 = next(t for t in dp["macro_tape"] if t["id"] == "US10Y")
    assert t10["us2y"] == 4.12
    assert t10["action"] == "macro_drawer"

    # 6. /api/internal/warm requires X-Warm-Token when WARM_TOKEN is configured
    assert client.post("/api/internal/warm").status_code == 403
    r_warm = client.post("/api/internal/warm", headers={"X-Warm-Token": "secret-warm-token"})
    assert r_warm.status_code == 200
    assert r_warm.json()["status"] == "warmed"

    # 7. Production docs remain 404 and CSP remains strict
    assert client.get("/docs").status_code == 404
    assert "default-src 'self'" in client.get("/healthz").headers["Content-Security-Policy"]
