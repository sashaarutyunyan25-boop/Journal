#!/usr/bin/env python3
"""
strategies.py  --  one function per strategy from the test list
===============================================================
Each strategy is a function  f(session_bars, ctx) -> Signal | None.

  session_bars : intraday RTH bars for ONE session (open/high/low/close),
                 tz-aware index, chronological.
  ctx          : a row from engine.daily_context (prior-day OHLC, sma200, atr14,
                 trend), i.e. only information known BEFORE the session.

A strategy returns at most one Signal per session:
    Signal(direction, signal_bar, stop, target, exit_bar)
Entry is filled by the engine at the NEXT bar's open (signal_bar + 1). The
engine owns costs, sizing, stop-first intrabar logic, and the session-close
forced exit -- strategies only express the IDEA.

Every strategy has a one-line structural rationale in its docstring. Default
stop distance, where a strategy has no natural level, is a multiple of the
opening range or prior-day ATR, so 1% sizing is always well defined.

REGISTRY at the bottom maps name -> (function, priority, section, rationale).
"""

from __future__ import annotations

import datetime as dt
import numpy as np

from engine import Signal

OR_END = dt.time(9, 45)          # opening range 09:30-09:45 (as in the ORB spec)


# ---- small helpers -------------------------------------------------------

def _opening_range(sb):
    """(or_high, or_low, idx_of_last_OR_bar) using bars up to 09:45."""
    mask = [t.time() < OR_END for t in sb.index]
    orb = sb[mask]
    if len(orb) == 0:
        return None
    return orb["high"].max(), orb["low"].min(), len(orb) - 1


def _rsi(closes, period=2):
    d = np.diff(closes)
    up = np.where(d > 0, d, 0.0)
    dn = np.where(d < 0, -d, 0.0)
    ru = np.convolve(up, np.ones(period) / period, "valid")
    rd = np.convolve(dn, np.ones(period) / period, "valid")
    rs = np.divide(ru, rd, out=np.full_like(ru, np.inf), where=rd != 0)
    rsi = 100 - 100 / (1 + rs)
    pad = len(closes) - len(rsi)
    return np.concatenate([np.full(pad, np.nan), rsi])


def _ema(x, span):
    a = 2 / (span + 1)
    out = np.empty(len(x))
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


# =========================================================================
# SECTION 1 -- session / time of day
# =========================================================================

