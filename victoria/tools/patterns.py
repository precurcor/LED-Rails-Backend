"""Build a test ride for each distinct ordered list of actual timetable stops.
Each entry references existing connected walks, avoiding duplicate drawn geometry.
"""

import csv, sqlite3
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[1]


def patterns(db):
    # Traverse the calls primary key in order. Older SQLite versions lack ordered aggregates.
    query = """SELECT DISTINCT r,pattern FROM
       (SELECT t, group_concat(st || '/' || stop, ',') AS pattern FROM
       (SELECT t,seq,st,stop FROM calls ORDER BY t,seq) GROUP BY t)
       JOIN trips USING(t) ORDER BY r,pattern"""
    for line, pattern in db.execute(query):
        yield line, tuple(tuple(item.split("/")) for item in pattern.split(","))


def build(engine):
    g = engine.graph
    result = defaultdict(list)
    n = 0
    problems = 0
    calls_seen = 0
    db = sqlite3.connect(engine.db)

    def ref(i):
        return "D" + str(g.net["leds"][i][2]) if i is not None else ""

    try:
        with (ROOT / "data/continuity-review.csv").open("w", encoding="utf-8-sig", newline="") as f:
            csvout = csv.writer(f)
            csvout.writerow(
                [
                    "Service",
                    "Pattern",
                    "From",
                    "To",
                    "Call",
                    "Station",
                    "Stop ID",
                    "Platform",
                    "Platform LED",
                    "Connected train LED",
                    "Reason",
                ]
            )
            for line, calls in patterns(db):
                plan = g.itinerary(line, calls)
                n += 1
                calls_seen += len(calls)
                if not plan:
                    raise ValueError("No connected timetable path for " + line + " " + str(calls))
                segments, lamps, mismatch = plan
                path = [[k, -(j + 1) if b else (j + 1)] for seg in segments for (k, b), j in seg]
                result[line].append(dict(calls=calls, path=path, lamps=lamps, mismatch=mismatch))
                for pos in mismatch:
                    st, stop = calls[pos]
                    problems += 1
                    csvout.writerow(
                        [
                            g.routes[line]["name"],
                            len(result[line]),
                            g.st[calls[0][0]]["name"],
                            g.st[calls[-1][0]]["name"],
                            pos + 1,
                            g.st[st]["name"],
                            stop,
                            g.st[st]["stopCodes"].get(stop, ""),
                            ref(g.anchor(st, stop)),
                            ref(lamps[pos]),
                            "No continuous path matches every platform. Train follows connected track.",
                        ]
                    )
    finally:
        db.close()
    print(n, "connected trip patterns,", calls_seen, "calls,", problems, "platform conflicts")
    return dict(result)
