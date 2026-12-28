import React, { useEffect, useId, useRef, useState } from "react";
import { Globe, HelpCircle, Landmark, Loader2, Search, Terminal, X } from "lucide-react";
import { searchGlobalEquities } from "../api";
import type { SearchResult, TearsheetSectionTarget } from "../types";

interface SearchBarProps {
  onSelectSymbol: (symbol: string, section?: TearsheetSectionTarget) => void;
  onCompareCommand: (left: string, right: string) => void;
  onOpenMacroDrawer: () => void;
}

const MACRO_KEYWORDS = new Set(["FED", "CURVE", "MACRO", "YIELD", "YIELDS", "FOMC"]);

export const SearchBar: React.FC<SearchBarProps> = ({
  onSelectSymbol,
  onCompareCommand,
  onOpenMacroDrawer,
}) => {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Cmd+K / Ctrl+K shortcut to focus Bloomberg-style command bar
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      } else if (e.key === "Escape" && open) {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, []);

  const isCommandSyntax = (raw: string): boolean => {
    const u = raw.trim().toUpperCase();
    if (!u) return false;
    if (MACRO_KEYWORDS.has(u)) return true;
    if (/\s+VS\.?\s+/.test(u)) return true;
    if (/^[A-Za-z0-9.\-^=]{1,15}\s+(FIN|SEC|NEWS)$/.test(u)) return true;
    return false;
  };

  // Debounced live autocomplete when not typing a multi-token terminal command
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      setError(null);
      setOpen(false);
      return;
    }
    if (isCommandSyntax(trimmed)) {
      setResults([]);
      setError(null);
      setOpen(true);
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await searchGlobalEquities(trimmed);
        if (!cancelled) {
          setResults(res.results);
          setOpen(true);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Search failed");
          setResults([]);
          setOpen(true);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 240);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

  const resetAndClose = () => {
    setOpen(false);
    setQuery("");
    setResults([]);
    inputRef.current?.blur();
  };

  const tryExecuteCommand = (raw: string): boolean => {
    const trimmed = raw.trim();
    const upper = trimmed.toUpperCase();
    if (!upper) return false;

    // 1. FED / CURVE / MACRO -> open Fed & Macro Drawer
    if (MACRO_KEYWORDS.has(upper)) {
      resetAndClose();
      onOpenMacroDrawer();
      return true;
    }

    // 2. Compare command: "NVDA vs AVGO" | "QQQ vs FRED:DGS10" | "THEME:SAAS vs THEME:IAAS"
    const vsMatch = upper.match(/^(.+?)\s+VS\.?\s+(.+)$/);
    if (vsMatch) {
      const left = vsMatch[1].trim();
      const right = vsMatch[2].trim();
      if (left && right) {
        resetAndClose();
        onCompareCommand(left, right);
        return true;
      }
    }

    // 3. Direct Tearsheet section commands: "NVDA FIN" | "NVDA SEC" | "NVDA NEWS"
    const secMatch = upper.match(/^([A-Z0-9.\-^=]{1,15})\s+(FIN|SEC|NEWS)$/);
    if (secMatch) {
      const sym = secMatch[1];
      const cmd = secMatch[2];
      const target: TearsheetSectionTarget =
        cmd === "FIN" ? "financials" : cmd === "SEC" ? "filings" : "news";
      resetAndClose();
      onSelectSymbol(sym, target);
      return true;
    }

    return false;
  };

  const handleSelect = (symbol: string, section: TearsheetSectionTarget = "overview") => {
    resetAndClose();
    onSelectSymbol(symbol.trim().toUpperCase(), section);
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;

    if (tryExecuteCommand(trimmed)) return;

    const exact = results.find((r) => r.symbol.toUpperCase() === trimmed.toUpperCase());
    if (exact) {
      handleSelect(exact.symbol);
      return;
    }
    if (results.length > 0 && !loading) {
      handleSelect(results[0].symbol);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const res = await searchGlobalEquities(trimmed);
      if (res.results.length > 0) {
        const match =
          res.results.find((r) => r.symbol.toUpperCase() === trimmed.toUpperCase()) ?? res.results[0];
        if (res.results.length === 1 || match.symbol.toUpperCase() === trimmed.toUpperCase()) {
          handleSelect(match.symbol);
        } else {
          setResults(res.results);
          setOpen(true);
        }
      } else if (/^[A-Za-z0-9.\-^=]{1,15}$/.test(trimmed)) {
        handleSelect(trimmed);
      } else {
        setResults([]);
        setOpen(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
      setOpen(true);
    } finally {
      setLoading(false);
    }
  };

  // IME-safe Enter guard per Modern Web Guidance
  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && (e.nativeEvent.isComposing || e.keyCode === 229)) {
      e.preventDefault();
    }
  };

  const cmdPreview = isCommandSyntax(query);

  return (
    <div ref={containerRef} className="relative w-full">
      <form onSubmit={handleSubmit} role="search" className="flex items-center gap-2">
        <label htmlFor={inputId} className="sr-only">
          Command bar: lookup global tickers, compare (NVDA vs AVGO), or open FED macro monitor
        </label>
        <div className="relative flex-1 min-w-0">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
            aria-hidden="true"
          />
          <input
            ref={inputRef}
            id={inputId}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => setOpen(true)}
            onKeyDown={handleKeyDown}
            enterKeyHint="search"
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            placeholder="Ticker, NVDA vs AVGO, NVDA FIN, or FED…"
            className="h-10 w-full rounded-lg border border-obsidian-700 bg-obsidian-900 pl-9 pr-14 text-sm text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setResults([]);
                setOpen(false);
                inputRef.current?.focus();
              }}
              aria-label="Clear search"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:bg-obsidian-800 hover:text-slate-200"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : (
            <kbd className="pointer-events-none hidden sm:inline-flex items-center rounded border border-obsidian-700 bg-obsidian-850 px-1.5 py-0.5 font-mono text-[11px] text-slate-400 absolute right-2.5 top-1/2 -translate-y-1/2">
              ⌘K
            </kbd>
          )}
        </div>
        <button
          type="submit"
          disabled={loading && !query.trim()}
          className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3.5 text-sm font-medium text-white shadow-sm transition hover:bg-blue-500 active:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-400 focus:ring-offset-2 focus:ring-offset-obsidian-950"
        >
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <Search className="h-4 w-4 sm:hidden" aria-hidden="true" />
          )}
          <span>Search</span>
        </button>
      </form>

      {open && (
        <div className="absolute left-0 right-0 top-full z-40 mt-1.5 overflow-hidden rounded-xl border border-obsidian-700 bg-obsidian-900 shadow-2xl">
          {cmdPreview ? (
            <button
              type="button"
              onClick={() => tryExecuteCommand(query)}
              className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition hover:bg-obsidian-800"
            >
              <div className="flex items-center gap-2.5">
                {MACRO_KEYWORDS.has(query.trim().toUpperCase()) ? (
                  <Landmark className="h-4 w-4 text-blue-400" />
                ) : (
                  <Terminal className="h-4 w-4 text-blue-400" />
                )}
                <div>
                  <div className="font-mono text-xs font-semibold text-white">
                    Run command: {query.trim().toUpperCase()}
                  </div>
                  <div className="text-[11px] text-slate-400">Press Enter or tap to execute</div>
                </div>
              </div>
              <span className="rounded bg-blue-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-blue-300">
                EXEC
              </span>
            </button>
          ) : error ? (
            <div className="px-4 py-3 text-xs text-rose-400">{error}</div>
          ) : query.trim() && results.length === 0 && !loading ? (
            <div className="px-4 py-3 text-xs text-slate-400">
              No matches for &ldquo;{query.trim()}&rdquo;. Press{" "}
              <strong className="text-slate-200">Search</strong> for direct symbol lookup.
            </div>
          ) : results.length > 0 ? (
            <ul className="max-h-72 divide-y divide-obsidian-800 overflow-y-auto">
              {results.map((item) => (
                <li key={item.symbol}>
                  <button
                    type="button"
                    onClick={() => handleSelect(item.symbol)}
                    className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left transition hover:bg-obsidian-800 focus:bg-obsidian-800 focus:outline-none"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-white">{item.symbol}</span>
                        <span className="rounded bg-obsidian-800 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-400">
                          {item.quote_type}
                        </span>
                      </div>
                      <p className="truncate text-xs text-slate-400">{item.name}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 text-right">
                      <span className="inline-flex items-center gap-1 rounded border border-obsidian-700 bg-obsidian-950 px-1.5 py-0.5 text-[11px] text-slate-300">
                        <Globe className="h-3 w-3 text-blue-400" aria-hidden="true" />
                        {item.exchange || "Global"}
                      </span>
                      <span className="font-mono text-xs text-slate-400">{item.currency_symbol}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}

          {/* Subtle Terminal Command Hint Strip */}
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-obsidian-800 bg-obsidian-950/90 px-3.5 py-2 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
              <HelpCircle className="h-3 w-3 text-blue-400" aria-hidden="true" />
              Commands:
            </span>
            <button
              type="button"
              onClick={() => {
                resetAndClose();
                onCompareCommand("NVDA", "AVGO");
              }}
              className="font-mono text-slate-300 hover:text-blue-300"
            >
              NVDA vs AVGO
            </button>
            <span>·</span>
            <button
              type="button"
              onClick={() => {
                resetAndClose();
                onCompareCommand("QQQ", "FRED:DGS10");
              }}
              className="font-mono text-slate-300 hover:text-blue-300"
            >
              QQQ vs FRED:DGS10
            </button>
            <span>·</span>
            <button
              type="button"
              onClick={() => handleSelect("AAPL", "financials")}
              className="font-mono text-slate-300 hover:text-blue-300"
            >
              AAPL FIN
            </button>
            <span>·</span>
            <button
              type="button"
              onClick={() => {
                resetAndClose();
                onOpenMacroDrawer();
              }}
              className="font-mono text-slate-300 hover:text-blue-300"
            >
              FED
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
