import React, { useEffect, useId, useState } from "react";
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
  Layers,
  Loader2,
  Play,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";
import { fetchCompare } from "../api";
import { formatPct, formatPrice, pctColorClass } from "../storage";
import type { CompareLeg, CompareResponse, SavedBasket, ThemeDefinition } from "../types";

interface CompareTabProps {
  leftTarget: string;
  rightTarget: string;
  themes: ThemeDefinition[];
  savedBaskets: SavedBasket[];
  onChangeTargets: (left: string, right: string) => void;
  onOpenTearsheet: (symbol: string) => void;
  onSaveBasket: (name: string, tickers: string[]) => void;
}

type ChartMode = "growth" | "return" | "spread" | "ratio";
type WindowOpt = "1M" | "3M" | "6M" | "1Y" | "3Y";

const WINDOWS: WindowOpt[] = ["1M", "3M", "6M", "1Y", "3Y"];
const CHART_MODES: Array<{ id: ChartMode; label: string }> = [
  { id: "growth", label: "$10k Growth" },
  { id: "return", label: "% Return" },
  { id: "spread", label: "Spread" },
  { id: "ratio", label: "Relative Ratio" },
];

export const CompareTab: React.FC<CompareTabProps> = ({
  leftTarget,
  rightTarget,
  themes,
  savedBaskets,
  onChangeTargets,
  onOpenTearsheet,
  onSaveBasket,
}) => {
  const leftId = useId();
  const rightId = useId();
  const [leftInput, setLeftInput] = useState(leftTarget);
  const [rightInput, setRightInput] = useState(rightTarget);
  const [activeSlot, setActiveSlot] = useState<"left" | "right">("left");
  const [windowOpt, setWindowOpt] = useState<WindowOpt>("1Y");
  const [chartMode, setChartMode] = useState<ChartMode>("growth");
  const [data, setData] = useState<CompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [basketNotice, setBasketNotice] = useState<string | null>(null);

  useEffect(() => {
    setLeftInput(leftTarget);
    setRightInput(rightTarget);
  }, [leftTarget, rightTarget]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchCompare(leftTarget, rightTarget, windowOpt)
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
  }, [leftTarget, rightTarget, windowOpt]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const l = leftInput.trim().toUpperCase();
    const r = rightInput.trim().toUpperCase();
    if (!l || !r) return;
    onChangeTargets(l, r);
  };

  const handleSwap = () => {
    const nextL = rightInput.trim().toUpperCase();
    const nextR = leftInput.trim().toUpperCase();
    setLeftInput(nextL);
    setRightInput(nextR);
    onChangeTargets(nextL, nextR);
  };

  const applyPreset = (spec: string) => {
    if (activeSlot === "left") {
      setLeftInput(spec);
      onChangeTargets(spec, rightInput.trim().toUpperCase() || rightTarget);
    } else {
      setRightInput(spec);
      onChangeTargets(leftInput.trim().toUpperCase() || leftTarget, spec);
    }
  };

  const handleSaveCurrentBasket = (leg: CompareLeg) => {
    if (leg.tickers.length < 2) return;
    onSaveBasket(leg.label, leg.tickers);
    setBasketNotice(`Saved "${leg.label}" to Watchlist.`);
    window.setTimeout(() => setBasketNotice(null), 2600);
  };

  return (
    <div className="space-y-5">
      {/* Control Bar */}
      <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid gap-2.5 sm:grid-cols-[1fr_auto_1fr_auto] sm:items-end">
            <div>
              <label htmlFor={leftId} className="mb-1 flex items-center justify-between text-xs font-medium text-slate-300">
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-blue-400" aria-hidden="true" />
                  Leg A (Ticker, THEME:*, or BASKET:…)
                </span>
                <button
                  type="button"
                  onClick={() => setActiveSlot("left")}
                  className={`text-[10px] ${activeSlot === "left" ? "font-semibold text-blue-400" : "text-slate-500"}`}
                >
                  {activeSlot === "left" ? "Preset target" : "Set preset target"}
                </button>
              </label>
              <input
                id={leftId}
                type="text"
                value={leftInput}
                onFocus={() => setActiveSlot("left")}
                onChange={(e) => setLeftInput(e.target.value)}
                placeholder="THEME:SAAS or AAPL or BASKET:AAPL,7203.T"
                className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
            </div>

            <button
              type="button"
              onClick={handleSwap}
              aria-label="Swap Leg A and Leg B"
              className="inline-flex h-10 w-full items-center justify-center rounded-lg border border-obsidian-700 bg-obsidian-850 px-3 text-slate-300 hover:border-slate-500 hover:text-white sm:w-10"
            >
              <ArrowLeftRight className="h-4 w-4" />
            </button>

            <div>
              <label htmlFor={rightId} className="mb-1 flex items-center justify-between text-xs font-medium text-slate-300">
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-emerald-400" aria-hidden="true" />
                  Leg B (Benchmark or Basket)
                </span>
                <button
                  type="button"
                  onClick={() => setActiveSlot("right")}
                  className={`text-[10px] ${activeSlot === "right" ? "font-semibold text-emerald-400" : "text-slate-500"}`}
                >
                  {activeSlot === "right" ? "Preset target" : "Set preset target"}
                </button>
              </label>
              <input
                id={rightId}
                type="text"
                value={rightInput}
                onFocus={() => setActiveSlot("right")}
                onChange={(e) => setRightInput(e.target.value)}
                placeholder="THEME:IAAS or SPY"
                className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3 font-mono text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              <span>Compare</span>
            </button>
          </div>

          {/* Theme Presets & Window Selector */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-medium text-slate-400">
                Fill {activeSlot === "left" ? "Leg A" : "Leg B"}:
              </span>
              {themes.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => applyPreset(t.id)}
                  className="rounded-md border border-obsidian-700 bg-obsidian-950 px-2 py-1 text-[11px] font-medium text-slate-200 hover:border-blue-500/70 hover:text-blue-300"
                >
                  {t.short_name}
                </button>
              ))}
              {savedBaskets.slice(0, 3).map((b) => (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => applyPreset(b.spec)}
                  className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[11px] font-medium text-amber-200 hover:border-amber-400"
                >
                  ★ {b.name}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
              {WINDOWS.map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowOpt(w)}
                  className={`rounded-md px-2.5 py-1 font-mono text-[11px] font-medium transition ${
                    windowOpt === w ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>
          </div>
        </form>
        {basketNotice && <p className="mt-2 text-xs text-emerald-400">{basketNotice}</p>}
      </section>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-950/20 p-4 text-sm text-rose-300">
          {error}
        </div>
      )}

      {loading && !data && (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-obsidian-800 bg-obsidian-900 py-16 text-slate-400">
          <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
          <p className="mt-2 text-xs">Aligning cross-exchange histories &amp; computing equal-weight baskets…</p>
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
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
              <span>{data.mixed_currency_disclosure}</span>
            </div>
          )}

          {/* Plain-English Verdict */}
          <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-blue-400" aria-hidden="true" />
                <h2 className="text-sm font-semibold text-white">
                  Plain-English Verdict ({data.left.label} vs. {data.right.label})
                </h2>
              </div>
              <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                {data.start_date} → {data.end_date} ({data.sessions} sessions)
              </span>
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-slate-200">{data.verdict}</p>

            {/* Quick $10k Ending Value Cards */}
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {[
                { leg: data.left, accent: "border-blue-500/40 bg-blue-500/5", dot: "bg-blue-400" },
                { leg: data.right, accent: "border-emerald-500/40 bg-emerald-500/5", dot: "bg-emerald-400" },
              ].map(({ leg, accent, dot }) => (
                <div key={leg.id} className={`rounded-xl border p-3.5 ${accent}`}>
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot}`} />
                      <span className="truncate font-mono text-sm font-bold text-white">{leg.label}</span>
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
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleSaveCurrentBasket(leg)}
                          className="inline-flex items-center gap-1 rounded border border-obsidian-700 bg-obsidian-900 px-2 py-0.5 text-[11px] text-slate-300 hover:border-amber-400 hover:text-amber-300"
                        >
                          <BookmarkPlus className="h-3 w-3" /> Save
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="mt-2 flex items-baseline justify-between gap-2 font-mono tabular-nums">
                    <div>
                      <div className="text-[10px] uppercase text-slate-400">$10,000 Buy &amp; Hold</div>
                      <div className="text-lg font-bold text-white">
                        ${leg.ending_value_10k.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-[10px] uppercase text-slate-400">{data.window} Return</div>
                      <div className={`text-base font-bold ${pctColorClass(leg.risk.total_return_pct)}`}>
                        {formatPct(leg.risk.total_return_pct)}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Recharts Interactive Chart Modes */}
          <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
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
              <div className="flex items-center gap-3 text-xs text-slate-300">
                <span className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-blue-400" />
                  {data.left.label}
                </span>
                {(chartMode === "growth" || chartMode === "return") && (
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-emerald-400" />
                    {data.right.label}
                  </span>
                )}
              </div>
            </div>

            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                {chartMode === "growth" || chartMode === "return" ? (
                  <LineChart data={data.series} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                    <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={36} />
                    <YAxis
                      domain={["auto", "auto"]}
                      tick={{ fill: "#64748b", fontSize: 10 }}
                      tickLine={false}
                      axisLine={false}
                      width={58}
                      tickFormatter={(v) => (chartMode === "growth" ? `$${Math.round(v).toLocaleString()}` : `${v}%`)}
                    />
                    <ReferenceLine
                      y={chartMode === "growth" ? 10000 : 0}
                      stroke="#334155"
                      strokeDasharray="4 4"
                    />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0d121c", borderColor: "#243147", borderRadius: "0.75rem", fontSize: "12px" }}
                      formatter={(val: number, name: string) => [
                        chartMode === "growth"
                          ? `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : formatPct(val),
                        name,
                      ]}
                    />
                    <Line
                      type="monotone"
                      dataKey={chartMode === "growth" ? "a_growth_10k" : "a_return_pct"}
                      name={data.left.label}
                      stroke="#3b82f6"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      type="monotone"
                      dataKey={chartMode === "growth" ? "b_growth_10k" : "b_return_pct"}
                      name={data.right.label}
                      stroke="#10b981"
                      strokeWidth={2.2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                ) : (
                  <AreaChart data={data.series} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
                    <defs>
                      <linearGradient id="spreadGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.3} />
                        <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                    <XAxis dataKey="date" tick={{ fill: "#64748b", fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={36} />
                    <YAxis
                      domain={["auto", "auto"]}
                      tick={{ fill: "#64748b", fontSize: 10 }}
                      tickLine={false}
                      axisLine={false}
                      width={56}
                      tickFormatter={(v) => (chartMode === "spread" ? `${v}%` : `${v}`)}
                    />
                    <ReferenceLine
                      y={chartMode === "spread" ? 0 : 100}
                      stroke="#475569"
                      strokeDasharray="4 4"
                    />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#0d121c", borderColor: "#243147", borderRadius: "0.75rem", fontSize: "12px" }}
                      formatter={(val: number) => [
                        chartMode === "spread" ? `${formatPct(val)} pts` : `${val.toFixed(2)} (100 base)`,
                        chartMode === "spread"
                          ? `${data.left.label} − ${data.right.label}`
                          : `${data.left.label} / ${data.right.label}`,
                      ]}
                    />
                    <Area
                      type="monotone"
                      dataKey={chartMode === "spread" ? "spread_pct" : "relative_ratio"}
                      stroke="#38bdf8"
                      strokeWidth={2}
                      fill="url(#spreadGrad)"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                )}
              </ResponsiveContainer>
            </div>
          </section>

          {/* Multi-Horizon Difference Table */}
          <section className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
            <h2 id="horizon-table-title" className="mb-3 text-sm font-semibold text-white">
              Multi-Horizon Performance &amp; Spread (1D – 3Y)
            </h2>
            <div tabIndex={0} role="region" aria-labelledby="horizon-table-title" className="table-wrapper">
              <table className="w-full min-w-[420px] border-collapse text-left text-xs">
                <caption className="sr-only">Multi-horizon return comparison between Leg A and Leg B</caption>
                <thead>
                  <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                    <th scope="col" className="py-2 pr-3 font-medium">Horizon</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-blue-300">{data.left.label}</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium text-emerald-300">{data.right.label}</th>
                    <th scope="col" className="py-2 pl-3 text-right font-medium">Diff (A − B)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                  {data.horizons.map((row) => (
                    <tr key={row.horizon} className="hover:bg-obsidian-850/60">
                      <th scope="row" className="py-2.5 pr-3 font-sans font-semibold text-slate-200">
                        {row.horizon}
                      </th>
                      <td className={`px-3 py-2.5 text-right ${pctColorClass(row.a_return_pct)}`}>
                        {formatPct(row.a_return_pct)}
                      </td>
                      <td className={`px-3 py-2.5 text-right ${pctColorClass(row.b_return_pct)}`}>
                        {formatPct(row.b_return_pct)}
                      </td>
                      <td className={`py-2.5 pl-3 text-right font-semibold ${pctColorClass(row.diff_pct)}`}>
                        {row.diff_pct !== null ? `${row.diff_pct > 0 ? "+" : ""}${row.diff_pct.toFixed(2)}%` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* Big-Move Stress + Risk / Max-Drawdown */}
          <section className="grid gap-4 lg:grid-cols-2">
            {/* Big-Move Stress */}
            <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
              <div className="mb-3 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-blue-400" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-white">Big-Move Stress &amp; Co-Movement</h2>
                </div>
                <div className="flex items-center gap-2 font-mono text-[11px] text-slate-400 tabular-nums">
                  <span>Pearson {data.correlation.pearson ?? "—"}</span>
                  <span>·</span>
                  <span>Spearman {data.correlation.spearman ?? "—"}</span>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {data.big_move_stress.on_a_biggest_up_days && (
                  <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3">
                    <div className="text-[11px] font-semibold text-emerald-300">
                      {data.left.label}&rsquo;s {data.big_move_stress.on_a_biggest_up_days.count} Biggest Up Days
                    </div>
                    <div className="mt-2 space-y-1 font-mono text-xs tabular-nums">
                      <div className="flex justify-between">
                        <span className="text-slate-400">{data.left.label} avg</span>
                        <span className="font-semibold text-emerald-400">
                          {formatPct(data.big_move_stress.on_a_biggest_up_days.avg_a_return_pct)}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">{data.right.label} avg</span>
                        <span className={`font-semibold ${pctColorClass(data.big_move_stress.on_a_biggest_up_days.avg_b_return_pct)}`}>
                          {formatPct(data.big_move_stress.on_a_biggest_up_days.avg_b_return_pct)}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Same direction</span>
                        <span className="text-slate-200">
                          {data.big_move_stress.on_a_biggest_up_days.same_direction_pct}%
                        </span>
                      </div>
                    </div>
                  </div>
                )}

                {data.big_move_stress.on_a_biggest_down_days && (
                  <div className="rounded-xl border border-rose-500/25 bg-rose-500/5 p-3">
                    <div className="text-[11px] font-semibold text-rose-300">
                      {data.left.label}&rsquo;s {data.big_move_stress.on_a_biggest_down_days.count} Biggest Down Days
                    </div>
                    <div className="mt-2 space-y-1 font-mono text-xs tabular-nums">
                      <div className="flex justify-between">
                        <span className="text-slate-400">{data.left.label} avg</span>
                        <span className="font-semibold text-rose-400">
                          {formatPct(data.big_move_stress.on_a_biggest_down_days.avg_a_return_pct)}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">{data.right.label} avg</span>
                        <span className={`font-semibold ${pctColorClass(data.big_move_stress.on_a_biggest_down_days.avg_b_return_pct)}`}>
                          {formatPct(data.big_move_stress.on_a_biggest_down_days.avg_b_return_pct)}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-slate-400">Same direction</span>
                        <span className="text-slate-200">
                          {data.big_move_stress.on_a_biggest_down_days.same_direction_pct}%
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Risk & Max-Drawdown */}
            <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
              <h2 id="risk-table-title" className="mb-3 text-sm font-semibold text-white">
                Risk &amp; Max-Drawdown ({data.window})
              </h2>
              <div tabIndex={0} role="region" aria-labelledby="risk-table-title" className="table-wrapper">
                <table className="w-full border-collapse text-left text-xs">
                  <caption className="sr-only">Risk and drawdown comparison</caption>
                  <thead>
                    <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                      <th scope="col" className="py-2 pr-2 font-medium">Metric</th>
                      <th scope="col" className="px-2 py-2 text-right font-medium text-blue-300">{data.left.label}</th>
                      <th scope="col" className="py-2 pl-2 text-right font-medium text-emerald-300">{data.right.label}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-obsidian-800/70 font-mono tabular-nums">
                    <tr>
                      <th scope="row" className="py-2 pr-2 font-sans font-medium text-slate-300">Annualized Vol</th>
                      <td className="px-2 py-2 text-right text-slate-200">
                        {data.left.risk.annualized_vol_pct !== null ? `${data.left.risk.annualized_vol_pct.toFixed(1)}%` : "—"}
                      </td>
                      <td className="py-2 pl-2 text-right text-slate-200">
                        {data.right.risk.annualized_vol_pct !== null ? `${data.right.risk.annualized_vol_pct.toFixed(1)}%` : "—"}
                      </td>
                    </tr>
                    <tr>
                      <th scope="row" className="py-2 pr-2 font-sans font-medium text-slate-300">Max Drawdown</th>
                      <td className="px-2 py-2 text-right text-rose-400">
                        {formatPct(data.left.risk.max_drawdown_pct, 1)}
                      </td>
                      <td className="py-2 pl-2 text-right text-rose-400">
                        {formatPct(data.right.risk.max_drawdown_pct, 1)}
                      </td>
                    </tr>
                    <tr>
                      <th scope="row" className="py-2 pr-2 font-sans font-medium text-slate-300">Return / Vol</th>
                      <td className="px-2 py-2 text-right text-slate-200">
                        {data.left.risk.return_vol_ratio !== null ? data.left.risk.return_vol_ratio.toFixed(2) : "—"}
                      </td>
                      <td className="py-2 pl-2 text-right text-slate-200">
                        {data.right.risk.return_vol_ratio !== null ? data.right.risk.return_vol_ratio.toFixed(2) : "—"}
                      </td>
                    </tr>
                    <tr>
                      <th scope="row" className="py-2 pr-2 font-sans font-medium text-slate-300">Best / Worst Day</th>
                      <td className="px-2 py-2 text-right text-slate-300">
                        {formatPct(data.left.risk.best_day_pct, 1)} / {formatPct(data.left.risk.worst_day_pct, 1)}
                      </td>
                      <td className="py-2 pl-2 text-right text-slate-300">
                        {formatPct(data.right.risk.best_day_pct, 1)} / {formatPct(data.right.risk.worst_day_pct, 1)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </section>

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
                    <Layers className="h-4 w-4 text-blue-400" aria-hidden="true" />
                    <h2 className="text-sm font-semibold text-white">
                      {leg.full_name} — Ranked Constituents ({data.window})
                    </h2>
                  </div>
                  <span className="text-[11px] text-slate-400">
                    Equal-weight buy-and-hold · Tap ticker for Tearsheet
                  </span>
                </div>
                <div tabIndex={0} role="region" aria-label={`${leg.full_name} ranked constituents`} className="table-wrapper">
                  <table className="w-full min-w-[480px] border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-obsidian-800 text-[11px] uppercase tracking-wider text-slate-400">
                        <th scope="col" className="py-2 pr-2 font-medium">Ticker</th>
                        <th scope="col" className="px-2 py-2 font-medium">Name</th>
                        <th scope="col" className="px-2 py-2 text-right font-medium">Price</th>
                        <th scope="col" className="px-2 py-2 text-right font-medium">1D</th>
                        <th scope="col" className="px-2 py-2 text-right font-medium">{data.window} Return</th>
                        <th scope="col" className="py-2 pl-2 text-right font-medium">$10k Contrib</th>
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
                          <td className="max-w-[180px] truncate px-2 py-2.5 font-sans text-slate-300">
                            {c.name}
                          </td>
                          <td className="px-2 py-2.5 text-right text-slate-200">
                            {formatPrice(c.price, c.currency_symbol)}
                          </td>
                          <td className={`px-2 py-2.5 text-right ${pctColorClass(c.change_1d_pct)}`}>
                            {formatPct(c.change_1d_pct)}
                          </td>
                          <td className={`px-2 py-2.5 text-right font-semibold ${pctColorClass(c.window_return_pct)}`}>
                            {formatPct(c.window_return_pct)}
                          </td>
                          <td className={`py-2.5 pl-2 text-right ${pctColorClass(c.dollar_contribution)}`}>
                            {c.dollar_contribution >= 0 ? "+" : "-"}${Math.abs(c.dollar_contribution).toFixed(0)}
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
