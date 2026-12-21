"""Build a self-contained CSV Strategy Lab for Colab and offline browsers."""

from argparse import ArgumentParser
from base64 import b64encode
import json
from pathlib import Path

SITE = Path(__file__).resolve().parents[2] / "research" / "site"


def module(source: str) -> str:
    return "data:text/javascript;base64," + b64encode(source.encode()).decode()


def build(report: Path = SITE / "report.json") -> str:
    def read(name: str) -> str:
        return (SITE / name).read_text(encoding="utf-8")

    # Keep modules scoped and use identical app URLs so both imports share one instance.
    data = json.dumps(json.loads(report.read_bytes()), allow_nan=False, separators=(",", ":"))
    app = read("app.js").replace('await fetch("report.json")', f"Response.json({data})")
    app_url = module(app)
    replay_url = module(read("symbol-replay.mjs"))
    tester = (read("tester.mjs").replace('"./app.js"', json.dumps(app_url))
              .replace('"./symbol-replay.mjs"', json.dumps(replay_url))
              .replace('new URL(".", import.meta.url)', 'new URL("https://offline.invalid/")'))
    return (read("index.html")
            .replace('<link rel="stylesheet" href="style.css">', f'<style>{read("style.css")}</style>')
            .replace('src="app.js"', f'src="{app_url}"')
            .replace('src="tester.mjs"', f'src="{module(tester)}"'))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path, default=SITE / "report.json")
    args = parser.parse_args()
    args.output.write_text(build(args.report), encoding="utf-8")
