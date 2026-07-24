"""
Chart the Opening Range Breakout strategies at 15 / 30 / 60-minute opening-range
windows against a buy-and-hold benchmark: equity curves (top) and drawdown
(bottom), over the intraday sample. Saves results/orb_equity_drawdown.png.
"""

from __future__ import annotations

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
import strategies_intraday as si
from run import _rth, RESULTS_DIR, SYMBOL

# validated categorical hues (dataviz default theme, light mode) + neutral benchmark
COL = {15: "#2a78d6", 30: "#eb6834", 60: "#1baf7a"}
BH_COL = "#8a8a86"
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK2 = "#52514e"
LIMIT_COL = "#e34948"

START = 25_000.0
DD_LIMIT_PCT = -10.0


def build():
    full = datamod.get_intraday(SYMBOL, "5m", "60d", include_prepost=True)
    df = _rth(full).copy()
    df["atr"] = ind.atr(df, 14)
    cfg = Config(periods_per_year=78 * 252, session_exit=True)  # default 2*ATR stop

    curves = {}
    for minutes in (15, 30, 60):
        sig = si.opening_range_breakout(df, minutes).reindex(df.index)
        res = run_backtest(df, sig, cfg, name=f"ORB {minutes}m")
        curves[minutes] = res

    # buy & hold: 1 contract held across the window, on the same RTH bars
    entry = df["open"].iloc[0]
    bh = START + (df["close"] - entry) * cfg.point_value
    return df, curves, bh


def drawdown_pct(eq: pd.Series) -> pd.Series:
    peak = eq.cummax()
    return (eq - peak) / START * 100.0


def breach_point(eq: pd.Series):
    dd = drawdown_pct(eq)
    hit = dd <= DD_LIMIT_PCT
    if hit.any():
        t = hit.idxmax()
        return t, eq.loc[t], dd.loc[t]
    return None


def plot(df, curves, bh):
    plt.rcParams.update({
        "font.size": 11, "font.family": "DejaVu Sans",
        "axes.edgecolor": "#d9d9d4", "axes.linewidth": 0.8,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    })
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(11, 8.2), sharex=True, height_ratios=[1.5, 1],
        gridspec_kw={"hspace": 0.12},
    )

    # ---- equity panel ----
    for m in (15, 30, 60):
        eq = curves[m].equity
        ax1.plot(eq.index, eq.values, color=COL[m], lw=1.8, label=f"ORB {m}-min", zorder=3)
        bp = breach_point(eq)
        if bp:
            ax1.scatter([bp[0]], [bp[1]], color=COL[m], s=34, zorder=5,
                        edgecolor=SURFACE, linewidth=1.5)
    ax1.plot(bh.index, bh.values, color=BH_COL, lw=1.6, ls=(0, (5, 2)),
             label="Buy & Hold (1 contract)", zorder=2)

    ax1.axhline(START, color=INK2, lw=0.9, ls=":", alpha=0.7)
    ax1.axhline(START * 0.90, color=LIMIT_COL, lw=1.1, ls=(0, (4, 3)), alpha=0.9)
    ax1.text(df.index[-1], START * 0.90, "10% drawdown limit ($22,500)  ",
             color=LIMIT_COL, fontsize=9, va="bottom", ha="right")
    ax1.text(df.index[-1], START, "start $25,000  ", color=INK2, fontsize=9,
             va="bottom", ha="right", alpha=0.8)

    ax1.set_ylabel("Account equity ($)")
    ax1.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v:,.0f}"))
    ax1.set_title("Opening Range Breakout — equity and drawdown  ·  MES \\$5/pt, \\$25k prop rules",
                  fontsize=13, fontweight="bold", color=INK, loc="left", pad=10)
    leg = ax1.legend(loc="center left", bbox_to_anchor=(0.30, 0.40), frameon=True,
                     fontsize=10, ncol=1, facecolor=SURFACE, edgecolor="#e0e0da", framealpha=0.92)
    leg.get_frame().set_linewidth(0.8)
    ax1.grid(axis="y", color="#e9e9e4", lw=0.7)
    for s in ("top", "right"):
        ax1.spines[s].set_visible(False)

    # ---- drawdown panel ----
    for m in (15, 30, 60):
        dd = drawdown_pct(curves[m].equity)
        ax2.plot(dd.index, dd.values, color=COL[m], lw=1.6, label=f"ORB {m}-min", zorder=3)
    dd_bh = drawdown_pct(bh)
    ax2.plot(dd_bh.index, dd_bh.values, color=BH_COL, lw=1.4, ls=(0, (5, 2)),
             label="Buy & Hold", zorder=2)
    ax2.axhline(DD_LIMIT_PCT, color=LIMIT_COL, lw=1.1, ls=(0, (4, 3)), alpha=0.9)
    ax2.text(df.index[-1], DD_LIMIT_PCT, "10% limit  ", color=LIMIT_COL, fontsize=9,
             va="center", ha="right")
    ax2.axhline(0, color=INK2, lw=0.8, alpha=0.5)

    ax2.set_ylabel("Drawdown (% of start)")
    ax2.set_ylim(min(DD_LIMIT_PCT - 2.5, dd_bh.min() - 1), 1.0)
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax2.grid(axis="y", color="#e9e9e4", lw=0.7)
    for s in ("top", "right"):
        ax2.spines[s].set_visible(False)

    ax2.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    span = f"{df.index[0].strftime('%b %d, %Y')} – {df.index[-1].strftime('%b %d, %Y')}"
    ax2.set_xlabel(f"5-minute bars, regular hours  ·  {span}")

    # caption with final numbers
    parts = []
    for m in (15, 30, 60):
        mtx = curves[m].metrics
        tag = "FAILED" if curves[m].failed else "survived"
        parts.append(f"ORB {m}m: {mtx['net_return_pct']:+.1f}%, maxDD {mtx['max_dd_pct']:.1f}% ({tag})")
    bh_ret = (bh.iloc[-1] - START) / START * 100
    parts.append(f"Buy&Hold: {bh_ret:+.1f}%, maxDD {abs(drawdown_pct(bh).min()):.1f}%")
    fig.text(0.008, 0.005, "   |   ".join(parts), fontsize=8.5, color=INK2)

    out = os.path.join(RESULTS_DIR, "orb_equity_drawdown.png")
    fig.savefig(out, dpi=190, bbox_inches="tight", facecolor=SURFACE)
    print("wrote", out)
    return out


if __name__ == "__main__":
    df, curves, bh = build()
    plot(df, curves, bh)
