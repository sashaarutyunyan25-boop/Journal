#!/usr/bin/env python3
"""
run_tests.py  --  run strategies from the test list through the shared engine
=============================================================================
Runs each registered strategy across timeframes, scores it against the
pre-committed kill criteria + buy-and-hold + the random-entry Monte-Carlo
benchmark, splits the result by year (decay check), and writes:

  * a console report per strategy
  * output/eq/<strategy>_<tf>.png   (equity curve with buy-and-hold overlay)
  * results_log.md                  (one row per strategy/timeframe, incl.
                                      rejections and the reason)

Interpretation rule (the user's, applied literally): we are NOT hunting the
best configuration. A strategy only counts as a real signal if it is consistent
across timeframes AND years AND clears the random-entry benchmark. A single
standout surrounded by failures is noise-fitting, and the report says so.

Usage:
    python run_tests.py                 # all strategies, 15m/30m/60m
    python run_tests.py --only rsi2 gap_fill
    python run_tests.py --tfs 15m       # single timeframe
    python run_tests.py --quick         # skip the (slow) random benchmark
"""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import engine as E
from strategies import REGISTRY

MIN_TRADES = 800
EQ_DIR = "output/eq"


def yearly_pf(trades) -> dict[int, float]:
    by: dict[int, list] = {}
    for t in trades:
        by.setdefault(t.session.year, []).append(t.net_pnl)
    out = {}
    for y, ns in by.items():
        a = np.array(ns)
        gp, gl = a[a > 0].sum(), -a[a < 0].sum()
        out[y] = (gp / gl) if gl > 0 else np.inf
    return out


