"""Checks of the demo mode on a computer, no badge and no sunflower hardware.

    python3 test_demo.py
    SUNFLOWER_REPO=/path/to/IDD_Final_Project python3 test_demo.py

Without SUNFLOWER_REPO (a copy of the teammates' repository) the checks that
need their program are skipped, and the output says so.

The last check is end to end: the real firmware on fake hardware
(../firmware/sim/fake_badge.py) with its serial console on a pseudo-terminal,
this folder's badge_dock.py as a separate process, and the teammates' sunflower
in its no-hardware mode behind demo/flower_demo.py.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tty
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "demo"))
sys.path.insert(0, str(HERE.parent / "firmware" / "sim"))

import badge_dock  # noqa: E402
import flower_demo  # noqa: E402
from fake_badge import Badge  # noqa: E402

REPO = os.environ.get("SUNFLOWER_REPO", "")
HAVE_REPO = bool(REPO) and (Path(REPO) / "sunflower" / "app.py").exists()
needs_repo = unittest.skipUnless(HAVE_REPO, "set SUNFLOWER_REPO to the teammates' repository")
if HAVE_REPO:
    sys.path.insert(0, REPO)


class UvTrigger(unittest.TestCase):
    def feed(self, trig, readings, start=0.0):
        """Feed readings 0.25 s apart; return the times it fired."""
        return [start + 0.25 * i for i, raw in enumerate(readings) if trig.feed(raw, start + 0.25 * i)]

    def test_three_readings_in_a_row_fire_once(self):
        t = badge_dock.UvTrigger(150, count=3, cooldown=10)
        self.assertEqual(self.feed(t, [2, 3, 900, 900, 900, 900, 900, 900]), [1.0])

    def test_a_single_spike_does_not_fire(self):
        t = badge_dock.UvTrigger(150, count=3, cooldown=10)
        self.assertEqual(self.feed(t, [2, 900, 2, 900, 900, 2, 3, 149, 149, 149, 149]), [])

    def test_a_torch_held_still_fires_once_however_long(self):
        t = badge_dock.UvTrigger(150, count=3, cooldown=10)
        self.assertEqual(len(self.feed(t, [900] * 400)), 1)  # 100 s

    def test_fires_again_after_the_light_left_and_the_cooldown_passed(self):
        t = badge_dock.UvTrigger(150, count=3, cooldown=10)
        fired = self.feed(t, [900] * 8 + [3] * 8 + [900] * 8 + [3] * 40 + [900] * 8)
        self.assertEqual(len(fired), 2)  # the second burst came 4 s after the first: too soon
        self.assertGreaterEqual(fired[1] - fired[0], 10)

    def test_hovering_just_under_the_threshold_does_not_rearm(self):
        t = badge_dock.UvTrigger(150, count=3, cooldown=0)
        self.assertEqual(len(self.feed(t, [900] * 4 + [100] * 4 + [900] * 4)), 1)  # 100 is not below 75


class Parsing(unittest.TestCase):
    def test_status_words(self):
        st = badge_dock.parse_status("records=3/1620 next_seq=3 resets=- last=#2 lux=300 bat=4.05V 85% "
                                     "usb=1 resyncs=0 presses=1 demo=sunny watch=0 stored #2 als=500")
        self.assertEqual((st["demo"], st["watch"], st["records"]), ("sunny", "0", "3/1620"))

    def test_status_from_the_older_firmware_has_no_demo_day(self):
        st = badge_dock.parse_status("records=3/1620 next_seq=3 usb=1 resyncs=0 presses=1")
        self.assertEqual(st.get("demo", "-"), "-")


@needs_repo
class Wrapper(unittest.TestCase):
    def setUp(self):
        from sunflower import app
        from sunflower.logic.store import Store

        self.app = app
        self.tmp = tempfile.TemporaryDirectory()
        self.quiet = contextlib.redirect_stdout(io.StringIO())  # the flower prints its screen and speech
        self.quiet.__enter__()
        cls = flower_demo.make_demo_class(app)
        self.flower = cls(sim=True, offline=True, fast=True, store=Store(self.tmp.name))

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        self.tmp.cleanup()

    def today(self):
        return self.flower.store.get_day(self.flower.today())

    def test_demo_days_can_follow_each_other_in_any_order(self):
        f = self.flower
        for kind, state in (("sunny", "happy"), ("dark", "droopy"), ("sunny", "happy"), ("dark", "droopy")):
            f.handle_command("demo " + kind)
            self.assertEqual(self.today()["state"], state)
        self.assertEqual(self.today()["bright_minutes"], 0.0)
        self.assertEqual(f.face.current, "sad")
        self.assertLess(f.head.lift, 0.1)

    def test_joy_ends_tall_and_happy_and_is_not_repeated_at_once(self):
        f = self.flower
        f.handle_command("demo dark")
        f.handle_command("joy")
        self.assertEqual(f.face.current, "happy")
        self.assertEqual((f.head.lift, f.head.pan, f.rest_lift), (1.0, 0.0, 1.0))
        self.assertEqual(self.today()["state"], "droopy")  # joy does not touch the day's data
        done = f.joy_done
        f.handle_command("joy")
        self.assertEqual(f.joy_done, done)

    def test_their_own_commands_still_work(self):
        f = self.flower
        f.handle_command("h cloudy")
        self.assertEqual(self.today()["state"], "happy")
        f.handle_command("q")
        self.assertFalse(f.running)

    def speeds(self, gesture):
        """Highest pan and lift speed a gesture commands, in servo degrees per second."""
        from sunflower import config as C
        from sunflower.hw.servos import Head

        clock = [0.0]
        head = Head(sim=True, sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        track = []
        plain_set = head.set

        def spy(pan=None, lift=None):
            plain_set(pan, lift)
            track.append((clock[0], head.pan, head.lift * (C.TILT_UP_DEG - C.TILT_DOWN_DEG)))

        head.set = spy
        gesture(head, type("Face", (), {"show": lambda self, name: None})())
        # each set() is followed by a sleep, so the step to sample i took t[i] - t[i-1]
        pan = lift = 0.0
        for (t0, p0, l0), (t1, p1, l1) in zip(track, track[1:]):
            if t1 > t0:
                pan = max(pan, abs(p1 - p0) / (t1 - t0))
                lift = max(lift, abs(l1 - l0) / (t1 - t0))
        return pan, lift, clock[0], track

    def test_jubilant_asks_no_more_speed_than_their_own_gestures(self):
        from sunflower import config as C
        from sunflower import motions
        from sunflower.hw.servos import ease_in_out, ease_out, ease_out_back

        eases = {"in_out": ease_in_out, "out": ease_out, "out_back": ease_out_back}
        theirs = [self.speeds(g)[:2] for g in (motions.greet, motions.happy, motions.worried,
                                                 motions.droop, motions.okay)]
        pan, lift, seconds, track = self.speeds(lambda h, f: flower_demo.jubilant(h, f, eases))
        self.assertLessEqual(pan, max(p for p, _ in theirs) * 1.01)
        self.assertLessEqual(lift, max(v for _, v in theirs) * 1.01)
        self.assertTrue(5.0 <= seconds <= 7.5, seconds)
        self.assertTrue(all(abs(p) <= C.PAN_LIMIT_DEG for _, p, _ in track))


@needs_repo
class EndToEnd(unittest.TestCase):
    """Simulated badge <-> real bridge process <-> the sunflower in --sim mode."""

    SYNC_PORT, DEMO_PORT = 8765, 8797

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.home = tmp / "home"
        self.port = tmp / "badge"  # a link to the pseudo-terminal; present = docked
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)  # no echo: the badge must not read back its own lines
        self.badge = Badge(realtime=True, serial_fd=self.master)
        self.badge.lux = lambda t: 320.0
        self.flower_log = open(tmp / "flower.log", "w+")
        self.bridge_log = open(tmp / "bridge.log", "w+")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1")
        self.flower = subprocess.Popen(
            [sys.executable, str(HERE / "demo" / "flower_demo.py"), "--sim", "--offline",
             "--data", str(tmp / "data"), "--demo-port", str(self.DEMO_PORT)],
            cwd=REPO, env=env, stdin=subprocess.PIPE, stdout=self.flower_log, stderr=subprocess.STDOUT)
        self.wait_for(lambda: self.http_ok("http://127.0.0.1:%d/demo/health" % self.DEMO_PORT), 15,
                      "the demo wrapper to listen")
        self.wait_for(lambda: self.http_ok("http://127.0.0.1:%d/api/health" % self.SYNC_PORT), 15,
                      "the sunflower's sync server to listen")
        self.bridge = subprocess.Popen(
            [sys.executable, str(HERE / "badge_dock.py"), "--loop", "--demo", "--port", str(self.port),
             "--home", str(self.home), "--demo-url", "http://127.0.0.1:%d" % self.DEMO_PORT,
             "--uv-cooldown", "4"],
            env=env, stdout=self.bridge_log, stderr=subprocess.STDOUT)
        self.thread = threading.Thread(target=self.badge.run, kwargs={"seconds": 600}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.badge.stop_at = 0  # ends the badge thread at its next sleep
        self.thread.join(5)
        self.flower.stdin.close()
        for proc in (self.bridge, self.flower):
            proc.terminate()
            proc.wait(10)
        if self._outcome_failed():
            sys.stderr.write("\n--- bridge log ---\n%s\n--- flower log ---\n%s\n--- badge ---\n%s\n"
                             % (self.text(self.bridge_log), self.text(self.flower_log),
                                "\n".join(self.badge.lines())))
        for f in (self.flower_log, self.bridge_log):
            f.close()
        os.close(self.master)
        os.close(self.slave)
        self.tmp.cleanup()

    def _outcome_failed(self):
        result = getattr(self._outcome, "result", None)
        return bool(result and (result.failures or result.errors))

    # ----------------------------------------------------------- helpers
    @staticmethod
    def http_ok(url):
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                return json.loads(r.read()).get("ok")
        except (OSError, ValueError):
            return False

    @staticmethod
    def text(f):
        f.flush()
        f.seek(0)
        return f.read()

    def wait_for(self, cond, seconds, what):
        end = time.time() + seconds
        while time.time() < end:
            if cond():
                return
            time.sleep(0.1)
        self.fail("timed out after %d s waiting for %s" % (seconds, what))

    def wait_log(self, f, needle, seconds, count=1):
        self.wait_for(lambda: self.text(f).count(needle) >= count, seconds,
                      "%d x %r in the %s log" % (count, needle, "flower" if f is self.flower_log else "bridge"))

    def dock(self):
        self.badge.usb_connected = True
        self.badge.serial_connected = True
        os.symlink(os.ttyname(self.slave), self.port)

    def undock(self):
        os.unlink(self.port)
        self.badge.serial_connected = False
        self.badge.usb_connected = False
        self.wait_log(self.bridge_log, "badge removed", 10, self.undocks + 1)
        self.undocks += 1

    def hold(self, button, seconds):
        self.badge.held[button] = True
        time.sleep(seconds)
        self.badge.held[button] = False

    def state(self):
        path = self.home / "state.json"
        return json.loads(path.read_text()) if path.exists() else None

    # -------------------------------------------------------------- the run
    def test_the_whole_show(self):
        self.undocks = 0
        badge, flower, bridge = self.badge, self.flower_log, self.bridge_log

        # 1. Long press D1 off the dock, then dock: the flower is fed a sunny day.
        time.sleep(1.5)  # first boot: one real record is stored
        self.hold(0, 4.0)
        self.assertEqual(badge.screen[:2], ["DEMO", "SUNNY"])
        self.dock()
        self.wait_log(flower, "Yum, sunshine!", 15)
        self.wait_log(bridge, "DEMO: the badge asks for 'sunny'", 2)
        self.wait_for(lambda: badge.screen is None or "(pet)" in badge.screen, 5,
                          "the badge to drop the demo day (docked it shows the sunflower)")
        # Since Dec 1 the badge generates the day itself and sends it over the cable (SIMDUMP);
        # it reaches the flower marked as generated. Real records and the upload memory stay put.
        self.wait_log(bridge, "the badge sent a generated sunny day over the cable", 5)
        self.assertIn("[demo] generated sunny day from the badge, over the cable. Not measured.", self.text(flower))
        self.assertIsNone(self.state())  # the upload memory is untouched

        # 2. UV torch on the docked badge: joy. Held still, it fires once.
        self.wait_log(bridge, "watching the docked badge for UV light", 5)
        time.sleep(1.0)
        badge.uv = lambda t: 2600
        self.wait_log(flower, "[demo] joy: the jubilant routine", 5)
        time.sleep(6.0)
        self.assertEqual(self.text(flower).count("[demo] joy: the jubilant routine"), 1)
        badge.uv = lambda t: 3

        # 3. Off the dock: the torch does nothing.
        self.undock()
        badge.uv = lambda t: 2600
        time.sleep(3.0)
        badge.uv = lambda t: 3
        self.assertEqual(self.text(flower).count("[demo] joy: the jubilant routine"), 1)

        # 4. Long press D2, dock: the same flower droops, straight after being happy.
        self.hold(1, 3.5)
        self.assertEqual(badge.screen[:2], ["DEMO", "DARK"])
        self.dock()
        self.wait_log(flower, "So hungry...", 15)
        self.assertIn("only 0 min bright light", self.text(flower))
        self.wait_log(bridge, "the badge sent a generated dark day over the cable", 5)
        self.wait_log(bridge, "sunflower demo:", 5, 1)  # joy (sunny and dark now come over the cable)
        self.assertIsNone(self.state())

        # 5. A second torch pass after the dark day: joy again.
        self.wait_log(bridge, "watching the docked badge for UV light", 5, 2)
        time.sleep(1.0)
        badge.uv = lambda t: 2600
        self.wait_log(flower, "[demo] joy: the jubilant routine", 12, 2)
        badge.uv = lambda t: 3
        time.sleep(7.0)  # let the routine finish
        self.undock()

        # 5b. No torch: both buttons held together, then dock: joy asked for by the badge.
        badge.held[0] = badge.held[1] = True
        time.sleep(4.0)
        badge.held[0] = badge.held[1] = False
        self.assertEqual(badge.screen[:2], ["DEMO", "JOY"])
        self.dock()
        self.wait_log(bridge, "DEMO: the badge asks for 'joy'", 10)
        self.wait_log(flower, "[demo] joy: the jubilant routine", 12, 3)
        self.wait_for(lambda: badge.screen is None or "(pet)" in badge.screen, 5, "the badge to drop the demo wish")
        self.assertIsNone(self.state())
        time.sleep(7.0)
        self.undock()

        # 6. No demo day set: a dock uploads the real records, as before.
        time.sleep(0.5)
        self.assertIsNone(badge.screen)
        self.dock()
        self.wait_log(bridge, "the sunflower stored", 100)
        self.wait_log(flower, "[sync] new badge data", 5)
        self.assertGreaterEqual(self.state()["last_sent_seq"], 0)
        self.assertNotIn("failed:", self.text(bridge))
        self.assertEqual([ln for ln in badge.lines() if ln.startswith("ERR") or "error" in ln], [])


if __name__ == "__main__":
    if not HAVE_REPO:
        print("SUNFLOWER_REPO is not set: the wrapper and end-to-end checks will be skipped\n")
    unittest.main(verbosity=2)
