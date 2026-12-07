"""The pocket sun: a phone flashlight shone at the flower.

The three VCNL4040s (left / center / right) also measure ambient light. Each keeps its
own room level, which follows the room slowly (clouds, lamps) while no flashlight is
on. A flashlight makes one of them several times brighter than its room level (13 to 18
times in our test, 2026-12-07); the brightest one says where it is.

It is only for fun: a flashlight is not sunlight, and nothing here is recorded or counts
toward the day's goal. Only the badge's measured light does.
"""

from __future__ import annotations

import time

from . import config as C

SIDES = ("left", "center", "right")

LINES_FIRST = ("Whoa! So bright! But that's not the real sun. "
               "Only real sunshine counts toward today's goal.")
LINES = ("Ahh, my eyes! Nice light, but it doesn't count.",
         "So shiny! But I know a flashlight when I see one.",
         "Bright! Fun, but go find the real sun.",
         "Is that the sun? No... it's a phone!")


class PocketSun:
    def __init__(self, ratio: float | None = None, room_s: float | None = None):
        self.ratio = ratio or C.POCKET_SUN_RATIO
        self.room_s = room_s or C.POCKET_SUN_ROOM_S
        self.room: list[float] | None = None     # each sensor's room level
        self.side: str | None = None             # where the light is now, None = no light
        self._candidate, self._count = None, 0
        self._last = None
        self.vals: list[float] = [0.0, 0.0, 0.0]    # the last reading (raw counts)
        self.ratios: list[float] = [1.0, 1.0, 1.0]  # ... and how many times its room level
        self.peak = 0.0                             # the strongest ratio while this light is on
        self.since: float | None = None             # wall clock when this light came on

    def update(self, light: list[float], now: float):
        """Feed one reading of the three sensors. Returns ("start" | "move", side),
        ("end", None) or None (nothing new)."""
        vals = [max(1.0, float(v)) for v in light]
        if self.room is None:
            self.room = vals
            self._last = now
            return None
        dt = max(0.0, now - (self._last or now))
        self._last = now
        ratios = [v / r for v, r in zip(vals, self.room)]
        self.vals, self.ratios = vals, ratios
        best = max(range(3), key=lambda i: ratios[i])
        lit = ratios[best] >= (self.ratio if self.side is None else self.ratio * 0.6)
        seen = SIDES[best] if lit else None
        if not lit:                              # the room drifts: follow it, but only without a light
            k = min(1.0, dt / self.room_s)
            self.room = [r + (v - r) * k for r, v in zip(self.room, vals)]
        if seen == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = seen, 1
        need = 2 if seen else 3                  # a light must stay 2 readings; darkness 3
        if self.side is not None:
            self.peak = max(self.peak, ratios[best])
        if self._count < need or seen == self.side:
            return None
        old, self.side = self.side, seen
        if seen is None:
            self.since = None
            return ("end", None)
        if old is None:
            self.peak, self.since = ratios[best], time.time()
        return ("start" if old is None else "move", seen)

    def ratio_now(self) -> float:
        return max(self.ratios)

    def info(self) -> dict:
        """What the OLED meter and the web page show (safe to call from another thread)."""
        vals, ratios, room, side = self.vals, self.ratios, self.room or [1.0] * 3, self.side
        best = max(range(3), key=lambda i: ratios[i])
        return {"lit": side is not None, "side": side,
                "ratio": round(ratios[best], 1), "peak": round(self.peak, 1) if side else None,
                "lux": round(vals[best] * C.LUX_PER_COUNT),
                "sensors": [{"name": n, "ratio": round(r, 1), "lux": round(v * C.LUX_PER_COUNT),
                             "room_lux": round(rm * C.LUX_PER_COUNT)}
                            for n, r, v, rm in zip(SIDES, ratios, vals, room)],
                "since": self.since, "counted": False}


def pan_for(side: str) -> float:
    """Where the head turns for a light on that side."""
    return {"left": C.PROX_SENSOR_ANGLES[0], "center": 0.0, "right": C.PROX_SENSOR_ANGLES[2]}[side] * 0.75
