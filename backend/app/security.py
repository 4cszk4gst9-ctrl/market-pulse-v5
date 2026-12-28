"""Security controls: PBKDF2 PIN gate, signed sessions, rate limiting, ticker/basket validation, CSP."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import HTTPException, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from .config import Settings
from .macro_series import resolve_fred_series
from .themes import THEMES

TICKER_RE = re.compile(r"^[A-Za-z0-9.\-^=]{1,15}$")
MAX_BASKET_TICKERS = 15
SESSION_COOKIE_NAME = "mpv5_session"

STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


def hash_pin(pin: str, iterations: int = 310_000, salt_hex: Optional[str] = None) -> str:
    """Create a PBKDF2-SHA256 PIN hash in `pbkdf2_sha256$<iters>$<salt>$<digest>` format."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored_hash: str) -> bool:
    """Constant-time PBKDF2-SHA256 verification."""
    if not pin or not stored_hash:
        return False
    parts = stored_hash.strip().split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    if iterations < 10_000 or len(salt) < 8 or len(expected) != 32:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def get_client_ip(request: Request, trusted_proxy_header: str = "") -> str:
    """Extract proxy-aware client IP when TRUSTED_PROXY_HEADER is configured."""
    if trusted_proxy_header:
        header_val = request.headers.get(trusted_proxy_header, "").strip()
        if header_val:
            first = header_val.split(",")[0].strip()
            if first:
                return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def validate_ticker(raw: str) -> str:
    """Validate a single global ticker symbol against the strict allowlist regex."""
    sym = raw.strip().upper()
    if not sym or not TICKER_RE.match(sym):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid ticker symbol '{raw[:32]}'. Allowed pattern: ^[A-Za-z0-9.\\-^=]{{1,15}}$",
        )
    return sym


