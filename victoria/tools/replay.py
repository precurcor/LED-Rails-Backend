"""Build all 96 quarter-hours and indexed next departures for the portable Studio."""

import datetime as dt
import collections
from rail import service_dates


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
    return dict(frames=frames, events=rows, labels=list(lookup), date=zero.strftime("%Y%m%d"))
