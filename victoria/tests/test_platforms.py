"""R9 platform evidence. Includes deliberately unmapped and shared positions."""

import csv, unittest, sys, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network import Network
from rail import Engine


class Platforms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = Network()
        cls.s = cls.g.st
        cls.led = cls.g.net["leds"]

    def test_platform_identity(self):
        self.assertEqual(len(self.s), 322)
        self.assertEqual(sum(len(s["inventory"]) for s in self.s.values()), 524)
        self.assertEqual(sum(len(s["booked"]) for s in self.s.values()), 494)
        self.assertEqual(sum(not s["platforms"] for s in self.s.values()), 95)
        for k, s in self.s.items():
            for stop, (p, x, y) in s["inventory"].items():
                self.assertEqual(p, s["stopCodes"][stop])
                self.assertIn(p, s["platforms"])
                self.assertEqual(self.g.anchor(k, stop), s["platformLED"][p])
            for p, i in s["platformLED"].items():
                if i is None:
                    self.assertNotIn(p, s["booked"])
                else:
                    self.assertIn(i, s["leds"])
            self.assertFalse(set(s["booked"]) - set(s["platforms"]))
            self.assertNotIn("Estimated by order", s["basis"].values())

    def test_every_numbered_call(self):
        db = sqlite3.connect(Engine(self.g).db)
        try:
            total = 0
            for k, stop, p, count in db.execute(
                "select st,stop,p,count(*) from calls where p<>'' group by st,stop,p"
            ):
                self.assertEqual(self.s[k]["stopCodes"][stop], p)
                self.assertIn(self.g.anchor(k, stop), self.s[k]["leds"])
                total += count
            self.assertEqual(total, 770869)
        finally:
            db.close()

    def test_reference_and_track(self):
        def index(k, p):
            return self.s[k]["platformLED"][str(p)]

        def blocks(k):
            return [
                self.led[i][2] if i is not None else None for i in self.s[k]["platformLED"].values()
            ]

        self.assertEqual(blocks("SSS"), [None] * 7 + list(range(1408, 1399, -1)))
        self.assertEqual(blocks("RWD"), [203, 204, 205])
        self.assertEqual(blocks("CLO"), [1057, 5368])
        self.assertEqual(blocks("FSY"), list(range(830, 836)))
        self.assertEqual(blocks("BBH"), [None, 745, 746])
        self.assertEqual(blocks("HKN"), [416, 417, 418, 419])
        self.assertEqual(blocks("RMD"), list(range(100, 110)))
        self.assertEqual(blocks("FKN"), [691, 692, 692])
        for a, b in [("BMS", "CLO"), ("CLO", "RXP"), ("HTD", "RWD")]:
            for p in (1, 2):
                self.assertIn(
                    [index(a, p), index(b, p)],
                    [w["ends"] for w in self.g.legs[a + "-" + b]["walks"]],
                )
        self.assertEqual(self.s["CLO"]["kea"]["2"], [1058])

    def test_audit_roundtrip(self):
        with (ROOT / "data/platform-audit.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 527)
        for r in rows:
            i = self.s[r["Code"]]["platformLED"][r["Platform"]]
            if i is None:
                self.assertEqual(r["R9 LED"], "")
            else:
                d, c, j, b = self.led[i][2:6]
                self.assertEqual(
                    [r["R9 LED"], r["Chain"], r["Index from 0"], r["Bank"]],
                    ["D" + str(d), str(c), str(j), str(b)],
                )
