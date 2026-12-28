"""Comprehensive pytest suite for Market Pulse v5 backend."""

from __future__ import annotations

import asyncio
import sys
import time
from datetime import date, timedelta
from typing import Any, Optional

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import PulseStore
from app.main import create_app
from app.providers.http_client import AsyncHTTPClient
from app.providers.macro_news import MacroNewsProvider
from app.providers.market_data import (
    MarketDataProvider,
    get_currency_symbol,
    to_stooq_symbol,
    to_twelvedata_symbol,
)
from app.security import hash_pin, verify_pin


def _make_history(
    days: int = 320,
    start_price: float = 100.0,
    drift: float = 0.0005,
    wave: float = 0.015,
    skip_weekdays: Optional[set[int]] = None,
) -> list[dict[str, Any]]:
    """Generate deterministic multi-session daily OHLCV bars."""
    out: list[dict[str, Any]] = []
    cur_date = date(2025, 1, 2)
    px = start_price
    idx = 0
    while len(out) < days:
        if cur_date.weekday() < 5 and (not skip_weekdays or cur_date.weekday() not in skip_weekdays):
            step = drift + (wave if idx % 7 == 0 else (-wave * 0.6 if idx % 5 == 0 else 0.001))
            px = max(1.0, px * (1.0 + step))
            out.append(
                {
                    "date": cur_date.isoformat(),
                    "open": round(px * 0.995, 4),
                    "high": round(px * 1.01, 4),
                    "low": round(px * 0.99, 4),
                    "close": round(px, 4),
                    "adj_close": round(px, 4),
                    "volume": 1_000_000 + idx * 100,
                }
            )
            idx += 1
        cur_date += timedelta(days=1)
    return out


class FakeMarketDataProvider(MarketDataProvider):
    """Deterministic in-memory market data stub for fast, offline-safe tests."""

    def __init__(self, settings: Settings) -> None:
        super().__init__(AsyncHTTPClient(), settings)
        from unittest.mock import AsyncMock
        self.http.get_json = AsyncMock(return_value=(503,None))
        self.fetch_calls = 0

    async def fetch_chart(
        self,
        symbol: str,
        *,
        range_str: str = "3y",
        interval: str = "1d",
        ttl_seconds: float = 180.0,
    ) -> Optional[dict[str, Any]]:
        self.fetch_calls += 1
        sym = symbol.upper()
        currency = "USD"
        exchange = "NYSE Arca"
        name = f"{sym} Corp"
        skip_wd: Optional[set[int]] = None
        drift = 0.0006
        wave = 0.012
        start = 100.0

        if sym.endswith(".T"):
            currency = "JPY"
            exchange = "Tokyo"
            name = "Toyota Motor Corp"
            start = 2800.0
            skip_wd = {0}  # Simulate holiday gap on Mondays to exercise ffill(limit=2)
        elif sym.endswith(".AS"):
            currency = "EUR"
            exchange = "Amsterdam"
            name = "ASML Holding N.V."
            start = 720.0
            drift = 0.0009
        elif sym.endswith(".L"):
            currency = "GBP"
            exchange = "London"
            name = "AstraZeneca PLC"
            start = 115.0
        elif sym.endswith(".TO"):
            currency = "CAD"
            exchange = "Toronto"
            name = "Royal Bank of Canada"
            start = 160.0
        elif sym.endswith(".HK"):
            currency = "HKD"
            exchange = "HKSE"
            name = "Tencent Holdings"
            start = 380.0
        elif sym == "^VIX":
            start = 15.2
            drift = -0.0001
            wave = 0.03
        elif sym == "TLT":
            drift = -0.0002
            wave = -0.012

        # Distinct per-symbol deterministic drift so rankings and correlations are non-trivial
        seed_offset = (sum(ord(c) for c in sym) % 9 - 4) * 0.00015
        history = _make_history(days=320, start_price=start, drift=drift + seed_offset, wave=wave, skip_weekdays=skip_wd)
        price = history[-1]["close"]
        prev = history[-2]["close"]
        chg = round(price - prev, 4)
        chg_pct = round(((price / prev) - 1.0) * 100.0, 2)
        return {
            "symbol": sym,
            "name": name,
            "exchange": exchange,
            "quote_type": "EQUITY",
            "currency": currency,
            "currency_symbol": get_currency_symbol(currency),
            "price": price,
            "previous_close": prev,
            "change": chg,
            "change_pct": chg_pct,
            "fifty_two_week_high": round(max(b["high"] for b in history[-252:]), 4),
            "fifty_two_week_low": round(min(b["low"] for b in history[-252:]), 4),
            "volume": 2_500_000,
            "returns": {"1D": chg_pct, "1W": 1.4, "1M": 3.2, "3M": 6.5, "YTD": 9.8, "1Y": 14.2, "3Y": None},
            "history": history,
            "source": "fake_test",
            "as_of": history[-1]["date"],
        }

    async def fetch_fundamentals(self, symbol: str) -> dict[str, Any]:
        return {
            "market_cap": 250_000_000_000.0,
            "pe_ratio": 24.5,
            "forward_pe": 21.2,
            "dividend_yield": 1.35,
            "next_earnings": "2027-02-04",
            "sector": "Technology",
            "industry": "Semiconductors",
        }


