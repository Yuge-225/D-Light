"""trigger.py: UnlockState (per-day state file) and FlowerClient (against a local http.server)."""

import io
import json
import os
import time
import unittest
from contextlib import redirect_stdout

import rhythm_testutil as U
from dlight_rhythm import trigger

DAY = "2026-12-02"
NEXT = "2026-12-03"


class UnlockStateTest(unittest.TestCase):
    def setUp(self):
        self.dir = U.make_tmpdir(self)
        self.path = os.path.join(self.dir, "nested", "folder", "state.json")

    def quiet(self, fn, *a, **kw):
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = fn(*a, **kw)
        return out, buf.getvalue()

    def test_sun_goal_constant(self):
        self.assertEqual(trigger.SUN_GOAL_MIN, 30)

    def test_threshold(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        self.assertFalse(self.quiet(s.should_unlock, DAY, 29)[0])
        self.assertFalse(self.quiet(s.should_unlock, DAY, 29.99)[0])
        self.assertTrue(self.quiet(s.should_unlock, DAY, 30)[0])
        self.assertTrue(self.quiet(s.should_unlock, DAY, 30.0)[0])
        self.assertTrue(self.quiet(s.should_unlock, DAY, 61.5)[0])

    def test_custom_goal(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        self.assertTrue(s.should_unlock(DAY, 20, goal=20))
        self.assertFalse(s.should_unlock(DAY, 19, goal=20))

    def test_once_per_day_and_new_day(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        self.assertTrue(s.should_unlock(DAY, 30))
        s.mark_unlocked(DAY)
        self.assertTrue(os.path.isfile(self.path), "mark_unlocked must create the folder and file")
        self.assertFalse(s.should_unlock(DAY, 30))
        self.assertFalse(s.should_unlock(DAY, 300))
        self.assertTrue(s.should_unlock(NEXT, 30))
        self.assertFalse(s.should_unlock(NEXT, 29))
        s.mark_unlocked(NEXT)
        self.assertFalse(s.should_unlock(NEXT, 45))

    def test_persists_across_instances(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        s.mark_unlocked(DAY)
        s2 = trigger.UnlockState(self.path)
        self.assertFalse(s2.should_unlock(DAY, 30))
        self.assertTrue(s2.should_unlock(NEXT, 30))
        with open(self.path) as f:
            data = json.load(f)
        self.assertEqual(data["last_unlock_day"], DAY)

    def test_atomic_write_leaves_no_tmp(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        s.mark_unlocked(DAY)
        s.record_round(DAY, "unlock", U.result_with_grade("A"))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["state.json"])

    def test_record_round_keeps_last_50(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        s.mark_unlocked(DAY)
        kinds = ("unlock", "replay", "forced")
        for i in range(55):
            r = U.result_with_grade("S")
            r.score = i
            s.record_round(DAY, kinds[i % 3], r)
        with open(self.path) as f:
            data = json.load(f)
        self.assertEqual(len(data["rounds"]), 50)
        self.assertEqual(data["last_unlock_day"], DAY, "record_round clobbered last_unlock_day")
        last = json.dumps(data["rounds"][-1])
        self.assertIn("54", last, "the newest round should be kept last")
        self.assertFalse(trigger.UnlockState(self.path).should_unlock(DAY, 30))

    def test_record_round_before_unlock(self):
        s, _ = self.quiet(trigger.UnlockState, self.path)
        s.record_round(DAY, "forced", U.result_with_grade("C"))
        self.assertTrue(trigger.UnlockState(self.path).should_unlock(DAY, 30),
                        "a Forced Round is not an Unlock")

    def test_corrupt_file_reads_as_never_unlocked(self):
        os.makedirs(os.path.dirname(self.path))
        for junk in ("{not json", "[1, 2, 3]", '{"last_unlock_day": 5, "rounds": "x"}', ""):
            with self.subTest(junk=junk):
                with open(self.path, "w") as f:
                    f.write(junk)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    s = trigger.UnlockState(self.path)
                    for _ in range(5):
                        self.assertTrue(s.should_unlock(DAY, 30))
                lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
                self.assertLessEqual(len(lines), 1, f"should print once at most: {lines}")
                for ln in lines:
                    self.assertTrue(ln.startswith("[rhythm]"), ln)
                with redirect_stdout(io.StringIO()):
                    s.mark_unlocked(DAY)
                    s.record_round(DAY, "unlock", U.result_with_grade("B"))
                self.assertFalse(trigger.UnlockState(self.path).should_unlock(DAY, 30))

    def test_missing_file(self):
        s, out = self.quiet(trigger.UnlockState, os.path.join(self.dir, "nope.json"))
        self.assertTrue(s.should_unlock(DAY, 30))

    def test_unwritable_never_raises(self):
        blocker = os.path.join(self.dir, "a_file")
        with open(blocker, "w") as f:
            f.write("x")
        path = os.path.join(blocker, "sub", "state.json")   # parent is a file: every write fails
        buf = io.StringIO()
        with redirect_stdout(buf):
            s = trigger.UnlockState(path)
            self.assertTrue(s.should_unlock(DAY, 30))
            s.mark_unlocked(DAY)
            s.mark_unlocked(DAY)
            s.record_round(DAY, "unlock", U.result_with_grade("S"))
            s.record_round(DAY, "replay", U.result_with_grade("S"))
        for ln in buf.getvalue().splitlines():
            if ln.strip():
                self.assertTrue(ln.startswith("[rhythm]"), ln)

    def test_unwritable_still_once_per_day_in_process(self):
        # Glossary: only one Unlock per day. If the file cannot be written, the running program must
        # still not unlock again on every 3 s poll.
        blocker = os.path.join(self.dir, "a_file")
        with open(blocker, "w") as f:
            f.write("x")
        with redirect_stdout(io.StringIO()):
            s = trigger.UnlockState(os.path.join(blocker, "state.json"))
            s.mark_unlocked(DAY)
            self.assertFalse(s.should_unlock(DAY, 30))


class FlowerClientTest(unittest.TestCase):
    def setUp(self):
        self.web = U.FakeWebFlower(today=DAY, today_sun=18)
        self.addCleanup(self.web.close)

    def call(self, fn, *a):
        buf = io.StringIO()
        with redirect_stdout(buf):
            out = fn(*a)
        for ln in buf.getvalue().splitlines():
            if ln.strip():
                self.assertTrue(ln.startswith("[rhythm]"), ln)
        return out

    def test_state_ok(self):
        c = trigger.FlowerClient(self.web.url)
        st = self.call(c.state)
        self.assertIsInstance(st, dict)
        self.assertEqual(st["today"], DAY)
        self.assertEqual(st["today_sun"], 18)
        self.web.set_state(today_sun=30.5, today=NEXT)
        st = self.call(c.state)
        self.assertEqual((st["today"], st["today_sun"]), (NEXT, 30.5))

    def test_trailing_slash_url(self):
        st = self.call(trigger.FlowerClient(self.web.url + "/").state)
        self.assertIsNotNone(st)

    def test_state_500(self):
        self.web.state_status = 500
        self.assertIsNone(self.call(trigger.FlowerClient(self.web.url).state))

    def test_state_bad_json(self):
        self.web.state_raw = b"<html>oops</html>"
        self.assertIsNone(self.call(trigger.FlowerClient(self.web.url).state))

    def test_state_missing_keys(self):
        self.web.state_raw = json.dumps({"today": DAY}).encode()
        self.assertIsNone(self.call(trigger.FlowerClient(self.web.url).state))

    def test_state_timeout(self):
        self.web.delay_s = 1.5
        c = trigger.FlowerClient(self.web.url, timeout=0.3)
        t = time.monotonic()
        self.assertIsNone(self.call(c.state))
        self.assertLess(time.monotonic() - t, 1.2)

    def test_state_offline(self):
        c = trigger.FlowerClient(f"http://127.0.0.1:{U.free_port()}", timeout=1.0)
        t = time.monotonic()
        self.assertIsNone(self.call(c.state))
        self.assertLess(time.monotonic() - t, 2.0)

    def test_state_bad_host(self):
        c = trigger.FlowerClient("http://", timeout=0.5)
        self.assertIsNone(self.call(c.state))

    def test_celebrate_ok(self):
        c = trigger.FlowerClient(self.web.url)
        self.assertTrue(self.call(c.celebrate))
        posts = self.web.joy_posts()
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0][1], {"cmd": "joy"})
        self.assertIn("json", (posts[0][2] or "").lower())

    def test_celebrate_flower_unreachable(self):
        self.web.joy_status = 502
        self.web.joy_body = {"ok": False, "error": "flower demo wrapper not reachable"}
        self.assertFalse(self.call(trigger.FlowerClient(self.web.url).celebrate))

    def test_celebrate_200_not_ok(self):
        self.web.joy_body = {"ok": False}
        self.assertFalse(self.call(trigger.FlowerClient(self.web.url).celebrate))

    def test_celebrate_offline(self):
        c = trigger.FlowerClient(f"http://127.0.0.1:{U.free_port()}", timeout=1.0)
        self.assertFalse(self.call(c.celebrate))


    def test_state_odd_numbers_are_not_usable(self):
        """Review F3: inf, NaN, a 400-digit int and absurd nesting give None, never an exception."""
        c = trigger.FlowerClient(self.web.url)
        bodies = [
            b'{"today": "2026-12-02", "today_sun": 1e999}',
            b'{"today": "2026-12-02", "today_sun": -1e999}',
            b'{"today": "2026-12-02", "today_sun": NaN}',
            b'{"today": "2026-12-02", "today_sun": Infinity}',
            b'{"today": "2026-12-02", "today_sun": ' + b"9" * 400 + b"}",
            b"[" * 100000 + b"]" * 100000,
        ]
        for body in bodies:
            with self.subTest(body=body[:60]):
                self.web.state_raw = body
                self.assertIsNone(self.call(c.state))
        self.web.state_raw = None
        self.assertEqual(self.call(c.state)["today_sun"], 18.0, "a good answer after odd ones still works")

    def test_should_unlock_ignores_non_finite(self):
        st = trigger.UnlockState(os.path.join(U.make_tmpdir(self), "s.json"))
        with redirect_stdout(io.StringIO()):
            self.assertFalse(st.should_unlock(DAY, float("inf")))
            self.assertFalse(st.should_unlock(DAY, float("nan")))
            self.assertFalse(st.should_unlock(DAY, 10 ** 400))


if __name__ == "__main__":
    unittest.main()
