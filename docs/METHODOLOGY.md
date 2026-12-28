# Market Pulse v8 — Quantitative & Financial Methodology

## 1. Price Normalization & Return Basis
Implemented in `backend/app/analytics/returns.py`.
- Bars are explicitly inspected for `adj_close` vs. `close`.
- Raw close bars without dividend/split adjustment are **never** labeled `total_return`; providers report `return_basis` (`total_return`, `split_adjusted`, `mixed`, or `raw_close`) and `adjustment_coverage_pct`.
- Strict trailing horizon returns (`1D`, `1W`, `1M`, `3M`, `YTD`, `1Y`, `3Y`) return `null` with an `unavailable_reason` when history is insufficient.

## 2. Causal FX Conversion
Implemented in `backend/app/analytics/fx.py`.
- Non-USD series convert to USD using forward-fill only (`ffill(limit=3)`). **Backward-fill (`bfill`) is strictly prohibited** to prevent look-ahead bias.
- Total USD return decomposes multiplicatively: $(1 + r_{\text{usd}}) = (1 + r_{\text{local}})(1 + r_{\text{fx}})$.
- Basket `fx_mode` is labeled `"usd"` **only** when 100% of non-USD constituents are fully converted; otherwise `"partial_usd"` or `"local"` with `unconverted_tickers`.

## 3. Holdings-Level Portfolio Ledger & Reconciliation
Implemented in `backend/app/analytics/ledger.py`.
- Supports `drift`, `monthly`, `quarterly`, and `annual` rebalancing with optional transaction costs (`tx_cost_bps`) and turnover calculation.
- Enforces the exact accounting invariant on every simulation:
  $$\text{Initial Capital} + \sum_{i} \text{Gross Contribution}_i - \text{Total Tx Costs} = \text{Ending Value}$$
- Default comparison `methodology` is `period_start`, ensuring the summary return, chart ending value, constituent contributions, and matching horizon-table row reconcile identically.

## 4. Risk & Statistical Analytics (Zero `scipy`)
Implemented in `backend/app/analytics/risk.py`.
- Minimum sample-size gates: `20` obs for annualized return/vol and correlations; `60` obs for Sharpe, Sortino, OLS Beta/Alpha, Tracking Error, Information Ratio, Up/Down Capture, Historical VaR(95%), and Expected Shortfall(95%).
- Risk-free rate is sourced from U.S. Treasury yields (`3M` / `2Y` / `10Y`) or an explicit user `rf_override`; no silent hardcoded `4%` fallback is used.
- Simple `excess_return_pct` is kept strictly separate from OLS regression Jensen's `alpha_annualized_pct`.

## 5. SEC EDGAR XBRL & Fundamental Ratios
Implemented in `backend/app/providers/edgar_client.py` and `backend/app/analytics/fundamentals.py`.
- Supports up to 20Q quarterly, 10Y annual, and TTM statements across `us-gaap` and `ifrs-full` tags.
- Cumulative YTD cash flows are de-cumulated to discrete quarters (`Q2 = 6M - Q1`, `Q3 = 9M - 6M`, `Q4 = FY - 9M`).
- Missing debt is reported as `null` (`debt_basis: "unavailable"`), never coerced to `0`. `LongTermDebtNoncurrent` and combined `LongTermDebt` are separated to avoid double-counting.
- YoY growth matches actual calendar distance (`330–400` days prior) rather than row offset `idx - 4`.
- Banks and insurers (detected via SIC `60xx/61xx/63xx/64xx` or sector/industry) suppress industrial `ROIC`, `Net Debt`, `Net Debt/EBITDA`, `Interest Coverage`, and `EV` multiples.

## 6. Multi-Factor OLS Scenario Stress Testing
Implemented in `backend/app/analytics/scenarios.py`.
- Uses `numpy.linalg.lstsq` / `pinv` across `equity_spy_pct`, `treasury_10y_bps`, `usd_dxy_pct`, `oil_pct`, `gold_pct`, `vix_pts`, and `hyg_return_pct`.
- Reports factor betas, standard errors, t-stats, $R^2$ / adjusted $R^2$, 95% residual prediction range, and limitations.
- Samples with `< 60` aligned observations return `status: "unavailable"` rather than implying zero risk.