class FakeMacroNewsProvider(MacroNewsProvider):
    def __init__(self, settings: Settings) -> None:
        super().__init__(AsyncHTTPClient(), settings)
        from unittest.mock import AsyncMock
        self.http.get_json = AsyncMock(return_value=(503,None))

    async def fetch_treasury_yields(self) -> dict[str, Any]:
        return {
            "us2y": 4.12,
            "us2y_change_bps": -2.0,
            "us10y": 4.42,
            "us10y_change_bps": 3.0,
            "spread_2s10s_bps": 30.0,
            "spread_2s10s_change_bps": 5.0,
            "as_of": "2026-12-24",
            "source": "us_treasury_xml",
        }

    async def fetch_macro_catalysts(self, today: Optional[date] = None) -> list[dict[str, Any]]:
        return [
            {"event": "CPI Inflation Report", "category": "CPI", "date": "2027-01-13", "days_until": 16, "source": "BLS Live Schedule"},
            {"event": "FOMC Rate Decision", "category": "FOMC", "date": "2027-01-27", "days_until": 30, "source": "Federal Reserve"},
            {"event": "PCE Price Index", "category": "PCE", "date": "2027-01-29", "days_until": 32, "source": "BEA Schedule"},
        ]

    async def fetch_news(self, symbol: str, company_name: str, limit: int = 8) -> list[dict[str, Any]]:
        return [
            {
                "title": f"{company_name} ({symbol}) posts quarterly update",
                "link": f"https://example.com/news/{symbol}",
                "publisher": "Reuters",
                "published_at": "2026-12-27T14:00:00+00:00",
                "source": "yahoo_rss",
            }
        ]

    async def fetch_sec_filings(self, symbol: str, limit: int = 6) -> list[dict[str, Any]]:
        if "." in symbol:
            return []
        return [
            {
                "form": "8-K",
                "filing_date": "2026-12-18",
                "description": "Current Report",
                "link": "https://www.sec.gov/Archives/edgar/data/320193/example.htm",
            }
        ]


def _build_test_client(tmp_path, **settings_kwargs):
    cfg = Settings(db_path=str(tmp_path / "test_pulse.db"), **settings_kwargs)
    md = FakeMarketDataProvider(cfg)
    mn = FakeMacroNewsProvider(cfg)
    app = create_app(cfg, market_data=md, macro_news=mn)
    return TestClient(app), app, md


