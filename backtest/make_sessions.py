"""
Session study: run intraday setups separately inside the Asia, London and
New York sessions, letting each take as many trades per session-day as its
setups fire, then rank the ten best (strategy x session) under the prop rules.

Sessions (US/Eastern), non-overlapping, covering the ~23h futures day:
    Asia      18:00 -> 03:00   (rolls over midnight)
    London    03:00 -> 08:00
    New York  08:00 -> 17:00

The "trading day" rolls at 18:00 ET, so an Asia session that starts in the
evening keeps all its bars under one session-day key. Opening-range and VWAP
reset at each session open; the engine forces flat at each session close.

Outputs results/sessions_ranked.csv and results/top10_sessions.png.
Data: ES=F 5-minute bars, trailing ~60 days (small sample -- indicative).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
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
from run import RESULTS_DIR, SYMBOL

START = 25_000.0
SURFACE, INK, INK2 = "#fcfcfb", "#0b0b0b", "#52514e"
LIMIT_COL = "#e34948"
SURV_COL, FAIL_COL = "#2a78d6", "#eb6834"

# Bigger sample: 1-hour bars reach back ~730 days (~2.4 years, ~600 trading
# days) vs the 60-day cap on 5-minute bars. Hourly is too coarse for the 90-min
# kill zones, so this run covers the full Asia/London/New York sessions.
INTERVAL = "1h"
LOOKBACK = "730d"
BAR_MIN = 60          # minutes per bar (drives opening-range window sizing)

# Realistic execution: 1 ES tick (0.25 pt) of slippage per side.
SLIP = 0.25

# Trading windows in US/Eastern. (name, start, end, crosses_midnight, base-session).
WINDOWS = [
    ("Asia",     dt.time(18, 0), dt.time(3, 0),  True,  "Asia"),
    ("London",   dt.time(3, 0),  dt.time(8, 0),  False, "London"),
    ("New York", dt.time(8, 0),  dt.time(17, 0), False, "New York"),
]
SESSION_COL = {"Asia": "#1baf7a", "London": "#4a3aa7", "New York": "#2a78d6"}
BASE_OF = {name: base for name, _, _, _, base in WINDOWS}

# strategies whose entries move against them first -> wider stop / smaller size
WIDE_STOP = {"VWAP Mean Reversion", "RSI(2) MR", "Bollinger MR", "Z-Score MR",
             "ORB Reversal 1h", "ORB Reversal 2h"}


# --------------------------------------------------------------------------- #
#  Window assignment                                                          #
# --------------------------------------------------------------------------- #
def window_frame(full: pd.DataFrame, start, end, crosses):
    """Return (sub_frame, session_day_key) for one trading window."""
    et = full.index.tz_convert("America/New_York")
    tod = np.array([t.time() for t in et])
    if crosses:
        mask = (tod >= start) | (tod < end)
    else:
        mask = (tod >= start) & (tod < end)
    sub = full[mask].copy()
    et_sub = sub.index.tz_convert("America/New_York")
    base = et_sub.normalize().tz_localize(None).to_numpy().astype("datetime64[D]")
    if crosses:  # evening bars belong to the next trading day's session
        roll = np.where(np.array([t.time() for t in et_sub]) >= start,
                        np.timedelta64(1, "D"), np.timedelta64(0, "D"))
        base = base + roll
    key = pd.Series(base, index=sub.index)
    return sub, key


# --------------------------------------------------------------------------- #
#  Session-aware signal builders (key = session-day; multiple trades allowed)  #
# --------------------------------------------------------------------------- #
def _blank(sub, sess_end):
    z = pd.DataFrame(False, index=sub.index,
                     columns=["enter_long", "enter_short", "exit", "exit_long", "exit_short"])
    z["stop"] = np.nan
    z["target"] = np.nan
    z["hold_bars"] = np.nan
    z["session_end"] = sess_end.to_numpy(bool)
    return z


def _meta(sub, key):
    bar_idx = key.groupby(key).cumcount()
    sess_end = key.ne(key.shift(-1))
    sess_end.iloc[-1] = True
    return bar_idx, sess_end


def _vwap(sub, key):
    tp = (sub["high"] + sub["low"] + sub["close"]) / 3
    return (tp * sub["volume"]).groupby(key).cumsum() / sub["volume"].groupby(key).cumsum().replace(0, np.nan)


def orb(sub, key, minutes, reversal=False):
    bar_idx, se = _meta(sub, key)
    k = max(1, minutes // BAR_MIN)          # opening-range window in bars
    inwin = bar_idx < k
    or_hi = sub["high"].where(inwin).groupby(key).cummax().ffill()
    or_lo = sub["low"].where(inwin).groupby(key).cummin().ffill()
    active = bar_idx >= k
    c, pc = sub["close"], sub["close"].shift(1)
    s = _blank(sub, se)
    if not reversal:                                   # breakout on the cross
        s["enter_long"] = active & (c > or_hi) & (pc <= or_hi)
        s["enter_short"] = active & (c < or_lo) & (pc >= or_lo)
    else:                                              # fade the failed poke
        back_in = (c > or_lo) & (c < or_hi)
        s["enter_long"] = active & (sub["low"] < or_lo) & back_in
        s["enter_short"] = active & (sub["high"] > or_hi) & back_in
        mid = (or_hi + or_lo) / 2
        s["target"] = np.where(s["enter_long"] | s["enter_short"], mid, np.nan)
    return s


def vwap_mr(sub, key, dev=2.0, n=20):
    _, se = _meta(sub, key)
    vwap = _vwap(sub, key)
    diff = sub["close"] - vwap
    z = diff / diff.rolling(n).std(ddof=0)
    s = _blank(sub, se)
    s["enter_long"] = z < -dev
    s["enter_short"] = z > dev
    s["target"] = vwap
    return s


def vwap_trend(sub, key, n=10):
    _, se = _meta(sub, key)
    vwap = _vwap(sub, key)
    ema = sub["close"].ewm(span=n, adjust=False).mean()
    above = sub["close"] > vwap
    s = _blank(sub, se)
    s["enter_long"] = above & (sub["low"] <= ema)
    s["enter_short"] = (~above) & (sub["high"] >= ema)
    return s


def rsi2(sub, key, lo=10, hi=90):
    _, se = _meta(sub, key)
    r = ind.rsi(sub["close"], 2)
    s = _blank(sub, se)
    s["enter_long"] = r < lo
    s["enter_short"] = r > hi
    s["exit_long"] = r > 50
    s["exit_short"] = r < 50
    return s


def boll_mr(sub, key, n=20, k=2.0):
    _, se = _meta(sub, key)
    lower, mid, upper = ind.bollinger(sub["close"], n, k)
    s = _blank(sub, se)
    s["enter_long"] = sub["close"] < lower
    s["enter_short"] = sub["close"] > upper
    s["exit_long"] = sub["close"] >= mid
    s["exit_short"] = sub["close"] <= mid
    return s


def zscore(sub, key, n=20, e=2.0, x=0.5):
    _, se = _meta(sub, key)
    mean = sub["close"].rolling(n).mean()
    sd = sub["close"].rolling(n).std(ddof=0)
    z = (sub["close"] - mean) / sd
    s = _blank(sub, se)
    s["enter_long"] = z < -e
    s["enter_short"] = z > e
    s["exit"] = z.abs() < x
    return s


def momentum_breakout(sub, key, n=12):
    _, se = _meta(sub, key)
    hi = sub["high"].rolling(n).max().shift(1)
    lo = sub["low"].rolling(n).min().shift(1)
    c, pc = sub["close"], sub["close"].shift(1)
    s = _blank(sub, se)
    s["enter_long"] = (c > hi) & (pc <= hi)
    s["enter_short"] = (c < lo) & (pc >= lo)
    return s


SUITE = [
    ("ORB 1h", lambda s, k: orb(s, k, 60)),
    ("ORB 2h", lambda s, k: orb(s, k, 120)),
    ("ORB Reversal 1h", lambda s, k: orb(s, k, 60, reversal=True)),
    ("ORB Reversal 2h", lambda s, k: orb(s, k, 120, reversal=True)),
    ("VWAP Mean Reversion", vwap_mr),
    ("VWAP Trend", vwap_trend),
    ("RSI(2) MR", rsi2),
    ("Bollinger MR", boll_mr),
    ("Z-Score MR", zscore),
    ("Momentum Breakout (4-bar)", lambda s, k: momentum_breakout(s, k, n=4)),
]


# --------------------------------------------------------------------------- #
#  Run                                                                         #
# --------------------------------------------------------------------------- #
def run():
    full = datamod.get_intraday(SYMBOL, INTERVAL, LOOKBACK, include_prepost=True)
    results = []      # (name, window, res)
    for wname, start, end, crosses, _base in WINDOWS:
        sub, key = window_frame(full, start, end, crosses)
        sub["atr"] = ind.atr(sub, 14)
        n_days = key.nunique()
        ppy = (len(sub) / max(n_days, 1)) * 252     # bars/session-day * 252
        base = Config(periods_per_year=ppy, session_exit=True, slippage_points=SLIP)
        for name, fn in SUITE:
            cfg = dataclasses.replace(base, atr_stop_mult=3.0 if name in WIDE_STOP else 2.0)
            sig = fn(sub, key)
            res = run_backtest(sub, sig, cfg, name=f"{name} · {wname}")
            results.append((name, wname, res))
    return full, results


def to_rows(results, n_days):
    rows = []
    for name, sname, res in results:
        m = res.metrics
        rows.append({
            "strategy": name, "window": sname, "trades": m["trades"],
            "trades_per_day": round(m["trades"] / max(n_days, 1), 2),
            "net_return_pct": round(m["net_return_pct"], 2),
            "sharpe": round(m["sharpe"], 2),
            "max_dd_pct": round(m["max_dd_pct"], 2),
            "win_rate_pct": round(m["win_rate_pct"], 1),
            "profit_factor": round(m["profit_factor"], 2) if np.isfinite(m["profit_factor"]) else np.inf,
            "prop_status": "SURVIVED" if not res.failed else "FAILED",
        })
    return pd.DataFrame(rows).sort_values("net_return_pct", ascending=False).reset_index(drop=True)


def daily_equity(res):
    eq = res.equity.copy()
    eq.index = eq.index.tz_convert("America/New_York").tz_localize(None)
    return eq.resample("D").last().ffill()


def plot_top10(full, results, n_days):
    ranked = sorted(results, key=lambda t: t[2].metrics["net_return_pct"], reverse=True)[:10]
    plt.rcParams.update({
        "font.size": 11, "font.family": "DejaVu Sans",
        "axes.edgecolor": "#d9d9d4", "axes.linewidth": 0.8,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    })
    fig, axes = plt.subplots(5, 2, figsize=(13, 13.5), sharex=True, sharey=True)
    fig.subplots_adjust(hspace=0.55, wspace=0.09, top=0.9, bottom=0.075, left=0.075, right=0.985)

    eqs = [daily_equity(res) for _, _, res in ranked]
    lo = min(float(e.min()) for e in eqs)
    hi = max(float(e.max()) for e in eqs)
    ylo = min(lo - 200, 22_300)      # keep the $22.5k limit line in view
    yhi = max(hi + 300, 25_400)

    for i, (name, sname, res) in enumerate(ranked):
        ax = axes[i // 2, i % 2]
        eq = daily_equity(res)
        m = res.metrics
        col = SURV_COL if not res.failed else FAIL_COL
        status = "SURVIVED" if not res.failed else "ACCOUNT CLOSED"
        ax.axhline(START, color=INK2, lw=0.8, ls=":", alpha=0.55)
        ax.axhline(START * 0.90, color=LIMIT_COL, lw=1.0, ls=(0, (4, 3)), alpha=0.8)
        peak = eq.cummax()
        ax.fill_between(eq.index, eq.values, peak.values, color=col, alpha=0.10, lw=0)
        ax.plot(eq.index, eq.values, color=col, lw=1.9, solid_capstyle="round", zorder=4)
        if res.failed and res.trades:
            bt = pd.Timestamp(res.trades[-1].exit_time).tz_convert("America/New_York").tz_localize(None)
            pos = min(eq.index.searchsorted(bt), len(eq) - 1)
            ax.scatter([eq.index[pos]], [eq.iloc[pos]], s=42, color=LIMIT_COL, zorder=6,
                       edgecolor=SURFACE, linewidth=1.4)

        # window badge (coloured by base session)
        bcol = SESSION_COL[BASE_OF[sname]]
        ax.text(0.985, 0.06, sname.upper(), transform=ax.transAxes, ha="right", va="bottom",
                fontsize=9, fontweight="bold", color=bcol,
                bbox=dict(boxstyle="round,pad=0.25", fc=SURFACE, ec=bcol, lw=1.0))
        ax.set_title(f"{i+1}.  {name}  ·  {sname}", fontsize=11, fontweight="bold",
                     color=INK, loc="left", pad=15)
        ax.text(0.0, 1.045,
                f"{m['net_return_pct']:+.1f}%  ·  {m['trades']} trades ({m['trades']/max(n_days,1):.1f}/day)  ·  "
                f"DD {m['max_dd_pct']:.1f}%  ·  {status}",
                transform=ax.transAxes, fontsize=9, color=col, fontweight="bold", va="bottom")
        ax.set_ylim(ylo, yhi)
        ax.grid(axis="y", color="#edece7", lw=0.6)
        ax.yaxis.set_major_locator(plt.MultipleLocator(1000))
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"${v/1000:.0f}k"))
        ax.xaxis.set_major_locator(mdates.MonthLocator((1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    fig.suptitle("Ten best session setups — account equity under \\$25k / 10% prop rules  (MES \\$5/pt, hourly)",
                 fontsize=15, fontweight="bold", color=INK, x=0.075, ha="left", y=0.965)
    n_surv = sum(1 for _, _, r in results if not r.failed)
    fig.text(0.075, 0.935,
             "Asia / London / New York full sessions · hourly bars, ~2.4 years · realistic 1-tick (0.25 pt) "
             f"slippage · as many trades/day as setups fire · {n_surv}/{len(results)} combos survived the 10% rule",
             fontsize=9.5, color=INK2, ha="left")
    span = f"{full.index[0].tz_convert('America/New_York').strftime('%b %Y')} – " \
           f"{full.index[-1].tz_convert('America/New_York').strftime('%b %Y')}"
    fig.text(0.075, 0.028, f"ES=F 1-hour bars, ~{n_days} trading days ({span}) — the largest intraday sample Yahoo serves.",
             fontsize=9.5, color=INK, fontweight="bold", ha="left")

    out = os.path.join(RESULTS_DIR, "top10_sessions.png")
    fig.savefig(out, dpi=175, facecolor=SURFACE)
    print("wrote", out)
    return out


if __name__ == "__main__":
    full, results = run()
    n_days = full.index.tz_convert("America/New_York").normalize().nunique()
    tbl = to_rows(results, n_days)
    tbl.to_csv(os.path.join(RESULTS_DIR, "sessions_ranked.csv"), index=False)
    pd.set_option("display.width", 170)
    print(f"Sample: ~{n_days} trading days")
    print(tbl.head(12).to_string(index=False))
    print(f"\nSurvived: {(tbl.prop_status=='SURVIVED').sum()} of {len(tbl)} combos")
    plot_top10(full, results, n_days)
