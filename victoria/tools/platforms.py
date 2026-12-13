"""Reconcile the DTP stop inventory with actual R10 station lamps.

A stop ID is never inferred from the order of records, a chain index or a
neighbouring station. Unrepresented platforms have a null lamp.
"""

import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def block_stops():
    mapping = defaultdict(set)
    for place in ElementTree.parse(ROOT / "tools/inputs/MEL-trackBlocks.kml").iterfind(
        ".//{*}Placemark"
    ):
        for text in (place.findtext("{*}description") or "").splitlines():
            m = re.match(r"^\s*(\d+),(.+)", text)
            if m:
                # Some lines list many quoted stop IDs separated by semicolons.
                # Both the block and the stop must belong to the same R10 station.
                mapping[int(m[1])].update(re.findall(r'"(\d+)"', m[2]))
    return mapping


# Fixed to an exact (station, platform, stop ID). A renumbered feed cannot inherit
# the previous platform solely because a similar number appears at that station.
DECISIONS = {
    ("FKN", "2", "11221"): (5502, "R10 upper terminus, branches from D690"),
    ("FKN", "3", "26510"): (692, "Direct continuation towards Stony Point"),
    ("BBH", "1", "14274"): (745, "Shared with P2 by design, no scheduled calls in baseline"),
    ("SSS", "1", "26524"): (1408, "Shared P1–8 by design"),
    ("RWD", "1", "12236"): (203, "Station coordinates and connected track"),
    ("RWD", "2", "12237"): (204, "Station coordinates and connected track"),
    ("CLO", "2", "26504"): (5368, "Only R10 path from Broadmeadows P2 to Roxburgh Park P2"),
    ("FSS", "12", "12202"): (1422, "Shared with the P10 corridor"),
    ("FSS", "13", "12201"): (1422, "Shared with the P10 corridor"),
    ("SSS", "15", "26525"): (1401, "Inferred from western regional pair and station plan"),
    ("SSS", "16", "26526"): (1400, "Inferred from western regional pair and station plan"),
    ("BMS", "3", "26500"): (5361, "Inferred from additional R10 regional track"),
    ("SGS", "1", "15526"): (1008, "Event platform, inferred R10 lamp"),
}
for p in range(2, 8):
    DECISIONS["SSS", str(p), str(22179 + p)] = (1408, "Shared P1–8 by design")
for code, base, first in [("HKN", 416, 14267), ("TOR", 424, 14263), ("ARM", 432, 14259)]:
    for j in (2, 3):
        DECISIONS[code, str(j + 1), str(first + j)] = (
            base + j,
            "Inferred from continuous tracks to Malvern",
        )


def resolve(k, s, leds, manual=None):
    by_ref = {leds[i][2]: i for i in s["leds"]}
    refs = block_stops()
    out = {}
    basis = {}
    s["stopLeds"] = {}
    s["estimate"] = {}
    s["kea"] = {}
    for stop, p in s["stopCodes"].items():
        if not p:
            continue
        candidates = [b for b in by_ref if stop in refs[b]]
        s["kea"][p] = candidates
        rule = DECISIONS.get((k, p, stop))
        if manual and stop in manual:
            i = manual[stop]
            reason = "Manual"
        elif rule:
            ref, reason = rule
            if ref not in by_ref:
                raise ValueError(f"{k} P{p} cannot use D{ref}")
            i = by_ref[ref]
        elif len(candidates) == 1:
            i = by_ref[candidates[0]]
            reason = (
                "Kea stop match" if stop in s.get("inventory", {}) else "Event stop and Kea match"
            )
        elif len(by_ref) == 1 and len(s["platforms"]) == 1:
            i = next(iter(by_ref.values()))
            reason = "Single platform and lamp"
        else:
            i = None
            reason = "Unresolved assignment"
        if i is not None and i not in s["leds"]:
            raise ValueError("Platform outside station")
        if p in out and out[p] != i:
            raise ValueError(f"Ambiguous mapping for {k} platform {p}")
        out[p] = i
        basis[p] = reason
        if i is not None:
            s["stopLeds"][stop] = i
    if set(out) != set(s["platforms"]):
        raise ValueError("Platform inventory mismatch: " + k)
    s["platformLED"] = {p: out[p] for p in s["platforms"]}
    s["basis"] = basis
    s["shared"] = [
        p for p in s["platforms"] if out[p] is not None and list(out.values()).count(out[p]) > 1
    ]
    s["booked"] = s.get("booked", s["platforms"])
