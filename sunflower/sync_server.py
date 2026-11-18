"""Tiny HTTP server that receives badge uploads (see docs/badge_api.md)."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from . import config as C
from .logic.exposure import Sample
from .logic.store import Store


def parse_payload(body: dict, server_now: float | None = None) -> list[Sample]:
    server_now = time.time() if server_now is None else server_now
    offset = 0.0
    if body.get("badge_now") is not None:
        offset = server_now - float(body["badge_now"])
    return [Sample(float(s["t"]) + offset, float(s["lux"]), float(s.get("uvi", 0.0)))
            for s in body["samples"]]


def start(store: Store, on_sync: Callable[[str], None]) -> ThreadingHTTPServer:
    """Starts in a background thread. `on_sync(day)` is called after new data arrives."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, obj: dict):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/api/health":
                self._reply(200, {"ok": True})
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path != "/api/sync":
                return self._reply(404, {"ok": False, "error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                samples = parse_payload(json.loads(self.rfile.read(n)))
            except (ValueError, KeyError, TypeError) as e:
                return self._reply(400, {"ok": False, "error": str(e)})
            added = store.add_samples(samples)
            day = max(added) if added else time.strftime("%Y-%m-%d")
            self._reply(200, {"ok": True, "received": len(samples), "added": sum(added.values()),
                              "day": day, "day_total": len(store.load_samples(day))})
            if sum(added.values()):
                on_sync(day)

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer((C.SYNC_HOST, C.SYNC_PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
