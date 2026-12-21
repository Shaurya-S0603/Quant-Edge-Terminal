from datetime import date
import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from quantedge_research.reconcile import basis_check
from quantedge_research.us_reconcile import check_open, opening_bands


def test_conversion_requires_all_fields_and_pre_event_date():
    vendor = np.array([100., 102., 98., 101.])
    raw = vendor * 2
    day = date(2024, 10, 31)
    assert basis_check("WIPRO.NS", day, vendor, raw, None) == "notice_verified"
    assert basis_check("WIPRO.NS", date(2024, 12, 3), vendor, raw, None) == "unresolved"
    assert basis_check("WIPRO.NS", day, vendor, raw + [0, 0, .05, 0], None) == "unresolved"
    assert basis_check("ITC.NS", day, vendor, raw, None) == "unresolved"
    assert basis_check("ITC.NS", day, vendor, raw, 2) == "empirical_match"


def test_opening_band_excludes_restatements_and_rejects_conflicts(tmp_path):
    path = tmp_path / "sample.gz"
    header = ["Timestamp", "Symbol"] + [""] * 13 + ["Lower", "Upper", "Indicator"]
    fields = ["093000", "MSFT"] + [""] * 13
    rows = [header, fields + ["95", "105", "A"], fields + ["96", "106", "C"]]
    with gzip.open(path, "wt") as stream:
        stream.writelines("|".join(row) + "|\n" for row in rows)
        stream.write("END|20221003|2|\n")
    assert opening_bands(path, "UTP", {"MSFT"}, date(2022, 10, 3)) == {"MSFT": (95, 105)}
    assert not check_open(106, 95, 105)["inside_band"]
    with gzip.open(path, "at") as stream:
        stream.write("|".join(fields + ["96", "106", "A"]) + "|\n")
    with pytest.raises(ValueError, match="Conflicting"):
        opening_bands(path, "UTP", {"MSFT"}, date(2022, 10, 3))


def test_published_sample_covers_both_sides_of_benchmark():
    root = Path(__file__).resolve().parents[1]
    us = json.loads((root / "us-reconciliation.json").read_text())
    nse = json.loads((root / "nse-reconciliation.json").read_text())
    universe = json.loads((root / "universe-benchmark.json").read_text())["inputs"]
    assert us["inputs"] | nse["inputs"] == {key: item["sha256"] for key, item in universe.items()}
    assert us["requested"] == 50
    for session in us["sessions"]:
        assert "2016-11-01" <= session["day"] < "2024-11-01"
        assert set(session["checks"]) == set(us["inputs"])
    for archive in nse["archives"][-2:]:
        for symbol in ("WIPRO.NS", "BAJFINANCE.NS", "HDFCBANK.NS"):
            assert archive["reviewed"][symbol] == "notice_verified"
        assert archive["reviewed"]["ITC.NS"] == "empirical_match"