def parse_target_spec(raw: str) -> dict:
    """Parse and validate a Compare target: single ticker, THEME:<KEY>, FRED:<ID>[:level|:yoy|:chg], or BASKET:T1[:W1],T2[:W2],..."""
    spec = raw.strip()
    if not spec:
        raise HTTPException(status_code=400, detail="Target cannot be empty.")

    upper = spec.upper()
    if upper.startswith("FRED:"):
        fred_meta = resolve_fred_series(upper)
        return {
            "kind": "fred",
            "id": fred_meta["compare_spec"],
            "label": fred_meta["short_name"],
            "full_name": fred_meta["name"],
            "tickers": [],
            "weights": {},
            "fred_meta": fred_meta,
        }

    if upper.startswith("THEME:"):
        theme_key = upper.split(":", 1)[1].strip()
        theme = THEMES.get(theme_key)
        if not theme:
            allowed = ", ".join(sorted(THEMES.keys()))
            raise HTTPException(
                status_code=400,
                detail=f"Unknown theme '{theme_key}'. Allowed themes: {allowed}",
            )
        n = len(theme.tickers)
        return {
            "kind": "theme",
            "id": theme.id,
            "label": theme.short_name,
            "full_name": theme.name,
            "tickers": list(theme.tickers),
            "weights": {t: round(1.0 / n, 6) for t in theme.tickers},
            "is_weighted": False,
        }

    if upper.startswith("BASKET:"):
        body = upper.split(":", 1)[1].strip()
        if not body:
            raise HTTPException(status_code=400, detail="Custom basket must include at least 1 ticker.")
        raw_items = [item.strip() for item in body.split(",") if item.strip()]
        if not raw_items:
            raise HTTPException(status_code=400, detail="Custom basket must include at least 1 ticker.")
        if len(raw_items) > MAX_BASKET_TICKERS:
            raise HTTPException(
                status_code=400,
                detail=f"Custom basket exceeds maximum of {MAX_BASKET_TICKERS} tickers.",
            )
        seen: list[str] = []
        raw_weights: dict[str, Optional[float]] = {}
        any_explicit_weight = False
        for item in raw_items:
            if ":" in item:
                parts = item.split(":")
                if len(parts) != 2:
                    raise HTTPException(status_code=400, detail=f"Invalid weighted ticker entry '{item}'.")
                sym = validate_ticker(parts[0])
                try:
                    w_val = float(parts[1])
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=f"Invalid weight '{parts[1]}' for '{sym}'.") from exc
                if not math.isfinite(w_val) or w_val <= 0 or w_val > 10000:
                    raise HTTPException(status_code=400, detail=f"Weight for '{sym}' must be a positive finite number.")
                any_explicit_weight = True
            else:
                sym = validate_ticker(item)
                w_val = None
            if sym not in seen:
                seen.append(sym)
                raw_weights[sym] = w_val
            elif w_val is not None:
                raw_weights[sym] = (raw_weights[sym] or 0.0) + w_val

        if len(seen) > MAX_BASKET_TICKERS:
            raise HTTPException(
                status_code=400,
                detail=f"Custom basket exceeds maximum of {MAX_BASKET_TICKERS} tickers.",
            )

        # Normalize weights cleanly to sum to 1.0
        if any_explicit_weight:
            specified_sum = sum(v for v in raw_weights.values() if v is not None)
            unspecified = [t for t in seen if raw_weights[t] is None]
            if unspecified:
                # Assign equal share of remaining weight (or equal avg weight if specified >= 100)
                rem = max(0.0, 100.0 - specified_sum)
                fill = (rem / len(unspecified)) if rem > 0 else (specified_sum / max(1, len(seen) - len(unspecified)))
                for t in unspecified:
                    raw_weights[t] = fill
            total_w = sum(float(raw_weights[t] or 0.0) for t in seen)
            if not math.isfinite(total_w) or total_w <= 0:
                raise HTTPException(status_code=400, detail="Custom basket weights must sum to a positive finite number.")
            norm_weights = {t: float(raw_weights[t] or 0.0) / total_w for t in seen}
            canonical = "BASKET:" + ",".join(f"{t}:{round(norm_weights[t] * 100, 4):g}" for t in seen)
            label = f"Weighted ({', '.join(seen[:3])}{'…' if len(seen) > 3 else ''})"
            full_name = f"Weighted Custom Basket ({len(seen)} holdings)"
        else:
            norm_weights = {t: 1.0 / len(seen) for t in seen}
            canonical = "BASKET:" + ",".join(seen)
            label = f"Basket ({', '.join(seen[:3])}{'…' if len(seen) > 3 else ''})"
            full_name = f"Equal-Weight Basket ({len(seen)} holdings)"

        return {
            "kind": "basket",
            "id": canonical,
            "label": label,
            "full_name": full_name,
            "tickers": seen,
            "weights": norm_weights,
            "is_weighted": any_explicit_weight,
        }

    sym = validate_ticker(upper)
    return {
        "kind": "ticker",
        "id": sym,
        "label": sym,
        "full_name": sym,
        "tickers": [sym],
        "weights": {sym: 1.0},
        "is_weighted": False,
    }


