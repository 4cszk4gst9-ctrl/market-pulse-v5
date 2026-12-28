import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Calendar,
  ExternalLink,
  Flame,
  Globe2,
  Landmark,
  Radio,
  RefreshCw,
  Sparkles,
  Star,
} from "lucide-react";
import { fetchWire } from "../api";
import type { MacroCatalyst, PulseResponse, WireResponse } from "../types";
import { formatPct, formatPrice, pctColorClass } from "../storage";

interface MarketTabProps {
  pulse: PulseResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  watchlistTickers: string[];
  watchlistCatalysts: MacroCatalyst[];
  onRefresh: () => void;
  onOpenTearsheet: (symbol: string) => void;
  onOpenMacroDrawer: () => void;
  onLaunchMatchup: (left: string, right: string) => void;
}

type HorizonKey = "1D" | "1W" | "1M";
type WireCategory = "all" | "fed" | "markets" | "sec" | "watchlist";

function heatBgClass(pct: number | null): string {
  if (pct === null) return "bg-obsidian-850 border-obsidian-700";
  if (pct >= 2.0) return "bg-emerald-500/25 border-emerald-500/50 hover:border-emerald-400";
  if (pct >= 0.75) return "bg-emerald-500/15 border-emerald-500/35 hover:border-emerald-400";
  if (pct > 0) return "bg-emerald-500/8 border-emerald-500/25 hover:border-emerald-400/70";
  if (pct <= -2.0) return "bg-rose-500/25 border-rose-500/50 hover:border-rose-400";
  if (pct <= -0.75) return "bg-rose-500/15 border-rose-500/35 hover:border-rose-400";
  if (pct < 0) return "bg-rose-500/8 border-rose-500/25 hover:border-rose-400/70";
  return "bg-obsidian-850 border-obsidian-700 hover:border-slate-500";
}

function moodBadgeClasses(tone: string): string {
  if (tone === "positive") return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  if (tone === "negative") return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  return "border-amber-500/40 bg-amber-500/15 text-amber-300";
}

function wireBadgeClasses(category: string): string {
  if (category === "fed") return "bg-amber-500/15 text-amber-300";
  if (category === "sec") return "bg-purple-500/15 text-purple-300";
  return "bg-blue-500/15 text-blue-300";
}

function pickHorizonPct(
  item: { change_pct: number | null; return_1w: number | null; return_1m: number | null },
  h: HorizonKey
): number | null {
  if (h === "1W") return item.return_1w;
  if (h === "1M") return item.return_1m;
  return item.change_pct;
}

