"""
Run every applicable strategy under the prop-account rules and emit results.

Outputs (written to backtest/results/):
  * results_daily.csv      -- daily-bar strategies (SPY, ~2005-2026)
  * results_intraday.csv   -- 5-minute strategies (SPY, ~60-day window)
  * results_all.csv        -- combined, plus NOT-APPLICABLE rows
  * RESULTS.md             -- human-readable summary table + methodology recap

Usage:  python run.py [--refresh]
"""

from __future__ import annotations

import dataclasses
import os
import sys

import numpy as np
import pandas as pd

import data as datamod
import indicators as ind
from engine import Config, run_backtest
import strategies_daily as sd
import strategies_intraday as si

# E-mini S&P 500 futures price series, traded with Micro (MES) economics
# ($5/point, whole contracts). Long daily history + intraday both available.
SYMBOL = "ES=F"
DAILY_START = "2005-01-01"
DAILY_END = "2026-07-01"
RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(RESULTS_DIR, exist_ok=True)

# Protective-stop width (in ATRs) used for position sizing and catastrophic
# protection. Mean-reversion entries move against you before reverting, so they
# get a wider stop (smaller size) than trend/breakout entries, which cut losses
# quickly. This is the single most important per-family knob.
STOP_MULT = {
    "RSI(2) MR 10/90": 3.5,
    "RSI(2) MR 5/95": 3.5,
    "Bollinger Band MR": 3.0,
    "Z-Score MR (20,2)": 3.0,
    "VWAP Mean Reversion": 3.0,
    "Opening Range Reversal (30m)": 2.5,
    "Overnight Range Mean Reversion": 2.5,
}
DEFAULT_STOP_MULT = 2.0


# Strategies from the brief that cannot run on a single symbol.
NOT_APPLICABLE = [
    ("Cross-Sectional Momentum", "momentum",
     "Requires a cross-section of assets to rank and long/short -- undefined on one symbol."),
    ("Pairs Trading / Statistical Arbitrage", "stat-arb",
     "Requires a second cointegrated asset to form a spread -- undefined on one symbol."),
]


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["atr"] = ind.atr(df, 14)
    return df


def _row(name, category, note, res):
    m = res.metrics
    return {
        "category": category,
        "strategy": name,
        "trades": m["trades"],
        "net_return_pct": round(m["net_return_pct"], 2),
        "cagr_pct": round(m["cagr_pct"], 2) if m["cagr_pct"] == m["cagr_pct"] else np.nan,
        "sharpe": round(m["sharpe"], 2),
        "max_dd_pct_start": round(m["max_dd_pct"], 2),
        "win_rate_pct": round(m["win_rate_pct"], 1),
        "profit_factor": round(m["profit_factor"], 2) if np.isfinite(m["profit_factor"]) else np.inf,
        "prop_status": "FAILED (DD breach)" if res.failed else "SURVIVED",
        "final_equity": round(m["final_equity"], 0),
        "note": note,
    }


def run_daily(refresh=False):
    raw = datamod.get_daily(SYMBOL, DAILY_START, DAILY_END, refresh=refresh)
    df = _prep(raw)
    base = Config(periods_per_year=252.0, session_exit=False)
    rows = []
    for name, cat, note, fn in sd.REGISTRY:
        cfg = dataclasses.replace(base, atr_stop_mult=STOP_MULT.get(name, DEFAULT_STOP_MULT))
        sig = fn(df).reindex(df.index).fillna({"enter_long": False, "enter_short": False, "exit": False})
        res = run_backtest(df, sig, cfg, name=name)
        rows.append(_row(name, cat, note, res))
        print(f"  [daily] {name:38s} trades={res.metrics['trades']:4d} "
              f"ret={res.metrics['net_return_pct']:8.1f}%  DD={res.metrics['max_dd_pct']:5.1f}%  "
              f"{'FAILED' if res.failed else 'ok'}")
    return pd.DataFrame(rows), df


def _rth(df: pd.DataFrame) -> pd.DataFrame:
    """Keep only regular-trading-hours bars (09:30-16:00 ET)."""
    import datetime as _dt
    et = df.index.tz_convert("America/New_York")
    mask = (et.time >= _dt.time(9, 30)) & (et.time < _dt.time(16, 0))
    return df[mask]


def run_intraday(refresh=False):
    full = datamod.get_intraday(SYMBOL, "5m", "60d", include_prepost=True, refresh=refresh)
    reg = _rth(full)
    df = _prep(reg)
    # 5-min regular session: 78 bars/day * 252 trading days
    base = Config(periods_per_year=78 * 252, session_exit=True)
    rows = []
    for name, cat, note, fn in si.REGISTRY:
        cfg = dataclasses.replace(base, atr_stop_mult=STOP_MULT.get(name, DEFAULT_STOP_MULT))
        sig = fn(df).reindex(df.index).fillna({"enter_long": False, "enter_short": False, "exit": False})
        res = run_backtest(df, sig, cfg, name=name)
        rows.append(_row(name, cat, note + " | ~60-day sample", res))
        print(f"  [5m]    {name:38s} trades={res.metrics['trades']:4d} "
              f"ret={res.metrics['net_return_pct']:8.1f}%  DD={res.metrics['max_dd_pct']:5.1f}%  "
              f"{'FAILED' if res.failed else 'ok'}")

    # overnight-range strategies: range from the non-RTH bars, traded during RTH
    try:
        on_hi, on_lo = si._attach_overnight(df, full)
        for name, fn in [
            ("Overnight Range Breakout", si.overnight_range_breakout),
            ("Overnight Range Mean Reversion", si.overnight_range_mean_reversion),
        ]:
            cfg = dataclasses.replace(base, atr_stop_mult=STOP_MULT.get(name, DEFAULT_STOP_MULT))
            sig = fn(df, on_hi, on_lo).reindex(df.index)
            res = run_backtest(df, sig, cfg, name=name)
            rows.append(_row(name, "intraday", "overnight range from extended hours | 60-day sample", res))
            print(f"  [5m]    {name:38s} trades={res.metrics['trades']:4d} "
                  f"ret={res.metrics['net_return_pct']:8.1f}%  DD={res.metrics['max_dd_pct']:5.1f}%  "
                  f"{'FAILED' if res.failed else 'ok'}")
    except Exception as exc:  # noqa: BLE001
        print(f"  [5m]    overnight strategies skipped: {exc}")

    return pd.DataFrame(rows)


