# Trading-strategy backtest (prop-account rules)

A from-scratch, event-driven backtester that runs a large catalogue of classic
systematic strategies on a **single index-futures symbol** under a **prop-firm
challenge** rule-set, with realistic costs and a strict no-lookahead execution
model.

```
backtest/
├── data.py                 # Yahoo chart-API data layer (daily + intraday), CSV-cached
├── indicators.py           # causal technical indicators (ATR, RSI, ADX, Supertrend, VWAP, Hurst…)
├── engine.py               # event-driven engine + all prop rules + metrics  (config at top)
├── strategies_daily.py     # daily-bar strategy signal generators + REGISTRY
├── strategies_intraday.py  # 5-minute session-aware strategy generators + REGISTRY
├── run.py                  # orchestrates every run, writes results/
├── data/                   # cached OHLCV CSVs (pins the exact bars used)
└── results/                # results_*.csv + RESULTS.md (generated)
```

Run it:

```bash
pip install pandas numpy requests
cd backtest && python run.py            # uses cached CSVs
python run.py --refresh                 # re-pull data from Yahoo
```

## Instrument and why

The brief's parameters — **$2 per side**, **1 point** of slippage, **1 %** risk,
a **10 % trailing max drawdown**, and "a prop account would be closed at that
point" — are the standard **futures prop-challenge** vocabulary. Those numbers
only make sense for a *point-multiplier* instrument, not cash equity: on a
~$600 share, "1 point = $1" of slippage is ~100× the real spread and swamps a
1 %-risk position, whereas on an index future it is realistic.

So the backtest trades the **E-mini S&P 500 (`ES=F`)** price series with **Micro
E-mini (MES) economics**: **$5 per index point**, sized in **whole contracts**.
That is exactly the setup of a $25k micro prop account.

- **Daily** strategies: `ES=F` daily bars, **2005-01-03 → 2026-06-30** (~21 years, 5,432 bars).
- **Intraday** strategies: `ES=F` **5-minute** bars, a **trailing ~60 calendar
  days** (Yahoo caps intraday history at 60 days). Regular-trading-hours
  (09:30–16:00 ET) bars are used for opening-range / VWAP / initial-balance
  strategies; the overnight (non-RTH) bars feed the overnight-range strategies.

Data comes from Yahoo Finance's public chart API via `requests` (the only HTTP
client that works through this environment's egress proxy; `yfinance`/`curl_cffi`
and Stooq are both blocked). Every fetch is cached to `data/*.csv` so results are
reproducible from the committed bars. Note the intraday window is a *trailing* 60
days — a fresh `--refresh` pulls a different window, so the committed
`ES=F_5m_60d_pp.csv` is what these specific results were produced from.

## Prop-account rules (all configurable at the top of `engine.py`)

| Rule | Value |
|---|---|
| Starting balance | **$25,000** |
| Risk per trade | **1 %** of starting balance ($250), fixed, **no compounding** |
| Max drawdown | **10 %** ($2,500) trailing from equity peak → **account closed → FAILED** |
| Commission | **$2 per side, per contract** |
| Slippage | **1 index point**, adverse, on entry **and** exit |
| Point value | **$5 / point** (MES) |

### No lookahead

- A strategy decides **only from data available at bar *i*'s close**.
- Signal-based entries/exits fill at **bar *i+1*'s open**.
- Protective **stops and targets are resting orders** and fill **intrabar** on
  bar *i*. If one bar's range would trigger **both**, the **stop is assumed
  filled first** (worst case). A bar that **gaps through** the stop fills at the
  **open**, not the stop price.
- Drawdown is marked-to-market every bar; on a breach the open position is
  liquidated at that bar's close and no further trades are taken.

### Position sizing

`contracts = round( $250 / (stop_distance_points × $5) )`, with a **minimum of 1
contract** (you cannot trade less and still be in the strategy) and a notional
cap of `MAX_LEVERAGE × $25,000`. Stop distance defaults to `k × ATR(14)`.
Because the *k·ATR* stop both sizes the trade and acts as catastrophic
protection, mean-reversion families — which move against you before reverting —
use a **wider stop** (smaller size), set per family in `run.py::STOP_MULT`;
trend/breakout families use 2·ATR.

