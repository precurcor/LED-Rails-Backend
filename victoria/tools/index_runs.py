"""Logical test numbers independent of reference designators and PCB serial addresses."""

from pathlib import Path
import csv

ROOT = Path(__file__).resolve().parents[1]


def build(n, write=True):
    leds = n["leds"]
    legs = n["legs"]
    used = set()
    runs = []
    index = [None] * len(leds)
    corridors = [(v["name"], v["legs"]) for v in n["dial"].values()]
    covered = {k for _, seq in corridors for k in seq}
    for key, g in legs.items():
        if key not in covered:
            corridors.append(
                (n["stations"][g["a"]]["name"] + " to " + n["stations"][g["b"]]["name"], [key])
            )

    def emit(label, ids):
        if not ids:
            return
        assert len(ids) == len(set(ids)) and not used.intersection(ids)
        begin = len(used) + 1
        runs.append(dict(label=label, ids=ids, first=begin))
        for j, i in enumerate(ids):
            index[i] = [len(runs), begin + j]
        used.update(ids)

    def unused(parts):
        for v in parts:
            group = []
            for i in v:
                if i in used:
                    if group:
                        yield group
                    group = []
                else:
                    group.append(i)
            if group:
                yield group

    # Give the preferred city-to-terminus route first priority. Split at already assigned trunks.
    for v in n["dial"].values():
        for block in unused([v["walk"]]):
            emit(v["name"], block)
    # For parallel tracks, keep the longest uninterrupted unnumbered prefix available
    # at each exit port. Only exact port matches can be chained.
    for label, seq in corridors:
        while True:
            winner = []
            tail = {}
            for key in seq:
                next_tail = {}
                for w in legs[key]["walks"]:
                    a, b = w["ports"]
                    ids = w["ids"]
                    q = tail.get(a, [])[:]
                    for i in ids:
                        if i in used:
                            q = []
                        elif not q or q[-1] != i:
                            q.append(i)
                        if len(q) > len(winner):
                            winner = q[:]
                    if len(q) > len(next_tail.get(b, [])):
                        next_tail[b] = q
                tail = next_tail
            if not winner:
                break
            emit(label, winner)
    for i in n["benchOnly"]:
        emit("Diagnostic only", [i])
    assert len(used) == len(leds)
    if write:
        with (ROOT / "data/track-index.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "Test number",
                    "Run",
                    "Corridor",
                    "Step",
                    "Reference",
                    "Chain",
                    "DIN index from 0",
                    "Flat index",
                    "Bank",
                    "X mm",
                    "Y mm",
                ]
            )
            for r in runs:
                for j, i in enumerate(r["ids"]):
                    x, y, ref, ch, pos, bank, *_ = leds[i]
                    group, num = index[i]
                    w.writerow(
                        [num, group, r["label"], j + 1, "D" + str(ref), ch, pos, i, bank, x, y]
                    )
    return {"runs": runs, "index": index}
