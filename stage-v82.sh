#!/usr/bin/env bash
# Run from extracted project root in authenticated Google Cloud Shell.
set -euo pipefail
project="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
service=market-pulse-private-v82
region=us-west1
[[ -n "$project" && "$project" != "(unset)" ]] || { echo "Set PROJECT_ID first."; exit 1; }
number=$(gcloud projects describe "$project" --format='value(projectNumber)')
[[ "$number" = 1045008858939 ]] || { echo "Project number does not match the supplied service URL."; exit 1; }
echo "Deploying a separate private service $service"
args=()
refs=()
for var in FMP_API_KEY FRED_API_KEY SEC_IDENTITY TWELVEDATA_API_KEY FINNHUB_API_KEY GEMINI_API_KEY; do
  binding="${var}_REF"
  ref="${!binding:-}"
  if [[ -n "$ref" ]]; then
    [[ "$ref" =~ ^[A-Za-z0-9_-]+:[0-9]+$ ]] || { echo "Expected secret-name:version for $binding";exit 1; }
    refs+=("$var=$ref")
  fi
done
if (( ${#refs[@]} )); then
  args+=("--update-secrets=$(IFS=,; echo "${refs[*]}")")
fi
gcloud run deploy "$service" --project="$project" --region="$region" --source=. --no-allow-unauthenticated --max-instances=1 "${args[@]}"
gcloud run services describe "$service" --project="$project" --region="$region" --format='yaml(status.traffic)'