def validate_ticker_list(raw: str, max_count: int = MAX_BASKET_TICKERS) -> list[str]:
    """Validate comma-separated tickers for batch quote endpoints."""
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if not items:
        return []
    if len(items) > max_count:
        raise HTTPException(status_code=400, detail=f"Too many tickers (max {max_count}).")
    result: list[str] = []
    for item in items:
        sym = validate_ticker(item)
        if sym not in result:
            result.append(sym)
    return result


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window rate limiter."""

    def __init__(self, limit_per_minute: int = 90, window_seconds: int = 60) -> None:
        self.limit = max(1, limit_per_minute)
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, ip: str, now: Optional[float] = None) -> tuple[bool, int]:
        ts = now if now is not None else time.time()
        bucket = self._hits[ip]
        cutoff = ts - self.window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            retry_after = max(1, int(self.window - (ts - bucket[0])) + 1)
            return False, retry_after
        bucket.append(ts)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


class PinGateManager:
    """Optional PBKDF2 PIN gate with HMAC-signed cookies and 5-attempt lockout."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._secret = (
            settings.session_secret.encode("utf-8")
            if settings.session_secret
            else secrets.token_bytes(32)
        )
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._lockouts: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return self.settings.pin_enabled

    def is_locked_out(self, ip: str, now: Optional[float] = None) -> tuple[bool, int]:
        ts = now if now is not None else time.time()
        until = self._lockouts.get(ip, 0.0)
        if until > ts:
            return True, max(1, int(until - ts))
        if ip in self._lockouts:
            del self._lockouts[ip]
            self._failures.pop(ip, None)
        return False, 0

    def record_failure(self, ip: str, now: Optional[float] = None) -> tuple[bool, int, int]:
        """Returns (locked_now, remaining_attempts, retry_after_seconds)."""
        ts = now if now is not None else time.time()
        window_start = ts - self.settings.pin_lockout_seconds
        attempts = [t for t in self._failures[ip] if t >= window_start]
        attempts.append(ts)
        self._failures[ip] = attempts
        remaining = max(0, self.settings.pin_max_attempts - len(attempts))
        if len(attempts) >= self.settings.pin_max_attempts:
            self._lockouts[ip] = ts + self.settings.pin_lockout_seconds
            return True, 0, self.settings.pin_lockout_seconds
        return False, remaining, 0

    def clear_failures(self, ip: str) -> None:
        self._failures.pop(ip, None)
        self._lockouts.pop(ip, None)

    def create_session_token(self, now: Optional[float] = None) -> str:
        ts = int(now if now is not None else time.time())
        payload = {"iat": ts, "exp": ts + self.settings.session_ttl_seconds, "n": secrets.token_hex(8)}
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
        sig = hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{encoded}.{sig}"

    def verify_session_token(self, token: str, now: Optional[float] = None) -> bool:
        if not token or "." not in token:
            return False
        encoded, sig = token.rsplit(".", 1)
        expected = hmac.new(self._secret, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return False
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            return False
        ts = now if now is not None else time.time()
        return isinstance(payload, dict) and float(payload.get("exp", 0)) > ts

    def set_session_cookie(self, response: Response, request: Request) -> None:
        token = self.create_session_token()
        is_https = (
            self.settings.is_production
            or request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=self.settings.session_ttl_seconds,
            httponly=True,
            secure=is_https,
            samesite="lax",
            path="/",
        )

    def clear_session_cookie(self, response: Response) -> None:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")

    def is_authenticated(self, request: Request) -> bool:
        if not self.enabled:
            return True
        token = request.cookies.get(SESSION_COOKIE_NAME, "")
        return self.verify_session_token(token)


class SecurityMiddleware(BaseHTTPMiddleware):
    """Enforces CSP/security headers, per-IP rate limiting, and optional PIN gate on /api/*."""

    def __init__(self, app, settings: Settings, rate_limiter: SlidingWindowRateLimiter, pin_gate: PinGateManager):
        super().__init__(app)
        self.settings = settings
        self.rate_limiter = rate_limiter
        self.pin_gate = pin_gate

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Health check bypasses rate limiting and PIN gate for Cloud Run probes
        if path == "/healthz":
            response = await call_next(request)
            self._apply_headers(response, is_production=self.settings.is_production)
            return response

        # Per-IP rate limit on API routes
        if path.startswith("/api/"):
            ip = get_client_ip(request, self.settings.trusted_proxy_header)
            allowed, retry_after = self.rate_limiter.check(ip)
            if not allowed:
                resp = Response(
                    content=json.dumps({"detail": "Rate limit exceeded. Please retry shortly."}),
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": str(retry_after)},
                )
                self._apply_headers(resp, is_production=self.settings.is_production)
                return resp

            # Optional PIN gate protects all /api/* except /api/auth/* and /api/internal/warm (token/localhost gated)
            if self.pin_gate.enabled and not path.startswith("/api/auth/") and path != "/api/internal/warm":
                if not self.pin_gate.is_authenticated(request):
                    resp = Response(
                        content=json.dumps({"detail": "PIN authentication required.", "pin_required": True}),
                        status_code=401,
                        media_type="application/json",
                    )
                    self._apply_headers(resp, is_production=self.settings.is_production)
                    return resp

        response = await call_next(request)
        self._apply_headers(response, is_production=self.settings.is_production)
        return response

    @staticmethod
    def _apply_headers(response: Response, *, is_production: bool = False) -> None:
        response.headers.setdefault("Content-Security-Policy", STRICT_CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
