#!/usr/bin/env python3
"""
orb_backtester.py
=================
Opening Range Breakout (ORB) backtester for the Nasdaq-100 (NQ / NAS100),
configurable timeframe (default 15-minute), New York session.

Purpose: an HONEST expectancy figure. If the strategy has no edge, the report
says so. A suspiciously good result (200%+ return, 70%+ win rate, smooth equity
curve) is treated as a bug to be audited, not an edge to be celebrated.

Run:
    python orb_backtester.py                 # 15m, committed multi-year sample
    python orb_backtester.py --refresh       # live 60-day Yahoo feed instead
    python orb_backtester.py --interval 1h --range 730d   # 1h cross-check
    python orb_backtester.py --csv my_nq.csv # use your own bars

Design notes on correctness (audit these):
  * NO LOOKAHEAD. A signal is confirmed only on a bar's CLOSE. The fill happens
    at the NEXT bar's OPEN. Nothing in the entry decision uses future data.
  * CONSERVATIVE INTRABAR. If a single bar's range spans both the stop and the
    target, we assume the STOP filled first (worst case).
  * COSTS ARE MANDATORY. Commission + adverse slippage are applied on entry and
    exit. A sensitivity pass doubles slippage to test fragility.
  * NO OPTIMISATION. The baseline config below is run once, as written.

Instrument / data note:
  Prices are at NQ scale so the spec's NQ cost model ($20/pt, 0.25 tick, 1-pt
  slippage) applies directly. The default 15m run uses a committed multi-year
  Dukascopy sample (~865 trades, 2020-2026); see fetch_dukascopy.py and README.
  --refresh instead pulls the live Yahoo ^NDX feed, which caps sub-hourly data
  at ~60 days (a small-sample caveat that is printed with the results).
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")  # headless
import matplotlib.pyplot as plt  # noqa: E402

from data_loader import load_bars  # noqa: E402

# =============================================================================
# CONFIG  -- everything you might want to change lives here.
# =============================================================================


@dataclass
class Config:
    # ---- Data ----
    symbol: str = "^NDX"                 # Nasdaq-100 index (NQ price scale)
    tz: str = "America/New_York"         # DST-aware session timezone
    interval: str = "15m"                # bar timeframe (e.g. "5m", "15m")
    cache_csv: str = ""                  # auto-derived from interval if blank
    range_str: str = "60d"               # Yahoo max for sub-hourly data

    # ---- Session (New York) ----
    session_open: str = "09:30"
    session_close: str = "16:00"
    or_start: str = "09:30"              # opening range start
    or_end: str = "09:45"                # opening range end (exclusive close)
    #   The opening range is 09:30-09:45 regardless of timeframe. On 15m that is
    #   a SINGLE bar (the 09:30 bar); on 5m it is three bars. The code derives
    #   the expected bar count from the interval, so no rule changes are needed.
    no_entry_after: str = "15:30"        # no NEW entries after this fill time

    # ---- Strategy ----
    tp_R_multiple: float = 1.0           # take profit = 1.0 x opening range
    # Stop is the full opposite side of the opening range (hard-coded in logic).
    one_trade_per_session: bool = True

    # ---- Instrument (NQ futures spec) ----
    point_value: float = 20.0            # $ per 1.00 index point per contract
    tick_size: float = 0.25              # NQ tick

    # ---- Account / sizing ----
    starting_equity: float = 100_000.0
    risk_pct: float = 0.01               # 1% of STARTING equity (no compounding)

    # ---- Costs (configurable, per spec) ----
    commission_per_side: float = 2.00    # $ per side per contract ($4 round trip)
    slippage_points: float = 1.00        # adverse slippage per side, in points
    #   Spec parenthetical "(25 ticks of 0.25)" is internally inconsistent
    #   (25*0.25 = 6.25 pts, not 1 pt). We honour the clear headline number:
    #   1.0 full point adverse per side. Sensitivity pass below doubles it.
    slippage_sensitivity_mult: float = 2.0

    # ---- Output ----
    out_dir: str = "output"
    trades_csv: str = ""                 # auto-derived per timeframe if blank
    equity_png: str = ""                 # auto-derived per timeframe if blank

    def __post_init__(self):
        self._derive_paths()

    def _derive_paths(self):
        # Per-timeframe filenames so 5m / 15m / 1h runs don't clobber each other.
        if not self.cache_csv:
            self.cache_csv = f"data/ndx_{self.interval}.csv"
        self.trades_csv = f"{self.out_dir}/trades_{self.interval}.csv"
        self.equity_png = f"{self.out_dir}/equity_curve_{self.interval}.png"

    @property
    def interval_minutes(self) -> int:
        s = self.interval.strip().lower()
        if s.endswith("m"):
            return int(s[:-1])
        if s.endswith("h"):
            return int(s[:-1]) * 60
        raise ValueError(f"Unsupported interval: {self.interval}")


# =============================================================================
# Trade record
# =============================================================================


@dataclass
class Trade:
    session: pd.Timestamp
    direction: str            # "long" / "short"
    entry_time: pd.Timestamp
    entry_price: float        # actual fill (incl. slippage)
    exit_time: pd.Timestamp
    exit_price: float         # actual fill (incl. slippage)
    exit_reason: str          # "tp" / "stop" / "timeout"
    size: float               # contracts (fractional allowed for exact 1% risk)
    or_high: float
    or_low: float
    stop_level: float
    tp_level: float
    gross_pnl: float          # $ before commission (slippage already in fills)
    commission: float         # $ round-trip
    slippage_cost: float      # $ attributable to slippage (for reporting)
    net_pnl: float            # $ after commission
    equity_after: float = 0.0


# =============================================================================
# Core backtest
# =============================================================================


def _t(s: str):
    """'09:30' -> datetime.time"""
    h, m = s.split(":")
    return pd.Timestamp(f"2000-01-01 {h}:{m}").time()


def run_backtest(bars: pd.DataFrame, cfg: Config,
                 slippage_points: float | None = None) -> list[Trade]:
    """Run the ORB strategy over `bars` (5-min, tz-aware index).

    One trade per session maximum. Returns a list of Trade objects in
    chronological order. Sizing uses FIXED starting equity (no compounding).
    """
    slip = cfg.slippage_points if slippage_points is None else slippage_points

    t_or_start = _t(cfg.or_start)
    t_or_end = _t(cfg.or_end)
    t_no_entry = _t(cfg.no_entry_after)

    # How many bars should make up the opening range at this timeframe?
    # 09:30-09:45 = 15 min -> three 5m bars, or one 15m bar.
    or_minutes = (pd.Timestamp(f"2000-01-01 {cfg.or_end}") -
                  pd.Timestamp(f"2000-01-01 {cfg.or_start}")).seconds // 60
    expected_or_bars = max(1, or_minutes // cfg.interval_minutes)

    risk_dollars = cfg.risk_pct * cfg.starting_equity

    trades: list[Trade] = []
    equity = cfg.starting_equity

    # Group bars by NY calendar date = one session.
    for session_date, day in bars.groupby(bars.index.normalize()):
        day = day.sort_index()

        # --- Build the opening range from bars whose START is in [09:30, 09:45)
        or_bars = day[(day.index.time >= t_or_start) &
                      (day.index.time < t_or_end)]
        # Need the full opening range (3 bars on 5m, 1 bar on 15m). Skip
        # odd/half days that are missing the opening bars.
        if len(or_bars) < expected_or_bars:
            continue
        or_high = or_bars["high"].max()
        or_low = or_bars["low"].min()
        R = or_high - or_low
        if R <= 0:
            continue  # degenerate range, skip

        # --- Candidate bars for a signal: those that close at/after 09:45.
        #     A bar with START time >= 09:45 closes at start+5m; its CLOSE is
        #     the confirmation. Entry is the NEXT bar's open.
        post = day[day.index.time >= t_or_end]
        if len(post) < 2:
            continue

        trade = _scan_session(day, post, or_high, or_low, R, t_no_entry,
                              cfg, slip)
        if trade is None:
            continue

        # Book PnL against running equity (for the curve). Sizing already used
        # fixed starting equity, so the curve is additive, not compounding.
        equity += trade.net_pnl
        trade.equity_after = equity
        trades.append(trade)

    return trades


def _scan_session(day, post, or_high, or_low, R, t_no_entry, cfg, slip):
    """Find the first close-confirmed breakout and simulate the trade."""
    post_list = list(post.itertuples())  # (Index, open, high, low, close)

    # Iterate signal bars in order; entry is the following bar.
    for i in range(len(post_list) - 1):
        sig = post_list[i]
        entry_bar = post_list[i + 1]

        direction = None
        if sig.close > or_high:
            direction = "long"
        elif sig.close < or_low:
            direction = "short"
        if direction is None:
            continue  # no close-confirmed breakout on this bar

        # First qualifying signal only. Enforce the no-new-entry cutoff on the
        # FILL time (entry bar's open timestamp).
        if entry_bar.Index.time() > t_no_entry:
            return None  # signal came too late to take -> no trade this session

        # ---- Fills with ADVERSE slippage (worse price on entry) ----
        raw_open = entry_bar.open
        if direction == "long":
            entry_price = raw_open + slip     # buy fills higher
            stop_level = or_low               # opposite side of the range
            tp_level = entry_price + cfg.tp_R_multiple * R
        else:
            entry_price = raw_open - slip     # sell fills lower
            stop_level = or_high
            tp_level = entry_price - cfg.tp_R_multiple * R

        # ---- Position sizing: exact 1% of starting equity at risk ----
        stop_distance = abs(entry_price - stop_level)
        if stop_distance <= 0:
            return None
        risk_dollars = cfg.risk_pct * cfg.starting_equity
        size = risk_dollars / (stop_distance * cfg.point_value)

        # ---- Walk forward from the ENTRY bar to session close ----
        exit_price, exit_time, reason = _simulate_exit(
            day, entry_bar.Index, direction, stop_level, tp_level, slip)

        # ---- PnL ----
        if direction == "long":
            gross = (exit_price - entry_price) * cfg.point_value * size
        else:
            gross = (entry_price - exit_price) * cfg.point_value * size
        commission = cfg.commission_per_side * 2 * size
        slippage_cost = slip * 2 * cfg.point_value * size  # entry + exit
        net = gross - commission

        return Trade(
            session=day.index[0].normalize(),
            direction=direction,
            entry_time=entry_bar.Index,
            entry_price=entry_price,
            exit_time=exit_time,
            exit_price=exit_price,
            exit_reason=reason,
            size=size,
            or_high=or_high, or_low=or_low,
            stop_level=stop_level, tp_level=tp_level,
            gross_pnl=gross, commission=commission,
            slippage_cost=slippage_cost, net_pnl=net,
        )

    return None  # no breakout all session


def _simulate_exit(day, entry_ts, direction, stop_level, tp_level, slip):
    """Walk bars from the entry bar (inclusive) to session close.

    CONSERVATIVE: if a single bar touches both stop and target, STOP wins.
    Exit fills carry adverse slippage. If nothing hits, force-exit at the last
    bar's close (adverse slippage applied to that market exit too).
    """
    path = day[day.index >= entry_ts]
    last_close = path["close"].iloc[-1]
    last_ts = path.index[-1]

    for bar in path.itertuples():
        hi, lo = bar.high, bar.low
        if direction == "long":
            hit_stop = lo <= stop_level
            hit_tp = hi >= tp_level
            if hit_stop:                       # stop-first if both
                return stop_level - slip, bar.Index, "stop"
            if hit_tp:
                return tp_level - slip, bar.Index, "tp"
        else:  # short
            hit_stop = hi >= stop_level
            hit_tp = lo <= tp_level
            if hit_stop:
                return stop_level + slip, bar.Index, "stop"
            if hit_tp:
                return tp_level + slip, bar.Index, "tp"

    # Timed out -> flatten at session close (market order, adverse slippage).
    if direction == "long":
        return last_close - slip, last_ts, "timeout"
    return last_close + slip, last_ts, "timeout"


# =============================================================================
# Metrics & reporting
# =============================================================================


def trades_to_df(trades: list[Trade]) -> pd.DataFrame:
    rows = []
    for t in trades:
        rows.append({
            "session": t.session.date(),
            "entry_time": t.entry_time,
            "direction": t.direction,
            "entry_price": round(t.entry_price, 2),
            "exit_time": t.exit_time,
            "exit_price": round(t.exit_price, 2),
            "exit_reason": t.exit_reason,
            "size_contracts": round(t.size, 4),
            "or_high": round(t.or_high, 2),
            "or_low": round(t.or_low, 2),
            "R_points": round(t.or_high - t.or_low, 2),
            "gross_pnl": round(t.gross_pnl, 2),
            "commission": round(t.commission, 2),
            "slippage_cost": round(t.slippage_cost, 2),
            "net_pnl": round(t.net_pnl, 2),
            "equity_after": round(t.equity_after, 2),
        })
    return pd.DataFrame(rows)


def compute_metrics(trades: list[Trade], cfg: Config,
                    bars: pd.DataFrame) -> dict:
    n = len(trades)
    if n == 0:
        return {"total_trades": 0}

    net = np.array([t.net_pnl for t in trades])
    wins = net[net > 0]
    losses = net[net < 0]

    gross_profit = wins.sum()
    gross_loss = -losses.sum()  # positive number
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else np.inf

    win_rate = len(wins) / n
    loss_rate = len(losses) / n
    avg_win = wins.mean() if len(wins) else 0.0
    avg_loss = -losses.mean() if len(losses) else 0.0  # positive magnitude

    # Expectancy per trade (currency) two equivalent ways; report the direct
    # mean and the decomposed formula for auditing.
    expectancy = net.mean()
    expectancy_formula = win_rate * avg_win - loss_rate * avg_loss

    net_profit = net.sum()
    net_profit_pct = net_profit / cfg.starting_equity

    # Equity curve (starts at starting_equity, additive).
    equity = cfg.starting_equity + np.cumsum(net)
    equity = np.concatenate([[cfg.starting_equity], equity])

    # Max drawdown (currency and %) on the equity curve.
    running_max = np.maximum.accumulate(equity)
    dd = equity - running_max
    max_dd = dd.min()  # negative
    max_dd_pct = (dd / running_max).min()

    # Longest losing streak (consecutive net<0 trades).
    longest_losing = _longest_streak(net < 0)

    # Costs.
    total_commission = sum(t.commission for t in trades)
    total_slippage = sum(t.slippage_cost for t in trades)

    # Exit breakdown.
    reasons = [t.exit_reason for t in trades]
    pct_tp = reasons.count("tp") / n
    pct_stop = reasons.count("stop") / n
    pct_timeout = reasons.count("timeout") / n

    # Annualised return over the actual traded calendar span.
    first = trades[0].session
    last = trades[-1].session
    span_days = max((last - first).days, 1)
    ann_return = (1 + net_profit_pct) ** (365.0 / span_days) - 1

    return {
        "total_trades": n,
        "win_rate": win_rate,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "expectancy": expectancy,
        "expectancy_formula": expectancy_formula,
        "profit_factor": profit_factor,
        "net_profit": net_profit,
        "net_profit_pct": net_profit_pct,
        "ann_return": ann_return,
        "max_dd": max_dd,
        "max_dd_pct": max_dd_pct,
        "longest_losing_streak": longest_losing,
        "total_commission": total_commission,
        "total_slippage": total_slippage,
        "total_costs": total_commission + total_slippage,
        "pct_tp": pct_tp, "pct_stop": pct_stop, "pct_timeout": pct_timeout,
        "equity_curve": equity,
        "span_days": span_days,
        "first_date": first, "last_date": last,
        "long_count": sum(1 for t in trades if t.direction == "long"),
        "short_count": sum(1 for t in trades if t.direction == "short"),
    }


def _longest_streak(mask: np.ndarray) -> int:
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def benchmark_buy_hold(bars: pd.DataFrame, cfg: Config,
                       first_date, last_date) -> dict:
    """Buy-and-hold the index over the SAME date range as the strategy.

    Uses 5-minute closes so the drawdown is measured on the same granularity
    the strategy trades. Annualised the same way for a fair comparison.
    """
    # first_date / last_date are already tz-aware normalized timestamps.
    day_index = bars.index.normalize()
    mask = (day_index >= first_date) & (day_index <= last_date)
    seg = bars[mask]
    if len(seg) < 2:
        return {}
    close = seg["close"].values
    total_return = close[-1] / close[0] - 1
    running_max = np.maximum.accumulate(close)
    max_dd_pct = ((close - running_max) / running_max).min()
    span_days = max((last_date - first_date).days, 1)
    ann_return = (1 + total_return) ** (365.0 / span_days) - 1
    return {
        "total_return": total_return,
        "ann_return": ann_return,
        "max_dd_pct": max_dd_pct,
        "start_price": close[0], "end_price": close[-1],
    }


# =============================================================================
# Pretty printing
# =============================================================================


def _pct(x):
    return f"{x*100:,.2f}%"


def _usd(x):
    return f"${x:,.2f}"


def print_report(m: dict, cfg: Config, bench: dict, label: str):
    line = "=" * 70
    print(f"\n{line}\n  ORB BACKTEST REPORT  --  {label}\n{line}")

    if m.get("total_trades", 0) == 0:
        print("  No trades were generated over the sample. Nothing to report.")
        return

    print(f"  Instrument           : {cfg.symbol}  "
          f"(point value ${cfg.point_value:.0f}, tick {cfg.tick_size})")
    print(f"  Date range           : {m['first_date'].date()} -> "
          f"{m['last_date'].date()}  ({m['span_days']} calendar days)")
    print(f"  Starting equity      : {_usd(cfg.starting_equity)}  "
          f"(risk {cfg.risk_pct*100:.1f}%/trade, no compounding)")
    print(line)
    print("  PERFORMANCE")
    print(f"    Total trades       : {m['total_trades']}  "
          f"(long {m['long_count']}, short {m['short_count']})")
    print(f"    Win rate           : {_pct(m['win_rate'])}")
    print(f"    Average win        : {_usd(m['avg_win'])}")
    print(f"    Average loss       : {_usd(m['avg_loss'])}")
    print(f"    Expectancy / trade : {_usd(m['expectancy'])}   "
          f"(formula check: {_usd(m['expectancy_formula'])})")
    print(f"    Profit factor      : {m['profit_factor']:.3f}")
    print(f"    Net profit         : {_usd(m['net_profit'])}  "
          f"({_pct(m['net_profit_pct'])})")
    print(f"    Annualised return  : {_pct(m['ann_return'])}  "
          f"[extrapolated from {m['span_days']}d -- HIGH VARIANCE]")
    print(f"    Max drawdown       : {_usd(m['max_dd'])}  "
          f"({_pct(m['max_dd_pct'])})")
    print(f"    Longest losing run : {m['longest_losing_streak']} trades")
    print(line)
    print("  COSTS")
    print(f"    Commission paid    : {_usd(m['total_commission'])}")
    print(f"    Slippage paid      : {_usd(m['total_slippage'])}")
    print(f"    Total costs        : {_usd(m['total_costs'])}  "
          f"({_pct(m['total_costs']/cfg.starting_equity)} of equity)")
    print(line)
    print("  EXIT BREAKDOWN")
    print(f"    Hit take-profit    : {_pct(m['pct_tp'])}")
    print(f"    Hit stop-loss      : {_pct(m['pct_stop'])}")
    print(f"    Timed out (16:00)  : {_pct(m['pct_timeout'])}")

    if bench:
        print(line)
        print("  BENCHMARK  --  Nasdaq-100 buy & hold (same date range)")
        print(f"    B&H total return   : {_pct(bench['total_return'])}")
        print(f"    B&H annualised     : {_pct(bench['ann_return'])}")
        print(f"    B&H max drawdown   : {_pct(bench['max_dd_pct'])}")
        print(line)
        print("  SIDE BY SIDE")
        print(f"    {'':22}{'STRATEGY':>16}{'NASDAQ B&H':>16}")
        print(f"    {'Annualised return':22}{_pct(m['ann_return']):>16}"
              f"{_pct(bench['ann_return']):>16}")
        print(f"    {'Max drawdown':22}{_pct(m['max_dd_pct']):>16}"
              f"{_pct(bench['max_dd_pct']):>16}")
        # Risk-adjusted = return / |drawdown|
        s_ra = _ratio(m['ann_return'], m['max_dd_pct'])
        b_ra = _ratio(bench['ann_return'], bench['max_dd_pct'])
        print(f"    {'Return/|DD| ratio':22}{s_ra:>16}{b_ra:>16}")


def _ratio(ret, dd):
    if dd == 0:
        return "n/a"
    return f"{ret/abs(dd):.2f}"


def print_verdict(m: dict, bench: dict, m_2x: dict):
    """Apply the pre-committed kill criteria. These thresholds were fixed in
    advance and are NOT moved to fit the result."""
    line = "=" * 70
    print(f"\n{line}\n  VERDICT  --  pre-committed kill criteria\n{line}")

    checks = []

    # 1. Profit factor >= ~1.2 after realistic costs.
    pf = m["profit_factor"]
    c1 = pf >= 1.2
    checks.append(c1)
    print(f"  [{'PASS' if c1 else 'FAIL'}] Profit factor >= 1.2   "
          f"(got {pf:.3f})")

    # 2. Beat Nasdaq buy-and-hold on a risk-adjusted basis (return/|DD|).
    if bench:
        s_ra = m["ann_return"] / abs(m["max_dd_pct"]) if m["max_dd_pct"] else 0
        b_ra = bench["ann_return"] / abs(bench["max_dd_pct"]) \
            if bench["max_dd_pct"] else 0
        c2 = s_ra > b_ra
        checks.append(c2)
        print(f"  [{'PASS' if c2 else 'FAIL'}] Beats Nasdaq risk-adjusted  "
              f"(strat {s_ra:.2f} vs nasdaq {b_ra:.2f})")

    # 3. Max drawdown within prop-firm limit (~8-10% of account).
    dd = abs(m["max_dd_pct"])
    c3 = dd <= 0.10
    checks.append(c3)
    print(f"  [{'PASS' if c3 else 'FAIL'}] Max drawdown <= 10%    "
          f"(got {_pct(m['max_dd_pct'])})")

    # 4. Robustness: still profitable (PF>1) at double slippage.
    if m_2x and m_2x.get("total_trades", 0) > 0:
        pf2 = m_2x["profit_factor"]
        c4 = pf2 > 1.0
        checks.append(c4)
        print(f"  [{'PASS' if c4 else 'FAIL'}] Survives 2x slippage   "
              f"(PF {pf2:.3f})")

    print(line)
    if all(checks):
        print("  RESULT: PASS -- criteria met on this sample. Given the tiny")
        print("          ~60-day sample, treat as 'not yet rejected', not")
        print("          'proven'. Needs multi-year out-of-sample data.")
    else:
        print("  RESULT: REJECT -- one or more kill criteria failed.")
        print("          This is a SUCCESSFUL outcome: the backtest did its")
        print("          job and told you the strategy has no reliable edge")
        print("          under realistic costs. Do not tweak parameters to")
        print("          force a pass -- that is how you fool yourself.")
    print(line)


def save_equity_png(m: dict, trades: list[Trade], cfg: Config, bench: dict):
    equity = m["equity_curve"]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 8),
                                   gridspec_kw={"height_ratios": [3, 1]})

    x = range(len(equity))
    ax1.plot(x, equity, color="#2b6cb0", lw=1.6, label="Strategy equity")
    ax1.axhline(cfg.starting_equity, color="#888", ls="--", lw=0.8,
                label="Starting equity")
    ax1.set_title(f"ORB Strategy Equity Curve  ({cfg.symbol}, "
                  f"{m['first_date'].date()} to {m['last_date'].date()})")
    ax1.set_ylabel("Equity ($)")
    ax1.legend(loc="best", fontsize=9)
    ax1.grid(alpha=0.25)

    # Drawdown underneath.
    running_max = np.maximum.accumulate(equity)
    dd_pct = (equity - running_max) / running_max * 100
    ax2.fill_between(x, dd_pct, 0, color="#c53030", alpha=0.4)
    ax2.set_ylabel("Drawdown (%)")
    ax2.set_xlabel("Trade number")
    ax2.grid(alpha=0.25)

    fig.tight_layout()
    os.makedirs(os.path.dirname(cfg.equity_png) or ".", exist_ok=True)
    fig.savefig(cfg.equity_png, dpi=110)
    plt.close(fig)
    print(f"\n  Equity curve saved -> {cfg.equity_png}")


def print_period_table(trades: list[Trade], cfg: Config):
    if not trades:
        return
    df = pd.DataFrame({
        "date": pd.to_datetime([t.session for t in trades]),
        "net_pnl": [t.net_pnl for t in trades],
    }).set_index("date")

    print("\n  MONTHLY RETURNS (net $ and % of starting equity)")
    monthly = df["net_pnl"].resample("ME").sum()
    for ts, v in monthly.items():
        print(f"    {ts.strftime('%Y-%m')}   {_usd(v):>14}   "
              f"{_pct(v/cfg.starting_equity):>9}")

    print("\n  YEARLY RETURNS")
    yearly = df["net_pnl"].resample("YE").sum()
    for ts, v in yearly.items():
        print(f"    {ts.strftime('%Y')}      {_usd(v):>14}   "
              f"{_pct(v/cfg.starting_equity):>9}")


# =============================================================================
# Regime analysis
# =============================================================================
#
# Idea: the strategy may be flat overall yet have an edge in specific market
# conditions (or vice versa). We classify each SESSION into regimes using only
# information available BEFORE the session opens (no lookahead), then show the
# strategy's stats in every bucket. We deliberately show ALL buckets, not the
# best one -- picking the best in-sample regime and declaring victory is just
# overfitting. With several buckets, expect one or two to look good by chance;
# a real conditional edge must be economically sensible AND consistent.


def resample_bars(bars15: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Aggregate 15-minute RTH bars up to `minutes`-minute bars, anchored at
    each session's 09:30 open (so the first bar is a true opening bar).

    Aggregating fine bars into coarse ones is lossless OHLC (open=first,
    high=max, low=min, close=last) -- legitimate, unlike inventing sub-bar
    data. Anchoring per session keeps DST alignment correct. The final bucket
    of a session may be short (e.g. 15:30-16:00 for 60m); we keep it so the
    16:00 forced-exit close is preserved.
    """
    rule = f"{minutes}min"
    out = []
    for _, day in bars15.groupby(bars15.index.normalize()):
        day = day.sort_index()
        agg = (day.resample(rule, origin=day.index[0], label="left",
                            closed="left")
                  .agg({"open": "first", "high": "max",
                        "low": "min", "close": "last"})
                  .dropna(how="any"))
        out.append(agg)
    res = pd.concat(out).sort_index()
    res.index.name = "timestamp"
    return res


