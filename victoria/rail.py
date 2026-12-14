"""Static schedule + per-mode real-time snapshots. All times on the wire are Melbourne local."""

from zoneinfo import ZoneInfo
import datetime as dt, lzma, hashlib, threading, shutil, sqlite3, os, tempfile
from refresh import DATA, ROOT, datekey, linecode
from live import adjusted_calls, progress, locate, restrict_motion, mileage

MEL = ZoneInfo("Australia/Melbourne")
from feeds_v2 import BASE, KINDS, MODES, STALE, BRIDGE_SECONDS, Feeds, alert_payload, freshness


def decode(raw, kind, now):
    from google.transit import gtfs_realtime_pb2 as rt

    msg = rt.FeedMessage.FromString(raw)
    if not msg.IsInitialized() or msg.header.incrementality != 0:
        raise ValueError("Expected a full snapshot")
    stamp = msg.header.timestamp
    if not -30 <= now - stamp <= freshness(kind):
        raise ValueError("Feed timestamp outside freshness window")
    if kind == KINDS[2]:
        return stamp, alert_payload(msg, now)
    values = {}
    for e in msg.entity:
        if e.is_deleted:
            continue
        if kind == KINDS[0] and e.HasField("vehicle"):
            v = e.vehicle
            if not -30 <= now - (v.timestamp or stamp) <= STALE:
                continue
            p = v.position
            t = v.trip
            identity = (t.trip_id or e.id, t.start_date)
            if identity in values and values[identity]["stamp"] >= (v.timestamp or stamp):
                continue
            if t.trip_id and t.schedule_relationship in (3, 7):
                values[identity] = dict(trip=t.trip_id, date=t.start_date,
                                        stamp=v.timestamp or stamp, canceled=True)
                continue
            if not v.HasField("position"):
                continue
            values[identity] = dict(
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
            observed = u.timestamp or stamp
            if not t.trip_id or not -30 <= now - observed <= STALE:
                continue
            identity = (t.trip_id, t.start_date)
            if identity in values and values[identity]["stamp"] > observed:
                continue
            info = dict(
                canceled=t.schedule_relationship in (3, 7),
                stamp=observed,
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
                        arrival=s.arrival.time,
                        arrival_delay=s.arrival.delay if s.arrival.HasField("delay") else None,
                        departure=s.departure.time,
                        departure_delay=s.departure.delay if s.departure.HasField("delay") else None,
                        time=event.time,
                        delay=event.delay if event.HasField("delay") else None,
                    )
                )
            values[identity] = info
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
    """Single-event compatibility API. Route-aware predictions use adjusted_calls."""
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



CALLS = "SELECT seq,st,stop,arr,dep FROM calls WHERE t=? ORDER BY seq"
DEPARTURES = """
    SELECT c.t,c.seq,c.stop,c.p,c.dep,r.dest,r.mode,r.r,
      (SELECT st FROM calls b WHERE b.t=c.t AND b.seq>c.seq ORDER BY seq LIMIT 1)
    FROM calls c JOIN trips r ON r.t=c.t JOIN days a ON a.s=r.s AND a.d=?
    WHERE c.pick=1 AND c.st=?"""


def count_rejection(stats, reason):
    stats["rejected"] += 1
    stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1


def batches(day, sec, *snapshots):
    extra = sorted({
        trip for snapshot in snapshots
        for trip, date in snapshot if date == str(day) or not date and -3600 <= sec < 115200
    })
    # Bound SQL parameter counts even on a fully populated feed. This also
    # handles an absolute stop-time prediction with no trip-level delay.
    for i in range(0, len(extra), 400):
        batch = extra[i:i+400]
        yield batch, ",".join("?" for _ in batch)


def departure_rows(con, day, station, sec, feeds):
    params = day, station, sec - 7200, sec + 28800
    if -28800 <= sec <= 115200:
        yield from con.execute(DEPARTURES + " AND c.dep BETWEEN ? AND ?", params)
    changes = [records for (_, kind), (_, records) in feeds.items() if kind == KINDS[1]]
    for batch, placeholders in batches(day, sec, *changes):
        yield from con.execute(DEPARTURES + f"""
            AND c.dep NOT BETWEEN ? AND ? AND c.t IN ({placeholders})""", (*params, *batch))


def candidates(con, day, mode, sec, updates, positions):
    """Include affected services outside booked runs, with the same calendar gate."""
    if 0 <= sec < 115200:
        yield from con.execute("""
            SELECT r.t,r.r,r.dir FROM days a JOIN trips r ON a.s=r.s JOIN runs v ON v.t=r.t
            WHERE a.d=? AND r.mode=? AND v.lo<=? AND v.hi>=?""", (day, mode, sec, sec))
    for batch, placeholders in batches(day, sec, updates, positions):
        yield from con.execute(f"""
            SELECT r.t,r.r,r.dir FROM trips r JOIN days a ON a.s=r.s JOIN runs v ON v.t=r.t
            WHERE a.d=? AND r.mode=? AND (v.lo>? OR v.hi<?) AND r.t IN ({placeholders})""",
            (day, mode, sec, sec, *batch))


