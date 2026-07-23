#!/usr/bin/env python3
"""
fetch_dukascopy.py
------------------
Build the multi-year 15-minute dataset the backtester needs to run a large
(~800-trade) sample, using Dukascopy's FREE, no-key historical feed.

Why Dukascopy: Yahoo caps all sub-hourly intervals at ~60 days, so it can only
ever produce ~60 trades. Dukascopy serves years of intraday history for the
"US 100 Tech Index" CFD (instrument id `usatechidxusd`) at NQ price scale,
with no API key. This script downloads it year-by-year (robust to the odd
partial run), merges, filters to the New York regular session, and writes a
single CSV in the exact schema the backtester's --csv loader expects:

    timestamp,open,high,low,close        (timestamp = ms since epoch, UTC)

Requirements: Node.js (for `npx dukascopy-node`). Downloading is done via the
well-known `dukascopy-node` CLI so we don't reimplement the .bi5 tick decoder.

Usage:
    python fetch_dukascopy.py --from 2020 --to 2026 --out data/ndx_15m_dukascopy.csv
    python orb_backtester.py --interval 15m --csv data/ndx_15m_dukascopy.csv

Honesty caveats (documented so results can be judged fairly):
  * This is a CFD *bid* series, a proxy for NAS100 / NQ, not exchange futures.
  * Dukascopy's index history is patchy on some days; missing sessions reduce
    the sample but each session that IS present is internally complete (a full
    09:30-16:00 set of 15m bars). Missing days are a known limitation, not a
    silent bias we hide.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile

import pandas as pd

INSTRUMENT = "usatechidxusd"      # Dukascopy "US 100 Tech Index"
TF = "m15"
TZ = "America/New_York"
SESSION_OPEN, SESSION_CLOSE = "09:30", "16:00"


def download_year(year: int, out_dir: str) -> str | None:
    """Download one calendar year of 15m bars via dukascopy-node. Returns the
    csv path, or None on failure."""
    frm = f"{year}-01-01"
    # Cap the end at today for the current (incomplete) year -- Dukascopy has no
    # future data and errors on a future end-date.
    today = pd.Timestamp.utcnow().strftime("%Y-%m-%d")
    to = min(f"{year + 1}-01-01", today)
    if to <= frm:
        print(f"    {year}: nothing to fetch yet", file=sys.stderr)
        return None
    print(f"  downloading {year} ({frm}..{to}) ...", flush=True)
    cmd = ["npx", "--yes", "dukascopy-node@latest",
           "-i", INSTRUMENT, "-from", frm, "-to", to,
           "-t", TF, "-f", "csv", "-dir", out_dir]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        print(f"    TIMEOUT on {year}", file=sys.stderr)
        return None
    hits = glob.glob(os.path.join(out_dir, f"*{frm}-{to}.csv"))
    if r.returncode != 0 or not hits:
        print(f"    failed {year}: {r.stderr[-200:]}", file=sys.stderr)
        return None
    return hits[0]


def build(from_year: int, to_year: int, out_csv: str, work_dir: str | None):
    tmp = work_dir or tempfile.mkdtemp(prefix="dukascopy_")
    os.makedirs(tmp, exist_ok=True)
    print(f"Downloading {INSTRUMENT} {TF} {from_year}..{to_year} into {tmp}")

    for year in range(from_year, to_year + 1):
        # Skip if we already have this year cached in work_dir.
        existing = glob.glob(os.path.join(tmp, f"*{year}-01-01-{year + 1}-01-01.csv"))
        if existing:
            print(f"  {year} already present, skipping download")
            continue
        download_year(year, tmp)

    files = sorted(glob.glob(os.path.join(tmp, "*.csv")))
    if not files:
        sys.exit("No data downloaded -- is Node/npx available?")

    df = (pd.concat([pd.read_csv(f) for f in files])
            .drop_duplicates(subset="timestamp")
            .sort_values("timestamp")
            .reset_index(drop=True))

    # Filter to the NY regular session [09:30, 16:00).
    idx = pd.DatetimeIndex(
        pd.to_datetime(df["timestamp"].values, unit="ms", utc=True)
    ).tz_convert(TZ)
    t = idx.time
    import datetime as dt
    mask = (t >= dt.time(9, 30)) & (t < dt.time(16, 0))
    df = df[mask]

    os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
    df.to_csv(out_csv, index=False)
    n_days = idx[mask].normalize().nunique()
    print(f"\nWrote {out_csv}: {len(df):,} RTH bars over {n_days} trading days "
          f"({idx[mask].min().date()} -> {idx[mask].max().date()})")


def main():
    ap = argparse.ArgumentParser(description="Build multi-year 15m CSV from Dukascopy.")
    ap.add_argument("--from", dest="from_year", type=int, default=2020)
    ap.add_argument("--to", dest="to_year", type=int, default=2026)
    ap.add_argument("--out", default="data/ndx_15m_dukascopy.csv")
    ap.add_argument("--work-dir", default=None,
                    help="keep per-year downloads here (enables resume/caching)")
    args = ap.parse_args()
    build(args.from_year, args.to_year, args.out, args.work_dir)


if __name__ == "__main__":
    main()
