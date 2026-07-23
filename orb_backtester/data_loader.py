"""
data_loader.py
--------------
Fetch / cache 5-minute bars for the ORB backtester.

Design goals
------------
* Data source is honest and reproducible: we pull the *actual* Nasdaq-100
  index (^NDX) 5-minute bars from Yahoo Finance. ^NDX (~27k-30k) trades at
  the same price scale as NQ futures, so the spec's NQ cost assumptions
  ($20/point, 0.25 tick, 1-point slippage) are meaningful against it.
  ^NDX is regular-trading-hours only, which is exactly what an RTH opening
  range breakout needs.
* Free 5-minute history from Yahoo is capped at ~60 calendar days. That is a
  HARD limitation, not a choice. The backtest therefore runs on ~60 trading
  days. This is a small sample and the report says so loudly.
* You can bypass the download entirely and feed your own CSV (e.g. a multi-year
  NQ 5-minute export) with the same columns:  timestamp,open,high,low,close
  where timestamp is timezone-aware or UTC epoch seconds.

No lookahead is introduced here — this module only downloads raw OHLC bars.
"""

from __future__ import annotations

import io
import os
import time

import pandas as pd
import requests

YAHOO_HOSTS = [
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
]
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def fetch_yahoo(symbol: str, interval: str = "5m", range_str: str = "60d",
                tz: str = "America/New_York") -> pd.DataFrame:
    """Download intraday RTH bars for `symbol` from Yahoo Finance.

    Returns a DataFrame indexed by tz-aware timestamps (in `tz`) with columns
    open, high, low, close. Regular hours only (includePrePost=false).

    NOTE ON HISTORY: Yahoo caps all sub-hourly intervals (1m..30m, incl. 15m)
    at ~60 calendar days; older requests return HTTP 422. Only 1h reaches
    ~730 days. There is no free, no-key source for multi-year 15-minute bars,
    so a large trade count (e.g. 800 sessions) requires supplying your own CSV.
    """
    last_err = None
    for host in YAHOO_HOSTS:
        url = f"{host}/v8/finance/chart/{symbol}"
        params = {"interval": interval, "range": range_str,
                  "includePrePost": "false"}
        for attempt in range(4):
            try:
                r = requests.get(url, params=params, headers=_HEADERS,
                                 timeout=30)
                if r.status_code == 200:
                    return _parse_chart_json(r.json(), tz)
                last_err = f"HTTP {r.status_code}"
            except Exception as e:  # noqa: BLE001 - network resilience
                last_err = str(e)
            time.sleep(2 * (attempt + 1))  # backoff: 2s,4s,6s,8s
    raise RuntimeError(f"Failed to fetch {symbol} from Yahoo: {last_err}")


def _parse_chart_json(j: dict, tz: str) -> pd.DataFrame:
    res = j["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    idx = pd.to_datetime(ts, unit="s", utc=True).tz_convert(tz)
    df = pd.DataFrame(
        {"open": q["open"], "high": q["high"],
         "low": q["low"], "close": q["close"]},
        index=idx,
    )
    # Drop bars with any missing OHLC (Yahoo occasionally returns null gaps).
    df = df.dropna(how="any")
    df.index.name = "timestamp"
    return df


def load_bars(symbol: str, cache_csv: str, tz: str = "America/New_York",
              interval: str = "5m", range_str: str = "60d",
              force_refresh: bool = False,
              user_csv: str | None = None) -> pd.DataFrame:
    """Load 5-minute bars, preferring (in order): a user CSV, then a cached
    CSV, then a fresh Yahoo download (which is then cached).

    The cache makes the backtest reproducible run-to-run even though the live
    60-day Yahoo window slides forward each day.
    """
    if user_csv:
        return _read_csv(user_csv, tz)

    if os.path.exists(cache_csv) and not force_refresh:
        return _read_csv(cache_csv, tz)

    df = fetch_yahoo(symbol, interval=interval, range_str=range_str, tz=tz)
    os.makedirs(os.path.dirname(cache_csv) or ".", exist_ok=True)
    out = df.copy()
    out.index = out.index.tz_convert("UTC")
    out.to_csv(cache_csv)  # store in UTC for unambiguous round-tripping
    return df


def _read_csv(path: str, tz: str) -> pd.DataFrame:
    raw = pd.read_csv(path)
    # Accept either a 'timestamp' column or the first column as the index.
    tcol = "timestamp" if "timestamp" in raw.columns else raw.columns[0]
    ts = raw[tcol]
    # Epoch seconds vs epoch milliseconds vs ISO string.
    if pd.api.types.is_numeric_dtype(ts):
        # Dukascopy exports ms since epoch (~1.7e12); Yahoo cache is seconds.
        unit = "ms" if float(ts.iloc[0]) > 1e11 else "s"
        idx = pd.to_datetime(ts.values, unit=unit, utc=True)
    else:
        idx = pd.to_datetime(ts.values, utc=True)
    idx = pd.DatetimeIndex(idx).tz_convert(tz)
    cols = {c.lower(): c for c in raw.columns}
    df = pd.DataFrame(
        {"open": raw[cols["open"]].values, "high": raw[cols["high"]].values,
         "low": raw[cols["low"]].values, "close": raw[cols["close"]].values},
        index=idx,
    )
    df.index.name = "timestamp"
    return df.dropna(how="any").sort_index()


if __name__ == "__main__":
    # Quick manual test.
    d = fetch_yahoo("^NDX", interval="15m")
    print(d.shape, d.index.min(), d.index.max())
    print(d.head())
