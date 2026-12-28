#!/usr/bin/env bash
set -euo pipefail
set +x
cd "$(dirname "$0")/backend"
for name in SEC_IDENTITY FRED_API_KEY FINNHUB_API_KEY TWELVEDATA_API_KEY FMP_API_KEY; do
  if [[ -z "${!name:-}" ]]; then
    read -r -s -p "$name (hidden, Enter skips): " value
    echo
    if [[ -n "$value" ]]; then export "$name=$value"; fi
    unset value
  fi
done
python check_free.py
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
