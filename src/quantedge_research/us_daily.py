"""Reconcile pinned Yahoo and FT/LSEG daily bars for the US TAQ study."""

from argparse import ArgumentParser
from collections import Counter
import csv
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from lxml import html

from .history_store import START, END_EXCLUSIVE
from .us_reconcile import DATES

RESEARCH = Path(__file__).resolve().parents[2] / "research"
FIELDS = ("Open", "High", "Low", "Close")
CENT = Decimal("0.01")
# FT's English full-date labels are independent of the caller's OS locale.
LABELS = {"Monday, October 03, 2022": DATES[0], "Tuesday, October 04, 2022": DATES[1]}


def source_url(issue: str) -> str:
    if not re.fullmatch(r"[0-9]+", issue):
        raise ValueError("Invalid FT instrument identifier.")
    return ("https://markets.ft.com/data/equities/ajax/get-historical-prices?"
            f"startDate={DATES[0]:%Y%%2F%m%%2F%d}&endDate={DATES[1]:%Y%%2F%m%%2F%d}&symbol={issue}")


def read_reference(payload: bytes, labels: dict[str, date] = LABELS) -> dict[date, dict]:
    table = html.fromstring("<table>" + json.loads(payload)["html"] + "</table>")
    result = {}
    for tr in table.xpath("//tr"):
        cells = tr.xpath("./td")
        if len(cells) != 6:
            raise ValueError("Unexpected historical table layout.")
        day = labels.get(cells[0].xpath("string(./span[1])").strip())
        if day is None or day in result:
            raise ValueError("Unexpected or duplicate reference date.")
        prices = [Decimal(cell.text_content().strip().replace(",", "")) for cell in cells[1:5]]
        volume = cells[5].xpath("string(./span[1])").strip()
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", volume):
            raise ValueError("Expected full integer share volume.")
        result[day] = dict(zip(FIELDS, prices, strict=True)) | {"Volume": int(volume.replace(",", ""))}
        validate(result[day])
    if set(result) != set(labels.values()):
        raise ValueError("Incomplete daily reference.")
    return result


def validate(row: dict) -> None:
    prices = [Decimal(row[key]) for key in FIELDS]
    if not all(price.is_finite() and price > 0 for price in prices):
        raise ValueError("Expected positive finite prices.")
    if max(prices) != prices[1] or min(prices) != prices[2]:
        raise ValueError("Invalid daily range.")
    volume = Decimal(row["Volume"])
    if not volume.is_finite() or volume < 0 or volume != volume.to_integral_value():
        raise ValueError("Expected nonnegative whole shares.")


def compare_daily(row: dict, reference: dict, factor: int) -> dict:
    """Restore nominal price cents before converting to the shared split basis."""
    validate(row)
    validate(reference)
    if type(factor) is not int or factor <= 0:
        raise ValueError("Expected a positive integer share conversion.")
    differences = {}
    for field in FIELDS:
        nominal = (Decimal(row[field]) * factor).quantize(CENT, rounding=ROUND_HALF_UP)
        price = (nominal / factor).quantize(CENT, rounding=ROUND_HALF_UP)
        differences[field] = int((price - Decimal(reference[field])) * 100)
        if Decimal(reference[field]) != Decimal(reference[field]).quantize(CENT):
            raise ValueError("Reference price precision changed.")
    shares = int(row["Volume"])
    delta = shares - int(reference["Volume"])
    lot = 100 * factor
    if delta == 0:
        status = "exact"
    elif shares % lot == 0 and abs(delta) * 2 <= lot:
        status = "rounding_consistent"
    else:
        status = "exception"
    return {"split_factor": factor, "price_delta_cents": differences,
            "volume_delta_shares": delta, "volume_status": status}


def load_sample(payload: bytes) -> dict[date, dict]:
    sample = {}
    previous = None
    for row in csv.DictReader(StringIO(payload.decode("utf-8-sig"))):
        day = date.fromisoformat(row["session"])
        if not START <= day < END_EXCLUSIVE or (previous and day <= previous):
            raise ValueError("Expected ordered, unique development dates.")
        previous = day
        if day in DATES:
            sample[day] = row
    if set(sample) != set(DATES):
        raise ValueError("Incomplete Yahoo sample.")
    return sample


