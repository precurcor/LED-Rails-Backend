"""Build a compact rail-only Victoria timetable and align the track geometry.
Python 3.11+. Run with a local DTP ZIP, or without arguments to fetch the current one.
"""

import csv, json, datetime as dt, lzma, io, math, os, sqlite3, sys, tempfile, zipfile, shutil, urllib.request
from pathlib import Path
from collections import defaultdict
from itertools import groupby

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CKAN = "https://opendata.transport.vic.gov.au/api/3/action/package_show?id=gtfs-schedule"


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf8"))


def rows(z, name):
    return csv.DictReader(io.TextIOWrapper(z.open(name + ".txt"), encoding="utf-8-sig", newline=""))


def clock(t):
    h, m, s = map(int, t.split(":"))
    return h * 3600 + m * 60 + s


def day(t):
    return dt.datetime.strptime(t, "%Y%m%d").date()


def datekey(t):
    return int(t.strftime("%Y%m%d"))


def dist(a, b):
    return math.hypot((a[0] - b[0]) * 111200, (a[1] - b[1]) * 88000)


def linecode(r):
    return r.split("vic-0")[-1].split("-")[-1].rstrip(":") if "-R:" not in r else "BUS"


def dates(z):
    out = set()
    for q in rows(z, "calendar"):
        t = day(q["start_date"])
        end = day(q["end_date"])
        bits = [q[x] for x in "monday tuesday wednesday thursday friday saturday sunday".split()]
        while t <= end:
            if bits[t.weekday()] == "1":
                out.add((q["service_id"], datekey(t)))
            t += dt.timedelta(days=1)
    for q in rows(z, "calendar_dates"):
        key = q["service_id"], int(q["date"])
        if q["exception_type"] == "1":
            out.add(key)
        else:
            out.discard(key)
    return out


def routegeo(board, files, shapes):
    # Accumulate plausible adjacent pairs along real rail shapes. Project stops, including
    # skipped stations, so regional expresses can progress through intermediate LEDs.
    stations = board["stations"]
    legs = board["legs"]
    candidates = {}
    links = defaultdict(set)
    points = defaultdict(list)

    def tile(lat, lon):
        return int((lat + 50) * 80), int(lon * 80)

    for key, st in stations.items():
        if not st.get("geo"):
            continue
        u, v = tile(*st["geo"])
        for x in range(u - 1, u + 2):
            for y in range(v - 1, v + 2):
                points[x, y].append((key, st["geo"]))
    for k, leg in legs.items():
        links[leg["a"]].add((leg["b"], k))
    # Shape points may be only at turns. Interpolate on long segments for the nearest search.
    for i, z in files.items():
        seen = set()
        for shape, rr in groupby(rows(z, "shapes"), key=lambda q: q["shape_id"]):
            if shape not in shapes[i]:
                continue
            track = [(float(q["shape_pt_lat"]), float(q["shape_pt_lon"])) for q in rr]
            if len(track) < 2:
                continue
            tag = hash(tuple(track))
            if tag in seen:
                continue
            seen.add(tag)
            near = {}
            data = []
            covered = 0
            for k, pt in enumerate(track):
                prev = track[k - 1] if k else pt
                span = dist(prev, pt)
                steps = max(1, math.ceil(span / 180))
                for step in range(1, steps + 1):
                    p = (
                        pt
                        if step == steps
                        else (
                            prev[0] + (pt[0] - prev[0]) * step / steps,
                            prev[1] + (pt[1] - prev[1]) * step / steps,
                        )
                    )
                    for station, pos in points[tile(*p)]:
                        d = dist(p, pos)
                        if d < min(420, near.get(station, (1e9,))[0]):
                            near[station] = (d, len(data), covered + span * step / steps)
                    data.append(p)
                covered += span
            for a, (ad, ai, ax) in near.items():
                for b, key in links[a]:
                    if b not in near:
                        continue
                    bd, bi, bx = near[b]
                    span = abs(bx - ax)
                    direct = dist(stations[a]["geo"], stations[b]["geo"])
                    if span < max(80, direct * 0.6) or span > direct * 2.8 + 650:
                        continue
                    score = ad + bd + max(0, span - direct) * 0.05
                    if score >= candidates.get(key, (1e9,))[0]:
                        continue
                    pts = data[ai : bi + 1] if ai < bi else data[bi : ai + 1][::-1]
                    candidates[key] = (score, pts)

    # Drop redundant vertices only when a chord remains close to the source centreline.
    def simplify(p):
        if len(p) < 3:
            return p
        a, b = p[0], p[-1]
        y = (b[0] - a[0]) * 111200
        x = (b[1] - a[1]) * 88000
        den = max(1e-6, math.hypot(x, y))
        gap, j = max(
            (abs(x * (v[0] - a[0]) * 111200 - y * (v[1] - a[1]) * 88000) / den, k)
            for k, v in enumerate(p[1:-1], 1)
        )
        if gap < 7:
            return [a, b]
        return simplify(p[: j + 1])[:-1] + simplify(p[j:])

    for key, q in legs.items():
        a = stations[q["a"]].get("geo")
        b = stations[q["b"]].get("geo")
        q["source"] = (
            "GTFS shape" if key in candidates else "straight estimate" if a and b else "unlocated"
        )
        poly = simplify(candidates[key][1]) if key in candidates else [a, b] if a and b else []
        q["geo"] = [[round(x, 6), round(y, 6)] for x, y in poly]
        q["length"] = round(sum(dist(x, y) for x, y in zip(poly, poly[1:])), 1)
    print("Shape-backed sections", len(candidates), "of", len(legs), flush=True)


