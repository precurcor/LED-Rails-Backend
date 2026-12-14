"""Generate a single-file viewer and compact ESP32 navigation data from one source."""

from network import catalogue, load
from refresh import ROOT
import json, base64


def qt(s):
    return json.dumps(str(s), ensure_ascii=True)


def header(net):
    out = [
        "#pragma once",
        "#include <stdint.h>",
        "namespace maps {",
        "constexpr const char* version=" + qt(net["catalog"]) + ";",
        "struct Stop {const char *code,*name;const uint16_t *indices;uint8_t n;const char*const* platforms;uint8_t np;const uint16_t* pfLed;uint32_t booked;};",
        "struct Route {const char *code,*name;const uint16_t *stops;uint8_t n;const uint16_t *paint;uint16_t count;uint8_t r,g,b; const uint16_t *walk; uint16_t nw;};",
    ]

    def arr(k, a, ty="uint16_t"):
        out.append("constexpr " + ty + " " + k + "[]={" + ",".join(map(str, a)) + "};")

    stations = list(net["stations"])
    ss = []
    rr = []
    for i, (key, s) in enumerate(net["stations"].items()):
        arr("leds%d" % i, s["leds"])
        arr("pf%d" % i, [qt(p) for p in ["", *s["platforms"]]], "const char*")
        if len(s["platforms"]) > 31:
            raise ValueError("Platform bit mask too small")
        bits = sum(1 << pos for pos, p in enumerate(s["platforms"], 1) if p in s["booked"])
        arr(
            "mapped%d" % i,
            [65535]
            + [
                s["platformLED"][k] if s["platformLED"][k] is not None else 65535
                for k in s["platforms"]
            ],
        )
        ss.append(
            "{%s,%s,leds%d,%d,pf%d,%d,mapped%d,%du}"
            % (qt(key), qt(s["name"]), i, len(s["leds"]), i, len(s["platforms"]) + 1, i, bits)
        )
    arr("stops", ss, "Stop")
    for i, key in enumerate(net["order"]):
        q = net["dial"][key]
        keys = q["select"]
        arr("stations%d" % i, [stations.index(k) for k in keys])
        arr("paint%d" % i, q["paint"])
        arr("walk%d" % i, q["walk"])
        rr.append(
            "{%s,%s,stations%d,%d,paint%d,%d,%d,%d,%d,walk%d,%d}"
            % (
                qt(key),
                qt(q["name"]),
                i,
                len(keys),
                i,
                len(q["paint"]),
                *q["rgb"],
                i,
                len(q["walk"]),
            )
        )
    arr("routes", rr, "Route")
    out += ["constexpr uint8_t routeCount=sizeof(routes)/sizeof(routes[0]);", "}"]
    return "\n".join(out) + "\n"


def snapshot(net):
    from network import Network
    from rail import Engine, MEL, service_dates
    import sqlite3, datetime as dt

    first = dt.datetime.strptime(str(net["calendar"][0]), "%Y%m%d").replace(
        hour=8, minute=30, tzinfo=MEL
    )
    at = first + dt.timedelta(days=(-first.weekday()) % 7)
    if int(at.strftime("%Y%m%d")) > net["calendar"][1]:
        at = first
    engine = Engine(Network(net, read_edits()))
    db = sqlite3.connect(engine.db)
    out = {}
    for day, origin, sec in service_dates(at):
        if sec < -28800 or sec > 115200:
            continue
        q = """SELECT c.st,c.p,c.dep,t.dest,(SELECT st FROM calls b WHERE b.t=c.t AND b.seq>c.seq ORDER BY seq LIMIT 1)
        FROM days d JOIN trips t ON d.s=t.s JOIN calls c ON c.t=t.t
        WHERE d.d=? AND c.pick AND c.dep BETWEEN ? AND ? ORDER BY c.dep"""
        for k, p, dep, dest, nxt in db.execute(q, (day, sec, sec + 28800)):
            if not nxt:
                continue
            row = dict(
                time=dt.datetime.fromtimestamp(origin + dep, MEL).strftime("%H:%M"),
                minutes=round((dep - sec) / 60),
                dest=dest,
                via=net["stations"][nxt]["name"],
                platform=p,
            )
            for platform in dict.fromkeys([p, ""]):
                a = out.setdefault(k, {}).setdefault(platform, [])
                if len(a) < 3:
                    a.append(row)
    overview = engine.trains(db, at, {})
    from tools.replay import day_pack

    timetable = day_pack(engine, db, at)
    from tools.patterns import build

    rides = build(engine)
    from tools.index_runs import build as build_runs

    numbered = build_runs(engine.graph.net)
    db.close()
    return dict(
        date=at.strftime("%d %b %Y"),
        day=timetable,
        clock=at.strftime("%H:%M"),
        departures=out,
        pages=overview["pages"],
        visibility=overview["visibility"],
        rides=rides,
        numbered=numbered,
        count=len(overview["trains"]),
    )