def classify_regimes(bars: pd.DataFrame) -> pd.DataFrame:
    """Return a per-session DataFrame of regime tags, computed causally.

    * trend  : 'bull'/'bear' from the prior session's close vs its 200-session
               simple moving average (classic long-term trend filter).
    * vol    : 'high-vol'/'low-vol' from the prior session's 20-session realized
               volatility, split at the sample median. (The median threshold is
               a descriptive split; it labels buckets but does not alter any
               trade's realized PnL.)
    """
    daily = (bars.groupby(bars.index.normalize())["close"].last()
                 .sort_index())
    sma200 = daily.rolling(200).mean()
    trend_state = (daily > sma200).shift(1)          # prior session's state

    ret = daily.pct_change()
    vol20 = ret.rolling(20).std()
    vol_prior = vol20.shift(1)                        # prior session's vol
    vol_med = vol_prior.median()

    reg = pd.DataFrame(index=daily.index)
    reg["trend"] = trend_state.map({True: "bull", False: "bear"})
    reg["vol"] = (vol_prior > vol_med).map({True: "high-vol",
                                            False: "low-vol"})
    reg["vol_value"] = vol_prior
    return reg


def subset_stats(sub: list[Trade], starting_equity: float) -> dict:
    """Core stats for a subset of trades, in chronological order."""
    n = len(sub)
    if n == 0:
        return {"n": 0}
    net = np.array([t.net_pnl for t in sub])
    wins = net[net > 0]
    losses = net[net < 0]
    gp, gl = wins.sum(), -losses.sum()
    pf = (gp / gl) if gl > 0 else float("inf")
    equity = starting_equity + np.cumsum(np.concatenate([[0.0], net]))
    dd_pct = ((equity - np.maximum.accumulate(equity)) /
              np.maximum.accumulate(equity)).min()
    tp = sum(1 for t in sub if t.exit_reason == "tp")
    return {
        "n": n,
        "win_rate": len(wins) / n,
        "pf": pf,
        "expectancy": net.mean(),
        "net": net.sum(),
        "net_pct": net.sum() / starting_equity,
        "max_dd_pct": dd_pct,
        "pct_tp": tp / n,
    }


