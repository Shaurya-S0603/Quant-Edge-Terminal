from copy import deepcopy
from hashlib import sha256
import json

import numpy as np
import pytest

from quantedge_research.risk_review import REPORT, allocation, returns, review, rolling


def panel(market="US"):
    return json.loads(REPORT.read_bytes())["markets"][market]


@pytest.mark.parametrize("market", ["US", "NSE"])
def test_published_diagnostics_and_future_invariance(market):
    source = panel(market)
    equity = source["equity"]
    computed = review(equity)
    assert computed["es95"] >= computed["var95"] > 0
    assert len(computed["folds"]) == 6
    for row, published in zip(computed["folds"], source["risk"]["folds"], strict=True):
        assert row == pytest.approx(published)
        assert row["fit_end"] < row["start"] < row["end"] < "2024-11-01"
        assert .2 <= row["weight"] <= .8
        shocked = deepcopy(equity)
        shocked["net"][equity["dates"].index(row["start"])] *= 1.15
        check = review(shocked)["folds"][computed["folds"].index(row)]
        assert check["weight"] == row["weight"]
        assert check["volatility"] != row["volatility"]


@pytest.mark.parametrize("bad", ["2024-11-01", "2024-10-30", "2016-11-01"])
def test_reject_dates_before_reading_prices(bad):
    series = panel()["equity"]
    series["dates"][-1] = bad
    del series["net"]
    with pytest.raises(ValueError, match="development"):
        review(series)


def test_risk_degeneracy_and_bounds():
    x = np.zeros((252, 2))
    assert allocation(x) == .5
    x[:, 0] = np.arange(252)
    assert allocation(x) == .2
    assert allocation(x[:, ::-1]) == .8
    with pytest.raises(ValueError):
        allocation(x[:-1])


def test_benchmark_replays_same_work_and_inputs():
    _, r = returns(panel()["equity"])
    x = r[:, 0]
    meta = json.loads((REPORT.parents[1] / "risk-benchmark.json").read_bytes())
    assert meta["input_sha256"] == sha256(x.astype("<f8").tobytes()).hexdigest()
    assert len(rolling(x)) == meta["windows"]
    expected = [np.std(x[i:i+63], ddof=1) * np.sqrt(252) for i in range(len(x)-62)]
    np.testing.assert_allclose(rolling(x), expected, rtol=1e-12, atol=1e-14)
