"""Check development-session opens against NYSE-hosted CTA/UTP opening bands."""

from argparse import ArgumentParser
from datetime import date
import gzip
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path

import pandas as pd

from .history_store import START, END_EXCLUSIVE

DATES = (date(2022, 10, 3), date(2022, 10, 4))
ROOT = "https://ftp.nyse.com/Historical%20Data%20Samples/DAILY%20TAQ/"


def opening_bands(path: Path, tape: str, symbols: set[str], session: date) -> dict[str, tuple[float, float]]:
    """Use the earliest positive A update in the opening half hour."""
    indicator, low, high = {"CTS": (20, 16, 15), "UTP": (17, 15, 16)}[tape]
    targets = {symbol.encode() for symbol in symbols}
    output = {}
    timestamps = {}
    trailer = None
    with gzip.open(path, "rb") as stream:
        header = next(stream).split(b"|")
        if (header[1] != b"Symbol" or b"Lower" not in header[low] or b"Upper" not in header[high]
                or b"Indicator" not in header[indicator]):
            raise ValueError("Unexpected TAQ layout.")
        for line in stream:
            stamp, symbol, _ = line.split(b"|", 2)
            symbol = symbol.strip()
            if stamp == b"END":
                trailer = symbol
                continue
            if symbol not in targets:
                continue
            row = line.split(b"|")
            if row[indicator] != b"A" or not b"093000" <= stamp[:6] < b"100000":
                continue
            limits = (float(row[low]), float(row[high]))
            if limits == (0, 0):
                continue
            if not 0 < limits[0] < limits[1] or not isfinite(limits[1]):
                raise ValueError("Invalid opening limits.")
            name = symbol.decode()
            if name not in timestamps or stamp < timestamps[name]:
                timestamps[name] = stamp
                output[name] = limits
            elif stamp == timestamps[name] and limits != output[name]:
                raise ValueError(f"Conflicting opening updates for {name}.")
    if trailer != session.strftime("%Y%m%d").encode():
        raise ValueError("Missing or incorrect TAQ session trailer.")
    return output


def check_open(price: float, lower: float, upper: float) -> dict:
    if not all(isfinite(value) for value in (price, lower, upper)) or not 0 < lower < upper or price <= 0:
        raise ValueError("Invalid price or limits.")
    midpoint = (lower + upper) / 2
    return {"inside_band": lower <= price <= upper,
            "midpoint_gap_bps": round(10000 * (price / midpoint - 1), 4)}


def reconcile_us(directory: Path, archives: Path) -> dict:
    inputs, frames = {}, {}
    for path in sorted(directory.glob("*.csv")):
        if path.stem.endswith(".NS"):
            continue
        payload = path.read_bytes()
        frame = pd.read_csv(BytesIO(payload), index_col="session", float_precision="round_trip")
        if (not frame.index.is_unique or not frame.index.is_monotonic_increasing
                or not all(START <= date.fromisoformat(day) < END_EXCLUSIVE for day in frame.index)):
            raise ValueError("Expected ordered unique development sessions.")
        if not frame["Stock Splits"].map(lambda value: isfinite(value) and value >= 0).all():
            raise ValueError("Invalid vendor split ratio.")
        inputs[path.stem] = sha256(payload).hexdigest()
        frames[path.stem] = frame
    if not frames:
        raise ValueError("Provide US development histories.")
    evidence = []
    for day in DATES:
        checks, sources = {}, {}
        for tape in ("CTS", "UTP"):
            filename = f"EQY_US_ALL_ADMIN_{tape}_{day:%Y%m%d}.gz"
            path = archives / filename
            bands = opening_bands(path, tape, set(frames), day)
            sources[tape] = {"url": ROOT + filename, "sha256": sha256(path.read_bytes()).hexdigest()}
            for symbol, (lower, upper) in bands.items():
                if symbol in checks:
                    raise ValueError(f"Duplicate listing across tapes for {symbol}.")
                frame = frames[symbol]
                if day.isoformat() not in frame.index:
                    checks[symbol] = {"error": "missing_vendor"}
                    continue
                subsequent = frame.loc[frame.index > day.isoformat(), "Stock Splits"]
                factor = float(subsequent[subsequent > 0].prod())
                nominal = float(frame.at[day.isoformat(), "Open"]) * factor
                checks[symbol] = {"tape": tape, "unit_factor": factor, **check_open(nominal, lower, upper)}
        for symbol in frames.keys() - checks.keys():
            checks[symbol] = {"error": "missing_band"}
        evidence.append({"day": day.isoformat(), "sources": sources, "checks": dict(sorted(checks.items()))})
    rows = [check for item in evidence for check in item["checks"].values()]
    return {"inputs": inputs, "sessions": evidence, "requested": len(rows),
            "missing": sum("error" in row for row in rows),
            "inside_band": sum(row.get("inside_band", False) for row in rows)}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archives", type=Path)
    args = parser.parse_args()
    print(json.dumps(reconcile_us(args.directory, args.archives), indent=2, allow_nan=False))
