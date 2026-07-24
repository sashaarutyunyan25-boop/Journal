"""
Data layer for the backtest.

Market data is pulled from Yahoo Finance's public chart API using `requests`
(the only outbound HTTP client that honours this environment's egress proxy /
CA bundle -- yfinance's curl_cffi transport and Stooq are both blocked here).

Two granularities are supported:

  * daily  -- full history via period1/period2 unix timestamps.
  * intraday (e.g. 5m) -- Yahoo only serves ~60 calendar days of sub-hourly
    bars, so intraday strategies are necessarily evaluated on a short window.

Every fetch is cached to a CSV under ``backtest/data/`` so that re-runs are
fully reproducible and the exact bars used are committed alongside the code.
"""

from __future__ import annotations

import datetime as dt
import os
import time

import pandas as pd
import requests

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)

_HEADERS = {"User-Agent": "Mozilla/5.0 (backtest research)"}
_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"


def _get_json(url: str, retries: int = 4) -> dict:
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=_HEADERS, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001 - network layer, retry on anything
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"failed to fetch {url}: {last}")


def _parse_chart(payload: dict, include_prepost: bool) -> pd.DataFrame:
    res = payload["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame(
        {
            "open": q["open"],
            "high": q["high"],
            "low": q["low"],
            "close": q["close"],
            "volume": q["volume"],
        },
        index=pd.to_datetime(ts, unit="s", utc=True),
    )
    df = df.dropna(subset=["open", "high", "low", "close"])
    df.index.name = "datetime"
    return df


def get_daily(symbol: str, start: str, end: str, refresh: bool = False) -> pd.DataFrame:
    """Daily OHLCV bars between ``start`` and ``end`` (YYYY-MM-DD)."""
    cache = os.path.join(DATA_DIR, f"{symbol}_1d_{start}_{end}.csv")
    if os.path.exists(cache) and not refresh:
        return pd.read_csv(cache, index_col=0, parse_dates=True)

    p1 = int(dt.datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.strptime(end, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())
    url = f"{_BASE.format(sym=symbol)}?period1={p1}&period2={p2}&interval=1d"
    df = _parse_chart(_get_json(url), include_prepost=False)
    df.to_csv(cache)
    return df


def get_intraday(
    symbol: str, interval: str = "5m", lookback: str = "60d",
    include_prepost: bool = False, refresh: bool = False,
) -> pd.DataFrame:
    """Intraday OHLCV bars. ``lookback`` like '60d'; ``interval`` like '5m'."""
    pp = "pp" if include_prepost else "reg"
    cache = os.path.join(DATA_DIR, f"{symbol}_{interval}_{lookback}_{pp}.csv")
    if os.path.exists(cache) and not refresh:
        return pd.read_csv(cache, index_col=0, parse_dates=True)

    url = (
        f"{_BASE.format(sym=symbol)}?range={lookback}&interval={interval}"
        f"&includePrePost={'true' if include_prepost else 'false'}"
    )
    df = _parse_chart(_get_json(url), include_prepost=include_prepost)
    df.to_csv(cache)
    return df


def to_eastern(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with the index converted to US/Eastern (exchange local time)."""
    out = df.copy()
    out.index = out.index.tz_convert("America/New_York")
    return out


if __name__ == "__main__":  # smoke test / cache warmer
    d = get_daily("SPY", "2005-01-01", "2026-07-01")
    print("daily", len(d), d.index[0].date(), "->", d.index[-1].date())
    i = get_intraday("SPY", "5m", "60d")
    ie = to_eastern(i)
    print("5m", len(i), ie.index[0], "->", ie.index[-1])
