"""Industry-adaptive financial ratios, business quality metrics, and valuation research engine."""

from __future__ import annotations

import math
from typing import Any, Optional

# Documented definitions exposed in API responses for transparency
RATIO_DEFINITIONS: dict[str, str] = {
    "gross_margin_pct": "Gross Profit / Revenue × 100",
    "operating_margin_pct": "Operating Income / Revenue × 100",
    "fcf_margin_pct": "Free Cash Flow / Revenue × 100",
    "roic_pct": "NOPAT (Operating Income × (1 - effective_tax_rate)) / Invested Capital (Total Debt + Equity - Cash) × 100",
    "roe_pct": "Net Income / Shareholders' Equity × 100 (suppressed when Equity <= 0)",
    "cash_conversion_pct": "Free Cash Flow / Net Income × 100 (suppressed when Net Income <= 0)",
    "net_debt": "Total Debt - Cash & Equivalents (only when both components are disclosed)",
    "net_debt_to_ebitda": "Net Debt / EBITDA (suppressed when EBITDA <= 0 or for Banks/Insurers)",
    "interest_coverage": "Operating Income / Interest Expense (suppressed when Interest <= 0 or for Banks/Insurers)",
    "capex_intensity_pct": "Capital Expenditures / Revenue × 100",
    "sbc_pct_revenue": "Stock-Based Compensation / Revenue × 100",
    "share_dilution_pct": "YoY % change in Diluted Shares Outstanding",
    "ebitda": "Operating Income + Depreciation & Amortization (disclosed proxy when available)",
    "ev": "Market Cap + Total Debt - Cash & Equivalents",
    "ev_to_revenue": "Enterprise Value / TTM Revenue (suppressed for Banks/Insurers)",
    "ev_to_ebitda": "Enterprise Value / TTM EBITDA (suppressed when EBITDA <= 0 or for Banks/Insurers)",
    "pe_trailing": "Market Cap / TTM Net Income (suppressed when Net Income <= 0)",
    "p_to_fcf": "Market Cap / TTM Free Cash Flow (suppressed when FCF <= 0)",
    "fcf_yield_pct": "TTM Free Cash Flow / Market Cap × 100",
}

FINANCIAL_SECTOR_KEYWORDS = ("bank", "insurance", "insurer", "credit", "depository", "financial services")


def _safe_div(num: Optional[float], den: Optional[float], *, require_pos_den: bool = False) -> Optional[float]:
    if num is None or den is None:
        return None
    if not math.isfinite(num) or not math.isfinite(den):
        return None
    if den == 0 or (require_pos_den and den <= 0):
        return None
    val = num / den
    return val if math.isfinite(val) else None


