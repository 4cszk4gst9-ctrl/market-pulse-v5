# Market Pulse v5 — Global Market Pulse & Equity/Basket Research Terminal

A fast, zero-assumed-portfolio global macro dashboard, worldwide equity tearsheet lookup, and equal-weight basket comparison terminal engineered for **1-click Google Cloud Run ($0/month)** deployment and **iPhone Home Screen (PWA)** use.

## Highlights
- **3 Clean Tabs (`Market` | `Compare` | `Watchlist`), Zero Assumed Portfolio:**
  - **Market:** 9-tile Macro Tape Strip (`SPY`, `QQQ`, `IWM`, `US 10Y`, `2s10s`, `^VIX`, `WTI CL=F`, `Gold GC=F`, `DXY DX-Y.NYB`), **Market in 30 Seconds** (grounded bullets + optional `GEMINI_API_KEY` rewrite), **Market Mood** gauge, **Upcoming Macro Catalysts** (FOMC, CPI, PCE), **11 US GICS Sectors Heatmap**, **Global Markets Row** (`EWJ`, `EZU`, `EWU`, `EEM`), and 5 one-click **Quick Research Matchups**.
  - **Global Equity Lookup & Tearsheet Drawer:** Header search with visible blue **Search** button (`enterKeyHint="search"`) + `⌘K` shortcut covering US and international exchanges (`.T`, `.AS`, `.DE`, `.PA`, `.L`, `.TO`, `.HK`, `.AX`, `.SW`, `.NS`, etc.), local currency formatting (`$`, `€`, `¥`, `£`, `C$`, `HK$`), 1D–1Y returns, Recharts chart, 52-week range bar, fundamentals, disambiguated RSS headlines, and optional SEC 8-K/Form 4 filings.
  - **Compare & Baskets + Watchlist:** Head-to-head comparison across any global tickers, 6 built-in themes (`THEME:SAAS`, `THEME:IAAS`, `THEME:SEMIS`, `THEME:MAG7`, `THEME:BANKS`, `THEME:GLOBAL_LEADERS`), and custom `BASKET:T1,T2,...` equal-weight `$10,000` buy-and-hold baskets with `ffill(limit=2)` cross-exchange alignment, mixed-currency disclosure, 4 Recharts chart modes, Big-Move Stress, pandas/numpy Spearman correlation (zero `scipy`), and `localStorage` Watchlist persistence.
- **Free Multi-Source Global Data Stack:** Async Yahoo Finance (`query1` → `query2` failover, `curl_cffi` Chrome impersonation + `httpx` fallback), optional Twelve Data & Finnhub REST fallbacks, Stooq CSV global suffix fallback, US Treasury XML yields, BLS/Fed/BEA macro catalysts, and SQLite cold-start persistence with `stale_while_revalidate`.

## Local Development

```bash
# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

See [DEPLOY.md](./DEPLOY.md) for 1-click Google Cloud Run deployment and iPhone PWA installation.
