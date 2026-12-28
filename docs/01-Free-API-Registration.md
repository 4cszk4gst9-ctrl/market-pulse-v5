# Prompt 1 — Register free data access for Market Pulse

Act as my browser assistant. Help me register for free API access for Market Pulse, a private, single-user research app for my own US equity, portfolio and macroeconomic analysis. Keep the app private. I want no paid plans, billing activation, credit cards, time-limited paid trials, subscriptions that renew at a cost, or commercial data licenses.

First check each official site for current free access, usage rights, required information, limits and supported endpoints. Reuse existing accounts when available. Work through each eligible free registration. Let me enter credentials, verify email, complete MFA and CAPTCHAs, and accept terms personally. Ask before submitting personal information or creating an account. If a provider requires payment, an unsupported use, or inaccurate information, skip it and continue with the others. Do not create duplicate accounts.

## Order of work

1. SEC EDGAR — https://www.sec.gov/search-filings/edgar-application-programming-interfaces
   No API registration. Help me prepare SEC_IDENTITY using Market Pulse and my real monitored contact email. Explain that the app sends this identity to the SEC with data requests. Do not register me as a securities filer.
2. FRED — https://fred.stlouisfed.org/docs/api/api_key.html
   Sign in or create a free account. Request a distinct key for my personal Market Pulse installation. Use FRED_API_KEY.
3. Finnhub — https://finnhub.io/register
   Select the free personal plan. Verify stock symbol search and general market news access. Use FINNHUB_API_KEY.
4. Twelve Data — https://twelvedata.com/pricing
   Select the free individual Basic plan. Check daily price history for US stocks, credit limits and private display rights. Use TWELVEDATA_API_KEY.
5. Financial Modeling Prep — https://site.financialmodelingprep.com/pricing-plans
   Select Basic only if still free. Verify whether the stable profile endpoint is included and whether my intended local use is permitted. Use FMP_API_KEY. Mark restricted symbols or features clearly.

If asked for a description and accurate for the installation, use “Market Pulse is my private, single-user research application. I use it to explore economic indicators, public company financial statements and historical performance. I do not resell data or share API keys.”

Keep credentials out of chat, screenshots, reports, repositories, URLs in messages and browser storage for the app. Let me save each key directly into my password manager. Do not ask me to send the keys here. Skip Gemini, which is optional. Do not change the existing public website or deploy anything.

Finish with a checklist for each provider showing account status, plan, access limits, environment variable name, whether the intended endpoint was actually tested and any step I still need to complete. Use “untested” if you have only seen the dashboard. Do not include secret values.
