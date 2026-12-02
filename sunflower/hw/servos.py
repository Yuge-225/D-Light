"""Pan-tilt head on the Adafruit Servo pHAT (PCA9685).

Logical coordinates used everywhere else in the code:
  pan  : degrees, -PAN_LIMIT (user's left of flower) .. +PAN_LIMIT, 0 = straight ahead
  lift : 0.0 = fully drooped .. 1.0 = fully lifted
Calibration constants in config.py map these to raw servo angles.
"""

from __future__ import annotations

import math
import time
from typing import Callable

from .. import config as C


# ---- easing curves (t in 0..1 → 0..1) ----------------------------------------
def linear(t): return t
def ease_in_out(t): return 0.5 - 0.5 * math.cos(math.pi * t)
def ease_in(t): return t * t
def ease_out(t): return 1 - (1 - t) ** 2
def ease_out_back(t, s=1.7):  # overshoots a bit, then settles: feels bouncy/happy
    t -= 1
    return t * t * ((s + 1) * t + s) + 1


class _RealDriver:
    def __init__(self):
        from adafruit_servokit import ServoKit  # imported only on the Pi
        self.kit = ServoKit(channels=C.SERVO_CHANNELS)
        # The PCA9685 also answers the "all call" address 0x70 by default, which
        # is the Qwiic mux's address. Turn ALLCALL off (MODE1 bit 0) so they don't clash.
        # Must run before the mux is used, i.e. create Head before Proximity.
        pca = self.kit._pca
        pca.mode1_reg = pca.mode1_reg & ~0x01
        for ch in (C.PAN_CHANNEL, C.TILT_CHANNEL):
            self.kit.servo[ch].set_pulse_width_range(*C.SERVO_PULSE_RANGE)
            self.kit.servo[ch].actuation_range = 180

    def setup(self, channel: int):
        """Another servo on the same board (the leaves)."""
        self.kit.servo[channel].set_pulse_width_range(*C.SERVO_PULSE_RANGE)
        self.kit.servo[channel].actuation_range = 180

    def write(self, channel: int, angle: float):
        self.kit.servo[channel].angle = max(0.0, min(180.0, angle))

    def release(self, channel: int):
        self.kit.servo[channel].angle = None  # stop sending pulses (no buzzing)


class _SimDriver:
    def __init__(self):
        self.angles = {}

    def setup(self, channel):
        pass

    def write(self, channel, angle):
        self.angles[channel] = angle

    def release(self, channel):
        pass


class Head:
    def __init__(self, sim: bool = False, sleep: Callable[[float], None] = time.sleep):
        self.driver = _SimDriver() if sim else _RealDriver()
        self.sim = sim
        self._sleep = sleep
        self.pan = 0.0
        self.lift = 0.5
        self._write()

    # ---- mapping -------------------------------------------------------------
    @staticmethod
    def pan_to_servo(pan: float) -> float:
        pan = max(-C.PAN_LIMIT_DEG, min(C.PAN_LIMIT_DEG, pan))
        return C.PAN_CENTER_DEG + (-pan if C.PAN_INVERT else pan)

    @staticmethod
    def lift_to_servo(lift: float) -> float:
        lift = max(0.0, min(1.0, lift))
        return C.TILT_DOWN_DEG + lift * (C.TILT_UP_DEG - C.TILT_DOWN_DEG)

    def _write(self):
        self.driver.write(C.PAN_CHANNEL, self.pan_to_servo(self.pan))
        self.driver.write(C.TILT_CHANNEL, self.lift_to_servo(self.lift))

    # ---- motion --------------------------------------------------------------
    def set(self, pan: float | None = None, lift: float | None = None):
        """Jump immediately (used by tracking, which does its own smoothing)."""
        if pan is not None:
            self.pan = max(-C.PAN_LIMIT_DEG, min(C.PAN_LIMIT_DEG, pan))
        if lift is not None:
            self.lift = max(0.0, min(1.0, lift))
        self._write()

    def move(self, pan: float | None = None, lift: float | None = None,
             duration: float = 0.8, ease: Callable[[float], float] = ease_in_out):
        """Smoothly move to a pose. Blocks for `duration` seconds."""
        p0, l0 = self.pan, self.lift
        p1 = p0 if pan is None else pan
        l1 = l0 if lift is None else lift
        steps = max(1, int(duration * C.SERVO_UPDATE_HZ))
        for i in range(1, steps + 1):
            k = ease(i / steps)
            self.set(p0 + (p1 - p0) * k, l0 + (l1 - l0) * k)
            self._sleep(duration / steps)

    def release(self):
        self.driver.release(C.PAN_CHANNEL)
        self.driver.release(C.TILT_CHANNEL)
