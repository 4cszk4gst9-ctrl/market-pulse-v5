import React, { useEffect, useId, useState } from "react";
import {
  ArrowLeftRight,
  Check,
  Copy,
  Download,
  Layers,
  LayoutGrid,
  Plus,
  RefreshCw,
  Star,
  Table as TableIcon,
  Trash2,
} from "lucide-react";
import { fetchBatchQuotes } from "../api";
import {
  decodeWatchlistSyncString,
  encodeWatchlistSyncHash,
  formatPct,
  formatPrice,
  pctColorClass,
} from "../storage";
import type { SavedBasket, WatchlistQuote } from "../types";

interface WatchlistTabProps {
  tickers: string[];
  baskets: SavedBasket[];
  benchmark: string;
  onChangeBenchmark: (spec: string) => void;
  onOpenTearsheet: (symbol: string) => void;
  onRemoveTicker: (symbol: string) => void;
  onSaveBasket: (name: string, tickers: string[], weights?: Record<string, number>) => void;
  onDeleteBasket: (id: string) => void;
  onImportSync: (tickers: string[], baskets: SavedBasket[]) => void;
  onCompare: (left: string, right: string) => void;
}

export const WatchlistTab: React.FC<WatchlistTabProps> = ({
  tickers,
  baskets,
  benchmark,
  onChangeBenchmark,
  onOpenTearsheet,
  onRemoveTicker,
  onSaveBasket,
  onDeleteBasket,
  onImportSync,
  onCompare,
}) => {
  const nameId = useId();
  const tickersId = useId();
  const importId = useId();

  const [viewMode, setViewMode] = useState<"table" | "cards">("table");
  const [quotes, setQuotes] = useState<Record<string, WatchlistQuote>>({});
  const [benchQuote, setBenchQuote] = useState<WatchlistQuote | null>(null);
  const [loading, setLoading] = useState(false);

  const [basketName, setBasketName] = useState("");
  const [basketTickers, setBasketTickers] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const [copiedSync, setCopiedSync] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [importText, setImportText] = useState("");
  const [syncMsg, setSyncMsg] = useState<string | null>(null);

  const loadQuotes = async (syms: string[], benchSpec: string) => {
    const benchTicker = !benchSpec.includes(":") ? benchSpec : "SPY";
    const all = Array.from(new Set([...syms, benchTicker]));
    if (all.length === 0) {
      setQuotes({});
      return;
    }
    setLoading(true);
    try {
      const res = await fetchBatchQuotes(all, false);
      const map: Record<string, WatchlistQuote> = {};
      for (const q of res.quotes) {
        map[q.symbol] = q;
      }
      setQuotes(map);
      setBenchQuote(map[benchTicker] ?? null);
    } catch {
      // keep existing
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadQuotes(tickers, benchmark);
  }, [tickers.join(","), benchmark]);

  const handleCreateBasket = (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = basketName.trim();
    const rawParts = basketTickers
      .split(/[,\s]+/)
      .map((t) => t.trim().toUpperCase())
      .filter(Boolean);

    if (!cleanName) {
      setFormError("Please enter a basket name.");
      return;
    }
    if (rawParts.length < 2 || rawParts.length > 15) {
      setFormError("Enter between 2 and 15 valid global tickers (optionally weighted like NVDA:50, MSFT:50).");
      return;
    }

    const parsedTickers: string[] = [];
    const parsedWeights: Record<string, number> = {};
    let hasWeights = false;

    for (const part of rawParts) {
      if (part.includes(":")) {
        const [sym, wStr] = part.split(":");
        const w = Number(wStr);
        if (!/^[A-Za-z0-9.\-^=]{1,15}$/.test(sym) || Number.isNaN(w) || w <= 0) {
          setFormError(`Invalid weighted entry '${part}'. Use format TICKER:WEIGHT (e.g. NVDA:40).`);
          return;
        }
        hasWeights = true;
        if (!parsedTickers.includes(sym)) parsedTickers.push(sym);
        parsedWeights[sym] = w;
      } else {
        if (!/^[A-Za-z0-9.\-^=]{1,15}$/.test(part)) {
          setFormError(`Invalid ticker '${part}'.`);
          return;
        }
        if (!parsedTickers.includes(part)) parsedTickers.push(part);
      }
    }

    setFormError(null);
    onSaveBasket(cleanName, parsedTickers, hasWeights ? parsedWeights : undefined);
    setBasketName("");
    setBasketTickers("");
  };

  const handleCopySyncLink = async () => {
    const hash = encodeWatchlistSyncHash(tickers, baskets);
    const url = `${window.location.origin}/?tab=watchlist#${hash}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedSync(true);
      setSyncMsg("Sync link copied! Open it on your iPhone PWA or Desktop browser to sync Watchlist.");
      window.setTimeout(() => {
        setCopiedSync(false);
        setSyncMsg(null);
      }, 3500);
    } catch {
      setSyncMsg(url);
    }
  };

  const handleImportSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const decoded = decodeWatchlistSyncString(importText);
    if (!decoded) {
      setSyncMsg("Invalid sync link or code.");
      return;
    }
    onImportSync(decoded.tickers, decoded.baskets);
    setImportText("");
    setShowImport(false);
    setSyncMsg(`Imported ${decoded.tickers.length} ticker(s) and ${decoded.baskets.length} basket(s).`);
    window.setTimeout(() => setSyncMsg(null), 3500);
  };

  const compareAllSpec = tickers.length >= 2 ? `BASKET:${tickers.slice(0, 15).join(",")}` : tickers[0] || "SPY";

  return (
    <div className="space-y-5">
      {/* Watchlist Controls & Cross-Device Sync Bar */}
      <section className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-obsidian-700/80 bg-obsidian-900 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-400">Benchmark:</span>
          <select
            aria-label="Watchlist benchmark"
            value={benchmark}
            onChange={(e) => onChangeBenchmark(e.target.value)}
            className="h-8 rounded-lg border border-obsidian-700 bg-obsidian-950 px-2.5 font-mono text-xs text-white focus:border-blue-500 focus:outline-none"
          >
            <option value="SPY">SPY (S&amp;P 500)</option>
            <option value="QQQ">QQQ (Nasdaq 100)</option>
            <option value="VXUS">VXUS (Global Ex-US)</option>
            {baskets.map((b) => (
              <option key={b.id} value={b.spec}>
                ★ {b.name}
              </option>
            ))}
          </select>

          {tickers.length >= 2 && (
            <button
              type="button"
              onClick={() => onCompare(compareAllSpec, benchmark)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-500"
            >
              <ArrowLeftRight className="h-3.5 w-3.5" />
              <span>Compare All Starred as Basket</span>
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex items-center rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("table")}
              aria-label="Table view"
              className={`rounded px-2 py-1 text-xs ${viewMode === "table" ? "bg-blue-600 text-white" : "text-slate-400"}`}
            >
              <TableIcon className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("cards")}
              aria-label="Card view"
              className={`rounded px-2 py-1 text-xs ${viewMode === "cards" ? "bg-blue-600 text-white" : "text-slate-400"}`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => void handleCopySyncLink()}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-obsidian-700 bg-obsidian-950 px-2.5 text-[11px] font-medium text-slate-200 hover:border-blue-500"
          >
            {copiedSync ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5 text-blue-400" />}
            <span>Copy Sync Link</span>
          </button>

          <button
            type="button"
            onClick={() => setShowImport((v) => !v)}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-obsidian-700 bg-obsidian-950 px-2.5 text-[11px] font-medium text-slate-200 hover:border-blue-500"
          >
            <Download className="h-3.5 w-3.5 text-slate-400" />
            <span>Import</span>
          </button>
        </div>
      </section>

      {syncMsg && (
        <div className="rounded-xl border border-blue-500/35 bg-blue-500/10 px-3.5 py-2 text-xs text-blue-200">
          {syncMsg}
        </div>
      )}

      {showImport && (
        <form onSubmit={handleImportSubmit} className="flex flex-col gap-2 rounded-xl border border-obsidian-700 bg-obsidian-900 p-3.5 sm:flex-row">
          <label htmlFor={importId} className="sr-only">Paste Watchlist Sync Link</label>
          <input
            id={importId}
            type="text"
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            placeholder="Paste sync link (https://...#sync=...) to import Desktop/iPhone Watchlist"
            className="h-9 flex-1 rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
          />
          <button
            type="submit"
            className="h-9 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-500"
          >
            Import Sync
          </button>
        </form>
      )}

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
              onClick={() => void loadQuotes(tickers, benchmark)}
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
              <strong className="text-slate-200">★ Save to Watchlist</strong>. Stored in browser{" "}
              <code className="font-mono">localStorage</code> + portable via Sync Link.
            </p>
          </div>
        ) : viewMode === "table" ? (
          <div tabIndex={0} role="region" aria-label="Watchlist tickers table" className="table-wrapper">
            <table className="w-full min-w-[520px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                  <th scope="col" className="py-2 pr-2 font-medium">Ticker</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">Price</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">1D</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">1W</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">1M</th>
                  <th scope="col" className="px-2 py-2 text-right font-medium">1D vs {benchQuote?.symbol ?? "SPY"}</th>
                  <th scope="col" className="py-2 pl-2 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                {tickers.map((sym) => {
                  const q = quotes[sym];
                  const relBench =
                    q?.change_pct !== null &&
                    q?.change_pct !== undefined &&
                    benchQuote?.change_pct !== null &&
                    benchQuote?.change_pct !== undefined
                      ? Number((q.change_pct - benchQuote.change_pct).toFixed(2))
                      : null;
                  return (
                    <tr key={sym} className="hover:bg-obsidian-850/60">
                      <th scope="row" className="py-2.5 pr-2">
                        <button
                          type="button"
                          onClick={() => onOpenTearsheet(sym)}
                          className="text-left"
                        >
                          <div className="font-mono font-bold text-blue-400 hover:underline">{sym}</div>
                          <div className="max-w-[160px] truncate font-sans text-[11px] font-normal text-slate-400">
                            {q?.name ?? "Loading…"}
                          </div>
                        </button>
                      </th>
                      <td className="px-2 py-2.5 text-right text-white">
                        {q ? formatPrice(q.price, q.currency_symbol) : "—"}
                      </td>
                      <td className={`px-2 py-2.5 text-right font-semibold ${pctColorClass(q?.change_pct)}`}>
                        {formatPct(q?.change_pct)}
                      </td>
                      <td className={`px-2 py-2.5 text-right ${pctColorClass(q?.return_1w)}`}>
                        {formatPct(q?.return_1w, 1)}
                      </td>
                      <td className={`px-2 py-2.5 text-right ${pctColorClass(q?.return_1m)}`}>
                        {formatPct(q?.return_1m, 1)}
                      </td>
                      <td className={`px-2 py-2.5 text-right ${pctColorClass(relBench)}`}>
                        {formatPct(relBench)}
                      </td>
                      <td className="py-2.5 pl-2 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onCompare(sym, benchmark)}
                            className="rounded border border-obsidian-700 bg-obsidian-950 px-2 py-1 font-sans text-[11px] text-slate-200 hover:border-blue-500"
                          >
                            Compare
                          </button>
                          <button
                            type="button"
                            onClick={() => onRemoveTicker(sym)}
                            aria-label={`Remove ${sym}`}
                            className="rounded p-1 text-slate-500 hover:bg-obsidian-800 hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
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
                  <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-400 tabular-nums">
                    <span>1W {formatPct(q?.return_1w, 1)}</span>
                    <span>1M {formatPct(q?.return_1m, 1)}</span>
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
                      onClick={() => onCompare(sym, benchmark)}
                      className="inline-flex flex-1 items-center justify-center gap-1 rounded-md bg-blue-600/90 py-1.5 text-[11px] font-medium text-white hover:bg-blue-500"
                    >
                      <ArrowLeftRight className="h-3 w-3" /> vs {benchQuote?.symbol ?? "Bench"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Saved Custom & Weighted Baskets */}
      <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Layers className="h-4 w-4 text-blue-400" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-white">Saved Custom &amp; Weighted Baskets</h2>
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
              placeholder="Basket name (e.g. 60/40 or AI Semis)"
              className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor={tickersId} className="sr-only">Tickers with optional weights</label>
            <input
              id={tickersId}
              type="text"
              value={basketTickers}
              onChange={(e) => setBasketTickers(e.target.value)}
              placeholder="NVDA:40, AVGO:30, TSM:30  or  ASML.AS, 7203.T"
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
            No custom baskets saved yet. Create equal-weight or weighted (<code className="font-mono">SPY:60, TLT:40</code>) baskets above.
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
                          {b.weights && b.weights[t] ? ` ${b.weights[t]}%` : ""}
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
                    onClick={() => onCompare(b.spec, benchmark)}
                    className="inline-flex flex-1 items-center justify-center gap-1 rounded-md bg-blue-600/90 py-1.5 text-[11px] font-medium text-white hover:bg-blue-500"
                  >
                    <ArrowLeftRight className="h-3 w-3" /> Compare vs {benchQuote?.symbol ?? "Bench"}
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
