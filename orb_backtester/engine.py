#!/usr/bin/env python3
"""
engine.py  --  shared backtest engine for the strategy test list
================================================================
Design goal (explicitly requested): a new strategy is a NEW FUNCTION, not a new
project. Every strategy shares ONE engine that fixes the things that must be
identical for a fair comparison:

  * 1% risk per trade, fixed, no compounding
  * costs: $2/side commission + 1.0 point adverse slippage each way
  * fills: signal confirmed on a bar CLOSE, filled at the NEXT bar's open
  * conservative intrabar: if a bar hits both stop and target, STOP fills first
  * one trade per session maximum
  * position size = (1% * starting_equity) / (stop_distance_points * $20)

A strategy is a function `f(session, ctx) -> Signal | None` (see strategies.py).
The engine turns signals into trades, applies costs, and scores them against:
  - the pre-committed kill criteria (PF, risk-adjusted vs buy&hold, drawdown)
  - buy-and-hold over the same dates
  - a RANDOM-ENTRY Monte-Carlo benchmark ("is this better than coin-flip timing
    with the same risk geometry?") -- the most important test on the list.

Data: the committed multi-year 15m ^NDX/NAS100 sample, aggregated to 30m/60m
anchored at 09:30. NQ price scale, so $20/point applies. No volume field exists
in this feed, so volume/order-flow strategies are out of scope (marked blocked).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# ---- fixed configuration (do not tune) ----
TZ = "America/New_York"
BASE_CSV = "data/ndx_15m_dukascopy.csv"
POINT_VALUE = 20.0
STARTING_EQUITY = 100_000.0
RISK_PCT = 0.01
COMMISSION_PER_SIDE = 2.00
SLIPPAGE_POINTS = 1.0
# Realistic leverage cap: a $100k account cannot take unlimited size just
# because a strategy's stop is tight. Cap notional at 10x equity so pathological
# tight-stop signals don't fabricate huge P&L swings. Risk stays 1% whenever the
# stop is wide enough; only very tight stops get throttled (as in real trading).
MAX_NOTIONAL_LEVERAGE = 10.0
SESSION_OPEN, SESSION_CLOSE = dt.time(9, 30), dt.time(16, 0)
NO_ENTRY_AFTER = dt.time(15, 30)


@dataclass
class Signal:
    """What a strategy emits for a session (at most one)."""
    direction: str                 # 'long' or 'short'
    signal_bar: int                # index in session bars where signal CONFIRMS
    stop: float                    # stop price (defines risk & sizing)
    target: float | None = None    # target price; None -> exit at session close
    exit_bar: int | None = None    # optional time-stop bar index


@dataclass
class Trade:
    session: pd.Timestamp
    direction: str
    entry_time: pd.Timestamp
    entry_price: float
    exit_time: pd.Timestamp
    exit_price: float
    exit_reason: str               # 'tp'/'stop'/'timeout'
    size: float
    net_pnl: float
    stop: float = 0.0              # stop level used (for geometry/benchmark)
    target: float | None = None    # target level used (None if none)
    equity_after: float = 0.0


# =============================================================================
# Data
# =============================================================================


def load_bars(interval: str = "15m") -> pd.DataFrame:
    d = pd.read_csv(BASE_CSV)
    idx = pd.DatetimeIndex(
        pd.to_datetime(d["timestamp"].values, unit="ms", utc=True)
    ).tz_convert(TZ)
    df = pd.DataFrame({"open": d["open"].values, "high": d["high"].values,
                       "low": d["low"].values, "close": d["close"].values},
                      index=idx).sort_index()
    t = df.index.time
    df = df[(t >= SESSION_OPEN) & (t < SESSION_CLOSE)]
    minutes = int(interval[:-1]) if interval.endswith("m") else \
        int(interval[:-1]) * 60
    if minutes == 15:
        return df
    out = []
    rule = f"{minutes}min"
    for _, day in df.groupby(df.index.normalize()):
        day = day.sort_index()
        out.append(day.resample(rule, origin=day.index[0], label="left",
                                closed="left")
                      .agg({"open": "first", "high": "max", "low": "min",
                            "close": "last"}).dropna(how="any"))
    return pd.concat(out).sort_index()


def daily_context(bars: pd.DataFrame) -> pd.DataFrame:
    """Per-session context available BEFORE the session (all shifted by 1)."""
    g = bars.groupby(bars.index.normalize())
    daily = pd.DataFrame({
        "open": g["open"].first(), "high": g["high"].max(),
        "low": g["low"].min(), "close": g["close"].last(),
    }).sort_index()
    prior = daily.shift(1)
    tr = pd.concat([
        daily["high"] - daily["low"],
        (daily["high"] - daily["close"].shift(1)).abs(),
        (daily["low"] - daily["close"].shift(1)).abs(),
    ], axis=1).max(axis=1)
    ctx = pd.DataFrame(index=daily.index)
    ctx["pd_high"] = prior["high"]
    ctx["pd_low"] = prior["low"]
    ctx["pd_close"] = prior["close"]
    ctx["pd_open"] = prior["open"]
    ctx["today_open"] = daily["open"]
    ctx["sma200"] = daily["close"].rolling(200).mean().shift(1)
    ctx["atr14"] = tr.rolling(14).mean().shift(1)
    ctx["atr_med"] = ctx["atr14"].rolling(60).median()          # vol regime
    ctx["trend"] = np.where(prior["close"] > ctx["sma200"], "bull", "bear")

    # Weekly / monthly opening reference lines (known intraday: first session's
    # open of the current week/month is a past value except on that first day,
    # where it is today's own open -- both are available at the open).
    wk = daily.index.to_period("W")
    mo = daily.index.to_period("M")
    ctx["weekly_open"] = daily["open"].groupby(wk).transform("first")
    ctx["monthly_open"] = daily["open"].groupby(mo).transform("first")

    # Prior (completed) week's high/low.
    wk_high = daily["high"].groupby(wk).transform("max")
    wk_low = daily["low"].groupby(wk).transform("min")
    week_id = pd.Series(wk, index=daily.index)
    # map each session to the previous week's aggregate
    per_week_high = daily["high"].groupby(wk).max()
    per_week_low = daily["low"].groupby(wk).min()
    prev_week_high = per_week_high.shift(1)
    prev_week_low = per_week_low.shift(1)
    ctx["pw_high"] = week_id.map(prev_week_high)
    ctx["pw_low"] = week_id.map(prev_week_low)

    # Inside-day flag for the PRIOR day (prior range inside the day-before's).
    pd2_high = daily["high"].shift(2)
    pd2_low = daily["low"].shift(2)
    ctx["pd_inside"] = (prior["high"] < pd2_high) & (prior["low"] > pd2_low)
    return ctx


# =============================================================================
# Trade simulation (shared by all strategies AND the random benchmark)
# =============================================================================


def simulate_trade(sb: pd.DataFrame, entry_bar: int, direction: str,
                   stop: float, target: float | None,
                   exit_bar: int | None, slippage: float = SLIPPAGE_POINTS
                   ) -> Trade | None:
    """Enter at sb[entry_bar] open (adverse slippage), walk to stop/target/exit.
    Returns None if the trade is not takeable (bad geometry / too late)."""
    if entry_bar >= len(sb):
        return None
    ebar = sb.iloc[entry_bar]
    if ebar.name.time() > NO_ENTRY_AFTER:
        return None
    raw = ebar["open"]
    if direction == "long":
        entry = raw + slippage
        if stop >= entry:                     # stop must be below entry
            return None
    else:
        entry = raw - slippage
        if stop <= entry:
            return None
    stop_dist = abs(entry - stop)
    if stop_dist <= 0:
        return None
    size = (RISK_PCT * STARTING_EQUITY) / (stop_dist * POINT_VALUE)
    # Cap by realistic leverage (see MAX_NOTIONAL_LEVERAGE).
    max_size = MAX_NOTIONAL_LEVERAGE * STARTING_EQUITY / (entry * POINT_VALUE)
    size = min(size, max_size)

    last_i = len(sb) - 1 if exit_bar is None else min(exit_bar, len(sb) - 1)
    path = sb.iloc[entry_bar:last_i + 1]
    exit_price, exit_time, reason = None, path.index[-1], "timeout"
    for bar in path.itertuples():
        hi, lo = bar.high, bar.low
        if direction == "long":
            if lo <= stop:                    # stop-first
                exit_price, reason = stop - slippage, "stop"; exit_time = bar.Index; break
            if target is not None and hi >= target:
                exit_price, reason = target - slippage, "tp"; exit_time = bar.Index; break
        else:
            if hi >= stop:
                exit_price, reason = stop + slippage, "stop"; exit_time = bar.Index; break
            if target is not None and lo <= target:
                exit_price, reason = target + slippage, "tp"; exit_time = bar.Index; break
    if exit_price is None:                     # timed out -> flat at last close
        close = path["close"].iloc[-1]
        exit_price = close - slippage if direction == "long" else close + slippage

    if direction == "long":
        gross = (exit_price - entry) * POINT_VALUE * size
    else:
        gross = (entry - exit_price) * POINT_VALUE * size
    commission = COMMISSION_PER_SIDE * 2 * size
    net = gross - commission
    return Trade(session=sb.index[0].normalize(), direction=direction,
                 entry_time=ebar.name, entry_price=entry, exit_time=exit_time,
                 exit_price=exit_price, exit_reason=reason, size=size,
                 net_pnl=net, stop=stop, target=target)


def run_strategy(strategy_fn, bars: pd.DataFrame, ctx: pd.DataFrame,
                 slippage: float = SLIPPAGE_POINTS) -> list[Trade]:
    """Apply a strategy function session-by-session; one trade per session."""
    trades: list[Trade] = []
    equity = STARTING_EQUITY
    for day, sb in bars.groupby(bars.index.normalize()):
        sb = sb.sort_index()
        c = ctx.loc[day] if day in ctx.index else None
        if c is None:
            continue
        sig = strategy_fn(sb, c)
        if sig is None:
            continue
        tr = simulate_trade(sb, sig.signal_bar + 1, sig.direction, sig.stop,
                            sig.target, sig.exit_bar, slippage=slippage)
        if tr is None:
            continue
        equity += tr.net_pnl
        tr.equity_after = equity
        trades.append(tr)
    return trades


# =============================================================================
# Metrics, benchmark, kill criteria
# =============================================================================


def metrics(trades: list[Trade]) -> dict:
    n = len(trades)
    if n == 0:
        return {"n": 0}
    net = np.array([t.net_pnl for t in trades])
    wins, losses = net[net > 0], net[net < 0]
    gp, gl = wins.sum(), -losses.sum()
    equity = STARTING_EQUITY + np.cumsum(np.concatenate([[0.0], net]))
    dd = ((equity - np.maximum.accumulate(equity)) /
          np.maximum.accumulate(equity)).min()
    first, last = trades[0].session, trades[-1].session
    span = max((last - first).days, 1)
    net_pct = net.sum() / STARTING_EQUITY
    ann = ((1 + net_pct) ** (365.0 / span) - 1) if (1 + net_pct) > 0 else -1.0
    return {
        "n": n,
        "win_rate": len(wins) / n,
        "pf": (gp / gl) if gl > 0 else np.inf,
        "expectancy": net.mean(),
        "net": net.sum(),
        "net_pct": net_pct,
        "ann_return": ann,
        "max_dd_pct": dd,
        "equity": equity,
        "first": first, "last": last,
        "long": sum(1 for t in trades if t.direction == "long"),
        "short": n - sum(1 for t in trades if t.direction == "long"),
    }


def buy_hold(bars: pd.DataFrame, first, last) -> dict:
    day = bars.index.normalize()
    seg = bars[(day >= first) & (day <= last)]["close"].values
    if len(seg) < 2:
        return {}
    total = seg[-1] / seg[0] - 1
    dd = ((seg - np.maximum.accumulate(seg)) /
          np.maximum.accumulate(seg)).min()
    span = max((last - first).days, 1)
    return {"total": total, "ann": (1 + total) ** (365.0 / span) - 1,
            "max_dd_pct": dd}


def _session_arrays(bars: pd.DataFrame) -> dict:
    """Precompute numpy OHLC + eligible entry-bar indices per session (fast)."""
    out = {}
    for day, sb in bars.groupby(bars.index.normalize()):
        sb = sb.sort_index()
        times = np.array([t.time() for t in sb.index])
        n = len(sb)
        elig = np.array([j for j in range(n - 1) if times[j] <= NO_ENTRY_AFTER],
                        dtype=int)
        out[day] = (sb["open"].values, sb["high"].values, sb["low"].values,
                    sb["close"].values, elig)
    return out


def _fast_pnl(o, h, l, c, eb, direction, stop, target, slip):
    """Numpy exit simulation for one trade -> net $ P&L (stop-first)."""
    entry = o[eb] + slip if direction == "long" else o[eb] - slip
    stop_dist = abs(entry - stop)
    if stop_dist <= 0:
        return None
    size = (RISK_PCT * STARTING_EQUITY) / (stop_dist * POINT_VALUE)
    size = min(size, MAX_NOTIONAL_LEVERAGE * STARTING_EQUITY / (entry * POINT_VALUE))
    hh, ll, cc = h[eb:], l[eb:], c[eb:]
    n = len(hh)
    if direction == "long":
        sh = np.nonzero(ll <= stop)[0]
        th = np.nonzero(hh >= target)[0] if target is not None else np.empty(0, int)
    else:
        sh = np.nonzero(hh >= stop)[0]
        th = np.nonzero(ll <= target)[0] if target is not None else np.empty(0, int)
    si = sh[0] if len(sh) else n
    ti = th[0] if len(th) else n
    if si == n and ti == n:
        exitp = cc[-1] - slip if direction == "long" else cc[-1] + slip
    elif si <= ti:
        exitp = stop - slip if direction == "long" else stop + slip
    else:
        exitp = target - slip if direction == "long" else target + slip
    gross = ((exitp - entry) if direction == "long" else (entry - exitp)) \
        * POINT_VALUE * size
    return gross - COMMISSION_PER_SIDE * 2 * size


def random_entry_benchmark(trades: list[Trade], bars: pd.DataFrame,
                           iters: int = 200, seed: int = 7) -> dict:
    """Test 4 -- the one that matters most. Keep each real trade's SESSION and
    its stop/target DISTANCES (risk geometry), but randomize entry timing and
    direction. If the real net profit sits inside this random distribution, the
    'edge' is just drift + variance with that risk geometry, not a signal."""
    sess = _session_arrays(bars)
    geo = []
    for t in trades:
        arr = sess.get(t.session)
        if arr is None or len(arr[4]) == 0:
            continue
        stop_dist = abs(t.entry_price - t.stop)
        tgt_dist = abs(t.target - t.entry_price) if t.target is not None else None
        geo.append((arr, stop_dist, tgt_dist))
    if not geo:
        return {}
    rng = np.random.default_rng(seed)
    results = np.empty(iters)
    for it in range(iters):
        total = 0.0
        for (o, h, l, c, elig), sd, td in geo:
            eb = int(elig[rng.integers(len(elig))])
            direction = "long" if rng.random() < 0.5 else "short"
            raw = o[eb]
            if direction == "long":
                stop, target = raw - sd, (raw + td if td else None)
            else:
                stop, target = raw + sd, (raw - td if td else None)
            pnl = _fast_pnl(o, h, l, c, eb, direction, stop, target,
                            SLIPPAGE_POINTS)
            if pnl is not None:
                total += pnl
        results[it] = total
    real = sum(t.net_pnl for t in trades)
    return {"real": real, "mean": float(results.mean()),
            "p05": float(np.percentile(results, 5)),
            "p95": float(np.percentile(results, 95)),
            "percentile": float((results < real).mean() * 100), "iters": iters}


def kill_criteria(m: dict, bh: dict, m2x: dict, rnd: dict) -> list[tuple]:
    checks = []
    checks.append(("Profit factor >= 1.2", m["pf"] >= 1.2, f"{m['pf']:.2f}"))
    if bh:
        s_ra = m["ann_return"] / abs(m["max_dd_pct"]) if m["max_dd_pct"] else 0
        b_ra = bh["ann"] / abs(bh["max_dd_pct"]) if bh["max_dd_pct"] else 0
        checks.append(("Beats buy&hold risk-adjusted", s_ra > b_ra,
                       f"{s_ra:.2f} vs {b_ra:.2f}"))
    checks.append(("Max drawdown <= 8%", abs(m["max_dd_pct"]) <= 0.08,
                   f"{m['max_dd_pct']*100:.1f}%"))
    if m2x:
        checks.append(("Survives 2x slippage (PF>1)", m2x["pf"] > 1.0,
                       f"{m2x['pf']:.2f}"))
    if rnd:
        checks.append(("Beats random-entry (>95th pct)",
                       rnd["percentile"] >= 95,
                       f"{rnd['percentile']:.0f}th pct"))
    return checks
