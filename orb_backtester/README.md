# ORB Backtester — Nasdaq-100 (NQ / NAS100), 5-minute bars

An **honest** backtester for the Opening Range Breakout strategy. The goal is
not an impressive number — it is a truthful one. If the strategy has no edge,
the report says so, loudly, and applies pre-committed kill criteria.

## Quick start

```bash
pip install -r requirements.txt
python orb_backtester.py                 # baseline, exactly as specified, once
python orb_backtester.py --refresh       # re-download fresh 5m data
python orb_backtester.py --csv my_nq.csv # use your own 5m CSV
```

Outputs: a full report to stdout, `output/trades.csv` (per-trade log),
`output/equity_curve.png` (equity + drawdown plot).

## The result (baseline run, as of the committed data cache)

**REJECT.** The strategy has no edge under realistic costs.

| Metric | Strategy | Nasdaq-100 buy & hold |
|---|---|---|
| Trades | 60 | — |
| Win rate | 48.3% | — |
| Profit factor | **0.70** | — |
| Expectancy / trade | **−$146** | — |
| Net profit | −8.77% | +6.45% |
| Annualised return | −32% | +30% |
| Max drawdown | −12.9% | −8.0% |
| Return / \|drawdown\| | −2.50 | 3.81 |

All four pre-committed kill criteria fail: profit factor < 1.2, loses to
buy-and-hold on a risk-adjusted basis, drawdown breaches a ~10% prop limit, and
it does not survive doubled slippage (PF 0.68). Exit mix: 40% take-profit,
45% stop, 15% timeout.

**Why it loses (structural, not bad luck):** the take-profit is `1.0 × R` (the
opening-range size), but the stop is the *full opposite side* of the range —
which sits **more** than `1R` away from an entry that only triggers *after*
price has already closed beyond the range. So average risk (~65–180 pts) is
larger than average reward (~R). A ~1:1.3 risk/reward with a ~48% hit rate is a
losing system before costs, and costs push it further under. This is a real
property of the rules, and exactly the kind of "boring, negative" answer the
project was built to surface.

## Why this is believable, not a bug

Per the brief, a suspiciously good result (200%+, 70%+ win rate, smooth curve)
would mean a bug. This result is the opposite: ~48% win rate, PF < 1, a
grinding-down equity curve. It passes the smell test for realism. The math was
also hand-audited (see the first trade in `output/trades.csv`).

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

## Data & its limitation (read this)

Data is the **actual Nasdaq-100 index `^NDX`** pulled from Yahoo Finance at
5-minute resolution, regular trading hours only. `^NDX` (~27k–30k) trades at the
same price scale as NQ futures, so the spec's NQ cost model ($20/point, 0.25
tick, 1-point slippage) applies directly, and it is literally "the index
itself" named in the brief.

**Free 5-minute history is capped at ~60 calendar days.** The backtest therefore
runs on ~60 trading days (~60 trades). That is a **small sample**: the
annualised figures are extrapolations with high variance and should be read as
indicative, not statistically firm. The verdict labels a "pass" as *"not yet
rejected"* rather than *"proven"* for this reason. To evaluate properly, feed a
multi-year NQ 5-minute export via `--csv` (columns:
`timestamp,open,high,low,close`; timestamp tz-aware or UTC epoch seconds).

## Strategy rules implemented (baseline)

- Session: New York 09:30–16:00 ET (DST-aware via `America/New_York`).
- Opening range: 09:30–09:45 (three 5-min bars); high/low locked at 09:45.
- Entry: first bar to **close** beyond OR_High (long) / OR_Low (short); fill at
  next bar's open. One trade per session, no re-entries, no entries after 15:30.
- Stop: full opposite side of the range (OR_Low for longs, OR_High for shorts).
- Take profit: `entry ± 1.0 × R`, where `R = OR_High − OR_Low`.
- Forced exit: flatten at the session's last bar close if neither hit.
- Sizing: 1% of starting equity risked per trade.

## Files

- `orb_backtester.py` — the backtester + CONFIG + reporting. Runnable directly.
- `data_loader.py` — Yahoo 5m fetch, CSV cache, and user-CSV loader.
- `data/ndx_5m.csv` — cached 5-minute bars (UTC) for reproducibility.
- `output/trades.csv`, `output/equity_curve.png` — generated outputs.