export const MarketTab: React.FC<MarketTabProps> = ({
  pulse,
  loading,
  refreshing,
  error,
  watchlistTickers,
  watchlistCatalysts,
  onRefresh,
  onOpenTearsheet,
  onOpenMacroDrawer,
  onLaunchMatchup,
}) => {
  const [sectorHorizon, setSectorHorizon] = useState<HorizonKey>("1D");
  const [globalHorizon, setGlobalHorizon] = useState<HorizonKey>("1D");
  const [wireCategory, setWireCategory] = useState<WireCategory>("all");
  const [wire, setWire] = useState<WireResponse | null>(null);
  const [wireLoading, setWireLoading] = useState(false);

  const loadWire = async (cat: WireCategory, force = false) => {
    setWireLoading(true);
    try {
      const res = await fetchWire(cat, watchlistTickers, 30, force);
      setWire(res);
    } catch {
      // degrade quietly
    } finally {
      setWireLoading(false);
    }
  };

  useEffect(() => {
    void loadWire(wireCategory, false);
  }, [wireCategory, watchlistTickers.join(",")]);

  const mergedCatalysts = useMemo(() => {
    const base = pulse?.upcoming_catalysts ?? [];
    const combined = [...base, ...watchlistCatalysts];
    combined.sort((a, b) => a.date.localeCompare(b.date));
    return combined.slice(0, 6);
  }, [pulse?.upcoming_catalysts, watchlistCatalysts]);

  if (loading && !pulse) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-3 gap-2 lg:grid-cols-9">
          {Array.from({ length: 9 }).map((_, idx) => (
            <div key={idx} className="h-20 animate-pulse rounded-xl border border-obsidian-800 bg-obsidian-900" />
          ))}
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="h-52 animate-pulse rounded-2xl border border-obsidian-800 bg-obsidian-900 lg:col-span-2" />
          <div className="h-52 animate-pulse rounded-2xl border border-obsidian-800 bg-obsidian-900" />
        </div>
      </div>
    );
  }

  if (error && !pulse) {
    return (
      <div className="rounded-2xl border border-rose-500/30 bg-rose-950/20 p-6 text-center">
        <p className="text-sm font-medium text-rose-300">{error}</p>
        <button
          type="button"
          onClick={onRefresh}
          className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white hover:bg-blue-500"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Retry Live Feed
        </button>
      </div>
    );
  }

  if (!pulse) return null;

  const updatedLabel = pulse.generated_at
    ? new Date(pulse.generated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : "—";

  const breadth = pulse.regime_indicators?.breadth_rsp_spy;
  const credit = pulse.regime_indicators?.credit_hyg_lqd;

  return (
    <div className="space-y-5">
      {/* 1. 9-Tile Macro Tape Strip + Breadth/Credit Regime Pills */}
      <section aria-labelledby="macro-tape-heading">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 id="macro-tape-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Global Macro Tape
            </h2>
            <button
              type="button"
              onClick={onOpenMacroDrawer}
              className="inline-flex items-center gap-1 rounded-md border border-blue-500/35 bg-blue-500/10 px-2 py-0.5 text-[11px] font-medium text-blue-300 hover:bg-blue-500/20"
            >
              <Landmark className="h-3 w-3" aria-hidden="true" />
              <span>Fed &amp; Curve</span>
            </button>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <span className="tabular-nums">Updated {updatedLabel}</span>
            {pulse.cache_status === "stale_while_revalidate" && (
              <span className="rounded bg-blue-500/15 px-1.5 py-0.5 text-[10px] text-blue-300">Refreshing…</span>
            )}
            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing}
              className="inline-flex items-center gap-1 rounded-md border border-obsidian-700 bg-obsidian-900 px-2 py-1 text-[11px] text-slate-300 hover:border-slate-500 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-2 lg:grid-cols-9">
          {pulse.macro_tape.map((tile) => {
            const deltaVal = tile.change_pct ?? tile.change;
            const isVix = tile.id === "^VIX";
            const colorClass = isVix
              ? deltaVal !== null && deltaVal > 0
                ? "text-rose-400"
                : deltaVal !== null && deltaVal < 0
                ? "text-emerald-400"
                : "text-slate-400"
              : pctColorClass(deltaVal);

            const isMacroTrigger = tile.action === "macro_drawer" || tile.id === "US10Y" || tile.id === "2S10S";

            return (
              <button
                key={tile.id}
                type="button"
                onClick={() => (isMacroTrigger ? onOpenMacroDrawer() : onOpenTearsheet(tile.symbol))}
                className="rounded-xl border border-obsidian-700/80 bg-obsidian-900 p-2.5 text-left transition hover:border-blue-500/60 hover:bg-obsidian-850 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-[11px] font-semibold text-slate-200">{tile.label}</span>
                  <span className="font-mono text-[10px] text-slate-500">
                    {isMacroTrigger ? "FED" : tile.id}
                  </span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-white tabular-nums">
                  {tile.display_value}
                </div>
                <div className="mt-0.5 flex items-center justify-between gap-1">
                  <span className={`font-mono text-[11px] font-medium tabular-nums ${colorClass}`}>
                    {tile.display_change}
                  </span>
                  {tile.sub_label && (
                    <span className="truncate font-mono text-[9px] text-slate-400 tabular-nums">
                      {tile.sub_label}
                    </span>
                  )}
                </div>
              </button>
            );
          })}
        </div>

        {/* Compact Breadth (RSP/SPY) & Credit (HYG/LQD) Regime Pills */}
        {(breadth || credit) && (
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            {breadth && (
              <button
                type="button"
                onClick={() => onLaunchMatchup("RSP", "SPY")}
                className="inline-flex items-center gap-2 rounded-lg border border-obsidian-700 bg-obsidian-900 px-3 py-1.5 text-xs transition hover:border-blue-500/60"
              >
                <span className="text-slate-400">Breadth RSP/SPY</span>
                <span className={`font-mono font-semibold tabular-nums ${pctColorClass(breadth.spread_1d_pct)}`}>
                  {formatPct(breadth.spread_1d_pct)}
                </span>
                <span className="rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                  {breadth.status}
                </span>
              </button>
            )}
            {credit && (
              <button
                type="button"
                onClick={() => onLaunchMatchup("HYG", "LQD")}
                className="inline-flex items-center gap-2 rounded-lg border border-obsidian-700 bg-obsidian-900 px-3 py-1.5 text-xs transition hover:border-blue-500/60"
              >
                <span className="text-slate-400">Credit HYG/LQD</span>
                <span className={`font-mono font-semibold tabular-nums ${pctColorClass(credit.spread_1d_pct)}`}>
                  {formatPct(credit.spread_1d_pct)}
                </span>
                <span className="rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                  {credit.status}
                </span>
              </button>
            )}
          </div>
        )}
      </section>

      {/* 2. Market in 30 Seconds + Market Mood Gauge (with 5D delta) + Upcoming Macro & Watchlist Catalysts */}
      <section className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5 lg:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-white">Market in 30 Seconds</h2>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full border border-obsidian-700 bg-obsidian-950 px-2.5 py-0.5 text-[11px] text-slate-300">
              <Sparkles className="h-3 w-3 text-blue-400" aria-hidden="true" />
              {pulse.market_in_30_seconds.mode === "gemini" ? "Gemini Grounded Brief" : "Market summary"}
            </span>
          </div>

          <ul className="space-y-2.5 text-sm leading-relaxed text-slate-200">
            {pulse.market_in_30_seconds.bullets.map((bullet, idx) => (
              <li key={idx} className="flex items-start gap-2.5">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-400" aria-hidden="true" />
                <span>{bullet}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:col-span-5 lg:grid-cols-1">
          {/* Market Mood Gauge */}
          <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4">
            <details className="text-xs text-slate-400 mb-2"><summary>How the score works</summary>Starts at 50. Average ETF move of ±0.45% adds or subtracts 20. VIX below 17 adds 10, at least 24 subtracts 15. A VIX drop of 4% adds 5, a rise of 5% subtracts 10. Sector breadth at or above 70% adds 15, at or below 30% subtracts 15. Range 5–95.</details>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Market Mood · {pulse.market_mood.score}/100</h2>
                {pulse.market_mood.delta_5d !== null && pulse.market_mood.delta_5d !== undefined && (
                  <span
                    className={`font-mono text-[11px] font-semibold tabular-nums ${
                      pulse.market_mood.delta_5d > 0
                        ? "text-emerald-400"
                        : pulse.market_mood.delta_5d < 0
                        ? "text-rose-400"
                        : "text-slate-400"
                    }`}
                  >
                    {pulse.market_mood.delta_5d > 0 ? "▲" : pulse.market_mood.delta_5d < 0 ? "▼" : "•"}{" "}
                    {pulse.market_mood.delta_5d > 0 ? "+" : ""}
                    {pulse.market_mood.delta_5d} vs 5D
                  </span>
                )}
              </div>
              <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${moodBadgeClasses(pulse.market_mood.tone)}`}>
                {pulse.market_mood.label}
              </span>
            </div>
            <div className="mt-3">
              <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-gradient-to-r from-rose-500/70 via-amber-400/70 to-emerald-500/70">
                <div
                  className="absolute top-1/2 h-4 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full border border-obsidian-950 bg-white shadow"
                  style={{ left: `${pulse.market_mood.score}%` }}
                  aria-label={`Market mood score ${pulse.market_mood.score} out of 100`}
                />
              </div>
              <div className="mt-1.5 flex justify-between text-[10px] font-medium uppercase tracking-wide text-slate-500">
                <span>Risk-Off</span>
                <span>Neutral</span>
                <span>Risk-On</span>
              </div>
            </div>
            {pulse.market_mood.drivers.length > 0 && (
              <p className="mt-2.5 text-xs text-slate-400">{pulse.market_mood.drivers.join(" · ")}</p>
            )}
          </div>

          {/* Upcoming Macro & Watchlist Catalysts */}
          <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4">
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Calendar className="h-3.5 w-3.5 text-blue-400" aria-hidden="true" />
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Upcoming Catalysts
                </h2>
              </div>
              {watchlistCatalysts.length > 0 && (
                <span className="inline-flex items-center gap-1 text-[10px] text-amber-300">
                  <Star className="h-2.5 w-2.5 fill-amber-400" /> Watchlist earnings
                </span>
              )}
            </div>
            <div className="space-y-2">
              {mergedCatalysts.map((cat) => (
                <div
                  key={`${cat.category}-${cat.event}-${cat.date}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-800 bg-obsidian-950/60 px-2.5 py-1.5"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                        cat.watchlist
                          ? "bg-amber-500/15 text-amber-300"
                          : "bg-blue-500/15 text-blue-300"
                      }`}
                    >
                      {cat.watchlist ? "★ EARN" : cat.category}
                    </span>
                    {cat.symbol ? (
                      <button
                        type="button"
                        onClick={() => onOpenTearsheet(cat.symbol!)}
                        className="truncate text-xs font-medium text-slate-200 hover:text-blue-300"
                      >
                        {cat.event}
                      </button>
                    ) : (
                      <span className="truncate text-xs font-medium text-slate-200">{cat.event}</span>
                    )}
                  </div>
                  <div className="shrink-0 text-right font-mono text-[11px] tabular-nums">
                    <span className="text-slate-300">{cat.date}</span>
                    <span className="ml-1.5 text-slate-500">
                      {cat.days_until === 0 ? "Today" : `T-${cat.days_until}d`}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* 3. 11 US GICS Sectors Heatmap with 1D | 1W | 1M Toggle */}
      <section aria-labelledby="sectors-heading" className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Flame className="h-4 w-4 text-blue-400" aria-hidden="true" />
            <h2 id="sectors-heading" className="text-sm font-semibold text-white">
              US GICS Sectors Heatmap (11 SPDR ETFs)
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <div role="group" aria-label="Sector heatmap horizon" className="flex items-center gap-0.5 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
              {(["1D", "1W", "1M"] as HorizonKey[]).map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setSectorHorizon(h)}
                  className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-medium transition ${
                    sectorHorizon === h ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {h}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
          {pulse.sectors.map((sec) => {
            const activePct = pickHorizonPct(sec, sectorHorizon);
            return (
              <button
                key={sec.symbol}
                type="button"
                onClick={() => onOpenTearsheet(sec.symbol)}
                className={`rounded-xl border p-3 text-left transition focus:outline-none focus:ring-2 focus:ring-blue-500 ${heatBgClass(activePct)}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono text-xs font-bold text-white">{sec.symbol}</span>
                  <span className={`font-mono text-xs font-semibold tabular-nums ${pctColorClass(activePct)}`}>
                    {formatPct(activePct)}
                  </span>
                </div>
                <div className="mt-1 truncate text-xs font-medium text-slate-200">{sec.short}</div>
                <div className="text-xs text-slate-400">vs SPY {sec.relative_spy?.[sectorHorizon] == null?"—":sec.relative_spy[sectorHorizon]+" pp"}</div>
                <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-400 tabular-nums">
                  <span>{formatPrice(sec.price, sec.currency_symbol)}</span>
                  <span>{sectorHorizon === "1D" ? `1M ${formatPct(sec.return_1m, 1)}` : `1D ${formatPct(sec.change_pct, 1)}`}</span>
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* 4. Global Markets Row (with 1D | 1W | 1M Toggle) + Quick Research Matchups */}
      <section className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5 lg:col-span-5">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Globe2 className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-white">Global Markets</h2>
            </div>
            <div role="group" aria-label="Global markets horizon" className="flex items-center gap-0.5 rounded-lg border border-obsidian-800 bg-obsidian-950 p-0.5">
              {(["1D", "1W", "1M"] as HorizonKey[]).map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setGlobalHorizon(h)}
                  className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-medium transition ${
                    globalHorizon === h ? "bg-blue-600 text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {h}
                </button>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            {pulse.global_markets.map((gm) => {
              const activePct = pickHorizonPct(gm, globalHorizon);
              return (
                <button
                  key={gm.symbol}
                  type="button"
                  onClick={() => onOpenTearsheet(gm.symbol)}
                  className={`rounded-xl border p-3 text-left transition focus:outline-none focus:ring-2 focus:ring-blue-500 ${heatBgClass(activePct)}`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-white">{gm.symbol}</span>
                    <span className="rounded bg-obsidian-900/80 px-1.5 py-0.5 text-[10px] text-slate-300">{gm.region}</span>
                  </div>
                  <div className="mt-1 text-xs font-medium text-slate-200">{gm.name}</div>
                  <div className="text-xs text-slate-400">vs SPY {gm.relative_spy?.[globalHorizon] == null?"—":gm.relative_spy[globalHorizon]+" pp"}</div>
                  <div className="mt-2 flex items-baseline justify-between font-mono tabular-nums">
                    <span className="text-xs text-slate-300">{formatPrice(gm.price, gm.currency_symbol)}</span>
                    <span className={`text-xs font-semibold ${pctColorClass(activePct)}`}>
                      {formatPct(activePct)}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5 lg:col-span-7">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">Quick Research Matchups</h2>
            <span className="text-[11px] text-slate-400">1-click equal-weight compare</span>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {pulse.quick_matchups.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => onLaunchMatchup(m.left, m.right)}
                className="group flex items-center justify-between gap-3 rounded-xl border border-obsidian-700 bg-obsidian-950/70 px-3.5 py-3 text-left transition hover:border-blue-500/70 hover:bg-obsidian-850 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-white group-hover:text-blue-300">{m.label}</div>
                  <div className="mt-0.5 truncate text-xs text-slate-400">{m.tagline}</div>
                </div>
                <ArrowRight className="h-4 w-4 shrink-0 text-slate-500 transition group-hover:translate-x-0.5 group-hover:text-blue-400" aria-hidden="true" />
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* 5. Live Market & SEC Wire */}
      <section aria-labelledby="live-wire-heading" className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Radio className="h-4 w-4 text-emerald-400" aria-hidden="true" />
            <h2 id="live-wire-heading" className="text-sm font-semibold text-white">
              Live Market &amp; SEC Wire
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "all", label: "All" },
                { id: "fed", label: "Fed & Macro" },
                { id: "markets", label: "Markets" },
                { id: "sec", label: "SEC Filings" },
                { id: "watchlist", label: "Watchlist" },
              ] as Array<{ id: WireCategory; label: string }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setWireCategory(tab.id)}
                className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                  wireCategory === tab.id
                    ? "bg-blue-600 text-white"
                    : "border border-obsidian-700 bg-obsidian-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => void loadWire(wireCategory, true)}
              disabled={wireLoading}
              aria-label="Refresh wire"
              className="rounded-md border border-obsidian-700 bg-obsidian-950 p-1.5 text-slate-400 hover:text-white"
            >
              <RefreshCw className={`h-3 w-3 ${wireLoading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        {wireCategory === "sec" && wire && !wire.edgar_configured && (
          <div className="mb-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            SEC EDGAR filings require <code className="font-mono">SEC_IDENTITY</code> configured on the server.
          </div>
        )}

        {wireCategory === "watchlist" && watchlistTickers.length === 0 ? (
          <p className="text-xs text-slate-400">
            Star tickers to your Watchlist to filter personalized news and SEC filings here.
          </p>
        ) : !wire || wire.items.length === 0 ? (
          <p className="text-xs text-slate-500">
            {wireLoading ? "Loading live wire…" : "No recent items in this category."}
          </p>
        ) : (
          <ul className="divide-y divide-obsidian-800/80">
            {wire.items.slice(0, 14).map((item) => (
              <li key={item.id} className="flex flex-col gap-1.5 py-2.5 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${wireBadgeClasses(item.category)}`}>
                      {item.form ? `SEC ${item.form}` : item.category}
                    </span>
                    {item.tickers.map((t) => (
                      <button
                        key={t}
                        type="button"
                        onClick={() => onOpenTearsheet(t)}
                        className="rounded border border-obsidian-700 bg-obsidian-950 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-300 hover:border-blue-500"
                      >
                        {t}
                      </button>
                    ))}
                    <span className="text-[11px] text-slate-500">
                      {item.publisher}
                      {item.published_at ? ` · ${item.published_at.slice(0, 10)}` : ""}
                    </span>
                  </div>
                  <a
                    href={item.link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-1 inline-flex items-start gap-1.5 text-xs font-medium text-slate-200 hover:text-blue-300"
                  >
                    <span>{item.title}</span>
                    <ExternalLink className="mt-0.5 h-3 w-3 shrink-0 text-slate-500" aria-hidden="true" />
                  </a>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
};