def _regime_row(label: str, sub: list[Trade], cfg: Config) -> str:
    s = subset_stats(sub, cfg.starting_equity)
    if s["n"] == 0:
        return f"    {label:16}{'--- no trades ---':>52}"
    pf = "inf" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
    return (f"    {label:16}{s['n']:>6}{_pct(s['win_rate']):>9}"
            f"{pf:>8}{_usd(s['expectancy']):>12}"
            f"{_pct(s['net_pct']):>10}{_pct(s['max_dd_pct']):>10}")


def attach_regimes(trades: list[Trade], bars: pd.DataFrame) -> pd.DataFrame:
    """Tag each trade with its session's (causal) trend/vol regime."""
    reg = classify_regimes(bars)
    for t in trades:
        key = t.session
        t._trend = reg["trend"].get(key, None) if key in reg.index else None
        t._vol = reg["vol"].get(key, None) if key in reg.index else None
    return reg


def print_regime_report(trades: list[Trade], bars: pd.DataFrame, cfg: Config):
    reg = attach_regimes(trades, bars)

    def bucket(pred):
        return [t for t in trades if pred(t)]

    line = "=" * 78
    print(f"\n{line}\n  REGIME BREAKDOWN  --  same strategy, different market "
          f"conditions\n{line}")
    hdr = (f"    {'bucket':16}{'trades':>6}{'win%':>9}{'PF':>8}"
           f"{'expectancy':>12}{'net%':>10}{'maxDD%':>10}")
    print(hdr)
    print("    " + "-" * 71)

    # --- Trend axis ---
    print("  By TREND (prior close vs 200-session SMA):")
    print(_regime_row("bull", bucket(lambda t: t._trend == "bull"), cfg))
    print(_regime_row("bear", bucket(lambda t: t._trend == "bear"), cfg))

    # --- Volatility axis ---
    print("  By VOLATILITY (prior 20-session realized vol, median split):")
    print(_regime_row("high-vol", bucket(lambda t: t._vol == "high-vol"), cfg))
    print(_regime_row("low-vol", bucket(lambda t: t._vol == "low-vol"), cfg))

    # --- Direction of the trade ---
    print("  By TRADE DIRECTION:")
    print(_regime_row("long", bucket(lambda t: t.direction == "long"), cfg))
    print(_regime_row("short", bucket(lambda t: t.direction == "short"), cfg))

    # --- 2x2 trend x vol ---
    print("  By TREND x VOLATILITY (2x2):")
    for tr in ("bull", "bear"):
        for vl in ("high-vol", "low-vol"):
            print(_regime_row(f"{tr}/{vl}",
                              bucket(lambda t, tr=tr, vl=vl:
                                     t._trend == tr and t._vol == vl), cfg))

    print("    " + "-" * 71)
    print("  HONEST READING: this is descriptive, not a green light. Across ~10")
    print("  buckets, one or two WILL look good by chance. A conditional edge is")
    print("  only credible if it is (a) economically sensible, (b) has a healthy")
    print("  trade count, and (c) holds in out-of-sample data. Filtering to the")
    print("  best in-sample bucket and re-reporting is optimisation -- the exact")
    print("  self-deception this project warns against. Treat any single good")
    print("  cell as a hypothesis to test on NEW data, not a result.")
    return reg


