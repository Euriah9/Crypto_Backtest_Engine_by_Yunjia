# ============================================================
# config.py  –  Central configuration for the backtest project
# ============================================================

# --- Universe ---
SYMBOLS = [
    "BTC/USDT", "ETH/USDT", "SOL/USDT",
    "XRP/USDT", "DOGE/USDT", "BNB/USDT",
    "ADA/USDT", "AVAX/USDT", "LINK/USDT", "DOT/USDT",
]

# --- Exchange ---
# Kraken is US-accessible and has no geo-restrictions.
# Other US-friendly options: "coinbase", "kraken"
# Switch back to "binance" if running outside the US.
EXCHANGE_ID     = "kraken"

# --- Data ---
LOOKBACK_DAYS   = 365          # how many daily bars to fetch
TIMEFRAME       = "1d"

# --- Cache ---
# Cached CSVs live in data/  (one file per symbol, e.g. data/BTC.csv)
# CACHE_REFRESH_HOUR: re-fetch only after this UTC hour on the current day.
# Daily candles close at 00:00 UTC, so anything after 01:00 UTC is safe.
CACHE_DIR           = "data"
CACHE_REFRESH_HOUR  = 1        # UTC hour after which today's cache is stale

# --- Strategy: factor windows & weights ---
MOMENTUM_WINDOW  = 7           # look-back window for momentum & volume rolling mean
VOLUME_WEIGHT    = 1.0         # weight on z_volume_ratio in composite score
MR_WINDOW        = 7           # mean-reversion: short-term return look-back (days)
MR_WEIGHT        = 0.5         # weight on z_mean_reversion (negative = contrarian)
TOP_N            = 2           # number of coins held each day

# --- Strategy: regime filter ---
# The market is "bullish" when BTC's fast MA > slow MA.
# In a bear regime the strategy goes flat (100 % cash).
REGIME_FAST_MA   = 20          # fast moving-average window (days)
REGIME_SLOW_MA   = 60          # slow moving-average window (days)

# --- Strategy: volatility targeting ---
# Target annualised portfolio volatility.  Position sizes are scaled so
# that realised vol stays close to this level regardless of market conditions.
VOL_TARGET       = 0.25        # 25 % annualised target volatility
VOL_WINDOW       = 14          # rolling window for realised vol estimate (days)
VOL_MAX_LEVERAGE = 1.0         # cap leverage at 1x (no borrowing)

# --- Backtest ---
INITIAL_CASH    = 100_000      # USD
FEE_RATE        = 0.001        # 0.10 % per trade (Kraken taker), one-way
SLIPPAGE_RATE   = 0.0005       # 0.05 % adverse price move on execution

# --- Annualisation ---
TRADING_DAYS    = 365          # crypto trades every day

# --- Output ---
OUTPUT_DIR      = "output"
EQUITY_CSV      = f"{OUTPUT_DIR}/equity_curve.csv"
PLOT_PATH       = f"{OUTPUT_DIR}/performance.png"
