#!/usr/bin/env bash
set -euo pipefail
: "${PROJECT_ID:?Set PROJECT_ID}" "${SERVICE_NAME:?Set a staging SERVICE_NAME}" "${REGION:?Set REGION}"
args=()
if [[ -n "${SECRET_BINDINGS:-}" ]]; then
  args+=("--update-secrets=$SECRET_BINDINGS")
fi
gcloud run deploy "$SERVICE_NAME" --source=. --project="$PROJECT_ID" --region="$REGION" \
  --no-allow-unauthenticated --port=8080 --update-env-vars=ENV=production \
  --memory=512Mi --min-instances=0 --max-instances=2 "${args[@]}"
