import json
from pathlib import Path

import pytest

from quantedge_research.us_daily import DATES, compare_daily, load_sample, read_reference


def reference_html(label: str, volume: str = "1,615,144") -> str:
    return (f"<tr><td><span>{label}</span><span>short</span></td>"
            f"<td>10.01</td><td>11.00</td><td>9.00</td><td>10.50</td>"
            f"<td><span>{volume}</span><span>1.62m</span></td></tr>")


def test_reads_whole_shares_and_requires_exact_pair():
    first = reference_html("Monday, October 03, 2022")
    second = reference_html("Tuesday, October 04, 2022")
    bars = read_reference(json.dumps({"html": second + first}).encode())
    assert bars[DATES[0]]["Volume"] == 1615144
    for invalid in [first, first + first, first + reference_html("Monday, November 04, 2024"),
                    first + second.replace("1,615,144", "1.62m")]:
        with pytest.raises(ValueError):
            read_reference(json.dumps({"html": invalid}).encode())


def test_exact_and_rounded_volume_are_distinct():
    row = dict(Open="10.01", High="11", Low="9", Close="10.50", Volume="1615000")
    assert compare_daily(row, row, 1)["volume_status"] == "exact"
    assert compare_daily(row, row | {"Volume": 1615050}, 1)["volume_status"] == "rounding_consistent"
    result = compare_daily(row, row | {"Volume": 1615144, "High": "11.01"}, 1)
    assert result["volume_status"] == "exception"
    assert result["volume_delta_shares"] == -144
    assert result["price_delta_cents"]["High"] == -1
    with pytest.raises(ValueError):
        compare_daily(row | {"Volume": "1615000.5"}, row, 1)


def test_split_adjusted_half_cent_and_volume_lot():
    row = dict(Open="12.347", High="12.678", Low="12.104999542236328", Close="12.512", Volume="547478000")
    ref = dict(Open="12.35", High="12.68", Low="12.11", Close="12.51", Volume=547478470)
    result = compare_daily(row, ref, 10)
    assert not any(result["price_delta_cents"].values())
    assert result["volume_status"] == "rounding_consistent"


def test_holdout_rejected_even_after_complete_sample():
    with pytest.raises(ValueError, match="development"):
        load_sample(b"session\n2022-10-03\n2022-10-04\n2024-11-01\n")


def test_published_daily_coverage_and_non_exact_disclosures():
    root = Path(__file__).resolve().parents[1]
    audit = json.loads((root / "us-daily-reconciliation.json").read_text())
    prior = json.loads((root / "us-reconciliation.json").read_text())
    assert set(audit["checks"]) == set(prior["inputs"])
    for symbol in audit["checks"].values():
        assert set(symbol["sessions"]) == {day.isoformat() for day in DATES}
    assert audit["counts"]["price_fields_matched"] == 200
    assert audit["counts"]["exact"] == 1
    assert audit["counts"]["rounding_consistent"] == 48
    assert audit["checks"]["WM"]["sessions"]["2022-10-03"]["volume_status"] == "exception"
