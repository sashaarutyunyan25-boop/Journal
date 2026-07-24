"""
Intraday (5-minute) strategy signal generators.

These run on regular-session bars with ``Config.session_exit=True`` so the
engine forces every position flat at the session close. Opening-range levels
are built only from bars inside the range window and signals fire only after
that window completes, so there is no lookahead.

Signals frame columns match the daily module. Each REGISTRY entry is
(name, category, note, signal_fn).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import indicators as ind


def _et(df):
    return df.index.tz_convert("America/New_York")


def _session_meta(df, bar_minutes=5):
    et = _et(df)
    sess = pd.Series(et.normalize(), index=df.index)
    bar_idx = sess.groupby(sess).cumcount()
    return sess, bar_idx


def blank(df):
    return pd.DataFrame(
        {"enter_long": False, "enter_short": False, "exit": False,
         "stop": np.nan, "target": np.nan, "hold_bars": np.nan},
        index=df.index,
    )


def _opening_range(df, minutes, bar_minutes=5):
    """Per-session opening-range high/low (broadcast), plus the #bars in the window."""
    sess, bar_idx = _session_meta(df, bar_minutes)
    k = max(1, minutes // bar_minutes)
    in_or = bar_idx < k
    hi = df["high"].where(in_or)
    lo = df["low"].where(in_or)
    or_hi = hi.groupby(sess).cummax().groupby(sess).transform("last")
    or_lo = lo.groupby(sess).cummin().groupby(sess).transform("last")
    # running OR up to current bar (causal): use cummax/cummin of the windowed values
    or_hi_run = hi.groupby(sess).cummax().ffill()
    or_lo_run = lo.groupby(sess).cummin().ffill()
    return sess, bar_idx, k, or_hi_run, or_lo_run


def opening_range_breakout(df, minutes=30):
    s = blank(df)
    sess, bar_idx, k, or_hi, or_lo = _opening_range(df, minutes)
    active = bar_idx >= k
    s["enter_long"] = active & (df["close"] > or_hi)
    s["enter_short"] = active & (df["close"] < or_lo)
    return s


def initial_balance_breakout(df):
    # first hour of trade == opening range of 60 minutes
    return opening_range_breakout(df, minutes=60)


def opening_range_reversal(df, minutes=30):
    """Fade a failed breakout: price pokes outside the OR then closes back inside."""
    s = blank(df)
    sess, bar_idx, k, or_hi, or_lo = _opening_range(df, minutes)
    active = bar_idx >= k
    broke_below = df["low"] < or_lo
    broke_above = df["high"] > or_hi
    back_inside = (df["close"] > or_lo) & (df["close"] < or_hi)
    mid = (or_hi + or_lo) / 2
    s["enter_long"] = active & broke_below & back_inside
    s["enter_short"] = active & broke_above & back_inside
    s["target"] = np.where(s["enter_long"] | s["enter_short"], mid, np.nan)
    return s


def vwap_mean_reversion(df, n=20, dev=2.0):
    s = blank(df)
    vwap = ind.session_vwap(df)
    diff = df["close"] - vwap
    sd = diff.rolling(n).std(ddof=0)
    z = diff / sd
    s["enter_long"] = z < -dev
    s["enter_short"] = z > dev
    s["target"] = vwap
    return s


def vwap_trend(df, n=10):
    """Long only above VWAP on a pullback toward it; short only below on a pullback."""
    s = blank(df)
    vwap = ind.session_vwap(df)
    ema_fast = ind.ema(df["close"], n)
    above = df["close"] > vwap
    pull_long = above & (df["low"] <= ema_fast)
    pull_short = (~above) & (df["high"] >= ema_fast)
    s["enter_long"] = pull_long
    s["enter_short"] = pull_short
    return s


# --------------------------------------------------------------------------- #
#  Overnight range (needs extended-hours data; attached via df attributes)     #
# --------------------------------------------------------------------------- #
def _attach_overnight(reg_df, prepost_df):
    """Compute per-session overnight high/low from extended-hours bars and
    broadcast onto the regular-session frame. Overnight for a given RTH date =
    all non-RTH bars from the prior 16:00 close up to that day's 09:30 open.
    Bars at/after 16:00 ET are assigned to the *next* calendar day's session."""
    import datetime as _dt
    et = prepost_df.index.tz_convert("America/New_York")
    is_rth = (et.time >= _dt.time(9, 30)) & (et.time < _dt.time(16, 0))
    on = prepost_df[~is_rth]
    on_et = on.index.tz_convert("America/New_York")
    # session date = calendar date, rolled to next day for post-16:00 bars
    roll = np.array([1 if tt >= _dt.time(16, 0) else 0 for tt in on_et.time], dtype="timedelta64[D]")
    sess_date = (on_et.normalize().tz_localize(None).to_numpy().astype("datetime64[D]") + roll)
    on_hi = pd.Series(on["high"].to_numpy(), index=sess_date).groupby(level=0).max()
    on_lo = pd.Series(on["low"].to_numpy(), index=sess_date).groupby(level=0).min()

    reg_date = _et(reg_df).normalize().tz_localize(None).to_numpy().astype("datetime64[D]")
    hi_map = pd.Series(on_hi.reindex(reg_date).to_numpy(), index=reg_df.index)
    lo_map = pd.Series(on_lo.reindex(reg_date).to_numpy(), index=reg_df.index)
    return hi_map, lo_map


def overnight_range_breakout(df, on_hi, on_lo):
    s = blank(df)
    s["enter_long"] = df["close"] > on_hi
    s["enter_short"] = df["close"] < on_lo
    return s


def overnight_range_mean_reversion(df, on_hi, on_lo):
    """Fade extreme overnight moves back toward the range midpoint."""
    s = blank(df)
    mid = (on_hi + on_lo) / 2
    s["enter_long"] = df["close"] < on_lo
    s["enter_short"] = df["close"] > on_hi
    s["target"] = mid
    return s


# Registry of the price-only intraday strategies (overnight ones need the
# extended-hours frame, so they are wired up in run.py).
REGISTRY = [
    ("Opening Range Breakout 5m", "intraday", "OR window = 5 min", lambda df: opening_range_breakout(df, 5)),
    ("Opening Range Breakout 15m", "intraday", "OR window = 15 min", lambda df: opening_range_breakout(df, 15)),
    ("Opening Range Breakout 30m", "intraday", "OR window = 30 min", lambda df: opening_range_breakout(df, 30)),
    ("Opening Range Breakout 60m", "intraday", "OR window = 60 min", lambda df: opening_range_breakout(df, 60)),
    ("Opening Range Reversal (30m)", "intraday", "fade failed breakout", lambda df: opening_range_reversal(df, 30)),
    ("Initial Balance Breakout (1h)", "intraday", "", lambda df: initial_balance_breakout(df)),
    ("VWAP Mean Reversion", "intraday", "", lambda df: vwap_mean_reversion(df)),
    ("VWAP Trend", "intraday", "", lambda df: vwap_trend(df)),
]
