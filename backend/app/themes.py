"""Built-in thematic baskets, sectors, global markets, and quick matchups."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThemeDefinition:
    key: str
    id: str
    name: str
    short_name: str
    description: str
    tickers: tuple[str, ...]


THEMES: dict[str, ThemeDefinition] = {
    "SAAS": ThemeDefinition(
        key="SAAS",
        id="THEME:SAAS",
        name="Cloud SaaS Leaders",
        short_name="SaaS",
        description="Equal-weight enterprise application and cloud software basket.",
        tickers=("CRM", "NOW", "WDAY", "SNOW", "DDOG", "CRWD", "HUBS", "TEAM"),
    ),
    "IAAS": ThemeDefinition(
        key="IAAS",
        id="THEME:IAAS",
        name="Cloud Hyperscalers & IaaS",
        short_name="IaaS",
        description="Equal-weight cloud infrastructure and hyperscale platform operators.",
        tickers=("MSFT", "AMZN", "GOOGL", "ORCL", "IBM", "NET"),
    ),
    "SEMIS": ThemeDefinition(
        key="SEMIS",
        id="THEME:SEMIS",
        name="Global Semiconductors",
        short_name="Semis",
        description="Equal-weight compute, foundry, networking, and wafer-equipment leaders.",
        tickers=("NVDA", "AVGO", "TSM", "AMD", "ASML", "TXN", "QCOM", "KLAC"),
    ),
    "MAG7": ThemeDefinition(
        key="MAG7",
        id="THEME:MAG7",
        name="Magnificent 7",
        short_name="Mag 7",
        description="Equal-weight US mega-cap technology and internet bellwethers.",
        tickers=("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA"),
    ),
    "BANKS": ThemeDefinition(
        key="BANKS",
        id="THEME:BANKS",
        name="Major US Banks & Financials",
        short_name="Banks",
        description="Equal-weight money-center banks, investment banks, and asset managers.",
        tickers=("JPM", "BAC", "WFC", "GS", "MS", "C", "SCHW", "BLK"),
    ),
    "GLOBAL_LEADERS": ThemeDefinition(
        key="GLOBAL_LEADERS",
        id="THEME:GLOBAL_LEADERS",
        name="Global Ex-US Leaders",
        short_name="Global Leaders",
        description="Equal-weight international blue chips across Europe, Japan, Hong Kong, and Canada.",
        tickers=("ASML.AS", "MC.PA", "SAP.DE", "7203.T", "AZN.L", "NESN.SW", "0700.HK", "RY.TO"),
    ),
}

US_GICS_SECTORS: list[dict[str, str]] = [
    {"symbol": "XLK", "name": "Technology", "short": "Tech"},
    {"symbol": "XLC", "name": "Communication Services", "short": "Comm Svcs"},
    {"symbol": "XLF", "name": "Financials", "short": "Financials"},
    {"symbol": "XLE", "name": "Energy", "short": "Energy"},
    {"symbol": "XLV", "name": "Health Care", "short": "Health Care"},
    {"symbol": "XLY", "name": "Consumer Discretionary", "short": "Cons Disc"},
    {"symbol": "XLP", "name": "Consumer Staples", "short": "Staples"},
    {"symbol": "XLI", "name": "Industrials", "short": "Industrials"},
    {"symbol": "XLB", "name": "Materials", "short": "Materials"},
    {"symbol": "XLU", "name": "Utilities", "short": "Utilities"},
    {"symbol": "XLRE", "name": "Real Estate", "short": "Real Estate"},
]

GLOBAL_MARKETS: list[dict[str, str]] = [
    {"symbol": "EWJ", "name": "Japan", "region": "APAC", "benchmark": "MSCI Japan ETF"},
    {"symbol": "EZU", "name": "Eurozone", "region": "Europe", "benchmark": "MSCI Eurozone ETF"},
    {"symbol": "EWU", "name": "United Kingdom", "region": "Europe", "benchmark": "MSCI UK ETF"},
    {"symbol": "EEM", "name": "Emerging Markets", "region": "EM", "benchmark": "MSCI EM ETF"},
]

QUICK_MATCHUPS: list[dict[str, str]] = [
    {
        "id": "saas-vs-iaas",
        "label": "SaaS vs. IaaS",
        "left": "THEME:SAAS",
        "right": "THEME:IAAS",
        "tagline": "App layer vs. cloud hyperscalers",
    },
    {
        "id": "semis-vs-saas",
        "label": "Semis vs. SaaS",
        "left": "THEME:SEMIS",
        "right": "THEME:SAAS",
        "tagline": "AI silicon vs. enterprise software",
    },
    {
        "id": "mag7-vs-spy",
        "label": "Mag 7 vs. SPY",
        "left": "THEME:MAG7",
        "right": "SPY",
        "tagline": "Mega-cap leadership vs. S&P 500",
    },
    {
        "id": "global-exus-vs-spy",
        "label": "Global Ex-US vs. SPY",
        "left": "VXUS",
        "right": "SPY",
        "tagline": "International equities vs. US broad market",
    },
    {
        "id": "gold-vs-tlt",
        "label": "Gold vs. 20Y Treasuries",
        "left": "GLD",
        "right": "TLT",
        "tagline": "Hard-asset hedge vs. long duration",
    },
]
