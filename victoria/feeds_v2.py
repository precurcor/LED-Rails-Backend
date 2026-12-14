"""In-memory feed connection. Requests go only to the official HTTPS endpoints.
All network results are generation-checked so switching to timetable discards
pending responses and previously supplied credentials.
"""

import math, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
import ssl, socket
from email.utils import parsedate_to_datetime

POLL = 30
CLIENT = "VictorianTrainTracker/10.2 (desktop; Melbourne)"

BASE = "https://api.opendata.transport.vic.gov.au/opendata/public-transport/gtfs/realtime/v1"
KINDS = ("vehicle-positions", "trip-updates", "service-alerts")
MODES = {1: "vline", 2: "metro"}
REQUESTS = [(2, KINDS[0]), (1, KINDS[0]), (2, KINDS[1]), (1, KINDS[1]), (2, KINDS[2])]
# GTFS Realtime best practices. Alert messages have a slower publication
# cycle than live positions. Re-evaluate their validity at display time.
STALE = 90
ALERT_STALE = 600
def freshness(kind):
    return ALERT_STALE if kind==KINDS[2] else STALE
# One missing poll may follow a partial snapshot. Never keep extending this
# window by restamping the original observation.
BRIDGE_SECONDS = 45


def reconcile(previous, sample, kind, now):
    """Order individual observations as well as full feed headers."""
    if not previous or kind == KINDS[2]:
        return sample
    stamp, incoming = sample
    old_stamp, old = previous
    for identity, value in old.items():
        recorded = value.get("stamp", old_stamp)
        new = incoming.get(identity)
        if new is not None:
            if new.get("stamp", stamp) < recorded and now - recorded <= STALE:
                incoming[identity] = value
        elif not value.get("held") and now - recorded <= BRIDGE_SECONDS:
            incoming[identity] = dict(value, held=True, stamp=recorded)
    return stamp, incoming


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None


def read_feed(pair, secret):
    mode, kind = pair
    if pair not in REQUESTS:
        raise ValueError("Unknown service")
    # The actual gateway accepts KeyId on both modes. Do not put the key
    # in a URL, duplicate it in other headers or forward it to redirects.
    headers = {"KeyId":secret,"Accept":"*/*","User-Agent":CLIENT}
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
        labels = list(a.header_text.translation)
        title = next(
            (q.text for q in labels if q.language.startswith("en")),
            labels[0].text if labels else "",
        )
        if not title:
            continue
        active[e.id] = dict(
            title=title[:240],
            periods=[(p.start,p.end) for p in a.active_period],
            stops=[item.stop_id for item in a.informed_entity if item.stop_id],
            lines=[item.route_id for item in a.informed_entity if item.route_id],
        )
    return active


def decode(raw, kind, now):
    from rail import decode as parser

    return parser(raw, kind, now)