# ---------------------------------------------------------------------------
# 1. Market Pulse (Zero Assumed Portfolio)
# ---------------------------------------------------------------------------
def test_market_pulse_structure_and_zero_portfolio(tmp_path):
    client, _, _ = _build_test_client(tmp_path)
    resp = client.get("/api/pulse")
    assert resp.status_code == 200
    data = resp.json()

    # Zero assumed portfolio fields anywhere in payload
    forbidden_keys = {"portfolio", "holdings", "positions", "cost_basis", "pnl", "net_worth", "account_value"}
    assert forbidden_keys.isdisjoint(set(data.keys()))
    raw_text = str(data).lower()
    assert "portfolio" not in raw_text

    # 9-tile Macro Tape Strip
    assert len(data["macro_tape"]) == 9
    tape_ids = [t["id"] for t in data["macro_tape"]]
    assert tape_ids == ["SPY", "QQQ", "IWM", "US10Y", "2S10S", "^VIX", "CL=F", "GC=F", "DX-Y.NYB"]

    # Market Mood & 30s bullets & catalysts
    assert data["market_mood"]["label"] in {"Risk-On", "Neutral / Mixed", "Risk-Off"}
    bullets = data["market_in_30_seconds"]["bullets"]
    assert 3 <= len(bullets) <= 4
    assert data["market_in_30_seconds"]["mode"] == "deterministic"
    assert len(data["upcoming_catalysts"]) >= 3

    # 11 US GICS sectors + 8 Global markets + 5 Quick Research Matchups
    assert len(data["sectors"]) == 11
    assert len(data["global_markets"]) == 8
    assert [g["symbol"] for g in data["global_markets"]] == ["EWC", "INDA", "MCHI", "EWZ", "EWJ", "EZU", "EWU", "EEM"]
    assert len(data["quick_matchups"]) == 5


# ---------------------------------------------------------------------------
# 2. Global International Search + Local Currencies + Tearsheet
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_global_search_filters_crypto_and_formats_local_currencies():
    cfg = Settings()
    http = AsyncHTTPClient()
    md = MarketDataProvider(http, cfg)

    async def fake_get_json(url: str, **kwargs):
        return 200, {
            "quotes": [
                {"symbol": "7203.T", "longname": "Toyota Motor Corporation", "exchDisp": "Tokyo", "quoteType": "EQUITY"},
                {"symbol": "ASML.AS", "longname": "ASML Holding N.V.", "exchDisp": "Amsterdam", "quoteType": "EQUITY"},
                {"symbol": "AZN.L", "longname": "AstraZeneca PLC", "exchDisp": "London", "quoteType": "EQUITY"},
                {"symbol": "RY.TO", "longname": "Royal Bank of Canada", "exchDisp": "Toronto", "quoteType": "EQUITY"},
                {"symbol": "0700.HK", "longname": "Tencent Holdings", "exchDisp": "HKSE", "quoteType": "EQUITY"},
                {"symbol": "BTC-USD", "longname": "Bitcoin USD", "exchDisp": "CCC", "quoteType": "CRYPTOCURRENCY"},
            ]
        }

    http.get_json = fake_get_json  # type: ignore[method-assign]

    # General query filters out crypto clutter
    res = await md.search_symbols("Toyota")
    syms = [r["symbol"] for r in res]
    assert "7203.T" in syms
    assert "ASML.AS" in syms
    assert "BTC-USD" not in syms

    by_sym = {r["symbol"]: r for r in res}
    assert by_sym["7203.T"]["currency_symbol"] == "¥"
    assert by_sym["ASML.AS"]["currency_symbol"] == "€"
    assert by_sym["AZN.L"]["currency_symbol"] == "£"
    assert by_sym["RY.TO"]["currency_symbol"] == "C$"
    assert by_sym["0700.HK"]["currency_symbol"] == "HK$"

    # Exact crypto symbol typed explicitly IS allowed
    res_exact = await md.search_symbols("BTC-USD")
    assert any(r["symbol"] == "BTC-USD" for r in res_exact)


def test_tearsheet_international_local_currency(tmp_path):
    client, _, _ = _build_test_client(tmp_path)
    resp = client.get("/api/tearsheet/7203.T")
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "7203.T"
    assert body["currency"] == "JPY"
    assert body["currency_symbol"] == "¥"
    assert body["range_52w"]["low"] < body["range_52w"]["high"]
    assert len(body["history"]) > 200
    assert len(body["news"]) == 1
    assert body["sec_filings"] == []  # Non-US equity skips SEC EDGAR


