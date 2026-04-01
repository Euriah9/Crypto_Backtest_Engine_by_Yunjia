# ============================================================
# backtest.py  –  Event-driven daily backtest engine
# ============================================================
"""
Changes vs. previous version
------------------------------
1. Consumes vol_weight from strategy.py instead of assuming equal weights.
   Each coin's P&L is sized by its vol-targeted allocation fraction.
2. Handles cash days: when selected_df has no rows for a date (regime = bear),
   the portfolio simply holds cash and earns 0 % that day.
3. Uninvested cash (sum of vol_weights < 1) also earns 0 % — no risk-free rate
   assumption, which is conservative and appropriate for a crypto strategy.
"""

import pandas as pd
import numpy as np
from config import INITIAL_CASH, FEE_RATE, SLIPPAGE_RATE


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def equity_curve(
    selected_df: pd.DataFrame,
    combined_df: pd.DataFrame,
    initial_cash: float = INITIAL_CASH,
    fee_rate: float     = FEE_RATE,
    slippage: float     = SLIPPAGE_RATE,
) -> pd.DataFrame:
    """
    Simulate daily rebalancing using vol-targeted position weights.

    On bear-regime days (no rows in selected_df) the portfolio sits in
    cash and net_value is carried forward unchanged.

    Parameters
    ----------
    selected_df  : output of strategy.select_coins() — includes vol_weight column
    combined_df  : full universe OHLCV DataFrame
    initial_cash : starting portfolio value in USD
    fee_rate     : one-way trading fee
    slippage     : one-way adverse price move

    Returns
    -------
    pd.DataFrame  columns: datetime, net_value, cash_pct, benchmark_value
    """
    # ── Next-day close via forward shift (robust to calendar gaps) ───
    price_df = (
        combined_df[["datetime", "symbol", "close"]]
        .sort_values(["symbol", "datetime"])
        .copy()
    )
    price_df["next_close"] = price_df.groupby("symbol")["close"].shift(-1)

    working = selected_df.merge(
        price_df[["datetime", "symbol", "close", "next_close"]],
        on=["datetime", "symbol"],
        how="left",
        suffixes=("", "_px"),
    )

    # ── Build a complete date index from combined_df ─────────────────
    # This ensures cash days (bear regime) appear explicitly in the curve.
    all_dates  = sorted(combined_df["datetime"].unique())
    # Only trade on dates that exist in combined_df after the warm-up
    start_date = working["datetime"].min() if not working.empty else all_dates[0]
    trade_dates = [d for d in all_dates if d >= start_date]

    # Index selected rows by date for O(1) lookup
    by_date = {date: grp for date, grp in working.groupby("datetime")}

    # ── Simulation loop ──────────────────────────────────────────────
    records   = []
    cash      = initial_cash
    prev_syms = set()

    for date in trade_dates:
        group = by_date.get(date, pd.DataFrame())
        group = group.dropna(subset=["close", "next_close"]) if not group.empty else group

        # ── Cash day (bear regime or no valid prices) ────────────────
        if group.empty:
            records.append({
                "datetime": date,
                "net_value": cash,
                "cash_pct": 1.0,
                "regime": 0,
            })
            prev_syms = set()
            continue

        # ── Invested day ─────────────────────────────────────────────
        curr_syms  = set(group["symbol"])
        changed    = curr_syms.symmetric_difference(prev_syms)
        turnover   = len(changed) / max(len(curr_syms), 1)
        cost_drag  = turnover * (fee_rate + slippage) * 2

        # vol_weight = fraction of portfolio allocated to each coin
        weights    = group["vol_weight"].values
        raw_ret    = (group["next_close"] / group["close"] - 1).values

        # Weighted portfolio return
        gross_ret  = (weights * raw_ret).sum()
        net_ret    = gross_ret - cost_drag

        cash      *= (1 + net_ret)
        prev_syms  = curr_syms
        cash_pct   = max(1.0 - weights.sum(), 0.0)   # uninvested fraction

        records.append({
            "datetime": date,
            "net_value": cash,
            "cash_pct": cash_pct,
            "regime": 1,
        })

    strategy_df = pd.DataFrame(records)

    # ── BTC buy-and-hold benchmark ───────────────────────────────────
    btc = (
        combined_df[combined_df["symbol"] == "BTC"]
        [["datetime", "close"]]
        .sort_values("datetime")
        .reset_index(drop=True)
    )
    start = strategy_df["datetime"].min()
    btc   = btc[btc["datetime"] >= start].copy()
    btc["benchmark_value"] = initial_cash * (btc["close"] / btc["close"].iloc[0])

    result = strategy_df.merge(btc[["datetime", "benchmark_value"]], on="datetime", how="left")
    return result
