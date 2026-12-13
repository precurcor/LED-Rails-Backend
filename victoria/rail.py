"""Static schedule + per-mode real-time snapshots. All times on the wire are Melbourne local."""

from zoneinfo import ZoneInfo
import datetime as dt, lzma, time, hashlib, threading, shutil, sqlite3, os, tempfile
from refresh import DATA, ROOT, datekey, linecode
from network import budget

MEL = ZoneInfo("Australia/Melbourne")
from feeds_v2 import BASE, KINDS, MODES, STALE, Feeds, alert_payload


def decode(raw, kind, now):
    from google.transit import gtfs_realtime_pb2 as rt

    msg = rt.FeedMessage.FromString(raw)
    if not msg.IsInitialized() or msg.header.incrementality != 0:
        raise ValueError("Expected a full snapshot")
    stamp = msg.header.timestamp
    if not -30 <= now - stamp <= STALE:
        raise ValueError("Feed timestamp outside freshness window")
    if kind == KINDS[2]:
        return stamp, alert_payload(msg, now)
    values = {}
    for e in msg.entity:
        if e.is_deleted:
            continue
        if kind == KINDS[0] and e.HasField("vehicle"):
            v = e.vehicle
            if not v.HasField("position") or not -30 <= now - (v.timestamp or stamp) <= STALE:
                continue
            p = v.position
            t = v.trip
            if t.schedule_relationship in (3, 7):
                continue
            values[t.trip_id or e.id] = dict(
                trip=t.trip_id,
                line=linecode(t.route_id),
                date=t.start_date,
                lat=p.latitude,
                lon=p.longitude,
                bearing=p.bearing if p.HasField("bearing") else None,
                stop=v.stop_id,
                stopped=v.current_status == 1,
                rev=bool(t.direction_id),
                seq=v.current_stop_sequence,
                stamp=v.timestamp or stamp,
            )
        elif kind == KINDS[1] and e.HasField("trip_update"):
            u = e.trip_update
            t = u.trip
            if not t.trip_id:
                continue
            info = dict(
                canceled=t.schedule_relationship in (3, 7),
                delay=u.delay if u.HasField("delay") else None,
                events=[],
            )
            for s in u.stop_time_update:
                event = s.departure if s.HasField("departure") else s.arrival
                props = getattr(s, "stop_time_properties", None)
                info["events"].append(
                    dict(
                        seq=s.stop_sequence,
                        stop=s.stop_id,
                        skip=s.schedule_relationship == 1,
                        reset=s.schedule_relationship == 2,
                        assigned=getattr(props, "assigned_stop_id", ""),
                        time=event.time,
                        delay=event.delay if event.HasField("delay") else None,
                    )
                )
            values[(t.trip_id, t.start_date)] = info
    return stamp, values


def database():
    src = DATA / "schedule.db.xz"
    root = ROOT / ".cache"
    root.mkdir(exist_ok=True)
    with src.open("rb") as f:
        tag = hashlib.file_digest(f, "sha256").hexdigest()[:16]
    file = root / (tag + ".sqlite")
    if not file.exists():
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as out, lzma.open(src, "rb") as z:
            shutil.copyfileobj(z, out)
        db = sqlite3.connect(out.name)
        db.executescript("""
        CREATE INDEX byservice ON trips(s);
        CREATE TABLE runs AS SELECT t,min(arr) lo,max(dep) hi FROM calls GROUP BY t;
        CREATE UNIQUE INDEX byrun ON runs(t);
        ANALYZE;
        """)
        db.close()
        os.replace(out.name, file)
    return file


def service_dates(at):
    d = at.date()
    for shift in (-1, 0, 1):
        day = d + dt.timedelta(days=shift)
        # Times > 24 h belong to the previous service day. GTFS defines midnight
        # relative to noon minus 12 physical hours, including on DST transition days.
        origin = dt.datetime.combine(day, dt.time(12), tzinfo=MEL).timestamp() - 43200
        yield datekey(day), int(origin), int(at.timestamp() - origin)


def update_for(updates, t, day):
    return updates.get((t, str(day)), updates.get((t, "")))


def event_for(update, seq, stop, base):
    if not update:
        return base, False, ""
    if update["canceled"]:
        return None, True, ""
    delay = update["delay"]
    assigned = ""
    for e in update["events"]:
        match = e["seq"] == seq if e["seq"] else e["stop"] == stop
        if match:
            if e["skip"]:
                return None, True, ""
            assigned = e["assigned"] or (e["stop"] if e["seq"] and e["stop"] != stop else "")
            if e["reset"]:
                return base, False, assigned
            if e["time"]:
                return e["time"], True, assigned
            if e["delay"] is not None:
                delay = e["delay"]
            break
        if 0 < e["seq"] < seq and not e["skip"]:
            if e["reset"]:
                delay = None
            elif e["delay"] is not None:
                delay = e["delay"]
    return base + (delay or 0), delay is not None, assigned


