"""jarvis_rhythm.py decision logic against a fake web flower (CONTRACT.md "jarvis_rhythm.py", "Done means").

Runs the real `main([... "--fake" ...])` in this process: real FlowerClient polling a local http.server,
real UnlockState on a temp file, real poller thread and idle loop, real LineInput (stdin is swapped for
a pipe, so --fake reads lines: an empty line is a stick press, "q" quits). Only two things are faked,
because a real round plays ~60 s of music in real time: `dlight_rhythm.game.play_round` returns a
scripted Result at once, and `dlight_rhythm.song.cached_song` returns a tiny chart without rendering.
"""

import io
import json
import os
import signal
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

import rhythm_testutil as U
from dlight_rhythm import game, song

DAY = "2026-12-02"
NEXT = "2026-12-03"


def load_jarvis():
    import importlib.util
    spec = importlib.util.spec_from_file_location("jarvis_rhythm", os.path.join(U.ROOT, "jarvis_rhythm.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakePlay:
    """Stands in for game.play_round: records each call and returns the next scripted grade."""

    def __init__(self, grades):
        self.grades = list(grades)
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, chart, wav_path, music, inp, screen, clock=None, **kw):
        with self.lock:
            grade = self.grades[len(self.calls)] if len(self.calls) < len(self.grades) else "C"
            self.calls.append({"inp": inp, "kw": kw})
        time.sleep(0.02)
        return U.result_with_grade(grade)

    @property
    def n(self):
        with self.lock:
            return len(self.calls)


class JarvisMainTest(unittest.TestCase):
    def setUp(self):
        self.jr = load_jarvis()
        self.web = U.FakeWebFlower(today=DAY, today_sun=29)
        self.addCleanup(self.web.close)
        self.dir = U.make_tmpdir(self)
        self.state_path = os.path.join(self.dir, "state", "state.json")
        self.chart = U.grid_chart(4)
        self.wav = os.path.join(self.dir, "tiny.wav")

    def run_main(self, args, grades, driver, deadline_s=20.0):
        """Run main(args) on this (main) thread while `driver(press, quit)` runs in a thread."""
        play = FakePlay(grades)
        r_fd, w_fd = os.pipe()
        stdin = os.fdopen(r_fd, "r")
        writer = os.fdopen(w_fd, "w")
        done = threading.Event()
        errors = []

        def press():
            writer.write("\n")
            writer.flush()

        def quit_():
            try:
                writer.write("q\n")
                writer.flush()
            except (OSError, ValueError):
                pass

        def drive():
            try:
                driver(play, press)
            except BaseException as e:  # noqa: BLE001 - reported after main returns
                errors.append(e)
            finally:
                quit_()

        def watchdog():
            if not done.wait(deadline_s):
                os.kill(os.getpid(), signal.SIGTERM)   # main turns SIGTERM into a clean stop

        old_term = signal.getsignal(signal.SIGTERM)
        out = io.StringIO()
        with mock.patch.object(game, "play_round", play), \
                mock.patch.object(song, "cached_song", lambda *a, **k: (self.wav, self.chart)), \
                mock.patch.object(sys, "stdin", stdin), redirect_stdout(out):
            threading.Thread(target=drive, daemon=True).start()
            threading.Thread(target=watchdog, daemon=True).start()
            try:
                code = self.jr.main(args)
            finally:
                done.set()
                signal.signal(signal.SIGTERM, old_term)
                try:
                    writer.close()
                except OSError:
                    pass
                stdin.close()
        self.output = out.getvalue()
        if errors:
            raise errors[0]
        return code, play

    def base_args(self, *extra):
        return ["--fake", "--no-audio", "--url", self.web.url, "--state", self.state_path,
                "--poll-s", "0.05", *extra]

    def test_unlock_once_replay_celebrate_new_day(self):
        obs = {}

        def driver(play, press):
            time.sleep(0.6)                             # ~12 polls at 29 minutes
            obs["at_29"] = play.n
            press()                                     # goal not reached: no Replay
            time.sleep(0.4)
            obs["press_at_29"] = play.n
            self.web.set_state(today_sun=30)
            U.wait_until(lambda: play.n >= 1, 5.0)
            time.sleep(0.6)                             # many more polls at 30+
            self.web.set_state(today_sun=31)
            time.sleep(0.3)
            obs["after_30"] = play.n
            press()                                     # Replay
            U.wait_until(lambda: play.n >= 2, 5.0)
            time.sleep(0.4)
            obs["after_press"] = play.n
            self.web.set_state(today=NEXT, today_sun=10)  # a new day starts below the goal
            time.sleep(0.4)
            press()
            time.sleep(0.4)
            obs["new_day_low_press"] = play.n
            self.web.set_state(today_sun=30)
            U.wait_until(lambda: play.n >= 3, 5.0)
            time.sleep(0.5)
            obs["new_day_30"] = play.n
            U.wait_until(lambda: len(self.web.joy_posts()) >= 2, 3.0)
            time.sleep(0.2)

        code, play = self.run_main(self.base_args(), ["S", "C", "A"], driver)
        self.assertEqual(code, 0, self.output[-2000:])
        self.assertEqual(obs["at_29"], 0, "unlocked at 29 minutes")
        self.assertEqual(obs["press_at_29"], 0, "a stick press before the goal started a round")
        self.assertEqual(obs["after_30"], 1, "the Unlock must play exactly once per today")
        self.assertEqual(obs["after_press"], 2, "a stick press after the goal must start a Replay")
        self.assertEqual(obs["new_day_low_press"], 2, "Replay allowed on a new day below the goal")
        self.assertEqual(obs["new_day_30"], 3, "the next day must unlock again")
        joys = self.web.joy_posts()
        self.assertEqual(len(joys), 2, "celebrate exactly for the S and A rounds, not for C")
        for path, body, ctype in joys:
            self.assertEqual(body, {"cmd": "joy"})
        with open(self.state_path) as f:
            data = json.load(f)
        self.assertEqual(data["last_unlock_day"], NEXT)
        self.assertEqual(len(data["rounds"]), 3)
        text = json.dumps(data["rounds"])
        self.assertIn("unlock", text)
        self.assertIn("replay", text)

    def test_double_click_plays_a_round_before_the_goal(self):
        obs = {}

        def driver(play, press):
            time.sleep(0.5)                             # 29 minutes: locked
            press()
            time.sleep(1.0)                             # a single press: nothing
            obs["single"] = play.n
            press()
            press()                                     # double-click: a round now
            U.wait_until(lambda: play.n >= 1, 5.0)
            time.sleep(0.3)
            obs["double"] = play.n

        code, play = self.run_main(self.base_args(), ["B"], driver)
        self.assertEqual(code, 0, self.output[-2000:])
        self.assertEqual(obs["single"], 0, "one press before the goal must not play")
        self.assertEqual(obs["double"], 1, "a double-click must play a round at once")
        with open(self.state_path) as f:
            data = json.load(f)
        self.assertIsNone(data.get("last_unlock_day"), "a double-click is not the Unlock")
        self.assertEqual([r["kind"] for r in data["rounds"]], ["forced"])

    def test_restart_same_day_does_not_unlock_again(self):
        self.web.set_state(today_sun=40)

        def first(play, press):
            U.wait_until(lambda: play.n >= 1, 5.0)
            time.sleep(0.3)

        code, play = self.run_main(self.base_args(), ["B"], first)
        self.assertEqual((code, play.n), (0, 1))

        def second(play, press):
            time.sleep(0.6)

        code, play2 = self.run_main(self.base_args(), ["B"], second)
        self.assertEqual(code, 0)
        self.assertEqual(play2.n, 0, "restarting on the same day replayed the Unlock")

    def test_force_and_no_celebrate(self):
        self.web.set_state(today_sun=30)

        def driver(play, press):
            U.wait_until(lambda: play.n >= 2, 5.0)
            time.sleep(0.5)

        code, play = self.run_main(self.base_args("--force", "--no-celebrate"), ["S", "S", "S"], driver)
        self.assertEqual(code, 0)
        self.assertEqual(play.n, 2, "--force plays one Forced Round, then the Unlock still happens once")
        self.assertEqual(self.web.joy_posts(), [], "--no-celebrate still asked the flower")

    def test_forced_round_is_not_an_unlock(self):
        self.web.set_state(today_sun=5)

        def driver(play, press):
            U.wait_until(lambda: play.n >= 1, 5.0)
            time.sleep(0.4)

        code, play = self.run_main(self.base_args("--force"), ["C"], driver)
        self.assertEqual((code, play.n), (0, 1))
        self.assertEqual(self.web.joy_posts(), [], "grade C must not celebrate")

    def test_offline_no_unlock(self):
        url = f"http://127.0.0.1:{U.free_port()}"

        def driver(play, press):
            time.sleep(0.6)
            press()
            time.sleep(0.3)

        args = ["--fake", "--no-audio", "--url", url, "--state", self.state_path, "--poll-s", "0.05"]
        code, play = self.run_main(args, ["S"], driver)
        self.assertEqual(code, 0)
        self.assertEqual(play.n, 0)

    def test_flower_errors_then_recovers(self):
        self.web.set_state(today_sun=30)
        self.web.state_status = 500

        def driver(play, press):
            time.sleep(0.5)
            if play.n != 0:
                raise AssertionError("unlocked from an HTTP 500 answer")
            self.web.state_status = 200
            U.wait_until(lambda: play.n >= 1, 5.0)
            time.sleep(0.3)

        code, play = self.run_main(self.base_args(), ["S"], driver)
        self.assertEqual(code, 0)
        self.assertEqual(play.n, 1)


class JarvisUnitTest(unittest.TestCase):
    """JarvisRhythm and the poller with fakes, no main(): reviews F3, F4 and R4."""

    def setUp(self):
        self.jr = load_jarvis()
        self.dir = U.make_tmpdir(self)
        from dlight_rhythm.trigger import UnlockState
        self.unlock = UnlockState(os.path.join(self.dir, "state.json"))
        self.clock = U.FakeClock()
        self.out = io.StringIO()

    def app(self, input_factory, auto=False, **kw):
        from dlight_rhythm.screens import NullScreen
        play = FakePlay(["S", "S", "S"])
        with redirect_stdout(self.out):
            a = self.jr.JarvisRhythm(
                client=None, unlock=self.unlock, screen=NullScreen(), music=U.FakeMusic(self.clock),
                chart=U.grid_chart(4), wav_path=None, clock=self.clock, input_factory=input_factory,
                auto=auto, celebrate=False, play=play, show_result_s=0.0, **kw)
        return a, play

    def _count_shows(self, a):
        shown = []
        orig = a.screen.show
        a.screen.show = lambda img: (shown.append(img), orig(img))
        return shown

    def test_still_idle_draws_only_on_a_change(self):
        a, _ = self.app(lambda: None, auto=True)
        shown = self._count_shows(a)
        with redirect_stdout(self.out):
            for _ in range(20):
                a.draw_idle()
                self.clock.sleep(0.5)
        self.assertEqual(len(shown), 1)

    def test_animated_idle_keeps_drawing_and_shows_the_address_at_first(self):
        a, _ = self.app(lambda: None, auto=True, animate=True, ip="10.0.0.7")
        seen = []
        from dlight_rhythm import render
        orig = render.draw_idle
        render.draw_idle = lambda img, *args, **kw: (seen.append(kw), orig(img, *args, **kw))
        try:
            shown = self._count_shows(a)
            with redirect_stdout(self.out):
                for _ in range(20):
                    a.draw_idle()
                    self.clock.sleep(0.5)
                a.online = True
                self.clock.sleep(self.jr.IP_SHOW_S)
                a.draw_idle()
        finally:
            render.draw_idle = orig
        self.assertEqual(len(shown), 21)
        self.assertEqual(seen[0].get("ip"), "10.0.0.7")
        self.assertIn("t", seen[0])
        self.assertNotIn("ip", seen[-1], "the address stays after IP_SHOW_S while online")

    def test_address_is_looked_up_again_until_the_network_is_up(self):
        answers = [None, None, "10.0.0.9"]
        calls = []
        a, _ = self.app(lambda: None, auto=True, animate=True,
                        ip_lookup=lambda: (calls.append(1), answers[min(len(calls) - 1, 2)])[1])
        with redirect_stdout(self.out):
            for _ in range(40):              # 20 s at 0.5 s steps
                a.draw_idle()
                self.clock.sleep(0.5)
        self.assertEqual(a.ip, "10.0.0.9")
        self.assertEqual(len(calls), 3, "asked too often, or stopped asking")

    def test_my_address_never_raises(self):
        for url in ("http://127.0.0.1:8000", "http://10.56.130.13:8000", "garbage"):
            ip = self.jr.my_address(url)
            self.assertTrue(ip is None or isinstance(ip, str))

    def test_unlock_waits_while_the_stick_fails_to_answer(self):
        """A stick pulled just before the Sun Goal poll (a few failed reads, not yet .lost) must not
        spend the day's Unlock on a round nobody can play."""
        from dlight_rhythm.inputs import JoystickInput
        from test_inputs import FakeI2C
        bus = FakeI2C()
        a, play = self.app(lambda: JoystickInput(bus))
        state = {"today": DAY, "today_sun": 30.0}
        with redirect_stdout(self.out):
            bus.fail = True
            for _ in range(10):          # half a second of idle polling at 20 Hz
                a.inp.poll()
            self.assertFalse(a.inp.lost)
            self.assertIsNone(a.on_state(state))
            self.assertIsNone(a.on_state(state))
            self.assertEqual(play.n, 0)
            self.assertTrue(self.unlock.should_unlock(DAY, 30.0), "the Unlock was spent on a dead stick")
            bus.fail = False
            a.inp.poll()
            self.assertEqual(a.on_state(state), "unlock")
        self.assertEqual(play.n, 1)
        self.assertFalse(self.unlock.should_unlock(DAY, 30.0))
        self.assertEqual(self.out.getvalue().count("the Unlock waits for it"), 1, self.out.getvalue())

    def test_forced_round_needs_a_stick(self):
        a, play = self.app(lambda: None)
        with redirect_stdout(self.out):
            self.assertIsNone(a.play_forced())
        self.assertEqual(play.n, 0)
        self.assertEqual(a.rounds, [])
        self.assertIn("Forced Round skipped", self.out.getvalue())

    def test_forced_round_with_auto_and_no_stick(self):
        a, play = self.app(lambda: None, auto=True)
        with redirect_stdout(self.out):
            r = a.play_forced()
        self.assertEqual(r.grade, "S")
        self.assertEqual(play.n, 1)

    def test_poller_survives_a_raising_client(self):
        class Client:
            def __init__(self):
                self.n = 0

            def state(self):
                self.n += 1
                if self.n == 1:
                    raise OverflowError("cannot convert float infinity to integer")
                return {"today": DAY, "today_sun": 3.0}

        import queue
        inbox, stop = queue.Queue(), threading.Event()
        with redirect_stdout(self.out):
            t = self.jr.start_state_poller(Client(), inbox, stop, 0.01)
            first, second = inbox.get(timeout=2.0), inbox.get(timeout=2.0)
            stop.set()
            t.join(2.0)
        self.assertEqual(first, ("state", None))
        self.assertEqual(second, ("state", {"today": DAY, "today_sun": 3.0}))
        self.assertIn("flower poll failed", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()


class DanceLinkTest(unittest.TestCase):
    def test_sends_events_with_wall_clock_t0(self):
        import json
        import socket
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(2)
        try:
            link = load_jarvis().DanceLink("127.0.0.1", rx.getsockname()[1], clock=lambda: 100.0)
            before = time.time()
            link("start", t0=102.0, bpm=120, duration_s=30)
            link("hit", verdict="perfect", combo=3)
            a = json.loads(rx.recvfrom(2048)[0])
            b = json.loads(rx.recvfrom(2048)[0])
        finally:
            rx.close()
        self.assertEqual(a["ev"], "start")
        self.assertAlmostEqual(a["t0"], before + 2.0, delta=0.5)
        self.assertEqual((b["ev"], b["verdict"], b["combo"]), ("hit", "perfect", 3))

    def test_no_host_sends_nothing(self):
        link = load_jarvis().DanceLink(None)
        link("hit", verdict="good", combo=1)
        self.assertEqual(link.sent, 0)
