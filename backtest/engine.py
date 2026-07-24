"""
Event-driven backtest engine enforcing the prop-account rules.

Execution model (NO LOOKAHEAD):
  * A strategy decides using data available only up to bar i's CLOSE.
  * Signal-based entries/exits fill at bar i+1's OPEN.
  * Protective stops and profit targets are resting orders and fill INTRABAR
    on bar i using that bar's high/low.
  * If a single bar's range would trigger both the stop and the target, the
    STOP is assumed to fill first (worst case for the trader).

Risk / accounting:
  * Fixed risk per trade = RISK_PCT * STARTING_BALANCE (no compounding).
  * Share count = risk_dollars / |entry_fill - stop_price|, capped by leverage.
  * Commission is a flat charge per side (per fill); slippage is a fixed number
    of price points applied adversely to every fill.
  * Equity is marked-to-market every bar. If the drawdown from the running
    equity peak ever reaches MAX_DD_PCT * STARTING_BALANCE, the account is
    considered blown: the open position is liquidated at that bar's close, the
    run is flagged FAILED, and no further trades are taken.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
#  CONFIGURATION  (all knobs live here, per the brief)                          #
# --------------------------------------------------------------------------- #
# The rules below describe a Micro E-mini S&P 500 (MES) prop-account challenge:
# a single index-futures symbol, sized in whole contracts, with a fixed dollar
# value per index point. The framework (per-contract commission, point-based
# slippage, 1% risk, 10% trailing drawdown) is the standard prop-firm setup and
# only makes sense for a point-multiplier instrument -- not for cash equity.
STARTING_BALANCE = 25_000.0
RISK_PCT = 0.01               # 1% of starting balance, fixed, no compounding
MAX_DD_PCT = 0.10             # 10% max drawdown -> account closed -> FAILED
COMMISSION_PER_SIDE = 2.0     # dollars per contract, per side (entry and exit)
SLIPPAGE_POINTS = 1.0         # index points, adverse, on entry and on exit
POINT_VALUE = 5.0             # dollars per 1.0 index point per contract (MES = $5)
DEFAULT_ATR_STOP_MULT = 2.0   # stop distance when a strategy gives no explicit stop
MAX_LEVERAGE = 4.0            # notional cap = MAX_LEVERAGE * starting balance


@dataclass
class Config:
    starting_balance: float = STARTING_BALANCE
    risk_pct: float = RISK_PCT
    max_dd_pct: float = MAX_DD_PCT
    commission_per_side: float = COMMISSION_PER_SIDE
    slippage_points: float = SLIPPAGE_POINTS
    point_value: float = POINT_VALUE
    atr_stop_mult: float = DEFAULT_ATR_STOP_MULT
    max_leverage: float = MAX_LEVERAGE
    periods_per_year: float = 252.0   # for annualising Sharpe (bars/year)
    session_exit: bool = False        # intraday: force flat at each session close

    @property
    def risk_dollars(self) -> float:
        return self.risk_pct * self.starting_balance

    @property
    def max_dd_dollars(self) -> float:
        return self.max_dd_pct * self.starting_balance


@dataclass
class Trade:
    side: int            # +1 long, -1 short
    entry_time: pd.Timestamp
    entry_price: float
    shares: float
    stop: float
    target: float
    exit_time: pd.Timestamp = None
    exit_price: float = None
    pnl: float = 0.0
    reason: str = ""


@dataclass
class Result:
    name: str
    trades: list = field(default_factory=list)
    equity: pd.Series = None
    failed: bool = False           # breached max drawdown
    note: str = ""

    # metrics filled by compute_metrics
    metrics: dict = field(default_factory=dict)


def _buy_fill(price: float, cfg: Config) -> float:
    return price + cfg.slippage_points


def _sell_fill(price: float, cfg: Config) -> float:
    return price - cfg.slippage_points


def run_backtest(df: pd.DataFrame, signals: pd.DataFrame, cfg: Config, name: str = "") -> Result:
    """
    df       : OHLCV bars with columns open/high/low/close (+ 'atr').
    signals  : per-bar decisions aligned to df.index with columns:
               enter_long, enter_short, exit (bool);
               stop, target (float, NaN = none);
               hold_bars (float, NaN = none).
    """
    o = df["open"].to_numpy(float)
    h = df["high"].to_numpy(float)
    lo = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    atr = df["atr"].to_numpy(float) if "atr" in df else np.full(len(df), np.nan)
    idx = df.index

    enter_long = signals["enter_long"].to_numpy(bool)
    enter_short = signals["enter_short"].to_numpy(bool)
    sig_exit = signals["exit"].to_numpy(bool)
    sig_stop = signals["stop"].to_numpy(float) if "stop" in signals else np.full(len(df), np.nan)
    sig_target = signals["target"].to_numpy(float) if "target" in signals else np.full(len(df), np.nan)
    sig_hold = signals["hold_bars"].to_numpy(float) if "hold_bars" in signals else np.full(len(df), np.nan)
    # side-aware exits (optional): close a long on exit_long, a short on exit_short
    sig_exit_long = signals["exit_long"].to_numpy(bool) if "exit_long" in signals else np.zeros(len(df), bool)
    sig_exit_short = signals["exit_short"].to_numpy(bool) if "exit_short" in signals else np.zeros(len(df), bool)

    # session boundaries (for intraday forced-close-at-close)
    if cfg.session_exit:
        if "session_end" in signals:
            # caller-supplied session boundaries (e.g. Asia/London/NY windows)
            session_end = signals["session_end"].to_numpy(bool)
        else:
            days = idx.tz_convert("America/New_York").normalize() if idx.tz is not None else idx.normalize()
            session_end = np.zeros(len(df), bool)
            session_end[:-1] = days[1:].to_numpy() != days[:-1].to_numpy()
            session_end[-1] = True
    else:
        session_end = np.zeros(len(df), bool)

    n = len(df)
    equity_curve = np.empty(n)
    realized = 0.0
    peak = cfg.starting_balance
    failed = False

    pos = 0                 # 0 flat, +1 long, -1 short
    shares = 0.0
    entry_price = 0.0
    entry_i = -1
    stop_px = np.nan
    target_px = np.nan
    hold_n = np.nan

    trades: list[Trade] = []
    cur: Trade = None

    # pending decisions made at the *previous* bar's close
    pend_enter = 0          # +1 / -1 / 0
    pend_exit = False
    pend_stop = np.nan
    pend_target = np.nan
    pend_hold = np.nan

    def close_position(i, price, reason):
        nonlocal pos, shares, realized, cur
        if pos == 1:
            fill = _sell_fill(price, cfg)
        else:
            fill = _buy_fill(price, cfg)
        # full round-trip commission (entry + exit) booked here on close
        pnl = pos * shares * (fill - entry_price) * cfg.point_value - cfg.commission_per_side * shares * 2
        realized += pnl
        cur.exit_time = idx[i]
        cur.exit_price = fill
        cur.pnl = pnl
        cur.reason = reason
        trades.append(cur)
        cur = None
        pos = 0
        shares = 0.0

    for i in range(n):
        # ---- 1. signal-based exit from previous bar's close, at this open ----
        if pos != 0 and pend_exit:
            close_position(i, o[i], "signal")
        pend_exit = False

        # ---- 2. pending entry from previous bar's close, at this open --------
        if pos == 0 and pend_enter != 0 and not failed:
            side = pend_enter
            if side == 1:
                efill = _buy_fill(o[i], cfg)
            else:
                efill = _sell_fill(o[i], cfg)
            # stop: explicit or default ATR
            if not np.isnan(pend_stop):
                stp = pend_stop
            elif not np.isnan(atr[i - 1] if i > 0 else np.nan):
                stp = efill - side * cfg.atr_stop_mult * atr[i - 1]
            else:
                stp = np.nan
            risk_points = abs(efill - stp) if not np.isnan(stp) else np.nan
            if np.isnan(risk_points) or risk_points <= 0:
                pass  # cannot size -> skip trade
            else:
                risk_per_contract = risk_points * cfg.point_value
                qty = int(round(cfg.risk_dollars / risk_per_contract))
                # notional/margin cap in whole contracts
                cap = int((cfg.max_leverage * cfg.starting_balance) / (efill * cfg.point_value))
                qty = min(max(qty, 1), cap)      # trade at least 1 contract if affordable
                if cap >= 1 and qty >= 1:
                    pos = side
                    shares = float(qty)
                    entry_price = efill
                    entry_i = i
                    stop_px = stp
                    target_px = pend_target
                    hold_n = pend_hold
                    # commission (both sides) is booked when the trade closes
                    cur = Trade(side, idx[i], efill, float(qty), stp, pend_target)
        pend_enter = 0
        pend_stop = pend_target = pend_hold = np.nan

        # ---- 3. intrabar stop / target / time / session exits ---------------
        if pos != 0:
            exited = False
            # stop first (worst case: if a bar spans both stop and target).
            # A bar that gaps through the stop fills at the open, not the stop.
            if not np.isnan(stop_px):
                if pos == 1 and lo[i] <= stop_px:
                    fill_px = min(o[i], stop_px) if entry_i != i else stop_px
                    close_position(i, fill_px, "stop")
                    exited = True
                elif pos == -1 and h[i] >= stop_px:
                    fill_px = max(o[i], stop_px) if entry_i != i else stop_px
                    close_position(i, fill_px, "stop")
                    exited = True
            # target next
            if not exited and not np.isnan(target_px):
                if (pos == 1 and h[i] >= target_px) or (pos == -1 and lo[i] <= target_px):
                    close_position(i, target_px, "target")
                    exited = True
            # holding-period expiry -> exit at this bar's close
            if not exited and not np.isnan(hold_n) and (i - entry_i) >= hold_n:
                close_position(i, c[i], "time")
                exited = True
            # intraday session close -> force flat at this bar's close
            if not exited and cfg.session_exit and session_end[i]:
                close_position(i, c[i], "session")
                exited = True

        # ---- 4. mark to market & drawdown check -----------------------------
        if pos != 0:
            unreal = pos * shares * (c[i] - entry_price) * cfg.point_value
        else:
            unreal = 0.0
        equity = cfg.starting_balance + realized + unreal
        peak = max(peak, equity)
        if not failed and (peak - equity) >= cfg.max_dd_dollars:
            # account blown: liquidate at close and stop trading
            if pos != 0:
                close_position(i, c[i], "dd_breach")
                unreal = 0.0
                equity = cfg.starting_balance + realized
            failed = True
            peak = max(peak, equity)
        equity_curve[i] = equity

        # ---- 5. decide at this bar's close for next bar ---------------------
        if failed:
            continue
        want_long = bool(enter_long[i])
        want_short = bool(enter_short[i])
        want_exit = bool(sig_exit[i])
        exit_l = bool(sig_exit_long[i])
        exit_s = bool(sig_exit_short[i])
        if pos == 0:
            if want_long:
                pend_enter = 1
            elif want_short:
                pend_enter = -1
            if not np.isnan(sig_stop[i]):
                pend_stop = sig_stop[i]
            if not np.isnan(sig_target[i]):
                pend_target = sig_target[i]
            if not np.isnan(sig_hold[i]):
                pend_hold = sig_hold[i]
        else:
            # in a position: handle explicit exit or reversal
            if pos == 1 and (want_short or want_exit or exit_l):
                pend_exit = True
                if want_short:
                    pend_enter = -1
                    if not np.isnan(sig_stop[i]):
                        pend_stop = sig_stop[i]
                    if not np.isnan(sig_target[i]):
                        pend_target = sig_target[i]
                    if not np.isnan(sig_hold[i]):
                        pend_hold = sig_hold[i]
            elif pos == -1 and (want_long or want_exit or exit_s):
                pend_exit = True
                if want_long:
                    pend_enter = 1
                    if not np.isnan(sig_stop[i]):
                        pend_stop = sig_stop[i]
                    if not np.isnan(sig_target[i]):
                        pend_target = sig_target[i]
                    if not np.isnan(sig_hold[i]):
                        pend_hold = sig_hold[i]

    equity = pd.Series(equity_curve, index=idx, name=name)
    res = Result(name=name, trades=trades, equity=equity, failed=failed)
    compute_metrics(res, cfg)
    return res


def compute_metrics(res: Result, cfg: Config) -> None:
    eq = res.equity
    start = cfg.starting_balance
    final = float(eq.iloc[-1]) if len(eq) else start
    rets = eq.pct_change().dropna()

    # drawdown series
    peak = eq.cummax()
    dd = (peak - eq)
    max_dd_dollars = float(dd.max()) if len(dd) else 0.0
    max_dd_pct_of_peak = float((dd / peak).max() * 100) if len(dd) else 0.0
    max_dd_pct_of_start = max_dd_dollars / start * 100

    # CAGR
    if isinstance(eq.index, pd.DatetimeIndex) and len(eq) > 1:
        years = (eq.index[-1] - eq.index[0]).days / 365.25
        years = max(years, 1e-9)
        cagr = (final / start) ** (1 / years) - 1 if final > 0 else -1.0
    else:
        cagr = np.nan

    # Sharpe (annualised, rf=0) from per-bar returns
    if rets.std(ddof=0) > 0:
        sharpe = rets.mean() / rets.std(ddof=0) * np.sqrt(cfg.periods_per_year)
    else:
        sharpe = 0.0

    # trade stats
    closed = [t for t in res.trades if t.exit_price is not None]
    pnls = np.array([t.pnl for t in closed], float)
    n = len(closed)
    wins = pnls[pnls > 0]
    losses = pnls[pnls < 0]
    win_rate = len(wins) / n * 100 if n else 0.0
    gross_win = wins.sum()
    gross_loss = -losses.sum()
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (np.inf if gross_win > 0 else 0.0)
    avg_trade = pnls.mean() if n else 0.0

    res.metrics = {
        "trades": n,
        "net_return_pct": (final - start) / start * 100,
        "final_equity": final,
        "cagr_pct": cagr * 100 if cagr == cagr else np.nan,
        "sharpe": float(sharpe),
        "max_dd_pct": max_dd_pct_of_start,        # as % of starting balance
        "max_dd_pct_peak": max_dd_pct_of_peak,    # as % of running peak
        "max_dd_dollars": max_dd_dollars,
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "avg_trade": avg_trade,
        "status": "FAILED" if res.failed else "OK",
    }
