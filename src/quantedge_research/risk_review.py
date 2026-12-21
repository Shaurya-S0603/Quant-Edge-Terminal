"""Development-only risk diagnostics on two published portfolio paths."""
from argparse import ArgumentParser
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import platform
import time
import tracemalloc

import numpy as np

from .history_store import START, END_EXCLUSIVE

REPORT = Path(__file__).resolve().parents[2] / "research/site/report.json"


def returns(panel: dict) -> tuple[list[date], np.ndarray]:
    days = [date.fromisoformat(d) for d in panel["dates"]]
    if (not days or not START <= days[0] <= days[-1] < END_EXCLUSIVE
            or any(a >= b for a, b in zip(days, days[1:]))):
        raise ValueError("Expected strictly increasing development sessions")
    levels = np.column_stack([panel["net"], panel["fixed"]]).astype(float)
    if levels.shape != (len(days), 2) or not np.isfinite(levels).all() or levels.min() <= 0:
        raise ValueError("Invalid equity series")
    return days[1:], levels[1:] / levels[:-1] - 1


def allocation(training: np.ndarray) -> float:
    """Two long-only sleeves with 20% diagonal shrinkage and an 80% cap."""
    if training.shape != (252, 2) or not np.isfinite(training).all():
        raise ValueError("Expected 252 paired prior returns")
    cov = np.cov(training.T)
    a, b, c = cov[0, 0], cov[1, 1], 0.8 * cov[0, 1]
    spread = a + b - 2 * c
    return float(np.clip((b - c) / spread, .2, .8)) if spread > 1e-18 else .5


def review(panel: dict) -> dict:
    days, r = returns(panel)
    folds = []
    for year in range(2018, 2024):
        start, end = date(year, 11, 1), date(year + 1, 11, 1)
        i = next((k for k, d in enumerate(days) if d >= start), len(days))
        j = next((k for k, d in enumerate(days) if d >= end), len(days))
        if i < 252 or j - i < 200 or (start - days[i-1]).days > 7 or (end - days[j-1]).days > 7:
            raise ValueError("Incomplete risk fold")
        w = allocation(r[i-252:i])
        validation = r[i:j]
        folds.append(dict(start=str(days[i]), fit_end=str(days[i-1]), end=str(days[j-1]),
                          weight=w, sessions=j-i,
                          volatility=float(np.std(validation @ [w, 1-w], ddof=1) * np.sqrt(252)),
                          equal_volatility=float(np.std(validation.mean(axis=1), ddof=1) * np.sqrt(252))))
    losses = np.sort(-r[:, 0])[::-1]
    tail = int(np.ceil(len(losses) * .05))
    return dict(folds=folds, var95=float(losses[tail-1]), es95=float(losses[:tail].mean()))


def rolling(x: np.ndarray) -> np.ndarray:
    """Sample volatility across 63 adjacent session returns, including the current close."""
    windows = np.lib.stride_tricks.sliding_window_view(x, 63)
    return np.std(windows, axis=1, ddof=1) * np.sqrt(252)


def benchmark(x: np.ndarray, repeats: int = 11) -> dict:
    def reference(values: np.ndarray) -> np.ndarray:
        return np.array([np.std(values[i:i+63], ddof=1)
                         for i in range(len(values)-62)]) * np.sqrt(252)

    expected = reference(x)
    np.testing.assert_allclose(rolling(x), expected, rtol=1e-12, atol=1e-14)
    result = {}
    for fn in (reference, rolling):
        fn(x)
        times = []
        for _ in range(repeats):
            start = time.perf_counter_ns()
            actual = fn(x)
            times.append((time.perf_counter_ns() - start) / 1e6)
            np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-14)
        tracemalloc.start()
        try:
            fn(x)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        result[fn.__name__] = dict(median_ms=float(np.median(times)),
                                   p95_ms=float(np.percentile(times, 95)), peak_traced_bytes=peak)
    return dict(samples=repeats, windows=len(expected), python=platform.python_version(),
                numpy=np.__version__, platform=platform.platform(),
                input_sha256=sha256(x.astype("<f8").tobytes()).hexdigest(), timings=result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    panels = json.loads(args.report.read_bytes())["markets"]
    output = {name: review(p["equity"]) for name, p in panels.items()}
    if args.benchmark:
        output["benchmark"] = benchmark(returns(panels["US"]["equity"])[1][:, 0])
    print(json.dumps(output, indent=2, allow_nan=False))
