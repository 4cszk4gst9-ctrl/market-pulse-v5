"""Market Pulse v6 service: 9-tile Macro Tape (with 2Y sub-label), Breadth/Credit regime pills, 5D mood delta, 30s Brief, 11 GICS Sectors, Global Markets, SQLite SWR."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional

from ..cache import is_us_market_hours
from ..config import Settings
from ..db import PulseStore
from ..providers.macro_news import MacroNewsProvider
from ..providers.market_data import MarketDataProvider
from ..themes import GLOBAL_MARKETS, QUICK_MATCHUPS, US_GICS_SECTORS

logger = logging.getLogger(__name__)

TAPE_QUOTES = [
    {"id": "SPY", "symbol": "SPY", "label": "S&P 500", "kind": "equity", "unit": "price"},
    {"id": "QQQ", "symbol": "QQQ", "label": "Nasdaq 100", "kind": "equity", "unit": "price"},
    {"id": "IWM", "symbol": "IWM", "label": "Russell 2000", "kind": "equity", "unit": "price"},
    {"id": "US10Y", "symbol": "^TNX", "label": "US 10Y", "kind": "yield", "unit": "yield"},
    {"id": "2S10S", "symbol": "2S10S", "label": "2s10s", "kind": "spread", "unit": "bps"},
    {"id": "^VIX", "symbol": "^VIX", "label": "VIX", "kind": "volatility", "unit": "index"},
    {"id": "CL=F", "symbol": "CL=F", "label": "WTI Crude", "kind": "commodity", "unit": "price"},
    {"id": "GC=F", "symbol": "GC=F", "label": "Gold", "kind": "commodity", "unit": "price"},
    {"id": "DX-Y.NYB", "symbol": "DX-Y.NYB", "label": "US Dollar (DXY)", "kind": "fx", "unit": "index"},
]


def _fmt_pct(val: Optional[float]) -> str:
    if val is None:
        return "unavailable"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.2f}%"


def _fmt_bps(val: Optional[float]) -> str:
    if val is None:
        return "unavailable"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.1f} bps"


def compute_market_mood(
    tape_by_id: dict[str, dict[str, Any]],
    sectors: list[dict[str, Any]],
    *,
    prior_5d_score: Optional[int] = None,
) -> dict[str, Any]:
    """Deterministically score Market Mood (Risk-On / Neutral / Mixed / Risk-Off) + 5D delta."""
    score = 0.0
    drivers: list[str] = []

    spy_chg = tape_by_id.get("SPY", {}).get("change_pct")
    qqq_chg = tape_by_id.get("QQQ", {}).get("change_pct")
    iwm_chg = tape_by_id.get("IWM", {}).get("change_pct")
    vix_price = tape_by_id.get("^VIX", {}).get("value")
    vix_chg = tape_by_id.get("^VIX", {}).get("change_pct")

    eq_changes = [c for c in (spy_chg, qqq_chg, iwm_chg) if c is not None]
    if eq_changes:
        avg_eq = sum(eq_changes) / len(eq_changes)
        if avg_eq >= 0.45:
            score += 2.0
            drivers.append(f"US index ETFs averaged {_fmt_pct(avg_eq)}")
        elif avg_eq <= -0.45:
            score -= 2.0
            drivers.append(f"US index ETFs averaged {_fmt_pct(avg_eq)}")
        else:
            drivers.append(f"US index ETFs stayed near flat ({_fmt_pct(avg_eq)} avg)")

    if vix_price is not None:
        if vix_price < 17.0:
            score += 1.0
            drivers.append(f"VIX sat low at {vix_price:.2f}")
        elif vix_price >= 24.0:
            score -= 1.5
            drivers.append(f"VIX stayed elevated at {vix_price:.2f}")
    if vix_chg is not None:
        if vix_chg <= -4.0:
            score += 0.5
        elif vix_chg >= 5.0:
            score -= 1.0

    valid_sectors = [s for s in sectors if s.get("change_pct") is not None]
    if valid_sectors:
        green = sum(1 for s in valid_sectors if s["change_pct"] > 0)
        ratio = green / len(valid_sectors)
        if ratio >= 0.7:
            score += 1.5
            drivers.append(f"{green}/{len(valid_sectors)} US sectors traded higher")
        elif ratio <= 0.3:
            score -= 1.5
            drivers.append(f"{len(valid_sectors) - green}/{len(valid_sectors)} US sectors traded lower")
        else:
            drivers.append(f"Sector breadth was split ({green}/{len(valid_sectors)} higher)")

    gauge_value = int(max(5, min(95, round(50 + score * 10))))
    if score >= 1.5:
        label = "Risk-On"
        tone = "positive"
    elif score <= -1.5:
        label = "Risk-Off"
        tone = "negative"
    else:
        label = "Neutral / Mixed"
        tone = "neutral"

    delta_5d = (gauge_value - prior_5d_score) if prior_5d_score is not None else None

    return {
        "label": label,
        "tone": tone,
        "score": gauge_value,
        "delta_5d": delta_5d,
        "drivers": drivers[:3],
    }


def _compute_regime_indicators(charts: dict[str, Optional[dict[str, Any]]]) -> dict[str, Any]:
    """Compute RSP/SPY Equal-Weight Breadth spread and HYG/LQD High-Yield Credit ratio."""
    spy = charts.get("SPY") or {}
    rsp = charts.get("RSP") or {}
    hyg = charts.get("HYG") or {}
    lqd = charts.get("LQD") or {}

    spy_1d = spy.get("change_pct")
    rsp_1d = rsp.get("change_pct")
    spy_1m = (spy.get("returns") or {}).get("1M")
    rsp_1m = (rsp.get("returns") or {}).get("1M")
    breadth_1d = round(rsp_1d - spy_1d, 2) if (rsp_1d is not None and spy_1d is not None) else None
    breadth_1m = round(rsp_1m - spy_1m, 2) if (rsp_1m is not None and spy_1m is not None) else None
    if breadth_1d is None:
        b_status = "Unavailable"
    elif breadth_1d >= 0.2:
        b_status = "Broadening"
    elif breadth_1d <= -0.2:
        b_status = "Mega-Cap Led"
    else:
        b_status = "Balanced"

    hyg_1d = hyg.get("change_pct")
    lqd_1d = lqd.get("change_pct")
    hyg_1m = (hyg.get("returns") or {}).get("1M")
    lqd_1m = (lqd.get("returns") or {}).get("1M")
    credit_1d = round(hyg_1d - lqd_1d, 2) if (hyg_1d is not None and lqd_1d is not None) else None
    credit_1m = round(hyg_1m - lqd_1m, 2) if (hyg_1m is not None and lqd_1m is not None) else None
    credit_ratio = (
        round(float(hyg["price"]) / float(lqd["price"]), 4)
        if (hyg.get("price") and lqd.get("price") and float(lqd["price"]) > 0)
        else None
    )
    if credit_1d is None:
        c_status = "Unavailable"
    elif credit_1d >= 0.15:
        c_status = "Risk-Seeking"
    elif credit_1d <= -0.15:
        c_status = "Flight to Quality"
    else:
        c_status = "Steady"

    return {
        "breadth_rsp_spy": {
            "label": "Breadth (RSP/SPY)",
            "left": "RSP",
            "right": "SPY",
            "spread_1d_pct": breadth_1d,
            "spread_1m_pct": breadth_1m,
            "status": b_status,
            "as_of": rsp.get("as_of") or spy.get("as_of"),
            "source": rsp.get("source") or "unavailable",
        },
        "credit_hyg_lqd": {
            "label": "Credit (HYG/LQD)",
            "left": "HYG",
            "right": "LQD",
            "ratio": credit_ratio,
            "spread_1d_pct": credit_1d,
            "spread_1m_pct": credit_1m,
            "status": c_status,
            "as_of": hyg.get("as_of") or lqd.get("as_of"),
            "source": hyg.get("source") or "unavailable",
        },
    }


def build_deterministic_summary(
    tape_by_id: dict[str, dict[str, Any]],
    sectors: list[dict[str, Any]],
    globals_row: list[dict[str, Any]],
    yields: dict[str, Any],
    catalysts: list[dict[str, Any]],
) -> list[str]:
    """Build 3-4 strictly grounded, associative Market-in-30-Seconds bullets with zero invented numbers."""
    bullets: list[str] = []

    spy = tape_by_id.get("SPY", {})
    qqq = tape_by_id.get("QQQ", {})
    iwm = tape_by_id.get("IWM", {})
    vix = tape_by_id.get("^VIX", {})

    eq_parts = []
    if spy.get("change_pct") is not None:
        eq_parts.append(f"SPY {_fmt_pct(spy['change_pct'])}")
    if qqq.get("change_pct") is not None:
        eq_parts.append(f"QQQ {_fmt_pct(qqq['change_pct'])}")
    if iwm.get("change_pct") is not None:
        eq_parts.append(f"IWM {_fmt_pct(iwm['change_pct'])}")
    vix_str = f"VIX at {vix['value']:.2f} ({_fmt_pct(vix.get('change_pct'))})" if vix.get("value") is not None else "VIX unavailable"
    if eq_parts:
        bullets.append(f"US benchmarks tracked {', '.join(eq_parts)}, alongside {vix_str}.")
    else:
        bullets.append(f"US equity benchmark tape is currently unavailable; {vix_str}.")

    us10y_val = yields.get("us10y")
    us10y_chg = yields.get("us10y_change_bps")
    us2y_val = yields.get("us2y")
    spread_val = yields.get("spread_2s10s_bps")
    wti = tape_by_id.get("CL=F", {})
    gold = tape_by_id.get("GC=F", {})
    dxy = tape_by_id.get("DX-Y.NYB", {})

    rate_bits = []
    if us10y_val is not None:
        chg_txt = f" ({_fmt_bps(us10y_chg)})" if us10y_chg is not None else ""
        rate_bits.append(f"US 10Y at {us10y_val:.2f}%{chg_txt}")
    else:
        rate_bits.append("US 10Y yield unavailable")
    if us2y_val is not None:
        rate_bits.append(f"US 2Y at {us2y_val:.2f}%")
    if spread_val is not None:
        rate_bits.append(f"2s10s curve at {spread_val:+.1f} bps")
    if dxy.get("change_pct") is not None:
        rate_bits.append(f"DXY {_fmt_pct(dxy['change_pct'])}")
    if wti.get("change_pct") is not None:
        rate_bits.append(f"WTI {_fmt_pct(wti['change_pct'])}")
    if gold.get("change_pct") is not None:
        rate_bits.append(f"Gold {_fmt_pct(gold['change_pct'])}")
    bullets.append("Cross-asset macro moved with " + ", ".join(rate_bits) + ".")

    valid_sec = [s for s in sectors if s.get("change_pct") is not None]
    valid_glob = [g for g in globals_row if g.get("change_pct") is not None]
    if valid_sec:
        ordered_sec = sorted(valid_sec, key=lambda x: x["change_pct"], reverse=True)
        lead = ordered_sec[0]
        lag = ordered_sec[-1]
        green = sum(1 for s in valid_sec if s["change_pct"] > 0)
        glob_snippet = ""
        if valid_glob:
            top_g = max(valid_glob, key=lambda x: x["change_pct"])
            low_g = min(valid_glob, key=lambda x: x["change_pct"])
            glob_snippet = (
                f" Offshore, {top_g['name']} ({top_g['symbol']} {_fmt_pct(top_g['change_pct'])}) "
                f"paced global ETFs while {low_g['name']} ({low_g['symbol']} {_fmt_pct(low_g['change_pct'])}) lagged."
            )
        bullets.append(
            f"Sector breadth stood at {green}/{len(valid_sec)} higher, led by {lead['name']} ({lead['symbol']} {_fmt_pct(lead['change_pct'])}) "
            f"with {lag['name']} ({lag['symbol']} {_fmt_pct(lag['change_pct'])}) at the bottom.{glob_snippet}"
        )

    if catalysts:
        nxt = catalysts[0]
        days = nxt.get("days_until")
        when = "today" if days == 0 else (f"in {days} day" if days == 1 else f"in {days} days")
        bullets.append(
            f"Next scheduled macro catalyst: {nxt['event']} on {nxt['date']} ({when}, per {nxt['source']})."
        )

    return bullets[:4]


class PulseService:
    """Orchestrates Market Pulse generation with tiered market/off-hours TTLs, SQLite SWR, and request coalescing."""

    def __init__(
        self,
        settings: Settings,
        store: PulseStore,
        market_data: MarketDataProvider,
        macro_news: MacroNewsProvider,
    ) -> None:
        self.settings = settings
        self.store = store
        self.market_data = market_data
        self.macro_news = macro_news
        self._refresh_lock = asyncio.Lock()
        self._bg_task: Optional[asyncio.Task[Any]] = None

    def _effective_ttl(self) -> int:
        if is_us_market_hours():
            return self.settings.pulse_ttl_seconds
        return self.settings.pulse_offhours_ttl_seconds

    async def get_pulse(self, *, force_refresh: bool = False) -> dict[str, Any]:
        now = time.time()
        ttl = self._effective_ttl()
        if not force_refresh:
            cached = self.store.get_latest_pulse()
            if cached is not None:
                payload, fetched_at = cached
                age = max(0.0, now - fetched_at)
                if age <= ttl:
                    out = dict(payload)
                    out["cache_status"] = "fresh"
                    out["age_seconds"] = int(age)
                    return out
                if age <= self.settings.pulse_stale_seconds:
                    self._schedule_background_refresh()
                    out = dict(payload)
                    out["cache_status"] = "stale_while_revalidate"
                    out["age_seconds"] = int(age)
                    return out

        return await self.refresh_pulse()

    def _schedule_background_refresh(self) -> None:
        if self._bg_task is not None and not self._bg_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
            self._bg_task = loop.create_task(self._safe_background_refresh())
        except RuntimeError:
            pass

    async def _safe_background_refresh(self) -> None:
        try:
            await self.refresh_pulse()
        except Exception as exc:
            logger.warning("Background Market Pulse refresh failed: %s", exc)

    async def refresh_pulse(self) -> dict[str, Any]:
        async with self._refresh_lock:
            payload = await self._build_live_pulse()
            self.store.save_pulse(payload)
            payload["cache_status"] = "live"
            payload["age_seconds"] = 0
            return payload

    async def _build_live_pulse(self) -> dict[str, Any]:
        quote_symbols = [
            "SPY", "QQQ", "IWM", "^TNX", "^VIX", "CL=F", "GC=F", "DX-Y.NYB",
            "RSP", "HYG", "LQD",
            *[s["symbol"] for s in US_GICS_SECTORS],
            *[g["symbol"] for g in GLOBAL_MARKETS],
        ]

        async def _fetch_one(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            chart = await self.market_data.fetch_chart(sym, range_str="2mo", interval="1d", ttl_seconds=180.0)
            return sym, chart

        quote_tasks = [_fetch_one(sym) for sym in quote_symbols]
        results, yields, catalysts = await asyncio.gather(
            asyncio.gather(*quote_tasks),
            self.macro_news.fetch_treasury_yields(),
            self.macro_news.fetch_macro_catalysts(),
        )
        charts: dict[str, Optional[dict[str, Any]]] = dict(results)

        us10y_val = yields.get("us10y")
        us10y_chg_bps = yields.get("us10y_change_bps")
        us2y_val = yields.get("us2y")
        us2y_chg_bps = yields.get("us2y_change_bps")
        us10y_source = yields.get("source", "unavailable")
        if us10y_val is None and charts.get("^TNX") and charts["^TNX"].get("price") is not None:
            tnx = charts["^TNX"]
            us10y_val = round(float(tnx["price"]), 2)
            if tnx.get("change") is not None:
                us10y_chg_bps = round(float(tnx["change"]) * 100.0, 1)
            us10y_source = tnx.get("source", "yahoo")
            yields = {**yields, "us10y": us10y_val, "us10y_change_bps": us10y_chg_bps, "source": us10y_source}

        macro_tape: list[dict[str, Any]] = []
        tape_by_id: dict[str, dict[str, Any]] = {}

        for spec in TAPE_QUOTES:
            tid = spec["id"]
            if tid == "US10Y":
                tile = {
                    "id": tid,
                    "symbol": "^TNX",
                    "label": spec["label"],
                    "kind": spec["kind"],
                    "unit": "yield",
                    "value": us10y_val,
                    "display_value": f"{us10y_val:.2f}%" if us10y_val is not None else "unavailable",
                    "change": us10y_chg_bps,
                    "change_pct": None,
                    "display_change": _fmt_bps(us10y_chg_bps) if us10y_chg_bps is not None else "—",
                    "us2y": us2y_val,
                    "us2y_change_bps": us2y_chg_bps,
                    "sub_label": f"2Y {us2y_val:.2f}%" if us2y_val is not None else None,
                    "currency_symbol": "",
                    "clickable": True,
                    "action": "macro_drawer",
                    "as_of": yields.get("as_of"),
                    "source": us10y_source,
                }
            elif tid == "2S10S":
                spread = yields.get("spread_2s10s_bps")
                spread_chg = yields.get("spread_2s10s_change_bps")
                tile = {
                    "id": tid,
                    "symbol": "2S10S",
                    "label": spec["label"],
                    "kind": spec["kind"],
                    "unit": "bps",
                    "value": spread,
                    "display_value": f"{spread:+.1f} bps" if spread is not None else "unavailable",
                    "change": spread_chg,
                    "change_pct": None,
                    "display_change": _fmt_bps(spread_chg) if spread_chg is not None else "—",
                    "us2y": us2y_val,
                    "us2y_change_bps": us2y_chg_bps,
                    "sub_label": f"2Y {us2y_val:.2f}%" if us2y_val is not None else None,
                    "currency_symbol": "",
                    "clickable": True,
                    "action": "macro_drawer",
                    "as_of": yields.get("as_of"),
                    "source": yields.get("source", "unavailable"),
                }
            else:
                chart = charts.get(spec["symbol"])
                price = chart.get("price") if chart else None
                chg_pct = chart.get("change_pct") if chart else None
                chg = chart.get("change") if chart else None
                curr_sym = chart.get("currency_symbol", "$") if chart else "$"
                if spec["unit"] == "index":
                    disp_val = f"{price:,.2f}" if price is not None else "unavailable"
                else:
                    disp_val = f"{curr_sym}{price:,.2f}" if price is not None else "unavailable"
                tile = {
                    "id": tid,
                    "symbol": spec["symbol"],
                    "label": spec["label"],
                    "kind": spec["kind"],
                    "unit": spec["unit"],
                    "value": price,
                    "display_value": disp_val,
                    "change": chg,
                    "change_pct": chg_pct,
                    "display_change": _fmt_pct(chg_pct) if chg_pct is not None else "—",
                    "sub_label": None,
                    "currency_symbol": curr_sym if spec["unit"] != "index" else "",
                    "clickable": True,
                    "action": "tearsheet",
                    "as_of": chart.get("as_of") if chart else None,
                    "source": chart.get("source", "unavailable") if chart else "unavailable",
                }
            macro_tape.append(tile)
            tape_by_id[tid] = tile

        def relative(chart):
            spy = charts.get("SPY") or {}
            result = {}
            if chart and chart.get("as_of") and chart["as_of"] == spy.get("as_of"):
                for h in ("1D","1W","1M"):
                    a,b = [x.get("change_pct") if h=="1D" else (x.get("returns") or {}).get(h) for x in (chart,spy)]
                    if a is not None and b is not None:
                        result[h] = round(a-b,2)
            return result

        sectors: list[dict[str, Any]] = []
        for s in US_GICS_SECTORS:
            chart = charts.get(s["symbol"])
            sectors.append(
                {
                    "symbol": s["symbol"],
                    "name": s["name"],
                    "short": s["short"],
                    "price": chart.get("price") if chart else None,
                    "currency_symbol": chart.get("currency_symbol", "$") if chart else "$",
                    "change_pct": chart.get("change_pct") if chart else None,
                    "relative_spy": relative(chart),
                    "return_1w": (chart.get("returns") or {}).get("1W") if chart else None,
                    "return_1m": (chart.get("returns") or {}).get("1M") if chart else None,
                    "as_of": chart.get("as_of") if chart else None,
                    "source": chart.get("source", "unavailable") if chart else "unavailable",
                }
            )

        global_markets: list[dict[str, Any]] = []
        for g in GLOBAL_MARKETS:
            chart = charts.get(g["symbol"])
            global_markets.append(
                {
                    "symbol": g["symbol"],
                    "name": g["name"],
                    "region": g["region"],
                    "benchmark": g["benchmark"],
                    "price": chart.get("price") if chart else None,
                    "currency_symbol": chart.get("currency_symbol", "$") if chart else "$",
                    "change_pct": chart.get("change_pct") if chart else None,
                    "relative_spy": relative(chart),
                    "return_1w": (chart.get("returns") or {}).get("1W") if chart else None,
                    "return_1m": (chart.get("returns") or {}).get("1M") if chart else None,
                    "as_of": chart.get("as_of") if chart else None,
                    "source": chart.get("source", "unavailable") if chart else "unavailable",
                }
            )

        prior_5d = self.store.get_mood_score_from_days_ago(days=5)
        mood = compute_market_mood(tape_by_id, sectors, prior_5d_score=prior_5d)
        regime = _compute_regime_indicators(charts)
        deterministic_bullets = build_deterministic_summary(
            tape_by_id, sectors, global_markets, yields, catalysts
        )
        summary_bullets, summary_mode = await self._maybe_gemini_rewrite(
            deterministic_bullets, mood, tape_by_id, sectors, global_markets, yields, catalysts
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        return {
            "generated_at": now_iso,
            "as_of": now_iso,
            "source": "multi_source_live",
            "macro_tape": macro_tape,
            "regime_indicators": regime,
            "market_mood": mood,
            "market_in_30_seconds": {
                "bullets": summary_bullets,
                "mode": summary_mode,
            },
            "upcoming_catalysts": catalysts,
            "sectors": sectors,
            "global_markets": global_markets,
            "quick_matchups": QUICK_MATCHUPS,
            "treasury_yields": yields,
        }

    async def _maybe_gemini_rewrite(
        self,
        fallback_bullets: list[str],
        mood: dict[str, Any],
        tape_by_id: dict[str, dict[str, Any]],
        sectors: list[dict[str, Any]],
        global_markets: list[dict[str, Any]],
        yields: dict[str, Any],
        catalysts: list[dict[str, Any]],
    ) -> tuple[list[str], str]:
        api_key = self.settings.gemini_api_key
        if not api_key:
            return fallback_bullets, "deterministic"

        facts = {
            "mood": mood["label"],
            "tape": {
                k: {"value": v.get("display_value"), "change": v.get("display_change")}
                for k, v in tape_by_id.items()
            },
            "top_sectors": sorted(
                [{"symbol": s["symbol"], "name": s["name"], "change_pct": s["change_pct"]} for s in sectors if s["change_pct"] is not None],
                key=lambda x: x["change_pct"],
                reverse=True,
            )[:3],
            "bottom_sectors": sorted(
                [{"symbol": s["symbol"], "name": s["name"], "change_pct": s["change_pct"]} for s in sectors if s["change_pct"] is not None],
                key=lambda x: x["change_pct"],
            )[:3],
            "global_markets": [
                {"symbol": g["symbol"], "name": g["name"], "change_pct": g["change_pct"]}
                for g in global_markets
            ],
            "yields": {
                "us2y": yields.get("us2y"),
                "us10y": yields.get("us10y"),
                "spread_2s10s_bps": yields.get("spread_2s10s_bps"),
            },
            "next_catalysts": catalysts[:3],
        }

        system_instruction = (
            "You write concise institutional market briefs ('Market in 30 Seconds'). "
            "Return ONLY a JSON object {\"bullets\": [\"...\", ...]} with 3 to 4 crisp bullets. "
            "Strict factual grounding rules: use ONLY numbers present in the JSON facts, never invent figures or dates, "
            "mark missing values as unavailable, use associative language ('moved alongside', 'coincided with', 'tracked'), "
            "and never claim unverified causality or mention any personal portfolio."
        )

        def _call_gemini() -> Optional[list[str]]:
            from google import genai  # type: ignore

            client = genai.Client(api_key=api_key)
            interaction = client.interactions.create(
                model=self.settings.gemini_model or "gemini-helium",
                system_instruction=system_instruction,
                input=f"Live market facts JSON:\n{json.dumps(facts)}",
                store=False,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": {
                        "type": "object",
                        "properties": {
                            "bullets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "minItems": 3,
                                "maxItems": 4,
                            }
                        },
                        "required": ["bullets"],
                    },
                },
            )
            text = getattr(interaction, "output_text", None) or ""
            parsed = json.loads(text)
            bullets = parsed.get("bullets")
            if isinstance(bullets, list) and 3 <= len(bullets) <= 4 and all(isinstance(b, str) and b.strip() for b in bullets):
                return [b.strip() for b in bullets]
            return None

        try:
            rewritten = await asyncio.wait_for(asyncio.to_thread(_call_gemini), timeout=8.0)
            if rewritten:
                return rewritten, "gemini"
        except Exception as exc:
            logger.debug("Optional Gemini rewrite unavailable (%s); using deterministic fallback", exc)
        return fallback_bullets, "deterministic"