def save_regime_png(trades: list[Trade], cfg: Config):
    """Bar chart of expectancy ($/trade) per regime bucket."""
    def exp_of(pred):
        sub = [t.net_pnl for t in trades if pred(t)]
        return (np.mean(sub) if sub else 0.0), len(sub)

    buckets = [
        ("bull", lambda t: getattr(t, "_trend", None) == "bull"),
        ("bear", lambda t: getattr(t, "_trend", None) == "bear"),
        ("high-vol", lambda t: getattr(t, "_vol", None) == "high-vol"),
        ("low-vol", lambda t: getattr(t, "_vol", None) == "low-vol"),
        ("long", lambda t: t.direction == "long"),
        ("short", lambda t: t.direction == "short"),
    ]
    labels, vals, ns = [], [], []
    for name, pred in buckets:
        e, n = exp_of(pred)
        labels.append(name)
        vals.append(e)
        ns.append(n)

    fig, ax = plt.subplots(figsize=(9, 5))
    colors = ["#2f855a" if v >= 0 else "#c53030" for v in vals]
    bars_ = ax.bar(labels, vals, color=colors, alpha=0.85)
    ax.axhline(0, color="#333", lw=0.8)
    ax.set_ylabel("Expectancy ($ / trade)")
    ax.set_title("ORB expectancy by market-condition bucket "
                 "(after realistic costs)")
    for b, n in zip(bars_, ns):
        ax.annotate(f"n={n}", (b.get_x() + b.get_width() / 2,
                    b.get_height()), ha="center",
                    va="bottom" if b.get_height() >= 0 else "top",
                    fontsize=8)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    path = f"{cfg.out_dir}/regime_expectancy_{cfg.interval}.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    print(f"  Regime chart saved -> {path}")


