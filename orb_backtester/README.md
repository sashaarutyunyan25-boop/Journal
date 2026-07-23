# ORB Backtester — Nasdaq-100 (NQ / NAS100), 15-minute bars

An **honest** backtester for the Opening Range Breakout strategy. The goal is
not an impressive number — it is a truthful one. If the strategy has no edge,
the report says so, loudly, and applies pre-committed kill criteria.

> **Beyond ORB:** this now includes a full multi-strategy test framework
> (each strategy = one function) with an autocorrelation diagnostic and a
> random-entry benchmark. See **[STRATEGY_TESTS.md](STRATEGY_TESTS.md)** and
> [`results_log.md`](results_log.md). Batch 1: 16 strategies × 3 timeframes,
> **0 passed** — consistent with NQ intraday being a random walk.

## Quick start

```bash
pip install -r requirements.txt
python orb_backtester.py                        # 15m, 865-trade multi-year run
python orb_backtester.py --interval 30m         # 30m (aggregated from 15m)
python orb_backtester.py --interval 60m         # 60m (aggregated from 15m)
python orb_backtester.py --csv my_nq.csv        # use your own bars
python fetch_dukascopy.py --from 2020 --to 2026 # rebuild the multi-year 15m CSV
```

By default the 15m run uses the **committed multi-year sample**
(`data/ndx_15m_dukascopy.csv`, 865 trades over 2020–2026). Pass `--refresh` to
use the live 60-day Yahoo feed instead. Outputs are named per timeframe so runs
don't clobber each other: a full report to stdout, `output/trades_<tf>.csv`
(per-trade log), and `output/equity_curve_<tf>.png` (equity + drawdown plot).

## The result — 15m, 865 trades, 6.5 years (2020–2026)

**REJECT.** On a large, multi-year sample the strategy has **no reliable edge**
under realistic costs — a wafer-thin gross edge that costs eat to nothing.

| Metric | Strategy 15m | @ 2× slippage | Nasdaq-100 buy & hold |
|---|---|---|---|
| Trades | 865 | 865 | — |
| Win rate | 57.9% | 56.8% | — |
| Profit factor | **1.07** | **1.00** | — |
| Expectancy / trade | +$25.70 | **+$0.34** | — |
| Net profit | +22.2% | +0.3% | +231% |
| Annualised | 3.1% | 0.05% | 20.1% |
| Max drawdown | −10.3% | −15.8% | −36.9% |
| Return / \|drawdown\| | 0.30 | 0.00 | 0.54 |

Verdict — three of four pre-committed kill criteria fail:

- ❌ Profit factor 1.07 < 1.2
- ❌ Loses to Nasdaq buy-and-hold risk-adjusted (0.30 vs 0.54)
- ❌ Max drawdown 10.3% breaches a ~10% prop limit
- ✅ "Survives" 2× slippage — but only by collapsing to **profit factor 1.001
  and +0.3% total over 6.5 years**, i.e. exactly breakeven

The strategy makes **3.1%/yr while simply holding the index makes 20%/yr**. It
looks less bad on drawdown only because 2020/2022 hammered buy-and-hold — but
on the return-per-unit-of-drawdown that matters, it still loses. Double the
slippage and the entire 6.5-year profit vanishes. That cost-fragility is the
tell: **there is no edge here, just noise inside the spread.**

(Smaller-sample cross-checks agree: the live 60-day 15m Yahoo window gives PF
0.65; the 606-trade 1h/730d Yahoo window gives PF 1.03 → 0.97 at 2× slippage.
Every sample size lands in the same place — no edge.)

## Performance by market condition (regime analysis)

Fair question: maybe the strategy only works in *certain* conditions. So the
run classifies every session — causally, from **prior-session** data only — by
trend (close vs 200-session SMA) and volatility (20-session realized vol,
median split), and reports the strategy in each bucket. **All** buckets are
shown, never just the flattering one.

| Bucket | Trades | Win% | PF | Expectancy | Net% |
|---|---|---|---|---|---|
| Bull trend | 556 | 57.0% | 1.06 | +$22.80 | +12.7% |
| Bear trend | 309 | 59.6% | 1.09 | +$30.92 | +9.6% |
| High vol | 425 | 56.9% | 1.02 | +$8.54 | +3.6% |
| Low vol | 440 | 58.9% | 1.12 | +$42.28 | +18.6% |
| **Long only** | 479 | 59.7% | **1.15** | **+$49.84** | +23.9% |
| **Short only** | 386 | 55.7% | **0.99** | **−$4.26** | −1.6% |

