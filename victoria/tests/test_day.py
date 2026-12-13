"""No live credentials needed. Test the self-contained day against the local backend."""

import datetime as dt
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network import Network
from rail import Engine, MEL
from server import wire


class Trap:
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

    def test_all_quarters_match_bundled_positions(self):
        self.assertEqual(len(self.day["frames"]), 96)
        self.assertEqual(self.demo["pages"], self.day["frames"][34][1])
        for slot, (count, pages) in enumerate(self.day["frames"]):
            s = self.engine.state("LIL", "LIL", at=self.anchor, quarter=slot)
            clock = "%02d:%02d" % (slot // 4, slot % 4 * 15)
            self.assertEqual((s["quarter"], s["clock"], s["day"]), (slot, clock, self.demo["date"]))
            self.assertEqual(set(s["sources"].values()), {"SCHEDULE"})
            self.assertFalse(s["alerts"])
            self.assertTrue(s["calendar"])
            self.assertEqual(len(s["trains"]), count)
            self.assertEqual(json.loads(json.dumps(s["pages"])), pages)
            for j in range(len(pages)):
                payload = wire(s, j)
                self.assertLessEqual(len(payload), 6100)
                self.assertEqual(
                    payload.splitlines()[0].decode().split("|")[5:7], [clock, "Q" + str(slot)]
                )

    def test_pid_service_days_and_platform(self):
        for k, p in [("LIL", ""), ("FSS", "1"), ("FSS", ""), ("BEG", "2")]:
            line = "BEG" if k == "BEG" else "LIL"
            for slot in [0, 1, 34, 72, 95]:
                now = slot * 900
                s = self.engine.state(line, k, p, at=self.anchor, quarter=slot)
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

    def test_invalid_cursor(self):
        for q in [-1, 96, 3.5, True, "5"]:
            with self.assertRaises(ValueError):
                self.engine.state("LIL", "LIL", at=self.anchor, quarter=q)

    def test_expired_day_does_not_impersonate_live(self):
        s = self.engine.state("LIL", "LIL", at=self.anchor + dt.timedelta(days=1000), quarter=78)
        self.assertFalse(s["calendar"])
        self.assertFalse(s["trains"])
        self.assertIn(b"|19:30|X78|", wire(s))


if __name__ == "__main__":
    unittest.main()
