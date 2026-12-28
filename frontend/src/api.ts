import type {
  CompareResponse,
  EdgarCompanyResponse,
  EdgarSearchResult,
  FredSeriesDef,
  MacroSnapshotResponse,
  PulseResponse,
  QuickMatchup,
  SearchResult,
  TearsheetResponse,
  ThemeDefinition,
  WatchlistQuote,
  WireResponse,
} from "./types";

export class ApiError extends Error {
  status: number;
  pinRequired: boolean;

  constructor(message: string, status: number, pinRequired = false) {
    super(message);
    this.status = status;
    this.pinRequired = pinRequired;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let pinRequired = false;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
      if (body?.pin_required) pinRequired = true;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(detail, res.status, pinRequired);
  }
  return (await res.json()) as T;
}

export function fetchAuthStatus(): Promise<{
  pin_required: boolean;
  authenticated: boolean;
}> {
  return requestJson("/api/auth/status");
}

export function submitPinLogin(
  pin: string,
): Promise<{ authenticated: boolean; pin_required: boolean }> {
  return requestJson("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ pin }),
  });
}

export function submitPinLogout(): Promise<{
  authenticated: boolean;
  pin_required: boolean;
}> {
  return requestJson("/api/auth/logout", { method: "POST" });
}

export function fetchPulse(force = false): Promise<PulseResponse> {
  return requestJson(`/api/pulse${force ? "?force=true" : ""}`);
}

export function fetchMacro(force = false): Promise<MacroSnapshotResponse> {
  return requestJson(`/api/macro${force ? "?force=true" : ""}`);
}

export function fetchWire(
  category = "all",
  tickers: string[] = [],
  limit = 40,
  force = false,
): Promise<WireResponse> {
  const qs = new URLSearchParams({ category, limit: String(limit) });
  if (tickers.length > 0) qs.set("tickers", tickers.join(","));
  if (force) qs.set("force", "true");
  return requestJson(`/api/wire?${qs.toString()}`);
}

export function searchGlobalEquities(
  query: string,
): Promise<{ query: string; results: SearchResult[] }> {
  return requestJson(
    `/api/search?q=${encodeURIComponent(query.trim())}&limit=12`,
  );
}

export function fetchTearsheet(symbol: string): Promise<TearsheetResponse> {
  return requestJson(
    `/api/tearsheet/${encodeURIComponent(symbol.trim().toUpperCase())}`,
  );
}

export function fetchEdgarCompany(
  symbol: string,
  force = false,
): Promise<EdgarCompanyResponse> {
  return requestJson(
    `/api/edgar/${encodeURIComponent(symbol.trim().toUpperCase())}${force ? "?force=true" : ""}`,
  );
}

export function searchEdgarFilings(
  query: string,
  forms = "10-K,10-Q,8-K",
  entity = "",
): Promise<{
  query: string;
  configured: boolean;
  status: string;
  degraded_reason?: string;
  results: EdgarSearchResult[];
}> {
  const qs = new URLSearchParams({ q: query.trim(), forms });
  if (entity.trim()) qs.set("entity", entity.trim().toUpperCase());
  return requestJson(`/api/edgar/search?${qs.toString()}`);
}

export function fetchBatchQuotes(
  tickers: string[],
  includeEarnings = false,
): Promise<{ quotes: WatchlistQuote[] }> {
  if (tickers.length === 0) return Promise.resolve({ quotes: [] });
  const qs = new URLSearchParams({ tickers: tickers.join(",") });
  if (includeEarnings) qs.set("include_earnings", "true");
  return requestJson(`/api/quotes?${qs.toString()}`);
}

export function fetchThemes(): Promise<{
  themes: ThemeDefinition[];
  fred_series: FredSeriesDef[];
  quick_matchups: QuickMatchup[];
}> {
  return requestJson("/api/themes");
}

export function fetchCompare(
  left: string,
  right: string,
  window: string,
  rebalance: "drift" | "monthly" | "quarterly" | "annual" = "drift",
  fx: "local" | "usd" = "local",
  options?: {
    methodology?: "period_start" | "continuous_strategy";
    initialCapital?: number;
    txCostBps?: number;
    rfOverride?: number;
  },
): Promise<CompareResponse> {
  const qs = new URLSearchParams({ left, right, window, rebalance, fx });
  if (options?.methodology) qs.set("methodology", options.methodology);
  if (options?.initialCapital)
    qs.set("initial_capital", String(options.initialCapital));
  if (options?.txCostBps !== undefined)
    qs.set("tx_cost_bps", String(options.txCostBps));
  if (options?.rfOverride !== undefined)
    qs.set("rf_override", String(options.rfOverride));
  return requestJson(`/api/compare?${qs.toString()}`);
}

export function getCompareCsvUrl(
  left: string,
  right: string,
  window: string,
  rebalance: "drift" | "monthly" | "quarterly" | "annual" = "drift",
  fx: "local" | "usd" = "local",
  options?: Parameters<typeof fetchCompare>[5],
): string {
  const qs = new URLSearchParams({
    left,
    right,
    window,
    rebalance,
    fx,
    format: "csv",
  });
  if (options?.methodology) qs.set("methodology", options.methodology);
  if (options?.initialCapital)
    qs.set("initial_capital", String(options.initialCapital));
  if (options?.txCostBps !== undefined)
    qs.set("tx_cost_bps", String(options.txCostBps));
  if (options?.rfOverride !== undefined)
    qs.set("rf_override", String(options.rfOverride));
  return `/api/compare?${qs.toString()}`;
}

export function fetchDiagnostics(): Promise<
  import("./types").DiagnosticsResponse
> {
  return requestJson("/api/diagnostics");
}

export function fetchResearchOverview(
  symbol: string,
): Promise<Record<string, unknown>> {
  return requestJson(
    `/api/research/${encodeURIComponent(symbol.trim().toUpperCase())}/overview`,
  );
}

export function fetchResearchFinancials(
  symbol: string,
  period: "annual" | "quarterly" | "ttm" = "annual",
  filedBy = "",
): Promise<Record<string, unknown>> {
  return requestJson(
    `/api/research/${encodeURIComponent(symbol.trim().toUpperCase())}/financials?period=${period}${filedBy ? "&filed_by=" + encodeURIComponent(filedBy) : ""}`,
  );
}

export function fetchResearchValuation(
  symbol: string,
): Promise<Record<string, unknown>> {
  return requestJson(
    `/api/research/${encodeURIComponent(symbol.trim().toUpperCase())}/valuation`,
  );
}

export function fetchResearchPeers(
  symbols: string[],
): Promise<Record<string, unknown>> {
  return requestJson(
    `/api/research/peers?symbols=${encodeURIComponent(symbols.join(","))}`,
  );
}

export function analyzeScenario(payload: {
  target: string;
  window?: string;
  initial_capital?: number;
  shocks: Record<string, number>;
}): Promise<import("./types").ScenarioAnalyzeResponse> {
  return requestJson("/api/scenarios/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchMacroHistory(alias: string): Promise<{
  source?: string;
  observations: { date: string; value: number }[];
  degraded_reason?: string;
}> {
  return requestJson(
    "/api/macro/series/" + encodeURIComponent(alias) + "?window=1Y",
  );
}
