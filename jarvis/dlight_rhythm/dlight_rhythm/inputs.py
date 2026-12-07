"""Input sources for the rhythm game.

Every class here implements ``contract.InputSource``: ``poll()`` returns new
edge events (oldest first), ``held()`` says which direction is held right now,
``close()`` releases what the source took.

- ``ScriptedInput``  tests: a fixed list of events, released as the clock passes them.
- ``AutoPlayInput``  demo: presses every note of a Chart on time (plus an optional error).
- ``KeyboardInput``  Mac/dev: arrow keys, WASD, space/Enter, q in a terminal.
- ``JoystickInput``  jarvis: the SparkFun Qwiic Joystick read over I2C.

Hardware libraries (``board``) are imported lazily, only when a JoystickInput
is built without a bus. termios is imported only by KeyboardInput.
"""

from __future__ import annotations

import atexit
import os
import signal
import sys
import threading
import time
from typing import Optional

from .contract import Chart, Direction, InputEvent

HOLD_S = 0.15          # held() keeps reporting a pressed key/note direction this long

# Qwiic Joystick registers (SparkFun firmware v2.x)
JOY_ADDRESS = 0x20
REG_VERSION = 0x01
REG_DATA = 0x03         # X msb, X lsb, Y msb, Y lsb, button (0 = pressed)
JOY_CENTER = 512
LOCK_TIMEOUT_S = 0.050  # give up on the bus lock after this long -> failed read
LOST_AFTER = 20         # consecutive failed reads before .lost = True


def _log(msg: str) -> None:
    print(f"[rhythm] {msg}", flush=True)


def _clock_now(clock):
    """A now() function: the given clock's, or time.monotonic."""
    return clock.now if clock is not None else time.monotonic


# ----------------------------------------------------------------------------- scripted

class ScriptedInput:
    """Replays a fixed list of events. poll() returns the ones with t <= clock.now()
    that have not been returned yet, oldest first."""

    def __init__(self, events: list[InputEvent], clock):
        self._events = sorted(events, key=lambda e: e.t)   # stable: equal times keep their order
        self._clock = clock
        self._i = 0
        self._last_dir: Optional[InputEvent] = None
        self.quit = False
        self.lost = False

    def poll(self) -> list[InputEvent]:
        now = self._clock.now()
        out = []
        while self._i < len(self._events) and self._events[self._i].t <= now:
            ev = self._events[self._i]
            self._i += 1
            out.append(ev)
            if ev.direction is not None:
                self._last_dir = ev
        return out

    def held(self) -> Optional[Direction]:
        ev = self._last_dir
        if ev is not None and self._clock.now() - ev.t <= HOLD_S:
            return ev.direction
        return None

    def close(self) -> None:
        pass


# ----------------------------------------------------------------------------- autoplay

class AutoPlayInput:
    """Presses each note's direction at start_time + note.t + chart.audio_offset_s + error_s.

    Event times are the scheduled times (not the poll time), so a perfect autoplay
    judges PERFECT however coarse the polling is. start_time may be None and set
    later (play_round sets it after music.start()); setting it restarts the schedule
    from the first note. While start_time is None, poll() returns nothing."""

    def __init__(self, chart: Chart, clock, start_time: Optional[float] = None, error_s: float = 0.0):
        self._chart = chart
        self._clock = clock
        self.error_s = float(error_s)
        self._start_time: Optional[float] = None
        self._i = 0
        self._last_dir: Optional[InputEvent] = None
        self.quit = False
        self.lost = False
        self.start_time = start_time

    @property
    def start_time(self) -> Optional[float]:
        return self._start_time

    @start_time.setter
    def start_time(self, value: Optional[float]) -> None:
        self._start_time = None if value is None else float(value)
        self._i = 0
        self._last_dir = None

    def _fire_time(self, i: int) -> float:
        return self._start_time + self._chart.notes[i].t + self._chart.audio_offset_s + self.error_s

    def poll(self) -> list[InputEvent]:
        if self._start_time is None:
            return []
        now = self._clock.now()
        notes = self._chart.notes
        out = []
        while self._i < len(notes) and self._fire_time(self._i) <= now:
            ev = InputEvent(t=self._fire_time(self._i), direction=notes[self._i].direction)
            self._i += 1
            out.append(ev)
            self._last_dir = ev
        return out

    def held(self) -> Optional[Direction]:
        ev = self._last_dir
        if ev is not None and 0.0 <= self._clock.now() - ev.t <= HOLD_S:
            return ev.direction
        return None

    def close(self) -> None:
        pass


