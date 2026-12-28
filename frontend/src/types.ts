export interface MacroTapeTile {
  id: string;
  symbol: string;
  label: string;
  kind: string;
  unit: string;
  value: number | null;
  display_value: string;
  change: number | null;
  change_pct: number | null;
  display_change: string;
  us2y?: number | null;
  us2y_change_bps?: number | null;
  sub_label?: string | null;
  currency_symbol: string;
  clickable: boolean;
  action?: "tearsheet" | "macro_drawer";
  as_of?: string | null;
  source: string;
}

export interface RegimeIndicator {
  label: string;
  left: string;
  right: string;
  ratio?: number | null;
  spread_1d_pct: number | null;
  spread_1m_pct: number | null;
  status: string;
  as_of?: string | null;
  source: string;
}

export interface MarketMood {
  label: "Risk-On" | "Neutral / Mixed" | "Risk-Off";
  tone: "positive" | "neutral" | "negative";
  score: number;
  delta_5d?: number | null;
  drivers: string[];
}

export interface MacroCatalyst {
  event: string;
  category: "FOMC" | "CPI" | "PCE" | "EARNINGS" | string;
  date: string;
  days_until: number;
  source: string;
  watchlist?: boolean;
  symbol?: string;
}

export interface SectorTile {
  symbol: string;
  name: string;
  short: string;
  price: number | null;
  currency_symbol: string;
  change_pct: number | null;
  return_1w: number | null;
  return_1m: number | null;
  relative_spy?: Record<string,number>;
  as_of?: string | null;
  source: string;
}

export interface GlobalMarketTile {
  symbol: string;
  name: string;
  region: string;
  benchmark: string;
  price: number | null;
  currency_symbol: string;
  change_pct: number | null;
  return_1w: number | null;
  return_1m: number | null;
  relative_spy?: Record<string,number>;
  as_of?: string | null;
  source: string;
}

export interface QuickMatchup {
  id: string;
  label: string;
  left: string;
  right: string;
  tagline: string;
}

export interface PulseResponse {
  generated_at: string;
  as_of?: string;
  source?: string;
  cache_status?: string;
  age_seconds?: number;
  macro_tape: MacroTapeTile[];
  regime_indicators?: {
    breadth_rsp_spy: RegimeIndicator;
    credit_hyg_lqd: RegimeIndicator;
  };
  market_mood: MarketMood;
  market_in_30_seconds: {
    bullets: string[];
    mode: "gemini" | "deterministic" | string;
  };
  upcoming_catalysts: MacroCatalyst[];
  sectors: SectorTile[];
  global_markets: GlobalMarketTile[];
  quick_matchups: QuickMatchup[];
}

export interface SearchResult {
  symbol: string;
  name: string;
  exchange: string;
  quote_type: string;
  currency: string;
  currency_symbol: string;
  source: string;
}

export interface TearsheetNewsItem {
  title: string;
  link: string;
  publisher: string;
  published_at: string | null;
  source: string;
}

export interface SecFilingItem {
  form: string;
  filing_date: string;
  report_date?: string | null;
  description: string;
  accession_number?: string;
  link: string;
}

export interface XbrlPeriodRow {
  period_end: string;
  label: string;
  revenue: number | null;
  operating_income: number | null;
  net_income: number | null;
  diluted_eps: number | null;
  operating_cash_flow: number | null;
  capex: number | null;
  free_cash_flow: number | null;
  cash_and_equivalents: number | null;
  total_debt: number | null;
  operating_margin_pct: number | null;
  net_margin_pct: number | null;
  revenue_yoy_pct: number | null;
  eps_yoy_pct: number | null;
}

export interface EdgarCompanyResponse {
  symbol: string;
  cik: string | null;
  entity_name: string | null;
  configured: boolean;
  status: string;
  degraded_reason?: string | null;
  filings: SecFilingItem[];
  financials: {
    quarterly: XbrlPeriodRow[];
    annual: XbrlPeriodRow[];
  };
  as_of: string | null;
  source: string;
  cache_status?: string;
  age_seconds?: number;
}

export interface EdgarSearchResult {
  form: string;
  filing_date: string;
  entity: string;
  description: string;
  link: string;
}

