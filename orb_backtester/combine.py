#!/usr/bin/env python3
"""
combine.py  --  rank strategies and draw the 10 strongest
=========================================================
Reads the per-timeframe series dumps (output/series_{15m,30m,60m}.json) written
by run_tests.py, ranks every strategy by a transparent STRENGTH score, and draws
one graph per strategy for the 10 strongest -- each overlaying all three
timeframe equity curves AND buy-and-hold.

Strength score (stated up front, not tuned to a result):
  * mean profit factor across the timeframes where the sample is >= 300 trades
    (so a tiny-sample fluke can't top the list),
  * tie-broken by mean random-entry percentile (distinguishability from noise).
Strategies with no timeframe reaching 300 trades are listed but not ranked
(too few trades to be meaningful).

Output: output/top10/NN_<strategy>.png  and  output/top10/RANKING.md
"""

from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402

TFS = ["15m", "30m", "60m"]
COLORS = {"15m": "#2b6cb0", "30m": "#2f855a", "60m": "#c05621"}
MIN_N_FOR_RANK = 300
OUT = "output/top10"
START = 100_000.0


def load():
    data = {}
    for tf in TFS:
        path = f"output/series_{tf}.json"
        if os.path.exists(path):
            data[tf] = json.load(open(path))
    return data


def strength_table(data):
    names = set()
    for tf in data:
        names |= set(data[tf]["strategies"])
    rows = []
    for name in names:
        pfs, rnds, ns, verds = [], [], [], []
        for tf in TFS:
            s = data.get(tf, {}).get("strategies", {}).get(name)
            if not s:
                continue
            ns.append(s["n"])
            verds.append(s["verdict"])
            if s["n"] >= MIN_N_FOR_RANK:
                pfs.append(s["pf"])
                rnds.append(s["rnd_pct"])
        rankable = len(pfs) > 0
        rows.append({
            "name": name,
            "mean_pf": float(np.mean(pfs)) if rankable else np.nan,
            "mean_rnd": float(np.nanmean(rnds)) if rankable else np.nan,
            "max_n": max(ns) if ns else 0,
            "any_pass": any(v == "PASS" for v in verds),
            "rankable": rankable,
        })
    df = pd.DataFrame(rows)
    df = df.sort_values(["rankable", "mean_pf", "mean_rnd"],
                        ascending=[False, False, False]).reset_index(drop=True)
    return df


def _drawdown_pct(equity):
    """Drawdown series in % of the running peak."""
    e = np.asarray(equity, float)
    peak = np.maximum.accumulate(e)
    return (e - peak) / peak * 100.0


def plot_strategy(name, data, rank):
    fig, (ax, axd) = plt.subplots(2, 1, figsize=(11, 7),
                                  gridspec_kw={"height_ratios": [3, 1.4]},
                                  sharex=True)
    # buy-and-hold (use 15m full-range curve; near-identical across tfs)
    bh = data.get("15m", data[list(data)[0]])["_bh"]
    bh_x = pd.to_datetime(bh["dates"], utc=True).tz_convert(None)
    bh_dd = _drawdown_pct(bh["equity"])
    ax.plot(bh_x, bh["equity"], color="#999", lw=1.3, alpha=0.85,
            label=f"Buy & hold  {(bh['equity'][-1]/START-1)*100:+.0f}%  "
                  f"(maxDD {bh_dd.min():.0f}%)")
    axd.plot(bh_x, bh_dd, color="#999", lw=1.0, alpha=0.8)
    # strategy equity + drawdown per timeframe
    for tf in TFS:
        s = data.get(tf, {}).get("strategies", {}).get(name)
        if not s or not s["dates"]:
            continue
        x = pd.to_datetime(s["dates"], utc=True).tz_convert(None)
        dd = _drawdown_pct(s["equity"])
        ax.plot(x, s["equity"], color=COLORS[tf], lw=1.5,
                label=f"{tf}: PF {s['pf']:.2f}, {s['net_pct']*100:+.0f}%, "
                      f"maxDD {dd.min():.0f}%, rand {s['rnd_pct']:.0f}pct, "
                      f"n{s['n']} [{s['verdict']}]")
        axd.plot(x, dd, color=COLORS[tf], lw=1.2)
    ax.axhline(START, color="#bbb", ls="--", lw=0.8)
    ax.set_title(f"#{rank}  {name}  --  timeframes vs buy-and-hold (after costs)")
    ax.set_ylabel("Equity ($)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    # drawdown panel
    axd.axhline(-8, color="#c53030", ls=":", lw=0.9, alpha=0.7,
                label="−8% kill line")
    axd.set_ylabel("Drawdown (%)")
    axd.grid(alpha=0.25)
    axd.legend(loc="lower left", fontsize=7)
    axd.xaxis.set_major_locator(mdates.YearLocator())
    axd.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.tight_layout()
    os.makedirs(OUT, exist_ok=True)
    path = f"{OUT}/{rank:02d}_{name}.png"
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


def main():
    data = load()
    if not data:
        raise SystemExit("No series_*.json found -- run run_tests.py first.")
    df = strength_table(data)

    top = df[df["rankable"]].head(10)
    lines = ["# Strategy strength ranking", "",
             "Strength = mean profit factor across timeframes with >=300 trades, "
             "tie-broken by mean random-entry percentile. Strategies with no "
             "timeframe reaching 300 trades are unranked (too few trades).", "",
             "## Top 10 (graphed)", "",
             "| # | Strategy | mean PF | mean rand pct | max N | any PASS? |",
             "|---|---|---|---|---|---|"]
    paths = []
    for i, (_, r) in enumerate(top.iterrows(), 1):
        paths.append(plot_strategy(r["name"], data, i))
        lines.append(f"| {i} | {r['name']} | {r['mean_pf']:.3f} | "
                     f"{r['mean_rnd']:.0f} | {r['max_n']} | "
                     f"{'YES' if r['any_pass'] else 'no'} |")
    # also list the rest
    lines += ["", "## Unranked (max sample < 300 trades)", ""]
    for _, r in df[~df["rankable"]].iterrows():
        lines.append(f"- {r['name']} (max n={r['max_n']})")
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/RANKING.md", "w").write("\n".join(lines) + "\n")

    print("Top 10 by strength:")
    for i, (_, r) in enumerate(top.iterrows(), 1):
        print(f"  {i:2d}. {r['name']:24} meanPF {r['mean_pf']:.3f}  "
              f"rand {r['mean_rnd']:.0f}pct  maxN {r['max_n']}")
    print(f"\nWrote {len(paths)} graphs to {OUT}/ and RANKING.md")


if __name__ == "__main__":
    main()
