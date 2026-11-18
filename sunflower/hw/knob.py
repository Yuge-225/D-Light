"""Rotary encoder: turn to scrub through the week, press to hear about a day."""

from __future__ import annotations

from .. import config as C


class Knob:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self._last = 0
        self._was_pressed = False
        if sim:
            return
        if C.KNOB_TYPE == "seesaw":
            import board
            from adafruit_seesaw import digitalio, rotaryio, seesaw
            bus = board.I2C()
            if C.KNOB_MUX_CHANNEL is not None:
                import adafruit_tca9548a
                bus = adafruit_tca9548a.TCA9548A(bus, address=C.MUX_ADDRESS)[C.KNOB_MUX_CHANNEL]
            ss = seesaw.Seesaw(bus, addr=C.KNOB_ADDRESS)
            ss.pin_mode(24, ss.INPUT_PULLUP)
            self._enc = rotaryio.IncrementalEncoder(ss)
            self._btn = digitalio.DigitalIO(ss, 24)
            self._pos = lambda: -self._enc.position  # clockwise = positive
            self._down = lambda: not self._btn.value
        else:
            import qwiic_twist
            tw = qwiic_twist.QwiicTwist()
            tw.begin()
            self._pos = lambda: tw.count
            self._down = lambda: tw.pressed
        self._last = self._pos()

    def delta(self) -> int:
        """Clicks turned since last call."""
        if self.sim:
            return 0
        p = self._pos()
        d, self._last = p - self._last, p
        return d

    def clicked(self) -> bool:
        """True once per press."""
        if self.sim:
            return False
        down = self._down()
        fired = down and not self._was_pressed
        self._was_pressed = down
        return fired
