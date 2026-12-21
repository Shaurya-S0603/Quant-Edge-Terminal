from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest

from quantedge_research.point_in_time import ActionRevision, as_of_returns
from quantedge_research.reconcile import compare_prices


def bars():
    return pd.DataFrame({
        "instrument_id": ["abc"] * 3, "price_basis": ["raw"] * 3,
        "session": pd.date_range("2020-01-06", periods=3),
        "close_available_at": pd.date_range("2020-01-06 21:30", periods=3, tz="UTC"),
        "close": [100., 50., 51.], "split_ratio": [1., 17., 1.], "cash_dividend": [0., 30., 0.],
    })


def test_as_of_uses_only_known_revisions_and_effective_sessions():
    frame = bars()
    before, ex, after = frame.close_available_at
    split = ActionRevision("abc", "s", before, date(2020, 1, 7), "exchange", split_ratio=2)
    dividend = replace(split, event_id="d", split_ratio=1, cash_dividend=1.)
    revision = replace(dividend, available_at=after, cash_dividend=2.)
    events = [revision, split, dividend, dividend]
    assert as_of_returns(frame, events, before).total_return_index.tolist() == [1.]
    assert as_of_returns(frame, events, ex).total_return_index.tolist() == [1., 1.02]
    assert as_of_returns(frame, events, after).total_return_index.iloc[1] == 1.04
    cancelled = replace(revision, cancelled=True)
    assert as_of_returns(frame, [split, dividend, cancelled], after).total_return_index.iloc[1] == 1.
    assert frame.split_ratio.iloc[1] == 17.


def test_conflicts_gaps_and_adjusted_bars_fail():
    frame = bars()
    event = ActionRevision("abc", "d", frame.close_available_at.iloc[0], date(2020, 1, 7),
                           "exchange", cash_dividend=1.)
    decision = frame.close_available_at.iloc[-1]
    with pytest.raises(ValueError, match="Conflicting"):
        as_of_returns(frame, [event, replace(event, cash_dividend=3.)], decision)
    with pytest.raises(ValueError, match="Missing raw"):
        as_of_returns(frame.drop(index=1), [event], decision)
    with pytest.raises(ValueError, match="raw"):
        as_of_returns(frame.assign(price_basis="provider_split_adjusted"), [event], decision)
    with pytest.raises(ValueError, match="aware"):
        as_of_returns(frame, [event], decision.tz_localize(None))


def test_reconciliation_preserves_unexplained_differences():
    prices = np.array([100., 101., 99., 100.])
    assert compare_prices(prices, prices + .001) == "match"
    assert compare_prices(prices / 10, prices) == "scale_difference"
    assert compare_prices(prices, prices + [0, 1, 0, 0]) == "price_difference"
    with pytest.raises(ValueError):
        compare_prices(prices, prices * np.nan)


def test_published_reconciliation_uses_benchmark_inputs_and_development_sessions():
    import json
    from pathlib import Path

    from quantedge_research.history_store import START, END_EXCLUSIVE

    research = Path(__file__).resolve().parents[1]
    report = json.loads((research / "nse-reconciliation.json").read_text())
    benchmark = json.loads((research / "universe-benchmark.json").read_text())
    for ticker, digest in report["inputs"].items():
        assert benchmark["inputs"][ticker]["sha256"] == digest
    for archive in report["archives"]:
        assert START <= date.fromisoformat(archive["day"]) < END_EXCLUSIVE
    assert [row["ratio"] for row in report["split_replay"]] == [1, 10, 1, 1]
