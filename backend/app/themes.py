"""Built-in thematic baskets (18 themes preserving all 6 legacy IDs), sectors, global markets, and quick matchups.

All thematic baskets are retrospective current-membership indices; backtests carry
an explicit survivorship-bias disclosure and distinguish pure-play vs. diversified holdings.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SURVIVORSHIP_DISCLOSURE = (
    "Retrospective current-membership basket: historical backtests apply today's selected constituents "
    "backward and are subject to survivorship and selection bias."
)


@dataclass(frozen=True)
class ThemeDefinition:
    key: str
    id: str
    name: str
    short_name: str
    description: str
    tickers: tuple[str, ...]
    category: str = "Technology"
    criteria: str = "Equal-weight representative liquid leaders."
    pure_play: tuple[str, ...] = field(default_factory=tuple)
    diversified: tuple[str, ...] = field(default_factory=tuple)
    survivorship_disclosure: str = SURVIVORSHIP_DISCLOSURE


THEMES: dict[str, ThemeDefinition] = {
    # --- 6 Preserved Legacy Themes ---
    "SAAS": ThemeDefinition(
        key="SAAS",
        id="THEME:SAAS",
        name="Cloud SaaS Leaders",
        short_name="SaaS",
        description="Equal-weight enterprise application and cloud software basket.",
        tickers=("CRM", "NOW", "WDAY", "SNOW", "DDOG", "CRWD", "HUBS", "TEAM"),
        category="Software & Cloud",
        criteria="US-listed subscription cloud software platforms with primary recurring SaaS revenue.",
        pure_play=("CRM", "NOW", "WDAY", "SNOW", "DDOG", "CRWD", "HUBS", "TEAM"),
    ),
    "IAAS": ThemeDefinition(
        key="IAAS",
        id="THEME:IAAS",
        name="Cloud Hyperscalers & IaaS",
        short_name="IaaS",
        description="Equal-weight cloud infrastructure and hyperscale platform operators.",
        tickers=("MSFT", "AMZN", "GOOGL", "ORCL", "IBM", "NET"),
        category="Software & Cloud",
        criteria="Major public cloud infrastructure, edge compute, and hyperscale data-center platforms.",
        pure_play=("NET", "ORCL"),
        diversified=("MSFT", "AMZN", "GOOGL", "IBM"),
    ),
    "SEMIS": ThemeDefinition(
        key="SEMIS",
        id="THEME:SEMIS",
        name="Global Semiconductors",
        short_name="Semis",
        description="Equal-weight compute, foundry, networking, and wafer-equipment leaders.",
        tickers=("NVDA", "AVGO", "TSM", "AMD", "ASML", "TXN", "QCOM", "KLAC"),
        category="Semiconductors & AI",
        criteria="Core logic, foundry, analog, and semiconductor manufacturing equipment leaders.",
        pure_play=("NVDA", "TSM", "AMD", "ASML", "TXN", "QCOM", "KLAC"),
        diversified=("AVGO",),
    ),
    "MAG7": ThemeDefinition(
        key="MAG7",
        id="THEME:MAG7",
        name="Magnificent 7",
        short_name="Mag 7",
        description="Equal-weight US mega-cap technology and internet bellwethers.",
        tickers=("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA"),
        category="Large-Cap Leadership",
        criteria="Widely followed cohort of seven US mega-cap platform leaders.",
        diversified=("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA"),
    ),
    "BANKS": ThemeDefinition(
        key="BANKS",
        id="THEME:BANKS",
        name="Major US Banks & Financials",
        short_name="Banks",
        description="Equal-weight money-center banks, investment banks, and asset managers.",
        tickers=("JPM", "BAC", "WFC", "GS", "MS", "C", "SCHW", "BLK"),
        category="Financials",
        criteria="Systemically important US banks, brokerages, and institutional asset managers.",
        pure_play=("JPM", "BAC", "WFC", "GS", "MS", "C"),
        diversified=("SCHW", "BLK"),
    ),
    "GLOBAL_LEADERS": ThemeDefinition(
        key="GLOBAL_LEADERS",
        id="THEME:GLOBAL_LEADERS",
        name="Global Ex-US Leaders",
        short_name="Global Leaders",
        description="Equal-weight international blue chips across Europe, Japan, Hong Kong, and Canada.",
        tickers=("ASML.AS", "MC.PA", "SAP.DE", "7203.T", "AZN.L", "NESN.SW", "0700.HK", "RY.TO"),
        category="Global & Regional",
        criteria="Flagship ex-US large-cap listings in local currency across major developed/EM exchanges.",
        diversified=("ASML.AS", "MC.PA", "SAP.DE", "7203.T", "AZN.L", "NESN.SW", "0700.HK", "RY.TO"),
    ),
    # --- 12 New Institutional Themes ---
    "CYBER": ThemeDefinition(
        key="CYBER",
        id="THEME:CYBER",
        name="Cybersecurity",
        short_name="Cyber",
        description="Equal-weight endpoint, zero-trust, identity, and cloud security leaders.",
        tickers=("CRWD", "PANW", "FTNT", "ZS", "OKTA", "S"),
        category="Software & Cloud",
        criteria="Pure-play enterprise cybersecurity software and network-security appliance vendors.",
        pure_play=("CRWD", "PANW", "FTNT", "ZS", "OKTA", "S"),
    ),
    "AI_INFRA": ThemeDefinition(
        key="AI_INFRA",
        id="THEME:AI_INFRA",
        name="AI Infrastructure",
        short_name="AI Infra",
        description="Equal-weight GPU, networking, server, and cooling enablers for AI workloads.",
        tickers=("NVDA", "AVGO", "ANET", "MRVL", "VRT", "SMCI", "AMD"),
        category="Semiconductors & AI",
        criteria="High-bandwidth compute, Ethernet switching, custom ASIC, and thermal infrastructure suppliers.",
        pure_play=("NVDA", "ANET", "MRVL", "VRT", "SMCI", "AMD"),
        diversified=("AVGO",),
    ),
    "DATACENTER_POWER": ThemeDefinition(
        key="DATACENTER_POWER",
        id="THEME:DATACENTER_POWER",
        name="Data Centers & Power Infrastructure",
        short_name="DC & Power",
        description="Equal-weight colocation REITs, electrical equipment, and grid/nuclear power producers.",
        tickers=("EQIX", "DLR", "ETN", "PWR", "VST", "CEG", "GEV"),
        category="Infrastructure & Energy",
        criteria="Real estate, electrical switchgear, grid engineering, and baseload generation serving data centers.",
        pure_play=("EQIX", "DLR"),
        diversified=("ETN", "PWR", "VST", "CEG", "GEV"),
    ),
    "TELECOM": ThemeDefinition(
        key="TELECOM",
        id="THEME:TELECOM",
        name="Telecommunications & Towers",
        short_name="Telecom",
        description="Equal-weight wireless carriers and neutral-host tower infrastructure operators.",
        tickers=("VZ", "T", "TMUS", "AMT", "CCI", "SBAC"),
        category="Communications",
        criteria="Major US wireless telecom carriers and wireless cell-tower REITs.",
        pure_play=("VZ", "T", "TMUS", "AMT", "CCI", "SBAC"),
    ),
    "MEDIA": ThemeDefinition(
        key="MEDIA",
        id="THEME:MEDIA",
        name="Media & Entertainment",
        short_name="Media",
        description="Equal-weight streaming, studio, live events, and digital-advertising platforms.",
        tickers=("NFLX", "DIS", "META", "SPOT", "LYV", "CMCSA"),
        category="Communications",
        criteria="Scaled consumer media, streaming subscription, and live-entertainment leaders.",
        pure_play=("NFLX", "SPOT", "LYV"),
        diversified=("DIS", "META", "CMCSA"),
    ),
    "PAYMENTS": ThemeDefinition(
        key="PAYMENTS",
        id="THEME:PAYMENTS",
        name="Payments & FinTech Rails",
        short_name="Payments",
        description="Equal-weight card networks, merchant acquirers, and global payment processors.",
        tickers=("V", "MA", "AXP", "PYPL", "FI", "SQ"),
        category="Financials",
        criteria="Global transaction networks, closed-loop issuers, and merchant processing rails.",
        pure_play=("V", "MA", "PYPL", "FI"),
        diversified=("AXP", "SQ"),
    ),
    "DEFENSE": ThemeDefinition(
        key="DEFENSE",
        id="THEME:DEFENSE",
        name="Aerospace & Defense",
        short_name="Defense",
        description="Equal-weight prime defense contractors and commercial aerospace OEMs.",
        tickers=("LMT", "RTX", "NOC", "GD", "LHX", "GE", "BA"),
        category="Industrials",
        criteria="Major defense primes, missile/avionics suppliers, and commercial jet manufacturers.",
        pure_play=("LMT", "NOC", "GD", "LHX"),
        diversified=("RTX", "GE", "BA"),
    ),
    "INDUSTRIALS": ThemeDefinition(
        key="INDUSTRIALS",
        id="THEME:INDUSTRIALS",
        name="Core Industrials & Automation",
        short_name="Industrials",
        description="Equal-weight heavy machinery, electrical automation, freight rail, and HVAC leaders.",
        tickers=("CAT", "DE", "HON", "ETN", "UNP", "URI", "TT"),
        category="Industrials",
        criteria="Cyclical capital goods, transport networks, and industrial automation bellwethers.",
        pure_play=("CAT", "DE", "UNP", "URI", "TT"),
        diversified=("HON", "ETN"),
    ),
    "HEALTHCARE": ThemeDefinition(
        key="HEALTHCARE",
        id="THEME:HEALTHCARE",
        name="Healthcare Leaders",
        short_name="Healthcare",
        description="Equal-weight diversified pharma, medtech, managed care, and life-sciences leaders.",
        tickers=("LLY", "UNH", "JNJ", "ABBV", "TMO", "ISRG", "MRK"),
        category="Healthcare",
        criteria="Large-cap biopharma, surgical robotics, diagnostics, and health-insurance leaders.",
        pure_play=("LLY", "ISRG", "ABBV", "MRK"),
        diversified=("UNH", "JNJ", "TMO"),
    ),
    "DEVELOPED_EX_US": ThemeDefinition(
        key="DEVELOPED_EX_US",
        id="THEME:DEVELOPED_EX_US",
        name="Global Developed Markets (ETFs)",
        short_name="Dev Markets",
        description="Equal-weight regional ETF proxy across EAFE, Europe, Japan, UK, and Canada.",
        tickers=("EFA", "VGK", "EWJ", "EWU", "EWC"),
        category="Global & Regional",
        criteria="Liquid US-listed USD ETFs tracking major developed ex-US equity markets.",
        diversified=("EFA", "VGK", "EWJ", "EWU", "EWC"),
    ),
    "EMERGING": ThemeDefinition(
        key="EMERGING",
        id="THEME:EMERGING",
        name="Emerging Markets (ETFs)",
        short_name="EM",
        description="Equal-weight regional ETF proxy across broad EM, India, Taiwan, Korea, and Brazil.",
        tickers=("EEM", "INDA", "EWT", "EWY", "EWZ"),
        category="Global & Regional",
        criteria="Liquid US-listed USD ETFs tracking flagship emerging-market equity benchmarks.",
        diversified=("EEM", "INDA", "EWT", "EWY", "EWZ"),
    ),
    "ENTERPRISE_SOFTWARE": ThemeDefinition(
        key="ENTERPRISE_SOFTWARE",
        id="THEME:ENTERPRISE_SOFTWARE",
        name="Enterprise Software (Broad)",
        short_name="Ent. SW",
        description="Equal-weight mission-critical ERP, database, design, and workflow software franchises.",
        tickers=("MSFT", "ORCL", "CRM", "ADBE", "INTU", "NOW", "SAP", "WDAY"),
        category="Software & Cloud",
        criteria="Scaled enterprise software vendors with high gross margins and multi-year switching costs.",
        pure_play=("ORCL", "CRM", "ADBE", "INTU", "NOW", "SAP", "WDAY"),
        diversified=("MSFT",),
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
    {"symbol":"EWC","name":"Canada","region":"Americas","benchmark":"Canada ETF"},
    {"symbol":"INDA","name":"India","region":"APAC","benchmark":"India ETF"},
    {"symbol":"MCHI","name":"China","region":"APAC","benchmark":"China ETF"},
    {"symbol":"EWZ","name":"Brazil","region":"Americas","benchmark":"Brazil ETF"},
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
