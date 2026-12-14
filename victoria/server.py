"""Local Studio and read-only board frames. The Victorian data key is never delivered to a client."""

import argparse, os, threading, hmac, json, zlib, urllib.parse, ipaddress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from rail import ROOT, Engine, Feeds
from network import Network

VIEW = ROOT / "Victorian-Tracker-Studio.html"


def wire(state, page=0):
    if __package__:
        from labels import wire_label as safe
    else:
        from labels import wire_label as safe

    pages = state["pages"]
    if len(pages)!=1 or page!=0: raise ValueError("Single-scene protocol requires page 0")
    p = 0
    modes = set(state["sources"].values())
    source = "MIXED" if len(modes) > 1 else next(iter(modes))
    if not state["calendar"]:
        source = "EXPIRED"
    if state.get("quarter") is not None:
        source = ("Q" if state["calendar"] else "X") + str(state["quarter"]) + "@" + str(state.get("event",0)) + "T"
    rows = [
        "|".join(
            map(
                safe,
                [
                    "V1",
                    state["catalog"],
                    state["line"],
                    state["station"],
                    state["platform"],
                    state["clock"],
                    source,
                    p + 1,
                    len(pages),
                ],
            )
        )
    ]
    for d in state["departures"]:
        rows.append(
            "|".join(
                map(
                    safe,
                    [
                        "D",
                        d["dest"],
                        d["time"],
                        d["minutes"],
                        d["platform"],
                        "L" if d["live"] else "S",
                        d["via"],
                    ],
                )
            )
        )
    rows += ["P|%d|%d|%d|%d" % (i, *c) for i, c in pages[p]]
    body = ("\n".join(rows) + "\n").encode("ascii")
    return body + ("Z|%08x\n" % zlib.crc32(body)).encode("ascii")


