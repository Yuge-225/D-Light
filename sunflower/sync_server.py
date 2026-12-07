"""Tiny HTTP server: badge uploads (see docs/badge_api.md) and the laptop app's API.

    GET  /              the web dashboard (ui/web/index.html)
    POST /api/sync      badge records (the dock bridge); optional battery_percent / battery_v;
                        demo + replace_day: a generated day from the badge, replaces the day
    GET  /api/health
    GET  /api/state     mood, today's summary, promise, week, replay progress (laptop app)
    GET  /api/today     today's replay timeline
    POST /api/promise   {"minutes": 30}, or {"ask": true} = the flower asks, knob chooses
    POST /api/replay    play today back on the flower
    POST /api/act       {"do": "morning" | "home" | "night" | "reset"}: demo controls, any time of day
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from . import config as C
from .logic.exposure import Sample, summarize
from .logic.store import Store

WEB_PAGE = Path(__file__).resolve().parent.parent / "ui" / "web" / "index.html"


def parse_payload(body: dict, server_now: float | None = None) -> list[Sample]:
    server_now = time.time() if server_now is None else server_now
    offset = 0.0
    if body.get("badge_now") is not None:
        offset = server_now - float(body["badge_now"])
    return [Sample(float(s["t"]) + offset, float(s["lux"]), float(s.get("uvi", 0.0)))
            for s in body["samples"]]


def start(store: Store, on_sync: Callable[[str], None], state: Callable[[], dict] | None = None,
          today: Callable[[], dict] | None = None,
          command: Callable[..., None] | None = None,
          light: Callable[[], dict] | None = None, port: int | None = None) -> ThreadingHTTPServer:
    """Starts in a background thread. `on_sync(day)` is called after new data arrives.
    state / today: build the app's JSON; light: the flashlight now (PocketSun.info); command(kind, value): queue "promise" / "replay" for the flower."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, obj: dict):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(n)) if n else {}

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                try:
                    data = WEB_PAGE.read_bytes()
                except OSError:
                    return self._reply(404, {"ok": False, "error": "web page not installed"})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
            elif self.path == "/api/health":
                self._reply(200, {"ok": True})
            elif self.path == "/api/state" and state:
                self._reply(200, {"ok": True, **state()})
            elif self.path == "/api/light" and light:
                self._reply(200, {"ok": True, **light()})
            elif self.path == "/api/today" and today:
                self._reply(200, {"ok": True, **today()})
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path == "/api/promise" and command:
                try:
                    body = self._body()
                    if body.get("ask"):                  # let the user choose with the knob
                        command("promise_ask")
                        return self._reply(200, {"ok": True, "asking": True})
                    minutes = int(body["minutes"])
                except (ValueError, KeyError, TypeError) as e:
                    return self._reply(400, {"ok": False, "error": f"need {{\"minutes\": N}} ({e})"})
                if not C.PROMISE_MIN_MIN <= minutes <= C.PROMISE_MAX_MIN:
                    return self._reply(400, {"ok": False, "error":
                                             f"minutes must be {C.PROMISE_MIN_MIN}-{C.PROMISE_MAX_MIN}"})
                command("promise", minutes)
                return self._reply(200, {"ok": True, "promise_min": minutes})
            if self.path == "/api/sending" and command:  # the bridge is about to send a day (slowly, for the show)
                try:
                    body = self._body()
                    info = {"records": int(body.get("records") or 0),
                            "bright_minutes": float(body.get("bright_minutes") or 0),
                            "seconds": max(1.0, min(90.0, float(body.get("seconds") or 35))),
                            "demo": body.get("demo") or None, "source": str(body.get("source") or "badge")}
                except (ValueError, TypeError, AttributeError) as e:
                    return self._reply(400, {"ok": False, "error": str(e)})
                command("sending", info)
                return self._reply(200, {"ok": True})
            if self.path == "/api/act" and command:      # demo controls on the web page
                try:
                    what = self._body().get("do")
                except (ValueError, AttributeError) as e:
                    return self._reply(400, {"ok": False, "error": str(e)})
                if what not in ("morning", "home", "night", "reset"):
                    return self._reply(400, {"ok": False, "error": "do must be morning, home, night or reset"})
                command("act", what)
                return self._reply(200, {"ok": True, "do": what})
            if self.path == "/api/replay" and command:
                command("replay")
                return self._reply(200, {"ok": True})
            if self.path != "/api/sync":
                return self._reply(404, {"ok": False, "error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n))
                samples = parse_payload(body)
            except (ValueError, KeyError, TypeError) as e:
                return self._reply(400, {"ok": False, "error": str(e)})
            demo = body.get("demo")
            if demo and body.get("replace_day"):     # a generated day from the badge (SIMDUMP)
                for d in sorted({time.strftime("%Y-%m-%d", time.localtime(x.t)) for x in samples}):
                    store.backup_day(d)              # the real day is kept aside, once
                    store.clear_day(d)
                    store.update_day(d, demo=str(demo))
            if command:                              # badge battery etc. for the dashboard
                info = {k: body[k] for k in ("battery_percent", "battery_v") if body.get(k) is not None}
                command("badge_info", {**info, "last_sync": time.strftime("%H:%M")})
            added = store.add_samples(samples)
            day = max(added) if added else time.strftime("%Y-%m-%d")
            day_samples = store.load_samples(day)
            bright = summarize(day_samples).bright_minutes if day_samples else 0.0
            self._reply(200, {"ok": True, "received": len(samples), "added": sum(added.values()),
                              "day": day, "day_total": len(day_samples), "bright_minutes": bright})
            if command:                              # the transfer animation (flower + web page)
                command("transfer", {"records": len(samples), "added": sum(added.values()),
                                     "bright_minutes": bright, "demo": demo or None})
            if sum(added.values()):
                on_sync(day)

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer((C.SYNC_HOST, C.SYNC_PORT if port is None else port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
