"""game.py: play_round end to end with a fake clock, music, screen and input (CONTRACT.md "game.py")."""

import io
import time
import unittest
from contextlib import redirect_stdout

import rhythm_testutil as U
from dlight_rhythm import game, inputs, screens
from dlight_rhythm.contract import COUNTDOWN_S, Clock, InputEvent


class Rig:
    """One round's fakes. The chart: 8 notes from 1.0 s, 0.5 s apart, song 5.5 s long."""

    def __init__(self, test, n=8, screen_kw=None, latency=0.12):
        self.test = test
        self.chart = U.grid_chart(n, start=1.0, gap=0.5)
        self.clock = U.FakeClock(start=1000.0)
        self.music = U.FakeMusic(self.clock, latency=latency)
        self.screen = U.RecordingScreen(**(screen_kw or {}))
        self.begin = None
        self.end = None

    def song_t(self):
        return None if self.music.t0 is None else self.clock.t - self.music.t0

    def play(self, inp, wav_path="song.wav", **kw):
        kw.setdefault("show_result_s", 0.5)
        self.begin = self.clock.t

        def go():
            return game.play_round(self.chart, wav_path, self.music, inp, self.screen, self.clock, **kw)

        r = U.run_with_timeout(self.test, go, timeout=25.0)
        self.end = self.clock.t
        return r


def perfect_script(rig, batch_s=0.0):
    """Presses every note exactly on time (event t = t0 + note time), delivered up to batch_s late."""
    state = {"i": 0, "last": None}

    def script(now):
        t0 = rig.music.t0
        if t0 is None:
            return []
        if batch_s and state["last"] is not None and now - state["last"] < batch_s:
            return []
        state["last"] = now
        out = []
        notes = rig.chart.notes
        while state["i"] < len(notes) and t0 + notes[state["i"]].t + rig.chart.audio_offset_s <= now:
            n = notes[state["i"]]
            out.append(InputEvent(t0 + n.t + rig.chart.audio_offset_s, n.direction))
            state["i"] += 1
        return out

    return script


