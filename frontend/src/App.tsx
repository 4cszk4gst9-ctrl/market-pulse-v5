import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Filter,
  Database,
  Landmark,
  FlaskConical,
  Activity,
  ArrowLeftRight,
  BarChart3,
  Lock,
  Star,
} from "lucide-react";
import {
  ApiError,
  fetchAuthStatus,
  fetchBatchQuotes,
  fetchPulse,
  fetchThemes,
  submitPinLogout,
} from "./api";
import {
  CompareTab,
  type CompareWindow,
  type FxMode,
  type RebalanceMode,
} from "./components/CompareTab";
import { FedMacroDrawer } from "./components/FedMacroDrawer";
import { MarketTab } from "./components/MarketTab";
import { PinGate } from "./components/PinGate";
import { SearchBar } from "./components/SearchBar";
import { TearsheetDrawer } from "./components/TearsheetDrawer";
import { WatchlistTab } from "./components/WatchlistTab";
import {
  decodeWatchlistSyncString,
  loadSavedBaskets,
  loadWatchlistBenchmark,
  loadWatchlistTickers,
  saveSavedBaskets,
  saveWatchlistBenchmark,
  saveWatchlistTickers,
} from "./storage";
import type {
  FredSeriesDef,
  MacroCatalyst,
  PulseResponse,
  SavedBasket,
  TearsheetSectionTarget,
  ThemeDefinition,
} from "./types";

const Research = React.lazy(() => import("./components/Research"));
type ActiveTab =
  | "macro"
  | "research"
  | "screen"
  | "sources"
  | "scenario"
  | "market"
  | "compare"
  | "watchlist";

const VALID_WINDOWS = new Set<CompareWindow>([
  "1M",
  "3M",
  "6M",
  "1Y",
  "3Y",
  "5Y",
  "MAX",
]);

function readInitialUrlState() {
  const params = new URLSearchParams(window.location.search);
  const tabRaw = params.get("tab");
  const tab: ActiveTab =
    tabRaw === "research" ||
    tabRaw === "screen" ||
    tabRaw === "scenario" ||
    tabRaw === "sources" ||
    tabRaw === "macro" ||
    tabRaw === "compare" ||
    tabRaw === "watchlist"
      ? tabRaw
      : "market";
  const left = (params.get("left") || "THEME:SAAS").toUpperCase();
  const right = (params.get("right") || "THEME:IAAS").toUpperCase();
  const wRaw = (params.get("w") || "1Y").toUpperCase() as CompareWindow;
  const windowOpt: CompareWindow = VALID_WINDOWS.has(wRaw) ? wRaw : "1Y";
  const rebalRaw = (params.get("rebal") || "drift").toLowerCase();
  const rebalance: RebalanceMode = rebalRaw === "monthly" || rebalRaw === "quarterly" || rebalRaw === "annual" ? rebalRaw : "drift";
  const fxRaw = (params.get("fx") || "local").toLowerCase();
  const fx: FxMode = fxRaw === "usd" ? "usd" : "local";
  return { tab, left, right, windowOpt, rebalance, fx };
}