def test_yahoo_gbp_pence_normalization():
    cfg = Settings()
    md = MarketDataProvider(AsyncHTTPClient(), cfg)
    sample = {
        "meta": {
            "symbol": "AZN.L",
            "longName": "AstraZeneca PLC",
            "currency": "GBp",
            "regularMarketPrice": 11500.0,
            "previousClose": 11400.0,
            "fiftyTwoWeekHigh": 13000.0,
            "fiftyTwoWeekLow": 9800.0,
        },
        "timestamp": [1735689600, 1735776000],
        "indicators": {"quote": [{"close": [11400.0, 11500.0], "open": [11350.0, 11420.0], "high": [11450.0, 11550.0], "low": [11300.0, 11400.0], "volume": [1000, 1200]}]},
    }
    parsed = md._parse_yahoo_chart("AZN.L", sample, "yahoo:query1")
    assert parsed is not None
    assert parsed["currency"] == "GBP"
    assert parsed["currency_symbol"] == "£"
    assert parsed["price"] == 115.0
    assert parsed["fifty_two_week_high"] == 130.0


# ---------------------------------------------------------------------------
# 3. Compare: Single, Theme, Custom Basket, Mixed-Currency, No Scipy
# ---------------------------------------------------------------------------
def test_compare_single_theme_custom_and_mixed_currency(tmp_path):
    assert "scipy" not in sys.modules
    client, _, _ = _build_test_client(tmp_path)

    # Single ticker vs single ticker
    r1 = client.get("/api/compare?left=AAPL&right=SPY&window=1Y")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["series"][0]["a_growth_10k"] == 10000.0
    assert d1["series"][0]["b_growth_10k"] == 10000.0
    assert d1["correlation"]["spearman"] is not None
    assert d1["correlation"]["pearson"] is not None
    assert d1["big_move_stress"]["on_a_biggest_down_days"]["count"] >= 2
    assert d1["mixed_currency"] is False
    assert "scipy" not in sys.modules

    # Theme vs Theme with ranked constituents
    r2 = client.get("/api/compare?left=THEME:SAAS&right=THEME:IAAS&window=1Y")
    assert r2.status_code == 200
    d2 = r2.json()
    assert len(d2["left"]["constituents"]) == 8
    assert len(d2["right"]["constituents"]) == 6
    # Constituents sorted descending by window_return_pct
    rets = [c["window_return_pct"] for c in d2["left"]["constituents"]]
    assert rets == sorted(rets, reverse=True)

    # Custom mixed-currency basket with cross-exchange ffill(limit=2)
    r3 = client.get("/api/compare?left=BASKET:7203.T,ASML.AS,AZN.L&right=SPY&window=6M")
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["mixed_currency"] is True
    assert d3["mixed_currency_disclosure"] is not None
    assert "JPY" in d3["currencies"] and "EUR" in d3["currencies"] and "USD" in d3["currencies"]
    assert len(d3["left"]["constituents"]) == 3
    assert d3["sessions"] > 100


# ---------------------------------------------------------------------------
# 4. SQLite Cold-Start + SWR + Request Coalescing
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sqlite_cold_start_and_stale_while_revalidate(tmp_path):
    db_file = str(tmp_path / "cold_start.db")
    store = PulseStore(db_file)
    old_payload = {
        "generated_at": "2026-12-27T00:00:00+00:00",
        "macro_tape": [],
        "market_mood": {"label": "Neutral / Mixed", "tone": "neutral", "score": 50, "drivers": []},
        "market_in_30_seconds": {"bullets": ["Cached cold-start bullet."], "mode": "deterministic"},
        "upcoming_catalysts": [],
        "sectors": [],
        "global_markets": [],
        "quick_matchups": [],
        "treasury_yields": {},
    }
    # Persist a snapshot aged 600s (> pulse_ttl_seconds=300, < pulse_stale_seconds)
    store.save_pulse(old_payload, fetched_at=time.time() - 600)

    cfg = Settings(
        db_path=db_file,
        pulse_ttl_seconds=300,
        pulse_offhours_ttl_seconds=300,
        pulse_stale_seconds=86400,
    )
    md = FakeMarketDataProvider(cfg)
    mn = FakeMacroNewsProvider(cfg)
    app = create_app(cfg, market_data=md, macro_news=mn)

    # Cold-start returns persisted SQLite snapshot immediately with stale_while_revalidate
    pulse = await app.state.pulse_service.get_pulse()
    assert pulse["cache_status"] == "stale_while_revalidate"
    assert pulse["market_in_30_seconds"]["bullets"] == ["Cached cold-start bullet."]

    # Allow background refresh task to finish and update SQLite
    await asyncio.wait_for(app.state.pulse_service._bg_task, timeout=5)
    fresh = await app.state.pulse_service.get_pulse()
    assert fresh["cache_status"] == "fresh"
    assert len(fresh["macro_tape"]) == 9


