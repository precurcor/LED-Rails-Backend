"""Generate desktop parser fixtures using the bundled December 2026 release."""

from pathlib import Path
import sys, datetime as dt

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from server import wire
from rail import Engine, MEL
from network import Network

out = root / "tests/generated"
out.mkdir(exist_ok=True)
s = Engine(Network()).state("LIL", "LIL", "", dt.datetime(2026, 12, 14, 8, 30, tzinfo=MEL))
for page in range(len(s["pages"])):
    (out / ("frame%d.txt" % page)).write_bytes(wire(s, page))
for slot in (0, 34, 95):
    preview = Engine(Network()).state(
        "LIL", "LIL", "", dt.datetime(2026, 12, 14, 8, 30, tzinfo=MEL), quarter=slot
    )
    (out / ("day%d.txt" % slot)).write_bytes(wire(preview, 0))
print("Wrote", len(s["pages"]), "test frames and 3 timetable frames")
