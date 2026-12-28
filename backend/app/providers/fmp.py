"""Optional FMP profile fallback. Limits are per running process."""
import asyncio
from collections import deque
import math
import time
from .http_client import TTLCache

URL = "https://financialmodelingprep.com/stable/profile"

class Profiles:
    def __init__(self, http, key):
        self.http = http
        self.key = key
        self.cache = TTLCache()
        self.recent = deque()
        self.pending = {}
        self.pause_until = 0

    async def get(self, symbol):
        if not self.key:
            return {}
        cached = self.cache.get(symbol)
        if cached is not None:
            return cached
        if symbol not in self.pending:
            task = asyncio.create_task(self._fetch(symbol))
            self.pending[symbol] = task
            task.add_done_callback(lambda _: self.pending.pop(symbol, None))
        return await asyncio.shield(self.pending[symbol])

    async def _fetch(self, symbol):
        now = time.monotonic()
        while self.recent and self.recent[0] <= now - 86400:
            self.recent.popleft()
        if len(self.recent) >= 220 or now < self.pause_until:
            return {}
        self.recent.append(now)
        result = {}
        try:
            code, data = await self.http.get_json(
                URL, params={"symbol":symbol, "apikey":self.key}, timeout=5)
            if code in (401,429):
                self.pause_until = now + 1800
            if code == 200 and isinstance(data,list) and data:
                item = data[0]
                if item.get("symbol") == symbol:
                    result = {k:item[k] for k in ("industry","sector") if isinstance(item.get(k),str)}
                    cap = float(item.get("marketCap") or 0)
                    if item.get("currency") == "USD" and math.isfinite(cap) and cap > 0:
                        result.update(market_cap=cap,market_cap_currency="USD",market_cap_source="FMP profile")
        except Exception:
            pass
        self.cache.set(symbol,result,1800 if result else 300)
        return result
