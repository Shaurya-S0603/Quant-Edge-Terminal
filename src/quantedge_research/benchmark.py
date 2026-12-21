"""Offline benchmark of the Strategy Lab history response, including data checks."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

import numpy as np
import pandas as pd

from .historical_strategy import adjusted_prices
from .history_store import START, END_EXCLUSIVE, HistoryStore, calendar
from .lab import instrument_for


def rebuild(ticker: str, frame: pd.DataFrame) -> bytes:
    prices, _ = adjusted_prices(frame, START, END_EXCLUSIVE, ticker=ticker, reject_outliers=False)
    rows = [{"day": day.isoformat(), "open": bar.open, "close": bar.close}
            for day, bar in prices.items()]
    return json.dumps({"symbol": ticker, "currency": instrument_for(ticker).currency, "rows": rows},
                      allow_nan=False).encode()


def benchmark(directory: Path, repetitions: int) -> dict:
    files = sorted(directory.glob("*.csv"))
    if not files or repetitions < 2:
        raise ValueError("Provide ticker CSVs and at least two repetitions.")
    assets = [instrument_for(path.stem) for path in files]
    frames = {asset.ticker: pd.read_csv(path, float_precision="round_trip")
              for asset, path in zip(assets, files, strict=True)}
    for asset in assets:
        calendar(asset.market)
    samples = {key: [] for key in ("rebuild", "ingest", "read", "memory")}
    metadata = {}
    sweeps = {1: [], 8: []}
    storage = 0

    def source(asset, start, end, cache):
        return frames[asset.ticker]

    with TemporaryDirectory() as tmp, patch("quantedge_research.history_store.fetch_provider_history", source):
        for iteration in range(repetitions + 1):
            store = HistoryStore(Path(tmp) / str(iteration))
            expected = {}
            for asset in assets:
                symbol = asset.ticker
                frame = frames[symbol]
                start = perf_counter_ns()
                original = rebuild(symbol, frame)
                rebuilt = perf_counter_ns()
                saved = store.get(asset)
                ingested = perf_counter_ns()
                loaded = store.get(asset)
                read = perf_counter_ns()
                baseline = json.loads(original)
                start_memory = perf_counter_ns()
                json.dumps(baseline, allow_nan=False).encode()
                memory = perf_counter_ns() - start_memory
                result = json.loads(loaded.response)
                if loaded != saved or any(result[key] != value for key, value in baseline.items()):
                    raise AssertionError(f"Response mismatch for {symbol}")
                expected[symbol] = saved.response
                metadata[symbol] = {"rows": len(result["rows"]), "sha256": result["csv_sha256"]}
                if iteration:
                    samples["rebuild"].append(rebuilt - start)
                    samples["ingest"].append(ingested - rebuilt)
                    samples["read"].append(read - ingested)
                    samples["memory"].append(memory)
            storage = (store.directory / "history.sqlite3").stat().st_size
            for workers in sweeps:
                with ThreadPoolExecutor(workers) as pool:
                    started = perf_counter_ns()
                    results = list(pool.map(store.get, assets))
                    elapsed = perf_counter_ns() - started
                for asset, result in zip(assets, results, strict=True):
                    if result.response != expected[asset.ticker]:
                        raise AssertionError(f"Concurrent read mismatch for {asset.ticker}")
                if iteration:
                    sweeps[workers].append(elapsed / 1e6)
    return {
        "universe_size": len(assets),
        "bars": sum(entry["rows"] for entry in metadata.values()),
        "database_bytes": storage,
        "full_read_ms_by_threads": {
            str(workers): {"median": round(median(values), 3), "p95": round(float(np.percentile(values, 95)), 3)}
            for workers, values in sweeps.items()
        },
        "python": platform.python_version(), "platform": platform.system(), "machine": platform.machine(),
        "repetitions": repetitions, "inputs": metadata,
        "milliseconds": {key: {"median": round(median(values) / 1e6, 3),
                               "p95": round(float(np.percentile(values, 95)) / 1e6, 3)}
                         for key, values in samples.items()},
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--repetitions", type=int, default=25)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.directory, args.repetitions), indent=2))
