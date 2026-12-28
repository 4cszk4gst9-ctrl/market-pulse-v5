#!/usr/bin/env bash
# Market Pulse v5 — 1-Click Google Cloud Run ($0/month scale-to-zero) Deploy Script
# Uses stock python3 stdlib for optional PBKDF2-SHA256 PIN hashing (zero venv dependency).
set -euo pipefail

SERVICE_NAME="${SERVICE_NAME:-market-pulse-v5}"
REGION="${REGION:-us-east1}"
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project --quiet 2>/dev/null || true)}"

if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "Error: No Google Cloud project configured."
  echo "Set PROJECT_ID=<your-project-id> or run: gcloud config set project <your-project-id> --quiet"
  exit 1
fi

echo "==> Deploying ${SERVICE_NAME} to Google Cloud Run"
echo "    Project : ${PROJECT_ID}"
echo "    Region  : ${REGION}"

# Optional PIN gate hashing via stock python3 stdlib (no virtualenv or pip packages needed)
APP_ACCESS_PIN_HASH="${APP_ACCESS_PIN_HASH:-}"
SESSION_SECRET="${SESSION_SECRET:-}"

if [[ -n "${APP_ACCESS_PIN:-}" && -z "${APP_ACCESS_PIN_HASH}" ]]; then
  echo "==> Hashing APP_ACCESS_PIN with PBKDF2-SHA256 (310,000 iterations) using stock python3..."
  APP_ACCESS_PIN_HASH="$(python3 -c '
import hashlib, os, secrets
pin = os.environ["APP_ACCESS_PIN"].encode("utf-8")
salt = secrets.token_bytes(16)
digest = hashlib.pbkdf2_hmac("sha256", pin, salt, 310000)
print(f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}")
')"
fi

if [[ -n "${APP_ACCESS_PIN_HASH}" && -z "${SESSION_SECRET}" ]]; then
  SESSION_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
fi

# Build Cloud Run environment variable string (scale-to-zero + hardened production defaults)
ENV_VARS="ENV=production,TRUSTED_PROXY_HEADER=X-Forwarded-For,DB_PATH=/tmp/market_pulse_v5.db"
[[ -n "${APP_ACCESS_PIN_HASH}" ]] && ENV_VARS="${ENV_VARS},APP_ACCESS_PIN_HASH=${APP_ACCESS_PIN_HASH}"
[[ -n "${SESSION_SECRET}" ]] && ENV_VARS="${ENV_VARS},SESSION_SECRET=${SESSION_SECRET}"
[[ -n "${GEMINI_API_KEY:-}" ]] && ENV_VARS="${ENV_VARS},GEMINI_API_KEY=${GEMINI_API_KEY}"
[[ -n "${GEMINI_MODEL:-}" ]] && ENV_VARS="${ENV_VARS},GEMINI_MODEL=${GEMINI_MODEL}"
[[ -n "${TWELVEDATA_API_KEY:-}" ]] && ENV_VARS="${ENV_VARS},TWELVEDATA_API_KEY=${TWELVEDATA_API_KEY}"
[[ -n "${FINNHUB_API_KEY:-}" ]] && ENV_VARS="${ENV_VARS},FINNHUB_API_KEY=${FINNHUB_API_KEY}"
[[ -n "${FRED_API_KEY:-}" ]] && ENV_VARS="${ENV_VARS},FRED_API_KEY=${FRED_API_KEY}"
[[ -n "${SEC_IDENTITY:-}" ]] && ENV_VARS="${ENV_VARS},SEC_IDENTITY=${SEC_IDENTITY}"

echo "==> Building container and deploying to Cloud Run (min-instances=0 for \$0/month idle)..."
CLOUDSDK_CORE_INTERACTIVE_UX_STYLE=OFF gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --source=. \
  --allow-unauthenticated \
  --port=8080 \
  --memory=512Mi \
  --cpu=1 \
  --min-instances=0 \
  --max-instances=2 \
  --concurrency=40 \
  --timeout=60 \
  --set-env-vars="${ENV_VARS}" \
  --quiet

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format='value(status.url)' \
  --quiet)"

echo ""
echo "==> Deployment complete!"
echo "    Live URL : ${SERVICE_URL}"
echo "    Health   : ${SERVICE_URL}/healthz"
echo ""
echo "iPhone Home Screen (PWA): Open ${SERVICE_URL} in Safari -> Share -> Add to Home Screen."
