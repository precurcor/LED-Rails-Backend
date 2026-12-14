"""Build ten-second scenes, indexed departures and 96 reference samples for the portable Studio."""

import datetime as dt
import collections
import base64
from bisect import bisect_right
import struct

from events import EventClock
from presentation import compose
from rail import service_dates


STEP_MS = 10_000
SLOTS = 8_640
CHECKPOINT = 128


def movement_stream(engine, at):
    """Sample the same timetable, path and power guard as /api/state.

    The little-endian header records the day cursor (ms), train count, hidden
    LED count, colour-limited count and number of changes. Each change stores an offset
    and three RGB bytes. Black removes an LED. Periodic full scenes bound
    the work per seek and keep forward and reverse playback identical.
    """
    timeline = EventClock(engine)._timeline(at)
    if timeline.duration != SLOTS * STEP_MS:
        raise ValueError("Choose a non-DST-transition day for the portable replay")
    # Visits whose first and final instants fall between adjacent samples
    # contribute no LEDs. Include services already running at midnight.
    starts = collections.defaultdict(list)
    ends = collections.defaultdict(list)
    for run in timeline.runs:
        start = max(0, -(-run.times[0] // STEP_MS))
        end = min(SLOTS, -(-run.end // STEP_MS))
        if start < end:
            starts[start].append(run)
            ends[end].append(run)
    stream = bytearray()
    header, change = struct.Struct("<IHHHH"), struct.Struct("<HBBB")
    active, previous = {}, {}
    for index in range(SLOTS):
        ms = index * STEP_MS
        for run in ends.get(index, ()):
            del active[(run.service, run.trip)]
        for run in starts.get(index, ()):
            active[(run.service, run.trip)] = run
        trace = [run.trace(ms, bisect_right(run.times, ms) - 1) for run in active.values()]
        items = [[t["offset"], t["line"], t["source"]] for t in trace]
        pages, visibility = compose(engine.graph, items, trace)
        current = dict(pages[0])
        if index % CHECKPOINT == 0:
            previous = {}
        pixels = [(i, c) for i, c in current.items() if previous.get(i) != c]
        pixels.extend((i, (0, 0, 0)) for i in previous if i not in current)
        stream.extend(header.pack(ms, len(active), len(visibility["hidden"]),
                                  visibility["reduced"], len(pixels)))
        for offset, color in pixels:
            stream.extend(change.pack(offset, *color))
        previous = current
    return dict(count=SLOTS, step=STEP_MS // 1000, checkpoint=CHECKPOINT,
                data=base64.b64encode(stream).decode("ascii"))


def day_pack(engine, db, at):
    zero = at.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight = int(zero.timestamp())
    frames = []
    for q in range(96):
        when = zero + dt.timedelta(minutes=15 * q)
        # The live cache must never participate in this view.
        s = engine.trains(db, when, {})
        frames.append([len(s["trains"]), s["pages"]])
    q = """SELECT c.st,c.p,c.dep,t.dest,t.r,(SELECT st FROM calls b WHERE b.t=c.t AND b.seq>c.seq ORDER BY seq LIMIT 1)
         FROM days d JOIN trips t ON d.s=t.s JOIN calls c ON c.t=t.t
         WHERE d.d=? AND c.pick=1 AND c.dep BETWEEN ? AND ? ORDER BY c.dep,c.t,c.seq"""
    lookup = {}
    rows = collections.defaultdict(list)
    for date, origin, offset in service_dates(zero):
        for k, p, dep, dest, line, nxt in db.execute(q, (date, offset - 20, offset + 32 * 3600)):
            if not nxt:
                continue
            dest = dest or engine.graph.routes[line]["name"]
            label = lookup.setdefault(dest, len(lookup))
            seconds = origin + dep - midnight
            local = dt.datetime.fromtimestamp(origin + dep, zero.tzinfo)
            rows[k].append([seconds, p, label, nxt, local.hour * 60 + local.minute])
    for values in rows.values():
        values.sort(key=lambda r: r[0])
    return dict(frames=frames, events=rows, labels=list(lookup), date=zero.strftime("%Y%m%d"),
                movements=movement_stream(engine, at))
