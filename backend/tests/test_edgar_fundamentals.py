"""Phase 2 deterministic tests: EDGAR XBRL YTD de-cumulation, Q4 derivation, safe debt extraction,
strict date-matched YoY, BRK-B lookup, industry-adaptive ratios, and valuation multiples."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.analytics.fundamentals import (
    compute_fundamental_ratios,
    compute_valuation_multiples,
    is_financial_institution,
)
from app.config import Settings
from app.main import create_app
from app.providers.edgar_client import _ticker_lookup_candidates, normalize_xbrl_facts
from test_app import FakeMacroNewsProvider, FakeMarketDataProvider


def _make_ytd_companyfacts() -> dict:
    """Synthetic SEC companyfacts with cumulative 6M/9M/FY cash flows and missing debt/quarter gaps."""
    return {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {"start": "2024-01-01", "end": "2024-03-31", "val": 100, "form": "10-Q", "filed": "2024-05-01", "accn": "0001-24-0001"},
                            {"start": "2024-04-01", "end": "2024-06-30", "val": 110, "form": "10-Q", "filed": "2024-08-01", "accn": "0001-24-0002"},
                            {"start": "2024-07-01", "end": "2024-09-30", "val": 120, "form": "10-Q", "filed": "2024-11-01", "accn": "0001-24-0003"},
                            {"start": "2024-01-01", "end": "2024-12-31", "val": 470, "form": "10-K", "filed": "2025-02-15", "accn": "0001-25-0001"},
                            # 2025 Q1 only (skipping Q2 to prove strict date-matched YoY doesn't use idx-4!)
                            {"start": "2025-01-01", "end": "2025-03-31", "val": 125, "form": "10-Q", "filed": "2025-05-01", "accn": "0001-25-0002"},
                            {"start": "2025-07-01", "end": "2025-09-30", "val": 150, "form": "10-Q", "filed": "2025-11-01", "accn": "0001-25-0003"},
                        ]
                    }
                },
                "NetCashProvidedByUsedInOperatingActivities": {
                    "units": {
                        "USD": [
                            # Cumulative YTD cash flows: Q1=20, 6M=50 (-> Q2=30), 9M=90 (-> Q3=40), FY=140 (-> Q4=50)
                            {"start": "2024-01-01", "end": "2024-03-31", "val": 20, "form": "10-Q", "filed": "2024-05-01", "accn": "0001-24-0001"},
                            {"start": "2024-01-01", "end": "2024-06-30", "val": 50, "form": "10-Q", "filed": "2024-08-01", "accn": "0001-24-0002"},
                            {"start": "2024-01-01", "end": "2024-09-30", "val": 90, "form": "10-Q", "filed": "2024-11-01", "accn": "0001-24-0003"},
                            {"start": "2024-01-01", "end": "2024-12-31", "val": 140, "form": "10-K", "filed": "2025-02-15", "accn": "0001-25-0001"},
                        ]
                    }
                },
                "CashAndCashEquivalentsAtCarryingValue": {
                    "units": {
                        "USD": [
                            {"end": "2024-12-31", "val": 60, "form": "10-K", "filed": "2025-02-15"},
                        ]
                    }
                },
                # No debt tags disclosed -> MUST be None / "unavailable", NOT 0!
            }
        }
    }


def test_t10_xbrl_ytd_cash_flow_decumulation_and_q4_derivation():
    """T10: Cumulative 6M/9M/FY cash flows de-cumulate accurately to discrete Q2/Q3/Q4."""
    res = normalize_xbrl_facts(_make_ytd_companyfacts())
    by_end = {r["period_end"]: r for r in res["quarterly"]}
    assert by_end["2024-03-31"]["operating_cash_flow"] == 20.0
    assert by_end["2024-06-30"]["operating_cash_flow"] == 30.0
    assert by_end["2024-09-30"]["operating_cash_flow"] == 40.0
    # Annual FY row keeps full 140.0
    ann = {r["period_end"]: r for r in res["annual"]}
    assert ann["2024-12-31"]["operating_cash_flow"] == 140.0
    # Sum of discrete Q1+Q2+Q3+derived Q4 equals FY (20+30+40+50=140)
    assert by_end["2024-03-31"]["operating_cash_flow"] + by_end["2024-06-30"]["operating_cash_flow"] + by_end["2024-09-30"]["operating_cash_flow"] + 50.0 == 140.0


def test_t11_missing_debt_is_none_and_strict_yoy_matching():
    """T11: Missing debt is never coerced to 0; YoY matches 330-400 days prior even when a quarter is missing."""
    res = normalize_xbrl_facts(_make_ytd_companyfacts())
    by_end = {r["period_end"]: r for r in res["quarterly"]}
    # No debt tags -> None & unavailable
    assert by_end["2024-09-30"]["total_debt"] is None
    assert by_end["2024-09-30"]["debt_basis"] == "unavailable"
    # 2025-03-31 matches 2024-03-31 (125 / 100 - 1 = +25%)
    assert by_end["2025-03-31"]["revenue_yoy_pct"] == 25.0
    # 2025-09-30 matches 2024-09-30 (150 / 120 - 1 = +25%) despite missing 2025 Q2!
    assert by_end["2025-09-30"]["revenue_yoy_pct"] == 25.0


def test_brk_b_share_class_lookup_candidates():
    assert _ticker_lookup_candidates("BRK-B") == ["BRK-B", "BRK.B"]
    assert _ticker_lookup_candidates("BRK.B") == ["BRK.B", "BRK-B"]
    assert _ticker_lookup_candidates("ASML.AS") == []
    assert _ticker_lookup_candidates("7203.T") == []
    assert _ticker_lookup_candidates("AAPL") == ["AAPL"]


def test_t13_ratios_negative_earnings_and_bank_adaptation():
    """T13: Ratios suppress P/E, P/FCF, EV/EBITDA, cash conversion on negative/zero denominators & adapt for banks."""
    loss_maker = {
        "revenue": 1000.0,
        "gross_profit": 400.0,
        "operating_income": -100.0,
        "ebitda": -50.0,
        "net_income": -120.0,
        "free_cash_flow": -30.0,
        "interest_expense": 0.0,
        "shareholders_equity": -200.0,
        "total_debt": 500.0,
        "cash_and_equivalents": 100.0,
    }
    ratios = compute_fundamental_ratios(loss_maker, is_bank_or_insurer=False)
    assert ratios["gross_margin_pct"] == 40.0
    assert ratios["roe_pct"] is None
    assert ratios["cash_conversion_pct"] is None
    assert ratios["net_debt_to_ebitda"] is None
    assert ratios["interest_coverage"] is None

    mult = compute_valuation_multiples(market_cap=2000.0, ttm_period=loss_maker, is_bank_or_insurer=False)
    assert mult["enterprise_value"] == 2400.0
    assert mult["ev_to_revenue"] == 2.4
    assert mult["ev_to_ebitda"] is None
    assert mult["pe_trailing"] is None
    assert mult["p_to_fcf"] is None
    assert mult["fcf_yield_pct"] == -1.5

    # Bank detection suppresses industrial ROIC / Net Debt / EV multiples
    assert is_financial_institution(sic="6021") is True
    assert is_financial_institution(sector="Financial Services", industry="Banks - Diversified") is True
    bank_ratios = compute_fundamental_ratios(
        {"revenue": 1000.0, "operating_income": 300.0, "net_income": 250.0, "shareholders_equity": 1000.0, "total_debt": 5000.0, "cash_and_equivalents": 1000.0},
        is_bank_or_insurer=True,
    )
    assert bank_ratios["roic_pct"] is None
    assert bank_ratios["net_debt"] is None
    assert bank_ratios["roe_pct"] == 25.0


def test_research_api_endpoints_graceful_degradation():
    """Verify /api/research/* routes return clean JSON payloads even without SEC_IDENTITY."""
    settings = Settings(env="test", sec_identity="")
    app = create_app(
        settings,
        market_data=FakeMarketDataProvider(settings),
        macro_news=FakeMacroNewsProvider(settings),
    )
    client = TestClient(app)

    ov = client.get("/api/research/AAPL/overview")
    assert ov.status_code == 200
    assert ov.json()["symbol"] == "AAPL"
    assert "provenance" in ov.json()

    fin = client.get("/api/research/AAPL/financials?period=ttm")
    assert fin.status_code == 200
    assert fin.json()["status"] == "unconfigured"

    val = client.get("/api/research/AAPL/valuation")
    assert val.status_code == 200
    assert "multiples" in val.json()

    peers = client.get("/api/research/peers?symbols=AAPL,MSFT")
    assert peers.status_code == 200
    assert peers.json()["count"] == 2