class PlayRoundTest(unittest.TestCase):
    def test_autoplay_gets_s(self):
        rig = Rig(self)
        inp = inputs.AutoPlayInput(rig.chart, rig.clock, 0.0)
        r = rig.play(inp)
        self.assertEqual(r.grade, "S")
        self.assertEqual((r.perfect, r.good, r.miss), (8, 0, 0))
        self.assertEqual(r.max_score, 800)
        self.assertEqual(r.max_combo, 8)
        self.assertFalse(r.aborted)
        self.assertEqual(rig.music.started, ["song.wav"])
        self.assertGreaterEqual(rig.music.stops, 1)
        self.assertFalse(rig.music.playing)
        self.assertEqual(inp.start_time, rig.music.t0, "play_round must set inp.start_time to t0")

    def test_frames_have_screen_size(self):
        rig = Rig(self)
        rig.play(inputs.AutoPlayInput(rig.chart, rig.clock, 0.0))
        self.assertTrue(rig.screen.sizes)
        self.assertEqual(set(rig.screen.sizes), {(135, 240)})
        self.assertEqual(set(rig.screen.modes), {"RGB"})

    def test_frames_follow_screen_size(self):
        rig = Rig(self, screen_kw=dict(w=240, h=135))
        rig.play(U.FakeInput(rig.clock))
        self.assertEqual(set(rig.screen.sizes), {(240, 135)})

    def test_countdown_before_music(self):
        rig = Rig(self)
        rig.play(U.FakeInput(rig.clock))
        self.assertGreaterEqual(rig.music.start_called_at - rig.begin, COUNTDOWN_S - 0.05)
        self.assertLess(rig.music.start_called_at - rig.begin, COUNTDOWN_S + 0.5)

    def test_no_wav_path_uses_clock(self):
        rig = Rig(self)
        inp = inputs.AutoPlayInput(rig.chart, rig.clock, 0.0)
        r = rig.play(inp, wav_path=None)
        self.assertEqual(rig.music.started, [])
        self.assertEqual(r.grade, "S")

    def test_no_input_all_miss(self):
        rig = Rig(self)
        r = rig.play(U.FakeInput(rig.clock))
        self.assertEqual((r.perfect, r.good, r.miss), (0, 0, 8))
        self.assertEqual(r.grade, "C")
        self.assertEqual(r.score, 0)
        self.assertFalse(r.aborted)
        self.assertGreaterEqual(rig.end - rig.music.t0, rig.chart.duration_s, "round ended before the song")
        self.assertLess(rig.end - rig.music.t0, rig.chart.duration_s + 0.5 + 1.0)

    def test_scripted_presses_perfect(self):
        rig = Rig(self)
        r = rig.play(U.FakeInput(rig.clock, perfect_script(rig)))
        self.assertEqual((r.perfect, r.good, r.miss), (8, 0, 0))

    def test_events_judged_at_their_own_time(self):
        # Events arrive in batches 0.1 s late; judged at poll time they would be GOOD, not PERFECT.
        rig = Rig(self)
        r = rig.play(U.FakeInput(rig.clock, perfect_script(rig, batch_s=0.1)))
        self.assertEqual((r.perfect, r.good, r.miss), (8, 0, 0))

    def test_audio_offset_respected(self):
        rig = Rig(self)
        rig.chart = U.grid_chart(8, start=1.0, gap=0.5, offset=0.3)
        r = rig.play(U.FakeInput(rig.clock, perfect_script(rig)))
        self.assertEqual(r.perfect, 8)
        rig2 = Rig(self)
        rig2.chart = U.grid_chart(8, start=1.0, gap=0.5, offset=0.3)
        r2 = rig2.play(inputs.AutoPlayInput(rig2.chart, rig2.clock, 0.0))
        self.assertEqual(r2.grade, "S")

    def test_buttons_ignored_during_round(self):
        rig = Rig(self)

        def script(now):
            st = rig.song_t()
            if st is not None and st < rig.chart.duration_s - 0.2:
                return [InputEvent(now, None, True)]
            return []

        r = rig.play(U.FakeInput(rig.clock, script))
        self.assertFalse(r.aborted)
        self.assertEqual(r.miss, 8)
        self.assertGreaterEqual(rig.end - rig.music.t0, rig.chart.duration_s)

    def test_button_skips_result_screen(self):
        rig = Rig(self)
        fired = {"done": False}

        def script(now):
            st = rig.song_t()
            if not fired["done"] and st is not None and st >= rig.chart.duration_s + 0.5:
                fired["done"] = True
                return [InputEvent(now, None, True)]
            return []

        r = rig.play(U.FakeInput(rig.clock, script), show_result_s=4.0)
        self.assertTrue(fired["done"])
        self.assertFalse(r.aborted)
        self.assertLess(rig.end - rig.music.t0, rig.chart.duration_s + 2.5,
                        "button press did not skip the 4 s result screen")

    def test_result_screen_shown_for_show_result_s(self):
        rig = Rig(self)
        rig.play(U.FakeInput(rig.clock), show_result_s=2.0)
        self.assertGreaterEqual(rig.end - rig.music.t0, rig.chart.duration_s + 2.0 - 0.05)

    def test_should_abort(self):
        rig = Rig(self)

        def abort():
            st = rig.song_t()
            return st is not None and st > 1.0

        r = rig.play(U.FakeInput(rig.clock), should_abort=abort)
        self.assertTrue(r.aborted)
        self.assertGreaterEqual(rig.music.stops, 1)
        self.assertFalse(rig.music.playing)
        self.assertLess(rig.end - rig.music.t0, rig.chart.duration_s, "round kept going after abort")

    def test_quit_attribute_aborts(self):
        rig = Rig(self)
        inp = U.FakeInput(rig.clock)

        def script(now):
            st = rig.song_t()
            if st is not None and st > 1.0:
                inp.quit = True
            return []

        inp.script = script
        r = rig.play(inp)
        self.assertTrue(r.aborted)
        self.assertFalse(rig.music.playing)

    def test_lost_attribute_aborts(self):
        rig = Rig(self)
        inp = U.FakeInput(rig.clock)

        def script(now):
            st = rig.song_t()
            if st is not None and st > 1.0:
                inp.lost = True
            return []

        inp.script = script
        r = rig.play(inp)
        self.assertTrue(r.aborted)
        self.assertFalse(rig.music.playing)
        self.assertLess(rig.end - rig.music.t0, rig.chart.duration_s)

    def test_screen_oserror_stops_music(self):
        for exc in (OSError, RuntimeError):
            with self.subTest(exc=exc.__name__):
                rig = Rig(self)
                rig.screen.fail_when = lambda: rig.song_t() is not None and rig.song_t() > 1.0
                rig.screen.exc = exc
                r = rig.play(inputs.AutoPlayInput(rig.chart, rig.clock, 0.0))
                self.assertGreater(rig.screen.raised, 0)
                self.assertGreaterEqual(rig.music.stops, 1)
                self.assertFalse(rig.music.playing, "music left playing after a screen error")
                self.assertTrue(r.aborted)

    def test_screen_fails_from_the_start(self):
        rig = Rig(self, screen_kw=dict(fail_when=lambda: True))
        r = rig.play(U.FakeInput(rig.clock))
        self.assertTrue(r.aborted)
        self.assertFalse(rig.music.playing)

    def test_input_oserror_stops_music(self):
        rig = Rig(self)
        inp = U.FakeInput(rig.clock, raise_when=lambda now: rig.song_t() is not None and rig.song_t() > 1.0)
        r = rig.play(inp)
        self.assertTrue(r.aborted)
        self.assertGreaterEqual(rig.music.stops, 1)
        self.assertFalse(rig.music.playing)

    def test_render_rate_limited(self):
        rig = Rig(self)
        rig.play(U.FakeInput(rig.clock), fps=30.0)
        total = rig.end - rig.begin
        self.assertLessEqual(len(rig.screen.sizes), total * 30 * 1.3 + 10)
        self.assertGreaterEqual(len(rig.screen.sizes), rig.chart.duration_s * 30 * 0.5)

    def test_slow_screen_does_not_spoil_judging(self):
        rig = Rig(self)
        clock = rig.clock

        class SlowScreen(U.RecordingScreen):
            def show(self, image):
                super().show(image)
                clock.t += 0.06   # a slow SPI push

        rig.screen = SlowScreen()
        r = rig.play(U.FakeInput(rig.clock, perfect_script(rig)))
        self.assertEqual(r.perfect, 8)


    def test_blocking_screen_is_reported(self):
        """Review R1: a show() that blocks starves the input; the round says so in one line."""
        rig = Rig(self)
        clock = rig.clock

        class BlockingScreen(U.RecordingScreen):
            def show(self, image):
                super().show(image)
                clock.t += 0.05

        rig.screen = BlockingScreen()
        out = io.StringIO()
        with redirect_stdout(out):
            rig.play(U.FakeInput(rig.clock))
        self.assertEqual(out.getvalue().count("screen.show blocked"), 1, out.getvalue())

    def test_fast_screen_is_not_reported(self):
        rig = Rig(self)
        out = io.StringIO()
        with redirect_stdout(out):
            rig.play(U.FakeInput(rig.clock))
        self.assertNotIn("screen.show blocked", out.getvalue())

    def test_music_is_checked_early_in_the_song(self):
        """Review R2/F1: a player that dies at once must be asked about, so it can say why."""
        rig = Rig(self)
        calls = []

        class CheckedMusic(U.FakeMusic):
            def is_playing(self):
                calls.append(rig.clock.t - self.t0)
                return super().is_playing()

        rig.music = CheckedMusic(rig.clock)
        rig.play(inputs.AutoPlayInput(rig.chart, rig.clock, None))
        self.assertGreaterEqual(len(calls), 1, "music.is_playing() was never asked")
        self.assertGreaterEqual(calls[0], game.MUSIC_CHECK_S)
        self.assertLess(calls[0], game.MUSIC_CHECK_S + 0.1)

    def test_no_music_check_without_wav(self):
        rig = Rig(self)
        calls = []
        rig.music.is_playing = lambda: calls.append(1) or False
        rig.play(U.FakeInput(rig.clock), wav_path=None)
        self.assertEqual(calls, [])

    def test_arrows_drawn_ahead_by_screen_latency(self):
        """Review T2: the TFT shows a frame later than it is drawn; arrows are drawn that much ahead."""
        states = []

        class FakeRender:
            @staticmethod
            def new_image(w, h):
                return None

            @staticmethod
            def draw_frame(img, state):
                states.append(state)

        clock = U.FakeClock()
        chart = U.grid_chart(2, offset=0.03)
        for latency, expect in ((0.04, 0.04), (0.5, game.MAX_DISPLAY_LEAD_S), (None, 0.0)):
            screen = U.RecordingScreen()
            screen.show = lambda img: None
            if latency is not None:
                screen.latency_s = latency
            rnd = game._Round(chart, None, U.FakeMusic(clock), U.FakeInput(clock), screen, clock,
                              30.0, 200.0, 0.0, None, FakeRender)
            rnd.draw_frame(1.0)
            self.assertAlmostEqual(states[-1].song_t, 1.0 - 0.03 + expect, places=9)

    def test_poll_keeps_running_while_the_tft_pushes(self):
        """Review T1/R1, in real time: a 60 ms SPI push must not stop the stick being read.

        Real MonotonicClock, the real TftScreen over a fake display whose push sleeps 60 ms, and an
        input that records when it is polled. Before the fix, show() blocked for the push and the
        loop polled only about every 60 ms; now the gaps stay near the 5 ms poll period."""
        import test_render  # the fake display lives there
        clock = game.MonotonicClock()
        disp = test_render.SlowDisp(push_s=0.06)
        out = io.StringIO()
        with redirect_stdout(out):
            screen = screens.TftScreen(disp=disp, backlight=test_render.Backlight())
        self.addCleanup(screen.close)
        polls = []

        class Recorder:
            def poll(self):
                polls.append(time.monotonic())
                return []

            def held(self):
                return None

            def close(self):
                pass

        music = U.FakeMusic(clock, latency=0.0)
        chart = U.simple_chart([(0.3, U.Direction.LEFT)], duration_s=0.9)
        with redirect_stdout(out):
            game.play_round(chart, "song.wav", music, Recorder(), screen, clock, show_result_s=0.0)
        start = music.t0
        gaps = [b - a for a, b in zip(polls, polls[1:]) if a >= start]
        self.assertGreater(len(gaps), 50)
        self.assertGreater(len(disp.blocks), 5, "the TFT should still get frames")
        gaps.sort()
        self.assertLess(gaps[int(len(gaps) * 0.98)], 0.03, f"polls stalled: worst gaps {gaps[-5:]}")


