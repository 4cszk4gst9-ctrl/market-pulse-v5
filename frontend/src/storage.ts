import type { SavedBasket } from "./types";

const TICKERS_KEY = "mpv5_watchlist_tickers";
const BASKETS_KEY = "mpv5_watchlist_baskets";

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
  if (val === null || val === undefined || Number.isNaN(val) || val <= 0) return "—";
  if (val >= 1e12) return `${currencySymbol}${(val / 1e12).toFixed(2)}T`;
  if (val >= 1e9) return `${currencySymbol}${(val / 1e9).toFixed(2)}B`;
  if (val >= 1e6) return `${currencySymbol}${(val / 1e6).toFixed(1)}M`;
  return `${currencySymbol}${val.toLocaleString("en-US")}`;
}

export function pctColorClass(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "text-slate-400";
  if (val > 0) return "text-emerald-400";
  if (val < 0) return "text-rose-400";
  return "text-slate-300";
}
