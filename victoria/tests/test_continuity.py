"""Station, switch and full-trip checks from R10 inputs, with synthetic API fixtures."""

import unittest, sys, sqlite3, time, json, threading, urllib.request, urllib.error, collections
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.tracks import graph
from tools.patterns import patterns
from network import Network, validate, default_edits
from rail import Engine, Feeds, decode, KINDS
from server import Handler, ThreadingHTTPServer
from feeds_v2 import REQUESTS, read_feed
from google.transit import gtfs_realtime_pb2 as rt


class TestConnections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = Network()
        cls.n = cls.g.net

    def test_explicit_ports(self):
        _, _, edges, links, station, nodes, port = graph()
        m = 0
        allLights = set()
        for k, g in self.g.legs.items():
            for w in g["walks"]:
                m += 1
                here = (self.g.st[g["a"]]["node"], w["ports"][0])
                ids = [nodes[here]] if here in nodes else []
                for t, (signed, lane) in enumerate(w["steps"]):
                    index = abs(signed) - 1
                    e = edges[index]
                    pins = e["lanes"][lane]
                    source, dest = (e["a"], pins[0]), (e["b"], pins[1])
                    if signed < 0:
                        source, dest = dest, source
                    self.assertEqual(here, source, (k, e["id"], lane))
                    points = next(
                        p
                        for end, j, l, sign, p in links[here]
                        if j == index and l == lane and end == dest
                    )
                    ids.extend(points)
                    here = dest
                    if here in nodes:
                        ids.append(nodes[here])
                    if t + 1 < len(w["steps"]):
                        self.assertNotIn(here[0], station)
                self.assertEqual(here, (self.g.st[g["b"]]["node"], w["ports"][1]))
                self.assertEqual(ids, w["ids"])
                self.assertEqual(len(ids), len(w["t"]))
                self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(all(0 <= a < b <= 1 for a, b in zip(w["t"], w["t"][1:])))
                self.assertTrue(all((b - a) > 0.001 for a, b in zip(w["t"], w["t"][1:])))
                allLights.update(ids)
        self.assertEqual((len(self.g.legs), m, len(allLights)), (332, 1331, 2570))
        self.assertEqual(
            {self.n["leds"][i][2] for i in set(range(2573)) - allLights}, {1432, 5401, 4666}
        )

    def test_logical_index(self):
        from tools.index_runs import build

        table = build(self.n, write=False)
        flat = [i for run in table["runs"] for i in run["ids"]]
        self.assertEqual(sorted(flat), list(range(2573)))
        self.assertEqual([table["index"][i][1] for i in flat], list(range(1, 2574)))
        allowed = set()
        source = collections.defaultdict(set)
        dest = collections.defaultdict(set)
        for g in self.g.legs.values():
            for w in g["walks"]:
                ids = w["ids"]
                allowed.update(zip(ids, ids[1:]))
                if w["ends"][0] is None:
                    source[g["a"], w["ports"][0]].add(ids[0])
                if w["ends"][1] is None:
                    dest[g["b"], w["ports"][1]].add(ids[-1])
        for port, entry in dest.items():
            allowed.update((i, j) for i in entry for j in source[port])
        for run in table["runs"]:
            seq = run["ids"]
            self.assertTrue(all((i, j) in allowed for i, j in zip(seq, seq[1:])))

    def test_all_slider_steps(self):
        # All 664 defaults at every slider detent. Accumulate consecutive changes only.
        for k, g in self.g.legs.items():
            for r in (False, True):
                seen = []
                w = g["walks"][g["default"][r]]
                for j in range(1001):
                    t = (1000 - j if r else j) / 1000
                    i = self.g.place(k, t, r)
                    if not seen or i != seen[-1]:
                        seen.append(i)
                self.assertEqual(seen, w["ids"][:: -1 if r else 1], (k, r))
        self.assertEqual(self.g.place("FSS-SSS", 0.821), 2429)
        self.assertEqual(
            self.g.legs["ERM-BLY"]["walks"][self.g.legs["ERM-BLY"]["default"][1]]["ids"][::-1],
            [41, 37, 33, 29, 25],
        )
        self.assertEqual(
            self.g.legs["FSS-SSS"]["walks"][self.g.legs["FSS-SSS"]["default"][0]]["ids"],
            [2507, 2421, 2422, 2423, 2429, 2446],
        )

    def test_all_trip_patterns(self):
        count = total = 0
        conflicts = collections.Counter()
        with sqlite3.connect(Engine(self.g).db) as con:
            for line, calls in patterns(con):
                count += 1
                total += len(calls)
                segments, lamps, mismatch = self.g.itinerary(line, calls)
                self.assertEqual(len(segments), len(calls) - 1)
                previous = None
                for j, segment in enumerate(segments):
                    self.assertEqual(self.g.interpolate(segment, 0), lamps[j])
                    self.assertEqual(self.g.interpolate(segment, 1), lamps[j + 1])
                    for (key, rev), idx in segment:
                        g = self.g.legs[key]
                        w = g["walks"][idx]
                        first = (g["b" if rev else "a"], w["ports"][rev])
                        if previous is not None:
                            self.assertEqual(first, previous)
                        previous = (g["a" if rev else "b"], w["ports"][not rev])
                for j, (st, stop) in enumerate(calls):
                    lamp = lamps[j]
                    hint = self.g.anchor(st, stop)
                    self.assertIn(lamp, self.g.st[st]["leds"])
                    self.assertEqual(j in mismatch, hint is not None and hint != lamp)
                    if j in mismatch:
                        conflicts[st] += 1
        self.assertEqual((count, total), (811, 13359))
        self.assertEqual(conflicts, {})

    def test_stop_platforms(self):
        self.assertEqual(sum(len(s["platforms"]) for s in self.g.st.values()), 527)
        shared = {}
        for k, s in self.g.st.items():
            for p in s["platforms"]:
                if s["platformLED"][p] is not None:
                    self.assertIn(s["platformLED"][p], s["leds"])
                else:
                    self.fail((k, p, "unassigned"))
            if s["shared"]:
                shared[k] = s["shared"]
        self.assertEqual(shared, dict(FSS=["10", "12", "13"], BBH=["1", "2"], SSS=list("12345678")))

    def test_neighbour_lane_injection(self):
        e = default_edits(self.n)
        e["sections"]["ERM-BLY"] = {"r": dict(ids=[22, 29, 33, 37, 38], t=[0, 0.23, 0.46, 0.7, 1])}
        self.assertRaises(ValueError, validate, self.n, e)