class Engine:
    def __init__(self, network, feeds=None, *, cache_seconds=1, connected=False):
        from presentation import Continuity
        self.stability=Continuity() if connected else None
        self.cache_seconds = cache_seconds
        self.graph = network
        self.feeds = feeds or Feeds()
        self.db = database()
        self.mutex = threading.Lock()
        self.last = None
        self.train_cache = None
        self.history = {}
        self.fixes = {}
        self.channels = {}

    def departures(self, con, station, platform, at, feeds):
        now = int(at.timestamp())
        out = []
        codes = self.graph.st[station]["stopCodes"]
        for d, origin, sec in service_dates(at):
            for t, seq, stop, p, dep, dest, mode, line, nxt in departure_rows(con, d, station, sec, feeds):
                if not nxt:
                    continue
                up = feeds.get((mode, KINDS[1]), (0, {}))[1]
                change = update_for(up, t, d)
                vehicle = update_for(feeds.get((mode, KINDS[0]), (0, {}))[1], t, d)
                if vehicle and vehicle.get("canceled"):
                    continue
                when, live = origin + dep, False
                if change:
                    calls = adjusted_calls(con.execute(CALLS, (t,)), change, origin, self.graph)
                    index = next((i for i, c in enumerate(calls[:-1]) if c[4] == seq), None)
                    if index is None:
                        continue
                    _, assigned, _, departure, _, live = calls[index]
                    when = origin + departure
                    nxt = calls[index + 1][0]
                    if assigned != stop:
                        p = codes.get(assigned, "")
                if when < now - 20 or when > now + 28800 or platform and p != platform:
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

    def trains(self, con, at, feeds, *, revision=None):
        now = int(at.timestamp())
        if revision is None:
            revision = self.feeds.revision
        key = (revision, now // self.cache_seconds,
               tuple(sorted((pair, stamp, len(rows)) for pair, (stamp, rows) in feeds.items())))
        with self.mutex:
            # Preserve continuity independently for concurrent feed views.
            channel=revision[1] if isinstance(revision,tuple) else "combined"
            history,fixes,continuity=self.history,self.fixes,self.stability
            if channel!="combined":
                from presentation import Continuity
                history,fixes,continuity=self.channels.get(channel,({}, {}, Continuity() if self.stability else None))
            if self.last == key:
                return self.train_cache
            items, trace = [], []
            sources, matching, next_history, next_fixes = {}, {}, {}, {}
            for mode, tag in MODES.items():
                observed = feeds.get((mode, KINDS[0]), (0, {}))[1]
                updates = feeds.get((mode, KINDS[1]), (0, {}))[1]
                connected = (mode, KINDS[0]) in feeds or (mode, KINDS[1]) in feeds
                positions = {(v["trip"], v["date"]): v for v in observed.values() if v["trip"]}
                matched, rejected = set(), {}
                stats = matching[tag] = dict(
                    received=sum(not v.get("held") for v in observed.values()),
                    updates=sum(not v.get("held") for v in updates.values()),
                    gps=0, adjusted=0, schedule=0, rejected=0,
                    held=0, heldGPS=0, canceled=0, limited=0, reasons={},
                )
                # Each trip always gets its own source decision. A valid Metro fix
                # cannot switch off the rest of Metro or steal a nearby train.
                for d, origin, sec in service_dates(at):
                    for t, line, rev in candidates(con, d, mode, sec, updates, positions):
                        u = update_for(updates, t, d)
                        identity = (t, str(d)) if (t, str(d)) in positions else (t, "")
                        vehicle = positions.get(identity)
                        if (u and u["canceled"]) or (vehicle and vehicle.get("canceled")):
                            stats["canceled"] += 1
                            if vehicle:
                                rejected[identity] = "canceled"
                            continue
                        calls = adjusted_calls(con.execute(CALLS, (t,)), u, origin, self.graph)
                        expected = progress(calls, sec)
                        if not calls or (not expected and not vehicle):
                            continue
                        path = tuple((c[0], c[1]) for c in calls)
                        plan = self.graph.itinerary(line, path)
                        lengths = mileage(self.graph, plan) if plan and connected else None
                        history_key = revision, mode, d, t, path
                        fix = None
                        held_fix = False
                        fix_stamp = None
                        if vehicle and identity not in matched:
                            predicted = bool(expected and calls[expected[0]][5])
                            fix, reason = locate(self.graph, line, calls, plan, lengths,
                                                 vehicle, origin, predicted)
                            # A fresh prediction supersedes an old fix carried over
                            # from a missing poll. Avoid pinning a moving train.
                            if (not reason and predicted
                                    and not u.get("held") and
                                    (vehicle.get("held") or now - vehicle["stamp"] > BRIDGE_SECONDS)):
                                fix, reason = None, "olderThanPrediction"
                            if reason:
                                rejected[identity] = reason
                                # A corrupt replacement is different from an absent
                                # entity. Prefer predictions, then a short hold on
                                # the same itinerary before reverting to booked times.
                                prior = fixes.get(history_key)
                                if (prior and not predicted
                                        and 0 <= now - prior[0] <= BRIDGE_SECONDS):
                                    fix_stamp, fix = prior
                                    held_fix = True
                            else:
                                matched.add(identity)
                                fix_stamp = vehicle["stamp"]
                                held_fix = bool(vehicle.get("held"))
                        position = fix or expected
                        if not position:
                            continue
                        limited = False
                        if lengths:
                            position, metres, limited = restrict_motion(
                                position, lengths, history.get(history_key), now)
                            next_history[history_key] = now, metres
                            if fix:
                                next_fixes[history_key] = fix_stamp, position
                        j, fraction = position
                        st, stop, _, _, _, adjusted = calls[j]
                        dwell = fraction == 1.
                        prev = (st, stop) if dwell else calls[j-1][:2]
                        if dwell:
                            index = plan[1][j] if plan else self.graph.station(st, stop, rev)
                        elif plan:
                            index = self.graph.interpolate(plan[0][j-1], fraction)
                        else:
                            index = self.graph.between(line, prev[0], st, fraction, prev[1], stop)
                        if index is None:
                            count_rejection(stats, "noLED")
                            continue
                        held = bool(held_fix or (not fix and adjusted and u and u.get("held")))
                        source = "GPS" if fix else "SCHEDULE"
                        strategy = "GPS" if fix else "TRIP_UPDATE" if adjusted else "SCHEDULE"
                        stats["heldGPS" if held_fix else "gps" if fix else
                              "adjusted" if adjusted else "schedule"] += 1
                        stats["limited"] += int(limited)
                        stats["held"] += int(held)
                        items.append([index, line, source])
                        trace.append(dict(
                            offset=index, line=line, mode=tag, source=source, trip=t, serviceDate=d,
                            origin=prev[0], originStop=prev[1], destination=st, destinationStop=stop,
                            fraction=round(fraction, 6), dwell=dwell, adjusted=adjusted,
                            continuous=plan is not None and not plan[2], strategy=strategy,
                            limited=limited, held=held,
                            feedTime=fix_stamp if fix else u.get("stamp") if u else None,
                        ))
                for v in observed.values():
                    identity = v["trip"], v["date"]
                    if identity not in matched and not v.get("held"):
                        count_rejection(stats, rejected.get(identity, "unmatchedTrip"))
                sources[tag] = (
                    "SCHEDULE" if not stats["gps"] and not stats["heldGPS"] and not stats["adjusted"] else
                    "MIXED" if stats["schedule"] or stats["adjusted"] or stats["heldGPS"] else "GPS"
                )
            from presentation import compose
            pages, visibility = (continuity.scene(self.graph,items,trace,now,revision)
                                 if continuity else compose(self.graph,items,trace))
            if channel=="combined":
                self.history = next_history
                self.fixes = next_fixes
            else:
                self.channels[channel]=next_history,next_fixes,continuity
            self.last = key
            self.train_cache = dict(
                trains=items, pages=pages or [[]], sources=sources, trace=trace, sampled=now,
                rejected=sum(m["rejected"] for m in matching.values()),
                visibility=visibility, matching=matching,
            )
            return self.train_cache

    def state(self, line, station, platform="", at=None, *, quarter=None, strategy="combined"):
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
        if strategy not in ("combined","positions","updates"):
            raise ValueError("Unsupported live strategy")
        revision = None
        if quarter is not None:
            if type(quarter) is not int or not 0 <= quarter < 1440:
                raise ValueError("Local minute must be 0 through 1439")
            at = at.replace(
                hour=quarter // 60, minute=quarter % 60, second=0, microsecond=0, fold=0
            )
            feeds = {}
        else:
            # Snapshot and generation must refer to the same connection even
            # if the user changes modes while this request is computing.
            with self.feeds.lock:
                feeds = self.feeds.snapshot(at.timestamp())
                revision = (self.feeds.revision,strategy)
            if strategy!="combined":
                target=KINDS[0] if strategy=="positions" else KINDS[1]
                feeds={k:v for k,v in feeds.items() if k[1] in (target,KINDS[2])}
        net = self.graph.net
        con = sqlite3.connect(self.db)
        try:
            departures = self.departures(con, station, platform, at, feeds)
            mapdata = self.trains(con, at, feeds, revision=revision)
        finally:
            con.close()
        valid = net["calendar"][0] <= datekey(at) <= net["calendar"][1]
        return dict(
            strategy=strategy,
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
