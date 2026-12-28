"""Basket concentration, breadth, and leave-one-out renormalized attribution analytics."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
import pandas as pd

from .ledger import ConstituentLedgerSummary


def compute_basket_concentration(
    constituents: list[ConstituentLedgerSummary],
    price_frame: Optional[pd.DataFrame] = None,
    weights: Optional[dict[str, float]] = None,
    *,
    initial_capital: float = 10_000.0,
) -> dict[str, Any]:
    """Compute concentration diagnostics and leave-one-out attribution for a basket."""
    if not constituents:
        return {}

    n = len(constituents)
    rets = [c.window_return_pct for c in constituents]
    median_ret = float(np.median(rets))
    pct_positive = (sum(1 for r in rets if r > 0) / n) * 100.0

    # HHI of starting weights (0–10,000 scale)
    hhi_start = sum(c.weight_start_pct ** 2 for c in constituents)
    hhi_end = sum(c.weight_end_pct ** 2 for c in constituents)

    sorted_by_contrib = sorted(constituents, key=lambda c: c.net_contribution, reverse=True)
    top_pos = sorted_by_contrib[0]
    top_neg = sorted_by_contrib[-1]
    total_net_pnl = sum(c.net_contribution for c in constituents)

    top1_share_pct: Optional[float] = None
    concentration_alert: Optional[str] = None
    if total_net_pnl > 0 and top_pos.net_contribution > 0:
        top1_share_pct = (top_pos.net_contribution / total_net_pnl) * 100.0
        if top_pos.net_contribution > total_net_pnl and n > 1:
            concentration_alert = (
                f"{top_pos.symbol} contributed +${top_pos.net_contribution:,.2f}, exceeding the entire basket's "
                f"net gain (+${total_net_pnl:,.2f})."
            )
        elif top1_share_pct >= 60.0 and n >= 3:
            concentration_alert = (
                f"{top_pos.symbol} drove {top1_share_pct:.1f}% of the basket's total net gain."
            )

    # Leave-one-out renormalized performance (approximate using constituent returns & start weights)
    ex_largest_return_pct: Optional[float] = None
    leave_one_out: list[dict[str, Any]] = []
    if n > 1:
        total_w = sum(c.weight_start_pct for c in constituents)
        for excluded in sorted_by_contrib:
            rem = [c for c in constituents if c.symbol != excluded.symbol]
            rem_w_sum = sum(c.weight_start_pct for c in rem)
            if rem_w_sum <= 0:
                continue
            rem_ret_pct = sum((c.weight_start_pct / rem_w_sum) * c.window_return_pct for c in rem)
            if excluded.symbol == top_pos.symbol:
                ex_largest_return_pct = round(rem_ret_pct, 2)
            leave_one_out.append(
                {
                    "excluded_symbol": excluded.symbol,
                    "renormalized_return_pct": round(rem_ret_pct, 2),
                    "excluded_weight_pct": round((excluded.weight_start_pct / max(total_w, 1e-9)) * 100.0, 2),
                }
            )

    return {
        "constituent_count": n,
        "median_return_pct": round(median_ret, 2),
        "pct_positive": round(pct_positive, 1),
        "hhi_start": round(hhi_start, 1),
        "hhi_end": round(hhi_end, 1),
        "top_positive_contributor": top_pos.to_dict(),
        "top_negative_contributor": top_neg.to_dict(),
        "top1_contribution_share_pct": round(top1_share_pct, 1) if top1_share_pct is not None else None,
        "ex_largest_return_pct": ex_largest_return_pct,
        "concentration_alert": concentration_alert,
        "leave_one_out": leave_one_out,
    }
