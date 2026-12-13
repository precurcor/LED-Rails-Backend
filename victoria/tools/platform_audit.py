"""Write station-level coverage and trace each numbered platform to R10."""

from pathlib import Path
import csv, sqlite3, collections

ROOT = Path(__file__).resolve().parents[1]


def report(net):
    from rail import database

    db = sqlite3.connect(database())
    calls = collections.Counter()
    try:
        for code, p, n in db.execute("SELECT st,p,count(*) FROM calls GROUP BY st,p"):
            calls[code, p] = n
    finally:
        db.close()
    with (ROOT / "data/station-audit.csv").open("w", encoding="utf-8-sig", newline="") as a, (
        ROOT / "data/platform-audit.csv"
    ).open("w", encoding="utf-8-sig", newline="") as b:
        st = csv.writer(a)
        pf = csv.writer(b)
        st.writerow(
            [
                "Station",
                "Code",
                "DTP station ID",
                "Source",
                "Numbered platforms",
                "Numbered with calls",
                "Unnumbered calls",
                "R10 station LEDs",
                "Shared",
                "Display only",
                "Board notes",
            ]
        )
        pf.writerow(
            [
                "Station",
                "Code",
                "Platform",
                "DTP stop ID",
                "Source",
                "Latitude",
                "Longitude",
                "Timetable calls",
                "Kea station blocks",
                "R10 LED",
                "Chain",
                "Index from 0",
                "Bank",
                "Indicator",
                "Basis",
            ]
        )
        for k, s in sorted(net["stations"].items(), key=lambda kv: kv[1]["name"]):
            labels = s["platforms"]
            table = s["platformLED"]
            names = lambda numbers: " ".join("P" + q for q in numbers)
            unlit = [q for q in labels if table[q] is None]
            source = (
                "GTFS stops"
                if s.get("inventory")
                else (
                    "Event service"
                    if labels
                    else "Through only" if k == "CARLSRUHE" else "Station only"
                )
            )
            if sorted(s["booked"]) != sorted(p for p in labels if calls[k, p]):
                raise ValueError("Stale platform catalogue at " + k)
            notes = list(
                dict.fromkeys(
                    s["basis"][p]
                    for p in labels
                    if s["basis"][p] not in ["Kea stop match", "Single platform and lamp"]
                )
            )
            if source == "Station only":
                notes = ["V/Line stop has no numbered assignment. All platforms only."]
            st.writerow(
                [
                    s["name"],
                    k,
                    s["parent"],
                    source,
                    names(labels),
                    names([p for p in labels if p in s["booked"]]),
                    calls[k, ""],
                    len(s["leds"]),
                    names(s["shared"]),
                    names(unlit),
                    " / ".join(notes),
                ]
            )
            for p in labels:
                matches = [q for q, v in s["stopCodes"].items() if p == v]
                for stop in matches:
                    i = table[p]
                    ref, chain, addr, bank = ("", "", "", "") if i is None else net["leds"][i][2:6]
                    row = s.get("inventory", {}).get(stop, [p, "", ""])
                    pf.writerow(
                        [
                            s["name"],
                            k,
                            p,
                            stop,
                            source,
                            *row[1:],
                            calls[k, p],
                            " ".join("D" + str(q) for q in s["kea"][p]),
                            "D" + str(ref) if ref else "",
                            chain,
                            addr,
                            bank,
                            (
                                "Display only"
                                if i is None
                                else "Shared" if p in s["shared"] else "Individual"
                            ),
                            s["basis"][p],
                        ]
                    )
