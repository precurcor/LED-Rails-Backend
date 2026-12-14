"""No live credentials needed. Test the self-contained day against the local backend."""

import base64
import datetime as dt
import struct
import json
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network import Network
from rail import Engine, MEL
from server import wire, select_state


class Trap:
    revision = 0

    def snapshot(self, *args):
        raise AssertionError("Timetable preview queried a live feed")


class TestDay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(Network(), Trap())
        html = (ROOT / "Victorian-Tracker-Studio.html").read_text(encoding="utf-8")
        cls.demo = json.loads(html.split("const demo=", 1)[1].split(";const font=", 1)[0])
        cls.day = cls.demo["day"]
        cls.anchor = dt.datetime.strptime(cls.day["date"], "%Y%m%d").replace(
            hour=14, minute=59, second=55, tzinfo=MEL
        )

    def test_sample_anchors_match_bundled_positions(self):
        self.assertEqual(len(self.day["frames"]), 96)
        self.assertEqual(self.demo["pages"], self.day["frames"][34][1])
        for slot, (count, pages) in enumerate(self.day["frames"]):
            s = select_state(self.engine, "LIL", "LIL", at=self.anchor, quarter=slot * 15, step=10)
            clock = "%02d:%02d" % (slot // 4, slot % 4 * 15)
            self.assertEqual((s["quarter"], s["clock"], s["day"]), (slot * 15, clock, self.demo["date"]))
            self.assertEqual(set(s["sources"].values()), {"SCHEDULE"})
            self.assertFalse(s["alerts"])
            self.assertTrue(s["calendar"])
            self.assertEqual(len(s["trains"]), count)
            self.assertEqual(json.loads(json.dumps(s["pages"])), pages)
            for j in range(len(pages)):
                payload = wire(s, j)
                self.assertLessEqual(len(payload), 6100)
                self.assertEqual(
                    payload.splitlines()[0].decode().split("|")[5:7], [clock, "Q" + str(slot * 15) + "@0T"]
                )

    def test_pid_service_days_and_platform(self):
        for k, p in [("LIL", ""), ("FSS", "1"), ("FSS", ""), ("BEG", "2")]:
            line = "BEG" if k == "BEG" else "LIL"
            for slot in [0, 1, 34, 72, 95]:
                now = slot * 900
                s = select_state(self.engine, line, k, p, at=self.anchor, quarter=slot * 15, step=10)
                rows = [
                    (
                        seconds,
                        self.day["labels"][dest],
                        platform,
                        "%02d:%02d" % (minutes // 60, minutes % 60),
                    )
                    for seconds, platform, dest, nxt, minutes in self.day["events"][k]
                    if now - 20 <= seconds <= now + 28800 and (not p or p == platform)
                ]
                self.assertEqual(len(s["departures"]), min(3, len(rows)))
                # Simultaneous services can be ordered differently in SQLite.
                for d, row in zip(s["departures"], rows):
                    self.assertFalse(d["live"])
                    self.assertEqual(d["minutes"], max(0, (row[0] - now + 30) // 60))
                    self.assertIn((row[0], d["dest"], d["platform"], d["time"]), rows)

    def test_movement_stream(self):
        stream = self.day["movements"]
        data = base64.b64decode(stream["data"], validate=True)
        self.assertEqual((stream["count"], stream["step"], stream["checkpoint"]), (8640, 10, 128))
        pos = 0
        scene = {}
        max_wire = max_lit = max_trains = max_hidden = suppressed = max_reduced = limited = 0
        for index in range(stream["count"]):
            ms = index * 10_000
            cursor, count, hidden, reduced, size = struct.unpack_from("<IHHHH", data, pos)
            pos += 12
            self.assertEqual(cursor, ms)
            if index % stream["checkpoint"] == 0:
                scene.clear()
            for _ in range(size):
                offset, r, g, b = struct.unpack_from("<HBBB", data, pos)
                pos += 5
                self.assertLess(offset, 2573)
                if r or g or b:
                    scene[offset] = [r, g, b]
                else:
                    del scene[offset]
            detents = index - 510 * 6
            expected = select_state(self.engine, "LIL", "LIL", at=self.anchor,
                                    quarter=510, event=detents, step=10)
            clock = "%02d:%02d:%02d" % (index // 360, index // 6 % 60, index % 6 * 10)
            self.assertEqual((expected["eventCursor"], expected["eventIndex"], expected["eventTime"]),
                             (ms, index, clock))
            self.assertEqual(len(expected["trains"]), count)
            self.assertEqual(len(expected["visibility"]["hidden"]), hidden)
            self.assertEqual(expected["visibility"]["reduced"], reduced)
            self.assertEqual(dict(expected["pages"][0]), scene)
            packet = wire(expected)
            self.assertLessEqual(len(packet), 6100)
            self.assertIn(f"|{clock[:5]}|Q510@{detents}T|".encode(), packet.splitlines()[0])
            self.assertEqual(packet[-11:], ("Z|%08x\n" % zlib.crc32(packet[:-11])).encode())
            max_wire = max(max_wire, len(packet))
            max_lit = max(max_lit, len(scene))
            max_trains = max(max_trains, count)
            max_hidden = max(max_hidden, hidden)
            suppressed += hidden > 0
            max_reduced = max(max_reduced, reduced)
            limited += reduced > 0
        self.assertEqual(pos, len(data))
        print(f"Portable parity {stream['count']} scenes on {self.day['date']}, "
              f"peaks {max_trains} trains, {max_lit} lit, {max_wire} bytes for LIL/all, "
              f"power guard hid up to {max_hidden} positions across {suppressed} scenes, "
              f"reduced colours for up to {max_reduced} positions across {limited} scenes")

    def test_turn_and_reverse(self):
        def frame(n):
            return select_state(self.engine, "LIL", "LIL", at=self.anchor, quarter=510, event=n, step=10)

        before, current, after = frame(-1), frame(0), frame(1)
        for n, clock in [(-1, "08:29:50"), (0, "08:30:00"), (1, "08:30:10"),
                         (6, "08:31:00"), (-6, "08:29:00"), (-3061, "23:59:50"),
                         (5580, "00:00:00"), (8640, "08:30:00")]:
            scene = frame(n)
            index = (510 * 6 + n) % 8640
            self.assertEqual(scene["eventIndex"], index)
            self.assertEqual(scene["eventCount"], 8640)
            self.assertEqual(scene["eventCursor"], index * 10_000)
            self.assertEqual(scene["eventTime"], clock)
            self.assertEqual(scene["clock"], clock[:5])
        self.assertEqual(frame(0), current)
        for n, state in [(-1, before), (0, current), (1, after)]:
            self.assertIn(f"|Q510@{n}T|".encode(), wire(state))
            self.assertEqual(len(state["pages"]), 1)
        for invalid in (True, "3", 0.1, -2000001, 2000001):
            self.assertRaises(ValueError, frame, invalid)

    def test_spring_clock_gap_is_labelled(self):
        skip = dt.datetime(2026, 10, 4, tzinfo=MEL)
        state = select_state(self.engine, "LIL", "LIL", at=skip, quarter=119, event=6, step=10)
        self.assertEqual(state["eventTime"], "02:00:00")
        self.assertTrue(state["dstGap"])
        self.assertEqual(state["pages"], [[]])
        self.assertFalse(state["departures"])
        self.assertIn(b"|02:00|X119@6T|", wire(state))

    def test_invalid_cursor(self):
        for q in [-1, 1440, 3.5, True, "5"]:
            with self.assertRaises(ValueError):
                select_state(self.engine, "LIL", "LIL", at=self.anchor, quarter=q)

    def test_expired_day_does_not_impersonate_live(self):
        s = select_state(self.engine, "LIL", "LIL", at=self.anchor + dt.timedelta(days=1000), quarter=1170, step=10)
        self.assertFalse(s["calendar"])
        self.assertFalse(s["trains"])
        self.assertIn(b"|19:30|X1170@0T|", wire(s))


if __name__ == "__main__":
    unittest.main()