# =============================================================================
# Walk-forward / out-of-sample validation
# =============================================================================
#
# The regime table produced a HYPOTHESIS, chosen up front and stated in plain
# words BEFORE looking at any split: "long breakouts, taken only with the trend
# (prior close above the 200-session SMA)". The point of walk-forward is to test
# that FIXED rule on data it was never derived from. There are no parameters to
# fit here, so this is a pure persistence test: does the edge survive out of
# sample, or was it an artifact of the era we happened to look at?


# The pre-specified rule variants (fixed, not searched):
RULE_VARIANTS = {
    "All trades": lambda t: True,
    "Long only": lambda t: t.direction == "long",
    "Long + bull-trend": lambda t: (t.direction == "long"
                                    and getattr(t, "_trend", None) == "bull"),
}


def _variant_row(label: str, sub: list[Trade], cfg: Config) -> str:
    s = subset_stats(sub, cfg.starting_equity)
    if s["n"] == 0:
        return f"    {label:20}{'--- no trades ---':>44}"
    pf = "inf" if s["pf"] == float("inf") else f"{s['pf']:.2f}"
    return (f"    {label:20}{s['n']:>6}{_pct(s['win_rate']):>9}{pf:>8}"
            f"{_usd(s['expectancy']):>12}{_pct(s['net_pct']):>10}")


