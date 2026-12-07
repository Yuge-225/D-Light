"""Shared helpers for the rhythm tests: paths, fake clock/music/screen/input, a fake web flower.

Imported first by every test module; it puts the rhythm/ folder on sys.path so
`dlight_rhythm` is found however the tests are started.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dlight_rhythm.contract import (  # noqa: E402
    Chart, Direction, InputEvent, Note, Result,
)

# Temp files go under /tmp (the brief), falling back to the system temp dir.
TMP_BASE = "/tmp" if os.path.isdir("/tmp") else None


def make_tmpdir(test=None, prefix="dlight_rhythm_test_") -> str:
    d = tempfile.mkdtemp(prefix=prefix, dir=TMP_BASE)
    if test is not None:
        test.addCleanup(shutil.rmtree, d, True)
    return d


def simple_chart(times_dirs, duration_s=None, offset=0.0, title="test", bpm=120.0) -> Chart:
    notes = tuple(Note(float(t), d) for t, d in times_dirs)
    if duration_s is None:
        duration_s = (notes[-1].t + 1.0) if notes else 1.0
    return Chart(title=title, bpm=bpm, notes=notes, duration_s=float(duration_s), audio_offset_s=offset)


DIRS = (Direction.UP, Direction.DOWN, Direction.LEFT, Direction.RIGHT)


def grid_chart(n, start=1.0, gap=0.5, offset=0.0, tail=1.0) -> Chart:
    pairs = [(start + i * gap, DIRS[i % 4]) for i in range(n)]
    return simple_chart(pairs, duration_s=start + (n - 1) * gap + tail, offset=offset)


class ClockRunaway(Exception):
    """Raised when code under test spins a fake clock forever."""


class FakeClock:
    """Deterministic clock. sleep() advances time; every now() also creeps forward
    a microsecond, so a loop that never sleeps still terminates."""

    def __init__(self, start=1000.0, creep=1e-6, max_calls=5_000_000):
        self.t = float(start)
        self.creep = creep
        self.calls = 0
        self.max_calls = max_calls
        self.sleeps = 0

    def now(self) -> float:
        self.calls += 1
        if self.calls > self.max_calls:
            raise ClockRunaway("fake clock called too often; loop never ends?")
        self.t += self.creep
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps += 1
        if s and s > 0:
            self.t += s


class FakeMusic:
    """Records start/stop. start() returns now + latency, like SubprocessMusic."""

    def __init__(self, clock, latency=0.12):
        self.clock = clock
        self.latency = latency
        self.started = []       # wav paths
        self.start_called_at = None
        self.t0 = None
        self.stops = 0
        self.playing = False

    def start(self, wav_path):
        self.started.append(wav_path)
        self.start_called_at = self.clock.now()
        self.t0 = self.start_called_at + self.latency
        self.playing = True
        return self.t0

    def stop(self):
        self.stops += 1
        self.playing = False

    def is_playing(self):
        return self.playing


class RecordingScreen:
    """A Screen that stores image sizes; can raise from show() when `fail_when()` is true."""

    def __init__(self, w=135, h=240, fail_when=None, exc=OSError):
        self.width, self.height = w, h
        self.sizes = []
        self.modes = []
        self.closed = False
        self.fail_when = fail_when
        self.exc = exc
        self.raised = 0

    def show(self, image):
        if self.fail_when is not None and self.fail_when():
            self.raised += 1
            raise self.exc("fake screen failure")
        self.sizes.append(image.size)
        self.modes.append(image.mode)

    def close(self):
        self.closed = True


class FakeInput:
    """An InputSource the tests drive by hand. `script(now) -> list[InputEvent]` is called on each poll."""

    def __init__(self, clock, script=None, raise_when=None):
        self.clock = clock
        self.script = script
        self.raise_when = raise_when
        self.quit = False
        self.lost = False
        self.polls = 0
        self.closed = False

    def poll(self):
        self.polls += 1
        now = self.clock.now()
        if self.raise_when is not None and self.raise_when(now):
            raise OSError("fake input failure")
        return list(self.script(now)) if self.script else []

    def held(self):
        return None

    def close(self):
        self.closed = True


def run_with_timeout(test, fn, timeout=20.0):
    """Run fn() in a daemon thread; fail the test instead of hanging the whole suite."""
    box = {}

    def target():
        try:
            box["value"] = fn()
        except BaseException as e:  # noqa: BLE001 - re-raised in the test thread
            box["error"] = e

    th = threading.Thread(target=target, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        test.fail(f"call did not finish within {timeout} s")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class FakeWebFlower:
    """A tiny stand-in for the web flower: GET /api/state, POST /api/demo/flower.

    Change `.state`, `.state_status`, `.state_raw` or `.delay_s` while it runs; POST bodies land in
    `.posts`. The joy reply is `.joy_status` / `.joy_body`.
    """

    def __init__(self, today="2026-12-02", today_sun=0):
        self.lock = threading.Lock()
        self.state = {"today": today, "today_sun": today_sun, "today_goal": 30, "mood": "ok"}
        self.state_status = 200
        self.state_raw = None          # bytes to send instead of JSON
        self.delay_s = 0.0
        self.joy_status = 200
        self.joy_body = {"ok": True, "flower": {"ok": True}}
        self.posts = []                # (path, parsed body or raw, content-type)
        self.gets = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep test output quiet
                pass

            def _send(self, status, body: bytes, ctype="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def do_GET(self):
                with outer.lock:
                    outer.gets += 1
                    delay, status, raw = outer.delay_s, outer.state_status, outer.state_raw
                    state = dict(outer.state)
                if delay:
                    time.sleep(delay)
                if self.path.split("?")[0] != "/api/state":
                    self._send(404, b'{"ok": false}')
                    return
                body = raw if raw is not None else json.dumps(state).encode()
                self._send(status, body)

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    body = json.loads(raw.decode() or "null")
                except ValueError:
                    body = raw
                with outer.lock:
                    outer.posts.append((self.path, body, self.headers.get("Content-Type")))
                    status, reply = outer.joy_status, outer.joy_body
                if self.path != "/api/demo/flower":
                    self._send(404, b'{"ok": false}')
                    return
                self._send(status, json.dumps(reply).encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.block_on_close = False
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05},
                                       daemon=True)
        self.thread.start()

    def set_state(self, **kw):
        with self.lock:
            self.state.update(kw)

    def joy_posts(self):
        with self.lock:
            return [p for p in self.posts if p[0] == "/api/demo/flower"]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def wait_until(pred, timeout=5.0, step=0.01) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()


def result_with_grade(grade: str) -> Result:
    table = {"S": (10, 0, 0), "A": (9, 0, 1), "B": (7, 1, 2), "C": (2, 0, 8)}
    p, g, m = table[grade]
    score = 100 * p + 50 * g
    return Result(perfect=p, good=g, miss=m, score=score, max_score=1000, max_combo=p, grade=grade)


__all__ = [
    "ROOT", "TMP_BASE", "make_tmpdir", "simple_chart", "grid_chart", "DIRS", "FakeClock", "ClockRunaway",
    "FakeMusic", "RecordingScreen", "FakeInput", "run_with_timeout", "free_port", "FakeWebFlower",
    "wait_until", "result_with_grade", "Chart", "Direction", "InputEvent", "Note", "Result",
]