class Engine:
    def __init__(self, network, feeds=None):
        self.graph = network
        self.feeds = feeds or Feeds()
        self.db = database()
        self.mutex = threading.Lock()
        self.last = None
        self.train_cache = None

    def departures(self, con, station, platform, at, feeds):
        now = int(at.timestamp())
        out = []
        codes = self.graph.st[station]["stopCodes"]
        for d, origin, sec in service_dates(at):
            if sec < -28800 or sec > 115200:
                continue
            query = """SELECT c.t,c.seq,c.stop,c.p,c.dep,r.dest,r.mode,r.r,
             (SELECT st FROM calls b WHERE b.t=c.t AND b.seq>c.seq ORDER BY seq LIMIT 1)
             FROM calls c JOIN trips r ON r.t=c.t JOIN days a ON a.s=r.s AND a.d=?
             WHERE c.st=? AND c.dep BETWEEN ? AND ? AND c.pick=1"""
            for t, seq, stop, p, dep, dest, mode, line, nxt in con.execute(
                query, (d, station, sec - 7200, sec + 28800)
            ):
                if not nxt:
                    continue
                up = feeds.get((mode, KINDS[1]), (0, {}))[1]
                change = update_for(up, t, d)
                when, live, assigned = event_for(change, seq, stop, origin + dep)
                if when is None or when < now - 20 or when > now + 28800:
                    continue
                if assigned and assigned != stop:
                    if assigned in self.graph.stop and self.graph.stop[assigned] != station:
                        continue
                    p = codes.get(assigned, "")
                if platform and p != platform:
                    continue
                if change and any(e["skip"] for e in change["events"]):
                    nxt = next(
                        (
                            k
                            for n, k, s in con.execute(
                                "SELECT seq,st,stop FROM calls WHERE t=? AND seq>? ORDER BY seq",
                                (t, seq),
                            )
                            if event_for(change, n, s, 0)[0] is not None
                        ),
                        "",
                    )
                    if not nxt:
                        continue
                out.append(
                    dict(
                        dest=dest or self.graph.routes[line]["name"],
                        time=dt.datetime.fromtimestamp(when, MEL).strftime("%H:%M"),
                        minutes=max(0, (when - now + 30) // 60),
                        platform=p,
                        live=live,
                        line=line,
                        via=self.graph.st[nxt]["name"],
                        when=when,
                    )
                )
        return sorted(out, key=lambda q: q["when"])[:3]

    def trains(self, con, at, feeds):
        key = (int(at.timestamp()) // 10, tuple(sorted((k, v[0]) for k, v in feeds.items())))
        with self.mutex:
            if self.last == key:
                return self.train_cache
            items = []
            sources = {}
            drops = 0
            for mode, tag in MODES.items():
                positions = feeds.get((mode, KINDS[0]))
                updates = feeds.get((mode, KINDS[1]), (0, {}))[1]
                if positions is not None and any(
                    -30 <= at.timestamp() - p["stamp"] <= STALE for p in positions[1].values()
                ):
                    sources[tag] = "GPS"
                    for v in positions[1].values():
                        if at.timestamp() - v["stamp"] > STALE:
                            continue
                        trip = v["trip"]
                        route = v["line"]
                        expected = set()
                        guided = {}
                        dwell = None
                        t = con.execute(
                            "SELECT r,dir FROM trips WHERE t=? AND mode=?", (trip, mode)
                        ).fetchone()
                        rev = v["rev"]
                        if t:
                            route, dr = t
                            rev = bool(dr)
                            if v["seq"] or v["stop"]:
                                calls = list(
                                    con.execute(
                                        "SELECT st,stop,seq FROM calls WHERE t=? ORDER BY seq",
                                        (trip,),
                                    )
                                )
                                j = next((i for i, c in enumerate(calls) if c[2] == v["seq"]), None)
                                if j is None and v["stop"]:
                                    j = next(
                                        (i for i, c in enumerate(calls) if c[1] == v["stop"]), None
                                    )
                                if j is not None:
                                    plan = self.graph.itinerary(
                                        route, tuple((a, b) for a, b, _ in calls)
                                    )
                                    if plan:
                                        if j:
                                            guided = {
                                                k: (idx, back) for (k, back), idx in plan[0][j - 1]
                                            }
                                            expected = set(guided)
                                        if v["stopped"] and (
                                            not v["stop"] or v["stop"] == calls[j][1]
                                        ):
                                            from refresh import dist

                                            if (
                                                dist(
                                                    self.graph.st[calls[j][0]]["geo"],
                                                    (v["lat"], v["lon"]),
                                                )
                                                <= 350
                                            ):
                                                dwell = plan[1][j]
                        u = update_for(updates, trip, v["date"] or datekey(at))
                        if u and u["canceled"]:
                            continue
                        i = (
                            dwell
                            if dwell is not None
                            else self.graph.locate(
                                route,
                                v["lat"],
                                v["lon"],
                                rev,
                                v["bearing"],
                                v["stop"],
                                v["stopped"],
                                expected,
                                guided,
                            )
                        )
                        if i is None or route not in self.graph.routes:
                            drops += 1
                        else:
                            items.append([i, route, "GPS"])
                    continue
                sources[tag] = "SCHEDULE"
                for d, origin, sec in service_dates(at):
                    if not 0 <= sec < 115200:
                        continue
                    active = """SELECT r.t,r.r,r.dir FROM days a JOIN trips r ON a.s=r.s JOIN runs v ON v.t=r.t
                          WHERE a.d=? AND r.mode=? AND v.lo<=? AND v.hi>=?"""
                    for t, line, rev in con.execute(active, (d, mode, sec, sec)):
                        u = update_for(updates, t, d)
                        if u and u["canceled"]:
                            continue
                        calls = []
                        for seq, st, stop, arr, dep in con.execute(
                            "SELECT seq,st,stop,arr,dep FROM calls WHERE t=? ORDER BY seq", (t,)
                        ):
                            if u:
                                when, live, assigned = event_for(u, seq, stop, dep + origin)
                                if when is None:
                                    continue
                                if self.graph.stop.get(assigned) == st:
                                    stop = assigned
                                arr += when - origin - dep
                                dep = when - origin
                            calls.append((st, stop, arr, dep))
                        index = None
                        plan = self.graph.itinerary(line, tuple((a, b) for a, b, _, _ in calls))
                        for j, (st, stop, arr, dep) in enumerate(calls):
                            if sec > dep:
                                continue
                            if sec >= arr:
                                index = plan[1][j] if plan else self.graph.station(st, stop, rev)
                            elif j:
                                a, s, _, start = calls[j - 1]
                                ratio = (sec - start) / max(arr - start, 1)
                                index = (
                                    self.graph.interpolate(plan[0][j - 1], ratio)
                                    if plan
                                    else self.graph.between(line, a, st, ratio, s, stop)
                                )
                            break
                        if index is not None:
                            items.append([index, line, "SCHEDULE"])
                        else:
                            drops += 1
            # Fixed LED order avoids frame-to-frame flicker under heavy load. Prefer observed vehicles.
            items.sort(key=lambda a: (a[0], a[2] == "GPS"))
            remaining = {i: self.graph.routes[line]["rgb"] for i, line, _ in items}
            pages = []
            while remaining:
                page = budget(self.graph.net["leds"], remaining.items())
                pages.append(page)
                for i, c in page:
                    del remaining[i]
            self.last = key
            self.train_cache = dict(
                trains=items, pages=pages or [[]], sources=sources, rejected=drops
            )
            return self.train_cache

    def state(self, line, station, platform="", at=None, *, quarter=None):
        if (
            line not in self.graph.routes
            or station
            not in set(
                self.graph.routes[line]["select"]
                + self.graph.net["dial"].get(line, {}).get("select", [])
            )
            or (platform and platform not in self.graph.st[station]["platforms"])
        ):
            raise ValueError("Choose a listed line, station and platform")
        at = (at or dt.datetime.now(MEL)).astimezone(MEL)
        if quarter is not None:
            if type(quarter) is not int or not 0 <= quarter < 96:
                raise ValueError("Quarter must be 0 through 95")
            at = at.replace(
                hour=quarter // 4, minute=(quarter % 4) * 15, second=0, microsecond=0, fold=0
            )
            feeds = {}
        else:
            feeds = self.feeds.snapshot(at.timestamp())
        net = self.graph.net
        con = sqlite3.connect(self.db)
        try:
            departures = self.departures(con, station, platform, at, feeds)
            mapdata = self.trains(con, at, feeds)
        finally:
            con.close()
        valid = net["calendar"][0] <= datekey(at) <= net["calendar"][1]
        return dict(
            catalog=net["catalog"],
            line=line,
            station=station,
            platform=platform,
            clock=at.strftime("%H:%M"),
            quarter=quarter,
            day=at.strftime("%d %b %Y"),
            timestamp=int(at.timestamp()),
            departures=departures,
            alerts=[
                a["title"]
                for a in feeds.get((2, KINDS[2]), (0, {}))[1].values()
                if (not a["stops"] and not a["lines"])
                or set(a["stops"]) & set(self.graph.st[station]["stopCodes"])
                or any(
                    linecode(r) in set(self.graph.st[station]["served"] + [line])
                    for r in a["lines"]
                )
            ][:3],
            calendar=valid,
            **mapdata,
        )
