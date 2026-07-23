# Strategy strength ranking

Strength = mean profit factor across timeframes with >=300 trades, tie-broken by mean random-entry percentile. Strategies with no timeframe reaching 300 trades are unranked (too few trades).

## Top 10 (graphed)

| # | Strategy | mean PF | mean rand pct | max N | any PASS? |
|---|---|---|---|---|---|
| 1 | atr_high_breakout | 1.165 | 98 | 429 | no |
| 2 | ema_pullback | 1.105 | 90 | 508 | no |
| 3 | orb_breakout | 1.084 | 98 | 865 | no |
| 4 | open_to_close | 1.074 | 97 | 1044 | no |
| 5 | first_hour_break | 1.069 | 93 | 778 | no |
| 6 | donchian_break | 1.027 | 83 | 738 | no |
| 7 | pd_hl_breakout | 1.001 | 66 | 839 | no |
| 8 | last_hour_momentum | 0.969 | 56 | 851 | no |
| 9 | pin_bar_at_level | 0.961 | 61 | 833 | no |
| 10 | outside_bar_reversal | 0.954 | 64 | 770 | no |

## Unranked (max sample < 300 trades)

- atr_extreme_fade (max n=7)
- range_expansion_inside (max n=139)
- bollinger_fade (max n=243)
- ma_crossover (max n=190)
- outlier_bar_fade (max n=46)
