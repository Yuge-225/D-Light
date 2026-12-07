"""The loop of one Rhythm Round: countdown, music + falling arrows, result screen.

Timing rules:
- Input is polled on every iteration (about poll_hz times a second). Each direction
  event is judged at its own timestamp (event.t - t0), never at loop time, so an event
  stamped when it happened (scripted, autoplay) is judged exactly however late it is polled.
- A frame is drawn only when 1/fps has passed since the last one.
- Real inputs (JoystickInput, KeyboardInput) stamp an event with the time of the poll
  that saw it, so judging is only as exact as the polling. Input is not read while
  ``screen.show`` runs: a screen whose show() blocks makes presses late, and a fast
  swing from one side to the other can be missed. Screens must therefore return quickly
  (the Screen contract); TftScreen hands its SPI push to a worker thread. If show() still
  blocks for long on average, one line is printed after the round.
- Arrows are drawn ``screen.latency_s`` ahead (if the screen has it, at most 0.1 s), so
  they reach the hit row on the glass, not just in the image, at the note's time.
- About 0.5 s into the song, ``music.is_playing()`` is asked once, so a player that died
  at once (no PipeWire session, no sink) prints its reason instead of a silent round.

Errors: OSError / RuntimeError from an adapter (input, screen, music, should_abort)
abort the round cleanly (Result.aborted = True, one printed line). Any other
exception is a programming error and propagates. Music is always stopped.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from .contract import (
    COUNTDOWN_S,
    GOOD_WINDOW_S,
    Chart,
    Clock,
    Direction,
    FrameState,
    InputEvent,
    InputSource,
    MusicPlayer,
    Result,
    Screen,
    Verdict,
)
from .judge import Judge

ADAPTER_ERRORS = (OSError, RuntimeError)
MUSIC_CHECK_S = 0.5          # song time at which the music player is asked once if it still plays
SLOW_SHOW_S = 0.020          # a mean blocking show() above this is reported after the round
MAX_DISPLAY_LEAD_S = 0.1     # cap on drawing arrows ahead for the screen's own delay


class MonotonicClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        if s > 0:
            time.sleep(s)


class _AdapterFailure(Exception):
    """An adapter raised OSError/RuntimeError; the round stops cleanly."""

    def __init__(self, what: str, exc: BaseException):
        super().__init__(f"{what} failed: {type(exc).__name__}: {exc}")


def _call(what: str, fn, *args):
    try:
        return fn(*args)
    except ADAPTER_ERRORS as exc:
        raise _AdapterFailure(what, exc) from exc


def _log(msg: str) -> None:
    print(f"[rhythm] {msg}", flush=True)


class _Round:
    def __init__(self, chart: Chart, wav_path: Optional[str], music: MusicPlayer, inp: InputSource,
                 screen: Screen, clock: Clock, fps: float, poll_hz: float, show_result_s: float,
                 should_abort: Optional[Callable[[], bool]], render, on_event=None):
        if fps <= 0 or poll_hz <= 0:
            raise ValueError("fps and poll_hz must be positive")
        self.chart = chart
        self.wav_path = wav_path
        self.music = music
        self.inp = inp
        self.screen = screen
        self.clock = clock
        self.frame_period = 1.0 / fps
        self.poll_period = 1.0 / poll_hz
        self.show_result_s = show_result_s
        self.should_abort = should_abort
        self.render = render
        self.on_event = on_event       # on_event(kind, **info): "start" / "hit" / "end", for the Sunflower
        self.judge = Judge(chart)
        self.end_song_t = max(chart.duration_s, self.judge.last_note_time + GOOD_WINDOW_S)
        self.last_verdict: Optional[Verdict] = None
        self.last_verdict_song_t = 0.0
        self.frames = 0
        self.show_s_total = 0.0      # time spent inside screen.show (input is not read meanwhile)
        self.shows = 0
        self.music_checked = False

    # --- adapter wrappers ---------------------------------------------------------

    def poll(self) -> list[InputEvent]:
        events = _call("input poll", self.inp.poll)
        return sorted(events or [], key=lambda e: e.t)

    def show(self, img) -> None:
        t = self.clock.now()
        try:
            _call("screen show", self.screen.show, img)
        finally:
            self.show_s_total += self.clock.now() - t
            self.shows += 1

    def display_lead_s(self) -> float:
        lead = getattr(self.screen, "latency_s", 0.0)
        if not isinstance(lead, (int, float)) or lead != lead:
            return 0.0
        return min(MAX_DISPLAY_LEAD_S, max(0.0, float(lead)))

    def check_music(self) -> None:
        """Ask the player once whether it still plays; SubprocessMusic prints why if it died."""
        if self.music_checked or self.wav_path is None:
            return
        self.music_checked = True
        try:
            self.music.is_playing()
        except ADAPTER_ERRORS as exc:
            _log(f"music check failed: {type(exc).__name__}: {exc}")

    def report_slow_screen(self) -> None:
        if self.shows and self.show_s_total / self.shows > SLOW_SHOW_S:
            _log(f"screen.show blocked {self.show_s_total / self.shows * 1000:.0f} ms on average; "
                 "the stick is not read meanwhile, so presses may be judged late")

    def abort_reason(self, include_lost: bool = True) -> Optional[str]:
        if getattr(self.inp, "quit", False):
            return "quit key"
        if include_lost and getattr(self.inp, "lost", False):
            return "input lost"
        if self.should_abort is not None and _call("should_abort", self.should_abort):
            return "abort requested"
        return None

    def wait_step(self, iteration_start: float, until: Optional[float] = None) -> None:
        """Sleep what is left of one poll period (never past `until`)."""
        now = self.clock.now()
        remaining = self.poll_period - (now - iteration_start)
        if until is not None:
            remaining = min(remaining, until - now)
        if remaining > 0:
            self.clock.sleep(remaining)

    def new_image(self):
        return self.render.new_image(self.screen.width, self.screen.height)

    # --- phases -------------------------------------------------------------------

    def countdown(self) -> Optional[str]:
        """3, 2, 1 over COUNTDOWN_S; input polled and discarded. Returns an abort reason or None."""
        digits = (3, 2, 1)
        step = COUNTDOWN_S / len(digits)
        start = self.clock.now()
        for i, n in enumerate(digits):
            img = self.new_image()
            self.render.draw_countdown(img, n, self.chart.title)
            self.show(img)
            end = start + (i + 1) * step
            while True:
                it = self.clock.now()
                self.poll()
                reason = self.abort_reason()
                if reason:
                    return reason
                if self.clock.now() >= end:
                    break
                self.wait_step(it, until=end)
        return None

    def emit(self, kind: str, **info) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(kind, **info)
        except Exception as e:      # the Sunflower link must never stop a round
            _log(f"event {kind} not sent: {e}")

    def note_verdict(self, verdict: Verdict, song_t: float) -> None:
        self.emit("hit", verdict=verdict.value, combo=self.judge.combo)
        if self.last_verdict is None or song_t >= self.last_verdict_song_t:
            self.last_verdict = verdict
            self.last_verdict_song_t = song_t

    def play(self) -> Optional[str]:
        """Music plus falling arrows until the chart is over. Returns an abort reason or None."""
        if self.wav_path is not None:
            t0 = _call("music start", self.music.start, self.wav_path)
        else:
            t0 = self.clock.now()
        if hasattr(self.inp, "start_time"):
            self.inp.start_time = t0
        self.emit("start", t0=t0 + self.chart.audio_offset_s, bpm=self.chart.bpm,
                  duration_s=self.end_song_t, title=self.chart.title)
        judge = self.judge
        last_render: Optional[float] = None
        while True:
            it = self.clock.now()
            for ev in self.poll():
                if ev.direction is None or not ev.pressed:
                    continue  # the button does nothing during a round
                ev_song_t = ev.t - t0
                j = judge.press(ev_song_t, ev.direction)
                if j is not None:
                    self.note_verdict(j.verdict, ev_song_t)
            song_t = self.clock.now() - t0
            for j in judge.advance(song_t):
                self.note_verdict(j.verdict, song_t)
            if song_t >= MUSIC_CHECK_S:
                self.check_music()
            reason = self.abort_reason()
            if reason:
                return reason
            if judge.done and song_t >= self.chart.duration_s:
                self.check_music()
                return None
            now = self.clock.now()
            if last_render is None or now - last_render >= self.frame_period:
                last_render = now
                self.draw_frame(song_t)
            self.wait_step(it)

    def draw_frame(self, song_t: float) -> None:
        held = _call("input held", self.inp.held)
        if self.last_verdict is None:
            age = 99.0
        else:
            age = max(0.0, song_t - self.last_verdict_song_t)
        progress = song_t / self.end_song_t if self.end_song_t > 0 else 1.0
        state = FrameState(
            # The renderer places a note at (note.t - state.song_t); subtracting the chart's
            # audio offset makes arrows cross the hit row exactly when they are judged.
            # display_lead_s: the frame reaches the glass that much later than song_t.
            song_t=song_t - self.chart.audio_offset_s + self.display_lead_s(),
            visible=self.judge.visible(song_t),
            last_verdict=self.last_verdict,
            last_verdict_age_s=age,
            held=held if isinstance(held, Direction) else None,
            score=self.judge.score,
            combo=self.judge.combo,
            progress=min(1.0, max(0.0, progress)),
        )
        img = self.new_image()
        self.render.draw_frame(img, state)
        self.show(img)
        self.frames += 1

    def show_result(self, result: Result) -> None:
        """Result screen for show_result_s; a button press (or the quit key) skips it."""
        img = self.new_image()
        self.render.draw_result(img, result)
        self.show(img)
        deadline = self.clock.now() + max(0.0, self.show_result_s)
        while self.clock.now() < deadline:
            it = self.clock.now()
            if any(ev.direction is None and ev.pressed for ev in self.poll()):
                return
            if self.abort_reason(include_lost=False):
                return
            self.wait_step(it, until=deadline)

    def stop_music(self) -> None:
        try:
            self.music.stop()
        except ADAPTER_ERRORS as exc:
            _log(f"music stop failed: {type(exc).__name__}: {exc}")


def play_round(chart: Chart, wav_path: Optional[str], music: MusicPlayer, inp: InputSource, screen: Screen,
               clock: Optional[Clock] = None, *, fps: float = 30.0, poll_hz: float = 200.0,
               show_result_s: float = 4.0, should_abort=None, on_event=None) -> Result:
    """Play one Rhythm Round and return its Result (aborted=True if stopped early).
    on_event(kind, **info), if given: "start" (t0 = clock time of beat 0, bpm, duration_s),
    "hit" (verdict, combo) for every judged note, "end" (grade, aborted)."""
    from . import render  # lazy: keeps this module importable without the renderer

    rnd = _Round(chart, wav_path, music, inp, screen, clock or MonotonicClock(), fps, poll_hz,
                 show_result_s, should_abort, render, on_event)
    reason: Optional[str] = None
    try:
        try:
            reason = rnd.countdown()
            if reason is None:
                reason = rnd.play()
        except _AdapterFailure as failure:
            reason = str(failure)
    finally:
        rnd.stop_music()
    rnd.report_slow_screen()

    result = rnd.judge.result()
    result.aborted = reason is not None
    rnd.emit("end", grade=result.grade, aborted=result.aborted)
    if reason is not None:
        _log(f"round aborted: {reason}")
    try:
        rnd.show_result(result)
    except _AdapterFailure as failure:
        _log(f"result screen skipped: {failure}")
    return result
