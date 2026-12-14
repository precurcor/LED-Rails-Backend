"""Bidirectional, timetable-only stepping at actual changes of mapped R10 lamps.

A cursor is physical milliseconds since Melbourne civil midnight. Each service
keeps its GTFS date, even when running after midnight. Simultaneous transitions
share a frame. Departures, labels and the trace all use that frame's instant.
"""
from __future__ import annotations

import datetime as dt
import math
import sqlite3
from bisect import bisect_left, bisect_right
from contextlib import closing
from dataclasses import dataclass
from threading import Lock

from presentation import compose
from rail import MEL, MODES, service_dates
from refresh import datekey


def _date(value):
    if isinstance(value, dt.datetime):
        return (value.astimezone(MEL) if value.tzinfo else value).date()
    if isinstance(value, dt.date):
        return value
    if type(value) in (int, str):
        return dt.date.fromisoformat(str(value))
    raise ValueError("Expected a Melbourne date or YYYYMMDD")


def _midnight(day):
    return dt.datetime.combine(day, dt.time(), tzinfo=MEL)


def _crossings(graph, segment, duration):
    """Yield (ms since departure, new LED) for each nearest-lamp boundary.

    The static interpolator divides express legs by track length, then picks
    the nearest mark along the selected walk. Its changes occur at midpoints
    of successive marks, or at a join where there is no station lamp.
    """
    total = sum(graph.legs[k]["length"] for (k, _), _ in segment)
    distance = 0
    last = None
    for (key, reverse), idx in segment:
        leg = graph.legs[key]
        walk = leg["walks"][idx]
        edit = graph.edits["sections"].get(key, {}).get("r" if reverse else "f")
        marks = edit["t"] if edit and edit["ids"] == walk["ids"] else walk["t"]
        ids = walk["ids"]
        if reverse:
            marks = [1 - f for f in reversed(marks)]
            ids = ids[::-1]
        for j, offset in enumerate(ids):
            if last is not None and last != offset:
                midpoint = (marks[j - 1] + marks[j]) / 2 if j else 0
                exact = (distance + leg["length"] * midpoint) * duration / total
                when = math.floor(exact) + 1
                # On exact ties use the graph's own tie-break, including reversed walks.
                nearest = round(exact)
                if abs(exact - nearest) < 1e-6:
                    when = nearest + (graph.interpolate(segment, nearest / duration) != offset)
                yield when, offset
            last = offset
        distance += leg["length"]


@dataclass(frozen=True, slots=True)
class _Run:
    trip: str
    line: str
    service: int
    mode: str
    calls: tuple
    departures: tuple
    times: tuple
    offsets: tuple
    continuous: bool

    @property
    def end(self):
        # Engine.trains uses inclusive integer seconds for the terminal call.
        return self.departures[-1] + 1000

    def trace(self, cursor, index):
        # The terminal LED remains through the final inclusive schedule second.
        j = min(bisect_left(self.departures, cursor), len(self.calls) - 1)
        st, stop, arr, _ = self.calls[j]
        dwell = cursor >= arr
        a, s, _, dep = self.calls[j if dwell else j - 1]
        return dict(
            trip=self.trip, line=self.line, source="SCHEDULE", offset=self.offsets[index],
            mode=self.mode, strategy="SCHEDULE", limited=False, held=False, feedTime=None,
            serviceDate=self.service, continuous=self.continuous, adjusted=False,
            origin=a, originStop=s, destination=st, destinationStop=stop, dwell=dwell,
            fraction=1.0 if dwell else round((cursor - dep) / (arr - dep), 6),
            pathIndex=index, pathCount=len(self.times),
        )


def _run(graph, trip, line, service, mode, calls, cache):
    plan = graph.itinerary(line, tuple(row[:2] for row in calls))
    if plan is None or None in plan[1]:
        raise ValueError(f"Cannot step {trip} on {service} without a mapped platform path")
    segments, lamps, estimates = plan
    times = [calls[0][2]]
    offsets = [lamps[0]]
    for j, segment in enumerate(segments):
        dep = calls[j][3]
        duration = calls[j + 1][2] - dep
        if duration <= 0:
            raise ValueError(f"Non-positive travel time on {trip} after {calls[j][0]}")
        key = segment, duration
        if key not in cache:
            cache[key] = tuple(_crossings(graph, segment, duration))
        for elapsed, offset in cache[key]:
            when = dep + elapsed
            if when <= times[-1] or elapsed > duration:
                raise ValueError(f"Unresolvable millisecond movement on {trip} after {calls[j][0]}")
            times.append(when)
            offsets.append(offset)
        if offsets[-1] != lamps[j + 1]:
            raise ValueError(f"Printed path misses stop {calls[j + 1][0]} on {trip}")
    return _Run(trip, line, service, mode, calls, tuple(c[3] for c in calls),
                tuple(times), tuple(offsets), not estimates)


@dataclass(frozen=True, slots=True)
class _Day:
    day: dt.date
    midnight: int
    duration: int
    runs: tuple
    events: tuple

    def index(self, cursor):
        if type(cursor) is not int or not 0 <= cursor < self.duration:
            raise ValueError("Cursor must be an integer millisecond within this Melbourne date")
        return bisect_right(self.events, cursor) - 1