class TestLive(unittest.TestCase):
    def fake(self, pair, secret):
        msg = rt.FeedMessage()
        msg.header.gtfs_realtime_version = "2.0"
        msg.header.timestamp = int(time.time())
        e = msg.entity.add()
        e.id = "fixture"
        if pair[1] == KINDS[0]:
            e.vehicle.position.latitude = -37.918
            e.vehicle.position.longitude = 145.355
            e.vehicle.trip.route_id = "aus:vic:vic-02-BEG:"
        elif pair[1] == KINDS[1]:
            e.trip_update.trip.trip_id = "test"
            e.trip_update.delay = 60
        else:
            e.alert.header_text.translation.add().text = "Test service alert"
        return msg.SerializeToString()

    def test_five_and_clear(self):
        f = Feeds("fixture", self.fake)
        f.cycle()
        h = f.status()
        self.assertEqual(len(h["feeds"]), 5)
        self.assertTrue(all(a["status"] == "ok" and a["count"] == 1 for a in h["feeds"]))
        self.assertEqual(
            f.snapshot(time.time())[2, KINDS[2]][1]["fixture"]["title"], "Test service alert"
        )
        old = f.revision
        f.select()
        f.fetch((REQUESTS[0], "fixture", old))
        self.assertFalse(f.snapshot(time.time()))
        self.assertFalse(f.status()["keyConfigured"])
        self.assertTrue(all(a["status"] == "off" for a in f.status()["feeds"]))

    def test_rejected_and_partial(self):
        def reject(pair, key):
            raise urllib.error.HTTPError("fixture", 401, "", {}, None)

        f = Feeds("temporary", reject)
        f.cycle()
        self.assertTrue(f.key)
        self.assertTrue(all(a["retryIn"] >= 299 for a in f.status()["feeds"]))
        self.assertTrue(all(a["status"] == "401" for a in f.status()["feeds"]))
        f.select("different")
        f.reader = lambda p, k: self.fake(p, k) if p[0] == 2 else b"bad"
        f.cycle()
        self.assertEqual(len(f.snapshot(time.time())), 3)
        self.assertNotIn("different", json.dumps(f.status()))

    def test_local_control(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        f = Feeds(reader=self.fake)
        http.engine = Engine(Network(), f)
        http.secret = b""
        root = "http://127.0.0.1:" + str(http.server_port)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def post(mode, origin=root, key="synthetic-subscription"):
            data = json.dumps(dict(mode=mode, key=key)).encode()
            req = urllib.request.Request(
                root + "/api/source",
                data=data,
                headers={"Origin": origin, "X-Tracker": "R10", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=4) as res:
                return json.load(res)

        try:
            for _ in range(8):
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    post("live", "https://example.org")
                self.assertEqual(rejected.exception.code, 403)
                rejected.exception.close()
            with self.assertRaises(urllib.error.HTTPError) as invalid:
                post("live", root, "")
            self.assertEqual(invalid.exception.code, 400)
            invalid.exception.close()
            self.assertFalse(f.key)
            self.assertTrue(post("live")["keyConfigured"])
            f.cycle()
            with urllib.request.urlopen(root + "/api/health") as res:
                health = res.read()
            self.assertNotIn(b"synthetic-subscription", health)
            self.assertEqual(len(json.loads(health)["feeds"]), 5)
            self.assertFalse(post("timetable")["keyConfigured"])
            self.assertFalse(f.cache)
        finally:
            http.shutdown()
            thread.join()
            http.server_close()

    def test_reconnect_after_gateway_denial(self):
        calls=[]
        def deny(pair,key):
            calls.append(pair)
            raise urllib.error.HTTPError("fixture",403,"",{},None)
        with patch("time.monotonic",return_value=500):
            f=Feeds("temp",deny)
            f.cycle()
            f.cycle()
            self.assertEqual(len(calls),5)
            self.assertTrue(all(x["retryIn"]==300 and x["http"]==403 for x in f.status()["feeds"]))
        f.reader=self.fake
        with patch("time.monotonic",return_value=801):
            f.cycle()
            self.assertTrue(all(x["status"]=="ok" and x["retryIn"]==30 for x in f.status()["feeds"]))

    def test_retry_after_and_bad_payload(self):
        def limit(pair,key):
            if pair==REQUESTS[0]:
                raise urllib.error.HTTPError("fixture",429,"",{"Retry-After":"180"},None)
            if pair==REQUESTS[1]:return b"wrong"
            return self.fake(pair,key)
        f=Feeds("fixture",limit)
        f.cycle()
        a,b,*rest=f.status()["feeds"]
        self.assertEqual((a["http"],a["retryIn"]),(429,180))
        self.assertEqual((b["http"],b["status"]),(200,"invalid"))
        self.assertTrue(all(x["usable"] for x in rest))

    def test_alert_freshness_and_periods(self):
        pair=REQUESTS[-1]
        msg=rt.FeedMessage.FromString(self.fake(pair,"fixture"))
        stamp=msg.header.timestamp
        period=msg.entity[0].alert.active_period.add()
        period.start,period.end=stamp+100,stamp+190
        f=Feeds()
        f.cache[pair]=decode(msg.SerializeToString(),pair[1],stamp)
        self.assertFalse(f.snapshot(stamp)[pair][1])
        self.assertTrue(f.snapshot(stamp+180)[pair][1])
        self.assertFalse(f.snapshot(stamp+190)[pair][1])
        self.assertNotIn(pair,f.snapshot(stamp+601))

    def test_gateway_contract(self):
        with patch("feeds_v2.build_opener") as mock:
            mock.return_value.open.return_value.__enter__.return_value.read.return_value = (
                b"example"
            )
            for p in REQUESTS:
                self.assertEqual(read_feed(p, "temporary"), b"example")
                req = mock.return_value.open.call_args.args[0]
                headers = {k.lower(): v for k, v in req.header_items()}
                self.assertEqual(headers["keyid"], "temporary")
                self.assertNotIn("temporary", req.full_url)
                self.assertEqual(req.host, "api.opendata.transport.vic.gov.au")
                self.assertEqual(req.type, "https")
                self.assertNotIn("ocp-apim-subscription-key", headers)
                self.assertIn("VictorianTrainTracker/",headers["user-agent"])
                self.assertEqual(headers["accept"],"*/*")
                self.assertTrue(
                    req.full_url.endswith("/" + ("metro" if p[0] == 2 else "vline") + "/" + p[1])
                )


if __name__ == "__main__":
    unittest.main()
