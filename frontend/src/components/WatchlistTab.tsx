import React, { useEffect, useId, useState } from "react";
import { ArrowLeftRight, Layers, Plus, RefreshCw, Star, Trash2 } from "lucide-react";
import { fetchBatchQuotes } from "../api";
import { formatPct, formatPrice, pctColorClass } from "../storage";
import type { SavedBasket, WatchlistQuote } from "../types";

interface WatchlistTabProps {
  tickers: string[];
  baskets: SavedBasket[];
  onOpenTearsheet: (symbol: string) => void;
  onRemoveTicker: (symbol: string) => void;
  onSaveBasket: (name: string, tickers: string[]) => void;
  onDeleteBasket: (id: string) => void;
  onCompare: (left: string, right: string) => void;
}

export const WatchlistTab: React.FC<WatchlistTabProps> = ({
  tickers,
  baskets,
  onOpenTearsheet,
  onRemoveTicker,
  onSaveBasket,
  onDeleteBasket,
  onCompare,
}) => {
  const nameId = useId();
  const tickersId = useId();
  const [quotes, setQuotes] = useState<Record<string, WatchlistQuote>>({});
  const [loading, setLoading] = useState(false);
  const [basketName, setBasketName] = useState("");
  const [basketTickers, setBasketTickers] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const loadQuotes = async (syms: string[]) => {
    if (syms.length === 0) {
      setQuotes({});
      return;
    }
    setLoading(true);
    try {
      const res = await fetchBatchQuotes(syms);
      const map: Record<string, WatchlistQuote> = {};
      for (const q of res.quotes) {
        map[q.symbol] = q;
      }
      setQuotes(map);
    } catch {
      // keep existing quotes
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadQuotes(tickers);
  }, [tickers]);

  const handleCreateBasket = (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = basketName.trim();
    const parsed = Array.from(
      new Set(
        basketTickers
          .split(/[,\s]+/)
          .map((t) => t.trim().toUpperCase())
          .filter(Boolean)
      )
    );
    if (!cleanName) {
      setFormError("Please enter a basket name.");
      return;
    }
    if (parsed.length < 2 || parsed.length > 15) {
      setFormError("Enter between 2 and 15 valid global tickers.");
      return;
    }
    if (!parsed.every((t) => /^[A-Za-z0-9.\-^=]{1,15}$/.test(t))) {
      setFormError("One or more tickers contain invalid characters.");
      return;
    }
    setFormError(null);
    onSaveBasket(cleanName, parsed);
    setBasketName("");
    setBasketTickers("");
  };

  return (
    <div className="space-y-5">
      {/* Starred Tickers */}
      <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Star className="h-4 w-4 text-amber-400" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-white">Starred Global Tickers</h2>
            <span className="rounded-full bg-obsidian-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
              {tickers.length}
            </span>
          </div>
          {tickers.length > 0 && (
            <button
              type="button"
              onClick={() => void loadQuotes(tickers)}
              disabled={loading}
              className="inline-flex items-center gap-1 rounded-md border border-obsidian-700 bg-obsidian-950 px-2.5 py-1 text-[11px] text-slate-300 hover:border-slate-500"
            >
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>
          )}
        </div>

        {tickers.length === 0 ? (
          <div className="rounded-xl border border-dashed border-obsidian-700 bg-obsidian-950/60 p-6 text-center">
            <p className="text-sm font-medium text-slate-300">Your Watchlist is empty</p>
            <p className="mt-1 text-xs text-slate-400">
              Search any stock, ETF, ADR, index, or commodity worldwide and tap{" "}
              <strong className="text-slate-200">★ Save to Watchlist</strong>. Saved locally in your browser so it
              persists across Cloud Run scale-to-zero.
            </p>
          </div>
        ) : (
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {tickers.map((sym) => {
              const q = quotes[sym];
              return (
                <div
                  key={sym}
                  className="flex flex-col justify-between rounded-xl border border-obsidian-700 bg-obsidian-950/70 p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenTearsheet(sym)}
                      className="min-w-0 text-left hover:text-blue-300"
                    >
                      <div className="font-mono text-sm font-bold text-white">{sym}</div>
                      <div className="truncate text-xs text-slate-400">{q?.name ?? "Loading…"}</div>
                    </button>
                    <button
                      type="button"
                      onClick={() => onRemoveTicker(sym)}
                      aria-label={`Remove ${sym} from watchlist`}
                      className="rounded p-1 text-slate-500 hover:bg-obsidian-800 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <div className="mt-3 flex items-baseline justify-between font-mono tabular-nums">
                    <span className="text-base font-semibold text-white">
                      {q ? formatPrice(q.price, q.currency_symbol) : "—"}
                    </span>
                    <span className={`text-xs font-semibold ${pctColorClass(q?.change_pct)}`}>
                      {q ? formatPct(q.change_pct) : "—"}
                    </span>
                  </div>

                  <div className="mt-3 flex items-center gap-2 border-t border-obsidian-800 pt-2.5">
                    <button
                      type="button"
                      onClick={() => onOpenTearsheet(sym)}
                      className="flex-1 rounded-md border border-obsidian-700 bg-obsidian-900 py-1.5 text-[11px] font-medium text-slate-200 hover:border-blue-500"
                    >
                      Tearsheet
                    </button>
                    <button
                      type="button"
                      onClick={() => onCompare(sym, "SPY")}
                      className="inline-flex flex-1 items-center justify-center gap-1 rounded-md bg-blue-600/90 py-1.5 text-[11px] font-medium text-white hover:bg-blue-500"
                    >
                      <ArrowLeftRight className="h-3 w-3" /> vs SPY
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Saved Custom Baskets */}
      <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Layers className="h-4 w-4 text-blue-400" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-white">Saved Custom Baskets</h2>
          <span className="rounded-full bg-obsidian-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
            {baskets.length}
          </span>
        </div>

        <form onSubmit={handleCreateBasket} className="mb-4 grid gap-2 sm:grid-cols-[1fr_1.6fr_auto]">
          <div>
            <label htmlFor={nameId} className="sr-only">Basket name</label>
            <input
              id={nameId}
              type="text"
              value={basketName}
              onChange={(e) => setBasketName(e.target.value)}
              placeholder="Basket name (e.g. Global Semis)"
              className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor={tickersId} className="sr-only">Comma-separated tickers</label>
            <input
              id={tickersId}
              type="text"
              value={basketTickers}
              onChange={(e) => setBasketTickers(e.target.value)}
              placeholder="Tickers: NVDA, ASML.AS, TSM, 8035.T (2–15 tickers)"
              className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-500"
          >
            <Plus className="h-3.5 w-3.5" /> Save Basket
          </button>
        </form>
        {formError && <p className="mb-3 text-xs text-rose-400">{formError}</p>}

        {baskets.length === 0 ? (
          <p className="text-xs text-slate-400">
            No custom baskets saved yet. Build an equal-weight global basket above to compare it against SPY or any built-in theme.
          </p>
        ) : (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {baskets.map((b) => (
              <div
                key={b.id}
                className="flex flex-col justify-between rounded-xl border border-obsidian-700 bg-obsidian-950/70 p-3.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-white">{b.name}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {b.tickers.map((t) => (
                        <span
                          key={t}
                          className="rounded bg-obsidian-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onDeleteBasket(b.id)}
                    aria-label={`Delete basket ${b.name}`}
                    className="rounded p-1 text-slate-500 hover:bg-obsidian-800 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="mt-3 flex items-center gap-2 border-t border-obsidian-800 pt-2.5">
                  <button
                    type="button"
                    onClick={() => onCompare(b.spec, "SPY")}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-md bg-blue-600/90 py-1.5 text-[11px] font-medium text-white hover:bg-blue-500"
                  >
                    <ArrowLeftRight className="h-3 w-3" /> Compare vs SPY
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