class MonotonicClockTest(unittest.TestCase):
    def test_monotonic_clock(self):
        c = game.MonotonicClock()
        self.assertIsInstance(c, Clock)
        a = c.now()
        c.sleep(0.01)
        b = c.now()
        self.assertGreaterEqual(b - a, 0.009)
        self.assertLess(abs(a - time.monotonic()), 1.0)


if __name__ == "__main__":
    unittest.main()


class DanceEventsTest(unittest.TestCase):
    """play_round tells the flower what happens: start (beat 0, bpm), every hit, the end."""

    def test_round_emits_start_hits_end(self):
        rig = Rig(self)
        got = []
        inp = inputs.AutoPlayInput(rig.chart, rig.clock, 0.0)
        r = rig.play(inp, on_event=lambda kind, **info: got.append((kind, info)))
        kinds = [k for k, _ in got]
        self.assertEqual(kinds[0], "start")
        self.assertEqual(kinds[-1], "end")
        self.assertEqual(kinds.count("hit"), 8)
        start = got[0][1]
        self.assertAlmostEqual(start["t0"], rig.music.t0 + rig.chart.audio_offset_s, places=3)
        self.assertGreater(start["bpm"], 0)
        hits = [i for k, i in got if k == "hit"]
        self.assertEqual([h["combo"] for h in hits], list(range(1, 9)))
        self.assertEqual(got[-1][1]["grade"], r.grade)

    def test_a_broken_listener_does_not_stop_the_round(self):
        rig = Rig(self)

        def boom(kind, **info):
            raise RuntimeError("flower is off")

        inp = inputs.AutoPlayInput(rig.chart, rig.clock, 0.0)
        with redirect_stdout(io.StringIO()):
            r = rig.play(inp, on_event=boom)
        self.assertEqual(r.grade, "S")
