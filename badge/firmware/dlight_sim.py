# D-Light badge: a generated day for demos (SIMDUMP), sent over the cable like real records.
#
# Pure Python (CircuitPython and CPython). Nothing here touches the stored records: the
# day is computed on the fly, one record per minute from 07:00 until now (at most 19:00),
# and printed in the same format as DUMP, so the bridge reads it the same way. The bridge
# marks the upload as generated, never as measured.

KINDS = ("SUNNY", "DARK")
START_MIN = 7 * 60
END_MIN = 19 * 60

# (start minute, end minute, lux low, lux high, uvi low, uvi high) spent outside
OUTSIDE = {
    "SUNNY": ((8 * 60 + 30, 8 * 60 + 45, 8000, 15000, 0.4, 0.8),
              (12 * 60 + 15, 13 * 60 + 10, 15000, 40000, 1.5, 2.6),
              (17 * 60, 17 * 60 + 10, 3000, 6000, 0.2, 0.4)),
    "DARK": (),
}


class _Rand:
    """Small repeatable generator (same day every time for the same kind)."""

    def __init__(self, seed):
        self.s = seed & 0x7FFFFFFF or 1

    def uniform(self, a, b):
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return a + (b - a) * self.s / 0x7FFFFFFF


def day(kind, now_min):
    """[(lux, uvi)] one per minute, and the minutes between the last one and now.
    now_min = minutes since midnight (the badge has no clock; the bridge says it)."""
    kind = kind.upper()
    if kind not in KINDS:
        raise ValueError(kind)
    end = min(END_MIN, max(START_MIN + 60, now_min))     # at least an hour, even early in the day
    rng = _Rand(sum(ord(c) for c in kind) * 7919)
    out = []
    for m in range(START_MIN, end):
        lux, uvi = rng.uniform(120, 450) if kind == "DARK" else rng.uniform(200, 500), 0.0
        for a, b, lo, hi, ulo, uhi in OUTSIDE[kind]:
            if a <= m < b:
                lux, uvi = rng.uniform(lo, hi), rng.uniform(ulo, uhi)
        out.append((lux, uvi))
    gap = max(0, now_min - end)
    return out, gap


def bright_minutes(records, bright_lux=1000, full_lux=10000):
    """Sun minutes: each record (one minute) counts by how strong its light was."""
    return sum(min(1.0, lux / full_lux) for lux, _ in records if lux >= bright_lux)
