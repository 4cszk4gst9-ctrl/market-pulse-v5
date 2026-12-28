import type {
  CompareResponse,
  PulseResponse,
  QuickMatchup,
  SearchResult,
  TearsheetResponse,
  ThemeDefinition,
  WatchlistQuote,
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

export function fetchAuthStatus(): Promise<{ pin_required: boolean; authenticated: boolean }> {
  return requestJson("/api/auth/status");
}

export function submitPinLogin(pin: string): Promise<{ authenticated: boolean; pin_required: boolean }> {
  return requestJson("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ pin }),
  });
}

export function submitPinLogout(): Promise<{ authenticated: boolean; pin_required: boolean }> {
  return requestJson("/api/auth/logout", { method: "POST" });
}

export function fetchPulse(force = false): Promise<PulseResponse> {
  return requestJson(`/api/pulse${force ? "?force=true" : ""}`);
}

export function searchGlobalEquities(query: string): Promise<{ query: string; results: SearchResult[] }> {
  return requestJson(`/api/search?q=${encodeURIComponent(query.trim())}&limit=12`);
}

export function fetchTearsheet(symbol: string): Promise<TearsheetResponse> {
  return requestJson(`/api/tearsheet/${encodeURIComponent(symbol.trim().toUpperCase())}`);
}

export function fetchBatchQuotes(tickers: string[]): Promise<{ quotes: WatchlistQuote[] }> {
  if (tickers.length === 0) return Promise.resolve({ quotes: [] });
  return requestJson(`/api/quotes?tickers=${encodeURIComponent(tickers.join(","))}`);
}

export function fetchThemes(): Promise<{ themes: ThemeDefinition[]; quick_matchups: QuickMatchup[] }> {
  return requestJson("/api/themes");
}

export function fetchCompare(left: string, right: string, window: string): Promise<CompareResponse> {
  const qs = new URLSearchParams({ left, right, window });
  return requestJson(`/api/compare?${qs.toString()}`);
}
