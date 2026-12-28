import React, { useEffect, useId, useRef, useState } from "react";
import { Globe, Loader2, Search, X } from "lucide-react";
import { searchGlobalEquities } from "../api";
import type { SearchResult } from "../types";

interface SearchBarProps {
  onSelectSymbol: (symbol: string) => void;
}

export const SearchBar: React.FC<SearchBarProps> = ({ onSelectSymbol }) => {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Cmd+K / Ctrl+K shortcut to focus global lookup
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

  // Dismiss dropdown when clicking outside
  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, []);

  // Live debounced search as user types
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      setError(null);
      setOpen(false);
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

  const handleSelect = (symbol: string) => {
    setOpen(false);
    setQuery("");
    setResults([]);
    inputRef.current?.blur();
    onSelectSymbol(symbol.trim().toUpperCase());
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;

    // If user already has matching dropdown results, pick exact symbol match or top hit
    const exact = results.find((r) => r.symbol.toUpperCase() === trimmed.toUpperCase());
    if (exact) {
      handleSelect(exact.symbol);
      return;
    }
    if (results.length > 0 && !loading) {
      handleSelect(results[0].symbol);
      return;
    }

    // Otherwise run immediate lookup so mobile Search button / iOS Return works in 1 tap
    setLoading(true);
    setError(null);
    try {
      const res = await searchGlobalEquities(trimmed);
      if (res.results.length > 0) {
        const match = res.results.find((r) => r.symbol.toUpperCase() === trimmed.toUpperCase()) ?? res.results[0];
        if (res.results.length === 1 || match.symbol.toUpperCase() === trimmed.toUpperCase()) {
          handleSelect(match.symbol);
        } else {
          setResults(res.results);
          setOpen(true);
        }
      } else if (/^[A-Za-z0-9.\-^=]{1,15}$/.test(trimmed)) {
        // Direct ticker lookup fallback (e.g. exact exchange ticker)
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

  return (
    <div ref={containerRef} className="relative w-full">
      <form onSubmit={handleSubmit} role="search" className="flex items-center gap-2">
        <label htmlFor={inputId} className="sr-only">
          Search any global stock, ETF, ADR, index, commodity, or FX pair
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
            onFocus={() => {
              if (results.length > 0 || error) setOpen(true);
            }}
            onKeyDown={handleKeyDown}
            enterKeyHint="search"
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            placeholder="Lookup any ticker or company (AAPL, 7203.T, ASML.AS, AZN.L)…"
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
          {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Search className="h-4 w-4 sm:hidden" aria-hidden="true" />}
          <span>Search</span>
        </button>
      </form>

      {open && (
        <div className="absolute left-0 right-0 top-full z-40 mt-1.5 overflow-hidden rounded-xl border border-obsidian-700 bg-obsidian-900 shadow-2xl">
          {error ? (
            <div className="px-4 py-3 text-xs text-rose-400">{error}</div>
          ) : results.length === 0 && !loading ? (
            <div className="px-4 py-3 text-xs text-slate-400">
              No matches found for &ldquo;{query.trim()}&rdquo;. Press <strong className="text-slate-200">Search</strong> to lookup exact symbol directly.
            </div>
          ) : (
            <ul className="max-h-80 divide-y divide-obsidian-800 overflow-y-auto">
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
          )}
        </div>
      )}
    </div>
  );
};
