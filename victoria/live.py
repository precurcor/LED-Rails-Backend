"""Trip-specific positioning on the chosen R10 itinerary. No feed or key storage."""
from bisect import bisect_left
from collections import Counter
from math import hypot, isfinite

from refresh import dist

# Screening assumptions, not measured train speeds or GPS error specifications.
MAX_GAP_M = 300
STOP_GAP_M = 350
MAX_SPEED_MPS = 55
HISTORY_SECONDS = 90


def adjusted_calls(rows, change, origin, graph):
    """Resolve arrivals, departures and platforms once, in scheduled stop order.

    Rows are (seq, station, platform stop_id, arrival, departure). Times in the
    result stay relative to the GTFS service day, including after midnight.
    """
    if not change:
        return [(st, stop, a, b, seq, False) for seq, st, stop, a, b in rows]
    if change["canceled"]:
        return []
    rows = list(rows)
    counts = Counter(r[2] for r in rows)
    by_seq = {e["seq"]: e for e in change["events"] if e["seq"]}
    by_stop = {e["stop"]: e for e in change["events"] if not e["seq"] and counts[e["stop"]] == 1}
    delay = change["delay"]
    result = []
    for seq, st, stop, arr, dep in rows:
        e = by_seq.get(seq, by_stop.get(stop))
        if e and e["stop"] and e["stop"] != stop and graph.stop.get(e["stop"]) != st:
            e = None  # The reported sequence and station contradict each other.
        if e and e["skip"]:
            continue
        assigned = ""
        if e:
            target = e.get("assigned") or e["stop"]
            if target != stop and graph.stop.get(target) == st:
                assigned = target
        arrival_shift = departure_shift = None
        if e and e["reset"]:
            delay = None
        elif e:
            arrival_shift = (e["arrival"] - origin - arr if e.get("arrival")
                             else e.get("arrival_delay"))
            # Legacy local fixtures have a single time/delay field.
            when = e.get("departure", e.get("time"))
            departure_shift = (when - origin - dep if when
                               else e.get("departure_delay", e.get("delay")))
        if arrival_shift is None:
            arrival_shift = departure_shift if departure_shift is not None else delay
        delay = departure_shift if departure_shift is not None else arrival_shift
        adjusted = delay is not None or bool(assigned)
        # An early prediction cannot put a train at two stations simultaneously.
        start = max(arr + (arrival_shift or 0), result[-1][3] if result else -86400)
        end = max(start, dep + (delay or 0))
        result.append((st, assigned or stop, start, end, seq, adjusted))
    return result


def progress(calls, sec):
    """Return destination call index and fraction. Integer stops have fraction 1."""
    for j, (_, _, arr, dep, _, _) in enumerate(calls):
        if sec <= dep:
            if sec >= arr:
                return j, 1.0
            if j:
                start = calls[j - 1][3]
                return j, (sec - start) / max(1, arr - start)
            break
    return None


def mileage(graph, plan):
    lengths = [0.]
    for segment in plan[0]:
        lengths.append(lengths[-1] + sum(graph.legs[k]["length"] for (k, _), _ in segment))
    return lengths


def distance_at(lengths, position):
    j, fraction = position
    if j == 0:
        return 0.
    return lengths[j - 1] + fraction * (lengths[j] - lengths[j - 1])


def restrict_motion(position, lengths, previous, now):
    """Reject reverse movement. Limit forward corrections between live samples."""
    metres = distance_at(lengths, position)
    if previous and 0 <= now - previous[0] <= HISTORY_SECONDS:
        stamp, old = previous
        limit = old + MAX_SPEED_MPS * (now - stamp)
        clipped = max(old, min(limit, metres))
        if abs(clipped - metres) > 0.001:
            j = bisect_left(lengths, clipped)
            ratio = (clipped - lengths[j-1]) / (lengths[j] - lengths[j-1]) if j else 1.
            return (j, ratio), clipped, True
    return position, metres, False


def locate(graph, line, calls, plan, lengths, vehicle, origin, adjusted):
    """Project to the one directed section proven by trip, calls and timing.

    Return a position or a diagnostic rejection. Unknown services never use a
    global nearest-LED guess, which is ambiguous in yards and shared corridors.
    """
    v = vehicle
    if v["line"] and v["line"] != line:
        return None, "route"
    if not plan or plan[2]:
        return None, "unresolvedPath"
    lat, lon = v["lat"], v["lon"]
    if not isfinite(lat) or not isfinite(lon) or not (-40 < lat < -33 and 139 < lon < 151):
        return None, "coordinates"
    sec = v["stamp"] - origin
    expected = progress(calls, sec)
    if v["seq"]:
        matches = [i for i, c in enumerate(calls) if c[4] == v["seq"]]
    elif v["stop"]:
        matches = [i for i, c in enumerate(calls) if c[1] == v["stop"]]
    elif expected and not v["stopped"]:
        matches = [expected[0]]
    else:
        matches = []
    if len(matches) != 1:
        return None, "stopSequence"
    j = matches[0]
    station, stop, arr, dep, _, _ = calls[j]
    if v["stop"] and v["stop"] != stop:
        return None, "platform"
    # Avoid matching a correct train ID from another run or another day.
    if expected and abs(j - expected[0]) > 1:
        return None, "conflictingLeg"
    if v["stopped"]:
        if dist(graph.st[station]["geo"], (lat, lon)) > STOP_GAP_M:
            return None, "offRoute"
        match = j, 1.
    else:
        if not j:
            return None, "beforeStart"
        best = None
        offset = 0.
        for (key, backwards), _ in plan[0][j-1]:
            leg = graph.legs[key]
            points = leg["geo"][::-1] if backwards else leg["geo"]
            along = 0.
            for a, b in zip(points, points[1:]):
                dx, dy = (b[1]-a[1])*88000, (b[0]-a[0])*111200
                span = hypot(dx, dy)
                if span < 0.01:
                    continue
                x, y = (lon-a[1])*88000, (lat-a[0])*111200
                t = min(1., max(0., (x*dx + y*dy) / span**2))
                candidate = hypot(x-t*dx, y-t*dy), offset + along + t*span
                if best is None or candidate < best:
                    best = candidate
                along += span
            offset += leg["length"]
        if not best or best[0] > MAX_GAP_M:
            return None, "offRoute"
        match = j, min(1., best[1]/offset)
    if expected:
        error = abs(distance_at(lengths, match) - distance_at(lengths, expected))
        if error > (900 if adjusted else 3500):
            return None, "conflictingTiming"
    elif not (calls[0][2] - 60 <= sec <= calls[-1][3] + 120):
        return None, "outsideRun"
    return match, None
