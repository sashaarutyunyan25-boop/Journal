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
# high-contrast, CVD-aware categorical order (dataviz default ramps + 2 extras)
PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#4a3aa7", "#e34948",
           "#e87ba4", "#008300", "#a86a2a", "#2a78d6", "#eb6834"]
DASH = ["-"] * 8 + [(0, (6, 2)), (0, (6, 2))]  # slots 9-10 reuse hues w/ dashes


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


def plot(df, results, bh_ret):
    ranked = sorted(results, key=lambda r: r.metrics["net_return_pct"], reverse=True)[:10]

    plt.rcParams.update({
        "font.size": 11, "font.family": "DejaVu Sans",
        "axes.edgecolor": "#d9d9d4", "axes.linewidth": 0.8,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    })
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(12, 8.6), sharex=True, height_ratios=[1.55, 1],
        gridspec_kw={"hspace": 0.12},
    )

    for i, res in enumerate(ranked):
        eq = weekly(res.equity)
        dd = drawdown_pct(eq)
        col, ls = PALETTE[i], DASH[i]
        lw = 2.4 if not res.failed else 1.7           # survivors thicker
        m = res.metrics
        tag = "survived" if not res.failed else "failed"
        label = f"{i+1}. {res.name}  ({m['net_return_pct']:+.1f}%, {tag})"
        ax1.plot(eq.index, eq.values, color=col, ls=ls, lw=lw, label=label,
                 zorder=5 if not res.failed else 3, solid_capstyle="round")
        ax2.plot(dd.index, dd.values, color=col, ls=ls, lw=lw,
                 zorder=5 if not res.failed else 3, solid_capstyle="round")

    # reference lines
    for ax, y in [(ax1, START), (ax1, START * 0.90)]:
        pass
    ax1.axhline(START, color=INK2, lw=0.9, ls=":", alpha=0.7)
    ax1.axhline(START * 0.90, color=LIMIT_COL, lw=1.1, ls=(0, (4, 3)), alpha=0.9)
    ax1.text(df.index[0].tz_localize(None), START * 0.90, "  10% drawdown limit ($22,500)",
             color=LIMIT_COL, fontsize=9, va="bottom", ha="left")
    ax1.text(df.index[0].tz_localize(None), START, "  start $25,000", color=INK2,
             fontsize=9, va="bottom", ha="left", alpha=0.8)
    ax1.set_ylabel("Account equity ($)")
    ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax1.set_ylim(21_800, 33_000)
    ax1.set_title("Ten best strategies by net return — MES \\$5/pt, \\$25k prop rules  ·  daily, 2005–2026",
                  fontsize=13, fontweight="bold", color=INK, loc="left", pad=10)
    ax1.grid(axis="y", color="#e9e9e4", lw=0.7)
    for s in ("top", "right"):
        ax1.spines[s].set_visible(False)
    ax1.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False, fontsize=9.5,
               title="ranked by net return", title_fontsize=9.5, alignment="left")

    ax2.axhline(-10, color=LIMIT_COL, lw=1.1, ls=(0, (4, 3)), alpha=0.9)
    ax2.text(df.index[-1].tz_localize(None), -10, "10% limit  ", color=LIMIT_COL,
             fontsize=9, va="center", ha="right")
    ax2.axhline(0, color=INK2, lw=0.8, alpha=0.5)
    ax2.set_ylabel("Drawdown (% of start)")
    ax2.set_ylim(-12.5, 1.0)
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax2.grid(axis="y", color="#e9e9e4", lw=0.7)
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)
    ax2.xaxis.set_major_locator(mdates.YearLocator(2))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax2.set_xlabel("Weekly-resampled equity  ·  thick line = survived the 10% rule, thin = account closed (flatlines at breach)")

    surv = [r.name for r in results if not r.failed]
    fig.text(0.008, 0.006,
             f"Only {len(surv)} of {len(results)} strategies survived the 10% drawdown rule: {', '.join(surv)}.   "
             f"Buy & hold (1 unsized contract) returned {bh_ret:+.0f}% (ends ~$56k) — off this risk scale, so not plotted.",
             fontsize=8.5, color=INK2)

    out = os.path.join(RESULTS_DIR, "top10_equity_drawdown.png")
    fig.savefig(out, dpi=185, bbox_inches="tight", facecolor=SURFACE)
    print("wrote", out)
    for i, r in enumerate(ranked):
        print(f"  {i+1:2d}. {r.name:34s} {r.metrics['net_return_pct']:+6.1f}%  DD {r.metrics['max_dd_pct']:4.1f}%  "
              f"{'survived' if not r.failed else 'FAILED'}")
    return out


if __name__ == "__main__":
    df, results, bh_ret = run_all_daily()
    plot(df, results, bh_ret)
