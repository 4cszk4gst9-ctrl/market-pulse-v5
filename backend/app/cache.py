"""Tiered persistent SQLite cache with atomic JSON fallback, stale-while-revalidate, and single-flight coalescing."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional
from zoneinfo import ZoneInfo

try:
    import sqlite3  # type: ignore

    HAS_SQLITE3 = True
except Exception:  # pragma: no cover - minimal serverless base images without libsqlite3.so.0
    sqlite3 = None  # type: ignore
    HAS_SQLITE3 = False

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 6

CACHE_TABLES = (
    "macro_series_cache",
    "edgar_cik_map",
    "edgar_submissions_cache",
    "edgar_facts_cache",
    "market_wire_cache",
)

# Tiered TTL constants (seconds)
TTL_PULSE_MARKET_HOURS = 180        # 3 min
TTL_PULSE_OFF_HOURS = 900           # 15 min
TTL_MACRO_DAILY = 6 * 3600          # 6 hours
TTL_MACRO_LOW_FREQ = 24 * 3600      # 24 hours
TTL_EDGAR_CIK_MAP = 24 * 3600       # 24 hours
TTL_EDGAR_SUBMISSIONS = 15 * 60     # 15 min
TTL_EDGAR_FACTS = 24 * 3600         # 24 hours
TTL_MARKET_WIRE = 5 * 60            # 5 min


def is_us_market_hours(now_utc: Optional[datetime] = None) -> bool:
    """Return True during regular US equity session (Mon-Fri 09:30-16:00 America/New_York)."""
    dt = now_utc or datetime.now(timezone.utc)
    try:
        ny = dt.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        ny = dt
    if ny.weekday() >= 5:
        return False
    mins = ny.hour * 60 + ny.minute
    return (9 * 60 + 30) <= mins <= (16 * 60)


class AsyncTokenBucket:
    """Shared async token-bucket rate limiter (used for SEC EDGAR 8 req/s and FRED <120 req/min)."""

    def __init__(self, rate_per_second: float, capacity: float) -> None:
        self.rate = max(0.01, float(rate_per_second))
        self.capacity = max(1.0, float(capacity))
        self._tokens = self.capacity
        self._updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = max(0.0, now - self._updated)
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
                self._updated = now
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                wait_s = (tokens - self._tokens) / self.rate
            await asyncio.sleep(max(0.005, wait_s))


class TieredCacheStore:
    """Persistent tiered cache across SQLite tables with automatic atomic JSON fallback and SWR coalescing."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._json_path = f"{db_path}.tiered.json"
        self._lock = threading.Lock()
        self._use_sqlite = HAS_SQLITE3
        self._async_locks: dict[str, asyncio.Lock] = {}
        self._bg_tasks: dict[str, asyncio.Task[Any]] = {}
        if self._use_sqlite:
            self._ensure_schema()
        else:
            logger.info("sqlite3 unavailable; TieredCacheStore using atomic JSON fallback at %s", self._json_path)

    def _connect(self):
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _ensure_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                for table in CACHE_TABLES:
                    conn.execute(
                        f"""
                        CREATE TABLE IF NOT EXISTS {table} (
                            cache_key TEXT PRIMARY KEY,
                            schema_version INTEGER NOT NULL,
                            fetched_at REAL NOT NULL,
                            payload_json TEXT NOT NULL
                        )
                        """
                    )
                conn.commit()
            finally:
                conn.close()

    def _load_json_store(self) -> dict[str, dict[str, Any]]:
        if not os.path.isfile(self._json_path):
            return {}
        try:
            with open(self._json_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_json_store(self, data: dict[str, dict[str, Any]]) -> None:
        parent = os.path.dirname(os.path.abspath(self._json_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{self._json_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, separators=(",", ":"), ensure_ascii=False)
        os.replace(tmp, self._json_path)

    def get(self, table: str, key: str) -> Optional[tuple[Any, float]]:
        if table not in CACHE_TABLES:
            raise ValueError(f"Unknown cache table: {table}")
        if not self._use_sqlite:
            with self._lock:
                store = self._load_json_store()
                entry = (store.get(table) or {}).get(key)
                if not isinstance(entry, dict) or entry.get("schema_version") != SCHEMA_VERSION:
                    return None
                return entry.get("payload"), float(entry.get("fetched_at", 0.0))

        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    f"SELECT payload_json, fetched_at FROM {table} WHERE cache_key = ? AND schema_version = ?",
                    (key, SCHEMA_VERSION),
                ).fetchone()
            finally:
                conn.close()
        if not row:
            return None
        try:
            return json.loads(row[0]), float(row[1])
        except (ValueError, TypeError):
            return None

    def set(self, table: str, key: str, payload: Any, fetched_at: Optional[float] = None) -> float:
        if table not in CACHE_TABLES:
            raise ValueError(f"Unknown cache table: {table}")
        ts = fetched_at if fetched_at is not None else time.time()
        if not self._use_sqlite:
            with self._lock:
                store = self._load_json_store()
                bucket = store.setdefault(table, {})
                bucket[key] = {"schema_version": SCHEMA_VERSION, "fetched_at": ts, "payload": payload}
                # Cap per-table fallback size to avoid runaway file growth
                if len(bucket) > 120:
                    oldest = sorted(bucket.items(), key=lambda kv: float(kv[1].get("fetched_at", 0.0)))[:-80]
                    for k, _ in oldest:
                        bucket.pop(k, None)
                self._save_json_store(store)
            return ts

        serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    f"""
                    INSERT INTO {table} (cache_key, schema_version, fetched_at, payload_json)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        schema_version = excluded.schema_version,
                        fetched_at = excluded.fetched_at,
                        payload_json = excluded.payload_json
                    """,
                    (key, SCHEMA_VERSION, ts, serialized),
                )
                conn.commit()
            finally:
                conn.close()
        return ts

    def _get_lock(self, lock_id: str) -> asyncio.Lock:
        lock = self._async_locks.get(lock_id)
        if lock is None:
            lock = asyncio.Lock()
            self._async_locks[lock_id] = lock
        return lock

    async def get_or_fetch(
        self,
        table: str,
        key: str,
        *,
        ttl_seconds: float,
        stale_seconds: float,
        fetcher: Callable[[], Awaitable[Any]],
        force: bool = False,
    ) -> tuple[Any, str, int]:
        """Return (payload, cache_status, age_seconds) with SWR background refresh and single-flight coalescing."""
        now = time.time()
        lock_id = f"{table}:{key}"

        if not force:
            cached = self.get(table, key)
            if cached is not None:
                payload, fetched_at = cached
                age = max(0.0, now - fetched_at)
                if age <= ttl_seconds:
                    return payload, "fresh", int(age)
                if age <= stale_seconds:
                    self._schedule_bg(table, key, lock_id, fetcher)
                    return payload, "stale_while_revalidate", int(age)

        lock = self._get_lock(lock_id)
        async with lock:
            # Double-check after acquiring lock in case a coalesced caller already updated it
            if not force:
                cached = self.get(table, key)
                if cached is not None:
                    payload, fetched_at = cached
                    age = max(0.0, time.time() - fetched_at)
                    if age <= ttl_seconds:
                        return payload, "fresh", int(age)
            data = await fetcher()
            self.set(table, key, data)
            return data, "live", 0

    def _schedule_bg(
        self,
        table: str,
        key: str,
        lock_id: str,
        fetcher: Callable[[], Awaitable[Any]],
    ) -> None:
        existing = self._bg_tasks.get(lock_id)
        if existing is not None and not existing.done():
            return

        async def _run() -> None:
            lock = self._get_lock(lock_id)
            async with lock:
                try:
                    data = await fetcher()
                    self.set(table, key, data)
                except Exception as exc:
                    logger.debug("Background SWR refresh failed for %s: %s", lock_id, exc)

        try:
            loop = asyncio.get_running_loop()
            self._bg_tasks[lock_id] = loop.create_task(_run())
        except RuntimeError:
            pass
