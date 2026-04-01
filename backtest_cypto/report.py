# ============================================================
# report.py  –  Research-grade performance analytics & charts
# ============================================================
"""
Metrics added vs. original
---------------------------
- Sortino ratio  (downside deviation instead of total vol)
- Calmar ratio   (annual return / |max drawdown|)
- Win rate       (% of days with positive return)
- Avg win / avg loss
- Benchmark comparison (all metrics repeated for BTC buy-and-hold)
- Rolling 30-day Sharpe chart
- Drawdown chart
- Uses np.sqrt(365) (crypto is 24/7)
- Saves chart to file instead of plt.show() – works headlessly
"""

import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec

from config import TRADING_DAYS, PLOT_PATH, OUTPUT_DIR


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def analyze_performance(equity_df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute and print full performance metrics for the strategy and
    the BTC benchmark, then save a multi-panel chart.

    Parameters
    ----------
    equity_df : DataFrame with columns datetime, net_value, benchmark_value

    Returns
    -------
    pd.DataFrame  – metrics table (strategy vs benchmark)
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    strat_metrics = _compute_metrics(equity_df["net_value"],       equity_df["datetime"])
    bench_metrics = _compute_metrics(equity_df["benchmark_value"], equity_df["datetime"])

    # ── Print comparison table ───────────────────────────────────────
    labels = [
        "Cumulative Return",
        "Annual Return",
        "Annual Volatility",
        "Sharpe Ratio",
        "Sortino Ratio",
        "Calmar Ratio",
        "Max Drawdown",
        "Win Rate",
        "Avg Win",
        "Avg Loss",
    ]
    col_w = 22
    print("\n" + "=" * (col_w + 28))
    print(f"{'Metric':<{col_w}}  {'Strategy':>12}  {'BTC B&H':>12}")
    print("=" * (col_w + 28))
    for lbl in labels:
        sv = strat_metrics[lbl]
        bv = bench_metrics[lbl]
        print(f"{lbl:<{col_w}}  {_fmt(lbl, sv):>12}  {_fmt(lbl, bv):>12}")
    print("=" * (col_w + 28) + "\n")

    # ── Save chart ───────────────────────────────────────────────────
    _plot(equity_df)

    metrics_df = pd.DataFrame(
        {"Metric": labels,
         "Strategy": [strat_metrics[l] for l in labels],
         "BTC_BuyHold": [bench_metrics[l] for l in labels]}
    )
    return metrics_df


# ------------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------------

def _compute_metrics(nav: pd.Series, dates: pd.Series) -> dict:
    """Compute all performance metrics for a net-asset-value series."""
    nav   = nav.dropna().reset_index(drop=True)
    dates = dates.reset_index(drop=True)

    daily_ret   = nav.pct_change().dropna()
    n_days      = (dates.iloc[-1] - dates.iloc[0]).days or 1

    # ── Return metrics ───────────────────────────────────────────────
    cum_ret     = nav.iloc[-1] / nav.iloc[0] - 1
    ann_ret     = (1 + cum_ret) ** (365 / n_days) - 1

    # ── Risk metrics ─────────────────────────────────────────────────
    ann_vol     = daily_ret.std() * np.sqrt(TRADING_DAYS)           

    downside    = daily_ret[daily_ret < 0]
    ann_down    = downside.std() * np.sqrt(TRADING_DAYS) if len(downside) > 1 else np.nan
    sortino     = ann_ret / ann_down if ann_down and ann_down != 0 else np.nan

    sharpe      = ann_ret / ann_vol if ann_vol != 0 else np.nan

    # ── Drawdown ─────────────────────────────────────────────────────
    cummax      = nav.cummax()
    dd          = nav / cummax - 1
    max_dd      = dd.min()
    calmar      = ann_ret / abs(max_dd) if max_dd != 0 else np.nan

    # ── Trade statistics ─────────────────────────────────────────────
    wins        = daily_ret[daily_ret > 0]
    losses      = daily_ret[daily_ret < 0]
    win_rate    = len(wins) / len(daily_ret) if len(daily_ret) > 0 else np.nan
    avg_win     = wins.mean()  if len(wins)   > 0 else np.nan
    avg_loss    = losses.mean() if len(losses) > 0 else np.nan

    return {
        "Cumulative Return": cum_ret,
        "Annual Return":     ann_ret,
        "Annual Volatility": ann_vol,
        "Sharpe Ratio":      sharpe,
        "Sortino Ratio":     sortino,
        "Calmar Ratio":      calmar,
        "Max Drawdown":      max_dd,
        "Win Rate":          win_rate,
        "Avg Win":           avg_win,
        "Avg Loss":          avg_loss,
    }


def _fmt(label: str, value: float) -> str:
    """Format a metric value for printing."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "N/A"
    pct_labels = {
        "Cumulative Return", "Annual Return", "Annual Volatility",
        "Max Drawdown", "Win Rate", "Avg Win", "Avg Loss",
    }
    if label in pct_labels:
        return f"{value:.2%}"
    return f"{value:.3f}"


def _plot(equity_df: pd.DataFrame) -> None:
    """
    Save a four-panel performance chart:
      (1) Cumulative NAV – strategy vs BTC benchmark
      (2) Drawdown
      (3) Daily returns
      (4) Rolling 30-day Sharpe ratio
    """
    df = equity_df.copy()
    df["daily_ret"]   = df["net_value"].pct_change()
    df["bench_ret"]   = df["benchmark_value"].pct_change()

    # Rolling Sharpe (30-day window)
    roll = df["daily_ret"].rolling(30)
    df["rolling_sharpe"] = (
        roll.mean() / roll.std() * np.sqrt(TRADING_DAYS)
    )

    # Drawdown
    cummax      = df["net_value"].cummax()
    df["drawdown"] = df["net_value"] / cummax - 1

    dates = df["datetime"]

    fig = plt.figure(figsize=(14, 12))
    gs  = gridspec.GridSpec(4, 1, hspace=0.45)

    # Panel 1 – NAV  (with bear-regime shading)
    ax1 = fig.add_subplot(gs[0])
    ax1.plot(dates, df["net_value"],        label="Strategy",       color="#2563EB", lw=1.8)
    ax1.plot(dates, df["benchmark_value"],  label="BTC Buy & Hold", color="#F59E0B", lw=1.4, ls="--")
    # Shade bear-regime periods in light red
    if "regime" in df.columns:
        bear = df["regime"] == 0
        _shade_regions(ax1, dates, bear, color="#FCA5A5", alpha=0.25, label="Bear regime (cash)")
    ax1.set_title("Net Asset Value", fontweight="bold")
    ax1.set_ylabel("Portfolio Value (USD)")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)

    # Panel 2 – Drawdown
    ax2 = fig.add_subplot(gs[1])
    ax2.fill_between(dates, df["drawdown"], 0, color="#EF4444", alpha=0.6)
    ax2.set_title("Drawdown", fontweight="bold")
    ax2.set_ylabel("Drawdown (%)")
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
    ax2.grid(True, alpha=0.3)

    # Panel 3 – Daily returns
    ax3 = fig.add_subplot(gs[2])
    colors = ["#16A34A" if r >= 0 else "#EF4444" for r in df["daily_ret"].fillna(0)]
    ax3.bar(dates, df["daily_ret"], color=colors, width=1, alpha=0.7)
    ax3.axhline(0, color="black", lw=0.8)
    ax3.set_title("Daily Returns", fontweight="bold")
    ax3.set_ylabel("Return")
    ax3.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.1%}"))
    ax3.grid(True, alpha=0.3)

    # Panel 4 – Rolling Sharpe
    ax4 = fig.add_subplot(gs[3])
    ax4.plot(dates, df["rolling_sharpe"], color="#7C3AED", lw=1.4)
    ax4.axhline(0, color="black", lw=0.8, ls="--")
    ax4.axhline(1, color="green", lw=0.8, ls=":")
    ax4.set_title("Rolling 30-Day Sharpe Ratio", fontweight="bold")
    ax4.set_ylabel("Sharpe")
    ax4.grid(True, alpha=0.3)

    fig.suptitle("Strategy Performance Report", fontsize=15, fontweight="bold", y=1.01)
    plt.savefig(PLOT_PATH, bbox_inches="tight", dpi=150)
    plt.close()
    print(f"[report] Chart saved → {PLOT_PATH}")


def _shade_regions(ax, dates, mask: pd.Series, color: str, alpha: float, label: str) -> None:
    """Fill contiguous True regions of `mask` as background spans on `ax`."""
    in_region  = False
    start_date = None
    labelled   = False
    for date, flag in zip(dates, mask):
        if flag and not in_region:
            in_region  = True
            start_date = date
        elif not flag and in_region:
            kw = dict(color=color, alpha=alpha)
            if not labelled:
                kw["label"] = label
                labelled    = True
            ax.axvspan(start_date, date, **kw)
            in_region = False
    if in_region:
        kw = dict(color=color, alpha=alpha)
        if not labelled:
            kw["label"] = label
        ax.axvspan(start_date, dates.iloc[-1], **kw)
