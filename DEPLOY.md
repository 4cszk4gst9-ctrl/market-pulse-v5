# Version 8.2
For personal free accounts use START-HERE.md and the private local launcher. The older script below is retained for reference.

# Deployment

First test locally using README.md. The supplied URL uses service market-pulse-v5 in us-west1. Verify the project ID and region independently. Deploy to staging first. A Cloud Run build or running service may incur charges.

For staging, provision only the secrets you possess and grant the service runtime identity access to those secrets. Export PROJECT_ID, REGION and SERVICE_NAME explicitly. The deployment helper accepts Secret Manager references via SECRET_BINDINGS, for example FRED_API_KEY=fred-key:1,SEC_IDENTITY=sec-identity:1. Leave out unconfigured services. Do not put secret values into SECRET_BINDINGS. Set optional APP_ACCESS_PIN_HASH and SESSION_SECRET together as secret references if enabling the application PIN.

- FRED_API_KEY enables the economic series catalog.
- SEC_IDENTITY is an identifying user agent with real contact information for EDGAR.
- FINNHUB_API_KEY and TWELVEDATA_API_KEY enable optional fallback providers.
- GEMINI_API_KEY enables optional summary rewrites. Configure GEMINI_MODEL on the service for a model available to your account.
- Yahoo, Stooq, US Treasury and Fiscal Data integrations use no user-supplied keys. Coverage depends on provider availability.

Run ./deploy-cloudrun.sh from the project root. It deploys privately. Review existing settings and access controls before targeting an existing service. Verify /healthz, /api/diagnostics, login if enabled, Research, Macro, CSV and Scenarios using authorized access. Check provider responses for actual data, dates and units. If verification fails, restore the previous revision's traffic. Local SQLite contents do not persist across Cloud Run instances.
