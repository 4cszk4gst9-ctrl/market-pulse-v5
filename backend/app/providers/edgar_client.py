"""Live SEC EDGAR API engine: 8 req/sec global token bucket, 10-digit CIK map, submissions, XBRL tag normalizer, and EFTS search."""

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

# Ordered US-GAAP XBRL tag fallback lists
REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
OPERATING_INCOME_TAGS = ("OperatingIncomeLoss",)
NET_INCOME_TAGS = ("NetIncomeLoss",)
DILUTED_EPS_TAGS = ("EarningsPerShareDiluted",)
OCF_TAGS = ("NetCashProvidedByUsedInOperatingActivities",)
CAPEX_TAGS = ("PaymentsToAcquirePropertyPlantAndEquipment",)
CASH_TAGS = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsAndShortTermInvestments",
)
LONG_TERM_DEBT_TAGS = ("LongTermDebtNoncurrent", "LongTermDebt")
SHORT_TERM_DEBT_TAGS = ("ShortTermBorrowings", "LongTermDebtCurrent", "DebtCurrent")

ALLOWED_FILING_FORMS = {"10-K", "10-Q", "8-K", "DEF 14A", "4"}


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


def _extract_duration_series(
    us_gaap: dict[str, Any],
    tags: tuple[str, ...],
    *,
    unit_key: str,
    period_kind: str,  # "quarterly" | "annual"
) -> dict[str, dict[str, Any]]:
    """Extract deduplicated quarterly (~90d) or annual (~365d) duration XBRL facts keyed by period end date."""
    by_end: dict[str, tuple[int, str, float, str]] = {}  # end -> (tag_priority, filed, val, frame)

    for priority, tag in enumerate(tags):
        concept = us_gaap.get(tag)
        if not isinstance(concept, dict):
            continue
        units = concept.get("units") or {}
        entries = units.get(unit_key) or []
        for row in entries:
            val = row.get("val")
            end_s = str(row.get("end") or "")[:10]
            start_s = str(row.get("start") or "")[:10]
            filed_s = str(row.get("filed") or "")[:10]
            form = str(row.get("form") or "").upper()
            frame = str(row.get("frame") or "").upper()
            if val is None or not end_s or not start_s:
                continue
            d_start = _parse_iso_date(start_s)
            d_end = _parse_iso_date(end_s)
            if not d_start or not d_end:
                continue
            dur = (d_end - d_start).days

            if period_kind == "quarterly":
                if not (55 <= dur <= 120):
                    continue
                if form not in ("10-Q", "10-Q/A", "10-K", "10-K/A"):
                    continue
            else:
                if not (320 <= dur <= 410):
                    continue
                if form not in ("10-K", "10-K/A"):
                    continue

            try:
                num = float(val)
            except (TypeError, ValueError):
                continue

            existing = by_end.get(end_s)
            if existing is None:
                by_end[end_s] = (priority, filed_s, num, frame)
            else:
                ex_prio, ex_filed, _, _ = existing
                # Prefer higher-priority tag; for same tag priority, prefer latest amended/filed date
                if priority < ex_prio or (priority == ex_prio and filed_s >= ex_filed):
                    by_end[end_s] = (priority, filed_s, num, frame)

    return {
        end_s: {"value": v[2], "filed": v[1], "frame": v[3]}
        for end_s, v in by_end.items()
    }


def _extract_instant_series(
    us_gaap: dict[str, Any],
    tags: tuple[str, ...],
    *,
    unit_key: str = "USD",
) -> dict[str, float]:
    """Extract balance-sheet instant facts keyed by period end date."""
    by_end: dict[str, tuple[int, str, float]] = {}
    for priority, tag in enumerate(tags):
        concept = us_gaap.get(tag)
        if not isinstance(concept, dict):
            continue
        entries = (concept.get("units") or {}).get(unit_key) or []
        for row in entries:
            val = row.get("val")
            end_s = str(row.get("end") or "")[:10]
            filed_s = str(row.get("filed") or "")[:10]
            if val is None or not end_s:
                continue
            try:
                num = float(val)
            except (TypeError, ValueError):
                continue
            existing = by_end.get(end_s)
            if existing is None or priority < existing[0] or (priority == existing[0] and filed_s >= existing[1]):
                by_end[end_s] = (priority, filed_s, num)
    return {end_s: v[2] for end_s, v in by_end.items()}


