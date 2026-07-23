# Strategy test results log

Fixed rules: 1% risk/trade, $2/side + 1pt slippage, one trade/session, 2020–2026 ^NDX/NAS100. Kill: PF<1.2, loses to B&H risk-adjusted, DD>8%, dies at 2× slippage, or fails the random-entry benchmark (<95th pct). Min sample 800 trades.

| Strategy | TF | N | Win% | PF | PF2× | Net% | maxDD | B&H ann | Rand pct | Verdict | Rationale |
|---|---|---|---|---|---|---|---|---|---|---|---|
| atr_extreme_fade | 15m | 1 | 0% | 0.00 | 0.00 | -1% | -1% | +3265417234% | 0 | INSUFFICIENT-N | climax bar reverts |
| atr_extreme_fade | 30m | 3 | 0% | 0.00 | 0.00 | -2% | -2% | +29% | 8 | INSUFFICIENT-N | climax bar reverts |
| atr_extreme_fade | 60m | 7 | 14% | 0.13 | 0.12 | -5% | -5% | +16% | 6 | INSUFFICIENT-N | climax bar reverts |
| atr_high_breakout | 15m | 429 | 60% | 1.11 | 1.05 | +17% | -10% | +18% | 98 | INSUFFICIENT-N | breakouts work in high vol |
| atr_high_breakout | 30m | 412 | 58% | 1.21 | 1.14 | +23% | -5% | +18% | 99 | INSUFFICIENT-N | breakouts work in high vol |
| atr_high_breakout | 60m | 361 | 55% | 1.18 | 1.11 | +13% | -8% | +18% | 96 | INSUFFICIENT-N | breakouts work in high vol |
| atr_low_reversion | 15m | 457 | 44% | 0.90 | 0.85 | -9% | -13% | +17% | 36 | INSUFFICIENT-N | reversion works in low vol |
| atr_low_reversion | 30m | 455 | 40% | 0.85 | 0.79 | -12% | -16% | +17% | 32 | INSUFFICIENT-N | reversion works in low vol |
| atr_low_reversion | 60m | 414 | 34% | 0.76 | 0.69 | -13% | -14% | +17% | 28 | INSUFFICIENT-N | reversion works in low vol |
| bollinger_fade | 15m | 243 | 44% | 0.72 | 0.66 | -9% | -13% | +21% | 18 | INSUFFICIENT-N | 2-sigma band reverts |
| bollinger_fade | 30m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| bollinger_fade | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| consec_down_reversal | 15m | 848 | 44% | 0.74 | 0.70 | -50% | -54% | +24% | 0 | REJECT | streak exhaustion reverts |
| consec_down_reversal | 30m | 724 | 46% | 0.83 | 0.78 | -22% | -31% | +24% | 18 | INSUFFICIENT-N | streak exhaustion reverts |
| consec_down_reversal | 60m | 411 | 46% | 0.78 | 0.72 | -13% | -14% | +24% | 28 | INSUFFICIENT-N | streak exhaustion reverts |
| donchian_break | 15m | 738 | 50% | 1.03 | 0.95 | +5% | -13% | +20% | 83 | INSUFFICIENT-N | channel breakout (Turtle) |
| donchian_break | 30m | 222 | 54% | 1.05 | 0.93 | +1% | -5% | +19% | 73 | INSUFFICIENT-N | channel breakout (Turtle) |
| donchian_break | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| ema_pullback | 15m | 508 | 53% | 1.10 | 1.04 | +8% | -10% | +14% | 90 | INSUFFICIENT-N | pullback to EMA in uptrend |
| ema_pullback | 30m | 258 | 52% | 1.22 | 1.10 | +5% | -3% | +15% | 88 | INSUFFICIENT-N | pullback to EMA in uptrend |
| ema_pullback | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| engulfing_at_level | 15m | 354 | 30% | 0.89 | 0.81 | -27% | -47% | +21% | 38 | INSUFFICIENT-N | engulfing AT a level |
| engulfing_at_level | 30m | 242 | 38% | 0.99 | 0.90 | -2% | -33% | +24% | 84 | INSUFFICIENT-N | engulfing AT a level |
| engulfing_at_level | 60m | 121 | 31% | 0.52 | 0.47 | -33% | -33% | +22% | 12 | INSUFFICIENT-N | engulfing AT a level |
| engulfing_naked | 15m | 809 | 31% | 0.94 | 0.86 | -31% | -57% | +24% | 42 | REJECT | engulfing, no level (control) |
| engulfing_naked | 30m | 666 | 36% | 0.90 | 0.83 | -37% | -50% | +24% | 43 | INSUFFICIENT-N | engulfing, no level (control) |
| engulfing_naked | 60m | 372 | 40% | 0.74 | 0.68 | -45% | -50% | +22% | 44 | INSUFFICIENT-N | engulfing, no level (control) |
| failed_breakout_sweep | 15m | 725 | 43% | 0.73 | 0.66 | -102% | -106% | +20% | 2 | INSUFFICIENT-N | liquidity sweep reverts |
| failed_breakout_sweep | 30m | 678 | 41% | 0.72 | 0.66 | -96% | -96% | +20% | 1 | INSUFFICIENT-N | liquidity sweep reverts |
| failed_breakout_sweep | 60m | 585 | 40% | 0.72 | 0.67 | -77% | -82% | +20% | 1 | INSUFFICIENT-N | liquidity sweep reverts |
| first_hour_break | 15m | 778 | 53% | 1.04 | 0.98 | +8% | -14% | +20% | 89 | INSUFFICIENT-N | initial-balance extension |
| first_hour_break | 30m | 741 | 54% | 1.10 | 1.04 | +17% | -9% | +20% | 96 | INSUFFICIENT-N | initial-balance extension |
| first_hour_break | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| gap_and_go | 15m | 364 | 20% | 0.83 | 0.74 | -37% | -48% | +24% | 32 | INSUFFICIENT-N | large gaps run |
| gap_and_go | 30m | 364 | 26% | 1.01 | 0.90 | +2% | -35% | +24% | 72 | INSUFFICIENT-N | large gaps run |
| gap_and_go | 60m | 363 | 29% | 0.89 | 0.79 | -19% | -36% | +24% | 57 | INSUFFICIENT-N | large gaps run |
| gap_fill | 15m | 811 | 40% | 1.05 | 0.96 | +10% | -16% | +20% | 95 | REJECT | gaps fill toward prior close |
| gap_fill | 30m | 789 | 39% | 0.99 | 0.90 | -2% | -16% | +20% | 85 | INSUFFICIENT-N | gaps fill toward prior close |
| gap_fill | 60m | 766 | 34% | 0.82 | 0.75 | -36% | -38% | +20% | 22 | INSUFFICIENT-N | gaps fill toward prior close |
| ibs_reversion | 15m | 856 | 46% | 0.75 | 0.72 | -54% | -58% | +24% | 0 | REJECT | close near extreme reverts |
| ibs_reversion | 30m | 816 | 47% | 0.83 | 0.78 | -30% | -34% | +24% | 6 | REJECT | close near extreme reverts |
| ibs_reversion | 60m | 635 | 49% | 0.85 | 0.80 | -17% | -21% | +24% | 34 | INSUFFICIENT-N | close near extreme reverts |
| inside_bar_break | 15m | 553 | 52% | 0.79 | 0.72 | -48% | -53% | +20% | 12 | INSUFFICIENT-N | inside-bar compression expands |
| inside_bar_break | 30m | 335 | 53% | 1.09 | 1.00 | +9% | -10% | +20% | 96 | INSUFFICIENT-N | inside-bar compression expands |
| inside_bar_break | 60m | 187 | 52% | 1.38 | 1.25 | +12% | -4% | +20% | 99 | INSUFFICIENT-N | inside-bar compression expands |
| last_hour_momentum | 15m | 851 | 50% | 1.08 | 0.97 | +9% | -7% | +24% | 77 | REJECT | MOC imbalance drift |
| last_hour_momentum | 30m | 851 | 50% | 1.08 | 0.97 | +9% | -7% | +24% | 76 | REJECT | MOC imbalance drift |
| last_hour_momentum | 60m | 851 | 45% | 0.75 | 0.66 | -28% | -28% | +24% | 14 | REJECT | MOC imbalance drift |
| lunch_reversion | 15m | 493 | 50% | 0.95 | 0.89 | -5% | -13% | +24% | 56 | INSUFFICIENT-N | thin-liquidity lunch reverts |
| lunch_reversion | 30m | 419 | 45% | 0.80 | 0.75 | -16% | -19% | +22% | 22 | INSUFFICIENT-N | thin-liquidity lunch reverts |
| lunch_reversion | 60m | 232 | 42% | 0.70 | 0.65 | -13% | -14% | +22% | 12 | INSUFFICIENT-N | thin-liquidity lunch reverts |
| ma_crossover | 15m | 190 | 49% | 0.99 | 0.89 | -0% | -4% | +20% | 71 | INSUFFICIENT-N | trend follow (control) |
| ma_crossover | 30m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| ma_crossover | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| monthly_open_bias | 15m | 968 | 41% | 0.95 | 0.91 | -10% | -28% | +24% | 42 | REJECT | monthly open = bias line |
| monthly_open_bias | 30m | 968 | 42% | 0.90 | 0.86 | -18% | -34% | +24% | 20 | REJECT | monthly open = bias line |
| monthly_open_bias | 60m | 962 | 40% | 0.89 | 0.85 | -19% | -41% | +24% | 16 | REJECT | monthly open = bias line |
| nr7_breakout | 15m | 815 | 57% | 0.78 | 0.67 | -76% | -88% | +20% | 41 | REJECT | volatility contraction expands |
| nr7_breakout | 30m | 437 | 57% | 0.89 | 0.77 | -17% | -21% | +20% | 95 | INSUFFICIENT-N | volatility contraction expands |
| nr7_breakout | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| open_to_close | 15m | 1044 | 46% | 1.07 | 1.03 | +5% | -9% | +24% | 98 | REJECT | intraday beta (control) |
| open_to_close | 30m | 1044 | 46% | 1.07 | 1.03 | +5% | -9% | +24% | 97 | REJECT | intraday beta (control) |
| open_to_close | 60m | 1044 | 46% | 1.07 | 1.03 | +5% | -9% | +24% | 96 | REJECT | intraday beta (control) |
| orb_breakout | 15m | 865 | 58% | 1.07 | 1.00 | +20% | -11% | +20% | 98 | REJECT | breakouts continue (control, known reject) |
| orb_breakout | 30m | 821 | 57% | 1.13 | 1.06 | +30% | -5% | +20% | 100 | REJECT | breakouts continue (control, known reject) |
| orb_breakout | 60m | 708 | 54% | 1.06 | 0.99 | +9% | -10% | +20% | 97 | INSUFFICIENT-N | breakouts continue (control, known reject) |
| orb_fade | 15m | 817 | 36% | 0.85 | 0.79 | -72% | -103% | +20% | 6 | REJECT | failed breakouts revert |
| orb_fade | 30m | 779 | 37% | 0.79 | 0.73 | -86% | -95% | +20% | 0 | INSUFFICIENT-N | failed breakouts revert |
| orb_fade | 60m | 680 | 41% | 0.79 | 0.74 | -57% | -66% | +20% | 0 | INSUFFICIENT-N | failed breakouts revert |
| outlier_bar_fade | 15m | 46 | 15% | 0.71 | 0.63 | -9% | -14% | +22% | 34 | INSUFFICIENT-N | outlier bar reverts |
| outlier_bar_fade | 30m | 29 | 14% | 0.42 | 0.37 | -11% | -11% | +22% | 26 | INSUFFICIENT-N | outlier bar reverts |
| outlier_bar_fade | 60m | 16 | 19% | 0.75 | 0.67 | -3% | -6% | +14% | 55 | INSUFFICIENT-N | outlier bar reverts |
| outside_bar_reversal | 15m | 770 | 31% | 0.95 | 0.87 | -25% | -50% | +24% | 50 | INSUFFICIENT-N | outside-bar reversal |
| outside_bar_reversal | 30m | 543 | 40% | 0.96 | 0.88 | -12% | -44% | +24% | 76 | INSUFFICIENT-N | outside-bar reversal |
| outside_bar_reversal | 60m | 225 | 41% | 0.86 | 0.79 | -13% | -23% | +21% | 48 | INSUFFICIENT-N | outside-bar reversal |
| pct_drop_reversal | 15m | 387 | 45% | 0.77 | 0.73 | -22% | -28% | +23% | 6 | INSUFFICIENT-N | sharp drop bounces |
| pct_drop_reversal | 30m | 368 | 44% | 0.79 | 0.75 | -18% | -21% | +23% | 27 | INSUFFICIENT-N | sharp drop bounces |
| pct_drop_reversal | 60m | 339 | 42% | 0.74 | 0.70 | -19% | -22% | +23% | 22 | INSUFFICIENT-N | sharp drop bounces |
| pd_hl_breakout | 15m | 839 | 47% | 0.99 | 0.95 | -1% | -28% | +24% | 64 | REJECT | prior-day extremes break |
| pd_hl_breakout | 30m | 815 | 46% | 0.97 | 0.92 | -5% | -20% | +24% | 50 | REJECT | prior-day extremes break |
| pd_hl_breakout | 60m | 794 | 47% | 1.04 | 0.98 | +5% | -10% | +24% | 82 | INSUFFICIENT-N | prior-day extremes break |
| pd_hl_rejection | 15m | 444 | 43% | 0.70 | 0.66 | -45% | -46% | +24% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| pd_hl_rejection | 30m | 400 | 44% | 0.71 | 0.68 | -35% | -36% | +23% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| pd_hl_rejection | 60m | 329 | 41% | 0.57 | 0.54 | -39% | -40% | +21% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| pin_bar_at_level | 15m | 833 | 19% | 1.02 | 0.91 | +11% | -40% | +24% | 82 | REJECT | pin bar at a level |
| pin_bar_at_level | 30m | 768 | 23% | 0.99 | 0.90 | -4% | -38% | +24% | 66 | INSUFFICIENT-N | pin bar at a level |
| pin_bar_at_level | 60m | 542 | 31% | 0.87 | 0.79 | -41% | -48% | +24% | 34 | INSUFFICIENT-N | pin bar at a level |
| prior_week_hl_break | 15m | 710 | 42% | 0.90 | 0.85 | -13% | -18% | +23% | 24 | INSUFFICIENT-N | prior-week extremes break |
| prior_week_hl_break | 30m | 692 | 41% | 0.91 | 0.86 | -9% | -16% | +23% | 38 | INSUFFICIENT-N | prior-week extremes break |
| prior_week_hl_break | 60m | 667 | 42% | 1.00 | 0.94 | +0% | -6% | +23% | 63 | INSUFFICIENT-N | prior-week extremes break |
| range_expansion_inside | 15m | 139 | 56% | 1.00 | 0.93 | +0% | -7% | +21% | 74 | INSUFFICIENT-N | expansion after inside day |
| range_expansion_inside | 30m | 126 | 52% | 0.96 | 0.90 | -1% | -8% | +21% | 66 | INSUFFICIENT-N | expansion after inside day |
| range_expansion_inside | 60m | 108 | 49% | 0.82 | 0.76 | -4% | -8% | +21% | 33 | INSUFFICIENT-N | expansion after inside day |
| round_number_fade | 15m | 827 | 47% | 0.92 | 0.88 | -27% | -32% | +24% | 22 | REJECT | round levels hold |
| round_number_fade | 30m | 818 | 48% | 0.96 | 0.92 | -10% | -19% | +24% | 48 | REJECT | round levels hold |
| round_number_fade | 60m | 796 | 49% | 0.93 | 0.88 | -16% | -25% | +24% | 42 | INSUFFICIENT-N | round levels hold |
| rsi2 | 15m | 1044 | 42% | 0.90 | 0.85 | -20% | -24% | +24% | 30 | REJECT | oversold/overbought revert |
| rsi2 | 30m | 1041 | 38% | 0.82 | 0.76 | -32% | -35% | +24% | 7 | REJECT | oversold/overbought revert |
| rsi2 | 60m | 939 | 36% | 0.80 | 0.73 | -21% | -24% | +24% | 30 | REJECT | oversold/overbought revert |
| weekly_open_bias | 15m | 736 | 37% | 0.92 | 0.88 | -11% | -18% | +24% | 28 | INSUFFICIENT-N | weekly open = bias line |
| weekly_open_bias | 30m | 735 | 37% | 0.91 | 0.87 | -12% | -17% | +24% | 23 | INSUFFICIENT-N | weekly open = bias line |
| weekly_open_bias | 60m | 730 | 37% | 0.95 | 0.90 | -7% | -20% | +24% | 43 | INSUFFICIENT-N | weekly open = bias line |

## Summary

- Runs: 102 (33 strategies × 3 timeframes).
- PASS: 0   REJECT: 26   INSUFFICIENT-N (<800 trades): 68   NO TRADES: 8
- See output/top10/ for the 10 strongest, each graphed across timeframes with a buy-and-hold overlay, and output/top10/RANKING.md.
