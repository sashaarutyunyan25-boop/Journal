#!/usr/bin/env python3
"""
plot_timeframes.py
------------------
Overlay the strategy's equity curves for every timeframe on one shared DATE
axis, so 15m / 30m / 60m can be compared directly. Reads the per-timeframe
trade logs the backtester writes (output/trades_<tf>.csv) and plots each one's
running equity (`equity_after`) against `entry_time`.

Usage:
    python plot_timeframes.py                       # 15m,30m,60m (defaults)
    python plot_timeframes.py --tfs 5m 15m 30m 60m  # any set present in output/
"""

from __future__ import annotations

import argparse
import os

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402

STARTING_EQUITY = 100_000.0
COLORS = {"5m": "#805ad5", "15m": "#2b6cb0", "30m": "#2f855a",
          "60m": "#c05621", "1h": "#c05621"}


def main():
    ap = argparse.ArgumentParser(description="Overlay equity curves by timeframe.")
    ap.add_argument("--tfs", nargs="+", default=["15m", "30m", "60m"])
    ap.add_argument("--out", default="output/equity_curves_all_timeframes.png")
    args = ap.parse_args()

    fig, ax = plt.subplots(figsize=(12, 7))
    summary = []

    for tf in args.tfs:
        path = f"output/trades_{tf}.csv"
        if not os.path.exists(path):
            print(f"  skip {tf}: {path} not found")
            continue
        df = pd.read_csv(path)
        # Parse with utc=True so the mixed EST/EDT offsets become a proper
        # datetime64 axis (not object dtype), then drop tz for plotting.
        et = pd.to_datetime(df["entry_time"], utc=True).dt.tz_convert(None)
        df = df.assign(entry_time=et).sort_values("entry_time")
        # Prepend the starting point so every line begins at $100k.
        x = [df["entry_time"].iloc[0]] + list(df["entry_time"])
        y = [STARTING_EQUITY] + list(df["equity_after"])
        final = df["equity_after"].iloc[-1]
        ret = final / STARTING_EQUITY - 1
        ax.plot(x, y, lw=1.6, color=COLORS.get(tf, None),
                label=f"{tf}  ({len(df)} trades, {ret*100:+.1f}%)")
        summary.append((tf, len(df), ret))

    ax.axhline(STARTING_EQUITY, color="#888", ls="--", lw=0.9,
               label="Starting equity ($100k)")
    ax.set_title("ORB strategy equity curves by timeframe  "
                 "(^NDX/NQ, 2020–2026, after realistic costs)")
    ax.set_ylabel("Equity ($)")
    ax.set_xlabel("Date")
    ax.grid(alpha=0.25)
    ax.legend(loc="upper left", fontsize=9)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.tight_layout()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    fig.savefig(args.out, dpi=120)
    plt.close(fig)
    print(f"Saved {args.out}")
    for tf, n, r in summary:
        print(f"  {tf:>4}: {n} trades, final return {r*100:+.1f}%")


if __name__ == "__main__":
    main()
