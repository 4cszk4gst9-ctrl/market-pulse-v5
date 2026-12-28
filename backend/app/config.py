"""Runtime configuration for Market Pulse v6."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    env: str = field(default_factory=lambda: os.getenv("ENV", "development").strip().lower())
    port: int = field(default_factory=lambda: _env_int("PORT", 8080))
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", "/tmp/market_pulse_v6.db").strip())
    static_dir: str = field(default_factory=lambda: os.getenv("STATIC_DIR", "").strip())

    # Optional API keys (all zero-key by default with graceful degradation)
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-helium").strip())
    twelvedata_api_key: str = field(default_factory=lambda: os.getenv("TWELVEDATA_API_KEY", "").strip())
    finnhub_api_key: str = field(default_factory=lambda: os.getenv("FINNHUB_API_KEY", "").strip())
    fred_api_key: str = field(default_factory=lambda: os.getenv("FRED_API_KEY", "").strip())
    fmp_api_key: str = field(default_factory=lambda: os.getenv("FMP_API_KEY", "").strip())
    sec_identity: str = field(default_factory=lambda: os.getenv("SEC_IDENTITY", "").strip())
    warm_token: str = field(default_factory=lambda: os.getenv("WARM_TOKEN", "").strip())

    # Security & rate limiting
    app_access_pin_hash: str = field(default_factory=lambda: os.getenv("APP_ACCESS_PIN_HASH", "").strip())
    session_secret: str = field(default_factory=lambda: os.getenv("SESSION_SECRET", "").strip())
    trusted_proxy_header: str = field(default_factory=lambda: os.getenv("TRUSTED_PROXY_HEADER", "").strip())
    rate_limit_per_min: int = field(default_factory=lambda: _env_int("RATE_LIMIT_PER_MIN", 120))
    pin_max_attempts: int = field(default_factory=lambda: _env_int("PIN_MAX_ATTEMPTS", 5))
    pin_lockout_seconds: int = field(default_factory=lambda: _env_int("PIN_LOCKOUT_SECONDS", 900))
    session_ttl_seconds: int = field(default_factory=lambda: _env_int("SESSION_TTL_SECONDS", 86400 * 7))

    # Tiered cache & cold-start tuning
    pulse_ttl_seconds: int = field(default_factory=lambda: _env_int("PULSE_TTL_SECONDS", 180))
    pulse_offhours_ttl_seconds: int = field(default_factory=lambda: _env_int("PULSE_OFFHOURS_TTL_SECONDS", 900))
    pulse_stale_seconds: int = field(default_factory=lambda: _env_int("PULSE_STALE_SECONDS", 86400 * 7))
    http_concurrency: int = field(default_factory=lambda: _env_int("HTTP_CONCURRENCY", 12))
    http_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("HTTP_TIMEOUT_SECONDS", "12.0").strip() or "12.0")
    )

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def pin_enabled(self) -> bool:
        return bool(self.app_access_pin_hash)


def load_settings() -> Settings:
    return Settings()
