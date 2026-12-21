"""Offline CI smoke checks for committed Colab cells and pinned configuration."""
import json
from pathlib import Path
import re

book = json.loads(Path("QuantEdge.ipynb").read_bytes())
code = []
for i, cell in enumerate(book["cells"]):
    if cell["cell_type"] == "code":
        if cell["outputs"] or cell["execution_count"] is not None:
            raise ValueError("Clear notebook outputs before committing")
        source = "".join(cell["source"])
        compile(source, f"cell-{i}", "exec")
        code.append(source)
source = "\n".join(code)
if not re.search(r'^REV = "[a-f0-9]{40}"$', source, re.M):
    raise ValueError("Pin the notebook to a full commit")
for name in ("SAVE_TO_DRIVE", "CHECK_ACCESS", "GET_TRADES", "GET_PANEL", "EXPORT_CSV",
             "REBUILD_REPLAY", "SAVE_BACKUP"):
    if not re.search(rf"^{name} = False\b", source, re.M):
        raise ValueError(f"Keep {name} opt-in")
if "--require-hashes" not in source or "quantedge_research.risk_review" not in source:
    raise ValueError("Missing dependency or risk checks")
