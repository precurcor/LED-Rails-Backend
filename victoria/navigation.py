"""End destinations, station positions and complete paths, shared by Studio and the controller."""

import math, hashlib, json
from refresh import load

DIAL = "LIL BEG ALM GWY BDE CBE STY SHM WIL WER WBL ART MBY SWL ECH RCE SNH ABY UFD MDD HBE".split()


from tools.platforms import resolve


def profiles(n):
    # A service can skip an outer terminal, a station or a whole city approach.
    # Follow printed branches for the selector and keep feed routes separate.
    service = n["routes"]
    result = {}
    for k in DIAL:
        legs = service[k]["paths"][0][:]
        if k == "UFD":
            legs = ["FSS-SSS"] + legs[legs.index("SSS-NME") :]
        if k == "STY":
            frank = service["FKN"]["paths"][0]
            legs = ["FSS-RMD"] + frank[frank.index("RMD-SYR") :] + legs
        if k == "ECH":
            # Expose the Sunbury tunnel approach without a new dial entry.
            tunnel = service["SUY"]["paths"][0]
            legs = tunnel[: tunnel.index("SKN-FSY")] + legs[legs.index("SKN-FSY") :]
        route = [n["legs"][x]["a"] for x in legs] + [n["legs"][legs[-1]]["b"]]
        assert all(n["legs"][q]["b"] == route[i + 1] for i, q in enumerate(legs))
        assert len(route) == len(set(route)) and route[-1] == service[k]["terminal"]
        result[k] = dict(
            name=service[k]["name"],
            regional=service[k]["regional"],
            legs=legs,
            select=route,
            color=service[k]["color"],
            rgb=service[k]["rgb"],
        )
    return result


def pick_plan(net, path, start=None, end=None, manual=None, via=None):
    """Dynamic programming over ports. Only complete traces can be taken inside a section.
    Costs are lexicographic: satisfy real junctions, then station matches, then visual smoothness.
    """
    previous = {}
    for j, (k, rev) in enumerate(path):
        leg = net["legs"][k]
        items = leg["walks"]
        preferred = leg["default"][int(rev)]
        forced = (manual or {}).get(k, {}).get("r" if rev else "f")
        current = {}
        for idx, w in enumerate(items):
            # A local correction cannot force a train across a disconnected junction.
            conflict = bool(forced and forced["ids"] != w["ids"])
            pin, pout = w["ports"][:: (-1 if rev else 1)]
            from_led, to_led = w["ends"][:: (-1 if rev else 1)]
            mismatch = int(j == 0 and start is not None and start != from_led) + int(
                j + 1 == len(path) and end is not None and end != to_led
            )
            if via and j in via:
                mismatch += int(from_led != via[j])
            if conflict:
                mismatch += len(path) + 2
            cost = (
                10 * w["ends"].count(None)
                + abs(pin - pout) * 0.03
                + w["mm"] * 0.01
                + int(idx != preferred) * 0.45
            )
            pool = previous if j else {pin: ((0, 0, 0), [])}
            for prior, (scores, chosen) in pool.items():
                rank = (
                    scores[0] + int(prior != pin),
                    scores[1] + mismatch,
                    scores[2] + cost + abs(pin - prior),
                )
                if pout not in current or rank < current[pout][0]:
                    current[pout] = (rank, chosen + [idx])
        if not current:
            raise ValueError("No valid track in " + k)
        previous = current
    return min(previous.values()) if path else ((0, 0, 0), [])


def defaults(net, tracks):
    for k, g in net["legs"].items():
        w = g["walks"] = tracks[k]
        # Both directions have actual terminal LEDs where available. Always skip branch-only nodes.
        g["default"] = [
            min(
                range(len(w)),
                key=lambda i: (
                    w[i]["ends"].count(None),
                    sum(
                        abs(
                            w[i]["ports"][j]
                            - net["leds"][net["stations"][g[side]]["leds"][-1 if rev else 0]][6]
                        )
                        for j, side in enumerate(("a", "b"))
                    ),
                    w[i]["mm"],
                ),
            )
            for rev in (False, True)
        ]
        g.pop("tracks", None)
    # Flinders Street 1 has a real lane to Southern Cross 9. The feed supplies no Southern Cross 1.
    for k in ("FSS-SSS", "SSS-FSS"):
        leg = net["legs"][k]
        pair = [
            net["stations"]["FSS"]["platformLED"].get("1"),
            net["stations"]["SSS"]["platformLED"].get("9"),
        ]
        if k == "SSS-FSS":
            pair.reverse()
        choices = [(w["mm"], i) for i, w in enumerate(leg["walks"]) if w["ends"] == pair]
        if choices:
            leg["default"][int(k == "SSS-FSS")] = min(choices)[1]


def build_navigation(n, budget, thin, edits=None):
    manual = (edits or {}).get("stops", {})
    for k, s in n["stations"].items():
        resolve(k, s, n["leds"], manual.get(k))
    # A number of early/late trains bypass the Northern Loop entirely.
    for key in ("CGB", "UFD"):
        paths = n["routes"][key]["paths"]
        if ["FSS-SSS"] not in paths:
            paths.append(["FSS-SSS"])
    n["order"] = DIAL[:]
    defaults(n, load("tracks.json"))
    n["dial"] = profiles(n)
    used = set()
    for k, q in n["dial"].items():
        cols = sum(bool(c) for c in q["rgb"])
        step = [(leg, False) for leg in q["legs"]]
        score, q["choice"] = pick_plan(n, step)
        q["walk"] = []
        q["breaks"] = []
        lastpin = None
        for j, (leg, p) in enumerate(zip(q["legs"], q["choice"])):
            w = n["legs"][leg]["walks"][p]
            if lastpin is not None and lastpin != w["ports"][0]:
                q["breaks"].append(q["select"][j])
            lastpin = w["ports"][1]
            for i in w["ids"]:
                if not q["walk"] or q["walk"][-1] != i:
                    q["walk"].append(i)
        core = []
        for s in q["select"]:
            opts = n["stations"][s]["leds"]
            core.append(next((i for i in q["walk"] if i in opts), opts[0]))
        mid = [i for i in q["walk"] if i not in core]
        paint = core[:]
        for bank, limit in enumerate(budget, 1):
            room = limit // cols - sum(n["leds"][i][5] == bank for i in core)
            if room < 0:
                raise ValueError("Station lighting budget exceeded for " + k)
            paint.extend(thin([i for i in mid if n["leds"][i][5] == bank], room))
        if q["breaks"]:
            raise ValueError("Non-contiguous dial route " + k + str(q["breaks"]))
        q["paint"] = list(dict.fromkeys(paint))
        used.update(q["select"])
    missing = set(n["stations"]) - used
    if missing != {"CARLSRUHE"}:
        raise ValueError("Station access regression: " + str(missing))
    n["benchOnly"] = sorted(
        set(range(len(n["leds"])))
        - {i for leg in n["legs"].values() for w in leg["walks"] for i in w["ids"]}
    )
    meta = [
        n["signature"],
        n["order"],
        n["dial"],
        [(k, s["platforms"], s["platformLED"], s["booked"]) for k, s in n["stations"].items()],
    ]
    n["catalog"] = hashlib.sha256(json.dumps(meta, separators=(",", ":")).encode()).hexdigest()[:16]
    return n
