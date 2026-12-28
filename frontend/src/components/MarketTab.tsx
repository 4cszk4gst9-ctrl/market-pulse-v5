import React from "react";
import {
  Activity,
  ArrowRight,
  Calendar,
  Flame,
  Globe2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import type { PulseResponse } from "../types";
import { formatPct, formatPrice, pctColorClass } from "../storage";

interface MarketTabProps {
  pulse: PulseResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenTearsheet: (symbol: string) => void;
  onLaunchMatchup: (left: string, right: string) => void;
}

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

export const MarketTab: React.FC<MarketTabProps> = ({
  pulse,
  loading,
  refreshing,
  error,
  onRefresh,
  onOpenTearsheet,
  onLaunchMatchup,
}) => {
  if (loading && !pulse) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-3 lg:grid-cols-9">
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

  return (
    <div className="space-y-5">
      {/* 1. 9-Tile Macro Tape Strip */}
      <section aria-labelledby="macro-tape-heading">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 id="macro-tape-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Global Macro Tape
          </h2>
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

            const inner = (
              <>
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-[11px] font-semibold text-slate-200">{tile.label}</span>
                  <span className="font-mono text-[10px] text-slate-500">{tile.id === "2S10S" ? "bps" : tile.id}</span>
                </div>
                <div className="mt-1.5 font-mono text-sm font-semibold text-white tabular-nums">
                  {tile.display_value}
                </div>
                <div className={`mt-0.5 font-mono text-[11px] font-medium tabular-nums ${colorClass}`}>
                  {tile.display_change}
                </div>
              </>
            );

            return tile.clickable ? (
              <button
                key={tile.id}
                type="button"
                onClick={() => onOpenTearsheet(tile.symbol)}
                className="rounded-xl border border-obsidian-700/80 bg-obsidian-900 p-2.5 text-left transition hover:border-blue-500/60 hover:bg-obsidian-850 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                {inner}
              </button>
            ) : (
              <div
                key={tile.id}
                className="rounded-xl border border-obsidian-700/80 bg-obsidian-900 p-2.5 text-left"
              >
                {inner}
              </div>
            );
          })}
        </div>
      </section>

      {/* 2. Market in 30 Seconds + Market Mood Gauge + Upcoming Macro Catalysts */}
      <section className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5 lg:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-white">Market in 30 Seconds</h2>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full border border-obsidian-700 bg-obsidian-950 px-2.5 py-0.5 text-[11px] text-slate-300">
              <Sparkles className="h-3 w-3 text-blue-400" aria-hidden="true" />
              {pulse.market_in_30_seconds.mode === "gemini" ? "Gemini Grounded Brief" : "Live Grounded Brief"}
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
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Market Mood</h2>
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

          {/* Upcoming Macro Catalysts */}
          <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4">
            <div className="mb-2.5 flex items-center gap-2">
              <Calendar className="h-3.5 w-3.5 text-blue-400" aria-hidden="true" />
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Upcoming Macro Catalysts
              </h2>
            </div>
            <div className="space-y-2">
              {pulse.upcoming_catalysts.slice(0, 4).map((cat) => (
                <div
                  key={`${cat.category}-${cat.date}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-obsidian-800 bg-obsidian-950/60 px-2.5 py-1.5"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="rounded bg-blue-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-300">
                      {cat.category}
                    </span>
                    <span className="truncate text-xs font-medium text-slate-200">{cat.event}</span>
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

      {/* 3. 11 US GICS Sectors Heatmap */}
      <section aria-labelledby="sectors-heading" className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Flame className="h-4 w-4 text-blue-400" aria-hidden="true" />
            <h2 id="sectors-heading" className="text-sm font-semibold text-white">
              US GICS Sectors Heatmap (11 SPDR ETFs)
            </h2>
          </div>
          <span className="text-[11px] text-slate-400">Tap any sector for Tearsheet</span>
        </div>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
          {pulse.sectors.map((sec) => (
            <button
              key={sec.symbol}
              type="button"
              onClick={() => onOpenTearsheet(sec.symbol)}
              className={`rounded-xl border p-3 text-left transition focus:outline-none focus:ring-2 focus:ring-blue-500 ${heatBgClass(sec.change_pct)}`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-mono text-xs font-bold text-white">{sec.symbol}</span>
                <span className={`font-mono text-xs font-semibold tabular-nums ${pctColorClass(sec.change_pct)}`}>
                  {formatPct(sec.change_pct)}
                </span>
              </div>
              <div className="mt-1 truncate text-xs font-medium text-slate-200">{sec.short}</div>
              <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-400 tabular-nums">
                <span>{formatPrice(sec.price, sec.currency_symbol)}</span>
                <span>1M {formatPct(sec.return_1m, 1)}</span>
              </div>
            </button>
          ))}
        </div>
      </section>

      {/* 4. Global Markets Row + 1-Click Quick Research Matchups */}
      <section className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-obsidian-700/80 bg-obsidian-900 p-4 sm:p-5 lg:col-span-5">
          <div className="mb-3 flex items-center gap-2">
            <Globe2 className="h-4 w-4 text-blue-400" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-white">Global Markets</h2>
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            {pulse.global_markets.map((gm) => (
              <button
                key={gm.symbol}
                type="button"
                onClick={() => onOpenTearsheet(gm.symbol)}
                className="rounded-xl border border-obsidian-700 bg-obsidian-950/70 p-3 text-left transition hover:border-blue-500/60 hover:bg-obsidian-850 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-bold text-white">{gm.symbol}</span>
                  <span className="rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] text-slate-400">{gm.region}</span>
                </div>
                <div className="mt-1 text-xs font-medium text-slate-200">{gm.name}</div>
                <div className="mt-2 flex items-baseline justify-between font-mono tabular-nums">
                  <span className="text-xs text-slate-300">{formatPrice(gm.price, gm.currency_symbol)}</span>
                  <span className={`text-xs font-semibold ${pctColorClass(gm.change_pct)}`}>
                    {formatPct(gm.change_pct)}
                  </span>
                </div>
              </button>
            ))}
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
    </div>
  );
};
