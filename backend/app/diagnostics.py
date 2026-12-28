"""Non-secret integration diagnostics for all 7 Market Pulse v7 data providers."""

from __future__ import annotations

from typing import Any

from .config import Settings
from .provenance import utc_now_iso


def build_diagnostics(settings: Settings) -> dict[str, Any]:
    """Return configuration & status diagnostics for all 7 integrations without exposing any secret values."""
    integrations = [
        {
            "id": "yahoo_finance",
            "name": "Yahoo Finance",
            "requires_key": False,
            "configured": True,
            "status": "configured",
            "notes": "Primary global OHLCV / adjusted-close market data feed (no API key required).",
        },
        {
            "id": "us_treasury",
            "name": "U.S. Treasury XML & Fiscal Data",
            "requires_key": False,
            "configured": True,
            "status": "configured",
            "notes": "Zero-key daily yield curve (1M–30Y) and national debt feeds.",
        },
        {
            "id": "twelvedata",
            "name": "Twelve Data",
            "requires_key": True,
            "configured": bool(getattr(settings, "twelvedata_api_key", "")),
            "status": "configured" if getattr(settings, "twelvedata_api_key", "") else "unconfigured",
            "notes": "Optional price-only fallback provider.",
        },
        {
            "id": "finnhub",
            "name": "Finnhub",
            "requires_key": True,
            "configured": bool(getattr(settings, "finnhub_api_key", "")),
            "status": "configured" if getattr(settings, "finnhub_api_key", "") else "unconfigured",
            "notes": "Optional market/company news & quote fallback.",
        },
        {
            "id": "fred",
            "name": "FRED (Federal Reserve Economic Data)",
            "requires_key": True,
            "configured": bool(getattr(settings, "fred_api_key", "")),
            "status": "configured" if getattr(settings, "fred_api_key", "") else "unconfigured",
            "notes": "Optional 8-domain macro series & historical FRED:* compare overlays.",
        },
        {
            "id": "sec_edgar",
            "name": "SEC EDGAR",
            "requires_key": True,
            "configured": bool(getattr(settings, "sec_identity", "")),
            "status": "configured" if getattr(settings, "sec_identity", "") else "unconfigured",
            "notes": "Optional live 10Y/20Q/TTM XBRL financials & filings (requires SEC_IDENTITY User-Agent).",
        },
        {
            "id": "gemini",
            "name": "Google Gemini",
            "requires_key": True,
            "configured": bool(getattr(settings, "gemini_api_key", "")),
            "status": "configured" if getattr(settings, "gemini_api_key", "") else "unconfigured",
            "notes": "Optional summary synthesis (deterministic summary always available as fallback).",
        },
    ]

    return {
        "version": "8.0.0",
        "generated_at": utc_now_iso(),
        "env": settings.env,
        "integrations": integrations,
        "configured_count": sum(1 for i in integrations if i["configured"]),
        "total_count": len(integrations),
    }