export interface TearsheetResponse {
  symbol: string;
  name: string;
  exchange: string;
  quote_type: string;
  currency: string;
  currency_symbol: string;
  price: number | null;
  previous_close: number | null;
  change: number | null;
  change_pct: number | null;
  as_of: string | null;
  source: string | null;
  returns: Record<string, number | null>;
  range_52w: {
    low: number | null;
    high: number | null;
    position_pct: number | null;
    ma50?: number | null;
    ma50_position_pct?: number | null;
    ma200?: number | null;
    ma200_position_pct?: number | null;
  };
  fundamentals: {
    market_cap: number | null;
    pe_ratio: number | null;
    forward_pe: number | null;
    dividend_yield: number | null;
    next_earnings: string | null;
    sector: string | null;
    industry: string | null;
    vol_1y_pct?: number | null;
    alpha_1y_vs_spy_pct?: number | null;
  };
  history: Array<{ date: string; close: number; spy_close?: number | null }>;
  news: TearsheetNewsItem[];
  sec_filings: SecFilingItem[];
  edgar?: EdgarCompanyResponse;
}

export interface ThemeDefinition {
  key: string;
  id: string;
  name: string;
  short_name: string;
  description: string;
  tickers: string[];
}

export interface FredSeriesDef {
  alias: string;
  id: string;
  fred_id: string;
  name: string;
  short_name: string;
  category: string;
  default_units: string;
  display_unit: string;
  frequency: string;
  description: string;
}

export interface MacroScorecardTile {
  alias: string;
  series_id: string;
  compare_spec: string;
  name: string;
  short_name: string;
  category: string;
  unit: string;
  latest: number | null;
  prior: number | null;
  delta: number | null;
  trend: "up" | "down" | "flat";
  as_of: string | null;
  source: string;
  status: string;
  sparkline: Array<{ date: string; value: number }>;
}

export interface MacroSnapshotResponse {
  fred_configured: boolean;
  degraded_reason: string | null;
  yield_curve: {
    tenors: string[];
    current: Array<number | null>;
    one_month_ago: Array<number | null>;
    one_year_ago: Array<number | null>;
    as_of: string | null;
    one_month_ago_date: string | null;
    one_year_ago_date: string | null;
    us2y: number | null;
    us10y: number | null;
    spread_2s10s_bps: number | null;
    shape: "Normal" | "Flat" | "Inverted" | "Unavailable" | string;
    source: string;
  };
  scorecard: MacroScorecardTile[];
  fiscal_snapshot: {
    total_public_debt: number | null;
    total_public_debt_trillions: number | null;
    delta_billions: number | null;
    record_date: string | null;
    history: Array<{ date: string; value: number }>;
    source: string;
  };
  curated_series: FredSeriesDef[];
  as_of: string | null;
  source: string;
  cache_status?: string;
  age_seconds?: number;
}

export interface WireItem {
  id: string;
  title: string;
  link: string;
  publisher: string;
  published_at: string | null;
  category: "fed" | "markets" | "sec";
  tickers: string[];
  form?: string | null;
  source: string;
}

export interface WireResponse {
  category: string;
  generated_at: string | null;
  as_of: string | null;
  cache_status?: string;
  age_seconds?: number;
  edgar_configured: boolean;
  source: string;
  items: WireItem[];
}

export interface RiskMetrics {
  total_return_pct: number | null;
  annualized_return_pct?: number | null;
  annualized_vol_pct: number | null;
  sharpe_ratio?: number | null;
  max_drawdown_pct: number | null;
  max_drawdown_recovery_days?: number | string | null;
  return_vol_ratio: number | null;
  best_day_pct: number | null;
  worst_day_pct: number | null;
  beta_vs_other: number | null;
  alpha_annualized_pct?: number | null;
  up_capture_pct?: number | null;
  down_capture_pct?: number | null;
}

export interface ConstituentRow {
  symbol: string;
  name: string;
  currency: string;
  currency_symbol: string;
  price: number | null;
  change_1d_pct: number | null;
  window_return_pct: number;
  ending_value: number;
  dollar_contribution: number;
  weight_start_pct: number;
}

export interface CompareLeg {
  total_turnover_pct?: number;
  total_tx_costs?: number;
  reconciled?: boolean;
  kind: "ticker" | "theme" | "basket" | "fred";
  id: string;
  label: string;
  full_name: string;
  tickers: string[];
  weights?: Record<string, number>;
  is_weighted?: boolean;
  currencies: string[];
  missing_tickers: string[];
  return_basis?: "total_return" | "price_only" | "macro_series" | string;
  unit?: string;
  latest?: number | null;
  ending_value_10k: number;
  risk: RiskMetrics;
  constituents: ConstituentRow[];
}

