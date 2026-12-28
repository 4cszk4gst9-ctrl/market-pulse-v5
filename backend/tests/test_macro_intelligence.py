"""Phase 4 tests: 8-domain macro catalog, debt distinction, /api/diagnostics zero-secret-leak, and wire disclosure tiers."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.macro_series import FRED_SERIES, MACRO_DOMAINS, list_macro_domains
from app.main import create_app
from test_app import FakeMacroNewsProvider, FakeMarketDataProvider


def test_eight_macro_domains_populated_and_debt_distinguished():
    """All 8 macro domains have curated series, and Total Public Debt is distinct from Debt Held by Public."""
    assert len(MACRO_DOMAINS) == 8
    grouped = list_macro_domains()
    for domain in MACRO_DOMAINS:
        assert domain in grouped
        assert len(grouped[domain]) >= 1, f"Domain {domain} is empty"
    assert "GFDEBTN" in FRED_SERIES
    assert "FYGFDPUN" in FRED_SERIES
    assert FRED_SERIES["GFDEBTN"].fred_id != FRED_SERIES["FYGFDPUN"].fred_id


def test_diagnostics_reports_all_8_integrations_without_secret_leaks():
    """GET /api/diagnostics reports all 8 integrations and never leaks secret values."""
    secret_fred = "super_secret_fred_key_98765"
    secret_gemini = "super_secret_gemini_key_54321"
    settings = Settings(
        env="test",
        fred_api_key=secret_fred,
        gemini_api_key=secret_gemini,
        sec_identity="MarketPulse test@example.com",
    )
    app = create_app(
        settings,
        market_data=FakeMarketDataProvider(settings),
        macro_news=FakeMacroNewsProvider(settings),
    )
    client = TestClient(app)
    resp = client.get("/api/diagnostics")
    assert resp.status_code == 200
    raw = resp.text
    assert secret_fred not in raw
    assert secret_gemini not in raw

    data = resp.json()
    assert data["version"] == "8.2.0"
    assert data["total_count"] == 8
    by_id = {i["id"]: i for i in data["integrations"]}
    assert by_id["yahoo_finance"]["configured"] is True
    assert by_id["us_treasury"]["configured"] is True
    assert by_id["fred"]["configured"] is True
    assert by_id["gemini"]["configured"] is True
    assert by_id["sec_edgar"]["configured"] is True
    assert by_id["twelvedata"]["configured"] is False
    assert by_id["finnhub"]["configured"] is False


def test_macro_endpoint_returns_domains():
    settings = Settings(env="test", fred_api_key="")
    app = create_app(
        settings,
        market_data=FakeMarketDataProvider(settings),
        macro_news=FakeMacroNewsProvider(settings),
    )
    client = TestClient(app)
    resp = client.get("/api/macro")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["domain_order"]) == 8
    assert set(body["domain_order"]) == set(body["domains"].keys())