def normalize_xbrl_facts(companyfacts: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Deterministically normalize SEC XBRL companyfacts into clean last-8Q quarterly and last-5Y annual statements."""
    us_gaap = ((companyfacts.get("facts") or {}).get("us-gaap")) or {}
    if not isinstance(us_gaap, dict) or not us_gaap:
        return {"quarterly": [], "annual": []}

    cash_map = _extract_instant_series(us_gaap, CASH_TAGS)
    lt_debt_map = _extract_instant_series(us_gaap, LONG_TERM_DEBT_TAGS)
    st_debt_map = _extract_instant_series(us_gaap, SHORT_TERM_DEBT_TAGS)

    def _build_table(kind: str, limit: int) -> list[dict[str, Any]]:
        rev = _extract_duration_series(us_gaap, REVENUE_TAGS, unit_key="USD", period_kind=kind)
        op_inc = _extract_duration_series(us_gaap, OPERATING_INCOME_TAGS, unit_key="USD", period_kind=kind)
        net_inc = _extract_duration_series(us_gaap, NET_INCOME_TAGS, unit_key="USD", period_kind=kind)
        eps = _extract_duration_series(us_gaap, DILUTED_EPS_TAGS, unit_key="USD/shares", period_kind=kind)
        ocf = _extract_duration_series(us_gaap, OCF_TAGS, unit_key="USD", period_kind=kind)
        capex = _extract_duration_series(us_gaap, CAPEX_TAGS, unit_key="USD", period_kind=kind)

        all_ends = sorted(set(rev.keys()) | set(net_inc.keys()) | set(op_inc.keys()))
        if not all_ends:
            return []

        # Keep extra prior periods for YoY calculation before trimming to `limit`
        rows: list[dict[str, Any]] = []
        for end_s in all_ends:
            r_val = rev.get(end_s, {}).get("value")
            oi_val = op_inc.get(end_s, {}).get("value")
            ni_val = net_inc.get(end_s, {}).get("value")
            eps_val = eps.get(end_s, {}).get("value")
            ocf_val = ocf.get(end_s, {}).get("value")
            cx_val = capex.get(end_s, {}).get("value")
            fcf_val = (ocf_val - abs(cx_val)) if (ocf_val is not None and cx_val is not None) else None

            cash_val = cash_map.get(end_s)
            lt_d = lt_debt_map.get(end_s)
            st_d = st_debt_map.get(end_s)
            if lt_d is not None or st_d is not None:
                debt_val: Optional[float] = (lt_d or 0.0) + (st_d or 0.0)
            else:
                debt_val = None

            op_margin = round((oi_val / r_val) * 100.0, 2) if (oi_val is not None and r_val and r_val != 0) else None
            net_margin = round((ni_val / r_val) * 100.0, 2) if (ni_val is not None and r_val and r_val != 0) else None

            frame = rev.get(end_s, {}).get("frame") or net_inc.get(end_s, {}).get("frame") or ""
            label = frame if frame else (f"FY{end_s[:4]}" if kind == "annual" else end_s[:7])

            rows.append(
                {
                    "period_end": end_s,
                    "label": label,
                    "revenue": round(r_val, 2) if r_val is not None else None,
                    "operating_income": round(oi_val, 2) if oi_val is not None else None,
                    "net_income": round(ni_val, 2) if ni_val is not None else None,
                    "diluted_eps": round(eps_val, 3) if eps_val is not None else None,
                    "operating_cash_flow": round(ocf_val, 2) if ocf_val is not None else None,
                    "capex": round(abs(cx_val), 2) if cx_val is not None else None,
                    "free_cash_flow": round(fcf_val, 2) if fcf_val is not None else None,
                    "cash_and_equivalents": round(cash_val, 2) if cash_val is not None else None,
                    "total_debt": round(debt_val, 2) if debt_val is not None else None,
                    "operating_margin_pct": op_margin,
                    "net_margin_pct": net_margin,
                    "revenue_yoy_pct": None,
                    "eps_yoy_pct": None,
                }
            )

        # Compute YoY % growth against matching prior-year period
        yoy_gap = 4 if kind == "quarterly" else 1
        for idx, row in enumerate(rows):
            if idx >= yoy_gap:
                prev = rows[idx - yoy_gap]
                if row["revenue"] is not None and prev["revenue"] and prev["revenue"] > 0:
                    row["revenue_yoy_pct"] = round(((row["revenue"] / prev["revenue"]) - 1.0) * 100.0, 2)
                if row["diluted_eps"] is not None and prev["diluted_eps"] and abs(prev["diluted_eps"]) > 0.001:
                    row["eps_yoy_pct"] = round(((row["diluted_eps"] - prev["diluted_eps"]) / abs(prev["diluted_eps"])) * 100.0, 2)

        return rows[-limit:]

    return {
        "quarterly": _build_table("quarterly", limit=8),
        "annual": _build_table("annual", limit=5),
    }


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
        # One global token-bucket limiter capped strictly at 8 requests/sec across www.sec.gov, data.sec.gov, efts.sec.gov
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
        """Resolve US ticker to 10-digit zero-padded CIK via cached company_tickers.json (24h TTL)."""
        if not self.configured:
            return None
        sym = symbol.strip().upper()
        # Non-US or non-equity symbols do not have SEC CIKs
        if "." in sym or "^" in sym or "=" in sym or "-" in sym:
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
        return (mapping or {}).get(sym)

    async def fetch_submissions(self, symbol: str, *, limit: int = 20, force: bool = False) -> dict[str, Any]:
        """Fetch recent 10-K, 10-Q, 8-K, DEF 14A, and Form 4 filings for a US equity (15m cache)."""
        sym = symbol.strip().upper()
        if not self.configured:
            return {
                "symbol": sym,
                "cik": None,
                "entity_name": None,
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
                    "configured": True,
                    "status": "degraded",
                    "degraded_reason": f"SEC EDGAR submissions returned HTTP {status}.",
                    "filings": [],
                    "as_of": None,
                    "source": "sec_edgar",
                }
            entity_name = str(data.get("name") or sym)
            recent = ((data.get("filings") or {}).get("recent")) or {}
            forms = recent.get("form") or []
            filing_dates = recent.get("filingDate") or []
            report_dates = recent.get("reportDate") or []
            accessions = recent.get("accessionNumber") or []
            primary_docs = recent.get("primaryDocument") or []
            descriptions = recent.get("primaryDocDescription") or []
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
                link = (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_nodash}/{doc}"
                    if (acc_nodash and doc)
                    else f"https://www.sec.gov/edgar/browse/?CIK={cik}"
                )
                filings.append(
                    {
                        "form": form,
                        "filing_date": f_date,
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

    async def fetch_financials(self, symbol: str, *, force: bool = False) -> dict[str, Any]:
        """Fetch and normalize XBRL companyfacts into 8Q quarterly & 5Y annual statements (24h cache)."""
        sym = symbol.strip().upper()
        if not self.configured:
            return {"quarterly": [], "annual": [], "as_of": None, "status": "unconfigured"}

        cik = await self.lookup_cik(sym)
        if not cik:
            return {"quarterly": [], "annual": [], "as_of": None, "status": "not_us_filer"}

        async def _fetch_facts() -> dict[str, Any]:
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
            status, data = await self._sec_get_json(url)
            if status != 200 or not isinstance(data, dict):
                return {"quarterly": [], "annual": [], "as_of": None, "status": "degraded"}
            normalized = normalize_xbrl_facts(data)
            q = normalized["quarterly"]
            a = normalized["annual"]
            as_of = q[-1]["period_end"] if q else (a[-1]["period_end"] if a else None)
            return {
                "quarterly": q,
                "annual": a,
                "as_of": as_of,
                "status": "ok" if (q or a) else "empty",
            }

        payload, cache_status, age_s = await self.cache_store.get_or_fetch(
            "edgar_facts_cache",
            f"facts:{cik}",
            ttl_seconds=TTL_EDGAR_FACTS,
            stale_seconds=86400 * 14,
            fetcher=_fetch_facts,
            force=force,
        )
        return {**payload, "cache_status": cache_status, "age_seconds": age_s}

    async def get_company_edgar(self, symbol: str, *, force: bool = False) -> dict[str, Any]:
        """Combined payload for GET /api/edgar/{symbol}: filings + normalized XBRL financials."""
        sub = await self.fetch_submissions(symbol, limit=25, force=force)
        if not sub.get("configured") or not sub.get("cik"):
            return {
                "symbol": symbol.strip().upper(),
                "cik": sub.get("cik"),
                "entity_name": sub.get("entity_name"),
                "configured": sub.get("configured", False),
                "status": sub.get("status", "unconfigured"),
                "degraded_reason": sub.get("degraded_reason"),
                "filings": [],
                "financials": {"quarterly": [], "annual": []},
                "as_of": None,
                "source": sub.get("source", "sec_edgar"),
            }

        fin = await self.fetch_financials(symbol, force=force)
        return {
            "symbol": symbol.strip().upper(),
            "cik": sub["cik"],
            "entity_name": sub.get("entity_name"),
            "configured": True,
            "status": sub.get("status", "ok"),
            "degraded_reason": sub.get("degraded_reason"),
            "filings": sub.get("filings") or [],
            "financials": {
                "quarterly": fin.get("quarterly") or [],
                "annual": fin.get("annual") or [],
            },
            "as_of": sub.get("as_of") or fin.get("as_of"),
            "source": "sec_edgar",
            "cache_status": sub.get("cache_status", "live"),
            "age_seconds": sub.get("age_seconds", 0),
        }

    async def search_filings(
        self,
        query: str,
        *,
        forms: str = "10-K,10-Q,8-K",
        entity: str = "",
        limit: int = 15,
    ) -> dict[str, Any]:
        """Full-text live SEC filing search via EFTS (https://efts.sec.gov/LATEST/search-index)."""
        if not self.configured:
            return {
                "query": query,
                "configured": False,
                "status": "unconfigured",
                "degraded_reason": "Set SEC_IDENTITY to enable live SEC EDGAR full-text search.",
                "results": [],
                "source": "sec_edgar_unconfigured",
            }
        q_clean = query.strip()
        if not q_clean:
            return {"query": "", "configured": True, "status": "ok", "results": [], "source": "sec_edgar_efts"}

        params: dict[str, Any] = {
            "q": q_clean,
            "forms": forms.strip() or "10-K,10-Q,8-K",
        }
        if entity.strip():
            cik = await self.lookup_cik(entity.strip())
            if cik:
                params["ciks"] = cik

        status, data = await self._sec_get_json("https://efts.sec.gov/LATEST/search-index", params=params)
        if status != 200 or not isinstance(data, dict):
            return {
                "query": q_clean,
                "configured": True,
                "status": "degraded",
                "degraded_reason": f"SEC EFTS returned HTTP {status}.",
                "results": [],
                "source": "sec_edgar_efts",
            }

        hits = ((data.get("hits") or {}).get("hits")) or []
        results: list[dict[str, Any]] = []
        for h in hits[:limit]:
            src = h.get("_source") or {}
            ciks = src.get("ciks") or []
            cik_raw = str(ciks[0]) if ciks else ""
            adsh = str(src.get("adsh") or "")
            adsh_nodash = adsh.replace("-", "")
            file_name = str(h.get("_id") or "").split(":")[-1] if ":" in str(h.get("_id") or "") else ""
            link = (
                f"https://www.sec.gov/Archives/edgar/data/{int(cik_raw)}/{adsh_nodash}/{file_name}"
                if (cik_raw.isdigit() and adsh_nodash and file_name)
                else f"https://www.sec.gov/edgar/search/#/q={q_clean}"
            )
            display_names = src.get("display_names") or []
            results.append(
                {
                    "form": str(src.get("form") or ""),
                    "filing_date": str(src.get("file_date") or ""),
                    "entity": str(display_names[0]) if display_names else "",
                    "description": str(src.get("file_description") or src.get("form") or "SEC Filing"),
                    "link": link,
                }
            )
        return {
            "query": q_clean,
            "configured": True,
            "status": "ok",
            "results": results,
            "source": "sec_edgar_efts",
        }
