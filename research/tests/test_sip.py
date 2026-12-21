from datetime import date
import gzip
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from quantedge_research.sip import acquire, check, request_path

DAY = date(2023, 9, 29)
BAR = dict(t="2023-09-29T04:00:00Z", o=172.02, h=173.07, l=170.341, c=171.21, v=51861083)
TRADE = dict(t="2023-09-29T13:30:00.123456789Z", p=170, s=1, z="C", x="Q", c=["@"], i=1)


def test_fixed_scope():
    query = parse_qs(urlsplit(request_path("bars", {DAY}, ["AAPL"])).query)
    assert query["feed"] == ["sip"] and query["adjustment"] == ["raw"]
    assert query["end"] == ["2023-09-29T23:59:59.999999999-04:00"]
    assert check(BAR, "bars", {DAY}) == DAY
    for day in (date(2024, 11, 1), date(2023, 9, 30)):
        with pytest.raises(ValueError):
            request_path("trades", {day}, ["AAPL"])
    with pytest.raises(ValueError):
        check(TRADE | {"t": "2023-09-30T04:00:00Z"}, "trades", {DAY})


def test_resume_and_verify(tmp_path):
    calls = []

    def get(path):
        calls.append(path)
        if len(calls) == 2:
            raise RuntimeError("interrupted")
        token = "a+b" if len(calls) == 1 else None
        return json.dumps(dict(trades={"AAPL": [TRADE | {"i": len(calls)}]}, next_page_token=token)).encode()

    def run(offline=False):
        return acquire("trades", {DAY}, ["AAPL"], cache=tmp_path, download=get, offline=offline)

    with pytest.raises(RuntimeError):
        run()
    assert not list(tmp_path.rglob("manifest.json"))
    report = run()
    assert report["counts"]["AAPL"] == 2
    assert calls[1] == calls[2] and "page_token=a%2Bb" in calls[2]
    assert run(True) == report and len(calls) == 3
    next(tmp_path.rglob("000000-*.json.gz")).write_bytes(gzip.compress(b"{}"))
    with pytest.raises(ValueError, match="Changed SIP"):
        run(True)


@pytest.mark.parametrize("rows,token", [([], None), ([BAR, BAR], None), ([BAR], "again"),
                                       ([BAR | {"v": -1}], None)])
def test_reject_partial_invalid_or_duplicate(tmp_path, rows, token):
    def get(path):
        return json.dumps(dict(bars={"AAPL": rows}, next_page_token=token)).encode()
    with pytest.raises(ValueError):
        acquire("bars", {DAY}, ["AAPL"], cache=tmp_path, download=get)
    assert not list(tmp_path.rglob("manifest.json"))
