"""inputs.py: ScriptedInput, AutoPlayInput, JoystickInput (fake I2C bus), KeyboardInput basics."""

import os
import signal
import sys
import time
import unittest

import rhythm_testutil as U
from dlight_rhythm import inputs
from dlight_rhythm.contract import Chart, Direction, InputEvent, InputSource, Note

UP, DOWN, LEFT, RIGHT = Direction.UP, Direction.DOWN, Direction.LEFT, Direction.RIGHT


def dir_events(events):
    return [e for e in events if e.direction is not None]


def button_presses(events):
    return [e for e in events if e.direction is None and e.pressed]


# --- ScriptedInput ---------------------------------------------------------------

class ScriptedInputTest(unittest.TestCase):
    def test_returns_due_events_once_in_order(self):
        clock = U.FakeClock(start=0.0, creep=0.0)
        evs = [InputEvent(1.0, UP), InputEvent(2.0, None), InputEvent(3.0, LEFT)]
        s = inputs.ScriptedInput(evs, clock)
        self.assertIsInstance(s, InputSource)
        self.assertEqual(s.poll(), [])
        clock.t = 2.0
        self.assertEqual(s.poll(), evs[:2])
        self.assertEqual(s.poll(), [])
        clock.t = 10.0
        self.assertEqual(s.poll(), [evs[2]])
        self.assertEqual(s.poll(), [])
        s.close()


# --- AutoPlayInput ---------------------------------------------------------------

class AutoPlayInputTest(unittest.TestCase):
    def setUp(self):
        self.chart = U.simple_chart([(1.0, UP), (2.0, LEFT), (2.5, RIGHT)], duration_s=3.0)
        self.clock = U.FakeClock(start=0.0, creep=0.0)

    def test_fires_at_note_time(self):
        a = inputs.AutoPlayInput(self.chart, self.clock, 10.0)
        self.clock.t = 10.999
        self.assertEqual(dir_events(a.poll()), [])
        self.clock.t = 11.0
        evs = dir_events(a.poll())
        self.assertEqual([e.direction for e in evs], [UP])
        self.assertAlmostEqual(evs[0].t, 11.0, places=6)
        self.assertEqual(dir_events(a.poll()), [], "each note fires once")
        self.clock.t = 13.0           # polled late: both remaining notes, in order
        evs = dir_events(a.poll())
        self.assertEqual([e.direction for e in evs], [LEFT, RIGHT])
        self.assertGreaterEqual(evs[0].t, 12.0 - 1e-9)
        self.assertLessEqual(evs[0].t, 13.0 + 1e-9)
        self.assertLessEqual(evs[0].t, evs[1].t)

    def test_start_time_set_later(self):
        a = inputs.AutoPlayInput(self.chart, self.clock, 0.0)
        a.start_time = 100.0          # play_round does this after music.start()
        self.clock.t = 50.0
        self.assertEqual(dir_events(a.poll()), [], "notes fired against the old start_time")
        self.clock.t = 101.0
        evs = dir_events(a.poll())
        self.assertEqual([e.direction for e in evs], [UP])
        self.assertAlmostEqual(evs[0].t, 101.0, places=6)

    def test_start_time_none_until_set(self):
        # jarvis_rhythm.py builds AutoPlayInput(chart, clock, None) and lets play_round set it.
        a = inputs.AutoPlayInput(self.chart, self.clock, None)
        self.clock.t = 50.0
        self.assertEqual(dir_events(a.poll()), [])
        a.start_time = 60.0
        self.clock.t = 61.0
        self.assertEqual([e.direction for e in dir_events(a.poll())], [UP])

    def test_error_and_audio_offset(self):
        c = Chart(title="o", bpm=120.0, notes=(Note(1.0, DOWN),), duration_s=2.0, audio_offset_s=0.2)
        a = inputs.AutoPlayInput(c, self.clock, 5.0, error_s=0.05)
        self.clock.t = 6.24
        self.assertEqual(dir_events(a.poll()), [])
        self.clock.t = 6.25
        evs = dir_events(a.poll())
        self.assertEqual([e.direction for e in evs], [DOWN])
        self.assertAlmostEqual(evs[0].t, 6.25, places=6)


# --- JoystickInput with a fake I2C bus -------------------------------------------

def encode(x, y, pressed):
    """Register 0x03 layout: X (2 bytes), Y (2 bytes), button (0 = pressed); 10-bit left-aligned."""
    xv, yv = int(x) << 6, int(y) << 6
    return bytes([(xv >> 8) & 0xFF, xv & 0xFF, (yv >> 8) & 0xFF, yv & 0xFF, 0 if pressed else 1])


