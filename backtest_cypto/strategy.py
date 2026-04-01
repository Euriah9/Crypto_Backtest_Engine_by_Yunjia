# ============================================================
# strategy.py  –  Multi-factor model with regime filter & vol targeting
# ============================================================
"""
Three enhancements over the baseline momentum + volume strategy:

1. REGIME FILTER
   Before any coin selection, check whether BTC's fast MA is above its
   slow MA (bullish) or below (bearish).  In a bear regime the strategy
   returns an empty DataFrame, which tells the backtester to sit in cash.
   This single filter is the biggest drawdown reducer in bear markets.

2. MULTI-FACTOR SCORING  (mean reversion added)
   Composite score = z_momentum
                   + VOLUME_WEIGHT  * z_volume_ratio
                   - MR_WEIGHT      * z_mr             ← new, contrarian

   z_mr is the z-score of the short-term (MR_WINDOW day) return.
   Subtracting it penalises coins that are extremely overbought
   relative to their peers, improving entry timing.

3. VOLATILITY TARGETING  (per-coin position sizing)
   Each selected coin gets a weight proportional to 1 / realised_vol
   rather than a fixed equal share.  The weights are then rescaled so
   the expected portfolio vol equals VOL_TARGET.  A leverage cap
   (VOL_MAX_LEVERAGE) ensures we never go above 100 % invested.

   Economic rationale: low-vol coins get a larger allocation because
   each dollar of exposure contributes less risk, and vice versa.
   The portfolio vol stays stable across calm and turbulent regimes.
"""

import pandas as pd
import numpy as np
from config import (
    MOMENTUM_WINDOW, VOLUME_WEIGHT,
    MR_WINDOW, MR_WEIGHT,
    TOP_N,
    REGIME_FAST_MA, REGIME_SLOW_MA,
    VOL_TARGET, VOL_WINDOW, VOL_MAX_LEVERAGE,
    TRADING_DAYS,
)


# ──────────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────────

def select_coins(df: pd.DataFrame) -> pd.DataFrame:
    """
    Full strategy pipeline: regime check → factor scoring → vol sizing.

    Parameters
    ----------
    df : combined OHLCV DataFrame
         required columns: datetime, symbol, close, volume

    Returns
    -------
    pd.DataFrame
        One row per (datetime, selected symbol).
        Extra columns: score, vol_weight (position size fraction 0-1),
        regime (1 = bullish, 0 = cash).

        Bear-regime days are excluded from the returned DataFrame —
        backtest.py detects missing dates and treats them as cash.
    """
    df = df.copy().sort_values(["symbol", "datetime"]).reset_index(drop=True)

    df = _add_regime(df)
    df = _add_factors(df)
    df = _add_vol_estimate(df)

    # Drop warm-up NaNs (need all factors present)
    df = df.dropna(subset=["momentum", "volume_ratio", "mr_return", "realised_vol"]).copy()

    # Cross-sectional z-scores (within each date)
    df = _cross_sectional_zscore(df, "momentum",     "z_momentum")
    df = _cross_sectional_zscore(df, "volume_ratio", "z_volume_ratio")
    df = _cross_sectional_zscore(df, "mr_return",    "z_mr")

    # Composite score — mean reversion is contrarian so subtracted
    df["score"] = (
          df["z_momentum"]
        + VOLUME_WEIGHT * df["z_volume_ratio"]
        - MR_WEIGHT     * df["z_mr"]
    )

    # Select top-N and compute vol-targeted weights, one date at a time.
    # _select_and_weight returns an empty-but-columned DataFrame on bear days,
    # so pd.concat across dates always has a consistent schema.
    results = []
    for _, day_df in df.sort_values(["datetime", "score"], ascending=[True, False]).groupby("datetime", group_keys=False):
        results.append(_select_and_weight(day_df))

    if not results:
        return pd.DataFrame(columns=["datetime", "symbol", "vol_weight", "regime", "score"])

    selected = pd.concat(results, ignore_index=True)

    # Keep only bullish days (bear days have regime=0, drop them so
    # backtest.py's date-index approach cleanly identifies cash periods)
    selected = selected[selected["regime"] == 1].reset_index(drop=True)

    return selected


# ──────────────────────────────────────────────────────────────────
# Step 1 – Regime filter
# ──────────────────────────────────────────────────────────────────

