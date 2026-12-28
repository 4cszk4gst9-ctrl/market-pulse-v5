# Market Pulse 8.2 • Private local setup

Use the two numbered prompts in docs for assisted setup and further testing. You can run this version directly. No paid data plan is required for the local application itself. Coverage and personal-use rights depend on each provider.

## Quick start

Use Python 3.12 and Node 22. In macOS, Linux or WSL, from the extracted folder that contains this file, run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run typecheck && npm run build)
bash run-private.sh
```

Enter your real SEC application name and contact email for SEC_IDENTITY. Enter the four provider keys at the hidden prompts, or press Enter to skip any. Only enter keys in a trusted local terminal. The launcher uses the current process environment and writes no credential files. The checks send each configured credential to its own provider and consume a small number of requests. The app then starts on http://127.0.0.1:8080. Press Ctrl+C to stop. Re-run the launcher to restart. The app does not load .env files automatically.

The Connections screen checks configuration only. The separate check_free.py script tests the actual API responses for one example per provider. A successful probe does not guarantee coverage for other symbols. With an activated virtual environment and variables already exported, run python backend/check_free.py separately. HTTP 401/403 can mean a credential or access issue. For 429 wait for quota reset. No usable data can indicate plan limitations. Never paste credentials into chat.

## Coverage

- SEC filings and dated historical facts require SEC_IDENTITY. Yahoo Finance provides limited latest USD statements when available. The application labels provider and estimated values. If market capitalization is missing the app can estimate it from recent share counts. Splits, multiple share classes and issuance can distort estimates and ratios.
- FRED requires a personal application key for its API. Public CSV availability varies. Check observation dates and permissions.
- Finnhub supports news and search. Twelve Data provides daily price fallback. FMP profile data supplements missing market cap and sector information for supported companies. Its 220-request rolling daily guard is process-local and resets on restart. It is not a universal quota manager.
- Optional Gemini is skipped. Deterministic summaries still work. No free plan guarantees complete international data, intraday feeds or consensus estimates.

## Optional cloud setup

Local use is the default. Do not add personal credentials to the existing public app. Cloud services may incur costs. Only after reviewing provider rights, runtime identity and billing, set PROJECT_ID in Cloud Shell and supply existing Secret Manager references through SEC_IDENTITY_REF, FRED_API_KEY_REF, FINNHUB_API_KEY_REF, TWELVEDATA_API_KEY_REF and FMP_API_KEY_REF. Each reference has form secret-name:1. Grant the runtime service account access only to the needed secrets. The optional stage-v82.sh targets a separate service named market-pulse-private-v82 in us-west1 and checks the prior project's number. Verify IAM denies public access and limits invocation to you. The helper was syntax checked only. No cloud deployment has been made.