# ---------------------------------------------------------------------------
# 5. Twelve Data, Finnhub, and Stooq Global Fallbacks
# ---------------------------------------------------------------------------
def test_stooq_and_twelvedata_global_suffix_mapping():
    assert to_stooq_symbol("AAPL") == "aapl.us"
    assert to_stooq_symbol("BRK.B") == "brk-b.us"
    assert to_stooq_symbol("7203.T") == "7203.jp"
    assert to_stooq_symbol("AZN.L") == "azn.uk"
    assert to_stooq_symbol("SAP.DE") == "sap.de"
    assert to_stooq_symbol("ASML.AS") == "asml.nl"
    assert to_stooq_symbol("MC.PA") == "mc.fr"
    assert to_stooq_symbol("NESN.SW") == "nesn.ch"
    assert to_stooq_symbol("0700.HK") == "700.hk"
    assert to_stooq_symbol("RY.TO") == "ry.ca"
    assert to_stooq_symbol("BHP.AX") == "bhp.au"

    assert to_twelvedata_symbol("7203.T") == ("7203", "TSE")
    assert to_twelvedata_symbol("ASML.AS") == ("ASML", "XAMS")
    assert to_twelvedata_symbol("AAPL") == ("AAPL", None)


@pytest.mark.asyncio
async def test_twelvedata_stooq_and_finnhub_fallbacks():
    cfg = Settings(twelvedata_api_key="demo_td_key", finnhub_api_key="demo_fh_key")
    http = AsyncHTTPClient()
    md = MarketDataProvider(http, cfg)

    async def mock_get_json(url: str, **kwargs):
        if "finance.yahoo.com" in url:
            return 503, None
        if "api.twelvedata.com" in url:
            return 200, {
                "meta": {"symbol": "ASML", "exchange": "XAMS", "currency": "EUR", "type": "Common Stock"},
                "values": [
                    {"datetime": "2026-12-24", "open": "740", "high": "755", "low": "738", "close": "750", "volume": "500000"},
                    {"datetime": "2026-12-23", "open": "730", "high": "742", "low": "728", "close": "740", "volume": "480000"},
                ],
            }
        if "finnhub.io" in url:
            return 200, {
                "result": [
                    {"symbol": "SAP.DE", "displaySymbol": "SAP.DE", "description": "SAP SE", "type": "Common Stock"},
                ]
            }
        return 404, None

    http.get_json = mock_get_json  # type: ignore[method-assign]

    # Twelve Data fallback when Yahoo fails
    chart = await md.fetch_chart("ASML.AS")
    assert chart is not None
    assert chart["source"] == "twelvedata"
    assert chart["currency"] == "EUR"
    assert chart["price"] == 750.0

    # Finnhub fallback when Yahoo search fails
    search_res = await md.search_symbols("SAP")
    assert len(search_res) == 1
    assert search_res[0]["symbol"] == "SAP.DE"
    assert search_res[0]["source"] == "finnhub"

    # Stooq CSV fallback when both Yahoo and Twelve Data fail
    cfg_no_td = Settings(twelvedata_api_key="")
    md_stooq = MarketDataProvider(http, cfg_no_td)

    async def mock_get_text(url: str, **kwargs):
        assert "stooq.com" in url and "7203.jp" in url
        return 200, (
            "Date,Open,High,Low,Close,Volume\n"
            "2026-12-23,2800,2850,2790,2830,1000000\n"
            "2026-12-24,2835,2890,2820,2880,1100000\n"
        )

    http.get_text = mock_get_text  # type: ignore[method-assign]
    stooq_chart = await md_stooq.fetch_chart("7203.T")
    assert stooq_chart is not None
    assert stooq_chart["source"] == "stooq"
    assert stooq_chart["currency"] == "JPY"
    assert stooq_chart["price"] == 2880.0


