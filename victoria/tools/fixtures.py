"""Generate desktop parser fixtures using the bundled December 2026 release."""

from pathlib import Path
import sys, datetime as dt

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from server import wire, select_state
from rail import Engine, MEL
from network import Network

out = root / "tests/generated"
out.mkdir(exist_ok=True)
engine = Engine(Network())
at = dt.datetime(2026, 12, 14, 8, 30, tzinfo=MEL)
s = engine.state("LIL", "LIL", "", at)
(out / "frame0.txt").write_bytes(wire(s))
for minute in (0, 510, 1439):
    preview = select_state(engine, "LIL", "LIL", at=at, quarter=minute, step=10)
    (out / f"day{minute}.txt").write_bytes(wire(preview))
for n, name in [(-1, "prev"), (1, "next")]:
    preview = select_state(engine, "LIL", "LIL", at=at, quarter=510, event=n, step=10)
    (out / f"{name}.txt").write_bytes(wire(preview))
print("Wrote 1 network scene, 3 timetable anchors and 2 ten-second frames")
