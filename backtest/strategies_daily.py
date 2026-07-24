"""
Daily-bar strategy signal generators.

Every function takes an OHLCV DataFrame ``df`` (with an 'atr' column already
attached) and returns a signals DataFrame with columns:
    enter_long, enter_short, exit  (bool)
    stop, target, hold_bars        (float, NaN = not set)

All conditions are evaluated on values known at bar i's close; the engine fills
the resulting orders at bar i+1's open, so there is no lookahead.

Each entry in REGISTRY is (name, category, note, signal_fn).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import indicators as ind


def blank(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "enter_long": False,
            "enter_short": False,
            "exit": False,
            "exit_long": False,
            "exit_short": False,
            "stop": np.nan,
            "target": np.nan,
            "hold_bars": np.nan,
        },
        index=df.index,
    )


# --------------------------------------------------------------------------- #
#  Trend / momentum                                                           #
# --------------------------------------------------------------------------- #
def time_series_momentum(df, lookback=252):
    s = blank(df)
    ret = df["close"].pct_change(lookback)
    s["enter_long"] = ret > 0
    s["enter_short"] = ret < 0
    return s


def ma_crossover(df, fast=50, slow=200):
    s = blank(df)
    f = ind.sma(df["close"], fast)
    sl = ind.sma(df["close"], slow)
    s["enter_long"] = f > sl
    s["enter_short"] = f < sl
    return s


def ma_trend_following(df, ma=200, pull=10):
    """Long-only: rising 200MA + a pullback (price near/under short MA), exit on trend break."""
    s = blank(df)
    m = ind.sma(df["close"], ma)
    rising = m > m.shift(5)
    short_m = ind.sma(df["close"], pull)
    pullback = df["close"] <= short_m
    s["enter_long"] = rising & (df["close"] > m) & pullback
    s["exit"] = df["close"] < m
    return s


def donchian_breakout(df, entry=20, exit_n=10):
    s = blank(df)
    lo_e, hi_e = ind.donchian(df, entry)
    lo_x, hi_x = ind.donchian(df, exit_n)
    long_in = df["close"] > hi_e
    short_in = df["close"] < lo_e
    s["enter_long"] = long_in
    s["enter_short"] = short_in
    # exit handled by engine reversal + ATR stop; add channel exit as signal
    s["exit"] = (df["close"] < lo_x) | (df["close"] > hi_x)
    # do not let exit fire on the same bars we want to be entering
    s.loc[long_in | short_in, "exit"] = False
    return s


def keltner_breakout(df, n=20, mult=2.0):
    s = blank(df)
    lower, mid, upper = ind.keltner(df, n, mult)
    s["enter_long"] = df["close"] > upper
    s["enter_short"] = df["close"] < lower
    return s


def supertrend_strategy(df, n=10, mult=3.0):
    s = blank(df)
    st = ind.supertrend(df, n, mult)
    s["enter_long"] = df["close"] > st
    s["enter_short"] = df["close"] < st
    return s


def volatility_breakout(df, k=1.0, n=14, hold=5):
    """Daily volatility breakout: close pushes k*ATR beyond the prior close."""
    s = blank(df)
    a = df["atr"]
    up = df["close"] > df["close"].shift(1) + k * a
    dn = df["close"] < df["close"].shift(1) - k * a
    s["enter_long"] = up
    s["enter_short"] = dn
    s["hold_bars"] = hold
    return s


# --------------------------------------------------------------------------- #
#  Mean reversion                                                             #
# --------------------------------------------------------------------------- #
def rsi2(df, lower=10, upper=90):
    s = blank(df)
    r = ind.rsi(df["close"], 2)
    s["enter_long"] = r < lower
    s["enter_short"] = r > upper
    # side-aware exit: close longs when RSI recovers, shorts when RSI falls back
    s["exit_long"] = r > 50
    s["exit_short"] = r < 50
    return s


def bollinger_mr(df, n=20, k=2.0):
    s = blank(df)
    lower, mid, upper = ind.bollinger(df["close"], n, k)
    s["enter_long"] = df["close"] < lower
    s["enter_short"] = df["close"] > upper
    # exit when price returns to the moving average
    s["exit"] = (df["close"] >= mid) & (df["close"].shift(1) < mid) | \
                (df["close"] <= mid) & (df["close"].shift(1) > mid)
    return s


def zscore_mr(df, n=20, entry=2.0, exit_z=0.5):
    s = blank(df)
    mean = ind.sma(df["close"], n)
    sd = ind.rolling_std(df["close"], n)
    z = (df["close"] - mean) / sd
    s["enter_long"] = z < -entry
    s["enter_short"] = z > entry
    s["exit"] = z.abs() < exit_z
    return s


def bollinger_squeeze(df, n=20, k=2.0, squeeze_win=120, vol_n=20):
    """Low band-width compression, then a volume-confirmed break of the band."""
    s = blank(df)
    lower, mid, upper = ind.bollinger(df["close"], n, k)
    width = (upper - lower) / mid
    compressed = width < width.rolling(squeeze_win).quantile(0.25)
    vol_ok = df["volume"] > df["volume"].rolling(vol_n).mean()
    prior_compressed = compressed.shift(1).fillna(False)
    s["enter_long"] = prior_compressed & (df["close"] > upper) & vol_ok
    s["enter_short"] = prior_compressed & (df["close"] < lower) & vol_ok
    s["hold_bars"] = 10
    return s


# --------------------------------------------------------------------------- #
#  Range / breakout on prior-period levels                                    #
# --------------------------------------------------------------------------- #
def nr7_breakout(df):
    s = blank(df)
    rng = df["high"] - df["low"]
    is_nr7 = rng == rng.rolling(7).min()
    trig_hi = df["high"].where(is_nr7).ffill()
    trig_lo = df["low"].where(is_nr7).ffill()
    # only active for a few bars after the NR7
    bars_since = (~is_nr7).groupby(is_nr7.cumsum()).cumcount()
    active = bars_since <= 3
    s["enter_long"] = active & (df["close"] > trig_hi.shift(1))
    s["enter_short"] = active & (df["close"] < trig_lo.shift(1))
    s["hold_bars"] = 5
    return s


def inside_bar_breakout(df):
    s = blank(df)
    inside = (df["high"] < df["high"].shift(1)) & (df["low"] > df["low"].shift(1))
    trig_hi = df["high"].where(inside).ffill()
    trig_lo = df["low"].where(inside).ffill()
    bars_since = (~inside).groupby(inside.cumsum()).cumcount()
    active = bars_since <= 2
    s["enter_long"] = active & (df["close"] > trig_hi.shift(1))
    s["enter_short"] = active & (df["close"] < trig_lo.shift(1))
    s["hold_bars"] = 5
    return s


def prev_day_high_breakout(df):
    s = blank(df)
    s["enter_long"] = df["close"] > df["high"].shift(1)
    s["hold_bars"] = 3
    return s


def prev_day_low_breakdown(df):
    s = blank(df)
    s["enter_short"] = df["close"] < df["low"].shift(1)
    s["hold_bars"] = 3
    return s


def _prior_period_extreme(df, freq, which):
    """Highest high / lowest low of the *previous completed* calendar period,
    broadcast back to each bar. Uses only completed periods -> no lookahead."""
    grp = pd.Series(df.index.to_period(freq), index=df.index)
    if which == "high":
        per = df["high"].groupby(grp).max()
    else:
        per = df["low"].groupby(grp).min()
    prev = per.shift(1)
    return grp.map(prev)


def weekly_high_breakout(df):
    s = blank(df)
    lvl = _prior_period_extreme(df, "W", "high")
    s["enter_long"] = df["close"] > lvl
    s["hold_bars"] = 10
    return s


def weekly_low_breakdown(df):
    s = blank(df)
    lvl = _prior_period_extreme(df, "W", "low")
    s["enter_short"] = df["close"] < lvl
    s["hold_bars"] = 10
    return s


def monthly_high_breakout(df):
    s = blank(df)
    lvl = _prior_period_extreme(df, "M", "high")
    s["enter_long"] = df["close"] > lvl
    s["hold_bars"] = 20
    return s


def monthly_low_breakdown(df):
    s = blank(df)
    lvl = _prior_period_extreme(df, "M", "low")
    s["enter_short"] = df["close"] < lvl
    s["hold_bars"] = 20
    return s


# --------------------------------------------------------------------------- #
#  Gaps                                                                        #
# --------------------------------------------------------------------------- #
def gap_fill(df, k=1.0):
    """Fade an *unfilled* gap: target the prior close over the coming days."""
    s = blank(df)
    prev_close = df["close"].shift(1)
    gap = df["open"] - prev_close
    a = df["atr"]
    # gap down, still unfilled at today's close -> long toward prev close
    long_setup = (gap < -k * a) & (df["close"] < prev_close)
    short_setup = (gap > k * a) & (df["close"] > prev_close)
    s["enter_long"] = long_setup
    s["enter_short"] = short_setup
    s["target"] = np.where(long_setup, prev_close, np.where(short_setup, prev_close, np.nan))
    s["hold_bars"] = 5
    return s


def gap_and_go(df, k=1.0):
    """Gap in the trend direction with same-day momentum confirmation."""
    s = blank(df)
    prev_close = df["close"].shift(1)
    gap = df["open"] - prev_close
    a = df["atr"]
    s["enter_long"] = (gap > k * a) & (df["close"] > df["open"])
    s["enter_short"] = (gap < -k * a) & (df["close"] < df["open"])
    s["hold_bars"] = 3
    return s


# --------------------------------------------------------------------------- #
#  Seasonal / calendar (long-only in-market during a window)                  #
# --------------------------------------------------------------------------- #
def day_of_week(df, weekday=1):
    """Hold long overnight into the target weekday (default Tuesday=1)."""
    s = blank(df)
    dow = pd.Series(df.index.dayofweek, index=df.index)
    # enter at the close of the bar whose *next* bar is the target weekday
    s["enter_long"] = (dow.shift(-1) == weekday).fillna(False)
    s["hold_bars"] = 1
    return s


def turn_of_month(df):
    s = blank(df)
    month = df.index.to_period("M")
    dom_rank_end = pd.Series(month, index=df.index).groupby(month).cumcount(ascending=False)
    # last trading day of month -> enter long, hold into new month
    s["enter_long"] = dom_rank_end == 0
    s["hold_bars"] = 4
    return s


def month_end(df):
    s = blank(df)
    month = df.index.to_period("M")
    dom_rank_end = pd.Series(month, index=df.index).groupby(month).cumcount(ascending=False)
    s["enter_long"] = dom_rank_end == 1  # penultimate day
    s["hold_bars"] = 2
    return s


def holiday_effect(df):
    """Long into the session before a market holiday (detected as a calendar gap)."""
    s = blank(df)
    days_gap = df.index.to_series().diff().dt.days.shift(-1)
    pre_holiday = (days_gap > 1) & (df.index.dayofweek < 4)  # gap not just a weekend
    s["enter_long"] = pre_holiday.fillna(False).to_numpy()
    s["hold_bars"] = 1
    return s


# --------------------------------------------------------------------------- #
#  Filters / overlays (applied to a canonical base signal)                    #
# --------------------------------------------------------------------------- #
def volatility_scaling(df, ma=200):
    """Long-only trend base; the engine's ATR risk-sizing supplies the inverse-vol scaling."""
    s = blank(df)
    m = ind.sma(df["close"], ma)
    s["enter_long"] = df["close"] > m
    s["exit"] = df["close"] < m
    return s