def save_equity_png(trades, bars, m, name, tf):
    os.makedirs(EQ_DIR, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    # Strategy equity by trade date.
    x = [t.entry_time for t in trades]
    ax.plot(x, m["equity"][1:], color="#2b6cb0", lw=1.4,
            label=f"{name} ({tf})  {m['net_pct']*100:+.1f}%")
    ax.axhline(E.STARTING_EQUITY, color="#888", ls="--", lw=0.8)
    # Buy-and-hold overlay, scaled to the same starting equity.
    day = bars.index.normalize()
    seg = bars[(day >= m["first"]) & (day <= m["last"])]
    bh_eq = E.STARTING_EQUITY * seg["close"] / seg["close"].iloc[0]
    ax.plot(seg.index, bh_eq.values, color="#c05621", lw=1.2, alpha=0.7,
            label=f"Buy & hold  {(bh_eq.iloc[-1]/E.STARTING_EQUITY-1)*100:+.1f}%")
    ax.set_title(f"{name}  [{tf}]  vs buy-and-hold  (after costs)")
    ax.set_ylabel("Equity ($)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    path = f"{EQ_DIR}/{name}_{tf}.png"
    fig.savefig(path, dpi=100)
    plt.close(fig)
    return path


def run_one(name, fn, bars, ctx, tf, do_random=True):
    trades = E.run_strategy(fn, bars, ctx)
    m = E.metrics(trades)
    if m["n"] == 0:
        return {"name": name, "tf": tf, "n": 0, "verdict": "NO TRADES"}

    bh = E.buy_hold(bars, m["first"], m["last"])
    trades_2x = E.run_strategy(fn, bars, ctx, slippage=E.SLIPPAGE_POINTS * 2)
    m2x = E.metrics(trades_2x)
    rnd = E.random_entry_benchmark(trades, bars) if do_random else {}

    checks = E.kill_criteria(m, bh, m2x, rnd)
    passed = all(c[1] for c in checks)
    enough = m["n"] >= MIN_TRADES
    verdict = ("PASS" if passed else "REJECT") if enough else "INSUFFICIENT-N"

    png = save_equity_png(trades, bars, m, name, tf)
    yr = yearly_pf(trades)

    # ---- console ----
    print(f"\n{'-'*74}\n  {name}  [{tf}]   ({REGISTRY[name][3]})")
    print(f"    trades {m['n']}  (L{m['long']}/S{m['short']})   "
          f"win {m['win_rate']*100:.1f}%   PF {m['pf']:.3f}   "
          f"exp ${m['expectancy']:.2f}")
    print(f"    net {m['net_pct']*100:+.1f}%   ann {m['ann_return']*100:+.1f}%   "
          f"maxDD {m['max_dd_pct']*100:.1f}%   "
          f"| B&H ann {bh.get('ann',0)*100:+.1f}% DD {bh.get('max_dd_pct',0)*100:.1f}%")
    if rnd:
        print(f"    random-entry: real ${rnd['real']:.0f} vs random mean "
              f"${rnd['mean']:.0f} [p5 ${rnd['p05']:.0f}, p95 ${rnd['p95']:.0f}]"
              f"  -> {rnd['percentile']:.0f}th percentile")
    for label, ok, val in checks:
        print(f"      [{'PASS' if ok else 'FAIL'}] {label:32} ({val})")
    yrs = " ".join(f"{y}:{('%.2f'%v) if v!=np.inf else 'inf'}"
                   for y, v in sorted(yr.items()))
    print(f"    yearly PF: {yrs}")
    print(f"    => {verdict}   chart: {png}")

    return {"name": name, "tf": tf, "n": m["n"], "win": m["win_rate"],
            "pf": m["pf"], "pf2x": m2x["pf"], "net_pct": m["net_pct"],
            "ann": m["ann_return"], "dd": m["max_dd_pct"],
            "bh_ann": bh.get("ann", 0), "bh_dd": bh.get("max_dd_pct", 0),
            "rnd_pct": rnd.get("percentile", np.nan), "verdict": verdict,
            "rationale": REGISTRY[name][3],
            # equity series for the combined multi-timeframe graphs
            "dates": [t.entry_time.isoformat() for t in trades],
            "equity": [round(float(e), 2) for e in m["equity"][1:]]}


def write_log(rows, path="results_log.md"):
    lines = ["# Strategy test results log", "",
             "Fixed rules: 1% risk/trade, $2/side + 1pt slippage, one trade/"
             "session, 2020–2026 ^NDX/NAS100. Kill: PF<1.2, loses to B&H "
             "risk-adjusted, DD>8%, dies at 2× slippage, or fails the random-"
             "entry benchmark (<95th pct). Min sample 800 trades.", "",
             "| Strategy | TF | N | Win% | PF | PF2× | Net% | maxDD | B&H ann | "
             "Rand pct | Verdict | Rationale |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["name"], r["tf"])):
        if r.get("n", 0) == 0:
            lines.append(f"| {r['name']} | {r['tf']} | 0 | — | — | — | — | — | "
                         f"— | — | {r['verdict']} | — |")
            continue
        lines.append(
            f"| {r['name']} | {r['tf']} | {r['n']} | {r['win']*100:.0f}% | "
            f"{r['pf']:.2f} | {r['pf2x']:.2f} | {r['net_pct']*100:+.0f}% | "
            f"{r['dd']*100:.0f}% | {r['bh_ann']*100:+.0f}% | "
            f"{r['rnd_pct']:.0f} | {r['verdict']} | {r['rationale']} |")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nWrote {path} ({len(rows)} rows)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+", default=None)
    ap.add_argument("--tfs", nargs="+", default=["15m", "30m", "60m"])
    ap.add_argument("--quick", action="store_true", help="skip random benchmark")
    ap.add_argument("--log", default="results_log.md")
    args = ap.parse_args()

    names = args.only or list(REGISTRY.keys())
    rows = []
    for tf in args.tfs:
        bars = E.load_bars(tf)
        ctx = E.daily_context(bars)
        print(f"\n{'='*74}\n  TIMEFRAME {tf}  "
              f"({bars.index.normalize().nunique()} sessions)\n{'='*74}")
        # buy-and-hold curve for this timeframe (full range) for the graphs.
        bh_close = bars["close"]
        bh_series = {"dates": [i.isoformat() for i in bars.index],
                     "equity": [round(float(E.STARTING_EQUITY * c /
                                bh_close.iloc[0]), 2) for c in bh_close]}
        tf_rows = []
        for name in names:
            fn = REGISTRY[name][0]
            r = run_one(name, fn, bars, ctx, tf, do_random=not args.quick)
            rows.append(r)
            tf_rows.append(r)
        # dump this timeframe's series + metrics for the combiner
        import json
        payload = {"_bh": bh_series, "strategies": {
            r["name"]: {k: r[k] for k in
                        ("dates", "equity", "pf", "pf2x", "net_pct", "dd",
                         "ann", "rnd_pct", "verdict", "n", "win")}
            for r in tf_rows if r.get("n", 0) > 0}}
        with open(f"output/series_{tf}.json", "w") as f:
            json.dump(payload, f)
    write_log(rows, args.log)


if __name__ == "__main__":
    main()
