"""Audit all development US bars, retaining missing coverage and conflicting vintages."""

from argparse import ArgumentParser
from collections import Counter
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import subprocess

from .history_store import START, END_EXCLUSIVE, calendar
from .us_daily import CENT, FIELDS, RESEARCH, compare_daily, read_reference, validate, write_private

REPORT = RESEARCH / "us-history.json"
NASDAQ_START = date(2017, 12, 18)
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTHS = ("January February March April May June July August September October "
          "November December").split()


def label(day: date) -> str:
    return f"{DAYS[day.weekday()]}, {MONTHS[day.month - 1]} {day.day:02}, {day.year}"


def nasdaq(payload: bytes, symbol: str, expected: set[date]) -> dict[date, dict]:
    response = json.loads(payload)
    data = response["data"]
    rows = data["tradesTable"]["rows"]
    if (response["status"]["rCode"] != 200 or data["symbol"] != symbol
            or len(rows) != data["totalRecords"]):
        raise ValueError("Invalid Nasdaq response or pagination")
    bars = {}
    for row in rows:
        day = datetime.strptime(row["date"], "%m/%d/%Y").date()
        if day in bars or day not in expected:
            raise ValueError(f"Unexpected Nasdaq session {day}")
        bar = {}
        for key in FIELDS:
            price = row[key.lower()]
            if not re.fullmatch(r"\$?[0-9]+(?:\.[0-9]+)?", price):
                raise ValueError(f"Invalid Nasdaq price {price}")
            bar[key] = Decimal(price.removeprefix("$"))
        if not re.fullmatch(r"[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+", row["volume"]):
            raise ValueError("Invalid Nasdaq volume")
        bar["Volume"] = int(row["volume"].replace(",", ""))
        if min(bar[key] for key in FIELDS) <= 0:
            raise ValueError("Nonpositive Nasdaq price")
        bars[day] = bar
    if bars.keys() != expected:
        raise ValueError("Incomplete Nasdaq history")
    return bars


def factors(rows: dict[date, dict]) -> dict[date, int | None]:
    """Apply a split only to earlier dates. Isolate noninteger adjustments."""
    result = {}
    factor = 1
    for day in sorted(rows, reverse=True):
        result[day] = factor
        ratio = Decimal(rows[day]["Stock Splits"])
        if not ratio.is_finite() or ratio < 0:
            raise ValueError("Invalid corporate action")
        if ratio and factor is not None:
            factor = factor * int(ratio) if ratio == int(ratio) else None
    return result


def get(path: Path, url: str, fetch: bool) -> bytes:
    if fetch and not path.exists():
        payload = subprocess.check_output(["curl", "-fsS", "--max-time", "60", url])
        json.loads(payload)
        write_private(path, payload)
    return path.read_bytes()


def agreement(yahoo: int, ft: int, nasdaq_value: int) -> str:
    if yahoo == ft == nasdaq_value:
        return "all"
    if ft == nasdaq_value:
        return "ft_nasdaq_only"
    if yahoo == ft:
        return "yahoo_ft_only"
    if yahoo == nasdaq_value:
        return "yahoo_nasdaq_only"
    return "all_differ"