def atr_vol_filter(df, entry=20):
    """Donchian breakout, taken only when ATR% sits in a moderate band."""
    s = donchian_breakout(df, entry, 10)
    atr_pct = df["atr"] / df["close"]
    med = atr_pct.rolling(100).median()
    ok = (atr_pct > 0.5 * med) & (atr_pct < 2.0 * med)
    s.loc[~ok, ["enter_long", "enter_short"]] = False
    return s


def adx_trend_filter(df, fast=20, slow=50, thr=25):
    s = ma_crossover(df, fast, slow)
    a = ind.adx(df, 14)
    weak = a < thr
    s.loc[weak, ["enter_long", "enter_short"]] = False
    return s


def relative_volume_filter(df, entry=20, thr=1.5, vol_n=20):
    s = donchian_breakout(df, entry, 10)
    relvol = df["volume"] / df["volume"].rolling(vol_n).mean()
    low = relvol < thr
    s.loc[low, ["enter_long", "enter_short"]] = False
    return s


def volume_breakout_confirmation(df, entry=20, vol_n=20):
    s = donchian_breakout(df, entry, 10)
    vol_ok = df["volume"] > df["volume"].rolling(vol_n).mean()
    s.loc[~vol_ok, ["enter_long", "enter_short"]] = False
    return s


