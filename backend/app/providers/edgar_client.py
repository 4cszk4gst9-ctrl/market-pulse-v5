"""Live SEC EDGAR API engine (v7): 8 req/sec global token bucket, 10-digit CIK map (incl. BRK-B/BF-B),
10Y annual / 20Q quarterly / TTM XBRL normalizer with YTD cash-flow de-cumulation, Q4 derivation,
safe debt extraction (no zero-coercion or double-counting), strict date-matched YoY, and EFTS search."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, Optional

from ..cache import (
    TTL_EDGAR_CIK_MAP,
    TTL_EDGAR_FACTS,
    TTL_EDGAR_SUBMISSIONS,
    AsyncTokenBucket,
    TieredCacheStore,
)
from ..config import Settings
from .http_client import AsyncHTTPClient

logger = logging.getLogger(__name__)

# Ordered US-GAAP / IFRS XBRL tag fallback lists
REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "Revenue",  # IFRS
)
COST_OF_REVENUE_TAGS = (
    "CostOfRevenue",
    "CostOfGoodsAndServicesSold",
    "CostOfGoodsSold",
    "CostOfSales",  # IFRS
)
GROSS_PROFIT_TAGS = ("GrossProfit",)
R_AND_D_TAGS = ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")
SG_AND_A_TAGS = ("SellingGeneralAndAdministrativeExpense",)
OPERATING_EXPENSE_TAGS = ("OperatingExpenses", "CostsAndExpenses")
OPERATING_INCOME_TAGS = ("OperatingIncomeLoss", "ProfitLossFromOperatingActivities")
DA_TAGS = (
    "DepreciationDepletionAndAmortization",
    "DepreciationAndAmortization",
    "Depreciation",
)
INTEREST_EXPENSE_TAGS = ("InterestExpense", "InterestExpenseDebt", "FinanceCosts")
PRETAX_INCOME_TAGS = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "ProfitLossBeforeTax",
)
NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
DILUTED_EPS_TAGS = ("EarningsPerShareDiluted", "DilutedEarningsLossPerShare")
DILUTED_SHARES_TAGS = ("WeightedAverageNumberOfDilutedSharesOutstanding",)

# Cash Flow Statement
OCF_TAGS = ("NetCashProvidedByUsedInOperatingActivities", "CashFlowsFromUsedInOperatingActivities")
CAPEX_TAGS = ("PaymentsToAcquirePropertyPlantAndEquipment", "PurchaseOfPropertyPlantAndEquipment")
SBC_TAGS = ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense")
ACQUISITIONS_TAGS = ("PaymentsToAcquireBusinessesNetOfCashAcquired",)
BUYBACKS_TAGS = ("PaymentsForRepurchaseOfCommonStock",)
DIVIDENDS_TAGS = ("PaymentsOfDividendsCommonStock", "PaymentsOfDividends", "DividendsPaid")
DEBT_ISSUED_TAGS = ("ProceedsFromIssuanceOfLongTermDebt", "ProceedsFromIssuanceOfDebt")
DEBT_REPAID_TAGS = ("RepaymentsOfLongTermDebt", "RepaymentsOfDebt")

# Balance Sheet (instants)
CASH_TAGS = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsAndShortTermInvestments",
    "CashAndCashEquivalents",
)
RECEIVABLES_TAGS = ("AccountsReceivableNetCurrent", "TradeAndOtherCurrentReceivables")
INVENTORY_TAGS = ("InventoryNet", "Inventories")
CURRENT_ASSETS_TAGS = ("AssetsCurrent", "CurrentAssets")
TOTAL_ASSETS_TAGS = ("Assets",)
CURRENT_LIABILITIES_TAGS = ("LiabilitiesCurrent", "CurrentLiabilities")
TOTAL_LIABILITIES_TAGS = ("Liabilities",)
EQUITY_TAGS = (
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "Equity",
)
GOODWILL_TAGS = ("Goodwill",)
INTANGIBLES_TAGS = ("IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet")

# Separate total-debt vs component tags to prevent double-counting LongTermDebt + LongTermDebtCurrent
TOTAL_LONG_TERM_DEBT_TAGS = ("LongTermDebtNoncurrent",)
COMBINED_LONG_TERM_DEBT_TAGS = ("LongTermDebt",)
SHORT_TERM_DEBT_TAGS = ("ShortTermBorrowings", "LongTermDebtCurrent", "DebtCurrent")

ALLOWED_FILING_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "DEF 14A", "4", "20-F", "6-K"}


def pad_cik(cik: int | str) -> str:
    """Zero-pad SEC CIK to 10 digits (e.g. 320193 -> '0000320193')."""
    digits = "".join(ch for ch in str(cik) if ch.isdigit())
    if not digits:
        return ""
    return digits.zfill(10)


def _parse_iso_date(raw: Optional[str]) -> Optional[date]:
    if not raw or len(raw) < 10:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _get_taxonomy_map(companyfacts: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Return (facts_dict, taxonomy_name) preferring us-gaap then ifrs-full."""
    facts = companyfacts.get("facts") or {}
    us_gaap = facts.get("us-gaap")
    if isinstance(us_gaap, dict) and us_gaap:
        return us_gaap, "us-gaap"
    ifrs = facts.get("ifrs-full")
    if isinstance(ifrs, dict) and ifrs:
        return ifrs, "ifrs-full"
    return {}, "unknown"


