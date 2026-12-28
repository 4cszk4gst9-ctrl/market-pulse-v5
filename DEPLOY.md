# Deploying Market Pulse v5 on Google Cloud Run ($0/month)

Market Pulse v5 is packaged as a single non-root multi-stage container (`Dockerfile`) that serves both the FastAPI `/api/*` backend and the compiled React SPA on `$PORT` (default `8080`). With `--min-instances=0`, idle usage scales to zero and stays comfortably within the Google Cloud Run free tier for personal/research use.

## 1. Prerequisites
- A Google Cloud project (`PROJECT_ID`) with Cloud Run and Cloud Build enabled (or a Starter Tier project).
- `gcloud` CLI authenticated (`gcloud projects list --limit=1 --quiet`).
- **Zero paid API keys required.** All market data, US Treasury yields, BLS catalysts, and RSS headlines work out of the box.

## 2. 1-Click Deployment

```bash
chmod +x deploy-cloudrun.sh
PROJECT_ID="your-gcp-project-id" REGION="us-east1" ./deploy-cloudrun.sh
```

### Optional: Protect with a Personal Access PIN (PBKDF2-SHA256)
`deploy-cloudrun.sh` hashes your PIN locally using stock `python3` stdlib (`hashlib.pbkdf2_hmac`, 310,000 iterations, zero virtualenv required) and generates a random `SESSION_SECRET`:

```bash
PROJECT_ID="your-gcp-project-id" \
REGION="us-east1" \
APP_ACCESS_PIN="246810" \
./deploy-cloudrun.sh
```

### Optional Free Data Keys
You can pass any of these optional environment variables before running `./deploy-cloudrun.sh`:
- `GEMINI_API_KEY` — optional grounded rewrite of **Market in 30 Seconds** via `google-genai` (`gemini-helium`)
- `TWELVEDATA_API_KEY` — Twelve Data free tier (800 req/day) global OHLCV fallback
- `FINNHUB_API_KEY` — Finnhub free tier (60 req/min) global symbol search fallback
- `FRED_API_KEY` — Federal Reserve Economic Data yield fallback
- `SEC_IDENTITY` — e.g. `"YourName you@example.com"` to enable US SEC EDGAR 8-K / Form 4 filings

## 3. Install on iPhone Home Screen (PWA)
1. Open the deployed Cloud Run URL in **Safari** on your iPhone.
2. Tap the **Share** button (`↑`).
3. Tap **Add to Home Screen** → **Add**.
4. Launch **Market Pulse** full-screen from your Home Screen. Your starred Watchlist tickers and custom baskets are stored in browser `localStorage`, so they persist even when Cloud Run scales to zero.

## 4. Production Security Defaults
- Runs as non-root `appuser` (`UID 10001`).
- `ENV=production` disables `/docs`, `/redoc`, and `/openapi.json` (returns HTTP 404).
- Unknown `/api/*` paths return JSON `404`.
- Strict Content-Security-Policy (`default-src 'self'`, `font-src 'self'`, zero external CDN fonts).
- Proxy-aware per-IP rate limiting (`TRUSTED_PROXY_HEADER=X-Forwarded-For`).
- Strict ticker & basket allowlist regex (`^[A-Za-z0-9.\-^=]{1,15}$`, max 15 tickers per basket).
- Optional PBKDF2-SHA256 PIN gate with `HttpOnly`, `Secure`, `SameSite=Lax` signed session cookies and 5-attempt lockout.
