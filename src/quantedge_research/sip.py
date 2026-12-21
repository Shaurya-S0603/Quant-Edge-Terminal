"""Acquire private Alpaca SIP responses for US development sessions only."""

from argparse import ArgumentParser
from collections import Counter
from datetime import date, datetime, time, timezone
from decimal import Decimal
import gzip
from getpass import getpass
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from .history_store import START, END_EXCLUSIVE, calendar
from .us_daily import RESEARCH, validate, write_private

NY = ZoneInfo("America/New_York")
HOST = "data.alpaca.markets"
UNIVERSE = sorted(json.loads((RESEARCH / "us-history.json").read_text())["inputs"])
CACHE = RESEARCH.parent / ".data" / "sip"


def fetch(path: str) -> bytes:
    """Fixed HTTPS origin, no redirects, no credentials in URLs or errors."""
    key, secret = os.getenv("APCA_API_KEY_ID"), os.getenv("APCA_API_SECRET_KEY")
    if not key or not secret:
        raise RuntimeError("Missing Alpaca credentials in local environment")
    for attempt in range(5):
        conn = HTTPSConnection(HOST, timeout=60)
        try:
            sleep(0.35)
            conn.request("GET", path, headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
            response = conn.getresponse()
            if response.status == 200:
                return response.read()
            if response.status not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"SIP request failed with HTTP {response.status}")
            delay = 60 if response.status == 429 else 2 ** attempt
        except (OSError, HTTPException):
            delay = 2 ** attempt
        finally:
            conn.close()
        if attempt < 4:
            sleep(delay)
    raise RuntimeError("SIP retries exhausted")


def request_path(kind: str, days: set[date], symbols: list[str]) -> str:
    if kind not in {"bars", "trades"} or not days or not days <= calendar("US"):
        raise ValueError("Invalid development request")
    if not symbols or not set(symbols) <= set(UNIVERSE):
        raise ValueError("Unknown symbol")
    if kind == "trades" and len(days) != 1:
        raise ValueError("Acquire trades one session at a time")
    start = datetime.combine(min(days), time.min, NY)
    end = datetime.combine(max(days), time.max, NY)
    params = dict(symbols=",".join(symbols), feed="sip", asof="-", sort="asc", limit="10000",
                  start=start.isoformat(), end=end.isoformat().replace(".999999", ".999999999"))
    if kind == "bars":
        params.update(timeframe="1Day", adjustment="raw")
    return f"/v2/stocks/{kind}?" + urlencode(params)


def check(row: dict, kind: str, days: set[date]) -> date:
    stamp = row["t"]
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z", stamp):
        raise ValueError("Invalid UTC timestamp")
    local = datetime.fromisoformat(stamp).astimezone(NY)
    if local.date() not in days:
        raise ValueError("Outside requested sessions")
    if kind == "bars":
        if local.time() != time.min or type(row["v"]) is not int or row["v"] <= 0:
            raise ValueError("Invalid daily bar")
        validate(dict(Open=row["o"], High=row["h"], Low=row["l"], Close=row["c"], Volume=row["v"]))
    else:
        price = Decimal(row["p"])
        if (not price.is_finite() or price <= 0 or type(row["s"]) is not int or row["s"] <= 0
                or row["z"] not in ("A", "B", "C") or not row["x"]
                or not isinstance(row["c"], list) or type(row["i"]) is not int):
            raise ValueError("Invalid SIP trade")
    return local.date()


def acquire(kind: str, days: set[date], symbols: list[str], *, cache: Path = CACHE,
            download=fetch, offline: bool = False) -> dict:
    base = request_path(kind, days, symbols)
    folder = cache / kind / sha256(base.encode()).hexdigest()
    manifest = folder / "manifest.json"
    prior = json.loads(manifest.read_bytes()) if manifest.exists() else None
    if offline and prior is None:
        raise ValueError("No completed acquisition")
    counts, seen, tokens, pages = Counter(), set(), set(), []
    path = base
    while True:
        request_hash = sha256(path.encode()).hexdigest()
        target = folder / f"{len(pages):06}-{request_hash}.json.gz"
        if prior is not None or target.exists():
            raw = gzip.decompress(target.read_bytes())
        else:
            raw = download(path)
        entry = {"request_sha256": request_hash, "sha256": sha256(raw).hexdigest()}
        if prior is not None and entry != prior["pages"][len(pages)]:
            raise ValueError("Changed SIP page")
        page = json.loads(raw, parse_float=Decimal)
        if not isinstance(page[kind], dict) or not page[kind].keys() <= set(symbols):
            raise ValueError("Unexpected response symbols")
        for symbol, records in page[kind].items():
            for record in records:
                day = check(record, kind, days)
                if kind == "bars" and (symbol, day) in seen:
                    raise ValueError("Duplicate bar")
                seen.add((symbol, day))
                counts[symbol] += 1
        token = page["next_page_token"]
        if token is not None and (not isinstance(token, str) or not token or token in tokens):
            raise ValueError("Invalid pagination")
        if not target.exists():
            write_private(target, gzip.compress(raw, compresslevel=3, mtime=0))
        pages.append(entry)
        if token is None:
            break
        tokens.add(token)
        path = base + "&" + urlencode({"page_token": token})
    if seen != {(s, d) for s in symbols for d in days}:
        raise ValueError("Incomplete SIP coverage")
    report = dict(request=base, host=HOST, counts=counts, pages=pages, instrument_days=len(seen),
                  acquired_utc=prior["acquired_utc"] if prior else datetime.now(timezone.utc).isoformat())
    if prior is not None:
        if report != prior:
            raise ValueError("Changed SIP manifest")
    else:
        write_private(manifest, json.dumps(report, indent=2).encode())
    return report


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["bars", "trades"])
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--symbol", choices=UNIVERSE)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--prompt", action="store_true", help="Read credentials privately in a terminal")
    args = parser.parse_args()
    if args.kind == "trades" and not args.day:
        parser.error("Trades require --day")
    sessions = set(calendar("US"))
    if args.day and (args.day not in sessions or not START <= args.day < END_EXCLUSIVE):
        parser.error("Choose a development trading session")
    batches = [{args.day}] if args.day else [
        {d for d in sessions if d.year == year} for year in sorted({d.year for d in sessions})]
    if args.prompt and not args.offline:
        os.environ["APCA_API_KEY_ID"] = getpass("Alpaca key ID: ")
        os.environ["APCA_API_SECRET_KEY"] = getpass("Alpaca secret: ")
    for batch in batches:
        result = acquire(args.kind, batch, [args.symbol] if args.symbol else UNIVERSE, offline=args.offline)
        print(min(batch), max(batch), result["instrument_days"], sum(result["counts"].values()))
