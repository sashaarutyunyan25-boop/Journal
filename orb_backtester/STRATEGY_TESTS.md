# Strategy test framework & Batch 1 results

This extends the ORB work into the full **strategy test list**. The design
follows the brief exactly: one shared engine, **each strategy is a function**
(`strategies.py`), fixed rules for everyone, and every result judged on
**consistency across timeframes / years / regimes and against a random-entry
benchmark** — not on finding the best configuration.

## How it's built (a new strategy = a new function)

- `engine.py` — the shared engine. Fixes what must be identical for a fair
  comparison: 1% risk/trade (no compounding, with a realistic 10× leverage cap),
  $2/side commission + 1.0 pt adverse slippage each way, signal-on-close /
  fill-next-open, conservative stop-first intrabar exits, one trade/session.
  Also: metrics, buy-and-hold, the random-entry Monte-Carlo, and the kill
  criteria.
- `strategies.py` — one function per strategy, `f(session, ctx) -> Signal|None`.
  Add a strategy by writing a function and adding one line to `REGISTRY`.
- `run_tests.py` — runs any/all strategies across timeframes, writes a console
  report, an equity curve **with buy-and-hold overlay** per strategy
  (`output/eq/`), and `results_log.md`.
- `diagnostic_autocorr.py` — test-list item **#96**, run first.

Run: `python run_tests.py` (all), `python run_tests.py --only rsi2 --tfs 15m`.

## Diagnostic #96 first (it steers everything)

**NQ/NAS100 intraday is a random walk.** Pooled within-session lag-1
autocorrelation is ≈ 0 at every timeframe (15m 0.003, 30m −0.010, 60m 0.014)
and the Hurst exponent is ≈ 0.467 — a whisper of mean-reversion, essentially
0.5 — **consistent across 15m/30m/60m**. Implication, stated before testing:
raw price-dynamics strategies (momentum *and* mean-reversion) should be thin to
useless; any survivor must come from levels/calendar/flow, not autocorrelation.
Expect ~90% failures.

## The random-entry benchmark (Test 4 — the one that matters)

For each strategy we keep every real trade's **session and its stop/target
distances** (the risk geometry) but **randomize entry timing and direction**,
200 times, to build a distribution of outcomes. If the strategy's real P&L sits
inside that distribution, the "edge" is just drift + variance with that risk
geometry — not a signal. A strategy must land **≥ 95th percentile** to pass this
check. This single test caught a lookahead bug: `last_hour_momentum` looked
great (PF 1.77) until the benchmark and a code audit showed it was reading the
entry bar's own close; fixed, it collapses to PF 1.08 at the 77th percentile —
i.e. no better than a coin flip.

## Results (33 strategies × 15m/30m/60m = 99+ runs)

**PASS: 0. REJECT: 26. INSUFFICIENT-N (<800 trades): 68. NO TRADES: 8.**

Full numbers in [`results_log.md`](results_log.md); per-strategy equity curves
(with buy-and-hold overlay) in `output/eq/`.

### The 10 strongest (graphed across timeframes + buy-and-hold)

Ranked by mean profit factor over timeframes with ≥300 trades, tie-broken by
random-entry percentile (`output/top10/`, `RANKING.md`):

| # | Strategy | mean PF | rand pct | max N | note |
|---|---|---|---|---|---|
| 1 | atr_high_breakout | 1.165 | 98 | 429 | ORB filtered to high-vol days; best PF but n<800 |
| 2 | ema_pullback | 1.105 | 90 | 508 | long-only pullback = bull-market beta |
| 3 | orb_breakout | 1.084 | 98 | 865 | long-biased breakout beta |
| 4 | open_to_close | 1.074 | 97 | 1044 | pure intraday long beta (control) |
| 5 | first_hour_break | 1.069 | 93 | 778 | initial-balance breakout |
| 6 | donchian_break | 1.027 | 83 | 738 | channel breakout |
| 7 | pd_hl_breakout | 1.001 | 66 | 839 | ~breakeven |
| 8–10 | last_hour_momentum, pin_bar_at_level, outside_bar_reversal | <1.0 | <65 | — | losing after costs |

**Even the "strongest" don't clear the bar.** #1 (atr_high_breakout) is the only
one whose PF touches ~1.2 — and only on 30m, with **412 trades (below the 800
minimum)**, and it still returns ~+20% vs buy-and-hold's +231%. It's the
economically-sensible result (breakouts do least-badly in high-volatility
regimes, matching diagnostic #96), but it is *not* a validated edge — it's an
under-powered, sub-benchmark hint. Ranks 2–5 are long-in-a-bull-market beta:
they beat the coin-flip random benchmark only because being long beat a random
direction in a rising market, and all still lose to simply holding the index.

The pattern, read the way the brief asks (consistency, not cherry-picking):

- **Nothing clears the bar on any timeframe.** Not one strategy has PF ≥ 1.2
  while also beating buy-and-hold risk-adjusted and keeping drawdown ≤ 8%.
- **Most sit at or below random entry.** `pd_hl_rejection` is at the 0th
  percentile (worse than *every* random entry), `rsi2` 30th, `ibs_reversion`
  0–34th, `orb_fade` 0–6th. These are anti-edges: the signal actively hurts.
- **The few that beat random are just beta.** `orb_breakout` (98th) and
  `open_to_close` (98th) beat random-*direction* entries only because being
  **long in a 2020–2026 bull market** beats a coin flip on direction. Both still
  post PF ≈ 1.07, lose to buy-and-hold, and breach the drawdown limit. Beating
  random via a long bias in a rising market is not a timing edge.
- **Consistency confirms it's noise.** Where a strategy looks least-bad on one
  timeframe it fades on the others; nothing holds across 15m/30m/60m *and*
  years. That is the signature of noise, exactly as predicted by #96.

**Conclusion for Batch 1: no edge survives.** This is the correct, expected
outcome, and it's now backed by a random-walk diagnostic and a random-entry
null model rather than opinion.

## Honest limitations / blocked items

- **No volume data** in the free multi-year index feed. Sections 7 (volume &
  order flow: CVD, RVOL, absorption, delta) and 33–35 (volume profile VAH/VAL/
  POC) **cannot be tested faithfully** and are not faked with a volumeless
  "VWAP". They're marked blocked pending a volume-bearing NQ feed.
- Data is a **CFD bid proxy** for NAS100 with some missing sessions (documented
  in the main README), fine for null-testing but not tick-exact.
- Dynamic-exit strategies (e.g. exit-on-VWAP-touch) are approximated with fixed
  levels; noted per strategy.

## Not yet done (future batches, same framework)

Calendar/forced-flow (Section 6: turn-of-month, FOMC, OPEX, day-of-week) needs
date logic but is high-value because it is hardest to arbitrage. Cross-asset
(Section 9) needs ES/DXY/yields data. Volume/order-flow needs a volume feed.
Each is a new function in `strategies.py` — the project doesn't grow, the
registry does.
