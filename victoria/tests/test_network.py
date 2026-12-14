"""Integration and regression tests using the bundled December timetable. No live key needed."""

import unittest, sys, sqlite3, json, datetime as dt, threading, urllib.request, urllib.error, zlib
from pathlib import Path
from google.transit import gtfs_realtime_pb2 as rt

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))
from network import Network, BUDGET, validate, default_edits
from rail import MEL, Engine, Feeds, decode, service_dates, event_for, KINDS, STALE
from server import wire, Handler, ThreadingHTTPServer
from prepare import header

AT = dt.datetime(2026, 12, 14, 8, 30, tzinfo=MEL)
NOW = int(AT.timestamp())


def sample():
    m = rt.FeedMessage()
    m.header.gtfs_realtime_version = "2.0"
    m.header.timestamp = NOW
    return m


def vehicle(m, tag, position, tid="dummy"):
    e = m.entity.add()
    e.id = tid
    v = e.vehicle
    v.trip.route_id = tag
    v.trip.trip_id = tid
    v.position.latitude, v.position.longitude = position
    v.timestamp = NOW
    return v


class TestR10(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = Network()
        cls.engine = Engine(cls.graph)
        cls.db = sqlite3.connect(cls.engine.db)
        cls.n = cls.graph.net

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_address_coverage(self):
        d = self.n
        self.assertEqual(d["signature"], "9f69f59c2ee33318")
        self.assertEqual(
            [r[3:5] for r in d["leds"]],
            [
                [c, j]
                for c, n in enumerate([426, 366, 305, 602, 383, 324, 125, 42], 1)
                for j in range(n)
            ],
        )
        self.assertEqual(sum(q[5] == 1 for q in d["leds"]), 1440)
        self.assertEqual(len({q[2] for q in d["leds"]}), 2573)
        a = {i for s in d["stations"].values() if s["parent"] for i in s["leds"]}
        b = {i for l in d["legs"].values() for _, p in l["slots"] for i in p}
        self.assertEqual(a | b, set(range(2573)))
        self.assertFalse(a & b)
        self.assertEqual(header(d), (ROOT / "firmware/include/Catalog.h").read_text())

    def test_routes_and_stations(self):
        g = self.graph
        self.assertEqual(
            self.n["order"],
            "LIL BEG ALM GWY BDE CBE STY SHM WIL WER WBL ART MBY SWL ECH RCE SNH ABY UFD MDD HBE".split(),
        )
        self.assertEqual(len(g.routes), 31)
        dial = self.n["dial"]
        self.assertEqual(dial["CBE"]["select"][:6], "THL AZC HKN TOR ARM MAL".split())
        self.assertIn("FKN", dial["STY"]["select"])
        self.assertEqual(
            set(g.st) - {st for r in dial.values() for st in r["select"]}, {"CARLSRUHE"}
        )
        self.assertEqual(sum(x["regional"] for x in g.routes.values()), 13)
        self.assertEqual(g.st["MYB"]["name"], "Maryborough")
        self.assertEqual(g.st["MBY"]["name"], "Malmsbury")
        self.assertIn("MYB", g.routes["MBY"]["select"])
        self.assertNotIn("MYB", g.routes["BGO"]["select"])
        self.assertIn("WET", g.routes["GEL"]["select"])
        self.assertFalse(g.st["CARLSRUHE"]["served"])
        self.assertEqual(
            {k for k, s in g.st.items() if not s["served"]}, {"RCE", "SGS", "CARLSRUHE"}
        )
        for k, q in dial.items():
            self.assertFalse(q["breaks"])
            self.assertEqual(len(q["select"]), len(set(q["select"])))
            self.assertTrue(all(set(g.st[st]["leds"]) & set(q["paint"]) for st in q["select"]))
            for bank in (1, 2):
                self.assertLessEqual(
                    sum(self.n["leds"][i][5] == bank for i in q["paint"])
                    * sum(c > 0 for c in q["rgb"]),
                    BUDGET[bank - 1],
                )

    def test_every_express_and_local_pair(self):
        # LEAD includes pairs on trips with non-consecutive stop_sequence numbers.
        rows = self.db.execute("""WITH pairs AS (
        SELECT t,st,lead(st)over(partition by t order by seq) b FROM calls)
        SELECT DISTINCT r,st,b FROM pairs join trips using(t) where b is not null""")
        count = 0
        for r, a, b in rows:
            self.assertIsNotNone(self.graph.between(r, a, b, 0.5), (r, a, b))
            p = self.graph.path(r, a, b)
            self.assertTrue(p)
            self.assertEqual(self.graph.plan(tuple(p))[0][0], 0)
            count += 1
        self.assertGreater(count, 300)
        print("Distinct route and call pairs:", count)

    def test_lanes_and_shapes(self):
        self.assertEqual(sum(q["source"] == "GTFS shape" for q in self.graph.legs.values()), 330)
        self.assertEqual(self.graph.between("BEG", "TCM", "BEG", 0.75, "11121", "11120"), 423)
        self.assertEqual(self.graph.between("BEG", "TCM", "BEG", 0.75, "11121", "11119"), 422)
        for k, q in self.graph.legs.items():
            self.assertTrue(all(0 < f < 1 and ids for f, ids in q["slots"]))
            self.assertTrue(all(a[0] < b[0] for a, b in zip(q["slots"], q["slots"][1:])))
            self.assertTrue(q["walks"])
            for rev in (False, True):
                self.assertEqual(q["default"][int(rev)], self.graph.plan(((k, rev),))[1][0])
            coords = q["geo"][len(q["geo"]) // 2]
            tag = next(iter(self.graph.ends[k]))
            self.assertIsNotNone(self.graph.locate(tag, *coords), k)

    def test_departure_filter(self):
        st = self.engine.state("BEG", "BEG", "2", AT)
        self.assertEqual(st["departures"][0]["time"], "08:31")
        self.assertTrue(all(a["platform"] == "2" and not a["live"] for a in st["departures"]))
        self.assertEqual(self.engine.state("BEG", "BEG", "1", AT)["departures"], [])
        self.assertTrue(self.engine.state("MBY", "MYB", "", AT)["calendar"])
        self.assertFalse(self.engine.state("BEG", "BEG", "", AT.replace(year=2031))["calendar"])
        self.assertRaises(ValueError, self.engine.state, "BEG", "MYB", "", AT)
        self.assertRaises(ValueError, self.engine.state, "MBY", "MYB", "7", AT)

    def test_midnight_dst(self):
        d = AT.replace(hour=0, minute=15)
        self.assertEqual(next(service_dates(d))[2], 24 * 3600 + 900)
        self.assertGreater(len(self.engine.state("BEG", "BEG", "", d)["trains"]), 0)
        for d in [
            dt.datetime(2026, 10, 4, 12, tzinfo=MEL),
            dt.datetime(2027, 4, 4, 12, tzinfo=MEL),
        ]:
            self.assertEqual(list(service_dates(d))[1][2], 43200)

    def test_synthetic_vehicle_feeds_and_expiry(self):
        m = sample()
        v = vehicle(m, "aus:vic:vic-02-BEG:", self.graph.st["FSS"]["geo"], "02-BEG--79-T5-3013")
        v.stop_id = "11213"
        v.current_status = 1
        vehicle(m, "aus:vic:vic-02-BEG:", (-36, 145), "outlier")
        vehicle(m, "aus:vic:vic-02-BEG:", self.graph.st["BEG"]["geo"], "old").timestamp = NOW - 900
        reg = sample()
        w = vehicle(reg, "aus:vic:vic-01-GEL:", self.graph.st["SSS"]["geo"], "01-GEL--6-T0-8723")
        w.stop_id = "20043"
        w.current_status = 1
        feeds = Feeds()
        for mode, msg in [(1, reg), (2, m)]:
            feeds.cache[mode, KINDS[0]] = decode(msg.SerializeToString(), KINDS[0], NOW)
        engine = Engine(self.graph, feeds)
        live = engine.state("BEG", "BEG", "", AT)
        self.assertEqual(live["rejected"], 1)
        self.assertEqual(sorted(t for t in live["trains"] if t[2] == "GPS"),
                         [[2435, "GEL", "GPS"], [2508, "BEG", "GPS"]])
        scheduled = self.engine.state("BEG", "BEG", "", AT)
        self.assertEqual({t["trip"] for t in live["trace"]}, {t["trip"] for t in scheduled["trace"]})
        self.assertEqual(len(live["trains"]), len(scheduled["trains"]))
        self.assertEqual(set(live["sources"].values()), {"MIXED"})
        self.assertEqual(feeds.snapshot(NOW + STALE + 1), {})
        self.assertRaises(ValueError, decode, m.SerializeToString(), KINDS[0], NOW + STALE + 1)
        self.assertEqual(
            set(engine.state("BEG", "BEG", "", AT + dt.timedelta(minutes=5))["sources"].values()),
            {"SCHEDULE"},
        )

    def test_realtime_delays_platform_skip_and_cancel(self):
        day, origin, sec = list(service_dates(AT))[1]
        t, seq, stop = self.db.execute(
            """select c.t,c.seq,c.stop from calls c join trips t using(t) join days d using(s)
        where c.st='BEG' and c.p='2' and c.dep=? and d.d=? and c.pick=1 limit 1""",
            (8 * 3600 + 31 * 60, day),
        ).fetchone()
        m = sample()
        ent = m.entity.add()
        ent.id = "example"
        u = ent.trip_update
        u.trip.trip_id = t
        u.trip.start_date = str(day)
        r = u.stop_time_update.add()
        r.stop_sequence = seq
        r.stop_id = stop
        r.departure.delay = 120
        r.stop_time_properties.assigned_stop_id = "11119"

        def get(p):
            f = {(2, KINDS[1]): decode(m.SerializeToString(), KINDS[1], NOW)}
            return self.engine.departures(self.db, "BEG", p, AT, f)

        first = get("1")[0]
        self.assertEqual(first["time"], "08:33")
        self.assertTrue(first["live"])
        self.assertNotEqual(get("2")[0]["time"], "08:31")
        r.departure.time = NOW + 300
        self.assertEqual(get("1")[0]["minutes"], 5)
        r.schedule_relationship = 1
        self.assertFalse(get("1"))
        r.schedule_relationship = 0
        u.trip.schedule_relationship = 3
        self.assertFalse(get("1"))

    def test_corrections(self):
        e = default_edits(self.n)
        e["stops"]["BEG"] = {"11119": 425}
        tracks = self.graph.legs["TCM-BEG"]["walks"]
        e["sections"]["TCM-BEG"] = {
            d: {k: w[k] for k in ("ids", "t")} for d, w in zip(("f", "r"), tracks[::-1])
        }
        g = Network(edits=e)
        self.assertEqual(g.station("BEG", "11119"), 425)
        self.assertEqual(g.place("TCM-BEG", 0.75), 423)
        self.assertEqual(g.place("TCM-BEG", 0.75, True), 422)
        bad = json.loads(json.dumps(e))
        bad["sections"]["TCM-BEG"]["f"]["t"][1] = 0.99
        self.assertRaises(ValueError, validate, self.n, bad)
        e["stops"]["BEG"]["11119"] = 5
        self.assertRaises(ValueError, validate, self.n, e)
        self.assertRaises(
            ValueError, validate, self.n, {"board": "old", "sections": {}, "stops": {}}
        )

    def test_peak_pages_and_frame_crc(self):
        st = self.engine.state("BEG", "BEG", "", AT)
        visible = set()
        self.assertEqual(len(st["trains"]), 227)
        for p, page in enumerate(st["pages"]):
            for bank in (1, 2):
                ch = sum(bool(a) for i, c in page if self.n["leds"][i][5] == bank for a in c)
                self.assertLessEqual(ch, BUDGET[bank - 1])
            visible.update(i for i, _ in page)
            raw = wire(st, p)
            self.assertLess(len(raw), 6100)
            self.assertEqual(int(raw[-9:-1], 16), zlib.crc32(raw[:-11]))
        self.assertEqual(visible, {i for i, _, _ in st["trains"]})
        print(
            "Peak estimate:",
            len(st["trains"]),
            "trains,",
            len(visible),
            "distinct positions, pages",
            list(map(len, st["pages"])),
        )

    def test_local_http(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.engine = self.engine
        http.secret = b""
        http.fixed_at = AT
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        url = "http://127.0.0.1:%d" % http.server_port
        try:

            def read(s):
                with urllib.request.urlopen(url + s, timeout=6) as r:
                    return r.read()

            self.assertEqual(json.loads(read("/api/health"))["catalog"], self.n["catalog"])
            self.assertEqual(json.loads(read("/api/state?line=BEG&station=BEG"))["station"], "BEG")
            self.assertTrue(read("/frame").startswith(b"V1|"))
            replay = json.loads(read("/api/state?quarter=1439"))
            self.assertEqual(replay["quarter"], 1439)
            self.assertEqual(replay["clock"], "23:59")
            self.assertEqual(read("/frame?quarter=0").split(b"|")[6], b"Q0@0T")
            for anchor, turns, expected in ((0, -1, "23:59:50"), (510, 1, "08:30:10"),
                                            (1439, 6, "00:00:00")):
                query = f"?quarter={anchor}&event={turns}&step=10"
                replay = json.loads(read("/api/state" + query))
                self.assertEqual(replay["eventTime"], expected)
                self.assertEqual(replay["eventIndex"], (anchor*6 + turns) % 8640)
                self.assertEqual(replay["strategy"], "timetable")
                self.assertIn(f"|{expected[:5]}|Q{anchor}@{turns}T|".encode(), read("/frame"+query))
            for s in [
                "/api/state?station=MYB",
                "/frame?platform=99",
                "/frame?page=x",
                "/frame?page=1",
                "/frame?event=1",
                "/frame?event=1&step=10",
                "/frame?quarter=480&event=1",
                "/frame?quarter=480&event=1&step=60",
                "/frame?quarter=480&event=1&step=10.0",
                "/frame?quarter=480&event=2000001&step=10",
                "/frame?quarter=480&event=-2000001&step=10",
                "/frame?strategy=unknown",
                "/frame?quarter=-1",
                "/api/state?quarter=1440",
                "/api/state?quarter=8.5",
                "/frame?quarter=",
                "/data/network.json",
                "/../server.py",
            ]:
                self.assertRaises(urllib.error.HTTPError, read, s)
        finally:
            http.shutdown()
            thread.join()
            http.server_close()


if __name__ == "__main__":
    unittest.main()
