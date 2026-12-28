# Market Pulse v8 — REST API Reference

Base URL: same-origin (`/api/*`). All third-party calls happen server-side.
Production mode (`ENV=production`) disables `/docs`, `/redoc`, and `/openapi.json` and enforces strict CSP.

## Core & Diagnostics
- `GET /healthz` — Liveness probe (bypasses rate limit & PIN gate).
- `GET /api/diagnostics` — Non-secret status for all 7 integrations (`yahoo_finance`, `us_treasury`, `twelvedata`, `finnhub`, `fred`, `sec_edgar`, `gemini`).
- `GET /api/auth/status`, `POST /api/auth/login`, `POST /api/auth/logout` — Optional PIN gate & HMAC cookie session.
- `POST /api/internal/warm` — Cache warmer (protected by `WARM_TOKEN` header or localhost-only).

## Market & Macro Intelligence
- `GET /api/pulse` — Macro tape, mood gauge, sectors, global markets, and 5 quick matchups.
- `GET /api/macro` — Yield curve (1M–30Y), scorecard, fiscal debt snapshot, and **8-domain** grouped series catalog (`domain_order`, `domains`).
- `GET /api/macro/series/{series_id}?window=5Y&units=auto` — Historical FRED series observations.
- `GET /api/wire?category=all&tickers=&limit=40` — Deduplicated Fed RSS, market news, and SEC filings with `disclosure_tier` (`primary_disclosure` / `financial_journalism`) and `quality_rank`.

## Compare, Themes & Scenarios
- `GET /api/themes` — **18 institutional themes** with `category`, `criteria`, `pure_play`, `diversified`, and `survivorship_disclosure`.
- `GET /api/compare?left=...&right=...&window=1Y&rebalance=drift|monthly|quarterly|annual&fx=local|usd&methodology=period_start|continuous_strategy&initial_capital=10000&tx_cost_bps=0&rf_override=&format=json|csv`
- `POST /api/scenarios/analyze` — Multi-factor OLS stress test `{ target, window, initial_capital, shocks }`.

## Fundamental Equity Research & EDGAR
- `GET /api/research/{symbol}/overview`
- `GET /api/research/{symbol}/financials?period=annual|quarterly|ttm`
- `GET /api/research/{symbol}/valuation`
- `GET /api/research/peers?symbols=AAPL,MSFT,...`
- `GET /api/edgar/{symbol}`
- `GET /api/edgar/search?q=...&forms=10-K,10-Q,8-K`
- `GET /api/tearsheet/{symbol}`
- `GET /api/quotes?tickers=...&include_earnings=false`
- `GET /api/search?q=...&limit=12`

Financials accept optional filed_by=YYYY-MM-DD. HYG shocks use hyg_return_pct. Non-USD scenario targets and missing histories return HTTP 422. Explicit equity comparison periods require sufficient overlapping sessions. MAX uses available history.
