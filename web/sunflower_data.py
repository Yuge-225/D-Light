"""Read the sunflower program's data folder (read-only).

The real chain is: badge -> badge_dock.py -> sunflower program (POST /api/sync
on port 8765) -> <data>/samples/YYYY-MM-DD.jsonl, one {"t","lux","uvi"} per
line, t = Unix seconds. The web flower only reads those files, so the web
page and the physical flower always judge the same samples.

Day numbers use the sunflower's own rules. When SUNFLOWER_REPO points at the
teammates' repository (Yuge-225/D-Light), its config and summarize() are
imported, so a threshold changed there changes here too. Without it, the
copies of their numbers below are used.
"""

import datetime as dt
import json
import os
import sys

# Copies of sunflower/config.py (Yuge-225/D-Light, November 23, 2026).
BRIGHT_LUX = 1000
SUN_FULL_LUX = 10000     # a minute counts in full from here; from BRIGHT_LUX up, in proportion
BRIGHT_TARGET_MIN = 30
MORNING_END_H = 12
SAMPLE_GAP_CAP_S = 300
MORNING_START_H = 6
NIGHT_START_H = 20
UVI_TO_W_M2 = 0.025      # 1 UV index = 25 mW/m² erythemally weighted

_their_summarize = None
_repo = os.environ.get("SUNFLOWER_REPO")
if _repo and os.path.isdir(os.path.join(_repo, "sunflower")):
    sys.path.insert(0, _repo)
    try:
        from sunflower import config as _C
        from sunflower.logic import exposure as _E
        BRIGHT_LUX = _C.BRIGHT_LUX
        SUN_FULL_LUX = getattr(_C, "SUN_FULL_LUX", SUN_FULL_LUX)
        BRIGHT_TARGET_MIN = _C.BRIGHT_TARGET_MIN
        MORNING_END_H = _C.MORNING_END_H
        SAMPLE_GAP_CAP_S = _C.SAMPLE_GAP_CAP_S
        MORNING_START_H = _C.MORNING_START_H
        NIGHT_START_H = _C.NIGHT_START_H
        _their_summarize = _E
    except Exception as e:  # their package needs nothing special, but don't die if it moves
        print(f"[sunflower_data] could not import the sunflower program ({e}); using built-in copies")


def default_data_dir():
    """The demo wrapper's folder if it exists, else the sunflower repo's data/."""
    demo = os.path.expanduser("~/dlight_badge/demo_data")
    if os.path.isdir(demo):
        return demo
    if _repo:
        return os.path.join(_repo, "data")
    return demo


def _load(path):
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip(" \t\r\n\x00�")
            if line:
                try:   # a power cut mid-write leaves a half line or zero bytes: skip it
                    d = json.loads(line)
                    out.append((float(d["t"]), float(d["lux"]), float(d.get("uvi", 0.0))))
                except (ValueError, KeyError, TypeError):
                    pass
    out.sort()
    return out


def sun_weight(lux):
    """The sunflower's rule: 0 below BRIGHT_LUX, then in proportion up to 1 at SUN_FULL_LUX."""
    return 0.0 if lux < BRIGHT_LUX else min(1.0, lux / SUN_FULL_LUX)


def summarize_day(date, samples):
    """One day of (t, lux, uvi) -> the numbers the web flower shows."""
    hourly = [{"hour": h, "sun_minutes": 0.0, "lux_sum": 0.0, "n": 0} for h in range(24)]
    sun_s = morning_s = uv_j = 0.0
    max_lux, peak, max_uvi = 0.0, None, 0.0
    first = last = None
    for i, (t, lux, uvi) in enumerate(samples):
        # Same rule as the sunflower: a sample stands for the time until the next one, capped.
        step = min(samples[i + 1][0] - t, SAMPLE_GAP_CAP_S) if i + 1 < len(samples) else 60.0
        when = dt.datetime.fromtimestamp(t)          # Pi local time, as the sunflower files days
        h = hourly[when.hour]
        h["lux_sum"] += lux
        h["n"] += 1
        max_uvi = max(max_uvi, uvi)
        uv_j += max(uvi, 0.0) * UVI_TO_W_M2 * step    # erythemal UV dose (J/m²), for vitamin D
        if lux > max_lux:
            max_lux, peak = lux, when.strftime("%H:%M")
        w = sun_weight(lux)                      # sun minutes, weighted by how strong the light was
        if w:
            sun_s += step * w
            h["sun_minutes"] += step * w / 60
            if when.hour < MORNING_END_H:
                morning_s += step * w
            hhmm = when.strftime("%H:%M")
            first = first or hhmm
            last = hhmm
    day = {
        "date": date,
        "samples": len(samples),
        "sun_minutes": sun_s / 60,
        "morning_sun_minutes": morning_s / 60,
        "max_lux": max_lux,
        "peak_time": peak,
        "max_uvi": max_uvi,
        "uv_dose_j_m2": uv_j,
        "first_sun": first,
        "last_sun": last,
        "hourly": hourly,
        "flower_state": None,
        "vitd_iu": None,
    }
    if _their_summarize:
        s = _their_summarize.summarize([_their_summarize.Sample(t, l, u) for t, l, u in samples])
        day["sun_minutes"] = s.bright_minutes          # their number wins
        day["morning_sun_minutes"] = s.morning_bright_minutes
        day["flower_state"] = s.state                   # happy / okay / droopy / too_much
        day["vitd_iu"] = s.vitd_iu
    return day


class SunflowerData:
    """Caches day summaries; re-reads a day file only when it changes."""

    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "samples")
        self._cache = {}   # date -> (signature, summary)

    def signatures(self):
        sig = {}
        if not os.path.isdir(self.dir):
            return sig
        for name in os.listdir(self.dir):
            if name.endswith(".jsonl") and len(name) == 16:
                st = os.stat(os.path.join(self.dir, name))
                sig[name[:10]] = (st.st_mtime_ns, st.st_size)
        return sig

    def days(self):
        out = {}
        for date, sig in self.signatures().items():
            hit = self._cache.get(date)
            if not hit or hit[0] != sig:
                samples = _load(os.path.join(self.dir, date + ".jsonl"))
                hit = (sig, summarize_day(date, samples))
                self._cache[date] = hit
            if hit[1]["samples"]:
                out[date] = hit[1]
        return out

    def write_day(self, date, samples):
        """Demo only: write one whole day of (t, lux, uvi), replacing the file."""
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, date + ".jsonl")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for t, lux, uvi in samples:
                f.write(json.dumps({"t": t, "lux": lux, "uvi": uvi}) + "\n")
        os.replace(tmp, path)
