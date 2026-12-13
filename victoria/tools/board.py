"""Convert Jay's R10 manifest, design graph and Kea station hints into a topology.
Inputs: path to the R10 Mapping folder, layout.rail.json and original MEL trackBlocks.kml.
No consecutive block number assumptions are made.
"""

from pathlib import Path
from collections import defaultdict, deque, Counter
import csv, math, sys, json, re, xml.etree.ElementTree as ET, hashlib

ROOT = Path(__file__).resolve().parents[1]


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def create(mapping, layout, kml):
    layout = read(layout)
    manifest = read(mapping / "led-manifest.json")
    leds = sorted(manifest["leds"], key=lambda a: (a["channel"], a["index"]))
    counts = [426, 366, 305, 602, 383, 324, 125, 42]
    assert [(a["channel"], a["index"]) for a in leds] == [
        (c + 1, j) for c, q in enumerate(counts) for j in range(q)
    ]
    assert len(set(x["block"] for x in leds)) == 2573
    nodes = {q["id"]: q for q in layout["nodes"]}
    edges = {q["id"]: q for q in layout["edges"]}
    adj = defaultdict(list)
    groups = defaultdict(list)
    ids = {}
    stations = {}
    paths = {}
    lines = {}
    rows = []
    for k, e in edges.items():
        a = e["a"]
        b = e["b"]
        adj[a].append((b, k))
        adj[b].append((a, k))
    for i, x in enumerate(leds):
        key = x["nodeId"] or x["edgeId"]
        assert key in nodes or key in edges
        groups[key].append(i)
        assert (
            x["ref"] == "D" + str(x["block"])
            and int(x["power"][-1]) == [2, 1, 1, 1, 2, 2, 1, 1][x["channel"] - 1]
        )
        rows.append(
            [
                round(x["x"], 5),
                round(x["y"], 5),
                x["block"],
                x["channel"],
                x["index"],
                int(x["power"][-1]),
                x["lane"],
                round(x["rotation"], 6),
            ]
        )

    def sorted_group(items):
        return sorted(items, key=lambda i: leds[i]["lane"])

    # Resolve the authority's changed station IDs by name. Never join Maryborough to Malmsbury.
    fixes = {
        "MARYBOROUGH": "vic:rail:MYB",
        "Malmsbury": "vic:rail:MBY",
        "West Tarneit": "vic:rail:WET",
        "Eaglehawk": "vic:rail:EHK",
        "Garfield": "vic:rail:GFD",
    }
    hints = {}
    for placemark in ET.parse(kml).iterfind(".//{*}Placemark"):
        for line in (placemark.findtext("{*}description") or "").splitlines():
            m = re.match(r'\s*(\d+),"(\d+)"', line)
            if m:
                hints[int(m[1])] = m[2]
    for q in read(mapping / "stations.json"):
        node = q["id"]
        name = q["name"]
        sid = fixes.get(name, q["gtfsStationId"])
        code = sid.split(":")[-1] or "CARLSRUHE"
        assert code not in stations
        ids[node] = code
        ix = sorted_group(groups[node])
        stops = {v["stopId"] for v in q["platforms"]}
        stations[code] = {
            "name": name.title() if name.isupper() else name,
            "parent": sid,
            "node": node,
            "leds": ix,
            "stopLeds": {
                hints[leds[i]["block"]]: i for i in ix if hints.get(leds[i]["block"]) in stops
            },
            "legacy": [
                [r["stopId"], r["platform"], r["lat"], r["lon"]]
                for r in q["platforms"]
                if r.get("platform") and str(r["platform"])[0].isdigit()
            ],
        }

    def resolve(name):
        return stations[name]["node"] if name in stations else name

    def walk(start, end):
        a, b = resolve(start), resolve(end)
        todo = deque([(a, [])])
        seen = {a}
        while todo:
            node, path = todo.popleft()
            if node == b:
                return path
            for v, k in adj[node]:
                if v not in seen:
                    todo.append((v, path + [(node, k, v)]))
                    seen.add(v)
        raise ValueError((start, end))

    # Enumerate physically continuous lane choices through each junction.
    def lane_paths(steps, slots):
        first = steps[0][0]
        pins = lambda node: {leds[i]["lane"]: i for i in groups[node]}
        options = [(lane, lane, []) for lane in range(nodes[first]["tracks"])]
        for a, k, b in steps:
            e = edges[k]
            links = e["lanes"]
            pin = pins(b)
            nexts = []
            for start, here, history in options:
                for j, (u, v) in enumerate(links):
                    if a != e["a"]:
                        u, v = v, u
                    if u != here:
                        continue
                    ids = [i for i in groups[k] if leds[i]["lane"] == j]
                    if b != steps[-1][2] and v in pin:
                        ids.append(pin[v])
                    nexts.append((start, v, history + ids))
            options = nexts
        startmap = pins(first)
        endmap = pins(steps[-1][2])
        paths = []
        for u, v, ids in options:
            used = set(ids)
            chosen = [next((i for i in seq if i in used), None) for _, seq in slots]
            if None in chosen:
                continue
            item = [startmap.get(u), endmap.get(v), chosen]
            if item not in paths:
                paths.append(item)
        return paths

    def corridor(waypoints):
        chain = waypoints.split()
        steps = sum([walk(a, b) for a, b in zip(chain, chain[1:])], [])
        here = ids[steps[0][0]]
        seq = [here]
        legids = []
        items = []
        dist = 0
        sub = []
        for a, k, b in steps:
            sub.append((a, k, b))
            e = edges[k]
            forward = a == e["a"]
            length = max(
                1.0, math.hypot(nodes[b]["x"] - nodes[a]["x"], nodes[b]["y"] - nodes[a]["y"])
            )
            pieces = defaultdict(list)
            for i in groups[k]:
                t = leds[i]["fraction"]
                assert 0 < t < 1 and leds[i]["fromNode"] == e["a"]
                pieces[round(t if forward else 1 - t, 6)].append(i)
            for t, li in sorted(pieces.items()):
                items.append([dist + length * t, sorted_group(li)])
            dist += length
            if b in ids and ids[b] != "CARLSRUHE":
                target = ids[b]
                seq.append(target)
                ident = here + "-" + target
                groups1 = [[round(t / dist, 6), li] for t, li in items]
                if ident in paths and paths[ident]["slots"] != groups1:
                    ident += "-alt"
                paths[ident] = {
                    "a": here,
                    "b": target,
                    "slots": groups1,
                    "tracks": lane_paths(sub, groups1),
                }
                sub = []
                legids.append(ident)
                items = []
                dist = 0
                here = target
            elif groups[b]:
                items.append([dist, sorted_group(groups[b])])
        assert not items
        return seq, legids

    def add(code, name, via, extra="", terminal=None):
        seq, p = corridor(via)
        variants = [p]
        for v in extra.split("|") if extra else []:
            t, q = corridor(v)
            variants.append(q)
            seq.extend(k for k in t if k not in seq)
        end = resolve(terminal or via.split()[-1])
        a = math.atan2(nodes[end]["y"] - 241, nodes[end]["x"] - 229)
        lines[code] = {
            "name": name,
            "stations": seq,
            "paths": variants,
            "angle": a,
            "terminal": ids[end],
            "regional": code in "ABY ART BAT BDE BGO ECH GEL MBY SER SNH SWL TRN WBL".split(),
        }

    loop = "FSS SSS FGS MCE PAR "
    for code, end in [
        ("BEG", "BEG"),
        ("LIL", "LIL"),
        ("ALM", "ALM"),
        ("GWY", "GWY"),
        ("FKN", "FKN"),
    ]:
        add(code, stations[end]["name"], loop + "RMD " + end, "FSS n17 n19 n20 RMD|FSS n11 SSS")
    for code in ["MDD", "HBE"]:
        add(code, stations[code]["name"], loop + "JLI " + code, "FSS n16 JLI")
    for code in ["CGB", "UFD"]:
        add(code, stations[code]["name"], "FSS PAR MCE FGS SSS n2 n284 NME " + code, "FGS NME")
    add("CCL", "City Loop", "FSS SSS FGS MCE PAR FSS", terminal="FSS")
    add("RCE", "Flemington Racecourse", "FSS SSS n2 n284 NME RCE")
    add("STY", "Stony Point", "FKN STY")
    add("SHM", "Sandringham", "FSS n17 n19 n20 RMD SHM")
    add("WER", "Werribee", "FSS SSS n2 n284 NME FSY SHE LAV WER", "FSY NPT LAV")
    add("WIL", "Williamstown", "FSS SSS n2 n284 NME FSY WIL")
    add("SUY", "Sunbury", "THL STL ARN FSY SUY")
    add("CBE", "Cranbourne", "THL AZC MAL CBE", "RMD SYR MAL")
    add("PKM", "Pakenham", "THL AZC MAL EPH", "RMD SYR MAL")
    for code, end, title in [("BDE", "BDE", "Bairnsdale"), ("TRN", "TRN", "Traralgon")]:
        add(code, title, "SSS FSS n17 n19 n20 RMD CFD EPH " + end)
    for code in ["SER", "SNH", "ABY"]:
        add(code, stations[code]["name"], "SSS n2 n284 NME BMS " + code)
    for code, end, name in [
        ("GEL", "WPP", "Geelong"),
        ("WBL", "WBL", "Warrnambool"),
        ("BAT", "WED", "Ballarat"),
        ("ART", "ART", "Ararat"),
        ("MBY", "MYB", "Maryborough"),
        ("BGO", "BGO", "Bendigo"),
        ("SWL", "SWL", "Swan Hill"),
        ("ECH", "ECH", "Echuca"),
    ]:
        add(
            code,
            name,
            "SSS n2 n284 NME FSY SUN "
            + ("DEK " if code in ["GEL", "WBL", "BAT", "ART", "MBY"] else "SUY ")
            + end,
            "BGO EPM|BGO EHK" if code == "BGO" else "FSY NPT WER WPP" if code == "GEL" else "",
        )
    start = lines["BEG"]["angle"]
    order = sorted(lines, key=lambda k: (lines[k]["angle"] - start) % (2 * math.pi))
    order.remove("CCL")
    order.append("CCL")
    used = set()
    for st in stations.values():
        if st["parent"]:
            used.update(st["leds"])
    for v in paths.values():
        for _, p in v["slots"]:
            used.update(p)
    leftovers = sorted(set(range(2573)) - used)
    print(
        "lines",
        len(order),
        order,
        "leg count",
        len(paths),
        "not on a line",
        set(stations) - {a for v in lines.values() for a in v["stations"]},
    )
    print(
        "Other LEDs",
        len(leftovers),
        Counter(leds[i]["nodeId"] or leds[i]["edgeId"] for i in leftovers),
    )
    for code in ["BEG", "SUY", "ABY", "MBY", "GEL", "BDE", "CBE", "WER", "BGO"]:
        print(code, " ".join(lines[code]["stations"]))
    meta = {
        "schema": 1,
        "revision": "R10",
        "signature": hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()[
            :16
        ],
        "chainLengths": counts,
        "leds": rows,
        "stations": stations,
        "routes": lines,
        "order": order,
        "legs": paths,
        "unassigned": leftovers,
    }
    return meta