def hurst_regime(df):
    """H>0.5 -> trend (MA), H<0.5 -> mean-reversion (RSI2), on a rolling window."""
    s = blank(df)
    h = ind.hurst(df["close"], 100)
    trend = ma_crossover(df, 20, 50)
    mr = rsi2(df, 10, 90)
    trending = h > 0.5
    mrev = h < 0.5
    s["enter_long"] = (trending & trend["enter_long"]) | (mrev & mr["enter_long"])
    s["enter_short"] = (trending & trend["enter_short"]) | (mrev & mr["enter_short"])
    s["exit"] = mrev & mr["exit"]
    return s


# --------------------------------------------------------------------------- #
#  Registry                                                                    #
# --------------------------------------------------------------------------- #
REGISTRY = [
    ("Time-Series Momentum (252d)", "trend", "", lambda df: time_series_momentum(df, 252)),
    ("MA Crossover 50/200", "trend", "", lambda df: ma_crossover(df, 50, 200)),
    ("MA Crossover 20/100", "trend", "", lambda df: ma_crossover(df, 20, 100)),
    ("MA Crossover 10/50", "trend", "", lambda df: ma_crossover(df, 10, 50)),
    ("MA Trend Following (200)", "trend", "long-only, pullback entry", lambda df: ma_trend_following(df)),
    ("Donchian Breakout 20/10 (Turtle)", "breakout", "pyramiding not modelled (single position)", lambda df: donchian_breakout(df, 20, 10)),
    ("Keltner Channel Breakout", "breakout", "", lambda df: keltner_breakout(df)),
    ("Supertrend (10,3)", "trend", "", lambda df: supertrend_strategy(df)),
    ("Volatility Breakout (ATR)", "breakout", "", lambda df: volatility_breakout(df)),
    ("RSI(2) MR 10/90", "mean-rev", "", lambda df: rsi2(df, 10, 90)),
    ("RSI(2) MR 5/95", "mean-rev", "", lambda df: rsi2(df, 5, 95)),
    ("Bollinger Band MR", "mean-rev", "", lambda df: bollinger_mr(df)),
    ("Z-Score MR (20,2)", "mean-rev", "", lambda df: zscore_mr(df)),
    ("Bollinger Squeeze Breakout", "breakout", "volume-confirmed", lambda df: bollinger_squeeze(df)),
    ("NR7 Breakout", "breakout", "", lambda df: nr7_breakout(df)),
    ("Inside Bar Breakout", "breakout", "", lambda df: inside_bar_breakout(df)),
    ("Previous Day High Breakout", "breakout", "", lambda df: prev_day_high_breakout(df)),
    ("Previous Day Low Breakdown", "breakout", "", lambda df: prev_day_low_breakdown(df)),
    ("Weekly High Breakout", "breakout", "", lambda df: weekly_high_breakout(df)),
    ("Weekly Low Breakdown", "breakout", "", lambda df: weekly_low_breakdown(df)),
    ("Monthly High Breakout", "breakout", "", lambda df: monthly_high_breakout(df)),
    ("Monthly Low Breakdown", "breakout", "", lambda df: monthly_low_breakdown(df)),
    ("Gap Fill (fade)", "gap", "", lambda df: gap_fill(df)),
    ("Gap and Go", "gap", "", lambda df: gap_and_go(df)),
    ("Day-of-Week Effect", "seasonal", "long overnight into Tue", lambda df: day_of_week(df, 1)),
    ("Turn-of-the-Month", "seasonal", "long-only", lambda df: turn_of_month(df)),
    ("Month-End Effect", "seasonal", "long-only", lambda df: month_end(df)),
    ("Holiday Effect", "seasonal", "long-only, pre-holiday", lambda df: holiday_effect(df)),
    ("Volatility Scaling", "overlay", "sizing overlay; ATR risk-sizing supplies inverse-vol", lambda df: volatility_scaling(df)),
    ("ATR Volatility Filter", "overlay", "filter on Donchian base", lambda df: atr_vol_filter(df)),
    ("ADX Trend Filter", "overlay", "filter on MA-crossover base", lambda df: adx_trend_filter(df)),
    ("Relative Volume Filter", "overlay", "filter on Donchian base", lambda df: relative_volume_filter(df)),
    ("Volume Breakout Confirmation", "overlay", "filter on Donchian base", lambda df: volume_breakout_confirmation(df)),
    ("Hurst Exponent Regime Filter", "overlay", "switches trend/MR by Hurst", lambda df: hurst_regime(df)),
]