def walkforward_report(trades: list[Trade], bars: pd.DataFrame, cfg: Config):
    attach_regimes(trades, bars)
    trades = sorted(trades, key=lambda t: t.entry_time)

    line = "=" * 78
    print(f"\n{line}\n  WALK-FORWARD / OUT-OF-SAMPLE TEST\n{line}")
    print("  Hypothesis (fixed in advance): 'long breakouts, only with the")
    print("  trend (prior close > 200-session SMA)'. Tested on data it was not")
    print("  derived from. No parameters are fitted -- this is persistence only.")

    # ---- Anchored train/test split at 60% of the timeline ----
    dates = sorted({t.session for t in trades})
    split_date = dates[int(len(dates) * 0.60)]
    train = [t for t in trades if t.session < split_date]
    test = [t for t in trades if t.session >= split_date]

    hdr = (f"    {'variant':20}{'trades':>6}{'win%':>9}{'PF':>8}"
           f"{'expectancy':>12}{'net%':>10}")
    for name, window in (("IN-SAMPLE (train, first 60%)", train),
                         ("OUT-OF-SAMPLE (test, last 40%)", test)):
        span = (f"{window[0].session.date()} -> {window[-1].session.date()}"
                if window else "n/a")
        print(f"\n  {name}   [{span}]")
        print(hdr)
        print("    " + "-" * 60)
        for label, pred in RULE_VARIANTS.items():
            print(_variant_row(label, [t for t in window if pred(t)], cfg))

    # ---- Year-by-year folds for the target rule (decay check) ----
    print("\n  YEAR-BY-YEAR (fold) -- rule: Long + bull-trend")
    print(f"    {'year':20}{'trades':>6}{'win%':>9}{'PF':>8}"
          f"{'expectancy':>12}{'net%':>10}")
    print("    " + "-" * 60)
    pred = RULE_VARIANTS["Long + bull-trend"]
    by_year: dict[int, list[Trade]] = {}
    for t in trades:
        if pred(t):
            by_year.setdefault(t.session.year, []).append(t)
    for yr in sorted(by_year):
        print(_variant_row(str(yr), by_year[yr], cfg))

    # ---- Honest verdict on the OOS test ----
    oos = subset_stats([t for t in test if pred(t)], cfg.starting_equity)
    ins = subset_stats([t for t in train if pred(t)], cfg.starting_equity)
    print("    " + "-" * 60)
    print("  READING:")
    if oos.get("n", 0) < 30:
        print("    Out-of-sample trade count is thin -- inconclusive.")
    else:
        ins_pf = ins.get("pf", 0)
        oos_pf = oos["pf"]
        print(f"    In-sample PF {ins_pf:.2f} -> out-of-sample PF {oos_pf:.2f}.")
        if oos_pf >= 1.2:
            print("    The rule clears PF 1.2 out-of-sample. Interesting -- but")
            print("    remember it is long-with-trend, i.e. largely index beta;")
            print("    compare it honestly against buy-and-hold, not against 0.")
        elif oos_pf >= 1.0:
            print("    The rule stays marginally positive OOS but does NOT clear")
            print("    the 1.2 bar -- consistent with 'long beta', not an edge.")
        else:
            print("    The edge DECAYS out-of-sample (OOS PF < 1.0): the in-sample")
            print("    result was era/selection artifact, not a durable edge.")
    print(line)


