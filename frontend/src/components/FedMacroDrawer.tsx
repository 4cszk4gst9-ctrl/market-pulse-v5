import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowLeftRight,
  Info,
  Landmark,
  Loader2,
  RefreshCw,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { fetchMacro } from "../api";
import type { MacroSnapshotResponse } from "../types";

interface FedMacroDrawerProps {
  open: boolean;
  onClose: () => void;
  onCompareFred: (fredSpec: string) => void;
}

function shapeBadgeClass(shape: string): string {
  if (shape === "Inverted") return "border-rose-500/40 bg-rose-500/15 text-rose-300";
  if (shape === "Flat") return "border-amber-500/40 bg-amber-500/15 text-amber-300";
  if (shape === "Normal") return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
  return "border-obsidian-700 bg-obsidian-900 text-slate-400";
}

function formatMacroVal(val: number | null, unit: string): string {
  if (val === null || Number.isNaN(val)) return "—";
  if (unit === "$T") return `$${val.toFixed(2)}T`;
  if (unit === "K") return `${val >= 0 ? "+" : ""}${val.toFixed(0)}K`;
  if (unit === "%") return `${val.toFixed(2)}%`;
  return val.toFixed(2);
}

export const FedMacroDrawer: React.FC<FedMacroDrawerProps> = ({
  open,
  onClose,
  onCompareFred,
}) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<MacroSnapshotResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [open]);

  // Light-dismiss fallback for browsers without native closedby="any"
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

  const loadMacro = async (force = false) => {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await fetchMacro(force);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load macro monitor");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    if (open && !data && !loading) {
      void loadMacro(false);
    }
  }, [open]);

  const curveRows = useMemo(() => {
    if (!data?.yield_curve) return [];
    const yc = data.yield_curve;
    return yc.tenors.map((tenor, idx) => ({
      tenor,
      current: yc.current[idx],
      oneMonthAgo: yc.one_month_ago[idx],
      oneYearAgo: yc.one_year_ago[idx],
    }));
  }, [data]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      className="tearsheet-dialog"
      {...({ closedby: "any" } as Record<string, string>)}
      onClose={() => {
        if (dialogRef.current) dialogRef.current.returnValue = "";
        if (open) onClose();
      }}
    >
      <div className="flex h-full flex-col border-l border-obsidian-700 bg-obsidian-950 text-slate-100 shadow-2xl">
        {/* Sticky Drawer Header */}
        <div className="safe-top flex items-start justify-between gap-3 border-b border-obsidian-800 bg-obsidian-900/95 px-4 py-3.5 sm:px-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Landmark className="h-4 w-4 text-blue-400" aria-hidden="true" />
              <h1 id={titleId} className="text-base font-bold text-white">
                Fed &amp; Yield Curve Macro Monitor
              </h1>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-400">
              U.S. Treasury Par Curve · Federal Reserve Dual Mandate &amp; Liquidity
              {data?.as_of ? ` · as of ${data.as_of}` : ""}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => void loadMacro(true)}
              disabled={refreshing}
              aria-label="Refresh macro data"
              className="inline-flex h-9 items-center gap-1 rounded-lg border border-obsidian-700 bg-obsidian-850 px-2.5 text-xs text-slate-300 hover:border-slate-500 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              autoFocus
              onClick={() => dialogRef.current?.close()}
              aria-label="Close macro monitor"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-obsidian-700 bg-obsidian-850 text-slate-300 hover:border-slate-500 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="safe-bottom flex-1 overflow-y-auto px-4 py-4 sm:px-5">
          {loading && !data && (
            <div className="flex flex-col items-center justify-center py-16 text-slate-400">
              <Loader2 className="h-6 w-6 animate-spin text-blue-400" />
              <p className="mt-2 text-xs">Loading U.S. Treasury curve, Fiscal Data &amp; Fed metrics…</p>
            </div>
          )}

          {error && !data && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-4 text-xs text-rose-300">
              {error}
            </div>
          )}

          {data && (
            <div className="space-y-5">
              {/* Degraded / Unconfigured FRED Notice */}
              {!data.fred_configured && data.degraded_reason && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
                  <span>{data.degraded_reason}</span>
                </div>
              )}

              {/* 1. Interactive U.S. Treasury Par Yield Curve (1M - 30Y) */}
              <section className="rounded-2xl border border-obsidian-800 bg-obsidian-900 p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-white">U.S. Treasury Par Yield Curve</h2>
                    <p className="text-[11px] text-slate-400">
                      1M–30Y Constant Maturity · Source: {data.yield_curve.source}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${shapeBadgeClass(data.yield_curve.shape)}`}>
                      {data.yield_curve.shape}
                    </span>
                    {data.yield_curve.spread_2s10s_bps !== null && (
                      <span className="rounded bg-obsidian-950 px-2 py-0.5 font-mono text-xs font-semibold text-slate-200 tabular-nums">
                        2s10s {data.yield_curve.spread_2s10s_bps > 0 ? "+" : ""}
                        {data.yield_curve.spread_2s10s_bps.toFixed(1)} bps
                      </span>
                    )}
                  </div>
                </div>

                <div className="h-60 w-full">
                  {curveRows.some((r) => r.current !== null) ? (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={curveRows} margin={{ top: 8, right: 8, left: -14, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                        <XAxis dataKey="tenor" tick={{ fill: "#94a3b8", fontSize: 11 }} tickLine={false} axisLine={false} />
                        <YAxis
                          domain={["auto", "auto"]}
                          tick={{ fill: "#64748b", fontSize: 10 }}
                          tickLine={false}
                          axisLine={false}
                          tickFormatter={(v) => `${v}%`}
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: "#0d121c",
                            borderColor: "#243147",
                            borderRadius: "0.75rem",
                            fontSize: "12px",
                          }}
                          formatter={(val: number, name: string) => [`${val.toFixed(2)}%`, name]}
                        />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        <Line
                          type="monotone"
                          dataKey="current"
                          name={`Current (${data.yield_curve.as_of ?? "—"})`}
                          stroke="#3b82f6"
                          strokeWidth={2.5}
                          dot={{ r: 2.5, fill: "#3b82f6" }}
                          connectNulls
                          isAnimationActive={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="oneMonthAgo"
                          name={`1M Ago (${data.yield_curve.one_month_ago_date ?? "—"})`}
                          stroke="#10b981"
                          strokeWidth={1.8}
                          strokeDasharray="4 4"
                          dot={false}
                          connectNulls
                          isAnimationActive={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="oneYearAgo"
                          name={`1Y Ago (${data.yield_curve.one_year_ago_date ?? "—"})`}
                          stroke="#64748b"
                          strokeWidth={1.5}
                          dot={false}
                          connectNulls
                          isAnimationActive={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  ) : (
                    <div className="flex h-full items-center justify-center text-xs text-slate-500">
                      Treasury yield curve temporarily unavailable
                    </div>
                  )}
                </div>
              </section>

              {/* 2. Fed Dual-Mandate, Liquidity & U.S. Public Debt Scorecard */}
              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Dual-Mandate, Credit &amp; Liquidity Scorecard
                  </h2>
                  <span className="text-[11px] text-slate-500">1-click Dual-Axis Compare vs SPY</span>
                </div>

                <div className="grid gap-2.5 sm:grid-cols-2">
                  {/* U.S. National Public Debt (Zero-Key Fiscal Data) */}
                  <div className="flex flex-col justify-between rounded-xl border border-obsidian-800 bg-obsidian-900 p-3.5">
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-white">U.S. Public Debt</span>
                        <span className="rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                          Fiscal Data
                        </span>
                      </div>
                      <div className="mt-1.5 flex items-baseline gap-2 font-mono tabular-nums">
                        <span className="text-lg font-bold text-white">
                          {data.fiscal_snapshot.total_public_debt_trillions !== null
                            ? `$${data.fiscal_snapshot.total_public_debt_trillions.toFixed(2)}T`
                            : "—"}
                        </span>
                        {data.fiscal_snapshot.delta_billions !== null && (
                          <span className="text-[11px] text-slate-400">
                            {data.fiscal_snapshot.delta_billions >= 0 ? "+" : ""}
                            ${data.fiscal_snapshot.delta_billions.toFixed(1)}B d/d
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="mt-2 flex items-center justify-between text-[10px] text-slate-500">
                      <span>as of {data.fiscal_snapshot.record_date ?? "—"}</span>
                      <span>Zero-Key Official API</span>
                    </div>
                  </div>

                  {/* FRED / Treasury Scorecard Tiles */}
                  {data.scorecard.map((tile) => (
                    <div
                      key={`${tile.alias}-${tile.source}`}
                      className="flex flex-col justify-between rounded-xl border border-obsidian-800 bg-obsidian-900 p-3.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-white">{tile.short_name}</div>
                          <div className="text-[10px] text-slate-500">{tile.category}</div>
                        </div>
                        <span className="rounded bg-obsidian-950 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          {tile.series_id}
                        </span>
                      </div>

                      <div className="mt-2 flex items-center justify-between gap-2">
                        <div className="font-mono tabular-nums">
                          <div className="text-lg font-bold text-white">
                            {formatMacroVal(tile.latest, tile.unit)}
                          </div>
                          <div className="flex items-center gap-1 text-[11px] text-slate-400">
                            {tile.trend === "up" && <TrendingUp className="h-3 w-3 text-emerald-400" />}
                            {tile.trend === "down" && <TrendingDown className="h-3 w-3 text-rose-400" />}
                            <span>
                              {tile.delta !== null
                                ? `${tile.delta > 0 ? "+" : ""}${tile.delta.toFixed(2)} vs prior`
                                : tile.status === "unconfigured"
                                ? "Needs FRED_API_KEY"
                                : "—"}
                            </span>
                          </div>
                        </div>

                        {tile.sparkline.length >= 2 && (
                          <div className="h-10 w-24 shrink-0">
                            <ResponsiveContainer width="100%" height="100%">
                              <LineChart data={tile.sparkline}>
                                <Line
                                  type="monotone"
                                  dataKey="value"
                                  stroke="#38bdf8"
                                  strokeWidth={1.6}
                                  dot={false}
                                  isAnimationActive={false}
                                />
                              </LineChart>
                            </ResponsiveContainer>
                          </div>
                        )}
                      </div>

                      <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-obsidian-800/80 pt-2">
                        <span className="font-mono text-[10px] text-slate-500">
                          {tile.as_of ? `as of ${tile.as_of}` : tile.source}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            dialogRef.current?.close();
                            onCompareFred(tile.compare_spec);
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-blue-500/35 bg-blue-500/10 px-2 py-1 text-[11px] font-medium text-blue-300 hover:bg-blue-500/20"
                        >
                          <ArrowLeftRight className="h-3 w-3" /> Compare vs SPY
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}
        </div>
      </div>
    </dialog>
  );
};