if __name__ == "__main__":
    if len(sys.argv) == 1:
        src = ROOT / "tools/inputs"
        data = create(src, src / "layout.rail.json", src / "MEL-trackBlocks.kml")
        index = {(c, j): "D" + str(b) for _, _, b, c, j, *etc in data["leds"]}
        with (src / "data-connections.csv").open(encoding="utf-8-sig") as records:
            links = list(csv.DictReader(records))
        assert len(links) == 2565 and len({r["Net"] for r in links}) == 2565
        # Interposed LEDs retain pre-existing net labels. A suffix is not an address.
        manifest = read(src / "led-manifest.json")["leds"]
        outputs = {v["dout"]: v for v in manifest}
        inputs = {v["din"]: v for v in manifest}
        assert len(inputs) == len(outputs) == len(manifest)
        assert set(outputs) & set(inputs) == {r["Net"] for r in links}
        for r in links:
            driver, sink = outputs[r["Net"]], inputs[r["Net"]]
            c, j = driver["channel"], driver["index"]
            assert (sink["channel"], sink["index"]) == (c, j + 1)
            assert (index[c, j], index[c, j + 1]) == (r["From_DOUT_pad_1"], r["To_DIN_pad_4"])
        print("Checked all 2565 LED-to-LED data connections.")
    else:
        data = create(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    if data["unassigned"]:
        raise ValueError("Unassigned LED positions found")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data/board.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf8")
