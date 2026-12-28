"""SQLite persistence for Market Pulse snapshots (`market_pulses` table) with atomic JSON fallback."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Optional

try:
    import sqlite3  # type: ignore

    HAS_SQLITE3 = True
except Exception:  # pragma: no cover - minimal serverless runtimes without libsqlite3.so.0
    sqlite3 = None  # type: ignore
    HAS_SQLITE3 = False

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 6


class PulseStore:
    """Thread-safe SQLite store for Market Pulse snapshots (`market_pulses` table),
    with automatic atomic JSON fallback when `libsqlite3` is absent in minimal base images.
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._json_fallback_path = f"{db_path}.pulses.json"
        self._lock = threading.Lock()
        self._use_sqlite = HAS_SQLITE3
        if self._use_sqlite:
            self._ensure_schema()
        else:
            logger.info("sqlite3 unavailable; using atomic JSON snapshot fallback at %s", self._json_fallback_path)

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
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS market_pulses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        schema_version INTEGER NOT NULL,
                        fetched_at REAL NOT NULL,
                        payload_json TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_market_pulses_fetched_at ON market_pulses(fetched_at DESC)"
                )
                conn.commit()
            finally:
                conn.close()

    def _load_json_history(self) -> list[dict[str, Any]]:
        if not os.path.isfile(self._json_fallback_path):
            return []
        try:
            with open(self._json_fallback_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_pulse(self, payload: dict[str, Any], fetched_at: Optional[float] = None) -> float:
        ts = fetched_at if fetched_at is not None else time.time()
        if not self._use_sqlite:
            parent = os.path.dirname(os.path.abspath(self._json_fallback_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_path = f"{self._json_fallback_path}.tmp"
            with self._lock:
                items = self._load_json_history()
                items.append({"schema_version": SCHEMA_VERSION, "fetched_at": ts, "payload": payload})
                items = sorted(items, key=lambda r: float(r.get("fetched_at", 0.0)))[-40:]
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    json.dump(items, fh, separators=(",", ":"), ensure_ascii=False)
                os.replace(tmp_path, self._json_fallback_path)
            return ts

        serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO market_pulses (schema_version, fetched_at, payload_json)
                    VALUES (?, ?, ?)
                    """,
                    (SCHEMA_VERSION, ts, serialized),
                )
                # Keep up to 40 snapshots (~7+ days of history for 5D mood delta)
                conn.execute(
                    """
                    DELETE FROM market_pulses
                    WHERE id NOT IN (
                        SELECT id FROM market_pulses ORDER BY fetched_at DESC, id DESC LIMIT 40
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()
        return ts

    def get_latest_pulse(self) -> Optional[tuple[dict[str, Any], float]]:
        if not self._use_sqlite:
            with self._lock:
                items = [
                    r for r in self._load_json_history()
                    if r.get("schema_version") == SCHEMA_VERSION and isinstance(r.get("payload"), dict)
                ]
                if not items:
                    return None
                latest = items[-1]
                return latest["payload"], float(latest["fetched_at"])

        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT payload_json, fetched_at
                    FROM market_pulses
                    WHERE schema_version = ?
                    ORDER BY fetched_at DESC, id DESC
                    LIMIT 1
                    """,
                    (SCHEMA_VERSION,),
                ).fetchone()
            finally:
                conn.close()
        if not row:
            return None
        try:
            payload = json.loads(row[0])
            if not isinstance(payload, dict):
                return None
            return payload, float(row[1])
        except (ValueError, TypeError):
            return None

    def get_mood_score_from_days_ago(self, days: int = 5, now: Optional[float] = None) -> Optional[int]:
        """Find persisted market_mood.score closest to `days` ago (or oldest available >= 1h old)."""
        ref_now = now if now is not None else time.time()
        target_ts = ref_now - (days * 86400)
        candidates: list[tuple[float, dict[str, Any]]] = []

        if not self._use_sqlite:
            with self._lock:
                for rec in self._load_json_history():
                    if rec.get("schema_version") == SCHEMA_VERSION and isinstance(rec.get("payload"), dict):
                        candidates.append((float(rec.get("fetched_at", 0.0)), rec["payload"]))
        else:
            with self._lock:
                conn = self._connect()
                try:
                    rows = conn.execute(
                        """
                        SELECT payload_json, fetched_at
                        FROM market_pulses
                        WHERE schema_version = ?
                        ORDER BY fetched_at DESC, id DESC
                        LIMIT 40
                        """,
                        (SCHEMA_VERSION,),
                    ).fetchall()
                finally:
                    conn.close()
            for p_json, ts in rows:
                try:
                    p = json.loads(p_json)
                    if isinstance(p, dict):
                        candidates.append((float(ts), p))
                except Exception:
                    continue

        # Filter to snapshots at least 1 hour older than ref_now with a valid score
        older: list[tuple[float, int]] = []
        for ts, p in candidates:
            score = (p.get("market_mood") or {}).get("score")
            if isinstance(score, (int, float)) and ts <= ref_now - 3600:
                older.append((ts, int(score)))
        if not older:
            return None

        best_ts, best_score = min(older, key=lambda item: abs(item[0] - target_ts))
        return best_score
