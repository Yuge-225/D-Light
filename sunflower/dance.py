"""Dancing with jarvis's rhythm game: the head, leaves and face go with the beat.

jarvis (the second Pi) sends one small UDP datagram per event to port RHYTHM_PORT:
  {"ev": "start", "t0": <wall-clock s of beat 0>, "bpm": 132, "duration_s": 52, "title": ...}
  {"ev": "hit", "verdict": "perfect" | "good" | "miss", "combo": 12}
  {"ev": "end", "grade": "A", "aborted": false}
Both Pis keep NTP time, so beat n is at t0 + n * 60 / bpm here too.

Every movement is small on purpose (RHYTHM_* in config.py): the flower is top-heavy and
wobbles if the head swings far.
"""

from __future__ import annotations

import json
import math
import socket
import threading
import time

from . import config as C


class Dance:
    """Where the head and leaves are at a given moment of the song (pure: no hardware)."""

    def __init__(self, t0: float, bpm: float, duration_s: float, rest_lift: float):
        self.t0, self.bpm = float(t0), max(40.0, min(240.0, float(bpm)))
        self.end = self.t0 + max(1.0, float(duration_s))
        self.rest_lift = rest_lift
        self.kick_at, self.kick = -1e9, 0.0          # last hit: a little hop, its size
        self.miss_at = -1e9
        self.combo = 0

    def beat(self, now: float) -> float:
        """Beats since the song began (negative during the countdown)."""
        return (now - self.t0) * self.bpm / 60.0

    def hit(self, verdict: str, combo: int, now: float):
        self.combo = combo
        if verdict == "miss":
            self.miss_at = now
        else:
            self.kick_at, self.kick = now, 1.0 if verdict == "perfect" else 0.5

    def pose(self, now: float) -> tuple[float, float, float, float]:
        """(pan degrees, lift 0..1, left leaf, right leaf) at wall-clock `now`."""
        b = self.beat(now)
        if b < 0:                                    # the countdown: a slow, small "ready" sway
            ready = math.sin(now * 2.0)
            return (ready * C.RHYTHM_SWAY_DEG * 0.4, self.rest_lift, 0.5, 0.5)
        ph = b % 1.0
        pulse = math.exp(-ph * 7.0)                  # strongest right on the beat, gone by the next
        nod = -C.RHYTHM_NOD * pulse                  # a dip on every beat
        sway = C.RHYTHM_SWAY_DEG * math.sin(math.pi * b)   # left, right, left: one side per beat
        dk = now - self.kick_at
        hop = self.kick * math.exp(-dk / 0.18) if dk >= 0 else 0.0
        dm = now - self.miss_at
        wobble = math.sin(dm * 35.0) * math.exp(-dm / 0.2) if dm >= 0 else 0.0
        lift = self.rest_lift + nod + C.RHYTHM_NOD * 0.9 * hop
        pan = sway + C.RHYTHM_SWAY_DEG * 0.6 * wobble
        even = int(b) % 2 == 0                        # the leaves take turns on the beat
        left = 0.5 + C.RHYTHM_LEAF * (pulse if even else 0.3 * pulse) + C.RHYTHM_LEAF * hop
        right = 0.5 + C.RHYTHM_LEAF * (0.3 * pulse if even else pulse) + C.RHYTHM_LEAF * hop
        lim = C.RHYTHM_NOD * 2                        # never more than this from rest
        lift = max(self.rest_lift - lim, min(self.rest_lift + lim, lift))
        pan = max(-C.RHYTHM_SWAY_DEG * 1.5, min(C.RHYTHM_SWAY_DEG * 1.5, pan))
        return (pan, lift, min(0.85, left), min(0.85, right))

    def over(self, now: float) -> bool:
        return now > self.end + C.RHYTHM_END_GRACE_S


def parse(data: bytes) -> dict | None:
    """One datagram -> a checked event, or None."""
    try:
        msg = json.loads(data.decode())
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(msg, dict) or msg.get("ev") not in ("start", "hit", "end"):
        return None
    try:
        if msg["ev"] == "start":
            msg["t0"], msg["bpm"] = float(msg["t0"]), float(msg["bpm"])
            msg["duration_s"] = float(msg.get("duration_s", 60))
            if not (math.isfinite(msg["t0"]) and abs(msg["t0"] - time.time()) < 60):
                return None                          # a clock this far off would dance out of time
        elif msg["ev"] == "hit":
            if msg.get("verdict") not in ("perfect", "good", "miss"):
                return None
            msg["combo"] = int(msg.get("combo", 0))
    except (KeyError, TypeError, ValueError):
        return None
    return msg


def listen(put, port: int | None = None) -> threading.Thread | None:
    """Receive jarvis's events in a thread; put(("rhythm", event)) each one. None if the port is busy."""
    port = port or C.RHYTHM_PORT
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", port))
    except OSError as e:
        print(f"[dance] cannot listen on UDP {port}: {e}")
        sock.close()
        return None

    def loop():
        while True:
            try:
                data, _ = sock.recvfrom(2048)
            except OSError:
                return
            msg = parse(data)
            if msg:
                put(("rhythm", msg))

    t = threading.Thread(target=loop, name="dance", daemon=True)
    t.start()
    print(f"[dance] listening for jarvis's rhythm game on UDP {port}")
    return t