def index_files(net):
    """Human-readable traceability from feed IDs to physical lighting positions."""
    import csv

    table = net["leds"]
    tag = lambda i: "D" + str(table[i][2])
    where = [set() for i in table]
    stations = net["stations"]
    with (ROOT / "data/platform-review.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "Station",
                "Code",
                "Feed stop",
                "Platform",
                "Mapping basis",
                "Base LED",
                "Candidate LEDs",
                "Rail services in snapshot",
            ]
        )
        for k, s in sorted(stations.items(), key=lambda item: item[1]["name"].lower()):
            for i in s["leds"]:
                where[i].add(s["name"])
            for stop in sorted(s["stopCodes"]) or [""]:
                if not stop:
                    label = "Through only"
                elif stop in s["stopLeds"]:
                    label = "Kea ID match"
                elif len(s["leds"]) == 1:
                    label = "Single LED"
                elif stop in s["estimate"]:
                    label = "Order estimate"
                else:
                    label = "Direction fallback"
                i = s["stopLeds"].get(stop, s["estimate"].get(stop))
                if platform := s["stopCodes"].get(stop):
                    i = s["platformLED"][platform]
                    label = s["basis"][platform] + (" (shared)" if platform in s["shared"] else "")
                if i is None and len(s["leds"]) == 1:
                    i = s["leds"][0]
                w.writerow(
                    [
                        s["name"],
                        k,
                        stop,
                        s["stopCodes"].get(stop, ""),
                        label,
                        tag(i) if i is not None else "",
                        " ".join(map(tag, s["leds"])),
                        " ".join(s["served"]),
                    ]
                )
    for leg in net["legs"].values():
        label = stations[leg["a"]]["name"] + " to " + stations[leg["b"]]["name"]
        for walk in leg["walks"]:
            for t, i in zip(walk["t"], walk["ids"]):
                where[i].add(label + " (" + str(round(100 * t, 2)) + "%)")
    with (ROOT / "data/LED-addresses.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "Ref",
                "Chain",
                "Index from 0",
                "Flat address",
                "Power bank",
                "X mm",
                "Y mm",
                "Rotation deg",
                "Lane",
                "Board role",
            ]
        )
        for i, (x, y, block, ch, j, bank, lane, rot) in enumerate(table):
            if i in net["benchOnly"]:
                where[i].add("Diagnostic only - unused or one-sided port")
            if not where[i]:
                raise ValueError("LED with no physical role")
            w.writerow([tag(i), ch, j, i, bank, x, y, rot, lane, " / ".join(sorted(where[i]))])


def read_edits():
    f = ROOT / "overrides.json"
    return json.loads(f.read_text("utf-8-sig")) if f.exists() else None


def main():
    from tools.tracks import compile_tracks

    tracks = compile_tracks()
    (ROOT / "data/tracks.json").write_text(json.dumps(tracks, separators=(",", ":")), "utf8")
    net = catalogue(load("network.json"), read_edits())
    # Identify reversals at joins on the original schematic from the node axis.
    from tools.tracks import graph
    import math

    _, nodes, edges, _, _, _, _ = graph()

    def side(a, b):
        v = nodes[a]
        p = nodes[b]
        r = math.radians(v["angle"])
        return 1 if (p["x"] - v["x"]) * math.cos(r) + (p["y"] - v["y"]) * math.sin(r) > 0 else -1

    net["railSides"] = [[side(e["a"], e["b"]), side(e["b"], e["a"])] for e in edges]
    index_files(net)
    from tools.platform_audit import report

    report(net)
    (ROOT / "firmware/include/Catalog.h").write_text(header(net), encoding="utf8")
    font = (ROOT / "web/font.json").read_text("utf8")
    glyphs = json.loads(font)
    array = [v for code in range(32, 96) for v in bytes.fromhex(glyphs.get(chr(code), glyphs["?"]))]
    (ROOT / "firmware/include/Glyphs.h").write_text(
        "#pragma once\nconstexpr unsigned char glyphs[]={" + ",".join(map(str, array)) + "};\n",
        encoding="utf8",
    )
    template = ROOT / "web/studio.html"
    if template.exists():
        svg = (ROOT / "web/Front-print.svg").read_bytes()
        page = (
            template.read_text(encoding="utf8")
            .replace("%%NETWORK%%", json.dumps(net, separators=(",", ":")).replace("</", "<\\/"))
            .replace("%%FONT%%", font)
            .replace("%%ART%%", base64.b64encode(svg).decode())
        )
        js = "\n".join(
            (ROOT / "web" / f).read_text("utf8")
            for f in ("studio.js", "live.js", "day.js", "paths.js", "explorer.js", "editor.js")
        )
        page = (
            page.replace(
                "%%DEMO%%", json.dumps(snapshot(net), separators=(",", ":")).replace("</", "<\\/")
            )
            .replace("%%CSS%%", (ROOT / "web/studio.css").read_text("utf8"))
            .replace("%%JS%%", js)
        )
        (ROOT / "Victorian-Tracker-Studio.html").write_text(page, encoding="utf8")
    print("Built catalogue", net["catalog"], len(net["leds"]), "LEDs")


if __name__ == "__main__":
    main()
