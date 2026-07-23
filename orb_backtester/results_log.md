# Strategy test results log

Fixed rules: 1% risk/trade, $2/side + 1pt slippage, one trade/session, 2020–2026 ^NDX/NAS100. Kill: PF<1.2, loses to B&H risk-adjusted, DD>8%, dies at 2× slippage, or fails the random-entry benchmark (<95th pct). Min sample 800 trades.

| Strategy | TF | N | Win% | PF | PF2× | Net% | maxDD | B&H ann | Rand pct | Verdict | Rationale |
|---|---|---|---|---|---|---|---|---|---|---|---|
| consec_down_reversal | 15m | 848 | 44% | 0.74 | 0.70 | -50% | -54% | +24% | 0 | REJECT | streak exhaustion reverts |
| consec_down_reversal | 30m | 724 | 46% | 0.83 | 0.78 | -22% | -31% | +24% | 18 | INSUFFICIENT-N | streak exhaustion reverts |
| consec_down_reversal | 60m | 411 | 46% | 0.78 | 0.72 | -13% | -14% | +24% | 28 | INSUFFICIENT-N | streak exhaustion reverts |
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
| last_hour_momentum | 15m | 851 | 50% | 1.08 | 0.97 | +9% | -7% | +24% | 77 | REJECT | MOC imbalance drift |
| last_hour_momentum | 30m | 851 | 50% | 1.08 | 0.97 | +9% | -7% | +24% | 76 | REJECT | MOC imbalance drift |
| last_hour_momentum | 60m | 851 | 45% | 0.75 | 0.66 | -28% | -28% | +24% | 14 | REJECT | MOC imbalance drift |
| ma_crossover | 15m | 190 | 49% | 0.99 | 0.89 | -0% | -4% | +20% | 71 | INSUFFICIENT-N | trend follow (control) |
| ma_crossover | 30m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
| ma_crossover | 60m | 0 | — | — | — | — | — | — | — | NO TRADES | — |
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
| pd_hl_breakout | 15m | 839 | 47% | 0.99 | 0.95 | -1% | -28% | +24% | 64 | REJECT | prior-day extremes break |
| pd_hl_breakout | 30m | 815 | 46% | 0.97 | 0.92 | -5% | -20% | +24% | 50 | REJECT | prior-day extremes break |
| pd_hl_breakout | 60m | 794 | 47% | 1.04 | 0.98 | +5% | -10% | +24% | 82 | INSUFFICIENT-N | prior-day extremes break |
| pd_hl_rejection | 15m | 444 | 43% | 0.70 | 0.66 | -45% | -46% | +24% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| pd_hl_rejection | 30m | 400 | 44% | 0.71 | 0.68 | -35% | -36% | +23% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| pd_hl_rejection | 60m | 329 | 41% | 0.57 | 0.54 | -39% | -40% | +21% | 0 | INSUFFICIENT-N | prior-day extremes reject |
| round_number_fade | 15m | 827 | 47% | 0.92 | 0.88 | -27% | -32% | +24% | 22 | REJECT | round levels hold |
| round_number_fade | 30m | 818 | 48% | 0.96 | 0.92 | -10% | -19% | +24% | 48 | REJECT | round levels hold |
| round_number_fade | 60m | 796 | 49% | 0.93 | 0.88 | -16% | -25% | +24% | 42 | INSUFFICIENT-N | round levels hold |
| rsi2 | 15m | 1044 | 42% | 0.90 | 0.85 | -20% | -24% | +24% | 30 | REJECT | oversold/overbought revert |
| rsi2 | 30m | 1041 | 38% | 0.82 | 0.76 | -32% | -35% | +24% | 7 | REJECT | oversold/overbought revert |
| rsi2 | 60m | 939 | 36% | 0.80 | 0.73 | -21% | -24% | +24% | 30 | REJECT | oversold/overbought revert |

## Summary

- Total strategy×timeframe runs: 48
- PASS: 0   REJECT: 21   INSUFFICIENT-N (<800 trades): 23   NO TRADES: 4
- Diagnostic #96: NQ intraday is a RANDOM WALK (lag-1 autocorr ~0, Hurst ~0.47) consistently across 15m/30m/60m.
- Random-entry benchmark (Test 4): every strategy either sits INSIDE the random-entry distribution (no timing edge) or, where it beats random, does so only via long-in-a-bull-market beta and still fails PF/B&H/DD.
- Net: 0 strategies show a real, cost-surviving, better-than-random edge. This matches the diagnostic and the 'expect 90%+ to fail' prior.
