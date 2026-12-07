"""SparkFun Qwiic Joystick (I2C 0x20) for the care controller.

Raw register reads, no SparkFun library: register 0x03 holds X (2 bytes),
Y (2 bytes) and the button (1 = released), X and Y 10-bit, left-aligned.
Checked on jarvis, December 2, 2026: firmware v2.6, rest x=510 y=514.

The joystick has no rotation axis. "Rotating" means moving the stick round in
a circle; WaterDial adds up the angle swept and turns it into millilitres,
the same way Lab 4's sugar dispenser counted circles.
"""

import math

ADDRESS = 0x20
REG_VERSION = 0x01
REG_DATA = 0x03

CENTER = 512
FULL = 512              # distance from centre to an edge


class Joystick:
    """The real joystick. read() -> (x, y, pressed)."""

    def __init__(self, i2c=None, address=ADDRESS):
        if i2c is None:
            import board
            i2c = board.I2C()
        self.i2c, self.address = i2c, address

    def _reg(self, reg, n):
        buf = bytearray(n)
        while not self.i2c.try_lock():
            pass
        try:
            self.i2c.writeto_then_readfrom(self.address, bytes([reg]), buf)
        finally:
            self.i2c.unlock()
        return buf

    def version(self):
        v = self._reg(REG_VERSION, 2)
        return f"{v[0]}.{v[1]}"

    def read(self):
        d = self._reg(REG_DATA, 5)
        x = ((d[0] << 8) | d[1]) >> 6
        y = ((d[2] << 8) | d[3]) >> 6
        return x, y, d[4] == 0


class FakeJoystick:
    """For tests and the Mac: set .x, .y, .pressed by hand."""

    def __init__(self):
        self.x, self.y, self.pressed = CENTER, CENTER, False

    def read(self):
        return self.x, self.y, self.pressed


class Axes:
    """Raw (x, y) -> (right, down) in -1..1, with the signs and centre from calibration.
    x_sign / y_sign flip an axis if the joystick is mounted turned round."""

    def __init__(self, cx=CENTER, cy=CENTER, x_sign=1, y_sign=1):
        self.cx, self.cy, self.x_sign, self.y_sign = cx, cy, x_sign, y_sign

    def __call__(self, x, y):
        return (x - self.cx) * self.x_sign / FULL, (y - self.cy) * self.y_sign / FULL


class WaterDial:
    """Circles of the stick -> ml. Clockwise adds, anticlockwise takes away.

    Only samples pushed out past `dead_zone` (0..1) count, so letting go of the
    stick keeps the amount. A gap between samples (> max_gap_s) or a jump of
    more than 60 degrees is not a traced circle and is not counted."""

    def __init__(self, ml_per_turn=50, max_ml=400, dead_zone=0.4, max_gap_s=0.25):
        self.ml_per_turn, self.max_ml = ml_per_turn, max_ml
        self.dead_zone, self.max_gap_s = dead_zone, max_gap_s
        self.ml = 0.0
        self._angle = self._t = None

    def reset(self):
        self.ml = 0.0
        self._angle = self._t = None

    def feed(self, right, down, now):
        """One sample. Returns the ml it added (negative: taken away)."""
        if math.hypot(right, down) < self.dead_zone:
            self._angle = self._t = None
            return 0.0
        # With right = +x and down = +y, up -> right -> down is clockwise.
        angle = math.atan2(right, -down)
        added = 0.0
        if self._angle is not None and now - self._t <= self.max_gap_s:
            delta = (angle - self._angle + math.pi) % math.tau - math.pi
            if abs(delta) <= math.pi / 3:
                before = self.ml
                self.ml = max(0.0, min(self.max_ml, self.ml + delta / math.tau * self.ml_per_turn))
                added = self.ml - before
        self._angle, self._t = angle, now
        return added

    @property
    def amount(self):
        """Whole ml, rounded to 5 so the number on screen doesn't flicker."""
        return int(round(self.ml / 5) * 5)


class Nav:
    """Stick pushes -> "up" / "down" / "left" / "right", once per push.
    It re-arms when the stick comes back near the centre."""

    def __init__(self, fire=0.6, rearm=0.3):
        self.fire, self.rearm = fire, rearm
        self.armed = True

    def feed(self, right, down):
        if math.hypot(right, down) < self.rearm:
            self.armed = True
            return None
        if not self.armed or max(abs(right), abs(down)) < self.fire:
            return None
        self.armed = False
        if abs(down) >= abs(right):
            return "down" if down > 0 else "up"
        return "right" if right > 0 else "left"


class Edge:
    """A button's press, once, on the way down."""

    def __init__(self):
        self.was = False

    def feed(self, pressed):
        hit = pressed and not self.was
        self.was = pressed
        return hit
