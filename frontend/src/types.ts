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
  currency_symbol: string;
  clickable: boolean;
  source: string;
}

export interface MarketMood {
  label: "Risk-On" | "Neutral / Mixed" | "Risk-Off";
  tone: "positive" | "neutral" | "negative";
  score: number;
  drivers: string[];
}

export interface MacroCatalyst {
  event: string;
  category: "FOMC" | "CPI" | "PCE" | string;
  date: string;
  days_until: number;
  source: string;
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
  cache_status?: string;
  age_seconds?: number;
  macro_tape: MacroTapeTile[];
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
  };
  fundamentals: {
    market_cap: number | null;
    pe_ratio: number | null;
    forward_pe: number | null;
    dividend_yield: number | null;
    next_earnings: string | null;
    sector: string | null;
    industry: string | null;
  };
  history: Array<{ date: string; close: number }>;
  news: TearsheetNewsItem[];
  sec_filings: SecFilingItem[];
}

export interface ThemeDefinition {
  key: string;
  id: string;
  name: string;
  short_name: string;
  description: string;
  tickers: string[];
}

export interface RiskMetrics {
  total_return_pct: number | null;
  annualized_vol_pct: number | null;
  max_drawdown_pct: number | null;
  return_vol_ratio: number | null;
  best_day_pct: number | null;
  worst_day_pct: number | null;
  beta_vs_other: number | null;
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
  kind: "ticker" | "theme" | "basket";
  id: string;
  label: string;
  full_name: string;
  tickers: string[];
  currencies: string[];
  missing_tickers: string[];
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

export interface CompareResponse {
  window: string;
  start_date: string;
  end_date: string;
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
  series: Array<{
    date: string;
    a_growth_10k: number;
    b_growth_10k: number;
    a_return_pct: number;
    b_return_pct: number;
    spread_pct: number;
    relative_ratio: number;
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
  source: string;
}

export interface SavedBasket {
  id: string;
  name: string;
  spec: string;
  tickers: string[];
  createdAt: string;
}
