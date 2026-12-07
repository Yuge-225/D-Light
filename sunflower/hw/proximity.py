"""Three proximity sensors (left / center / right) behind an I2C multiplexer.

All three VCNL4040s share address 0x60, so each sits on its own mux channel.
Mount them on the pot/base (not on the moving head) so readings don't depend
on where the head is pointing.

NOTE: VCNL4040 only sees ~20 cm. For room-scale following, swap in VL53L1X ToF
sensors: implement `read()` the same way (return "closeness", bigger = nearer).
"""

from __future__ import annotations

import math
import time

from .. import config as C


def make_sensitive(sensor):
    """Defaults (50 mA LED, 1T integration) only see a hand at ~2-3 cm.
    Max LED current and longest integration roughly multiply the range."""
    import adafruit_vcnl4040 as v
    sensor.led_current = v.VCNL4040.LED_200MA
    sensor.proximity_integration_time = v.VCNL4040.PS_8T
    sensor.led_duty_cycle = v.VCNL4040.LED_1_40
    return sensor


class RealProximity:
    def __init__(self):
        import board
        import adafruit_tca9548a
        import adafruit_vcnl4040
        i2c = board.I2C()
        mux = adafruit_tca9548a.TCA9548A(i2c, address=C.MUX_ADDRESS)
        self.sensors = [make_sensitive(adafruit_vcnl4040.VCNL4040(mux[ch]))
                        for ch in C.PROX_MUX_CHANNELS]
        for s in self.sensors:
            try:
                s.light_integration_time = adafruit_vcnl4040.VCNL4040.ALS_80MS   # widest light range
            except OSError:
                pass

    def read(self) -> list[float]:
        out = []
        for s in self.sensors:
            try:
                out.append(float(s.proximity))
            except OSError:  # loose Qwiic cable shouldn't crash the flower
                out.append(0.0)
        return out


    def read_light(self) -> list[float]:
        """Ambient light of the three sensors (raw counts), for the pocket sun."""
        out = []
        for s in self.sensors:
            try:
                out.append(float(s.light))
            except OSError:
                out.append(0.0)
        return out


class SimProximity:
    """A pretend person who walks back and forth in front of the flower."""

    def __init__(self):
        self.present = False
        self.t0 = time.monotonic()

    def person_angle(self) -> float:
        return 45 * math.sin((time.monotonic() - self.t0) * 0.4)

    sim_light: str | None = None     # "left" / "center" / "right": a pretend flashlight

    def read_light(self) -> list[float]:
        vals = [2000.0, 2100.0, 2900.0]
        if self.sim_light in ("left", "center", "right"):
            vals[("left", "center", "right").index(self.sim_light)] *= 12
        return vals

    def read(self) -> list[float]:
        base = 5.0
        if not self.present:
            return [base] * 3
        a = self.person_angle()
        return [base + 120 * math.exp(-((a - sa) / 35) ** 2) for sa in C.PROX_SENSOR_ANGLES]
