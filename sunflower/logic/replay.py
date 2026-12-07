"""Replay today: the day's badge samples cut into short time slots, played back fast.

Used by the flower (head, face, OLED) and sent to the laptop app (/api/today), so both
show the same timeline.
"""

from __future__ import annotations

import math
from datetime import datetime

from .. import config as C
from .exposure import Sample, sun_weight

SLOT_MIN = 15            # one frame per 15 minutes of the day
LUX_FULL = 20000         # light level 1.0 (bright sun); log scale below it


def light_level(lux: float) -> float:
    """0..1 on a log scale: ~0 in a dim room, ~0.7 at 1000 lux, 1.0 in full sun."""
    if lux <= 1:
        return 0.0
    return max(0.0, min(1.0, math.log10(lux) / math.log10(LUX_FULL)))


def timeline(samples: list[Sample], slot_min: int = SLOT_MIN) -> list[dict]:
    """One dict per slot from the first to the last sample:
    {t, clock, lux, level, bright_min (in this slot), total_bright_min (so far), outside (bool)}."""
    if not samples:
        return []
    samples = sorted(samples, key=lambda s: s.t)
    slot_s = slot_min * 60
    start = samples[0].t - samples[0].t % slot_s
    slots: dict[int, list[Sample]] = {}
    for s in samples:
        slots.setdefault(int((s.t - start) // slot_s), []).append(s)
    out, total = [], 0.0
    for i in range(max(slots) + 1):
        group = slots.get(i, [])
        t = start + i * slot_s
        lux = sorted(g.lux for g in group)[len(group) // 2] if group else 0.0
        # each sample stands for one minute (the badge logs once a minute)
        bright = float(sum(sun_weight(g.lux) for g in group))   # weighted by strength
        total += bright
        out.append({
            "t": t,
            "clock": datetime.fromtimestamp(t).strftime("%H:%M"),
            "lux": round(lux, 1),
            "level": round(light_level(lux), 3),
            "bright_min": bright,
            "total_bright_min": total,
            "outside": sum(1 for g in group if g.lux >= C.BRIGHT_LUX) >= slot_min / 2,
            "has_data": bool(group),
        })
    return out
