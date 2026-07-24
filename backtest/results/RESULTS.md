# Backtest results

Symbol: **ES=F** | Daily window: 2005-01-01 to 2026-07-01 | Intraday: 5-minute bars, trailing ~60 days (Yahoo intraday cap).

Prop rules: $25,000 start | 1% fixed risk/trade | 10% max drawdown = account closed | $2/side commission | 1-point adverse slippage. No lookahead; fills at next bar's open; stop assumed filled before target.

| Strategy | Cat | Trades | Net % | CAGR % | Sharpe | MaxDD % | Win % | PF | Prop status | Final $ |
|---|---|--:|--:|--:|--:|--:|--:|--:|---|--:|
| Buy & Hold 1 contract (reference) | benchmark | 1 | 126.7 | 3.88 | - | 23.95 | - | - | n/a (unsized) | 56674.0 |
| Time-Series Momentum (252d) | trend | 15 | 3.95 | 0.18 | 0.08 | 10.28 | 26.7 | 1.5 | FAILED (DD breach) | 25987.0 |
| MA Crossover 50/200 | trend | 16 | 12.51 | 0.55 | 0.19 | 10.03 | 31.2 | 2.26 | FAILED (DD breach) | 28126.0 |
| MA Crossover 20/100 | trend | 19 | -9.87 | -0.48 | -0.22 | 10.47 | 10.5 | 0.28 | FAILED (DD breach) | 22533.0 |
| MA Crossover 10/50 | trend | 66 | -5.13 | -0.24 | -0.05 | 10.17 | 30.3 | 0.85 | FAILED (DD breach) | 23718.0 |
| MA Trend Following (200) | trend | 35 | 18.79 | 0.8 | 0.27 | 10.44 | 31.4 | 1.97 | FAILED (DD breach) | 29698.0 |
| Donchian Breakout 20/10 (Turtle) | breakout | 26 | -10.04 | -0.49 | -0.31 | 10.32 | 19.2 | 0.46 | FAILED (DD breach) | 22491.0 |
| Keltner Channel Breakout | breakout | 20 | -0.58 | -0.03 | 0.01 | 10.23 | 25.0 | 0.96 | FAILED (DD breach) | 24855.0 |
| Supertrend (10,3) | trend | 19 | -8.03 | -0.39 | -0.27 | 10.2 | 21.1 | 0.28 | FAILED (DD breach) | 22994.0 |
| Volatility Breakout (ATR) | breakout | 72 | -9.61 | -0.47 | -0.34 | 10.19 | 47.2 | 0.65 | FAILED (DD breach) | 22598.0 |
| RSI(2) MR 10/90 | mean-rev | 367 | -1.02 | -0.05 | -0.01 | 10.96 | 60.8 | 0.99 | FAILED (DD breach) | 24746.0 |
| RSI(2) MR 5/95 | mean-rev | 188 | -6.37 | -0.31 | -0.17 | 10.17 | 56.9 | 0.83 | FAILED (DD breach) | 23409.0 |
| Bollinger Band MR | mean-rev | 43 | -8.16 | -0.4 | -0.24 | 10.15 | 62.8 | 0.58 | FAILED (DD breach) | 22961.0 |
| Z-Score MR (20,2) | mean-rev | 170 | -2.45 | -0.12 | -0.02 | 10.01 | 63.5 | 0.96 | FAILED (DD breach) | 24388.0 |
| Bollinger Squeeze Breakout | breakout | 44 | -9.47 | -0.46 | -0.27 | 10.4 | 43.2 | 0.55 | FAILED (DD breach) | 22631.0 |
| NR7 Breakout | breakout | 80 | -10.22 | -0.5 | -0.38 | 10.22 | 31.2 | 0.58 | FAILED (DD breach) | 22444.0 |
| Inside Bar Breakout | breakout | 42 | -10.12 | -0.5 | -0.5 | 10.12 | 28.6 | 0.31 | FAILED (DD breach) | 22470.0 |
| Previous Day High Breakout | breakout | 51 | -10.21 | -0.5 | -0.51 | 10.21 | 35.3 | 0.42 | FAILED (DD breach) | 22447.0 |
| Previous Day Low Breakdown | breakout | 42 | -10.22 | -0.5 | -0.54 | 10.35 | 23.8 | 0.28 | FAILED (DD breach) | 22445.0 |
| Weekly High Breakout | breakout | 51 | -9.2 | -0.45 | -0.32 | 10.27 | 43.1 | 0.57 | FAILED (DD breach) | 22701.0 |
| Weekly Low Breakdown | breakout | 20 | -9.6 | -0.47 | -0.46 | 10.04 | 25.0 | 0.15 | FAILED (DD breach) | 22599.0 |
| Monthly High Breakout | breakout | 83 | -10.15 | -0.5 | -0.19 | 10.15 | 44.6 | 0.77 | FAILED (DD breach) | 22462.0 |
| Monthly Low Breakdown | breakout | 31 | -5.54 | -0.27 | -0.1 | 10.23 | 32.3 | 0.71 | FAILED (DD breach) | 23614.0 |
| Gap Fill (fade) | gap | 22 | 4.27 | 0.19 | 0.12 | 6.17 | 50.0 | 1.36 | SURVIVED | 26068.0 |
| Gap and Go | gap | 12 | -8.05 | -0.39 | -0.13 | 9.45 | 33.3 | 0.22 | SURVIVED | 22988.0 |
| Day-of-Week Effect | seasonal | 79 | -10.05 | -0.49 | -0.51 | 10.05 | 38.0 | 0.47 | FAILED (DD breach) | 22487.0 |
| Turn-of-the-Month | seasonal | 46 | -8.02 | -0.39 | -0.34 | 10.84 | 47.8 | 0.56 | FAILED (DD breach) | 22995.0 |
| Month-End Effect | seasonal | 144 | -6.88 | -0.33 | -0.2 | 10.08 | 50.0 | 0.81 | FAILED (DD breach) | 23279.0 |
| Holiday Effect | seasonal | 58 | -9.5 | -0.46 | -0.32 | 10.09 | 44.8 | 0.54 | FAILED (DD breach) | 22626.0 |
| Volatility Scaling | overlay | 48 | 20.32 | 0.86 | 0.3 | 10.39 | 29.2 | 1.94 | FAILED (DD breach) | 30080.0 |
| ATR Volatility Filter | overlay | 24 | -9.82 | -0.48 | -0.32 | 10.27 | 16.7 | 0.43 | FAILED (DD breach) | 22545.0 |
| ADX Trend Filter | overlay | 14 | -8.55 | -0.42 | -0.26 | 10.19 | 21.4 | 0.19 | FAILED (DD breach) | 22862.0 |
| Relative Volume Filter | overlay | 26 | -3.43 | -0.16 | -0.06 | 10.27 | 23.1 | 0.78 | FAILED (DD breach) | 24143.0 |
| Volume Breakout Confirmation | overlay | 25 | -10.08 | -0.49 | -0.32 | 10.16 | 20.0 | 0.38 | FAILED (DD breach) | 22481.0 |
| Hurst Exponent Regime Filter | overlay | 148 | -3.03 | -0.14 | -0.04 | 10.21 | 52.7 | 0.95 | FAILED (DD breach) | 24242.0 |
| Opening Range Breakout 5m | intraday | 19 | -8.44 | -36.06 | -4.51 | 10.19 | 15.8 | 0.27 | FAILED (DD breach) | 22890.0 |
| Opening Range Breakout 15m | intraday | 26 | -8.59 | -36.61 | -4.02 | 10.2 | 19.2 | 0.41 | FAILED (DD breach) | 22852.0 |
| Opening Range Breakout 30m | intraday | 31 | -7.79 | -33.73 | -3.74 | 10.07 | 19.4 | 0.47 | FAILED (DD breach) | 23052.0 |
| Opening Range Breakout 60m | intraday | 46 | -7.98 | -34.41 | -2.34 | 10.17 | 30.4 | 0.63 | FAILED (DD breach) | 23005.0 |
| Opening Range Reversal (30m) | intraday | 66 | -9.82 | -40.79 | -4.64 | 10.08 | 54.5 | 0.56 | FAILED (DD breach) | 22546.0 |
| Initial Balance Breakout (1h) | intraday | 46 | -7.98 | -34.41 | -2.34 | 10.17 | 30.4 | 0.63 | FAILED (DD breach) | 23005.0 |
| VWAP Mean Reversion | intraday | 56 | -9.62 | -40.15 | -4.16 | 10.32 | 42.9 | 0.54 | FAILED (DD breach) | 22594.0 |
| VWAP Trend | intraday | 38 | -6.74 | -29.8 | -3.28 | 10.2 | 28.9 | 0.44 | FAILED (DD breach) | 23316.0 |
| Overnight Range Breakout | intraday | 21 | -8.92 | -37.74 | -5.47 | 10.11 | 14.3 | 0.26 | FAILED (DD breach) | 22771.0 |
| Overnight Range Mean Reversion | intraday | 133 | 0.98 | 5.08 | 0.33 | 9.74 | 46.6 | 1.02 | SURVIVED | 25246.0 |
| Cross-Sectional Momentum | momentum | 0 | - | - | - | - | - | - | NOT APPLICABLE | - |
| Pairs Trading / Statistical Arbitrage | stat-arb | 0 | - | - | - | - | - | - | NOT APPLICABLE | - |

_See README.md for methodology, assumptions, and per-strategy interpretation._
