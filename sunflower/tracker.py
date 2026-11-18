"""Turn three proximity readings into a smooth head-pan target."""

from __future__ import annotations

from . import config as C


class Tracker:
    def __init__(self):
        self.baseline = [0.0, 0.0, 0.0]
        self.target = 0.0
        self.present = False
        self.last_seen = -1e9

    def calibrate(self, readings_list: list[list[float]]):
        """Call with a few readings taken while nobody is in front of the flower."""
        n = len(readings_list)
        self.baseline = [sum(r[i] for r in readings_list) / n for i in range(3)]

    def update(self, readings: list[float], now: float, dt: float, current_pan: float) -> float | None:
        """Returns the new pan angle to set, or None to leave the head alone."""
        w = [max(0.0, r - b) for r, b in zip(readings, self.baseline)]
        total = sum(w)
        if max(w) >= C.PROX_PRESENT_THRESHOLD:
            self.present = True
            self.last_seen = now
            # weighted average of the directions the sensors point to
            self.target = sum(wi * a for wi, a in zip(w, C.PROX_SENSOR_ANGLES)) / total
        elif now - self.last_seen > C.PROX_LOST_AFTER_S:
            self.present = False
            self.target = 0.0

        err = self.target - current_pan
        if abs(err) < C.TRACK_DEADBAND_DEG:
            return None
        step = err * C.TRACK_SMOOTHING
        max_step = C.TRACK_MAX_SPEED_DEG_S * dt
        step = max(-max_step, min(max_step, step))
        return current_pan + step