def select_state(engine, line, station, platform="", *, at=None, quarter=None, event=0, step=10, strategy="combined"):
    if type(step) is not int or step!=10 or strategy not in ("combined","positions","updates"):
        raise ValueError("Expected 10-second ticks and a supported feed selection")
    if type(event) is not int or not -2_000_000<=event<=2_000_000:
        raise ValueError("Event count out of range")
    if quarter is None:
        if event: raise ValueError("Set an anchor before stepping")
        return engine.state(line, station, platform, at=at, strategy=strategy)
    from events import EventClock, MEL, dt
    with engine.mutex:
        if not hasattr(engine, 'event_clock'):
            engine.event_clock=EventClock(engine)
    clock=engine.event_clock
    day=(at or dt.datetime.now(MEL)).astimezone(MEL).date()
    if type(quarter) is not int or not 0<=quarter<1440:
        raise ValueError("Minute of day out of range")
    index=(quarter*6+event)%8640
    seconds=index*10
    local=dt.datetime.combine(day,dt.time(seconds//3600,(seconds//60)%60,seconds%60),tzinfo=MEL)
    cursor=clock.seek(local)
    result=clock.state(line, station, platform, day, cursor)
    if result["clock"]!=local.strftime("%H:%M"):
        # This clock time was skipped at the spring transition. Avoid silently
        # showing the following hour or blocking the microcontroller queue.
        from presentation import compose
        pages,visibility=compose(engine.graph,[],[])
        result.update(clock=local.strftime("%H:%M"),calendar=False,dstGap=True,
                      trace=[],trains=[],pages=pages,departures=[],matching={},
                      visibility=visibility,eventChanges=0)
    result.update(quarter=quarter,event=event,eventIndex=index,eventCount=8640,
                  eventTime=local.strftime("%H:%M:%S"),step=10,strategy="timetable")
    return result


class Handler(BaseHTTPRequestHandler):
    def reply(self, data, status=200, kind="application/json"):
        if isinstance(data, dict):
            data = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(status)
        for k, v in [
            ("Content-Type", kind + "; charset=utf-8"),
            ("Cache-Control", "no-store"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
            (
                "Content-Security-Policy",
                "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            ),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Length", str(len(data))),
        ]:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if (
            not ipaddress.ip_address(self.client_address[0]).is_loopback
            or host not in (f"127.0.0.1:{port}", f"localhost:{port}")
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get("X-Tracker") != "R10"
            or self.headers.get_content_type() != "application/json"
            or self.path != "/api/source"
        ):
            # Drain a bounded local request before closing. On Windows unread POST
            # bytes can otherwise cause a reset that discards the 403 response.
            if ipaddress.ip_address(self.client_address[0]).is_loopback:
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if 0 < size <= 1024:
                        self.connection.settimeout(2)
                        self.rfile.read(size)
                except (OSError, ValueError):
                    pass
            return self.reply({"error": "Use the local Studio page."}, 403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 1024:
                raise ValueError()
            self.connection.settimeout(4)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError()
            mode = data.get("mode")
            secret = data.get("key", "")
            if not isinstance(secret, str):
                raise ValueError()
            secret = secret.strip()
            if mode == "live":
                if not 12 <= len(secret) <= 256 or any(not 33 <= ord(c) < 127 for c in secret):
                    raise ValueError()
            elif mode == "timetable":
                secret = ""
            else:
                raise ValueError()
        except (ValueError, UnicodeError, OSError):
            return self.reply({"error": "Enter the subscription key from Transport Victoria."}, 400)
        feeds = self.server.engine.feeds
        feeds.select(secret)
        return self.reply(feeds.status())

    def do_GET(self):
        try:
            u = urllib.parse.urlsplit(self.path)
            local = ipaddress.ip_address(self.client_address[0]).is_loopback
            if not local:
                if u.path != "/frame":
                    return self.reply({"error": "Local access only"}, 403)
                if not self.server.secret or not hmac.compare_digest(
                    self.headers.get("Authorization", "").encode(), b"Bearer " + self.server.secret
                ):
                    return self.reply({"error": "Missing or invalid token"}, 401)
            if u.path == "/":
                return self.reply(VIEW.read_bytes(), kind="text/html")
            if u.path == "/favicon.ico":
                return self.reply(b"", 204)
            engine = self.server.engine
            if u.path == "/api/health":
                return self.reply(
                    dict(
                        revision="R10.2",
                        catalog=engine.graph.net["catalog"],
                        calendar=engine.graph.net["calendar"],
                        overrides=engine.graph.edits,
                        **engine.feeds.status(),
                    )
                )
            if u.path not in ["/api/state", "/frame"]:
                return self.reply({"error": "Unknown endpoint"}, 404)
            args = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True, max_num_fields=8))
            quarter = int(args["quarter"]) if "quarter" in args else None
            if "event" in args and args.get("step")!="10":
                raise ValueError("An explicit detent count needs step=10")
            result = select_state(engine,
                args.get("line", "LIL"),
                args.get("station", "LIL"),
                args.get("platform", ""),
                strategy=args.get("strategy","combined"),step=int(args.get("step","10")),
                quarter=quarter, event=int(args.get("event","0")), at=getattr(self.server, "fixed_at", None),
            )
            if u.path == "/frame":
                return self.reply(wire(result, int(args.get("page", "0"))), kind="text/plain")
            return self.reply(result)
        except (ValueError, KeyError):
            return self.reply({"error": "Invalid selection"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.reply({"error": "Service unavailable. Check the local schedule."}, 500)

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--lan",
        action="store_true",
        help="Also serve authenticated ESP32 frames on a trusted private LAN",
    )
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--edits", default=ROOT / "overrides.json", type=type(ROOT))
    args = ap.parse_args()
    token = os.getenv("TRACKER_TOKEN", "").strip().encode()
    if args.lan and len(token) < 24:
        ap.error(
            "Set TRACKER_TOKEN to a private random value of at least 24 characters before using --lan"
        )
    if not VIEW.exists():
        ap.error("Run prepare.py first")
    edits = json.loads(args.edits.read_text("utf-8-sig")) if args.edits.exists() else None
    feeds = Feeds(os.environ.pop("VIC_GTFS_KEY", "").strip())
    engine = Engine(Network(edits=edits), feeds, connected=True)
    if engine.graph.net["catalog"].encode() not in VIEW.read_bytes():
        ap.error("Run prepare.py to update the viewer")
    http = ThreadingHTTPServer(("0.0.0.0" if args.lan else "127.0.0.1", args.port), Handler)
    http.engine = engine
    http.secret = token
    threading.Thread(target=feeds.run, daemon=True).start()
    url = "http://127.0.0.1:%d/" % args.port
    print(
        "Victorian Train Tracker  | ",
        url,
        " | ",
        "Live feeds requested" if feeds.key else "Timetable estimates only",
        flush=True,
    )
    if args.open:
        import webbrowser

        webbrowser.open(url)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()


if __name__ == "__main__":
    main()
