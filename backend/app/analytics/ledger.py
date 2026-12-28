"""Holdings-level portfolio ledger with reconciled P&L attribution across drift/monthly/quarterly/annual rebalancing."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

import numpy as np
import pandas as pd

RebalanceMode = Literal["drift", "monthly", "quarterly", "annual"]
VALID_REBALANCE_MODES: tuple[str, ...] = ("drift", "monthly", "quarterly", "annual")


@dataclass
class RebalanceTrade:
    """Single constituent rebalancing transaction."""

    date: str
    symbol: str
    action: Literal["buy", "sell"]
    shares_delta: float
    price: float
    notional: float
    tx_cost: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "symbol": self.symbol,
            "action": self.action,
            "shares_delta": round(self.shares_delta, 6),
            "price": round(self.price, 4),
            "notional": round(self.notional, 2),
            "tx_cost": round(self.tx_cost, 2),
        }


@dataclass
class ConstituentLedgerSummary:
    """Exact holdings-level P&L attribution for a single constituent."""

    symbol: str
    weight_start_pct: float
    weight_end_pct: float
    starting_value: float
    ending_value: float
    window_return_pct: float
    realized_pnl: float
    unrealized_pnl: float
    tx_cost_paid: float
    gross_contribution: float
    net_contribution: float
    ending_shares: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "weight_start_pct": round(self.weight_start_pct, 4),
            "weight_end_pct": round(self.weight_end_pct, 4),
            "starting_value": round(self.starting_value, 2),
            "ending_value": round(self.ending_value, 2),
            "window_return_pct": round(self.window_return_pct, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "tx_cost_paid": round(self.tx_cost_paid, 2),
            "gross_contribution": round(self.gross_contribution, 2),
            "dollar_contribution": round(self.net_contribution, 2),
            "net_contribution": round(self.net_contribution, 2),
            "ending_shares": round(self.ending_shares, 6),
        }


@dataclass
class LedgerResult:
    """Complete reconciled output of a portfolio simulation."""

    portfolio_values: pd.Series
    initial_capital: float
    ending_value: float
    total_return_pct: float
    rebalance: RebalanceMode
    methodology: str
    tx_cost_bps: float
    total_tx_costs: float
    total_turnover_pct: float
    rebalance_count: int
    constituents: list[ConstituentLedgerSummary]
    trades: list[RebalanceTrade] = field(default_factory=list)
    reconciliation_error: float = 0.0
    daily_position_values: Optional[pd.DataFrame] = None
    daily_share_quantities: Optional[pd.DataFrame] = None

    @property
    def reconciled(self) -> bool:
        return abs(self.reconciliation_error) < 0.02


def _period_key(date_str: str, mode: RebalanceMode) -> str:
    """Return grouping key used to detect rebalance boundaries."""
    s = str(date_str)
    if mode == "monthly":
        return s[:7]  # YYYY-MM
    if mode == "quarterly":
        year = s[:4]
        try:
            month = int(s[5:7])
            q = ((month - 1) // 3) + 1
            return f"{year}-Q{q}"
        except ValueError:
            return s[:7]
    if mode == "annual":
        return s[:4]  # YYYY
    return "drift"


def simulate_portfolio(
    price_frame: pd.DataFrame,
    weights: dict[str, float],
    *,
    rebalance: str = "drift",
    initial_capital: float = 10_000.0,
    tx_cost_bps: float = 0.0,
    methodology: str = "period_start",
    record_daily_frames: bool = False,
    opening_weights: Optional[dict[str, float]] = None,
) -> LedgerResult:
    """Simulate a weighted basket with an exact holdings-level accounting ledger.

    Accounting Invariant:
        initial_capital + sum(c.gross_contribution for c in constituents) - total_tx_costs == ending_value
        And equivalently, since c.net_contribution = c.gross_contribution - c.tx_cost_paid:
        initial_capital + sum(c.net_contribution for c in constituents) == ending_value
    """
    mode = (rebalance or "drift").strip().lower()
    if mode not in VALID_REBALANCE_MODES:
        raise ValueError(f"Unsupported rebalance mode '{rebalance}'. Allowed: {', '.join(VALID_REBALANCE_MODES)}")
    rebal_mode: RebalanceMode = mode  # type: ignore[assignment]

    if not math.isfinite(initial_capital) or initial_capital <= 0:
        raise ValueError("initial_capital must be a positive finite number.")
    if not math.isfinite(tx_cost_bps) or tx_cost_bps < 0 or tx_cost_bps > 1000:
        raise ValueError("tx_cost_bps must be a finite number between 0 and 1000.")

    cols = [c for c in weights.keys() if c in price_frame.columns]
    if not cols:
        raise ValueError("No valid columns for portfolio ledger simulation.")

    raw_w_vals = [float(weights[c]) for c in cols]
    if any(not math.isfinite(v) or v <= 0 for v in raw_w_vals):
        raise ValueError("All basket weights must be positive finite numbers.")
    w_sum = sum(raw_w_vals)
    norm_w = {c: float(weights[c]) / w_sum for c in cols}

    sub = price_frame[cols].dropna()
    if len(sub) < 2:
        raise ValueError("Insufficient aligned rows for portfolio ledger simulation.")

    cost_rate = tx_cost_bps / 10_000.0
    dates = [str(d) for d in sub.index]
    px_matrix = sub.to_numpy(dtype=float)

    # Initial holdings at t = 0
    opening = norm_w if opening_weights is None else opening_weights
    if set(opening) != set(cols) or not math.isclose(sum(opening.values()), 1) or any(x < 0 for x in opening.values()):
        raise ValueError("Invalid opening weights")
    start_alloc = {c: initial_capital * opening[c] for c in cols}
    shares = np.array([start_alloc[c] / px_matrix[0, j] for j, c in enumerate(cols)], dtype=float)
    avg_cost = px_matrix[0, :].copy()
    realized_pnl = np.zeros(len(cols), dtype=float)
    tx_cost_paid = np.zeros(len(cols), dtype=float)

    values = np.zeros(len(dates), dtype=float)
    pos_values_log = np.zeros((len(dates), len(cols)), dtype=float) if record_daily_frames else None
    shares_log = np.zeros((len(dates), len(cols)), dtype=float) if record_daily_frames else None
    trades: list[RebalanceTrade] = []

    total_traded_notional = 0.0
    total_tx_costs = 0.0
    rebalance_count = 0
    prev_key = _period_key(dates[0], rebal_mode)

    for i in range(len(dates)):
        px = px_matrix[i, :]
        cur_val_vec = shares * px
        total_val = float(cur_val_vec.sum())

        # Trigger rebalance on the first trading session of a new period (if not drift)
        if i > 0 and rebal_mode != "drift" and len(cols) > 1:
            cur_key = _period_key(dates[i], rebal_mode)
            if cur_key != prev_key and total_val > 0:
                rebalance_count += 1
                prev_key = cur_key

                target_weights_arr = np.array([norm_w[c] for c in cols], dtype=float)
                # Adjust post-cost equity so cash stays exactly 0 (self-financing rebalance)
                if cost_rate > 0:
                    # One-step fixed-point solve for total_val_after_cost
                    est_val = total_val
                    for _ in range(20):
                        target_vals = est_val * target_weights_arr
                        turnover_est = float(np.abs(target_vals - cur_val_vec).sum())
                        est_val = total_val - (turnover_est * cost_rate)
                    post_cost_total = max(0.0, est_val)
                else:
                    post_cost_total = total_val

                target_vals = post_cost_total * target_weights_arr
                trade_notionals = target_vals - cur_val_vec  # +buy, -sell

                for j, sym in enumerate(cols):
                    notional = float(trade_notionals[j])
                    if abs(notional) < 1e-6:
                        continue
                    price = float(px[j])
                    delta_shares = notional / price
                    cost = abs(notional) * cost_rate
                    tx_cost_paid[j] += cost
                    total_tx_costs += cost
                    total_traded_notional += abs(notional)

                    if delta_shares < 0:
                        # Selling realizes P&L against average cost basis
                        sold_shares = abs(delta_shares)
                        realized_pnl[j] += sold_shares * (price - avg_cost[j])
                        shares[j] = max(0.0, shares[j] + delta_shares)
                        action: Literal["buy", "sell"] = "sell"
                    else:
                        # Buying updates weighted average cost basis
                        new_shares = shares[j] + delta_shares
                        if new_shares > 0:
                            avg_cost[j] = ((shares[j] * avg_cost[j]) + (delta_shares * price)) / new_shares
                        shares[j] = new_shares
                        action = "buy"

                    trades.append(
                        RebalanceTrade(
                            date=dates[i],
                            symbol=sym,
                            action=action,
                            shares_delta=delta_shares,
                            price=price,
                            notional=abs(notional),
                            tx_cost=cost,
                        )
                    )

                cur_val_vec = shares * px
                total_val = float(cur_val_vec.sum())

        values[i] = total_val
        if pos_values_log is not None:
            pos_values_log[i, :] = cur_val_vec
        if shares_log is not None:
            shares_log[i, :] = shares

    ending_value = float(values[-1])
    total_return_pct = ((ending_value / initial_capital) - 1.0) * 100.0

    # Per-constituent reconciliation summary
    constituents: list[ConstituentLedgerSummary] = []
    sum_gross = 0.0
    for j, sym in enumerate(cols):
        end_pos_val = float(shares[j] * px_matrix[-1, j])
        unrealized = float(shares[j] * (px_matrix[-1, j] - avg_cost[j]))
        realized = float(realized_pnl[j])
        cost_j = float(tx_cost_paid[j])
        gross_j = realized + unrealized
        net_j = gross_j - cost_j
        sum_gross += gross_j

        win_ret = ((float(px_matrix[-1, j]) / float(px_matrix[0, j])) - 1.0) * 100.0
        w_end = (end_pos_val / ending_value) * 100.0 if ending_value > 0 else 0.0

        constituents.append(
            ConstituentLedgerSummary(
                symbol=sym,
                weight_start_pct=opening[sym] * 100.0,
                weight_end_pct=w_end,
                starting_value=start_alloc[sym],
                ending_value=end_pos_val,
                window_return_pct=win_ret,
                realized_pnl=realized,
                unrealized_pnl=unrealized,
                tx_cost_paid=cost_j,
                gross_contribution=gross_j,
                net_contribution=net_j,
                ending_shares=float(shares[j]),
            )
        )

    constituents.sort(key=lambda c: c.net_contribution, reverse=True)

    # Exact reconciliation check: start + sum(gross) - total_tx_costs == ending_value
    reconciled_end = initial_capital + sum_gross - total_tx_costs
    reconciliation_error = reconciled_end - ending_value

    avg_equity = float(np.mean(values)) if len(values) > 0 else initial_capital
    # Standard one-way turnover % = (total_traded_notional / 2) / avg_equity * 100
    total_turnover_pct = ((total_traded_notional / 2.0) / avg_equity) * 100.0 if avg_equity > 0 else 0.0

    port_series = pd.Series(values, index=sub.index, dtype=float)
    pos_df = pd.DataFrame(pos_values_log, index=sub.index, columns=cols) if pos_values_log is not None else None
    sh_df = pd.DataFrame(shares_log, index=sub.index, columns=cols) if shares_log is not None else None

    return LedgerResult(
        portfolio_values=port_series,
        initial_capital=initial_capital,
        ending_value=ending_value,
        total_return_pct=total_return_pct,
        rebalance=rebal_mode,
        methodology=methodology,
        tx_cost_bps=tx_cost_bps,
        total_tx_costs=total_tx_costs,
        total_turnover_pct=total_turnover_pct,
        rebalance_count=rebalance_count,
        constituents=constituents,
        trades=trades,
        reconciliation_error=reconciliation_error,
        daily_position_values=pos_df,
        daily_share_quantities=sh_df,
    )
