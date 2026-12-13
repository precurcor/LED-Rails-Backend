"""Geometry shared by the timetable, live matcher, editor and firmware generator."""

import json, math, heapq, hashlib
from collections import defaultdict
from functools import lru_cache
from refresh import DATA, dist, load

# Nonzero PWM channels (not pixels), with headroom under TrackerFrameGuard.
BUDGET = (145, 167)


def rgb(color):
    a = [int(color[i : i + 2], 16) for i in (0, 2, 4)]
    return [round(x * 12 / max(1, max(a))) for x in a]


def thin(group, n):
    if n >= len(group):
        return group
    return [group[int((i + 0.5) * len(group) / n)] for i in range(n)]


def budget(leds, pairs):
    """Fairly sample spatially distributed LEDs when worst-case simultaneous PWM edges dominate."""
    banks = [[], []]
    for i, c in dict(pairs).items():
        banks[leds[i][5] - 1].append([i, c])
    result = []
    for part, limit in zip(banks, BUDGET):
        cost = lambda a: sum(bool(x) for _, c in a for x in c)
        chosen = part
        n = len(part)
        while cost(chosen) > limit:
            n -= 1
            chosen = thin(part, n)
        result.extend(chosen)
    return result


from navigation import pick_plan, build_navigation


def validate(net, edits):
    def require(ok):
        if not ok:
            raise ValueError("The correction must match R9 and follow a complete connected track.")

    require(
        isinstance(edits, dict)
        and set(edits) == {"board", "stops", "sections"}
        and edits["board"] == net["signature"]
    )
    require(isinstance(edits["stops"], dict) and isinstance(edits["sections"], dict))
    for k, ss in edits["stops"].items():
        require(k in net["stations"] and isinstance(ss, dict))
        v = net["stations"][k]
        for stop, i in ss.items():
            require(stop in v["stopCodes"] and type(i) == int and i in v["leds"])
    for k, group in edits["sections"].items():
        require(k in net["legs"] and isinstance(group, dict) and set(group) <= {"f", "r"})
        for direction, a in group.items():
            require(isinstance(a, dict) and set(a) == {"ids", "t"})
            ids = a["ids"]
            t = a["t"]
            require(isinstance(ids, list) and all(type(i) == int for i in ids))
            walk = next((w for w in net["legs"][k]["walks"] if w["ids"] == ids), None)
            require(walk and isinstance(t, list) and len(t) == len(ids))
            require(
                all(type(x) in (float, int) and 0 <= x <= 1 for x in t)
                and all(l < r for l, r in zip(t, t[1:]))
            )
            require(t[0] == walk["t"][0] and t[-1] == walk["t"][-1])
    return edits


def default_edits(net):
    return dict(board=net["signature"], sections={}, stops={})


def catalogue(net, edits=None):
    for v in net["routes"].values():
        v["select"] = list(dict.fromkeys(v["select"]))
        v["rgb"] = rgb(v["color"])
    net = build_navigation(net, BUDGET, thin)
    if edits:
        validate(net, edits)
        if edits["stops"]:
            net = build_navigation(net, BUDGET, thin, edits)
    return net


