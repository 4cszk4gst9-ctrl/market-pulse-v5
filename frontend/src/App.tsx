import React, { useCallback, useEffect, useState } from "react";
import { Activity, ArrowLeftRight, BarChart3, Lock, Star } from "lucide-react";
import {
  ApiError,
  fetchAuthStatus,
  fetchPulse,
  fetchThemes,
  submitPinLogout,
} from "./api";
import { CompareTab } from "./components/CompareTab";
import { MarketTab } from "./components/MarketTab";
import { PinGate } from "./components/PinGate";
import { SearchBar } from "./components/SearchBar";
import { TearsheetDrawer } from "./components/TearsheetDrawer";
import { WatchlistTab } from "./components/WatchlistTab";
import {
  loadSavedBaskets,
  loadWatchlistTickers,
  saveSavedBaskets,
  saveWatchlistTickers,
} from "./storage";
import type { PulseResponse, SavedBasket, ThemeDefinition } from "./types";

type ActiveTab = "market" | "compare" | "watchlist";

export const App: React.FC = () => {
  const [authReady, setAuthReady] = useState(false);
  const [pinRequired, setPinRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);

  const [activeTab, setActiveTab] = useState<ActiveTab>("market");
  const [pulse, setPulse] = useState<PulseResponse | null>(null);
  const [pulseLoading, setPulseLoading] = useState(true);
  const [pulseRefreshing, setPulseRefreshing] = useState(false);
  const [pulseError, setPulseError] = useState<string | null>(null);

  const [themes, setThemes] = useState<ThemeDefinition[]>([]);
  const [compareLeft, setCompareLeft] = useState("THEME:SAAS");
  const [compareRight, setCompareRight] = useState("THEME:IAAS");
  const [tearsheetSymbol, setTearsheetSymbol] = useState<string | null>(null);

  const [watchlistTickers, setWatchlistTickers] = useState<string[]>(() => loadWatchlistTickers());
  const [savedBaskets, setSavedBaskets] = useState<SavedBasket[]>(() => loadSavedBaskets());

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
        setPulseError(err instanceof Error ? err.message : "Failed to load market pulse");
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
          .then((res) => setThemes(res.themes))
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

  const handleToggleStar = (symbol: string) => {
    const sym = symbol.trim().toUpperCase();
    setWatchlistTickers((prev) => {
      const next = prev.includes(sym) ? prev.filter((s) => s !== sym) : [sym, ...prev];
      saveWatchlistTickers(next);
      return next;
    });
  };

  const handleSaveBasket = (name: string, tickers: string[]) => {
    const spec = `BASKET:${tickers.join(",")}`;
    setSavedBaskets((prev) => {
      const next: SavedBasket[] = [
        {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          name,
          spec,
          tickers,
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
        Loading Market Pulse v5…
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
            .then((res) => setThemes(res.themes))
            .catch(() => {});
        }}
      />
    );
  }

  return (
    <div className="min-h-[100dvh] bg-obsidian-950 text-slate-100">
      {/* Sticky Header with Brand + Global Search + 3 Clean Tabs */}
      <header className="safe-top sticky top-0 z-30 border-b border-obsidian-800 bg-obsidian-950/95 backdrop-blur-md">
        <div className="mx-auto max-w-7xl px-3.5 pb-0 pt-2.5 sm:px-6">
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-emerald-500 text-obsidian-950 shadow-sm">
                  <Activity className="h-4 w-4 stroke-[2.5]" aria-hidden="true" />
                </div>
                <div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-bold tracking-tight text-white">Market Pulse</span>
                    <span className="rounded bg-blue-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-300">
                      v5
                    </span>
                  </div>
                  <p className="hidden text-[11px] text-slate-400 sm:block">
                    Global Macro &amp; Equity/Basket Research Terminal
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
              <SearchBar onSelectSymbol={(sym) => setTearsheetSymbol(sym)} />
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

          {/* 3 Clean Tabs (Market | Compare | Watchlist) — Zero Assumed Portfolio */}
          <nav aria-label="Primary sections" className="mt-2.5 flex items-center gap-1 overflow-x-auto">
            {(
              [
                { id: "market", label: "Market", icon: BarChart3 },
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
                    selected ? "text-white" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Icon className={`h-3.5 w-3.5 ${selected ? "text-blue-400" : "text-slate-500"}`} aria-hidden="true" />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="safe-bottom mx-auto max-w-7xl px-3.5 py-4 sm:px-6 sm:py-6">
        {activeTab === "market" && (
          <MarketTab
            pulse={pulse}
            loading={pulseLoading}
            refreshing={pulseRefreshing}
            error={pulseError}
            onRefresh={() => void loadPulse(true)}
            onOpenTearsheet={(sym) => setTearsheetSymbol(sym)}
            onLaunchMatchup={(left, right) => handleLaunchCompare(left, right)}
          />
        )}

        {activeTab === "compare" && (
          <CompareTab
            leftTarget={compareLeft}
            rightTarget={compareRight}
            themes={themes}
            savedBaskets={savedBaskets}
            onChangeTargets={(l, r) => {
              setCompareLeft(l);
              setCompareRight(r);
            }}
            onOpenTearsheet={(sym) => setTearsheetSymbol(sym)}
            onSaveBasket={handleSaveBasket}
          />
        )}

        {activeTab === "watchlist" && (
          <WatchlistTab
            tickers={watchlistTickers}
            baskets={savedBaskets}
            onOpenTearsheet={(sym) => setTearsheetSymbol(sym)}
            onRemoveTicker={handleToggleStar}
            onSaveBasket={handleSaveBasket}
            onDeleteBasket={handleDeleteBasket}
            onCompare={(left, right) => handleLaunchCompare(left, right)}
          />
        )}
      </main>

      {/* Global Equity Tearsheet Modal Drawer */}
      <TearsheetDrawer
        symbol={tearsheetSymbol}
        isStarred={tearsheetSymbol ? watchlistTickers.includes(tearsheetSymbol) : false}
        onClose={() => setTearsheetSymbol(null)}
        onToggleStar={handleToggleStar}
        onCompareSymbol={(sym) => handleLaunchCompare(sym, "SPY")}
      />
    </div>
  );
};

export default App;
