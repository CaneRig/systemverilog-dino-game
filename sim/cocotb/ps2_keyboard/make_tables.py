"""Writes scan_tables.json from the pandas tables d1 / d2 of the scan code script (needs pandas + lxml;
the test itself only reads the JSON).

    python make_tables.py path/to/aa.py

scan_tables.json: {"set1": [...], "set2": [...]}, one entry per table row:
    {"key": "w", "code": [17], "down": true, "up": false}
"""

import json
import sys
from pathlib import Path

src = Path(sys.argv[1]).read_text(encoding="utf8")
g = {}
exec(src[:src.index("maps = [")], g)          # builds d1, d2 (and nothing is printed)

out = {}
for name, df in (("set1", g["d1"]), ("set2", g["d2"])):
    rows = []
    for r in df.itertuples():
        code = [int(b.strip(), 16) for b in str(r.code).split(",")]
        rows.append({"key": r.key, "code": code, "down": bool(r.down), "up": bool(r.up)})
    out[name] = rows

path = Path(__file__).parent / "scan_tables.json"
path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf8")
print(f"{path}: set1 {len(out['set1'])} rows, set2 {len(out['set2'])} rows")
