#!/usr/bin/env python3
"""
diagnostic_autocorr.py  --  Strategy list item #96 ("DO THIS FIRST")
====================================================================
A diagnostic, NOT a strategy. Question: does NQ/NAS100 intraday TREND (momentum)
or MEAN-REVERT? The answer decides whether to prioritise reversion or momentum
strategies from the test list -- "one test saves weeks".

Two independent measures, each computed at 15m / 30m / 60m so we can check the
answer is consistent across timeframes (consistency = signal, disagreement =
noise):

  1. Lag-k autocorrelation of bar-to-bar returns, pooled WITHIN sessions (so
     overnight gaps never enter a return). Negative lag-1 => mean reversion;
     positive => momentum/trend; ~0 => random walk.

  2. Hurst exponent via the aggregated-variance method on the within-session
     return series. H < 0.5 => mean-reverting, H = 0.5 => random walk,
     H > 0.5 => trending/persistent.

No lookahead concerns: this only characterises the series, it places no trades.
"""

from __future__ import annotations

import datetime as dt
import numpy as np
import pandas as pd

TZ = "America/New_York"
BASE_CSV = "data/ndx_15m_dukascopy.csv"


def load_15m_rth() -> pd.DataFrame:
    d = pd.read_csv(BASE_CSV)
    idx = pd.DatetimeIndex(
        pd.to_datetime(d["timestamp"].values, unit="ms", utc=True)
    ).tz_convert(TZ)
    df = pd.DataFrame({"open": d["open"].values, "high": d["high"].values,
                       "low": d["low"].values, "close": d["close"].values},
                      index=idx).sort_index()
    t = df.index.time
    return df[(t >= dt.time(9, 30)) & (t < dt.time(16, 0))]


def resample(df15: pd.DataFrame, minutes: int) -> pd.DataFrame:
    if minutes == 15:
        return df15
    rule = f"{minutes}min"
    out = []
    for _, day in df15.groupby(df15.index.normalize()):
        day = day.sort_index()
        out.append(day.resample(rule, origin=day.index[0], label="left",
                                closed="left")
                      .agg({"open": "first", "high": "max", "low": "min",
                            "close": "last"}).dropna(how="any"))
    return pd.concat(out).sort_index()


def within_session_log_returns(df: pd.DataFrame) -> np.ndarray:
    """Concatenate log returns computed WITHIN each session (drop the first bar
    of each session so no overnight gap contaminates the series)."""
    parts = []
    for _, day in df.groupby(df.index.normalize()):
        c = day["close"].values
        if len(c) < 3:
            continue
        parts.append(np.diff(np.log(c)))
    return np.concatenate(parts) if parts else np.array([])


def autocorr(x: np.ndarray, k: int) -> float:
    if len(x) <= k:
        return np.nan
    a, b = x[:-k], x[k:]
    a = a - a.mean()
    b = b - b.mean()
    denom = np.sqrt((a @ a) * (b @ b))
    return float((a @ b) / denom) if denom > 0 else np.nan


def hurst_aggvar(x: np.ndarray) -> float:
    """Hurst via aggregated variance: Var of block-means ~ m^(2H-2)."""
    x = x - x.mean()
    ms = [2, 4, 8, 16, 32, 64, 128]
    ms = [m for m in ms if m < len(x) // 4]
    if len(ms) < 3:
        return np.nan
    variances = []
    for m in ms:
        n = len(x) // m
        blocks = x[:n * m].reshape(n, m).mean(axis=1)
        variances.append(np.var(blocks))
    logm = np.log(ms)
    logv = np.log(variances)
    slope = np.polyfit(logm, logv, 1)[0]   # = 2H - 2
    return (slope + 2) / 2.0


def main():
    df15 = load_15m_rth()
    print(f"Loaded {len(df15):,} 15m RTH bars, "
          f"{df15.index.normalize().nunique()} sessions "
          f"({df15.index.min().date()} -> {df15.index.max().date()})\n")

    line = "=" * 72
    print(line)
    print("  DIAGNOSTIC #96 -- does NQ/NAS100 intraday TREND or MEAN-REVERT?")
    print(line)
    print(f"  {'TF':>4} | {'AC(1)':>8} {'AC(2)':>8} {'AC(3)':>8} | "
          f"{'Hurst':>6} | verdict")
    print("  " + "-" * 62)

    verdicts = []
    for minutes in (15, 30, 60):
        df = resample(df15, minutes)
        r = within_session_log_returns(df)
        ac1, ac2, ac3 = autocorr(r, 1), autocorr(r, 2), autocorr(r, 3)
        h = hurst_aggvar(r)
        # Verdict from lag-1 autocorr (dominant signal) + Hurst confirmation.
        if ac1 < -0.02:
            v = "MEAN-REVERT"
        elif ac1 > 0.02:
            v = "TREND"
        else:
            v = "random walk"
        verdicts.append(v)
        print(f"  {str(minutes)+'m':>4} | {ac1:>8.3f} {ac2:>8.3f} {ac3:>8.3f} "
              f"| {h:>6.3f} | {v}  (n={len(r):,})")

    print("  " + "-" * 62)
    consistent = len(set(verdicts)) == 1
    print(f"  Consistency across timeframes: "
          f"{'YES -> ' + verdicts[0] if consistent else 'NO (mixed) -> weak'}")
    print(line)
    print("  INTERPRETATION:")
    if consistent and verdicts[0] == "MEAN-REVERT":
        print("    NQ intraday mean-reverts at these horizons. PRIORITISE the")
        print("    reversion families (Section 3, VWAP/level fades in 4 & 7).")
        print("    De-prioritise raw breakout/momentum (already saw ORB fail).")
    elif consistent and verdicts[0] == "TREND":
        print("    NQ intraday trends. Prioritise momentum/breakout families")
        print("    (Sections 8, Donchian, pullback-to-EMA).")
    else:
        print("    Signal is weak/near random-walk or inconsistent across")
        print("    timeframes. Expect thin edges; lean on level- and flow-based")
        print("    context rather than raw price autocorrelation.")
    print(line)


if __name__ == "__main__":
    main()
