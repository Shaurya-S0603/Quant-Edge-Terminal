"""Offline development checks against independently downloaded NSE EQ archives."""

from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .data import session_schedule
from .historical_strategy import adjusted_prices
from .history_store import START, END_EXCLUSIVE
from .identity import NSE_IDENTIFIER_TRANSITIONS
from .nse_archive import archive_url
from .nse_raw import parse_raw_archive
from .point_in_time import ActionRevision, as_of_returns

ETF = "NIFTYBEES.NS"
SPLIT = NSE_IDENTIFIER_TRANSITIONS[ETF]
SAMPLE = tuple(map(date.fromisoformat, (
    "2019-12-18", "2019-12-19", "2019-12-20", "2019-12-23",
    "2024-08-30", "2024-09-30", "2024-10-28", "2024-10-29", "2024-10-30", "2024-10-31",
)))


# Ex-post unit conversions for audit only. Never feed these into as_of_returns.
BASIS = {
    "BAJFINANCE.NS": ("2025-06-16", 10, "FAOP68462"),
    "HDFCBANK.NS": ("2025-08-26", 2, "FAOP69840"),
    "WIPRO.NS": ("2024-12-03", 2, "FAOP65352"),
    "RELIANCE.NS": ("2024-10-28", 2, "FAOP64621"),
}
CALIBRATION = date(2024, 8, 30)


def compare_prices(vendor: np.ndarray, reference: np.ndarray) -> str:
    """Compare levels within one paisa, then check ratios within two basis points."""
    if any(values.shape != (4,) or not np.isfinite(values).all() or (values <= 0).any()
           for values in (vendor, reference)):
        raise ValueError("Expected four finite positive OHLC prices.")
    if np.allclose(vendor, reference, rtol=0, atol=.01):
        return "match"
    if np.allclose(vendor / vendor[-1], reference / reference[-1], rtol=.0002, atol=0):
        return "scale_difference"
    return "price_difference"


def basis_check(symbol: str, day: date, vendor: np.ndarray, reference: np.ndarray,
                itc_factor: float | None) -> str:
    if compare_prices(vendor, reference) == "match":
        return "match"
    if symbol in BASIS:
        effective, factor, _ = BASIS[symbol]
        if day < date.fromisoformat(effective) and compare_prices(vendor * factor, reference) == "match":
            return "notice_verified"
    if symbol == "ITC.NS" and itc_factor is not None:
        if compare_prices(vendor * itc_factor, reference) == "match":
            return "calibration" if day == CALIBRATION else "empirical_match"
    return "unresolved"


def reconcile(directory: Path, archives: Path, *, expanded: bool = False) -> dict:
    vendors = {}
    hashes = {}
    for path in sorted(directory.glob("*.NS.csv")):
        payload = path.read_bytes()
        hashes[path.stem] = sha256(payload).hexdigest()
        frame = pd.read_csv(BytesIO(payload), index_col="session", float_precision="round_trip")
        if not frame.index.is_unique or not all(START <= date.fromisoformat(day) < END_EXCLUSIVE for day in frame.index):
            raise ValueError("Duplicate or out-of-development session.")
        vendors[path.stem] = frame
    if ETF not in vendors:
        raise ValueError("Include NIFTYBEES.NS for the split replay.")
    _, corrected = adjusted_prices(vendors[ETF].reset_index(), START, END_EXCLUSIVE, ticker=ETF)
    evidence = []
    counts = Counter()
    split_rows = []
    schedule = session_schedule("NSE", SAMPLE[0], SAMPLE[3] + timedelta(days=1))
    itc_factor = None
    outcomes = Counter()
    for day in SAMPLE:
        if not expanded and CALIBRATION <= day < SAMPLE[-2]:
            continue
        url = archive_url(day)
        requested = [ETF] if day.year == 2019 else sorted(vendors)
        proof, bars = parse_raw_archive((archives / url.split("/")[-1]).read_bytes(), day,
                                        dict.fromkeys(requested, "EQ"))
        statuses = {ticker: "missing_exchange" for ticker in proof.missing}
        resolved = []
        reviewed = dict(statuses)
        for bar in bars:
            transition = NSE_IDENTIFIER_TRANSITIONS.get(bar.ticker)
            if transition and transition.expected_archive_isin(day) != bar.isin:
                raise ValueError(f"Unexpected archive identifier for {bar.ticker} on {day}")
            if day.year == 2019:
                split_rows.append({
                    "instrument_id": ETF, "ticker": ETF, "session": pd.Timestamp(day),
                    "price_basis": "raw", "close": float(bar.close),
                    "close_available_at": schedule.loc[pd.Timestamp(day), "market_close"] + timedelta(minutes=30),
                })
            vendor = vendors[bar.ticker]
            if day.isoformat() not in vendor.index:
                statuses[bar.ticker] = reviewed[bar.ticker] = "missing_vendor"
                continue
            values = vendor.loc[day.isoformat(), ["Open", "High", "Low", "Close"]].to_numpy(dtype=float)
            reference = np.array([bar.open, bar.high, bar.low, bar.close], dtype=float)
            if bar.ticker == ETF and day < SPLIT.ex_date:
                reference /= SPLIT.units_per_old_unit
            statuses[bar.ticker] = compare_prices(values, reference)
            if bar.ticker == "ITC.NS" and day == CALIBRATION:
                itc_factor = float(reference[-1] / values[-1])
            reviewed[bar.ticker] = basis_check(bar.ticker, day, values, reference, itc_factor)
            if bar.ticker == ETF and day.isoformat() in corrected:
                if compare_prices(values * 10, reference) != "match":
                    raise ValueError("Reviewed correction no longer matches the exchange.")
                reviewed[bar.ticker] = "reviewed_correction"
                resolved.append(bar.ticker)
        outcomes.update(reviewed.values())
        counts.update(statuses.values())
        evidence.append({
            "resolved_by_reviewed_correction": resolved, "day": day.isoformat(), "url": url,
            "sha256": proof.archive_sha256, "checks": statuses, "reviewed": reviewed,
        })
    if len(split_rows) != 4:
        raise ValueError("Incomplete split evidence.")
    # Conservative next-day availability because the exchange notice gives only a date.
    event = ActionRevision(ETF, "CML42873", datetime(2019, 12, 12, tzinfo=timezone.utc),
                           SPLIT.ex_date, SPLIT.source_urls[0], split_ratio=SPLIT.units_per_old_unit)
    bars = pd.DataFrame(split_rows)
    replay = []
    for stamp in bars["close_available_at"]:
        vintage = as_of_returns(bars, [event], stamp)
        replay.append({"decision": stamp.isoformat(), "ratio": float(vintage.split_ratio.iloc[-1]),
                       "index": float(vintage.total_return_index.iloc[-1])})
    return {"reviewed_counts": dict(outcomes), "itc_calibration_factor": itc_factor,
            "basis_sources": {
                symbol: {"effective": effective, "factor": factor,
                         "url": f"https://nsearchives.nseindia.com/content/circulars/{notice}.pdf"}
                for symbol, (effective, factor, notice) in BASIS.items()
            },
            "counts": dict(counts), "inputs": hashes, "archives": evidence, "split_replay": replay,
            "notice": event.source, "assumed_available_at": event.available_at.isoformat()}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--expanded", action="store_true", help="Include four extra dates and ITC calibration")
    args = parser.parse_args()
    print(json.dumps(reconcile(args.directory, args.archives, expanded=args.expanded), indent=2, allow_nan=False))
