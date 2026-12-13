"""Trace complete station-to-station paths on the original silkscreen lane graph.
Unlit ports carry connectivity, but never become pixels. Crossings without a lane
link are not switches. An edge LED's 'lane' indexes an edge pair, not a node port.
"""

from pathlib import Path
import math, json, collections, itertools

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "tools/inputs"


def read(p):
    return json.loads(p.read_text("utf-8-sig"))


def graph():
    board = read(ROOT / "data/board.json")
    design = read(INPUT / "layout.rail.json")
    raw = sorted(
        read(INPUT / "led-manifest.json")["leds"], key=lambda q: (q["channel"], q["index"])
    )
    assert len(raw) == 2572
    by_node = {}
    by_edge = collections.defaultdict(list)
    nodes = {v["id"]: v for v in design["nodes"]}
    edges = design["edges"]

    def port(k, lane):
        n = nodes[k]
        a = math.radians(n["angle"])
        d = (lane - (n["tracks"] - 1) / 2 - n["offset"]) * n["pitch"]
        return (n["x"] + d * math.sin(a), n["y"] - d * math.cos(a))

    for i, v in enumerate(raw):
        assert board["leds"][i][2] == v["block"]
        if v["nodeId"]:
            k = (v["nodeId"], v["lane"])
            assert k not in by_node
            assert math.dist(port(*k), (v["x"], v["y"])) < 0.001
            by_node[k] = i
        else:
            by_edge[v["edgeId"], v["lane"]].append((v["fraction"], i))
    links = collections.defaultdict(list)
    for j, e in enumerate(edges):
        for lane, (a, b) in enumerate(e["lanes"]):
            ia = e["a"], a
            ib = e["b"], b
            pts = [i for _, i in sorted(by_edge[e["id"], lane])]
            assert all(raw[i]["key"].split("/")[2] == f"{a}-{b}" for i in pts)
            links[ia].append((ib, j, lane, 1, pts))
            links[ib].append((ia, j, lane, -1, pts[::-1]))
    station = {s["node"]: k for k, s in board["stations"].items() if s["parent"]}
    return board, nodes, edges, links, station, by_node, port


def compile_tracks():
    board, nodes, edges, links, station, pixels, port = graph()
    st = board["stations"]
    leds = board["leds"]
    memo = {}
    made = {}

    def candidates(a, b):
        if (a, b) in memo:
            return memo[a, b]
        start = st[a]["node"]
        end = st[b]["node"]
        routes = []

        def visit(here, pins, seq, visited):
            if here[0] == end:
                routes.append((pins, seq))
                return
            for to, j, l, sign, points in links[here]:
                if to[0] in visited or (to[0] in station and to[0] != end):
                    continue
                visit(to, pins + [to], seq + [(j, l, sign, points)], visited | {to[0]})

        for lane in range(nodes[start]["tracks"]):
            visit((start, lane), [(start, lane)], [], {start})
        memo[a, b] = routes
        return routes

    for k, v in board["legs"].items():
        paths = {}
        for pins, seq in candidates(v["a"], v["b"]):
            start = pixels.get(pins[0])
            end = pixels.get(pins[-1])
            # A through track can legitimately have no platform LED at its station node.
            ids = [start] if start is not None else []
            curve = []
            fraction = []
            length = 0

            def add(pt, i=None):
                nonlocal length
                if curve:
                    length += math.dist(curve[-1], pt)
                if not curve or curve[-1] != pt:
                    curve.append(pt)
                if i is not None:
                    fraction.append(length)

            add(port(*pins[0]), start)
            for m, (j, lane, sign, points) in enumerate(seq):
                e = edges[j]
                src = pins[m]
                dst = pins[m + 1]
                p = port(*src)
                q = port(*dst)
                # Resolve the original relative Bezier handles where available.
                geom = e.get("sourceGeometry") or []
                if lane < len(geom) and geom[lane] and len(geom[lane]) == 4:
                    offsets = geom[lane][::sign]
                    cps = [
                        (base[0] + off["x"], base[1] + off["y"])
                        for base, off in zip([p, p, q, q], offsets)
                    ]

                    def bez(t):
                        w = [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3]
                        return tuple(sum(z[d] * s for z, s in zip(cps, w)) for d in (0, 1))

                    samples = [bez(t / 24) for t in range(25)]
                    # Use actual pixel centres. The artwork stops short of the packages.
                    pick = [
                        min(range(25), key=lambda t: math.dist(samples[t], leds[i][:2]))
                        for i in points
                    ]
                    if len(set(pick)) == len(points) and sorted(pick) == pick:
                        for t, pt in enumerate(samples):
                            if t in pick:
                                i = points[pick.index(t)]
                                add(tuple(leds[i][:2]), i)
                                ids.append(i)
                            elif t % 4 == 0:
                                add(pt)
                    else:
                        for i in points:
                            add(tuple(leds[i][:2]), i)
                            ids.append(i)
                else:
                    for i in points:
                        add(tuple(leds[i][:2]), i)
                        ids.append(i)
                i = pixels.get(dst)
                if i is not None:
                    ids.append(i)
                add(q, i)
            if not ids:
                continue
            if any(r <= l for l, r in zip(fraction, fraction[1:])):
                raise ValueError((k, ids))
            assert len(ids) == len(fraction)
            token = (pins[0][1], pins[-1][1], *ids)
            candidate = dict(
                ports=[pins[0][1], pins[-1][1]],
                ends=[start, end],
                ids=ids,
                t=[round(t / length, 6) for t in fraction],
                xy=[[round(x, 3), round(y, 3)] for x, y in curve],
                steps=[[sign * (j + 1), l] for j, l, sign, _ in seq],
                mm=round(length, 3),
            )
            if token not in paths or length < paths[token]["mm"]:
                paths[token] = candidate
        values = sorted(paths.values(), key=lambda q: (q["ends"].count(None), q["ports"], q["mm"]))
        made[k] = values
    return made


if __name__ == "__main__":
    made = compile_tracks()
    print("paths", sum(map(len, made.values())), "empty", [k for k, v in made.items() if not v])
    print(
        "examples",
        [
            (k, len(made[k]), made[k][0]["ids"] if made[k] else None)
            for k in ["FSS-SSS", "SSS-FSS", "ERM-BLY"]
        ],
    )
    print(
        "unique LEDs on end-to-end paths",
        len({i for paths in made.values() for v in paths for i in v["ids"]}),
    )
    (ROOT / "data/tracks.json").write_text(json.dumps(made, separators=(",", ":")), "utf8")