def buy_and_hold(df):
    """Reference benchmark: hold 1 MES contract long for the whole window."""
    cfg = Config()
    start = cfg.starting_balance
    entry = df["open"].iloc[0]
    eq = start + (df["close"] - entry) * cfg.point_value      # 1 contract
    ret = (eq.iloc[-1] - start) / start * 100
    peak = eq.cummax()
    dd = ((peak - eq) / start * 100).max()
    years = (df.index[-1] - df.index[0]).days / 365.25
    cagr = ((eq.iloc[-1] / start) ** (1 / years) - 1) * 100
    return {
        "category": "benchmark", "strategy": "Buy & Hold 1 contract (reference)", "trades": 1,
        "net_return_pct": round(ret, 2), "cagr_pct": round(cagr, 2), "sharpe": np.nan,
        "max_dd_pct_start": round(dd, 2), "win_rate_pct": np.nan, "profit_factor": np.nan,
        "prop_status": "n/a (unsized)", "final_equity": round(eq.iloc[-1], 0),
        "note": "1 contract held throughout; context only",
    }


def main():
    refresh = "--refresh" in sys.argv
    print("Running daily strategies...")
    daily_df, ddf = run_daily(refresh)
    print("Running intraday strategies...")
    intra_df = run_intraday(refresh)

    na_rows = [{
        "category": cat, "strategy": name, "trades": 0, "net_return_pct": np.nan,
        "cagr_pct": np.nan, "sharpe": np.nan, "max_dd_pct_start": np.nan,
        "win_rate_pct": np.nan, "profit_factor": np.nan, "prop_status": "NOT APPLICABLE",
        "final_equity": np.nan, "note": note,
    } for name, cat, note in NOT_APPLICABLE]

    bench = buy_and_hold(ddf)

    daily_df.to_csv(os.path.join(RESULTS_DIR, "results_daily.csv"), index=False)
    intra_df.to_csv(os.path.join(RESULTS_DIR, "results_intraday.csv"), index=False)
    all_df = pd.concat(
        [pd.DataFrame([bench]), daily_df, intra_df, pd.DataFrame(na_rows)],
        ignore_index=True,
    )
    all_df.to_csv(os.path.join(RESULTS_DIR, "results_all.csv"), index=False)

    write_markdown(all_df)
    print(f"\nWrote {len(all_df)} rows to {RESULTS_DIR}/")
    print(all_df[["strategy", "trades", "net_return_pct", "max_dd_pct_start", "prop_status"]].to_string(index=False))


def write_markdown(df: pd.DataFrame):
    cols = ["strategy", "category", "trades", "net_return_pct", "cagr_pct",
            "sharpe", "max_dd_pct_start", "win_rate_pct", "profit_factor",
            "prop_status", "final_equity"]
    header = ("| Strategy | Cat | Trades | Net % | CAGR % | Sharpe | MaxDD % | Win % | PF | Prop status | Final $ |\n"
              "|---|---|--:|--:|--:|--:|--:|--:|--:|---|--:|")
    lines = [header]
    for _, r in df.iterrows():
        def f(x):
            if isinstance(x, float) and np.isnan(x):
                return "-"
            if isinstance(x, float) and np.isinf(x):
                return "inf"
            return x
        lines.append(
            f"| {r['strategy']} | {r['category']} | {f(r['trades'])} | {f(r['net_return_pct'])} | "
            f"{f(r['cagr_pct'])} | {f(r['sharpe'])} | {f(r['max_dd_pct_start'])} | {f(r['win_rate_pct'])} | "
            f"{f(r['profit_factor'])} | {r['prop_status']} | {f(r['final_equity'])} |"
        )
    table = "\n".join(lines)
    with open(os.path.join(RESULTS_DIR, "RESULTS.md"), "w") as fh:
        fh.write("# Backtest results\n\n")
        fh.write(f"Symbol: **{SYMBOL}** | Daily window: {DAILY_START} to {DAILY_END} | "
                 "Intraday: 5-minute bars, trailing ~60 days (Yahoo intraday cap).\n\n")
        fh.write("Prop rules: $25,000 start | 1% fixed risk/trade | 10% max drawdown = account closed | "
                 "$2/side commission | 1-point adverse slippage. No lookahead; fills at next bar's open; "
                 "stop assumed filled before target.\n\n")
        fh.write(table)
        fh.write("\n\n_See README.md for methodology, assumptions, and per-strategy interpretation._\n")


if __name__ == "__main__":
    main()