export const App: React.FC = () => {
  const initial = readInitialUrlState();

  const [authReady, setAuthReady] = useState(false);
  const [pinRequired, setPinRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);

  const [activeTab, setActiveTab] = useState<ActiveTab>(initial.tab);
  const [pulse, setPulse] = useState<PulseResponse | null>(null);
  const [pulseLoading, setPulseLoading] = useState(true);
  const [pulseRefreshing, setPulseRefreshing] = useState(false);
  const [pulseError, setPulseError] = useState<string | null>(null);

  const [themes, setThemes] = useState<ThemeDefinition[]>([]);
  const [fredSeries, setFredSeries] = useState<FredSeriesDef[]>([]);

  const [compareLeft, setCompareLeft] = useState(initial.left);
  const [compareRight, setCompareRight] = useState(initial.right);
  const [compareWindow, setCompareWindow] = useState<CompareWindow>(
    initial.windowOpt,
  );
  const [compareRebal, setCompareRebal] = useState<RebalanceMode>(
    initial.rebalance,
  );
  const [compareFx, setCompareFx] = useState<FxMode>(initial.fx);

  const [tearsheetSymbol, setTearsheetSymbol] = useState<string | null>(null);
  const [tearsheetSection, setTearsheetSection] =
    useState<TearsheetSectionTarget>("overview");
  const [macroDrawerOpen, setMacroDrawerOpen] = useState(false);

  const [watchlistTickers, setWatchlistTickers] = useState<string[]>(() =>
    loadWatchlistTickers(),
  );
  const [savedBaskets, setSavedBaskets] = useState<SavedBasket[]>(() =>
    loadSavedBaskets(),
  );
  const [watchlistBenchmark, setWatchlistBenchmark] = useState<string>(() =>
    loadWatchlistBenchmark(),
  );
  const [watchlistCatalysts, setWatchlistCatalysts] = useState<MacroCatalyst[]>(
    [],
  );
  const [syncBanner, setSyncBanner] = useState<string | null>(null);

  // Sync deep-linkable URL query parameters whenever tab or compare params change
  useEffect(() => {
    const params = new URLSearchParams();
    params.set("tab", activeTab);
    if (activeTab === "compare") {
      params.set("left", compareLeft);
      params.set("right", compareRight);
      params.set("w", compareWindow);
      if (compareRebal !== "drift") params.set("rebal", compareRebal);
      if (compareFx !== "local") params.set("fx", compareFx);
    }
    const nextUrl = `${window.location.pathname}?${params.toString()}${window.location.hash}`;
    window.history.replaceState(null, "", nextUrl);
  }, [
    activeTab,
    compareLeft,
    compareRight,
    compareWindow,
    compareRebal,
    compareFx,
  ]);

  // Auto-import #sync=... Watchlist hash on initial load (Desktop <-> iPhone PWA sync)
  useEffect(() => {
    if (window.location.hash && window.location.hash.includes("sync=")) {
      const decoded = decodeWatchlistSyncString(window.location.hash);
      if (decoded) {
        setWatchlistTickers((prev) => {
          const merged = Array.from(new Set([...decoded.tickers, ...prev]));
          saveWatchlistTickers(merged);
          return merged;
        });
        setSavedBaskets((prev) => {
          const existingSpecs = new Set(prev.map((b) => b.spec));
          const merged = [
            ...decoded.baskets.filter((b) => !existingSpecs.has(b.spec)),
            ...prev,
          ];
          saveSavedBaskets(merged);
          return merged;
        });
        setSyncBanner(
          `Synced ${decoded.tickers.length} ticker(s) and ${decoded.baskets.length} basket(s) from link.`,
        );
        window.history.replaceState(
          null,
          "",
          `${window.location.pathname}${window.location.search}`,
        );
        window.setTimeout(() => setSyncBanner(null), 4000);
      }
    }
  }, []);

  // Fetch upcoming earnings dates for Watchlist tickers to merge into MarketTab Upcoming Catalysts
  useEffect(() => {
    if (!authenticated || watchlistTickers.length === 0) {
      setWatchlistCatalysts([]);
      return;
    }
    let cancelled = false;
    fetchBatchQuotes(watchlistTickers.slice(0, 8), true)
      .then((res) => {
        if (cancelled) return;
        const todayMs = new Date().setHours(0, 0, 0, 0);
        const list: MacroCatalyst[] = [];
        for (const q of res.quotes) {
          if (!q.next_earnings || !/^\d{4}-\d{2}-\d{2}$/.test(q.next_earnings))
            continue;
          const dtMs = new Date(`${q.next_earnings}T00:00:00`).getTime();
          const days = Math.round((dtMs - todayMs) / 86400000);
          if (days >= 0 && days <= 90) {
            list.push({
              event: `${q.symbol} Earnings`,
              category: "EARNINGS",
              date: q.next_earnings,
              days_until: days,
              source: "Watchlist",
              watchlist: true,
              symbol: q.symbol,
            });
          }
        }
        setWatchlistCatalysts(list);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [authenticated, watchlistTickers.join(",")]);

  const loadPulse = useCallback(async (force = false) => {
    if (force) setPulseRefreshing(true);
    else setPulseLoading(true);
    setPulseError(null);
    try {
      const data = await fetchPulse(force);
      setPulse(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setPinRequired(true);
        setAuthenticated(false);
      } else {
        setPulseError(
          err instanceof Error ? err.message : "Failed to load market pulse",
        );
      }
    } finally {
      setPulseLoading(false);
      setPulseRefreshing(false);
    }
  }, []);

  const bootstrap = useCallback(async () => {
    try {
      const auth = await fetchAuthStatus();
      setPinRequired(auth.pin_required);
      setAuthenticated(auth.authenticated);
      setAuthReady(true);
      if (auth.authenticated) {
        void loadPulse(false);
        fetchThemes()
          .then((res) => {
            setThemes(res.themes);
            setFredSeries(res.fred_series || []);
          })
          .catch(() => {});
      }
    } catch {
      setAuthReady(true);
      void loadPulse(false);
    }
  }, [loadPulse]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  const handleOpenTearsheet = (
    symbol: string,
    section: TearsheetSectionTarget = "overview",
  ) => {
    setTearsheetSection(section);
    setTearsheetSymbol(symbol.trim().toUpperCase());
  };

  const handleToggleStar = (symbol: string) => {
    const sym = symbol.trim().toUpperCase();
    setWatchlistTickers((prev) => {
      const next = prev.includes(sym)
        ? prev.filter((s) => s !== sym)
        : [sym, ...prev];
      saveWatchlistTickers(next);
      return next;
    });
  };

  const handleSaveBasket = (
    name: string,
    tickers: string[],
    weights?: Record<string, number>,
  ) => {
    const spec = weights
      ? `BASKET:${tickers.map((t) => `${t}:${weights[t] ?? Math.round(100 / tickers.length)}`).join(",")}`
      : `BASKET:${tickers.join(",")}`;
    setSavedBaskets((prev) => {
      const next: SavedBasket[] = [
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          name,
          spec,
          tickers,
          weights,
          createdAt: new Date().toISOString(),
        },
        ...prev.filter((b) => b.spec !== spec),
      ];
      saveSavedBaskets(next);
      return next;
    });
  };

  const handleDeleteBasket = (id: string) => {
    setSavedBaskets((prev) => {
      const next = prev.filter((b) => b.id !== id);
      saveSavedBaskets(next);
      return next;
    });
  };

  const handleImportSync = (tickers: string[], baskets: SavedBasket[]) => {
    setWatchlistTickers((prev) => {
      const merged = Array.from(new Set([...tickers, ...prev]));
      saveWatchlistTickers(merged);
      return merged;
    });
    setSavedBaskets((prev) => {
      const existingSpecs = new Set(prev.map((b) => b.spec));
      const merged = [
        ...baskets.filter((b) => !existingSpecs.has(b.spec)),
        ...prev,
      ];
      saveSavedBaskets(merged);
      return merged;
    });
  };

  const handleLaunchCompare = (left: string, right: string) => {
    setCompareLeft(left);
    setCompareRight(right);
    setActiveTab("compare");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleLogout = async () => {
    await submitPinLogout();
    setAuthenticated(false);
  };

  if (!authReady) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-obsidian-950 text-xs text-slate-400">
        Loading Market Pulse v8.2…
      </div>
    );
  }

  if (pinRequired && !authenticated) {
    return (
      <PinGate
        onUnlocked={() => {
          setAuthenticated(true);
          void loadPulse(false);
          fetchThemes()
            .then((res) => {
              setThemes(res.themes);
              setFredSeries(res.fred_series || []);
            })
            .catch(() => {});
        }}
      />
    );
  }

  return (
    <div className="min-h-[100dvh] bg-obsidian-950 text-slate-100">
      {/* Sticky Header with Brand + Bloomberg Command Bar + Strictly 3 Clean Tabs */}
      <header className="safe-top sticky top-0 z-30 border-b border-obsidian-800 bg-obsidian-950/95 backdrop-blur-md">
        <div className="mx-auto max-w-7xl px-3.5 pb-0 pt-2.5 sm:px-6">
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-emerald-500 text-obsidian-950 shadow-sm">
                  <Activity
                    className="h-4 w-4 stroke-[2.5]"
                    aria-hidden="true"
                  />
                </div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-bold tracking-tight text-white">
                      Market Pulse
                    </span>
                    <span className="rounded bg-blue-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-300">
                      v8.2
                    </span>
                  </div>
                  <p className="hidden text-[11px] text-slate-400 sm:block">
                    Global Market, Macro, EDGAR &amp; Basket Research Terminal
                  </p>
                </div>
              </div>

              {pinRequired && (
                <button
                  type="button"
                  onClick={handleLogout}
                  title="Lock terminal"
                  className="inline-flex items-center gap-1 rounded-lg border border-obsidian-700 bg-obsidian-900 px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-500 hover:text-white sm:hidden"
                >
                  <Lock className="h-3.5 w-3.5" />
                  <span>Lock</span>
                </button>
              )}
            </div>

            <div className="flex flex-1 items-center gap-2 sm:max-w-xl">
              <SearchBar
                onSelectSymbol={(sym, section) =>
                  handleOpenTearsheet(sym, section)
                }
                onCompareCommand={(l, r) => handleLaunchCompare(l, r)}
                onOpenMacroDrawer={() => setMacroDrawerOpen(true)}
              />
              {pinRequired && (
                <button
                  type="button"
                  onClick={handleLogout}
                  title="Lock terminal"
                  className="hidden h-10 shrink-0 items-center gap-1 rounded-lg border border-obsidian-700 bg-obsidian-900 px-3 text-xs text-slate-300 hover:border-slate-500 hover:text-white sm:inline-flex"
                >
                  <Lock className="h-3.5 w-3.5" />
                  <span>Lock</span>
                </button>
              )}
            </div>
          </div>

          {/* Strictly 3 Clean Tabs (Market | Compare | Watchlist) — Zero Assumed Portfolio */}
          <nav
            aria-label="Primary sections"
            className="mt-2.5 flex items-center gap-1 overflow-x-auto"
          >
            {(
              [
                { id: "market", label: "Market", icon: BarChart3 },
                { id: "macro", label: "Macro", icon: Landmark },
                { id: "research", label: "Research", icon: BookOpen },
                { id: "screen", label: "Screener", icon: Filter },
                { id: "scenario", label: "Scenarios", icon: FlaskConical },
                { id: "sources", label: "Connections", icon: Database },
                { id: "compare", label: "Compare", icon: ArrowLeftRight },
                {
                  id: "watchlist",
                  label: `Watchlist${watchlistTickers.length + savedBaskets.length > 0 ? ` (${watchlistTickers.length + savedBaskets.length})` : ""}`,
                  icon: Star,
                },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              const selected = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  aria-current={selected ? "page" : undefined}
                  onClick={() => setActiveTab(id)}
                  className={`mp-tab inline-flex shrink-0 items-center gap-1.5 px-3.5 py-2.5 text-xs font-semibold transition focus:outline-none ${
                    selected
                      ? "text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Icon
                    className={`h-3.5 w-3.5 ${selected ? "text-blue-400" : "text-slate-500"}`}
                    aria-hidden="true"
                  />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="safe-bottom mx-auto max-w-7xl px-3.5 py-4 sm:px-6 sm:py-6">
        {syncBanner && (
          <div className="mb-4 rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            {syncBanner}
          </div>
        )}

        {activeTab === "market" && (
          <MarketTab
            pulse={pulse}
            loading={pulseLoading}
            refreshing={pulseRefreshing}
            error={pulseError}
            watchlistTickers={watchlistTickers}
            watchlistCatalysts={watchlistCatalysts}
            onRefresh={() => void loadPulse(true)}
            onOpenTearsheet={(sym) => handleOpenTearsheet(sym)}
            onOpenMacroDrawer={() => setMacroDrawerOpen(true)}
            onLaunchMatchup={(left, right) => handleLaunchCompare(left, right)}
          />
        )}

        {activeTab === "compare" && (
          <CompareTab
            leftTarget={compareLeft}
            rightTarget={compareRight}
            windowOpt={compareWindow}
            rebalance={compareRebal}
            fxMode={compareFx}
            themes={themes}
            fredSeries={fredSeries}
            savedBaskets={savedBaskets}
            onChangeParams={(next) => {
              if (next.left !== undefined) setCompareLeft(next.left);
              if (next.right !== undefined) setCompareRight(next.right);
              if (next.window !== undefined) setCompareWindow(next.window);
              if (next.rebalance !== undefined) setCompareRebal(next.rebalance);
              if (next.fx !== undefined) setCompareFx(next.fx);
            }}
            onOpenTearsheet={(sym) => handleOpenTearsheet(sym)}
            onSaveBasket={handleSaveBasket}
          />
        )}

        {activeTab === "watchlist" && (
          <WatchlistTab
            tickers={watchlistTickers}
            baskets={savedBaskets}
            benchmark={watchlistBenchmark}
            onChangeBenchmark={(b) => {
              setWatchlistBenchmark(b);
              saveWatchlistBenchmark(b);
            }}
            onOpenTearsheet={(sym) => handleOpenTearsheet(sym)}
            onRemoveTicker={handleToggleStar}
            onSaveBasket={handleSaveBasket}
            onDeleteBasket={handleDeleteBasket}
            onImportSync={handleImportSync}
            onCompare={(left, right) => handleLaunchCompare(left, right)}
          />
        )}
        {activeTab !== "market" &&
          activeTab !== "compare" &&
          activeTab !== "watchlist" && (
            <React.Suspense fallback="Loading…">
              <Research
                key={activeTab}
                page={activeTab}
                series={fredSeries}
                open={() => setMacroDrawerOpen(true)}
                compare={(s) => handleLaunchCompare(s, "SPY")}
              />
            </React.Suspense>
          )}
      </main>

      {/* Overlay 1: Global Equity Tearsheet Drawer (native modal <dialog>) */}
      <TearsheetDrawer
        symbol={tearsheetSymbol}
        initialSection={tearsheetSection}
        isStarred={
          tearsheetSymbol ? watchlistTickers.includes(tearsheetSymbol) : false
        }
        onClose={() => setTearsheetSymbol(null)}
        onToggleStar={handleToggleStar}
        onCompareSymbol={(sym) => handleLaunchCompare(sym, "SPY")}
      />

      {/* Overlay 2: Fed & Yield Curve Macro Monitor Drawer (native modal <dialog>) */}
      <FedMacroDrawer
        open={macroDrawerOpen}
        onClose={() => setMacroDrawerOpen(false)}
        onCompareFred={(fredSpec) => handleLaunchCompare("SPY", fredSpec)}
      />
    </div>
  );
};

export default App;