def _r(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None or not math.isfinite(val):
        return None
    return round(val, digits)


def is_financial_institution(*, sic: Optional[str] = None, sector: Optional[str] = None, industry: Optional[str] = None) -> bool:
    """Detect Banks, Insurers, and Credit institutions where industrial EV/EBITDA & Net Debt rules do not apply."""
    if sic:
        digits = "".join(ch for ch in str(sic) if ch.isdigit())
        if digits.startswith(("60", "61", "63", "64")):
            return True
    blob = f"{sector or ''} {industry or ''}".lower()
    return any(kw in blob for kw in FINANCIAL_SECTOR_KEYWORDS)


def compute_fundamental_ratios(
    latest_period: dict[str, Any],
    prior_year_period: Optional[dict[str, Any]] = None,
    *,
    is_bank_or_insurer: bool = False,
) -> dict[str, Any]:
    """Compute documented financial ratios with negative-earnings & invalid-denominator guards."""
    rev = latest_period.get("revenue")
    gross_profit = latest_period.get("gross_profit")
    op_inc = latest_period.get("operating_income")
    net_inc = latest_period.get("net_income")
    ebitda = latest_period.get("ebitda")
    fcf = latest_period.get("free_cash_flow")
    capex = latest_period.get("capex")
    sbc = latest_period.get("stock_based_compensation")
    interest_exp = latest_period.get("interest_expense")
    pretax = latest_period.get("pretax_income")
    cash = latest_period.get("cash_and_equivalents")
    total_debt = latest_period.get("total_debt")
    equity = latest_period.get("shareholders_equity")
    shares = latest_period.get("diluted_shares")
    prior_shares = prior_year_period.get("diluted_shares") if prior_year_period else None

    gross_margin = _r(_safe_div(gross_profit, rev, require_pos_den=True) * 100.0) if (gross_profit is not None and rev and rev > 0) else None
    op_margin = _r(_safe_div(op_inc, rev, require_pos_den=True) * 100.0) if (op_inc is not None and rev and rev > 0) else None
    fcf_margin = _r(_safe_div(fcf, rev, require_pos_den=True) * 100.0) if (fcf is not None and rev and rev > 0) else None

    # Effective tax rate bounded [0%, 40%], defaulting to 21% US statutory only when pretax/net_income unavailable
    eff_tax = 0.21
    tax_source = "statutory_21pct_default"
    if pretax is not None and net_inc is not None and pretax > 0:
        inferred = 1.0 - (net_inc / pretax)
        if 0.0 <= inferred <= 0.45:
            eff_tax = inferred
            tax_source = "effective_from_filing"

    # ROE (suppressed if equity <= 0)
    roe = _r(_safe_div(net_inc, equity, require_pos_den=True) * 100.0) if (net_inc is not None and equity and equity > 0) else None

    # Cash conversion (suppressed if net_income <= 0)
    cash_conv = _r(_safe_div(fcf, net_inc, require_pos_den=True) * 100.0) if (fcf is not None and net_inc and net_inc > 0) else None

    # Capital efficiency & leverage (suppress industrial metrics for Banks / Insurers)
    net_debt: Optional[float] = None
    roic: Optional[float] = None
    net_debt_to_ebitda: Optional[float] = None
    interest_coverage: Optional[float] = None
    suppressed_reasons: dict[str, str] = {}

    if is_bank_or_insurer:
        suppressed_reasons["roic_pct"] = "Not applicable to banks/insurers (deposits & policy reserves are operating liabilities)."
        suppressed_reasons["net_debt"] = "Not applicable to banks/insurers."
        suppressed_reasons["net_debt_to_ebitda"] = "Not applicable to banks/insurers."
        suppressed_reasons["interest_coverage"] = "Not applicable to banks/insurers (net interest margin applies)."
    else:
        if total_debt is not None and cash is not None:
            net_debt = _r(total_debt - cash, 2)
            if equity is not None:
                invested_cap = total_debt + equity - cash
                if op_inc is not None and invested_cap > 0:
                    nopat = op_inc * (1.0 - eff_tax)
                    roic = _r((nopat / invested_cap) * 100.0)
                elif invested_cap <= 0:
                    suppressed_reasons["roic_pct"] = "Invested capital <= 0."
        else:
            suppressed_reasons["net_debt"] = "Requires both total debt and cash to be disclosed."

        if net_debt is not None and ebitda is not None:
            if ebitda > 0:
                net_debt_to_ebitda = _r(net_debt / ebitda)
            else:
                suppressed_reasons["net_debt_to_ebitda"] = "EBITDA <= 0 (ratio meaningless)."

        if op_inc is not None and interest_exp is not None:
            if interest_exp > 0:
                interest_coverage = _r(op_inc / abs(interest_exp))
            else:
                suppressed_reasons["interest_coverage"] = "Interest expense <= 0."

    if net_inc is not None and net_inc <= 0:
        suppressed_reasons["cash_conversion_pct"] = "Net income <= 0."
    if equity is not None and equity <= 0:
        suppressed_reasons["roe_pct"] = "Shareholders' equity <= 0."

    capex_intensity = _r(_safe_div(abs(capex), rev, require_pos_den=True) * 100.0) if (capex is not None and rev and rev > 0) else None
    sbc_pct_rev = _r(_safe_div(sbc, rev, require_pos_den=True) * 100.0) if (sbc is not None and rev and rev > 0) else None
    share_dilution = (
        _r(((shares / prior_shares) - 1.0) * 100.0)
        if (shares is not None and prior_shares is not None and prior_shares > 0)
        else None
    )

    return {
        "industry_mode": "financial_institution" if is_bank_or_insurer else "corporate",
        "gross_margin_pct": gross_margin,
        "operating_margin_pct": op_margin,
        "fcf_margin_pct": fcf_margin,
        "roic_pct": roic,
        "roic_tax_basis": tax_source if roic is not None else None,
        "roe_pct": roe,
        "cash_conversion_pct": cash_conv,
        "net_debt": net_debt,
        "net_debt_to_ebitda": net_debt_to_ebitda,
        "interest_coverage": interest_coverage,
        "revenue_yoy_pct": latest_period.get("revenue_yoy_pct"),
        "eps_yoy_pct": latest_period.get("eps_yoy_pct"),
        "capex_intensity_pct": capex_intensity,
        "sbc_pct_revenue": sbc_pct_rev,
        "share_dilution_pct": share_dilution,
        "suppressed_reasons": suppressed_reasons,
        "definitions": RATIO_DEFINITIONS,
    }


def compute_valuation_multiples(
    *,
    market_cap: Optional[float],
    ttm_period: Optional[dict[str, Any]],
    latest_balance_sheet: Optional[dict[str, Any]] = None,
    is_bank_or_insurer: bool = False,
) -> dict[str, Any]:
    """Compute grounded point-in-time valuation multiples without fabricating forward estimates."""
    if market_cap is None or market_cap <= 0 or not ttm_period:
        return {
            "market_cap": market_cap,
            "enterprise_value": None,
            "ev_to_revenue": None,
            "ev_to_ebitda": None,
            "pe_trailing": None,
            "p_to_fcf": None,
            "fcf_yield_pct": None,
            "financials_as_of": ttm_period.get("period_end") if ttm_period else None,
            "filed_date": ttm_period.get("filed") if ttm_period else None,
            "forward_estimates_source": "unavailable",
            "suppressed_reasons": {"all": "Requires positive market cap and TTM filing data."},
        }

    bs = latest_balance_sheet or ttm_period
    cash = bs.get("cash_and_equivalents")
    debt = bs.get("total_debt")
    rev = ttm_period.get("revenue")
    ebitda = ttm_period.get("ebitda")
    ni = ttm_period.get("net_income")
    fcf = ttm_period.get("free_cash_flow")

    suppressed: dict[str, str] = {}
    ev: Optional[float] = None
    ev_rev: Optional[float] = None
    ev_ebitda: Optional[float] = None

    if is_bank_or_insurer:
        suppressed["ev_multiples"] = "Enterprise Value multiples are not meaningful for banks/insurers."
    else:
        if debt is not None and cash is not None:
            ev = _r(market_cap + debt - cash, 2)
            if ev is not None and ev > 0:
                if rev is not None and rev > 0:
                    ev_rev = _r(ev / rev)
                if ebitda is not None:
                    if ebitda > 0:
                        ev_ebitda = _r(ev / ebitda)
                    else:
                        suppressed["ev_to_ebitda"] = "TTM EBITDA <= 0."
        else:
            suppressed["enterprise_value"] = "Requires both total debt and cash to be disclosed."

    pe_trailing: Optional[float] = None
    if ni is not None:
        if ni > 0:
            pe_trailing = _r(market_cap / ni)
        else:
            suppressed["pe_trailing"] = "TTM Net Income <= 0."

    p_fcf: Optional[float] = None
    fcf_yield: Optional[float] = None
    if fcf is not None:
        fcf_yield = _r((fcf / market_cap) * 100.0)
        if fcf > 0:
            p_fcf = _r(market_cap / fcf)
        else:
            suppressed["p_to_fcf"] = "TTM Free Cash Flow <= 0."

    return {
        "market_cap": _r(market_cap, 2),
        "enterprise_value": ev,
        "ev_to_revenue": ev_rev,
        "ev_to_ebitda": ev_ebitda,
        "pe_trailing": pe_trailing,
        "p_to_fcf": p_fcf,
        "fcf_yield_pct": fcf_yield,
        "financials_as_of": ttm_period.get("period_end"),
        "filed_date": ttm_period.get("filed"),
        "forward_estimates_source": "unavailable",
        "suppressed_reasons": suppressed,
    }
