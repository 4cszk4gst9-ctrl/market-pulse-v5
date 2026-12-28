import type { SavedBasket } from "./types";

const TICKERS_KEY = "mpv5_watchlist_tickers";
const BASKETS_KEY = "mpv5_watchlist_baskets";
const BENCHMARK_KEY = "mpv5_watchlist_benchmark";

export function loadWatchlistTickers(): string[] {
  try {
    const raw = window.localStorage.getItem(TICKERS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
  } catch {
    return [];
  }
}

export function saveWatchlistTickers(tickers: string[]): void {
  try {
    window.localStorage.setItem(TICKERS_KEY, JSON.stringify(tickers));
  } catch {
    // ignore storage quota errors
  }
}

export function loadSavedBaskets(): SavedBasket[] {
  try {
    const raw = window.localStorage.getItem(BASKETS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (b): b is SavedBasket =>
        Boolean(b && typeof b.id === "string" && typeof b.name === "string" && typeof b.spec === "string")
    );
  } catch {
    return [];
  }
}

export function saveSavedBaskets(baskets: SavedBasket[]): void {
  try {
    window.localStorage.setItem(BASKETS_KEY, JSON.stringify(baskets));
  } catch {
    // ignore storage quota errors
  }
}

export function loadWatchlistBenchmark(): string {
  try {
    return window.localStorage.getItem(BENCHMARK_KEY) || "SPY";
  } catch {
    return "SPY";
  }
}

export function saveWatchlistBenchmark(spec: string): void {
  try {
    window.localStorage.setItem(BENCHMARK_KEY, spec);
  } catch {
    // ignore
  }
}

/** Encode Watchlist tickers + saved baskets into a compact base64 URL hash sync payload. */
export function encodeWatchlistSyncHash(tickers: string[], baskets: SavedBasket[]): string {
  const payload = {
    t: tickers.slice(0, 30),
    b: baskets.slice(0, 15).map((b) => ({ n: b.name, s: b.spec, k: b.tickers, w: b.weights })),
  };
  const json = JSON.stringify(payload);
  const bytes = new TextEncoder().encode(json);
  let bin = "";
  for (const byte of bytes) bin += String.fromCharCode(byte);
  const b64 = btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
  return `sync=${b64}`;
}

export function decodeWatchlistSyncString(
  rawInput: string
): { tickers: string[]; baskets: SavedBasket[] } | null {
  try {
    const trimmed = rawInput.trim();
    const match = trimmed.match(/sync=([A-Za-z0-9\-_]+)/);
    const token = match ? match[1] : trimmed;
    if (!token || token.length > 16000) return null;
    const padded = token.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((token.length + 3) % 4);
    const bin = atob(padded);
    const bytes = Uint8Array.from(bin, (ch) => ch.charCodeAt(0));
    const json = new TextDecoder().decode(bytes);
    const parsed = JSON.parse(json);
    if (!parsed || typeof parsed !== "object") return null;

    const tickers: string[] = Array.isArray(parsed.t)
      ? parsed.t
          .filter((x: unknown): x is string => typeof x === "string" && /^[A-Za-z0-9.\-^=]{1,15}$/.test(x))
          .map((x: string) => x.toUpperCase())
      : [];

    const baskets: SavedBasket[] = Array.isArray(parsed.b)
      ? parsed.b
          .filter((b: unknown): b is { n: string; s: string; k: string[]; w?: Record<string, number> } =>
            Boolean(b && typeof (b as { n?: unknown }).n === "string" && typeof (b as { s?: unknown }).s === "string")
          )
          .map((b: { n: string; s: string; k?: string[]; w?: Record<string, number> }, idx: number) => ({
            id: `sync-${Date.now()}-${idx}`,
            name: b.n.slice(0, 48),
            spec: b.s.toUpperCase(),
            tickers: Array.isArray(b.k) ? b.k.map((t) => String(t).toUpperCase()) : [],
            weights: b.w,
            createdAt: new Date().toISOString(),
          }))
      : [];

    return { tickers, baskets };
  } catch {
    return null;
  }
}

export function formatPct(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(digits)}%`;
}

export function formatPrice(val: number | null | undefined, currencySymbol = "$"): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const decimals = Math.abs(val) >= 1000 && currencySymbol === "¥" ? 0 : 2;
  return `${currencySymbol}${val.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function formatMarketCap(val: number | null | undefined, currencySymbol = "$"): string {
  if (val === null || val === undefined || Number.isNaN(val) || val === 0) return "—";
  const sign = val < 0 ? "-" : "";
  const abs = Math.abs(val);
  if (abs >= 1e12) return `${sign}${currencySymbol}${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}${currencySymbol}${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}${currencySymbol}${(abs / 1e6).toFixed(1)}M`;
  return `${sign}${currencySymbol}${abs.toLocaleString("en-US")}`;
}

export function pctColorClass(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "text-slate-400";
  if (val > 0) return "text-emerald-400";
  if (val < 0) return "text-rose-400";
  return "text-slate-300";
}
