"""Curated Federal Reserve (FRED) macro series registry and alias/ID resolver."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException

FRED_ID_RE = re.compile(r"^[A-Z0-9_]{1,25}$")


@dataclass(frozen=True)
class MacroSeriesDef:
    alias: str              # e.g. "CPI_YOY" or "DGS10"
    fred_id: str            # e.g. "CPIAUCSL" or "DGS10"
    name: str
    short_name: str
    category: str           # "Rates & Policy" | "Inflation" | "Labor & Growth" | "Liquidity & Credit"
    default_units: str      # "lin" | "chg" | "pch" | "pc1"
    display_unit: str       # "%" | "bps" | "K" | "$T"
    frequency: str          # "daily" | "weekly" | "monthly" | "quarterly"
    description: str
    scale_divisor: float = 1.0  # e.g., WALCL in millions -> divide by 1_000_000 for $T

    @property
    def compare_spec(self) -> str:
        return f"FRED:{self.alias}"


FRED_SERIES: dict[str, MacroSeriesDef] = {
    # Rates & Policy
    "FEDFUNDS": MacroSeriesDef(
        alias="FEDFUNDS",
        fred_id="FEDFUNDS",
        name="Effective Federal Funds Rate",
        short_name="Fed Funds",
        category="Rates & Policy",
        default_units="lin",
        display_unit="%",
        frequency="monthly",
        description="Effective overnight federal funds policy rate.",
    ),
    "SOFR": MacroSeriesDef(
        alias="SOFR",
        fred_id="SOFR",
        name="Secured Overnight Financing Rate",
        short_name="SOFR",
        category="Rates & Policy",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="Broad Treasury repo overnight benchmark rate.",
    ),
    "DGS2": MacroSeriesDef(
        alias="DGS2",
        fred_id="DGS2",
        name="US 2-Year Treasury Yield",
        short_name="US 2Y",
        category="Rates & Policy",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="Market yield on 2-Year U.S. Treasury constant maturity.",
    ),
    "DGS10": MacroSeriesDef(
        alias="DGS10",
        fred_id="DGS10",
        name="US 10-Year Treasury Yield",
        short_name="US 10Y",
        category="Rates & Policy",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="Market yield on 10-Year U.S. Treasury constant maturity.",
    ),
    "T10Y2Y": MacroSeriesDef(
        alias="T10Y2Y",
        fred_id="T10Y2Y",
        name="10Y minus 2Y Treasury Spread",
        short_name="2s10s Spread",
        category="Rates & Policy",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="10-Year minus 2-Year Treasury constant maturity yield spread.",
    ),
    # Inflation
    "CPI_YOY": MacroSeriesDef(
        alias="CPI_YOY",
        fred_id="CPIAUCSL",
        name="Headline CPI (YoY %)",
        short_name="CPI YoY",
        category="Inflation",
        default_units="pc1",
        display_unit="%",
        frequency="monthly",
        description="Consumer Price Index for All Urban Consumers, 12-month percent change.",
    ),
    "CORE_PCE": MacroSeriesDef(
        alias="CORE_PCE",
        fred_id="PCEPILFE",
        name="Core PCE Inflation (YoY %)",
        short_name="Core PCE YoY",
        category="Inflation",
        default_units="pc1",
        display_unit="%",
        frequency="monthly",
        description="Federal Reserve's preferred inflation gauge excluding food & energy (YoY %).",
    ),
    "BREAKEVEN_10Y": MacroSeriesDef(
        alias="BREAKEVEN_10Y",
        fred_id="T10YIE",
        name="10-Year Breakeven Inflation",
        short_name="10Y Breakeven",
        category="Inflation",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="Market-implied 10-year expected inflation from TIPS vs. nominal Treasuries.",
    ),
    # Labor & Growth
    "UNRATE": MacroSeriesDef(
        alias="UNRATE",
        fred_id="UNRATE",
        name="US Unemployment Rate",
        short_name="Unemployment",
        category="Labor & Growth",
        default_units="lin",
        display_unit="%",
        frequency="monthly",
        description="Civilian unemployment rate (U-3, seasonally adjusted).",
    ),
    "GDP_YOY": MacroSeriesDef(
        alias="GDP_YOY",
        fred_id="GDPC1",
        name="Real GDP Growth (YoY %)",
        short_name="Real GDP YoY",
        category="Labor & Growth",
        default_units="pc1",
        display_unit="%",
        frequency="quarterly",
        description="Real Gross Domestic Product, percent change from a year ago.",
    ),
    "PAYEMS": MacroSeriesDef(
        alias="PAYEMS",
        fred_id="PAYEMS",
        name="Nonfarm Payrolls (MoM Change)",
        short_name="Payrolls MoM",
        category="Labor & Growth",
        default_units="chg",
        display_unit="K",
        frequency="monthly",
        description="Monthly change in total U.S. nonfarm payrolls (thousands).",
    ),
    # Liquidity & Credit
    "HY_OAS": MacroSeriesDef(
        alias="HY_OAS",
        fred_id="BAMLH0A0HYM2",
        name="ICE BofA US High Yield OAS",
        short_name="HY Credit OAS",
        category="Liquidity & Credit",
        default_units="lin",
        display_unit="%",
        frequency="daily",
        description="US High-Yield corporate option-adjusted credit spread over Treasuries.",
    ),
    "WALCL": MacroSeriesDef(
        alias="WALCL",
        fred_id="WALCL",
        name="Federal Reserve Total Assets",
        short_name="Fed Balance Sheet",
        category="Liquidity & Credit",
        default_units="lin",
        display_unit="$T",
        frequency="weekly",
        description="Total assets held on the Federal Reserve balance sheet (trillions USD).",
        scale_divisor=1_000_000.0,
    ),
}

SCORECARD_ORDER = (
    "FEDFUNDS",
    "CORE_PCE",
    "CPI_YOY",
    "UNRATE",
    "HY_OAS",
    "WALCL",
    "BREAKEVEN_10Y",
    "GDP_YOY",
)


def resolve_fred_series(raw: str, units_override: str = "auto") -> dict:
    """Resolve a curated alias (e.g. CPI_YOY), raw FRED ID (e.g. DGS10), or FRED:<ID>[:level|:yoy|:chg]."""
    cleaned = raw.strip().upper()
    if cleaned.startswith("FRED:"):
        cleaned = cleaned[5:].strip()

    transform_suffix: Optional[str] = None
    if ":" in cleaned:
        cleaned, transform_suffix = [p.strip() for p in cleaned.split(":", 1)]
        if transform_suffix not in ("LEVEL", "YOY", "CHG", "LIN", "PC1", "PCH"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid FRED transform suffix ':{transform_suffix}'. Use :level, :yoy, or :chg.",
            )

    if not cleaned or not FRED_ID_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid FRED series identifier '{raw[:32]}'. Allowed pattern: ^[A-Z0-9_]{{1,25}}$",
        )

    defn = FRED_SERIES.get(cleaned)
    if defn is None:
        # Check if raw matches a known fred_id
        for item in FRED_SERIES.values():
            if item.fred_id == cleaned:
                defn = item
                break

    if defn is not None:
        fred_id = defn.fred_id
        alias = defn.alias
        name = defn.name
        short_name = defn.short_name
        category = defn.category
        default_units = defn.default_units
        display_unit = defn.display_unit
        frequency = defn.frequency
        scale_divisor = defn.scale_divisor
    else:
        fred_id = cleaned
        alias = cleaned
        name = f"FRED {cleaned}"
        short_name = cleaned
        category = "Macro"
        default_units = "lin"
        display_unit = ""
        frequency = "daily"
        scale_divisor = 1.0

    # Determine units
    suffix_map = {"LEVEL": "lin", "LIN": "lin", "YOY": "pc1", "PC1": "pc1", "CHG": "chg", "PCH": "pch"}
    if transform_suffix:
        units = suffix_map[transform_suffix]
    elif units_override and units_override.lower() != "auto":
        u_low = units_override.lower()
        if u_low not in ("lin", "chg", "pch", "pc1"):
            raise HTTPException(status_code=400, detail="Invalid units. Allowed: auto, lin, chg, pch, pc1.")
        units = u_low
    else:
        units = default_units

    if units in ("pc1", "pch"):
        display_unit = "%"

    return {
        "alias": alias,
        "fred_id": fred_id,
        "compare_spec": f"FRED:{alias}" + (f":{transform_suffix.lower()}" if transform_suffix else ""),
        "name": name,
        "short_name": short_name,
        "category": category,
        "units": units,
        "display_unit": display_unit,
        "frequency": frequency,
        "scale_divisor": scale_divisor,
    }


def list_curated_fred_series() -> list[dict]:
    return [
        {
            "alias": s.alias,
            "id": s.compare_spec,
            "fred_id": s.fred_id,
            "name": s.name,
            "short_name": s.short_name,
            "category": s.category,
            "default_units": s.default_units,
            "display_unit": s.display_unit,
            "frequency": s.frequency,
            "description": s.description,
        }
        for s in FRED_SERIES.values()
    ]
