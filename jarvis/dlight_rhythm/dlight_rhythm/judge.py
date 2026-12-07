"""Judging and scoring for one Rhythm Round. Pure: no clock, no I/O.

Song times passed in are times on the audio's own timeline (0.0 = first sample).
A note is due at ``note.t + chart.audio_offset_s`` ("note time" below).

Notes are always judged in chart order: a press only ever looks at the earliest
unjudged note, and before it does, every note whose window has already closed at
that press's time is turned into a MISS. So the unjudged notes are always a
suffix of the chart, and combos count in note order even when a press is judged
before the loop's ``advance()`` for that moment. Misses created inside ``press()``
are handed out by the next ``advance()`` call.
"""

from __future__ import annotations

from typing import Optional

from .contract import (
    GOOD_WINDOW_S,
    GRADE_THRESHOLDS,
    LEAD_IN_S,
    PERFECT_WINDOW_S,
    POINTS,
    Chart,
    Direction,
    Judgement,
    Note,
    Result,
    Verdict,
)


# Windows are inclusive ("<= PERFECT_WINDOW_S"); this absorbs float rounding such as
# 2.08 - 2.0 = 0.08000000000000007 so a press exactly on the edge counts as inside.
_EPS = 1e-9


def grade_for(accuracy: float) -> str:
    """First grade in GRADE_THRESHOLDS whose threshold the accuracy reaches."""
    for letter, threshold in GRADE_THRESHOLDS:
        if accuracy >= threshold:
            return letter
    return GRADE_THRESHOLDS[-1][0]


class Judge:
    def __init__(self, chart: Chart):
        self.chart = chart
        # Charts are validated sorted, but sorting here keeps the suffix invariant true regardless.
        self._notes: list[Note] = sorted(chart.notes, key=lambda n: n.t)
        self._times: list[float] = [n.t + chart.audio_offset_s for n in self._notes]
        self._next = 0                       # index of the earliest unjudged note
        self._pending: list[Judgement] = []  # misses created by press(), returned by advance()
        self.judgements: list[Judgement] = []  # every judgement so far, in note order
        self.perfect = 0
        self.good = 0
        self.miss = 0
        self.score = 0
        self.combo = 0
        self.max_combo = 0
        self.last: Optional[Judgement] = None

    # --- internal -----------------------------------------------------------------

    def _record(self, j: Judgement) -> Judgement:
        self._next += 1
        self.judgements.append(j)
        self.last = j
        self.score += POINTS[j.verdict]
        if j.verdict is Verdict.PERFECT:
            self.perfect += 1
            self.combo += 1
        elif j.verdict is Verdict.GOOD:
            self.good += 1
            self.combo += 1
        else:
            self.miss += 1
            self.combo = 0
        self.max_combo = max(self.max_combo, self.combo)
        return j

    def _expire(self, song_t: float) -> list[Judgement]:
        """MISS every unjudged note whose window closed before song_t."""
        out = []
        while (self._next < len(self._notes)
               and song_t - self._times[self._next] > GOOD_WINDOW_S + _EPS):
            out.append(self._record(Judgement(self._notes[self._next], Verdict.MISS, None)))
        return out

    # --- public -------------------------------------------------------------------

    def press(self, song_t: float, direction: Direction) -> Optional[Judgement]:
        """Judge one direction press at its own song time. None for a stray press."""
        self._pending.extend(self._expire(song_t))
        if self._next >= len(self._notes):
            return None
        note = self._notes[self._next]
        err = song_t - self._times[self._next]
        if abs(err) > GOOD_WINDOW_S + _EPS:
            return None  # the earliest unjudged note is still ahead: stray press, no penalty
        if direction is not note.direction:
            return self._record(Judgement(note, Verdict.MISS, err))
        verdict = Verdict.PERFECT if abs(err) <= PERFECT_WINDOW_S + _EPS else Verdict.GOOD
        return self._record(Judgement(note, verdict, err))

    def advance(self, song_t: float) -> list[Judgement]:
        """Notes whose window has closed by song_t become MISS. Returns the new misses,
        including any created while judging presses since the last call."""
        out = self._pending + self._expire(song_t)
        self._pending = []
        return out

    def visible(self, song_t: float) -> list[Note]:
        """Unjudged notes with note time in [song_t - GOOD_WINDOW_S, song_t + LEAD_IN_S]."""
        out = []
        lo, hi = song_t - GOOD_WINDOW_S - _EPS, song_t + LEAD_IN_S + _EPS
        for i in range(self._next, len(self._notes)):
            t = self._times[i]
            if t > hi:
                break
            if t >= lo:
                out.append(self._notes[i])
        return out

    @property
    def done(self) -> bool:
        return self._next >= len(self._notes)

    @property
    def last_note_time(self) -> float:
        """Note time (offset applied) of the last note, or 0.0 for an empty chart."""
        return self._times[-1] if self._times else 0.0

    def result(self) -> Result:
        max_score = POINTS[Verdict.PERFECT] * len(self._notes)
        r = Result(perfect=self.perfect, good=self.good, miss=self.miss, score=self.score,
                   max_score=max_score, max_combo=self.max_combo)
        r.grade = grade_for(r.accuracy)
        return r
