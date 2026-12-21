from collections import Counter
from datetime import date
import json

import pytest

from quantedge_research.us_history import REPORT, agreement, factors, nasdaq


def test_action_basis_changes_before_effective_day_only():
    days = [date(2020, 1, n) for n in range(1, 6)]
    rows = {day: {"Stock Splits": ratio} for day, ratio in
            zip(days, ["0", "1.046", "4", "0", "10"], strict=True)}
    assert [factors(rows)[d] for d in days] == [None, 40, 10, 10, 1]


def test_nasdaq_identity_dates_and_whole_shares():
    row = dict(date="10/31/2024", open="$11", high="$12", low="$9", close="$10", volume="1,200")
    expected = {date(2024, 10, 31)}

    def parse(rows, symbol="AAPL"):
        data = dict(symbol=symbol, tradesTable=dict(rows=rows), totalRecords=len(rows))
        return nasdaq(json.dumps(dict(status=dict(rCode=200), data=data)).encode(), "AAPL", expected)

    assert parse([row])[next(iter(expected))]["Volume"] == 1200
    for rows in ([], [row, row], [row | {"date": "11/01/2024"}], [row | {"volume": "1.2K"}]):
        with pytest.raises(ValueError):
            parse(rows)
    with pytest.raises(ValueError):
        parse([row], "AMD")


def test_three_way_deltas_distinguish_vendor_consensus():
    assert agreement(0, -144, -144) == "ft_nasdaq_only"
    assert agreement(0, 0, 0) == "all"
    assert agreement(0, -144, 144) == "all_differ"


def test_history_report_accounts_for_every_session():
    report = json.loads(REPORT.read_text())
    assert report["end"] == "2024-10-31"
    assert report["modeling_status"] == "blocked"
    for vendor, counts in report["counts"].items():
        total = Counter()
        for item in report["inputs"].values():
            total.update(item[vendor]["counts"])
        assert total == counts
        assert total["expected"] == 50325 == total["available"] + total["missing"]
        assert total["available"] == total["compared"] + total["basis_unresolved"] + total["invalid_range"]
        assert total["compared"] == sum(v for k, v in total.items() if k.startswith("volume_"))
    assert sum(report["three_way"]["volume"].values()) == 42243
    assert sum(report["three_way"]["price_fields"].values()) == 42243 * 4
