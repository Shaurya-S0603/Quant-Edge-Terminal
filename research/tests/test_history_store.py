from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import sqlite3
from unittest.mock import Mock

import pandas as pd
import pytest

from quantedge_research import history_store
from quantedge_research.history_store import HistoryStore
from quantedge_research.lab import instrument_for

ASSET = instrument_for("AAPL")


@pytest.fixture
def provider(monkeypatch):
    frame = pd.DataFrame({
        "session": ["2024-10-28", "2024-10-29", "2024-10-31"],
        "Open": [100, 110, 120], "Close": [105, 111, 120],
        "High": [106, 112, 125], "Low": [99, 106, 112],
        "Adj Close": [52.5, 55.5, 60], "Volume": [100, 0, 500],
    })
    fetch = Mock(return_value=frame)
    monkeypatch.setattr(history_store, "fetch_provider_history", fetch)
    return fetch


def test_concurrent_miss_and_offline_restart(tmp_path, provider):
    store = HistoryStore(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        copies = list(pool.map(store.get, [ASSET] * 8))
    assert all(copy == copies[0] for copy in copies)
    provider.side_effect = TimeoutError
    assert HistoryStore(tmp_path).get(ASSET) == copies[0]
    provider.assert_called_once_with(ASSET, history_store.START, history_store.END_EXCLUSIVE, tmp_path / "provider")
    response = json.loads(copies[0].response)
    assert response["csv_sha256"] == sha256(copies[0].csv).hexdigest()
    assert response["quality"]["missing_inside_history"] == ["2024-10-30"]
    assert response["quality"]["zero_volume"] == ["2024-10-29"]
    assert response["rows"][0]["open"] == 50


@pytest.mark.parametrize("bad_date", ["2024-11-01", "2024-10-27", "2024-10-29"])
def test_bad_dates_are_never_published(tmp_path, provider, bad_date):
    provider.return_value.loc[0 if bad_date != "2024-11-01" else 2, "session"] = bad_date
    with pytest.raises(ValueError):
        HistoryStore(tmp_path).get(ASSET)
    provider.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        HistoryStore(tmp_path).get(ASSET)


def test_corruption_rejected_until_explicit_repair(tmp_path, provider):
    store = HistoryStore(tmp_path)
    original = store.get(ASSET)
    with sqlite3.connect(tmp_path / "history.sqlite3") as db:
        db.execute("UPDATE snapshots SET response=?", (b"{}",))
    with pytest.raises(ValueError, match="checksum"):
        store.get(ASSET)
    assert store.get(ASSET, refresh=True).csv == original.csv


def test_failed_refresh_and_lost_sessions_keep_prior_version(tmp_path, provider):
    store = HistoryStore(tmp_path)
    original = store.get(ASSET)
    provider.return_value = provider.return_value.iloc[:2]
    with pytest.raises(ValueError, match="lost"):
        store.get(ASSET, refresh=True)
    provider.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        store.get(ASSET, refresh=True)
    assert store.get(ASSET) == original


def test_benchmark_validates_saved_rows_and_reports_all_paths(tmp_path, provider):
    from quantedge_research.benchmark import benchmark

    provider.return_value.to_csv(tmp_path / "AAPL.csv", index=False)
    result = benchmark(tmp_path, 2)
    assert result["inputs"]["AAPL"]["rows"] == 3
    assert set(result["milliseconds"]) == {"ingest", "read", "memory", "rebuild"}
    provider.assert_not_called()