# ----------------------------------------------------------------------------- keyboard

# Lower case only: "A"/"D" are also arrow-sequence final bytes, so mapping them would
# turn the tail of a timed-out ESC [ A into a stray LEFT.
_SINGLE_KEYS = {
    ord("w"): Direction.UP, ord("s"): Direction.DOWN,
    ord("a"): Direction.LEFT, ord("d"): Direction.RIGHT,
}
_BUTTON_KEYS = {ord(" "), ord("\r"), ord("\n")}
_QUIT_KEYS = {ord("q"), ord("Q"), 0x03}            # 0x03 = Ctrl-C byte, only seen if ISIG is off
_ARROW_FINALS = {ord("A"): Direction.UP, ord("B"): Direction.DOWN,
                 ord("C"): Direction.RIGHT, ord("D"): Direction.LEFT}
_ESC = 0x1B
_MAX_PENDING = 32


class KeyboardInput:
    """Arrow keys / WASD from a terminal. space or Enter = button, q = quit
    (poll returns a button event and sets .quit = True).

    The terminal is put into cbreak mode (no line buffering, no echo; Ctrl-C still
    raises KeyboardInterrupt) and read with select, so poll() never blocks.
    Arrow escape sequences (ESC [ A, ESC O A, ESC [ 1 ; 2 A ...) may arrive split
    across reads; an unfinished sequence is kept for up to esc_timeout_s (0.5 s,
    generous for SSH), then dropped. Keys: lower-case w/a/s/d (not caps lock). The terminal is restored by close(), at exit, and on SIGTERM.

    A terminal only reports presses (and its own key repeat), never releases, so
    each byte is one edge event and held() reports the last direction for 0.15 s.
    Raises RuntimeError if stdin (or the given fd) is not a TTY."""

    def __init__(self, clock=None, *, fd: Optional[int] = None, esc_timeout_s: float = 0.5):
        if fd is None:
            try:
                fd = sys.stdin.fileno()
            except (AttributeError, ValueError, OSError) as e:
                raise RuntimeError(f"keyboard input needs a terminal, stdin is unusable ({e})") from None
        if not os.isatty(fd):
            raise RuntimeError("keyboard input needs a terminal, but stdin is not a TTY")
        import termios

        self._termios = termios
        self._fd = fd
        self._now = _clock_now(clock)
        self._esc_timeout_s = esc_timeout_s
        self._pending = bytearray()
        self._pending_since = 0.0
        self._last_dir: Optional[InputEvent] = None
        self._read_failed = False
        self._closed = False
        self.quit = False
        self.lost = False

        try:
            self._saved = termios.tcgetattr(fd)
            mode = termios.tcgetattr(fd)
            mode[3] &= ~(termios.ECHO | termios.ICANON)      # lflag; ISIG stays on: Ctrl-C still works
            mode[6][termios.VMIN] = 1
            mode[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, mode)
        except (termios.error, OSError) as e:
            raise RuntimeError(f"keyboard input: cannot set terminal mode ({e})") from None

        atexit.register(self.close)
        self._prev_sigterm = None
        self._sigterm_installed = False
        if threading.current_thread() is threading.main_thread():
            try:
                self._prev_sigterm = signal.getsignal(signal.SIGTERM)
                signal.signal(signal.SIGTERM, self._on_sigterm)
                self._sigterm_installed = True
            except (ValueError, OSError):
                pass

    # -- terminal state

    def _restore_terminal(self) -> None:
        try:
            self._termios.tcsetattr(self._fd, self._termios.TCSADRAIN, self._saved)
        except (self._termios.error, OSError):
            pass

    def _on_sigterm(self, signum, frame) -> None:
        prev = self._prev_sigterm
        self.close()
        if callable(prev):
            prev(signum, frame)
        elif prev == signal.SIG_IGN:
            return
        else:                       # SIG_DFL / unknown: exit through finally blocks
            raise SystemExit(128 + signum)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._restore_terminal()
        try:
            atexit.unregister(self.close)
        except Exception:
            pass
        if self._sigterm_installed:
            self._sigterm_installed = False
            if threading.current_thread() is threading.main_thread():
                try:
                    if signal.getsignal(signal.SIGTERM) == self._on_sigterm:
                        prev = self._prev_sigterm
                        signal.signal(signal.SIGTERM, prev if prev is not None else signal.SIG_DFL)
                except (ValueError, OSError, TypeError):
                    pass

    # -- reading

    def _read_available(self) -> bytes:
        import select

        chunks = []
        for _ in range(16):         # bounded: never spin forever on a flood of input
            try:
                ready, _, _ = select.select([self._fd], [], [], 0)
                if not ready:
                    break
                data = os.read(self._fd, 256)
            except (OSError, ValueError) as e:
                if not self._read_failed:
                    self._read_failed = True
                    _log(f"keyboard: read failed ({e}); no more key presses")
                break
            if not data:            # EOF
                break
            chunks.append(data)
        return b"".join(chunks)

    def poll(self) -> list[InputEvent]:
        if self._closed:
            return []
        data = self._read_available()
        now = self._now()
        if self._pending and now - self._pending_since > self._esc_timeout_s:
            self._pending.clear()   # a lone ESC or a sequence that never finished
        if not data:
            return []
        if not self._pending:
            self._pending_since = now
        self._pending += data
        events = self._parse(now)
        for ev in events:
            if ev.direction is not None:
                self._last_dir = ev
        return events

    def _parse(self, now: float) -> list[InputEvent]:
        buf = self._pending
        out: list[InputEvent] = []
        i, n = 0, len(buf)
        keep_from = n
        while i < n:
            b = buf[i]
            if b == _ESC:
                if i + 1 >= n:
                    keep_from = i
                    break
                kind = buf[i + 1]
                if kind == ord("O"):                    # SS3: ESC O A
                    if i + 2 >= n:
                        keep_from = i
                        break
                    d = _ARROW_FINALS.get(buf[i + 2])
                    if d is not None:
                        out.append(InputEvent(t=now, direction=d))
                    i += 3
                elif kind == ord("["):                  # CSI: ESC [ params intermediates final
                    j = i + 2
                    while j < n and 0x20 <= buf[j] <= 0x3F:
                        j += 1
                    if j >= n:
                        keep_from = i
                        break
                    d = _ARROW_FINALS.get(buf[j])
                    if d is not None:
                        out.append(InputEvent(t=now, direction=d))
                    i = j + 1
                else:                                   # lone ESC key: ignore it
                    i += 1
                continue
            if b in _SINGLE_KEYS:
                out.append(InputEvent(t=now, direction=_SINGLE_KEYS[b]))
            elif b in _BUTTON_KEYS:
                out.append(InputEvent(t=now, direction=None))
            elif b in _QUIT_KEYS:
                self.quit = True
                out.append(InputEvent(t=now, direction=None))
            i += 1
        rest = bytes(buf[keep_from:]) if keep_from < n else b""
        if len(rest) > _MAX_PENDING:
            rest = b""
        self._pending = bytearray(rest)
        if rest and keep_from > 0:
            self._pending_since = now
        return out

    def held(self) -> Optional[Direction]:
        ev = self._last_dir
        if ev is not None and self._now() - ev.t <= HOLD_S:
            return ev.direction
        return None


