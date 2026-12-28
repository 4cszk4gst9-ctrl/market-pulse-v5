import React, { useEffect, useId, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  ArrowLeftRight,
  BookmarkPlus,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Layers,
  Loader2,
  Play,
  Plus,
  ShieldAlert,
  Sliders,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { fetchCompare, getCompareCsvUrl, searchGlobalEquities } from "../api";
import { formatPct, formatPrice, pctColorClass } from "../storage";
import type {
  CompareLeg,
  CompareResponse,
  FredSeriesDef,
  SavedBasket,
  SearchResult,
  ThemeDefinition,
} from "../types";

export type CompareWindow = "1M" | "3M" | "6M" | "1Y" | "3Y" | "5Y" | "MAX";
export type RebalanceMode = "drift" | "monthly" | "quarterly" | "annual";
export type FxMode = "local" | "usd";

interface CompareTabProps {
  leftTarget: string;
  rightTarget: string;
  windowOpt: CompareWindow;
  rebalance: RebalanceMode;
  fxMode: FxMode;
  themes: ThemeDefinition[];
  fredSeries: FredSeriesDef[];
  savedBaskets: SavedBasket[];
  onChangeParams: (next: {
    left?: string;
    right?: string;
    window?: CompareWindow;
    rebalance?: RebalanceMode;
    fx?: FxMode;
  }) => void;
  onOpenTearsheet: (symbol: string) => void;
  onSaveBasket: (
    name: string,
    tickers: string[],
    weights?: Record<string, number>,
  ) => void;
}

type ChartMode = "growth" | "return" | "spread" | "ratio" | "drawdown";

const WINDOWS: CompareWindow[] = ["1M", "3M", "6M", "1Y", "3Y", "5Y", "MAX"];
const CHART_MODES: Array<{ id: ChartMode; label: string }> = [
  { id: "growth", label: "Growth" },
  { id: "return", label: "% Return" },
  { id: "spread", label: "Spread" },
  { id: "ratio", label: "Relative Ratio" },
  { id: "drawdown", label: "Drawdown" },
];

interface LegComboboxProps {
  id: string;
  label: string;
  dotColor: string;
  value: string;
  themes: ThemeDefinition[];
  fredSeries: FredSeriesDef[];
  savedBaskets: SavedBasket[];
  onChange: (val: string) => void;
  onSelectImmediate: (val: string) => void;
  onOpenWeightEditor: () => void;
}

const LegCombobox: React.FC<LegComboboxProps> = ({
  id,
  label,
  dotColor,
  value,
  themes,
  fredSeries,
  savedBaskets,
  onChange,
  onSelectImmediate,
  onOpenWeightEditor,
}) => {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [searchHits, setSearchHits] = useState<SearchResult[]>([]);

  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node))
        setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, []);

  useEffect(() => {
    const q = value.trim();
    if (!open || !q || q.includes(":") || q.length < 2) {
      setSearchHits([]);
      return;
    }
    let cancelled = false;
    const t = window.setTimeout(() => {
      searchGlobalEquities(q)
        .then((res) => {
          if (!cancelled) setSearchHits(res.results.slice(0, 5));
        })
        .catch(() => {});
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [value, open]);

  const pick = (spec: string) => {
    onChange(spec);
    onSelectImmediate(spec);
    setOpen(false);
  };

  return (
    <div ref={wrapRef} className="relative">
      <div className="mb-1 flex items-center justify-between text-xs font-medium text-slate-300">
        <label htmlFor={id} className="flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${dotColor}`}
            aria-hidden="true"
          />
          {label}
        </label>
        <button
          type="button"
          onClick={onOpenWeightEditor}
          className="inline-flex items-center gap-1 text-[10px] font-medium text-blue-400 hover:text-blue-300"
        >
          <Sliders className="h-2.5 w-2.5" /> Weight Builder
        </button>
      </div>
      <input
        id={id}
        type="text"
        value={value}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
        }}
        placeholder="Ticker, THEME:*, FRED:*, or BASKET:NVDA:50,MSFT:50"
        className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
      />
      {open && (
        <div className="absolute left-0 right-0 top-full z-30 mt-1 max-h-72 overflow-y-auto rounded-xl border border-obsidian-700 bg-obsidian-900 p-2 shadow-2xl">
          {searchHits.length > 0 && (
            <div className="mb-2">
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                Global Tickers
              </div>
              {searchHits.map((h) => (
                <button
                  key={h.symbol}
                  type="button"
                  onClick={() => pick(h.symbol)}
                  className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-xs hover:bg-obsidian-800"
                >
                  <span className="font-mono font-semibold text-white">
                    {h.symbol}
                  </span>
                  <span className="max-w-[170px] truncate text-[11px] text-slate-400">
                    {h.name}
                  </span>
                </button>
              ))}
            </div>
          )}

          <div className="mb-2">
            <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Built-in Themes
            </div>
            <div className="flex flex-wrap gap-1 px-1">
              {themes.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => pick(t.id)}
                  className="rounded border border-obsidian-700 bg-obsidian-950 px-2 py-1 text-[11px] text-slate-200 hover:border-blue-500"
                >
                  {t.short_name}
                </button>
              ))}
            </div>
          </div>

          <div className="mb-2">
            <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              FRED Macro Series (Dual-Axis)
            </div>
            <div className="flex flex-wrap gap-1 px-1">
              {fredSeries.slice(0, 8).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => pick(f.id)}
                  className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200 hover:border-amber-400"
                >
                  {f.short_name}
                </button>
              ))}
            </div>
          </div>

          {savedBaskets.length > 0 && (
            <div>
              <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                Saved Watchlist Baskets
              </div>
              <div className="flex flex-wrap gap-1 px-1">
                {savedBaskets.map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => pick(b.spec)}
                    className="rounded border border-blue-500/30 bg-blue-500/10 px-2 py-1 text-[11px] text-blue-200 hover:border-blue-400"
                  >
                    ★ {b.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export const CompareTab: React.FC<CompareTabProps> = ({
  leftTarget,
  rightTarget,
  windowOpt,
  rebalance,
  fxMode,
  themes,
  fredSeries,
  savedBaskets,
  onChangeParams,
  onOpenTearsheet,
  onSaveBasket,
}) => {
  const leftId = useId();
  const rightId = useId();

  const [leftInput, setLeftInput] = useState(leftTarget);
  const [rightInput, setRightInput] = useState(rightTarget);
  const [chartMode, setChartMode] = useState<ChartMode>("growth");
  const [corrMode, setCorrMode] = useState<"static" | "rolling">("static");
  const [showPins, setShowPins] = useState(true);
  const [showSideContext, setShowSideContext] = useState(false);

  // Inline Weight Editor state
  const [weightSlot, setWeightSlot] = useState<"left" | "right" | null>(null);
  const [weightRows, setWeightRows] = useState<
    Array<{ ticker: string; weight: string }>
  >([
    { ticker: "NVDA", weight: "40" },
    { ticker: "AVGO", weight: "30" },
    { ticker: "TSM", weight: "30" },
  ]);

  const [data, setData] = useState<CompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [basketNotice, setBasketNotice] = useState<string | null>(null);

  useEffect(() => {
    setLeftInput(leftTarget);
    setRightInput(rightTarget);
  }, [leftTarget, rightTarget]);

  const [settings, apply] = useState<Parameters<typeof fetchCompare>[5]>({});
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchCompare(
      leftTarget,
      rightTarget,
      windowOpt,
      rebalance,
      fxMode,
      settings,
    )
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Comparison failed");
          setData(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [leftTarget, rightTarget, windowOpt, rebalance, fxMode, settings]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const l = leftInput.trim().toUpperCase();
    const r = rightInput.trim().toUpperCase();
    if (!l || !r) return;
    onChangeParams({ left: l, right: r });
  };

  const handleSwap = () => {
    const nextL = rightInput.trim().toUpperCase();
    const nextR = leftInput.trim().toUpperCase();
    setLeftInput(nextL);
    setRightInput(nextR);
    onChangeParams({ left: nextL, right: nextR });
  };

  const applyWeightedBuilder = () => {
    const valid = weightRows
      .map((r) => ({
        ticker: r.ticker.trim().toUpperCase(),
        weight: Number(r.weight),
      }))
      .filter(
        (r) =>
          /^[A-Za-z0-9.\-^=]{1,15}$/.test(r.ticker) &&
          !Number.isNaN(r.weight) &&
          r.weight > 0,
      );
    if (valid.length === 0 || !weightSlot) return;
    const spec =
      valid.length === 1
        ? valid[0].ticker
        : `BASKET:${valid.map((r) => `${r.ticker}:${r.weight}`).join(",")}`;
    if (weightSlot === "left") {
      setLeftInput(spec);
      onChangeParams({ left: spec });
    } else {
      setRightInput(spec);
      onChangeParams({ right: spec });
    }
    setWeightSlot(null);
  };

  const handleSaveCurrentBasket = (leg: CompareLeg) => {
    if (leg.tickers.length < 2) return;
    const wMap = leg.weights
      ? Object.fromEntries(
          Object.entries(leg.weights).map(([k, v]) => [k, Math.round(v * 100)]),
        )
      : undefined;
    onSaveBasket(leg.label, leg.tickers, leg.is_weighted ? wMap : undefined);
    setBasketNotice(`Saved "${leg.label}" to Watchlist.`);
    window.setTimeout(() => setBasketNotice(null), 2600);
  };

  const isDualAxis = data?.chart_mode === "dual_axis";

  return (
    <div className="space-y-5">
      {/* Control Bar */}
      <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid gap-2.5 sm:grid-cols-[1fr_auto_1fr_auto] sm:items-end">
            <LegCombobox
              id={leftId}
              label="Leg A (Ticker, THEME:*, FRED:*, or BASKET:…)"
              dotColor="bg-blue-400"
              value={leftInput}
              themes={themes}
              fredSeries={fredSeries}
              savedBaskets={savedBaskets}
              onChange={setLeftInput}
              onSelectImmediate={(spec) => onChangeParams({ left: spec })}
              onOpenWeightEditor={() =>
                setWeightSlot(weightSlot === "left" ? null : "left")
              }
            />

            <button
              type="button"
              onClick={handleSwap}
              aria-label="Swap Leg A and Leg B"
              className="inline-flex h-10 w-full items-center justify-center rounded-lg border border-obsidian-700 bg-obsidian-850 px-3 text-slate-300 hover:border-slate-500 hover:text-white sm:w-10"
            >
              <ArrowLeftRight className="h-4 w-4" />
            </button>

            <LegCombobox
              id={rightId}
              label="Leg B (Benchmark, Basket, or FRED:*)"
              dotColor="bg-emerald-400"
              value={rightInput}
              themes={themes}
              fredSeries={fredSeries}
              savedBaskets={savedBaskets}
              onChange={setRightInput}
              onSelectImmediate={(spec) => onChangeParams({ right: spec })}
              onOpenWeightEditor={() =>
                setWeightSlot(weightSlot === "right" ? null : "right")
              }
            />

            <button
              type="submit"
              disabled={loading}
              className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              <span>Compare</span>
            </button>
          </div>

          {/* Inline Custom Weight Editor Popover */}
          {weightSlot && (
            <div className="rounded-xl border border-blue-500/40 bg-obsidian-950 p-3.5">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-xs font-semibold text-blue-300">
                  Weighted Basket Builder →{" "}
                  {weightSlot === "left" ? "Leg A" : "Leg B"}
                </span>
                <button
                  type="button"
                  onClick={() => setWeightSlot(null)}
                  className="text-[11px] text-slate-400 hover:text-white"
                >
                  Cancel
                </button>
              </div>
              <div className="space-y-2">
                {weightRows.map((row, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <input
                      type="text"
                      value={row.ticker}
                      onChange={(e) =>
                        setWeightRows((prev) =>
                          prev.map((r, i) =>
                            i === idx ? { ...r, ticker: e.target.value } : r,
                          ),
                        )
                      }
                      placeholder="NVDA"
                      className="h-8 flex-1 rounded border border-obsidian-700 bg-obsidian-900 px-2.5 font-mono text-xs text-white"
                    />
                    <div className="relative w-24">
                      <input
                        type="number"
                        min="1"
                        step="1"
                        value={row.weight}
                        onChange={(e) =>
                          setWeightRows((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, weight: e.target.value } : r,
                            ),
                          )
                        }
                        className="h-8 w-full rounded border border-obsidian-700 bg-obsidian-900 px-2 pr-6 text-right font-mono text-xs text-white"
                      />
                      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[11px] text-slate-500">
                        %
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setWeightRows((prev) =>
                          prev.filter((_, i) => i !== idx),
                        )
                      }
                      aria-label="Remove row"
                      className="rounded p-1 text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
              <div className="mt-2.5 flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() =>
                    setWeightRows((prev) => [
                      ...prev,
                      { ticker: "", weight: "20" },
                    ])
                  }
                  className="inline-flex items-center gap-1 rounded border border-obsidian-700 px-2.5 py-1 text-[11px] text-slate-300 hover:border-slate-500"
                >
                  <Plus className="h-3 w-3" /> Add Ticker
                </button>
                <button
                  type="button"
                  onClick={applyWeightedBuilder}
                  className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
                >
                  Apply Weighted Basket
                </button>
              </div>
            </div>
          )}

          {/* Windows + Rebalance + FX Toggles */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-0.5 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
                {(["drift","monthly","quarterly","annual"] as RebalanceMode[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => onChangeParams({ rebalance: mode })}
                    className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                      rebalance === mode
                        ? "bg-blue-600 text-white"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {mode === "drift" ? "Drift" : mode[0].toUpperCase()+mode.slice(1)}
                  </button>
                ))}
              </div>

              {(data?.mixed_currency || fxMode === "usd") && (
                <div className="flex items-center gap-0.5 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
                  {(["local", "usd"] as FxMode[]).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => onChangeParams({ fx: m })}
                      className={`rounded-md px-2 py-1 text-[11px] font-medium transition ${
                        fxMode === m
                          ? "bg-amber-600 text-white"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {m === "local" ? "Local FX" : "USD FX"}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-0.5 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
              {WINDOWS.map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => onChangeParams({ window: w })}
                  className={`rounded-md px-2 py-1 font-mono text-[11px] font-medium transition ${
                    windowOpt === w
                      ? "bg-blue-600 text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>
            <a
              href={getCompareCsvUrl(
                leftTarget,
                rightTarget,
                windowOpt,
                rebalance,
                fxMode,
                settings,
              )}
              download
              className="rounded-lg border border-obsidian-700 bg-obsidian-950 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 transition hover:border-blue-500/60 hover:text-white"
              title="Download reconciled comparison series as Excel-ready CSV"
            >
              Export CSV
            </a>
          </div>
        </form>
        <details className="lab mt-4">
          <summary className="cursor-pointer">Portfolio assumptions</summary>
          <form
            className="mt-3"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              apply({
                initialCapital: Number(f.get("capital")),
                txCostBps: Number(f.get("cost")),
                rfOverride: f.get("rate")
                  ? Number(f.get("rate")) / 100
                  : undefined,
                methodology:
                  f.get("method") === "continuous_strategy"
                    ? "continuous_strategy"
                    : "period_start",
              });
            }}
          >
            <label>
              Capital
              <input
                required
                name="capital"
                type="number"
                min="1"
                max="1000000000"
                defaultValue="10000"
              />
            </label>
            <label>
              Trading costs (bp)
              <input
                required
                name="cost"
                type="number"
                min="0"
                max="1000"
                step="any"
                defaultValue="0"
              />
            </label>
            <label>
              Annual risk-free %
              <input
                name="rate"
                type="number"
                step="any"
                min="-20"
                max="50"
                placeholder="Treasury proxy"
              />
            </label>
            <label>
              Starting weights
              <select name="method">
                <option value="period_start">Reset at start</option>
                <option value="continuous_strategy">Carry from history</option>
              </select>
            </label>
            <button type="submit">Apply</button>
          </form>
        </details>
        {basketNotice && (
          <p className="mt-2 text-xs text-emerald-400">{basketNotice}</p>
        )}
      </section>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-950/20 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading && !data && (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-obsidian-800 bg-obsidian-900 py-16 text-slate-400">
          <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
          <p className="mt-2 text-xs">
            Aligning histories, computing institutional attribution &amp; event
            pins…
          </p>
        </div>
      )}

      {data && (
        <div className="space-y-5">
          {/* Mixed-Currency Disclosure Banner */}
          {data.mixed_currency && data.mixed_currency_disclosure && (
            <div
              role="note"
              className="flex items-start gap-2.5 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-200"
            >
              <AlertTriangle
                className="mt-0.5 h-4 w-4 shrink-0 text-amber-400"
                aria-hidden="true"
              />
              <span>{data.mixed_currency_disclosure}</span>
            </div>
          )}

          {/* Plain-English Verdict + Summary Cards */}
          <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <TrendingUp
                  className="h-4 w-4 text-blue-400"
                  aria-hidden="true"
                />
                <h2 className="text-sm font-semibold text-white">
                  Plain-English Verdict ({data.left.label} vs.{" "}
                  {data.right.label})
                </h2>
              </div>
              <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                {data.start_date} → {data.end_date} ({data.sessions} sessions)
              </span>
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-slate-200">
              {data.verdict}
            </p>
            {data.chart_mode === "standard" && (
              <div className="text-xs mt-3 space-y-1 text-slate-400">
                <p>
                  Constant annual risk-free assumption{" "}
                  {data.risk_free_rate_pct == null
                    ? "unavailable"
                    : data.risk_free_rate_pct + "%"}{" "}
                  · {data.risk_free_source} · {data.methodology}
                </p>
                {[data.left, data.right].map((leg, i) => (
                  <p key={i}>
                    {leg.label} · {leg.return_basis} · Turnover{" "}
                    {leg.total_turnover_pct}% · Costs {leg.total_tx_costs} ·{" "}
                    {leg.reconciled ? "Reconciled" : "Check attribution"}{" "}
                    {leg.missing_tickers?.length
                      ? " · Excluded and reweighted: " +
                        leg.missing_tickers.join(", ")
                      : ""}
                  </p>
                ))}
              </div>
            )}

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {[
                {
                  leg: data.left,
                  accent: "border-blue-500/40 bg-blue-500/5",
                  dot: "bg-blue-400",
                },
                {
                  leg: data.right,
                  accent: "border-emerald-500/40 bg-emerald-500/5",
                  dot: "bg-emerald-400",
                },
              ].map(({ leg, accent, dot }) => (
                <div
                  key={leg.id}
                  className={`rounded-xl border p-3.5 ${accent}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span
                        className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot}`}
                      />
                      <span className="truncate font-mono text-sm font-bold text-white">
                        {leg.label}
                      </span>
                      {leg.return_basis && (
                        <span className="rounded bg-obsidian-900 px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-slate-400">
                          {leg.return_basis === "total_return"
                            ? "Total Return"
                            : leg.return_basis === "macro_series"
                              ? "FRED Macro"
                              : "Price Only"}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {leg.kind === "ticker" ? (
                        <button
                          type="button"
                          onClick={() => onOpenTearsheet(leg.id)}
                          className="rounded border border-obsidian-700 bg-obsidian-900 px-2 py-0.5 text-[11px] text-slate-300 hover:border-blue-500"
                        >
                          Tearsheet
                        </button>
                      ) : leg.kind !== "fred" ? (
                        <button
                          type="button"
                          onClick={() => handleSaveCurrentBasket(leg)}
                          className="inline-flex items-center gap-1 rounded border border-obsidian-700 bg-obsidian-900 px-2 py-0.5 text-[11px] text-slate-300 hover:border-amber-400 hover:text-amber-300"
                        >
                          <BookmarkPlus className="h-3 w-3" /> Save
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <div className="mt-2 flex items-baseline justify-between gap-2 font-mono tabular-nums">
                    <div>
                      <div className="text-[10px] uppercase text-slate-400">
                        {leg.kind === "fred"
                          ? "Latest Macro Level"
                          : "Ending Value"}
                      </div>
                      <div className="text-lg font-bold text-white">
                        {leg.kind === "fred"
                          ? `${leg.ending_value_10k}${leg.unit ?? ""}`
                          : `$${leg.ending_value_10k.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-[10px] uppercase text-slate-400">
                        {leg.kind === "fred"
                          ? "Series ID"
                          : `${data.window} Return`}
                      </div>
                      <div
                        className={`text-base font-bold ${
                          leg.kind === "fred"
                            ? "text-amber-300"
                            : pctColorClass(leg.risk?.total_return_pct)
                        }`}
                      >
                        {leg.kind === "fred"
                          ? leg.id
                          : formatPct(leg.risk?.total_return_pct)}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Interactive Chart: Standard 5-Mode OR Dual-Axis FRED Macro Overlay */}
          <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              {isDualAxis ? (
                <div className="inline-flex items-center gap-2 rounded-lg border border-amber-500/35 bg-amber-500/10 px-3 py-1 text-xs font-semibold text-amber-200">
                  Dual-Axis Macro Overlay ({data.left.label} vs{" "}
                  {data.right.label})
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-1 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
                  {CHART_MODES.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setChartMode(m.id)}
                      className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                        chartMode === m.id
                          ? "bg-blue-600 text-white"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              )}

              <div className="flex items-center gap-3 text-xs text-slate-300">
                {(data.events?.length ?? 0) > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowPins((p) => !p)}
                    className={`rounded border px-2 py-0.5 text-[10px] font-medium ${
                      showPins
                        ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                        : "border-obsidian-700 bg-obsidian-950 text-slate-500"
                    }`}
                  >
                    Event Pins ({data.events?.length})
                  </button>
                )}
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-blue-400" />
                  {data.left.label}
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-emerald-400" />
                  {data.right.label}
                </span>
              </div>
            </div>

            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                {isDualAxis ? (
                  <LineChart
                    data={data.series}
                    margin={{ top: 8, right: 8, left: -8, bottom: 0 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#1e293b"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="date"
                      tick={{ fill: "#64748b", fontSize: 10 }}
                      tickLine={false}
                      axisLine={false}
                      minTickGap={36}
                    />
                    <YAxis
                      yAxisId="left"
                      domain={["auto", "auto"]}
                      tick={{ fill: "#60a5fa", fontSize: 10 }}
                      tickLine={false}
                      axisLine={false}
                      width={56}
                    />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      domain={["auto", "auto"]}
                      tick={{ fill: "#34d399", fontSize: 10 }}
                      tickLine={false}
                      axisLine={false}
                      width={52}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0d121c",
                        borderColor: "#243147",
                        borderRadius: "0.75rem",
                        fontSize: "12px",
                      }}
                    />
                    {showPins &&
                      (data.events ?? []).map((ev, idx) => (
                        <ReferenceLine
                          key={`${ev.date}-${idx}`}
                          yAxisId="left"
                          x={ev.date}
                          stroke={
                            ev.category === "FOMC" ? "#f59e0b" : "#38bdf8"
                          }
                          strokeDasharray="3 3"
                          strokeOpacity={0.55}
                        />
                      ))}
                    <Line
                      yAxisId="left"
                      type="monotone"
                      dataKey="a_value"
                      name={data.left.label}
                      stroke="#3b82f6"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="b_value"
                      name={data.right.label}
                      stroke="#10b981"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                ) : chartMode === "growth" ||
                  chartMode === "return" ||
                  chartMode === "drawdown" ? (
                  <LineChart
                    data={data.series}
                    margin={{ top: 8, right: 8, left: -8, bottom: 0 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#1e293b"
                      vertical={false}
                    />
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
                      width={58}
                      tickFormatter={(v) =>
                        chartMode === "growth"
                          ? `$${Math.round(v).toLocaleString()}`
                          : `${v}%`
                      }
                    />
                    <ReferenceLine
                      y={chartMode === "growth" ? 10000 : 0}
                      stroke="#334155"
                      strokeDasharray="4 4"
                    />
                    {showPins &&
                      (data.events ?? []).map((ev, idx) => (
                        <ReferenceLine
                          key={`${ev.date}-${idx}`}
                          x={ev.date}
                          stroke={
                            ev.category === "FOMC"
                              ? "#f59e0b"
                              : ev.category === "SEC"
                                ? "#a855f7"
                                : "#38bdf8"
                          }
                          strokeDasharray="3 3"
                          strokeOpacity={0.55}
                        />
                      ))}
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0d121c",
                        borderColor: "#243147",
                        borderRadius: "0.75rem",
                        fontSize: "12px",
                      }}
                      formatter={(val: number, name: string) => [
                        chartMode === "growth"
                          ? `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : formatPct(val),
                        name,
                      ]}
                    />
                    <Line
                      type="monotone"
                      dataKey={
                        chartMode === "growth"
                          ? "a_growth_10k"
                          : chartMode === "return"
                            ? "a_return_pct"
                            : "a_drawdown_pct"
                      }
                      name={data.left.label}
                      stroke="#3b82f6"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      type="monotone"
                      dataKey={
                        chartMode === "growth"
                          ? "b_growth_10k"
                          : chartMode === "return"
                            ? "b_return_pct"
                            : "b_drawdown_pct"
                      }
                      name={data.right.label}
                      stroke="#10b981"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                ) : (
                  <AreaChart
                    data={data.series}
                    margin={{ top: 8, right: 8, left: -8, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient
                        id="spreadGrad"
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop
                          offset="5%"
                          stopColor="#38bdf8"
                          stopOpacity={0.3}
                        />
                        <stop
                          offset="95%"
                          stopColor="#38bdf8"
                          stopOpacity={0.0}
                        />
                      </linearGradient>
                    </defs>
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="#1e293b"
                      vertical={false}
                    />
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
                      width={56}
                      tickFormatter={(v) =>
                        chartMode === "spread" ? `${v}%` : `${v}`
                      }
                    />
                    <ReferenceLine
                      y={chartMode === "spread" ? 0 : 100}
                      stroke="#475569"
                      strokeDasharray="4 4"
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0d121c",
                        borderColor: "#243147",
                        borderRadius: "0.75rem",
                        fontSize: "12px",
                      }}
                      formatter={(val: number) => [
                        chartMode === "spread"
                          ? `${formatPct(val)} pts`
                          : `${val.toFixed(2)} (100 base)`,
                        chartMode === "spread"
                          ? `${data.left.label} − ${data.right.label}`
                          : `${data.left.label} / ${data.right.label}`,
                      ]}
                    />
                    <Area
                      type="monotone"
                      dataKey={
                        chartMode === "spread" ? "spread_pct" : "relative_ratio"
                      }
                      stroke="#38bdf8"
                      strokeWidth={2}
                      fill="url(#spreadGrad)"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                )}
              </ResponsiveContainer>
            </div>

            {showPins && (data.events?.length ?? 0) > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5 border-t border-obsidian-800 pt-2.5">
                {data.events!.slice(-8).map((ev, idx) => (
                  <span
                    key={`${ev.date}-${idx}`}
                    title={ev.title}
                    className="inline-flex items-center gap-1 rounded bg-obsidian-950 px-2 py-0.5 font-mono text-[10px] text-slate-300"
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        ev.category === "FOMC"
                          ? "bg-amber-400"
                          : ev.category === "SEC"
                            ? "bg-purple-400"
                            : "bg-sky-400"
                      }`}
                    />
                    {ev.label} ({ev.date})
                  </span>
                ))}
              </div>
            )}
          </section>

          {/* Macro Regime Analysis Card (when FRED:* leg active) */}
          {data.macro_regime && (
            <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
              <h2 className="mb-3 text-sm font-semibold text-white">
                Macro Regime Sensitivity ({data.macro_regime.equity_label} vs{" "}
                {data.macro_regime.fred_label})
              </h2>
              <div className="grid gap-3 sm:grid-cols-4 font-mono tabular-nums">
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-950 p-3">
                  <div className="font-sans text-[11px] text-slate-400">
                    Level Correlation
                  </div>
                  <div className="mt-1 text-base font-bold text-white">
                    {data.macro_regime.level_correlation ?? "—"}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-950 p-3">
                  <div className="font-sans text-[11px] text-slate-400">
                    Change Spearman
                  </div>
                  <div className="mt-1 text-base font-bold text-white">
                    {data.macro_regime.change_correlation ?? "—"}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-950 p-3">
                  <div className="font-sans text-[11px] text-slate-400">
                    When Macro Rises ({data.macro_regime.rising_observations})
                  </div>
                  <div
                    className={`mt-1 text-base font-bold ${pctColorClass(data.macro_regime.avg_equity_when_macro_rises_pct)}`}
                  >
                    {formatPct(
                      data.macro_regime.avg_equity_when_macro_rises_pct,
                    )}
                  </div>
                </div>
                <div className="rounded-xl border border-obsidian-800 bg-obsidian-950 p-3">
                  <div className="font-sans text-[11px] text-slate-400">
                    When Macro Falls ({data.macro_regime.falling_observations})
                  </div>
                  <div
                    className={`mt-1 text-base font-bold ${pctColorClass(data.macro_regime.avg_equity_when_macro_falls_pct)}`}
                  >
                    {formatPct(
                      data.macro_regime.avg_equity_when_macro_falls_pct,
                    )}
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* Multi-Horizon Performance Table */}
          {data.horizons.length > 0 && (
            <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
              <h2
                id="horizon-table-title"
                className="mb-3 text-sm font-semibold text-white"
              >
                Multi-Horizon Performance &amp; Spread (1D – 3Y)
              </h2>
              <div
                tabIndex={0}
                role="region"
                aria-labelledby="horizon-table-title"
                className="table-wrapper"
              >
                <table className="w-full min-w-[420px] border-collapse text-left text-xs">
                  <caption className="sr-only">
                    Multi-horizon return comparison between Leg A and Leg B
                  </caption>
                  <thead>
                    <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Horizon
                      </th>
                      <th
                        scope="col"
                        className="px-3 py-2 text-right font-medium text-blue-300"
                      >
                        {data.left.label}
                      </th>
                      <th
                        scope="col"
                        className="px-3 py-2 text-right font-medium text-emerald-300"
                      >
                        {data.right.label}
                      </th>
                      <th
                        scope="col"
                        className="py-2 pl-3 text-right font-medium"
                      >
                        Diff (A − B)
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                    {data.horizons.map((row) => (
                      <tr
                        key={row.horizon}
                        className="hover:bg-obsidian-850/60"
                      >
                        <th
                          scope="row"
                          className="py-2.5 pr-3 font-sans font-semibold text-slate-200"
                        >
                          {row.horizon}
                        </th>
                        <td
                          className={`px-3 py-2.5 text-right ${pctColorClass(row.a_return_pct)}`}
                        >
                          {formatPct(row.a_return_pct)}
                        </td>
                        <td
                          className={`px-3 py-2.5 text-right ${pctColorClass(row.b_return_pct)}`}
                        >
                          {formatPct(row.b_return_pct)}
                        </td>
                        <td
                          className={`py-2.5 pl-3 text-right font-semibold ${pctColorClass(row.diff_pct)}`}
                        >
                          {row.diff_pct !== null
                            ? `${row.diff_pct > 0 ? "+" : ""}${row.diff_pct.toFixed(2)}%`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Big-Move Stress / Rolling 60D Corr + Institutional Risk Scorecard */}
          {!isDualAxis && (
            <section className="grid gap-4 lg:grid-cols-2">
              <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <ShieldAlert
                      className="h-4 w-4 text-blue-400"
                      aria-hidden="true"
                    />
                    <h2 className="text-sm font-semibold text-white">
                      Big-Move Stress &amp; Co-Movement
                    </h2>
                  </div>
                  <div className="flex items-center gap-1 rounded-md border border-obsidian-800 bg-obsidian-950 p-0.5 text-[10px]">
                    <button
                      type="button"
                      onClick={() => setCorrMode("static")}
                      className={`rounded px-2 py-0.5 font-medium ${corrMode === "static" ? "bg-blue-600 text-white" : "text-slate-400"}`}
                    >
                      Static
                    </button>
                    <button
                      type="button"
                      onClick={() => setCorrMode("rolling")}
                      className={`rounded px-2 py-0.5 font-medium ${corrMode === "rolling" ? "bg-blue-600 text-white" : "text-slate-400"}`}
                    >
                      Rolling 60D
                    </button>
                  </div>
                </div>

                {corrMode === "rolling" ? (
                  <div className="h-44 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart
                        data={data.series}
                        margin={{ top: 6, right: 6, left: -16, bottom: 0 }}
                      >
                        <CartesianGrid
                          strokeDasharray="3 3"
                          stroke="#1e293b"
                          vertical={false}
                        />
                        <XAxis
                          dataKey="date"
                          tick={{ fill: "#64748b", fontSize: 10 }}
                          tickLine={false}
                          axisLine={false}
                          minTickGap={40}
                        />
                        <YAxis
                          domain={[-1, 1]}
                          tick={{ fill: "#64748b", fontSize: 10 }}
                          tickLine={false}
                          axisLine={false}
                        />
                        <ReferenceLine
                          y={0}
                          stroke="#475569"
                          strokeDasharray="3 3"
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0d121c",
                            borderColor: "#243147",
                            borderRadius: "0.75rem",
                            fontSize: "11px",
                          }}
                        />
                        <Line
                          type="monotone"
                          dataKey="rolling_corr_60d"
                          name="Rolling 60D Corr"
                          stroke="#38bdf8"
                          strokeWidth={2}
                          dot={false}
                          connectNulls
                          isAnimationActive={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <>
                    <div className="mb-3 flex items-center gap-3 font-mono text-xs text-slate-300 tabular-nums">
                      <span>
                        Pearson:{" "}
                        <strong className="text-white">
                          {data.correlation.pearson ?? "—"}
                        </strong>
                      </span>
                      <span>·</span>
                      <span>
                        Spearman:{" "}
                        <strong className="text-white">
                          {data.correlation.spearman ?? "—"}
                        </strong>
                      </span>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2">
                      {data.big_move_stress.on_a_biggest_up_days && (
                        <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3">
                          <div className="text-[11px] font-semibold text-emerald-300">
                            {data.left.label}&rsquo;s{" "}
                            {data.big_move_stress.on_a_biggest_up_days.count}{" "}
                            Biggest Up Days
                          </div>
                          <div className="mt-2 space-y-1 font-mono text-xs tabular-nums">
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                {data.left.label} avg
                              </span>
                              <span className="font-semibold text-emerald-400">
                                {formatPct(
                                  data.big_move_stress.on_a_biggest_up_days
                                    .avg_a_return_pct,
                                )}
                              </span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                {data.right.label} avg
                              </span>
                              <span
                                className={`font-semibold ${pctColorClass(data.big_move_stress.on_a_biggest_up_days.avg_b_return_pct)}`}
                              >
                                {formatPct(
                                  data.big_move_stress.on_a_biggest_up_days
                                    .avg_b_return_pct,
                                )}
                              </span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                Same direction
                              </span>
                              <span className="text-slate-200">
                                {
                                  data.big_move_stress.on_a_biggest_up_days
                                    .same_direction_pct
                                }
                                %
                              </span>
                            </div>
                          </div>
                        </div>
                      )}
                      {data.big_move_stress.on_a_biggest_down_days && (
                        <div className="rounded-xl border border-rose-500/25 bg-rose-500/5 p-3">
                          <div className="text-[11px] font-semibold text-rose-300">
                            {data.left.label}&rsquo;s{" "}
                            {data.big_move_stress.on_a_biggest_down_days.count}{" "}
                            Biggest Down Days
                          </div>
                          <div className="mt-2 space-y-1 font-mono text-xs tabular-nums">
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                {data.left.label} avg
                              </span>
                              <span className="font-semibold text-rose-400">
                                {formatPct(
                                  data.big_move_stress.on_a_biggest_down_days
                                    .avg_a_return_pct,
                                )}
                              </span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                {data.right.label} avg
                              </span>
                              <span
                                className={`font-semibold ${pctColorClass(data.big_move_stress.on_a_biggest_down_days.avg_b_return_pct)}`}
                              >
                                {formatPct(
                                  data.big_move_stress.on_a_biggest_down_days
                                    .avg_b_return_pct,
                                )}
                              </span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-slate-400">
                                Same direction
                              </span>
                              <span className="text-slate-200">
                                {
                                  data.big_move_stress.on_a_biggest_down_days
                                    .same_direction_pct
                                }
                                %
                              </span>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>

              {/* Institutional Risk & Attribution Scorecard */}
              <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h2
                    id="risk-table-title"
                    className="text-sm font-semibold text-white"
                  >
                    Institutional Risk &amp; Attribution ({data.window})
                  </h2>
                  {data.risk_free_rate_pct !== undefined && (
                    <span className="font-mono text-[10px] text-slate-400">
                      Rf {data.risk_free_rate_pct.toFixed(2)}% (2Y)
                    </span>
                  )}
                </div>
                <div
                  tabIndex={0}
                  role="region"
                  aria-labelledby="risk-table-title"
                  className="table-wrapper"
                >
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                        <th scope="col" className="py-1.5 pr-2 font-medium">
                          Metric
                        </th>
                        <th
                          scope="col"
                          className="px-2 py-1.5 text-right font-medium text-blue-300"
                        >
                          {data.left.label}
                        </th>
                        <th
                          scope="col"
                          className="py-1.5 pl-2 text-right font-medium text-emerald-300"
                        >
                          {data.right.label}
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                      <tr>
                        <th
                          scope="row"
                          className="py-1.5 pr-2 font-sans font-medium text-slate-300"
                        >
                          Annualized Return / Vol
                        </th>
                        <td className="px-2 py-1.5 text-right text-slate-200">
                          {formatPct(data.left.risk.annualized_return_pct, 1)} /{" "}
                          {data.left.risk.annualized_vol_pct?.toFixed(1) ?? "—"}
                          %
                        </td>
                        <td className="py-1.5 pl-2 text-right text-slate-200">
                          {formatPct(data.right.risk.annualized_return_pct, 1)}{" "}
                          /{" "}
                          {data.right.risk.annualized_vol_pct?.toFixed(1) ??
                            "—"}
                          %
                        </td>
                      </tr>
                      <tr>
                        <th
                          scope="row"
                          className="py-1.5 pr-2 font-sans font-medium text-slate-300"
                        >
                          Sharpe Ratio
                        </th>
                        <td className="px-2 py-1.5 text-right font-semibold text-white">
                          {data.left.risk.sharpe_ratio?.toFixed(2) ?? "—"}
                        </td>
                        <td className="py-1.5 pl-2 text-right font-semibold text-white">
                          {data.right.risk.sharpe_ratio?.toFixed(2) ?? "—"}
                        </td>
                      </tr>
                      <tr>
                        <th
                          scope="row"
                          className="py-1.5 pr-2 font-sans font-medium text-slate-300"
                        >
                          Beta / Annualized Alpha
                        </th>
                        <td className="px-2 py-1.5 text-right text-slate-200">
                          {data.left.risk.beta_vs_other?.toFixed(2) ?? "—"} /{" "}
                          {formatPct(data.left.risk.alpha_annualized_pct, 1)}
                        </td>
                        <td className="py-1.5 pl-2 text-right text-slate-200">
                          {data.right.risk.beta_vs_other?.toFixed(2) ?? "—"} /{" "}
                          {formatPct(data.right.risk.alpha_annualized_pct, 1)}
                        </td>
                      </tr>
                      <tr>
                        <th
                          scope="row"
                          className="py-1.5 pr-2 font-sans font-medium text-slate-300"
                        >
                          Up / Down Capture
                        </th>
                        <td className="px-2 py-1.5 text-right text-slate-200">
                          {data.left.risk.up_capture_pct ?? "—"}% /{" "}
                          {data.left.risk.down_capture_pct ?? "—"}%
                        </td>
                        <td className="py-1.5 pl-2 text-right text-slate-200">
                          {data.right.risk.up_capture_pct ?? "—"}% /{" "}
                          {data.right.risk.down_capture_pct ?? "—"}%
                        </td>
                      </tr>
                      <tr>
                        <th
                          scope="row"
                          className="py-1.5 pr-2 font-sans font-medium text-slate-300"
                        >
                          Max DD / Recovery
                        </th>
                        <td className="px-2 py-1.5 text-right text-rose-400">
                          {formatPct(data.left.risk.max_drawdown_pct, 1)}{" "}
                          <span className="text-slate-400">
                            (
                            {typeof data.left.risk
                              .max_drawdown_recovery_days === "number"
                              ? `${data.left.risk.max_drawdown_recovery_days}d`
                              : (data.left.risk.max_drawdown_recovery_days ??
                                "—")}
                            )
                          </span>
                        </td>
                        <td className="py-1.5 pl-2 text-right text-rose-400">
                          {formatPct(data.right.risk.max_drawdown_pct, 1)}{" "}
                          <span className="text-slate-400">
                            (
                            {typeof data.right.risk
                              .max_drawdown_recovery_days === "number"
                              ? `${data.right.risk.max_drawdown_recovery_days}d`
                              : (data.right.risk.max_drawdown_recovery_days ??
                                "—")}
                            )
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          )}

          {/* Collapsible 2-Column Leg A vs Leg B News & SEC Filings */}
          {data.side_context &&
            (data.side_context.left_news.length > 0 ||
              data.side_context.right_news.length > 0 ||
              data.side_context.left_filings.length > 0 ||
              data.side_context.right_filings.length > 0) && (
              <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4">
                <button
                  type="button"
                  onClick={() => setShowSideContext((v) => !v)}
                  className="flex w-full items-center justify-between text-left text-sm font-semibold text-white"
                >
                  <span>Leg A vs. Leg B Headlines &amp; SEC Filings</span>
                  {showSideContext ? (
                    <ChevronUp className="h-4 w-4 text-slate-400" />
                  ) : (
                    <ChevronDown className="h-4 w-4 text-slate-400" />
                  )}
                </button>
                {showSideContext && (
                  <div className="mt-3 grid gap-4 border-t border-obsidian-800 pt-3 sm:grid-cols-2">
                    {[
                      {
                        label: data.left.label,
                        news: data.side_context.left_news,
                        filings: data.side_context.left_filings,
                      },
                      {
                        label: data.right.label,
                        news: data.side_context.right_news,
                        filings: data.side_context.right_filings,
                      },
                    ].map((side) => (
                      <div key={side.label} className="space-y-2">
                        <div className="font-mono text-xs font-bold text-slate-200">
                          {side.label}
                        </div>
                        {side.filings.slice(0, 3).map((f, idx) => (
                          <a
                            key={`f-${idx}`}
                            href={f.link}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="flex items-center justify-between gap-2 rounded bg-obsidian-950 px-2.5 py-1.5 text-[11px] text-purple-200 hover:bg-obsidian-850"
                          >
                            <span className="truncate font-mono">
                              SEC {f.form} · {f.description}
                            </span>
                            <span className="shrink-0 text-slate-500">
                              {f.filing_date}
                            </span>
                          </a>
                        ))}
                        {side.news.slice(0, 4).map((n, idx) => (
                          <a
                            key={`n-${idx}`}
                            href={n.link}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="flex items-start justify-between gap-2 text-xs text-slate-300 hover:text-blue-300"
                          >
                            <span className="line-clamp-2">{n.title}</span>
                            <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 text-slate-500" />
                          </a>
                        ))}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

          {/* Ranked Constituent Breakdowns for Baskets */}
          {[data.left, data.right]
            .filter((leg) => leg.constituents.length > 0)
            .map((leg) => (
              <section
                key={leg.id}
                className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5"
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Layers
                      className="h-4 w-4 text-blue-400"
                      aria-hidden="true"
                    />
                    <h2 className="text-sm font-semibold text-white">
                      {leg.full_name} — Ranked Constituents ({data.window})
                    </h2>
                  </div>
                  <span className="text-[11px] text-slate-400">
                    {rebalance !== "drift"
                      ? rebalance+" rebalanced"
                      : "Buy-and-hold drift"}{" "}
                    · Tap ticker for Tearsheet
                  </span>
                </div>
                <div
                  tabIndex={0}
                  role="region"
                  aria-label={`${leg.full_name} ranked constituents`}
                  className="table-wrapper"
                >
                  <table className="w-full min-w-[520px] border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                        <th scope="col" className="py-2 pr-2 font-medium">
                          Ticker
                        </th>
                        <th scope="col" className="px-2 py-2 font-medium">
                          Name
                        </th>
                        <th
                          scope="col"
                          className="px-2 py-2 text-right font-medium"
                        >
                          Weight
                        </th>
                        <th
                          scope="col"
                          className="px-2 py-2 text-right font-medium"
                        >
                          Price
                        </th>
                        <th
                          scope="col"
                          className="px-2 py-2 text-right font-medium"
                        >
                          {data.window} Return
                        </th>
                        <th
                          scope="col"
                          className="py-2 pl-2 text-right font-medium"
                        >
                          Contribution
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                      {leg.constituents.map((c) => (
                        <tr key={c.symbol} className="hover:bg-obsidian-850/60">
                          <th scope="row" className="py-2.5 pr-2">
                            <button
                              type="button"
                              onClick={() => onOpenTearsheet(c.symbol)}
                              className="font-mono font-bold text-blue-400 hover:text-blue-300 hover:underline"
                            >
                              {c.symbol}
                            </button>
                          </th>
                          <td className="max-w-[160px] truncate px-2 py-2.5 font-sans text-slate-300">
                            {c.name}
                          </td>
                          <td className="px-2 py-2.5 text-right text-slate-400">
                            {c.weight_start_pct.toFixed(1)}%
                          </td>
                          <td className="px-2 py-2.5 text-right text-slate-200">
                            {formatPrice(c.price, c.currency_symbol)}
                          </td>
                          <td
                            className={`px-2 py-2.5 text-right font-semibold ${pctColorClass(c.window_return_pct)}`}
                          >
                            {formatPct(c.window_return_pct)}
                          </td>
                          <td
                            className={`py-2.5 pl-2 text-right ${pctColorClass(c.dollar_contribution)}`}
                          >
                            {c.dollar_contribution >= 0 ? "+" : "-"}$
                            {Math.abs(c.dollar_contribution).toFixed(0)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ))}
        </div>
      )}
    </div>
  );
};
