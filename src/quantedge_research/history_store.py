"""Verified local snapshots for the Strategy Lab's fixed development interval."""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore, Lock

import pandas as pd

from .data import Instrument, session_schedule
from .historical_strategy import adjusted_prices
from .yahoo import fetch_provider_history

START = date(2016, 11, 1)
END_EXCLUSIVE = date(2024, 11, 1)
# Increment when calendar, correction rules, or the response contract changes.
VERSION = 1


@dataclass(frozen=True)
class Snapshot:
    csv: bytes
    response: bytes

    def digest(self, key: str) -> str:
        return sha256(key.encode() + b'\0' + self.csv + b'\0' + self.response).hexdigest()


@lru_cache(maxsize=2)
def calendar(market: str) -> frozenset[date]:
    schedule = session_schedule(market, START, END_EXCLUSIVE)
    return frozenset(schedule.index.date)


def prepare(instrument: Instrument, frame: pd.DataFrame) -> Snapshot:
    prices, corrected = adjusted_prices(
        frame, START, END_EXCLUSIVE, ticker=instrument.ticker, reject_outliers=False,
    )
    expected = calendar(instrument.market)
    unexpected = prices.keys() - expected
    if unexpected:
        raise ValueError(f"Off-calendar session for {instrument.ticker}: {min(unexpected)}")
    if len(prices) < 2:
        raise ValueError("A replay requires at least two sessions.")
    first, last = min(prices), max(prices)
    gaps = sorted(day.isoformat() for day in expected - prices.keys() if first < day < last)
    csv = frame.to_csv(index=False, lineterminator="\n").encode()
    quality = {
        "first": first.isoformat(), "last": last.isoformat(),
        "observed": len(prices), "expected": len(expected),
        "missing_inside_history": gaps,
        "sessions_before": sum(day < first for day in expected),
        "sessions_after": sum(day > last for day in expected),
        "zero_volume": frame.loc[frame["Volume"].astype(float).eq(0), "session"].tolist(),
        "split_basis_corrections": corrected,
    }
    response = {
        "symbol": instrument.ticker, "currency": instrument.currency,
        "source": "Yahoo Finance", "market": instrument.market,
        "ingested_at": datetime.now(timezone.utc).isoformat(),
        "csv_sha256": sha256(csv).hexdigest(), "quality": quality,
        "rows": [{"day": day.isoformat(), "open": bar.open, "close": bar.close}
                 for day, bar in prices.items()],
    }
    return Snapshot(csv, json.dumps(response, allow_nan=False, separators=(",", ":")).encode())


def read_snapshot(db: sqlite3.Connection, key: str) -> Snapshot | None:
    row = db.execute("SELECT csv, response, digest FROM snapshots WHERE id=?", (key,)).fetchone()
    if row is None:
        return None
    snapshot = Snapshot(row[0], row[1])
    if snapshot.digest(key) != row[2]:
        raise ValueError("Snapshot checksum failed. Run export --refresh to rebuild it.")
    return snapshot


class HistoryStore:
    """Pin validated development history until an explicit successful refresh."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.locks = [Lock() for _ in range(64)]
        self.slots = BoundedSemaphore(2)

    def get(self, instrument: Instrument, *, refresh: bool = False) -> Snapshot:
        key = f"yahoo:{VERSION}:{START}:{END_EXCLUSIVE}:{instrument.market}:{instrument.currency}:{instrument.ticker}"
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.locks[hash(key) % len(self.locks)], closing(
            sqlite3.connect(self.directory / "history.sqlite3", timeout=15)
        ) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
                id TEXT PRIMARY KEY, csv BLOB NOT NULL, response BLOB NOT NULL, digest TEXT NOT NULL
            )""")
            if not refresh:
                existing = read_snapshot(db, key)
                if existing is not None:
                    return existing
            if not self.slots.acquire(timeout=40):
                raise TimeoutError("Yahoo history is busy. Retry in a moment.")
            try:
                frame = fetch_provider_history(instrument, START, END_EXCLUSIVE, self.directory / "provider")
            finally:
                self.slots.release()
            snapshot = prepare(instrument, frame)
            with db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    previous = read_snapshot(db, key)
                except ValueError:
                    if not refresh:
                        raise
                    previous = None
                if previous is not None:
                    if not refresh:
                        return previous
                    old_days = {row["day"] for row in json.loads(previous.response)["rows"]}
                    new_days = {row["day"] for row in json.loads(snapshot.response)["rows"]}
                    if old_days - new_days:
                        raise ValueError("Refresh lost previously stored sessions. Prior snapshot retained.")
                db.execute("INSERT OR REPLACE INTO snapshots VALUES (?, ?, ?, ?)",
                           (key, snapshot.csv, snapshot.response, snapshot.digest(key)))
            return snapshot