# ----------------------------------------------------------------------------- joystick

def _locked_read(i2c, address: int, register: int, n: int) -> bytearray:
    """One write-then-read under the bus lock. Raises OSError if the lock is not
    free within LOCK_TIMEOUT_S, or whatever the bus raises."""
    deadline = time.monotonic() + LOCK_TIMEOUT_S
    while not i2c.try_lock():
        if time.monotonic() >= deadline:
            raise OSError("I2C bus busy (lock timeout)")
        time.sleep(0.0005)
    try:
        buf = bytearray(n)
        i2c.writeto_then_readfrom(address, bytes([register]), buf)
        return buf
    finally:
        i2c.unlock()


def _open_board_i2c():
    import board            # lazy: Blinka only exists on the Pi

    return board.I2C()


class JoystickInput:
    """SparkFun Qwiic Joystick (register 0x03: X, Y 10-bit left-aligned, button 0 = pressed).

    Exactly one 5-byte read per poll(). A direction fires when the dominant axis
    (larger |offset| from centre 512; an exact tie counts as vertical) is more than
    `threshold` from centre; nothing fires again until both axes are back within
    `release`. Up = Y toward 0 unless invert_y; Right = X toward 1023 unless invert_x.
    The button fires on the released -> pressed edge.

    If the stick is already pushed (or the button held) at the first good read,
    that does not fire: it must return to neutral (be released) first.

    A failed read (OSError/ValueError, or the bus lock not free within 50 ms) gives
    no events and keeps the state. After 20 failed reads in a row .lost = True; a
    good read clears it again. If i2c is None and board.I2C() cannot be opened,
    a line is printed, .lost = True and .available = False; poll() returns []."""

    def __init__(self, i2c=None, address: int = JOY_ADDRESS, *, invert_x: bool = False,
                 invert_y: bool = False, threshold: int = 300, release: int = 150, clock=None):
        if not 0 < release < threshold:
            raise ValueError("JoystickInput needs 0 < release < threshold")
        self.address = address
        self.invert_x, self.invert_y = invert_x, invert_y
        self.threshold, self.release = threshold, release
        self._now = _clock_now(clock)
        self.lost = False
        self.quit = False
        self.available = True
        self.failures = 0              # consecutive failed reads
        self.last_error: Optional[str] = None
        self.last_raw: Optional[tuple[int, int, bool]] = None   # (x, y, pressed) of the last good read
        self._first = True
        self._armed = True
        self._held: Optional[Direction] = None
        self._was_pressed = False
        self._closed = False
        if i2c is None:
            try:
                i2c = _open_board_i2c()
            except Exception as e:      # ImportError, RuntimeError, ValueError, OSError from Blinka
                _log(f"joystick: no I2C bus ({type(e).__name__}: {e}); joystick disabled")
                i2c = None
                self.available = False
                self.lost = True
        self.i2c = i2c

    def _read(self) -> Optional[tuple[int, int, bool]]:
        try:
            d = _locked_read(self.i2c, self.address, REG_DATA, 5)
        except (OSError, ValueError) as e:
            self.failures += 1
            self.last_error = f"{type(e).__name__}: {e}"
            if self.failures >= LOST_AFTER and not self.lost:
                self.lost = True
                _log(f"joystick: {self.failures} reads failed in a row ({self.last_error}); joystick lost")
            return None
        if self.lost and self.available:
            _log("joystick: reads work again")
        self.failures = 0
        self.lost = False
        x = ((d[0] << 8) | d[1]) >> 6
        y = ((d[2] << 8) | d[3]) >> 6
        return x, y, d[4] == 0

    def _direction(self, x: int, y: int) -> tuple[Optional[Direction], int, int]:
        """(dominant direction or None if within threshold, |dx|, |dy|)."""
        right = x - JOY_CENTER
        up = JOY_CENTER - y
        if self.invert_x:
            right = -right
        if self.invert_y:
            up = -up
        ax, ay = abs(right), abs(up)
        if max(ax, ay) <= self.threshold:
            return None, ax, ay
        if ay >= ax:
            return (Direction.UP if up > 0 else Direction.DOWN), ax, ay
        return (Direction.RIGHT if right > 0 else Direction.LEFT), ax, ay

    def poll(self) -> list[InputEvent]:
        if self._closed or self.i2c is None:
            return []
        raw = self._read()
        if raw is None:
            return []
        now = self._now()
        self.last_raw = raw
        x, y, pressed = raw
        out: list[InputEvent] = []

        d, ax, ay = self._direction(x, y)
        neutral = ax <= self.release and ay <= self.release
        if self._first:
            self._armed = neutral
            self._held = d
        elif self._armed:
            if d is not None:
                out.append(InputEvent(t=now, direction=d))
                self._armed = False
                self._held = d
        else:
            if neutral:
                self._armed = True
                self._held = None
            elif d is not None:
                self._held = d       # rolled to another side: feedback follows, no new event

        if pressed and not self._was_pressed and not self._first:
            out.append(InputEvent(t=now, direction=None))
        self._was_pressed = pressed
        self._first = False
        return out

    def held(self) -> Optional[Direction]:
        return self._held

    def close(self) -> None:
        self._closed = True          # the bus is shared (board.I2C() singleton): never deinit it


def probe_joystick(i2c, address: int = JOY_ADDRESS) -> bool:
    """True if a 1-byte read of the version register works. Never raises."""
    try:
        if i2c is None:
            i2c = _open_board_i2c()
        _locked_read(i2c, address, REG_VERSION, 1)
        return True
    except Exception:
        return False
