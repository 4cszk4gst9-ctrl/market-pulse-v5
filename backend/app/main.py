"""FastAPI application entrypoint for Market Pulse v8 serving /api/* endpoints and the compiled React SPA."""

from __future__ import annotations

import asyncio
import csv
from datetime import date
import hmac
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .cache import TieredCacheStore
from .config import Settings, load_settings
from .db import PulseStore
from .diagnostics import build_diagnostics
from .macro_series import list_curated_fred_series
from .providers.edgar_client import EdgarClient
from .providers.fred_client import FredClient
from .providers.http_client import AsyncHTTPClient
from .providers.macro_news import MacroNewsProvider
from .providers.market_data import MarketDataProvider
from .security import (
    PinGateManager,
    SecurityMiddleware,
    SlidingWindowRateLimiter,
    get_client_ip,
    validate_ticker,
    validate_ticker_list,
    verify_pin,
)
from .services.compare_service import CompareService
from .services.macro_service import MacroService
from .services.pulse_service import PulseService
from .services.research_service import ResearchService
from .services.scenario_service import ScenarioService
from .services.tearsheet_service import TearsheetService
from .services.wire_service import WireService
from .themes import QUICK_MATCHUPS, THEMES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # avoid logging provider query keys


class PinLoginRequest(BaseModel):
    pin: str = Field(..., min_length=1, max_length=64)


class ScenarioRequest(BaseModel):
    target: str = Field(..., min_length=1, max_length=256)
    window: str = Field(default="3Y")
    initial_capital: float = Field(default=10_000.0, gt=0, le=1e9)
    shocks: dict[str, float] = Field(default_factory=dict)


def _resolve_static_dir(settings: Settings) -> Optional[Path]:
    candidates = []
    if settings.static_dir:
        candidates.append(Path(settings.static_dir))
    here = Path(__file__).resolve()
    candidates.extend(
        [
            here.parents[2] / "frontend" / "dist",
            here.parents[1] / "static",
            Path("/app/static"),
        ]
    )
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return None


