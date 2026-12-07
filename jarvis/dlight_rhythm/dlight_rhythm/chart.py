"""Chart JSON: load, save, validate.

Format:
    {"title": "...", "bpm": 132.0, "duration_s": 51.16, "audio_offset_s": 0.0,
     "notes": [{"t": 3.6364, "d": "left"}, ...]}
"""

from __future__ import annotations

import json
import math

from .contract import MIN_NOTE_GAP_S, Chart, Direction, Note

_EPS = 1e-6   # float slack for the gap check (times are rounded to 0.1 ms)


def validate(chart: Chart) -> None:
    """Raise ValueError if notes are unsorted, closer than MIN_NOTE_GAP_S, or outside [0, duration]."""
    if not isinstance(chart.duration_s, (int, float)) or not math.isfinite(chart.duration_s) \
            or chart.duration_s <= 0:
        raise ValueError(f"chart duration must be a positive number, got {chart.duration_s!r}")
    if not isinstance(chart.bpm, (int, float)) or not math.isfinite(chart.bpm) or chart.bpm <= 0:
        raise ValueError(f"chart bpm must be a positive number, got {chart.bpm!r}")
    if not isinstance(chart.audio_offset_s, (int, float)) or not math.isfinite(chart.audio_offset_s):
        raise ValueError(f"chart audio_offset_s must be a number, got {chart.audio_offset_s!r}")
    prev = None
    for i, n in enumerate(chart.notes):
        if not isinstance(n, Note) or not isinstance(n.direction, Direction):
            raise ValueError(f"note {i} is not a Note with a Direction: {n!r}")
        if not isinstance(n.t, (int, float)) or not math.isfinite(n.t):
            raise ValueError(f"note {i} has a bad time {n.t!r}")
        if n.t < 0 or n.t > chart.duration_s:
            raise ValueError(f"note {i} at {n.t} s is outside [0, {chart.duration_s}]")
        if prev is not None:
            if n.t < prev:
                raise ValueError(f"notes unsorted: note {i} at {n.t} s comes after {prev} s")
            if n.t - prev < MIN_NOTE_GAP_S - _EPS:
                raise ValueError(f"notes {i - 1} and {i} are {n.t - prev:.3f} s apart "
                                 f"(minimum {MIN_NOTE_GAP_S} s)")
        prev = n.t


def to_json(chart: Chart) -> str:
    return json.dumps({
        "title": chart.title,
        "bpm": chart.bpm,
        "duration_s": chart.duration_s,
        "audio_offset_s": chart.audio_offset_s,
        "notes": [{"t": n.t, "d": n.direction.value} for n in chart.notes],
    }, ensure_ascii=False, indent=None)


def from_json(text: str) -> Chart:
    """Inverse of to_json; validates. Any malformed input raises ValueError."""
    try:
        obj = json.loads(text)
        notes = tuple(Note(float(n["t"]), Direction(n["d"])) for n in obj["notes"])
        chart = Chart(title=str(obj["title"]), bpm=float(obj["bpm"]), notes=notes,
                      duration_s=float(obj["duration_s"]),
                      audio_offset_s=float(obj.get("audio_offset_s", 0.0)))
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"not a chart: {e!r}") from e
    validate(chart)
    return chart


def load(path: str) -> Chart:
    with open(path, "r", encoding="utf-8") as f:
        return from_json(f.read())


def save(chart: Chart, path: str) -> None:
    validate(chart)
    with open(path, "w", encoding="utf-8") as f:
        f.write(to_json(chart))
        f.write("\n")