# ---------------------------------------------------------------------------
# 6. Security Controls: PIN Gate, Lockout, Rate Limit, Regex, CSP, Prod Docs 404
# ---------------------------------------------------------------------------
def test_security_pin_gate_and_lockout(tmp_path):
    pin_hash = hash_pin("246810", iterations=100_000)
    assert verify_pin("246810", pin_hash)
    assert not verify_pin("000000", pin_hash)

    client, _, _ = _build_test_client(
        tmp_path,
        app_access_pin_hash=pin_hash,
        session_secret="super-secret-test-key",
        trusted_proxy_header="X-Forwarded-For",
    )

    # Unauthenticated request blocked with 401
    r = client.get("/api/pulse", headers={"X-Forwarded-For": "203.0.113.10"})
    assert r.status_code == 401

    # /healthz remains accessible for Cloud Run health probes
    assert client.get("/healthz").status_code == 200

    # 5 bad PIN attempts trigger 429 lockout for that IP
    for i in range(4):
        bad = client.post("/api/auth/login", json={"pin": "999999"}, headers={"X-Forwarded-For": "203.0.113.10"})
        assert bad.status_code == 401
    locked = client.post("/api/auth/login", json={"pin": "999999"}, headers={"X-Forwarded-For": "203.0.113.10"})
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers

    # Different IP can still authenticate with valid PIN
    ok = client.post("/api/auth/login", json={"pin": "246810"}, headers={"X-Forwarded-For": "203.0.113.20"})
    assert ok.status_code == 200
    assert "mpv5_session" in ok.cookies

    # Authenticated request succeeds
    authed = client.get("/api/pulse", headers={"X-Forwarded-For": "203.0.113.20"})
    assert authed.status_code == 200

    # Logout clears cookie
    client.post("/api/auth/logout", headers={"X-Forwarded-For": "203.0.113.20"})
    after_logout = client.get("/api/pulse", headers={"X-Forwarded-For": "203.0.113.20"})
    assert after_logout.status_code == 401


def test_security_rate_limit_bad_regex_csp_and_prod_docs_404(tmp_path):
    client, _, _ = _build_test_client(
        tmp_path,
        env="production",
        rate_limit_per_min=5,
        trusted_proxy_header="X-Forwarded-For",
    )

    # Production docs return 404
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    # Strict CSP header present with zero external font CDNs
    h = client.get("/healthz")
    csp = h.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "font-src 'self'" in csp
    assert "fonts.googleapis" not in csp

    # Unknown /api/* returns JSON 404
    r404 = client.get("/api/nonexistent/route", headers={"X-Forwarded-For": "198.51.100.1"})
    assert r404.status_code == 404
    assert r404.headers["content-type"].startswith("application/json")

    # Bad ticker / basket regex rejected with 400
    bad1 = client.get("/api/tearsheet/AAPL;rm-rf", headers={"X-Forwarded-For": "198.51.100.2"})
    assert bad1.status_code == 400

    too_many = ",".join(f"T{i}" for i in range(16))
    bad2 = client.get(f"/api/compare?left=BASKET:{too_many}&right=SPY", headers={"X-Forwarded-For": "198.51.100.2"})
    assert bad2.status_code == 400

    bad3 = client.get("/api/compare?left=THEME:UNKNOWN&right=SPY", headers={"X-Forwarded-For": "198.51.100.2"})
    assert bad3.status_code == 400

    # Per-IP rate limit enforced at 5 req/min -> 6th returns 429
    ip_hdr = {"X-Forwarded-For": "198.51.100.99"}
    for _ in range(5):
        resp = client.get("/api/themes", headers=ip_hdr)
        assert resp.status_code == 200
    limited = client.get("/api/themes", headers=ip_hdr)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