class FakeI2C:
    def __init__(self):
        self.x, self.y, self.pressed = 512, 512, False
        self.locked = False
        self.lock_ok = True
        self.fail = False
        self.reads = []                  # (address, out bytes, in length)
        self.read_while_unlocked = 0

    def try_lock(self):
        if not self.lock_ok or self.locked:
            return False
        self.locked = True
        return True

    def unlock(self):
        self.locked = False

    def writeto_then_readfrom(self, address, buffer_out, buffer_in, *args, **kwargs):
        if not self.locked:
            self.read_while_unlocked += 1
        self.reads.append((address, bytes(buffer_out), len(buffer_in)))
        if self.fail:
            raise OSError(121, "Remote I/O error")
        reg = bytes(buffer_out)[0]
        if reg == 0x03:
            data = encode(self.x, self.y, self.pressed)
        else:
            data = bytes([2, 6, 0, 0, 0])
        end = kwargs.get("in_end") or len(buffer_in)
        start = kwargs.get("in_start", 0)
        for i in range(start, end):
            buffer_in[i] = data[i - start] if i - start < len(data) else 0

    # Blinka buses also offer these; harmless if unused.
    def readfrom_into(self, address, buffer, **kw):
        if self.fail:
            raise OSError(121, "Remote I/O error")
        for i in range(len(buffer)):
            buffer[i] = 0

    def writeto(self, address, buffer, **kw):
        if self.fail:
            raise OSError(121, "Remote I/O error")


class JoystickInputTest(unittest.TestCase):
    def make(self, **kw):
        bus = FakeI2C()
        js = inputs.JoystickInput(bus, **kw)
        bus.reads.clear()
        return bus, js

    def set(self, bus, x=512, y=512, pressed=None):
        bus.x, bus.y = x, y
        if pressed is not None:
            bus.pressed = pressed

    def test_one_read_per_poll_under_lock(self):
        bus, js = self.make()
        self.assertIsInstance(js, InputSource)
        js.poll()
        js.poll()
        reg_reads = [r for r in bus.reads if r[1][:1] == b"\x03"]
        self.assertEqual(len(bus.reads), 2, f"expected one bus transaction per poll, got {bus.reads}")
        self.assertEqual(len(reg_reads), 2)
        for addr, out, n in reg_reads:
            self.assertEqual(addr, 0x20)
            self.assertEqual(n, 5)
        self.assertEqual(bus.read_while_unlocked, 0)
        self.assertFalse(bus.locked, "bus left locked after poll")

    def test_custom_address(self):
        bus = FakeI2C()
        js = inputs.JoystickInput(bus, address=0x21)
        bus.reads.clear()
        js.poll()
        self.assertEqual(bus.reads[0][0], 0x21)

    def test_rest_is_quiet(self):
        bus, js = self.make()
        for x, y in ((512, 512), (510, 514), (600, 450)):
            self.set(bus, x, y)
            self.assertEqual(js.poll(), [])
        self.assertIsNone(js.held())

    def test_one_push_one_event(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, 512, 512 - 450)          # the teammate's fake "up"
        before = time.monotonic()
        evs = js.poll()
        self.assertEqual([e.direction for e in dir_events(evs)], [UP])
        self.assertTrue(evs[0].pressed)
        self.assertLess(abs(evs[0].t - before), 1.0, "event time should come from time.monotonic()")
        for _ in range(10):
            self.assertEqual(dir_events(js.poll()), [], "held stick must not repeat")
        self.assertEqual(js.held(), UP)
        self.set(bus, 512, 512)
        self.assertEqual(js.poll(), [])
        self.assertIsNone(js.held())
        self.set(bus, 512, 0)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [UP])

    def test_directions(self):
        for (x, y), want in (((512, 0), UP), ((512, 1023), DOWN), ((0, 512), LEFT), ((1023, 512), RIGHT)):
            with self.subTest(want=want):
                bus, js = self.make()
                js.poll()
                self.set(bus, x, y)
                self.assertEqual([e.direction for e in dir_events(js.poll())], [want])

    def test_invert(self):
        bus, js = self.make(invert_y=True)
        js.poll()
        self.set(bus, 512, 0)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [DOWN])
        bus, js = self.make(invert_x=True)
        js.poll()
        self.set(bus, 1023, 512)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [LEFT])

    def test_threshold_is_strict(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, 512, 512 - 300)          # exactly the threshold: not past it
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 512, 512 - 301)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [UP])

    def test_hysteresis(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, 512, 100)                 # up, fires
        self.assertEqual(len(dir_events(js.poll())), 1)
        self.set(bus, 512, 512 - 200)           # between release (150) and threshold (300)
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 512, 50)                  # pushed again without coming home
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 1000, 512)                # swept to the right without coming home
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 512 + 160, 512)           # x still outside release
        js.poll()
        self.set(bus, 1000, 512)
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 512 + 100, 512 - 100)     # both axes within release: re-armed
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 1000, 512)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [RIGHT])

    def test_custom_threshold_release(self):
        bus, js = self.make(threshold=100, release=50)
        js.poll()
        self.set(bus, 512 - 120, 512)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [LEFT])
        self.set(bus, 512 - 60, 512)
        js.poll()
        self.set(bus, 512 - 120, 512)
        self.assertEqual(dir_events(js.poll()), [])
        self.set(bus, 512 - 40, 512)
        js.poll()
        self.set(bus, 512 - 120, 512)
        self.assertEqual(len(dir_events(js.poll())), 1)

    def test_diagonal_takes_dominant_axis(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, 512 + 400, 512 - 350)     # right dominates up
        self.assertEqual([e.direction for e in dir_events(js.poll())], [RIGHT])
        bus, js = self.make()
        js.poll()
        self.set(bus, 512 - 320, 512 + 420)     # down dominates left
        self.assertEqual([e.direction for e in dir_events(js.poll())], [DOWN])

    def test_button_edge(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, pressed=True)
        self.assertEqual(len(button_presses(js.poll())), 1)
        for _ in range(5):
            self.assertEqual(button_presses(js.poll()), [], "held button must not repeat")
        self.set(bus, pressed=False)
        self.assertEqual(button_presses(js.poll()), [])
        self.set(bus, pressed=True)
        self.assertEqual(len(button_presses(js.poll())), 1)

    def test_button_and_direction_together(self):
        bus, js = self.make()
        js.poll()
        self.set(bus, 512, 0, pressed=True)
        evs = js.poll()
        self.assertEqual(len(button_presses(evs)), 1)
        self.assertEqual([e.direction for e in dir_events(evs)], [UP])

    def test_oserror_counts_to_lost(self):
        bus, js = self.make()
        js.poll()
        bus.fail = True
        for i in range(19):
            self.assertEqual(js.poll(), [])
            self.assertFalse(bus.locked, "lock must be released after a failed read")
        self.assertFalse(js.lost)
        js.poll()
        self.assertTrue(js.lost)

    def test_success_resets_failure_count(self):
        bus, js = self.make()
        bus.fail = True
        for _ in range(19):
            js.poll()
        bus.fail = False
        js.poll()
        bus.fail = True
        for _ in range(19):
            js.poll()
        self.assertFalse(js.lost, "failures were not consecutive")

    def test_failed_read_then_recovery_still_works(self):
        bus, js = self.make()
        js.poll()
        bus.fail = True
        js.poll()
        bus.fail = False
        self.set(bus, 512, 0)
        self.assertEqual([e.direction for e in dir_events(js.poll())], [UP])

    def test_try_lock_timeout(self):
        bus, js = self.make()
        bus.lock_ok = False
        t = time.monotonic()
        self.assertEqual(js.poll(), [])
        took = time.monotonic() - t
        self.assertGreaterEqual(took, 0.03, "should spin on try_lock for about 50 ms")
        self.assertLess(took, 0.5)
        self.assertEqual(bus.reads, [], "must not read without the lock")
        for _ in range(19):
            js.poll()
        self.assertTrue(js.lost, "a lock timeout counts as a failed read")

    def test_close_does_not_raise(self):
        bus, js = self.make()
        js.close()


