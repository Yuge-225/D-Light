"""Expressive head gestures. Each one blocks until finished (1-3 s)."""

from __future__ import annotations

import math

from .hw.face import Face
from .hw.servos import Head, ease_in, ease_in_out, ease_out, ease_out_back

NEUTRAL_LIFT = 0.55


def greet(head: Head, face: Face):
    """Morning: wake up, stretch upward, look left-right, nod hello."""
    face.show("sleepy")
    head.move(pan=0, lift=0.2, duration=0.6)
    face.show("surprised")
    head.move(lift=0.85, duration=1.2, ease=ease_out_back)
    face.show("happy")
    head.move(pan=-25, duration=0.6)
    head.move(pan=25, duration=0.9)
    head.move(pan=0, duration=0.6)
    nod(head, times=2)
    head.move(lift=NEUTRAL_LIFT + 0.15, duration=0.6)


def nod(head: Head, times: int = 2, depth: float = 0.15):
    base = head.lift
    for _ in range(times):
        head.move(lift=base - depth, duration=0.25, ease=ease_in_out)
        head.move(lift=base, duration=0.3, ease=ease_out)


def happy(head: Head, face: Face, score: float = 1.0):
    """Enough sun: lift up proudly and wiggle side to side."""
    face.show("happy")
    head.move(pan=0, lift=0.3, duration=0.4)           # little crouch first
    head.move(lift=0.8 + 0.2 * min(score, 1.0), duration=1.0, ease=ease_out_back)
    for a in (12, -12, 8, -8, 0):
        head.move(pan=a, duration=0.25)


def okay(head: Head, face: Face, score: float = 0.5):
    face.show("neutral")
    head.move(pan=0, lift=0.35 + 0.4 * score, duration=1.2)
    nod(head, times=1, depth=0.1)


def droop(head: Head, face: Face, score: float = 0.0):
    """Too little sun: slow, heavy droop with a small sigh."""
    face.show("sad")
    head.move(pan=0, lift=0.45, duration=0.8)
    head.move(lift=0.5, duration=0.4)                  # inhale
    head.move(lift=0.05 + 0.2 * score, duration=2.2, ease=ease_in)
    head.move(pan=-8, duration=0.8)


def worried(head: Head, face: Face):
    """Too much sun: shake head 'no-no', then look up at the user."""
    face.show("worried")
    head.move(pan=0, lift=0.7, duration=0.6)
    for a in (-18, 18, -18, 18, 0):
        head.move(pan=a, duration=0.18, ease=ease_in_out)
    head.move(lift=0.8, duration=0.5)


def attentive(head: Head, face: Face):
    """Lean forward a bit, look curious."""
    face.show("surprised")
    head.move(lift=0.65, duration=0.6)
    face.show("neutral")


def sleep(head: Head, face: Face):
    face.show("sleepy")
    head.move(pan=0, lift=0.15, duration=2.5, ease=ease_in_out)


def lift_for(summary) -> float:
    """How high the head should be for a day's summary (None = no data)."""
    if summary is None:
        return 0.45
    if summary.state == "too_much":
        return 0.85
    return 0.08 + 0.87 * min(1.0, summary.score)


def face_for(summary) -> str:
    if summary is None:
        return "sleepy"
    return {"happy": "happy", "okay": "neutral", "droopy": "sad", "too_much": "worried"}[summary.state]


def show_day(head: Head, face: Face, summary, draw_face: bool = True):
    """Knob review: quickly take that day's posture (short move so scrubbing feels live)."""
    if draw_face:
        face.show(face_for(summary))
    head.move(pan=0, lift=lift_for(summary), duration=0.45, ease=ease_out)


def by_state(state: str):
    return {"happy": happy, "okay": okay, "droopy": droop}.get(state)


def breathe_offset(t: float) -> float:
    """Tiny idle up/down movement so the flower looks alive (add to lift)."""
    return 0.025 * math.sin(t * 2 * math.pi / 4.0)
