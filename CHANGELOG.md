# v8.2
Optional FMP profiles, connection probes, private local launcher and free-tier setup. Version 8.1 added Yahoo USD statement fallback, public FRED CSV retrieval and peer quotes.

# v8 changes

Research, peer screen, scenario analysis, macro history, diagnostics, expanded global coverage, portfolio controls and regression tests. Mixed adjustments fall back to consistent raw prices. HYG shocks now require hyg_return_pct. The private deployment helper expects explicit service settings. See README.md.

# Changelog

## 7.0.0 — Financial Research & Cross-Asset Intelligence Terminal
- **Phase 1 — Financial Integrity**
  - Added centralized `backend/app/provenance.py` and `backend/app/analytics/{returns,fx,ledger,risk,concentration}.py`.
  - Fixed basket period-start vs. horizon-table return contradiction (`methodology=period_start|continuous_strategy`).
  - Replaced static attribution with a reconciled holdings-level ledger across `drift`, `monthly`, `quarterly`, and `annual` rebalancing plus optional `tx_cost_bps` and turnover.
  - Eliminated FX `.bfill()` look-ahead bias; added bounded `ffill(limit=3)`, local vs. FX decomposition, and honest `"usd"` vs. `"partial_usd"` vs. `"local"` labels.
  - Stopped copying raw `close` into `adj_close` in Yahoo, Twelve Data, and Stooq parsers; now emits explicit `return_basis` and `adjustment_coverage_pct`.
  - Added sample-size gates, sourced risk-free rate (no silent hardcoded `0.04`), Sortino, TE/IR, VaR(95%), Expected Shortfall(95%), and separated `excess_return_pct` vs. OLS `alpha_annualized_pct`.
  - Rejected non-finite (`NaN`/`Inf`) basket weights with HTTP 400 and increased canonical weight precision to 4 decimals.
- **Phase 2 — Fundamental Equity Research Engine**
  - Added `backend/app/analytics/fundamentals.py` (industry-adaptive ratios, bank/insurer suppression, negative-denominator guards, valuation multiples).
  - Upgraded `backend/app/providers/edgar_client.py` to 20Q/10Y/TTM XBRL, YTD cash-flow de-cumulation, safe debt extraction, strict calendar-matched YoY, `ifrs-full` fallback, and `BRK-B`/`BF-B` lookup support.
  - Added `backend/app/services/research_service.py` and `/api/research/{symbol}/{overview,financials,valuation}` + `/api/research/peers`.
- **Phase 3 — Cross-Asset Compare & Statistical Scenarios**
  - Expanded `backend/app/themes.py` to 18 themes with `criteria`, `pure_play`/`diversified` tags, and survivorship disclosures (preserving all 6 legacy theme IDs).
  - Added `backend/app/analytics/scenarios.py`, `backend/app/services/scenario_service.py`, `POST /api/scenarios/analyze`, and `format=csv` export on `GET /api/compare`.
- **Phase 4 — Market & Macro Intelligence**
  - Expanded `backend/app/macro_series.py` to 8 canonical macro domains (24 curated series), distinguishing `GFDEBTN` (Total Public Debt) from `FYGFDPUN` (Debt Held by the Public).
  - Added non-secret `backend/app/diagnostics.py` and `GET /api/diagnostics` for all 7 integrations.
  - Added `disclosure_tier` and `quality_rank` sorting to `backend/app/services/wire_service.py`.
- **Phase 5 — Frontend v7 Integration**
  - Added Vite `manualChunks` splitting (app chunk reduced from `708.02 kB` to `129.19 kB` / `29.05 kB` gzip).
  - Added v7 TypeScript types, API methods, and **Export CSV** button in `CompareTab.tsx`.
- **Phase 6 — Production Readiness**
  - Added `docs/METHODOLOGY.md`, `docs/API.md`, and `CHANGELOG.md`.
  - Verified 50/50 backend pytest tests and clean frontend `tsc --noEmit && vite build`.