def problem(exc):
    """Safe categories. Never expose response bodies, proxy URLs or headers."""
    if isinstance(exc, HTTPError):
        status = str(exc.code)
        hint = {401:"Subscription not accepted",403:"Gateway or network denied access",
                407:"Proxy sign-in required",429:"Request limit reached"}.get(
             exc.code, "Redirect refused" if 300<=exc.code<400 else "HTTP failure")
        retry = 300 if exc.code in (401,403,407) else 60 if exc.code==429 else POLL
        value=(exc.headers or {}).get("Retry-After","")
        if value:
            try:
                seconds=int(value) if value.isdigit() else math.ceil(parsedate_to_datetime(value).timestamp()-time.time())
                retry=max(retry,min(86400,seconds))
            except (TypeError,ValueError,OverflowError,OSError):
                pass
        exc.close()
        return status,hint,retry
    cause=exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, ssl.SSLError):return "TLS","Check certificates and PC clock",60
    if isinstance(cause, socket.gaierror):return "DNS","Cannot resolve Transport Victoria",POLL
    if isinstance(cause, TimeoutError):return "timeout","No response within timeout",POLL
    if isinstance(exc, OSError):return "offline","Check network or proxy",POLL
    if isinstance(exc,ValueError) and "timestamp" in str(exc):
        return "stale","Snapshot outside freshness window. Check PC clock",POLL
    return "invalid","Unexpected data or incomplete GTFS snapshot",POLL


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
        self.details = {}
        self.due = {}
        self.attempts = {}
        self.http = {}
        self.failures = {}

    def select(self, key=""):
        with self.lock:
            if self.key and key==self.key:
                # A manual retry only reschedules a denied feed after the minimum interval.
                now=time.monotonic()
                for pair in REQUESTS:
                    if self.errors.get(pair) in ("401","403","407"):
                        self.due[pair]=max(now,self.attempts.get(pair,0)+POLL)
                self.wake.set()
                return
            self.details.clear()
            self.due.clear()
            self.attempts.clear()
            self.http.clear()
            self.failures.clear()
            self.revision += 1
            self.key = key
            self.cache.clear()
            self.errors.clear()
            self.wake.set()

    def request(self, job):
        pair, key, rev = job
        began=time.monotonic()
        code=sample=now=None
        delay=POLL
        try:
            raw = self.reader(pair, key)
            code=200
            now = time.time()
            sample = decode(raw, pair[1], now)
            reason=hint=None
        except Exception as exc:
            if isinstance(exc,HTTPError):code=exc.code
            reason,hint,delay=problem(exc)
        return pair,rev,began,code,reason,hint,delay,sample,now

    def fetch(self,job):
        self.accept(self.request(job))

    def accept(self,result):
        pair,rev,began,code,reason,hint,delay,sample,now=result
        with self.lock:
            if rev != self.revision:
                return
            self.attempts[pair]=began
            self.http[pair]=code
            self.due[pair]=began+POLL
            if reason:
                n=self.failures[pair]=self.failures.get(pair,0)+1
                if code!=200:
                    delay=max(delay,min(300,POLL * (2**min(4,n-1))))
                    self.due[pair]=time.monotonic()+delay
                self.errors[pair]=reason
                self.details[pair]=hint
                if reason in ("401","403","407"):
                    self.cache.pop(pair,None)
            else:
                self.failures.pop(pair,None)
                previous=self.cache.get(pair)
                if previous and sample[0] < previous[0]:
                    self.errors[pair]="older snapshot ignored"
                    self.details[pair]="Kept newer records within their freshness window"
                    return
                if not previous or sample[0] > previous[0]:
                    self.cache[pair]=reconcile(previous,sample,pair[1],now)
                self.errors.pop(pair,None)
                self.details.pop(pair,None)

    def cycle(self):
        with self.lock:
            if not self.key or self.fetching:return
            now=time.monotonic()
            jobs=[(p,self.key,self.revision) for p in REQUESTS if self.due.get(p,0)<=now]
            if not jobs:return
            self.fetching=True
            self.last=now
        try:
            with ThreadPoolExecutor(5) as pool:
                batch=list(pool.map(self.request,jobs))
            # No frame sees a half-new position/update pair during a poll.
            with self.lock:
                for result in batch:self.accept(result)
        finally:
            with self.lock:
                # Group healthy endpoints on one poll boundary. Separate due
                # times a few milliseconds apart otherwise yield split snapshots.
                if self.revision==jobs[0][2]:
                    ready=[p for p,_,_ in jobs if self.http.get(p)==200]
                    if ready:
                        latest=max(self.attempts[p] for p in ready)+POLL
                        for p in ready:self.due[p]=latest
                self.fetching=False
                self.wake.set()

    def delay(self):
        if not self.key:return None
        if self.fetching:return 1
        return max(0,min(self.due.get(p,0) for p in REQUESTS)-time.monotonic())

    def run(self):
        while True:
            with self.lock:
                self.wake.clear()
                delay=self.delay()
            if delay is None or delay>0:self.wake.wait(delay)
            else:self.cycle()

    def snapshot(self, now):
        with self.lock:
            result = {}
            for pair, (stamp, records) in self.cache.items():
                if not -30 <= now - stamp <= freshness(pair[1]):
                    continue
                if pair[1] == KINDS[2]:
                    records={k:r for k,r in records.items() if not r.get("periods") or any(
                        (not start or start<=now) and (not end or now<end)
                        for start,end in r["periods"])}
                else:
                    records = {
                        key: r for key, r in records.items()
                        if -30 <= now - r.get("stamp", stamp) <=
                        (BRIDGE_SECONDS if r.get("held") else STALE)
                    }
                result[pair] = stamp, records
            return result

    def status(self):
        with self.lock:
            now = time.time()
            feeds = []
            fresh=self.snapshot(now)
            for pair in REQUESTS:
                stamp, records = self.cache.get(pair, (0, {}))
                records=fresh.get(pair,(0,{}))[1]
                age = max(0, round(now - stamp)) if stamp else None
                status = self.errors.get(pair) or (
                    "ok"
                    if pair in fresh
                    else "stale" if stamp else "waiting" if self.key else "off"
                )
                feeds.append(
                    dict(
                        mode=MODES[pair[0]],
                        kind=pair[1],
                        count=sum(not r.get("held") for r in records.values()),
                        held=sum(bool(r.get("held")) for r in records.values()),
                        status=status,
                        age=age,
                        http=self.http.get(pair),
                        usable=pair in fresh,
                        detail=self.details.get(pair,"" if records else "No fresh records" if pair in fresh else ""),
                        retryIn=max(0,math.ceil(self.due.get(pair,0)-time.monotonic())) if self.key else None,
                    )
                )
            return dict(
                keyConfigured=bool(self.key),
                feeds=feeds,
                mode="live" if self.key or self.errors else "timetable",
                pending=self.fetching,
                wait=math.ceil(self.delay() or 0),
            )
