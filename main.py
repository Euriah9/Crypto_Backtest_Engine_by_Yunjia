# ============================================================
# main.py  –  Entry point
# ============================================================
"""
Pipeline
--------
1. data_fetch   → fetch live OHLCV from public API
2. strategy     → score coins daily
3. backtest     → simulate equal-weight daily rebalancing with costs
4. report       → print research-grade metrics & save 4-panel chart

Run:
    pip install ccxt pandas numpy matplotlib
    python main.py
"""

import os
from data_fetch import load_all_data
from strategy   import select_coins
from backtest   import equity_curve
from report     import analyze_performance
from config     import OUTPUT_DIR, EQUITY_CSV


def main() -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 1. Fetch live data from Binance
    print("[main] Fetching market data …")
    combined_df = load_all_data()

    # 2. Score and select top-N coins each day
    print("[main] Running strategy …")
    selected_df = select_coins(combined_df)

    # 3. Simulate the portfolio
    print("[main] Running backtest …")
    equity_df = equity_curve(selected_df, combined_df)

    # 4. Report
    print("[main] Analysing performance …")
    metrics_df = analyze_performance(equity_df)

    # 5. Save outputs
    equity_df.to_csv(EQUITY_CSV, index=False)
    print(f"[main] Equity curve saved → {EQUITY_CSV}")


if __name__ == "__main__":
    main()
