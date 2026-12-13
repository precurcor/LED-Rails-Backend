"""In-memory feed connection. Requests go only to the official HTTPS endpoints.
All network results are generation-checked so switching to timetable discards
pending responses and previously supplied credentials.
"""

import math, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

BASE = "https://api.opendata.transport.vic.gov.au/opendata/public-transport/gtfs/realtime/v1"
KINDS = ("vehicle-positions", "trip-updates", "service-alerts")
MODES = {1: "vline", 2: "metro"}
REQUESTS = [(2, KINDS[0]), (1, KINDS[0]), (2, KINDS[1]), (1, KINDS[1]), (2, KINDS[2])]
STALE = 120


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None


def read_feed(pair, secret):
    mode, kind = pair
    if pair not in REQUESTS:
        raise ValueError("Unknown service")
    headers = {"KeyID": secret, "Accept": "application/x-protobuf, application/octet-stream"}
    # The individual Metro OpenAPI specs also declare this gateway header.
    if mode == 2:
        headers["Ocp-Apim-Subscription-Key"] = secret
    req = Request(f"{BASE}/{MODES[mode]}/{kind}", headers=headers)
    with build_opener(NoRedirect()).open(req, timeout=10) as res:
        data = res.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024:
            raise ValueError("Response too large")
        return data


def alert_payload(msg, now):
    active = {}
    for e in msg.entity:
        if e.is_deleted or not e.HasField("alert"):
            continue
        a = e.alert
        if a.active_period and not any(
            (not p.start or p.start <= now) and (not p.end or now < p.end) for p in a.active_period
        ):
            continue
        labels = list(a.header_text.translation)
        title = next(
            (q.text for q in labels if q.language.startswith("en")),
            labels[0].text if labels else "",
        )
        if not title:
            continue
        active[e.id] = dict(
            title=title[:240],
            stops=[item.stop_id for item in a.informed_entity if item.stop_id],
            lines=[item.route_id for item in a.informed_entity if item.route_id],
        )
    return active


def decode(raw, kind, now):
    from rail import decode as parser

    return parser(raw, kind, now)


class Feeds:
    def __init__(self, key="", reader=None):
        self.key = key
        self.reader = reader or read_feed
        self.cache = {}
        self.errors = {}
        self.lock = threading.RLock()
        self.revision = 0
        self.wake = threading.Event()
        self.fetching = False
        self.last = -1e9

    def select(self, key=""):
        with self.lock:
            self.revision += 1
            self.key = key
            self.cache.clear()
            self.errors.clear()
            self.wake.set()

    def fetch(self, job):
        pair, key, rev = job
        try:
            sample = decode(self.reader(pair, key), pair[1], time.time())
            reason = None
        except Exception as exc:
            reason = (
                str(exc.code)
                if isinstance(exc, HTTPError)
                else (
                    "stale or invalid feed"
                    if isinstance(exc, ValueError)
                    else "connection or decoding error"
                )
            )
        with self.lock:
            if rev != self.revision:
                return
            if reason:
                self.errors[pair] = reason
                if reason in ("401", "403"):
                    self.cache.pop(pair, None)
            else:
                self.cache[pair] = sample
                self.errors.pop(pair, None)

    def cycle(self):
        with self.lock:
            if not self.key or self.fetching:
                return
            self.fetching = True
            self.last = time.monotonic()
            jobs = [(p, self.key, self.revision) for p in REQUESTS]
        try:
            with ThreadPoolExecutor(5) as pool:
                list(pool.map(self.fetch, jobs))
        finally:
            with self.lock:
                self.fetching = False
                if len(self.errors) == len(REQUESTS) and all(
                    v in ("401", "403") for v in self.errors.values()
                ):
                    self.key = ""

    def run(self):
        while True:
            with self.lock:
                self.wake.clear()
                delay = max(0, 20 - (time.monotonic() - self.last)) if self.key else None
            if delay is None or delay > 0:
                self.wake.wait(delay)
            else:
                self.cycle()

    def snapshot(self, now):
        with self.lock:
            return {k: v for k, v in self.cache.items() if -30 <= now - v[0] <= STALE}

    def status(self):
        with self.lock:
            now = time.time()
            feeds = []
            for pair in REQUESTS:
                stamp, records = self.cache.get(pair, (0, {}))
                age = max(0, round(now - stamp)) if stamp else None
                status = self.errors.get(pair) or (
                    "ok"
                    if stamp and age <= STALE
                    else "stale" if stamp else "waiting" if self.key else "off"
                )
                feeds.append(
                    dict(
                        mode=MODES[pair[0]],
                        kind=pair[1],
                        count=len(records),
                        status=status,
                        age=age,
                    )
                )
            return dict(
                keyConfigured=bool(self.key),
                feeds=feeds,
                mode="live" if self.key or self.errors else "timetable",
                pending=self.fetching,
                wait=max(0, math.ceil(20 - (time.monotonic() - self.last))) if self.key else 0,
            )
