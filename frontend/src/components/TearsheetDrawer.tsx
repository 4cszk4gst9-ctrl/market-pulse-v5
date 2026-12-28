import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowLeftRight,
  ExternalLink,
  FileText,
  Loader2,
  Newspaper,
  Star,
  X,
} from "lucide-react";
import { fetchTearsheet } from "../api";
import { formatMarketCap, formatPct, formatPrice, pctColorClass } from "../storage";
import type { TearsheetResponse } from "../types";

interface TearsheetDrawerProps {
  symbol: string | null;
  isStarred: boolean;
  onClose: () => void;
  onToggleStar: (symbol: string) => void;
  onCompareSymbol: (symbol: string) => void;
}

type ChartRange = "1M" | "3M" | "6M" | "1Y" | "3Y";
const RANGE_BARS: Record<ChartRange, number> = {
  "1M": 22,
  "3M": 64,
  "6M": 126,
  "1Y": 252,
  "3Y": 760,
};

export const TearsheetDrawer: React.FC<TearsheetDrawerProps> = ({
  symbol,
  isStarred,
  onClose,
  onToggleStar,
  onCompareSymbol,
}) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<TearsheetResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [chartRange, setChartRange] = useState<ChartRange>("1Y");

  // Sync native <dialog> showModal() / close() with symbol prop
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (symbol) {
      if (!dialog.open) {
        dialog.showModal();
      }
    } else if (dialog.open) {
      dialog.close();
    }
  }, [symbol]);

  // Light-dismiss fallback when browser lacks native `closedby="any"` (Safari fallback per Modern Web Guidance)
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if ("closedBy" in HTMLDialogElement.prototype) return;

    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) {
        dialog.close();
      }
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, []);

  // Fetch Tearsheet data when symbol changes
  useEffect(() => {
    if (!symbol) {
      setData(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setData(null);
    setChartRange("1Y");

    fetchTearsheet(symbol)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load tearsheet");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [symbol]);

  const chartData = useMemo(() => {
    if (!data?.history?.length) return [];
    return data.history.slice(-RANGE_BARS[chartRange]);
  }, [data, chartRange]);

  const chartPositive = useMemo(() => {
    if (chartData.length < 2) return true;
    return chartData[chartData.length - 1].close >= chartData[0].close;
  }, [chartData]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="tearsheet-dialog"
      {...({ closedby: "any" } as Record<string, string>)}
      onClose={() => {
        if (dialogRef.current) dialogRef.current.returnValue = "";
        if (symbol) onClose();
      }}
    >
      <div className="flex h-full flex-col border-l border-obsidian-700 bg-obsidian-950 text-slate-100 shadow-2xl">
        {/* Sticky Drawer Header */}
        <div className="safe-top flex items-start justify-between gap-3 border-b border-obsidian-800 bg-obsidian-900/95 px-4 py-3.5 sm:px-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 id={titleId} className="font-mono text-lg font-bold text-white">
                {data?.symbol ?? symbol ?? ""}
              </h1>
              {data?.exchange && (
                <span className="rounded border border-obsidian-700 bg-obsidian-950 px-1.5 py-0.5 text-[11px] text-slate-300">
                  {data.exchange}
                </span>
              )}
              {data?.currency && (
                <span className="rounded bg-blue-500/15 px-1.5 py-0.5 font-mono text-[11px] font-medium text-blue-300">
                  {data.currency}
                </span>
              )}
            </div>
            <p className="mt-0.5 truncate text-xs text-slate-400">{data?.name ?? "Loading global tearsheet…"}</p>
          </div>
          <button
            type="button"
            autoFocus
            onClick={() => dialogRef.current?.close()}
            aria-label="Close tearsheet"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-obsidian-700 bg-obsidian-850 text-slate-300 hover:border-slate-500 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="safe-bottom flex-1 overflow-y-auto px-4 py-4 sm:px-5">
          {loading && (
            <div className="flex flex-col items-center justify-center py-16 text-slate-400">
              <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
              <p className="mt-2 text-xs">Fetching global quote, history, fundamentals &amp; RSS…</p>
            </div>
          )}

          {error && !loading && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-4 text-sm text-rose-300">
              {error}
            </div>
          )}

          {data && !loading && (
            <div className="space-y-5">
              {/* Price + Action Buttons */}
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <div className="font-mono text-3xl font-bold text-white tabular-nums">
                    {formatPrice(data.price, data.currency_symbol)}
                  </div>
                  <div className={`mt-1 flex items-center gap-2 font-mono text-sm font-semibold tabular-nums ${pctColorClass(data.change_pct)}`}>
                    <span>
                      {data.change !== null
                        ? `${data.change > 0 ? "+" : ""}${data.change.toFixed(2)}`
                        : "—"}
                    </span>
                    <span>({formatPct(data.change_pct)})</span>
                    {data.as_of && <span className="text-[11px] font-normal text-slate-500">as of {data.as_of}</span>}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onToggleStar(data.symbol)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                      isStarred
                        ? "border-amber-500/50 bg-amber-500/15 text-amber-300 hover:bg-amber-500/25"
                        : "border-obsidian-700 bg-obsidian-900 text-slate-200 hover:border-slate-500"
                    }`}
                  >
                    <Star className={`h-3.5 w-3.5 ${isStarred ? "fill-amber-400 text-amber-400" : ""}`} />
                    <span>{isStarred ? "Saved to Watchlist" : "Save to Watchlist"}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      dialogRef.current?.close();
                      onCompareSymbol(data.symbol);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-medium text-white hover:bg-blue-500"
                  >
                    <ArrowLeftRight className="h-3.5 w-3.5" />
                    <span>Compare vs…</span>
                  </button>
                </div>
              </div>

              {/* Multi-Horizon Return Pills */}
              <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
                {(["1D", "1W", "1M", "3M", "YTD", "1Y"] as const).map((h) => {
                  const val = data.returns?.[h];
                  return (
                    <div
                      key={h}
                      className="rounded-xl border border-obsidian-800 bg-obsidian-900 px-2.5 py-2 text-center"
                    >
                      <div className="text-[10px] font-medium uppercase text-slate-500">{h}</div>
                      <div className={`mt-0.5 font-mono text-xs font-semibold tabular-nums ${pctColorClass(val)}`}>
                        {formatPct(val, 1)}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Price Chart */}
              <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-3.5">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-300">Price History ({data.currency})</span>
                  <div className="flex items-center gap-1">
                    {(["1M", "3M", "6M", "1Y", "3Y"] as ChartRange[]).map((r) => (
                      <button
                        key={r}
                        type="button"
                        onClick={() => setChartRange(r)}
                        className={`rounded-md px-2 py-1 font-mono text-[11px] font-medium transition ${
                          chartRange === r
                            ? "bg-blue-600 text-white"
                            : "text-slate-400 hover:bg-obsidian-800 hover:text-slate-200"
                        }`}
                      >
                        {r}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="h-52 w-full">
                  {chartData.length >= 2 ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={chartData} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                        <defs>
                          <linearGradient id="tsGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop
                              offset="5%"
                              stopColor={chartPositive ? "#10b981" : "#f43f5e"}
                              stopOpacity={0.32}
                            />
                            <stop
                              offset="95%"
                              stopColor={chartPositive ? "#10b981" : "#f43f5e"}
                              stopOpacity={0.0}
                            />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                        <XAxis
                          dataKey="date"
                          tick={{ fill: "#64748b", fontSize: 10 }}
                          tickLine={false}
                          axisLine={false}
                          minTickGap={36}
                        />
                        <YAxis
                          domain={["auto", "auto"]}
                          tick={{ fill: "#64748b", fontSize: 10 }}
                          tickLine={false}
                          axisLine={false}
                          width={54}
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0d121c",
                            borderColor: "#243147",
                            borderRadius: "0.75rem",
                            fontSize: "12px",
                          }}
                          formatter={(val: number) => [formatPrice(val, data.currency_symbol), "Close"]}
                        />
                        <Area
                          type="monotone"
                          dataKey="close"
                          stroke={chartPositive ? "#10b981" : "#f43f5e"}
                          strokeWidth={2}
                          fill="url(#tsGrad)"
                          isAnimationActive={false}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-500">
                      Price chart unavailable
                    </div>
                  )}
                </div>
              </div>

              {/* 52-Week Range Bar */}
              <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-3.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-300">52-Week Range</span>
                  <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                    {data.range_52w.position_pct !== null ? `${data.range_52w.position_pct.toFixed(0)}% of range` : "—"}
                  </span>
                </div>
                <div className="mt-2.5 h-2 w-full rounded-full bg-obsidian-800 relative">
                  {data.range_52w.position_pct !== null && (
                    <>
                      <div
                        className="h-2 rounded-full bg-gradient-to-r from-blue-500 to-emerald-400"
                        style={{ width: `${data.range_52w.position_pct}%` }}
                      />
                      <div
                        className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-obsidian-950 bg-white shadow"
                        style={{ left: `${data.range_52w.position_pct}%` }}
                      />
                    </>
                  )}
                </div>
                <div className="mt-1.5 flex justify-between font-mono text-[11px] text-slate-400 tabular-nums">
                  <span>Low {formatPrice(data.range_52w.low, data.currency_symbol)}</span>
                  <span>High {formatPrice(data.range_52w.high, data.currency_symbol)}</span>
                </div>
              </div>

              {/* Fundamentals */}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                  <div className="text-[11px] text-slate-400">Market Cap</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                    {formatMarketCap(data.fundamentals.market_cap, data.currency_symbol)}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                  <div className="text-[11px] text-slate-400">P/E Ratio</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                    {data.fundamentals.pe_ratio !== null ? `${data.fundamentals.pe_ratio.toFixed(1)}x` : "—"}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                  <div className="text-[11px] text-slate-400">Dividend Yield</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                    {data.fundamentals.dividend_yield !== null ? `${data.fundamentals.dividend_yield.toFixed(2)}%` : "—"}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                  <div className="text-[11px] text-slate-400">Next Earnings</div>
                  <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                    {data.fundamentals.next_earnings || "—"}
                  </div>
                </div>
              </div>

              {/* Disambiguated RSS Headlines */}
              <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-4">
                <div className="mb-3 flex items-center gap-2">
                  <Newspaper className="h-4 w-4 text-blue-400" aria-hidden="true" />
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Disambiguated Headlines
                  </h2>
                </div>
                {data.news.length === 0 ? (
                  <p className="text-xs text-slate-500">No recent disambiguated headlines available.</p>
                ) : (
                  <ul className="divide-y divide-obsidian-800">
                    {data.news.map((item, idx) => (
                      <li key={idx} className="py-2.5 first:pt-0 last:pb-0">
                        <a
                          href={item.link}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="group block"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="text-xs font-medium leading-snug text-slate-200 group-hover:text-blue-300">
                              {item.title}
                            </span>
                            <ExternalLink className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500 group-hover:text-blue-400" aria-hidden="true" />
                          </div>
                          <div className="mt-1 text-[11px] text-slate-500">
                            {item.publisher}
                            {item.published_at ? ` · ${item.published_at.slice(0, 10)}` : ""}
                          </div>
                        </a>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Optional US SEC 8-K / Form 4 Filings */}
              {data.sec_filings.length > 0 && (
                <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-4">
                  <div className="mb-3 flex items-center gap-2">
                    <FileText className="h-4 w-4 text-blue-400" aria-hidden="true" />
                    <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                      US SEC EDGAR Filings (8-K / Form 4)
                    </h2>
                  </div>
                  <ul className="space-y-2">
                    {data.sec_filings.map((f, idx) => (
                      <li key={idx}>
                        <a
                          href={f.link}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-800 bg-obsidian-950/60 px-3 py-2 text-xs hover:border-blue-500/60"
                        >
                          <div className="flex min-w-0 items-center gap-2">
                            <span className="rounded bg-blue-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-300">
                              {f.form}
                            </span>
                            <span className="truncate text-slate-200">{f.description}</span>
                          </div>
                          <span className="shrink-0 font-mono text-[11px] text-slate-400">{f.filing_date}</span>
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="text-[11px] text-slate-500">
                Source: {data.source || "live feed"} · Prices in local listing currency ({data.currency}).
              </p>
            </div>
          )}
        </div>
      </div>
    </dialog>
  );
};
