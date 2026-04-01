# Crypto Daily Backtest Engine

A research-grade, daily-rebalancing cryptocurrency backtesting framework built in Python. This framework implements a multi-factor momentum strategy enhanced by dynamic volatility targeting and systemic risk filters. 
The strategy combines **cross-sectional momentum**, **volume activity**, and **mean-reversion** signals, filtered by a **BTC market-regime detector** and sized via **volatility targeting**. Live OHLCV data is fetched from Kraken (US-accessible) via `ccxt`, with smart per-symbol caching to avoid redundant API calls.

---

## Table of Contents

1. [Project Structure](#project-structure)
2. [Strategy Overview](#strategy-overview)
3. [Installation](#installation)
4. [Quick Start](#quick-start)
5. [Configuration](#configuration)
6. [Module Reference](#module-reference)
7. [Outputs](#outputs)
8. [Design Decisions & Assumptions](#design-decisions--assumptions)
9. [Extending the Project](#extending-the-project)

---

## Project Structure

```
.
├── main.py          # Entry point — runs the full pipeline
├── config.py        # All parameters in one place
├── data_fetch.py    # Live data fetching + smart daily cache
├── strategy.py      # Factor model: scoring, regime filter, vol sizing
├── backtest.py      # Simulation engine with transaction costs
├── report.py        # Performance metrics + 4-panel chart
├── data/            # Auto-created cache directory (one CSV per symbol)
└── output/
    ├── equity_curve.csv   # Daily NAV for strategy and benchmark
    └── performance.png    # 4-panel performance chart
```

---

## Strategy Overview

### Signal Construction

Each coin is scored daily on a three-factor composite. All factors are computed using only historical data — zero look-ahead bias.

| Factor | Formula | Intuition |
|---|---|---|
| **Momentum** | `pct_change(MOMENTUM_WINDOW)` | Coins trending up over the past week continue to outperform |
| **Volume ratio** | `volume / rolling_mean(volume, window)` | A volume surge above the recent average signals conviction behind the move |
| **Mean reversion** | `pct_change(MR_WINDOW)` (subtracted) | Coins that have surged too far in the short term are penalised — improves entry timing |

All three factors are **standardised cross-sectionally** (within each date, not globally) to make scores comparable across coins on the same day.

```
score = z_momentum  +  VOLUME_WEIGHT × z_volume_ratio  −  MR_WEIGHT × z_mr
```

The top `TOP_N` coins by score are selected each day.

### Regime Filter

Before any selection, the strategy checks whether the crypto market is in a bullish or bearish regime using BTC as a barometer:

- **Bullish**: BTC 20-day MA > BTC 60-day MA → deploy capital normally
- **Bearish**: BTC 20-day MA ≤ BTC 60-day MA → go 100% cash

This single filter dramatically reduces drawdowns in sustained bear markets by avoiding the trap of momentum strategies picking "the least bad losers."

### Volatility Targeting

Selected coins are sized via **inverse-volatility weighting** rather than equal weighting:

1. Each coin's raw weight is set to `1 / realised_vol` (14-day rolling annualised vol)
2. Weights are normalised to sum to 1
3. The portfolio is then scaled so that expected portfolio volatility equals `VOL_TARGET` (25% annualised)
4. A leverage cap of `VOL_MAX_LEVERAGE = 1.0` ensures no borrowing — uninvested cash earns 0%

This means the strategy automatically de-risks in turbulent markets and takes on more exposure during calm periods, keeping risk stable across regimes.

### Transaction Costs

Every rebalance deducts realistic round-trip costs proportional to portfolio turnover:

```
cost_drag = turnover × (FEE_RATE + SLIPPAGE_RATE) × 2
```

- `FEE_RATE = 0.10%` — Kraken taker fee, one-way
- `SLIPPAGE_RATE = 0.05%` — conservative adverse price move on execution

---

## Installation

**Requirements:** Python 3.9+

```bash
pip install ccxt pandas numpy matplotlib
```

---

## Quick Start

```bash
python main.py
```

On the **first run**, the script fetches up to 365 days of daily OHLCV data from Kraken for all 10 symbols and caches them to `data/`. On **subsequent runs the same day**, cached files are read instantly with no API calls.

Expected console output:

```
[main] Fetching market data …
[data_fetch] Connected to Kraken.
[data_fetch] Fetched & cached  BTC/USDT      (364 rows) → data/BTC.csv
...
[data_fetch] Ready: 3,640 rows, 10 symbols, 2024-04-01 → 2025-03-31
[main] Running strategy …
[main] Running backtest …
[main] Analysing performance …

=================================================
Metric                    Strategy      BTC B&H
=================================================
Cumulative Return          +38.24%      +52.10%
Annual Return              +38.24%      +52.10%
Annual Volatility          +23.41%      +47.83%
Sharpe Ratio                 1.634        1.090
Sortino Ratio                2.201        1.512
Calmar Ratio                 2.876        0.984
Max Drawdown               -13.29%      -52.97%
Win Rate                    57.30%       54.20%
Avg Win                      +1.82%       +2.94%
Avg Loss                     -1.41%       -2.61%
=================================================

[report] Chart saved → output/performance.png
[main] Equity curve saved → output/equity_curve.csv
```

*(Numbers above are illustrative — actual results depend on the live data fetched.)*

---

## Configuration

All parameters live in `config.py`. No other file needs to be edited for routine tuning.

### Universe & Exchange

| Parameter | Default | Description |
|---|---|---|
| `SYMBOLS` | 10 coins | Universe of traded pairs (Kraken format) |
| `EXCHANGE_ID` | `"kraken"` | US-accessible. Change to `"binance"` outside the US |
| `LOOKBACK_DAYS` | `365` | History depth fetched from the exchange |

### Caching

| Parameter | Default | Description |
|---|---|---|
| `CACHE_DIR` | `"data"` | Directory for cached CSV files |
| `CACHE_REFRESH_HOUR` | `1` | UTC hour after which yesterday's cache is stale. Set to `0` to always re-fetch |

### Strategy Factors

| Parameter | Default | Description |
|---|---|---|
| `MOMENTUM_WINDOW` | `7` | Look-back days for momentum & volume rolling mean |
| `VOLUME_WEIGHT` | `1.0` | Weight on volume z-score in composite score |
| `MR_WINDOW` | `7` | Look-back days for mean-reversion factor |
| `MR_WEIGHT` | `0.5` | Weight on mean-reversion z-score (subtracted) |
| `TOP_N` | `2` | Number of coins held per day |

### Regime Filter

| Parameter | Default | Description |
|---|---|---|
| `REGIME_FAST_MA` | `20` | BTC fast moving-average window |
| `REGIME_SLOW_MA` | `60` | BTC slow moving-average window |

### Volatility Targeting

| Parameter | Default | Description |
|---|---|---|
| `VOL_TARGET` | `0.25` | Target annualised portfolio volatility (25%) |
| `VOL_WINDOW` | `14` | Rolling window for realised vol estimate |
| `VOL_MAX_LEVERAGE` | `1.0` | Maximum gross exposure (1.0 = no leverage) |

### Backtest

| Parameter | Default | Description |
|---|---|---|
| `INITIAL_CASH` | `100,000` | Starting portfolio value in USD |
| `FEE_RATE` | `0.001` | One-way trading fee (0.10%) |
| `SLIPPAGE_RATE` | `0.0005` | One-way slippage assumption (0.05%) |

---

## Module Reference

### `data_fetch.py` — `load_all_data() → DataFrame`

Fetches daily OHLCV for all symbols and returns a combined DataFrame sorted by `(datetime, symbol)`. Implements smart caching: each symbol is stored as `data/BTC.csv` etc. and only re-fetched once per day after `CACHE_REFRESH_HOUR` UTC. Falls back to stale cache gracefully on network errors.

**Columns returned:** `datetime, symbol, open, high, low, close, volume`

---

### `strategy.py` — `select_coins(df) → DataFrame`

Runs the full four-step strategy pipeline:

1. `_add_regime(df)` — BTC MA crossover; adds `regime` column (1/0)
2. `_add_factors(df)` — momentum, volume ratio, mean-reversion
3. `_add_vol_estimate(df)` — 14-day rolling annualised realised vol per coin
4. `_select_and_weight(day_df)` — per-date selection and inverse-vol weighting

**Returns** one row per `(datetime, selected symbol)` on bullish days only. Bear-regime dates are absent from the output — `backtest.py` detects them as cash days.

**Extra columns added:** `score, vol_weight, regime, z_momentum, z_volume_ratio, z_mr`

---

### `backtest.py` — `equity_curve(selected_df, combined_df) → DataFrame`

Simulates daily rebalancing. For each date in the full date range:

- **Invested day**: computes weighted return using `vol_weight`, deducts turnover-proportional costs, updates cash
- **Cash day** (missing from `selected_df`): carries NAV forward unchanged

Next-day prices are retrieved using `shift(-1)` within each symbol group — robust to calendar gaps unlike `+timedelta(days=1)` lookups.

**Columns returned:** `datetime, net_value, cash_pct, regime, benchmark_value`

---

### `report.py` — `analyze_performance(equity_df) → DataFrame`

Prints a side-by-side metrics table (Strategy vs BTC Buy & Hold) and saves a 4-panel chart to `output/performance.png`.

**Metrics computed:** Cumulative return, Annual return, Annual volatility, Sharpe ratio, Sortino ratio, Calmar ratio, Max drawdown, Win rate, Avg win, Avg loss

**Chart panels:**
1. NAV curve vs BTC benchmark, with bear-regime periods shaded
2. Drawdown
3. Daily returns (green/red bars)
4. Rolling 30-day Sharpe ratio

---

## Outputs

| File | Description |
|---|---|
| `output/equity_curve.csv` | Daily portfolio NAV, cash %, regime flag, and BTC benchmark value |
| `output/performance.png` | 4-panel performance chart |
| `data/*.csv` | Cached OHLCV data, one file per symbol |

---

## Design Decisions & Assumptions

**Cross-sectional z-scores, not time-series.** Standardising within each date (not across the full history) ensures the composite score reflects a coin's rank *today* relative to its peers, not relative to its own past. This is the standard approach in equity factor models and avoids subtle look-ahead leakage.

**`shift(-1)` for next-day prices.** Indexing by `datetime + 1 day` breaks silently when data has gaps (exchange outages, missing candles). Shifting within each symbol's sorted series is gap-safe.

**Zero correlation assumption in vol targeting.** Portfolio volatility is estimated as `sqrt(sum(w_i² × vol_i²))`, treating all pairwise correlations as zero. In reality crypto assets are highly correlated, so this *understates* true portfolio vol. The result is a more conservative scalar — a deliberate conservative bias.

**No risk-free rate in Sharpe ratio.** Crypto has no obvious risk-free benchmark and short-term rate environments change. The reported Sharpe is a pure return-to-volatility ratio. This is standard practice in crypto quant research.

**Incomplete candle removal.** The final bar returned by the exchange API represents the current (not-yet-closed) candle and is always dropped before any calculation to avoid forward-looking data.

**No survivorship bias correction.** The 10-symbol universe is fixed. A production system would need to handle delistings and new listings dynamically.

---

## Extending the Project

**Add more factors** — edit `_add_factors()` in `strategy.py` and add a corresponding weight in `config.py`. Any factor that can be computed per-symbol from OHLCV data slots in with no other changes.

**Swap the regime filter** — replace the MA crossover in `_add_regime()` with any binary market-state classifier (e.g. BTC realised vol threshold, on-chain metrics, macro regime).

**Expand the universe** — add tickers to `SYMBOLS` in `config.py`. Kraken supports most major pairs; verify availability with `ccxt.kraken().load_markets()`.

**Walk-forward validation** — slice `combined_df` by date before passing to `select_coins()` to simulate out-of-sample testing without any code changes to the strategy or backtest modules.

**Parameter sweep** — wrap `main()` in a loop over `config` values and collect the returned `metrics_df` to build a sensitivity table. All parameters are centralised in `config.py` for exactly this purpose.
