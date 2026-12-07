"""Frozen interface contract for the D-Light rhythm game.

Every other module in this package codes against these names. Do not change a
name, field or signature here without changing every user of it; add, don't edit.

Rules that hold for the whole package (see ../CONTRACT.md for the full spec):
- Pure standard library + Pillow. No pygame, numpy, Blinka or flower imports
  anywhere in `dlight_rhythm/` except inside `inputs.JoystickInput` and
  `screens.TftScreen`, which import hardware libraries lazily in __init__.
- The game runs on the Care Controller (jarvis): 135x240 colour portrait screen,
  Qwiic joystick on the plain I2C bus, its own speaker. See docs/adr/0002.
- Python 3.11 compatible (the Pi runs 3.11).
- Times are float seconds. "Song time" 0.0 is the first audio sample of the song.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Optional, Protocol, runtime_checkable


class Direction(enum.Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


class Verdict(enum.Enum):
    PERFECT = "perfect"
    GOOD = "good"
    MISS = "miss"


# --- timing and scoring constants (tunable, but only here) ---------------------
PERFECT_WINDOW_S = 0.080   # |press - note| <= this -> PERFECT
GOOD_WINDOW_S = 0.160      # <= this -> GOOD; a note unjudged after note.t + GOOD_WINDOW_S -> MISS
MIN_NOTE_GAP_S = 0.20      # charts never put two notes closer than this
POINTS = {Verdict.PERFECT: 100, Verdict.GOOD: 50, Verdict.MISS: 0}
GRADE_THRESHOLDS = (("S", 0.95), ("A", 0.85), ("B", 0.70), ("C", 0.0))  # accuracy -> grade, first match
LEAD_IN_S = 1.6            # arrows are visible this long before their beat (fall from the top to the hit row)
COUNTDOWN_S = 3.0          # "3 2 1" before the music starts


@dataclass(frozen=True)
class Note:
    t: float                 # song time of the beat, seconds
    direction: Direction


@dataclass(frozen=True)
class Chart:
    title: str
    bpm: float
    notes: tuple[Note, ...]  # sorted by t, gaps >= MIN_NOTE_GAP_S
    duration_s: float        # length of the song; the round ends at max(duration_s, last note + GOOD_WINDOW_S)
    audio_offset_s: float = 0.0  # added to every note time; per-song correction


@dataclass(frozen=True)
class Judgement:
    note: Note
    verdict: Verdict
    error_s: Optional[float]  # press time - note time; None for a MISS with no press


@dataclass
class Result:
    perfect: int = 0
    good: int = 0
    miss: int = 0
    score: int = 0
    max_score: int = 0
    max_combo: int = 0
    grade: str = "C"
    aborted: bool = False     # True if the round was stopped early (input lost, quit key)

    @property
    def accuracy(self) -> float:
        return self.score / self.max_score if self.max_score else 0.0

    def to_dict(self) -> dict:
        return {"perfect": self.perfect, "good": self.good, "miss": self.miss, "score": self.score,
                "max_score": self.max_score, "max_combo": self.max_combo, "grade": self.grade,
                "accuracy": round(self.accuracy, 4), "aborted": self.aborted}


@dataclass
class FrameState:
    """Everything the renderer needs for one frame. Built by game.py, drawn by render.py."""
    song_t: float                          # current song time
    visible: list[Note] = field(default_factory=list)   # unjudged notes with song_t - GOOD <= t <= song_t + LEAD_IN_S
    last_verdict: Optional[Verdict] = None  # most recent judgement, for the flash text
    last_verdict_age_s: float = 99.0        # seconds since it happened
    held: Optional[Direction] = None        # direction the stick is pushed right now (hit-box feedback)
    score: int = 0
    combo: int = 0
    progress: float = 0.0                   # 0..1 through the song


@dataclass(frozen=True)
class InputEvent:
    t: float                  # monotonic clock time of the press (same clock as Clock.now())
    direction: Optional[Direction]  # None means the button
    pressed: bool = True      # always True for directions (edge-triggered); button: True on press


# --- ports: implemented by adapters, consumed by game.py -------------------------

@runtime_checkable
class Clock(Protocol):
    def now(self) -> float: ...            # monotonic seconds
    def sleep(self, s: float) -> None: ...


@runtime_checkable
class InputSource(Protocol):
    def poll(self) -> list[InputEvent]:
        """Non-blocking. Returns new edge events since the last call, oldest first.
        A direction event fires when the stick enters that direction from neutral;
        the stick must return to neutral before any direction fires again."""
        ...

    def held(self) -> Optional[Direction]:
        """Direction currently held (after the last poll), or None at rest."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class Screen(Protocol):
    width: int
    height: int

    def show(self, image) -> None:
        """Push one PIL Image (mode "RGB", width x height) to the display. Must not block for long."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class MusicPlayer(Protocol):
    def start(self, wav_path: str) -> float:
        """Start playback now. Returns the Clock.now() value at which song time 0 is
        expected to be heard (start call time + the player's latency estimate)."""
        ...

    def stop(self) -> None: ...

    def is_playing(self) -> bool: ...