def audit(directory: Path, cache: Path, fetch: bool = False) -> dict:
    sessions = calendar("US")
    labels = {label(d): d for d in sessions}
    overlap = {d for d in sessions if d >= NASDAQ_START}
    sources = json.loads((RESEARCH / "us-daily-sources.json").read_text())
    hashes = json.loads((RESEARCH / "us-reconciliation.json").read_text())["inputs"]
    if sources.keys() != hashes.keys():
        raise ValueError("Unexpected universe")
    end = END_EXCLUSIVE - timedelta(days=1)
    totals = {"ft": Counter(), "nasdaq": Counter()}
    details = {}
    shared = {"volume": Counter(), "price_fields": Counter()}
    log = StringIO()
    writer = csv.writer(log, lineterminator="\n")
    writer.writerow(["symbol", "session", "reference", "factor", "status",
                     *(key + "_delta_cents" for key in FIELDS), "volume_delta", "volume_status"])
    for ticker, source in sources.items():
        payload = (directory / f"{ticker}.csv").read_bytes()
        if sha256(payload).hexdigest() != hashes[ticker]:
            raise ValueError(f"Changed Yahoo input for {ticker}")
        rows = {}
        for row in csv.DictReader(StringIO(payload.decode("utf-8-sig"))):
            day = date.fromisoformat(row["session"])
            if day not in sessions or day in rows:
                raise ValueError(f"Invalid Yahoo date {day}")
            validate(row)
            rows[day] = row
        if rows.keys() != sessions:
            raise ValueError("Incomplete Yahoo history")
        units = factors(rows)
        if source["listing"].split(":")[0] != ticker or not source["id"].isdigit():
            raise ValueError("Invalid FT mapping")
        urls = {
            "ft": ("https://markets.ft.com/data/equities/ajax/get-historical-prices?"
                   f"startDate={START:%Y%%2F%m%%2F%d}&endDate={end:%Y%%2F%m%%2F%d}&symbol={source['id']}"),
            "nasdaq": (f"https://api.nasdaq.com/api/quote/{ticker}/historical?"
                       f"assetclass={'etf' if ticker == 'SPY' else 'stocks'}"
                       f"&fromdate={START}&todate={end}&limit=3000"),
        }
        details[ticker] = {"yahoo_sha256": hashes[ticker]}
        ft_checks = {}
        for name, url in urls.items():
            path = cache / (ticker + (".json" if name == "ft" else ".nasdaq"))
            raw = get(path, url, fetch)
            bars = read_reference(raw, labels) if name == "ft" else nasdaq(raw, ticker, overlap)
            counts = Counter(expected=len(sessions), available=len(bars))
            for day in sorted(sessions):
                factor = units[day]
                prefix = [ticker, day, name, factor]
                if day not in bars or factor is None:
                    status = "missing" if day not in bars else "basis_unresolved"
                    counts[status] += 1
                    writer.writerow(prefix + [status] + [""] * 6)
                    continue
                ref = bars[day].copy()
                prices = [ref[key] for key in FIELDS]
                if min(prices) != ref["Low"] or max(prices) != ref["High"]:
                    counts["invalid_range"] += 1
                    writer.writerow(prefix + ["invalid_range"] + [""] * 6)
                    continue
                for key in FIELDS:
                    ref[key] = ref[key].quantize(CENT, rounding=ROUND_HALF_UP)
                result = compare_daily(rows[day], ref, factor)
                deltas = result["price_delta_cents"]
                if name == "ft":
                    ft_checks[day] = result
                elif day in ft_checks:
                    # Comparing deltas cancels the common Yahoo observation.
                    other = ft_checks[day]
                    shared["volume"][agreement(0, other["volume_delta_shares"],
                                                result["volume_delta_shares"])] += 1
                    for field, delta in deltas.items():
                        shared["price_fields"][agreement(0, other["price_delta_cents"][field], delta)] += 1
                match = not any(deltas.values())
                counts["compared"] += 1
                counts["price_fields_matched"] += sum(x == 0 for x in deltas.values())
                counts["ohlc_matched"] += match
                counts["volume_" + result["volume_status"]] += 1
                counts["ohlcv_matched"] += match and result["volume_status"] == "exact"
                writer.writerow(prefix + ["compared", *deltas.values(), result["volume_delta_shares"],
                                          result["volume_status"]])
            totals[name].update(counts)
            details[ticker][name] = {"url": url, "sha256": sha256(raw).hexdigest(), "counts": counts}
    ledger = log.getvalue().encode()
    write_private(cache / "differences.csv", ledger)
    return {"start": str(START), "end": str(end), "nasdaq_start": str(NASDAQ_START),
            "sessions": len(sessions), "symbols": len(sources), "counts": totals,
            "three_way": shared,
            "consolidated_tape_verified": 0, "modeling_status": "blocked",
            "differences_sha256": sha256(ledger).hexdigest(), "inputs": details}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--candidate", action="store_true", help="Print an unapproved vintage for review")
    args = parser.parse_args()
    report = audit(args.directory, args.cache, args.fetch)
    if not args.candidate and report != json.loads(REPORT.read_text()):
        raise SystemExit("History or audit changed. Review the candidate before accepting a new vintage.")
    print(json.dumps(report, indent=2))