def _extract_raw_duration_entries(
    taxonomy: dict[str, Any],
    tags: tuple[str, ...],
    *,
    unit_key: str,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Extract duration facts keyed by (start_date, end_date), preferring higher-priority tag then latest filed."""
    by_span: dict[tuple[str, str], tuple[int, str, float, str, str]] = {}
    for priority, tag in enumerate(tags):
        concept = taxonomy.get(tag)
        if not isinstance(concept, dict):
            continue
        entries = (concept.get("units") or {}).get(unit_key) or []
        for row in entries:
            val = row.get("val")
            end_s = str(row.get("end") or "")[:10]
            start_s = str(row.get("start") or "")[:10]
            filed_s = str(row.get("filed") or "")[:10]
            form = str(row.get("form") or "").upper()
            frame = str(row.get("frame") or "").upper()
            accn = str(row.get("accn") or "")
            if val is None or not end_s or not start_s:
                continue
            if form not in ("10-Q", "10-Q/A", "10-K", "10-K/A", "20-F", "20-F/A"):
                continue
            try:
                num = float(val)
            except (TypeError, ValueError):
                continue
            key = (start_s, end_s)
            existing = by_span.get(key)
            if existing is None or priority < existing[0] or (priority == existing[0] and filed_s >= existing[1]):
                by_span[key] = (priority, filed_s, num, frame, accn)

    return {
        span: {"value": v[2], "filed": v[1], "frame": v[3], "accn": v[4]}
        for span, v in by_span.items()
    }


def _extract_duration_series(
    taxonomy: dict[str, Any],
    tags: tuple[str, ...],
    *,
    unit_key: str,
    period_kind: str,  # "quarterly" | "annual"
    decumulate_ytd: bool = False,
) -> dict[str, dict[str, Any]]:
    """Extract deduplicated quarterly (~90d) or annual (~365d) duration XBRL facts keyed by period end date.

    When `decumulate_ytd=True` (for cash flow statement lines that SEC filers report cumulatively YTD),
    derives discrete Q2 = 6M - Q1, Q3 = 9M - 6M, and Q4 = FY - 9M when matching spans share the same start date.
    """
    raw = _extract_raw_duration_entries(taxonomy, tags, unit_key=unit_key)
    out: dict[str, dict[str, Any]] = {}
    out_meta: dict[str, tuple[str, str]] = {}  # end -> (filed, frame)

    # Also collect cumulative spans grouped by fiscal start date for YTD de-cumulation
    by_start: dict[str, list[tuple[int, str, dict[str, Any]]]] = {}

    for (start_s, end_s), info in raw.items():
        d_start = _parse_iso_date(start_s)
        d_end = _parse_iso_date(end_s)
        if not d_start or not d_end:
            continue
        dur = (d_end - d_start).days
        if decumulate_ytd:
            by_start.setdefault(start_s, []).append((dur, end_s, info))

        if period_kind == "quarterly":
            if not (55 <= dur <= 120):
                continue
        else:
            if not (320 <= dur <= 410):
                continue

        existing = out_meta.get(end_s)
        if existing is None or info["filed"] >= existing[0]:
            out[end_s] = {**info, "derived": False}
            out_meta[end_s] = (info["filed"], info["frame"])

    if period_kind == "quarterly" and decumulate_ytd:
        for _start_s, spans in by_start.items():
            # Sort by duration ascending: ~90d (Q1), ~180d (6M), ~270d (9M), ~365d (FY)
            q1 = [x for x in spans if 55 <= x[0] <= 120]
            h1 = [x for x in spans if 150 <= x[0] <= 210]
            m9 = [x for x in spans if 240 <= x[0] <= 300]
            fy = [x for x in spans if 320 <= x[0] <= 410]

            # Derive discrete Q2 = 6M - Q1
            if h1 and q1:
                h1_end, h1_info = sorted(h1, key=lambda x: x[2]["filed"])[-1][1:]
                q1_info = sorted(q1, key=lambda x: x[2]["filed"])[-1][2]
                if h1_end not in out:
                    out[h1_end] = {
                        "value": h1_info["value"] - q1_info["value"],
                        "filed": max(h1_info["filed"], q1_info["filed"]),
                        "frame": "",
                        "accn": h1_info["accn"],
                        "derived": True,
                    }
            # Derive discrete Q3 = 9M - 6M
            if m9 and h1:
                m9_end, m9_info = sorted(m9, key=lambda x: x[2]["filed"])[-1][1:]
                h1_info = sorted(h1, key=lambda x: x[2]["filed"])[-1][2]
                if m9_end not in out:
                    out[m9_end] = {
                        "value": m9_info["value"] - h1_info["value"],
                        "filed": max(m9_info["filed"], h1_info["filed"]),
                        "frame": "",
                        "accn": m9_info["accn"],
                        "derived": True,
                    }
            # Derive discrete Q4 = FY - 9M
            if fy and m9:
                fy_end, fy_info = sorted(fy, key=lambda x: x[2]["filed"])[-1][1:]
                m9_info = sorted(m9, key=lambda x: x[2]["filed"])[-1][2]
                if fy_end not in out:
                    out[fy_end] = {
                        "value": fy_info["value"] - m9_info["value"],
                        "filed": max(fy_info["filed"], m9_info["filed"]),
                        "frame": "",
                        "accn": fy_info["accn"],
                        "derived": True,
                    }

    return out


def _extract_instant_series(
    taxonomy: dict[str, Any],
    tags: tuple[str, ...],
    *,
    unit_key: str = "USD",
) -> dict[str, float]:
    """Extract balance-sheet instant facts keyed by period end date (preferring 10-K/10-Q/20-F)."""
    by_end: dict[str, tuple[int, str, float]] = {}
    for priority, tag in enumerate(tags):
        concept = taxonomy.get(tag)
        if not isinstance(concept, dict):
            continue
        entries = (concept.get("units") or {}).get(unit_key) or []
        for row in entries:
            val = row.get("val")
            end_s = str(row.get("end") or "")[:10]
            filed_s = str(row.get("filed") or "")[:10]
            form = str(row.get("form") or "").upper()
            if val is None or not end_s:
                continue
            if form and form not in ("10-Q", "10-Q/A", "10-K", "10-K/A", "20-F", "20-F/A"):
                continue
            try:
                num = float(val)
            except (TypeError, ValueError):
                continue
            existing = by_end.get(end_s)
            if existing is None or priority < existing[0] or (priority == existing[0] and filed_s >= existing[1]):
                by_end[end_s] = (priority, filed_s, num)
    return {end_s: v[2] for end_s, v in by_end.items()}


def _find_prior_year_row(rows: list[dict[str, Any]], target_end: str) -> Optional[dict[str, Any]]:
    """Find the prior-year matching period by actual calendar distance (330–400 days), NEVER blind idx-4."""
    d_target = _parse_iso_date(target_end)
    if not d_target:
        return None
    best: Optional[dict[str, Any]] = None
    best_err = 9999
    for candidate in rows:
        d_cand = _parse_iso_date(candidate.get("period_end"))
        if not d_cand or d_cand >= d_target:
            continue
        gap = (d_target - d_cand).days
        if 330 <= gap <= 400:
            err = abs(gap - 365)
            if err < best_err:
                best_err = err
                best = candidate
    return best


def _build_ttm_row(quarterly: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Build trailing-twelve-month (TTM) summary from the latest 4 consecutive quarterly rows."""
    if len(quarterly) < 4:
        return None
    last4 = quarterly[-4:]
    d0 = _parse_iso_date(last4[0]["period_end"])
    d3 = _parse_iso_date(last4[-1]["period_end"])
    if not d0 or not d3:
        return None
    # Ensure the 4 quarters span roughly 250–310 days (first end to fourth end = 3 quarters)
    span = (d3 - d0).days
    if not (240 <= span <= 310):
        return None

    def _sum_if_all(field: str) -> Optional[float]:
        vals = [r.get(field) for r in last4]
        if any(v is None for v in vals):
            return None
        return round(sum(float(v) for v in vals), 2)

    rev = _sum_if_all("revenue")
    oi = _sum_if_all("operating_income")
    ni = _sum_if_all("net_income")
    latest = last4[-1]
    return {
        "period_end": latest["period_end"],
        "label": "TTM",
        "filed": latest.get("filed"),
        "accession_number": latest.get("accession_number"),
        "revenue": rev,
        "cost_of_revenue": _sum_if_all("cost_of_revenue"),
        "gross_profit": _sum_if_all("gross_profit"),
        "research_and_development": _sum_if_all("research_and_development"),
        "sga": _sum_if_all("sga"),
        "operating_expenses": _sum_if_all("operating_expenses"),
        "operating_income": oi,
        "ebitda": _sum_if_all("ebitda"),
        "interest_expense": _sum_if_all("interest_expense"),
        "pretax_income": _sum_if_all("pretax_income"),
        "net_income": ni,
        "diluted_eps": round(sum(float(r["diluted_eps"]) for r in last4), 3) if all(r.get("diluted_eps") is not None for r in last4) else None,
        "diluted_shares": latest.get("diluted_shares"),
        "operating_cash_flow": _sum_if_all("operating_cash_flow"),
        "capex": _sum_if_all("capex"),
        "free_cash_flow": _sum_if_all("free_cash_flow"),
        "stock_based_compensation": _sum_if_all("stock_based_compensation"),
        "acquisitions": _sum_if_all("acquisitions"),
        "share_repurchases": _sum_if_all("share_repurchases"),
        "dividends_paid": _sum_if_all("dividends_paid"),
        "debt_issued": _sum_if_all("debt_issued"),
        "debt_repaid": _sum_if_all("debt_repaid"),
        "cash_and_equivalents": latest.get("cash_and_equivalents"),
        "receivables": latest.get("receivables"),
        "inventory": latest.get("inventory"),
        "current_assets": latest.get("current_assets"),
        "total_assets": latest.get("total_assets"),
        "current_liabilities": latest.get("current_liabilities"),
        "short_term_debt": latest.get("short_term_debt"),
        "long_term_debt": latest.get("long_term_debt"),
        "total_debt": latest.get("total_debt"),
        "debt_basis": latest.get("debt_basis"),
        "total_liabilities": latest.get("total_liabilities"),
        "shareholders_equity": latest.get("shareholders_equity"),
        "goodwill": latest.get("goodwill"),
        "intangibles": latest.get("intangibles"),
        "operating_margin_pct": round((oi / rev) * 100.0, 2) if (oi is not None and rev and rev > 0) else None,
        "net_margin_pct": round((ni / rev) * 100.0, 2) if (ni is not None and rev and rev > 0) else None,
        "revenue_yoy_pct": None,
        "eps_yoy_pct": None,
    }


def normalize_xbrl_facts(
    companyfacts: dict[str, Any],
    *,
    quarterly_limit: int = 20,
    annual_limit: int = 10,
    filed_by: Optional[str] = None,
) -> dict[str, Any]:
    """Deterministically normalize SEC XBRL companyfacts into up to 20Q quarterly, 10Y annual, and TTM statements."""
    taxonomy, tax_name = _get_taxonomy_map(companyfacts)
    if filed_by:
        date.fromisoformat(filed_by)
        taxonomy = {
            tag: {"units": {
                unit: [row for row in rows if row.get("filed") and row["filed"] <= filed_by]
                for unit, rows in concept.get("units", {}).items()
            }}
            for tag, concept in taxonomy.items() if isinstance(concept, dict)
        }
    if not taxonomy:
        return {"quarterly": [], "annual": [], "ttm": None, "taxonomy": tax_name}

    # Instant balance sheet series
    cash_map = _extract_instant_series(taxonomy, CASH_TAGS)
    rec_map = _extract_instant_series(taxonomy, RECEIVABLES_TAGS)
    inv_map = _extract_instant_series(taxonomy, INVENTORY_TAGS)
    ca_map = _extract_instant_series(taxonomy, CURRENT_ASSETS_TAGS)
    assets_map = _extract_instant_series(taxonomy, TOTAL_ASSETS_TAGS)
    cl_map = _extract_instant_series(taxonomy, CURRENT_LIABILITIES_TAGS)
    liab_map = _extract_instant_series(taxonomy, TOTAL_LIABILITIES_TAGS)
    eq_map = _extract_instant_series(taxonomy, EQUITY_TAGS)
    gw_map = _extract_instant_series(taxonomy, GOODWILL_TAGS)
    intang_map = _extract_instant_series(taxonomy, INTANGIBLES_TAGS)
    lt_noncurr_map = _extract_instant_series(taxonomy, TOTAL_LONG_TERM_DEBT_TAGS)
    lt_combined_map = _extract_instant_series(taxonomy, COMBINED_LONG_TERM_DEBT_TAGS)
    st_debt_map = _extract_instant_series(taxonomy, SHORT_TERM_DEBT_TAGS)

    def _build_table(kind: str, limit: int) -> list[dict[str, Any]]:
        rev = _extract_duration_series(taxonomy, REVENUE_TAGS, unit_key="USD", period_kind=kind)
        cor = _extract_duration_series(taxonomy, COST_OF_REVENUE_TAGS, unit_key="USD", period_kind=kind)
        gp = _extract_duration_series(taxonomy, GROSS_PROFIT_TAGS, unit_key="USD", period_kind=kind)
        rd = _extract_duration_series(taxonomy, R_AND_D_TAGS, unit_key="USD", period_kind=kind)
        sga = _extract_duration_series(taxonomy, SG_AND_A_TAGS, unit_key="USD", period_kind=kind)
        opex = _extract_duration_series(taxonomy, OPERATING_EXPENSE_TAGS, unit_key="USD", period_kind=kind)
        op_inc = _extract_duration_series(taxonomy, OPERATING_INCOME_TAGS, unit_key="USD", period_kind=kind)
        da = _extract_duration_series(taxonomy, DA_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        int_exp = _extract_duration_series(taxonomy, INTEREST_EXPENSE_TAGS, unit_key="USD", period_kind=kind)
        pretax = _extract_duration_series(taxonomy, PRETAX_INCOME_TAGS, unit_key="USD", period_kind=kind)
        net_inc = _extract_duration_series(taxonomy, NET_INCOME_TAGS, unit_key="USD", period_kind=kind)
        eps = _extract_duration_series(taxonomy, DILUTED_EPS_TAGS, unit_key="USD/shares", period_kind=kind)
        sh = _extract_duration_series(taxonomy, DILUTED_SHARES_TAGS, unit_key="shares", period_kind=kind)

        # Cash flow lines support YTD de-cumulation (Q2 = 6M - Q1, Q3 = 9M - 6M, Q4 = FY - 9M)
        ocf = _extract_duration_series(taxonomy, OCF_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        capex = _extract_duration_series(taxonomy, CAPEX_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        sbc = _extract_duration_series(taxonomy, SBC_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        acq = _extract_duration_series(taxonomy, ACQUISITIONS_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        buybacks = _extract_duration_series(taxonomy, BUYBACKS_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        divs = _extract_duration_series(taxonomy, DIVIDENDS_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        d_issued = _extract_duration_series(taxonomy, DEBT_ISSUED_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)
        d_repaid = _extract_duration_series(taxonomy, DEBT_REPAID_TAGS, unit_key="USD", period_kind=kind, decumulate_ytd=True)

        all_ends = sorted(set(rev.keys()) | set(net_inc.keys()) | set(op_inc.keys()))
        if not all_ends:
            return []

        rows: list[dict[str, Any]] = []
        for end_s in all_ends:
            r_info = rev.get(end_s) or net_inc.get(end_s) or op_inc.get(end_s) or {}
            r_val = rev.get(end_s, {}).get("value")
            cor_val = cor.get(end_s, {}).get("value")
            gp_val = gp.get(end_s, {}).get("value")
            if gp_val is None and r_val is not None and cor_val is not None:
                gp_val = r_val - cor_val
            oi_val = op_inc.get(end_s, {}).get("value")
            da_val = da.get(end_s, {}).get("value")
            ebitda_val = (oi_val + abs(da_val)) if (oi_val is not None and da_val is not None) else None
            ni_val = net_inc.get(end_s, {}).get("value")
            eps_val = eps.get(end_s, {}).get("value")
            ocf_val = ocf.get(end_s, {}).get("value")
            cx_val = capex.get(end_s, {}).get("value")
            fcf_val = (ocf_val - abs(cx_val)) if (ocf_val is not None and cx_val is not None) else None

            # Safe debt extraction: never double-count LongTermDebt + LongTermDebtCurrent;
            # explicitly record whether debt is complete or partial.
            lt_noncurr = lt_noncurr_map.get(end_s)
            lt_comb = lt_combined_map.get(end_s)
            st_d = st_debt_map.get(end_s)
            lt_used: Optional[float] = lt_noncurr if lt_noncurr is not None else None
            if lt_noncurr is not None and st_d is not None:
                debt_val: Optional[float] = lt_noncurr + st_d
                debt_basis = "lt_noncurrent_plus_st"
            elif lt_comb is not None:
                # LongTermDebt already includes current portion in many US-GAAP filings
                debt_val = lt_comb
                lt_used = lt_comb
                debt_basis = "combined_lt_debt"
            elif lt_noncurr is not None:
                debt_val = lt_noncurr
                debt_basis = "lt_only_st_missing"
            elif st_d is not None:
                debt_val = st_d
                debt_basis = "st_only_lt_missing"
            else:
                debt_val = None
                debt_basis = "unavailable"

            op_margin = round((oi_val / r_val) * 100.0, 2) if (oi_val is not None and r_val and r_val > 0) else None
            net_margin = round((ni_val / r_val) * 100.0, 2) if (ni_val is not None and r_val and r_val > 0) else None

            frame = rev.get(end_s, {}).get("frame") or net_inc.get(end_s, {}).get("frame") or ""
            label = frame if frame else (f"FY{end_s[:4]}" if kind == "annual" else end_s[:7])

            def _rr(val: Optional[float], d: int = 2) -> Optional[float]:
                return round(val, d) if val is not None else None

            rows.append(
                {
                    "period_end": end_s,
                    "label": label,
                    "filed": r_info.get("filed") or None,
                    "accession_number": r_info.get("accn") or None,
                    "revenue": _rr(r_val),
                    "cost_of_revenue": _rr(cor_val),
                    "gross_profit": _rr(gp_val),
                    "research_and_development": _rr(rd.get(end_s, {}).get("value")),
                    "sga": _rr(sga.get(end_s, {}).get("value")),
                    "operating_expenses": _rr(opex.get(end_s, {}).get("value")),
                    "operating_income": _rr(oi_val),
                    "ebitda": _rr(ebitda_val),
                    "interest_expense": _rr(int_exp.get(end_s, {}).get("value")),
                    "pretax_income": _rr(pretax.get(end_s, {}).get("value")),
                    "net_income": _rr(ni_val),
                    "diluted_eps": _rr(eps_val, 3),
                    "diluted_shares": _rr(sh.get(end_s, {}).get("value"), 0),
                    "operating_cash_flow": _rr(ocf_val),
                    "capex": _rr(abs(cx_val)) if cx_val is not None else None,
                    "free_cash_flow": _rr(fcf_val),
                    "stock_based_compensation": _rr(sbc.get(end_s, {}).get("value")),
                    "acquisitions": _rr(abs(acq[end_s]["value"])) if end_s in acq else None,
                    "share_repurchases": _rr(abs(buybacks[end_s]["value"])) if end_s in buybacks else None,
                    "dividends_paid": _rr(abs(divs[end_s]["value"])) if end_s in divs else None,
                    "debt_issued": _rr(d_issued.get(end_s, {}).get("value")),
                    "debt_repaid": _rr(abs(d_repaid[end_s]["value"])) if end_s in d_repaid else None,
                    "cash_and_equivalents": _rr(cash_map.get(end_s)),
                    "receivables": _rr(rec_map.get(end_s)),
                    "inventory": _rr(inv_map.get(end_s)),
                    "current_assets": _rr(ca_map.get(end_s)),
                    "total_assets": _rr(assets_map.get(end_s)),
                    "current_liabilities": _rr(cl_map.get(end_s)),
                    "short_term_debt": _rr(st_d),
                    "long_term_debt": _rr(lt_used),
                    "total_debt": _rr(debt_val),
                    "debt_basis": debt_basis,
                    "total_liabilities": _rr(liab_map.get(end_s)),
                    "shareholders_equity": _rr(eq_map.get(end_s)),
                    "goodwill": _rr(gw_map.get(end_s)),
                    "intangibles": _rr(intang_map.get(end_s)),
                    "operating_margin_pct": op_margin,
                    "net_margin_pct": net_margin,
                    "revenue_yoy_pct": None,
                    "eps_yoy_pct": None,
                }
            )

        # Strict calendar-matched YoY % growth (330–400 days prior — NEVER blind idx - 4)
        for row in rows:
            prev = _find_prior_year_row(rows, row["period_end"])
            if prev is None:
                continue
            if row["revenue"] is not None and prev["revenue"] and prev["revenue"] > 0:
                row["revenue_yoy_pct"] = round(((row["revenue"] / prev["revenue"]) - 1.0) * 100.0, 2)
            if row["diluted_eps"] is not None and prev["diluted_eps"] and abs(prev["diluted_eps"]) > 0.001:
                row["eps_yoy_pct"] = round(
                    ((row["diluted_eps"] - prev["diluted_eps"]) / abs(prev["diluted_eps"])) * 100.0, 2
                )

        return rows[-limit:]

    quarterly = _build_table("quarterly", limit=quarterly_limit)
    annual = _build_table("annual", limit=annual_limit)
    ttm = _build_ttm_row(quarterly)

    return {
        "quarterly": quarterly,
        "annual": annual,
        "ttm": ttm,
        "taxonomy": tax_name,
    }


def _ticker_lookup_candidates(symbol: str) -> list[str]:
    """Generate SEC lookup candidates supporting US share-class tickers like BRK-B / BRK.B / BF-B."""
    sym = symbol.strip().upper()
    if not sym or "^" in sym or "=" in sym:
        return []
    # Known US share-class suffix patterns (e.g. BRK-B, BRK.B, BF-A)
    if "-" in sym:
        base, suffix = sym.rsplit("-", 1)
        if base.isalpha() and len(suffix) == 1 and suffix.isalpha() and len(base) <= 5:
            return [sym, f"{base}.{suffix}"]
        return []
    if "." in sym:
        base, suffix = sym.rsplit(".", 1)
        if base.isalpha() and len(suffix) == 1 and suffix.isalpha() and len(base) <= 5:
            return [sym, f"{base}-{suffix}"]
        # Foreign exchange suffixes (.L, .AS, .DE, .T, .HK, .TO, .PA, etc.) are not US CIKs
        return []
    return [sym]


class EdgarClient:
    """SEC EDGAR Fair-Access compliant async client with global 8 req/sec limiter across all sec.gov hosts."""

    def __init__(
        self,
        http: AsyncHTTPClient,
        settings: Settings,
        cache_store: TieredCacheStore,
    ) -> None:
        self.http = http
        self.settings = settings
        self.cache_store = cache_store
        # One global token-bucket limiter capped strictly at 8 req/sec across www.sec.gov, data.sec.gov, efts.sec.gov
        self.limiter = AsyncTokenBucket(rate_per_second=8.0, capacity=8.0)

    @property
    def configured(self) -> bool:
        return bool(self.settings.sec_identity)

    def _headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.settings.sec_identity,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }

    async def _sec_get_json(self, url: str, params: Optional[dict[str, Any]] = None) -> tuple[int, Any]:
        if not self.configured:
            return 0, None
        await self.limiter.acquire()
        try:
            return await self.http.get_json(
                url,
                params=params,
                headers=self._headers(),
                use_curl=False,
                timeout=12.0,
            )
        except Exception as exc:
            logger.debug("SEC EDGAR GET failed for %s: %s", url, exc)
            return 503, None

    async def lookup_cik(self, symbol: str) -> Optional[str]:
        """Resolve US ticker (including BRK-B/BF-B) to 10-digit zero-padded CIK via cached company_tickers.json."""
        if not self.configured:
            return None
        candidates = _ticker_lookup_candidates(symbol)
        if not candidates:
            return None

        async def _fetch_map() -> dict[str, str]:
            status, data = await self._sec_get_json("https://www.sec.gov/files/company_tickers.json")
            if status != 200 or not isinstance(data, dict):
                return {}
            mapping: dict[str, str] = {}
            for entry in data.values():
                t = str(entry.get("ticker") or "").upper()
                c = entry.get("cik_str")
                if t and c is not None:
                    mapping[t] = pad_cik(c)
            return mapping

        mapping, _, _ = await self.cache_store.get_or_fetch(
            "edgar_cik_map",
            "sec:company_tickers",
            ttl_seconds=TTL_EDGAR_CIK_MAP,
            stale_seconds=86400 * 7,
            fetcher=_fetch_map,
        )
        mapping = mapping or {}
        for cand in candidates:
            if cand in mapping:
                return mapping[cand]
        return None

    async def fetch_submissions(self, symbol: str, *, limit: int = 20, force: bool = False) -> dict[str, Any]:
        """Fetch recent filings + SIC code for a US equity (15m cache)."""
        sym = symbol.strip().upper()
        if not self.configured:
            return {
                "symbol": sym,
                "cik": None,
                "entity_name": None,
                "sic": None,
                "sic_description": None,
                "configured": False,
                "status": "unconfigured",
                "degraded_reason": "Set SEC_IDENTITY (e.g. 'MarketPulse you@example.com') to enable live SEC EDGAR filings and XBRL financials.",
                "filings": [],
                "as_of": None,
                "source": "sec_edgar_unconfigured",
            }

        cik = await self.lookup_cik(sym)
        if not cik:
            return {
                "symbol": sym,
                "cik": None,
                "entity_name": None,
                "sic": None,
                "sic_description": None,
                "configured": True,
                "status": "not_us_filer",
                "degraded_reason": None,
                "filings": [],
                "as_of": None,
                "source": "sec_edgar",
            }

        async def _fetch_sub() -> dict[str, Any]:
            url = f"https://data.sec.gov/submissions/CIK{cik}.json"
            status, data = await self._sec_get_json(url)
            if status != 200 or not isinstance(data, dict):
                return {
                    "symbol": sym,
                    "cik": cik,
                    "entity_name": None,
                    "sic": None,
                    "sic_description": None,
                    "configured": True,
                    "status": "degraded",
                    "degraded_reason": f"SEC EDGAR submissions returned HTTP {status}.",
                    "filings": [],
                    "as_of": None,
                    "source": "sec_edgar",
                }
            entity_name = str(data.get("name") or sym)
            sic = str(data.get("sic") or "") or None
            sic_desc = str(data.get("sicDescription") or "") or None
            recent = ((data.get("filings") or {}).get("recent")) or {}
            forms = recent.get("form") or []
            filing_dates = recent.get("filingDate") or []
            report_dates = recent.get("reportDate") or []
            accessions = recent.get("accessionNumber") or []
            primary_docs = recent.get("primaryDocument") or []
            descriptions = recent.get("primaryDocDescription") or []
            acceptance_dts = recent.get("acceptanceDateTime") or []
            cik_num = str(int(cik))

            filings: list[dict[str, Any]] = []
            for idx, form_raw in enumerate(forms):
                form = str(form_raw).strip().upper()
                if form not in ALLOWED_FILING_FORMS:
                    continue
                acc = str(accessions[idx]) if idx < len(accessions) else ""
                acc_nodash = acc.replace("-", "")
                doc = str(primary_docs[idx]) if idx < len(primary_docs) else ""
                f_date = str(filing_dates[idx]) if idx < len(filing_dates) else ""
                r_date = str(report_dates[idx]) if idx < len(report_dates) else ""
                desc = str(descriptions[idx]) if idx < len(descriptions) else ""
                acc_dt = str(acceptance_dts[idx]) if idx < len(acceptance_dts) else ""
                link = (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_nodash}/{doc}"
                    if (acc_nodash and doc)
                    else f"https://www.sec.gov/edgar/browse/?CIK={cik}"
                )
                filings.append(
                    {
                        "form": form,
                        "filing_date": f_date,
                        "acceptance_datetime": acc_dt or None,
                        "report_date": r_date or None,
                        "description": desc or f"SEC Form {form}",
                        "accession_number": acc,
                        "link": link,
                    }
                )
                if len(filings) >= 40:
                    break

            return {
                "symbol": sym,
                "cik": cik,
                "entity_name": entity_name,
                "sic": sic,
                "sic_description": sic_desc,
                "configured": True,
                "status": "ok",
                "degraded_reason": None,
                "filings": filings,
                "as_of": filings[0]["filing_date"] if filings else None,
                "source": "sec_edgar",
            }

        payload, cache_status, age_s = await self.cache_store.get_or_fetch(
            "edgar_submissions_cache",
            f"sub:{cik}",
            ttl_seconds=TTL_EDGAR_SUBMISSIONS,
            stale_seconds=86400 * 3,
            fetcher=_fetch_sub,
            force=force,
        )
        out = dict(payload)
        out["filings"] = (out.get("filings") or [])[:limit]
        out["cache_status"] = cache_status
        out["age_seconds"] = age_s
        return out

    async def fetch_financials(self, symbol: str, *, force: bool = False, filed_by: Optional[str] = None) -> dict[str, Any]:
        """Fetch and normalize XBRL companyfacts into up to 20Q quarterly, 10Y annual, and TTM statements."""
        sym = symbol.strip().upper()
        if not self.configured:
            return {"quarterly": [], "annual": [], "ttm": None, "as_of": None, "status": "unconfigured"}

        cik = await self.lookup_cik(sym)
        if not cik:
            return {"quarterly": [], "annual": [], "ttm": None, "as_of": None, "status": "not_us_filer"}

        async def _fetch_facts() -> dict[str, Any]:
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
            status, data = await self._sec_get_json(url)
            if status != 200 or not isinstance(data, dict):
                return {"quarterly": [], "annual": [], "ttm": None, "as_of": None, "status": "degraded"}
            normalized = normalize_xbrl_facts(data, filed_by=filed_by)
            q = normalized["quarterly"]
            a = normalized["annual"]
            as_of = q[-1]["period_end"] if q else (a[-1]["period_end"] if a else None)
            return {
                "quarterly": q,
                "annual": a,
                "ttm": normalized.get("ttm"),
                "taxonomy": normalized.get("taxonomy", "us-gaap"),
                "as_of": as_of,
                "status": "ok" if (q or a) else "empty",
            }

        payload, cache_status, age_s = await self.cache_store.get_or_fetch(
            "edgar_facts_cache",
            f"facts:{cik}:{filed_by or 'latest'}",
            ttl_seconds=TTL_EDGAR_FACTS,
            stale_seconds=86400 * 14,
            fetcher=_fetch_facts,
            force=force,
        )
        out = dict(payload)
        out["cache_status"] = cache_status
        out["age_seconds"] = age_s
        return out

    async def get_company_edgar(self, symbol: str, *, force: bool = False, filed_by: Optional[str] = None) -> dict[str, Any]:
        """Combined EDGAR payload for /api/edgar/{symbol} and Research/Tearsheet."""
        sub = await self.fetch_submissions(symbol, limit=25, force=force)
        if sub.get("status") in ("unconfigured", "not_us_filer"):
            return {
                **sub,
                "financials": {"quarterly": [], "annual": []},
            }
        fin = await self.fetch_financials(symbol, force=force, filed_by=filed_by)
        return {
            "symbol": sub["symbol"],
            "cik": sub.get("cik"),
            "entity_name": sub.get("entity_name"),
            "sic": sub.get("sic"),
            "sic_description": sub.get("sic_description"),
            "configured": True,
            "status": sub.get("status") if sub.get("status") == "ok" else fin.get("status", "degraded"),
            "degraded_reason": sub.get("degraded_reason"),
            "filings": sub.get("filings") or [],
            "financials": {
                "quarterly": fin.get("quarterly") or [],
                "annual": fin.get("annual") or [],
                "ttm": fin.get("ttm"),
                "taxonomy": fin.get("taxonomy", "us-gaap"),
            },
            "as_of": sub.get("as_of") or fin.get("as_of"),
            "source": "sec_edgar",
            "cache_status": sub.get("cache_status"),
            "age_seconds": sub.get("age_seconds"),
        }

    async def search_filings(self, query: str, *, forms: str = "10-K,10-Q,8-K", limit: int = 12) -> dict[str, Any]:
        """Full-text keyword/ticker search via SEC EFTS (https://efts.sec.gov/LATEST/search-index)."""
        q = query.strip()
        if not q:
            return {"configured": self.configured, "results": [], "query": q}
        if not self.configured:
            return {
                "configured": False,
                "results": [],
                "query": q,
                "degraded_reason": "Set SEC_IDENTITY to enable live SEC EDGAR full-text search.",
            }
        params = {
            "q": q,
            "forms": forms,
            "from": 0,
            "size": min(25, max(1, limit)),
        }
        status, data = await self._sec_get_json("https://efts.sec.gov/LATEST/search-index", params=params)
        if status != 200 or not isinstance(data, dict):
            return {"configured": True, "results": [], "query": q, "status": "degraded"}

        hits = ((data.get("hits") or {}).get("hits")) or []
        results: list[dict[str, Any]] = []
        for hit in hits[:limit]:
            src = hit.get("_source") or {}
            names = src.get("display_names") or []
            entity = names[0] if names else str(src.get("entity_name") or "")
            adsh = str(src.get("adsh") or "")
            ciks = src.get("ciks") or []
            cik_num = str(int(ciks[0])) if ciks and str(ciks[0]).isdigit() else ""
            acc_nodash = adsh.replace("-", "")
            hit_id = str(hit.get("_id") or "")
            doc = hit_id.split(":")[-1] if ":" in hit_id else ""
            link = (
                f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_nodash}/{doc}"
                if (cik_num and acc_nodash and doc)
                else f"https://www.sec.gov/edgar/search/#/q={q}"
            )
            results.append(
                {
                    "entity": entity,
                    "form": str(src.get("form") or ""),
                    "file_date": str(src.get("file_date") or ""),
                    "period_ending": str(src.get("period_ending") or "") or None,
                    "link": link,
                }
            )
        return {"configured": True, "query": q, "results": results, "status": "ok"}
