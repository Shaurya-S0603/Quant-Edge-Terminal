"""Serve Strategy Lab locally or export a Yahoo snapshot for the hosted tester."""

from argparse import ArgumentParser
from tempfile import NamedTemporaryFile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from .data import Instrument
from .history_store import HistoryStore

SYMBOL_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9-]{0,14}(?:\.NS)?")
PROJECT = Path(__file__).resolve().parents[2]
SITE = PROJECT / "research" / "site"
CACHE = PROJECT / ".data" / "research" / "lab-yahoo-cache"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/tester.mjs": ("tester.mjs", "text/javascript"),
    "/symbol-replay.mjs": ("symbol-replay.mjs", "text/javascript"),
    "/report.json": ("report.json", "application/json"),
}
STORE = HistoryStore(CACHE)


def instrument_for(symbol: str) -> Instrument:
    ticker = symbol.strip().upper()
    if SYMBOL_PATTERN.fullmatch(ticker) is None:
        raise ValueError("Use a US ticker such as BRK-B or an NSE ticker such as INFY.NS.")
    market, currency = ("NSE", "INR") if ticker.endswith(".NS") else ("US", "USD")
    return Instrument(f"{market.lower()}:{ticker}", ticker, market, currency)


def provider_rows(ticker: str) -> tuple[dict, ...]:
    return tuple(json.loads(STORE.get(instrument_for(ticker)).response)["rows"])


class LabHandler(BaseHTTPRequestHandler):
    def send_payload(self, status: HTTPStatus, content_type: str, payload: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def send_json(self, status: HTTPStatus, body: dict) -> None:
        self.send_payload(status, "application/json", json.dumps(body, allow_nan=False).encode())

    def do_GET(self) -> None:
        port = self.server.server_address[1]
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Open the printed localhost address."})
            return
        request = urlsplit(self.path)
        if request.path == "/api/status":
            self.send_json(HTTPStatus.OK, {"yahoo": True})
            return
        if request.path == "/api/history":
            self.history(request.query)
            return
        if request.path in ASSETS:
            filename, content_type = ASSETS[request.path]
            try:
                payload = (SITE / filename).read_bytes()
            except FileNotFoundError:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Lab asset is missing."})
            else:
                self.send_payload(HTTPStatus.OK, content_type, payload)
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_HEAD(self) -> None:
        if self.path.startswith("/api/history"):
            self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
            self.end_headers()
            return
        self.do_GET()

    def history(self, query: str) -> None:
        try:
            params = parse_qs(query, strict_parsing=True, max_num_fields=1)
            if set(params) != {"symbol"} or len(params["symbol"]) != 1:
                raise ValueError("Supply exactly one symbol.")
            instrument = instrument_for(params["symbol"][0])
        except ValueError as error:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        try:
            snapshot = STORE.get(instrument)
        except Exception as error:
            self.log_error("Yahoo history for %s failed: %s", instrument.ticker, type(error).__name__)
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
                "error": f"Yahoo history is unavailable for {instrument.ticker}. Check the ticker or select a CSV.",
            })
            return
        self.send_payload(HTTPStatus.OK, "application/json", snapshot.response)


def export_csv(symbols: list[str], output: Path, *, refresh: bool = False) -> None:
    instruments = tuple(dict.fromkeys(instrument_for(symbol) for symbol in symbols))
    output.mkdir(parents=True, exist_ok=True)
    for instrument in instruments:
        path = output / f"{instrument.ticker}.csv"
        snapshot = STORE.get(instrument, refresh=refresh)
        with NamedTemporaryFile(dir=output, delete=False) as stream:
            partial = Path(stream.name)
            stream.write(snapshot.csv)
        try:
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
        print(path)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    server = actions.add_parser("serve", help="Run the lab and Yahoo adapter on localhost")
    server.add_argument("--port", type=int, default=8765)
    exporter = actions.add_parser("export", help="Save Yahoo histories as separate ticker CSVs")
    exporter.add_argument("--refresh", action="store_true", help="Replace the local snapshot after validation")
    exporter.add_argument("symbols", nargs="+")
    exporter.add_argument("--output", type=Path, default=PROJECT / ".data" / "exports")
    args = parser.parse_args()
    if args.command == "export":
        export_csv(args.symbols, args.output, refresh=args.refresh)
        return
    with ThreadingHTTPServer(("127.0.0.1", args.port), LabHandler) as httpd:
        print(f"QuantEdge Strategy Lab at http://127.0.0.1:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