def create_app(
    settings: Optional[Settings] = None,
    *,
    market_data: Optional[MarketDataProvider] = None,
    macro_news: Optional[MacroNewsProvider] = None,
    fred_client: Optional[FredClient] = None,
    edgar_client: Optional[EdgarClient] = None,
) -> FastAPI:
    cfg = settings or load_settings()
    store = PulseStore(cfg.db_path)
    tiered_cache = TieredCacheStore(cfg.db_path)
    http_client = AsyncHTTPClient(concurrency=cfg.http_concurrency, timeout=cfg.http_timeout_seconds)

    md_provider = market_data or MarketDataProvider(http_client, cfg)
    mn_provider = macro_news or MacroNewsProvider(http_client, cfg, cache_store=tiered_cache)
    fred = fred_client or FredClient(http_client, cfg, tiered_cache)
    edgar = edgar_client or EdgarClient(http_client, cfg, tiered_cache)

    pulse_service = PulseService(cfg, store, md_provider, mn_provider)
    macro_service = MacroService(fred, mn_provider)
    wire_service = WireService(tiered_cache, mn_provider, edgar)
    tearsheet_service = TearsheetService(md_provider, mn_provider, edgar=edgar)
    research_service = ResearchService(md_provider, mn_provider, edgar=edgar)
    scenario_service = ScenarioService(md_provider)
    compare_service = CompareService(md_provider, fred=fred, macro_news=mn_provider, edgar=edgar)

    rate_limiter = SlidingWindowRateLimiter(limit_per_minute=cfg.rate_limit_per_min)
    pin_gate = PinGateManager(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await http_client.close()

    # Disable OpenAPI/Swagger docs in production (returns 404 on /docs, /redoc, /openapi.json)
    app = FastAPI(
        title="Market Pulse v8",
        version="8.2.0",
        lifespan=lifespan,
        docs_url=None if cfg.is_production else "/docs",
        redoc_url=None if cfg.is_production else "/redoc",
        openapi_url=None if cfg.is_production else "/openapi.json",
    )

    app.state.settings = cfg
    app.state.store = store
    app.state.tiered_cache = tiered_cache
    app.state.http = http_client
    app.state.market_data = md_provider
    app.state.macro_news = mn_provider
    app.state.fred = fred
    app.state.edgar = edgar
    app.state.pulse_service = pulse_service
    app.state.macro_service = macro_service
    app.state.wire_service = wire_service
    app.state.tearsheet_service = tearsheet_service
    app.state.research_service = research_service
    app.state.scenario_service = scenario_service
    app.state.compare_service = compare_service
    app.state.rate_limiter = rate_limiter
    app.state.pin_gate = pin_gate

    app.add_middleware(
        SecurityMiddleware,
        settings=cfg,
        rate_limiter=rate_limiter,
        pin_gate=pin_gate,
    )

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "service": "market-pulse-v8", "env": cfg.env}

    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        return {
            "pin_required": pin_gate.enabled,
            "authenticated": pin_gate.is_authenticated(request),
        }

    @app.post("/api/auth/login")
    async def auth_login(body: PinLoginRequest, request: Request, response: Response):
        if not pin_gate.enabled:
            return {"authenticated": True, "pin_required": False}
        ip = get_client_ip(request, cfg.trusted_proxy_header)
        locked, retry_after = pin_gate.is_locked_out(ip)
        if locked:
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed PIN attempts. Try again in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )
        if verify_pin(body.pin, cfg.app_access_pin_hash):
            pin_gate.clear_failures(ip)
            pin_gate.set_session_cookie(response, request)
            return {"authenticated": True, "pin_required": True}
        locked_now, remaining, lock_secs = pin_gate.record_failure(ip)
        if locked_now:
            raise HTTPException(
                status_code=429,
                detail=f"PIN locked after {cfg.pin_max_attempts} failed attempts. Retry in {lock_secs}s.",
                headers={"Retry-After": str(lock_secs)},
            )
        raise HTTPException(
            status_code=401,
            detail=f"Invalid PIN. {remaining} attempt(s) remaining before lockout.",
        )

    @app.post("/api/auth/logout")
    async def auth_logout(response: Response):
        pin_gate.clear_session_cookie(response)
        return {"authenticated": not pin_gate.enabled, "pin_required": pin_gate.enabled}

    @app.post("/api/internal/warm")
    async def internal_warm(request: Request):
        """Optional Cloud Scheduler warmer protected by WARM_TOKEN header or localhost-only."""
        if cfg.warm_token:
            provided = request.headers.get("X-Warm-Token", "").strip()
            if not provided or not hmac.compare_digest(provided, cfg.warm_token):
                raise HTTPException(status_code=403, detail="Invalid or missing X-Warm-Token.")
        else:
            ip = get_client_ip(request, cfg.trusted_proxy_header)
            if ip not in ("127.0.0.1", "::1", "localhost", "testclient"):
                raise HTTPException(status_code=403, detail="Warm endpoint restricted to localhost unless WARM_TOKEN is set.")

        results = await asyncio.gather(
            pulse_service.refresh_pulse(),
            macro_service.get_macro_snapshot(force=True),
            wire_service.get_wire(force=True),
            return_exceptions=True,
        )
        return {
            "status": "warmed",
            "pulse": "error" if isinstance(results[0], Exception) else "ok",
            "macro": "error" if isinstance(results[1], Exception) else "ok",
            "wire": "error" if isinstance(results[2], Exception) else "ok",
        }

    @app.get("/api/pulse")
    async def get_pulse(force: bool = Query(default=False)):
        return await pulse_service.get_pulse(force_refresh=force)

    @app.get("/api/macro")
    async def get_macro(force: bool = Query(default=False)):
        return await macro_service.get_macro_snapshot(force=force)

    @app.get("/api/macro/series/{series_id}")
    async def get_macro_series(
        series_id: str,
        window: str = Query(default="5Y"),
        units: str = Query(default="auto"),
    ):
        return await macro_service.get_series(series_id, window=window, units=units)

    @app.get("/api/edgar/search")
    async def search_edgar_filings(
        q: str = Query(default="", min_length=1, max_length=120),
        forms: str = Query(default="10-K,10-Q,8-K"),
        entity: str = Query(default="", max_length=20),
        limit: int = Query(default=15, ge=1, le=25),
    ):
        return await edgar.search_filings(q, forms=forms, entity=entity, limit=limit)

    @app.get("/api/edgar/{symbol:path}")
    async def get_edgar_company(symbol: str, force: bool = Query(default=False)):
        validated = validate_ticker(symbol)
        return await edgar.get_company_edgar(validated, force=force)

    @app.get("/api/wire")
    async def get_market_wire(
        category: str = Query(default="all"),
        tickers: str = Query(default=""),
        limit: int = Query(default=40, ge=1, le=60),
        force: bool = Query(default=False),
    ):
        validated = validate_ticker_list(tickers, max_count=15) if tickers.strip() else []
        return await wire_service.get_wire(category=category, tickers=validated, limit=limit, force=force)

    @app.get("/api/search")
    async def search_equities(
        q: str = Query(default="", min_length=1, max_length=60),
        limit: int = Query(default=12, ge=1, le=20),
    ):
        results = await md_provider.search_symbols(q, limit=limit)
        return {"query": q.strip(), "results": results}

    @app.get("/api/tearsheet/{symbol:path}")
    async def get_tearsheet(symbol: str):
        validated = validate_ticker(symbol)
        return await tearsheet_service.get_tearsheet(validated)

    @app.get("/api/quotes")
    async def get_quotes(
        tickers: str = Query(default=""),
        include_earnings: bool = Query(default=False),
    ):
        validated = validate_ticker_list(tickers, max_count=20)
        quotes = await tearsheet_service.get_batch_quotes(validated, include_earnings=include_earnings)
        return {"quotes": quotes}

    @app.get("/api/diagnostics")
    async def get_diagnostics():
        return build_diagnostics(cfg)

    @app.get("/api/themes")
    async def get_themes():
        return {
            "themes": [
                {
                    "key": t.key,
                    "id": t.id,
                    "name": t.name,
                    "short_name": t.short_name,
                    "description": t.description,
                    "category": t.category,
                    "criteria": t.criteria,
                    "pure_play": list(t.pure_play),
                    "diversified": list(t.diversified),
                    "survivorship_disclosure": t.survivorship_disclosure,
                    "tickers": list(t.tickers),
                }
                for t in THEMES.values()
            ],
            "fred_series": list_curated_fred_series(),
            "quick_matchups": QUICK_MATCHUPS,
        }

    @app.post("/api/scenarios/analyze")
    async def analyze_scenario(body: ScenarioRequest):
        return await scenario_service.analyze(
            body.target,
            body.shocks,
            window=body.window,
            initial_capital=body.initial_capital,
        )

    @app.get("/api/research/peers")
    async def research_peers(symbols: str = Query(..., min_length=1, max_length=200)):
        parsed = validate_ticker_list(symbols, max_count=10)
        return await research_service.get_peers(parsed)

    @app.get("/api/research/{symbol}/overview")
    async def research_overview(symbol: str):
        sym = validate_ticker(symbol)
        return await research_service.get_overview(sym)

    @app.get("/api/research/{symbol}/financials")
    async def research_financials(symbol: str, period: str = Query(default="annual"), filed_by: Optional[date] = None):
        sym = validate_ticker(symbol)
        return await research_service.get_financials(sym, period=period, filed_by=filed_by.isoformat() if filed_by else None)

    @app.get("/api/research/{symbol}/valuation")
    async def research_valuation(symbol: str):
        sym = validate_ticker(symbol)
        return await research_service.get_valuation(sym)

    @app.get("/api/compare")
    async def compare_targets(
        left: str = Query(..., min_length=1, max_length=256),
        right: str = Query(..., min_length=1, max_length=256),
        window: str = Query(default="1Y"),
        rebalance: str = Query(default="drift"),
        fx: str = Query(default="local"),
        methodology: str = Query(default="period_start"),
        initial_capital: float = Query(default=10000.0, gt=0, le=1e9),
        tx_cost_bps: float = Query(default=0.0, ge=0.0, le=1000.0),
        rf_override: Optional[float] = Query(default=None, ge=-0.2, le=0.5),
        format: str = Query(default="json"),
    ):
        result = await compare_service.compare(
            left,
            right,
            window=window,
            rebalance=rebalance,
            fx=fx,
            methodology=methodology,
            initial_capital=initial_capital,
            tx_cost_bps=tx_cost_bps,
            rf_override=rf_override,
        )
        if format.strip().lower() == "csv":
            buf = io.StringIO()
            buf.write("\ufeff")  # UTF-8 BOM for Excel compatibility
            writer = csv.writer(buf)
            if result.get("chart_mode") == "dual_axis":
                writer.writerow(["date","left_value","right_value"])
                writer.writerows((r["date"], r["a_value"], r["b_value"]) for r in result["series"])
                return Response(content=buf.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=macro.csv"})
            writer.writerow([
                "date",
                "left_growth",
                "right_growth",
                "left_return_pct",
                "right_return_pct",
                "spread_pct",
                "relative_ratio",
                "left_drawdown_pct",
                "right_drawdown_pct",
                "rolling_corr_60d",
            ])
            for row in result.get("series") or []:
                writer.writerow([
                    row.get("date"),
                    row.get("a_growth_10k"),
                    row.get("b_growth_10k"),
                    row.get("a_return_pct"),
                    row.get("b_return_pct"),
                    row.get("spread_pct"),
                    row.get("relative_ratio"),
                    row.get("a_drawdown_pct"),
                    row.get("b_drawdown_pct"),
                    row.get("rolling_corr_60d"),
                ])
            return Response(
                content=buf.getvalue(),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="market-pulse-compare.csv"'},
            )
        return result

    # Always return JSON 404 on unknown /api/* routes (never SPA index.html)
    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    async def api_not_found(rest: str):
        return JSONResponse(
            status_code=404,
            content={"detail": f"API route '/api/{rest}' not found."},
        )

    # Serve compiled SPA static files when present
    static_dir = _resolve_static_dir(cfg)
    if static_dir is not None:
        index_html = static_dir / "index.html"
        static_root = static_dir.resolve()

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if cfg.is_production and full_path in ("docs", "redoc", "openapi.json"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            if full_path:
                candidate = (static_root / full_path).resolve()
                try:
                    candidate.relative_to(static_root)
                    if candidate.is_file():
                        return FileResponse(candidate)
                except ValueError:
                    return JSONResponse(status_code=404, content={"detail": "Not Found"})
            return FileResponse(index_html)

    return app


app = create_app()