class Network:
    def __init__(self, net=None, edits=None):
        self.net = catalogue(net or load("network.json"), edits)
        self.st = self.net["stations"]
        self.legs = self.net["legs"]
        self.routes = self.net["routes"]
        self.edits = validate(self.net, edits if edits is not None else default_edits(self.net))
        self.edges = {}
        self.tiles = defaultdict(list)
        self.ends = defaultdict(set)
        self.stop = {p: k for k, v in self.st.items() for p in v["stopCodes"]}
        for line, r in self.routes.items():
            adj = defaultdict(list)
            for p in r["paths"]:
                for k in p:
                    q = self.legs[k]
                    self.ends[k].add(line)
                    adj[q["a"]].append((q["b"], k, False))
                    adj[q["b"]].append((q["a"], k, True))
            self.edges[line] = adj
        for k, q in self.legs.items():
            sofar = 0
            for a, b in zip(q["geo"], q["geo"][1:]):
                length = dist(a, b)
                if length < 0.01:
                    continue
                u0, v0 = self.tile(*a)
                u1, v1 = self.tile(*b)
                for u in range(min(u0, u1), max(u0, u1) + 1):
                    for v in range(min(v0, v1), max(v0, v1) + 1):
                        self.tiles[u, v].append((k, a, b, sofar, length))
                sofar += length

    @staticmethod
    def tile(lat, lon):
        return math.floor(lat * 100), math.floor(lon * 100)

    def anchor(self, k, stop):
        v = self.st[k]
        if stop in self.edits["stops"].get(k, {}):
            return self.edits["stops"][k][stop]
        if stop in v["stopLeds"]:
            return v["stopLeds"][stop]
        return v["platformLED"].get(v["stopCodes"].get(stop))

    def station(self, k, stop="", reverse=False):
        target = self.anchor(k, stop)
        return self.st[k]["leds"][-1 if reverse else 0] if target is None else target

    @lru_cache(maxsize=8192)
    def plan(self, path, start="", end=""):
        k, rev = path[0]
        a = self.legs[k]["b" if rev else "a"]
        k, rev = path[-1]
        b = self.legs[k]["a" if rev else "b"]
        x = self.anchor(a, start)
        y = self.anchor(b, end)
        rank, choices = pick_plan(self.net, path, x, y, self.edits["sections"])
        return rank, choices

    def sample(self, k, idx, t, rev):
        w = self.legs[k]["walks"][idx]
        override = self.edits["sections"].get(k, {}).get("r" if rev else "f")
        times = override["t"] if override and w["ids"] == override["ids"] else w["t"]
        return w["ids"][min(range(len(times)), key=lambda i: abs(t - times[i]))]

    def place(self, k, t, reverse=False, stop="", other=""):
        g = self.legs[k]
        hints = (stop, other)
        ends = [next((x for x in hints if self.stop.get(x) == g[side]), "") for side in ("a", "b")]
        if reverse:
            ends.reverse()
        idx = self.plan(((k, reverse),), *ends)[1][0]
        return self.sample(k, idx, t, reverse)

    @lru_cache(maxsize=4096)
    def path(self, line, a, b):
        todo = [(0, a, [])]
        seen = set()
        while todo:
            d, c, path = heapq.heappop(todo)
            if c == b:
                return path
            if c in seen:
                continue
            seen.add(c)
            for other, k, rev in self.edges[line].get(c, ()):
                if other not in seen:
                    heapq.heappush(todo, (d + self.legs[k]["length"], other, path + [(k, rev)]))
        return []

    @lru_cache(maxsize=3072)
    def itinerary(self, line, calls):
        """Keep the same printed port on entry and departure at each intermediate stop.
        Return the chosen subpaths, dwell lights and any unavoidable stop estimates.
        """
        edges = []
        bounds = [0]
        hints = [self.anchor(k, stop) for k, stop in calls]
        for (a, _), (b, _) in zip(calls, calls[1:]):
            part = self.path(line, a, b)
            if not part:
                return None
            edges.extend(part)
            bounds.append(len(edges))
        if not edges:
            return None
        via = {j: h for j, h in zip(bounds[1:-1], hints[1:-1]) if h is not None}
        scores, chosen = pick_plan(
            self.net, edges, hints[0], hints[-1], self.edits["sections"], via
        )
        if scores[0]:
            return None
        segments = [tuple(zip(edges[l:r], chosen[l:r])) for l, r in zip(bounds, bounds[1:])]
        lamps = []
        estimates = []
        for pos, ((k, stop), limit, desired) in enumerate(zip(calls, bounds, hints)):
            z = min(limit, len(edges) - 1)
            key, rev = edges[z]
            w = self.legs[key]["walks"][chosen[z]]
            lamp = w["ends"][int((pos == len(calls) - 1) ^ bool(rev))]
            if lamp is None or desired is not None and desired != lamp:
                estimates.append(pos)
            lamps.append(lamp)
        return segments, lamps, estimates

    def interpolate(self, segment, fraction):
        pos = sum(self.legs[k]["length"] for (k, _), _ in segment) * min(1, max(0, fraction))
        for n, ((k, rev), idx) in enumerate(segment):
            length = self.legs[k]["length"]
            if pos <= length or n + 1 == len(segment):
                x = min(1, pos / length)
                return self.sample(k, idx, 1 - x if rev else x, rev)
            pos -= length

    def between(self, line, a, b, fraction, start="", end=""):
        path = self.path(line, a, b)
        if not path:
            return self.station(a, start) if a == b else None
        rank, chosen = self.plan(tuple(path), start, end)
        # A broken junction cannot be mended by lighting a pixel on a parallel track.
        # Unresolved multi-section runs use the nearest real call as an estimate.
        if rank[0]:
            return self.station(a, start) if fraction < 0.5 else self.station(b, end, True)
        return self.interpolate(list(zip(path, chosen)), fraction)

    def locate(
        self,
        line,
        lat,
        lon,
        reverse=False,
        bearing=None,
        stop="",
        stopped=False,
        expected=(),
        guided=None,
    ):
        """Snap to a compatible, nearby rail shape. The route is mandatory at crossings."""
        if line not in self.routes or not (-40 < lat < -33 and 139 < lon < 151):
            return
        station = self.stop.get(stop)
        if (
            stopped
            and station in self.edges[line]
            and dist(self.st[station]["geo"], (lat, lon)) <= 350
        ):
            return self.station(station, stop, reverse)
        u, v = self.tile(lat, lon)
        best = math.inf
        answer = None
        for x in range(u - 1, u + 2):
            for y in range(v - 1, v + 2):
                for k, a, b, offset, length in self.tiles[x, y]:
                    if line not in self.ends[k] or (guided and k not in guided):
                        continue
                    px = (lon - a[1]) * 88000
                    py = (lat - a[0]) * 111200
                    dx = (b[1] - a[1]) * 88000
                    dy = (b[0] - a[0]) * 111200
                    t = min(1, max(0, (dx * px + dy * py) / (length * length)))
                    gap = math.hypot(px - t * dx, py - t * dy)
                    if gap > 300:
                        continue
                    score = gap + (70 if expected and k not in expected else 0)
                    rev = reverse
                    if bearing is not None:
                        cos = math.cos(math.radians(bearing) - math.atan2(dx, dy))
                        if abs(cos) > 0.35:
                            rev = cos < 0
                        score += 20 * (1 - abs(cos))
                    if score < best:
                        progress = (offset + t * length) / self.legs[k]["length"]
                        if guided and k in guided:
                            idx, travels_back = guided[k]
                            answer = self.sample(k, idx, progress, travels_back)
                        else:
                            answer = self.place(k, progress, rev, stop)
                        best = score
        return answer
