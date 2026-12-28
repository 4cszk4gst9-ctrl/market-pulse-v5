import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowLeftRight,
  Building2,
  ExternalLink,
  FileText,
  Info,
  Loader2,
  Newspaper,
  Search,
  Star,
  X,
} from "lucide-react";
import { fetchTearsheet, searchEdgarFilings } from "../api";
import { formatMarketCap, formatPct, formatPrice, pctColorClass } from "../storage";
import type { EdgarSearchResult, TearsheetResponse, TearsheetSectionTarget } from "../types";

interface TearsheetDrawerProps {
  symbol: string | null;
  initialSection?: TearsheetSectionTarget;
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
  initialSection = "overview",
  isStarred,
  onClose,
  onToggleStar,
  onCompareSymbol,
}) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const edgarSectionRef = useRef<HTMLDivElement>(null);
  const newsSectionRef = useRef<HTMLDivElement>(null);

  const [data, setData] = useState<TearsheetResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [chartRange, setChartRange] = useState<ChartRange>("1Y");
  const [vsSpy, setVsSpy] = useState(false);

  // EDGAR UI state
  const [edgarTab, setEdgarTab] = useState<"financials" | "filings">("financials");
  const [finPeriod, setFinPeriod] = useState<"quarterly" | "annual">("quarterly");
  const [formFilter, setFormFilter] = useState<"all" | "10" | "8-K" | "4">("all");
  const [eftsQuery, setEftsQuery] = useState("");
  const [eftsLoading, setEftsLoading] = useState(false);
  const [eftsResults, setEftsResults] = useState<EdgarSearchResult[] | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (symbol) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [symbol]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || "closedBy" in HTMLDialogElement.prototype) return;
    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) dialog.close();
    };
    dialog.addEventListener("pointerdown", onDown);
    dialog.addEventListener("pointerup", onUp);
    return () => {
      dialog.removeEventListener("pointerdown", onDown);
      dialog.removeEventListener("pointerup", onUp);
    };
  }, []);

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
    setVsSpy(false);
    setEftsQuery("");
    setEftsResults(null);
    if (initialSection === "filings") setEdgarTab("filings");
    else setEdgarTab("financials");

    fetchTearsheet(symbol)
      .then((res) => {
        if (!cancelled) {
          setData(res);
          // Scroll to requested command section (FIN / SEC / NEWS)
          window.setTimeout(() => {
            if (initialSection === "financials" || initialSection === "filings") {
              edgarSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
            } else if (initialSection === "news") {
              newsSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          }, 120);
        }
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
  }, [symbol, initialSection]);

  const chartData = useMemo(() => {
    if (!data?.history?.length) return [];
    const slice = data.history.slice(-RANGE_BARS[chartRange]);
    if (!vsSpy || slice.length < 2) return slice;
    const baseAsset = slice[0].close;
    const firstSpy = slice.find((b) => typeof b.spy_close === "number" && b.spy_close > 0)?.spy_close ?? null;
    return slice.map((b) => ({
      ...b,
      asset_ret: baseAsset > 0 ? Number((((b.close / baseAsset) - 1) * 100).toFixed(2)) : 0,
      spy_ret:
        firstSpy && b.spy_close
          ? Number((((b.spy_close / firstSpy) - 1) * 100).toFixed(2))
          : null,
    }));
  }, [data, chartRange, vsSpy]);

  const chartPositive = useMemo(() => {
    if (chartData.length < 2) return true;
    return chartData[chartData.length - 1].close >= chartData[0].close;
  }, [chartData]);

  const isEquity = (data?.quote_type || "EQUITY").toUpperCase() === "EQUITY";
  const edgar = data?.edgar;
  const finRows = useMemo(() => {
    if (!edgar?.financials) return [];
    return finPeriod === "quarterly" ? edgar.financials.quarterly : edgar.financials.annual;
  }, [edgar, finPeriod]);

  const filteredFilings = useMemo(() => {
    const list = edgar?.filings?.length ? edgar.filings : data?.sec_filings ?? [];
    if (formFilter === "all") return list;
    if (formFilter === "10") return list.filter((f) => f.form === "10-K" || f.form === "10-Q");
    return list.filter((f) => f.form === formFilter);
  }, [edgar, data?.sec_filings, formFilter]);

  const handleEftsSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!eftsQuery.trim() || !data) return;
    setEftsLoading(true);
    try {
      const res = await searchEdgarFilings(eftsQuery.trim(), "10-K,10-Q,8-K", data.symbol);
      setEftsResults(res.results);
    } catch {
      setEftsResults([]);
    } finally {
      setEftsLoading(false);
    }
  };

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
              {data?.fundamentals?.sector && (
                <span className="inline-flex items-center gap-1 rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                  <Building2 className="h-2.5 w-2.5 text-slate-400" />
                  {data.fundamentals.sector}
                  {data.fundamentals.industry ? ` · ${data.fundamentals.industry}` : ""}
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
              <p className="mt-2 text-xs">Fetching global quote, history, fundamentals, EDGAR &amp; RSS…</p>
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
                      {data.change !== null ? `${data.change > 0 ? "+" : ""}${data.change.toFixed(2)}` : "—"}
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

              {/* Price Chart with vs. SPY Overlay Toggle */}
              <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-3.5">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-300">
                      {vsSpy ? `Relative Return vs SPY (%)` : `Price History (${data.currency})`}
                    </span>
                    {data.symbol !== "SPY" && (
                      <button
                        type="button"
                        onClick={() => setVsSpy((v) => !v)}
                        className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold transition ${
                          vsSpy
                            ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                            : "border-obsidian-700 bg-obsidian-950 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        vs. SPY
                      </button>
                    )}
                  </div>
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
                      {vsSpy ? (
                        <LineChart data={chartData} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                          <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={36} />
                          <YAxis tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} width={48} tickFormatter={(v) => `${v}%`} />
                          <Tooltip
                            contentStyle={{ backgroundColor: "#0d121c", borderColor: "#243147", borderRadius: "0.75rem", fontSize: "12px" }}
                            formatter={(val: number, name: string) => [formatPct(val), name]}
                          />
                          <Line type="monotone" dataKey="asset_ret" name={data.symbol} stroke="#3b82f6" strokeWidth={2} dot={false} isAnimationActive={false} />
                          <Line type="monotone" dataKey="spy_ret" name="SPY" stroke="#10b981" strokeWidth={1.6} strokeDasharray="4 4" dot={false} connectNulls isAnimationActive={false} />
                        </LineChart>
                      ) : (
                        <AreaChart data={chartData} margin={{ top: 6, right: 6, left: -12, bottom: 0 }}>
                          <defs>
                            <linearGradient id="tsGrad" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="5%" stopColor={chartPositive ? "#10b981" : "#f43f5e"} stopOpacity={0.32} />
                              <stop offset="95%" stopColor={chartPositive ? "#10b981" : "#f43f5e"} stopOpacity={0.0} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                          <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={36} />
                          <YAxis domain={["auto", "auto"]} tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} width={54} />
                          <Tooltip
                            contentStyle={{ backgroundColor: "#0d121c", borderColor: "#243147", borderRadius: "0.75rem", fontSize: "12px" }}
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
                      )}
                    </ResponsiveContainer>
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-500">
                      Price chart unavailable
                    </div>
                  )}
                </div>
              </div>

              {/* 52-Week Range Bar with 50D & 200D MA Tick Markers */}
              <div className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-slate-300">52-Week Range &amp; Moving Averages</span>
                  <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                    {data.range_52w.position_pct !== null ? `${data.range_52w.position_pct.toFixed(0)}% of range` : "—"}
                  </span>
                </div>
                <div className="relative mt-3 h-2 w-full rounded-full bg-obsidian-800">
                  {data.range_52w.position_pct !== null && (
                    <>
                      <div
                        className="h-2 rounded-full bg-gradient-to-r from-blue-500 to-emerald-400"
                        style={{ width: `${data.range_52w.position_pct}%` }}
                      />
                      {data.range_52w.ma200_position_pct !== null && data.range_52w.ma200_position_pct !== undefined && (
                        <div
                          title={`200D MA: ${formatPrice(data.range_52w.ma200, data.currency_symbol)}`}
                          className="absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-amber-400"
                          style={{ left: `${data.range_52w.ma200_position_pct}%` }}
                        />
                      )}
                      {data.range_52w.ma50_position_pct !== null && data.range_52w.ma50_position_pct !== undefined && (
                        <div
                          title={`50D MA: ${formatPrice(data.range_52w.ma50, data.currency_symbol)}`}
                          className="absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-sky-300"
                          style={{ left: `${data.range_52w.ma50_position_pct}%` }}
                        />
                      )}
                      <div
                        className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-obsidian-950 bg-white shadow"
                        style={{ left: `${data.range_52w.position_pct}%` }}
                      />
                    </>
                  )}
                </div>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400 tabular-nums">
                  <span>Low {formatPrice(data.range_52w.low, data.currency_symbol)}</span>
                  <div className="flex items-center gap-3 text-[10px]">
                    {data.range_52w.ma50 !== null && data.range_52w.ma50 !== undefined && (
                      <span className="text-sky-300">50D {formatPrice(data.range_52w.ma50, data.currency_symbol)}</span>
                    )}
                    {data.range_52w.ma200 !== null && data.range_52w.ma200 !== undefined && (
                      <span className="text-amber-300">200D {formatPrice(data.range_52w.ma200, data.currency_symbol)}</span>
                    )}
                  </div>
                  <span>High {formatPrice(data.range_52w.high, data.currency_symbol)}</span>
                </div>
              </div>

              {/* Asset-Adaptive 4-Tile Fundamentals Grid */}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {isEquity ? (
                  <>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">Market Cap</div>
                      <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                        {formatMarketCap(data.fundamentals.market_cap, data.currency_symbol)}
                      </div>
                    </div>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">Trailing / Fwd P/E</div>
                      <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                        {data.fundamentals.pe_ratio !== null ? `${data.fundamentals.pe_ratio.toFixed(1)}x` : "—"}
                        {data.fundamentals.forward_pe !== null ? ` / ${data.fundamentals.forward_pe.toFixed(1)}x` : ""}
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
                  </>
                ) : (
                  <>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">1Y Annualized Vol</div>
                      <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                        {data.fundamentals.vol_1y_pct !== null && data.fundamentals.vol_1y_pct !== undefined
                          ? `${data.fundamentals.vol_1y_pct.toFixed(1)}%`
                          : "—"}
                      </div>
                    </div>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">1Y vs SPY Alpha</div>
                      <div className={`mt-1 font-mono text-sm font-semibold tabular-nums ${pctColorClass(data.fundamentals.alpha_1y_vs_spy_pct)}`}>
                        {formatPct(data.fundamentals.alpha_1y_vs_spy_pct)}
                      </div>
                    </div>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">Dividend Yield</div>
                      <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                        {data.fundamentals.dividend_yield !== null ? `${data.fundamentals.dividend_yield.toFixed(2)}%` : "—"}
                      </div>
                    </div>
                    <div className="rounded-xl border border-obsidian-800 bg-obsidian-900 p-3">
                      <div className="text-[11px] text-slate-400">52W Percentile</div>
                      <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                        {data.range_52w.position_pct !== null ? `${data.range_52w.position_pct.toFixed(0)}%` : "—"}
                      </div>
                    </div>
                  </>
                )}
              </div>

              {/* Live SEC EDGAR Section (XBRL Financials + Filterable Filings + EFTS Search) */}
              {!data.symbol.includes(".") && !data.symbol.includes("^") && !data.symbol.includes("=") && (
                <div ref={edgarSectionRef} className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <FileText className="h-4 w-4 text-blue-400" aria-hidden="true" />
                      <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                        SEC EDGAR Intelligence
                      </h2>
                      {edgar?.cik && (
                        <span className="rounded bg-obsidian-950 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          CIK {edgar.cik}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
                      <button
                        type="button"
                        onClick={() => setEdgarTab("financials")}
                        className={`rounded-md px-2.5 py-1 text-[11px] font-medium ${
                          edgarTab === "financials" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        XBRL Financials
                      </button>
                      <button
                        type="button"
                        onClick={() => setEdgarTab("filings")}
                        className={`rounded-md px-2.5 py-1 text-[11px] font-medium ${
                          edgarTab === "filings" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        SEC Filings
                      </button>
                    </div>
                  </div>

                  {edgar && !edgar.configured ? (
                    <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                      <span>
                        {edgar.degraded_reason ||
                          "Set SEC_IDENTITY (e.g. 'MarketPulse you@example.com') on the backend to unlock live SEC XBRL statements and filings."}
                      </span>
                    </div>
                  ) : edgarTab === "financials" ? (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] text-slate-400">
                          Normalized US-GAAP XBRL {finPeriod === "quarterly" ? "(Last 8Q)" : "(Last 5Y)"}
                        </span>
                        <div className="flex items-center gap-1 rounded-md border border-obsidian-800 bg-obsidian-950 p-0.5">
                          <button
                            type="button"
                            onClick={() => setFinPeriod("quarterly")}
                            className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                              finPeriod === "quarterly" ? "bg-blue-600 text-white" : "text-slate-400"
                            }`}
                          >
                            Quarterly (8Q)
                          </button>
                          <button
                            type="button"
                            onClick={() => setFinPeriod("annual")}
                            className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                              finPeriod === "annual" ? "bg-blue-600 text-white" : "text-slate-400"
                            }`}
                          >
                            Annual (5Y)
                          </button>
                        </div>
                      </div>

                      {finRows.length === 0 ? (
                        <p className="text-xs text-slate-500">No normalized XBRL financial statements available for this security.</p>
                      ) : (
                        <>
                          {/* Compact Recharts Revenue & Net Income Bar Mini-Chart */}
                          <div className="h-36 w-full">
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart data={finRows} margin={{ top: 4, right: 4, left: -16, bottom: 0 }}>
                                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                                <XAxis dataKey="label" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} />
                                <YAxis
                                  tick={{ fill: "#64748b", fontSize: 10 }}
                                  tickLine={false}
                                  axisLine={false}
                                  tickFormatter={(v) => `${(v / 1e9).toFixed(0)}B`}
                                />
                                <Tooltip
                                  contentStyle={{ backgroundColor: "#0d121c", borderColor: "#243147", borderRadius: "0.75rem", fontSize: "11px" }}
                                  formatter={(val: number, name: string) => [formatMarketCap(val, "$"), name]}
                                />
                                <Bar dataKey="revenue" name="Revenue" fill="#3b82f6" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                                <Bar dataKey="net_income" name="Net Income" fill="#10b981" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                              </BarChart>
                            </ResponsiveContainer>
                          </div>

                          {/* Financial Statement Table */}
                          <div tabIndex={0} role="region" aria-label="XBRL Financial Statements" className="table-wrapper">
                            <table className="w-full min-w-[540px] border-collapse text-left text-[11px]">
                              <thead>
                                <tr className="border-b border-obsidian-800 text-[10px] uppercase text-slate-400">
                                  <th scope="col" className="py-1.5 pr-2">Period</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">Revenue</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">YoY</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">Op Mgn</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">Net Inc</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">EPS</th>
                                  <th scope="col" className="px-2 py-1.5 text-right">FCF</th>
                                  <th scope="col" className="py-1.5 pl-2 text-right">Cash / Debt</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                                {[...finRows].reverse().map((r) => (
                                  <tr key={r.period_end}>
                                    <th scope="row" className="py-2 pr-2 font-sans font-medium text-slate-200">
                                      {r.label}
                                    </th>
                                    <td className="px-2 py-2 text-right text-white">{formatMarketCap(r.revenue, "$")}</td>
                                    <td className={`px-2 py-2 text-right ${pctColorClass(r.revenue_yoy_pct)}`}>
                                      {formatPct(r.revenue_yoy_pct, 1)}
                                    </td>
                                    <td className="px-2 py-2 text-right text-slate-300">
                                      {r.operating_margin_pct !== null ? `${r.operating_margin_pct.toFixed(1)}%` : "—"}
                                    </td>
                                    <td className="px-2 py-2 text-right text-slate-200">{formatMarketCap(r.net_income, "$")}</td>
                                    <td className="px-2 py-2 text-right text-slate-200">
                                      {r.diluted_eps !== null ? `$${r.diluted_eps.toFixed(2)}` : "—"}
                                    </td>
                                    <td className="px-2 py-2 text-right text-slate-200">{formatMarketCap(r.free_cash_flow, "$")}</td>
                                    <td className="py-2 pl-2 text-right text-slate-400">
                                      {formatMarketCap(r.cash_and_equivalents, "$")} / {formatMarketCap(r.total_debt, "$")}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </>
                      )}
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1">
                          {(
                            [
                              { id: "all", label: "All" },
                              { id: "10", label: "10-K/10-Q" },
                              { id: "8-K", label: "8-K" },
                              { id: "4", label: "Form 4" },
                            ] as const
                          ).map((f) => (
                            <button
                              key={f.id}
                              type="button"
                              onClick={() => {
                                setFormFilter(f.id);
                                setEftsResults(null);
                              }}
                              className={`rounded px-2 py-1 text-[10px] font-medium ${
                                formFilter === f.id && !eftsResults
                                  ? "bg-blue-600 text-white"
                                  : "border border-obsidian-700 bg-obsidian-950 text-slate-400"
                              }`}
                            >
                              {f.label}
                            </button>
                          ))}
                        </div>

                        <form onSubmit={handleEftsSearch} className="flex items-center gap-1">
                          <input
                            type="search"
                            value={eftsQuery}
                            onChange={(e) => setEftsQuery(e.target.value)}
                            placeholder="Keyword in filings…"
                            className="h-7 w-36 rounded border border-obsidian-700 bg-obsidian-950 px-2 text-[11px] text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
                          />
                          <button
                            type="submit"
                            disabled={eftsLoading}
                            aria-label="Search SEC filings"
                            className="inline-flex h-7 items-center rounded bg-blue-600 px-2 text-[11px] text-white hover:bg-blue-500"
                          >
                            {eftsLoading ? <Loader2 className="h-3 w-3 animate-spin" /> : <Search className="h-3 w-3" />}
                          </button>
                        </form>
                      </div>

                      {eftsResults !== null ? (
                        eftsResults.length === 0 ? (
                          <p className="text-xs text-slate-500">No SEC filing text matches found for &ldquo;{eftsQuery}&rdquo;.</p>
                        ) : (
                          <ul className="space-y-2">
                            {eftsResults.map((f, idx) => (
                              <li key={idx}>
                                <a
                                  href={f.link}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-800 bg-obsidian-950/60 px-3 py-2 text-xs hover:border-blue-500/60"
                                >
                                  <div className="flex min-w-0 items-center gap-2">
                                    <span className="rounded bg-purple-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-purple-300">
                                      {f.form}
                                    </span>
                                    <span className="truncate text-slate-200">{f.description}</span>
                                  </div>
                                  <span className="shrink-0 font-mono text-[11px] text-slate-400">{f.filing_date}</span>
                                </a>
                              </li>
                            ))}
                          </ul>
                        )
                      ) : filteredFilings.length === 0 ? (
                        <p className="text-xs text-slate-500">No filings available for this filter.</p>
                      ) : (
                        <ul className="space-y-2">
                          {filteredFilings.slice(0, 12).map((f, idx) => (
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
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Disambiguated RSS Headlines */}
              <div ref={newsSectionRef} className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-4">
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
                        <a href={item.link} target="_blank" rel="noopener noreferrer" className="group block">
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