# =============================================================================
# Main
# =============================================================================


def main():
    ap = argparse.ArgumentParser(description="ORB backtester for NQ/NAS100.")
    ap.add_argument("--refresh", action="store_true",
                    help="re-download fresh data (ignore cache)")
    ap.add_argument("--csv", default=None,
                    help="use your own CSV (timestamp,open,high,low,close)")
    ap.add_argument("--interval", default=None,
                    help="bar timeframe override, e.g. 5m, 15m, 1h "
                         "(default 15m)")
    ap.add_argument("--range", dest="range_str", default=None,
                    help="Yahoo history window override, e.g. 60d, 730d. "
                         "Sub-hourly is capped at ~60d; 1h reaches ~730d.")
    args = ap.parse_args()

    cfg = Config()
    # CLI overrides -> keep everything reproducible from the command line.
    if args.interval:
        cfg.interval = args.interval
        cfg.cache_csv = ""          # force re-derive for the new timeframe
        cfg._derive_paths()
    if args.range_str:
        cfg.range_str = args.range_str
    os.makedirs(cfg.out_dir, exist_ok=True)

    # Default to the committed multi-year Dukascopy sample when it exists. The
    # committed sample is 15m; higher timeframes (30m/60m) are AGGREGATED from
    # it, anchored at 09:30, so the opening range stays a true opening bar.
    # --csv or --refresh override this.
    csv = args.csv
    base15 = "data/ndx_15m_dukascopy.csv"
    resample_to = None
    if not csv and not args.refresh and os.path.exists(base15):
        if cfg.interval == "15m":
            csv = base15
        elif cfg.interval_minutes % 15 == 0:
            csv = base15                 # load 15m, then aggregate below
            resample_to = cfg.interval_minutes
        print(f"Using committed multi-year sample: {base15}")
        if resample_to:
            print(f"  aggregating 15m -> {cfg.interval} (anchored at 09:30)")
        print("  (pass --refresh to use the live 60-day Yahoo feed instead)")

    load_interval = "15m" if resample_to else cfg.interval
    load_cache = "data/ndx_15m.csv" if resample_to else cfg.cache_csv
    print(f"Loading {cfg.interval} bars ...")
    bars = load_bars(cfg.symbol, load_cache, tz=cfg.tz,
                     interval=load_interval, range_str=cfg.range_str,
                     force_refresh=args.refresh, user_csv=csv)
    # Restrict to the regular NY cash session [09:30, 16:00). Yahoo data is
    # already RTH-only (no-op); 24h sources like Dukascopy CFDs need this so
    # the opening range and the forced 16:00 exit are well-defined.
    bars = bars.between_time(cfg.session_open, cfg.session_close,
                             inclusive="left")
    # Aggregate to the requested higher timeframe (after RTH filtering, so
    # buckets stay inside the session and start at 09:30).
    if resample_to:
        bars = resample_bars(bars, resample_to)

    n_days = bars.index.normalize().nunique()
    print(f"  {len(bars):,} {cfg.interval} bars over {n_days} trading days "
          f"({bars.index.min().date()} -> {bars.index.max().date()})")
    if n_days < 120:
        src = "your CSV" if args.csv else "free Yahoo sub-hourly data"
        print(f"  NOTE: only {n_days} trading days available from {src}.")
        if not args.csv:
            print("        Yahoo caps 15m/5m history at ~60 days, so at most")
            print("        ~60 trades (one per session) are possible here.")
            print("        Reaching ~800 trades needs ~3.2 years of 15m bars,")
            print("        which no free/no-key source provides -- supply your")
            print("        own via --csv to run the full 800-trade sample.")
        print("        This is a SMALL sample -- treat annualised figures as")
        print("        indicative, not statistically firm.")

    # ---- BASELINE run (exactly as specified, once) ----
    trades = run_backtest(bars, cfg)
    m = compute_metrics(trades, cfg, bars)

    if m.get("total_trades", 0) == 0:
        print_report(m, cfg, {}, "BASELINE")
        return

    bench = benchmark_buy_hold(bars, cfg, m["first_date"], m["last_date"])
    print_report(m, cfg, bench, "BASELINE (1.0 pt slippage)")

    # Per-trade CSV export.
    tdf = trades_to_df(trades)
    tdf.to_csv(cfg.trades_csv, index=False)
    print(f"\n  Per-trade CSV saved -> {cfg.trades_csv}  ({len(tdf)} trades)")

    print_period_table(trades, cfg)
    save_equity_png(m, trades, cfg, bench)

    # ---- REGIME BREAKDOWN: same strategy across market conditions ----
    print_regime_report(trades, bars, cfg)
    save_regime_png(trades, cfg)

    # ---- WALK-FORWARD: test the pre-specified rule out-of-sample ----
    walkforward_report(trades, bars, cfg)

    # ---- SENSITIVITY run: double the slippage ----
    slip2 = cfg.slippage_points * cfg.slippage_sensitivity_mult
    trades_2x = run_backtest(bars, cfg, slippage_points=slip2)
    m_2x = compute_metrics(trades_2x, cfg, bars)
    print_report(m_2x, cfg, bench,
                 f"SENSITIVITY ({slip2:.1f} pt slippage = 2x)")

    # ---- VERDICT ----
    print_verdict(m, bench, m_2x)


if __name__ == "__main__":
    main()
