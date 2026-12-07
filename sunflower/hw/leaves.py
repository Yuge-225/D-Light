"""The flower's two arm leaves: servos on Servo pHAT channels 2 (left) and 3 (right).

Position is one number per leaf, the same on both sides:
  0.0 = fully down (sad) .. 0.5 = rest .. 1.0 = fully up (happy)
config.LEAF_LEFT_DEG / LEAF_RIGHT_DEG map it to each servo's angles (the two are mirror
images, so "up" is a different angle on each side).

The leaves share the head's driver (one ServoKit for the board) and move on the
flower's main loop only: the board shares its I2C bus with the sensors. A move can
take the head along (`pan` / `lift`), so leaves and head glide together.
"""

from __future__ import annotations

from typing import Callable

from .. import config as C
from .servos import Head, ease_in, ease_in_out, ease_out, ease_out_back

DOWN, REST, UP = 0.0, 0.5, 1.0


def to_angle(pos: float, degs) -> float:
    """0..1 -> servo angle, through down (0), rest (0.5) and up (1)."""
    down, rest, up = degs
    pos = max(0.0, min(1.0, pos))
    if pos <= 0.5:
        return down + (rest - down) * pos / 0.5
    return rest + (up - rest) * (pos - 0.5) / 0.5


class Leaves:
    def __init__(self, head: Head, sleep: Callable[[float], None] | None = None):
        self.head = head
        self.driver = head.driver
        self._sleep = sleep or head._sleep
        self.left = self.right = REST
        self.rest = REST                  # where they stay between gestures (the day's mood)
        for ch in (C.LEAF_LEFT_CHANNEL, C.LEAF_RIGHT_CHANNEL):
            self.driver.setup(ch)
        self._write()

    def _write(self):
        self.driver.write(C.LEAF_LEFT_CHANNEL, to_angle(self.left, C.LEAF_LEFT_DEG))
        self.driver.write(C.LEAF_RIGHT_CHANNEL, to_angle(self.right, C.LEAF_RIGHT_DEG))

    def move(self, left: float | None = None, right: float | None = None, duration: float = 0.6,
             ease: Callable[[float], float] = ease_in_out, pan: float | None = None,
             lift: float | None = None):
        """Glide both leaves (and the head, if pan / lift are given). Blocks."""
        l0, r0 = self.left, self.right
        l1 = l0 if left is None else max(0.0, min(1.0, left))
        r1 = r0 if right is None else max(0.0, min(1.0, right))
        p0, h0 = self.head.pan, self.head.lift
        p1 = p0 if pan is None else pan
        h1 = h0 if lift is None else lift
        with_head = pan is not None or lift is not None
        steps = max(1, int(duration * C.SERVO_UPDATE_HZ))
        for i in range(1, steps + 1):
            k = ease(i / steps)
            self.left, self.right = l0 + (l1 - l0) * k, r0 + (r1 - r0) * k
            self._write()
            if with_head:
                self.head.set(p0 + (p1 - p0) * k, h0 + (h1 - h0) * k)
            self._sleep(duration / steps)

    def place(self, left: float, right: float):
        """Jump to a position at once (the dance sets them every loop; no waiting)."""
        self.left, self.right = max(0.0, min(1.0, left)), max(0.0, min(1.0, right))
        self._write()

    def both(self, pos: float, **kw):
        self.move(pos, pos, **kw)

    def settle(self, pos: float | None = None, duration: float = 0.6):
        """Go to the resting pose (the day's mood), then let go so they don't buzz."""
        if pos is not None:
            self.rest = pos
        self.both(self.rest, duration=duration)
        self.release()

    def release(self):
        if C.LEAF_RELEASE:
            self.driver.release(C.LEAF_LEFT_CHANNEL)
            self.driver.release(C.LEAF_RIGHT_CHANNEL)

    # ---- the moods -------------------------------------------------------------
    def happy(self, times: int = 3):
        """Goal met: both leaves flap up and down, the head bobbing along, then stay up."""
        base = self.head.lift
        self.both(UP, duration=0.5, ease=ease_out_back, lift=min(1.0, base + 0.1))
        for _ in range(times):
            self.both(0.62, duration=0.22, ease=ease_in_out, lift=max(0.0, base - 0.05))
            self.both(UP, duration=0.26, ease=ease_out, lift=min(1.0, base + 0.1))
        self.settle(UP, duration=0.3)

    def sad(self):
        """Goal missed: a small lift (a sigh), then both leaves sink slowly and stay down."""
        self.both(min(1.0, self.left + 0.1), duration=0.4)
        self.both(DOWN, duration=2.0, ease=ease_in)
        self.settle(DOWN, duration=0.2)

    def wake(self):
        """New day / morning: stretch up with the head, then back to rest."""
        self.both(0.85, duration=0.9, ease=ease_out_back)
        self.both(0.7, duration=0.25)
        self.both(0.85, duration=0.25)
        self.settle(REST, duration=0.6)

    def wave(self, side: str = "right", times: int = 2):
        """Hello: one leaf waves (used when the day starts)."""
        attr = "right" if side == "right" else "left"
        for _ in range(times):
            self.move(**{attr: UP}, duration=0.3, ease=ease_out)
            self.move(**{attr: 0.65}, duration=0.3, ease=ease_in_out)
        self.settle(duration=0.4)


MOODS = ("happy", "sad", "rest", "wake", "wave")


def act(leaves: Leaves, what: str):
    """Run one mood by name (keyboard command "leaves <what>")."""
    {"happy": leaves.happy, "sad": leaves.sad, "rest": lambda: leaves.settle(REST),
     "wake": leaves.wake, "wave": leaves.wave}[what]()
