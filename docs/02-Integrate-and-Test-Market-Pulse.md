# Prompt 2 — Integrate and validate the free APIs

Act as my senior Python, FastAPI and React engineer. Work directly in the attached Market Pulse v8.2 source. Inspect the existing implementation, implement missing fixes and run tests. Preserve working integrations, saved baskets, watchlists, deep links and financial methodology. Keep this deployment private for one user. Do not upgrade plans or incur cloud charges without approval.

## Setup

Start with START-HERE.md. Run the backend tests, npm ci, strict TypeScript and production build. Use run-private.sh for local testing, or use environment variables already provided securely by the operator. Never ask for raw keys in chat or print keys, authorization headers, contact addresses, secret-bearing request URLs or complete upstream error bodies. No credentials in frontend bundles. Run backend/check_free.py. Report separately which keys are present, which endpoints returned usable data, and which were skipped or denied.

## Integrations

- SEC_IDENTITY enables SEC submissions and company facts. Verify CMCSA annual, quarterly, TTM and historical filing cutoff behavior. Keep fallback statements out of historical filing-date results. Verify one figure against a filing.
- FRED_API_KEY is for the official personal FRED API. Validate FEDFUNDS, CPI_YOY, UNRATE and DGS10. Check units, dates, publication gaps and series changes. Confirm public CSV fallback when permitted and label its source. Do not use shared keys for other users.
- FINNHUB_API_KEY supports symbol search and news. TWELVEDATA_API_KEY supports daily price history when the primary source fails. Force provider failures with mocked responses to exercise the fallback paths without wasting quota.
- FMP_API_KEY enables an optional stable profile request. Test AAPL, CMCSA, DIS and NFLX where the plan permits. Use verified symbol and currency matches. Cache responses, combine duplicate calls and back off on quota errors. Keep quote-based market cap estimates identifiable. Do not assume premium statements, estimates or real-time data are included.
- Keep Treasury, Fiscal Data, existing price providers and deterministic brief available independently. Gemini is optional.

## Acceptance checks

Test all eight tabs. Confirm that CMCSA Research can display partial results if any one request fails. Screen CMCSA, DIS and NFLX. Check that absent metrics stay unavailable and never become zeros. Run the SaaS versus IaaS comparison, CSV export, sample USD scenario, macro history and a saved watchlist round trip. Exercise missing keys, HTTP 401/403/429, malformed data, timeouts, stale caches and currency mismatches. Add automated regression tests for any defect you correct. Check both desktop and mobile layouts.

Return the updated code, changed files, test results, remaining gaps and exact local run instructions. Clearly distinguish real provider checks, mocks and untested paths. If deployment is separately authorized, use Secret Manager references and a separate authenticated Cloud Run service. Verify access controls and usage rights before connecting credentials. Preserve the public production service and its traffic. Never claim a deployment succeeded without checking the deployed URL.