def build(files, out, source):
    bd = load("board.json")
    sta = bd["stations"]
    families = bd["routes"]
    code = {v["parent"]: k for k, v in sta.items() if v["parent"]}
    db = sqlite3.connect(out / "schedule.db")
    db.executescript("""
 PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA temp_store=MEMORY;
 CREATE TABLE days(s TEXT,d INTEGER,PRIMARY KEY(s,d)) WITHOUT ROWID;
 CREATE TABLE trips(t TEXT PRIMARY KEY,r TEXT,s TEXT,dest TEXT,dir INTEGER,shape TEXT,mode INTEGER) WITHOUT ROWID;
 CREATE TABLE calls(t TEXT,seq INTEGER,st TEXT,stop TEXT,p TEXT,arr INTEGER,dep INTEGER,pick INTEGER,PRIMARY KEY(t,seq)) WITHOUT ROWID;
 """)
    stops = {}
    platforms = {}
    for station in sta.values():
        station["inventory"] = {}
    active = defaultdict(set)
    pfs = defaultdict(set)
    shapes = defaultdict(set)
    served = defaultdict(set)
    for i, z in files.items():
        stops[i] = {r["stop_id"]: r for r in rows(z, "stops")}
        for stop, r in stops[i].items():
            parent = r["parent_station"] or stop
            if parent not in code:
                continue
            st = sta[code[parent]]
            if stop == parent and r["stop_lat"]:
                st["geo"] = [float(r["stop_lat"]), float(r["stop_lon"])]
            p = r.get("platform_code", "").strip()
            if p and p[0].isdigit() and r.get("location_type", "") in ("", "0"):
                if (parent, stop) in platforms and platforms[parent, stop] != p:
                    raise ValueError("Inconsistent platform for " + stop)
                platforms[parent, stop] = p
                st["inventory"][stop] = [p, float(r["stop_lat"]), float(r["stop_lon"])]
        for r in rows(z, "routes"):
            k = linecode(r["route_id"])
            if k in families:
                families[k]["color"] = r["route_color"] or "0072CE"
    for k, t in sta.items():
        if "geo" not in t and t["legacy"]:
            t["geo"] = t["legacy"][0][2:]
        t["stopCodes"] = {}
    for i, z in files.items():
        print("Indexing rail mode", i, flush=True)
        valid = dates(z)
        db.executemany("INSERT INTO days VALUES(?,?)", [(str(i) + ":" + s, d) for s, d in valid])
        trips = {}
        for row in rows(z, "trips"):
            c = linecode(row["route_id"])
            if c not in families:
                continue
            t = row["trip_id"]
            trips[t] = c
            shapes[i].add(row["shape_id"])
            db.execute(
                "INSERT INTO trips VALUES(?,?,?,?,?,?,?)",
                (
                    t,
                    c,
                    str(i) + ":" + row["service_id"],
                    row["trip_headsign"],
                    int(row["direction_id"] or 0),
                    row["shape_id"],
                    i,
                ),
            )

        def calls():
            for q in rows(z, "stop_times"):
                tid = q["trip_id"]
                route = trips.get(tid)
                if not route:
                    continue
                stop = q["stop_id"]
                r = stops[i][stop]
                parent = r["parent_station"] or stop
                k = code.get(parent)
                if not k:
                    continue
                p = platforms.get((parent, stop), "")
                sta[k]["stopCodes"][stop] = p
                pfs[k].add(p)
                served[k].add(route)
                active[route].add(k)
                dep = q["departure_time"] or q["arrival_time"]
                if not dep:
                    continue
                yield tid, int(q["stop_sequence"]), k, stop, p, clock(
                    q["arrival_time"] or dep
                ), clock(dep), int(q["pickup_type"] != "1")

        db.executemany("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?)", calls())
    db.executescript("CREATE INDEX board ON calls(st,dep); CREATE INDEX service ON days(d,s);")
    first, last = db.execute("select min(d),max(d) from days").fetchone()
    bd["calendar"] = [first, last]
    bd["source"] = source
    bd["totals"] = {
        k: db.execute("SELECT count(*) FROM " + k).fetchone()[0] for k in ["trips", "calls"]
    }
    db.commit()
    db.close()
    for k, t in sta.items():
        t["served"] = sorted(served[k])
        t["booked"] = sorted(pfs[k] - {""})
        # Stop inventory includes platforms with no passenger call in this feed.
        # Retain each real stop ID, including those available only via a reassignment.
        for stop, (p, lat, lon) in t["inventory"].items():
            t["stopCodes"][stop] = p
        t["platforms"] = sorted(
            set(t["stopCodes"].values()) - {""},
            key=lambda x: (int("".join(a for a in x if a.isdigit())), x),
        )
        # Unnumbered stop records stay unnumbered. No assumptions about regional platforms.
        if not t["stopCodes"] and k in ("RCE", "SGS"):
            t["platforms"] = sorted({a[1] for a in t["legacy"]})
            t["stopCodes"] = {a[0]: a[1] for a in t["legacy"]}
        # The platform resolver checks every source ID against the current station.
        t["stopLeds"] = {}
        t["estimate"] = {}
        t.pop("legacy", None)
    for k, line in families.items():
        line["color"] = line.get("color", "95979A")
        missing = active[k] - set(line["stations"])
        if missing:
            print("Additional calls", k, sorted(missing))
        line["select"] = [s for s in line["stations"] if s in active[k] or k == "RCE"] + sorted(
            missing
        )
        if not line["select"]:
            line["select"] = line["stations"][:]
    routegeo(bd, files, shapes)
    (out / "network.json").write_text(
        json.dumps(bd, separators=(",", ":"), ensure_ascii=False), encoding="utf8"
    )
    print("Schedule", bd["calendar"], bd["totals"], flush=True)
    with (out / "schedule.db").open("rb") as f, lzma.open(
        out / "schedule.db.xz", "wb", preset=4
    ) as target:
        shutil.copyfileobj(f, target)


