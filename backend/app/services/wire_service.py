"""Unified Live Market & SEC Filings Wire service (GET /api/wire)."""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import datetime, timezone
from typing import Any

from ..cache import TTL_MARKET_WIRE, TieredCacheStore
from ..providers.edgar_client import EdgarClient
from ..providers.macro_news import MacroNewsProvider

DEFAULT_WIRE_LEADERS = ("AAPL", "MSFT", "NVDA", "AMZN", "JPM")


def _item_id(title: str, link: str) -> str:
    raw = f"{title.strip().lower()}|{link.strip().lower()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


class WireService:
    """Aggregates & deduplicates Fed RSS, market news (Finnhub/Yahoo RSS), and SEC filings into a unified stream."""

    def __init__(
        self,
        cache_store: TieredCacheStore,
        macro_news: MacroNewsProvider,
        edgar: EdgarClient,
    ) -> None:
        self.cache_store = cache_store
        self.macro_news = macro_news
        self.edgar = edgar

    async def get_wire(
        self,
        *,
        category: str = "all",
        tickers: list[str] | None = None,
        limit: int = 40,
        force: bool = False,
    ) -> dict[str, Any]:
        cat = category.strip().lower() or "all"
        clean_tickers = [t.strip().upper() for t in (tickers or []) if t.strip()][:10]
        cache_key = f"wire:{','.join(sorted(clean_tickers))}"

        async def _build() -> dict[str, Any]:
            fed_task = self.macro_news.fetch_fed_rss(limit=12)
            finnhub_task = self.macro_news.fetch_finnhub_general_news(limit=12)
            spy_news_task = self.macro_news.fetch_news("SPY", "S&P 500", limit=8)
            qqq_news_task = self.macro_news.fetch_news("QQQ", "Nasdaq 100", limit=6)

            extra_news_tasks = [
                self.macro_news.fetch_news(sym, sym, limit=4) for sym in clean_tickers[:4]
            ]

            sec_targets = list(dict.fromkeys([*clean_tickers, *DEFAULT_WIRE_LEADERS]))[:6]
            sec_tasks = (
                [self.edgar.fetch_submissions(sym, limit=4) for sym in sec_targets]
                if self.edgar.configured
                else []
            )

            gathered = await asyncio.gather(
                fed_task,
                finnhub_task,
                spy_news_task,
                qqq_news_task,
                *extra_news_tasks,
                *sec_tasks,
                return_exceptions=True,
            )

            fed_items = gathered[0] if isinstance(gathered[0], list) else []
            finnhub_items = gathered[1] if isinstance(gathered[1], list) else []
            spy_items = gathered[2] if isinstance(gathered[2], list) else []
            qqq_items = gathered[3] if isinstance(gathered[3], list) else []

            idx = 4
            extra_news_results: list[tuple[str, list[dict[str, Any]]]] = []
            for sym in clean_tickers[:4]:
                res = gathered[idx]
                extra_news_results.append((sym, res if isinstance(res, list) else []))
                idx += 1

            sec_results = []
            for _ in sec_tasks:
                res = gathered[idx]
                if isinstance(res, dict):
                    sec_results.append(res)
                idx += 1

            combined: list[dict[str, Any]] = []
            seen_keys: set[str] = set()

            def _add(entry: dict[str, Any]) -> None:
                norm_title = re.sub(r"\W+", "", entry["title"].lower())[:80]
                norm_url = entry["link"].split("?")[0].lower()
                if not norm_title or norm_title in seen_keys or norm_url in seen_keys:
                    return
                seen_keys.add(norm_title)
                seen_keys.add(norm_url)
                combined.append(entry)

            for r in fed_items:
                _add(
                    {
                        "id": _item_id(r["title"], r["link"]),
                        "title": r["title"],
                        "link": r["link"],
                        "publisher": r.get("publisher") or "Federal Reserve",
                        "published_at": r.get("published_at"),
                        "category": "fed",
                        "disclosure_tier": "primary_disclosure",
                        "quality_rank": 1,
                        "tickers": [],
                        "form": None,
                        "source": r.get("source") or "fed_rss",
                    }
                )

            for r in finnhub_items:
                _add(
                    {
                        "id": _item_id(r["title"], r["link"]),
                        "title": r["title"],
                        "link": r["link"],
                        "publisher": r.get("publisher") or "Finnhub",
                        "published_at": r.get("published_at"),
                        "category": "markets",
                        "disclosure_tier": "financial_journalism",
                        "quality_rank": 2,
                        "tickers": [],
                        "form": None,
                        "source": "finnhub",
                    }
                )

            for tag_sym, bucket in [("SPY", spy_items), ("QQQ", qqq_items), *extra_news_results]:
                for r in bucket:
                    _add(
                        {
                            "id": _item_id(r["title"], r["link"]),
                            "title": r["title"],
                            "link": r["link"],
                            "publisher": r.get("publisher") or "Yahoo Finance",
                            "published_at": r.get("published_at"),
                            "category": "markets",
                            "disclosure_tier": "financial_journalism",
                            "quality_rank": 2,
                            "tickers": [tag_sym],
                            "form": None,
                            "source": r.get("source") or "yahoo_rss",
                        }
                    )

            for sub in sec_results:
                sym = sub.get("symbol") or ""
                entity = sub.get("entity_name") or sym
                for f in sub.get("filings") or []:
                    if f.get("form") not in ("8-K", "10-K", "10-Q"):
                        continue
                    title = f"{sym} ({entity}) filed Form {f['form']} — {f.get('description') or 'SEC Filing'}"
                    fdate = f.get("filing_date")
                    pub_iso = f"{fdate}T21:00:00+00:00" if fdate else None
                    _add(
                        {
                            "id": _item_id(title, f["link"]),
                            "title": title,
                            "link": f["link"],
                            "publisher": "SEC EDGAR",
                            "published_at": pub_iso,
                            "category": "sec",
                            "disclosure_tier": "primary_disclosure",
                            "quality_rank": 1,
                            "tickers": [sym] if sym else [],
                            "form": f["form"],
                            "source": "sec_edgar",
                        }
                    )

            # Sort reverse-chronologically, prioritizing primary disclosures on same timestamp
            combined.sort(key=lambda x: (x.get("published_at") or "", -(x.get("quality_rank") or 2)), reverse=True)
            return {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "items": combined[:60],
                "edgar_configured": self.edgar.configured,
                "source": "fed_rss+yahoo_rss+sec_edgar",
            }

        payload, cache_status, age_s = await self.cache_store.get_or_fetch(
            "market_wire_cache",
            cache_key,
            ttl_seconds=TTL_MARKET_WIRE,
            stale_seconds=86400,
            fetcher=_build,
            force=force,
        )

        items = payload.get("items") or []
        if cat in ("fed", "markets", "sec"):
            items = [i for i in items if i.get("category") == cat]
        elif cat == "watchlist" and clean_tickers:
            watch_set = set(clean_tickers)
            items = [i for i in items if any(t in watch_set for t in (i.get("tickers") or []))]

        return {
            "category": cat,
            "generated_at": payload.get("generated_at"),
            "as_of": payload.get("generated_at"),
            "cache_status": cache_status,
            "age_seconds": age_s,
            "edgar_configured": payload.get("edgar_configured", False),
            "source": payload.get("source"),
            "items": items[: max(1, min(60, limit))],
        }