export interface StressBucket {
  count: number;
  avg_a_return_pct: number;
  avg_b_return_pct: number;
  median_b_return_pct: number;
  same_direction_pct: number;
  days: Array<{ date: string; a_return_pct: number; b_return_pct: number }>;
}

export interface CompareEventPin {
  date: string;
  category: "FOMC" | "CPI" | "SEC" | string;
  label: string;
  title: string;
  source: string;
}

export interface CompareResponse {
  methodology?: string;
  risk_free_source?: string;
  chart_mode?: "standard" | "dual_axis";
  window: string;
  rebalance?: "drift" | "monthly" | "quarterly" | "annual";
  fx_mode?: "local" | "usd";
  risk_free_rate_pct?: number;
  start_date: string;
  end_date: string;
  as_of?: string;
  sessions: number;
  left: CompareLeg;
  right: CompareLeg;
  mixed_currency: boolean;
  mixed_currency_disclosure: string | null;
  currencies: string[];
  correlation: {
    pearson: number | null;
    spearman: number | null;
  };
  verdict: string;
  horizons: Array<{
    horizon: string;
    a_return_pct: number | null;
    b_return_pct: number | null;
    diff_pct: number | null;
  }>;
  big_move_stress: {
    sample_size: number;
    on_a_biggest_up_days: StressBucket | null;
    on_a_biggest_down_days: StressBucket | null;
  };
  macro_regime?: {
    fred_label: string;
    equity_label: string;
    level_correlation: number | null;
    change_correlation: number | null;
    fred_start: number;
    fred_end: number;
    fred_unit: string;
    avg_equity_when_macro_rises_pct: number | null;
    avg_equity_when_macro_falls_pct: number | null;
    rising_observations: number;
    falling_observations: number;
  } | null;
  events?: CompareEventPin[];
  side_context?: {
    left_news: TearsheetNewsItem[];
    right_news: TearsheetNewsItem[];
    left_filings: SecFilingItem[];
    right_filings: SecFilingItem[];
  };
  series: Array<{
    date: string;
    a_value?: number;
    b_value?: number;
    a_growth_10k: number;
    b_growth_10k: number;
    a_return_pct: number;
    b_return_pct: number;
    spread_pct: number;
    relative_ratio: number;
    a_drawdown_pct?: number;
    b_drawdown_pct?: number;
    rolling_corr_60d?: number | null;
  }>;
}

export interface WatchlistQuote {
  symbol: string;
  name: string;
  exchange: string;
  currency: string;
  currency_symbol: string;
  price: number | null;
  change: number | null;
  change_pct: number | null;
  return_1w?: number | null;
  return_1m?: number | null;
  next_earnings?: string | null;
  as_of?: string | null;
  source: string;
}

export interface SavedBasket {
  id: string;
  name: string;
  spec: string;
  tickers: string[];
  weights?: Record<string, number>;
  createdAt: string;
}

export type TearsheetSectionTarget =
  "overview" | "financials" | "filings" | "news";

export interface DataProvenance {
  source: string;
  observation_date: string | null;
  retrieved_at: string;
  currency: string | null;
  unit: string;
  methodology: string;
  coverage_pct: number | null;
  expected_observations: number | null;
  actual_observations: number | null;
  freshness:
    | "live"
    | "fresh"
    | "stale_while_revalidate"
    | "cached_fallback"
    | "unavailable";
  missing_or_fallback: string | null;
}

export interface DiagnosticIntegration {
  id: string;
  name: string;
  requires_key: boolean;
  configured: boolean;
  status: string;
  notes: string;
}

export interface DiagnosticsResponse {
  version: string;
  generated_at: string;
  env: string;
  integrations: DiagnosticIntegration[];
  configured_count: number;
  total_count: number;
}

export interface ScenarioFactorResult {
  factor: string;
  label: string;
  symbol: string;
  unit: string;
  shock: number;
  beta: number;
  std_error: number;
  t_stat: number | null;
  impact_pct: number;
  impact_usd: number;
}

export interface ScenarioAnalyzeResponse {
  target: { id: string; label: string; kind: string; tickers: string[] };
  window: string;
  status: "ok" | "unavailable";
  reason?: string;
  sample_size?: number;
  r_squared?: number;
  adj_r_squared?: number;
  estimated_impact_pct: number | null;
  estimated_impact_usd: number | null;
  uncertainty_range_pct: { low_95: number; high_95: number } | null;
  factors: ScenarioFactorResult[];
  limitations?: string[];
  disclosure: string;
  provenance?: DataProvenance;
}