def _add_regime(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add a 'regime' column (1 = bullish, 0 = bear) based on BTC MAs.

    BTC is the market barometer.  On any date where BTC's REGIME_FAST_MA
    MA is below its REGIME_SLOW_MA MA the entire universe is marked as
    bear-regime so the backtester goes to cash.
    """
    btc = df[df["symbol"] == "BTC"][["datetime", "close"]].copy()
    btc["ma_fast"] = btc["close"].rolling(REGIME_FAST_MA, min_periods=REGIME_FAST_MA).mean()
    btc["ma_slow"] = btc["close"].rolling(REGIME_SLOW_MA, min_periods=REGIME_SLOW_MA).mean()
    btc["regime"]  = (btc["ma_fast"] > btc["ma_slow"]).astype(int)

    df = df.merge(btc[["datetime", "regime"]], on="datetime", how="left")
    return df


# ──────────────────────────────────────────────────────────────────
# Step 2 – Factor construction
# ──────────────────────────────────────────────────────────────────

def _add_factors(df: pd.DataFrame) -> pd.DataFrame:
    """Compute momentum, volume ratio, and mean-reversion factors."""

    # Momentum: medium-term trend signal
    df["momentum"] = df.groupby("symbol")["close"].transform(
        lambda c: c.pct_change(periods=MOMENTUM_WINDOW)
    )

    # Volume ratio: today's volume vs rolling mean (activity surge signal)
    df["volume_mean"] = df.groupby("symbol")["volume"].transform(
        lambda v: v.rolling(MOMENTUM_WINDOW, min_periods=MOMENTUM_WINDOW).mean()
    )
    df["volume_ratio"] = df["volume"] / df["volume_mean"]

    # Mean reversion: short-term return (high = overbought → will be penalised)
    df["mr_return"] = df.groupby("symbol")["close"].transform(
        lambda c: c.pct_change(periods=MR_WINDOW)
    )

    return df


# ──────────────────────────────────────────────────────────────────
# Step 3 – Realised volatility
# ──────────────────────────────────────────────────────────────────

def _add_vol_estimate(df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute each coin's annualised realised volatility over VOL_WINDOW days.
    This is used later to size positions inversely to risk.
    """
    df["daily_ret"] = df.groupby("symbol")["close"].transform(
        lambda c: c.pct_change()
    )
    df["realised_vol"] = df.groupby("symbol")["daily_ret"].transform(
        lambda r: r.rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std() * np.sqrt(TRADING_DAYS)
    )
    return df


# ──────────────────────────────────────────────────────────────────
# Step 4 – Selection + vol-targeted weighting (per date)
# ──────────────────────────────────────────────────────────────────

def _select_and_weight(day_df: pd.DataFrame) -> pd.DataFrame:
    """
    Applied to each date's DataFrame (already sorted by score desc).

    1. If regime == 0 (bear): return a correctly-columned empty DataFrame
       so pd.concat across dates never sees a schema mismatch.
    2. Select top-N coins.
    3. Assign vol-targeted weights:
         raw_weight_i  = 1 / realised_vol_i          (risk-parity seed)
         portfolio_vol = sqrt( sum(w_i^2 * vol_i^2) )  (assuming 0 corr, conservative)
         scalar        = VOL_TARGET / portfolio_vol
         scalar        = min(scalar, VOL_MAX_LEVERAGE)
         final_weight_i = raw_weight_i * scalar / sum(raw_weights)
    """
    # Bear regime → return empty frame WITH columns so concat stays consistent
    if day_df["regime"].iloc[0] == 0:
        return day_df.iloc[0:0].copy()   # zero rows, all columns preserved

    top = day_df.head(TOP_N).copy()

    # Inverse-vol weights
    inv_vol  = 1.0 / top["realised_vol"].clip(lower=1e-6)
    w        = inv_vol / inv_vol.sum()                      # normalise to sum=1

    # Expected portfolio vol under zero-correlation assumption (conservative)
    port_vol = np.sqrt((w.values ** 2 * top["realised_vol"].values ** 2).sum())

    # Scale to hit VOL_TARGET, cap at VOL_MAX_LEVERAGE
    scalar   = min(VOL_TARGET / port_vol, VOL_MAX_LEVERAGE) if port_vol > 0 else 1.0

    top["vol_weight"] = w * scalar     # fraction of portfolio per coin
    top["regime"]     = 1
    return top


# ──────────────────────────────────────────────────────────────────
# Utility
# ──────────────────────────────────────────────────────────────────

def _cross_sectional_zscore(df: pd.DataFrame, col: str, out: str) -> pd.DataFrame:
    """Standardise `col` within each date (cross-sectionally)."""
    def _z(s: pd.Series) -> pd.Series:
        std = s.std()
        return (s - s.mean()) / std if std > 0 else s * 0.0

    df[out] = df.groupby("datetime")[col].transform(_z)
    return df