def orb_breakout(sb, ctx):
    """#1 ORB breakout (control; already known REJECTED). First close beyond the
    opening range; stop = opposite side; target = 1R."""
    orr = _opening_range(sb)
    if orr is None:
        return None
    hi, lo, or_last = orr
    R = hi - lo
    if R <= 0:
        return None
    for i in range(or_last + 1, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c > hi:
            return Signal("long", i, stop=lo, target=sb.iloc[i]["close"] + R)
        if c < lo:
            return Signal("short", i, stop=hi, target=sb.iloc[i]["close"] - R)
    return None


def orb_fade(sb, ctx):
    """#2 Opening-range FADE (opposite of ORB). If breakouts fail, fade them:
    when a bar closes just beyond the range, bet on reversion back into it.
    Stop = 1R beyond the break; target = the opposite side of the range."""
    orr = _opening_range(sb)
    if orr is None:
        return None
    hi, lo, or_last = orr
    R = hi - lo
    if R <= 0:
        return None
    for i in range(or_last + 1, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c > hi:                       # broke up -> fade short
            return Signal("short", i, stop=hi + R, target=lo)
        if c < lo:                       # broke down -> fade long
            return Signal("long", i, stop=lo - R, target=hi)
    return None


def first_hour_break(sb, ctx):
    """#3 First-hour high/low as S/R: after the first hour, trade a close beyond
    the first-hour range (breakout of the initial balance). Stop = other side."""
    fh = sb[[t.time() < dt.time(10, 30) for t in sb.index]]
    if len(fh) < 2:
        return None
    hi, lo = fh["high"].max(), fh["low"].min()
    R = hi - lo
    start = len(fh) - 1
    for i in range(start, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c > hi:
            return Signal("long", i, stop=lo, target=c + R)
        if c < lo:
            return Signal("short", i, stop=hi, target=c - R)
    return None


def last_hour_momentum(sb, ctx):
    """#5 Last-hour momentum: go with the day's direction into the close
    (MOC-imbalance drift). Decision uses the CLOSE of the last bar BEFORE 15:00;
    entry is the next bar's open (first bar >= 15:00). Stop = 0.5*ATR; hold to
    close. (No lookahead: the entry bar's own close is never used to decide.)"""
    if np.isnan(ctx["atr14"]):
        return None
    pre = [k for k, t in enumerate(sb.index) if t.time() < dt.time(15, 0)]
    if not pre or pre[-1] + 1 >= len(sb):
        return None
    j = pre[-1]                               # last bar before 15:00
    day_open = sb.iloc[0]["open"]
    px = sb.iloc[j]["close"]                  # info known at 15:00
    stopd = 0.5 * ctx["atr14"]
    if px > day_open:
        return Signal("long", j, stop=px - stopd, target=None)
    if px < day_open:
        return Signal("short", j, stop=px + stopd, target=None)
    return None


# =========================================================================
# SECTION 2 -- gaps
# =========================================================================

def gap_fill(sb, ctx):
    """#13 Gap fill: fade the open back toward the prior close. Long a gap-down,
    short a gap-up. Target = prior close; stop = 1 gap beyond the open."""
    if np.isnan(ctx["pd_close"]):
        return None
    open_px = sb.iloc[0]["open"]
    gap = open_px - ctx["pd_close"]
    if abs(gap) < 0.1 * ctx["atr14"]:        # ignore trivial gaps
        return None
    if gap < 0:                              # gap down -> fade long to pd_close
        return Signal("long", 0, stop=open_px + gap, target=ctx["pd_close"])
    return Signal("short", 0, stop=open_px + gap, target=ctx["pd_close"])


def gap_and_go(sb, ctx):
    """#14 Gap and go: trade WITH a large gap (>0.5 ATR). Enter first bar in the
    gap direction; stop = other side of first bar; target = 1 ATR."""
    if np.isnan(ctx["atr14"]) or np.isnan(ctx["pd_close"]):
        return None
    open_px = sb.iloc[0]["open"]
    gap = open_px - ctx["pd_close"]
    if abs(gap) < 0.5 * ctx["atr14"]:
        return None
    b0 = sb.iloc[0]
    if gap > 0:
        return Signal("long", 0, stop=b0["low"], target=open_px + ctx["atr14"])
    return Signal("short", 0, stop=b0["high"], target=open_px - ctx["atr14"])


# =========================================================================
# SECTION 3 -- mean reversion
# =========================================================================

def rsi2(sb, ctx):
    """#18 RSI(2) mean reversion: when the 2-period RSI of session closes is
    <5 (oversold) buy, >95 (overbought) short. Stop = 0.75*ATR; target = revert
    to the session mean (approx: entry +/- 0.5*ATR)."""
    if np.isnan(ctx["atr14"]) or len(sb) < 6:
        return None
    closes = sb["close"].values
    rsi = _rsi(closes, 2)
    stopd = 0.75 * ctx["atr14"]
    tgt = 0.5 * ctx["atr14"]
    for i in range(3, len(sb) - 1):
        if rsi[i] < 5:
            px = closes[i]
            return Signal("long", i, stop=px - stopd, target=px + tgt)
        if rsi[i] > 95:
            px = closes[i]
            return Signal("short", i, stop=px + stopd, target=px - tgt)
    return None


def consec_down_reversal(sb, ctx):
    """#21 Consecutive down bars reversal: after 3 down closes in a row, buy the
    reversion (and mirror for 3 up -> short). Stop 0.75 ATR, target 0.5 ATR."""
    if np.isnan(ctx["atr14"]) or len(sb) < 6:
        return None
    c = sb["close"].values
    stopd, tgt = 0.75 * ctx["atr14"], 0.5 * ctx["atr14"]
    for i in range(3, len(sb) - 1):
        if c[i] < c[i-1] < c[i-2] < c[i-3]:
            return Signal("long", i, stop=c[i] - stopd, target=c[i] + tgt)
        if c[i] > c[i-1] > c[i-2] > c[i-3]:
            return Signal("short", i, stop=c[i] + stopd, target=c[i] - tgt)
    return None


def ibs_reversion(sb, ctx):
    """#27 Internal Bar Strength: IBS = (close-low)/(high-low). Low IBS (<0.1)
    on a bar = closed near its low -> buy next open; high IBS (>0.9) -> short.
    Stop 0.75 ATR, target 0.5 ATR."""
    if np.isnan(ctx["atr14"]) or len(sb) < 4:
        return None
    stopd, tgt = 0.75 * ctx["atr14"], 0.5 * ctx["atr14"]
    for i in range(1, len(sb) - 1):
        b = sb.iloc[i]
        rng = b["high"] - b["low"]
        if rng <= 0:
            continue
        ibs = (b["close"] - b["low"]) / rng
        if ibs < 0.1:
            return Signal("long", i, stop=b["close"] - stopd, target=b["close"] + tgt)
        if ibs > 0.9:
            return Signal("short", i, stop=b["close"] + stopd, target=b["close"] - tgt)
    return None


# =========================================================================
# SECTION 4 -- support / resistance
# =========================================================================

def pd_hl_rejection(sb, ctx):
    """#28 Prior-day high/low rejection: fade a tag of the prior day's extreme.
    Price pokes above pd_high and closes back below -> short; mirror at pd_low.
    Stop beyond the extreme (0.5 ATR); target = 1 ATR back inside."""
    if np.isnan(ctx["pd_high"]) or np.isnan(ctx["atr14"]):
        return None
    pdh, pdl, a = ctx["pd_high"], ctx["pd_low"], ctx["atr14"]
    for i in range(1, len(sb) - 1):
        b = sb.iloc[i]
        if b["high"] > pdh and b["close"] < pdh:      # rejection at pd high
            return Signal("short", i, stop=pdh + 0.5 * a, target=b["close"] - a)
        if b["low"] < pdl and b["close"] > pdl:       # rejection at pd low
            return Signal("long", i, stop=pdl - 0.5 * a, target=b["close"] + a)
    return None


def pd_hl_breakout(sb, ctx):
    """#29 Prior-day high/low breakout: close beyond the prior day's extreme in
    the breakout direction. Stop = 0.5 ATR back inside; target = 1 ATR."""
    if np.isnan(ctx["pd_high"]) or np.isnan(ctx["atr14"]):
        return None
    pdh, pdl, a = ctx["pd_high"], ctx["pd_low"], ctx["atr14"]
    for i in range(1, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c > pdh:
            return Signal("long", i, stop=pdh - 0.5 * a, target=c + a)
        if c < pdl:
            return Signal("short", i, stop=pdl + 0.5 * a, target=c - a)
    return None


def round_number_fade(sb, ctx):
    """#36 Round-number fade: fade the first tag of a 100-point level (00s).
    Approach from below and stall -> short at the level; mirror from above.
    Stop 0.4 ATR beyond; target 1 ATR."""
    if np.isnan(ctx["atr14"]):
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        b = sb.iloc[i]
        level = round(b["high"] / 100) * 100
        if b["low"] < level <= b["high"] and b["close"] < level:
            return Signal("short", i, stop=level + 0.4 * a, target=b["close"] - a)
        level2 = round(b["low"] / 100) * 100
        if b["low"] <= level2 < b["high"] and b["close"] > level2:
            return Signal("long", i, stop=level2 - 0.4 * a, target=b["close"] + a)
    return None


def failed_breakout_sweep(sb, ctx):
    """#40 Failed breakout / liquidity sweep: price pokes beyond the opening
    range then closes back inside -> fade in the reversal direction. Stop beyond
    the sweep extreme; target = opposite side of the range."""
    orr = _opening_range(sb)
    if orr is None:
        return None
    hi, lo, or_last = orr
    for i in range(or_last + 1, len(sb) - 1):
        b = sb.iloc[i]
        if b["high"] > hi and b["close"] < hi:        # swept highs, closed back in
            return Signal("short", i, stop=b["high"] + (hi - lo) * 0.1, target=lo)
        if b["low"] < lo and b["close"] > lo:         # swept lows, closed back in
            return Signal("long", i, stop=b["low"] - (hi - lo) * 0.1, target=hi)
    return None


# =========================================================================
# SECTION 5 / 8 -- volatility & momentum controls
# =========================================================================

def nr7_breakout(sb, ctx):
    """#44 NR7/inside-bar breakout: after the narrowest-range bar of the last 7,
    trade the breakout of that bar. Stop = other side of the NR7 bar."""
    if len(sb) < 9:
        return None
    rng = (sb["high"] - sb["low"]).values
    for i in range(7, len(sb) - 1):
        if rng[i] == min(rng[i-6:i+1]):
            b = sb.iloc[i]
            # breakout on the NEXT bar
            nb = sb.iloc[i+1]
            if nb["close"] > b["high"]:
                return Signal("long", i + 1, stop=b["low"], target=nb["close"] + rng[i])
            if nb["close"] < b["low"]:
                return Signal("short", i + 1, stop=b["high"], target=nb["close"] - rng[i])
    return None


def ma_crossover(sb, ctx):
    """#74 Dual moving-average crossover (baseline momentum control): fast(5)
    crosses slow(20) of session closes. Stop = 0.75 ATR; hold to close."""
    if np.isnan(ctx["atr14"]) or len(sb) < 22:
        return None
    c = sb["close"].values
    fast = np.convolve(c, np.ones(5) / 5, "valid")
    slow = np.convolve(c, np.ones(20) / 20, "valid")
    off = 20 - 5
    stopd = 0.75 * ctx["atr14"]
    for j in range(1, len(slow)):
        i = j + 19                       # align to bar index
        if i >= len(sb) - 1:
            break
        f0, f1 = fast[j - 1 + off], fast[j + off]
        s0, s1 = slow[j - 1], slow[j]
        if f0 <= s0 and f1 > s1:
            return Signal("long", i, stop=c[i] - stopd, target=None)
        if f0 >= s0 and f1 < s1:
            return Signal("short", i, stop=c[i] + stopd, target=None)
    return None


def open_to_close(sb, ctx):
    """#11 Day-session open-to-close hold (control): always long at the open,
    exit at the close. Pure intraday beta. Stop = 3 ATR (rarely hit)."""
    if np.isnan(ctx["atr14"]):
        return None
    return Signal("long", -1, stop=sb.iloc[0]["open"] - 3 * ctx["atr14"],
                  target=None)


# =========================================================================
# BATCH 2 -- more Priority-A intraday families (OHLC only, no lookahead)
# =========================================================================

def lunch_reversion(sb, ctx):
    """#4 Lunch-hour mean reversion (12:00-14:00, thin liquidity): fade a bar
    that closes >1.5*sigma from the session's running mean close. Stop 0.75 ATR,
    target 0.5 ATR back toward the mean."""
    if np.isnan(ctx["atr14"]) or len(sb) < 6:
        return None
    c = sb["close"].values
    stopd, tgt = 0.75 * ctx["atr14"], 0.5 * ctx["atr14"]
    for i in range(3, len(sb) - 1):
        if not (dt.time(12, 0) <= sb.index[i].time() <= dt.time(14, 0)):
            continue
        m, s = c[:i + 1].mean(), c[:i + 1].std()
        if s <= 0:
            continue
        if c[i] > m + 1.5 * s:
            return Signal("short", i, stop=c[i] + stopd, target=c[i] - tgt)
        if c[i] < m - 1.5 * s:
            return Signal("long", i, stop=c[i] - stopd, target=c[i] + tgt)
    return None


def bollinger_fade(sb, ctx):
    """#20 Bollinger 2-sigma fade: on a 20-bar band of session closes, a close
    beyond +/-2 sigma is faded back toward the mean. Stop 0.75 ATR."""
    if np.isnan(ctx["atr14"]) or len(sb) < 22:
        return None
    c = sb["close"].values
    stopd = 0.75 * ctx["atr14"]
    for i in range(20, len(sb) - 1):
        w = c[i - 20:i]
        m, s = w.mean(), w.std()
        if s <= 0:
            continue
        if c[i] > m + 2 * s:
            return Signal("short", i, stop=c[i] + stopd, target=m)
        if c[i] < m - 2 * s:
            return Signal("long", i, stop=c[i] - stopd, target=m)
    return None


def atr_extreme_fade(sb, ctx):
    """#23 Extreme ATR move fade: a bar whose range exceeds 1.5*ATR is a
    climax; fade the direction it closed. Stop beyond the bar, target 0.75 ATR."""
    if np.isnan(ctx["atr14"]) or len(sb) < 4:
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        b = sb.iloc[i]
        if (b["high"] - b["low"]) > 1.5 * a:
            if b["close"] > b["open"]:
                return Signal("short", i, stop=b["high"] + 0.2 * a, target=b["close"] - 0.75 * a)
            if b["close"] < b["open"]:
                return Signal("long", i, stop=b["low"] - 0.2 * a, target=b["close"] + 0.75 * a)
    return None


def pct_drop_reversal(sb, ctx):
    """#24 Reversal after an intraday drop: once price is >=1% below the session
    open, buy the reversion (mirror for a >=1% rally -> short). Stop 0.75 ATR,
    target 0.5 ATR."""
    if np.isnan(ctx["atr14"]):
        return None
    op = sb.iloc[0]["open"]
    stopd, tgt = 0.75 * ctx["atr14"], 0.5 * ctx["atr14"]
    for i in range(1, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c <= op * 0.99:
            return Signal("long", i, stop=c - stopd, target=c + tgt)
        if c >= op * 1.01:
            return Signal("short", i, stop=c + stopd, target=c - tgt)
    return None


def outlier_bar_fade(sb, ctx):
    """#25 Fade the outlier bar: a bar whose range is >3x the session's median
    bar range so far is an outlier; fade its direction. Stop beyond it."""
    if np.isnan(ctx["atr14"]) or len(sb) < 6:
        return None
    rng = (sb["high"] - sb["low"]).values
    for i in range(4, len(sb) - 1):
        med = np.median(rng[:i])
        if med > 0 and rng[i] > 3 * med:
            b = sb.iloc[i]
            if b["close"] > b["open"]:
                return Signal("short", i, stop=b["high"], target=b["close"] - rng[i])
            if b["close"] < b["open"]:
                return Signal("long", i, stop=b["low"], target=b["close"] + rng[i])
    return None


def weekly_open_bias(sb, ctx):
    """#31 Weekly open as bias line: trade in the direction of price vs the
    week's opening print. Enter first bar, hold to close, stop 1 ATR."""
    if np.isnan(ctx["atr14"]) or np.isnan(ctx["weekly_open"]):
        return None
    op = sb.iloc[0]["open"]
    a = ctx["atr14"]
    if op > ctx["weekly_open"]:
        return Signal("long", 0, stop=op - a, target=None)
    if op < ctx["weekly_open"]:
        return Signal("short", 0, stop=op + a, target=None)
    return None


def monthly_open_bias(sb, ctx):
    """#32 Monthly open as bias line (same idea, monthly reference)."""
    if np.isnan(ctx["atr14"]) or np.isnan(ctx["monthly_open"]):
        return None
    op = sb.iloc[0]["open"]
    a = ctx["atr14"]
    if op > ctx["monthly_open"]:
        return Signal("long", 0, stop=op - a, target=None)
    if op < ctx["monthly_open"]:
        return Signal("short", 0, stop=op + a, target=None)
    return None


def prior_week_hl_break(sb, ctx):
    """#37 Prior-week high/low reaction: a close beyond last week's extreme is a
    breakout. Stop 0.5 ATR back inside, target 1 ATR."""
    if np.isnan(ctx["pw_high"]) or np.isnan(ctx["atr14"]):
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        c = sb.iloc[i]["close"]
        if c > ctx["pw_high"]:
            return Signal("long", i, stop=ctx["pw_high"] - 0.5 * a, target=c + a)
        if c < ctx["pw_low"]:
            return Signal("short", i, stop=ctx["pw_low"] + 0.5 * a, target=c - a)
    return None


def atr_high_breakout(sb, ctx):
    """#42 ATR-above-median filter on breakouts: run the opening-range breakout
    ONLY on high-volatility days (atr14 > 60-day median). Trending favours
    breakouts -- this tests whether the ORB works once filtered to that regime."""
    if np.isnan(ctx["atr_med"]) or ctx["atr14"] <= ctx["atr_med"]:
        return None
    return orb_breakout(sb, ctx)


def atr_low_reversion(sb, ctx):
    """#41 ATR-below-median filter on reversion: run RSI(2) reversion ONLY on
    low-volatility days (ranging favours mean reversion)."""
    if np.isnan(ctx["atr_med"]) or ctx["atr14"] >= ctx["atr_med"]:
        return None
    return rsi2(sb, ctx)


def inside_bar_break(sb, ctx):
    """#92 Inside-bar breakout: an inside bar (range within the prior bar) then a
    break of the mother bar's extreme. Stop = other side of the mother bar."""
    if len(sb) < 4:
        return None
    for i in range(1, len(sb) - 2):
        a, b = sb.iloc[i - 1], sb.iloc[i]
        if b["high"] < a["high"] and b["low"] > a["low"]:   # inside bar
            nb = sb.iloc[i + 1]
            if nb["close"] > a["high"]:
                return Signal("long", i + 1, stop=a["low"], target=nb["close"] + (a["high"] - a["low"]))
            if nb["close"] < a["low"]:
                return Signal("short", i + 1, stop=a["high"], target=nb["close"] - (a["high"] - a["low"]))
    return None


def donchian_break(sb, ctx):
    """#75 Donchian channel breakout (Turtle): close above the highest high of
    the last 10 bars -> long; below the lowest low -> short. Stop = other side
    of the channel; target 1.5x channel width."""
    if len(sb) < 12:
        return None
    h, l, c = sb["high"].values, sb["low"].values, sb["close"].values
    for i in range(10, len(sb) - 1):
        hh, ll = h[i - 10:i].max(), l[i - 10:i].min()
        if c[i] > hh:
            return Signal("long", i, stop=ll, target=c[i] + 1.5 * (hh - ll))
        if c[i] < ll:
            return Signal("short", i, stop=hh, target=c[i] - 1.5 * (hh - ll))
    return None


def ema_pullback(sb, ctx):
    """#77 Pullback to EMA in an established trend: only when the daily trend is
    up (prior close > SMA200), buy a bar that dips to/below the 9-EMA and closes
    back above it. Stop 0.75 ATR; target 1 ATR."""
    if np.isnan(ctx["atr14"]) or ctx["trend"] != "bull" or len(sb) < 12:
        return None
    c = sb["close"].values
    ema = _ema(c, 9)
    a = ctx["atr14"]
    for i in range(9, len(sb) - 1):
        if sb.iloc[i]["low"] <= ema[i] and c[i] > ema[i]:
            return Signal("long", i, stop=c[i] - 0.75 * a, target=c[i] + a)
    return None


def engulfing_naked(sb, ctx):
    """#89 Engulfing pattern, NO level (control): bullish/bearish engulfing bar,
    trade its direction. Stop = other side of the pattern; target 1 ATR."""
    if np.isnan(ctx["atr14"]) or len(sb) < 4:
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        p, b = sb.iloc[i - 1], sb.iloc[i]
        bull = b["close"] > b["open"] and p["close"] < p["open"] and \
            b["close"] >= p["open"] and b["open"] <= p["close"]
        bear = b["close"] < b["open"] and p["close"] > p["open"] and \
            b["close"] <= p["open"] and b["open"] >= p["close"]
        if bull:
            return Signal("long", i, stop=b["low"], target=b["close"] + a)
        if bear:
            return Signal("short", i, stop=b["high"], target=b["close"] - a)
    return None


def engulfing_at_level(sb, ctx):
    """#90 Engulfing AT a level: same pattern but only when it forms within
    0.25 ATR of the prior-day high/low (the level does the work). Trades the
    rejection direction."""
    if np.isnan(ctx["atr14"]) or np.isnan(ctx["pd_high"]) or len(sb) < 4:
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        p, b = sb.iloc[i - 1], sb.iloc[i]
        near_low = abs(b["low"] - ctx["pd_low"]) < 0.25 * a
        near_high = abs(b["high"] - ctx["pd_high"]) < 0.25 * a
        bull = b["close"] > b["open"] and p["close"] < p["open"] and \
            b["close"] >= p["open"] and b["open"] <= p["close"]
        bear = b["close"] < b["open"] and p["close"] > p["open"] and \
            b["close"] <= p["open"] and b["open"] >= p["close"]
        if bull and near_low:
            return Signal("long", i, stop=b["low"], target=b["close"] + a)
        if bear and near_high:
            return Signal("short", i, stop=b["high"], target=b["close"] - a)
    return None


def pin_bar_at_level(sb, ctx):
    """#91 Pin bar / hammer at a level: a long lower wick (>=2x body) tagging the
    prior-day low -> long; shooting star at the prior-day high -> short."""
    if np.isnan(ctx["atr14"]) or np.isnan(ctx["pd_high"]) or len(sb) < 3:
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        b = sb.iloc[i]
        body = abs(b["close"] - b["open"])
        upper = b["high"] - max(b["close"], b["open"])
        lower = min(b["close"], b["open"]) - b["low"]
        if body <= 0:
            continue
        if lower >= 2 * body and b["low"] <= ctx["pd_low"] + 0.25 * a:
            return Signal("long", i, stop=b["low"], target=b["close"] + a)
        if upper >= 2 * body and b["high"] >= ctx["pd_high"] - 0.25 * a:
            return Signal("short", i, stop=b["high"], target=b["close"] - a)
    return None


def outside_bar_reversal(sb, ctx):
    """#93 Outside-bar reversal: an outside bar (engulfs prior range) that closes
    against the prior bar's direction -> trade the reversal. Stop other side."""
    if np.isnan(ctx["atr14"]) or len(sb) < 4:
        return None
    a = ctx["atr14"]
    for i in range(1, len(sb) - 1):
        p, b = sb.iloc[i - 1], sb.iloc[i]
        outside = b["high"] > p["high"] and b["low"] < p["low"]
        if not outside:
            continue
        if b["close"] > b["open"]:
            return Signal("long", i, stop=b["low"], target=b["close"] + a)
        if b["close"] < b["open"]:
            return Signal("short", i, stop=b["high"], target=b["close"] - a)
    return None


def range_expansion_inside(sb, ctx):
    """#98 Range expansion after an inside day: if YESTERDAY was an inside day
    (compressed), trade today's opening-range breakout (expansion often follows
    compression)."""
    if not bool(ctx["pd_inside"]):
        return None
    return orb_breakout(sb, ctx)


# =========================================================================
# REGISTRY  --  name -> (fn, priority, section, rationale)
# =========================================================================

REGISTRY = {
    "orb_breakout":        (orb_breakout, "A", 1, "breakouts continue (control, known reject)"),
    "orb_fade":            (orb_fade, "A", 1, "failed breakouts revert"),
    "first_hour_break":    (first_hour_break, "A", 1, "initial-balance extension"),
    "last_hour_momentum":  (last_hour_momentum, "A", 1, "MOC imbalance drift"),
    "gap_fill":            (gap_fill, "A", 2, "gaps fill toward prior close"),
    "gap_and_go":          (gap_and_go, "A", 2, "large gaps run"),
    "rsi2":                (rsi2, "A", 3, "oversold/overbought revert"),
    "consec_down_reversal":(consec_down_reversal, "A", 3, "streak exhaustion reverts"),
    "ibs_reversion":       (ibs_reversion, "A", 3, "close near extreme reverts"),
    "pd_hl_rejection":     (pd_hl_rejection, "A", 4, "prior-day extremes reject"),
    "pd_hl_breakout":      (pd_hl_breakout, "A", 4, "prior-day extremes break"),
    "round_number_fade":   (round_number_fade, "A", 4, "round levels hold"),
    "failed_breakout_sweep":(failed_breakout_sweep, "A", 4, "liquidity sweep reverts"),
    "nr7_breakout":        (nr7_breakout, "A", 5, "volatility contraction expands"),
    "ma_crossover":        (ma_crossover, "A", 8, "trend follow (control)"),
    "open_to_close":       (open_to_close, "B", 1, "intraday beta (control)"),
    # ---- batch 2 ----
    "lunch_reversion":     (lunch_reversion, "A", 1, "thin-liquidity lunch reverts"),
    "bollinger_fade":      (bollinger_fade, "A", 3, "2-sigma band reverts"),
    "atr_extreme_fade":    (atr_extreme_fade, "A", 3, "climax bar reverts"),
    "pct_drop_reversal":   (pct_drop_reversal, "A", 3, "sharp drop bounces"),
    "outlier_bar_fade":    (outlier_bar_fade, "A", 3, "outlier bar reverts"),
    "weekly_open_bias":    (weekly_open_bias, "A", 4, "weekly open = bias line"),
    "monthly_open_bias":   (monthly_open_bias, "A", 4, "monthly open = bias line"),
    "prior_week_hl_break": (prior_week_hl_break, "A", 4, "prior-week extremes break"),
    "atr_high_breakout":   (atr_high_breakout, "A", 5, "breakouts work in high vol"),
    "atr_low_reversion":   (atr_low_reversion, "A", 5, "reversion works in low vol"),
    "inside_bar_break":    (inside_bar_break, "A", 5, "inside-bar compression expands"),
    "donchian_break":      (donchian_break, "A", 8, "channel breakout (Turtle)"),
    "ema_pullback":        (ema_pullback, "A", 8, "pullback to EMA in uptrend"),
    "engulfing_naked":     (engulfing_naked, "A", 10, "engulfing, no level (control)"),
    "engulfing_at_level":  (engulfing_at_level, "A", 10, "engulfing AT a level"),
    "pin_bar_at_level":    (pin_bar_at_level, "A", 10, "pin bar at a level"),
    "outside_bar_reversal":(outside_bar_reversal, "A", 10, "outside-bar reversal"),
    "range_expansion_inside":(range_expansion_inside, "A", 11, "expansion after inside day"),
}