def reconciled_csv(rows: list[dict]) -> bytes:
    """Keep vendor price precision and retain both volumes with their provenance."""
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=[
        "symbol", "session", *FIELDS, "Volume", "volume_source", "yahoo_volume", "volume_status",
    ], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def write_private(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        stream.write(payload)
    try:
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def reconcile(directory: Path, reference_dir: Path, fetch: bool = False, *, export: bool = False) -> dict:
    sources = json.loads((RESEARCH / "us-daily-sources.json").read_text())
    prior = json.loads((RESEARCH / "us-reconciliation.json").read_text())
    factors = {date.fromisoformat(item["day"]): item["checks"] for item in prior["sessions"]}
    if set(sources) != set(prior["inputs"]) or set(factors) != set(DATES):
        raise ValueError("Reference coverage differs from the pinned TAQ audit.")
    counts = Counter()
    checks = {}
    rows = []
    if fetch:
        reference_dir.mkdir(parents=True, exist_ok=True)
    for ticker, source in sources.items():
        if source["listing"].split(":")[0] != ticker:
            raise ValueError("Reference listing does not match the requested symbol.")
        vendor = (directory / f"{ticker}.csv").read_bytes()
        if sha256(vendor).hexdigest() != prior["inputs"][ticker]:
            raise ValueError(f"Yahoo snapshot differs from the TAQ study for {ticker}.")
        sample = load_sample(vendor)
        path = reference_dir / f"{ticker}.json"
        url = source_url(source["id"])
        download = fetch and not path.exists()
        if download:
            payload = subprocess.check_output(["curl", "-fsS", "--max-time", "30", url])
        else:
            payload = path.read_bytes()
        if sha256(payload).hexdigest() != source["sha256"]:
            raise ValueError(f"FT response changed for {ticker}. Review the new vintage before use.")
        bars = read_reference(payload)
        if download:
            write_private(path, payload)
        results = {}
        for day in DATES:
            factor = factors[day][ticker]["unit_factor"]
            if factor != int(factor):
                raise ValueError("Unsupported noninteger split.")
            result = compare_daily(sample[day], bars[day], int(factor))
            results[day.isoformat()] = result
            counts[result["volume_status"]] += 1
            matches = sum(delta == 0 for delta in result["price_delta_cents"].values())
            if matches == len(FIELDS):
                rows.append({
                    "symbol": ticker, "session": day.isoformat(),
                    **{field: sample[day][field] for field in FIELDS},
                    "Volume": bars[day]["Volume"], "volume_source": "FT/LSEG",
                    "yahoo_volume": sample[day]["Volume"], "volume_status": result["volume_status"],
                })
            counts["price_fields_matched"] += matches
            counts["ohlc_matched"] += int(matches == 4)
            counts["ohlcv_matched"] += int(matches == 4 and result["volume_delta_shares"] == 0)
        checks[ticker] = {"url": url, "sessions": results}
    expected = len(sources) * len(DATES)
    payload = reconciled_csv(rows)
    if export:
        if len(rows) != expected:
            raise ValueError("Unresolved prices. Refusing to export a partial sample.")
        write_private(reference_dir / "reconciled-us.csv", payload)
    return {"instrument_days": expected, "counts": dict(counts),
            "reconciled_csv_sha256": sha256(payload).hexdigest() if len(rows) == expected else None,
            "delta_direction": "Yahoo minus FT/LSEG, split-adjusted", "checks": checks}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("reference_dir", type=Path)
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing FT samples with curl")
    parser.add_argument("--export", action="store_true", help="Write reconciled-us.csv in the reference directory")
    args = parser.parse_args()
    print(json.dumps(reconcile(args.directory, args.reference_dir, args.fetch, export=args.export), indent=2))