class ProbeJoystickTest(unittest.TestCase):
    def test_probe_ok(self):
        self.assertTrue(inputs.probe_joystick(FakeI2C()))
        self.assertTrue(inputs.probe_joystick(FakeI2C(), 0x20))

    def test_probe_oserror(self):
        bus = FakeI2C()
        bus.fail = True
        self.assertFalse(inputs.probe_joystick(bus))
        self.assertFalse(bus.locked)


# --- KeyboardInput ------------------------------------------------------------------

class KeyboardInputTest(unittest.TestCase):
    def test_not_a_tty_raises_runtime_error(self):
        r, w = os.pipe()
        f = os.fdopen(r, "r")
        old = sys.stdin
        sys.stdin = f
        try:
            with self.assertRaises(RuntimeError):
                inputs.KeyboardInput()
        finally:
            sys.stdin = old
            f.close()
            os.close(w)

    def test_arrow_keys_on_a_pty(self):
        try:
            import pty
            master, slave = pty.openpty()
        except (ImportError, OSError) as e:
            self.skipTest(f"no pty: {e}")
        old_stdin = sys.stdin
        old_term = signal.getsignal(signal.SIGTERM)
        f = os.fdopen(slave, "r")
        sys.stdin = f
        kb = None
        try:
            kb = inputs.KeyboardInput()
            kb.poll()
            got = []

            def feed(data):
                os.write(master, data)
                time.sleep(0.03)
                got.extend(kb.poll())

            feed(b"\x1b[A")
            feed(b"\x1b")          # an arrow split across reads
            feed(b"[C")
            feed(b"a")             # WASD left
            feed(b" ")             # button
            dirs = [e.direction for e in got if e.direction is not None]
            self.assertEqual(dirs, [UP, RIGHT, LEFT])
            self.assertEqual(len(button_presses(got)), 1)
            self.assertFalse(getattr(kb, "quit", False))
            feed(b"q")
            self.assertTrue(kb.quit)
        finally:
            if kb is not None:
                kb.close()
            sys.stdin = old_stdin
            signal.signal(signal.SIGTERM, old_term)
            f.close()
            os.close(master)


if __name__ == "__main__":
    unittest.main()
