"""
Rank every daily strategy and chart the ten best (by net return) as smooth,
weekly-resampled equity curves (top) with their drawdowns (bottom), under the
$25k / 10% prop rules. Survivors of the drawdown rule are marked.

Buy & hold is reported in the caption but not drawn: 1 unsized contract over
2005-2026 ends near $56k, a different risk scale that would flatten the
risk-sized strategy curves. Saves results/top10_equity_drawdown.png.
"""

from __future__ import annotations

import dataclasses
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import data as datamod
import indicators as ind
from engine import Config, run_backtest
import strategies_daily as sd
from run import STOP_MULT, DEFAULT_STOP_MULT, RESULTS_DIR, SYMBOL, DAILY_START, DAILY_END

START = 25_000.0
SURFACE = "#fcfcfb"
INK, INK2 = "#0b0b0b", "#52514e"
LIMIT_COL = "#e34948"
SURV_COL = "#2a78d6"   # survived the 10% rule (blue)
FAIL_COL = "#eb6834"   # account closed (orange) -- blue/orange is the CVD-safe pair


def run_all_daily():
    df = datamod.get_daily(SYMBOL, DAILY_START, DAILY_END).copy()
    df["atr"] = ind.atr(df, 14)
    base = Config()
    out = []
    for name, cat, note, fn in sd.REGISTRY:
        cfg = dataclasses.replace(base, atr_stop_mult=STOP_MULT.get(name, DEFAULT_STOP_MULT))
        sig = fn(df).reindex(df.index).fillna({"enter_long": False, "enter_short": False, "exit": False})
        res = run_backtest(df, sig, cfg, name=name)
        out.append(res)
    # buy & hold reference number (1 contract, unsized)
    bh_final = START + (df["close"].iloc[-1] - df["open"].iloc[0]) * base.point_value
    return df, out, (bh_final - START) / START * 100


def weekly(eq: pd.Series) -> pd.Series:
    s = eq.copy()
    s.index = s.index.tz_localize(None)
    return s.resample("W").last().ffill()


def drawdown_pct(eq: pd.Series) -> pd.Series:
    peak = eq.cummax()
    return (eq - peak) / START * 100.0


def _breach_point(res, eq_weekly):
    """Return (timestamp, equity) where the account was closed, else None."""
    if not res.failed or not res.trades:
        return None
    t = pd.Timestamp(res.trades[-1].exit_time).tz_localize(None)
    idx = eq_weekly.index
    pos = idx.searchsorted(t)
    pos = min(pos, len(idx) - 1)
    return idx[pos], eq_weekly.iloc[pos]


def plot(df, results, bh_ret):
    ranked = sorted(results, key=lambda r: r.metrics["net_return_pct"], reverse=True)[:10]

    plt.rcParams.update({
        "font.size": 11, "font.family": "DejaVu Sans",
        "axes.edgecolor": "#d9d9d4", "axes.linewidth": 0.8,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    })
    fig, axes = plt.subplots(5, 2, figsize=(13, 13.5), sharex=True, sharey=True)
    fig.subplots_adjust(hspace=0.55, wspace=0.09, top=0.9, bottom=0.075, left=0.075, right=0.985)

    for i, res in enumerate(ranked):
        ax = axes[i // 2, i % 2]
        eq = weekly(res.equity)
        m = res.metrics
        col = SURV_COL if not res.failed else FAIL_COL
        status = "SURVIVED" if not res.failed else "ACCOUNT CLOSED"

        # reference lines
        ax.axhline(START, color=INK2, lw=0.8, ls=":", alpha=0.55)
        ax.axhline(START * 0.90, color=LIMIT_COL, lw=1.0, ls=(0, (4, 3)), alpha=0.8)
        # underwater shade: distance below running peak
        peak = eq.cummax()
        ax.fill_between(eq.index, eq.values, peak.values, color=col, alpha=0.10, lw=0)
        ax.plot(eq.index, eq.values, color=col, lw=1.9, solid_capstyle="round", zorder=4)

        bp = _breach_point(res, eq)
        if bp is not None:
            ax.scatter([bp[0]], [bp[1]], s=42, color=LIMIT_COL, zorder=6,
                       edgecolor=SURFACE, linewidth=1.4)

        ax.set_title(f"{i+1}.  {res.name}", fontsize=11, fontweight="bold",
                     color=INK, loc="left", pad=15)
        ax.text(0.0, 1.045, f"{m['net_return_pct']:+.1f}%   ·   max DD {m['max_dd_pct']:.1f}%   ·   {status}",
                transform=ax.transAxes, fontsize=9.5, color=col, fontweight="bold", va="bottom")

        ax.set_ylim(21_600, 33_200)
        ax.grid(axis="y", color="#edece7", lw=0.6)
        ax.yaxis.set_major_locator(plt.MultipleLocator(4000))
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v/1000:.0f}k"))
        ax.xaxis.set_major_locator(mdates.YearLocator(5))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    fig.suptitle("Ten best strategies — account equity under \\$25k / 10% prop rules  (MES \\$5/pt, daily 2005–2026)",
                 fontsize=15, fontweight="bold", color=INK, x=0.075, ha="left", y=0.965)
    fig.text(0.075, 0.935,
             "Ranked by net return · weekly equity · dotted = \\$25k start · red dashed = 10% limit "
             "· red dot = account closed · shaded = drawdown below peak",
             fontsize=10, color=INK2, ha="left")

    surv = [r.name for r in results if not r.failed]
    fig.text(0.075, 0.028,
             f"Only {len(surv)} of {len(results)} strategies survived the 10% drawdown rule: {', '.join(surv)}.",
             fontsize=9.5, color=INK, fontweight="bold", ha="left")
    fig.text(0.075, 0.008,
             f"Buy & hold (1 unsized contract) returned {bh_ret:+.0f}% over the same window (ends ~$56k) — a different risk scale, so not shown here.",
             fontsize=9, color=INK2, ha="left")

    out = os.path.join(RESULTS_DIR, "top10_equity_drawdown.png")
    fig.savefig(out, dpi=175, facecolor=SURFACE)
    print("wrote", out)
    for i, r in enumerate(ranked):
        print(f"  {i+1:2d}. {r.name:34s} {r.metrics['net_return_pct']:+6.1f}%  DD {r.metrics['max_dd_pct']:4.1f}%  "
              f"{'survived' if not r.failed else 'FAILED'}")
    return out


if __name__ == "__main__":
    df, results, bh_ret = run_all_daily()
    plot(df, results, bh_ret)
