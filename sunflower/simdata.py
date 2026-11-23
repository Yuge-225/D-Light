"""Fake days of badge data, for building the sunflower before the badge exists."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta

from .logic.exposure import Sample

# (outdoor windows as (start_hour, minutes), peak UV index, outdoor lux)
PROFILES = {
    "winter":  ([(8.5, 6), (17.2, 6)], 1.0, 4000),    # commute in the dark-ish, indoors all day
    "short":   ([(12.2, 18)], 1.5, 8000),            # one short lunch walk
    "cloudy":  ([(8.5, 8), (12.3, 25), (17.0, 8)], 1.5, 8000),
    "sunny":   ([(8.4, 10), (12.0, 40), (16.5, 15)], 2.5, 40000),
    "beach":   ([(10.0, 300)], 8.0, 90000),          # sunscreen case
}


# A plausible New York winter week, oldest first (used by the 'w' demo command).
DEMO_WEEK = ["sunny", "cloudy", "winter", "winter", "short", "winter"]


def make_week(kinds: list[str] = DEMO_WEEK, end: date | None = None) -> dict[str, list[Sample]]:
    """Samples for the days before `end` (default today), one kind per day, oldest first."""
    end = end or date.today()
    out = {}
    for i, kind in enumerate(kinds):
        d = end - timedelta(days=len(kinds) - i)
        out[d.isoformat()] = make_day(kind, d, seed=i)
    return out


def make_day(kind: str, day: date | None = None, seed: int | None = None) -> list[Sample]:
    windows, peak_uvi, out_lux = PROFILES[kind]
    rng = random.Random(seed if seed is not None else kind)
    day = day or date.today()
    start = datetime.combine(day, datetime.min.time()) + timedelta(hours=7)
    samples = []
    for m in range(12 * 60):                       # 07:00 → 19:00, one per minute
        t = start + timedelta(minutes=m)
        h = t.hour + t.minute / 60
        outside = any(s <= h < s + mins / 60 for s, mins in windows)
        sun = max(0.0, math.cos((h - 12.5) / 6 * math.pi / 2))  # 0 at night, 1 at noon
        if outside:
            lux = out_lux * (0.3 + 0.7 * sun) * rng.uniform(0.7, 1.1)
            uvi = peak_uvi * sun ** 2 * rng.uniform(0.8, 1.1)
        else:
            lux = rng.uniform(150, 500)            # office light
            uvi = 0.0
        samples.append(Sample(t.timestamp(), round(lux, 1), round(uvi, 2)))
    return samples
