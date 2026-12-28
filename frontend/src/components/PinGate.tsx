import React, { useId, useState } from "react";
import { Lock, Loader2 } from "lucide-react";
import { submitPinLogin } from "../api";

interface PinGateProps {
  onUnlocked: () => void;
}

export const PinGate: React.FC<PinGateProps> = ({ onUnlocked }) => {
  const inputId = useId();
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pin.trim()) return;
    setLoading(true);
    setError(null);
    try {
      await submitPinLogin(pin.trim());
      setPin("");
      onUnlocked();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid PIN");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-[100dvh] items-center justify-center bg-obsidian-950 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-obsidian-700 bg-obsidian-900 p-6 shadow-2xl">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-blue-500/15 text-blue-400">
          <Lock className="h-5 w-5" />
        </div>
        <h1 className="mt-4 text-center text-lg font-bold text-white">Market Pulse v5</h1>
        <p className="mt-1 text-center text-xs text-slate-400">Enter your access PIN to unlock this terminal.</p>

        <form onSubmit={handleSubmit} className="mt-5 space-y-3">
          <div>
            <label htmlFor={inputId} className="sr-only">Access PIN</label>
            <input
              id={inputId}
              type="password"
              inputMode="numeric"
              autoComplete="current-password"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Enter PIN"
              autoFocus
              className="h-11 w-full rounded-lg border border-obsidian-700 bg-obsidian-950 px-3.5 text-center font-mono text-base tracking-[0.25em] text-white placeholder:tracking-normal placeholder:text-slate-500 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>
          {error && <p className="text-center text-xs text-rose-400">{error}</p>}
          <button
            type="submit"
            disabled={loading || !pin.trim()}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-blue-600 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
          >
            {loading && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>Unlock Terminal</span>
          </button>
        </form>
      </div>
    </div>
  );
};