> **1 %-risk floor.** During volatility spikes (e.g. March 2020) `k·ATR` becomes
> very large, so even the minimum 1 contract can risk well above 1 %. That is a
> real property of trading a fixed-size micro on a small account, and it is why a
> few strategies show a max drawdown above 10 % — a fast move blew past the
> trailing limit within a single bar before liquidation.

## Strategy catalogue

All strategies from the brief are implemented, **except the two that cannot run
on a single symbol** (marked *NOT APPLICABLE* in the results):

- **Cross-Sectional Momentum** — needs a cross-section of assets to rank / trade long-short.
- **Pairs Trading / Statistical Arbitrage** — needs a second cointegrated asset to form a spread.

Parameter variants requested in the brief are tested explicitly: Opening-Range
lengths **5/15/30/60 min**, RSI(2) thresholds **10/90** and **5/95**, and several
moving-average pairs **10/50, 20/100, 50/200**.

Several list items are **filters / overlays** rather than complete standalone
systems. They are applied to a canonical base signal and labelled `overlay` with
the interpretation noted in the results `note` column:

| Item | Interpretation |
|---|---|
| Volatility Scaling | long-only 200-MA trend; the engine's ATR risk-sizing supplies the inverse-vol scaling |
| ATR Volatility Filter | Donchian breakout, taken only when ATR% sits in a moderate band |
| ADX Trend Filter | MA-crossover taken only when ADX(14) > 25 |
| Relative Volume Filter | Donchian breakout requiring relative volume > 1.5× |
| Volume Breakout Confirmation | Donchian breakout requiring volume above its 20-bar average |
| Hurst Regime Filter | trade a trend system when Hurst > 0.5, a mean-reversion system when < 0.5 |

**Donchian (Turtle)** is implemented as the base channel breakout with an ATR
stop and channel exit; the *pyramiding / "add to winners"* rule is **not**
modelled because the engine holds one position at a time (noted in results).

## How to read the results

`results/RESULTS.md` and `results/results_all.csv` hold the full table. Columns:
trades, net return %, CAGR %, Sharpe (annualised, rf = 0), **max drawdown as % of
starting balance**, win %, profit factor, **prop status**, and final equity.

- **`SURVIVED`** — never breached the 10 % trailing drawdown over the whole window.
- **`FAILED (DD breach)`** — the account would have been closed by the prop firm;
  per the brief this is a **fail regardless of final return**.

### Headline findings (this data window)

- Under a **10 % trailing drawdown on a $25k account over 21 years**, the vast
  majority of classic strategies get closed out at some point — the limit is very
  tight relative to two decades of equity swings. **Only a handful survive**:
  *Gap Fill (fade)*, *Gap and Go*, and *Overnight Range Mean Reversion* — all
  low-exposure, short-holding strategies.
- Several strategies are **net profitable yet still FAIL** (e.g. *MA Trend
  Following* +19 %, *Volatility Scaling* +20 %, *MA Crossover 50/200* +13 %):
  they made money overall but hit a >10 % peak-to-trough drawdown along the way,
  which a prop account would not have survived. This is the whole point of the
  drawdown filter.
- **Mean reversion on an index has an asymmetric edge.** Oversold (long) signals
  carry a genuine positive forward return; *overbought (short)* signals do not —
  index drift means "overbought" days still tend to rise — so the short leg of
  RSI(2)/Bollinger/Z-score is a structural drag.
- Intraday results run on a **~60-day sample** only (Yahoo's cap) and should be
  read as indicative, not robust.

## Known limitations

- Intraday history is limited to ~60 days; those Sharpe/drawdown figures are
  small-sample.
- `ES=F` is a continuous-front Yahoo series (not roll-adjusted); daily gaps
  across contract rolls are treated as ordinary gaps.
- One position at a time; no pyramiding, no portfolio-level correlation.
- Drawdown is checked on bar closes (intrabar breaches are recognised at the
  close), matching an end-of-bar risk check rather than a live tick-by-tick one.
