# ============================================================
# data_fetch.py  –  Fetch OHLCV data with smart per-symbol caching
# ============================================================
"""
Solve problem:

1. Unnecessary re-fetching
   Daily candles only change once per day (at 00:00 UTC).  Fetching on
   every run wastes time and burns through rate limits.

   Caching strategy
   ----------------
   Each symbol is stored as  data/BTC.csv,  data/ETH.csv, etc.
   On each run, _needs_refresh() checks two conditions:
     a) The file does not exist yet.                    → fetch
     b) The file is from a previous UTC date AND the
        current UTC hour >= CACHE_REFRESH_HOUR (default 1).  → fetch
   Otherwise the cached file is read directly.          → skip fetch

   This means:
   - First run of the day (after 01:00 UTC): fetches fresh data once.
   - All subsequent runs that same day: reads from cache instantly.
   - Re-running during backtesting / debugging: fast than before.

Requirements:  pip install ccxt pandas
"""

import os
import time
from datetime import datetime, timezone

import pandas as pd
import ccxt

from config import (
    SYMBOLS, LOOKBACK_DAYS, TIMEFRAME,
    EXCHANGE_ID, CACHE_DIR, CACHE_REFRESH_HOUR,
)

OHLCV_COLS = ["datetime", "symbol", "open", "high", "low", "close", "volume"]


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------

def load_all_data() -> pd.DataFrame:
    """
    Return a combined OHLCV DataFrame for all symbols in config.SYMBOLS.

    Each symbol is loaded from cache if fresh, otherwise fetched from
    the exchange and written to cache before being returned.

    Returns
    -------
    pd.DataFrame  –  columns: datetime, symbol, open, high, low, close, volume
    """
    os.makedirs(CACHE_DIR, exist_ok=True)

    # Only connect to the exchange if at least one symbol needs refreshing
    exchange  = None
    frames    = []
    refreshed = 0

    for symbol in SYMBOLS:
        cache_path = _cache_path(symbol)

        if _needs_refresh(cache_path):
            if exchange is None:                   # lazy-connect once
                exchange = _build_exchange()
            try:
                df = _fetch_ohlcv(exchange, symbol)
                df.to_csv(cache_path, index=False)
                print(f"[data_fetch] Fetched & cached  {symbol:12s}  "
                      f"({len(df)} rows) → {cache_path}")
                refreshed += 1
                time.sleep(exchange.rateLimit / 1000)
            except Exception as exc:
                print(f"[WARNING] Could not fetch {symbol}: {exc}")
                if os.path.exists(cache_path):
                    print(f"           Using stale cache for {symbol}.")
                else:
                    continue                        # no cache and no data → skip
        else:
            print(f"[data_fetch] Cache hit           {symbol:12s}  → {cache_path}")

        frames.append(pd.read_csv(cache_path, parse_dates=["datetime"]))

    if not frames:
        raise RuntimeError("No data available. Check connection or cache directory.")

    if refreshed == 0:
        print("[data_fetch] All symbols served from cache – no API calls made.")

    combined = (
        pd.concat(frames, ignore_index=True)
        .sort_values(["datetime", "symbol"])
        .reset_index(drop=True)
    )
    _validate(combined)
    print(f"[data_fetch] Ready: {len(combined):,} rows, "
          f"{combined['symbol'].nunique()} symbols, "
          f"{combined['datetime'].min().date()} → {combined['datetime'].max().date()}")
    return combined


# ------------------------------------------------------------------
# Cache helpers
# ------------------------------------------------------------------

def _cache_path(symbol: str) -> str:
    """Return the CSV path for a given symbol  e.g. data/BTC.csv"""
    ticker = symbol.split("/")[0]          # "BTC/USDT" → "BTC"
    return os.path.join(CACHE_DIR, f"{ticker}.csv")


def _needs_refresh(cache_path: str) -> bool:
    """
    Return True if the cache file is missing or stale.

    Staleness rule: the file was last written on a *previous* UTC date
    AND the current UTC hour is at or past CACHE_REFRESH_HOUR.
    This avoids re-fetching before the daily candle has fully closed.
    """
    if not os.path.exists(cache_path):
        return True

    now_utc       = datetime.now(timezone.utc)
    mtime_utc     = datetime.fromtimestamp(
        os.path.getmtime(cache_path), tz=timezone.utc
    )
    file_is_today = mtime_utc.date() == now_utc.date()
    past_refresh  = now_utc.hour >= CACHE_REFRESH_HOUR

    # Stale if: written on a previous day AND we're past the refresh hour
    return (not file_is_today) and past_refresh


# ------------------------------------------------------------------
# Exchange / fetch helpers
# ------------------------------------------------------------------

def _build_exchange() -> ccxt.Exchange:
    """
    Instantiate the exchange defined in config.EXCHANGE_ID.

    Kraken (default) is US-accessible and requires no API key for
    public OHLCV data.  Switching exchanges is a one-line config change.
    """
    exchange = getattr(ccxt, EXCHANGE_ID)({"enableRateLimit": True})
    exchange.load_markets()
    print(f"[data_fetch] Connected to {exchange.name}.")
    return exchange


def _fetch_ohlcv(exchange: ccxt.Exchange, symbol: str) -> pd.DataFrame:
    """
    Download up to LOOKBACK_DAYS daily bars and return a clean DataFrame.

    The current (incomplete) candle is always dropped so we never
    backtest on partial data.
    """
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe=TIMEFRAME, limit=LOOKBACK_DAYS)
    df    = pd.DataFrame(
        ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"]
    )
    df["symbol"]   = symbol.split("/")[0]
    df["datetime"] = (
        pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        .dt.normalize()
        .dt.tz_localize(None)
    )
    df = df.iloc[:-1]                      # drop incomplete current candle
    return df[OHLCV_COLS]


# ------------------------------------------------------------------
# Validation
# ------------------------------------------------------------------

def _validate(df: pd.DataFrame) -> None:
    """Raise or warn on obvious data quality issues."""
    missing = set(OHLCV_COLS) - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns after load: {missing}")

    null_pct = df[["close", "volume"]].isnull().mean()
    if (null_pct > 0.05).any():
        print(f"[WARNING] High null rate detected:\n{null_pct}")