The one economically-sensible pattern: **the whole edge is in longs; shorts are
a losing coin-flip after costs.** That is what you'd expect from a market that
rose ~230% over the window — long breakouts rode the tailwind, shorts fought it.
But that is *riding the bull market*, which buy-and-hold harvests far better
(a long-only ORB still makes ~4–5%/yr vs the index's 20%/yr). It is a property
of *this era's uptrend*, not a timing edge — and even the best cell (PF 1.15–1.18
in the 2×2) sits **below the 1.2 bar** and would be fragile at 2× costs.

**Why I don't declare a winner:** across ~10 buckets, one or two look good by
pure chance. Selecting the best in-sample bucket and re-reporting it as "the
strategy" is optimisation — the exact self-deception this project warns against.
The honest use of this table is to form a *hypothesis* (e.g. "with-trend / long
breakouts") and test it on **new, out-of-sample** data — not to bank the
in-sample number. Chart: `output/regime_expectancy_15m.png`.

**Bottom line unchanged: REJECT.** The full strategy is a cost-fragile
breakeven; its only real tilt (long-with-trend) is just beta the index gives you
more cheaply.

## Walk-forward + timeframe sweep (15m / 30m / 60m)

To test the hypothesis honestly, the run applies the **fixed, pre-specified**
rule *"long breakouts, only with the trend (prior close > 200-session SMA)"* out
of sample: train on the first 60% of the timeline, test on the last 40% it was
never derived from. No parameters are fitted, so this is a pure persistence
test. Higher timeframes are aggregated from the 15m bars, anchored at 09:30, so
the opening range stays a genuine opening bar (`--interval 30m` / `60m`).

**Full-strategy verdict by timeframe (2020–2026, ~800 trades each):**

| TF | Trades | PF | PF @2× slip | Max DD | Beats B&H risk-adj? | Kill-criteria |
|---|---|---|---|---|---|---|
| 15m | 865 | 1.07 | 1.00 | −10.3% | no (0.30 vs 0.54) | REJECT (3/4 fail) |
| 30m | 821 | **1.13** | 1.07 | **−5.1%** | **yes (0.81 vs 0.55)** | REJECT (only PF<1.2) |
| 60m | 708 | 1.05 | **0.98** | −10.4% | no (0.10 vs 0.55) | REJECT (4/4 fail) |

**Walk-forward of the "long + with-trend" rule — in-sample → out-of-sample PF:**

| TF | In-sample PF | Out-of-sample PF | What it means |
|---|---|---|---|
| 15m | 1.10 | 1.15 | holds, but never clears 1.2 |
| 30m | 1.24 | 1.10 | **decays** out of sample |
| 60m | 1.28 | **0.87** | **collapses** — loses money OOS |

This is the decisive, honest finding. The rule that looked best in-sample on
60m (PF 1.28) **loses money out-of-sample (0.87)** — the classic overfit
signature. And the three timeframes disagree with each other: the same rule
*holds* on 15m, *decays* on 30m, and *breaks* on 60m. A durable edge does not
behave like that; **noise does.** 30m scoring best on the full-sample criteria
is itself timeframe-selection luck (the pattern is non-monotonic, and its OOS
rule still only reaches 1.10). No timeframe produces a rule that clears PF 1.2
out of sample, and every version underperforms simply holding the index
(1–4%/yr vs ~20%/yr). **REJECT holds on 15m, 30m, and 60m.**

All three equity curves on one shared date axis:
`output/equity_curves_all_timeframes.png` (built by `plot_timeframes.py`). It
shows 30m as the smoothest line, 60m the flattest laggard, and 15m the choppiest
— none of them a curve you'd trade. Per-timeframe artifacts:
`output/{trades,equity_curve,regime_expectancy}_{15m,30m,60m}.*`.

**Why the base strategy is marginal (structural):** the take-profit is `1.0 × R`
(the opening-range size), but the stop is the *full opposite side* of the range —
which sits **more** than `1R` away from an entry that only triggers *after*
price has already closed beyond the range. So average risk is larger than
average reward (~R). The 57.9% win rate roughly offsets that unfavourable
payoff to produce a tiny gross edge — but "tiny gross edge" is precisely what
realistic costs are designed to expose. Commission + slippage total ~22% of
equity over the run at 1× and ~42% at 2×; doubling slippage erases the entire
6.5-year profit. An edge that lives or dies on the size of the spread is not an
edge.

## Why this is believable, not a bug

Per the brief, a suspiciously good result (200%+, 70%+ win rate, smooth curve)
would mean a bug. This is the opposite: a 57.9% win rate, PF ~1.07, and a choppy
equity curve full of painful drawdowns that ends the run in a −10% hole. It
under-performs simply holding the index by a wide margin. Nothing here looks
too good — it passes the smell test for realism, and the trade math was
hand-audited (see any row in `output/trades_15m.csv`).

## Methodology & correctness guarantees

- **No lookahead.** A breakout is confirmed only on a bar's **close**; the fill
  is the **next bar's open**. Entry decisions never use future data.
- **Conservative intrabar.** If one bar spans both stop and target, the **stop**
  is assumed to fill first.
- **Costs are mandatory.** $2.00/side commission ($4 round trip) + 1.0 point
  adverse slippage on entry *and* exit. A sensitivity pass doubles slippage.
- **No optimisation.** The baseline config is run once, exactly as written.
  Change one parameter at a time in the `Config` block for robustness checks —
  never grid-search for the best combination.
- **No compounding.** Position size uses fixed *starting* equity so results are
  not flattered by exponential growth.

All parameters live in the `Config` dataclass at the top of
`orb_backtester.py`.

## Data sources

Two free, no-key sources, both at NQ price scale:

1. **Dukascopy** (default for 15m) — the "US 100 Tech Index" CFD
   (`usatechidxusd`), which serves **years** of intraday history. This is what
   makes the 865-trade, 2020–2026 sample possible. Rebuild it any time with:

   ```bash
   python fetch_dukascopy.py --from 2020 --to 2026 --out data/ndx_15m_dukascopy.csv
   ```

   (Requires Node.js; it shells out to the `dukascopy-node` CLI, merges the
   years, and filters to the NY regular session.)

2. **Yahoo `^NDX`** — the actual Nasdaq-100 index, but sub-hourly history is
   **capped at ~60 days** (older requests 422). Used for the `--refresh` 15m/5m
   live run and the 1h/730-day cross-check. `^NDX` (~20k–30k) trades at NQ
   scale, so the spec's cost model ($20/point, 0.25 tick, 1-point slippage)
   applies directly.

**Honesty caveats.** The multi-year Dukascopy series is a **CFD bid** proxy for
NAS100 (not exchange NQ futures), and its index history is **patchy on some
days** — the 865 trades come from ~1,058 present sessions out of ~1,650 possible
over the span. Missing sessions shrink the sample but each *present* session is
internally complete (a full 09:30–16:00 set of 15m bars), so they add noise, not
directional bias. For a definitive study, feed an exchange-quality multi-year NQ
export via `--csv` (columns: `timestamp,open,high,low,close`; timestamp tz-aware,
or UTC epoch seconds/ms). Every metric, cost, and the verdict scale to any
sample size.

## Strategy rules implemented (baseline)

- Session: New York 09:30–16:00 ET (DST-aware via `America/New_York`).
- Opening range: 09:30–09:45; high/low locked at 09:45. On the 15m timeframe
  this is a single bar (the 09:30 bar); on 5m it is three bars. The bar count
  is derived from the interval, so the rule is unchanged across timeframes.
- Entry: first bar to **close** beyond OR_High (long) / OR_Low (short); fill at
  next bar's open. One trade per session, no re-entries, no entries after 15:30.
- Stop: full opposite side of the range (OR_Low for longs, OR_High for shorts).
- Take profit: `entry ± 1.0 × R`, where `R = OR_High − OR_Low`.
- Forced exit: flatten at the session's last bar close if neither hit.
- Sizing: 1% of starting equity risked per trade.

## Files

- `orb_backtester.py` — the backtester + CONFIG + reporting. Runnable directly.
- `data_loader.py` — Yahoo fetch, per-timeframe cache, and user-CSV loader.
- `fetch_dukascopy.py` — builds the multi-year 15m CSV from Dukascopy (Node).
- `data/ndx_15m_dukascopy.csv` — committed 2020–2026 15m sample (865 trades).
- `data/ndx_15m.csv`, `data/ndx_5m.csv`, `data/ndx_1h.csv` — Yahoo caches (UTC).
- `output/trades_<tf>.csv`, `output/equity_curve_<tf>.png` — generated outputs.
- `output/regime_expectancy_<tf>.png` — expectancy by market-condition bucket.
