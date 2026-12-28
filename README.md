# Market Pulse v8.2
Read START-HERE.md first for the existing deployment and fallback behavior. Public FRED files and Yahoo statements are enabled.

Source upgrade from v7 export eba09bb. Build the React frontend before running FastAPI to serve both on one port.

## Run locally
Use Node 22 and Python 3.12. From this folder in a shell:

```bash
(cd frontend && npm ci && npm run typecheck && npm run build)
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd backend
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Open http://127.0.0.1:8080. For provider access export environment variables before starting uvicorn. The example environment file documents the names and is not loaded automatically. Alternatively build the Dockerfile at the repository root and run with an environment file outside the build context. See START-HERE.md.

## Workflows
- Market shows 8 global ETF proxies, sector and regional differences versus SPY in percentage points where observation dates agree, and the mood formula.
- Research defaults to CMCSA. Choose annual, quarterly or TTM. The optional filing cutoff applies to statement facts and ratios only. It filters dated SEC facts before selecting revisions. Current quotes, issuer classification, filing links and current valuation are separate. This is not a complete historical vintage database. Only USD financial facts are supported. Unsupported reporting units or unavailable market capitalization can leave blanks.
- Screener sorts and filters up to ten submitted symbols. Use raw dollar values for dollar thresholds and percentage points for margins. There is no market-wide index.
- Scenarios use USD listings only. Inputs are signed daily shocks. HYG is an ETF return in percent. Historical OLS estimates depend on the selected factors. A requested data range may contain fewer observations for newer listings. Check the sample size.
- Macro provides recent FRED observations and SPY comparisons. Connections shows configuration, not provider uptime.
- Compare → Portfolio assumptions sets starting capital, costs in bp per traded dollar, annual risk-free percent and methodology. Carry starts with weights accumulated over available history. Constant Treasury yields are proxies. Custom assumptions reset when leaving Compare and are not stored in the URL. CSV requests repeat the query, so new provider data can change results. Local non-USD growth is a normalized illustration. Use full FX conversion for USD interpretation. Confirm missing constituents before relying on a comparison.
- Existing Watchlist and tearsheets remain available. Legacy service and local-storage names are intentionally preserved.

## Validation
Run pytest from backend. For the optional offline browser check, build the frontend, install Playwright and its Chromium in your test environment, then run `PYTHONPATH=. python tests/browser_smoke.py` from backend. Set CHROMIUM_PATH if using an existing browser binary. It uses test providers and TestClient, not live feeds.

## Remaining constraints
Public FRED and Yahoo feeds were exercised locally. No cloud rollout or credentialed provider validation. SQLite cache is per instance. Test coverage does not certify every ticker, exchange calendar, corporate action or fiscal period. Raw-close fallback avoids switching bases but does not reconstruct missing adjustments. Recharts triggers a production bundle-size warning. See docs/Market-Pulse-Master-Prompt.md for the implementation brief.