def refresh(args):
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        out = Path(tmp)
        if len(args) == 2:
            files = {i: zipfile.ZipFile(path) for i, path in enumerate(args, 1)}
        else:
            if args:
                path = Path(args[0])
            else:
                with urllib.request.urlopen(CKAN, timeout=40) as req:
                    info = json.load(req)["result"]
                url = next(
                    r["url"] for r in info["resources"] if r["url"].lower().endswith("/gtfs.zip")
                )
                if not url.startswith("https://opendata.transport.vic.gov.au/"):
                    raise ValueError("Unexpected source")
                path = out / "gtfs.zip"
                print("Downloading Transport Victoria schedule…", flush=True)
                with urllib.request.urlopen(url, timeout=180) as r, path.open("wb") as f:
                    shutil.copyfileobj(r, f)
            with zipfile.ZipFile(path) as z:
                files = {
                    i: zipfile.ZipFile(io.BytesIO(z.read(str(i) + "/google_transit.zip")))
                    for i in (1, 2)
                }
        try:
            build(
                files,
                out,
                "Department of Transport and Planning, Victoria / GTFS Schedule (rail modes 1 and 2)",
            )
        finally:
            for z in files.values():
                z.close()
        for name in ["network.json", "schedule.db.xz"]:
            os.replace(out / name, DATA / name)
    print("Restart the server and run prepare.py to refresh the viewer and firmware catalogue.")


if __name__ == "__main__":
    refresh(sys.argv[1:])
