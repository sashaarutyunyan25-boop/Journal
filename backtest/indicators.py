"""Causal technical indicators. Every value at index i uses only bars <= i."""

from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"],
         (df["high"] - prev_close).abs(),
         (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    delta = s.diff()
    up = delta.clip(lower=0)
    down = -delta.clip(upper=0)
    roll_up = up.ewm(alpha=1 / n, adjust=False).mean()
    roll_down = down.ewm(alpha=1 / n, adjust=False).mean()
    rs = roll_up / roll_down.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.fillna(50)


def rolling_std(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).std(ddof=0)


def bollinger(s: pd.Series, n: int = 20, k: float = 2.0):
    mid = sma(s, n)
    sd = rolling_std(s, n)
    return mid - k * sd, mid, mid + k * sd


def donchian(df: pd.DataFrame, n: int):
    """Channel using bars strictly *before* the current one (no lookahead)."""
    hi = df["high"].rolling(n).max().shift(1)
    lo = df["low"].rolling(n).min().shift(1)
    return lo, hi


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(df)
    atr_n = tr.ewm(alpha=1 / n, adjust=False).mean()
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean().fillna(0)


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0) -> pd.Series:
    """Return the supertrend line; direction = sign(close - supertrend)."""
    hl2 = (df["high"] + df["low"]) / 2
    a = atr(df, n)
    upper = hl2 + mult * a
    lower = hl2 - mult * a
    close = df["close"].to_numpy().copy()
    up = upper.to_numpy().copy()
    lo = lower.to_numpy().copy()
    st = np.full(len(df), np.nan)
    dir_up = True
    for i in range(len(df)):
        if i == 0 or np.isnan(a.iloc[i]):
            st[i] = lo[i]
            continue
        # carry bands
        if close[i - 1] > st[i - 1]:
            lo[i] = max(lo[i], lo[i - 1]) if not np.isnan(lo[i - 1]) else lo[i]
        if close[i - 1] < st[i - 1]:
            up[i] = min(up[i], up[i - 1]) if not np.isnan(up[i - 1]) else up[i]
        if dir_up:
            st[i] = lo[i]
            if close[i] < st[i]:
                dir_up = False
                st[i] = up[i]
        else:
            st[i] = up[i]
            if close[i] > st[i]:
                dir_up = True
                st[i] = lo[i]
    return pd.Series(st, index=df.index)


def keltner(df: pd.DataFrame, n: int = 20, mult: float = 2.0):
    mid = ema(df["close"], n)
    a = atr(df, n)
    return mid - mult * a, mid, mid + mult * a


def hurst(s: pd.Series, window: int = 100) -> pd.Series:
    """Rolling Hurst exponent via rescaled-range on log returns."""
    logret = np.log(s / s.shift(1)).fillna(0).to_numpy()
    out = np.full(len(s), np.nan)
    lags = np.arange(2, 20)
    for i in range(window, len(s)):
        seg = logret[i - window + 1: i + 1]
        tau = []
        for lag in lags:
            diff = seg[lag:] - seg[:-lag]
            tau.append(np.sqrt(np.std(diff)))
        tau = np.array(tau)
        good = tau > 0
        if good.sum() < 3:
            continue
        poly = np.polyfit(np.log(lags[good]), np.log(tau[good]), 1)
        out[i] = poly[0] * 2.0
    return pd.Series(out, index=s.index)


def session_vwap(df: pd.DataFrame) -> pd.Series:
    """Intraday VWAP that resets each session (day). Cumulative within a day."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"]
    day = df.index.tz_convert("America/New_York").normalize() if df.index.tz is not None else df.index.normalize()
    grp = pd.Series(day, index=df.index)
    cum_pv = pv.groupby(grp).cumsum()
    cum_v = df["volume"].groupby(grp).cumsum().replace(0, np.nan)
    return cum_pv / cum_v
