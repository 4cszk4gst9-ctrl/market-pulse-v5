"""SQLite persistence for instant mobile cold-start Market Pulse snapshots."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Optional


SCHEMA_VERSION = 5


class PulseStore:
    """Thread-safe SQLite store for Market Pulse snapshots (`market_pulses` table)."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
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

    def save_pulse(self, payload: dict[str, Any], fetched_at: Optional[float] = None) -> float:
        ts = fetched_at if fetched_at is not None else time.time()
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
                # Keep only the most recent 20 snapshots to keep disk footprint tiny on Cloud Run
                conn.execute(
                    """
                    DELETE FROM market_pulses
                    WHERE id NOT IN (
                        SELECT id FROM market_pulses ORDER BY fetched_at DESC, id DESC LIMIT 20
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()
        return ts

    def get_latest_pulse(self) -> Optional[tuple[dict[str, Any], float]]:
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
