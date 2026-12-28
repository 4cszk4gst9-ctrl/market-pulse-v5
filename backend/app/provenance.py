"""Platform-wide data provenance models and helpers for Market Pulse v7."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Optional

FreshnessStatus = Literal[
    "unknown",
    "live",
    "fresh",
    "stale_while_revalidate",
    "cached_fallback",
    "unavailable",
]

MethodologyType = Literal[
    "total_return",
    "split_adjusted_price",
    "raw_price",
    "mixed",
    "point_in_time_xbrl",
    "macro_level",
    "period_start",
    "continuous_strategy",
    "synthetic_local_index",
    "usd_fx_adjusted",
    "partial_usd_fx_adjusted",
]


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class DataProvenance:
    """Standardized provenance record attached to financial observations and responses."""

    source: str
    observation_date: Optional[str] = None
    retrieved_at: str = ""
    currency: Optional[str] = None
    unit: str = "USD"
    methodology: str = "raw_price"
    coverage_pct: Optional[float] = 100.0
    expected_observations: Optional[int] = None
    actual_observations: Optional[int] = None
    freshness: FreshnessStatus = "live"
    missing_or_fallback: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if not payload["retrieved_at"]:
            payload["retrieved_at"] = utc_now_iso()
        return payload


def make_provenance(
    *,
    source: str,
    observation_date: Optional[str] = None,
    currency: Optional[str] = "USD",
    unit: str = "USD",
    methodology: str = "raw_price",
    coverage_pct: Optional[float] = 100.0,
    expected_observations: Optional[int] = None,
    actual_observations: Optional[int] = None,
    freshness: FreshnessStatus = "live",
    missing_or_fallback: Optional[str] = None,
    retrieved_at: Optional[str] = None,
) -> dict[str, Any]:
    """Convenience constructor returning a JSON-serializable provenance dictionary."""
    return DataProvenance(
        source=source,
        observation_date=observation_date,
        retrieved_at=retrieved_at or utc_now_iso(),
        currency=currency,
        unit=unit,
        methodology=methodology,
        coverage_pct=round(coverage_pct, 2) if coverage_pct is not None else None,
        expected_observations=expected_observations,
        actual_observations=actual_observations,
        freshness=freshness,
        missing_or_fallback=missing_or_fallback,
    ).to_dict()