def _compile(engine, day):
    start = _midnight(day)
    midnight = int(start.timestamp())
    seconds = int(_midnight(day + dt.timedelta(days=1)).timestamp()) - midnight
    runs, cache = [], {}
    changes = set()
    with closing(sqlite3.connect(engine.db)) as con:
        for mode in MODES:
            for service, _, sec in service_dates(start):
                # The previous service day can extend past midnight. GTFS service
                # origins can also differ from civil midnight on a DST boundary.
                query = """
                    SELECT r.t, r.r FROM days a JOIN trips r ON a.s=r.s
                    JOIN runs v ON v.t=r.t
                    WHERE a.d=? AND r.mode=? AND v.lo<? AND v.hi>=?
                    ORDER BY r.s, r.t"""
                for trip, line in con.execute(query, (service, mode, sec + seconds, sec)):
                    calls = tuple(
                        (st, stop, (a - sec) * 1000, (b - sec) * 1000)
                        for st, stop, a, b in con.execute(
                            "SELECT st,stop,arr,dep FROM calls WHERE t=? ORDER BY seq", (trip,)
                        )
                    )
                    run = _run(engine.graph, trip, line, service, MODES[mode], calls, cache)
                    runs.append(run)
                    changes.update(run.times)
                    changes.add(run.end)
    duration = seconds * 1000
    # The encoder loops the selected civil day. Keep its opening scene when
    # a service crosses the day boundary. A completely idle day has no events.
    if any(run.times[0] < 0 or run.end >= duration for run in runs):
        changes.add(0)
    events = tuple(sorted(t for t in changes if 0 <= t < duration))
    return _Day(day, midnight, duration, tuple(runs), events)


class EventClock:
    """Immutable one-day index shared by requests. The cursor belongs to the caller."""

    def __init__(self, engine):
        self.engine = engine
        self._cached = None
        self._lock = Lock()

    def _timeline(self, day):
        day = _date(day)
        with self._lock:
            if self._cached is None or self._cached.day != day:
                self._cached = _compile(self.engine, day)
            return self._cached

    @staticmethod
    def seek(at):
        local = at.astimezone(MEL) if at.tzinfo else at.replace(tzinfo=MEL)
        return (int(local.timestamp()) - int(_midnight(local.date()).timestamp())) * 1000 + (
            local.microsecond // 1000
        )

    def step(self, day, cursor, delta):
        if type(delta) is not int:
            raise ValueError("Expected a signed integer number of detents")
        timeline = self._timeline(day)
        index = timeline.index(cursor)
        if not delta or not timeline.events:
            return cursor
        # Between events the last event already describes this scene. Go one
        # scene further back to avoid a stationary first anticlockwise click.
        return timeline.events[(index + delta) % len(timeline.events)]

    def from_anchor(self, day, anchor_minute, signed_delta):
        if type(anchor_minute) is not int or not 0 <= anchor_minute < 1440:
            raise ValueError("Anchor minute must be 0 through 1439")
        day = _date(day)
        at = _midnight(day) + dt.timedelta(minutes=anchor_minute)
        return self.step(day, self.seek(at), signed_delta)

    def state(self, line, station, platform, day, cursor):
        graph = self.engine.graph
        net = graph.net
        if (line not in graph.routes
                or station not in graph.routes[line]["select"] + net["dial"].get(line, {}).get("select", [])
                or (platform and platform not in graph.st[station]["platforms"])):
            raise ValueError("Choose a listed line, station and platform")
        timeline = self._timeline(day)
        index = timeline.index(cursor)
        at = dt.datetime.fromtimestamp(timeline.midnight + cursor / 1000, MEL)
        with closing(sqlite3.connect(self.engine.db)) as con:
            departures = self.engine.departures(con, station, platform, at, {})
        trace = []
        changes = 0
        for run in timeline.runs:
            if run.times[0] <= cursor < run.end:
                pos = bisect_right(run.times, cursor) - 1
                trace.append(run.trace(cursor, pos))
                changes += run.times[pos] == cursor
            elif run.end == cursor:
                changes += 1
        items = [[t["offset"], t["line"], t["source"]] for t in trace]
        pages, visibility = compose(graph, items, trace)
        matching = {
            mode: dict(received=0, gps=0, adjusted=0, schedule=sum(t["mode"] == mode for t in trace),
                       rejected=0, held=0, canceled=0, limited=0, reasons={})
            for mode in MODES.values()
        }
        stamp = int(at.timestamp())
        return dict(
            catalog=net["catalog"], line=line, station=station, platform=platform,
            clock=at.strftime("%H:%M"), quarter=at.hour * 60 + at.minute,
            day=at.strftime("%d %b %Y"), timestamp=stamp, sampled=stamp,
            calendar=net["calendar"][0] <= datekey(at) <= net["calendar"][1],
            departures=departures, alerts=[], sources={mode: "SCHEDULE" for mode in MODES.values()},
            rejected=0, trains=items, trace=trace, pages=pages, visibility=visibility, matching=matching,
            eventCursor=cursor, eventTime=at.strftime("%H:%M:%S.%f")[:-3],
            eventIndex=index % len(timeline.events) if timeline.events else 0,
            eventCount=len(timeline.events), eventChanges=changes,
        )
